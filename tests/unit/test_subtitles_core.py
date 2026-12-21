import pytest

from youtube_super_mcp.core import subtitles
from youtube_super_mcp.core.subtitles import Translation
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import Segment

SEGS = [
    Segment(id=i, start=i * 2.0, end=i * 2.0 + 1.5, text=f"line {i}\n  spaced") for i in range(6)
]


def tr(*ids: int) -> list[Translation]:
    return [Translation(id=i, text=f"t{i}") for i in ids]


def test_original_cues_cover_all_segments():
    cues = subtitles.select_cues(SEGS, None)
    assert [c.id for c in cues] == list(range(6))
    assert cues[0].text == "line 0 spaced"


def test_translated_run_uses_original_times_and_sorts():
    cues = subtitles.select_cues(SEGS, tr(3, 2, 4))
    assert [(c.id, c.start, c.end, c.text) for c in cues] == [
        (2, 4.0, 5.5, "t2"),
        (3, 6.0, 7.5, "t3"),
        (4, 8.0, 9.5, "t4"),
    ]


def test_render_srt_and_vtt():
    cues = subtitles.select_cues(SEGS, tr(1))
    assert subtitles.render(cues, "srt") == "2\n00:00:02,000 --> 00:00:03,500\nt1\n\n"
    assert subtitles.render(cues, "vtt") == "WEBVTT\n\n2\n00:00:02.000 --> 00:00:03.500\nt1\n\n"
    assert subtitles.render(cues, "vtt", header=False).startswith("2\n")


def test_multiline_translation_keeps_lines_but_no_blank_lines():
    cues = subtitles.select_cues(SEGS, [Translation(id=0, text=" a \n\n b ")])
    assert cues[0].text == "a\nb"


@pytest.mark.parametrize(
    ("items", "needle"),
    [
        (tr(1, 3), "2"),  # gap
        (tr(1, 1), "duplicate"),
        (tr(1, 99), "99"),
        ([Translation(id=1, text="  \n ")], "empty"),
        ([], "translations"),
    ],
)
def test_invalid_translations(items, needle):
    with pytest.raises(YTSMError) as e:
        subtitles.select_cues(SEGS, items)
    assert e.value.code == ErrorCode.INVALID_ARGUMENT
    assert needle in e.value.message
    assert e.value.hint


def test_error_lists_at_most_ten_ids():
    segs = [Segment(id=i, start=i, end=i + 1, text="x") for i in range(40)]
    with pytest.raises(YTSMError) as e:
        subtitles.select_cues(segs, tr(0, 30))
    assert "1, 2, 3, 4, 5, 6, 7, 8, 9, 10" in e.value.message
    assert "11" not in e.value.message


def test_last_cue_number():
    cues = subtitles.select_cues(SEGS, None)
    for fmt in ("srt", "vtt"):
        assert subtitles.last_cue_number(subtitles.render(cues, fmt)) == 6
    assert subtitles.last_cue_number("WEBVTT\n\n") is None
