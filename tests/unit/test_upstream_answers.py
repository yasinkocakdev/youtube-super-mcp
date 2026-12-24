"""Broken, empty or oddly shaped upstream answers become structured errors, never crashes."""

import json
from xml.etree.ElementTree import ParseError

import httpx
import pytest
import respx

from tests.fixtures.fake_ytt import FakeApi
from youtube_super_mcp.config import Settings
from youtube_super_mcp.core.chapters import parse_iso8601_duration
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.services import channels, comments, stats, transcripts, videos
from youtube_super_mcp.sources import timedtext
from youtube_super_mcp.sources.data_api import VIDEOS_URL
from youtube_super_mcp.sources.oembed import OEMBED_URL

VID = "abcdefghijk"
KEY = "AIzaSyTopSecretKey_0123456789"
BAD_BODIES = ["", "<html>consent</html>", '{"items": [', "[1]", '"text"']


def make(tmp_path, key=None):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=key, timedtext_rps=1000.0))


def assert_upstream(exc_info):
    assert exc_info.value.code is ErrorCode.UPSTREAM_ERROR
    assert exc_info.value.hint


@pytest.mark.parametrize("error", [ParseError("no element found"), KeyError("name")])
@pytest.mark.parametrize("stage", ["list", "fetch"])
async def test_unreadable_caption_data(tmp_path, monkeypatch, error, stage):
    api = FakeApi()
    api.add("en", generated=False)
    if stage == "list":
        api.list_errors = [error] * 5
    else:
        api.fetch_error = error
    monkeypatch.setattr(timedtext, "_make_api", lambda proxy_url: api)
    with pytest.raises(YTSMError) as exc:
        await transcripts.load_transcript(make(tmp_path), VID)
    assert_upstream(exc)


@respx.mock
@pytest.mark.parametrize("body", [*BAD_BODIES, "{}"])
async def test_unreadable_oembed_answer(tmp_path, body):
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, text=body))
    with pytest.raises(YTSMError) as exc:
        await videos.load_video_info(make(tmp_path), VID)
    assert_upstream(exc)


@respx.mock
@pytest.mark.parametrize(
    "body",
    [*BAD_BODIES, '{"items": "x"}', '{"items": [1]}', '{"items": [{"snippet": "x"}]}'],
)
async def test_unreadable_data_api_answer(tmp_path, body):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, text=body))
    deps = make(tmp_path, KEY)
    with pytest.raises(YTSMError) as exc:
        await videos.load_video_info(deps, VID)
    assert_upstream(exc)
    assert await videos.load_chapters(deps, VID) == []  # chapters stay optional


def test_duration_with_weeks():
    assert parse_iso8601_duration("P1W1DT2H") == 8 * 86400 + 7200
    assert parse_iso8601_duration("P1W") == 604800


ODD_ITEM = {
    "id": VID,
    "snippet": {"title": "T"},
    "contentDetails": {"duration": "soon"},
    "statistics": {"viewCount": "n/a", "likeCount": 1e999, "commentCount": [1]},
}


@respx.mock
async def test_unparsable_numbers_become_none(tmp_path):
    respx.get(url__startswith=VIDEOS_URL).mock(
        return_value=httpx.Response(200, content=json.dumps({"items": [ODD_ITEM]}))
    )
    deps = make(tmp_path, KEY)
    info = await videos.load_video_info(deps, VID)
    assert (info.views, info.likes, info.comments, info.duration_s) == (None, None, None, None)
    row = (await stats.snapshot(deps, [VID])).stored[0]
    assert (row.views, row.likes, row.comments) == (None, None, None)
    item = stats._trending_item(1, ODD_ITEM)
    assert (item.views, item.duration_s) == (None, None)
    channel = channels._channel_from_item({"id": "UC1", "statistics": {"viewCount": "n/a"}})
    assert channel.view_count is None
    thread = {"snippet": {"totalReplyCount": "n/a", "topLevelComment": {"id": "c"}}}
    assert comments._thread(VID, thread, False).reply_count == 0


@respx.mock
async def test_unparsable_duration_in_detailed_listing(tmp_path):
    playlist = {"items": [{"contentDetails": {"videoId": VID}, "snippet": {"title": "T"}}]}
    respx.get(url__startswith=channels_url("playlistItems")).mock(
        return_value=httpx.Response(200, json=playlist)
    )
    respx.get(url__startswith=VIDEOS_URL).mock(
        return_value=httpx.Response(200, content=json.dumps({"items": [ODD_ITEM]}))
    )
    listing = await channels.list_videos(
        make(tmp_path, KEY), "playlist", "PLabcdefgh1", details=True
    )
    assert (listing.items[0].duration_s, listing.items[0].views) == (None, None)


def channels_url(name):
    return f"https://www.googleapis.com/youtube/v3/{name}"
