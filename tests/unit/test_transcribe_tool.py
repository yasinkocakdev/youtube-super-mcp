from datetime import UTC, datetime

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.media import whisper
from youtube_super_mcp.models import OUTPUT_CHAR_CAP
from youtube_super_mcp.server import create_server


@pytest.fixture
def state(monkeypatch):
    st = {"calls": [], "n": 3, "language": "en"}

    def fake(path, model, language):
        st["calls"].append((path.name, model, language))
        segs = [(i * 2.0, i * 2.0 + 1.5, f" line {i} ") for i in range(st["n"])]
        segs.insert(1, (1.0, 1.2, "   "))
        return whisper.RawResult(segments=segs, language=language or st["language"])

    monkeypatch.setattr(whisper, "_is_apple_silicon", lambda: True)
    monkeypatch.setattr(whisper, "_importable", lambda name: name == "mlx_whisper")
    monkeypatch.setattr(whisper.shutil, "which", lambda name: "/bin/ffmpeg")
    monkeypatch.setitem(whisper.RUNNERS, "mlx", fake)
    return st


@pytest.fixture
def server(tmp_path):
    deps = build_deps(
        Settings(cache_dir=str(tmp_path / "cache")), now=lambda: datetime(2026, 12, 16, tzinfo=UTC)
    )
    return create_server(deps)


@pytest.fixture
def audio(tmp_path):
    f = tmp_path / "talk.wav"
    f.write_bytes(b"RIFF-fake-audio")
    return f


async def call(server, args, *, error=False):
    async with Client(server) as client:
        res = await client.call_tool("transcribe_local", args)
    assert res.is_error == error
    if error:
        return res.content[0].text
    return res.structured_content


async def test_basic_text(server, state, audio):
    out = await call(server, {"path": str(audio)})
    assert out["content"] == "[00:00] line 0\n[00:02] line 1\n[00:04] line 2\n"
    assert out["total_segments"] == 3
    assert out["next_cursor"] is None
    assert out["cached"] is False
    assert out["engine"] == "mlx"
    assert out["model"] == "small"
    assert out["duration_s"] == 5.5
    assert out["elapsed_s"] >= 0
    meta = out["meta"]
    assert meta["video_id"].startswith("local:") and len(meta["video_id"]) == 6 + 11
    assert (meta["kind"], meta["source"], meta["language"]) == ("asr-local", "whisper", "en")
    assert state["calls"] == [("talk.wav", "small", None)]


async def test_formats(server, state, audio):
    srt = await call(server, {"path": str(audio), "format": "srt"})
    assert "00:00:00,000 --> 00:00:01,500" in srt["content"]
    seg = await call(server, {"path": str(audio), "format": "segments"})
    assert seg["content"] is None and [s["id"] for s in seg["segments"]] == [0, 1, 2]
    plain = await call(server, {"path": str(audio), "timestamps": False})
    assert plain["content"].startswith("line 0")


async def test_cache_hit_and_rename(server, state, audio, tmp_path):
    await call(server, {"path": str(audio)})
    second = await call(server, {"path": str(audio)})
    assert second["cached"] is True
    renamed = tmp_path / "other.mp3"
    renamed.write_bytes(audio.read_bytes())
    third = await call(server, {"path": str(renamed)})
    assert third["cached"] is True
    assert len(state["calls"]) == 1
    audio.write_bytes(b"edited content")
    fourth = await call(server, {"path": str(audio)})
    assert fourth["cached"] is False
    assert len(state["calls"]) == 2


async def test_cache_separates_model_and_language(server, state, audio):
    await call(server, {"path": str(audio)})
    await call(server, {"path": str(audio), "model": "tiny"})
    await call(server, {"path": str(audio), "language": "tr"})
    assert [c[1:] for c in state["calls"]] == [("small", None), ("tiny", None), ("small", "tr")]


async def test_cached_hit_needs_no_engine(server, state, audio, monkeypatch):
    await call(server, {"path": str(audio)})
    monkeypatch.setattr(whisper, "_importable", lambda name: False)
    out = await call(server, {"path": str(audio)})
    assert out["cached"] is True


async def test_paging(server, state, audio):
    state["n"] = 1500
    first = await call(server, {"path": str(audio)})
    assert first["next_cursor"] and len(first["content"]) <= OUTPUT_CHAR_CAP
    assert first["total_segments"] == 1500
    nxt = await call(server, {"path": str(audio), "cursor": first["next_cursor"]})
    assert nxt["cached"] is True
    assert nxt["content"] and nxt["content"] != first["content"]
    assert len(state["calls"]) == 1


async def test_missing_file(server, state, tmp_path):
    msg = await call(server, {"path": str(tmp_path / "nope.wav")}, error=True)
    assert "FILE_NOT_FOUND" in msg


async def test_directory_is_not_a_file(server, state, tmp_path):
    msg = await call(server, {"path": str(tmp_path)}, error=True)
    assert "FILE_NOT_FOUND" in msg


async def test_bad_extension(server, state, tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("hi")
    msg = await call(server, {"path": str(f)}, error=True)
    assert "INVALID_ARGUMENT" in msg


async def test_bad_model(server, state, audio):
    msg = await call(server, {"path": str(audio), "model": "huge"}, error=True)
    assert "large-v3-turbo" in msg and "model" in msg  # rejected by the schema enum


async def test_dependency_missing(server, state, audio, monkeypatch):
    monkeypatch.setattr(whisper, "_importable", lambda name: False)
    msg = await call(server, {"path": str(audio)}, error=True)
    assert "DEPENDENCY_MISSING" in msg and "uv sync --extra asr" in msg


async def test_ffmpeg_missing(server, state, audio, monkeypatch):
    monkeypatch.setattr(whisper.shutil, "which", lambda name: None)
    msg = await call(server, {"path": str(audio)}, error=True)
    assert "DEPENDENCY_MISSING" in msg and "ffmpeg" in msg


async def test_tilde_expansion(server, state, audio, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    out = await call(server, {"path": "~/talk.wav"})
    assert out["total_segments"] == 3


@pytest.mark.parametrize("language", ["\udcff", "x" * 100_000])
async def test_bad_language_is_a_clean_error(server, state, audio, language):
    text = await call(server, {"path": str(audio), "language": language}, error=True)
    assert "INVALID_ARGUMENT" in text and len(text) < 1000
    assert state["calls"] == []


@pytest.mark.parametrize(
    "row",
    ["{}", "[1]", "null", "not json", '{"segments": [{}], "language": "en", "engine": "mlx"}',
     '{"segments": [], "language": 1, "engine": "mlx"}'],
)  # fmt: skip
async def test_broken_cache_row_is_a_miss(tmp_path, state, audio, row):
    deps = build_deps(Settings(cache_dir=str(tmp_path / "cache")))
    server = create_server(deps)
    await call(server, {"path": str(audio)})
    deps.db.execute("UPDATE local_transcripts SET payload = ?", (row,))
    deps.db.commit()
    out = await call(server, {"path": str(audio)})
    assert out["cached"] is False and out["total_segments"] == 3
