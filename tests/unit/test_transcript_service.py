import pytest
import requests
from youtube_transcript_api import (
    IpBlocked,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeDataUnparsable,
)

from tests.fixtures.fake_ytt import FakeApi
from youtube_super_mcp.cache.db import put_cached
from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.services import transcripts
from youtube_super_mcp.sources import timedtext

VID = "zjkBMFhNj_g"


class Clock:
    def __init__(self, t: float = 1_800_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


class CountingLimiter:
    def __init__(self) -> None:
        self.keys: list[str] = []

    async def acquire(self, key: str) -> None:
        self.keys.append(key)


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()

    def factory(proxy_url):
        fake.proxy_urls.append(proxy_url)
        return fake

    monkeypatch.setattr(timedtext, "_make_api", factory)
    return fake


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(transcripts, "_now", c)
    return c


@pytest.fixture
def slept(monkeypatch):
    delays: list[float] = []

    async def fake_sleep(d: float) -> None:
        delays.append(d)

    monkeypatch.setattr(transcripts, "_sleep", fake_sleep)
    return delays


@pytest.fixture
def deps(tmp_path, api, clock, slept):
    d = build_deps(Settings(cache_dir=str(tmp_path), timedtext_rps=1000.0))
    d.limiter = CountingLimiter()  # type: ignore[assignment]
    return d


async def test_loads_manual_track_with_provenance(deps, api):
    api.add("en", generated=True)
    api.add("en-GB", generated=False, n=2)
    api.add("tr", generated=False, n=4)
    res = await transcripts.load_transcript(deps, VID, languages=["tr", "en"])
    assert res.cached is False
    m = res.meta
    assert (m.video_id, m.language, m.kind, m.source) == (VID, "tr", "manual", "youtube-timedtext")
    assert m.language_name == "Lang-tr"
    assert m.is_translation is False and m.translated_from is None
    assert m.fetched_at == 1_800_000_000
    assert [s.id for s in res.segments] == [0, 1, 2, 3]
    assert res.segments[1].start == 2.0 and res.segments[1].end == 3.5


async def test_default_languages_use_video_own_language(deps, api):
    api.add("tr", generated=True)
    res = await transcripts.load_transcript(deps, VID)
    assert (res.meta.language, res.meta.kind) == ("tr", "auto")


async def test_second_call_is_a_cache_hit_without_network(deps, api):
    api.add("tr", generated=True)
    first = await transcripts.load_transcript(deps, VID)
    calls_after_first = list(api.calls)
    second = await transcripts.load_transcript(deps, VID)
    assert second.cached is True
    assert api.calls == calls_after_first
    assert second.segments == first.segments
    assert second.meta == first.meta


async def test_one_listing_request_per_cold_load(deps, api):
    api.add("tr", generated=True)
    await transcripts.load_transcript(deps, VID)
    assert api.list_calls == 1
    assert api.fetch_calls == 1


async def test_different_selection_reuses_cached_track_list(deps, api):
    api.add("en", generated=False)
    api.add("tr", generated=False)
    await transcripts.load_transcript(deps, VID, languages=["en"])
    await transcripts.load_transcript(deps, VID, languages=["tr"])
    # track list cached for 24 h; the second fetch needs its own listing for the URL
    assert api.fetch_calls == 2


async def test_refresh_bypasses_caches(deps, api):
    api.add("tr", generated=True)
    await transcripts.load_transcript(deps, VID)
    res = await transcripts.load_transcript(deps, VID, refresh=True)
    assert res.cached is False
    assert api.list_calls == 2
    assert api.fetch_calls == 2


async def test_transcript_cache_expires_after_30_days(deps, api, clock):
    api.add("tr", generated=True)
    await transcripts.load_transcript(deps, VID)
    clock.t += 29 * 86400
    assert (await transcripts.load_transcript(deps, VID)).cached is True
    clock.t += 2 * 86400
    res = await transcripts.load_transcript(deps, VID)
    assert res.cached is False
    assert res.meta.fetched_at == int(clock.t)


async def test_track_list_cache_expires_after_24h(deps, api, clock):
    api.add("tr", generated=True)
    first = await transcripts.list_tracks(deps, VID)
    assert first.cached is False
    clock.t += 23 * 3600
    again = await transcripts.list_tracks(deps, VID)
    assert again.cached is True and again.fetched_at == first.fetched_at
    assert api.list_calls == 1
    clock.t += 2 * 3600
    assert (await transcripts.list_tracks(deps, VID)).cached is False
    assert api.list_calls == 2
    assert (await transcripts.list_tracks(deps, VID, refresh=True)).cached is False
    assert api.list_calls == 3


async def test_list_tracks_content(deps, api):
    api.add("tr", generated=False, name="Turkish", targets=(("en", "English"),))
    api.add("en", generated=True, name="English (auto-generated)", targets=())
    res = await transcripts.list_tracks(deps, VID)
    assert [(t.language_code, t.kind, t.translatable) for t in res.tracks] == [
        ("tr", "manual", True),
        ("en", "auto", False),
    ]


async def test_language_not_available_lists_codes_and_translate_hint(deps, api):
    api.add("tr", generated=True)
    api.add("en", generated=False)
    with pytest.raises(YTSMError) as exc:
        await transcripts.load_transcript(deps, VID, languages=["fr"])
    err = exc.value
    assert err.code is ErrorCode.LANGUAGE_NOT_AVAILABLE
    assert "en (manual)" in err.hint and "tr (auto)" in err.hint
    assert "translate_to" in err.hint
    assert api.fetch_calls == 0


async def test_translation_meta_and_cache_key(deps, api):
    api.add("tr", generated=True)
    res = await transcripts.load_transcript(deps, VID, translate_to="en")
    m = res.meta
    assert (m.language, m.language_name, m.kind) == ("en", "English", "auto")
    assert m.is_translation is True and m.translated_from == "tr"
    assert res.segments[0].text.startswith("en* 0")
    again = await transcripts.load_transcript(deps, VID, translate_to="en")
    assert again.cached is True and again.meta == m
    # The untranslated transcript is a separate cache entry.
    plain = await transcripts.load_transcript(deps, VID)
    assert plain.cached is False and plain.meta.is_translation is False


async def test_translation_uses_source_kind_manual(deps, api):
    api.add("tr", generated=False)
    res = await transcripts.load_transcript(deps, VID, translate_to="de")
    assert res.meta.kind == "manual" and res.meta.translated_from == "tr"


async def test_translation_target_not_offered(deps, api):
    api.add("tr", generated=True, targets=(("en", "English"),))
    with pytest.raises(YTSMError) as exc:
        await transcripts.load_transcript(deps, VID, translate_to="ja")
    assert exc.value.code is ErrorCode.LANGUAGE_NOT_AVAILABLE
    assert "en" in exc.value.hint
    assert api.fetch_calls == 0


async def test_track_not_translatable(deps, api):
    api.add("tr", generated=True, targets=())
    with pytest.raises(YTSMError) as exc:
        await transcripts.load_transcript(deps, VID, translate_to="en")
    assert exc.value.code is ErrorCode.LANGUAGE_NOT_AVAILABLE
    assert "cannot be translated" in exc.value.message


async def test_translate_to_same_language_is_plain_transcript(deps, api):
    api.add("tr", generated=True)
    res = await transcripts.load_transcript(deps, VID, translate_to="tr")
    assert res.meta.is_translation is False and res.meta.translated_from is None
    assert res.segments[0].text.startswith("tr 0")


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (TranscriptsDisabled(VID), ErrorCode.NO_TRANSCRIPT),
        (VideoUnavailable(VID), ErrorCode.VIDEO_UNAVAILABLE),
    ],
)
async def test_library_errors_surface_as_ytsm_errors(deps, api, exc, code):
    api.list_errors.append(exc)
    with pytest.raises(YTSMError) as raised:
        await transcripts.load_transcript(deps, VID)
    assert raised.value.code is code


