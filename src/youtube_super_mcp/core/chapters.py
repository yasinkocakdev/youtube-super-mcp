"""Chapter parsing from video descriptions, following YouTube's own rules.

A description defines chapters when its timestamp lines start at 0:00, there are at least three
of them, they are strictly ascending and every chapter lasts at least 10 seconds.
"""

from __future__ import annotations

import re
from typing import Any

from youtube_super_mcp.models import Chapter

MIN_CHAPTERS = 3
MIN_CHAPTER_S = 10

_LINE = re.compile(
    r"""^\s*
    [-*•·▪▶►→>]*\s*           # optional bullet
    [\[(]?\s*                 # optional opening bracket
    (?:(?P<h>\d{1,2}):)?(?P<m>\d{1,2}):(?P<s>\d{2})
    \s*[\])]?                 # optional closing bracket
    (?P<rest>.*)$""",
    re.VERBOSE,
)
_SEPARATORS = " \t-–—|:·•.)]"

_ISO = re.compile(
    r"^P(?:(?P<w>\d+)W)?(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?)?$"
)


def parse_iso8601_duration(text: str) -> int:
    """Seconds in an ISO 8601 duration such as `PT1H2M3S` (YouTube's contentDetails.duration)."""
    match = _ISO.match(text.strip())
    if match is None or text.strip() == "P":
        raise ValueError(f"Not an ISO 8601 duration: {text!r}")
    w, d, h, m, s = (int(match.group(k) or 0) for k in ("w", "d", "h", "m", "s"))
    return (w * 7 + d) * 86400 + h * 3600 + m * 60 + s


def duration_or_none(raw: Any) -> int | None:
    """`parse_iso8601_duration` for API values: missing or unreadable is None."""
    try:
        return parse_iso8601_duration(raw) if raw else None
    except (ValueError, AttributeError):
        return None


def int_or_none(raw: Any) -> int | None:
    """An API number (usually a string); missing or unreadable is None."""
    try:
        return int(raw) if raw is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def parse_chapters(description: str, duration_s: float | None) -> list[Chapter]:
    """Chapters in `description`, or [] when it does not follow YouTube's chapter rules."""
    found: list[tuple[int, str]] = []
    for line in description.splitlines():
        match = _LINE.match(line)
        if match is None:
            continue
        title = match.group("rest").strip().lstrip(_SEPARATORS).strip()
        if not title:
            continue
        seconds = int(match.group("h") or 0) * 3600 + int(match.group("m")) * 60
        found.append((seconds + int(match.group("s")), title))

    if len(found) < MIN_CHAPTERS or found[0][0] != 0:
        return []
    starts = [s for s, _ in found]
    if any(b <= a for a, b in zip(starts, starts[1:], strict=False)):
        return []
    ends: list[float] = [float(s) for s in starts[1:]]
    ends.append(float(duration_s) if duration_s is not None else float(starts[-1]))
    if duration_s is not None and starts[-1] >= duration_s:
        return []
    # The last chapter's length is only known when the duration is.
    checked = len(starts) if duration_s is not None else len(starts) - 1
    if any(ends[i] - starts[i] < MIN_CHAPTER_S for i in range(checked)):
        return []
    return [Chapter(start=float(s), end=e, title=t) for (s, t), e in zip(found, ends, strict=True)]
