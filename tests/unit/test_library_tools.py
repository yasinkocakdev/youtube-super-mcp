import json

import httpx
import respx
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server
from youtube_super_mcp.sources.channels_api import CHANNELS_URL, PLAYLIST_ITEMS_URL, SEARCH_URL

KEY = "AIzaSyTopSecretKey_0123456789"
UC = "UC" + "a" * 22
PL = "PL" + "x" * 20


def make(tmp_path, **settings):
    deps = build_deps(Settings(cache_dir=str(tmp_path), **settings))
    return create_server(deps), deps


async def call(server, name, args):
    async with Client(server) as client:
        return await client.call_tool(name, args)


CHANNEL = {
    "items": [
        {
            "id": UC,
            "snippet": {"title": "Synthetic", "customUrl": "@synth", "thumbnails": {}},
            "statistics": {"hiddenSubscriberCount": True, "videoCount": "3", "viewCount": "9"},
            "contentDetails": {"relatedPlaylists": {"uploads": "UU" + "a" * 22}},
        }
    ]
}


def playlist_body(n):
    return {
        "items": [
            {
                "snippet": {
                    "title": f"V{i}",
                    "position": i,
                    "resourceId": {"videoId": f"vid{i:08d}"},
                },
                "contentDetails": {"videoId": f"vid{i:08d}"},
            }
            for i in range(n)
        ]
    }


@respx.mock
async def test_get_channel_info_end_to_end(tmp_path):
    respx.get(CHANNELS_URL).mock(return_value=httpx.Response(200, json=CHANNEL))
    server, _ = make(tmp_path, youtube_api_key=KEY)
    result = await call(server, "get_channel_info", {"channel": "@synth"})
    assert result.is_error is False
    s = result.structured_content
    assert s["id"] == UC and s["handle"] == "@synth"
    assert s["subscribers"] is None
    assert s["uploads_playlist_id"].startswith("UU")
    assert s["cached"] is False
    assert KEY not in json.dumps(s)
    again = await call(server, "get_channel_info", {"channel": "@synth"})
    assert again.structured_content["cached"] is True


@respx.mock
async def test_list_videos_playlist_end_to_end(tmp_path):
    respx.get(PLAYLIST_ITEMS_URL).mock(return_value=httpx.Response(200, json=playlist_body(3)))
    server, _ = make(tmp_path, youtube_api_key=KEY)
    result = await call(server, "list_videos", {"source": "playlist", "ref": PL})
    s = result.structured_content
    assert [i["title"] for i in s["items"]] == ["V0", "V1", "V2"]
    assert s["next_cursor"] is None and s["skipped"] == 0
    assert s["quota"] == {"general": 1}


@respx.mock
async def test_list_videos_search(tmp_path):
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    server, _ = make(tmp_path, youtube_api_key=KEY)
    result = await call(server, "list_videos", {"source": "search", "ref": "cats", "order": "date"})
    assert result.structured_content["quota"] == {"search": 1}


async def test_search_option_misuse_reaches_client(tmp_path):
    server, _ = make(tmp_path, youtube_api_key=KEY)
    result = await call(
        server, "list_videos", {"source": "playlist", "ref": PL, "region_code": "US"}
    )
    assert result.is_error is True
    assert "INVALID_ARGUMENT" in result.content[0].text


async def test_missing_key_hint_reaches_client(tmp_path):
    server, _ = make(tmp_path)
    for name, args in (
        ("get_channel_info", {"channel": "@synth"}),
        ("list_videos", {"source": "playlist", "ref": PL}),
    ):
        result = await call(server, name, args)
        assert result.is_error is True
        text = result.content[0].text
        assert "API_KEY_MISSING" in text and "YOUTUBE_API_KEY" in text and "hint" in text


async def test_custom_url_hint_reaches_client(tmp_path):
    server, _ = make(tmp_path, youtube_api_key=KEY)
    result = await call(server, "get_channel_info", {"channel": "youtube.com/c/Custom"})
    assert result.is_error is True
    assert "NOT_FOUND" in result.content[0].text and "@handle" in result.content[0].text


async def test_descriptions_state_quota_costs(tmp_path):
    server, _ = make(tmp_path)
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    d = tools["list_videos"].description
    assert "100" in d and "search" in d and "1 quota unit per 50" in d
    assert "YOUTUBE_API_KEY" in d
    assert "1 quota unit" in tools["get_channel_info"].description
    assert "YOUTUBE_API_KEY" in tools["get_channel_info"].description
