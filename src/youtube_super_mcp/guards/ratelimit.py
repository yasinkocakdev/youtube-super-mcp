"""Per-key rate limiting and a circuit breaker for IP-block responses."""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Awaitable, Callable

from youtube_super_mcp.errors import ErrorCode, YTSMError


class RateLimiter:
    """Spaces calls per key by at least 1/rps seconds."""

    def __init__(
        self,
        rps: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if rps <= 0:
            raise ValueError("rps must be greater than 0")
        self._interval = 1.0 / rps
        self._clock = clock
        self._sleep = sleep
        self._next_slot: dict[str, float] = {}

    async def acquire(self, key: str) -> None:
        now = self._clock()
        slot = max(now, self._next_slot.get(key, now))
        self._next_slot[key] = slot + self._interval  # reserve before awaiting
        if slot > now:
            await self._sleep(slot - now)


class CircuitBreaker:
    """After `trip(key)`, `check(key)` fails fast with IP_BLOCKED for `open_seconds`."""

    def __init__(
        self, *, clock: Callable[[], float] = time.monotonic, open_seconds: float = 600
    ) -> None:
        self._clock = clock
        self._open_seconds = open_seconds
        self._open_until: dict[str, float] = {}

    def trip(self, key: str) -> None:
        self._open_until[key] = self._clock() + self._open_seconds

    def check(self, key: str) -> None:
        remaining = self._open_until.get(key, 0.0) - self._clock()
        if remaining <= 0:
            return
        secs = math.ceil(remaining)
        raise YTSMError(
            ErrorCode.IP_BLOCKED,
            f"YouTube is blocking requests from this IP; paused for another {secs} s.",
            "Wait and retry later, rely on cached transcripts in the meantime, or set "
            "YTSM_PROXY_URL to route requests through a proxy you control.",
            retryable=True,
        )
