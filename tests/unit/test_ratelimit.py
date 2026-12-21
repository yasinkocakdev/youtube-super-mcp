import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.ratelimit import CircuitBreaker, RateLimiter


class FakeTime:
    def __init__(self, t: float = 1000.0):
        self.t = t
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    async def sleep(self, d: float) -> None:
        self.sleeps.append(d)
        self.t += d


async def test_first_call_does_not_wait_then_spaced():
    ft = FakeTime()
    rl = RateLimiter(rps=2.0, clock=ft.now, sleep=ft.sleep)
    await rl.acquire("h")
    assert ft.sleeps == []
    await rl.acquire("h")
    assert ft.sleeps == [0.5]
    ft.t += 10
    await rl.acquire("h")
    assert ft.sleeps == [0.5]


async def test_keys_are_independent():
    ft = FakeTime()
    rl = RateLimiter(rps=1.0, clock=ft.now, sleep=ft.sleep)
    await rl.acquire("a")
    await rl.acquire("b")
    assert ft.sleeps == []


async def test_partial_wait():
    ft = FakeTime()
    rl = RateLimiter(rps=1.0, clock=ft.now, sleep=ft.sleep)
    await rl.acquire("a")
    ft.t += 0.4
    await rl.acquire("a")
    assert ft.sleeps == [pytest.approx(0.6)]


def test_rate_limiter_rejects_bad_rps():
    with pytest.raises(ValueError):
        RateLimiter(rps=0)


def test_breaker_closed_by_default():
    CircuitBreaker(clock=FakeTime().now).check("timedtext")


def test_breaker_trips_and_resets():
    ft = FakeTime()
    cb = CircuitBreaker(clock=ft.now)
    cb.trip("timedtext")
    ft.t += 100
    with pytest.raises(YTSMError) as ei:
        cb.check("timedtext")
    e = ei.value
    assert e.code is ErrorCode.IP_BLOCKED and e.retryable is True
    assert "500" in e.message
    assert "YTSM_PROXY_URL" in e.hint and "cache" in e.hint.lower() and "wait" in e.hint.lower()
    cb.check("other")  # other keys unaffected
    ft.t += 500
    cb.check("timedtext")


def test_breaker_custom_duration_and_remaining_rounds_up():
    ft = FakeTime()
    cb = CircuitBreaker(clock=ft.now, open_seconds=10)
    cb.trip("k")
    ft.t += 0.5
    with pytest.raises(YTSMError, match="10 s"):
        cb.check("k")
