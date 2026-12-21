import httpx
import pytest
import respx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.services.channels import get_channel, list_videos
from youtube_super_mcp.sources.channels_api import (
    CHANNELS_URL,
    PLAYLIST_ITEMS_URL,
    SEARCH_URL,
    VIDEOS_URL,
)

KEY = "AIzaSyTopSecretKey_0123456789"
UC = "UC" + "a" * 22
UPLOADS = "UU" + "a" * 22


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))


def channel_item(hidden=False):
    stats = {"viewCount": "999", "videoCount": "7", "hiddenSubscriberCount": hidden}
    if not hidden:
        stats["subscriberCount"] = "1500"
    return {
        "id": UC,
        "snippet": {
            "title": "Synthetic Channel",
            "description": "About it",
            "customUrl": "@synthetic",
            "publishedAt": "2015-05-05T00:00:00Z",
            "country": "DE",
            "thumbnails": {
                "default": {"url": "https://i/d.jpg"},
                "high": {"url": "https://i/h.jpg"},
            },
        },
        "statistics": stats,
        "contentDetails": {"relatedPlaylists": {"uploads": UPLOADS}},
    }


def mock_channel(hidden=False):
    return respx.get(CHANNELS_URL).mock(
        return_value=httpx.Response(200, json={"items": [channel_item(hidden)]})
    )


def vid(n: int) -> str:
    return f"vid{n:08d}"


def pl_item(n: int, title=None, video_id="auto"):
    vid_id = vid(n) if video_id == "auto" else video_id
    snippet = {
        "title": title or f"Video {n}",
        "publishedAt": "2024-01-01T00:00:00Z",
        "channelId": "UCplaylistowner",
        "videoOwnerChannelId": UC,
        "videoOwnerChannelTitle": "Synthetic Channel",
        "position": n,
        "resourceId": {"kind": "youtube#video", "videoId": vid_id} if vid_id else {},
    }
    return {
        "snippet": snippet,
        "contentDetails": {"videoId": vid_id, "videoPublishedAt": "2023-03-03T00:00:00Z"},
    }


def mock_playlist(total, bad=()):
    """Serve `total` items in pages of 50; token for page p is 'P<p>'."""

    def reply(request):
        token = request.url.params.get("pageToken")
        page = int(token[1:]) if token else 0
        start, end = page * 50, min(total, page * 50 + 50)
        items = []
        for n in range(start, end):
            if n in bad:
                items.append(pl_item(n, title="Private video" if n % 2 else "Deleted video"))
            else:
                items.append(pl_item(n))
        body = {"items": items}
        if end < total:
            body["nextPageToken"] = f"P{page + 1}"
        return httpx.Response(200, json=body)

    return respx.get(PLAYLIST_ITEMS_URL).mock(side_effect=reply)


@respx.mock
async def test_get_channel_by_handle_normalizes_and_caches(deps):
    route = mock_channel()
    first = await get_channel(deps, "https://www.youtube.com/@Synthetic")
    assert first.id == UC
    assert first.title == "Synthetic Channel"
    assert first.handle == "@synthetic"
    assert first.subscribers == 1500
    assert first.video_count == 7
    assert first.view_count == 999
    assert first.uploads_playlist_id == UPLOADS
    assert first.thumbnail == "https://i/h.jpg"
    assert first.link == f"https://www.youtube.com/channel/{UC}"
    assert first.country == "DE"
    assert first.cached is False
    assert route.calls[0].request.url.params["forHandle"] == "@synthetic"

    again = await get_channel(deps, "@Synthetic")
    by_id = await get_channel(deps, UC)  # id key is cached too
    assert again.cached is True and by_id.cached is True
    assert route.call_count == 1

    refreshed = await get_channel(deps, "@synthetic", refresh=True)
    assert refreshed.cached is False
    assert route.call_count == 2


@respx.mock
async def test_hidden_subscribers_are_null(deps):
    mock_channel(hidden=True)
    assert (await get_channel(deps, UC)).subscribers is None


