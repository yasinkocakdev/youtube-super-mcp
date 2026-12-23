import sqlite3
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pytest

from youtube_super_mcp.cache import db as cache_db
from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import Segment, TranscriptMeta, TranscriptResult
from youtube_super_mcp.services import library
from youtube_super_mcp.services.channels import VideoEntry, VideoListing

A, B, C, D = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd"

TEXTS: dict[str, list[str]] = {
    A: ["Welcome to the transformer talk", "attention is all you need", "bye"],
    B: [
        "Bugün çalışma planı yapalım",
        "transformer transformer transformer",
        "transformer again",
        "transformers!",
    ],
    C: ["nothing relevant here", "just filler"],
    D: ["x"],
}


def make_result(video_id: str, language: str = "en", kind: str = "manual") -> TranscriptResult:
    segs = [
        Segment(id=i, start=i * 10.0 + 5.5, end=i * 10.0 + 9, text=t)
        for i, t in enumerate(TEXTS[video_id])
    ]
    meta = TranscriptMeta(
        video_id=video_id,
        language=language,
        language_name=language,
        kind=kind,  # type: ignore[arg-type]
        is_translation=False,
        source="youtube-timedtext",
        fetched_at=1,
    )
    return TranscriptResult(meta=meta, segments=segs, cached=False)


@pytest.fixture
def deps(tmp_path):
    return build_deps(Settings(cache_dir=str(tmp_path)))


@pytest.fixture
def fakes(monkeypatch):
    state = SimpleNamespace(calls=[], errors={}, titles={A: "Video A", B: "Video B"}, listing=[])

    async def fake_transcript(deps, video_id, **kwargs):
        state.calls.append((video_id, kwargs))
        if video_id in state.errors:
            raise state.errors[video_id]
        return make_result(video_id)

    async def fake_info(deps, video_id, **kwargs):
        title = state.titles.get(video_id)
        if title is None:
            raise YTSMError(ErrorCode.UPSTREAM_ERROR, "oembed down", "retry")
        return SimpleNamespace(title=title, channel=SimpleNamespace(title="Chan"))

    async def fake_list(deps, source, ref, **kwargs):
        state.list_args = (source, ref, kwargs)
        return VideoListing(items=state.listing, next_cursor=None, skipped=0, quota={})

    monkeypatch.setattr(library, "load_transcript", fake_transcript)
    monkeypatch.setattr(library, "load_video_info", fake_info)
    monkeypatch.setattr(library, "list_videos", fake_list)
    return state


def err(code: ErrorCode) -> YTSMError:
    return YTSMError(code, f"{code} happened", "hint")


def fts_rows(deps, video_id):
    return deps.db.execute(
        "SELECT count(*) FROM transcript_fts WHERE video_id = ?", (video_id,)
    ).fetchone()[0]


async def test_index_explicit_refs(deps, fakes):
    res = await library.index_videos(
        deps, video_refs=[f"https://youtu.be/{A}", B], languages=["en"], prefer="any"
    )
    assert [v.video_id for v in res.indexed] == [A, B]
    assert res.indexed[0].title == "Video A" and res.indexed[0].segment_count == 3
    assert res.library_size == 2 and res.pending == [] and res.failed == []
    assert fts_rows(deps, A) == 3
    row = deps.db.execute("SELECT * FROM library_videos WHERE video_id = ?", (A,)).fetchone()
    assert row[1:6] == ("Video A", "Chan", "en", "manual", 3)
    assert row[6] == pytest.approx(29.0)
    assert fakes.calls[0][1]["languages"] == ["en"] and fakes.calls[0][1]["prefer"] == "any"


async def test_title_failure_keeps_null(deps, fakes):
    res = await library.index_videos(deps, video_refs=[C])
    assert res.indexed[0].video_id == C and res.indexed[0].title is None
    assert deps.db.execute("SELECT title FROM library_videos").fetchone()[0] is None


