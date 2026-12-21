"""Live check of get_moment_signals on the English auto-caption project video."""

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

pytestmark = pytest.mark.live

EN_AUTO = "zjkBMFhNj_g"


async def test_moment_signals_live(tmp_path):
    server = create_server(build_deps(Settings(cache_dir=str(tmp_path))))
    async with Client(server) as client:
        r = await client.call_tool("get_moment_signals", {"video": EN_AUTO, "prefer": "any"})
    assert r.is_error is False
    s = r.structured_content
    assert s["top"] and len(s["top"]) <= 15
    scores = [t["score"] for t in s["top"]]
    assert scores == sorted(scores, reverse=True)
    for t in s["top"]:
        assert t["link"] == f"https://www.youtube.com/watch?v={EN_AUTO}&t={int(t['start'])}s"
        assert 0 < len(t["text"]) <= 600
