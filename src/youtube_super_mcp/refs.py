"""Video reference parsing and link building."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import SplitResult, parse_qs, unquote, urlsplit

from youtube_super_mcp.errors import ErrorCode, YTSMError

_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
_SHORT_HOST = "youtu.be"
_PATH_PREFIXES = ("shorts", "live", "embed")

_HINT = (
    "Accepted forms: https://www.youtube.com/watch?v=ID, https://youtu.be/ID, "
    "youtube.com/shorts/ID, /live/ID, /embed/ID (also m. and music. hosts, extra params "
    "like &t= or &list= are fine), or the bare 11-character video ID."
)


def shown(value: str) -> str:
    """A caller's value as an error message may repeat it: short and printable."""
    short = value if len(value) <= 80 else value[:77] + "..."
    return short.encode("utf-8", "backslashreplace").decode()


def _invalid(ref: str) -> YTSMError:
    return YTSMError(
        ErrorCode.INVALID_VIDEO_REF,
        f"Could not find a YouTube video ID in {shown(ref)!r}.",
        _HINT,
    )


def _valid_id(candidate: str | None) -> str | None:
    if candidate is not None and _ID.fullmatch(candidate):
        return candidate
    return None


def _split(text: str) -> SplitResult:
    """`urlsplit` of a URL with or without a scheme; a malformed one has no host."""
    try:
        return urlsplit(text if "://" in text else f"https://{text}")
    except ValueError:  # e.g. an unbalanced "[" in the host
        return urlsplit("")


def parse_video_id(ref: str) -> str:
    """Extract the 11-character video ID from a URL or bare ID, or raise INVALID_VIDEO_REF."""
    text = ref.strip()
    if _ID.fullmatch(text):
        return text
    if not text or any(c.isspace() for c in text):
        raise _invalid(ref)

    parts = _split(text)
    host = (parts.hostname or "").lower()
    segments = [s for s in parts.path.split("/") if s]
    found: str | None = None

    if host == _SHORT_HOST:
        found = _valid_id(segments[0]) if segments else None
    elif host in _HOSTS:
        if segments and segments[0] == "watch":
            values = parse_qs(parts.query).get("v", [])
            found = _valid_id(values[0]) if values else None
        elif len(segments) >= 2 and segments[0] in _PATH_PREFIXES:
            found = _valid_id(segments[1])

    if found is None:
        raise _invalid(ref)
    return found


def video_link(video_id: str, seconds: float | None = None) -> str:
    """Watch URL, optionally deep-linked to integer (floored) seconds."""
    base = f"https://www.youtube.com/watch?v={video_id}"
    if seconds is None:
        return base
    return f"{base}&t={int(seconds)}s"


# --- channels and playlists -------------------------------------------------------------

_CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
_HANDLE = re.compile(r"@[A-Za-z0-9._-]{1,100}")
_USER_NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")
_PLAYLIST_ID = re.compile(r"(?:PL|UU|OL|FL|LL|RD)[A-Za-z0-9_-]{8,}")

_CHANNEL_HINT = (
    "Accepted forms: the channel ID (UC + 22 characters), youtube.com/channel/UC..., an "
    "@handle or youtube.com/@handle, or youtube.com/user/NAME."
)
_PLAYLIST_HINT = (
    "Accepted forms: a playlist ID (PL..., UU..., OL..., FL..., LL..., RD...) or any "
    "YouTube URL with a list= parameter, e.g. https://www.youtube.com/playlist?list=PL..."
)


@dataclass(frozen=True)
class ChannelLookup:
    """How to look a channel up: `kind` is "id", "handle" (lower-cased, with @) or "user"."""

    kind: str
    value: str

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.value}"


def _bad_channel(ref: str) -> YTSMError:
    return YTSMError(
        ErrorCode.INVALID_ARGUMENT,
        f"Could not recognize a YouTube channel in {shown(ref)!r}.",
        _CHANNEL_HINT,
    )


def parse_channel_ref(ref: str) -> ChannelLookup:
    """Channel ID, @handle, /channel/ID or /user/NAME URL -> a lookup. /c/ and legacy custom
    URLs raise NOT_FOUND (the API cannot resolve them; search is deliberately not used)."""
    text = ref.strip()
    if _CHANNEL_ID.fullmatch(text):
        return ChannelLookup("id", text)
    if _HANDLE.fullmatch(text):
        return ChannelLookup("handle", text.lower())
    if not text or any(c.isspace() for c in text):
        raise _bad_channel(ref)

    parts = _split(text)
    if (parts.hostname or "").lower() not in _HOSTS:
        raise _bad_channel(ref)
    segments = [unquote(s) for s in parts.path.split("/") if s]
    if not segments:
        raise _bad_channel(ref)
    first = segments[0]
    if _HANDLE.fullmatch(first):
        return ChannelLookup("handle", first.lower())
    if first == "channel" and len(segments) >= 2 and _CHANNEL_ID.fullmatch(segments[1]):
        return ChannelLookup("id", segments[1])
    if first == "user" and len(segments) >= 2 and _USER_NAME.fullmatch(segments[1]):
        return ChannelLookup("user", segments[1])
    if first in ("c", "channel", "user") or len(segments) == 1:
        raise YTSMError(
            ErrorCode.NOT_FOUND,
            f"The channel URL {shown(ref)!r} uses a custom name the API cannot resolve.",
            "The API cannot resolve /c/ custom URLs; pass the @handle or the channel ID "
            "(UC...) from the channel page.",
        )
    raise _bad_channel(ref)


def parse_playlist_id(ref: str) -> str:
    """Playlist ID from a bare ID or the `list=` parameter of a YouTube URL."""
    text = ref.strip()
    if _PLAYLIST_ID.fullmatch(text):
        return text
    if "/" in text or "?" in text:
        parts = _split(text)
        if (parts.hostname or "").lower() in _HOSTS | {_SHORT_HOST}:
            for value in parse_qs(parts.query).get("list", []):
                if _PLAYLIST_ID.fullmatch(value):
                    return value
    raise YTSMError(
        ErrorCode.INVALID_ARGUMENT,
        f"Could not find a YouTube playlist ID in {shown(ref)!r}.",
        _PLAYLIST_HINT,
    )
