"""Live checks for get_video_info sources. Run with `pytest -m live`."""

import os

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.refs import parse_video_id
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services.videos import load_chapters, load_video_info
from youtube_super_mcp.sources.oembed import fetch_oembed

pytestmark = pytest.mark.live

TALK = "zjkBMFhNj_g"
TEDX = "iLAQaJH0Esw"
SHORT_URL = "https://www.youtube.com/shorts/rnZ_rEMj6ms"
API_KEY = os.environ.get("YOUTUBE_API_KEY")
needs_key = pytest.mark.skipif(not API_KEY, reason="YOUTUBE_API_KEY is not set")


@pytest.fixture
def keyless(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path)))


@pytest.fixture
def keyed(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=API_KEY))


@pytest.mark.parametrize("video_id", [TALK, TEDX, parse_video_id(SHORT_URL)])
async def test_oembed_live(keyless, video_id):
    info = await fetch_oembed(keyless, video_id)
    assert info.title
    assert info.author_name
    assert info.thumbnail_url


async def test_shorts_url_is_short_through_tool(tmp_path):
    server = create_server(build_deps(Settings(cache_dir=str(tmp_path))))
    async with Client(server) as client:
        result = await client.call_tool("get_video_info", {"video": SHORT_URL})
    assert result.is_error is False
    assert result.structured_content["is_short"] is True
    assert result.structured_content["source"] == "oembed"


async def test_keyless_load_video_info_warns(keyless):
    info = await load_video_info(keyless, TALK)
    assert info.warnings[0]["code"] == "API_KEY_MISSING"
    assert await load_chapters(keyless, TALK) == []


@needs_key
async def test_data_api_talk_has_21_chapters(keyed):
    info = await load_video_info(keyed, TALK)
    assert info.source == "data_api"
    assert info.duration_s == 59 * 60 + 48
    assert len(info.chapters) == 21
    assert info.chapters[0].start == 0
    assert info.is_short is False


@needs_key
async def test_data_api_tedx_has_no_chapters(keyed):
    info = await load_video_info(keyed, TEDX)
    assert info.chapters == []
    assert info.duration_s == 15 * 60 + 27


@needs_key
async def test_data_api_short_video(keyed):
    info = await load_video_info(keyed, "rnZ_rEMj6ms", is_short_hint=True)
    assert info.is_short is True
    assert info.duration_s is not None and info.duration_s <= 180
