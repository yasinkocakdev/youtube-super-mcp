"""Bad inputs and degraded sources give clear answers instead of crashes or silence."""

import base64
import json

import httpx
import pytest
import respx
from mcp import Client
from youtube_transcript_api import VideoUnplayable

from tests.fixtures.fake_ytt import FakeApi
from youtube_super_mcp.config import Settings, load_settings
from youtube_super_mcp.core import formats
from youtube_super_mcp.core.search import search_segments
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import Segment, TranscriptMeta, TranscriptResult
from youtube_super_mcp.refs import parse_channel_ref, parse_playlist_id, parse_video_id
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import channels, library, stats, transcripts, videos
from youtube_super_mcp.sources import timedtext
from youtube_super_mcp.sources.data_api import VIDEOS_URL

VID = "abcdefghijk"
SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"


def make(tmp_path, key="k"):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=key))


def assert_code(exc_info, code):
    assert exc_info.value.code is code


def segments(*texts):
    return [Segment(id=i, start=i * 5.0, end=i * 5.0 + 4, text=t) for i, t in enumerate(texts)]


# --- publish dates -----------------------------------------------------------------------


@respx.mock
@pytest.mark.parametrize(
    ("given", "sent"),
    [
        ("2026-01-01", "2026-01-01T00:00:00Z"),
        ("2026-01-01T12:30:00+03:00", "2026-01-01T09:30:00Z"),
        ("2026-01-01T12:30:00Z", "2026-01-01T12:30:00Z"),
    ],
)
async def test_publish_dates_are_sent_as_rfc3339(tmp_path, given, sent):
    route = respx.get(url__startswith=SEARCH_URL).mock(
        return_value=httpx.Response(200, json={"items": []})
    )
    await channels.list_videos(
        make(tmp_path), "search", "q", published_after=given, published_before=given
    )
    params = route.calls[0].request.url.params
    assert (params["publishedAfter"], params["publishedBefore"]) == (sent, sent)


@pytest.mark.parametrize("junk", ["yesterday", "2026-13-01", "01/02/2026"])
async def test_junk_publish_date_is_invalid_argument(tmp_path, junk):
    with pytest.raises(YTSMError) as exc:
        await channels.list_videos(make(tmp_path), "search", "q", published_after=junk)
    assert_code(exc, ErrorCode.INVALID_ARGUMENT)


# --- bad references, cursors and settings -------------------------------------------------


@pytest.mark.parametrize(
    ("parse", "ref", "code"),
    [
        (parse_video_id, f"http://[x/watch?v={VID}", ErrorCode.INVALID_VIDEO_REF),
        (parse_channel_ref, "http://[x/@name", ErrorCode.INVALID_ARGUMENT),
        (parse_playlist_id, "http://[x/?list=PLabcdefgh1", ErrorCode.INVALID_ARGUMENT),
    ],
)
def test_malformed_url_is_a_structured_error(parse, ref, code):
    with pytest.raises(YTSMError) as exc:
        parse(ref)
    assert_code(exc, code)


async def test_huge_offset_in_listing_cursor(tmp_path):
    raw = '{"s":"search:q","t":null,"o":1e999}'
    cursor = base64.urlsafe_b64encode(raw.encode()).decode()
    with pytest.raises(YTSMError) as exc:
        await channels.list_videos(make(tmp_path), "search", "q", cursor=cursor)
    assert_code(exc, ErrorCode.INVALID_ARGUMENT)


@pytest.mark.parametrize(
    "proxy",
    [
        "localhost:8080",
        "user:s3cret@host:1",
        "ftp://user:s3cret@host",
        "http://[s3cret",
        "http://",
        "socks5://h:1",
    ],
)
def test_bad_proxy_url_is_rejected_without_echoing_it(proxy):
    with pytest.raises(ValueError, match="YTSM_PROXY_URL") as exc:
        load_settings({"YTSM_PROXY_URL": proxy})
    assert "s3cret" not in str(exc.value) and exc.value.__suppress_context__


@pytest.mark.parametrize("proxy", ["http://u:p@h:1", "https://h:1"])
def test_good_proxy_url(proxy):
    assert load_settings({"YTSM_PROXY_URL": proxy}).proxy_url == proxy


@pytest.mark.parametrize("fmt", ["text", "segments", "srt", "vtt"])
def test_cursor_past_the_end(fmt):
    with pytest.raises(YTSMError) as exc:
        formats.render_page(segments("a", "b"), fmt, cursor=formats.encode_cursor(999999))
    assert_code(exc, ErrorCode.INVALID_ARGUMENT)


def test_unreadable_cursor_has_a_code():
    with pytest.raises(YTSMError) as exc:
        formats.decode_cursor("???")
    assert_code(exc, ErrorCode.INVALID_ARGUMENT)


# --- fuzzy search ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "texts", "starts"),
    [
        ("5", ("iPhone 5 review", "the 15 best", "5G"), [0.0]),
        ("C++", ("we use c today", "call me", "C++ rules"), [10.0]),
        ("C#", ("vitamin c is good", "car", "c# and .net"), [10.0]),
        ("c", ("vitamin c is good", "car"), [0.0]),
        ("猫", ("我喜欢猫和狗", "再见"), [0.0]),
        ("本", ("これは本です",), [0.0]),
        ("机器学习", ("今天讲机器学习基础", "再见"), [0.0]),
        ("a b", ("java bean", "plan a b now"), [5.0]),
    ],
)
def test_fuzzy_falls_back_to_keyword_matching(query, texts, starts):
    found = search_segments(segments(*texts), query, mode="fuzzy", context=0, limit=10)
    assert [h.start for h in found] == starts


