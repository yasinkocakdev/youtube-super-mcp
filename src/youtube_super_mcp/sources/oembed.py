"""YouTube oEmbed: title, author and thumbnail without an API key and without quota."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import httpx
from pydantic import BaseModel

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.retry import with_retry

OEMBED_URL = "https://www.youtube.com/oembed"

# Indirection so tests can skip the backoff delay.
RETRY_SLEEP: Callable[[float], Awaitable[None]] = asyncio.sleep


class OEmbedInfo(BaseModel):
    title: str
    author_name: str | None = None
    author_url: str | None = None
    thumbnail_url: str | None = None


async def fetch_oembed(deps: Deps, video_id: str) -> OEmbedInfo:
    """Fetch oEmbed data for `video_id`. Raises YTSMError (VIDEO_UNAVAILABLE / UPSTREAM_ERROR)."""
    params = {"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"}

    async def attempt() -> httpx.Response:
        async with deps.http_client_factory() as client:
            response = await client.get(OEMBED_URL, params=params)
        if response.status_code in (401, 403, 404):
            return response
        response.raise_for_status()
        return response

    try:
        response = await with_retry(attempt, sleep=lambda s: RETRY_SLEEP(s))
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"YouTube oEmbed answered HTTP {status} for video {video_id}.",
            "Try again in a moment; if it keeps failing, YouTube may be rate limiting you.",
            retryable=status == 429 or status >= 500,
        ) from None
    except httpx.HTTPError as exc:
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Could not reach YouTube oEmbed ({type(exc).__name__}).",
            "Check your internet connection (or YTSM_PROXY_URL) and try again.",
            retryable=True,
        ) from None

    if response.status_code in (401, 403, 404):
        raise YTSMError(
            ErrorCode.VIDEO_UNAVAILABLE,
            f"YouTube reports video {video_id} as unavailable (HTTP {response.status_code}).",
            "The video may be private, removed, or have embedding disabled. Check the link "
            "in a browser; embedding-disabled videos can still be read with a YouTube API key.",
        )
    try:
        return OEmbedInfo.model_validate(response.json())
    except ValueError:  # not JSON, or not the expected fields
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"YouTube oEmbed sent an answer that cannot be read for video {video_id}.",
            "Try again in a moment; a proxy or network filter can also replace the answer.",
            retryable=True,
        ) from None
