"""Safe FTS5 MATCH expressions from free user text. Pure."""

from __future__ import annotations

import re
import unicodedata

_CHUNK = re.compile(r'"([^"]*)"|(\S+)')


def fold_for_index(text: str) -> str:
    """Fold what FTS5's `unicode61 remove_diacritics 2` leaves alone: dotless i -> i."""
    return text.replace("ı", "i")


def _words(text: str) -> list[str]:
    """Split the way the index sees text. No NFKD or casefold: the index has neither, and
    `unicode61` itself folds case and Latin diacritics on both sides."""
    folded = fold_for_index(unicodedata.normalize("NFC", text))
    spaced = "".join(
        " " if ch.isspace() or unicodedata.category(ch)[0] in "PSZC" else ch for ch in folded
    )
    # A word of combining marks alone holds nothing to search for.
    return [w for w in spaced.split() if any(unicodedata.category(c)[0] in "LN" for c in w)]


def build_match(query: str) -> str | None:
    """Turn user text into an FTS5 MATCH string, or None when nothing searchable is left.

    Every word becomes a quoted FTS string (so operators like AND, NEAR, `-`, `:` are plain
    words), words are ANDed, `"a phrase"` stays a phrase and a trailing `*` makes the last
    word of a bare chunk a prefix.
    """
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
