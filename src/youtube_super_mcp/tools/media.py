"""`transcribe_local`: Whisper speech-to-text on a local audio/video file."""

from __future__ import annotations

import asyncio
import math
import stat
import time
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations
from pydantic import BaseModel, Field

from youtube_super_mcp.cache.db import get_cached, put_cached
from youtube_super_mcp.core import formats
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.permissions import require_media_download
from youtube_super_mcp.media import clips as clip_engine
from youtube_super_mcp.media import download as download_engine
from youtube_super_mcp.media import files, frames, whisper
from youtube_super_mcp.media import ocr as ocr_engine
from youtube_super_mcp.models import Segment, TranscriptMeta
from youtube_super_mcp.refs import parse_video_id

MEDIA_EXTENSIONS = (
    ".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus",
    ".mp4", ".mov", ".mkv", ".webm", ".avi",
)  # fmt: skip
_FOREVER_S = 10.0**12  # local transcripts never expire: the key is the file content hash

_DESCRIPTION = (
    "Transcribe a LOCAL audio or video file with Whisper, running entirely on this machine "
    "(no cloud, no cost). Use it for YouTube videos without captions (download the audio "
    "yourself first) or for the user's own recordings; it never downloads anything from "
    "YouTube. The first run downloads the model weights from Hugging Face once (about 75 MB "
    "for tiny up to about 3 GB for large-v3; default `small` is about 500 MB) and long files "
    "can take several minutes, so tell the user before starting. Needs the optional `asr` "
    "extra and ffmpeg (DEPENDENCY_MISSING says how to install them). Results are cached by "
    "the SHA-256 of the file content, so a renamed file is a cache hit and an edited one is "
    "not. `language` is an ISO code like 'en' (default: auto-detect); `model` is one of "
    "tiny, base, small, medium, large-v3, large-v3-turbo; `engine` auto picks mlx-whisper on "
    "Apple Silicon, else faster-whisper. Output is paged like get_transcript: while "
    "`next_cursor` is not null, call again with the same arguments plus cursor=<next_cursor>. "
    "Formats: text (default), segments, srt, vtt. Supported files: "
    + ", ".join(e.lstrip(".") for e in MEDIA_EXTENSIONS)
    + "."
)


class LocalTranscriptPage(BaseModel):
    meta: TranscriptMeta
    content: str | None = Field(description="Set for format text, srt and vtt.")
    segments: list[Segment] | None = Field(description="Set for format segments.")
    next_cursor: str | None = Field(
        description="Pass as `cursor` to get the next page; null on the last page."
    )
    cached: bool
    total_segments: int
    engine: str = Field(description="Engine that produced the transcript: mlx or faster.")
    model: str
    duration_s: float = Field(description="End time of the last segment, in seconds.")
    elapsed_s: float = Field(description="Wall time of this call (near zero on a cache hit).")


_MAX_LANGUAGE_CHARS = 40


def _check_language(language: str) -> None:
    # A lone surrogate cannot be sent to the engine or stored.
    if len(language) > _MAX_LANGUAGE_CHARS or any("\ud800" <= c <= "\udfff" for c in language):
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "`language` is not a language code.",
            "Pass an ISO code such as 'en' or 'tr', or leave it out to auto-detect.",
        )


def _cached_transcript(
    deps: Deps, key: tuple[str, str, str]
) -> tuple[list[Segment], str, str] | None:
    """Segments, language and engine of a cached run; a row of another shape is a miss."""
    try:
        row = get_cached(deps.db, "local_transcripts", key, ttl_s=_FOREVER_S, now=time.time())
        if row is None:
            return None
        segments = [Segment.model_validate(s) for s in row["segments"]]
        language, engine = row["language"], row["engine"]
    except (KeyError, TypeError, ValueError):  # bad JSON and pydantic errors are ValueError
        return None
    if not isinstance(language, str) or not isinstance(engine, str):
        return None
    return segments, language, engine


