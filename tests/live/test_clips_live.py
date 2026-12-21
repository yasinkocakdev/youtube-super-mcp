"""Live clip-cutting check (run with `pytest -m live`). Needs ffmpeg and ffprobe.

The 20 s test video is generated in tmp_path with lavfi (`testsrc2` + `sine`).
"""

import json
import shutil
import subprocess

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.media import clips
from youtube_super_mcp.server import create_server

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
        reason="needs ffmpeg and ffprobe",
    ),
]


def _make_video(tmp_path):
    out = tmp_path / "source.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=20",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out),
        ],
        check=True,
    )  # fmt: skip
    return out


def _probe(path):
    proc = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "stream=width,height:format=duration",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    data = json.loads(proc.stdout)
    video = next(s for s in data["streams"] if "width" in s)
    return float(data["format"]["duration"]), video["width"], video["height"]


@pytest.fixture
def server(tmp_path):
    return create_server(build_deps(Settings(cache_dir=str(tmp_path / "cache"))))


async def test_cut_horizontal_and_vertical(tmp_path, server):
    video = _make_video(tmp_path)
    async with Client(server) as client:
        res = await client.call_tool(
            "cut_clips",
            {
                "path": str(video),
                "clips": [
                    {"start": 2, "end": 7, "label": "first"},
                    {"start": 10, "end": 16, "label": "second"},
                ],
            },
        )
        assert not res.is_error
        first, second = res.structured_content["clips"]
        duration, _, _ = _probe(first["path"])
        assert abs(duration - 5.0) <= 0.2

        vres = await client.call_tool(
            "cut_clips",
            {
                "path": str(video),
                "clips": [{"start": 10, "end": 16, "label": "second"}],
                "vertical": True,
                "output_dir": str(tmp_path / "vertical"),
            },
        )
        assert not vres.is_error
        duration, width, height = _probe(vres.structured_content["clips"][0]["path"])
        assert abs(duration - 6.0) <= 0.2
        assert (width, height) == (1080, 1920)


async def test_burned_captions_or_clear_error(tmp_path, server):
    video = _make_video(tmp_path)
    srt = tmp_path / "caps.srt"
    srt.write_text(
        "1\n00:00:03,000 --> 00:00:05,000\nHello there\n\n"
        "2\n00:00:06,000 --> 00:00:08,000\nSecond cue\n"
    )
    args = {
        "path": str(video),
        "clips": [{"start": 2, "end": 9, "label": "captioned"}],
        "subtitles_path": str(srt),
        "vertical": True,
    }
    async with Client(server) as client:
        res = await client.call_tool("cut_clips", args)
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    if clips.has_subtitles_filter(ffmpeg):
        assert not res.is_error
        duration, _, _ = _probe(res.structured_content["clips"][0]["path"])
        assert abs(duration - 7.0) <= 0.2
    else:
        assert res.is_error
        assert "DEPENDENCY_MISSING" in res.content[0].text
