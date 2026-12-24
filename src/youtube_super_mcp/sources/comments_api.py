"""YouTube Data API `commentThreads.list` (1 quota unit per page). The key is never logged."""

from __future__ import annotations

from typing import Any, Literal

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources.data_api import get_json, items_of

COMMENT_THREADS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"
METHOD = "commentThreads.list"
PAGE_SIZE = 100


async def fetch_thread_page(
    deps: Deps,
    video_id: str,
    *,
    order: Literal["relevance", "time"],
    include_replies: bool,
    page_token: str | None = None,
) -> dict[str, Any]:
    """Fetch one page (up to 100 threads) of top-level comments for `video_id`.

    Raises COMMENTS_DISABLED (403 commentsDisabled) and VIDEO_UNAVAILABLE (404 videoNotFound)
    in addition to the errors of `get_json`.
    """
    params: dict[str, Any] = {
        "part": "snippet,replies" if include_replies else "snippet",
        "videoId": video_id,
        "maxResults": PAGE_SIZE,
        "order": order,
        "textFormat": "plainText",
    }
    if page_token:
        params["pageToken"] = page_token
    body = await get_json(
        deps,
        METHOD,
        COMMENT_THREADS_URL,
        params,
        subject=f"comments of video {video_id}",
        reasons={
            "commentsDisabled": lambda: YTSMError(
                ErrorCode.COMMENTS_DISABLED,
                f"Comments are turned off for video {video_id}.",
                "The owner disabled comments; there is nothing to fetch.",
            ),
            "videoNotFound": lambda: YTSMError(
                ErrorCode.VIDEO_UNAVAILABLE,
                f"The YouTube Data API found no video for ID {video_id}.",
                "The video may be private or deleted, or the ID may be wrong.",
            ),
        },
    )
    items_of(body, f"comments of video {video_id}")
    return body
