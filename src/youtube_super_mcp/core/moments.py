"""Moment signals: measurable per-window features of a transcript. Pure, no LLM.

The server only measures; the caller (Claude) decides which moments are good. The `score` is a
heuristic that orders windows, not a judgement of quality.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from youtube_super_mcp.core.search import normalize
from youtube_super_mcp.models import Chapter, Segment

TEXT_CAP = 600

# Heuristic score = sum of weight * signal. Tweak here only; tests read this table.
#   hooks / questions / numbers: weight per occurrence in the window
#   applause_laughter: weight per [Applause]/[Laughter]-style marker
#   pause_before: flat bonus when the silence before the window is >= pause_threshold_s
#   chapter_start: flat bonus when a chapter starts inside the window
#   z_density: weight on the speech-density z-score, clipped to [-z_clip, z_clip]
WEIGHTS: dict[str, float] = {
    "hooks": 3.0,
    "questions": 1.5,
    "numbers": 1.0,
    "applause_laughter": 2.0,
    "pause_before": 1.0,
    "chapter_start": 1.0,
    "z_density": 1.0,
    "pause_threshold_s": 1.5,
    "z_clip": 2.0,
}

HOOK_PHRASES_EN = (
    "the secret",
    "here's why",
    "here is why",
    "most people",
    "nobody tells you",
    "the truth is",
    "the biggest mistake",
    "you need to",
    "let me show you",
    "number one",
    "the key is",
    "what if",
    "imagine",
)
HOOK_PHRASES_TR = (
    "en önemli",
    "sır",
    "kimse söylemiyor",
    "asıl mesele",
    "dikkat",
    "şunu söyleyeyim",
    "bir düşünün",
    "işin sırrı",
    "en büyük hata",
)
HOOK_PHRASES = HOOK_PHRASES_EN + HOOK_PHRASES_TR

# Compared against normalized (casefolded, diacritic-free) tokens.
_QUESTION_OPENERS = frozenset(
    {"what", "how", "why", "when", "who", "which", "can", "do", "does", "is", "are"}
    | {"ne", "nasil", "neden", "niye", "kim", "hangi", "kac"}
)
_QUESTION_PARTICLES = frozenset({"mi", "mu"})  # mı/mi/mu/mü after normalization

_ORDINALS = frozenset(
    {"first", "second", "third", "fourth", "fifth"}
    | {"birinci", "ikinci", "ucuncu", "dorduncu", "besinci"}
)

_MARKER_RE = re.compile(r"\[([^\]\[]+)\]")
_MARKER_KINDS = {
    "music": "music",
    "muzik": "music",
    "applause": "applause",
    "alkis": "applause",
    "laughter": "laughter",
    "gulusmeler": "laughter",
    "gulus": "laughter",
}


@dataclass(frozen=True)
class WindowSignals:
    start: float
    end: float
    words_per_min: float
    z_density: float
    pause_before_s: float
    questions: int
    hooks: int
    hook_phrases: list[str]
    numbers: int
    markers: dict[str, int]
    chapter_start: bool
    chapter_title: str | None
    score: float
    text: str


def _strip_markers(text: str) -> str:
    return " ".join(_MARKER_RE.sub(" ", text).split())


def count_markers(text: str) -> dict[str, int]:
    """Count bracketed caption markers per kind ([Music], [Alkış], ...)."""
    counts: dict[str, int] = {}
    for m in _MARKER_RE.finditer(text):
        norm = normalize(m.group(1))
        if not norm:
            continue
        kind = _MARKER_KINDS.get(norm, norm)
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def count_questions(texts: list[str]) -> int:
    """Number of question-like segments: a `?`, an opener word first, or a mi/mu particle."""
    n = 0
    for text in texts:
        tokens = normalize(text).split()
        opener = bool(tokens) and tokens[0] in _QUESTION_OPENERS
        particle = any(t in _QUESTION_PARTICLES for t in tokens)
        if "?" in text or opener or particle:
            n += 1
    return n


def count_hooks(text: str) -> tuple[int, list[str]]:
    """(total whole-phrase occurrences, distinct phrases in order of first appearance)."""
    padded = f" {normalize(text)} "
    total = 0
    found: list[tuple[int, str]] = []
    for phrase in HOOK_PHRASES:
        needle = f" {normalize(phrase)} "
        pos = padded.find(needle)
        if pos < 0:
            continue
        found.append((pos, phrase))
        while pos >= 0:
            total += 1
            pos = padded.find(needle, pos + len(needle) - 1)
    found.sort()
    return total, [p for _, p in found]


def count_numbers(text: str) -> int:
    """Count number/list cues: digit tokens and ordinals (first, second, birinci, ikinci...)."""
    return sum(1 for t in normalize(text).split() if t.isdigit() or t in _ORDINALS)


def _score(
    hooks: int,
    questions: int,
    numbers: int,
    markers: dict[str, int],
    pause: float,
    chapter_start: bool,
    z: float,
) -> float:
    clip = WEIGHTS["z_clip"]
    laugh = markers.get("applause", 0) + markers.get("laughter", 0)
    return (
        hooks * WEIGHTS["hooks"]
        + questions * WEIGHTS["questions"]
        + numbers * WEIGHTS["numbers"]
        + laugh * WEIGHTS["applause_laughter"]
        + (WEIGHTS["pause_before"] if pause >= WEIGHTS["pause_threshold_s"] else 0.0)
        + (WEIGHTS["chapter_start"] if chapter_start else 0.0)
        + max(-clip, min(clip, z)) * WEIGHTS["z_density"]
    )


def compute_windows(
    segments: list[Segment], chapters: list[Chapter], window_s: float
) -> list[WindowSignals]:
    """Signals for every non-empty window of `window_s` seconds, in time order.

    A window holds the segments whose start falls inside it. Windows without segments are
    skipped (and left out of the density statistics). The last window ends at the transcript's
    last segment end. words_per_min uses the nominal window length; z_density is the
    population z-score of words_per_min over the non-empty windows (0 when all are equal).
    pause_before_s is the gap from the previous segment's end (any window) to the window's first
    segment start; 0 for the first segment of the video.
    """
    ordered = sorted(segments, key=lambda s: (s.start, s.id))
    if not ordered:
        return []
    duration = max(s.end for s in ordered)
    groups: dict[int, list[int]] = {}
    for i, s in enumerate(ordered):
        groups.setdefault(int(s.start // window_s), []).append(i)

    raw: list[tuple[int, list[Segment], float, float]] = []  # idx, segs, wpm, pause
    for idx in sorted(groups):
        members = groups[idx]
        segs = [ordered[i] for i in members]
        first = members[0]
        pause = max(0.0, segs[0].start - ordered[first - 1].end) if first > 0 else 0.0
        words = sum(len(_strip_markers(s.text).split()) for s in segs)
        raw.append((idx, segs, words / (window_s / 60.0), pause))

    densities = [r[2] for r in raw]
    mean = sum(densities) / len(densities)
    std = math.sqrt(sum((d - mean) ** 2 for d in densities) / len(densities))

    out: list[WindowSignals] = []
    for idx, segs, wpm, pause in raw:
        w_start = idx * window_s
        w_end = min(w_start + window_s, duration)
        z = (wpm - mean) / std if std > 1e-9 else 0.0
        joined = " ".join(s.text for s in segs)
        clean = _strip_markers(joined)
        hooks, phrases = count_hooks(clean)
        questions = count_questions([_strip_markers(s.text) for s in segs])
        numbers = count_numbers(clean)
        markers = count_markers(joined)
        inside = [c for c in chapters if w_start <= c.start < w_start + window_s]
        title = inside[0].title if inside else None
        out.append(
            WindowSignals(
                start=w_start,
                end=w_end,
                words_per_min=round(wpm, 2),
                z_density=z,
                pause_before_s=pause,
                questions=questions,
                hooks=hooks,
                hook_phrases=phrases,
                numbers=numbers,
                markers=markers,
                chapter_start=bool(inside),
                chapter_title=title,
                score=_score(hooks, questions, numbers, markers, pause, bool(inside), z),
                text=clean,
            )
        )
    return out


def pick_top(windows: list[WindowSignals], top: int, min_gap_s: float) -> list[WindowSignals]:
    """Greedy: best score first (earlier start on ties), skip windows closer than min_gap_s
    (start to start) to one already picked. Result is in score order."""
    picked: list[WindowSignals] = []
    for w in sorted(windows, key=lambda x: (-x.score, x.start)):
        if len(picked) >= top:
            break
        if all(abs(w.start - p.start) >= min_gap_s for p in picked):
            picked.append(w)
    return picked


def cap_text(text: str, limit: int = TEXT_CAP) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"