async def test_resumable_and_refresh_has_no_duplicates(deps, fakes):
    await library.index_videos(deps, video_refs=[A, B])
    fakes.calls.clear()
    again = await library.index_videos(deps, video_refs=[A, B, C])
    assert again.skipped_already_indexed == [A, B]
    assert [v.video_id for v in again.indexed] == [C]
    assert [c[0] for c in fakes.calls] == [C]
    fakes.calls.clear()
    fresh = await library.index_videos(deps, video_refs=[A], refresh=True)
    assert [v.video_id for v in fresh.indexed] == [A] and fresh.skipped_already_indexed == []
    assert fts_rows(deps, A) == 3
    assert (
        deps.db.execute(
            "SELECT count(*) FROM library_segments WHERE video_id = ?", (A,)
        ).fetchone()[0]
        == 3
    )
    assert fresh.library_size == 3


async def test_per_video_failures_continue(deps, fakes):
    fakes.errors[A] = err(ErrorCode.NO_TRANSCRIPT)
    fakes.errors[B] = err(ErrorCode.VIDEO_UNAVAILABLE)
    fakes.errors[C] = err(ErrorCode.LANGUAGE_NOT_AVAILABLE)
    res = await library.index_videos(deps, video_refs=[A, B, C, D])
    assert [(f.video_id, f.code) for f in res.failed] == [
        (A, "NO_TRANSCRIPT"),
        (B, "VIDEO_UNAVAILABLE"),
        (C, "LANGUAGE_NOT_AVAILABLE"),
    ]
    assert res.failed[0].message
    assert [v.video_id for v in res.indexed] == [D]
    assert res.pending == []


async def test_ip_blocked_stops_with_pending(deps, fakes):
    fakes.errors[B] = err(ErrorCode.IP_BLOCKED)
    res = await library.index_videos(deps, video_refs=[A, B, C, D])
    assert [v.video_id for v in res.indexed] == [A]
    assert res.pending == [B, C, D]
    assert [c[0] for c in fakes.calls] == [A, B]
    assert "same arguments" in res.message and "IP" in res.message
    assert fts_rows(deps, B) == 0


async def test_max_per_call_leaves_pending(deps, fakes):
    res = await library.index_videos(deps, video_refs=[A, B, C], max_per_call=2)
    assert [v.video_id for v in res.indexed] == [A, B]
    assert res.pending == [C]
    assert "same arguments" in res.message
    done = await library.index_videos(deps, video_refs=[A, B, C], max_per_call=2)
    assert [v.video_id for v in done.indexed] == [C] and done.pending == []


@pytest.mark.parametrize("n", [0, 101])
async def test_max_per_call_range(deps, fakes, n):
    with pytest.raises(YTSMError) as exc:
        await library.index_videos(deps, video_refs=[A], max_per_call=n)
    assert exc.value.code is ErrorCode.INVALID_ARGUMENT


async def test_playlist_source_uses_listing_titles(deps, fakes):
    fakes.listing = [
        VideoEntry(
            video_id=A,
            title="Listed A",
            published_at=None,
            channel_id=None,
            channel_title="Listed Chan",
            position=0,
            link="x",
        ),
        VideoEntry(
            video_id=C,
            title=None,
            published_at=None,
            channel_id=None,
            channel_title=None,
            position=1,
            link="x",
        ),
    ]
    res = await library.index_videos(deps, source="playlist", ref="PL" + "x" * 20, limit=7)
    assert fakes.list_args[0] == "playlist" and fakes.list_args[2]["limit"] == 7
    assert [v.video_id for v in res.indexed] == [A, C]
    assert res.indexed[0].title == "Listed A"
    row = deps.db.execute("SELECT channel_title FROM library_videos WHERE video_id=?", (A,))
    assert row.fetchone()[0] == "Listed Chan"


async def test_api_key_missing_surfaces(deps, monkeypatch):
    async def boom(*a, **k):
        raise err(ErrorCode.API_KEY_MISSING)

    monkeypatch.setattr(library, "list_videos", boom)
    with pytest.raises(YTSMError) as exc:
        await library.index_videos(deps, source="channel", ref="@x")
    assert exc.value.code is ErrorCode.API_KEY_MISSING