@respx.mock
async def test_get_channel_not_found(deps):
    respx.get(CHANNELS_URL).mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(YTSMError) as exc:
        await get_channel(deps, "@ghost")
    assert exc.value.code == ErrorCode.NOT_FOUND


async def test_get_channel_custom_url_makes_no_request(deps):
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(CHANNELS_URL)
        with pytest.raises(YTSMError) as exc:
            await get_channel(deps, "youtube.com/c/Custom")
        assert exc.value.code == ErrorCode.NOT_FOUND
        assert route.call_count == 0


@respx.mock
async def test_channel_uploads_paging_has_no_gap_or_duplicate(deps):
    mock_channel()
    route = mock_playlist(130)
    search = respx.get(SEARCH_URL).mock(return_value=httpx.Response(500))

    first = await list_videos(deps, "channel", "@synthetic", limit=120)
    ids = [i.video_id for i in first.items]
    assert ids == [vid(n) for n in range(120)]
    assert first.next_cursor is not None
    assert route.call_count == 3
    assert first.items[0].position == 0
    assert first.items[0].channel_id == UC
    assert first.items[0].published_at == "2023-03-03T00:00:00Z"
    assert first.items[0].link == f"https://www.youtube.com/watch?v={vid(0)}"
    assert first.quota == {"general": 4}  # channels.list + 3 pages

    second = await list_videos(deps, "channel", "@synthetic", limit=120, cursor=first.next_cursor)
    ids += [i.video_id for i in second.items]
    assert ids == [vid(n) for n in range(130)]
    assert second.next_cursor is None
    assert second.quota == {"general": 1}  # channel cached; resumes mid-page 3 only
    assert search.call_count == 0


@respx.mock
async def test_limit_exactly_one_page_resumes_on_next_page(deps):
    mock_playlist(120)
    first = await list_videos(deps, "playlist", f"PL{'x' * 20}", limit=50)
    assert [i.video_id for i in first.items] == [vid(n) for n in range(50)]
    second = await list_videos(
        deps, "playlist", f"PL{'x' * 20}", limit=50, cursor=first.next_cursor
    )
    assert second.items[0].video_id == vid(50)


@respx.mock
async def test_skips_private_and_deleted(deps):
    mock_playlist(10, bad={2, 3, 4})
    res = await list_videos(deps, "playlist", f"PL{'x' * 20}", limit=50)
    assert res.skipped == 3
    assert [i.position for i in res.items] == [0, 1, 5, 6, 7, 8, 9]


@respx.mock
async def test_skips_entry_without_video_id(deps):
    respx.get(PLAYLIST_ITEMS_URL).mock(
        return_value=httpx.Response(200, json={"items": [pl_item(0, video_id=None), pl_item(1)]})
    )
    res = await list_videos(deps, "playlist", f"PL{'x' * 20}")
    assert res.skipped == 1 and len(res.items) == 1


@respx.mock
async def test_playlist_accepts_url_and_default_limit_is_50(deps):
    route = mock_playlist(80)
    res = await list_videos(deps, "playlist", f"https://www.youtube.com/playlist?list=PL{'x' * 20}")
    assert len(res.items) == 50
    assert route.calls[0].request.url.params["playlistId"] == f"PL{'x' * 20}"


@respx.mock
async def test_details_batch_75_videos_in_two_calls(deps):
    mock_playlist(75)

    def reply(request):
        ids = request.url.params["id"].split(",")
        items = [
            {
                "id": i,
                "contentDetails": {"duration": "PT45S" if i == vid(0) else "PT10M"},
                "statistics": {"viewCount": "42"},
            }
            for i in ids
        ]
        return httpx.Response(200, json={"items": items})

    vroute = respx.get(VIDEOS_URL).mock(side_effect=reply)
    res = await list_videos(deps, "playlist", f"PL{'x' * 20}", limit=75, details=True)
    assert vroute.call_count == 2
    assert res.items[0].duration_s == 45 and res.items[0].is_short is None
    assert res.items[1].duration_s == 600 and res.items[1].is_short is False
    assert res.items[1].views == 42
    assert res.quota == {"general": 4}  # 2 playlist pages + 2 details batches


