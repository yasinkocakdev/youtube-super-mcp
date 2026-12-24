"""YouTube Data API v3: one shared GET helper plus `videos.list`. The key is never logged."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import httpx

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.retry import with_retry

VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
METHOD = "videos.list"

# Indirection so tests can skip the backoff delay.
RETRY_SLEEP: Callable[[float], Awaitable[None]] = asyncio.sleep

_QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded"}
_KEY_REASONS = {"keyInvalid", "accessNotConfigured", "ipRefererBlocked"}

_KEY_HINT = (
    "Check that YOUTUBE_API_KEY is set to a valid key and that 'YouTube Data API v3' is "
    "enabled for its project in Google Cloud Console (APIs & Services > Library)."
)


def _reason_and_message(response: httpx.Response) -> tuple[str, str]:
    try:
        error = response.json()["error"]
        return str(error["errors"][0]["reason"]), str(error.get("message", ""))
    except (ValueError, KeyError, IndexError, TypeError):
        return "", ""


Reasons = Mapping[str, Callable[[], YTSMError]]


def _map_error(
    response: httpx.Response, subject: str, deps: Deps, reasons: Reasons | None = None
) -> YTSMError:
    status = response.status_code
    reason, message = _reason_and_message(response)
    if reasons and reason in reasons and reason not in _QUOTA_REASONS:
        return reasons[reason]()
    if reason in _QUOTA_REASONS:
        reset = deps.ledger.reset_at().isoformat(timespec="minutes")
        return YTSMError(
            ErrorCode.QUOTA_EXCEEDED,
            "Google reports the daily YouTube Data API quota as used up.",
            f"The quota resets at midnight Pacific Time ({reset}). Until then use cached "
            "data (get_video_info also works without a key, with fewer fields).",
        )
    if (
        reason in _KEY_REASONS
        or "api key not valid" in message.lower()
        or "api key not found" in message.lower()
    ):
        return YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"The YouTube Data API rejected the API key (HTTP {status}, "
            f"{reason or 'invalid key'}).",
            _KEY_HINT,
        )
    return YTSMError(
        ErrorCode.UPSTREAM_ERROR,
        f"The YouTube Data API answered HTTP {status} for {subject}"
        + (f" ({reason})." if reason else "."),
        "Try again later; if it persists, check the video ID and your API key settings.",
        retryable=status == 429 or status >= 500,
    )


def _unreadable(subject: str) -> YTSMError:
    return YTSMError(
        ErrorCode.UPSTREAM_ERROR,
        f"The YouTube Data API sent an answer that cannot be read for {subject}.",
        "Try again in a moment; a proxy or network filter can also replace the answer.",
        retryable=True,
    )


def items_of(body: dict[str, Any], subject: str) -> list[dict[str, Any]]:
    """The `items` of a list answer, with the shape callers rely on, or UPSTREAM_ERROR."""
    items = body.get("items") or []
    if not isinstance(items, list) or not all(
        isinstance(item, dict)
        and all(
            isinstance(item.get(part, {}), dict)
            for part in ("snippet", "statistics", "contentDetails")
        )
        for item in items
    ):
        raise _unreadable(subject)
    return items


async def get_json(
    deps: Deps,
    method: str,
    url: str,
    params: dict[str, Any],
    *,
    subject: str,
    reasons: Reasons | None = None,
) -> dict[str, Any]:
    """GET one Data API endpoint and return its JSON body.

    `method` is the quota name (e.g. "playlistItems.list", see `guards.quota.COSTS`); the
    budget is checked first (fail fast) and every request that reached Google is recorded.
    `subject` names the thing asked for in error messages ("video abc", "channel UC..").
    Raises YTSMError only (API_KEY_MISSING, QUOTA_EXCEEDED, UPSTREAM_ERROR); messages never
    contain the API key. `reasons` maps Google error reasons (e.g. "commentsDisabled") to the
    caller's own errors; quota reasons always stay QUOTA_EXCEEDED.
    """
    key = deps.settings.youtube_api_key
    if key is None:
        raise YTSMError(
            ErrorCode.API_KEY_MISSING,
            "This needs a YouTube Data API key and YOUTUBE_API_KEY is not set.",
            "Create a free key in Google Cloud Console, enable 'YouTube Data API v3', and set "
            "YOUTUBE_API_KEY.",
        )
    deps.ledger.check(method)
    # Key in a header, not the query string: request URLs end up in httpx logs and errors.
    headers = {"X-Goog-Api-Key": key}

    async def attempt() -> httpx.Response:
        async with deps.http_client_factory() as client:
            response = await client.get(url, params=params, headers=headers)
        deps.ledger.record(method)
        if response.status_code in (429,) or response.status_code >= 500:
            response.raise_for_status()
        return response

    # Errors are raised after the `except` blocks so no httpx exception (whose text contains
    # the request URL, and therefore the key) stays attached as __context__.
    failure: YTSMError | None = None
    try:
        response = await with_retry(attempt, sleep=lambda s: RETRY_SLEEP(s))
    except httpx.HTTPStatusError as exc:
        failure = _map_error(exc.response, subject, deps, reasons)
    except httpx.HTTPError as exc:
        failure = YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Could not reach the YouTube Data API ({type(exc).__name__}).",
            "Check your internet connection (or YTSM_PROXY_URL) and try again.",
            retryable=True,
        )
    except (httpx.InvalidURL, UnicodeError):  # neither is an httpx.HTTPError
        failure = YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"A value for {subject} is too long or has characters that cannot be sent.",
            "Pass shorter, plain text values.",
        )
    if failure is not None:
        raise failure

    if response.status_code >= 400:
        raise _map_error(response, subject, deps, reasons)
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise _unreadable(subject)
    return body


async def fetch_video_item(deps: Deps, video_id: str) -> dict[str, Any]:
    """Return the raw `videos.list` item (snippet, contentDetails, statistics) for `video_id`."""
    params = {"part": "snippet,contentDetails,statistics", "id": video_id}
    body = await get_json(deps, METHOD, VIDEOS_URL, params, subject=f"video {video_id}")
    items = items_of(body, f"video {video_id}")
    if not items:
        raise YTSMError(
            ErrorCode.VIDEO_UNAVAILABLE,
            f"The YouTube Data API returned no video for ID {video_id}.",
            "The video may be private or deleted, or the ID may be wrong. Check the link in "
            "a browser.",
        )
    return items[0]
