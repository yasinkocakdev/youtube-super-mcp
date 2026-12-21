import httpx
import pytest
import respx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources.trending_api import VIDEOS_URL, fetch_trending_page

KEY = "AIzaSyTopSecretKey_0123456789"


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))


@respx.mock
async def test_request_params_and_header_auth(deps):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    await fetch_trending_page(deps, "DE", "10", "TOKEN")
    request = route.calls.last.request
    q = dict(request.url.params)
    assert q == {
        "part": "snippet,contentDetails,statistics",
        "chart": "mostPopular",
        "regionCode": "DE",
        "maxResults": "50",
        "videoCategoryId": "10",
        "pageToken": "TOKEN",
    }
    assert KEY not in str(request.url)
    assert request.headers["X-Goog-Api-Key"] == KEY
    assert deps.ledger.usage()["general"]["used"] == 1


@respx.mock
async def test_optional_params_omitted(deps):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    await fetch_trending_page(deps, "US", None, None)
    q = dict(route.calls.last.request.url.params)
    assert "videoCategoryId" not in q and "pageToken" not in q


@respx.mock
async def test_video_chart_not_found_maps_to_invalid_argument(deps):
    body = {"error": {"code": 400, "message": "x", "errors": [{"reason": "videoChartNotFound"}]}}
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(400, json=body))
    with pytest.raises(YTSMError) as exc:
        await fetch_trending_page(deps, "ZZ", None, None)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT
    assert KEY not in str(exc.value)


async def test_missing_key(tmp_path):
    deps = build_deps(Settings(cache_dir=str(tmp_path)))
    with pytest.raises(YTSMError) as exc:
        await fetch_trending_page(deps, "US", None, None)
    assert exc.value.code == ErrorCode.API_KEY_MISSING
