"""Async retry with exponential backoff and jitter for transient HTTP failures."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable

import httpx


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return status == 429 or status >= 500
    return isinstance(exc, httpx.TimeoutException | httpx.NetworkError | httpx.RemoteProtocolError)


def _retry_after(exc: BaseException) -> float | None:
    """Seconds from a numeric Retry-After header on a 429; HTTP-date values are ignored."""
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
        raw = exc.response.headers.get("Retry-After")
        if raw is not None:
            try:
                return max(0.0, float(raw))
            except ValueError:
                return None
    return None


async def with_retry[T](
    fn: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 8,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rng: Callable[[], float] = random.random,
) -> T:
    """Call `fn` up to `attempts` times.

    Retries on httpx timeouts/network errors and on `httpx.HTTPStatusError` with status 429 or
    5xx (the callee must call `response.raise_for_status()`). Other errors, including 4xx, are
    raised immediately. A numeric `Retry-After` on a 429 is honoured, capped at `max_delay`.
    """
    for attempt in range(attempts):
        try:
            return await fn()
        except Exception as exc:
            if attempt == attempts - 1 or not _is_retryable(exc):
                raise
            hinted = _retry_after(exc)
            if hinted is not None:
                delay = min(max_delay, hinted)
            else:
                ceiling = min(max_delay, base_delay * 2**attempt)
                delay = ceiling * (0.5 + 0.5 * rng())
            await sleep(delay)
    raise AssertionError("unreachable: attempts must be >= 1")  # pragma: no cover
