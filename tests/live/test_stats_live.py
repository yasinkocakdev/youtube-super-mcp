"""Live checks for trending and stats snapshots. Run with `pytest -m live`."""

import os

import pytest

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.services.stats import get_trending, history, snapshot

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("YOUTUBE_API_KEY"), reason="YOUTUBE_API_KEY is not set"),
]


@pytest.fixture
def deps(tmp_path):
    return build_deps(
        Settings(cache_dir=str(tmp_path), youtube_api_key=os.environ["YOUTUBE_API_KEY"])
    )


async def test_trending_and_snapshot_live(deps):
    trending = await get_trending(deps, "US", None, 5)
    assert trending.items
    ids = [i.video_id for i in trending.items]
    result = await snapshot(deps, ids)
    assert result.stored
    assert history(deps, ids).videos
