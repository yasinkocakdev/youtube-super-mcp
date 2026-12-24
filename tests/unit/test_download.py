"""Engine tests for media.download with a FAKE yt_dlp module (nothing is ever downloaded)."""

import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import download

VID = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={VID}"


def good_info(**over):
    info = {
        "id": VID,
        "title": "A talk",
        "duration": 120,
        "age_limit": 0,
        "availability": "public",
        "live_status": "not_live",
        "is_live": False,
        "was_live": False,
        "formats": [
            {"format_id": "140", "acodec": "mp4a", "vcodec": "none"},
            {"format_id": "137", "acodec": "none", "vcodec": "avc1"},
        ],
    }
    info.update(over)
    return info


class FakeYDL:
    instances: list["FakeYDL"] = []
    info: dict = {}
    write: str | None = "m4a"

    def __init__(self, opts):
        self.opts = opts
        self.extract_calls: list[tuple[str, bool]] = []
        self.download_calls: list[list[str]] = []
        FakeYDL.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=True, **kw):
        self.extract_calls.append((url, download))
        return FakeYDL.info

    def download(self, urls):
        self.download_calls.append(list(urls))
        if FakeYDL.write:
            tmpl = self.opts["outtmpl"]
            Path(tmpl.replace("%(ext)s", FakeYDL.write)).write_bytes(b"x" * 10)
        return 0


@pytest.fixture
def fake(monkeypatch):
    FakeYDL.instances = []
    FakeYDL.info = good_info()
    FakeYDL.write = "m4a"
    mod = types.ModuleType("yt_dlp")
    mod.YoutubeDL = FakeYDL  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "yt_dlp", mod)
    return FakeYDL


def run(tmp_path, kind="audio", max_duration_s=4 * 3600):
    return download.fetch(VID, kind, tmp_path, max_duration_s)


def refused(tmp_path, code, **kw):
    with pytest.raises(YTSMError) as e:
        run(tmp_path, **kw)
    assert e.value.code == code
    assert not any(i.download_calls for i in FakeYDL.instances)
    return e.value


def test_canonical_url():
    assert download.canonical_url(VID) == URL


def test_missing_library(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "yt_dlp", None)  # makes `import yt_dlp` fail
    with pytest.raises(YTSMError) as e:
        run(tmp_path)
    assert e.value.code == ErrorCode.DEPENDENCY_MISSING
    assert "uv sync --extra download" in e.value.hint
    assert "uvx --with" in e.value.hint


@pytest.mark.parametrize("age", [13, 18])
def test_age_restricted(fake, tmp_path, age):
    fake.info = good_info(age_limit=age)
    assert "age" in refused(tmp_path, ErrorCode.VIDEO_UNAVAILABLE).message.lower()


@pytest.mark.parametrize(
    "availability", ["private", "subscriber_only", "needs_auth", "premium_only", "weird"]
)
def test_availability_refused(fake, tmp_path, availability):
    fake.info = good_info(availability=availability)
    refused(tmp_path, ErrorCode.VIDEO_UNAVAILABLE)


@pytest.mark.parametrize("availability", ["public", "unlisted", None])
def test_availability_allowed(fake, tmp_path, availability):
    fake.info = good_info(availability=availability)
    assert run(tmp_path).cached is False


@pytest.mark.parametrize(
    "over",
    [
        {"live_status": "is_live"},
        {"live_status": "is_upcoming"},
        {"live_status": "post_live"},
        {"is_live": True, "live_status": None},
    ],
)
def test_live_refused(fake, tmp_path, over):
    fake.info = good_info(**over)
    refused(tmp_path, ErrorCode.VIDEO_UNAVAILABLE)


def test_was_live_vod_allowed(fake, tmp_path):
    fake.info = good_info(live_status="was_live", was_live=True)
    assert run(tmp_path).path.exists()


def test_too_long(fake, tmp_path):
    fake.info = good_info(duration=3601)
    err = refused(tmp_path, ErrorCode.INVALID_ARGUMENT, max_duration_s=3600)
    assert "max_duration_s" in err.hint


