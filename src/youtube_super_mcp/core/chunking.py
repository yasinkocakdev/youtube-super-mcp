"""Transcript chunking by token budget or by chapter. Pure."""

from __future__ import annotations

import bisect
import math

from youtube_super_mcp.core.formats import clock
from youtube_super_mcp.models import Chapter, Chunk, Segment
from youtube_super_mcp.refs import video_link


def estimate_tokens(text: str) -> int:
    """Rough token count: ceil(len / 4). An approximation; no tokenizer dependency."""
    return math.ceil(len(text) / 4)


def _tokens_for_chars(chars: int) -> int:
    return math.ceil(chars / 4)


def _spans(segments: list[Segment], max_tokens: int, overlap_s: float) -> list[tuple[int, int]]:
    """Greedy [lo, hi) index spans over `segments`, honouring the token cap and overlap."""
    n = len(segments)
    lengths = [len(s.text) for s in segments]
    spans: list[tuple[int, int]] = []
    lo = 0
    while lo < n:
        hi = lo + 1
        chars = lengths[lo]
        while hi < n and _tokens_for_chars(chars + 1 + lengths[hi]) <= max_tokens:
            chars += 1 + lengths[hi]
            hi += 1
        spans.append((lo, hi))
        if hi >= n:
            break
        nxt = hi
        if overlap_s > 0:
            threshold = segments[hi - 1].end - overlap_s
            # At most half a chunk is repeated, so chunks keep moving forward.
            first = max(lo + 1, lo + (hi - lo + 1) // 2)
            nxt = next((j for j in range(first, hi) if segments[j].start >= threshold), hi)
            # The overlap plus the first new segment must still fit the cap.
            while nxt < hi:
                size = sum(lengths[nxt : hi + 1]) + (hi - nxt)
                if _tokens_for_chars(size) <= max_tokens:
                    break
                nxt += 1
        lo = nxt
    return spans


def _make_chunks(
    segments: list[Segment],
    max_tokens: int,
    overlap_s: float,
    *,
    video_id: str,
    title: str | None,
    first_index: int,
) -> list[Chunk]:
    spans = _spans(segments, max_tokens, overlap_s)
    chunks: list[Chunk] = []
    for k, (lo, hi) in enumerate(spans):
        part = segments[lo:hi]
        chunk_title = title
        if title is not None and len(spans) > 1:
            chunk_title = f"{title} (part {k + 1}/{len(spans)})"
        chunks.append(
            Chunk(
                index=first_index + k,
                start=part[0].start,
                end=part[-1].end,
                title=chunk_title,
                text=" ".join(s.text for s in part),
                link=video_link(video_id, part[0].start),
                time=clock(part[0].start),
            )
        )
    return chunks


def chunk_by_tokens(
    segments: list[Segment], max_tokens: int, overlap_s: float, *, video_id: str
) -> list[Chunk]:
    """Greedy chunks on segment boundaries, each within `max_tokens` unless one segment exceeds it.

    With `overlap_s` > 0 each chunk starts with the segments that begin within `overlap_s`
    seconds of the previous chunk's end.
    """
    return _make_chunks(
        segments, max_tokens, overlap_s, video_id=video_id, title=None, first_index=0
    )


def chunk_by_chapters(
    segments: list[Segment], chapters: list[Chapter], max_tokens: int, *, video_id: str
) -> list[Chunk]:
    """One chunk per chapter (split with `chunk_by_tokens` when over `max_tokens`).

    A segment belongs to the last chapter starting at or before it; segments before the first
    chapter join the first one. Chapters without segments are skipped.
    """
    ordered = sorted(chapters, key=lambda c: c.start)
    if not ordered:
        return []
    starts = [c.start for c in ordered]
    groups: list[list[Segment]] = [[] for _ in ordered]
    for s in segments:
        groups[max(bisect.bisect_right(starts, s.start) - 1, 0)].append(s)
    chunks: list[Chunk] = []
    for chapter, group in zip(ordered, groups, strict=True):
        if not group:
            continue
        chunks.extend(
            _make_chunks(
                group,
                max_tokens,
                0,
                video_id=video_id,
                title=chapter.title,
                first_index=len(chunks),
            )
        )
    return chunks


def build_chunks(
    segments: list[Segment],
    chapters: list[Chapter],
    strategy: str,
    max_tokens: int,
    overlap_s: float,
    *,
    video_id: str,
) -> tuple[list[Chunk], str, list[str]]:
    """Apply `strategy` (auto, chapters or tokens); return (chunks, strategy_used, warnings)."""
    if strategy not in ("auto", "chapters", "tokens"):
        raise ValueError(f"unknown chunking strategy {strategy!r}")
    warnings: list[str] = []
    if strategy != "tokens" and chapters:
        return chunk_by_chapters(segments, chapters, max_tokens, video_id=video_id), "chapters", []
    if strategy == "chapters":
        warnings.append(
            "No chapters available for this video (none in the description, or no YouTube API "
            "key configured); used token-based chunks instead."
        )
    return chunk_by_tokens(segments, max_tokens, overlap_s, video_id=video_id), "tokens", warnings
