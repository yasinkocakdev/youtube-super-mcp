"""Tool definition quality: parameter descriptions, annotations and schema compatibility."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "tool_schemas_v0_1_1.json"

# (read_only, destructive, idempotent, open_world)
EXPECTED_ANNOTATIONS = {
    "server_status": (True, False, True, False),
    "get_video_info": (True, False, True, True),
    "get_trending": (True, False, True, True),
    "track_stats": (False, False, False, True),
    "list_transcript_languages": (True, False, True, True),
    "get_transcript": (True, False, True, True),
    "search_transcript": (True, False, True, True),
    "get_chunks": (True, False, True, True),
    "get_moment_signals": (True, False, True, True),
    "export_subtitles": (False, True, False, True),
    "get_channel_info": (True, False, True, True),
    "list_videos": (True, False, True, True),
    "index_videos": (False, True, True, True),
    "search_library": (True, False, True, False),
    "get_comments": (True, False, True, True),
    "transcribe_local": (True, False, True, True),
    "extract_frames": (False, False, True, False),
    "cut_clips": (False, True, True, False),
    "download_media": (False, False, True, True),
    "my_channel_analytics": (True, False, True, True),
    "post_comment_reply": (False, False, False, True),
}
WRITES_TO_YOUTUBE = {"post_comment_reply"}


@pytest.fixture
async def tools(tmp_path):
    deps = build_deps(
        Settings(cache_dir=str(tmp_path)), now=lambda: datetime(2026, 12, 16, tzinfo=UTC)
    )
    async with Client(create_server(deps)) as client:
        return {t.name: t for t in (await client.list_tools()).tools}


def _strip(node):
    """Drop documentation keywords ("description", "title") from a JSON schema.

    Keys inside "properties" / "$defs" are field names, not keywords, so a field that is
    literally called "title" or "description" is kept and still compared.
    """
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in ("properties", "$defs", "definitions", "patternProperties"):
                out[k] = {name: _strip(sub) for name, sub in v.items()}
            elif k not in ("description", "title"):
                out[k] = _strip(v)
        return out
    if isinstance(node, list):
        return [_strip(v) for v in node]
    return node


async def test_tool_set_is_unchanged(tools):
    assert len(tools) == 21
    assert set(tools) == set(EXPECTED_ANNOTATIONS)


async def test_every_parameter_has_a_description(tools):
    missing = [
        f"{name}.{param}"
        for name, tool in tools.items()
        for param, schema in tool.input_schema.get("properties", {}).items()
        if not str(schema.get("description", "")).strip()
    ]
    assert missing == []


async def test_annotations_match_the_table(tools):
    actual = {}
    for name, tool in tools.items():
        ann = tool.annotations
        assert ann is not None, name
        actual[name] = (
            ann.read_only_hint,
            ann.destructive_hint,
            ann.idempotent_hint,
            ann.open_world_hint,
        )
    assert actual == EXPECTED_ANNOTATIONS
    for hints in actual.values():
        assert all(isinstance(h, bool) for h in hints)


async def test_youtube_writers_are_not_read_only(tools):
    for name in WRITES_TO_YOUTUBE:
        assert tools[name].annotations.read_only_hint is False


async def test_local_state_writers_are_not_read_only(tools):
    for name in ("track_stats", "index_videos", "export_subtitles", "extract_frames"):
        assert tools[name].annotations.read_only_hint is False
    for name in ("cut_clips", "download_media"):
        assert tools[name].annotations.read_only_hint is False


async def test_selection_guidance_in_descriptions(tools):
    assert "get_chunks" in tools["get_transcript"].description
    assert "get_transcript" in tools["get_chunks"].description
    assert "search_library" in tools["search_transcript"].description
    assert "search_transcript" in tools["search_library"].description
    assert "Call it first" in tools["server_status"].description


# Output fields added after v0.1.1: each sits next to a `link` and labels it.
ADDED_TIME = ("SearchHitOut", "MomentWindowOut", "ChapterStartOut", "Chunk", "LibraryHit")


def _without_additions(schema):
    for name, model in schema.get("$defs", {}).items():
        if name in ADDED_TIME:
            assert model["properties"].pop("time") == {"type": "string"}, name
            model["required"].remove("time")
    return schema


async def test_schemas_unchanged_since_v0_1_1(tools):
    snapshot = json.loads(FIXTURE.read_text())
    assert set(snapshot) == set(tools)
    for name, tool in tools.items():
        assert _strip(tool.input_schema) == snapshot[name]["inputSchema"], name
        assert _without_additions(_strip(tool.output_schema)) == snapshot[name]["outputSchema"], (
            name
        )
