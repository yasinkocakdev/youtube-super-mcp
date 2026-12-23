"""Channel info (cached) and video listing for playlists, channel uploads and search."""

from __future__ import annotations

import base64
import binascii
import contextlib
import json
import time
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from youtube_super_mcp.cache.db import get_cached, put_cached
from youtube_super_mcp.core.chapters import duration_or_none, int_or_none
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import (
    ChannelLookup,
    parse_channel_ref,
    parse_playlist_id,
    shown,
    video_link,
)
from youtube_super_mcp.services.videos import SHORT_MAX_S
from youtube_super_mcp.sources.channels_api import (
    PAGE_SIZE,
    fetch_channel_item,
    fetch_playlist_page,
    fetch_video_details,
    search_videos_page,
)

CHANNEL_TTL_S = 24 * 3600
DEFAULT_LIMIT = 50
MAX_LIMIT = 500
SEARCH_ORDERS = ("relevance", "date", "viewCount", "rating")
_THUMBNAIL_ORDER = ("maxres", "standard", "high", "medium", "default")
_PLACEHOLDER_TITLES = {"deleted video", "private video"}


class ChannelInfo(BaseModel):
    id: str
    title: str | None
    description: str | None
    handle: str | None
    published_at: str | None
    country: str | None
    subscribers: int | None
    video_count: int | None
    view_count: int | None
    uploads_playlist_id: str | None
    thumbnail: str | None
    link: str
    cached: bool


class VideoEntry(BaseModel):
    video_id: str
    title: str | None
    published_at: str | None
    channel_id: str | None
    channel_title: str | None
    position: int | None
    link: str
    duration_s: int | None = None
    views: int | None = None
    is_short: bool | None = None


class VideoListing(BaseModel):
    items: list[VideoEntry]
    next_cursor: str | None
    skipped: int
    quota: dict[str, int]


def _thumbnail(thumbnails: dict[str, Any]) -> str | None:
    for name in _THUMBNAIL_ORDER:
        url = thumbnails.get(name, {}).get("url")
        if url:
            return str(url)
    return None


def _channel_from_item(item: dict[str, Any]) -> ChannelInfo:
    snippet = item.get("snippet", {})
    stats = item.get("statistics", {})
    hidden = bool(stats.get("hiddenSubscriberCount"))
    channel_id = str(item["id"])
    return ChannelInfo(
        id=channel_id,
        title=snippet.get("title"),
        description=snippet.get("description"),
        handle=snippet.get("customUrl"),
        published_at=snippet.get("publishedAt"),
        country=snippet.get("country"),
        subscribers=None if hidden else int_or_none(stats.get("subscriberCount")),
        video_count=int_or_none(stats.get("videoCount")),
        view_count=int_or_none(stats.get("viewCount")),
        uploads_playlist_id=item.get("contentDetails", {})
        .get("relatedPlaylists", {})
        .get("uploads"),
        thumbnail=_thumbnail(snippet.get("thumbnails", {})),
        link=f"https://www.youtube.com/channel/{channel_id}",
        cached=False,
    )


async def get_channel(deps: Deps, ref: str, *, refresh: bool = False) -> ChannelInfo:
    """Channel by ID, @handle or URL; cached 24 h under the lookup key and `id:<UC...>`."""
    lookup = parse_channel_ref(ref)
    now = int(time.time())
    if not refresh:
        payload = get_cached(deps.db, "channels", (lookup.key,), ttl_s=CHANNEL_TTL_S, now=now)
        if payload is not None:
            with contextlib.suppress(ValidationError):  # an unreadable row is a miss
                return ChannelInfo.model_validate(payload).model_copy(update={"cached": True})
    info = _channel_from_item(await fetch_channel_item(deps, lookup))
    dump = info.model_dump()
    for key in {lookup.key, ChannelLookup("id", info.id).key}:
        put_cached(deps.db, "channels", (key,), dump, now=now)
    return info


# --- listing ----------------------------------------------------------------------------


def _bad_arg(message: str, hint: str) -> YTSMError:
    return YTSMError(ErrorCode.INVALID_ARGUMENT, message, hint)


def _encode_cursor(scope: str, token: str | None, offset: int) -> str:
    raw = json.dumps({"s": scope, "t": token, "o": offset}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode_cursor(cursor: str, scope: str) -> tuple[str | None, int]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        token, offset, found = data["t"], int(data["o"]), data["s"]
        # We only hand out offsets inside one page.
        if not (token is None or isinstance(token, str)) or not 0 <= offset < PAGE_SIZE:
            raise ValueError
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError, binascii.Error):
        raise _bad_arg(
            "The cursor is not valid.", "Pass next_cursor exactly as returned by list_videos."
        ) from None
    if found != scope:
        raise _bad_arg(
            "The cursor belongs to a different listing.",
            "Use next_cursor only with the same source and ref that produced it.",
        )
    return token, offset


