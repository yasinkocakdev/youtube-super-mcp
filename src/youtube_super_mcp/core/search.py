"""In-transcript search: text normalization plus keyword and fuzzy segment matching. Pure."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz

from youtube_super_mcp.models import Segment

SearchMode = Literal["keyword", "fuzzy"]

_PREFIX_MIN_LEN = 4  # shorter token of a prefix match must have at least this many chars
_TYPO_MIN_LEN = 5  # tokens at least this long may match through a typo
_TYPO_MIN_RATIO = 85.0
_PREFIX_SCORE = 0.9


@dataclass(frozen=True)
class SearchHit:
    start: float
    text: str
    context: str
    score: float


def normalize(text: str) -> str:
    """Casefold, strip diacritics (Turkish-safe), turn punctuation into spaces, collapse blanks.

    `İ`, `I`, `ı` and `i` all become `i`; `ö ü ş ç ğ` lose their marks.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    out: list[str] = []
    for ch in decomposed:
        cat = unicodedata.category(ch)
        if cat == "Mn":
            continue
        if cat[0] in "PSZC" or ch.isspace():
            out.append(" ")
        else:
            out.append(ch)
    folded = "".join(out).casefold().replace("ı", "i")
    return " ".join(folded.split())


def _token_score(query_token: str, token: str) -> float:
    if query_token == token:
        return 1.0
    shorter = min(len(query_token), len(token))
    if shorter >= _PREFIX_MIN_LEN and (
        token.startswith(query_token) or query_token.startswith(token)
    ):
        return _PREFIX_SCORE
    if len(query_token) >= _TYPO_MIN_LEN and len(token) >= _TYPO_MIN_LEN:
        ratio = fuzz.ratio(query_token, token)
        if ratio >= _TYPO_MIN_RATIO:
            return float(ratio) / 100.0
    return 0.0


def _best_score(query_token: str, tokens: list[str]) -> float:
    return max((_token_score(query_token, t) for t in tokens), default=0.0)


def _context(segments: list[Segment], index: int, context: int) -> str:
    lo = max(0, index - context)
    hi = min(len(segments), index + context + 1)
    return " ".join(s.text for s in (*segments[lo:index], *segments[index + 1 : hi]))


def search_segments(
    segments: list[Segment],
    query: str,
    *,
    mode: SearchMode,
    context: int,
    limit: int,
) -> list[SearchHit]:
    """Find `query` in `segments`; hits are ordered by start time and capped at `limit`.

    keyword: the normalized phrase must occur as a substring of a segment joined with its next
    one; the hit is reported at the segment where the match starts.
    fuzzy: every query token (1-char tokens dropped) must match a token of a segment or its next
    one (exact, prefix either way when the shorter is >= 4 chars, or rapidfuzz ratio >= 85 for
    tokens >= 5 chars), with at least one of them in the reported segment so each match is
    reported once. Score is the mean best token score.
    """
    if mode not in ("keyword", "fuzzy"):
        raise ValueError(f"unknown search mode {mode!r}")
    norm = [normalize(s.text) for s in segments]
    hits: list[SearchHit] = []

    if mode == "keyword":
        phrase = normalize(query)
        if not phrase:
            return []
        for i, seg in enumerate(segments):
            if not norm[i]:
                continue
            joined = norm[i] if i + 1 >= len(norm) else f"{norm[i]} {norm[i + 1]}"
            pos = joined.find(phrase)
            if 0 <= pos < len(norm[i]):
                hits.append(SearchHit(seg.start, seg.text, _context(segments, i, context), 1.0))
                if len(hits) >= limit:
                    break
        return hits

    q_tokens = [t for t in normalize(query).split() if len(t) > 1]
    if not q_tokens:
        return []
    tokens = [n.split() for n in norm]
    for i, seg in enumerate(segments):
        own = tokens[i]
        if not own:
            continue
        window = own + (tokens[i + 1] if i + 1 < len(tokens) else [])
        scores = [_best_score(q, window) for q in q_tokens]
        if min(scores) <= 0.0:
            continue
        if not any(_best_score(q, own) > 0.0 for q in q_tokens):
            continue
        score = sum(scores) / len(scores)
        hits.append(SearchHit(seg.start, seg.text, _context(segments, i, context), score))
    hits.sort(key=lambda h: h.start)
    return hits[:limit]
