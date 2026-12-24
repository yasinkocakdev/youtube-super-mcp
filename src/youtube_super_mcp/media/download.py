"""Gated media download through yt-dlp (optional `download` extra, lazily imported).

Legal posture: downloading YouTube media may violate YouTube's Terms of Service, so the tool
is off unless ALLOW_MEDIA_DOWNLOAD=true and only for content the user has rights to. This
module never uses cookies or logins, never touches DRM-protected, age-restricted, private,
members-only or live content, and never hands the user's raw string to yt-dlp: it builds the
canonical watch URL from the parsed 11-character video ID.

Availability policy: `availability` must be "public" or "unlisted". When yt-dlp reports no
availability at all we allow the video, but only because every other check (age limit, live
status, duration, DRM) still has to pass; any other value is refused.
"""

from __future__ import annotations

import importlib
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import files

Kind = Literal["audio", "video"]

MAX_FILESIZE = 4 * 1024**3
_ALLOWED_AVAILABILITY = {"public", "unlisted"}
_BLOCKED_LIVE_STATUS = {"is_live", "is_upcoming", "post_live"}
_FORMATS: dict[str, str] = {
    "audio": "bestaudio/best",
    "video": "bv*[height<=1080]+ba/b[height<=1080]",
}
# A finished download is exactly `<id><stem>.<ext>`; `.fNNN.`, `.part`, subtitle and image
# files never match. Audio is saved as `<id>.audio.<ext>`, so a plain `<id>.webm` or `.mp4` is
# video; older versions saved audio as `<id>.<ext>`, reused when the extension is audio only.
_AUDIO_ONLY = ("m4a", "mp3", "opus", "ogg", "aac", "wav", "flac")
_CONTAINERS = ("webm", "mp4", "mkv", "mov", "m4v", "flv", "avi", "3gp")
_STEMS = {"audio": ".audio", "video": ""}
# Used when the plain name is taken by audio that 0.2.0 saved there, which is left alone.
_VIDEO_STEM = ".video"
_CACHED: dict[str, tuple[str, ...]] = {
    "audio": tuple(f".audio.{e}" for e in _AUDIO_ONLY + _CONTAINERS)
    + tuple(f".{e}" for e in _AUDIO_ONLY),
    "video": tuple(f".video.{e}" for e in _CONTAINERS) + tuple(f".{e}" for e in _CONTAINERS),
}

_HINT_INSTALL = (
    "Install the optional download extra: from a clone run `uv sync --extra download`; with "
    "uvx run `uvx --with 'youtube-super-mcp[download]' youtube-super-mcp`."
)


@dataclass
class DownloadResult:
    video_id: str
    kind: str
    path: Path
    title: str
    duration_s: float
    size_bytes: int
    cached: bool


def canonical_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def import_yt_dlp() -> Any:
    try:
        return importlib.import_module("yt_dlp")
    except ImportError as exc:
        raise YTSMError(
            ErrorCode.DEPENDENCY_MISSING,
            "download_media needs the yt-dlp package, which is not installed.",
            _HINT_INSTALL,
        ) from exc


def build_options(
    kind: str,
    video_id: str,
    output_dir: Path,
    stem: str | None = None,
    proxy_url: str | None = None,
) -> dict[str, Any]:
    """yt-dlp options: single video, no cookies, no login, no post-processing."""
    proxy = {"proxy": proxy_url} if proxy_url else {}
    return {
        **proxy,
        "noplaylist": True,
        "allow_unplayable_formats": False,
        "format": _FORMATS[kind],
        "outtmpl": str(output_dir).replace("%", "%%")
        + f"/{video_id}{_STEMS[kind] if stem is None else stem}.%(ext)s",
        "max_filesize": MAX_FILESIZE,
        "overwrites": False,
        "quiet": True,
        "no_warnings": True,
    }


def _unavailable(message: str, hint: str) -> YTSMError:
    return YTSMError(ErrorCode.VIDEO_UNAVAILABLE, message, hint)


def check_allowed(info: dict[str, Any], kind: str, max_duration_s: int) -> None:
    """Refuse restricted, live, too long or DRM-protected videos (no workarounds offered)."""
    age = info.get("age_limit") or 0
    if age > 0:
        raise _unavailable(
            f"The video is age-restricted (age limit {age}).",
            "download_media never bypasses age restrictions; use content you can freely access.",
        )
    availability = info.get("availability")
    if availability is not None and availability not in _ALLOWED_AVAILABILITY:
        raise _unavailable(
            f"The video is not public (availability: {availability}).",
            "download_media only handles public or unlisted videos and never uses logins "
            "or cookies, so private, members-only and paid videos are refused.",
        )
    if info.get("live_status") in _BLOCKED_LIVE_STATUS or info.get("is_live"):
        raise _unavailable(
            "The video is live, upcoming or still being processed after a live stream.",
            "Wait until the stream has ended and been processed, then try again.",
        )
    duration = info.get("duration")
    if duration is not None and duration > max_duration_s:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"The video is {duration:.0f} s long, over max_duration_s={max_duration_s}.",
            "Raise max_duration_s (at most 21600) or pick a shorter video.",
        )
    wanted = "acodec" if kind == "audio" else "vcodec"
    for fmt in info.get("formats") or []:
        if fmt.get(wanted) not in (None, "none") and fmt.get("has_drm"):
            raise _unavailable(
                "The video has DRM-protected formats.",
                "download_media never circumvents DRM.",
            )


