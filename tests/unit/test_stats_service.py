import httpx
import pytest
import respx

from youtube_super_mcp.cache.db import _migrations, open_db
from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.services.stats import get_trending, history, snapshot
from youtube_super_mcp.sources.trending_api import VIDEOS_URL

KEY = "AIzaSyTopSecretKey_0123456789"
DAY = 86400


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))


def vid(n):
    return f"vid{n:08d}"


def trend_item(n, duration="PT10M"):
    return {
        "id": vid(n),
        "snippet": {
            "title": f"T{n}",
            "channelId": "UCx",
            "channelTitle": "Chan",
            "publishedAt": "2024-01-01T00:00:00Z",
        },
        "contentDetails": {"duration": duration},
        "statistics": {"viewCount": str(n * 100), "likeCount": "5", "commentCount": "2"},
    }


def pages_responder(total):
    def respond(request):
        token = request.url.params.get("pageToken")
        start = int(token) if token else 0
        end = min(start + 50, total)
        body = {"items": [trend_item(i) for i in range(start, end)]}
        if end < total:
            body["nextPageToken"] = str(end)
        return httpx.Response(200, json=body)

    return respond


@respx.mock
async def test_trending_pages_to_limit(deps):
    route = respx.get(VIDEOS_URL).mock(side_effect=pages_responder(200))
    result = await get_trending(deps, "tr", None, 120)
    assert len(result.items) == 120
    assert route.call_count == 3
    assert result.quota == {"general": 3}
    assert [i.rank for i in result.items] == list(range(1, 121))
    assert result.region_code == "TR"
    assert route.calls[0].request.url.params["regionCode"] == "TR"


@respx.mock
async def test_trending_item_fields_and_is_short(deps):
    respx.get(VIDEOS_URL).mock(
        return_value=httpx.Response(
            200, json={"items": [trend_item(1, "PT10M"), trend_item(2, "PT45S")]}
        )
    )
    result = await get_trending(deps, limit=5)
    a, b = result.items
    assert a.duration_s == 600 and a.is_short is False
    assert b.duration_s == 45 and b.is_short is None
    assert a.link == f"https://www.youtube.com/watch?v={vid(1)}"
    assert (a.views, a.likes, a.comments, a.channel_title) == (100, 5, 2, "Chan")


@respx.mock
async def test_trending_category_and_stops_without_next_page(deps):
    route = respx.get(VIDEOS_URL).mock(side_effect=pages_responder(10))
    result = await get_trending(deps, "US", "20", 100)
    assert len(result.items) == 10 and route.call_count == 1
    assert route.calls[0].request.url.params["videoCategoryId"] == "20"
    assert result.category_id == "20"


@respx.mock
@pytest.mark.parametrize("region", ["USA", "1", "", "U$"])
async def test_trending_bad_region_before_request(deps, region):
    route = respx.get(VIDEOS_URL)
    with pytest.raises(YTSMError) as exc:
        await get_trending(deps, region)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT
    assert not route.called


@pytest.mark.parametrize("limit", [0, 201])
async def test_trending_bad_limit(deps, limit):
    with pytest.raises(YTSMError) as exc:
        await get_trending(deps, "US", None, limit)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


async def test_trending_missing_key(tmp_path):
    d = build_deps(Settings(cache_dir=str(tmp_path)))
    with pytest.raises(YTSMError) as exc:
        await get_trending(d)
    assert exc.value.code == ErrorCode.API_KEY_MISSING


def stat_item(video_id, views, likes=None, comments="1"):
    stats = {"viewCount": str(views)}
    if likes is not None:
        stats["likeCount"] = str(likes)
    if comments is not None:
        stats["commentCount"] = comments
    return {"id": video_id, "contentDetails": {"duration": "PT1M"}, "statistics": stats}


def details_responder(missing=()):
    def respond(request):
        ids = request.url.params["id"].split(",")
        items = [stat_item(i, 1000, 10) for i in ids if i not in missing]
        return httpx.Response(200, json={"items": items})

    return respond


@respx.mock
async def test_snapshot_batches_75_ids_in_two_calls(deps):
    route = respx.get(VIDEOS_URL).mock(side_effect=details_responder())
    result = await snapshot(deps, [vid(i) for i in range(75)], now=lambda: 1000.0)
    assert route.call_count == 2
    assert len(result.stored) == 75 and result.taken_at == 1000
    assert result.quota == {"general": 2}
    assert deps.db.execute("SELECT COUNT(*) FROM video_stats").fetchone()[0] == 75
    assert KEY not in str(route.calls[0].request.url)


