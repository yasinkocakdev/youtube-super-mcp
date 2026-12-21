"""Live local-Whisper check (run with `pytest -m live`). Downloads the `tiny` model once."""

import importlib.util
import shutil
import subprocess

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

pytestmark = pytest.mark.live

SPEECH = "Hello, this is a short test of local transcription. The weather today is sunny."


def _asr_available() -> bool:
    return any(importlib.util.find_spec(m) for m in ("mlx_whisper", "faster_whisper"))


@pytest.mark.skipif(
    not _asr_available(), reason="asr extra not installed (run `uv sync --extra asr`)"
)
@pytest.mark.skipif(
    shutil.which("say") is None or shutil.which("ffmpeg") is None,
    reason="needs macOS `say` and ffmpeg to generate the test speech",
)
async def test_transcribe_generated_speech(tmp_path):
    aiff = tmp_path / "speech.aiff"
    wav = tmp_path / "speech.wav"
    subprocess.run(["say", "-o", str(aiff), SPEECH], check=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff), "-ar", "16000", str(wav)],
        check=True,
    )
    server = create_server(build_deps(Settings(cache_dir=str(tmp_path / "cache"))))
    async with Client(server) as client:
        res = await client.call_tool(
            "transcribe_local", {"path": str(wav), "model": "tiny", "format": "segments"}
        )
    assert not res.is_error
    out = res.structured_content
    text = " ".join(s["text"] for s in out["segments"]).lower()
    for word in ("hello", "test", "weather", "sunny"):
        assert word in text
    starts = [s["start"] for s in out["segments"]]
    assert starts == sorted(starts)
    assert all(s["end"] > s["start"] for s in out["segments"])
    assert out["meta"]["language"] == "en"
    assert out["cached"] is False