async def test_no_tracks_is_no_transcript(deps, api):
    with pytest.raises(YTSMError) as raised:
        await transcripts.load_transcript(deps, VID)
    assert raised.value.code is ErrorCode.NO_TRANSCRIPT


async def test_empty_transcript_is_no_transcript(deps, api):
    api.add("tr", generated=True, n=0)
    with pytest.raises(YTSMError) as raised:
        await transcripts.load_transcript(deps, VID)
    assert raised.value.code is ErrorCode.NO_TRANSCRIPT


async def test_ip_block_trips_breaker_and_fails_fast(deps, api):
    api.list_errors.append(IpBlocked(VID))
    with pytest.raises(YTSMError) as first:
        await transcripts.load_transcript(deps, VID)
    assert first.value.code is ErrorCode.IP_BLOCKED and first.value.retryable is True
    assert api.list_calls == 1

    api.add("tr", generated=True)
    with pytest.raises(YTSMError) as second:
        await transcripts.load_transcript(deps, VID)
    assert second.value.code is ErrorCode.IP_BLOCKED
    assert "paused" in second.value.message
    assert api.list_calls == 1  # the breaker stopped the network call


async def test_ip_block_during_fetch_also_trips(deps, api):
    api.add("tr", generated=True)
    api.fetch_error = IpBlocked(VID)
    with pytest.raises(YTSMError):
        await transcripts.load_transcript(deps, VID)
    api.fetch_error = None
    with pytest.raises(YTSMError) as again:
        await transcripts.load_transcript(deps, VID, refresh=True)
    assert "paused" in again.value.message


