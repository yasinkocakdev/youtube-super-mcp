import os
import subprocess
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import clips
from youtube_super_mcp.media.clips import ClipSpec, Cue


def spec(start=0.0, end=10.0, label="a"):
    return ClipSpec(start, end, label)


def code_of(exc_info):
    return exc_info.value.code


# validation


def test_validate_accepts_normal_and_overlapping():
    clips.validate_clips([spec(0, 10), spec(5, 20)], 30.0)


def test_validate_count():
    with pytest.raises(YTSMError) as e:
        clips.validate_clips([])
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    with pytest.raises(YTSMError):
        clips.validate_clips([spec()] * 21)
    clips.validate_clips([spec()] * 20)


@pytest.mark.parametrize(
    ("start", "end"),
    [(-1, 5), (5, 5), (6, 5), (0, 0.5), (0, 181), (float("nan"), 5)],
)
def test_validate_bad_bounds_and_lengths(start, end):
    with pytest.raises(YTSMError) as e:
        clips.validate_clips([spec(start, end)])
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT


def test_validate_length_edges_ok():
    clips.validate_clips([spec(0, 1), spec(0, 180)])


def test_validate_end_past_duration():
    clips.validate_clips([spec(10, 20.4)], 20.0)
    with pytest.raises(YTSMError) as e:
        clips.validate_clips([spec(10, 20.6)], 20.0)
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT


# slug


@pytest.mark.parametrize(
    ("label", "slug"),
    [
        ("Çok Güzel ŞöyleIğ", "cok-guzel-soyleig"),
        ("İstanbul'da ÖĞLE", "istanbul-da-ogle"),
        ("Hello, World!!", "hello-world"),
        ("???", "clip"),
        ("é à ñ", "e-a-n"),
        ("x" * 100, "x" * 40),
    ],
)
def test_slugify(label, slug):
    assert clips.slugify(label) == slug


def test_slugify_trims_dash_at_cut():
    assert not clips.slugify("a" * 39 + " bbb").endswith("-")


# SRT

SRT = """1
00:00:01,000 --> 00:00:03,000
before

2
00:00:08,000 --> 00:00:12,000
crossing start

3
00:00:14,000 --> 00:00:16,000
inside

4
00:00:18,000 --> 00:00:22,000
crossing end

5
00:00:30,000 --> 00:00:31,000
after
"""


def test_parse_srt():
    cues = clips.parse_srt(SRT)
    assert len(cues) == 5
    assert cues[1] == Cue(8.0, 12.0, "crossing start")


def test_parse_srt_multiline_and_crlf_and_bom():
    cues = clips.parse_srt("﻿1\r\n00:00:01,500 --> 00:00:02,000\r\nline1\r\nline2\r\n")
    assert cues == [Cue(1.5, 2.0, "line1\nline2")]


def test_shift_cues_inside_edges_outside():
    out = clips.shift_cues(clips.parse_srt(SRT), 10.0, 20.0)
    assert out == [
        Cue(0.0, 2.0, "crossing start"),
        Cue(4.0, 6.0, "inside"),
        Cue(8.0, 10.0, "crossing end"),
    ]


def test_shift_cues_touching_edges_dropped():
    cues = [Cue(0, 10, "ends at start"), Cue(20, 25, "starts at end")]
    assert clips.shift_cues(cues, 10.0, 20.0) == []


def test_render_srt_roundtrip():
    cues = [Cue(0.0, 2.5, "a"), Cue(3661.25, 3662.0, "b")]
    text = clips.render_srt(cues)
    assert "1\n00:00:00,000 --> 00:00:02,500\na" in text
    assert "01:01:01,250 --> 01:01:02,000" in text
    assert clips.parse_srt(text) == cues


# command construction


def test_filter_none_horizontal_without_subs():
    assert clips.build_filter(vertical=False, subtitles=None) is None


def test_filter_vertical_chain():
    vf = clips.build_filter(vertical=True, subtitles=None)
    assert vf == "crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',scale=1080:1920,setsar=1"


