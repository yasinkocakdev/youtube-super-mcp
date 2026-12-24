import pytest

from youtube_super_mcp.core.chunking import (
    build_chunks,
    chunk_by_chapters,
    chunk_by_tokens,
    estimate_tokens,
)
from youtube_super_mcp.models import Chapter, Segment

VID = "dQw4w9WgXcQ"


def make_segments(n: int, step: float = 5.0, words: int = 10, offset: float = 0.0) -> list[Segment]:
    return [
        Segment(
            id=i,
            start=offset + i * step,
            end=offset + i * step + step,
            text=" ".join(f"w{i}x{j}" for j in range(words)),
        )
        for i in range(n)
    ]


def test_estimate_tokens():
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2


def test_tokens_every_segment_once_ordered_and_capped():
    segs = make_segments(200)
    chunks = chunk_by_tokens(segs, 100, 0, video_id=VID)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert all(estimate_tokens(c.text) <= 100 for c in chunks)
    assert " ".join(c.text for c in chunks) == " ".join(s.text for s in segs)
    starts = [c.start for c in chunks]
    assert starts == sorted(starts)
    assert chunks[0].start == 0 and chunks[-1].end == segs[-1].end
    assert chunks[1].link == f"https://www.youtube.com/watch?v={VID}&t={int(chunks[1].start)}s"
    assert all(c.title is None for c in chunks)


def test_tokens_oversize_single_segment_allowed():
    segs = [Segment(id=0, start=0, end=1, text="x" * 400), *make_segments(2, offset=1)]
    chunks = chunk_by_tokens(segs, 50, 0, video_id=VID)
    assert chunks[0].text == "x" * 400
    assert len(chunks) >= 2


def test_tokens_empty():
    assert chunk_by_tokens([], 100, 0, video_id=VID) == []


def test_tokens_overlap_repeats_tail_and_progresses():
    segs = make_segments(60)
    chunks = chunk_by_tokens(segs, 100, 20, video_id=VID)
    plain = chunk_by_tokens(segs, 100, 0, video_id=VID)
    assert len(chunks) > len(plain)
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        assert nxt.start >= prev.end - 20
        assert nxt.start < prev.end
        assert nxt.start > prev.start
    assert all(estimate_tokens(c.text) <= 100 for c in chunks)
    assert chunks[-1].end == segs[-1].end


def test_tokens_overlap_larger_than_chunk_still_terminates():
    segs = make_segments(30)
    chunks = chunk_by_tokens(segs, 60, 120, video_id=VID)
    assert chunks[-1].end == segs[-1].end
    assert all(estimate_tokens(c.text) <= 60 for c in chunks)


def test_chapters_skip_empty_chapters():
    segs = make_segments(12, step=10)  # starts 0..110
    chapters = [
        Chapter(start=0, end=50, title="Intro"),
        Chapter(start=55, end=58, title="Gap"),  # no segment starts inside
        Chapter(start=60, end=200, title="Rest"),
    ]
    chunks = chunk_by_chapters(segs, chapters, 10_000, video_id=VID)
    assert [c.title for c in chunks] == ["Intro", "Rest"]
    assert [c.index for c in chunks] == [0, 1]
    assert " ".join(c.text for c in chunks) == " ".join(s.text for s in segs)


def test_chapters_every_segment_once_with_clean_boundaries():
    segs = make_segments(12, step=10)
    chapters = [
        Chapter(start=0, end=40, title="A"),
        Chapter(start=40, end=80, title="B"),
        Chapter(start=80, end=120, title="C"),
    ]
    chunks = chunk_by_chapters(segs, chapters, 10_000, video_id=VID)
    assert [c.title for c in chunks] == ["A", "B", "C"]
    assert [c.start for c in chunks] == [0, 40, 80]
    assert " ".join(c.text for c in chunks) == " ".join(s.text for s in segs)


def test_chapters_over_budget_split_into_parts():
    segs = make_segments(40, step=5)
    chapters = [Chapter(start=0, end=200, title="Long")]
    chunks = chunk_by_chapters(segs, chapters, 100, video_id=VID)
    n = len(chunks)
    assert n > 2
    assert [c.title for c in chunks] == [f"Long (part {i + 1}/{n})" for i in range(n)]
    assert [c.index for c in chunks] == list(range(n))
    assert all(estimate_tokens(c.text) <= 100 for c in chunks)


def test_build_auto_uses_chapters_else_tokens():
    segs = make_segments(20, step=10)
    chapters = [Chapter(start=0, end=100, title="A"), Chapter(start=100, end=200, title="B")]
    chunks, used, warnings = build_chunks(segs, chapters, "auto", 5000, 0, video_id=VID)
    assert used == "chapters" and warnings == []
    assert [c.title for c in chunks] == ["A", "B"]
    chunks, used, warnings = build_chunks(segs, [], "auto", 5000, 0, video_id=VID)
    assert used == "tokens" and warnings == []


def test_build_chapters_without_chapters_falls_back_with_warning():
    segs = make_segments(5)
    chunks, used, warnings = build_chunks(segs, [], "chapters", 5000, 0, video_id=VID)
    assert used == "tokens"
    assert len(warnings) == 1 and "chapter" in warnings[0].lower()
    assert chunks


def test_build_tokens_ignores_chapters():
    segs = make_segments(5)
    chapters = [Chapter(start=0, end=100, title="A")]
    chunks, used, _ = build_chunks(segs, chapters, "tokens", 5000, 0, video_id=VID)
    assert used == "tokens" and chunks[0].title is None


def test_build_unknown_strategy():
    with pytest.raises(ValueError):
        build_chunks([], [], "nope", 100, 0, video_id=VID)


def test_over_one_hour_links():
    segs = make_segments(3, step=1800, offset=3600)
    chunks = chunk_by_tokens(segs, 8000, 0, video_id=VID)
    assert chunks[0].link.endswith("&t=3600s")


@pytest.mark.parametrize("max_tokens", [200, 500])
def test_overlap_at_most_doubles_the_chunk_count(max_tokens):
    segments = [Segment(id=i, start=i * 3.0, end=i * 3.0 + 3, text="w" * 36) for i in range(2000)]
    plain = chunk_by_tokens(segments, max_tokens, 0, video_id="abcdefghijk")
    overlapped = chunk_by_tokens(segments, max_tokens, 120, video_id="abcdefghijk")
    assert len(overlapped) <= 2 * len(plain) + 1
    assert overlapped[-1].end == segments[-1].end