async def test_cache_hit_works_while_breaker_is_open(deps, api):
    api.add("tr", generated=True)
    await transcripts.load_transcript(deps, VID)
    deps.breaker.trip("timedtext")
    res = await transcripts.load_transcript(deps, VID)
    assert res.cached is True


async def test_limiter_and_breaker_wrap_every_network_call(deps, api):
    api.add("tr", generated=True)
    await transcripts.load_transcript(deps, VID)
    assert deps.limiter.keys == ["timedtext", "timedtext"]  # one list + one fetch
    assert api.list_calls + api.fetch_calls == 2


async def test_transient_error_is_retried(deps, api, slept):
    api.add("tr", generated=True)
    api.list_errors.append(requests.exceptions.ConnectionError("reset"))
    res = await transcripts.load_transcript(deps, VID)
    assert res.cached is False
    assert api.list_calls == 2
    assert len(slept) == 1
    assert deps.limiter.keys.count("timedtext") == 3  # limiter again on the retry


async def test_persistent_network_failure_becomes_retryable_upstream_error(deps, api, slept):
    api.list_errors.extend([requests.exceptions.ConnectTimeout("t")] * 5)
    with pytest.raises(YTSMError) as raised:
        await transcripts.load_transcript(deps, VID)
    assert raised.value.code is ErrorCode.UPSTREAM_ERROR
    assert raised.value.retryable is True
    assert api.list_calls == 3


async def test_non_transient_error_is_not_retried(deps, api):
    api.list_errors.append(VideoUnavailable(VID))
    with pytest.raises(YTSMError):
        await transcripts.load_transcript(deps, VID)
    assert api.list_calls == 1


async def test_proxy_only_when_configured(tmp_path, api, clock, slept):
    api.add("tr", generated=True)
    d = build_deps(
        Settings(cache_dir=str(tmp_path / "p"), timedtext_rps=1000.0, proxy_url="http://px:1")
    )
    await transcripts.load_transcript(d, VID)
    assert api.proxy_urls == ["http://px:1"]
    d2 = build_deps(Settings(cache_dir=str(tmp_path / "q"), timedtext_rps=1000.0))
    await transcripts.load_transcript(d2, VID)
    assert api.proxy_urls[-1] is None