def test_filter_subtitles_after_scale_and_escaped():
    vf = clips.build_filter(vertical=True, subtitles=Path("/tmp/a b/it's:x,y.srt"))
    assert vf is not None
    assert vf.index("scale=1080:1920") < vf.index("subtitles=")
    # two-level escaping: option value first (\ ' :), then the filtergraph (\ ' , ; [ ])
    assert vf.endswith("subtitles=filename=/tmp/a b/it\\\\\\'s\\\\:x\\,y.srt")


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (PureWindowsPath(r"C:\Users\a b\clip01.srt"), "C\\\\:/Users/a b/clip01.srt"),
        (PurePosixPath("/tmp/a b/clip01.srt"), "/tmp/a b/clip01.srt"),
    ],
)
def test_filter_gets_forward_slashes(path, expected):
    assert clips.build_filter(vertical=False, subtitles=path) == f"subtitles=filename={expected}"


def test_escape_plain_path_unchanged_except_slashes():
    assert clips._escape_filter_path("/tmp/clip01.srt") == "/tmp/clip01.srt"


def test_build_command():
    cmd = clips.build_command("ffmpeg", Path("in.mp4"), spec(2, 7), Path("o.mp4"), vf="scale=1:1")
    assert cmd[:2] == ["ffmpeg", "-hide_banner"]
    assert cmd[cmd.index("-ss") + 1] == "2.000"
    assert cmd[cmd.index("-t") + 1] == "5.000"
    assert cmd.index("-ss") < cmd.index("-i")  # input seek, re-encoded: frame accurate
    assert cmd[cmd.index("-vf") + 1] == "scale=1:1"
    for token in ("libx264", "veryfast", "20", "aac", "128k", "+faststart"):
        assert token in cmd
    assert cmd[-1] == "o.mp4"
    assert "-vf" not in clips.build_command("ffmpeg", Path("i"), spec(), Path("o"), vf=None)


# cut() with a fake runner


class FakeRun:
    def __init__(self, *, filters="", duration="20.0", fail=False):
        self.calls: list[list[str]] = []
        self.filters = filters
        self.duration = duration
        self.fail = fail

    def __call__(self, cmd, timeout):
        cmd = list(cmd)
        self.calls.append(cmd)
        if "-filters" in cmd:
            return subprocess.CompletedProcess(cmd, 0, self.filters, "")
        if Path(cmd[0]).name == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, self.duration + "\n", "")
        if self.fail:
            return subprocess.CompletedProcess(cmd, 1, "", "boom\nlast line")
        Path(cmd[-1]).write_bytes(b"mp4data")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    @property
    def cuts(self):
        return [c for c in self.calls if "-ss" in c]


@pytest.fixture
def fake(monkeypatch):
    f = FakeRun()
    monkeypatch.setattr(clips, "_run", f)
    monkeypatch.setattr(clips, "require_tools", lambda: ("ffmpeg", "ffprobe"))
    return f


@pytest.fixture
def source(tmp_path):
    p = tmp_path / "talk.mp4"
    p.write_bytes(b"x")
    return p


def run_cut(source, specs, **kw):
    kw.setdefault("vertical", False)
    kw.setdefault("subtitles", None)
    kw.setdefault("output_dir", None)
    kw.setdefault("overwrite", False)
    return clips.cut(source, specs, **kw)


def test_cut_default_dir_and_names(fake, source):
    res = run_cut(source, [spec(0, 5, "Çok İyi"), spec(10, 16, "b")])
    assert res.output_dir == source.parent / "talk_clips"
    assert [c.path.name for c in res.clips] == ["01_cok-iyi.mp4", "02_b.mp4"]
    assert res.clips[0].size_bytes == 7
    assert res.clips[1].duration_s == 6.0
    assert len(fake.cuts) == 2


def test_cut_vertical_uses_filter(fake, source):
    run_cut(source, [spec(0, 5)], vertical=True)
    cmd = fake.cuts[0]
    assert "scale=1080:1920" in cmd[cmd.index("-vf") + 1]


def test_cut_rejects_end_past_duration(fake, source):
    fake.duration = "8.0"
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 9)])
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    assert fake.cuts == []


def test_overwrite_rule(fake, source, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "01_a.mp4").write_bytes(b"old")
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5, "a"), spec(5, 9, "b")], output_dir=out)
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    assert "01_a.mp4" in e.value.message
    assert fake.cuts == []  # nothing ran, not even the clip that was free
    assert (out / "01_a.mp4").read_bytes() == b"old"
    run_cut(source, [spec(0, 5, "a")], output_dir=out, overwrite=True)
    assert (out / "01_a.mp4").read_bytes() == b"mp4data"


