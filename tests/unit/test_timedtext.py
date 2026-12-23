import httpx
import pytest
import requests
from youtube_transcript_api import (
    AgeRestricted,
    InvalidVideoId,
    IpBlocked,
    NotTranslatable,
    PoTokenRequired,
    RequestBlocked,
    TranscriptsDisabled,
    TranslationLanguageNotAvailable,
    VideoUnavailable,
    VideoUnplayable,
    YouTubeDataUnparsable,
    YouTubeRequestFailed,
)

from tests.fixtures.fake_ytt import FakeApi
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources import timedtext
from youtube_super_mcp.sources.timedtext import TimedTextClient, TrackInfo, select_track


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()

    def factory(proxy_url):
        fake.proxy_urls.append(proxy_url)
        return fake

    monkeypatch.setattr(timedtext, "_make_api", factory)
    return fake


def t(code: str, kind: str) -> TrackInfo:
    return TrackInfo(language_code=code, name=code, kind=kind, translation_targets=())


def pick(tracks, languages, prefer):
    track = select_track(tracks, languages, prefer)
    return None if track is None else (track.language_code, track.kind)


ALL = [t("en", "manual"), t("tr", "manual"), t("en-GB", "auto"), t("tr", "auto"), t("de", "auto")]


@pytest.mark.parametrize(
    ("languages", "prefer", "expected"),
    [
        # manual first, any requested language in order, then auto
        (["en", "tr"], "manual", ("en", "manual")),
        (["tr", "en"], "manual", ("tr", "manual")),
        (["de", "tr"], "manual", ("tr", "manual")),
        (["de"], "manual", ("de", "auto")),  # falls back to auto
        # auto first
        (["en", "tr"], "auto", ("tr", "auto")),
        (["en-GB", "tr"], "auto", ("en-GB", "auto")),
        (["en"], "auto", ("en", "manual")),  # falls back to manual
        # any: language order is primary, manual before auto within a language
        (["tr", "en"], "any", ("tr", "manual")),
        (["de", "en"], "any", ("de", "auto")),
        (["fr"], "any", None),
        (["fr"], "manual", None),
        # languages=None: "en" first, then every available track
        (None, "manual", ("en", "manual")),
        (None, "auto", ("tr", "auto")),
        (None, "any", ("en", "manual")),
    ],
)
def test_select_track_matrix(languages, prefer, expected):
    assert pick(ALL, languages, prefer) == expected


def test_select_track_none_languages_uses_own_language_when_no_english():
    tracks = [t("tr", "auto")]
    assert pick(tracks, None, "manual") == ("tr", "auto")
    assert pick([], None, "manual") is None


def test_select_track_none_languages_manual_beats_english_auto():
    tracks = [t("tr", "manual"), t("en", "auto")]
    # Spec: manual in any requested language first; with languages=None that is ["en", *all].
    assert pick(tracks, None, "manual") == ("tr", "manual")


def test_list_tracks_maps_plain_data(api):
    api.add("en", generated=True, name="English (auto-generated)")
    api.add("tr", generated=False, name="Turkish", targets=())
    tracks = TimedTextClient(None).list_tracks("vid")
    assert [(x.language_code, x.name, x.kind, x.translatable) for x in tracks] == [
        ("tr", "Turkish", "manual", False),
        ("en", "English (auto-generated)", "auto", True),
    ]
    assert [tt.code for tt in tracks[1].translation_targets] == ["en", "tr", "de"]
    assert tracks[1].translation_targets[1].name == "Turkish"


def test_fetch_track_builds_segments(api):
    api.add("tr", generated=True, n=3)
    got = TimedTextClient(None).fetch_track("vid", "tr", "auto")
    assert got.language_code == "tr"
    assert [(s.id, s.start, s.end, s.text) for s in got.segments] == [
        (0, 0.0, 1.5, "tr 0 çğış"),
        (1, 2.0, 3.5, "tr 1 çğış"),
        (2, 4.0, 5.5, "tr 2 çğış"),
    ]


def test_fetch_track_reuses_listing_from_same_client(api):
    api.add("tr", generated=True)
    client = TimedTextClient(None)
    client.list_tracks("vid")
    client.fetch_track("vid", "tr", "auto")
    assert api.list_calls == 1
    client.fetch_track("vid", "tr", "auto")  # listing was consumed: lists again
    assert api.list_calls == 2


def test_fetch_track_translation(api):
    api.add("tr", generated=True)
    got = TimedTextClient(None).fetch_track("vid", "tr", "auto", translate_to="en")
    assert got.language_code == "en"
    assert got.language_name == "English"
    assert got.segments[0].text.startswith("en* 0")


def test_fetch_track_missing_track_is_language_not_available(api):
    api.add("tr", generated=True)
    with pytest.raises(YTSMError) as exc:
        TimedTextClient(None).fetch_track("vid", "en", "manual")
    assert exc.value.code is ErrorCode.LANGUAGE_NOT_AVAILABLE


