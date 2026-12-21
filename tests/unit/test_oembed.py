import httpx
import pytest
import respx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources.oembed import OEMBED_URL, fetch_oembed

PAYLOAD = {
    "title": "A title",
    "author_name": "An Author",
    "author_url": "https://www.youtube.com/@author",
    "thumbnail_url": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg",
    "type": "video",
}


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path)))


@respx.mock
async def test_fetch_oembed_ok(deps):
    route = respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=PAYLOAD))
    info = await fetch_oembed(deps, "abcdefghijk")
    assert info.title == "A title"
    assert info.author_name == "An Author"
    assert info.author_url == "https://www.youtube.com/@author"
    assert info.thumbnail_url.endswith("hqdefault.jpg")
    request = route.calls[0].request
    assert request.url.params["url"] == "https://www.youtube.com/watch?v=abcdefghijk"
    assert request.url.params["format"] == "json"
    assert "key" not in request.url.params
    assert deps.ledger.usage()["general"]["used"] == 0


@respx.mock
@pytest.mark.parametrize("status", [401, 403, 404])
async def test_unavailable_statuses(deps, status):
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(status, text="nope"))
    with pytest.raises(YTSMError) as exc:
        await fetch_oembed(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.VIDEO_UNAVAILABLE
    assert "private" in exc.value.hint and "embedding" in exc.value.hint


@respx.mock
async def test_other_status_is_upstream_error(deps):
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(400, text="bad"))
    with pytest.raises(YTSMError) as exc:
        await fetch_oembed(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.UPSTREAM_ERROR


@respx.mock
async def test_network_error_is_retryable_upstream_error(deps, monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr("youtube_super_mcp.sources.oembed.RETRY_SLEEP", no_sleep)
    respx.get(OEMBED_URL).mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(YTSMError) as exc:
        await fetch_oembed(deps, "abcdefghijk")
    assert exc.value.code is ErrorCode.UPSTREAM_ERROR
    assert exc.value.retryable is True