def test_exactly_max_duration_ok(fake, tmp_path):
    fake.info = good_info(duration=3600)
    assert run(tmp_path, max_duration_s=3600).duration_s == 3600


def test_drm_refused_for_chosen_kind(fake, tmp_path):
    fake.info = good_info(
        formats=[{"format_id": "a", "acodec": "mp4a", "vcodec": "none", "has_drm": True}]
    )
    assert "drm" in refused(tmp_path, ErrorCode.VIDEO_UNAVAILABLE).message.lower()


def test_drm_on_video_only_does_not_block_audio(fake, tmp_path):
    fake.info = good_info(
        formats=[
            {"format_id": "a", "acodec": "mp4a", "vcodec": "none"},
            {"format_id": "v", "acodec": "none", "vcodec": "avc1", "has_drm": True},
        ]
    )
    assert run(tmp_path, "audio").path.exists()
    with pytest.raises(YTSMError):
        run(tmp_path, "video")


def test_probe_uses_download_false_and_canonical_url(fake, tmp_path):
    run(tmp_path)
    probe = fake.instances[0]
    assert probe.extract_calls == [(URL, False)]
    assert fake.instances[-1].download_calls == [[URL]]


def forbidden_keys(opts):
    return {
        k
        for k in opts
        if k in {"cookiefile", "cookiesfrombrowser", "username", "password", "netrc",
                 "videopassword", "twofactor", "postprocessors"}
    }  # fmt: skip


@pytest.mark.parametrize(
    ("kind", "fmt"),
    [("audio", "bestaudio/best"), ("video", "bv*[height<=1080]+ba/b[height<=1080]")],
)
def test_options(fake, tmp_path, kind, fmt):
    fake.write = "mp4" if kind == "video" else "m4a"
    run(tmp_path, kind)
    for inst in fake.instances:
        o = inst.opts
        assert forbidden_keys(o) == set()
        assert o["noplaylist"] is True
        assert o["allow_unplayable_formats"] is False
        assert o["quiet"] is True and o["no_warnings"] is True
        assert o["overwrites"] is False
        assert o["max_filesize"] == 4 * 1024**3
        assert o["format"] == fmt
        name = f"{VID}.audio.%(ext)s" if kind == "audio" else f"{VID}.%(ext)s"
        assert o["outtmpl"] == str(tmp_path / name)


def test_result_fields(fake, tmp_path):
    r = run(tmp_path)
    assert r.video_id == VID and r.kind == "audio"
    assert r.path == tmp_path / f"{VID}.audio.m4a"
    assert r.title == "A talk" and r.duration_s == 120
    assert r.size_bytes == 10 and r.cached is False


def test_creates_output_dir(fake, tmp_path):
    out = tmp_path / "a" / "b"
    download.fetch(VID, "audio", out, 3600)
    assert (out / f"{VID}.audio.m4a").exists()


def test_cached_short_circuit(fake, tmp_path):
    (tmp_path / f"{VID}.audio.webm").write_bytes(b"abc")
    r = run(tmp_path)
    assert r.cached is True and r.path.name == f"{VID}.audio.webm" and r.size_bytes == 3
    assert r.title == "A talk"
    assert not any(i.download_calls for i in fake.instances)


def test_partial_files_are_not_cache(fake, tmp_path):
    (tmp_path / f"{VID}.m4a.part").write_bytes(b"abc")
    assert run(tmp_path).cached is False


def test_cached_still_refuses_restricted(fake, tmp_path):
    (tmp_path / f"{VID}.audio.webm").write_bytes(b"abc")
    fake.info = good_info(age_limit=18)
    with pytest.raises(YTSMError):
        run(tmp_path)


def test_nothing_written_is_upstream_error(fake, tmp_path):
    fake.write = None
    with pytest.raises(YTSMError) as e:
        run(tmp_path)
    assert e.value.code == ErrorCode.UPSTREAM_ERROR


