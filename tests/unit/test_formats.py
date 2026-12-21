import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from youtube_super_mcp.core import formats
from youtube_super_mcp.models import Segment


def seg(i: int, start: float, end: float, text: str) -> Segment:
    return Segment(id=i, start=start, end=end, text=text)


SEGS = [
    seg(0, 0.0, 2.5, "Merhaba dünya."),
    seg(1, 2.5, 5.0, "Çok güzel bir gün, öyle değil mi?"),
    seg(2, 65.25, 67.0, "İkinci dakika."),
    seg(3, 3723.456, 3725.0, "Bir saat sonra, şğüöçı."),
]


def test_clock_formats():
    assert formats.clock(0) == "00:00"
    assert formats.clock(65.9) == "01:05"
    assert formats.clock(3599) == "59:59"
    assert formats.clock(3723.4) == "1:02:03"
    assert formats.clock(36000) == "10:00:00"


def test_to_text_with_timestamps():
    out = formats.to_text(SEGS, timestamps=True)
    assert out.splitlines() == [
        "[00:00] Merhaba dünya.",
        "[00:02] Çok güzel bir gün, öyle değil mi?",
        "[01:05] İkinci dakika.",
        "[1:02:03] Bir saat sonra, şğüöçı.",
    ]


def test_to_text_without_timestamps_makes_paragraphs():
    out = formats.to_text(SEGS, timestamps=False)
    # Close segments share a paragraph; a long silence starts a new one.
    assert out.split("\n\n")[0] == "Merhaba dünya. Çok güzel bir gün, öyle değil mi?"
    assert "[" not in out
    assert out.split("\n\n")[-1] == "Bir saat sonra, şğüöçı."


def test_text_collapses_inner_newlines():
    out = formats.to_text([seg(0, 0, 1, "a\nb  c")], timestamps=False)
    assert out == "a b c"


def test_to_srt():
    out = formats.to_srt(SEGS)
    blocks = out.strip().split("\n\n")
    assert blocks[0] == "1\n00:00:00,000 --> 00:00:02,500\nMerhaba dünya."
    assert blocks[3] == "4\n01:02:03,456 --> 01:02:05,000\nBir saat sonra, şğüöçı."
    assert out.endswith("\n\n")


def test_to_vtt():
    out = formats.to_vtt(SEGS)
    assert out.startswith("WEBVTT\n\n")
    assert "1\n00:00:00.000 --> 00:00:02.500\nMerhaba dünya." in out
    assert "4\n01:02:03.456 --> 01:02:05.000" in out
    assert "," not in out.split("-->")[1].split("\n")[0]


def test_ms_rounding_carries():
    out = formats.to_srt([seg(0, 59.9996, 60.0, "x")])
    assert "00:01:00,000 --> 00:01:00,000" in out


def test_paginate_helper_splits_at_piece_boundaries():
    pieces = ["aaaa", "bbbb", "cc", "dddddd"]
    assert formats.paginate(pieces, 0, cap=10) == 3
    assert formats.paginate(pieces, 3, cap=10) == 4
    assert formats.paginate(pieces, 0, cap=10, overhead=2) == 2
    # An oversized piece still goes out alone so paging always progresses.
    assert formats.paginate(["x" * 50, "y"], 0, cap=10) == 1


def test_cursor_roundtrip_and_invalid():
    cur = formats.encode_cursor(42)
    assert isinstance(cur, str)
    assert formats.decode_cursor(cur) == 42
    for bad in ["", "!!!", formats.encode_cursor(-1), "eyJ4IjoxfQ"]:
        with pytest.raises(ToolError):
            formats.decode_cursor(bad)


def big_segments(n: int = 400) -> list[Segment]:
    return [
        seg(
            i,
            i * 3.0 + (3600 if i > 300 else 0),
            i * 3.0 + 2.5 + (3600 if i > 300 else 0),
            f"Cümle numarası {i} ğüşiöç " + "x" * (i % 17),
        )
        for i in range(n)
    ]


