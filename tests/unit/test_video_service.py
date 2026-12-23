import json
import time
from pathlib import Path

import httpx
import pytest
import respx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.services.videos import load_chapters, load_video_info
from youtube_super_mcp.sources.data_api import VIDEOS_URL
from youtube_super_mcp.sources.oembed import OEMBED_URL

KEY = "AIzaSyTopSecretKey_0123456789"
VID = "abcdefghijk"
FIXTURE = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "videos_list_full.json").read_text()
)
OEMBED = {
    "title": "oEmbed title",
    "author_name": "oEmbed Author",
    "author_url": "https://www.youtube.com/@author",
    "thumbnail_url": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg",
}


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))


@pytest.fixture
def keyless(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path)))


def used(d):
    return d.ledger.usage()["general"]["used"]


def fixture_with(**changes):
    data = json.loads(json.dumps(FIXTURE))
    item = data["items"][0]
    for path, value in changes.items():
        section, field = path.split("__")
        if value is None:
            item[section].pop(field, None)
        else:
            item[section][field] = value
    return data


@respx.mock
async def test_full_mapping(deps):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    info = await load_video_info(deps, VID)
    assert info.video_id == VID
    assert info.url == f"https://www.youtube.com/watch?v={VID}"
    assert info.title == "Synthetic talk about models"
    assert info.description.startswith("A synthetic description.")
    assert info.channel.id == "UCsyntheticchannel0000001"
    assert info.channel.title == "Synthetic Channel"
    assert info.channel.url == "https://www.youtube.com/channel/UCsyntheticchannel0000001"
    assert info.published_at == "2023-11-22T18:00:00Z"
    assert info.duration_s == 25 * 60 + 10
    assert (info.views, info.likes, info.comments) == (1234567, 4321, 99)
    assert info.tags == ["llm", "talk"]
    assert info.category_id == "28"
    assert info.default_language == "en"
    assert info.default_audio_language == "en-US"
    assert info.thumbnails == "https://img.example/maxres.jpg"
    assert [(c.start, c.end, c.title) for c in info.chapters] == [
        (0, 300, "Giriş"),
        (300, 1230, "Büyük Dil Modelleri"),
        (1230, 1510, "Sonuç"),
    ]
    assert info.source == "data_api"
    assert info.warnings == []
    assert info.cached is False
    assert info.is_short is False  # 1510 s > 180
    assert abs(info.fetched_at - time.time()) < 5
    assert used(deps) == 1


@respx.mock
async def test_hidden_likes_and_missing_fields_are_none(deps):
    data = fixture_with(statistics__likeCount=None, snippet__tags=None, snippet__thumbnails=None)
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=data))
    info = await load_video_info(deps, VID)
    assert info.likes is None
    assert info.tags == []
    assert info.thumbnails is None


@respx.mock
async def test_cache_hit_has_no_network_and_no_quota(deps):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    await load_video_info(deps, VID)
    again = await load_video_info(deps, VID)
    assert again.cached is True
    assert again.title == "Synthetic talk about models"
    assert route.call_count == 1
    assert used(deps) == 1


@respx.mock
async def test_cache_hit_works_with_exhausted_quota(deps):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    await load_video_info(deps, VID)
    for _ in range(10_000):
        deps.ledger.record("videos.list")
    assert (await load_video_info(deps, VID)).cached is True


@respx.mock
async def test_refresh_bypasses_cache(deps):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    await load_video_info(deps, VID)
    info = await load_video_info(deps, VID, refresh=True)
    assert info.cached is False
    assert route.call_count == 2


@respx.mock
async def test_cache_expires_after_six_hours(deps):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    await load_video_info(deps, VID)
    old = int(time.time()) - 6 * 3600 - 60
    deps.db.execute("UPDATE videos SET fetched_at = ?", (old,))
    deps.db.commit()
    assert (await load_video_info(deps, VID)).cached is False
    assert route.call_count == 2


@respx.mock
@pytest.mark.parametrize(
    ("iso", "hint", "expected"),
    [
        ("PT55S", True, True),
        ("PT55S", None, None),
        ("PT55S", False, None),
        ("PT3M", None, None),
        ("PT3M1S", None, False),
        ("PT3M1S", True, True),
        ("PT15M27S", None, False),
    ],
)
async def test_is_short_rules(deps, iso, hint, expected):
    respx.get(VIDEOS_URL).mock(
        return_value=httpx.Response(200, json=fixture_with(contentDetails__duration=iso))
    )
    info = await load_video_info(deps, VID, is_short_hint=hint, refresh=True)
    assert info.is_short is expected


@respx.mock
async def test_is_short_hint_applies_on_cache_hit(deps):
    data = fixture_with(contentDetails__duration="PT55S")
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=data))
    assert (await load_video_info(deps, VID)).is_short is None
    assert (await load_video_info(deps, VID, is_short_hint=True)).is_short is True


