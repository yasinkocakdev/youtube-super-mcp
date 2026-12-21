import httpx
import pytest
import respx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import ChannelLookup
from youtube_super_mcp.sources.channels_api import (
    CHANNELS_URL,
    PLAYLIST_ITEMS_URL,
    SEARCH_URL,
    VIDEOS_URL,
    fetch_channel_item,
    fetch_playlist_page,
    fetch_video_details,
    search_videos_page,
)

KEY = "AIzaSyTopSecretKey_0123456789"
UC = "UC" + "a" * 22


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))


@pytest.mark.parametrize(
    ("lookup", "param"),
    [
        (ChannelLookup("id", UC), ("id", UC)),
        (ChannelLookup("handle", "@abc"), ("forHandle", "@abc")),
        (ChannelLookup("user", "OldName"), ("forUsername", "OldName")),
    ],
)
@respx.mock
async def test_channels_list_param_per_kind(deps, lookup, param):
    route = respx.get(CHANNELS_URL).mock(
        return_value=httpx.Response(200, json={"items": [{"id": UC}]})
    )
    item = await fetch_channel_item(deps, lookup)
    assert item == {"id": UC}
    q = route.calls[0].request.url.params
    assert q[param[0]] == param[1]
    assert q["part"] == "snippet,statistics,contentDetails"
    assert KEY not in str(route.calls[0].request.url)
    assert route.calls[0].request.headers["X-Goog-Api-Key"] == KEY


@respx.mock
async def test_channels_list_empty_is_not_found(deps):
    respx.get(CHANNELS_URL).mock(return_value=httpx.Response(200, json={"pageInfo": {}}))
    with pytest.raises(YTSMError) as exc:
        await fetch_channel_item(deps, ChannelLookup("handle", "@nobody"))
    assert exc.value.code == ErrorCode.NOT_FOUND
    assert KEY not in exc.value.message + exc.value.hint


@respx.mock
async def test_playlist_page_params(deps):
    route = respx.get(PLAYLIST_ITEMS_URL).mock(
        return_value=httpx.Response(200, json={"items": [], "nextPageToken": "T2"})
    )
    body = await fetch_playlist_page(deps, "PLx", "T1")
    assert body["nextPageToken"] == "T2"
    q = route.calls[0].request.url.params
    assert (q["playlistId"], q["maxResults"], q["pageToken"]) == ("PLx", "50", "T1")
    assert q["part"] == "snippet,contentDetails"
    await fetch_playlist_page(deps, "PLx", None)
    assert "pageToken" not in route.calls[1].request.url.params


@respx.mock
async def test_missing_playlist_is_not_found(deps):
    body = {"error": {"code": 404, "message": "x", "errors": [{"reason": "playlistNotFound"}]}}
    respx.get(PLAYLIST_ITEMS_URL).mock(return_value=httpx.Response(404, json=body))
    with pytest.raises(YTSMError) as exc:
        await fetch_playlist_page(deps, "PLx", None)
    assert exc.value.code == ErrorCode.NOT_FOUND


@respx.mock
async def test_search_params_and_search_bucket(deps):
    route = respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    await search_videos_page(
        deps,
        "cats",
        order="date",
        published_after="2024-01-01T00:00:00Z",
        published_before="2024-02-01T00:00:00Z",
        region_code="US",
        relevance_language="en",
        page_token="P",
    )
    q = route.calls[0].request.url.params
    assert q["type"] == "video"
    assert q["part"] == "snippet"
    assert q["maxResults"] == "50"
    assert q["q"] == "cats"
    assert q["order"] == "date"
    assert q["publishedAfter"] == "2024-01-01T00:00:00Z"
    assert q["publishedBefore"] == "2024-02-01T00:00:00Z"
    assert q["regionCode"] == "US"
    assert q["relevanceLanguage"] == "en"
    assert q["pageToken"] == "P"
    usage = deps.ledger.usage()
    assert usage["search"]["used"] == 1
    assert usage["general"]["used"] == 0


@respx.mock
async def test_video_details_batches_of_50(deps):
    def reply(request):
        ids = request.url.params["id"].split(",")
        items = [{"id": i, "contentDetails": {"duration": "PT1M"}} for i in ids]
        return httpx.Response(200, json={"items": items})

    route = respx.get(VIDEOS_URL).mock(side_effect=reply)
    ids = [f"v{n:010d}" for n in range(75)]
    details = await fetch_video_details(deps, ids)
    assert route.call_count == 2
    assert len(route.calls[0].request.url.params["id"].split(",")) == 50
    assert route.calls[0].request.url.params["part"] == "contentDetails,statistics"
    assert set(details) == set(ids)
    assert deps.ledger.usage()["general"]["used"] == 2
    assert await fetch_video_details(deps, []) == {}
