import subprocess
from pathlib import Path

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