@respx.mock
async def test_without_key_uses_oembed_with_warning(keyless):
    api = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=OEMBED))
    info = await load_video_info(keyless, VID)
    assert api.call_count == 0
    assert info.source == "oembed"
    assert info.title == "oEmbed title"
    assert info.channel.title == "oEmbed Author"
    assert info.channel.url == "https://www.youtube.com/@author"
    assert info.channel.id is None
    assert info.thumbnails == OEMBED["thumbnail_url"]
    for field in (
        "description",
        "published_at",
        "duration_s",
        "views",
        "likes",
        "comments",
        "category_id",
        "default_language",
        "default_audio_language",
        "is_short",
    ):
        assert getattr(info, field) is None, field
    assert info.tags == [] and info.chapters == []
    assert len(info.warnings) == 1
    warning = info.warnings[0]
    assert warning["code"] == "API_KEY_MISSING"
    assert "YOUTUBE_API_KEY" in warning["hint"]
    assert used(keyless) == 0


@respx.mock
async def test_keyless_result_is_cached_for_one_hour(keyless):
    route = respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=OEMBED))
    await load_video_info(keyless, VID)
    again = await load_video_info(keyless, VID, is_short_hint=True)
    assert (again.cached, again.source, again.is_short) == (True, "oembed", True)
    assert again.warnings[0]["code"] == "API_KEY_MISSING"
    assert (await load_video_info(keyless, VID)).is_short is None  # the hint is not stored
    assert route.call_count == 1
    assert (await load_video_info(keyless, VID, refresh=True)).cached is False
    assert route.call_count == 2
    keyless.db.execute("UPDATE videos SET fetched_at = fetched_at - 3660")
    keyless.db.execute("UPDATE videos SET payload = json_set(payload, '$.fetched_at', fetched_at)")
    keyless.db.commit()
    assert (await load_video_info(keyless, VID)).cached is False
    assert route.call_count == 3


@respx.mock
async def test_adding_a_key_ignores_the_cached_oembed_result(tmp_path):
    keyless = build_deps(Settings(cache_dir=str(tmp_path)))
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=OEMBED))
    await load_video_info(keyless, VID)
    keyed = build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))
    api = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    assert [c.title for c in await load_chapters(keyed, VID)][0] == "Giriş"
    assert api.call_count == 1
    assert (await load_video_info(keyed, VID)).source == "data_api"


@respx.mock
async def test_short_ref_hint_without_key_gives_true(keyless):
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=OEMBED))
    info = await load_video_info(keyless, VID, is_short_hint=True)
    assert info.is_short is True


@respx.mock
async def test_load_chapters_from_api_then_cache(deps):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    first = await load_chapters(deps, VID)
    second = await load_chapters(deps, VID)
    assert [c.title for c in first] == ["Giriş", "Büyük Dil Modelleri", "Sonuç"]
    assert second == first
    assert route.call_count == 1


@respx.mock
async def test_load_chapters_without_key_is_empty_and_free(keyless):
    api = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    oe = respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=OEMBED))
    assert await load_chapters(keyless, VID) == []
    assert api.call_count == 0 and oe.call_count == 0


@respx.mock
async def test_load_chapters_empty_when_quota_exhausted(deps):
    for _ in range(10_000):
        deps.ledger.record("videos.list")
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    assert await load_chapters(deps, VID) == []
    assert route.call_count == 0


@respx.mock
async def test_load_chapters_empty_on_upstream_error(deps, monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr("youtube_super_mcp.sources.data_api.RETRY_SLEEP", no_sleep)
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(500))
    assert await load_chapters(deps, VID) == []


@respx.mock
async def test_load_chapters_unavailable_video_still_raises(deps):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    with pytest.raises(YTSMError) as exc:
        await load_chapters(deps, VID)
    assert exc.value.code is ErrorCode.VIDEO_UNAVAILABLE


@respx.mock
async def test_load_chapters_empty_for_video_without_chapters(deps):
    data = fixture_with(snippet__description="no timestamps here")
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=data))
    assert await load_chapters(deps, VID) == []


@respx.mock
async def test_keyless_refresh_keeps_a_fresh_full_row(tmp_path):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=OEMBED))
    await load_video_info(build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY)), VID)
    keyless = build_deps(Settings(cache_dir=str(tmp_path)))
    assert (await load_video_info(keyless, VID, refresh=True)).source == "oembed"
    assert (await load_video_info(keyless, VID)).source == "data_api"
    keyless.db.execute("UPDATE videos SET fetched_at = fetched_at - 7 * 3600")
    keyless.db.commit()
    await load_video_info(keyless, VID, refresh=True)  # the full row has expired: replaced
    assert (await load_video_info(keyless, VID)).source == "oembed"
