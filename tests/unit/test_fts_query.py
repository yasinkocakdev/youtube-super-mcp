import sqlite3

import pytest

from youtube_super_mcp.core.fts_query import build_match, fold_for_index


def test_words_are_quoted_and_anded():
    assert build_match("Hello World") == '"Hello" "World"'


def test_only_dotless_i_is_folded_here():
    # Case and Latin diacritics are folded by FTS5 itself, on the query as on the index.
    assert build_match("ÇALIŞMA") == '"ÇALIŞMA"'
    assert build_match("Işık") == '"Işik"'


def test_prefix_star():
    assert build_match("trans*") == '"trans"*'
    assert build_match("big trans*") == '"big" "trans"*'


def test_phrase_stays_phrase():
    assert build_match('say "exact phrase" now') == '"say" "exact phrase" "now"'


@pytest.mark.parametrize("q", ["", "   ", "*", '"', '""', "-", ":", "()"])
def test_nothing_searchable_is_none(q):
    assert build_match(q) is None


def test_fold_for_index():
    assert fold_for_index("çalışma") == "çalişma"


@pytest.mark.parametrize(
    "q",
    [
        '"',
        "AND",
        "OR",
        "NOT",
        "NEAR(",
        "NEAR(a b)",
        "*",
        "-x",
        "x:y",
        "a AND",
        '"unbalanced',
        "^a",
        "(a",
        "a)",
        "{a}",
        "col:x",
        "a - b",
        "a*b*",
        "'",
        "--",
        "\\",
    ],
)
def test_hostile_queries_never_break_fts(q):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE t USING fts5(text, tokenize='unicode61 remove_diacritics 2')")
    db.execute("INSERT INTO t VALUES ('and near x y a b')")
    match = build_match(q)
    if match is not None:
        db.execute("SELECT * FROM t WHERE t MATCH ?", (match,)).fetchall()
