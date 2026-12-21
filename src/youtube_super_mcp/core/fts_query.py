"""Safe FTS5 MATCH expressions from free user text. Pure."""

from __future__ import annotations

import re

from youtube_super_mcp.core.search import normalize

_CHUNK = re.compile(r'"([^"]*)"|(\S+)')


def fold_for_index(text: str) -> str:
    """Fold what FTS5's `unicode61 remove_diacritics 2` leaves alone: dotless i -> i."""
    return text.replace("ı", "i")


def build_match(query: str) -> str | None:
    """Turn user text into an FTS5 MATCH string, or None when nothing searchable is left.

    Every word becomes a quoted FTS string (so operators like AND, NEAR, `-`, `:` are plain
    words), words are ANDed, `"a phrase"` stays a phrase and a trailing `*` makes the last
    word of a bare chunk a prefix. Words are lower-cased and diacritic-free, like the index.
    """
    parts: list[str] = []
    for phrase, bare in _CHUNK.findall(query):
        if phrase:
            words = normalize(phrase).split()
            if words:
                parts.append('"' + " ".join(words) + '"')
            continue
        prefix = bare.endswith("*")
        words = normalize(bare).split()
        for i, word in enumerate(words):
            star = "*" if prefix and i == len(words) - 1 else ""
            parts.append(f'"{word}"{star}')
    return " ".join(parts) or None
