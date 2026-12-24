"""Every `link` that jumps to a moment comes with the matching `time` label."""

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.models import Chapter, Segment, TranscriptMeta, TranscriptResult
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import transcripts, videos

VID = "dQw4w9WgXcQ"


def seconds(label: str) -> int:
    total = 0
    for part in label.split(":"):
        total = total * 60 + int(part)
    return total


@pytest.fixture
def server(tmp_path, monkeypatch):
    async def fake_transcript(deps, video_id, **kwargs):
        meta = TranscriptMeta(
            video_id=VID,
            language="en",
            language_name="English",
            kind="manual",
            is_translation=False,
            source="youtube-timedtext",
            fetched_at=1,
        )
        starts = [685.4, 3725.9995]
        segments = [
            Segment(id=i, start=s, end=s + 4, text=f"zebra number {i}")
            for i, s in enumerate(starts)
        ]
        return TranscriptResult(meta=meta, segments=segments, cached=True)

    async def fake_chapters(deps, video_id):
        return [
            Chapter(start=0, end=3000, title="a"),
            Chapter(start=3000.9995, end=4000, title="b"),
        ]

    async def fake_info(deps, video_id, **kwargs):
        raise RuntimeError("no title")

    monkeypatch.setattr(transcripts, "load_transcript", fake_transcript)
    monkeypatch.setattr(videos, "load_chapters", fake_chapters)
    monkeypatch.setattr("youtube_super_mcp.services.library.load_transcript", fake_transcript)
    monkeypatch.setattr("youtube_super_mcp.services.library.load_video_info", fake_info)
    return create_server(build_deps(Settings(cache_dir=str(tmp_path))))


def check(items, expected):
    assert [i["time"] for i in items] == expected
    for item in items:
        assert item["link"].endswith(f"&t={seconds(item['time'])}s")


async def test_link_labels(server):
    async with Client(server) as client:

        async def call(name, args):
            result = await client.call_tool(name, args)
            assert result.is_error is False, result.content
            return result.structured_content

        hits = await call("search_transcript", {"video": VID, "query": "zebra"})
        check(hits["hits"], ["11:25", "1:02:05"])
        chunks = await call("get_chunks", {"video": VID})
        check(chunks["chunks"], ["11:25", "1:02:05"])
        moments = await call("get_moment_signals", {"video": VID})
        check(sorted(moments["top"], key=lambda w: w["start"]), ["11:00", "1:02:00"])
        check(moments["chapters"], ["00:00", "50:00"])
        await call("index_videos", {"videos": [VID]})
        found = await call("search_library", {"query": "zebra"})
        check(sorted(found["hits"], key=lambda h: h["start"]), ["11:25", "1:02:05"])


async def test_time_is_described(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    wanted = "Start as m:ss or h:mm:ss; use it as the label of `link`."
    for tool, model in (
        ("search_transcript", "SearchHitOut"),
        ("get_chunks", "Chunk"),
        ("get_moment_signals", "MomentWindowOut"),
        ("get_moment_signals", "ChapterStartOut"),
        ("search_library", "LibraryHit"),
    ):
        schema = tools[tool].output_schema["$defs"][model]["properties"]["time"]
        assert schema["description"] == wanted
