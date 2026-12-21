import httpx
import pytest
import respx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources.comments_api import COMMENT_THREADS_URL, fetch_thread_page

KEY = "AIzaSyTopSecretKey_0123456789"


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))


def error_body(reason, code=403):
    return {"error": {"code": code, "message": "m", "errors": [{"reason": reason}]}}


@respx.mock
async def test_params_relevance_without_replies(deps):
    route = respx.get(COMMENT_THREADS_URL).mock(return_value=httpx.Response(200, json={}))
    await fetch_thread_page(deps, "abcdefghijk", order="relevance", include_replies=False)
    request = route.calls[0].request
    p = request.url.params
    assert p["part"] == "snippet"
    assert p["videoId"] == "abcdefghijk"
    assert p["maxResults"] == "100"
    assert p["order"] == "relevance"
    assert p["textFormat"] == "plainText"
    assert "pageToken" not in p
    assert "key" not in p
    assert KEY not in str(request.url)
    assert request.headers["X-Goog-Api-Key"] == KEY


@respx.mock
async def test_params_time_with_replies_and_page_token(deps):
    route = respx.get(COMMENT_THREADS_URL).mock(return_value=httpx.Response(200, json={}))
    await fetch_thread_page(
        deps, "abcdefghijk", order="time", include_replies=True, page_token="TOK"
    )
    p = route.calls[0].request.url.params
    assert p["part"] == "snippet,replies"
    assert p["order"] == "time"
    assert p["pageToken"] == "TOK"
    assert deps.ledger.usage()["general"]["used"] == 1


@respx.mock
async def test_comments_disabled(deps):
    respx.get(COMMENT_THREADS_URL).mock(
        return_value=httpx.Response(403, json=error_body("commentsDisabled"))
    )
    with pytest.raises(YTSMError) as exc:
        await fetch_thread_page(deps, "abcdefghijk", order="time", include_replies=False)
    assert exc.value.code is ErrorCode.COMMENTS_DISABLED
    assert KEY not in str(exc.value)


@respx.mock
async def test_video_not_found(deps):
    respx.get(COMMENT_THREADS_URL).mock(
        return_value=httpx.Response(404, json=error_body("videoNotFound", 404))
    )
    with pytest.raises(YTSMError) as exc:
        await fetch_thread_page(deps, "abcdefghijk", order="time", include_replies=False)
    assert exc.value.code is ErrorCode.VIDEO_UNAVAILABLE


@respx.mock
async def test_other_errors_stay_upstream(deps):
    respx.get(COMMENT_THREADS_URL).mock(
        return_value=httpx.Response(403, json=error_body("forbidden"))
    )
    with pytest.raises(YTSMError) as exc:
        await fetch_thread_page(deps, "abcdefghijk", order="time", include_replies=False)
    assert exc.value.code is ErrorCode.UPSTREAM_ERROR
