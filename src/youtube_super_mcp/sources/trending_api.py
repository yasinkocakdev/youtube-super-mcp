"""Data API `videos.list?chart=mostPopular` (one page of up to 50 videos, 1 quota unit)."""

from __future__ import annotations

from typing import Any

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources.data_api import get_json

VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
PAGE_SIZE = 50


async def fetch_trending_page(
    deps: Deps,
    region_code: str,
    category_id: str | None,
    page_token: str | None,
) -> dict[str, Any]:
    """One page of the most popular videos of a region, optionally within a category."""
    params: dict[str, Any] = {
        "part": "snippet,contentDetails,statistics",
        "chart": "mostPopular",
        "regionCode": region_code,
        "maxResults": PAGE_SIZE,
    }
    if category_id:
        params["videoCategoryId"] = category_id
    if page_token:
        params["pageToken"] = page_token
    return await get_json(
        deps,
        "videos.list",
        VIDEOS_URL,
        params,
        subject=f"trending videos in {region_code}",
        # Google documents videoChartNotFound (HTTP 400) as "requested video chart is not
        # supported or is not available"; that is what an unsupported region/category yields.
        reasons={
            "videoChartNotFound": lambda: YTSMError(
                ErrorCode.INVALID_ARGUMENT,
                f"No trending chart is available for region {region_code}"
                + (f" and category {category_id}." if category_id else "."),
                "Use another ISO 3166-1 alpha-2 region code, or another category_id (not "
                "every category has a chart in every region); omit category_id for the "
                "overall chart.",
            )
        },
    )
