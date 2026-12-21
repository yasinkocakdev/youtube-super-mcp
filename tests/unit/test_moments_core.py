import pytest

from youtube_super_mcp.core.moments import (
    TEXT_CAP,
    WEIGHTS,
    WindowSignals,
    cap_text,
    compute_windows,
    count_hooks,
    count_markers,
    count_numbers,
    count_questions,
    pick_top,
)
from youtube_super_mcp.models import Chapter, Segment


def seg(i: int, start: float, end: float, text: str) -> Segment:
    return Segment(id=i, start=start, end=end, text=text)


def one(text: str, start: float = 0.0) -> list[WindowSignals]:
    return compute_windows([seg(0, start, start + 5, text)], [], 30)


# --- questions --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "is this real?",
        "What do you think",
        "how does it work",
        "Why would anyone",
        "Neden böyle oldu",
        "NASIL yapılır",
        "Niye gelmedin",
        "Hangi renk",
        "Kaç tane var",
        "Kim geldi",
        "Bu doğru mu",
        "Sen geliyor musun mı",
        "Bu güzel mi",
        "Sen geldin mı",
        "Bu okul mü",
        "BU DOĞRU MU",
    ],
)
def test_question_positive(text):
    assert count_questions([text]) == 1


@pytest.mark.parametrize(
    "text",
    [
        "kimse gelmedi",
        "this is a statement",
        "whatever happens",
        "dozen of them",
        "nedense böyle",
        "kimin",
        "hello world",
        "miss you",
    ],
)
def test_question_negative_whole_words(text):
    assert count_questions([text]) == 0


def test_questions_counted_per_segment():
    assert count_questions(["what is it?", "plain", "ok mu?", "can you see"]) == 3


# --- hooks ------------------------------------------------------------------------------


def test_hooks_match_case_and_diacritics_insensitively():
    n, phrases = count_hooks("The SECRET is out. Here's why: Kimse söylemiyor, işin sırrı budur")
    assert phrases == ["the secret", "here's why", "kimse söylemiyor", "işin sırrı"]
    assert n == 4


def test_hooks_turkish_without_diacritics_and_dotted_capitals():
    _, phrases = count_hooks("EN ÖNEMLİ nokta, asil mesele ve bir dusunun")
    assert phrases == ["en önemli", "asıl mesele", "bir düşünün"]


def test_hooks_whole_phrase_only():
    assert count_hooks("secrets of the trade, mostly people") == (0, [])
    assert count_hooks("the secretary said imagination wins") == (0, [])
    assert count_hooks("sırf böyle") == (0, [])


def test_hooks_count_repeats_but_phrases_distinct():
    n, phrases = count_hooks("what if this? what if that? imagine")
    assert n == 3
    assert phrases == ["what if", "imagine"]


def test_hooks_here_is_why_and_multiword():
    _, phrases = count_hooks("here is why most people fail; nobody tells you")
    assert phrases == ["here is why", "most people", "nobody tells you"]


# --- numbers ----------------------------------------------------------------------------


def test_numbers_cues():
    assert count_numbers("3 ways to win") == 1
    assert count_numbers("First, then second, and the Birinci, İkinci point") == 4
    assert count_numbers("we sold 1200 units in 2024") == 2


def test_numbers_negative():
    assert count_numbers("nothing to count here") == 0
    assert count_numbers("firstly and secondary") == 0


# --- markers ----------------------------------------------------------------------------


def test_markers_canonical_kinds_and_turkish():
    m = count_markers("[Music] hi [Applause] [applause] [Müzik] [Gülüşmeler] [Alkış] [Laughter]")
    assert m == {"music": 2, "applause": 3, "laughter": 2}


def test_markers_unknown_kind_and_none():
    assert count_markers("[Door slams]") == {"door slams": 1}
    assert count_markers("no markers (here)") == {}


# --- windows ----------------------------------------------------------------------------


def test_window_boundaries_by_segment_start():
    segs = [
        seg(0, 0, 5, "a"),
        seg(1, 29.9, 33, "b"),
        seg(2, 30.0, 35, "c"),
        seg(3, 59.99, 62, "d"),
        seg(4, 60.0, 65, "e"),
    ]
    w = compute_windows(segs, [], 30)
    assert [(x.start, x.end) for x in w] == [(0.0, 30.0), (30.0, 60.0), (60.0, 65.0)]
    assert [x.text for x in w] == ["a b", "c d", "e"]


def test_empty_windows_skipped():
    segs = [seg(0, 0, 5, "a"), seg(1, 100, 105, "b")]
    w = compute_windows(segs, [], 30)
    assert [x.start for x in w] == [0.0, 90.0]


def test_density_and_zscore():
    segs = [
        seg(0, 0, 10, " ".join(["w"] * 10)),  # 10 words / 0.5 min = 20 wpm
        seg(1, 30, 40, " ".join(["w"] * 30)),  # 60 wpm
        seg(2, 60, 70, " ".join(["w"] * 20)),  # 40 wpm
    ]
    w = compute_windows(segs, [], 30)
    assert [x.words_per_min for x in w] == [20.0, 60.0, 40.0]
    # mean 40, population std sqrt(800/3)
    std = (800 / 3) ** 0.5
    assert [x.z_density for x in w] == pytest.approx([-20 / std, 20 / std, 0.0])


def test_zscore_zero_when_uniform_or_single():
    assert one("a b c")[0].z_density == 0.0
    segs = [seg(0, 0, 5, "a b"), seg(1, 30, 35, "c d")]
    assert [x.z_density for x in compute_windows(segs, [], 30)] == [0.0, 0.0]