def test_missing_subtitles_filter(fake, source, tmp_path):
    fake.filters = " T. scale  V->V  Scale\n"
    srt = tmp_path / "s.srt"
    srt.write_text(SRT)
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)], subtitles=srt)
    assert code_of(e) == ErrorCode.DEPENDENCY_MISSING
    assert "libass" in (e.value.hint or "")
    assert fake.cuts == []


def test_subtitles_burned_with_shifted_temp_srt(fake, source, tmp_path, monkeypatch):
    fake.filters = " .. subtitles  V->V  Render text subtitles\n"
    srt = tmp_path / "s.srt"
    srt.write_text(SRT)
    seen = {}
    real = fake.__call__

    def spy(cmd, timeout):
        if "-vf" in cmd:
            vf = cmd[list(cmd).index("-vf") + 1]
            path = vf.split("filename=")[1].replace("\\", "")
            seen[cmd[-1]] = Path(path).read_text()
        return real(cmd, timeout)

    monkeypatch.setattr(clips, "_run", spy)
    res = run_cut(source, [spec(10, 20, "mid")], subtitles=srt)
    assert res.notes == []
    text = next(iter(seen.values()))
    assert "00:00:00,000 --> 00:00:02,000\ncrossing start" in text
    assert "before" not in text


def test_clip_without_cues_is_cut_without_filter_and_noted(fake, source, tmp_path):
    fake.filters = " .. subtitles  V->V  x\n"
    fake.duration = "40.0"
    srt = tmp_path / "s.srt"
    srt.write_text(SRT)
    res = run_cut(source, [spec(23, 28, "quiet")], subtitles=srt)
    assert "-vf" not in fake.cuts[0]
    assert "Clip 1" in res.notes[0]


def test_ffmpeg_failure_is_upstream_error_and_cleans_partial(fake, source):
    fake.fail = True
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)])
    assert code_of(e) == ErrorCode.UPSTREAM_ERROR
    assert "last line" in e.value.message
    assert not (source.parent / "talk_clips" / "01_a.mp4").exists()


# the source, older clips and links are never destroyed


@pytest.mark.parametrize("link", ["none", "symlink", "hardlink"])
def test_target_that_is_the_source_is_refused(fake, tmp_path, link):
    fake.fail = True  # the old code deleted the target when ffmpeg failed
    out = tmp_path / "out"
    out.mkdir()
    source = out / "01_a.mp4" if link == "none" else tmp_path / "talk.mp4"
    source.write_bytes(b"original")
    if link == "symlink":
        (out / "01_a.mp4").symlink_to(source)
    elif link == "hardlink":
        (out / "01_a.mp4").hardlink_to(source)
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)], output_dir=out, overwrite=True)
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    assert source.read_bytes() == b"original"
    assert fake.cuts == []


def test_source_reached_through_a_missing_folder_is_refused(fake, tmp_path):
    source = tmp_path / "01_a.mp4"
    source.write_bytes(b"original")
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)], output_dir=tmp_path / "new" / "..", overwrite=True)
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    assert source.read_bytes() == b"original"


def test_target_that_is_the_subtitles_file_is_refused(fake, source, tmp_path):
    fake.filters = " .. subtitles  V->V  x\n"
    srt = tmp_path / "s.srt"
    srt.write_text(SRT)
    (tmp_path / "01_a.mp4").hardlink_to(srt)
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)], subtitles=srt, output_dir=tmp_path, overwrite=True)
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    assert srt.read_text() == SRT


@pytest.mark.parametrize("dangling", [False, True])
@pytest.mark.parametrize("overwrite", [False, True])
def test_symlink_at_the_target_is_refused(fake, source, tmp_path, dangling, overwrite):
    out = tmp_path / "out"
    out.mkdir()
    victim = tmp_path / "victim.txt"
    if not dangling:
        victim.write_bytes(b"keep")
    (out / "01_a.mp4").symlink_to(victim)
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)], output_dir=out, overwrite=overwrite)
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    assert "link" in e.value.message
    assert victim.exists() != dangling
    assert dangling or victim.read_bytes() == b"keep"


def test_symlinked_output_folder_is_allowed(fake, source, tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "alias").symlink_to(tmp_path / "real")
    run_cut(source, [spec(0, 5)], output_dir=tmp_path / "alias")
    assert (tmp_path / "real" / "01_a.mp4").read_bytes() == b"mp4data"


