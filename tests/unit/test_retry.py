import httpx
import pytest

from youtube_super_mcp.guards.retry import with_retry


def status_error(code: int, headers: dict[str, str] | None = None) -> httpx.HTTPStatusError:
    req = httpx.Request("GET", "https://example.test/x")
    return httpx.HTTPStatusError(
        "boom", request=req, response=httpx.Response(code, headers=headers, request=req)
    )


class Script:
    """Async callable that raises/returns items in order."""

    def __init__(self, *items):
        self.items = list(items)
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class Sleeps:
    def __init__(self):
        self.delays: list[float] = []

    async def __call__(self, d: float) -> None:
        self.delays.append(d)


async def test_success_first_try():
    s, sl = Script("ok"), Sleeps()
    assert await with_retry(s, sleep=sl) == "ok"
    assert s.calls == 1 and sl.delays == []


async def test_retries_timeout_then_succeeds_with_backoff():
    s = Script(httpx.ReadTimeout("t"), httpx.ConnectError("c"), "ok")
    sl = Sleeps()
    assert await with_retry(s, sleep=sl, rng=lambda: 1.0) == "ok"
    assert sl.delays == [0.5, 1.0]  # full jitter factor 1.0: base * 2**n


async def test_jitter_range():
    s = Script(httpx.ReadTimeout("t"), "ok")
    sl = Sleeps()
    await with_retry(s, sleep=sl, rng=lambda: 0.0)
    assert sl.delays == [0.25]  # half of 0.5


async def test_max_delay_caps_backoff():
    s = Script(*[httpx.ReadTimeout("t")] * 4, "ok")
    sl = Sleeps()
    await with_retry(s, attempts=5, base_delay=4, max_delay=6, sleep=sl, rng=lambda: 1.0)
    assert sl.delays == [4, 6, 6, 6]


@pytest.mark.parametrize("code", [429, 500, 502, 503])
async def test_retries_429_and_5xx(code):
    s = Script(status_error(code), "ok")
    assert await with_retry(s, sleep=Sleeps()) == "ok"
    assert s.calls == 2


@pytest.mark.parametrize("code", [400, 401, 403, 404])
async def test_never_retries_other_4xx(code):
    s = Script(status_error(code), "ok")
    sl = Sleeps()
    with pytest.raises(httpx.HTTPStatusError):
        await with_retry(s, sleep=sl)
    assert s.calls == 1 and sl.delays == []


async def test_non_http_errors_not_retried():
    s = Script(ValueError("x"), "ok")
    with pytest.raises(ValueError):
        await with_retry(s, sleep=Sleeps())
    assert s.calls == 1


async def test_gives_up_after_attempts_and_raises_last():
    s = Script(httpx.ReadTimeout("1"), httpx.ReadTimeout("2"), httpx.ReadTimeout("3"))
    sl = Sleeps()
    with pytest.raises(httpx.ReadTimeout, match="3"):
        await with_retry(s, attempts=3, sleep=sl)
    assert s.calls == 3 and len(sl.delays) == 2


async def test_retry_after_header_respected_and_capped():
    s = Script(
        status_error(429, {"Retry-After": "3"}), status_error(429, {"Retry-After": "120"}), "ok"
    )
    sl = Sleeps()
    await with_retry(s, attempts=3, max_delay=8, sleep=sl)
    assert sl.delays == [3, 8]


async def test_unparseable_retry_after_falls_back_to_backoff():
    s = Script(status_error(429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}), "ok")
    sl = Sleeps()
    await with_retry(s, sleep=sl, rng=lambda: 1.0)
    assert sl.delays == [0.5]