def collect(fmt, segments, *, timestamps=True, cap=1500, **window):
    pages = []
    cursor = None
    while True:
        page = formats.render_page(
            segments, fmt, timestamps=timestamps, cursor=cursor, cap=cap, **window
        )
        pages.append(page)
        cursor = page.next_cursor
        if cursor is None:
            return pages


@pytest.mark.parametrize("timestamps", [True, False])
def test_text_pages_concatenate_to_full_output(timestamps):
    segs = big_segments()
    pages = collect("text", segs, timestamps=timestamps)
    assert len(pages) > 3
    assert "".join(p.content for p in pages) == formats.to_text(segs, timestamps=timestamps)
    assert all(len(p.content) <= 1500 for p in pages)
    assert pages[-1].next_cursor is None


def test_srt_pages_are_valid_and_concatenate():
    segs = big_segments()
    pages = collect("srt", segs)
    assert len(pages) > 3
    assert "".join(p.content for p in pages) == formats.to_srt(segs)
    # Every page starts with the sequence number of its first segment.
    assert pages[1].content.split("\n", 1)[0].isdigit()
    assert all(len(p.content) <= 1500 for p in pages)


def test_vtt_pages_repeat_header_and_concatenate():
    segs = big_segments()
    pages = collect("vtt", segs)
    assert len(pages) > 3
    assert all(p.content.startswith("WEBVTT\n\n") for p in pages)
    header = "WEBVTT\n\n"
    rebuilt = pages[0].content + "".join(p.content[len(header) :] for p in pages[1:])
    assert rebuilt == formats.to_vtt(segs)
    assert all(len(p.content) <= 1500 for p in pages)


def test_segments_pages_cap_by_json_length():
    segs = big_segments()
    pages = collect("segments", segs, cap=2000)
    got = [s for p in pages for s in p.segments]
    assert got == segs
    for p in pages:
        assert p.content is None
        assert len(json.dumps([s.model_dump() for s in p.segments], ensure_ascii=False)) <= 2000


def test_default_cap_is_output_char_cap():
    segs = big_segments(2000)
    page = formats.render_page(segs, "text", timestamps=True, cursor=None)
    assert len(page.content) <= 20_000
    assert page.next_cursor is not None


def test_window_filters_overlapping_segments_before_paging():
    segs = big_segments(50)  # seg i spans [3i, 3i+2.5]
    pages = collect("segments", segs, start_s=10.0, end_s=20.0, cap=400)
    ids = [s.id for p in pages for s in p.segments]
    # [9,11.5] overlaps; [21,23.5] does not; [18,20.5] overlaps; [20,...] starts at 20 -> excluded
    assert ids == [3, 4, 5, 6]
    assert pages[0].total_segments == 4


def test_window_open_ended():
    segs = big_segments(10)
    page = formats.render_page(segs, "segments", timestamps=True, cursor=None, start_s=25.0)
    assert [s.id for s in page.segments] == [8, 9]
    page = formats.render_page(segs, "segments", timestamps=True, cursor=None, end_s=3.1)
    assert [s.id for s in page.segments] == [0, 1]


def test_cursor_is_stable_with_window():
    segs = big_segments(60)
    first = formats.render_page(
        segs, "segments", timestamps=True, cursor=None, start_s=30.0, cap=300
    )
    assert first.next_cursor is not None
    nxt = formats.render_page(
        segs, "segments", timestamps=True, cursor=first.next_cursor, start_s=30.0, cap=300
    )
    assert nxt.segments[0].id == first.segments[-1].id + 1


def test_empty_window_returns_empty_page():
    page = formats.render_page(big_segments(5), "text", timestamps=True, cursor=None, start_s=900)
    assert page.content == ""
    assert page.next_cursor is None
    assert page.total_segments == 0


def test_bad_window_rejected():
    with pytest.raises(ToolError):
        formats.render_page(
            big_segments(5), "text", timestamps=True, cursor=None, start_s=10, end_s=5
        )