def test_library_exception_is_upstream_error(fake, tmp_path, monkeypatch):
    def boom(self, url, download=True, **kw):
        raise RuntimeError("Private video. Sign in")

    monkeypatch.setattr(FakeYDL, "extract_info", boom)
    with pytest.raises(YTSMError) as e:
        run(tmp_path)
    assert e.value.code == ErrorCode.UPSTREAM_ERROR


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("audio", "m4a"),
        ("audio", "opus"),
        ("audio", "audio.mp4"),
        ("video", "mp4"),
        ("video", "webm"),
        ("video", "mkv"),
    ],
)
def test_earlier_download_of_the_same_kind_is_reused(fake, tmp_path, kind, name):
    (tmp_path / f"{VID}.{name}").write_bytes(b"abc")
    r = run(tmp_path, kind)
    assert r.cached is True and r.path.name == f"{VID}.{name}"


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("video", "m4a"),
        ("video", "audio.webm"),
        ("audio", "mp4"),
        ("audio", "webm"),
        ("audio", "mkv"),
        ("video", "f137.mp4"),
        ("audio", "f140.m4a"),
        ("video", "temp.mp4"),
        ("video", "mp4.part"),
        ("video", "mp4.ytdl"),
        ("video", "de.srt"),
        ("video", "en.vtt"),
        ("video", "jpg"),
        ("audio", "audio.jpg"),
    ],
)
def test_other_files_are_not_reused(fake, tmp_path, kind, name):
    other = tmp_path / f"{VID}.{name}"
    other.write_bytes(b"abc")
    fake.write = "mp4" if kind == "video" else "m4a"
    r = run(tmp_path, kind)
    assert r.cached is False and r.path != other
    assert other.read_bytes() == b"abc"


@pytest.mark.parametrize("name", ["file", "bad\x00dir", "x" * 300])
def test_output_dir_errors_are_clean(fake, tmp_path, name):
    (tmp_path / "file").write_bytes(b"x")
    with pytest.raises(YTSMError) as e:
        download.fetch(VID, "audio", tmp_path / name, 3600)
    assert e.value.code == ErrorCode.INVALID_ARGUMENT
    assert repr(str(tmp_path))[1:-1] in e.value.message  # paths are quoted with repr


# a plain <id>.webm may be audio saved by 0.2.0

_NEEDS_FFMPEG = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="needs ffmpeg and ffprobe",
)


def media(path, *, video=False, cover=False):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=1"]
    if video or cover:
        cmd += ["-f", "lavfi", "-i", "testsrc2=size=64x64:rate=5:duration=1"]
    if cover:
        cmd += ["-map", "0", "-map", "1", "-frames:v", "1", "-c:v", "mjpeg",
                "-disposition:v", "attached_pic"]  # fmt: skip
    subprocess.run([*cmd, str(path)], check=True)
    return path.read_bytes()


@pytest.fixture
def no_clobber(fake, monkeypatch):
    """Like yt-dlp with "overwrites": False: an existing file is left alone."""
    fake.write = "webm"

    def download_(self, urls):
        self.download_calls.append(list(urls))
        out = Path(self.opts["outtmpl"].replace("%(ext)s", FakeYDL.write))
        if not out.exists():
            out.write_bytes(b"new video")

    monkeypatch.setattr(fake, "download", download_)
    return fake


@_NEEDS_FFMPEG
@pytest.mark.parametrize(("name", "cover"), [("webm", False), ("mp4", False), ("mp4", True)])
def test_legacy_audio_is_not_returned_as_video(no_clobber, tmp_path, name, cover):
    no_clobber.write = name
    old = tmp_path / f"{VID}.{name}"
    before = media(old, cover=cover)
    r = run(tmp_path, "video")
    assert r.cached is False and r.path.name == f"{VID}.video.{name}"
    assert r.path.read_bytes() == b"new video"
    assert old.read_bytes() == before
    again = run(tmp_path, "video")
    assert again.cached is True and again.path == r.path


@_NEEDS_FFMPEG
def test_legacy_video_with_a_video_stream_is_reused(fake, tmp_path):
    media(tmp_path / f"{VID}.webm", video=True)
    r = run(tmp_path, "video")
    assert r.cached is True and r.path.name == f"{VID}.webm"


def test_without_ffprobe_a_plain_file_counts_as_video(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(download.shutil, "which", lambda name: None)
    (tmp_path / f"{VID}.webm").write_bytes(b"abc")
    assert run(tmp_path, "video").cached is True
