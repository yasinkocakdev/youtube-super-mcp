import base64
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import frames, ocr
from youtube_super_mcp.server import create_server


@pytest.fixture
def state(monkeypatch):
    st = {"extract": [], "ocr": [], "thumbs": [], "times": [0.0, 4.0, 8.0, 12.0, 16.0]}

    def fake_extract(path, *, mode, threshold, interval_s, max_frames, max_width, cache_dir):
        st["extract"].append((mode, threshold, interval_s, max_frames, max_width))
        d = Path(cache_dir) / "frames" / "abc" / f"{mode}-x"
        d.mkdir(parents=True, exist_ok=True)
        items = []
        for i, t in enumerate(st["times"][:max_frames]):
            p = d / f"frame_{i:03d}_{int(t * 1000)}.jpg"
            p.write_bytes(b"\xff\xd8full")
            items.append(frames.Frame(i, t, p))
        return frames.FrameSet(3725.0, items, d, cached=len(st["extract"]) > 1)

    def fake_thumb(frame, *, width=512):
        st["thumbs"].append((frame.name, width))
        t = frame.with_name(frame.stem + ".thumb.jpg")
        t.write_bytes(b"\xff\xd8thumb:" + frame.stem.encode())
        return t

    def fake_ocr(path, languages):
        st["ocr"].append((path.name, languages))
        return ocr.OcrOutcome(f"text of {path.stem}", "langs ignored")

    monkeypatch.setattr(frames, "extract", fake_extract)
    monkeypatch.setattr(frames, "make_thumbnail", fake_thumb)
    monkeypatch.setattr(ocr, "ocr_image", fake_ocr)
    monkeypatch.setattr(ocr, "pick_engine", lambda: "ocrmac")
    monkeypatch.setattr(frames, "require_tools", lambda: ("ffmpeg", "ffprobe"))
    return st


@pytest.fixture
def server(tmp_path):
    deps = build_deps(
        Settings(cache_dir=str(tmp_path / "cache")), now=lambda: datetime(2026, 12, 16, tzinfo=UTC)
    )
    return create_server(deps)


@pytest.fixture
def video(tmp_path):
    f = tmp_path / "talk.mp4"
    f.write_bytes(b"fake")
    return f


async def call(server, args, *, error=False):
    async with Client(server) as client:
        res = await client.call_tool("extract_frames", args)
    assert res.is_error == error
    return res


async def test_basic_structure(server, state, video):
    res = await call(server, {"path": str(video)})
    out = res.structured_content
    assert out["file"] == str(video)
    assert out["mode"] == "scene"
    assert out["duration_s"] == 3725.0
    assert [f["time_s"] for f in out["frames"]] == [0.0, 4.0, 8.0, 12.0, 16.0]
    assert out["frames"][0]["timestamp"] == "00:00"
    assert out["frames"][0]["ocr_text"] is None
    assert out["frames"][0]["path"].endswith("frame_000_0.jpg")
    assert out["frames_dir"].endswith("scene-x")
    assert out["cached"] is False
    assert out["notes"] == []
    assert state["extract"] == [("scene", 0.3, 30.0, 20, 1280)]
    assert state["ocr"] == []
    assert all(c.type == "text" for c in res.content)


async def test_hour_timestamp(server, state, video):
    state["times"] = [0.0, 3725.0]
    out = (await call(server, {"path": str(video)})).structured_content
    assert out["frames"][1]["timestamp"] == "1:02:05"


async def test_cached_flag_and_params(server, state, video):
    args = {"path": str(video), "mode": "interval", "interval_s": 10, "max_frames": 3,
            "max_width": 640, "threshold": 0.5}  # fmt: skip
    await call(server, args)
    out = (await call(server, args)).structured_content
    assert out["cached"] is True
    assert state["extract"][0] == ("interval", 0.5, 10.0, 3, 640)
    assert len(out["frames"]) == 3


async def test_ocr_on(server, state, video):
    out = (
        await call(server, {"path": str(video), "ocr": True, "ocr_languages": ["tr-TR"]})
    ).structured_content
    assert out["frames"][1]["ocr_text"] == "text of frame_001_4000"
    assert len(state["ocr"]) == 5
    assert state["ocr"][0][1] == ["tr-TR"]
    assert out["notes"] == ["langs ignored"]


async def test_ocr_without_extra_fails_before_extraction(server, state, video, monkeypatch):
    def boom():
        raise YTSMError(ErrorCode.DEPENDENCY_MISSING, "no ocr", "uv sync --extra vision")

    monkeypatch.setattr(ocr, "pick_engine", boom)
    res = await call(server, {"path": str(video), "ocr": True}, error=True)
    assert "DEPENDENCY_MISSING" in res.content[0].text
    assert state["extract"] == []


async def test_include_images_attaches_evenly_spread(server, state, video):
    res = await call(server, {"path": str(video), "include_images": 2})
    images = [c for c in res.content if c.type == "image"]
    assert len(images) == 2
    assert images[0].mime_type == "image/jpeg"
    assert base64.b64decode(images[0].data).endswith(b"frame_000_0")
    assert base64.b64decode(images[1].data).endswith(b"frame_004_16000")
    assert {w for _, w in state["thumbs"]} == {512}
    assert res.structured_content["frames"]


async def test_include_images_capped_by_frame_count(server, state, video):
    state["times"] = [0.0, 3.0]
    res = await call(server, {"path": str(video), "include_images": 10})
    assert len([c for c in res.content if c.type == "image"]) == 2


async def test_no_images_by_default(server, state, video):
    res = await call(server, {"path": str(video)})
    assert not [c for c in res.content if c.type == "image"]
    assert state["thumbs"] == []


async def test_missing_file(server, state, tmp_path):
    res = await call(server, {"path": str(tmp_path / "nope.mp4")}, error=True)
    assert "FILE_NOT_FOUND" in res.content[0].text


async def test_bad_extension(server, state, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x")
    res = await call(server, {"path": str(f)}, error=True)
    assert "INVALID_ARGUMENT" in res.content[0].text


async def test_url_is_rejected(server, state):
    res = await call(server, {"path": "https://youtu.be/abc.mp4"}, error=True)
    assert "INVALID_ARGUMENT" in res.content[0].text


async def test_missing_ffmpeg(server, state, video, monkeypatch):
    def boom():
        raise YTSMError(ErrorCode.DEPENDENCY_MISSING, "no ffmpeg", "brew install ffmpeg")

    monkeypatch.setattr(frames, "require_tools", boom)
    res = await call(server, {"path": str(video)}, error=True)
    assert "DEPENDENCY_MISSING" in res.content[0].text


@pytest.mark.parametrize(
    "bad",
    [
        {"threshold": 0},
        {"threshold": 1.5},
        {"interval_s": 0.5},
        {"max_frames": 0},
        {"max_frames": 101},
        {"max_width": 100},
        {"include_images": 11},
        {"include_images": -1},
        {"mode": "random"},
    ],
)
async def test_numeric_ranges(server, state, video, bad):
    res = await call(server, {"path": str(video), **bad}, error=True)
    assert state["extract"] == []
    assert res.content


@pytest.mark.parametrize("value", ["inf", "nan", "-inf"])
async def test_interval_must_be_finite(server, state, video, value):
    res = await call(
        server, {"path": str(video), "mode": "interval", "interval_s": value}, error=True
    )
    assert "interval_s" in res.content[0].text
    assert ("INVALID_ARGUMENT" in res.content[0].text) == (value == "inf")