# --- why chapters are missing ------------------------------------------------------------


@respx.mock
@pytest.mark.parametrize("strategy", ["auto", "chapters"])
async def test_rejected_key_is_named_in_warnings(tmp_path, monkeypatch, strategy):
    async def fake_transcript(deps, video_id, **kwargs):
        meta = TranscriptMeta(
            video_id=VID,
            language="en",
            language_name="English",
            kind="manual",
            is_translation=False,
            source="youtube-timedtext",
            fetched_at=1,
        )
        return TranscriptResult(meta=meta, segments=segments("hello"), cached=True)

    monkeypatch.setattr(transcripts, "load_transcript", fake_transcript)
    error = {"error": {"message": "API key not valid", "errors": [{"reason": "keyInvalid"}]}}
    respx.get(url__startswith=VIDEOS_URL).mock(return_value=httpx.Response(400, json=error))
    async with Client(create_server(make(tmp_path))) as client:
        for tool, args in (
            ("get_chunks", {"video": VID, "strategy": strategy}),
            ("get_moment_signals", {"video": VID}),
        ):
            result = await client.call_tool(tool, args)
            (warning,) = result.structured_content["warnings"]
            assert "UPSTREAM_ERROR" in warning and "rejected the API key" in warning, tool
            assert "no YouTube API key" not in json.dumps(warning)


# --- reasons and hints -------------------------------------------------------------------


@pytest.mark.parametrize(
    "reason",
    ["Something went wrong, see this page", "This video is not available in your language"],
)
def test_reason_containing_age_is_not_an_age_check(reason):
    error = timedtext.map_exception(VID, VideoUnplayable(VID, reason, []))
    assert error.code is ErrorCode.VIDEO_UNAVAILABLE and reason in error.message


@pytest.mark.parametrize("reason", ["Sign in to confirm your age", "Please log in", "Age check"])
def test_sign_in_reasons_do_not_promise_a_future_feature(reason):
    error = timedtext.map_exception(VID, VideoUnplayable(VID, reason, []))
    assert error.code is ErrorCode.UPSTREAM_ERROR
    assert error.hint.endswith("Try a public video.")


@respx.mock
async def test_quota_hint_names_the_only_keyless_tool(tmp_path):
    error = {"error": {"errors": [{"reason": "quotaExceeded"}]}}
    respx.get(url__startswith=VIDEOS_URL).mock(return_value=httpx.Response(403, json=error))
    with pytest.raises(YTSMError) as exc:
        await videos.load_video_info(make(tmp_path), VID)
    assert "get_video_info also works without a key" in exc.value.hint
    assert "oEmbed fallback" not in exc.value.hint


# --- odd input ---------------------------------------------------------------------------

DEEP = base64.urlsafe_b64encode(b"[" * 200_000).decode()


def test_deeply_nested_transcript_cursor():
    with pytest.raises(YTSMError) as exc:
        formats.decode_cursor(DEEP)
    assert_code(exc, ErrorCode.INVALID_ARGUMENT)


async def test_deeply_nested_listing_cursor(tmp_path):
    with pytest.raises(YTSMError) as exc:
        await channels.list_videos(make(tmp_path), "search", "q", cursor=DEEP)
    assert_code(exc, ErrorCode.INVALID_ARGUMENT)


@respx.mock
@pytest.mark.parametrize(
    "options",
    [{"region_code": "x" * 1_000_000}, {"relevance_language": "\udcff"}],
    ids=["too_long", "lone_surrogate"],
)
async def test_value_that_cannot_be_sent(tmp_path, options):
    with pytest.raises(YTSMError) as exc:
        await channels.list_videos(make(tmp_path), "search", "q", **options)
    assert_code(exc, ErrorCode.INVALID_ARGUMENT)


def test_lone_surrogate_in_library_query(tmp_path):
    with pytest.raises(YTSMError) as exc:
        library.search_library(make(tmp_path), "a\udcff")
    assert_code(exc, ErrorCode.INVALID_ARGUMENT)


# --- echoed values -----------------------------------------------------------------------

HUGE = "x" * 100_000


@pytest.mark.parametrize(
    "call",
    [
        lambda d: channels.list_videos(d, HUGE, "q"),
        lambda d: channels.list_videos(d, "search", "q", order=HUGE),
        lambda d: channels.list_videos(d, "search", "q", published_after=HUGE),
        lambda d: stats.get_trending(d, HUGE),
        lambda d: stats.get_trending(d, "US", HUGE),
        lambda d: transcripts.load_transcript(d, VID, languages=[HUGE]),
        lambda d: transcripts.load_transcript(d, VID, translate_to=HUGE),
    ],
    ids=["source", "order", "date", "region", "category", "languages", "translate_to"],
)
async def test_errors_do_not_echo_huge_values(tmp_path, monkeypatch, call):
    api = FakeApi()
    api.add("en", generated=False)
    monkeypatch.setattr(timedtext, "_make_api", lambda proxy_url: api)
    with pytest.raises(YTSMError) as exc:
        await call(make(tmp_path))
    assert len(str(exc.value)) < 1000


def test_since_is_not_echoed_in_full(tmp_path):
    with pytest.raises(YTSMError) as exc:
        stats.history(make(tmp_path), [VID], HUGE)
    assert len(str(exc.value)) < 1000