@respx.mock
async def test_without_details_no_extra_fields(deps):
    mock_playlist(3)
    res = await list_videos(deps, "playlist", f"PL{'x' * 20}")
    assert res.items[0].duration_s is None and res.items[0].views is None
    assert res.items[0].is_short is None


def search_item(n):
    return {
        "id": {"kind": "youtube#video", "videoId": vid(n)},
        "snippet": {
            "publishedAt": "2024-02-02T00:00:00Z",
            "channelId": UC,
            "channelTitle": "Synthetic Channel",
            "title": f"Hit {n}",
        },
    }


@respx.mock
async def test_search_uses_search_bucket_and_options(deps):
    route = respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(
            200, json={"items": [search_item(n) for n in range(3)], "nextPageToken": "S2"}
        )
    )
    res = await list_videos(
        deps, "search", "cats", limit=3, order="date", region_code="US", relevance_language="en"
    )
    assert [i.title for i in res.items] == ["Hit 0", "Hit 1", "Hit 2"]
    assert res.items[0].position is None
    assert res.quota == {"search": 1}
    assert res.next_cursor is not None
    q = route.calls[0].request.url.params
    assert q["order"] == "date" and q["regionCode"] == "US" and q["q"] == "cats"
    nxt = await list_videos(deps, "search", "cats", limit=3, cursor=res.next_cursor, order="date")
    assert route.calls[1].request.url.params["pageToken"] == "S2"
    assert nxt.items


@pytest.mark.parametrize(
    "kwargs",
    [
        {"order": "date"},
        {"published_after": "2024-01-01T00:00:00Z"},
        {"published_before": "2024-01-01T00:00:00Z"},
        {"region_code": "US"},
        {"relevance_language": "en"},
    ],
)
async def test_search_only_options_rejected_for_other_sources(deps, kwargs):
    with pytest.raises(YTSMError) as exc:
        await list_videos(deps, "channel", "@synthetic", **kwargs)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


async def test_argument_validation(deps):
    for kwargs in (
        {"source": "bogus", "ref": "x"},
        {"source": "search", "ref": "  "},
        {"source": "search", "ref": "q", "limit": 0},
        {"source": "search", "ref": "q", "limit": 501},
        {"source": "search", "ref": "q", "order": "bogus"},
        {"source": "search", "ref": "q", "cursor": "not-a-cursor!"},
    ):
        with pytest.raises(YTSMError) as exc:
            await list_videos(deps, **kwargs)
        assert exc.value.code == ErrorCode.INVALID_ARGUMENT, kwargs


@respx.mock
async def test_cursor_from_another_listing_is_rejected(deps):
    mock_playlist(120)
    res = await list_videos(deps, "playlist", f"PL{'x' * 20}", limit=10)
    with pytest.raises(YTSMError) as exc:
        await list_videos(deps, "playlist", f"PL{'y' * 20}", cursor=res.next_cursor)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


async def test_api_key_missing(tmp_path):
    deps = build_deps(Settings(cache_dir=str(tmp_path)))
    with pytest.raises(YTSMError) as exc:
        await get_channel(deps, "@x")
    assert exc.value.code == ErrorCode.API_KEY_MISSING
    with pytest.raises(YTSMError) as exc2:
        await list_videos(deps, "playlist", f"PL{'x' * 20}")
    assert exc2.value.code == ErrorCode.API_KEY_MISSING


@respx.mock
async def test_key_never_in_request_url(deps):
    mock_channel()
    route = mock_playlist(3)
    await list_videos(deps, "channel", "@synthetic")
    for call in [*route.calls, *respx.calls]:
        assert KEY not in str(call.request.url)
