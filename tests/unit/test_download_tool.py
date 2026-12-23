"""download_media tool: check order and result shape, with a FAKE yt_dlp module."""

import sys
import types
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

VID = "dQw4w9WgXcQ"
INFO = {
    "id": VID,
    "title": "A talk",
    "duration": 120,
    "age_limit": 0,
    "availability": "public",
    "live_status": "not_live",
    "formats": [{"format_id": "140", "acodec": "mp4a", "vcodec": "none"}],
}
ARGS = {"video": f"https://youtu.be/{VID}", "rights_confirmed": True}


class FakeYDL:
    created = 0
    downloads: list[list[str]] = []
    info = INFO

    def __init__(self, opts):
        self.opts = opts
        FakeYDL.created += 1

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=True, **kw):
        return FakeYDL.info

    def download(self, urls):
        FakeYDL.downloads.append(list(urls))
        Path(self.opts["outtmpl"].replace("%(ext)s", "m4a")).write_bytes(b"12345")


@pytest.fixture(autouse=True)
def fake_lib(monkeypatch):
    FakeYDL.created = 0
    FakeYDL.downloads = []
    FakeYDL.info = INFO
    mod = types.ModuleType("yt_dlp")
    mod.YoutubeDL = FakeYDL  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "yt_dlp", mod)


def make_server(tmp_path, allow=True):
    deps = build_deps(
        Settings(cache_dir=str(tmp_path / "cache"), allow_media_download=allow),
        now=lambda: datetime(2026, 12, 16, tzinfo=UTC),
    )
    return create_server(deps)


async def call(server, args, *, error=False):
    async with Client(server) as client:
        res = await client.call_tool("download_media", args)
    assert res.is_error == error
    return res


async def test_description_states_the_rules(tmp_path):
    async with Client(make_server(tmp_path)) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    d = tools["download_media"].description
    for needle in (
        "ALLOW_MEDIA_DOWNLOAD=true",
        "rights_confirmed=true",
        "private",
        "age-restricted",
        "members-only",
        "live",
        "DRM",
        "cookies",
        "Terms of Service",
    ):
        assert needle in d


async def test_disabled_first(tmp_path):
    res = await call(make_server(tmp_path, allow=False), {"video": "x"}, error=True)
    assert "DOWNLOAD_DISABLED" in res.content[0].text
    assert "Terms of Service" in res.content[0].text
    assert FakeYDL.created == 0


async def test_rights_not_confirmed(tmp_path):
    res = await call(make_server(tmp_path), {"video": f"https://youtu.be/{VID}"}, error=True)
    assert "CONFIRMATION_REQUIRED" in res.content[0].text
    assert "permission" in res.content[0].text
    assert FakeYDL.created == 0


async def test_rights_checked_before_library(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "yt_dlp", None)
    res = await call(make_server(tmp_path), {"video": f"https://youtu.be/{VID}"}, error=True)
    assert "CONFIRMATION_REQUIRED" in res.content[0].text


async def test_missing_library(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "yt_dlp", None)
    res = await call(make_server(tmp_path), ARGS, error=True)
    assert "DEPENDENCY_MISSING" in res.content[0].text


async def test_invalid_ref(tmp_path):
    res = await call(make_server(tmp_path), {"video": "not a video", "rights_confirmed": True},
                     error=True)  # fmt: skip
    assert "INVALID_VIDEO_REF" in res.content[0].text
    assert FakeYDL.created == 0


async def test_refusals_surface(tmp_path):
    FakeYDL.info = {**INFO, "age_limit": 18}
    res = await call(make_server(tmp_path), ARGS, error=True)
    assert "VIDEO_UNAVAILABLE" in res.content[0].text
    assert FakeYDL.downloads == []


async def test_max_duration_validated(tmp_path):
    async with Client(make_server(tmp_path)) as client:
        res = await client.call_tool("download_media", {**ARGS, "max_duration_s": 7 * 3600})
    assert res.is_error


async def test_success_default_dir(tmp_path):
    res = await call(make_server(tmp_path), ARGS)
    sc = res.structured_content
    expected = tmp_path / "cache" / "media" / f"{VID}.audio.m4a"
    assert sc["path"] == str(expected) and expected.exists()
    assert sc["video_id"] == VID and sc["kind"] == "audio"
    assert sc["title"] == "A talk" and sc["duration_s"] == 120
    assert sc["size_bytes"] == 5 and sc["cached"] is False
    assert any("personal use" in n and "Terms of Service" in n for n in sc["notes"])
    hint = " ".join(sc["notes"])
    for tool in ("transcribe_local", "extract_frames", "cut_clips"):
        assert tool in hint
    assert FakeYDL.downloads == [[f"https://www.youtube.com/watch?v={VID}"]]


async def test_custom_output_dir_and_cached(tmp_path):
    out = tmp_path / "out"
    server = make_server(tmp_path)
    await call(server, {**ARGS, "output_dir": str(out)})
    res = await call(server, {**ARGS, "output_dir": str(out)})
    assert res.structured_content["cached"] is True
    assert (out / f"{VID}.audio.m4a").exists()
    assert len(FakeYDL.downloads) == 1
