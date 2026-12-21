import httpx
import respx
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server
from youtube_super_mcp.sources.trending_api import VIDEOS_URL

KEY = "AIzaSyTopSecretKey_0123456789"
V = "abcdefghijk"


def make(tmp_path, key=KEY):
    deps = build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=key))
    return create_server(deps), deps


async def call(server, name, args):
    async with Client(server) as client:
        return await client.call_tool(name, args)


async def test_descriptions_state_costs(tmp_path):
    server, _ = make(tmp_path)
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert "1 quota unit per 50" in tools["get_trending"].description
    assert "YOUTUBE_API_KEY" in tools["get_trending"].description
    d = tools["track_stats"].description
    assert "1 quota unit per 50" in d and "free" in d and "regularly" in d
    assert "get_video_info" in tools


@respx.mock
async def test_get_trending_tool(tmp_path):
    respx.get(VIDEOS_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": V,
                        "snippet": {"title": "Hot"},
                        "contentDetails": {"duration": "PT5M"},
                        "statistics": {"viewCount": "9"},
                    }
                ]
            },
        )
    )
    server, _ = make(tmp_path)
    result = await call(server, "get_trending", {"region_code": "gb", "limit": 3})
    assert result.is_error is False
    s = result.structured_content
    assert s["region_code"] == "GB" and s["items"][0]["rank"] == 1
    assert s["quota"] == {"general": 1}


async def test_get_trending_bad_region_is_tool_error(tmp_path):
    server, _ = make(tmp_path)
    result = await call(server, "get_trending", {"region_code": "USA"})
    assert result.is_error is True
    assert "INVALID_ARGUMENT" in result.content[0].text


@respx.mock
async def test_track_stats_snapshot_then_history(tmp_path):
    respx.get(VIDEOS_URL).mock(
        return_value=httpx.Response(
            200, json={"items": [{"id": V, "statistics": {"viewCount": "7"}}]}
        )
    )
    server, _ = make(tmp_path)
    snap = await call(server, "track_stats", {"mode": "snapshot", "videos": [V]})
    assert snap.is_error is False
    assert snap.structured_content["stored"][0]["views"] == 7
    hist = await call(server, "track_stats", {"mode": "history", "videos": [V, "zzzzzzzzzzz"]})
    assert hist.is_error is False
    assert hist.structured_content["videos"][0]["video_id"] == V
    assert hist.structured_content["no_data"] == ["zzzzzzzzzzz"]


async def test_since_with_snapshot_is_invalid_argument(tmp_path):
    server, _ = make(tmp_path)
    result = await call(
        server, "track_stats", {"mode": "snapshot", "videos": [V], "since": "2026-01-01"}
    )
    assert result.is_error is True
    assert "INVALID_ARGUMENT" in result.content[0].text


async def test_snapshot_without_key(tmp_path):
    server, _ = make(tmp_path, key=None)
    result = await call(server, "track_stats", {"mode": "snapshot", "videos": [V]})
    assert result.is_error is True
    assert "API_KEY_MISSING" in result.content[0].text