@respx.mock
async def test_snapshot_dedupes_and_parses_urls(deps):
    route = respx.get(VIDEOS_URL).mock(side_effect=details_responder())
    refs = [vid(1), f"https://youtu.be/{vid(1)}?t=3", vid(2)]
    result = await snapshot(deps, refs)
    assert [r.video_id for r in result.stored] == [vid(1), vid(2)]
    assert route.calls[0].request.url.params["id"] == f"{vid(1)},{vid(2)}"


@respx.mock
async def test_snapshot_not_found_and_hidden_likes(deps):
    respx.get(VIDEOS_URL).mock(
        return_value=httpx.Response(
            200, json={"items": [stat_item(vid(1), 50, likes=None, comments=None)]}
        )
    )
    result = await snapshot(deps, [vid(1), vid(2)])
    assert result.not_found == [vid(2)]
    row = result.stored[0]
    assert (row.views, row.likes, row.comments) == (50, None, None)
    stored = deps.db.execute("SELECT views, likes, comments FROM video_stats").fetchall()
    assert stored == [(50, None, None)]


@pytest.mark.parametrize("count", [0, 501])
async def test_snapshot_count_bounds(deps, count):
    with pytest.raises(YTSMError) as exc:
        await snapshot(deps, [vid(i) for i in range(count)])
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


@respx.mock
async def test_snapshot_invalid_ref(deps):
    with pytest.raises(YTSMError) as exc:
        await snapshot(deps, ["nonsense url"])
    assert exc.value.code == ErrorCode.INVALID_VIDEO_REF


async def test_snapshot_missing_key(tmp_path):
    d = build_deps(Settings(cache_dir=str(tmp_path)))
    with pytest.raises(YTSMError) as exc:
        await snapshot(d, [vid(1)])
    assert exc.value.code == ErrorCode.API_KEY_MISSING


def put(deps, video_id, taken_at, views, likes=None, comments=None):
    deps.db.execute(
        "INSERT INTO video_stats VALUES (?, ?, ?, ?, ?)",
        (video_id, taken_at, views, likes, comments),
    )
    deps.db.commit()


def test_history_deltas_and_views_per_day(deps):
    v = vid(1)
    put(deps, v, 0, 1000, 10, 5)
    put(deps, v, DAY, 1600, 14, 8)
    put(deps, v, 3 * DAY, 4000, None, 9)
    result = history(deps, [v])
    h = result.videos[0]
    assert [s.taken_at for s in h.snapshots] == [0, DAY, 3 * DAY]
    d1, d2 = h.deltas
    assert (d1.views_gained, d1.likes_gained, d1.comments_gained) == (600, 4, 3)
    assert d1.hours_elapsed == 24 and d1.views_per_day == 600
    assert d2.views_gained == 2400 and d2.likes_gained is None
    assert d2.hours_elapsed == 48 and d2.views_per_day == 1200
    assert h.overall.views_gained == 3000 and h.overall.views_per_day == 1000
    assert result.no_data == []


def test_history_single_snapshot_has_no_deltas(deps):
    put(deps, vid(1), 5, 10)
    h = history(deps, [vid(1)]).videos[0]
    assert h.deltas == [] and h.overall is None


def test_history_no_data_and_since_filter(deps):
    put(deps, vid(1), 0, 100)
    put(deps, vid(1), 10 * DAY, 500)
    put(deps, vid(1), 20 * DAY, 900)
    result = history(deps, [vid(1), vid(2)], since="1970-01-06")
    assert result.no_data == [vid(2)]
    assert [s.taken_at for s in result.videos[0].snapshots] == [10 * DAY, 20 * DAY]
    assert history(deps, [vid(1)], since="1971-01-01").no_data == [vid(1)]
    assert history(deps, [vid(1)], since="1970-01-11T00:00:00Z").videos[0].snapshots[
        0
    ].taken_at == (10 * DAY)


def test_history_bad_since(deps):
    with pytest.raises(YTSMError) as exc:
        history(deps, [vid(1)], since="yesterday")
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


def test_migration_gap_applies(tmp_path):
    versions = [v for v, _ in _migrations()]
    assert 5 in versions
    conn = open_db(tmp_path)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "video_stats" in tables
    applied = {r[0] for r in conn.execute("SELECT version FROM schema_version")}
    assert 5 in applied