def _is_audio_only(path: Path) -> bool:
    """True when ffprobe reads the file and finds no video stream besides cover art.

    False when it cannot tell (no ffprobe, unreadable file): the file then counts as video.
    """
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return False
    cmd = [
        ffprobe, "-v", "error", *files.MEDIA_INPUT,
        "-show_entries", "stream=codec_type:stream_disposition=attached_pic",
        "-of", "json", str(path.absolute()),
    ]  # fmt: skip
    try:
        proc = subprocess.run(  # noqa: S603 - argv list, shell is never used
            cmd, capture_output=True, text=True, errors="replace", timeout=30.0, check=False,
            stdin=subprocess.DEVNULL,
        )  # fmt: skip
        streams = json.loads(proc.stdout)["streams"] if proc.returncode == 0 else []
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError):
        return False
    return bool(streams) and not any(
        s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        for s in streams
    )


def _find_existing(output_dir: Path, video_id: str, kind: str) -> tuple[Path | None, str]:
    """A reusable earlier download, and the name stem a new one should get."""
    stem = _STEMS[kind]
    try:
        for ending in _CACHED[kind]:
            candidate = output_dir / f"{video_id}{ending}"
            if not candidate.is_file():
                continue
            plain = ending.count(".") == 1
            if kind == "video" and plain and _is_audio_only(candidate):
                stem = _VIDEO_STEM
                continue
            return candidate, stem
    except OSError as exc:
        raise files.fs_error(exc, output_dir, "read") from None
    return None, stem


def _hide_proxy(text: str, proxy_url: str | None) -> str:
    """`text` without the proxy URL, its credentials or its password."""
    if not proxy_url:
        return text
    userinfo = proxy_url.split("://", 1)[-1].rpartition("@")[0]
    password = userinfo.partition(":")[2]
    plain = unquote(password)
    for secret in (proxy_url, userinfo, password, plain, quote(plain, safe=""), quote(plain)):
        if secret:  # case is ignored because "%2f" and "%2F" are the same
            text = re.sub(re.escape(secret), "***", text, flags=re.IGNORECASE)
    return text


def _upstream(exc: Exception, proxy_url: str | None = None) -> YTSMError:
    return YTSMError(
        ErrorCode.UPSTREAM_ERROR,
        f"yt-dlp failed: {_hide_proxy(str(exc), proxy_url)[:300]}",  # hide, then cut
        "The video may be unavailable or YouTube changed; try `uv sync --upgrade-package "
        "yt-dlp` or check the video in a browser.",
        retryable=True,
    )


def fetch(
    video_id: str,
    kind: str,
    output_dir: Path,
    max_duration_s: int,
    proxy_url: str | None = None,
) -> DownloadResult:
    """Probe, validate and download one video (blocking; call via `asyncio.to_thread`)."""
    yt_dlp = import_yt_dlp()
    url = canonical_url(video_id)
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError) as exc:
        raise files.fs_error(exc, output_dir, "create the folder") from None
    opts = build_options(kind, video_id, output_dir, proxy_url=proxy_url)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise _upstream(exc, proxy_url) from exc
    if not isinstance(info, dict):
        raise _upstream(RuntimeError("no metadata returned"))
    check_allowed(info, kind, max_duration_s)
    title = str(info.get("title") or video_id)
    duration = float(info.get("duration") or 0)

    existing, stem = _find_existing(output_dir, video_id, kind)
    cached = existing is not None
    if existing is None:
        opts = build_options(kind, video_id, output_dir, stem, proxy_url)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
        except Exception as exc:
            raise _upstream(exc, proxy_url) from exc
        existing, _ = _find_existing(output_dir, video_id, kind)
        if existing is None:
            raise YTSMError(
                ErrorCode.UPSTREAM_ERROR,
                "yt-dlp finished but no file was written.",
                "The file may exceed the 4 GB limit, merging video needs ffmpeg, or no allowed "
                "format exists; try kind='audio'.",
            )
    return DownloadResult(
        video_id=video_id,
        kind=kind,
        path=existing,
        title=title,
        duration_s=duration,
        size_bytes=existing.stat().st_size,
        cached=cached,
    )
