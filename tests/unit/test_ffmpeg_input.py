"""The ffmpeg input restrictions against the real binaries (generated clips, no network)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import clips, frames, whisper
from youtube_super_mcp.media.clips import ClipSpec

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="needs ffmpeg and ffprobe",
)

VIDEO = ["mp4", "mov", "mkv", "webm", "avi", "m4v"]
AUDIO = ["m4a", "mp3", "wav", "flac", "ogg", "opus", "aac"]


def make(path: Path, *, video: bool) -> Path:
    inputs = ["-f", "lavfi", "-i", "sine=duration=2"]
    if video:
        inputs += ["-f", "lavfi", "-i", "testsrc2=size=64x64:rate=10:duration=2"]
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-shortest", f"file:{path}"], check=True
    )  # fmt: skip
    return path


def playlist(tmp_path: Path) -> Path:
    make(tmp_path / "seg.mp4", video=True)
    path = tmp_path / "list.mp4"
    path.write_text("ffconcat version 1.0\nfile seg.mp4\n")
    return path


def cut(source: Path, out: Path):
    return clips.cut(
        source,
        [ClipSpec(0, 1.5, "a")],
        vertical=False,
        subtitles=None,
        output_dir=out,
        overwrite=False,
    )


def extract(source: Path, cache: Path):
    return frames.extract(
        source,
        mode="interval",
        threshold=0.3,
        interval_s=1.0,
        max_frames=2,
        max_width=160,
        cache_dir=cache,
    )


@pytest.mark.parametrize("ext", VIDEO)
def test_video_types_still_work(tmp_path, ext):
    source = make(tmp_path / f"v.{ext}", video=True)
    assert cut(source, tmp_path / "out").clips[0].size_bytes > 0
    found = extract(source, tmp_path / "cache")
    assert frames.make_thumbnail(found.frames[0].path, width=64).is_file()
    whisper.check_input(source)


@pytest.mark.parametrize("ext", AUDIO)
def test_audio_types_are_accepted(tmp_path, ext):
    whisper.check_input(make(tmp_path / f"a.{ext}", video=False))


_NAMES = ["-dash.mp4"]
if os.name != "nt":  # no ":" in Windows file names
    _NAMES += ["Lesson: part 1.mp4", "concat:x.mp4"]


@pytest.mark.parametrize("name", _NAMES)
def test_awkward_relative_names(tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)
    make(tmp_path / name, video=True)
    assert cut(Path(name), Path("-od")).clips[0].size_bytes > 0
    assert extract(Path(name), Path("cache")).frames


@pytest.mark.parametrize(
    "read",
    [
        lambda p, tmp: cut(p, tmp / "out"),
        lambda p, tmp: extract(p, tmp / "cache"),
        lambda p, tmp: whisper.check_input(p),
    ],
    ids=["cut", "frames", "transcribe"],
)
def test_playlist_posing_as_media_is_refused(tmp_path, read):
    with pytest.raises(YTSMError) as e:
        read(playlist(tmp_path), tmp_path)
    assert e.value.code == ErrorCode.INVALID_ARGUMENT
    assert not list(tmp_path.glob("out/*"))
    assert not list(tmp_path.glob("cache/**/*.jpg"))


@pytest.mark.parametrize("fmt", ["aiff", "caf", "au", "ac3", "eac3", "wv", "tta"])
def test_self_contained_audio_under_another_name_is_accepted(tmp_path, fmt):
    path = tmp_path / "a.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=1",
         "-ac", "2", "-f", fmt, str(path)],
        check=True,
    )  # fmt: skip
    whisper.check_input(path)


def test_amr_is_accepted(tmp_path):
    path = tmp_path / "a.wav"
    path.write_bytes(b"#!AMR\n" + (b"\x3c" + bytes(31)) * 50)
    whisper.check_input(path)


async def test_transcription_refuses_a_playlist_before_the_engine(tmp_path, monkeypatch):
    ran: list[Path] = []

    def engine(path, model, language):
        ran.append(path)
        return whisper.RawResult(segments=[], language="en")

    monkeypatch.setattr(whisper, "resolve_engine", lambda name: "mlx")
    monkeypatch.setitem(whisper.RUNNERS, "mlx", engine)
    with pytest.raises(YTSMError) as e:
        await whisper.transcribe_file(
            playlist(tmp_path), model="tiny", language=None, engine="auto"
        )
    assert e.value.code == ErrorCode.INVALID_ARGUMENT
    assert "playlists are refused" in e.value.message
    assert ran == []


def test_interval_sample_past_the_last_frame_is_skipped(tmp_path):
    source = make(tmp_path / "v.webm", video=True)  # 2.008 s long, last frame at 1.9 s
    found = extract(source, tmp_path / "cache")
    assert [f.time_s for f in found.frames] == [0.0]
    assert extract(source, tmp_path / "cache").cached


def test_truncated_video_is_an_error(tmp_path):
    source = tmp_path / "v.mp4"
    cmd = [
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=6:r=10:s=160x120",
        "-g", "10", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(source),
    ]  # fmt: skip
    subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, timeout=60)
    data = source.read_bytes()
    source.write_bytes(data[: len(data) * 6 // 10])
    with pytest.raises(YTSMError):
        extract(source, tmp_path / "cache")


def test_tag_that_is_not_utf8(tmp_path):
    source = make(tmp_path / "v.mkv", video=True)
    tagged = tmp_path / "tagged.mkv"
    cmd = ["ffmpeg", "-v", "error", "-i", str(source), "-c", "copy", "-metadata", "title=AAAA"]
    subprocess.run([*cmd, str(tagged)], check=True, stdin=subprocess.DEVNULL, timeout=60)
    data = tagged.read_bytes()
    assert b"AAAA" in data
    tagged.write_bytes(data.replace(b"AAAA", b"caf\xe9"))
    found = frames.extract(
        tagged,
        mode="scene",  # reads the log of ffmpeg, which prints the tags
        threshold=0.3,
        interval_s=1.0,
        max_frames=2,
        max_width=160,
        cache_dir=tmp_path / "cache",
    )
    assert found.frames
    assert cut(tagged, tmp_path / "out").clips