async def test_corrupt_cache_payload_falls_back_to_network(deps, api):
    api.add("tr", generated=True)
    put_cached(deps.db, "transcripts", (VID, "tr", "auto", ""), {"nonsense": 1}, now=1_800_000_000)
    res = await transcripts.load_transcript(deps, VID)
    assert res.cached is False
    assert len(res.segments) == 3


async def test_refused_translation_does_not_trip_breaker_retry_or_cache(deps, api):
    api.add("tr", generated=True)
    api.translate_error = IpBlocked(VID)
    plain = await transcripts.load_transcript(deps, VID)  # cached untranslated transcript
    assert plain.cached is False

    with pytest.raises(YTSMError) as raised:
        await transcripts.load_transcript(deps, VID, translate_to="en")
    assert raised.value.code is ErrorCode.TRANSLATION_UNAVAILABLE
    assert raised.value.retryable is False
    translated_fetches = [c for c in api.calls if c[0] == "fetch" and c[2]]
    assert len(translated_fetches) == 1  # not retried

    # The breaker stayed closed: plain loads still work and the original is still cached.
    again = await transcripts.load_transcript(deps, VID)
    assert again.cached is True and again.meta.is_translation is False
    forced = await transcripts.load_transcript(deps, VID, refresh=True)
    assert forced.cached is False

    # The failed translation was not cached: the next attempt hits the network again.
    with pytest.raises(YTSMError):
        await transcripts.load_transcript(deps, VID, translate_to="en")
    assert len([c for c in api.calls if c[0] == "fetch" and c[2]]) == 2


@pytest.mark.parametrize(
    "failure", [IpBlocked(VID), requests.exceptions.ConnectionError("offline")]
)
async def test_expired_track_list_does_not_hide_a_cached_transcript(deps, api, clock, failure):
    api.add("en", generated=False)
    await transcripts.load_transcript(deps, VID)
    clock.t += 25 * 3600
    api.list_errors = [failure] * 20
    res = await transcripts.load_transcript(deps, VID)
    assert res.cached is True and res.segments
    with pytest.raises(YTSMError):
        await transcripts.load_transcript(deps, VID, refresh=True)


@pytest.mark.parametrize("failure", [TranscriptsDisabled(VID), VideoUnavailable(VID)])
async def test_expired_track_list_is_not_used_when_youtube_says_no(deps, api, clock, failure):
    api.add("en", generated=False)
    await transcripts.load_transcript(deps, VID)
    clock.t += 25 * 3600
    api.list_errors = [failure] * 20
    with pytest.raises(YTSMError):
        await transcripts.load_transcript(deps, VID)


@pytest.mark.parametrize("empty_list", [False, True])
async def test_no_transcript_hint_points_to_local_transcription(deps, api, empty_list):
    if not empty_list:
        api.list_errors = [TranscriptsDisabled(VID)]
    with pytest.raises(YTSMError) as exc:
        await transcripts.load_transcript(deps, VID)
    assert exc.value.code is ErrorCode.NO_TRANSCRIPT
    assert "transcribe_local" in exc.value.hint and "later" not in exc.value.hint


@pytest.mark.parametrize(
    "failure",
    [YouTubeDataUnparsable(VID), requests.exceptions.JSONDecodeError("Expecting value", "", 0)],
    ids=["html_page", "not_json"],
)
async def test_unreadable_page_does_not_hide_a_cached_transcript(deps, api, clock, failure):
    api.add("en", generated=False)
    await transcripts.load_transcript(deps, VID)
    clock.t += 25 * 3600
    api.list_errors = [failure] * 20
    assert (await transcripts.load_transcript(deps, VID)).cached is True
