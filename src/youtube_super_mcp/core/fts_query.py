"""Safe FTS5 MATCH expressions from free user text. Pure."""

from __future__ import annotations

import re
import unicodedata

_CHUNK = re.compile(r'"([^"]*)"|(\S+)')


def _dotless(text: str) -> str:
    return text.replace("ı", "i")


def fold_for_index(text: str) -> str:
    """Fold what FTS5's `unicode61 remove_diacritics 2` leaves alone: composed and
    compatibility forms (NFKC: full-width letters, ligatures) and dotless i -> i."""
    return _dotless(unicodedata.normalize("NFKC", text))


def _words(text: str) -> list[str]:
    """Split the way the index sees text. No casefold or mark stripping: `unicode61` itself
    folds case and Latin diacritics on both sides."""
    folded = _dotless(text)
    spaced = "".join(
        " " if ch.isspace() or unicodedata.category(ch)[0] in "PSZC" else ch for ch in folded
    )
    # A word of combining marks alone holds nothing to search for.
    return [w for w in spaced.split() if any(unicodedata.category(c)[0] in "LN" for c in w)]


def _decomposes_beyond_latin(text: str) -> bool:
    """Whether NFD changes a letter `unicode61` cannot fold back (Hangul, kana, Cyrillic)."""
    for ch in text:
        parts = unicodedata.normalize("NFD", ch)
        if parts != ch and parts[0] > "\u024f":
            return True
    return False


def build_match(query: str) -> str | None:
    """Turn user text into an FTS5 MATCH string, or None when nothing searchable is left.

    Every word becomes a quoted FTS string (so operators like AND, NEAR, `-`, `:` are plain
    words), words are ANDed, `"a phrase"` stays a phrase and a trailing `*` makes the last
    word of a bare chunk a prefix. Other Unicode forms of the query are ORed in, for rows
    indexed by older versions (NFD text) and for full-width or ligature queries.
    """
    composed = unicodedata.normalize("NFC", query)
    forms = [composed, unicodedata.normalize("NFKC", query)]
    if _decomposes_beyond_latin(composed):
        forms.append(unicodedata.normalize("NFD", query))
    found = dict.fromkeys(e for e in map(_expression, forms) if e is not None)
    if len(found) > 1:
        return " OR ".join(f"({e})" for e in found)
    return next(iter(found), None)


def _expression(query: str) -> str | None:
    parts: list[str] = []
    for phrase, bare in _CHUNK.findall(query):
        if phrase:
            words = _words(phrase)
            if words:
                parts.append('"' + " ".join(words) + '"')
            continue
        prefix = bare.endswith("*")
        words = _words(bare)
        for i, word in enumerate(words):
            star = "*" if prefix and i == len(words) - 1 else ""
            parts.append(f'"{word}"{star}')
    return " ".join(parts) or None
