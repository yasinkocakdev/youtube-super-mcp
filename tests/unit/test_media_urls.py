"""Every local-media tool refuses URLs the same way (INVALID_ARGUMENT, before touching disk)."""

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

URL = "https://www.youtube.com/watch?v=zjkBMFhNj_g"


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("transcribe_local", {"path": URL}),
        ("extract_frames", {"path": URL}),
        ("cut_clips", {"path": URL, "clips": [{"start": 0, "end": 5, "label": "a"}]}),
    ],
)
async def test_media_tools_refuse_urls_with_invalid_argument(tmp_path, tool, args):
    server = create_server(build_deps(Settings(cache_dir=str(tmp_path))))
    async with Client(server) as client:
        result = await client.call_tool(tool, args)
    assert result.is_error is True
    text = repr(result.content)
    assert "INVALID_ARGUMENT" in text and "local files only" in text