def _rfc3339(name: str, value: str | None) -> str | None:
    """The form Google accepts; a date or a time without a zone is taken as UTC."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value.strip())
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError):
        raise _bad_arg(
            f"{name} {shown(value)!r} is not an ISO 8601 date or time.",
            "Use e.g. 2026-01-31 or 2026-01-31T12:00:00Z.",
        ) from None


def _skip_reason(item: dict[str, Any]) -> bool:
    snippet = item.get("snippet", {})
    video_id = item.get("contentDetails", {}).get("videoId") or snippet.get("resourceId", {}).get(
        "videoId"
    )
    title = str(snippet.get("title", "")).strip().lower()
    return not video_id or title in _PLACEHOLDER_TITLES


def _playlist_entry(item: dict[str, Any]) -> VideoEntry:
    snippet = item.get("snippet", {})
    details = item.get("contentDetails", {})
    video_id = str(details.get("videoId") or snippet["resourceId"]["videoId"])
    return VideoEntry(
        video_id=video_id,
        title=snippet.get("title"),
        published_at=details.get("videoPublishedAt") or snippet.get("publishedAt"),
        channel_id=snippet.get("videoOwnerChannelId") or snippet.get("channelId"),
        channel_title=snippet.get("videoOwnerChannelTitle") or snippet.get("channelTitle"),
        position=snippet.get("position"),
        link=video_link(video_id),
    )


def _search_entry(item: dict[str, Any]) -> VideoEntry | None:
    video_id = item.get("id", {}).get("videoId")
    if not video_id:
        return None
    snippet = item.get("snippet", {})
    return VideoEntry(
        video_id=video_id,
        title=snippet.get("title"),
        published_at=snippet.get("publishedAt"),
        channel_id=snippet.get("channelId"),
        channel_title=snippet.get("channelTitle"),
        position=None,
        link=video_link(video_id),
    )


def _used(deps: Deps) -> dict[str, int]:
    return {bucket: u["used"] for bucket, u in deps.ledger.usage().items()}


async def list_videos(
    deps: Deps,
    source: str,
    ref: str,
    *,
    limit: int = DEFAULT_LIMIT,
    cursor: str | None = None,
    details: bool = False,
    order: str | None = None,
    published_after: str | None = None,
    published_before: str | None = None,
    region_code: str | None = None,
    relevance_language: str | None = None,
) -> VideoListing:
    """List videos of a playlist, a channel's uploads or a search, up to `limit` (max 500).

    Channel listing reads the uploads playlist (never search). `next_cursor` encodes the
    YouTube page token plus an offset inside that page, so resuming neither skips nor repeats
    items when `limit` is not a multiple of 50.
    """
    if source not in ("playlist", "channel", "search"):
        raise _bad_arg(
            f"Unknown source {shown(source)!r}.", "Use source='playlist', 'channel' or 'search'."
        )
    if not 1 <= limit <= MAX_LIMIT:
        raise _bad_arg(f"limit {limit} is out of range.", f"Use a limit from 1 to {MAX_LIMIT}.")
    search_opts = {
        "order": order,
        "published_after": published_after,
        "published_before": published_before,
        "region_code": region_code,
        "relevance_language": relevance_language,
    }
    if source != "search":
        misused = [name for name, value in search_opts.items() if value]
        if misused:
            raise _bad_arg(
                f"{', '.join(misused)} only apply to source='search'.",
                "Remove these options, or use source='search'.",
            )
    if order is not None and order not in SEARCH_ORDERS:
        raise _bad_arg(
            f"Unknown order {shown(order)!r}.", f"Use one of {', '.join(SEARCH_ORDERS)}."
        )

    published_after = _rfc3339("published_after", published_after)
    published_before = _rfc3339("published_before", published_before)

    before = _used(deps)
    playlist_id = ""
    query = ref.strip()
    if source == "search":
        if not query:
            raise _bad_arg("The search query is empty.", "Pass the search text as ref.")
        scope = f"search:{query}"
    else:
        if source == "playlist":
            playlist_id = parse_playlist_id(ref)
        else:
            channel = await get_channel(deps, ref)
            if not channel.uploads_playlist_id:
                raise YTSMError(
                    ErrorCode.NOT_FOUND,
                    f"Channel {channel.id} has no uploads playlist.",
                    "The channel may have no public videos.",
                )
            playlist_id = channel.uploads_playlist_id
        scope = f"playlist:{playlist_id}"
    token, offset = _decode_cursor(cursor, scope) if cursor else (None, 0)

    items: list[VideoEntry] = []
    skipped = 0
    next_cursor: str | None = None
    while True:
        if source == "search":
            body = await search_videos_page(
                deps,
                query,
                order=order or "relevance",
                published_after=published_after,
                published_before=published_before,
                region_code=region_code,
                relevance_language=relevance_language,
                page_token=token,
            )
        else:
            body = await fetch_playlist_page(deps, playlist_id, token)
        raw = body.get("items") or []
        following = body.get("nextPageToken")
        full = False
        for index in range(offset, len(raw)):
            entry = (
                _search_entry(raw[index])
                if source == "search"
                else (None if _skip_reason(raw[index]) else _playlist_entry(raw[index]))
            )
            if entry is None:
                skipped += 1
                continue
            items.append(entry)
            if len(items) == limit:
                full = True
                if index + 1 < len(raw):
                    next_cursor = _encode_cursor(scope, token, index + 1)
                elif following:
                    next_cursor = _encode_cursor(scope, following, 0)
                break
        if full or not following:
            break
        token, offset = following, 0

    if details and items:
        found = await fetch_video_details(deps, [e.video_id for e in items])
        for entry in items:
            item = found.get(entry.video_id)
            if item is None:
                continue
            entry.duration_s = duration_or_none(item.get("contentDetails", {}).get("duration"))
            if entry.duration_s is not None and entry.duration_s > SHORT_MAX_S:
                entry.is_short = False
            entry.views = int_or_none(item.get("statistics", {}).get("viewCount"))

    after = _used(deps)
    quota = {b: after[b] - before[b] for b in after if after[b] != before[b]}
    return VideoListing(items=items, next_cursor=next_cursor, skipped=skipped, quota=quota)
