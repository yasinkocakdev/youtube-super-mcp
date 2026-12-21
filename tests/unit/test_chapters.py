import pytest

from youtube_super_mcp.core.chapters import parse_chapters, parse_iso8601_duration


def test_basic_chapters_with_end_times():
    desc = "Intro text\n0:00 Intro\n1:30 Main part\n10:05 Outro\nthanks"
    chapters = parse_chapters(desc, 700)
    assert [(c.start, c.end, c.title) for c in chapters] == [
        (0, 90, "Intro"),
        (90, 605, "Main part"),
        (605, 700, "Outro"),
    ]


def test_last_end_is_last_start_when_duration_unknown():
    chapters = parse_chapters("0:00 A\n0:20 B\n0:40 C", None)
    assert chapters[-1].start == 40
    assert chapters[-1].end == 40


def test_hour_timestamps_and_separators_are_stripped():
    desc = "0:00 - Başlangıç\n05:00 – Büyük Dil Modelleri\n1:02:03 | Sonuç: özet\n1:10:00 : Şükür"
    chapters = parse_chapters(desc, 4300)
    assert [c.title for c in chapters] == [
        "Başlangıç",
        "Büyük Dil Modelleri",
        "Sonuç: özet",
        "Şükür",
    ]
    assert chapters[2].start == 3723


def test_bullets_and_brackets_before_timestamp():
    desc = "- 0:00 One\n• 0:30 Two\n[1:00] Three\n(1:30) Four\n▶ 2:00 Five\n* 2:30 Six"
    assert [c.title for c in parse_chapters(desc, 300)] == [
        "One",
        "Two",
        "Three",
        "Four",
        "Five",
        "Six",
    ]


def test_timestamp_in_the_middle_of_a_line_is_ignored():
    desc = "0:00 Intro\nsee 0:45 for details\n1:00 B\n2:00 C"
    assert [c.title for c in parse_chapters(desc, 300)] == ["Intro", "B", "C"]


def test_must_start_at_zero():
    assert parse_chapters("0:05 A\n0:30 B\n1:00 C", 100) == []


def test_needs_at_least_three():
    assert parse_chapters("0:00 A\n0:30 B", 100) == []


def test_must_be_strictly_ascending():
    assert parse_chapters("0:00 A\n1:00 B\n0:30 C\n2:00 D", 300) == []
    assert parse_chapters("0:00 A\n1:00 B\n1:00 C", 300) == []


def test_each_chapter_at_least_ten_seconds():
    assert parse_chapters("0:00 A\n0:05 B\n1:00 C", 300) == []
    # the last chapter is measured against the duration
    assert parse_chapters("0:00 A\n0:30 B\n1:00 C", 65) == []
    assert len(parse_chapters("0:00 A\n0:30 B\n1:00 C", 70)) == 3


def test_start_beyond_duration_is_invalid():
    assert parse_chapters("0:00 A\n0:30 B\n9:00 C", 100) == []


def test_empty_and_no_timestamps():
    assert parse_chapters("", 100) == []
    assert parse_chapters("just a description", 100) == []


def test_21_chapters():
    lines = [f"{i * 2}:{'00'} Part {i + 1}" for i in range(21)]
    chapters = parse_chapters("\n".join(lines), 59 * 60 + 48)
    assert len(chapters) == 21
    assert chapters[0].start == 0
    assert chapters[-1].start == 40 * 60
    assert chapters[-1].end == 59 * 60 + 48
    assert chapters[3].title == "Part 4"


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("PT1H2M3S", 3723),
        ("PT59M48S", 3588),
        ("PT55S", 55),
        ("PT1H", 3600),
        ("P0D", 0),
        ("P1DT1S", 86401),
        ("PT0S", 0),
    ],
)
def test_parse_iso8601_duration(text, seconds):
    assert parse_iso8601_duration(text) == seconds


def test_parse_iso8601_duration_rejects_garbage():
    with pytest.raises(ValueError):
        parse_iso8601_duration("one hour")
