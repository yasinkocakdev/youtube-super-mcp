"""What the tools share at the file boundary: user paths, safe writes, ffmpeg input limits."""

from __future__ import annotations

import errno
import os
import secrets
from contextlib import suppress
from pathlib import Path

from youtube_super_mcp.errors import ErrorCode, YTSMError

# Local files only, and only real media containers: a playlist (concat, HLS, DASH, SDP) named
# like a video would otherwise make ffmpeg read other files.
_MEDIA_FORMATS = (
    "mov,mp4,matroska,webm,avi,mp3,wav,w64,flac,ogg,aac,mpegts,mpeg,flv,asf,"
    "aiff,caf,ac3,eac3,wv,tta,au,amr"
)
MEDIA_INPUT = ("-protocol_whitelist", "file", "-format_whitelist", _MEDIA_FORMATS)
IMAGE_INPUT = ("-protocol_whitelist", "file", "-format_whitelist", "image2,jpeg_pipe")
_SHOWN_CHARS = 1000


def shown(value: object) -> str:
    """`value` as text for a message, with the middle of a huge one cut out."""
    text = str(value)
    if len(text) <= _SHOWN_CHARS:
        return text
    return f"{text[: _SHOWN_CHARS // 2]}...{text[-_SHOWN_CHARS // 2 :]}"


def user_path(raw: str) -> Path:
    """The absolute form of a path typed by the user (`~` expanded, links kept).

    Absolute, so that ffmpeg never reads a name as an option ("-x.mp4") or protocol ("a:b").
    """
    try:
        if "\x00" in raw:
            raise ValueError("the path contains a NUL byte")
        return Path(raw).expanduser().absolute()
    except (OSError, ValueError, RuntimeError) as exc:  # RuntimeError: unknown `~user`
        raise fs_error(exc, raw, "use the path") from None


def fs_error(exc: Exception, path: Path | str, action: str) -> YTSMError:
    """A file-system failure as a user-facing error that names the path and the reason."""
    hint = "Check the path and its permissions, or choose another file or folder."
    reason = (exc.strerror if isinstance(exc, OSError) else None) or str(exc)
    if isinstance(exc, UnicodeDecodeError):
        reason = "the file is not valid UTF-8"
        hint = "Save it as UTF-8 or choose another file."
    return YTSMError(
        ErrorCode.INVALID_ARGUMENT, f"Cannot {action} {shown(path)!r}: {shown(reason)}.", hint
    )


def input_refused(stderr: str) -> YTSMError | None:
    """The error for an input that ffmpeg rejected because of the limits above, else None."""
    if "not on whitelist" not in stderr:
        return None
    return YTSMError(
        ErrorCode.INVALID_ARGUMENT,
        "This file is not a supported media format (playlists are refused).",
        "Pass a real video or audio file, not a playlist or a renamed text file.",
    )


def temp_sibling(target: Path) -> Path:
    """An unused short name next to `target` with its extension (ffmpeg picks formats by it)."""
    return target.with_name(f".ytsm-{secrets.token_hex(8)}{target.suffix}")


def commit(temp: Path, target: Path, *, overwrite: bool) -> None:
    """Give a finished temp file its real name; the caller then calls `discard(temp)`.

    Without `overwrite` a file that appeared meanwhile is kept and FileExistsError is raised.
    """
    if not overwrite:
        try:
            os.link(temp, target)  # unlike a rename, fails when the name is taken
            return
        except FileExistsError:
            raise
        except OSError:  # no hard links on this file system (exFAT, some network shares)
            if os.path.lexists(target):
                raise FileExistsError(errno.EEXIST, "File exists", str(target)) from None
    os.replace(temp, target)


def discard(temp: Path) -> None:
    """Remove a temp file if it is still there, without hiding the error that led here."""
    with suppress(OSError):
        temp.unlink()
