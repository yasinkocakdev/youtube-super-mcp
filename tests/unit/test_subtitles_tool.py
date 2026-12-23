import errno
import io
import os
from datetime import UTC, datetime

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.models import OUTPUT_CHAR_CAP, Segment, TranscriptMeta, TranscriptResult
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import transcripts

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


def segs(n: int, text: str = "orig") -> list[Segment]:
    return [
        Segment(id=i, start=3600 + i * 2.0, end=3600 + i * 2.0 + 1.5, text=f"{text} {i}")
        for i in range(n)
    ]


@pytest.fixture
def state(monkeypatch):
    st = {"segments": segs(6), "calls": []}

    async def fake(deps, video_id, *, languages=None, prefer="manual", **kw):
        st["calls"].append((video_id, languages, prefer, kw))
        return TranscriptResult(meta=META, segments=st["segments"], cached=True)

    monkeypatch.setattr(transcripts, "load_transcript", fake)
    return st


@pytest.fixture
def server(tmp_path):
    deps = build_deps(
        Settings(cache_dir=str(tmp_path / "cache")), now=lambda: datetime(2026, 12, 16, tzinfo=UTC)
    )
    return create_server(deps)


async def call(server, args):
    async with Client(server) as client:
        return await client.call_tool("export_subtitles", {"video": VID, **args})


def trs(*ids):
    return [{"id": i, "text": f"tr {i}"} for i in ids]


async def test_original_srt_inline(server, state):
    r = await call(server, {})
    s = r.structured_content
    assert s["content"].startswith("1\n01:00:00,000 --> 01:00:01,500\norig 0\n\n")
    assert (s["first_id"], s["last_id"], s["total_segments"]) == (0, 5, 6)
    assert s["next_id"] is None and s["is_complete"] is True and s["path"] is None
    assert s["meta"]["video_id"] == VID
    assert state["calls"][0][3].get("translate_to") is None


async def test_original_vtt_inline(server, state):
    s = (await call(server, {"format": "vtt"})).structured_content
    assert s["content"].startswith("WEBVTT\n\n1\n01:00:00.000 --> 01:00:01.500\norig 0\n\n")


async def test_translated_batch_next_id(server, state):
    s = (await call(server, {"translations": trs(0, 1, 2)})).structured_content
    assert "tr 0" in s["content"] and "orig" not in s["content"]
    assert (s["first_id"], s["last_id"], s["next_id"], s["is_complete"]) == (0, 2, 3, False)


async def test_languages_and_prefer_passed(server, state):
    await call(server, {"languages": ["de"], "prefer": "auto"})
    assert state["calls"][0][:3] == (VID, ["de"], "auto")


@pytest.mark.parametrize(
    "translations",
    [
        trs(0, 2),
        trs(1, 1),
        trs(1, 77),
        [{"id": 1, "text": "   "}],
    ],
)
async def test_invalid_translations_error(server, state, translations):
    r = await call(server, {"translations": translations})
    assert r.is_error is True
    assert "INVALID_ARGUMENT" in r.content[0].text


async def test_wrong_extension(server, state, tmp_path):
    r = await call(server, {"output_path": str(tmp_path / "a.vtt")})
    assert r.is_error and "INVALID_ARGUMENT" in r.content[0].text


async def test_missing_parent_dir(server, state, tmp_path):
    r = await call(server, {"output_path": str(tmp_path / "nope" / "a.srt")})
    assert r.is_error and "FILE_NOT_FOUND" in r.content[0].text


async def test_existing_file_needs_flag(server, state, tmp_path):
    p = tmp_path / "a.srt"
    p.write_text("old")
    r = await call(server, {"output_path": str(p)})
    assert r.is_error and "append=true" in r.content[0].text
    assert p.read_text() == "old"
    s = (await call(server, {"output_path": str(p), "overwrite": True})).structured_content
    assert s["content"] is None and s["path"] == str(p)
    assert p.read_text().startswith("1\n")


async def test_append_without_file(server, state, tmp_path):
    r = await call(server, {"output_path": str(tmp_path / "a.srt"), "append": True})
    assert r.is_error and "FILE_NOT_FOUND" in r.content[0].text


async def test_append_wrong_first_id(server, state, tmp_path):
    p = tmp_path / "a.srt"
    await call(server, {"output_path": str(p), "translations": trs(0, 1, 2)})
    r = await call(server, {"output_path": str(p), "append": True, "translations": trs(4, 5)})
    assert r.is_error and "INVALID_ARGUMENT" in r.content[0].text
    assert "3" in r.content[0].text


