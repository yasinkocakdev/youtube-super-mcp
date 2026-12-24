from datetime import UTC, datetime

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import (
    OUTPUT_CHAR_CAP,
    Chapter,
    Segment,
    TranscriptMeta,
    TranscriptResult,
)
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import transcripts, videos

VID = "dQw4w9WgXcQ"
META = TranscriptMeta(
    video_id=VID,
    language="en",
    language_name="English",
    kind="manual",
    is_translation=False,
    source="youtube-timedtext",
    fetched_at=1_700_000_000,
)


def make_segments(n: int, words: int = 10) -> list[Segment]:
    return [
        Segment(
            id=i,
            start=3600 + i * 5.0,
            end=3600 + i * 5.0 + 5,
            text=" ".join(f"w{i}x{j}" for j in range(words)) + (" banana" if i == 7 else ""),
        )
        for i in range(n)
    ]


@pytest.fixture
def server(tmp_path):
    settings = Settings(cache_dir=str(tmp_path))
    deps = build_deps(settings, now=lambda: datetime(2026, 12, 16, tzinfo=UTC))
    return create_server(deps)


@pytest.fixture
def server_with_key(tmp_path):
    settings = Settings(cache_dir=str(tmp_path), youtube_api_key="test-key")
    deps = build_deps(settings, now=lambda: datetime(2026, 12, 16, tzinfo=UTC))
    return create_server(deps)


@pytest.fixture
def fake(monkeypatch):
    state = {"segments": make_segments(20), "chapters": [], "calls": [], "chapter_calls": 0}

    async def fake_load_transcript(deps, video_id, *, languages=None, prefer="manual", **kw):
        state["calls"].append((video_id, languages, prefer))
        return TranscriptResult(meta=META, segments=state["segments"], cached=True)

    async def fake_load_chapters(deps, video_id):
        state["chapter_calls"] += 1
        return state["chapters"]

    monkeypatch.setattr(transcripts, "load_transcript", fake_load_transcript)
    monkeypatch.setattr(videos, "load_chapters", fake_load_chapters)
    return state


async def call(server, name, args):
    async with Client(server) as client:
        return await client.call_tool(name, args)


