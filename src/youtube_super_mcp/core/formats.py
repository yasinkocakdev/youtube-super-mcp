"""Pure transcript formatting and pagination: text, SRT, VTT, segments and opaque cursors.

Every output is built from per-segment "pieces" so a page is just a slice of pieces. Pages split
only at segment boundaries; concatenating the pieces of all pages gives the unpaginated output
(VTT pages additionally repeat the `WEBVTT` header).
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import OUTPUT_CHAR_CAP, Segment

Format = Literal["text", "segments", "srt", "vtt"]

VTT_HEADER = "WEBVTT\n\n"

# Paragraph heuristics for text without timestamps.
_PARAGRAPH_GAP_S = 2.0
_PARAGRAPH_SOFT_CHARS = 500  # break here when the sentence just ended
_PARAGRAPH_HARD_CHARS = 900  # break here regardless (auto captions have no punctuation)


@dataclass(frozen=True)
class Page:
    """One page of output. `content` is set for text/srt/vtt, `segments` for format=segments."""

    content: str | None
    segments: list[Segment] | None
    next_cursor: str | None
    total_segments: int


def _clean(text: str) -> str:
    return " ".join(text.split())


def clock(seconds: float) -> str:
    """`mm:ss`, or `h:mm:ss` from one hour on (fractions are floored)."""
    total = int(max(0.0, seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _stamp(seconds: float, sep: str) -> str:
    total_ms = round(max(0.0, seconds) * 1000)
    hours, rest = divmod(total_ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, ms = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{ms:03d}"


def _text_pieces(segments: Sequence[Segment], timestamps: bool) -> list[str]:
    if timestamps:
        return [f"[{clock(s.start)}] {_clean(s.text)}\n" for s in segments]
    texts = [_clean(s.text) for s in segments]
    pieces: list[str] = []
    para_len = 0
    for i, text in enumerate(texts):
        para_len += len(text) + 1
        sep = ""
        if i + 1 < len(segments):
            gap = segments[i + 1].start - segments[i].end
            sentence_end = text.endswith((".", "?", "!", "…"))
            new_para = (
                gap >= _PARAGRAPH_GAP_S
                or para_len >= _PARAGRAPH_HARD_CHARS
                or (para_len >= _PARAGRAPH_SOFT_CHARS and sentence_end)
            )
            sep = "\n\n" if new_para else " "
            if new_para:
                para_len = 0
        pieces.append(text + sep)
    return pieces


def _cue_pieces(segments: Sequence[Segment], sep: str) -> list[str]:
    return [
        f"{s.id + 1}\n{_stamp(s.start, sep)} --> {_stamp(s.end, sep)}\n{_clean(s.text)}\n\n"
        for s in segments
    ]


def _segment_pieces(segments: Sequence[Segment]) -> list[str]:
    return [json.dumps(s.model_dump(), ensure_ascii=False) + ", " for s in segments]


def to_text(segments: Sequence[Segment], timestamps: bool) -> str:
    return "".join(_text_pieces(segments, timestamps))


def to_srt(segments: Sequence[Segment]) -> str:
    return "".join(_cue_pieces(segments, ","))


def to_vtt(segments: Sequence[Segment]) -> str:
    return VTT_HEADER + "".join(_cue_pieces(segments, "."))


def paginate(pieces: Sequence[str], start: int, cap: int, overhead: int = 0) -> int:
    """Exclusive end index of the page starting at `start`.

    Takes as many whole pieces as fit in `cap - overhead` characters, but always at least one so
    paging makes progress even when a single piece exceeds the cap.
    """
    used = overhead
    end = start
    while end < len(pieces):
        size = len(pieces[end])
        if end > start and used + size > cap:
            break
        used += size
        end += 1
    return end


def encode_cursor(next_segment_id: int) -> str:
    raw = json.dumps({"i": next_segment_id}).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _bad_cursor() -> YTSMError:
    return YTSMError(
        ErrorCode.INVALID_ARGUMENT,
        "The cursor is not valid.",
        "Pass the `next_cursor` value from a previous response unchanged, with the same video, "
        "languages, format, start_s and end_s.",
    )


def decode_cursor(cursor: str) -> int:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded))
        value = data["i"]
    except (ValueError, KeyError, TypeError, RecursionError, binascii.Error):
        raise _bad_cursor() from None
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise _bad_cursor()
    return value


def _in_window(s: Segment, start_s: float | None, end_s: float | None) -> bool:
    if end_s is not None and s.start >= end_s:
        return False
    if start_s is None:
        return True
    return s.end > start_s or s.start >= start_s


def render_page(
    segments: Sequence[Segment],
    fmt: Format,
    *,
    timestamps: bool = True,
    cursor: str | None = None,
    start_s: float | None = None,
    end_s: float | None = None,
    cap: int = OUTPUT_CHAR_CAP,
) -> Page:
    """Filter by time window, then return the page that starts at `cursor` (or the beginning)."""
    if start_s is not None and end_s is not None and start_s >= end_s:
        raise ToolError(f"start_s ({start_s}) must be smaller than end_s ({end_s}).")
    window = [s for s in segments if _in_window(s, start_s, end_s)]
    first_id = decode_cursor(cursor) if cursor else 0
    start = next((i for i, s in enumerate(window) if s.id >= first_id), len(window))
    if cursor and start == len(window):
        raise _bad_cursor()  # past the end

    if fmt == "text":
        pieces, overhead = _text_pieces(window, timestamps), 0
    elif fmt == "srt":
        pieces, overhead = _cue_pieces(window, ","), 0
    elif fmt == "vtt":
        pieces, overhead = _cue_pieces(window, "."), len(VTT_HEADER)
    else:
        pieces, overhead = _segment_pieces(window), 0

    end = paginate(pieces, start, cap, overhead)
    next_cursor = encode_cursor(window[end].id) if end < len(window) else None
    if fmt == "segments":
        return Page(None, window[start:end], next_cursor, len(window))
    body = "".join(pieces[start:end])
    content = VTT_HEADER + body if fmt == "vtt" else body
    return Page(content, None, next_cursor, len(window))
