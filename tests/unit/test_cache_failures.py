"""A cache that cannot be written, or holds a bad row, never loses the result."""

import sqlite3

import httpx
import pytest
import respx

from tests.fixtures.fake_ytt import FakeApi
from youtube_super_mcp.cache.db import get_cached, put_cached
from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.services import channels, comments, transcripts, videos
from youtube_super_mcp.sources import timedtext
from youtube_super_mcp.sources.oembed import OEMBED_URL

VID = "abcdefghijk"
OEMBED = {"title": "T"}


def make(tmp_path, key=None):
    return build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=key, timedtext_rps=1000.0))


@pytest.mark.parametrize("how", ["read_only", "full", "locked"])
async def test_failing_cache_write_still_returns_the_transcript(tmp_path, monkeypatch, caplog, how):
    api = FakeApi()
    api.add("en", generated=False, n=300)
    monkeypatch.setattr(timedtext, "_make_api", lambda proxy_url: api)
    deps = make(tmp_path)
    other = None
    if how == "read_only":
        deps.db.execute("PRAGMA query_only=ON")
    elif how == "full":
        pages = deps.db.execute("PRAGMA page_count").fetchone()[0]
        deps.db.execute(f"PRAGMA max_page_count={pages}")
    else:
        deps.db.execute("PRAGMA busy_timeout=0")
        other = sqlite3.connect(tmp_path / "cache.sqlite3")
        other.execute("BEGIN IMMEDIATE")

    result = await transcripts.load_transcript(deps, VID)

    assert len(result.segments) == 300
    assert deps.db.in_transaction is False
    assert "cache" in caplog.text
    if other is not None:
        other.close()


@pytest.mark.parametrize("raw", ["{not json", '{"video_id": "x"}', "[1]"])
@respx.mock
async def test_invalid_cached_video_row_is_a_miss(tmp_path, raw):
    respx.get(OEMBED_URL).mock(return_value=httpx.Response(200, json=OEMBED))
    deps = make(tmp_path)
    put_cached(deps.db, "videos", (VID,), {}, now=2**40)
    deps.db.execute("UPDATE videos SET payload = ?", (raw,))
    deps.db.commit()
    assert await videos.load_chapters(deps, VID) == []
    assert (await videos.load_video_info(deps, VID)).title == "T"


def test_undecodable_payload_is_none(tmp_path):
    deps = make(tmp_path)
    put_cached(deps.db, "videos", (VID,), 1, now=1)
    deps.db.execute("UPDATE videos SET payload = '{'")
    assert get_cached(deps.db, "videos", (VID,), ttl_s=10, now=1) is None


@respx.mock
async def test_invalid_cached_channel_and_comment_rows_are_misses(tmp_path):
    respx.get(url__startswith="https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(200, json={"items": [{"id": "UC" + "a" * 22}]})
    )
    respx.get(url__startswith="https://www.googleapis.com/youtube/v3/commentThreads").mock(
        return_value=httpx.Response(200, json={"items": []})
    )
    deps = make(tmp_path, "k")
    put_cached(deps.db, "channels", ("handle:@someone",), {"id": 1}, now=2**40)
    put_cached(deps.db, "comments", (VID, "top|replies=0|limit=10"), {"x": 1}, now=2**40)
    assert (await channels.get_channel(deps, "@someone")).cached is False
    assert (await comments.load_comments(deps, VID, "top", False, 10)).cached is False