def test_proxy_url_is_passed_to_api_factory(api):
    api.add("en", generated=False)
    TimedTextClient("http://proxy:3128").list_tracks("vid")
    assert api.proxy_urls == ["http://proxy:3128"]


def test_real_api_gets_generic_proxy_and_default_timeout():
    session_api = timedtext._make_api("http://proxy:3128")
    http = session_api._fetcher._http_client
    assert http.proxies["https"] == "http://proxy:3128"
    assert http.proxies["http"] == "http://proxy:3128"
    no_proxy = timedtext._make_api(None)
    assert not no_proxy._fetcher._http_client.proxies


def test_session_sets_default_timeout(monkeypatch):
    seen = {}

    def fake_request(self, method, url, **kwargs):
        seen.update(kwargs)
        return None

    monkeypatch.setattr(requests.Session, "request", fake_request)
    timedtext._TimeoutSession().get("http://x")
    assert seen["timeout"] == timedtext.REQUEST_TIMEOUT_S


@pytest.mark.parametrize(
    ("exc", "code", "retryable"),
    [
        (IpBlocked("vid"), ErrorCode.IP_BLOCKED, True),
        (RequestBlocked("vid"), ErrorCode.IP_BLOCKED, True),
        (VideoUnavailable("vid"), ErrorCode.VIDEO_UNAVAILABLE, False),
        (InvalidVideoId("vid"), ErrorCode.VIDEO_UNAVAILABLE, False),
        (VideoUnplayable("vid", "This video is private", []), ErrorCode.VIDEO_UNAVAILABLE, False),
        (
            VideoUnplayable("vid", "Sign in to confirm your age", []),
            ErrorCode.UPSTREAM_ERROR,
            False,
        ),
        (TranscriptsDisabled("vid"), ErrorCode.NO_TRANSCRIPT, False),
        (NotTranslatable("vid"), ErrorCode.LANGUAGE_NOT_AVAILABLE, False),
        (TranslationLanguageNotAvailable("vid"), ErrorCode.LANGUAGE_NOT_AVAILABLE, False),
        (AgeRestricted("vid"), ErrorCode.UPSTREAM_ERROR, False),
        (PoTokenRequired("vid"), ErrorCode.UPSTREAM_ERROR, False),
        (YouTubeDataUnparsable("vid"), ErrorCode.UPSTREAM_ERROR, False),
        (
            YouTubeRequestFailed("vid", requests.HTTPError("403 Client Error: Forbidden")),
            ErrorCode.UPSTREAM_ERROR,
            False,
        ),
        (requests.exceptions.InvalidURL("bad"), ErrorCode.UPSTREAM_ERROR, False),
    ],
)
def test_library_errors_are_mapped(api, exc, code, retryable):
    api.list_errors.append(exc)
    with pytest.raises(YTSMError) as raised:
        TimedTextClient(None).list_tracks("vid")
    assert raised.value.code is code
    assert raised.value.retryable is retryable
    assert raised.value.hint


def test_errors_during_fetch_are_mapped_too(api):
    api.add("en", generated=False)
    api.fetch_error = PoTokenRequired("vid")
    with pytest.raises(YTSMError) as raised:
        TimedTextClient(None).fetch_track("vid", "en", "manual")
    assert raised.value.code is ErrorCode.UPSTREAM_ERROR


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (requests.exceptions.ConnectionError("down"), httpx.ConnectError),
        (requests.exceptions.ConnectTimeout("slow"), httpx.TimeoutException),
        (requests.exceptions.ReadTimeout("slow"), httpx.TimeoutException),
        (
            YouTubeRequestFailed("vid", requests.HTTPError("503 Server Error: Unavailable")),
            httpx.NetworkError,
        ),
    ],
)
def test_transient_failures_become_httpx_errors_for_the_retry_helper(api, exc, expected):
    api.list_errors.append(exc)
    with pytest.raises(expected):
        TimedTextClient(None).list_tracks("vid")


def test_no_tracks_at_all_is_no_transcript(api):
    with pytest.raises(YTSMError) as raised:
        TimedTextClient(None).list_tracks("vid")
    assert raised.value.code is ErrorCode.NO_TRANSCRIPT


def test_blocked_translation_fetch_is_translation_unavailable(api):
    api.add("tr", generated=True)
    api.translate_error = IpBlocked("vid")
    with pytest.raises(YTSMError) as raised:
        TimedTextClient(None).fetch_track("vid", "tr", "auto", translate_to="en")
    err = raised.value
    assert err.code is ErrorCode.TRANSLATION_UNAVAILABLE
    assert err.retryable is False
    assert "'en'" in err.message and "vid" in err.message
    assert "translate_to" in err.hint and "yt-translate" in err.hint


def test_blocked_plain_fetch_stays_ip_blocked(api):
    api.add("tr", generated=True)
    api.translate_error = IpBlocked("vid")
    api.fetch_error = IpBlocked("vid")
    with pytest.raises(YTSMError) as raised:
        TimedTextClient(None).fetch_track("vid", "tr", "auto")
    assert raised.value.code is ErrorCode.IP_BLOCKED and raised.value.retryable is True