def _validate_path(raw: str, extensions: tuple[str, ...] = MEDIA_EXTENSIONS) -> Path:
    if "://" in raw:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "This tool works on local files only; URLs are not supported.",
            "Pass the path of a file on this machine. It never downloads from YouTube.",
        )
    path = files.user_path(raw)
    try:
        is_file = stat.S_ISREG(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        is_file = False
    except OSError as exc:
        raise files.fs_error(exc, path, "read") from None
    if not is_file:
        raise YTSMError(
            ErrorCode.FILE_NOT_FOUND,
            f"No file at {files.shown(path)!r}.",
            "Pass the path of an existing local file (`~` is allowed); URLs are not supported.",
        )
    if path.suffix.lower() not in extensions:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"Unsupported file type {files.shown(path.suffix)!r}.",
            "Supported extensions: " + ", ".join(extensions) + ".",
        )
    return path


_FRAMES_DESCRIPTION = (
    "Extract key frames from a LOCAL video file so you can see slides, code on screen or "
    "diagrams; it never takes a URL and never downloads from YouTube. mode=scene (default) "
    "keeps a frame at every scene change (`threshold` 0 to 1, default 0.3; lower finds more "
    "changes; the score is brightness-based, so if slides of similar brightness are missed "
    "retry with threshold 0.1-0.15 or use interval mode) and always includes the first "
    "frame: use it for slides and screencasts. "
    "mode=interval takes one frame every `interval_s` seconds (default 30): use it for talking "
    "heads. At most `max_frames` frames (default 20, max 100) are kept, evenly spread, each "
    "scaled to `max_width` px on its longest side. Every frame has a time in seconds and a "
    "`timestamp` (mm:ss). Frames are JPEG files that stay on disk under the cache directory "
    "(`frames_dir`); a repeat call with the same file and settings reuses them. `ocr=true` "
    "adds the text found in each frame (`ocr_text`); it needs the optional `vision` extra "
    "(Apple Vision on macOS, which accepts `ocr_languages` such as ['tr-TR','en-US']; "
    "rapidocr elsewhere, which ignores them). `include_images` (0 to 10, default 0) attaches "
    "that many evenly spread frames as ~512 px images to the result so you can look at them; "
    "each image costs context tokens, so keep it small and prefer ocr text and the file paths. "
    "Needs ffmpeg and ffprobe (DEPENDENCY_MISSING says how to install them). Supported files: "
    + ", ".join(e.lstrip(".") for e in frames.VIDEO_EXTENSIONS)
    + "."
)
_THUMB_WIDTH = 512


class FrameItem(BaseModel):
    index: int
    time_s: float
    timestamp: str = Field(description="mm:ss, or h:mm:ss from one hour on.")
    path: str = Field(description="JPEG file on disk.")
    ocr_text: str | None = Field(description="Null when ocr was not requested.")


class FramesResult(BaseModel):
    file: str
    duration_s: float
    mode: str
    frames: list[FrameItem]
    frames_dir: str
    cached: bool = Field(description="True when the frames were reused from disk.")
    elapsed_s: float
    notes: list[str]


_CLIPS_DESCRIPTION = (
    "Cut clips out of a LOCAL video file with ffmpeg (re-encoded, so cuts are frame-accurate). "
    "It only accepts local files, never URLs, and never downloads from YouTube; use it for "
    "the user's own content or content they have the rights to. To choose clips, run "
    "`get_moment_signals` on the YouTube video and follow the shorts_plan prompt. `clips` is "
    "a list of 1 to 20 items {start, end, label} in seconds on the source timeline; each clip "
    "must be 1 to 180 s long and inside the video (overlaps are fine). `vertical=true` "
    "center-crops to 9:16 and scales to 1080x1920. `subtitles_path` is an optional local "
    ".srt that covers the FULL source timeline (for example `transcribe_local` with "
    "format=srt, or `export_subtitles`); cues are shifted per clip and burned in, which "
    "needs an ffmpeg built with libass (otherwise DEPENDENCY_MISSING). Files are written as "
    "`<NN>_<label slug>.mp4` into `output_dir` (default: `<source name>_clips/` next to the "
    "source); existing files are never replaced unless `overwrite=true`. Long videos or many "
    "clips can take minutes. Supported files: "
    + ", ".join(e.lstrip(".") for e in frames.VIDEO_EXTENSIONS)
    + "."
)


