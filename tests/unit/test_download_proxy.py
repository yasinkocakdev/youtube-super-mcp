"""download_media goes through YTSM_PROXY_URL (fake yt_dlp, nothing is downloaded)."""

import sys
import types
from pathlib import Path

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import YTSMError
from youtube_super_mcp.media import download
from youtube_super_mcp.server import create_server

VID = "dQw4w9WgXcQ"
PROXY = "http://alice:s3cr%40t@proxy.example:8080"


@pytest.fixture
def ydl(monkeypatch):
    state: dict = {"opts": [], "error": None}

    class FakeYDL:
        def __init__(self, opts):
            state["opts"].append(opts)
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            if state["error"]:
                raise RuntimeError(state["error"])
            return {"title": "t", "duration": 1, "availability": "public"}

        def download(self, urls):
            Path(self.opts["outtmpl"].replace("%(ext)s", "m4a")).write_bytes(b"x")

    module = types.ModuleType("yt_dlp")
    module.YoutubeDL = FakeYDL  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "yt_dlp", module)
    return state


def test_proxy_reaches_probe_and_download(ydl, tmp_path):
    download.fetch(VID, "audio", tmp_path, 60, PROXY)
    assert len(ydl["opts"]) == 2
    assert all(o["proxy"] == PROXY for o in ydl["opts"])


def test_no_proxy_option_by_default(ydl, tmp_path):
    download.fetch(VID, "audio", tmp_path, 60)
    assert all("proxy" not in o for o in ydl["opts"])


async def test_tool_passes_the_setting(ydl, tmp_path):
    settings = Settings(
        cache_dir=str(tmp_path / "cache"), allow_media_download=True, proxy_url=PROXY
    )
    async with Client(create_server(build_deps(settings))) as client:
        res = await client.call_tool("download_media", {"video": VID, "rights_confirmed": True})
    assert res.is_error is False
    assert ydl["opts"] and all(o["proxy"] == PROXY for o in ydl["opts"])


@pytest.mark.parametrize(
    "error",
    [
        f"Unable to connect to proxy {PROXY}",
        "Proxy rejected alice:s3cr%40t",
        "bad password s3cr@t for proxy",
        "x" * 290 + PROXY,  # cut off by the length limit
    ],
)
def test_errors_never_show_the_proxy_password(ydl, tmp_path, error):
    ydl["error"] = error
    with pytest.raises(YTSMError) as e:
        download.fetch(VID, "audio", tmp_path, 60, PROXY)
    assert "s3cr" not in str(e.value)


@pytest.mark.parametrize(
    ("password", "shown"),
    [("s3cr%2fx", "s3cr%2Fx"), ("s3cr x", "s3cr%20x"), ("s3cr%2Fx", "s3cr/x")],
)
def test_re_encoded_passwords_are_hidden_too(ydl, tmp_path, password, shown):
    ydl["error"] = f"proxy said no to {shown}"
    with pytest.raises(YTSMError) as e:
        download.fetch(VID, "audio", tmp_path, 60, f"http://alice:{password}@proxy.example:8080")
    assert "s3cr" not in str(e.value)
