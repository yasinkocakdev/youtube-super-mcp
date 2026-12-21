import json
from types import SimpleNamespace

import pytest
from mcp import Client

from tests.unit.test_library_service import A, B, make_result
from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import library


@pytest.fixture
def server(tmp_path, monkeypatch):
    async def fake_transcript(deps, video_id, **kwargs):
        if video_id == "ccccccccccc":
            raise YTSMError(ErrorCode.NO_TRANSCRIPT, "none", "hint")
        return make_result(video_id)

    async def fake_info(deps, video_id, **kwargs):
        return SimpleNamespace(title=f"T {video_id[:1]}", channel=SimpleNamespace(title="C"))

    monkeypatch.setattr(library, "load_transcript", fake_transcript)
    monkeypatch.setattr(library, "load_video_info", fake_info)
    return create_server(build_deps(Settings(cache_dir=str(tmp_path))))


async def call(server, tool, args):
    async with Client(server) as client:
        return await client.call_tool(tool, args)


def code_of(result):
    assert result.is_error is True
    text = result.content[0].text
    return json.loads(text[text.index("{") :])["code"]


async def test_tools_registered_with_descriptions(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert {"index_videos", "search_library", "get_channel_info", "list_videos"} <= set(tools)
    idx = tools["index_videos"].description
    assert "YOUTUBE_API_KEY" in idx and "pending" in idx and "block" in idx
    assert "1 per second" in idx or "about 1 per second" in idx
    assert "prefix" in tools["search_library"].description
    assert "links" in tools["search_library"].description


async def test_index_then_search_then_remove(server):
    res = await call(server, "index_videos", {"videos": [A, B, "ccccccccccc"]})
    assert res.is_error is False
    s = res.structured_content
    assert [v["video_id"] for v in s["indexed"]] == [A, B]
    assert s["failed"][0]["code"] == "NO_TRANSCRIPT" and s["library_size"] == 2
    found = (await call(server, "search_library", {"query": "attention"})).structured_content
    assert found["hits"][0]["video_id"] == A and "&t=" in found["hits"][0]["link"]
    listing = (await call(server, "search_library", {})).structured_content
    assert len(listing["library"]) == 2
    removed = await call(server, "index_videos", {"remove": [A]})
    assert removed.structured_content["removed"] == [A]
    assert removed.structured_content["library_size"] == 1


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"videos": [A], "remove": [A]},
        {"videos": [A], "source": "playlist", "ref": "PL" + "x" * 20},
        {"source": "playlist"},
        {"ref": "PL" + "x" * 20},
    ],
)
async def test_exactly_one_of_validation(server, args):
    assert code_of(await call(server, "index_videos", args)) == "INVALID_ARGUMENT"


async def test_playlist_without_key_surfaces_api_key_missing(server):
    res = await call(server, "index_videos", {"source": "playlist", "ref": "PL" + "x" * 20})
    assert code_of(res) == "API_KEY_MISSING"
