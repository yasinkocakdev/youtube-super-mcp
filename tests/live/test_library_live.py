"""Live checks of get_channel_info and list_videos (`pytest -m live`, needs YOUTUBE_API_KEY)."""

import os

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("YOUTUBE_API_KEY"), reason="YOUTUBE_API_KEY not set"),
]


async def test_channel_and_uploads_paging(tmp_path):
    server = create_server(
        build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=os.environ["YOUTUBE_API_KEY"]))
    )
    async with Client(server) as client:
        info = (
            await client.call_tool("get_channel_info", {"channel": "@YouTube"})
        ).structured_content
        assert info["id"].startswith("UC")
        first = (
            await client.call_tool(
                "list_videos", {"source": "channel", "ref": "@YouTube", "limit": 60}
            )
        ).structured_content
        assert len(first["items"]) == 60
        second = (
            await client.call_tool(
                "list_videos",
                {
                    "source": "channel",
                    "ref": "@YouTube",
                    "limit": 60,
                    "cursor": first["next_cursor"],
                },
            )
        ).structured_content
        ids = [i["video_id"] for i in first["items"] + second["items"]]
        assert len(ids) == len(set(ids))
