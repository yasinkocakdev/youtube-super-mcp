"""Details of how ffmpeg, ffprobe and yt-dlp are called that nothing else would notice."""

import subprocess
from pathlib import Path

from youtube_super_mcp.media import clips, download, frames, whisper
from youtube_super_mcp.media.clips import ClipSpec, Cue


def test_percent_in_the_output_dir_is_escaped():
    outtmpl = download.build_options("video", "abcdefghijk", Path("a%b"))["outtmpl"]
    assert outtmpl.startswith("a%%b")


def test_srt_times_are_rounded_to_the_millisecond():
    # 1.001 s is 1000.999... ms and 2.01 s is 2009.999... ms in floating point
    assert "00:00:01,001 --> 00:00:02,010" in clips.render_srt([Cue(1.001, 2.01, "a")])


def test_no_subprocess_reads_the_mcp_stdin_or_runs_forever(tmp_path, monkeypatch):
    calls: list[tuple[list[str], dict]] = []

    def run(cmd, **kwargs):
        calls.append((list(cmd), kwargs))
        if Path(cmd[0]).name == "ffprobe":
            out = '{"streams": []}' if "json" in cmd else "10.0\n"
            return subprocess.CompletedProcess(cmd, 0, out, "")
        if "-filters" in cmd:
            return subprocess.CompletedProcess(cmd, 0, " .. subtitles V->V x\n", "")
        if cmd[-1] != "-":
            Path(cmd[-1]).write_bytes(b"data")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr("shutil.which", lambda name: f"/bin/{name}")
    source = tmp_path / "v.mp4"
    source.write_bytes(b"x")
    srt = tmp_path / "s.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:02,000\na\n")

    clips.cut(
        source,
        [ClipSpec(0, 5, "a")],
        vertical=False,
        subtitles=srt,
        output_dir=None,
        overwrite=False,
    )
    found = frames.extract(
        source,
        mode="scene",
        threshold=0.3,
        interval_s=30,
        max_frames=2,
        max_width=160,
        cache_dir=tmp_path / "cache",
    )
    frames.make_thumbnail(found.frames[0].path)
    whisper.check_input(source)
    download._is_audio_only(source)

    assert {Path(cmd[0]).name for cmd, _ in calls} == {"ffmpeg", "ffprobe"}
    for cmd, kwargs in calls:
        assert kwargs["timeout"] > 0, cmd
        assert kwargs["stdin"] == subprocess.DEVNULL, cmd
        if Path(cmd[0]).name == "ffmpeg":
            assert "-nostdin" in cmd, cmd