async def test_requires_exactly_one_input(deps, fakes):
    for kwargs in (
        {},
        {"video_refs": [A], "source": "playlist", "ref": "x"},
        {"source": "channel"},
    ):
        with pytest.raises(YTSMError) as exc:
            await library.index_videos(deps, **kwargs)
        assert exc.value.code is ErrorCode.INVALID_ARGUMENT


async def test_remove(deps, fakes):
    await library.index_videos(deps, video_refs=[A, B])
    res = library.remove_from_library(deps, [A, C])
    assert res.removed == [A] and res.not_found == [C] and res.library_size == 1
    assert fts_rows(deps, A) == 0
    assert (
        deps.db.execute("SELECT count(*) FROM library_segments WHERE video_id=?", (A,)).fetchone()[
            0
        ]
        == 0
    )


# --- search ---------------------------------------------------------------------------------


@pytest.fixture
async def lib(deps, fakes):
    await library.index_videos(deps, video_refs=[A, B, C])
    return deps


async def test_search_ranking_per_video_cap_snippet_link(lib):
    res = library.search_library(lib, "transformer", per_video=1)
    assert res.videos_matched == 2
    ids = [h.video_id for h in res.hits]
    assert ids.count(B) == 1 and ids.count(A) == 1
    assert ids[0] == B  # B has the denser match
    by_video = {v.video_id: v for v in res.videos}
    assert by_video[B].total_matches == 2 and by_video[A].total_matches == 1
    top = res.hits[0]
    assert top.title == "Video B" and "[transformer]" in top.snippet
    assert top.link == f"https://www.youtube.com/watch?v={B}&t={int(top.start)}s"
    assert "&t=" in res.hits[-1].link
    capped2 = library.search_library(lib, "transformer", per_video=2)
    assert [h.video_id for h in capped2.hits].count(B) == 2


async def test_search_limit(lib):
    res = library.search_library(lib, "transformer", limit=1)
    assert len(res.hits) == 1


async def test_search_diacritics_and_dotless_i(lib):
    for q in ("calisma", "çalışma", "ÇALIŞMA", "calışma"):
        res = library.search_library(lib, q)
        assert [h.video_id for h in res.hits] == [B], q
    hit = library.search_library(lib, "calisma").hits[0]
    assert hit.text == "Bugün çalışma planı yapalım"  # original text, not the folded copy


async def test_search_prefix_and_phrase(lib):
    assert {h.video_id for h in library.search_library(lib, "transf*").hits} == {A, B}
    assert library.search_library(lib, "transformers").hits[0].video_id == B
    assert [h.start for h in library.search_library(lib, '"attention is all"').hits] == [15.5]
    assert library.search_library(lib, '"all is attention"').hits == []


async def test_search_video_ids_filter(lib):
    res = library.search_library(lib, "transformer", video_ids=[f"https://youtu.be/{A}"])
    assert {h.video_id for h in res.hits} == {A}


@pytest.mark.parametrize(
    "q", ['"', "AND", "NEAR(", "*", "-x", ":", "a OR", '"unbalanced', "(", "col:x", "^"]
)
async def test_hostile_queries_never_raise(lib, q):
    res = library.search_library(lib, q)
    assert res.hits == [] or res.hits


async def test_empty_query_lists_library(lib):
    for q in ("", "   "):
        res = library.search_library(lib, q)
        assert res.hits == [] and res.library_size == 3
        titles = {v.video_id: v for v in res.library}
        assert titles[A].title == "Video A" and titles[A].segment_count == 3
        assert titles[A].language == "en" and titles[A].indexed_at > 0


async def test_migration_gap_applies(tmp_path):
    # Only migrations present in the package: 0001, 0002 and 0004 (0003 may not exist yet).
    conn = cache_db.open_db(tmp_path)
    versions = {r[0] for r in conn.execute("SELECT version FROM schema_version")}
    assert 4 in versions
    assert isinstance(conn, sqlite3.Connection)
    conn.execute("SELECT count(*) FROM library_videos")


