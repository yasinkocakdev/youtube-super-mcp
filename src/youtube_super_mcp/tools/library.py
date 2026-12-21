"""Tools of Phase 4 task A2: `get_channel_info` and `list_videos`."""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import MCPServer

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.services.channels import (
    ChannelInfo,
    VideoListing,
    get_channel,
    list_videos,
)
from youtube_super_mcp.services.library import (
    IndexResult,
    SearchResult,
    index_videos,
    remove_from_library,
    search_library,
)
from youtube_super_mcp.services.transcripts import Prefer

CHANNEL_DESCRIPTION = (
    "Get public info for one YouTube channel: id, title, description, handle, creation date, "
    "country, subscribers (null when the owner hides them), video and view counts, the "
    "uploads playlist id, thumbnail and link. Accepts the channel ID (UC...), an @handle, or a "
    "youtube.com/@handle, /channel/UC... or /user/NAME URL. /c/ custom URLs cannot be resolved "
    "by the API (NOT_FOUND with a hint). Needs a YouTube Data API key (YOUTUBE_API_KEY, else "
    "API_KEY_MISSING). A fresh lookup costs 1 quota unit; results are cached for 24 hours "
    "and cached lookups cost nothing. Set refresh=true to bypass the cache."
)

LIST_DESCRIPTION = (
    "List videos of a playlist, a channel's uploads, or a search. source='playlist': ref is a "
    "playlist ID or any URL with list=. source='channel': ref is a channel ID, @handle or URL; "
    "lists all uploads via the uploads playlist (never uses search). source='search': ref is "
    "the query. Needs a YouTube Data API key (YOUTUBE_API_KEY, else API_KEY_MISSING). Quota: "
    "channel and playlist pages cost 1 quota unit per 50 videos (a channel's first call adds 1 "
    "unit for the channel lookup unless cached); details=true adds 1 quota unit per 50 videos "
    "and fills duration_s, views and is_short (false above 180 s, else null). Search is "
    "expensive: it uses the separate search bucket of only 100 calls per day, one call per "
    "50 results. limit is 1-500 (default 50); when more results exist, next_cursor is returned: "
    "pass it back with the same source and ref to continue without gaps or repeats. Deleted "
    "and private playlist entries are left out and counted in skipped. order, published_after, "
    "published_before (ISO 8601), region_code and relevance_language only apply to "
    "source='search' (INVALID_ARGUMENT otherwise); order is relevance (default), date, "
    "viewCount or rating. quota in the result shows the units this call used per bucket."
)

INDEX_DESCRIPTION = (
    "Build a local, searchable transcript library. Give exactly one of: videos (list of video "
    "URLs/IDs, no API key needed), source='playlist'|'channel' with ref (needs YOUTUBE_API_KEY, "
    "1 quota unit per 50 videos; limit caps how many listed videos are considered), or remove "
    "(list of video IDs to drop from the library). Each new video costs one YouTube transcript "
    "request at about 1 per second; already indexed videos are skipped unless refresh=true. "
    "YouTube may temporarily block the IP after many requests: the run then stops and lists the "
    "remaining ids in pending. At most max_per_call (default 20, max 100) videos are fetched per "
    "call; whenever pending is not empty, call again with the same arguments to continue. "
    "Videos without captions are reported in failed. languages and prefer pick the caption "
    "track like get_transcript. Search the result with search_library."
)

SEARCH_DESCRIPTION = (
    "Full-text search across the transcripts of all videos indexed with index_videos (only "
    "those; nothing is fetched from YouTube). An empty query lists the library (title, language, "
    "segment_count, indexed_at). Diacritics and case are ignored, so Turkish and English work "
    "(calisma finds çalışma). Use word* for a prefix and double quotes for an exact phrase; all "
    "other words must all appear in the same caption segment. Hits are ranked by relevance, at "
    "most per_video per video (total_matches shows how many exist), limited by limit (1-100). "
    "Each hit has the text, a [marked] snippet and a link to the exact second: cite hits with "
    "their links. video_ids restricts the search to some videos."
)


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(name="get_channel_info", description=CHANNEL_DESCRIPTION)
    async def get_channel_info(channel: str, refresh: bool = False) -> ChannelInfo:
        return await get_channel(deps, channel, refresh=refresh)

    @server.tool(name="list_videos", description=LIST_DESCRIPTION)
    async def list_videos_tool(
        source: Literal["playlist", "channel", "search"],
        ref: str,
        limit: int = 50,
        cursor: str | None = None,
        details: bool = False,
        order: Literal["relevance", "date", "viewCount", "rating"] | None = None,
        published_after: str | None = None,
        published_before: str | None = None,
        region_code: str | None = None,
        relevance_language: str | None = None,
    ) -> VideoListing:
        return await list_videos(
            deps,
            source,
            ref,
            limit=limit,
            cursor=cursor,
            details=details,
            order=order,
            published_after=published_after,
            published_before=published_before,
            region_code=region_code,
            relevance_language=relevance_language,
        )

    @server.tool(name="index_videos", description=INDEX_DESCRIPTION)
    async def index_videos_tool(
        videos: list[str] | None = None,
        source: Literal["playlist", "channel"] | None = None,
        ref: str | None = None,
        limit: int = 50,
        languages: list[str] | None = None,
        prefer: Prefer = "manual",
        refresh: bool = False,
        max_per_call: int = 20,
        remove: list[str] | None = None,
    ) -> IndexResult:
        given = [videos is not None, source is not None or ref is not None, remove is not None]
        if sum(given) != 1 or (source is None) != (ref is None):
            raise YTSMError(
                ErrorCode.INVALID_ARGUMENT,
                "Give exactly one of: videos, source together with ref, or remove.",
                "Example: videos=['https://youtu.be/ID'], or source='playlist' with ref='PL...', "
                "or remove=['ID'].",
            )
        if remove is not None:
            gone = remove_from_library(deps, remove)
            return IndexResult(
                indexed=[],
                skipped_already_indexed=[],
                failed=[],
                pending=[],
                library_size=gone.library_size,
                message=f"Removed {len(gone.removed)} video(s) from the library.",
                removed=gone.removed,
                not_found=gone.not_found,
            )
        return await index_videos(
            deps,
            video_refs=videos,
            source=source,
            ref=ref,
            limit=limit,
            languages=languages,
            prefer=prefer,
            refresh=refresh,
            max_per_call=max_per_call,
        )

    @server.tool(name="search_library", description=SEARCH_DESCRIPTION)
    async def search_library_tool(
        query: str = "",
        limit: int = 20,
        video_ids: list[str] | None = None,
        per_video: int = 3,
    ) -> SearchResult:
        return search_library(deps, query, limit=limit, video_ids=video_ids, per_video=per_video)
