"""Live frame-extraction check (run with `pytest -m live`). Needs ffmpeg and Pillow.

The test video is generated in tmp_path: three 4 s slides (solid background plus a big word)
rendered with Pillow, because this ffmpeg build may lack the drawtext filter. Pillow comes
with the `vision` extra, so everything is skipped when it is missing.
"""

import importlib.util
import shutil
import subprocess

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
        reason="needs ffmpeg and ffprobe",
    ),
    pytest.mark.skipif(
        importlib.util.find_spec("PIL") is None,
        reason="needs Pillow to draw the slides (run `uv sync --extra vision`)",
    ),
]

# Scene scores are luma based, so the backgrounds differ strongly in brightness (red, green
# and blue of similar luma score only 0.1 to 0.2 and would not pass the 0.3 threshold).
SLIDES = [
    ("ALPHA", (15, 15, 15), "white"),
    ("BRAVO", (240, 240, 240), "black"),
    ("CHARLIE", (120, 120, 120), "white"),
]


def _make_video(tmp_path):
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=140)
    args = ["ffmpeg", "-y", "-loglevel", "error"]
    for i, (word, colour, ink) in enumerate(SLIDES):
        img = Image.new("RGB", (1280, 720), colour)
        ImageDraw.Draw(img).text((640, 360), word, fill=ink, font=font, anchor="mm")
        png = tmp_path / f"s{i}.png"
        img.save(png)
        args += ["-loop", "1", "-t", "4", "-framerate", "25", "-i", str(png)]
    out = tmp_path / "slides.mp4"
    args += [
        "-filter_complex", "concat=n=3:v=1:a=0,format=yuv420p",
        "-c:v", "libx264", str(out),
    ]  # fmt: skip
    subprocess.run(args, check=True)
    return out


@pytest.fixture
def server(tmp_path):
    return create_server(build_deps(Settings(cache_dir=str(tmp_path / "cache"))))


async def test_scene_frames_and_ocr(tmp_path, server):
    video = _make_video(tmp_path)
    async with Client(server) as client:
        res = await client.call_tool("extract_frames", {"path": str(video)})
        assert not res.is_error
        out = res.structured_content
        times = [f["time_s"] for f in out["frames"]]
        assert len(times) == 3, times
        for got, want in zip(times, (0.0, 4.0, 8.0), strict=True):
            assert abs(got - want) < 0.5
        assert out["cached"] is False
        again = await client.call_tool("extract_frames", {"path": str(video)})
        assert again.structured_content["cached"] is True

        if importlib.util.find_spec("ocrmac") or importlib.util.find_spec("rapidocr_onnxruntime"):
            res = await client.call_tool(
                "extract_frames", {"path": str(video), "ocr": True, "include_images": 2}
            )
            assert not res.is_error
            texts = [f["ocr_text"].upper() for f in res.structured_content["frames"]]
            for text, (word, _, _) in zip(texts, SLIDES, strict=True):
                assert word in text
            assert len([c for c in res.content if c.type == "image"]) == 2


async def test_interval_mode(tmp_path, server):
    video = _make_video(tmp_path)
    async with Client(server) as client:
        res = await client.call_tool(
            "extract_frames", {"path": str(video), "mode": "interval", "interval_s": 5}
        )
    assert [round(f["time_s"]) for f in res.structured_content["frames"]] == [0, 5, 10]
