"""Video metadata loading (owner: task T2). Other tools depend only on `load_chapters`."""

from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from youtube_super_mcp.cache.db import get_cached, put_cached
from youtube_super_mcp.core.chapters import duration_or_none, int_or_none, parse_chapters
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import Chapter
from youtube_super_mcp.sources.data_api import fetch_video_item
from youtube_super_mcp.sources.oembed import fetch_oembed

VIDEO_TTL_S = 6 * 3600
OEMBED_TTL_S = 3600
SHORT_MAX_S = 180


class ChannelRef(BaseModel):
    id: str | None = None
    title: str | None = None
    url: str | None = None


class VideoInfo(BaseModel):
    """Normalized video metadata. Fields a source cannot provide are None, never invented."""

    video_id: str
    url: str
    title: str | None
    description: str | None
    channel: ChannelRef
    published_at: str | None
    duration_s: int | None
    views: int | None
    likes: int | None
    comments: int | None
    tags: list[str]
    category_id: str | None
    default_language: str | None
    default_audio_language: str | None
    thumbnails: str | None
    chapters: list[Chapter]
    is_short: bool | None
    source: Literal["data_api", "oembed"]
    warnings: list[dict[str, str]]
    cached: bool
    fetched_at: int


_API_KEY_WARNING = {
    "code": ErrorCode.API_KEY_MISSING.value,
    "message": (
        "No YouTube Data API key is configured, so only title, channel and thumbnail are "
        "available (via oEmbed). Views, likes, comments, duration, description, tags, "
        "language and chapters are missing."
    ),
    "hint": (
        "Create a free key in Google Cloud Console, enable 'YouTube Data API v3' and set "
        "the YOUTUBE_API_KEY environment variable. A lookup costs 1 quota unit of "
        "10,000 per day."
    ),
}

_THUMBNAIL_ORDER = ("maxres", "standard", "high", "medium", "default")


def _count(statistics: dict[str, Any], name: str) -> int | None:
    return int_or_none(statistics.get(name))


def _best_thumbnail(thumbnails: dict[str, Any]) -> str | None:
    for name in _THUMBNAIL_ORDER:
        url = thumbnails.get(name, {}).get("url")
        if url:
            return str(url)
    return None


def _is_short(duration_s: int | None, hint: bool | None) -> bool | None:
    if hint:
        return True
    if duration_s is not None and duration_s > SHORT_MAX_S:
        return False
    return None


def _from_api_item(item: dict[str, Any], video_id: str, now: int) -> VideoInfo:
    snippet = item.get("snippet", {})
    statistics = item.get("statistics", {})
    duration_s = duration_or_none(item.get("contentDetails", {}).get("duration"))
    description = snippet.get("description", "")
    channel_id = snippet.get("channelId")
    return VideoInfo(
        video_id=video_id,
        url=f"https://www.youtube.com/watch?v={video_id}",
        title=snippet.get("title"),
        description=description,
        channel=ChannelRef(
            id=channel_id,
            title=snippet.get("channelTitle"),
            url=f"https://www.youtube.com/channel/{channel_id}" if channel_id else None,
        ),
        published_at=snippet.get("publishedAt"),
        duration_s=duration_s,
        views=_count(statistics, "viewCount"),
        likes=_count(statistics, "likeCount"),
        comments=_count(statistics, "commentCount"),
        tags=list(snippet.get("tags", [])),
        category_id=snippet.get("categoryId"),
        default_language=snippet.get("defaultLanguage"),
        default_audio_language=snippet.get("defaultAudioLanguage"),
        thumbnails=_best_thumbnail(snippet.get("thumbnails", {})),
        chapters=parse_chapters(description, duration_s),
        is_short=None,
        source="data_api",
        warnings=[],
        cached=False,
        fetched_at=now,
    )


def _with_hint(info: VideoInfo, hint: bool | None) -> VideoInfo:
    return info.model_copy(update={"is_short": _is_short(info.duration_s, hint)})


