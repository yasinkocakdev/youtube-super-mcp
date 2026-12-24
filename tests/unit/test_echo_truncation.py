"""A huge argument must not come back whole in the error message."""

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import YTSMError
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services.analytics import run_report

HUGE = "x" * 100_000


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key="k"))


@pytest.mark.parametrize(
    "kwargs", [{"report": HUGE}, {"report": "overview", "start_date": HUGE}], ids=["report", "date"]
)
async def test_analytics_error_is_short(deps, kwargs):
    with pytest.raises(YTSMError) as exc:
        await run_report(deps, **kwargs)
    assert len(exc.value.message) < 200


async def test_comment_mode_error_is_short(deps):
    async with Client(create_server(deps)) as client:
        result = await client.call_tool("get_comments", {"video": "abcdefghijk", "mode": HUGE})
    assert result.is_error
    assert "Unknown mode" in result.content[0].text
    assert len(result.content[0].text) < 500
