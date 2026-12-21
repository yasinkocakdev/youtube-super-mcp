from youtube_super_mcp.core.search import normalize, search_segments
from youtube_super_mcp.models import Segment


def seg(i: int, start: float, text: str) -> Segment:
    return Segment(id=i, start=start, end=start + 2.0, text=text)


def test_normalize_turkish_dotted_dotless_i():
    assert normalize("İSTANBUL ıspanak Işık iyi") == "istanbul ispanak isik iyi"


def test_normalize_diacritics_and_punctuation():
    assert normalize("  Köprü'yü,  ÇOK   güzel!! ") == "kopru yu cok guzel"
    assert normalize("Café — déjà vu?") == "cafe deja vu"


def test_normalize_empty():
    assert normalize("...") == ""


SEGS = [
    seg(0, 0, "Welcome to the channel"),
    seg(1, 3, "Today we talk about neural networks"),
    seg(2, 6, "and how machine learning models work"),
    seg(3, 3700, "Bu köprüyü İstanbul'da gördük"),
    seg(4, 3703, "ISPANAK çok güzel"),
]


def test_keyword_basic_with_context():
    hits = search_segments(SEGS, "neural networks", mode="keyword", context=1, limit=10)
    assert len(hits) == 1
    h = hits[0]
    assert h.start == 3
    assert h.text == "Today we talk about neural networks"
    assert h.context == "Welcome to the channel and how machine learning models work"
    assert h.score == 1.0


def test_keyword_context_zero_and_edges():
    hits = search_segments(SEGS, "welcome", mode="keyword", context=0, limit=10)
    assert hits[0].context == ""
    hits = search_segments(SEGS, "welcome", mode="keyword", context=2, limit=10)
    assert hits[0].context == (
        "Today we talk about neural networks and how machine learning models work"
    )


def test_keyword_diacritic_and_dotless_insensitive():
    assert [
        h.start for h in search_segments(SEGS, "istanbul", mode="keyword", context=0, limit=5)
    ] == [3700]
    assert [
        h.start for h in search_segments(SEGS, "İSPANAK", mode="keyword", context=0, limit=5)
    ] == [3703]
    assert [
        h.start for h in search_segments(SEGS, "kopruyu", mode="keyword", context=0, limit=5)
    ] == [3700]


def test_keyword_phrase_across_segment_boundary_reported_once_at_start():
    hits = search_segments(SEGS, "networks and how", mode="keyword", context=0, limit=10)
    assert [h.start for h in hits] == [3]


def test_keyword_no_duplicates_and_no_match():
    segs = [seg(0, 0, "go go"), seg(1, 2, "go")]
    hits = search_segments(segs, "go", mode="keyword", context=0, limit=10)
    assert [h.start for h in hits] == [0, 2]
    assert search_segments(SEGS, "zebra", mode="keyword", context=0, limit=10) == []


def test_keyword_limit_and_ordering():
    segs = [seg(i, i * 2.0, "match here") for i in range(10)]
    hits = search_segments(segs, "match", mode="keyword", context=0, limit=3)
    assert [h.start for h in hits] == [0.0, 2.0, 4.0]


def test_fuzzy_typo():
    hits = search_segments(SEGS, "neurall netwroks", mode="fuzzy", context=0, limit=10)
    assert [h.start for h in hits] == [3]
    assert 0.8 < hits[0].score < 1.0


def test_fuzzy_prefix_stemming_turkish_and_english():
    assert [h.start for h in search_segments(SEGS, "köprü", mode="fuzzy", context=0, limit=5)] == [
        3700
    ]
    assert [h.start for h in search_segments(SEGS, "model", mode="fuzzy", context=0, limit=5)] == [
        6
    ]
    assert [h.start for h in search_segments(SEGS, "models", mode="fuzzy", context=0, limit=5)] == [
        6
    ]


def test_fuzzy_short_prefix_not_stemmed():
    segs = [seg(0, 0, "the category")]
    assert search_segments(segs, "cat", mode="fuzzy", context=0, limit=5) == []


def test_fuzzy_all_tokens_required_across_two_segments():
    hits = search_segments(SEGS, "neural learning", mode="fuzzy", context=0, limit=10)
    assert [h.start for h in hits] == [3]
    assert search_segments(SEGS, "neural zebra", mode="fuzzy", context=0, limit=10) == []


def test_fuzzy_exact_scores_one_and_one_char_tokens_dropped():
    hits = search_segments(SEGS, "welcome a channel", mode="fuzzy", context=0, limit=10)
    assert hits[0].score == 1.0
    assert search_segments(SEGS, "a", mode="fuzzy", context=0, limit=10) == []


def test_fuzzy_no_duplicate_for_match_only_in_next_segment():
    hits = search_segments(SEGS, "machine", mode="fuzzy", context=0, limit=10)
    assert [h.start for h in hits] == [6]


def test_fuzzy_sorted_by_start_over_one_hour():
    segs = [seg(0, 4000, "hello world"), seg(1, 3601, "hello world")]
    hits = search_segments(segs, "hello", mode="fuzzy", context=0, limit=10)
    assert [h.start for h in hits] == [3601, 4000]