async def test_tools_listed_with_guidance(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert {"search_transcript", "get_chunks"} <= set(tools)
    assert "&t=" in (tools["search_transcript"].description or "")
    d = tools["get_chunks"].description or ""
    assert "next_cursor" in d and "API key" in d


async def test_search_transcript_end_to_end(server, fake):
    r = await call(
        server,
        "search_transcript",
        {"video": f"https://youtu.be/{VID}", "query": "bananna", "languages": ["tr"]},
    )
    assert r.is_error is False
    s = r.structured_content
    assert s["video_id"] == VID and s["query"] == "bananna" and s["mode"] == "fuzzy"
    assert s["cached"] is True and s["meta"]["language"] == "en"
    assert s["total_hits"] == 1
    hit = s["hits"][0]
    assert set(hit) == {"start", "text", "context", "link", "score", "time"}
    assert hit["start"] == 3635
    assert hit["link"] == f"https://www.youtube.com/watch?v={VID}&t=3635s"
    assert "w6x0" in hit["context"] and "w8x0" in hit["context"]
    assert fake["calls"] == [(VID, ["tr"], "manual")]


async def test_search_limit_and_total_hits(server, fake):
    fake["segments"] = [
        Segment(id=i, start=i * 4.0, end=i * 4.0 + 4, text="hello there") for i in range(10)
    ]
    r = await call(
        server, "search_transcript", {"video": VID, "query": "hello", "mode": "keyword", "limit": 3}
    )
    s = r.structured_content
    assert len(s["hits"]) == 3 and s["total_hits"] == 10


@pytest.mark.parametrize(
    "args",
    [
        {"query": ""},
        {"query": "   "},
        {"query": "x", "context": 6},
        {"query": "x", "limit": 0},
        {"query": "x", "limit": 101},
        {"query": "x", "mode": "regex"},
    ],
)
async def test_search_rejects_bad_arguments(server, fake, args):
    r = await call(server, "search_transcript", {"video": VID, **args})
    assert r.is_error is True
    assert fake["calls"] == []


async def test_search_invalid_video_ref(server, fake):
    r = await call(server, "search_transcript", {"video": "nope", "query": "x"})
    assert r.is_error is True
    assert "INVALID_VIDEO_REF" in repr(r.content)


async def test_ytsm_error_reaches_client(server, monkeypatch):
    async def boom(deps, video_id, **kw):
        raise YTSMError(ErrorCode.NO_TRANSCRIPT, "No captions.", "Try another video.")

    monkeypatch.setattr(transcripts, "load_transcript", boom)
    for name, args in (
        ("search_transcript", {"video": VID, "query": "x"}),
        ("get_chunks", {"video": VID}),
    ):
        r = await call(server, name, args)
        assert r.is_error is True
        assert "NO_TRANSCRIPT" in repr(r.content) and "Try another video." in repr(r.content)


async def test_get_chunks_auto_without_key_warns_chapters_unknown(server, fake):
    s = (await call(server, "get_chunks", {"video": VID, "max_tokens": 200})).structured_content
    assert s["strategy_used"] == "tokens"
    assert len(s["warnings"]) == 1 and "YOUTUBE_API_KEY" in s["warnings"][0]


async def test_get_chunks_tokens_strategy_without_key_has_no_warning(server, fake):
    s = (await call(server, "get_chunks", {"video": VID, "strategy": "tokens"})).structured_content
    assert s["warnings"] == []


async def test_get_chunks_tokens_when_no_chapters(server_with_key, fake):
    server = server_with_key
    r = await call(server, "get_chunks", {"video": VID, "max_tokens": 200})
    s = r.structured_content
    assert r.is_error is False
    assert s["strategy_used"] == "tokens" and s["warnings"] == []
    assert s["total_chunks"] == len(s["chunks"]) > 1
    assert s["next_cursor"] is None and s["cached"] is True and s["video_id"] == VID
    assert set(s["chunks"][0]) == {"index", "start", "end", "title", "text", "link", "time"}
    assert s["meta"]["video_id"] == VID


async def test_get_chunks_chapters_and_warning(server, fake):
    fake["chapters"] = [
        Chapter(start=3600, end=3650, title="One"),
        Chapter(start=3650, end=3700, title="Two"),
    ]
    s = (await call(server, "get_chunks", {"video": VID, "max_tokens": 8000})).structured_content
    assert s["strategy_used"] == "chapters"
    assert [c["title"] for c in s["chunks"]] == ["One", "Two"]

    fake["chapters"] = []
    s = (
        await call(server, "get_chunks", {"video": VID, "strategy": "chapters"})
    ).structured_content
    assert s["strategy_used"] == "tokens" and len(s["warnings"]) == 1


async def test_get_chunks_tokens_strategy_skips_chapter_lookup(server, fake):
    await call(server, "get_chunks", {"video": VID, "strategy": "tokens"})
    assert fake["chapter_calls"] == 0


async def test_get_chunks_pagination_concatenates_to_full_list(server, fake):
    fake["segments"] = make_segments(400, words=30)
    full = (await call(server, "get_chunks", {"video": VID, "max_tokens": 400})).structured_content
    # Whole list does not fit one page, so pagination must kick in.
    assert full["next_cursor"] is not None
    pages = [full]
    while pages[-1]["next_cursor"]:
        r = await call(
            server,
            "get_chunks",
            {"video": VID, "max_tokens": 400, "cursor": pages[-1]["next_cursor"]},
        )
        assert r.is_error is False
        pages.append(r.structured_content)
    for p in pages:
        assert sum(len(c["text"]) for c in p["chunks"]) <= OUTPUT_CHAR_CAP or len(p["chunks"]) == 1
        assert p["total_chunks"] == full["total_chunks"]
    merged = [c for p in pages for c in p["chunks"]]
    assert [c["index"] for c in merged] == list(range(full["total_chunks"]))
    from youtube_super_mcp.core.chunking import chunk_by_tokens

    expected = chunk_by_tokens(fake["segments"], 400, 0, video_id=VID)
    assert [c["text"] for c in merged] == [c.text for c in expected]


async def test_get_chunks_bad_cursor(server, fake):
    r = await call(server, "get_chunks", {"video": VID, "cursor": "garbage"})
    assert r.is_error is True
    assert "cursor" in repr(r.content).lower()


@pytest.mark.parametrize(
    "args", [{"max_tokens": 199}, {"max_tokens": 8001}, {"overlap_s": 121}, {"strategy": "x"}]
)
async def test_get_chunks_rejects_bad_arguments(server, fake, args):
    r = await call(server, "get_chunks", {"video": VID, **args})
    assert r.is_error is True