@pytest.mark.parametrize("failure", ["error", "timeout", "cancel"])
def test_failed_recut_keeps_the_older_clip(fake, source, tmp_path, monkeypatch, failure):
    out = tmp_path / "out"
    out.mkdir()
    (out / "01_a.mp4").write_bytes(b"older clip")

    def broken(cmd, timeout):
        if "-ss" not in cmd:
            return fake(cmd, timeout)
        Path(cmd[-1]).write_bytes(b"half")
        if failure == "timeout":
            raise YTSMError(ErrorCode.UPSTREAM_ERROR, "did not finish", "x")
        if failure == "cancel":
            raise KeyboardInterrupt
        return subprocess.CompletedProcess(cmd, 1, "", f"{cmd[-1]}: boom")

    monkeypatch.setattr(clips, "_run", broken)
    with pytest.raises(KeyboardInterrupt if failure == "cancel" else YTSMError) as e:
        run_cut(source, [spec(0, 5)], output_dir=out, overwrite=True)
    assert (out / "01_a.mp4").read_bytes() == b"older clip"
    assert [p.name for p in out.iterdir()] == ["01_a.mp4"]
    if failure == "error":
        assert str(out / "01_a.mp4") in e.value.message  # not the temp name


@pytest.mark.parametrize("hard_links", [True, False])
def test_file_that_appears_meanwhile_is_not_replaced(
    fake, source, tmp_path, monkeypatch, hard_links
):
    out = tmp_path / "out"

    def racing(cmd, timeout):
        result = fake(cmd, timeout)
        if "-ss" in cmd:
            (out / "01_a.mp4").write_bytes(b"someone else")
        return result

    def no_links(*args, **kwargs):
        raise PermissionError("no hard links here")

    monkeypatch.setattr(clips, "_run", racing)
    if not hard_links:
        monkeypatch.setattr("os.link", no_links)
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)], output_dir=out)
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    assert (out / "01_a.mp4").read_bytes() == b"someone else"
    assert [p.name for p in out.iterdir()] == ["01_a.mp4"]


@pytest.mark.parametrize("case", ["output_is_file", "read_only", "long_name"])
def test_output_folder_errors_name_the_path(fake, source, tmp_path, case):
    out = tmp_path / ("x" * 300 if case == "long_name" else "out")
    if case == "output_is_file":
        out.write_bytes(b"x")
    elif case == "read_only":
        out.mkdir(mode=0o500)
        if os.access(out, os.W_OK):
            pytest.skip("permissions are not enforced here")
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)], output_dir=out)
    assert code_of(e) == ErrorCode.INVALID_ARGUMENT
    assert repr(str(out))[1:-1] in e.value.message  # paths are quoted with repr


def test_relative_paths_reach_ffmpeg_absolute(fake, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    name = "-dash.mp4" if os.name == "nt" else "-concat:a.mp4"  # no ":" in Windows names
    Path(name).write_bytes(b"x")
    run_cut(Path(name), [spec(0, 5)], output_dir=Path("-od"))
    cmd = fake.cuts[0]
    assert cmd[cmd.index("-i") + 1] == str(tmp_path / name)
    assert cmd[-1].startswith(str(tmp_path / "-od"))


def test_inputs_are_restricted_to_local_media(fake, source):
    run_cut(source, [spec(0, 5)])
    for cmd in fake.calls:
        if "-ss" not in cmd and "format=duration" not in cmd:
            continue
        before = cmd[: cmd.index("-i")] if "-i" in cmd else cmd
        assert before[before.index("-protocol_whitelist") + 1] == "file"
        assert "-format_whitelist" in before


def test_overwrite_keeps_the_clip_mode(fake, source, tmp_path):
    old = tmp_path / "01_a.mp4"
    old.write_bytes(b"old")
    old.chmod(0o600)
    mode = old.stat().st_mode  # Windows only keeps the read-only bit
    run_cut(source, [spec(0, 5)], output_dir=tmp_path, overwrite=True)
    assert old.read_bytes() == b"mp4data"
    assert old.stat().st_mode == mode


@pytest.mark.parametrize(("start", "end"), [(0.001, 1.001), (76.1, 256.1)])
def test_validate_length_edges_with_float_starts(start, end):
    clips.validate_clips([spec(start, end)])


def test_messages_do_not_echo_huge_paths(fake, source, tmp_path):
    with pytest.raises(YTSMError) as e:
        run_cut(source, [spec(0, 5)], output_dir=tmp_path / ("x" * 100_000))
    assert len(e.value.message) < 1500
