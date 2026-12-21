import json
from pathlib import Path

import httpx
import pytest
import respx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources.data_api import VIDEOS_URL, fetch_video_item, get_json

KEY = "AIzaSyTopSecretKey_0123456789"
FIXTURE = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "videos_list_full.json").read_text()
)


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))


@pytest.fixture(autouse=True)
def fast_retry(monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr("youtube_super_mcp.sources.data_api.RETRY_SLEEP", no_sleep)


def error_body(reason, message="msg", code=403):
    return {"error": {"code": code, "message": message, "errors": [{"reason": reason}]}}


def used(deps):
    return deps.ledger.usage()["general"]["used"]


@respx.mock
async def test_fetch_ok_sends_expected_request_and_records_quota(deps):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    item = await fetch_video_item(deps, "abcdefghijk")
    assert item["snippet"]["title"] == "Synthetic talk about models"
    request = route.calls[0].request
    params = request.url.params
    assert params["part"] == "snippet,contentDetails,statistics"
    assert params["id"] == "abcdefghijk"
    # The key travels in a header, never in the URL (httpx logs request URLs at INFO).
    assert "key" not in params
    assert KEY not in str(request.url)
    assert request.headers["X-Goog-Api-Key"] == KEY
    assert used(deps) == 1


@respx.mock
async def test_empty_items_is_video_unavailable_and_still_costs_quota(deps):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.VIDEO_UNAVAILABLE
    assert used(deps) == 1


@respx.mock
async def test_budget_exhausted_fails_fast_without_network(deps):
    for _ in range(10_000):
        deps.ledger.record("videos.list")
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.QUOTA_EXCEEDED
    assert route.call_count == 0


@respx.mock
@pytest.mark.parametrize("reason", ["quotaExceeded", "dailyLimitExceeded"])
async def test_google_quota_403(deps, reason):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(403, json=error_body(reason)))
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.QUOTA_EXCEEDED
    assert str(deps.ledger.reset_at().year) in exc.value.hint
    assert used(deps) == 1


@respx.mock
@pytest.mark.parametrize(
    ("status", "body"),
    [
        (400, error_body("keyInvalid", "API key not valid. Please pass a valid API key.", 400)),
        (403, error_body("accessNotConfigured", "API has not been used in project")),
        (400, error_body("badRequest", "API key not valid. Please pass a valid API key.", 400)),
    ],
)
async def test_invalid_key_or_api_not_enabled(deps, status, body):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(status, json=body))
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.UPSTREAM_ERROR
    assert "YOUTUBE_API_KEY" in exc.value.hint
    assert "YouTube Data API v3" in exc.value.hint


@respx.mock
async def test_other_4xx_is_upstream_error(deps):
    respx.get(VIDEOS_URL).mock(
        return_value=httpx.Response(400, json=error_body("invalidParameter", "bad id", 400))
    )
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.UPSTREAM_ERROR
    assert exc.value.retryable is False


@respx.mock
async def test_5xx_is_retried_then_retryable_upstream_error(deps):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(503, text="down"))
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.UPSTREAM_ERROR
    assert exc.value.retryable is True
    assert route.call_count == 3
    assert used(deps) == 3


@respx.mock
async def test_recovers_after_transient_failure(deps):
    respx.get(VIDEOS_URL).mock(side_effect=[httpx.Response(500), httpx.Response(200, json=FIXTURE)])
    item = await fetch_video_item(deps, "abcdefghijk")
    assert item["id"] == "abcdefghijk"


@respx.mock
async def test_network_error_does_not_cost_quota(deps):
    respx.get(VIDEOS_URL).mock(side_effect=httpx.ConnectError(f"cannot reach ?key={KEY}"))
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    assert exc.value.retryable is True
    assert used(deps) == 0


@respx.mock
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(403, json=error_body("quotaExceeded", f"key={KEY} over quota")),
        httpx.Response(400, json=error_body("keyInvalid", f"bad key {KEY}", 400)),
        httpx.Response(403, json=error_body("other", f"echo {KEY}")),
        httpx.Response(503, text=f"https://x/?key={KEY}"),
        httpx.Response(200, json={"items": []}),
    ],
)
async def test_key_never_appears_in_errors(deps, response):
    respx.get(VIDEOS_URL).mock(return_value=response)
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    err = exc.value
    assert KEY not in str(err) and KEY not in err.message and KEY not in err.hint
    assert KEY not in repr(err.__cause__) and KEY not in repr(err.__context__)


async def test_missing_key_raises_api_key_missing(tmp_path):
    deps = build_deps(Settings(cache_dir=str(tmp_path)))
    with pytest.raises(YTSMError) as exc:
        await fetch_video_item(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.API_KEY_MISSING


PLAYLIST_URL = "https://www.googleapis.com/youtube/v3/playlistItems"


@respx.mock
async def test_get_json_generic_method_records_its_own_cost_and_hides_key(deps):
    route = respx.get(PLAYLIST_URL).mock(return_value=httpx.Response(200, json={"items": [1]}))
    body = await get_json(
        deps, "playlistItems.list", PLAYLIST_URL, {"part": "snippet"}, subject="playlist PL1"
    )
    assert body == {"items": [1]}
    request = route.calls[0].request
    assert request.headers["X-Goog-Api-Key"] == KEY and KEY not in str(request.url)
    assert used(deps) == 1


@respx.mock
async def test_get_json_error_names_the_subject(deps):
    respx.get(PLAYLIST_URL).mock(return_value=httpx.Response(404, json=error_body("notFound")))
    with pytest.raises(YTSMError) as exc:
        await get_json(deps, "playlistItems.list", PLAYLIST_URL, {}, subject="playlist PL1")
    assert exc.value.code is ErrorCode.UPSTREAM_ERROR
    assert "playlist PL1" in str(exc.value) and KEY not in str(exc.value)


async def test_get_json_without_key_is_api_key_missing(tmp_path):
    deps = build_deps(Settings(cache_dir=str(tmp_path)))
    with pytest.raises(YTSMError) as exc:
        await get_json(deps, "channels.list", "https://x.invalid", {}, subject="channel UC1")
    assert exc.value.code is ErrorCode.API_KEY_MISSING


@respx.mock
async def test_get_json_maps_known_reasons_to_caller_errors(deps):
    respx.get(PLAYLIST_URL).mock(
        return_value=httpx.Response(404, json=error_body("playlistNotFound", code=404))
    )
    mine = YTSMError(ErrorCode.NOT_FOUND, "no playlist", "check it")
    with pytest.raises(YTSMError) as exc:
        await get_json(
            deps,
            "playlistItems.list",
            PLAYLIST_URL,
            {},
            subject="playlist PL1",
            reasons={"playlistNotFound": lambda: mine},
        )
    assert exc.value is mine and exc.value.__context__ is None


@respx.mock
async def test_get_json_quota_reason_wins_over_caller_reasons(deps):
    respx.get(PLAYLIST_URL).mock(return_value=httpx.Response(403, json=error_body("quotaExceeded")))
    with pytest.raises(YTSMError) as exc:
        await get_json(
            deps,
            "playlistItems.list",
            PLAYLIST_URL,
            {},
            subject="x",
            reasons={"quotaExceeded": lambda: YTSMError(ErrorCode.NOT_FOUND, "m", "h")},
        )
    assert exc.value.code is ErrorCode.QUOTA_EXCEEDED