class ClipRequest(BaseModel):
    start: float = Field(description="Start on the source timeline, in seconds.")
    end: float = Field(description="End on the source timeline, in seconds.")
    label: str = Field(description="Short name; becomes part of the file name.")


class ClipItem(BaseModel):
    index: int
    label: str
    start: float
    end: float
    duration_s: float
    path: str
    size_bytes: int


class CutClipsResult(BaseModel):
    source: str
    output_dir: str
    clips: list[ClipItem]
    elapsed_s: float
    notes: list[str]


_DOWNLOAD_DESCRIPTION = (
    "Download the audio (default) or video of ONE YouTube video to a local file so that "
    "`transcribe_local`, `extract_frames` and `cut_clips` can work on it. OFF unless the "
    "server was started with ALLOW_MEDIA_DOWNLOAD=true, because downloading YouTube media may "
    "violate YouTube's Terms of Service. Use it only for content the user owns or has "
    "permission to download: ask the user to confirm that, and only then pass "
    "rights_confirmed=true. It refuses private, age-restricted, members-only or paid, live "
    "and DRM-protected videos and never uses cookies or logins. Needs the optional `download` "
    "extra (yt-dlp; DEPENDENCY_MISSING says how to install it). `kind` is audio (best audio, "
    "native container) or video (up to 1080p). Files are saved as `<video_id>.audio.<ext>` "
    "(audio) or `<video_id>.<ext>` (video; `<video_id>.video.<ext>` if an older audio file "
    "has that name) in `output_dir` (default `<cache dir>/media`); a "
    "complete earlier download of the same kind is returned without downloading again "
    "(cached=true). `max_duration_s` (default 14400, max 21600) rejects "
    "longer videos; files over 4 GB are not downloaded. Long videos can take minutes."
)
_DOWNLOAD_NOTE = "For personal use of content you have rights to; see YouTube's Terms of Service."


