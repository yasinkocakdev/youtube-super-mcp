"""`export_subtitles`: write SRT/VTT with the original timestamps and Claude's translations."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from youtube_super_mcp.core import subtitles
from youtube_super_mcp.core.subtitles import Translation
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import OUTPUT_CHAR_CAP, TranscriptMeta
from youtube_super_mcp.refs import parse_video_id
from youtube_super_mcp.services import transcripts

_DESCRIPTION = (
    "Write subtitles (SRT or VTT) for a YouTube video with the ORIGINAL timestamps. Use it to "
    "turn your own translation into a subtitle file without writing timestamps by hand: you pass "
    "`translations` as a list of {id, text} keyed by the segment `id` from get_transcript "
    "format=segments, and the server adds the cue numbers and times. Without `translations` it "
    "exports the original text. Batch workflow for long videos: (1) call get_transcript with "
    "format=segments; (2) translate about 100 consecutive segments; (3) call export_subtitles "
    "with `output_path` (extension must be .srt or .vtt), `translations` for that batch, and "
    "append=false for the first batch (overwrite=true to replace an existing file), then "
    "append=true for each following batch; (4) repeat with the segments starting at `next_id` "
    "until `next_id` is null (`is_complete` true). Each batch must be one run of consecutive "
    "ids without gaps or duplicates, with non-empty text, and an appended batch must start at "
    "the previous `next_id`. Without `output_path` the subtitles are returned in `content` "
    f"(at most {OUTPUT_CHAR_CAP:,} characters; use a smaller batch or `output_path` otherwise). "
    "`languages` and `prefer` choose the source track like get_transcript. Never asks YouTube "
    "to translate."
)


class SubtitleExport(BaseModel):
    video_id: str
    format: Literal["srt", "vtt"]
    first_id: int = Field(description="Id of the first segment written by this call.")
    last_id: int = Field(description="Id of the last segment written by this call.")
    total_segments: int
    next_id: int | None = Field(
        description="Id of the first segment still to be exported (start the next batch there); "
        "null when the last segment is done."
    )
    path: str | None = Field(description="Absolute path of the file written, else null.")
    content: str | None = Field(description="The subtitles when no output_path was given.")
    meta: TranscriptMeta
    is_complete: bool = Field(description="True when next_id is null.")


def _write(
    output_path: str, fmt: str, cues: list[subtitles.Cue], *, append: bool, overwrite: bool
) -> Path:
    path = Path(output_path).expanduser()
    if path.suffix.lower() != f".{fmt}":
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"output_path {output_path!r} must end with .{fmt} for format={fmt}.",
            f"Use a .{fmt} file name, or change `format`.",
        )
    path = path.absolute()
    if not path.parent.is_dir():
        raise YTSMError(
            ErrorCode.FILE_NOT_FOUND,
            f"The folder {str(path.parent)!r} does not exist.",
            "Create the folder or choose an existing one.",
        )
    if append and overwrite:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "append and overwrite cannot both be true.",
            "Use append=true to continue a file, overwrite=true to replace it.",
        )
    exists = path.is_file()
    if append:
        if not exists:
            raise YTSMError(
                ErrorCode.FILE_NOT_FOUND,
                f"Cannot append: {str(path)!r} does not exist.",
                "Write the first batch with append=false, then append the rest.",
            )
        last = subtitles.last_cue_number(path.read_text(encoding="utf-8"))
        if last is None or cues[0].id != last:
            expected = "the first segment (id 0)" if last is None else f"id {last}"
            raise YTSMError(
                ErrorCode.INVALID_ARGUMENT,
                f"This batch starts at id {cues[0].id} but the file continues at {expected}.",
                f"Send the batch that starts with {expected}, or use overwrite=true to restart.",
            )
        data = subtitles.render(cues, fmt, header=False)  # type: ignore[arg-type]
        with path.open("ab") as f:
            f.write(data.encode("utf-8"))
        return path
    if exists and not overwrite:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"{str(path)!r} already exists.",
            "Pass append=true to continue it or overwrite=true to replace it.",
        )
    path.write_bytes(subtitles.render(cues, fmt).encode("utf-8"))  # type: ignore[arg-type]
    return path


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(
        name="export_subtitles",
        description=_DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    async def export_subtitles(
        video: Annotated[
            str,
            Field(description="YouTube video URL or 11-character video ID."),
        ],
        languages: Annotated[
            list[str] | None,
            Field(
                description="Source language codes in priority order. Default: ['en'], then any."
            ),
        ] = None,
        prefer: Annotated[
            Literal["manual", "auto", "any"],
            Field(
                description="manual (default): creator captions first, auto as fallback; auto: "
                "the reverse; any: language order first. Same as in get_transcript."
            ),
        ] = "manual",
        format: Annotated[
            Literal["srt", "vtt"], Field(description="Subtitle format: srt (default) or vtt.")
        ] = "srt",
        translations: Annotated[
            list[Translation] | None,
            Field(
                description="Your translations: {id, text} per segment, ids from get_transcript "
                "format=segments. One run of consecutive ids, no duplicates. Omit to export the "
                "original text of all segments."
            ),
        ] = None,
        output_path: Annotated[
            str | None,
            Field(description="File to write (.srt or .vtt, `~` allowed). Omit to get `content`."),
        ] = None,
        append: Annotated[
            bool,
            Field(
                description="Append this batch to the existing output_path (must continue at the "
                "previous next_id). Default false. Not with overwrite."
            ),
        ] = False,
        overwrite: Annotated[
            bool,
            Field(description="Replace output_path if it exists. Default false. Not with append."),
        ] = False,
    ) -> SubtitleExport:
        video_id = parse_video_id(video)
        result = await transcripts.load_transcript(
            deps, video_id, languages=languages, prefer=prefer
        )
        cues = subtitles.select_cues(result.segments, translations)
        total = len(result.segments)
        last_id = cues[-1].id
        content: str | None = None
        path: Path | None = None
        if output_path is None:
            content = subtitles.render(cues, format)
            if len(content) > OUTPUT_CHAR_CAP:
                raise YTSMError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"The subtitles are {len(content):,} characters, over the "
                    f"{OUTPUT_CHAR_CAP:,} limit for inline output.",
                    "Pass `output_path` to write a file, or send a smaller batch of segments.",
                )
        else:
            path = _write(output_path, format, cues, append=append, overwrite=overwrite)
        max_id = max(s.id for s in result.segments)
        next_id = last_id + 1 if last_id < max_id else None
        return SubtitleExport(
            video_id=video_id,
            format=format,
            first_id=cues[0].id,
            last_id=last_id,
            total_segments=total,
            next_id=next_id,
            path=str(path) if path else None,
            content=content,
            meta=result.meta,
            is_complete=next_id is None,
        )