def _cached_info(deps: Deps, video_id: str, now: int) -> VideoInfo | None:
    """The usable cached row: Data API for 6 h, oEmbed for 1 h and only while keyless."""
    payload = get_cached(deps.db, "videos", (video_id,), ttl_s=VIDEO_TTL_S, now=now)
    if payload is None:
        return None
    try:
        info = VideoInfo.model_validate(payload)
    except ValidationError:
        return None
    if info.source == "oembed" and (
        deps.settings.youtube_api_key is not None or now - info.fetched_at > OEMBED_TTL_S
    ):
        return None
    return info


async def load_video_info(
    deps: Deps,
    video_id: str,
    *,
    is_short_hint: bool | None = None,
    refresh: bool = False,
) -> VideoInfo:
    """Video metadata from cache, the Data API (needs a key) or oEmbed (no key).

    Data API results are cached for 6 h. oEmbed results are cached for 1 h and ignored once a
    key is set, so adding a key immediately yields full data. A cache hit costs no network
    and no quota.
    """
    now = int(time.time())
    if not refresh:
        hit = _cached_info(deps, video_id, now)
        if hit is not None:
            return _with_hint(hit.model_copy(update={"cached": True}), is_short_hint)

    if deps.settings.youtube_api_key is not None:
        item = await fetch_video_item(deps, video_id)
        info = _from_api_item(item, video_id, now)
        put_cached(deps.db, "videos", (video_id,), info.model_dump(), now=now)
        return _with_hint(info, is_short_hint)

    oembed = await fetch_oembed(deps, video_id)
    info = VideoInfo(
        video_id=video_id,
        url=f"https://www.youtube.com/watch?v={video_id}",
        title=oembed.title,
        description=None,
        channel=ChannelRef(title=oembed.author_name, url=oembed.author_url),
        published_at=None,
        duration_s=None,
        views=None,
        likes=None,
        comments=None,
        tags=[],
        category_id=None,
        default_language=None,
        default_audio_language=None,
        thumbnails=oembed.thumbnail_url,
        chapters=[],
        is_short=None,
        source="oembed",
        warnings=[dict(_API_KEY_WARNING)],
        cached=False,
        fetched_at=now,
    )
    # A keyless refresh must not replace a full row that is still fresh.
    current = _cached_info(deps, video_id, now)
    if current is None or current.source == "oembed":
        put_cached(deps.db, "videos", (video_id,), info.model_dump(), now=now)
    return _with_hint(info, is_short_hint)


class Chapters(list[Chapter]):
    """A chapter list that says why it could not be checked (`unknown`), if so."""

    def __init__(
        self, chapters: list[Chapter] | None = None, *, unknown: str | None = None
    ) -> None:
        super().__init__(chapters or [])
        self.unknown = unknown


async def load_chapters(deps: Deps, video_id: str) -> list[Chapter]:
    """Chapters of `video_id` parsed from its description, from cache when fresh.

    Returns [] when the video has no chapters OR when they cannot be known (no API key,
    quota exhausted, YouTube temporarily failing): callers then fall back to token-based
    chunking. Never raises for those cases. An unavailable video still raises
    VIDEO_UNAVAILABLE. Contract fixed by the lead. After a failed request the empty list is
    a `Chapters` carrying the reason.
    """
    cached = _cached_info(deps, video_id, int(time.time()))
    if cached is not None and cached.source == "data_api":
        return cached.chapters
    if deps.settings.youtube_api_key is None:
        return []
    try:
        info = await load_video_info(deps, video_id)
    except YTSMError as exc:
        if exc.code in (ErrorCode.QUOTA_EXCEEDED, ErrorCode.UPSTREAM_ERROR):
            return Chapters(
                unknown=f"the YouTube Data API request failed ({exc.code.value}: {exc.message})"
            )
        raise
    return info.chapters