class DownloadResult(BaseModel):
    video_id: str
    kind: str
    path: str
    title: str
    duration_s: float
    size_bytes: int
    cached: bool = Field(description="True when the file already existed and was reused.")
    notes: list[str]


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(
        name="transcribe_local",
        description=_DESCRIPTION,
        # open_world: the first run downloads Whisper model weights from Hugging Face.
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def transcribe_local(
        path: Annotated[str, Field(description="Path of a local audio/video file; `~` allowed.")],
        language: Annotated[
            str | None, Field(description="ISO language code, e.g. 'en'. Default: auto-detect.")
        ] = None,
        model: Annotated[
            Literal["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"],
            Field(description="Whisper model size: bigger is slower and more accurate."),
        ] = "small",
        engine: Annotated[
            Literal["auto", "mlx", "faster"],
            Field(description="auto (default): mlx on Apple Silicon, else faster; or force one."),
        ] = "auto",
        format: Annotated[
            Literal["text", "segments", "srt", "vtt"],
            Field(description="Output format: text (default), segments, srt or vtt."),
        ] = "text",
        timestamps: Annotated[
            bool, Field(description="For format=text: prefix each line with [mm:ss]. Default true.")
        ] = True,
        cursor: Annotated[
            str | None,
            Field(
                description="`next_cursor` of the previous page, with the same other arguments. "
                "Default: first page."
            ),
        ] = None,
    ) -> LocalTranscriptPage:
        started = time.monotonic()
        file = _validate_path(path)
        if language:
            _check_language(language)
        key = (whisper.file_key(file), model, language or "")
        hit = _cached_transcript(deps, key)
        cached = hit is not None
        if hit is None:
            result = await whisper.transcribe_file(
                file, model=model, language=language, engine=engine
            )
            payload = {
                "segments": [s.model_dump() for s in result.segments],
                "language": result.language,
                "engine": result.engine,
            }
            put_cached(deps.db, "local_transcripts", key, payload, now=time.time())
            hit = result.segments, result.language, result.engine
        segments, found_language, found_engine = hit
        page = formats.render_page(segments, format, timestamps=timestamps, cursor=cursor)
        detected = found_language or (language or "")
        meta = TranscriptMeta(
            video_id=f"local:{key[0][:11]}",
            language=detected,
            language_name=detected,
            kind="asr-local",
            is_translation=False,
            source="whisper",
            fetched_at=int(time.time()),
        )
        return LocalTranscriptPage(
            meta=meta,
            content=page.content,
            segments=page.segments,
            next_cursor=page.next_cursor,
            cached=cached,
            total_segments=page.total_segments,
            engine=found_engine,
            model=model,
            duration_s=segments[-1].end if segments else 0.0,
            elapsed_s=round(time.monotonic() - started, 3),
        )

    @server.tool(
        name="extract_frames",
        description=_FRAMES_DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    async def extract_frames(
        path: Annotated[
            str, Field(description="Path of a local video file (not a URL); `~` allowed.")
        ],
        mode: Annotated[
            Literal["scene", "interval"],
            Field(description="scene: frame at each scene change; interval: every interval_s."),
        ] = "scene",
        threshold: Annotated[
            float,
            Field(
                gt=0,
                le=1,
                description="Scene mode: change score above 0 up to 1; lower finds more changes. "
                "Default 0.3.",
            ),
        ] = 0.3,
        interval_s: Annotated[
            float,
            Field(
                ge=1, description="Interval mode: seconds between frames, at least 1. Default 30."
            ),
        ] = 30.0,
        max_frames: Annotated[
            int,
            Field(
                ge=1, le=100, description="Max frames kept, evenly spread, 1 to 100. Default 20."
            ),
        ] = 20,
        max_width: Annotated[
            int,
            Field(
                ge=160,
                le=4096,
                description="Longest side of each frame in px, 160 to 4096. Default 1280.",
            ),
        ] = 1280,
        ocr: Annotated[
            bool,
            Field(description="Run OCR on every frame (needs the `vision` extra). Default false."),
        ] = False,
        ocr_languages: Annotated[
            list[str] | None,
            Field(
                description="Apple Vision OCR languages, e.g. ['tr-TR','en-US']; ignored by "
                "rapidocr. Default: engine default."
            ),
        ] = None,
        include_images: Annotated[
            int,
            Field(
                ge=0,
                le=10,
                description="Attach this many ~512 px frames to the result, 0 to 10. Default 0.",
            ),
        ] = 0,
    ) -> Annotated[CallToolResult, FramesResult]:
        started = time.monotonic()
        if not math.isfinite(interval_s):
            raise YTSMError(
                ErrorCode.INVALID_ARGUMENT,
                "`interval_s` must be a finite number of seconds.",
                "Pass at least 1, for example 30.",
            )
        file = _validate_path(path, frames.VIDEO_EXTENSIONS)
        frames.require_tools()
        if ocr:
            ocr_engine.pick_engine()
        found = await asyncio.to_thread(
            frames.extract,
            file,
            mode=mode,
            threshold=threshold,
            interval_s=interval_s,
            max_frames=max_frames,
            max_width=max_width,
            cache_dir=Path(deps.settings.cache_dir),
        )
        notes: list[str] = []
        texts: list[str | None] = [None] * len(found.frames)
        if ocr:
            for i, fr in enumerate(found.frames):
                outcome = await asyncio.to_thread(ocr_engine.ocr_image, fr.path, ocr_languages)
                texts[i] = outcome.text
                if outcome.note and outcome.note not in notes:
                    notes.append(outcome.note)
        result = FramesResult(
            file=str(file),
            duration_s=found.duration_s,
            mode=mode,
            frames=[
                FrameItem(
                    index=fr.index,
                    time_s=fr.time_s,
                    timestamp=formats.clock(fr.time_s),
                    path=str(fr.path),
                    ocr_text=texts[i],
                )
                for i, fr in enumerate(found.frames)
            ],
            frames_dir=str(found.dir),
            cached=found.cached,
            elapsed_s=round(time.monotonic() - started, 3),
            notes=notes,
        )
        content: list[TextContent | ImageContent] = [
            TextContent(type="text", text=result.model_dump_json())
        ]
        count = min(include_images, len(found.frames))
        for i in frames.select_evenly(list(range(len(found.frames))), count) if count else []:
            thumb = await asyncio.to_thread(
                frames.make_thumbnail, found.frames[i].path, width=_THUMB_WIDTH
            )
            content.append(Image(path=thumb, format="jpeg").to_image_content())
        return CallToolResult(content=content, structured_content=result.model_dump(mode="json"))

    @server.tool(
        name="cut_clips",
        description=_CLIPS_DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    async def cut_clips(
        path: Annotated[
            str, Field(description="Path of a local video file (not a URL); `~` allowed.")
        ],
        clips: Annotated[
            list[ClipRequest],
            Field(
                description="1 to 20 clips: {start, end, label}; start/end in seconds, each clip "
                "1 to 180 s long."
            ),
        ],
        vertical: Annotated[
            bool, Field(description="Center-crop to 9:16 and scale to 1080x1920. Default false.")
        ] = False,
        subtitles_path: Annotated[
            str | None,
            Field(
                description="Local .srt covering the full source timeline, burned into the clips. "
                "Default: none."
            ),
        ] = None,
        output_dir: Annotated[
            str | None,
            Field(description="Folder for the clips. Default: `<name>_clips/` next to the source."),
        ] = None,
        overwrite: Annotated[
            bool,
            Field(description="Replace existing clip files instead of failing. Default false."),
        ] = False,
    ) -> CutClipsResult:
        file = _validate_path(path, frames.VIDEO_EXTENSIONS)
        srt = _validate_path(subtitles_path, (".srt",)) if subtitles_path else None
        specs = [clip_engine.ClipSpec(c.start, c.end, c.label) for c in clips]
        clip_engine.validate_clips(specs)
        out_dir = files.user_path(output_dir) if output_dir else None
        result = await asyncio.to_thread(
            clip_engine.cut,
            file,
            specs,
            vertical=vertical,
            subtitles=srt,
            output_dir=out_dir,
            overwrite=overwrite,
        )
        return CutClipsResult(
            source=str(file),
            output_dir=str(result.output_dir),
            clips=[
                ClipItem(
                    index=c.index,
                    label=c.label,
                    start=c.start,
                    end=c.end,
                    duration_s=c.duration_s,
                    path=str(c.path),
                    size_bytes=c.size_bytes,
                )
                for c in result.clips
            ],
            elapsed_s=result.elapsed_s,
            notes=result.notes,
        )

    @server.tool(
        name="download_media",
        description=_DOWNLOAD_DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def download_media(
        video: Annotated[
            str,
            Field(description="YouTube video URL or 11-character video ID."),
        ],
        kind: Annotated[
            Literal["audio", "video"],
            Field(description="audio (default): best audio; video: up to 1080p."),
        ] = "audio",
        rights_confirmed: Annotated[
            bool,
            Field(description="Set true only after the user confirmed they have the rights."),
        ] = False,
        output_dir: Annotated[
            str | None, Field(description="Folder for the file; default `<cache dir>/media`.")
        ] = None,
        max_duration_s: Annotated[
            int,
            Field(
                ge=1,
                le=21600,
                description="Refuse videos longer than this many seconds (1-21600). Default 14400.",
            ),
        ] = 14400,
    ) -> DownloadResult:
        require_media_download(deps.settings)
        if not rights_confirmed:
            raise YTSMError(
                ErrorCode.CONFIRMATION_REQUIRED,
                "Downloading needs the user's confirmation of their rights to the video.",
                "Confirm with the user that they own this video or have permission to "
                "download it, then repeat the call with rights_confirmed=true.",
            )
        video_id = parse_video_id(video)
        target = (
            files.user_path(output_dir) if output_dir else Path(deps.settings.cache_dir) / "media"
        )
        result = await asyncio.to_thread(
            download_engine.fetch,
            video_id,
            kind,
            target,
            max_duration_s,
            deps.settings.proxy_url,
        )
        return DownloadResult(
            video_id=result.video_id,
            kind=result.kind,
            path=str(result.path),
            title=result.title,
            duration_s=result.duration_s,
            size_bytes=result.size_bytes,
            cached=result.cached,
            notes=[
                _DOWNLOAD_NOTE,
                "Next: pass `path` to transcribe_local (speech to text), extract_frames "
                "(slides and key frames; video only) or cut_clips (video only).",
            ],
        )
