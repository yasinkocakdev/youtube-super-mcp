"""`get_video_info` tool: metadata, statistics and chapters for one video."""

from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import urlsplit

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import parse_video_id
from youtube_super_mcp.services import stats
from youtube_super_mcp.services.videos import VideoInfo, load_video_info

DESCRIPTION = (
    "Get metadata for one YouTube video: title, description, channel, publish date, duration, "
    "views, likes, comment count, tags, category, languages, best thumbnail, chapters parsed "
    "from the description, and is_short. Accepts any YouTube URL (watch, youtu.be, shorts, "
    "live, embed) or a bare 11-character ID. With a YouTube Data API key (YOUTUBE_API_KEY) "
    "all fields are filled; a fresh lookup costs 1 quota unit, cached results (6 hours) cost "
    "nothing. Without a key only title, channel and thumbnail are returned (via oEmbed) and a "
    "warning with code API_KEY_MISSING explains how to enable the rest; views, likes, "
    "duration, description and chapters are then null/empty. These keyless results are "
    "cached for 1 hour, and adding a key gives full data at once. Likes are null when the owner "
    "hides them. Set refresh=true to bypass the cache."
)

TRENDING_DESCRIPTION = (
    "List the most popular (trending) YouTube videos of a country, optionally within one "
    "video category (numeric category_id, e.g. 10 Music, 20 Gaming; omit for all). "
    "region_code is a two-letter country code (default US); limit is 1-200 (default 25). "
    "Each item has rank, title, channel, publish date, duration_s, views, likes, comments, "
    "link and is_short (false above 180 s, else null). Needs a YouTube Data API key "
    "(YOUTUBE_API_KEY, else API_KEY_MISSING). Costs 1 quota unit per 50 videos; the result "
    "shows the units used. An unsupported region or category gives INVALID_ARGUMENT."
)

TRACK_DESCRIPTION = (
    "Track public view, like and comment counts of videos over time, stored locally. "
    "mode='snapshot' records the current counts of 1-500 videos (URLs or IDs); it needs a "
    "YouTube Data API key (YOUTUBE_API_KEY) and costs 1 quota unit per 50 videos; unknown or "
    "private videos are listed in not_found; likes are null when hidden. mode='history' reads "
    "the stored snapshots locally (free, no key): per video the snapshots, the gains between "
    "consecutive snapshots and from first to last (views, likes, comments, hours elapsed, "
    "views per day); videos without snapshots are listed in no_data. since (ISO date or "
    "time) limits history and is invalid with snapshot. Nothing runs in the background: take "
    "snapshots regularly (e.g. daily) to build a history. Counts are public numbers only."
)


def _is_shorts_url(ref: str) -> bool:
    text = ref.strip()
    parts = urlsplit(text if "://" in text else f"https://{text}")
    return "shorts" in [s for s in parts.path.split("/") if s][:1]


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(
        name="get_video_info",
        description=DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def get_video_info(
        video: Annotated[
            str,
            Field(description="YouTube video URL (watch, youtu.be, shorts, live, embed) or ID."),
        ],
        refresh: Annotated[
            bool, Field(description="Ignore the 6-hour cache and re-fetch. Default false.")
        ] = False,
    ) -> VideoInfo:
        video_id = parse_video_id(video)
        return await load_video_info(
            deps, video_id, is_short_hint=True if _is_shorts_url(video) else None, refresh=refresh
        )

    @server.tool(
        name="get_trending",
        description=TRENDING_DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def get_trending(
        region_code: Annotated[
            str, Field(description="Two-letter country code, e.g. 'US' or 'TR'. Default 'US'.")
        ] = "US",
        category_id: Annotated[
            str | None,
            Field(
                description="Numeric video category ID, e.g. '10' Music, '20' Gaming. "
                "Default: all categories."
            ),
        ] = None,
        limit: Annotated[
            int, Field(description="Number of videos to return, 1 to 200. Default 25.")
        ] = 25,
    ) -> stats.Trending:
        return await stats.get_trending(deps, region_code, category_id, limit)

    @server.tool(
        name="track_stats",
        description=TRACK_DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    async def track_stats(
        mode: Annotated[
            Literal["snapshot", "history"],
            Field(
                description="'snapshot' records current counts (needs an API key); "
                "'history' reads stored snapshots (local, free)."
            ),
        ],
        videos: Annotated[
            list[str],
            Field(description="1 to 500 video URLs or IDs, in snapshot and history mode."),
        ],
        since: Annotated[
            str | None,
            Field(
                description="history only: ISO date or time; earlier snapshots are left out. "
                "Default: all snapshots. Invalid with mode='snapshot'."
            ),
        ] = None,
    ) -> stats.TrackStatsResult:
        if mode == "snapshot":
            if since is not None:
                raise YTSMError(
                    ErrorCode.INVALID_ARGUMENT,
                    "since only applies to mode='history'.",
                    "Remove since, or use mode='history'.",
                )
            snap = await stats.snapshot(deps, videos)
            return stats.TrackStatsResult(mode=mode, **snap.model_dump())
        hist = stats.history(deps, videos, since)
        return stats.TrackStatsResult(mode=mode, **hist.model_dump())
