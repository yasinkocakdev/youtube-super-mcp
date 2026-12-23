import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.media import clips
from youtube_super_mcp.server import create_server


@pytest.fixture
def server(tmp_path):
    deps = build_deps(
        Settings(cache_dir=str(tmp_path / "cache")), now=lambda: datetime(2026, 12, 16, tzinfo=UTC)
    )
    return create_server(deps)


@pytest.fixture
def runs(monkeypatch):
    calls: list[list[str]] = []

    def fake(cmd, timeout):
        cmd = list(cmd)
        calls.append(cmd)
        if "-filters" in cmd:
            return subprocess.CompletedProcess(cmd, 0, " .. subtitles V->V x\n", "")
        if Path(cmd[0]).name == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, "60.0\n", "")
        Path(cmd[-1]).write_bytes(b"clipbytes")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(clips, "_run", fake)
    monkeypatch.setattr(clips, "require_tools", lambda: ("ffmpeg", "ffprobe"))
    return calls


@pytest.fixture
def video(tmp_path):
    f = tmp_path / "talk.mp4"
    f.write_bytes(b"fake")
    return f


async def call(server, args, *, error=False):
    async with Client(server) as client:
        res = await client.call_tool("cut_clips", args)
    assert res.is_error == error
    return res


def text_of(res):
    return res.content[0].text


async def test_registered_with_local_only_description(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    desc = tools["cut_clips"].description
    assert "never URLs" in desc
    assert "get_moment_signals" in desc
    assert "shorts_plan" in desc
    assert "rights" in desc


async def test_result_shape(server, runs, video):
    res = await call(
        server,
        {"path": str(video), "clips": [{"start": 2, "end": 7, "label": "Giriş"}], "vertical": True},
    )
    out = res.structured_content
    assert out["source"] == str(video)
    assert out["output_dir"] == str(video.parent / "talk_clips")
    clip = out["clips"][0]
    assert clip["index"] == 1
    assert clip["label"] == "Giriş"
    assert clip["duration_s"] == 5.0
    assert clip["size_bytes"] == 9
    assert clip["path"].endswith("01_giris.mp4")
    assert Path(clip["path"]).is_file()
    assert out["notes"] == []
    assert "elapsed_s" in out


async def test_url_is_refused(server, runs):
    res = await call(
        server,
        {"path": "https://youtu.be/dQw4w9WgXcQ", "clips": [{"start": 0, "end": 5, "label": "a"}]},
        error=True,
    )
    assert "INVALID_ARGUMENT" in text_of(res)
    assert "local files only" in text_of(res)
    assert runs == []


async def test_missing_file(server, runs, tmp_path):
    res = await call(
        server,
        {"path": str(tmp_path / "nope.mp4"), "clips": [{"start": 0, "end": 5, "label": "a"}]},
        error=True,
    )
    assert "FILE_NOT_FOUND" in text_of(res)


async def test_extension_allow_list(server, runs, tmp_path):
    f = tmp_path / "song.mp3"
    f.write_bytes(b"x")
    res = await call(
        server, {"path": str(f), "clips": [{"start": 0, "end": 5, "label": "a"}]}, error=True
    )
    assert "INVALID_ARGUMENT" in text_of(res)


async def test_bad_clips_rejected_before_ffmpeg(server, runs, video):
    res = await call(
        server, {"path": str(video), "clips": [{"start": 0, "end": 500, "label": "a"}]}, error=True
    )
    assert "INVALID_ARGUMENT" in text_of(res)
    assert runs == []
    res = await call(server, {"path": str(video), "clips": []}, error=True)
    assert "INVALID_ARGUMENT" in text_of(res)


async def test_subtitles_must_be_srt(server, runs, video, tmp_path):
    vtt = tmp_path / "s.vtt"
    vtt.write_text("WEBVTT")
    res = await call(
        server,
        {
            "path": str(video),
            "clips": [{"start": 0, "end": 5, "label": "a"}],
            "subtitles_path": str(vtt),
        },
        error=True,
    )
    assert "INVALID_ARGUMENT" in text_of(res)


async def test_subtitles_and_overwrite_flow(server, runs, video, tmp_path):
    srt = tmp_path / "s.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nhello\n")
    out = tmp_path / "out"
    args = {
        "path": str(video),
        "clips": [{"start": 0, "end": 5, "label": "a"}],
        "subtitles_path": str(srt),
        "output_dir": str(out),
    }
    await call(server, args)
    assert any("subtitles=" in " ".join(c) for c in runs)
    again = await call(server, args, error=True)
    assert "01_a.mp4" in text_of(again)
    await call(server, {**args, "overwrite": True})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("path", "bad\x00.mp4"),
        ("path", "~nosuchuser_ytsm/a.mp4"),
        ("path", "x" * 300 + ".mp4"),
        ("subtitles_path", "bad\x00.srt"),
        ("output_dir", "bad\x00dir"),
        ("output_dir", "~nosuchuser_ytsm/out"),
    ],
)
async def test_bad_paths_are_clean_errors(server, runs, video, field, value):
    args = {"path": str(video), "clips": [{"start": 0, "end": 5, "label": "a"}], field: value}
    if os.name == "nt" and value.startswith("~"):
        pytest.skip("Windows does not reject unknown ~user names")
    res = await call(server, args, error=True)
    # Windows reports an over-long source name as a missing file
    too_long = os.name == "nt" and value.startswith("xxx")
    assert ("FILE_NOT_FOUND" if too_long else "INVALID_ARGUMENT") in text_of(res)


async def test_unreadable_source_is_clean_error(server, runs, video, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "read_text", denied)
    srt = video.parent / "s.srt"
    srt.write_bytes(b"x")
    res = await call(
        server,
        {
            "path": str(video),
            "clips": [{"start": 0, "end": 5, "label": "a"}],
            "subtitles_path": str(srt),
        },
        error=True,
    )
    assert "INVALID_ARGUMENT" in text_of(res)
    assert "Permission denied" in text_of(res)