def test_markers_not_counted_as_words():
    w = one("[Music] hello world")[0]
    assert w.words_per_min == 4.0  # 2 words in 0.5 min
    assert w.markers == {"music": 1}


def test_pause_before_uses_previous_segment_end_even_across_windows():
    segs = [seg(0, 0, 10, "a"), seg(1, 12, 20, "b"), seg(2, 40, 45, "c"), seg(3, 46, 50, "d")]
    w = compute_windows(segs, [], 30)
    assert w[0].pause_before_s == 0.0  # first segment of the video
    assert w[1].pause_before_s == pytest.approx(20.0)  # 20 -> 40


def test_pause_never_negative_on_overlap():
    segs = [seg(0, 0, 40, "a"), seg(1, 35, 50, "b")]
    w = compute_windows(segs, [], 30)
    assert w[1].pause_before_s == 0.0


def test_chapter_start_flag_and_title():
    segs = [seg(0, 0, 5, "a"), seg(1, 35, 40, "b"), seg(2, 70, 75, "c")]
    chapters = [Chapter(start=0, end=60, title="Intro"), Chapter(start=60, end=100, title="Main")]
    w = compute_windows(segs, chapters, 30)
    assert [(x.chapter_start, x.chapter_title) for x in w] == [
        (True, "Intro"),
        (False, None),
        (True, "Main"),
    ]


def test_chapter_inside_window_counts():
    chapters = [Chapter(start=20, end=40, title="Mid")]
    w = compute_windows([seg(0, 0, 5, "a")], chapters, 30)
    assert w[0].chapter_start is True and w[0].chapter_title == "Mid"


def test_signals_collected_in_window():
    w = one("[Applause] The secret is 3 things. what if? [Laughter]")[0]
    assert w.hooks == 2 and w.hook_phrases == ["the secret", "what if"]
    assert w.questions == 1 and w.numbers == 1
    assert w.markers == {"applause": 1, "laughter": 1}


# --- score ------------------------------------------------------------------------------


def test_weights_constant_documented_keys():
    assert set(WEIGHTS) == {
        "hooks",
        "questions",
        "numbers",
        "applause_laughter",
        "pause_before",
        "chapter_start",
        "z_density",
        "pause_threshold_s",
        "z_clip",
    }


def test_score_is_weighted_sum():
    segs = [
        seg(0, 0, 5, "plain words here"),
        seg(1, 10, 15, "x"),
        seg(2, 36, 40, "the secret is 3 ways, what if? [Applause] [Laughter] [Laughter]"),
    ]
    chapters = [Chapter(start=30, end=60, title="C")]
    w = compute_windows(segs, chapters, 30)[1]
    assert w.pause_before_s == pytest.approx(21.0)
    expected = (
        2 * WEIGHTS["hooks"]
        + 1 * WEIGHTS["questions"]
        + 1 * WEIGHTS["numbers"]
        + 3 * WEIGHTS["applause_laughter"]
        + WEIGHTS["pause_before"]
        + WEIGHTS["chapter_start"]
        + max(-2, min(2, w.z_density)) * WEIGHTS["z_density"]
    )
    assert w.score == pytest.approx(expected)


def test_score_pause_threshold_boundary():
    def second_window_score(prev_end: float) -> float:
        segs = [seg(0, 0, prev_end, "a b"), seg(1, 30.0, 35, "c d")]
        return compute_windows(segs, [], 30)[1].score

    assert second_window_score(28.5) - second_window_score(28.6) == pytest.approx(
        WEIGHTS["pause_before"]
    )  # gap 1.5 s counts, 1.4 s does not


def test_score_z_clipped():
    segs = [seg(i, i * 30.0, i * 30.0 + 5, "a b") for i in range(30)]
    segs.append(seg(99, 900, 905, " ".join(["w"] * 1000)))
    last = compute_windows(segs, [], 30)[-1]
    assert last.z_density > 2
    assert last.score == pytest.approx(2 * WEIGHTS["z_density"] + WEIGHTS["pause_before"])


# --- selection --------------------------------------------------------------------------


def _w(start: float, score: float) -> WindowSignals:
    return WindowSignals(
        start=start, end=start + 30, words_per_min=0, z_density=0, pause_before_s=0,
        questions=0, hooks=0, hook_phrases=[], numbers=0, markers={},
        chapter_start=False, chapter_title=None, score=score, text="",
    )  # fmt: skip


def test_pick_top_greedy_min_gap_and_order():
    ws = [_w(0, 5), _w(30, 9), _w(60, 8), _w(90, 7), _w(150, 1)]
    got = pick_top(ws, top=10, min_gap_s=60)
    assert [x.start for x in got] == [30, 90, 150]  # 0 and 60 are within 60 s of 30


def test_pick_top_limit_and_zero_gap_and_tie_prefers_earlier():
    ws = [_w(0, 1), _w(30, 1), _w(60, 1)]
    assert [x.start for x in pick_top(ws, top=2, min_gap_s=0)] == [0, 30]


def test_pick_top_gap_is_inclusive_at_exactly_min_gap():
    ws = [_w(0, 5), _w(60, 4)]
    assert [x.start for x in pick_top(ws, top=5, min_gap_s=60)] == [0, 60]


# --- text cap ---------------------------------------------------------------------------


def test_cap_text():
    assert cap_text("short") == "short"
    long = "word " * 400
    capped = cap_text(long)
    assert len(capped) <= TEXT_CAP and capped.endswith("…")