@pytest.mark.parametrize("fmt", ["srt", "vtt"])
async def test_appended_batches_equal_one_shot(server, state, tmp_path, fmt):
    one = tmp_path / f"one.{fmt}"
    two = tmp_path / f"two.{fmt}"
    await call(server, {"format": fmt, "output_path": str(one), "translations": trs(*range(6))})
    a = (
        await call(server, {"format": fmt, "output_path": str(two), "translations": trs(0, 1, 2)})
    ).structured_content
    assert a["next_id"] == 3 and a["is_complete"] is False
    b = (
        await call(
            server,
            {"format": fmt, "output_path": str(two), "append": True, "translations": trs(3, 4, 5)},
        )
    ).structured_content
    assert b["next_id"] is None and b["is_complete"] is True
    assert two.read_bytes() == one.read_bytes()
    if fmt == "vtt":
        assert two.read_text().count("WEBVTT") == 1
    assert "\r" not in two.read_text()


async def test_inline_too_large(server, state):
    state["segments"] = segs(2, "x" * (OUTPUT_CHAR_CAP // 2))
    r = await call(server, {})
    assert r.is_error and "output_path" in r.content[0].text
    assert "INVALID_ARGUMENT" in r.content[0].text


async def test_tool_description_mentions_workflow(server):
    async with Client(server) as client:
        tool = next(t for t in (await client.list_tools()).tools if t.name == "export_subtitles")
    assert "append" in tool.description and "next_id" in tool.description


# writing to disk


@pytest.fixture
def full_disk(monkeypatch):
    """Every binary write stores a few bytes and then fails."""
    real_open = io.open

    class Full:
        def __init__(self, handle):
            self.handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.handle.close()

        def write(self, data):
            self.handle.write(data[:5])
            self.handle.flush()
            raise OSError(errno.ENOSPC, "No space left on device")

    def fake_open(file, mode="r", *args, **kwargs):
        handle = real_open(file, mode, *args, **kwargs)
        return Full(handle) if mode in ("wb", "ab") else handle

    monkeypatch.setattr(io, "open", fake_open)


def error_text(result):
    assert result.is_error is True
    return result.content[0].text


async def test_failed_overwrite_keeps_the_file(server, state, tmp_path, full_disk):
    p = tmp_path / "a.srt"
    with p.open("w") as f:
        f.write("original")
    text = error_text(await call(server, {"output_path": str(p), "overwrite": True}))
    assert "INVALID_ARGUMENT" in text and "No space left" in text and p.name in text
    assert p.read_text() == "original"
    assert [x.name for x in tmp_path.glob("*.srt")] == ["a.srt"]


async def test_failed_append_restores_the_old_size(server, state, tmp_path, request):
    p = tmp_path / "a.srt"
    await call(server, {"output_path": str(p), "translations": trs(0, 1, 2)})
    before = p.read_bytes()
    request.getfixturevalue("full_disk")
    r = await call(server, {"output_path": str(p), "append": True, "translations": trs(3)})
    assert "No space left" in error_text(r)
    assert p.read_bytes() == before


async def test_overwrite_keeps_the_file_mode(server, state, tmp_path):
    p = tmp_path / "a.srt"
    p.write_text("old")
    p.chmod(0o640)
    mode = p.stat().st_mode  # Windows only keeps the read-only bit
    r = await call(server, {"output_path": str(p), "overwrite": True})
    assert r.is_error is False
    assert p.stat().st_mode == mode
    assert p.read_text() != "old"


@pytest.mark.parametrize("args", [{}, {"overwrite": True}, {"append": True}])
@pytest.mark.parametrize("dangling", [False, True])
async def test_symlink_target_is_refused(server, state, tmp_path, args, dangling):
    victim = tmp_path / "notes.txt"
    if not dangling:
        victim.write_text("keep")
    (tmp_path / "a.srt").symlink_to(victim)
    text = error_text(await call(server, {"output_path": str(tmp_path / "a.srt"), **args}))
    assert "INVALID_ARGUMENT" in text and "link" in text
    assert victim.exists() != dangling
    assert dangling or victim.read_text() == "keep"


@pytest.mark.parametrize("case", ["folder", "read_only", "long", "nul", "no_user", "not_utf8"])
async def test_file_system_errors_are_clean(server, state, tmp_path, case):
    args = {}
    path = str(tmp_path / "a.srt")
    if case == "folder":
        (tmp_path / "a.srt").mkdir()
        args = {"overwrite": True}
    elif case == "read_only":
        (tmp_path / "ro").mkdir(mode=0o500)
        if os.access(tmp_path / "ro", os.W_OK):
            pytest.skip("permissions are not enforced here")
        path = str(tmp_path / "ro" / "a.srt")
    elif case == "long":
        path = str(tmp_path / ("x" * 300 + ".srt"))
    elif case == "nul":
        path = str(tmp_path / "a\x00.srt")
    elif case == "no_user":
        if os.name == "nt":
            pytest.skip("Windows does not reject unknown ~user names")
        path = "~nosuchuser_ytsm/a.srt"
    elif case == "not_utf8":
        (tmp_path / "a.srt").write_bytes(b"1\n\xff\xfe")
        args = {"append": True}
    text = error_text(await call(server, {"output_path": path, **args}))
    assert "INVALID_ARGUMENT" in text
    assert "a.srt" in text or "nosuchuser" in text or "xxx" in text or "a\\" in text
