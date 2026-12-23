"""Data API calls for channels, playlist items, search and video details (raw JSON in/out)."""

from __future__ import annotations

from typing import Any

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import ChannelLookup
from youtube_super_mcp.sources.data_api import get_json, items_of

CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
PLAYLIST_ITEMS_URL = "https://www.googleapis.com/youtube/v3/playlistItems"
SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

PAGE_SIZE = 50
_LOOKUP_PARAM = {"id": "id", "handle": "forHandle", "user": "forUsername"}


async def fetch_channel_item(deps: Deps, lookup: ChannelLookup) -> dict[str, Any]:
    """The raw `channels.list` item for `lookup`, or NOT_FOUND when Google returns none."""
    params = {
        "part": "snippet,statistics,contentDetails",
        _LOOKUP_PARAM[lookup.kind]: lookup.value,
    }
    body = await get_json(
        deps, "channels.list", CHANNELS_URL, params, subject=f"channel {lookup.value}"
    )
    items = items_of(body, f"channel {lookup.value}")
    if not items:
        raise YTSMError(
            ErrorCode.NOT_FOUND,
            f"No YouTube channel found for {lookup.kind} {lookup.value!r}.",
            "Check the spelling, or pass the channel ID (UC...) from the channel page "
            "(About > Share channel > Copy channel ID).",
        )
    return items[0]


async def fetch_playlist_page(
    deps: Deps, playlist_id: str, page_token: str | None
) -> dict[str, Any]:
    """One `playlistItems.list` page (50 items) with `items` and optional `nextPageToken`."""
    params: dict[str, Any] = {
        "part": "snippet,contentDetails",
        "playlistId": playlist_id,
        "maxResults": PAGE_SIZE,
    }
    if page_token:
        params["pageToken"] = page_token
    body = await get_json(
        deps,
        "playlistItems.list",
        PLAYLIST_ITEMS_URL,
        params,
        subject=f"playlist {playlist_id}",
        reasons={
            "playlistNotFound": lambda: YTSMError(
                ErrorCode.NOT_FOUND,
                f"Playlist {playlist_id} does not exist or is private.",
                "Check the playlist ID or URL; private playlists cannot be read with an API key.",
            )
        },
    )
    items_of(body, f"playlist {playlist_id}")
    return body


async def search_videos_page(
    deps: Deps,
    query: str,
    *,
    order: str = "relevance",
    published_after: str | None = None,
    published_before: str | None = None,
    region_code: str | None = None,
    relevance_language: str | None = None,
    page_token: str | None = None,
) -> dict[str, Any]:
    """One `search.list` page of videos. Uses the 100 calls/day search bucket."""
    params: dict[str, Any] = {
        "part": "snippet",
        "type": "video",
        "maxResults": PAGE_SIZE,
        "q": query,
        "order": order,
    }
    optional = {
        "publishedAfter": published_after,
        "publishedBefore": published_before,
        "regionCode": region_code,
        "relevanceLanguage": relevance_language,
        "pageToken": page_token,
    }
    params.update({k: v for k, v in optional.items() if v})
    body = await get_json(deps, "search.list", SEARCH_URL, params, subject="a search")
    items_of(body, "a search")
    return body


async def fetch_video_details(deps: Deps, video_ids: list[str]) -> dict[str, dict[str, Any]]:
    """`videos.list` (contentDetails, statistics) in batches of 50 ids, keyed by video id."""
    found: dict[str, dict[str, Any]] = {}
    for start in range(0, len(video_ids), PAGE_SIZE):
        batch = video_ids[start : start + PAGE_SIZE]
        params = {"part": "contentDetails,statistics", "id": ",".join(batch)}
        body = await get_json(
            deps, "videos.list", VIDEOS_URL, params, subject=f"{len(batch)} videos"
        )
        for item in items_of(body, f"{len(batch)} videos"):
            found[str(item["id"])] = item
    return found
