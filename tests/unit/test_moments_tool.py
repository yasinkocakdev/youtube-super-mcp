from datetime import UTC, datetime

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.core.moments import TEXT_CAP, WEIGHTS
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import Chapter, Segment, TranscriptMeta, TranscriptResult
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


def seg(i: int, start: float, text: str) -> Segment:
    return Segment(id=i, start=start, end=start + 5, text=text)


def build(tmp_path, key=None):
    settings = Settings(cache_dir=str(tmp_path), youtube_api_key=key)
    return create_server(build_deps(settings, now=lambda: datetime(2026, 12, 16, tzinfo=UTC)))


@pytest.fixture
def server(tmp_path):
    return build(tmp_path)


@pytest.fixture
def server_with_key(tmp_path):
    return build(tmp_path, "test-key")


@pytest.fixture
def fake(monkeypatch):
    state = {
        "segments": [
            seg(0, 0, "plain intro words"),
            seg(1, 100, "The secret is out. What if? [Applause]"),
            seg(2, 200, "ordinary talk"),
            seg(3, 230, "Here's why 3 things matter"),
            seg(4, 400, "nothing much"),
        ],
        "chapters": [],
        "calls": [],
    }

    async def fake_load_transcript(deps, video_id, *, languages=None, prefer="manual", **kw):
        state["calls"].append((video_id, languages, prefer))
        return TranscriptResult(meta=META, segments=state["segments"], cached=True)

    async def fake_load_chapters(deps, video_id):
        return state["chapters"]

    monkeypatch.setattr(transcripts, "load_transcript", fake_load_transcript)
    monkeypatch.setattr(videos, "load_chapters", fake_load_chapters)
    return state


async def call(server, args, name="get_moment_signals"):
    async with Client(server) as client:
        return await client.call_tool(name, args)


async def test_tool_listed_with_guidance(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    d = tools["get_moment_signals"].description or ""
    assert "heuristic score, not a judgement" in d
    assert "60" in d and "get_transcript" in d and "local" in d
    assert {"search_transcript", "get_chunks"} <= set(tools)


async def test_end_to_end_shape_and_ranking(server, fake):
    r = await call(server, {"video": VID, "languages": ["en"], "top": 3})
    assert r.is_error is False
    s = r.structured_content
    assert s["video_id"] == VID and s["window_s"] == 30 and s["duration_s"] == 405
    assert s["meta"]["language"] == "en"
    assert s["weights"] == WEIGHTS
    assert fake["calls"] == [(VID, ["en"], "manual")]
    top = s["top"]
    assert [t["start"] for t in top][:2] == [90.0, 210.0]  # hook-heavy windows first
    assert top[0]["score"] >= top[1]["score"] >= top[2]["score"]
    assert set(top[0]) == {"start", "end", "score", "signals", "text", "link", "time"}
    assert set(top[0]["signals"]) == {
        "words_per_min",
        "z_density",
        "pause_before_s",
        "questions",
        "hooks",
        "hook_phrases",
        "numbers",
        "markers",
        "chapter_start",
        "chapter_title",
    }
    sig = top[0]["signals"]
    assert sig["hooks"] == 2 and sig["hook_phrases"] == ["the secret", "what if"]
    assert sig["markers"] == {"applause": 1}
    assert "heuristic" in " ".join(s["notes"]).lower() and "get_transcript" in " ".join(s["notes"])


async def test_links_have_t_param(server, fake):
    top = (await call(server, {"video": VID})).structured_content["top"]
    for t in top:
        assert t["link"] == f"https://www.youtube.com/watch?v={VID}&t={int(t['start'])}s"


async def test_min_gap_enforced(server, fake):
    s = (await call(server, {"video": VID, "top": 10, "min_gap_s": 120})).structured_content
    starts = sorted(t["start"] for t in s["top"])
    assert all(b - a >= 120 for a, b in zip(starts, starts[1:], strict=False))
    s0 = (await call(server, {"video": VID, "top": 10, "min_gap_s": 0})).structured_content
    assert len(s0["top"]) == 5


async def test_text_capped(server, fake):
    fake["segments"] = [seg(0, 0, "word " * 300)]
    t = (await call(server, {"video": VID})).structured_content["top"][0]
    assert len(t["text"]) <= TEXT_CAP


async def test_chapters_and_flags(server_with_key, fake):
    fake["chapters"] = [
        Chapter(start=0, end=200, title="Intro"),
        Chapter(start=200, end=405, title="Main"),
    ]
    s = (await call(server_with_key, {"video": VID, "top": 10, "min_gap_s": 0})).structured_content
    assert s["warnings"] == []
    assert [c["title"] for c in s["chapters"]] == ["Intro", "Main"]
    assert s["chapters"][1]["link"] == f"https://www.youtube.com/watch?v={VID}&t=200s"
    by_start = {t["start"]: t for t in s["top"]}
    assert by_start[0.0]["signals"]["chapter_start"] is True
    assert by_start[0.0]["signals"]["chapter_title"] == "Intro"
    assert by_start[180.0 + 30.0]["signals"]["chapter_start"] is False


async def test_no_key_no_chapters_warns(server, fake):
    s = (await call(server, {"video": VID})).structured_content
    assert s["chapters"] == []
    assert len(s["warnings"]) == 1 and "YOUTUBE_API_KEY" in s["warnings"][0]


async def test_key_without_chapters_no_warning(server_with_key, fake):
    assert (await call(server_with_key, {"video": VID})).structured_content["warnings"] == []


@pytest.mark.parametrize(
    "args",
    [
        {"window_s": 9},
        {"window_s": 121},
        {"top": 0},
        {"top": 101},
        {"min_gap_s": -1},
        {"prefer": "x"},
    ],
)
async def test_rejects_bad_arguments(server, fake, args):
    r = await call(server, {"video": VID, **args})
    assert r.is_error is True
    assert fake["calls"] == []


async def test_invalid_video_ref(server, fake):
    r = await call(server, {"video": "nope"})
    assert r.is_error is True and "INVALID_VIDEO_REF" in repr(r.content)


async def test_no_transcript_error_reaches_client(server, monkeypatch):
    async def boom(deps, video_id, **kw):
        raise YTSMError(ErrorCode.NO_TRANSCRIPT, "No captions.", "Try another video.")

    monkeypatch.setattr(transcripts, "load_transcript", boom)
    r = await call(server, {"video": VID})
    assert r.is_error is True and "NO_TRANSCRIPT" in repr(r.content)


async def test_description_names_cut_clips(tmp_path):
    server = create_server(build_deps(Settings(cache_dir=str(tmp_path))))
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    description = tools["get_moment_signals"].description
    assert "cut_clips" in description and "later" not in description
