"""`list_transcript_languages` and `get_transcript` tools."""

from __future__ import annotations

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from youtube_super_mcp.core import formats
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import Segment, TranscriptMeta
from youtube_super_mcp.refs import parse_video_id
from youtube_super_mcp.services import transcripts

_SOURCE_NOTE = (
    "Transcripts come from YouTube's public caption track (the text the player itself shows): "
    "an unofficial source that may break, text only, no audio or video. Output is for personal "
    "use and analysis."
)

_LIST_DESCRIPTION = (
    "List the caption tracks of a YouTube video: language code, name, kind (manual = uploaded "
    "by the creator, auto = YouTube speech recognition) and whether YouTube can translate it, "
    "plus some of the languages a translation can target (a PARTIAL list: YouTube offers many "
    "more, and often refuses machine translation anyway). " + _SOURCE_NOTE + " Call this before "
    "get_transcript when you need a specific language or want to know what is available. "
    "`video` is a URL (watch, youtu.be, shorts, live, embed) or an 11-character ID."
)

_GET_DESCRIPTION = (
    "Get the transcript of a YouTube video with timestamps. " + _SOURCE_NOTE + " Track choice: "
    "`languages` is an ordered list of language codes (default: English, then whatever the "
    "video has); `prefer` picks manual or auto captions first. `translate_to` asks YouTube for "
    "its own translation of the chosen track, but YouTube often refuses machine translation "
    "(error TRANSLATION_UNAVAILABLE); then fetch the original without translate_to and "
    "translate it yourself. Formats: text (default, `[mm:ss]` prefix per line "
    "unless timestamps=false), segments (JSON with id/start/end/text), srt, vtt. Long "
    "transcripts are paged: each call returns about 20,000 characters; when `next_cursor` is "
    "not null, call again with the same arguments plus cursor=<next_cursor> until it is null. "
    "`start_s`/`end_s` restrict the call to a time window in seconds. This server never calls "
    "an LLM: summaries, translation beyond YouTube's own, answers and analysis are done by you "
    "(Claude) from the returned text. Each response says whether it came from the local cache; "
    "pass refresh=true to re-download. Pick this when you need the timestamped text (for "
    "example a summary or notes that link many moments: read every page once and take the times "
    "from the lines), a specific time window (start_s/end_s), or srt/vtt output; pick get_chunks "
    "for chapter-aware pieces with one link per piece, and search_transcript to find a phrase."
)


class TrackOut(BaseModel):
    language: str = Field(description="Language code, e.g. 'en' or 'tr'.")
    name: str
    kind: Literal["manual", "auto"]
    translatable: bool


class LanguagesResult(BaseModel):
    video_id: str
    tracks: list[TrackOut]
    translation_targets_partial: list[str] = Field(
        description="Some of the language codes YouTube can translate the captions to. This list "
        "is PARTIAL: YouTube usually offers many more (~150). Any listed code works as "
        "`translate_to`, but YouTube often refuses machine translation, so prefer fetching the "
        "original and translating it yourself."
    )
    cached: bool
    fetched_at: int


class TranscriptPage(BaseModel):
    meta: TranscriptMeta
    content: str | None = Field(description="Set for format text, srt and vtt.")
    segments: list[Segment] | None = Field(description="Set for format segments.")
    next_cursor: str | None = Field(
        description="Pass as `cursor` to get the next page; null on the last page."
    )
    cached: bool
    total_segments: int = Field(
        description="Segments in the requested time window (the whole transcript without "
        "start_s/end_s)."
    )


def _video_id_from(video: str | None, url: str | None) -> str:
    """Resolve `video`, or its alias `url`; both may be given only for the same video."""
    if video is None and url is None:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "No video given.",
            "Pass `video`: a YouTube URL or an 11-character video ID.",
        )
    ids = {parse_video_id(ref) for ref in (video, url) if ref is not None}
    if len(ids) > 1:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "`video` and `url` point to different videos.",
            "Pass only `video` (`url` is just an alias of it).",
        )
    return ids.pop()


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(
        name="list_transcript_languages",
        description=_LIST_DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def list_transcript_languages(
        video: Annotated[
            str,
            Field(description="YouTube video URL or 11-character video ID."),
        ],
    ) -> LanguagesResult:
        video_id = parse_video_id(video)
        res = await transcripts.list_tracks(deps, video_id)
        targets: dict[str, None] = {}
        for track in res.tracks:
            for target in track.translation_targets:
                targets.setdefault(target.code)
        return LanguagesResult(
            video_id=video_id,
            tracks=[
                TrackOut(
                    language=t.language_code, name=t.name, kind=t.kind, translatable=t.translatable
                )
                for t in res.tracks
            ],
            translation_targets_partial=list(targets),
            cached=res.cached,
            fetched_at=res.fetched_at,
        )

    @server.tool(
        name="get_transcript",
        description=_GET_DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def get_transcript(
        video: Annotated[
            str | None, Field(description="YouTube URL or 11-character video ID. Required.")
        ] = None,
        languages: Annotated[
            list[str] | None,
            Field(description="Language codes in priority order. Default: ['en'], then any."),
        ] = None,
        url: Annotated[
            str | None,
            Field(description="Alias of `video`, accepted for convenience. Prefer `video`."),
        ] = None,
        prefer: Annotated[
            Literal["manual", "auto", "any"],
            Field(
                description="manual: creator captions first, auto as fallback; auto: the "
                "reverse; any: language order first, manual before auto within a language."
            ),
        ] = "manual",
        translate_to: Annotated[
            str | None,
            Field(
                description="Language code for YouTube's own translation. YouTube often refuses "
                "machine translation (TRANSLATION_UNAVAILABLE); in that case fetch the original "
                "without translate_to and translate it yourself."
            ),
        ] = None,
        format: Annotated[
            Literal["text", "segments", "srt", "vtt"],
            Field(description="Output format: text (default), segments (JSON), srt or vtt."),
        ] = "text",
        timestamps: Annotated[
            bool, Field(description="For format=text: prefix each line with [mm:ss]. Default true.")
        ] = True,
        start_s: Annotated[
            float | None,
            Field(
                description="Window start in seconds: only segments ending after it. Default: 0.",
                ge=0,
            ),
        ] = None,
        end_s: Annotated[
            float | None,
            Field(
                description="End in seconds: only segments starting before it. Default: the end.",
                ge=0,
            ),
        ] = None,
        cursor: Annotated[
            str | None,
            Field(
                description="`next_cursor` of the previous page, with the same other arguments. "
                "Default: first page."
            ),
        ] = None,
        refresh: Annotated[
            bool, Field(description="Ignore the cache and re-download. Default false.")
        ] = False,
    ) -> TranscriptPage:
        video_id = _video_id_from(video, url)
        result = await transcripts.load_transcript(
            deps,
            video_id,
            languages=languages,
            prefer=prefer,
            translate_to=translate_to,
            refresh=refresh,
        )
        page = formats.render_page(
            result.segments,
            format,
            timestamps=timestamps,
            cursor=cursor,
            start_s=start_s,
            end_s=end_s,
        )
        return TranscriptPage(
            meta=result.meta,
            content=page.content,
            segments=page.segments,
            next_cursor=page.next_cursor,
            cached=result.cached,
            total_segments=page.total_segments,
        )