async def test_videos_matched_counts_beyond_the_returned_hits(deps, fakes):
    await library.index_videos(deps, video_refs=[A, B])
    res = library.search_library(deps, "transformer", limit=1)
    assert len(res.hits) == 1 and res.videos_matched == 2
    assert res.message == "1 hit(s) shown from 1 of 2 matching video(s)."
    assert library.search_library(deps, "transformer", video_ids=[A]).videos_matched == 1


@pytest.mark.parametrize(
    ("indexed", "query"),
    [
        ("오늘은 한국어 자막", "한국어"),
        ("私は がっこう に行く", "がっこう"),
        ("新しい ゲーム 開発", "ゲーム"),
        ("зелёный ёж спит", "ёж"),
        ("это мой дом", "мой"),
        ("είναι καλός καιρός", "καλός"),
        ("die Straße ist lang", "Straße"),
        ("यह हिन्दी भाषा है", "हिन्दी"),
        ("Bugün çalışma planı", "çalışma"),
        ("Bugün çalışma planı", "calisma"),
        ("Bugün çalışma planı", "ÇALIŞMA"),
        ("İstanbul güzel", "İstanbul"),
        ("İstanbul güzel", "istanbul"),
        ("bir ışık yandı", "ışık"),
        ("bir ışık yandı", "isik"),
        ("un café noir", "café"),
        ("un café noir", "cafe"),
        ("un café noir", "cafe\u0301"),
    ],
)
async def test_library_finds_words_in_any_script(deps, fakes, monkeypatch, indexed, query):
    monkeypatch.setitem(TEXTS, A, [indexed])
    await library.index_videos(deps, video_refs=[A])
    assert len(library.search_library(deps, query).hits) == 1


@pytest.mark.parametrize(
    ("indexed", "query"),
    [
        ("love ＡＩ today", "AI"),
        ("love AI today", "ＡＩ"),
        ("room １２３", "123"),
        ("room 123", "１２３"),
        ("the ﬁrst time", "first"),
        ("the first time", "ﬁrst"),
        (unicodedata.normalize("NFD", "오늘은 한국어 자막"), "한국어"),
        (unicodedata.normalize("NFD", "un café noir"), "café"),
    ],
)
async def test_library_matches_compatibility_forms(deps, fakes, monkeypatch, indexed, query):
    monkeypatch.setitem(TEXTS, A, [indexed])
    await library.index_videos(deps, video_refs=[A])
    assert len(library.search_library(deps, query).hits) == 1


@pytest.mark.parametrize(
    ("stored", "query"),
    [
        (unicodedata.normalize("NFD", "한국어 자막"), "한국어"),
        ("love AI today", "ＡＩ"),
    ],
)
async def test_rows_indexed_by_older_versions_are_still_found(deps, fakes, stored, query):
    await library.index_videos(deps, video_refs=[A])
    with deps.db:
        deps.db.execute("UPDATE transcript_fts SET text = ? WHERE segment_id = 0", (stored,))
    assert len(library.search_library(deps, query).hits) == 1


@pytest.mark.parametrize("how", ["full", "locked"])
async def test_library_that_cannot_be_saved_says_so_and_keeps_nothing_partial(
    deps, fakes, monkeypatch, how
):
    await library.index_videos(deps, video_refs=[C])
    monkeypatch.setitem(TEXTS, A, ["word " * 2000] * 100)
    other = None
    if how == "full":
        pages = deps.db.execute("PRAGMA page_count").fetchone()[0]
        deps.db.execute(f"PRAGMA max_page_count={pages + 5}")
    else:
        deps.db.execute("PRAGMA busy_timeout=0")
        other = sqlite3.connect(Path(deps.settings.cache_dir) / "cache.sqlite3")
        other.execute("BEGIN IMMEDIATE")

    with pytest.raises(YTSMError) as exc:
        await library.index_videos(deps, video_refs=[A])
    assert "library could not be saved" in exc.value.message
    if how == "locked":
        with pytest.raises(YTSMError):
            library.remove_from_library(deps, [C])
        other.close()

    assert deps.db.in_transaction is False
    for table in ("library_videos", "library_segments", "transcript_fts"):
        ids = {r[0] for r in deps.db.execute(f"SELECT video_id FROM {table}")}
        assert ids == {C}, table
