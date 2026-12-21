"""Comment text heuristics (pure functions, no I/O)."""

from __future__ import annotations

import re
import unicodedata

_QUESTION_MARKS = ("?", "؟")

# English and Turkish question words, in normalized form (see `_normalize`).
_STARTERS = frozenset(
    {
        "what", "how", "why", "when", "where", "who", "which", "can", "could", "does", "do",
        "is", "are", "should", "will",
        "ne", "nasil", "neden", "niye", "nicin", "kim", "nerede", "hangi", "kac",
    }
)  # fmt: skip

# Turkish question particle as its own word: mi/mu (after normalization mı, mü collapse to
# these) with optional person/tense endings (misin, miyim, musun, muyuz, miydi, ...).
_PARTICLE = re.compile(
    r"(?<![^\W\d_])m[iu](?:y?(?:im|iz|sin|siniz|dir|di|ler|lar|um|uz|sun|sunuz|dur|du))?(?![^\W\d_])"
)
_FIRST_WORD = re.compile(r"[^\W\d_]+")


def _normalize(text: str) -> str:
    """Lower-case and strip diacritics; Turkish dotless i becomes i (mı -> mi, kaç -> kac)."""
    text = text.replace("İ", "i").replace("I", "ı")  # Turkish-aware case folding for I
    text = text.casefold().replace("ı", "i")
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def looks_like_question(text: str) -> bool:
    """Heuristic: does this comment look like a question?

    True when it contains a question mark (`?` or Arabic `؟`), starts with an English or
    Turkish question word, or contains the Turkish question particle as a separate word.
    Whole-word matching only, so "kimse" is not "kim" and "mısır" is not "mı".
    """
    if any(mark in text for mark in _QUESTION_MARKS):
        return True
    normalized = _normalize(text)
    first = _FIRST_WORD.search(normalized)
    if first is not None and first.group(0) in _STARTERS:
        return True
    return _PARTICLE.search(normalized) is not None
