import subprocess
from pathlib import Path

import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import frames

SHOWINFO = """\
[Parsed_showinfo_1 @ 0x1] n:   0 pts:  96000 pts_time:4.0      duration: 1 fmt:yuv420p
[Parsed_showinfo_1 @ 0x1] n:   1 pts: 192000 pts_time:8.04     duration: 1 fmt:yuv420p
frame=  2 fps=0.0 q=-0.0 size=N/A time=00:00:12.00
"""


def test_parse_showinfo():
    assert frames.parse_showinfo(SHOWINFO) == [4.0, 8.04]
    assert frames.parse_showinfo("nothing here") == []


def test_select_evenly_keeps_first_and_caps():
    times = [float(i) for i in range(10)]
    assert frames.select_evenly(times, 20) == times
    picked = frames.select_evenly(times, 4)
    assert len(picked) == 4
    assert picked[0] == 0.0
    assert picked == sorted(picked)
    assert frames.select_evenly(times, 1) == [0.0]


def test_interval_times():
    assert frames.interval_times(100.0, 30.0) == [0.0, 30.0, 60.0, 90.0]
    assert frames.interval_times(0.0, 30.0) == [0.0]


class FakeFfmpeg:
    def __init__(self, duration="12.0", scene_stderr=SHOWINFO, fail_on=None):
        self.calls: list[list[str]] = []
        self.duration = duration
        self.scene_stderr = scene_stderr
        self.fail_on = fail_on

    def __call__(self, cmd, timeout):
        self.calls.append(list(cmd))
        name = Path(cmd[0]).name
        if name == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, self.duration + "\n", "")
        if self.fail_on and self.fail_on in " ".join(cmd):
            return subprocess.CompletedProcess(cmd, 1, "", "boom\n" * 50 + "Invalid data found")
        if any("select=" in c for c in cmd):
            return subprocess.CompletedProcess(cmd, 0, "", self.scene_stderr)
        out = Path(cmd[-1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\xff\xd8jpeg")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    @property
    def extract_calls(self):
        return [c for c in self.calls if c[-1].endswith(".jpg")]


@pytest.fixture
def fake(monkeypatch):
    f = FakeFfmpeg()
    monkeypatch.setattr(frames, "_run", f)
    monkeypatch.setattr(frames.shutil, "which", lambda n: f"/bin/{n}")
    return f


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "v.mp4"
    p.write_bytes(b"fake")
    return p


def run(video, tmp_path, **kw):
    args = dict(mode="scene", threshold=0.3, interval_s=30.0, max_frames=20, max_width=1280)
    args.update(kw)
    return frames.extract(video, cache_dir=tmp_path / "cache", **args)


def test_scene_mode_includes_first_frame(fake, video, tmp_path):
    res = run(video, tmp_path)
    assert [f.time_s for f in res.frames] == [0.0, 4.0, 8.04]
    assert res.duration_s == 12.0
    assert res.cached is False
    assert all(f.path.is_file() for f in res.frames)
    assert res.frames[1].path.name == "frame_001_4000.jpg"
    assert "frames" in res.dir.parts
    assert len(fake.extract_calls) == 3
    scene_cmd = next(c for c in fake.calls if any("select=" in x for x in c))
    assert any("gt(scene,0.3)" in x for x in scene_cmd)


def test_scene_mode_caps_frames(fake, video, tmp_path):
    fake.scene_stderr = "\n".join(f"pts_time:{i}.5" for i in range(1, 31))
    res = run(video, tmp_path, max_frames=5)
    assert len(res.frames) == 5
    assert res.frames[0].time_s == 0.0
    assert [f.index for f in res.frames] == [0, 1, 2, 3, 4]


def test_interval_mode(fake, video, tmp_path):
    fake.duration = "100.0"
    res = run(video, tmp_path, mode="interval", interval_s=30.0)
    assert [f.time_s for f in res.frames] == [0.0, 30.0, 60.0, 90.0]
    assert not any(any("select=" in x for x in c) for c in fake.calls)


def test_cache_hit_does_not_rerun_ffmpeg(fake, video, tmp_path):
    first = run(video, tmp_path)
    n = len(fake.calls)
    second = run(video, tmp_path)
    assert second.cached is True
    assert len(fake.calls) == n
    assert [f.time_s for f in second.frames] == [f.time_s for f in first.frames]
    assert second.dir == first.dir


def test_different_params_use_other_dir(fake, video, tmp_path):
    a = run(video, tmp_path)
    b = run(video, tmp_path, threshold=0.5)
    assert a.dir != b.dir
    assert b.cached is False


def test_cache_invalidated_when_frame_file_missing(fake, video, tmp_path):
    first = run(video, tmp_path)
    first.frames[1].path.unlink()
    assert run(video, tmp_path).cached is False


def test_missing_ffmpeg(monkeypatch, video, tmp_path):
    monkeypatch.setattr(frames.shutil, "which", lambda n: None)
    with pytest.raises(YTSMError) as e:
        run(video, tmp_path)
    assert e.value.code == ErrorCode.DEPENDENCY_MISSING


def test_ffmpeg_failure_surfaces_stderr_tail(fake, video, tmp_path):
    fake.fail_on = "select="
    with pytest.raises(YTSMError) as e:
        run(video, tmp_path)
    assert e.value.code == ErrorCode.UPSTREAM_ERROR
    assert "Invalid data found" in e.value.message
    assert e.value.message.count("boom") < 50


def test_bad_duration(fake, video, tmp_path):
    fake.duration = "N/A"
    with pytest.raises(YTSMError) as e:
        run(video, tmp_path)
    assert e.value.code == ErrorCode.INVALID_ARGUMENT


def test_thumbnail(fake, tmp_path):
    src = tmp_path / "frame.jpg"
    src.write_bytes(b"x")
    thumb = frames.make_thumbnail(src, width=512)
    assert thumb.is_file()
    assert thumb != src
    assert any("512" in " ".join(c) for c in fake.calls)
    n = len(fake.calls)
    assert frames.make_thumbnail(src, width=512) == thumb
    assert len(fake.calls) == n


def with_last_packet(fake, seconds, stderr=""):
    """Answer the packet probe: the video stream ends at `seconds`."""

    def run_(cmd, timeout):
        if "packet=pts_time" in cmd:
            fake.calls.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, f"{seconds}\n", stderr)
        return fake(cmd, timeout)

    return run_


def test_samples_past_the_last_frame_are_skipped(fake, video, tmp_path, monkeypatch):
    fake.duration = "100.0"
    fake.fail_on = "60.000"
    monkeypatch.setattr(frames, "_run", with_last_packet(fake, 55.2))
    res = run(video, tmp_path, mode="interval")
    assert [f.time_s for f in res.frames] == [0.0, 30.0]


@pytest.mark.parametrize(("last", "stderr"), [(99.9, ""), (55.2, "partial file"), ("N/A", "")])
def test_a_real_failure_is_not_a_skipped_frame(fake, video, tmp_path, monkeypatch, last, stderr):
    # A full disk or a damaged file must not end as a short, cached result.
    fake.duration = "100.0"
    fake.fail_on = "60.000"
    monkeypatch.setattr(frames, "_run", with_last_packet(fake, last, stderr))
    with pytest.raises(YTSMError) as e:
        run(video, tmp_path, mode="interval")
    assert "Invalid data found" in e.value.message
    fake.fail_on = None
    res = run(video, tmp_path, mode="interval")
    assert (res.cached, len(res.frames)) == (False, 4)


def test_no_frame_at_all_is_still_an_error(fake, video, tmp_path):
    fake.fail_on = "-frames:v"
    with pytest.raises(YTSMError) as e:
        run(video, tmp_path, mode="interval")
    assert e.value.code == ErrorCode.UPSTREAM_ERROR


def test_timeout_is_not_treated_as_a_missing_frame(fake, video, tmp_path, monkeypatch):
    fake.duration = "100.0"

    def slow(cmd, timeout):
        if "30.000" in cmd:
            raise YTSMError(ErrorCode.UPSTREAM_ERROR, "did not finish", "x")
        return fake(cmd, timeout)

    monkeypatch.setattr(frames, "_run", slow)
    with pytest.raises(YTSMError):
        run(video, tmp_path, mode="interval")
