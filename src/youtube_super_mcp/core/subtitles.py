"""Pure logic for `export_subtitles`: validate translated segments and render SRT/VTT cues.

Cue numbers are `segment id + 1` and times are always the original segment times, so batches
written separately concatenate into exactly the file a one-shot export would produce.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from youtube_super_mcp.core.formats import VTT_HEADER, _stamp
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import Segment

SubtitleFormat = Literal["srt", "vtt"]

_MAX_LISTED = 10
_CUE_RE = re.compile(r"^(\d+)\n\d{2}:\d{2}:\d{2}[,.]\d{3} --> ", re.MULTILINE)


class Translation(BaseModel):
    id: int
    text: str


@dataclass(frozen=True)
class Cue:
    id: int
    start: float
    end: float
    text: str


def _lines(text: str) -> str:
    """Trim each line and drop blank ones (a blank line would end an SRT/VTT cue)."""
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _invalid(message: str, hint: str) -> YTSMError:
    return YTSMError(ErrorCode.INVALID_ARGUMENT, message, hint)


def _ids(ids: Sequence[int]) -> str:
    shown = ", ".join(str(i) for i in ids[:_MAX_LISTED])
    return shown + (f" (and {len(ids) - _MAX_LISTED} more)" if len(ids) > _MAX_LISTED else "")


def select_cues(
    segments: Sequence[Segment], translations: Sequence[Translation] | None
) -> list[Cue]:
    """Cues to export: every original segment, or the contiguous run Claude translated."""
    if translations is None:
        return [Cue(s.id, s.start, s.end, " ".join(s.text.split())) for s in segments]
    if not translations:
        raise _invalid(
            "`translations` is an empty list.",
            "Pass at least one {id, text} item, or omit `translations` to export the original.",
        )
    by_id = {s.id: s for s in segments}
    seen: set[int] = set()
    duplicates: list[int] = []
    for t in translations:
        if t.id in seen:
            duplicates.append(t.id)
        seen.add(t.id)
    unknown = sorted(i for i in seen if i not in by_id)
    empty = sorted({t.id for t in translations if not t.text.strip()})
    problems: list[str] = []
    if duplicates:
        problems.append(f"duplicate ids: {_ids(sorted(set(duplicates)))}")
    if unknown:
        problems.append(f"ids not in the transcript: {_ids(unknown)}")
    if empty:
        problems.append(f"empty text for ids: {_ids(empty)}")
    if not problems:
        low, high = min(seen), max(seen)
        gaps = [i for i in range(low, high + 1) if i not in seen]
        if gaps:
            problems.append(f"missing ids inside the run {low}..{high}: {_ids(gaps)}")
    if problems:
        raise _invalid(
            "Invalid `translations`: " + "; ".join(problems) + ".",
            "Send unique ids that exist in the transcript, as one run without gaps "
            "(for example 100..199), each with non-empty text.",
        )
    text_of = {t.id: _lines(t.text) for t in translations}
    return [Cue(i, by_id[i].start, by_id[i].end, text_of[i]) for i in sorted(text_of)]


def render(cues: Sequence[Cue], fmt: SubtitleFormat, *, header: bool = True) -> str:
    """SRT or VTT text; `header=False` omits the `WEBVTT` header (appending to a file)."""
    sep = "," if fmt == "srt" else "."
    body = "".join(
        f"{c.id + 1}\n{_stamp(c.start, sep)} --> {_stamp(c.end, sep)}\n{c.text}\n\n" for c in cues
    )
    return VTT_HEADER + body if fmt == "vtt" and header else body


def last_cue_number(content: str) -> int | None:
    """Number of the last numbered cue in an SRT/VTT text, or None when there is none."""
    found = _CUE_RE.findall(content)
    return int(found[-1]) if found else None
