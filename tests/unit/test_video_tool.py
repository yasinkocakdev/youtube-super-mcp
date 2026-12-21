import json
from pathlib import Path

import httpx
import respx
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server
from youtube_super_mcp.sources.data_api import VIDEOS_URL
from youtube_super_mcp.sources.oembed import OEMBED_URL

KEY = "AIzaSyTopSecretKey_0123456789"
FIXTURE = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "videos_list_full.json").read_text()
)
OEMBED = {
    "title": "T",
    "author_name": "A",
    "author_url": "https://y/@a",
    "thumbnail_url": "https://i/t.jpg",
}


def make(tmp_path, **settings):
    deps = build_deps(Settings(cache_dir=str(tmp_path), **settings))
    return create_server(deps), deps


async def call(server, args):
    async with Client(server) as client:
        tools = await client.list_tools()
        return tools, await client.call_tool("get_video_info", args)


@respx.mock
async def test_get_video_info_end_to_end_with_key(tmp_path):
    respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    server, deps = make(tmp_path, youtube_api_key=KEY)
    tools, result = await call(server, {"video": "https://youtu.be/abcdefghijk?t=5"})
    assert "get_video_info" in [t.name for t in tools.tools]
    assert result.is_error is False
    s = result.structured_content
    assert s["video_id"] == "abcdefghijk"
    assert s["title"] == "Synthetic talk about models"
    assert s["views"] == 1234567
    assert len(s["chapters"]) == 3
    assert s["source"] == "data_api"
    assert s["cached"] is False
    assert KEY not in json.dumps(s)
    assert deps.ledger.usage()["general"]["used"] == 1


@respx.mock
async def test_second_call_is_cached_and_refresh_refetches(tmp_path):
    route = respx.get(VIDEOS_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    server, _ = make(tmp_path, youtube_api_key=KEY)
    await call(server, {"video": "abcdefghijk"})
    _, second = await call(server, {"video": "abcdefghijk"})
    assert second.structured_content["cached"] is True
    _, third = await call(server, {"video": "abcdefghijk", "refresh": True})
    assert third.structured_content["cached"] is False
    assert route.call_count == 2


@respx.mock
async def test_shorts_url_sets_is_short_true_without_key(tmp_path):
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=OEMBED))
    server, _ = make(tmp_path)
    _, result = await call(server, {"video": "https://www.youtube.com/shorts/abcdefghijk"})
    s = result.structured_content
    assert s["is_short"] is True
    assert s["source"] == "oembed"
    assert s["warnings"][0]["code"] == "API_KEY_MISSING"
    assert s["views"] is None


async def test_invalid_ref_surfaces_code_and_hint(tmp_path):
    server, _ = make(tmp_path)
    _, result = await call(server, {"video": "not a video"})
    assert result.is_error is True
    text = result.content[0].text
    assert "INVALID_VIDEO_REF" in text and "hint" in text


@respx.mock
async def test_video_unavailable_error_reaches_client(tmp_path):
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(404))
    server, _ = make(tmp_path)
    _, result = await call(server, {"video": "abcdefghijk"})
    assert result.is_error is True
    assert "VIDEO_UNAVAILABLE" in result.content[0].text


async def test_description_documents_key_and_quota(tmp_path):
    server, _ = make(tmp_path)
    async with Client(server) as client:
        tool = next(t for t in (await client.list_tools()).tools if t.name == "get_video_info")
    assert "YOUTUBE_API_KEY" in tool.description
    assert "1 quota unit" in tool.description
