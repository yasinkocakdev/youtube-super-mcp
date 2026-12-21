"""End-to-end live checks of the MVP tools through the real MCP protocol (`pytest -m live`).

Everything goes through `client.call_tool` on an in-memory client. One module-scoped `deps`
(shared cache) keeps the number of YouTube requests low; tests are ordered so each video is
fetched from the network once. Per-call wall times are appended as JSON lines to the file named
by the E2E_TIMINGS_FILE environment variable (if set), for the benchmark phase.
"""

import json
import os
import re
import time
from typing import Any

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

pytestmark = pytest.mark.live

TEST_1 = "zjkBMFhNj_g"  # en auto, 59:48, 21 chapters in description
TEST_2 = "iLAQaJH0Esw"  # tr auto, 15:27
TEST_3 = "rnZ_rEMj6ms"  # tr auto, Shorts, 55 s
SHORT_URL = f"https://www.youtube.com/shorts/{TEST_3}"
LINK_RE = re.compile(r"^https://www\.youtube\.com/watch\?v=([\w-]{11})&t=(\d+)s?$")


@pytest.fixture(scope="module")
def deps(tmp_path_factory):
    return build_deps(Settings(cache_dir=str(tmp_path_factory.mktemp("e2e-cache"))))


def _record(label: str, tool: str, video: str, seconds: float, cached: Any, ok: bool) -> None:
    path = os.environ.get("E2E_TIMINGS_FILE")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            row = {"label": label, "tool": tool, "video": video, "s": round(seconds, 3)}
            row.update({"cached": cached, "ok": ok})
            fh.write(json.dumps(row) + "\n")


async def call(client, tool: str, args: dict, label: str = ""):
    t0 = time.perf_counter()
    res = await client.call_tool(tool, args)
    dt = time.perf_counter() - t0
    sc = res.structured_content or {}
    _record(label or tool, tool, str(args.get("video", "")), dt, sc.get("cached"), not res.is_error)
    return res


def error_of(res) -> dict:
    """Parse the JSON error object the server appends to an is_error result."""
    assert res.is_error is True, "expected an error result"
    text = "".join(getattr(c, "text", "") for c in res.content)
    match = re.search(r"\{[^{}]*\"code\"[^{}]*\}\s*$", text)
    assert match, f"no JSON error object in: {text[:300]}"
    return json.loads(match.group(0))


def assert_link(link: str, video_id: str, start: float) -> None:
    m = LINK_RE.match(link)
    assert m, f"bad link {link}"
    assert m.group(1) == video_id
    assert int(m.group(2)) == int(start), f"{link} vs start {start}"


class _PerCallClient:
    """Opens a fresh in-memory MCP client per call (an async-generator fixture would break
    anyio's cancel scopes across pytest-asyncio tasks)."""

    def __init__(self, deps):
        self._deps = deps

    async def call_tool(self, name: str, args: dict):
        async with Client(create_server(self._deps)) as c:
            return await c.call_tool(name, args)


@pytest.fixture
def client(deps):
    return _PerCallClient(deps)


async def test_00_status_before(client, deps):
    res = await call(client, "server_status", {}, "status-before")
    assert res.is_error is False
    s = res.structured_content
    assert s["settings"]["api_key_present"] is False
    assert s["settings"]["allow_media_download"] is False
    assert s["cache"]["size_bytes"] >= 0
    pytest.size_before = s["cache"]["size_bytes"]


# ---- 1. input forms -------------------------------------------------------------------


async def test_01_invalid_refs(client):
    for bad in ["not a video", "https://example.com/watch?v=zjkBMFhNj_g", "short", ""]:
        res = await call(client, "list_transcript_languages", {"video": bad}, "invalid-ref")
        assert error_of(res)["code"] == "INVALID_VIDEO_REF", bad


async def test_02_nonexistent_id_records_code(client):
    res = await call(client, "list_transcript_languages", {"video": "aaaaaaaaaaa"}, "nonexistent")
    err = error_of(res)
    print("NONEXISTENT_ID_ERROR", err)
    assert err["code"] in {"VIDEO_UNAVAILABLE", "NO_TRANSCRIPT"}
    assert err["message"] and err["hint"]


# ---- 2. video info --------------------------------------------------------------------


@pytest.mark.parametrize("vid", [TEST_1, TEST_2, TEST_3])
async def test_03_video_info(client, vid):
    arg = SHORT_URL if vid == TEST_3 else vid
    res = await call(client, "get_video_info", {"video": arg}, "cold")
    assert res.is_error is False, res.content
    s = res.structured_content
    assert s["video_id"] == vid
    assert s["title"] and s["channel"]["title"]
    assert s["source"] == "oembed"
    assert any(w["code"] == "API_KEY_MISSING" for w in s["warnings"])
    if vid == TEST_3:
        assert s["is_short"] is True
    # By design oEmbed-only results are never cached (see services/videos.py), so a second
    # call hits the network again; recorded in the report, not asserted.
    again = await call(client, "get_video_info", {"video": arg}, "second")
    assert again.is_error is False
    print("VIDEO_INFO second call cached =", again.structured_content["cached"])


# ---- 3. languages (also fetches each video once) --------------------------------------


@pytest.mark.parametrize(
    ("vid", "lang"), [(TEST_1, "en"), (TEST_2, "tr"), (TEST_3, "tr")], ids=["t1", "t2", "t3"]
)
async def test_04_languages(client, vid, lang):
    res = await call(client, "list_transcript_languages", {"video": vid}, "cold")
    assert res.is_error is False, res.content
    s = res.structured_content
    assert s["video_id"] == vid
    assert any(t["language"] == lang and t["kind"] == "auto" for t in s["tracks"]), s["tracks"]
    assert not any(t["kind"] == "manual" for t in s["tracks"])
    again = await call(client, "list_transcript_languages", {"video": vid}, "cached")
    assert again.structured_content["cached"] is True


async def test_05_input_forms(client):
    forms = [
        f"https://www.youtube.com/watch?v={TEST_3}",
        TEST_3,
        f"https://youtu.be/{TEST_3}",
        SHORT_URL,
        f"https://www.youtube.com/watch?v={TEST_3}&t=30s",
        f"https://www.youtube.com/watch?v={TEST_3}&list=PLabcdefghijk&index=2",
        f"https://youtu.be/{TEST_3}?t=10",
    ]
    for form in forms:
        res = await call(client, "list_transcript_languages", {"video": form}, "input-form")
        assert res.is_error is False, (form, res.content)
        assert res.structured_content["video_id"] == TEST_3, form


# ---- 4. get_transcript ----------------------------------------------------------------


async def test_06_formats_on_short(client):
    text = await call(client, "get_transcript", {"video": TEST_3}, "text-cold")
    assert text.is_error is False
    ts = text.structured_content
    assert ts["next_cursor"] is None and ts["content"].startswith("[00:")
    total = ts["total_segments"]
    assert total > 5

    plain = await call(
        client, "get_transcript", {"video": TEST_3, "timestamps": False}, "text-nots"
    )
    assert not plain.structured_content["content"].startswith("[")

    seg = await call(client, "get_transcript", {"video": TEST_3, "format": "segments"}, "segments")
    segs = seg.structured_content["segments"]
    assert seg.structured_content["content"] is None
    assert len(segs) == total
    assert [s["id"] for s in segs] == list(range(total))
    assert all(s["end"] >= s["start"] for s in segs)
    assert [s["start"] for s in segs] == sorted(s["start"] for s in segs)

    srt = await call(client, "get_transcript", {"video": TEST_3, "format": "srt"}, "srt")
    body = srt.structured_content["content"]
    blocks = [b for b in body.strip().split("\n\n") if b.strip()]
    assert len(blocks) == total
    for i, block in enumerate(blocks, 1):
        lines = block.split("\n")
        assert lines[0] == str(i)
        assert re.match(r"^\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}$", lines[1]), lines[1]
        assert len(lines) >= 3

    vtt = await call(client, "get_transcript", {"video": TEST_3, "format": "vtt"}, "vtt")
    v = vtt.structured_content["content"]
    assert v.startswith("WEBVTT")
    cues = re.findall(r"^\d\d:\d\d:\d\d\.\d{3} --> \d\d:\d\d:\d\d\.\d{3}$", v, re.M)
    assert len(cues) == total
    assert "," not in "".join(cues)  # VTT uses '.', not ','


async def test_07_window_on_short(client):
    res = await call(
        client,
        "get_transcript",
        {"video": TEST_3, "format": "segments", "start_s": 10, "end_s": 30},
    )
    s = res.structured_content
    assert 0 < s["total_segments"] == len(s["segments"])
    assert all(x["end"] > 10 and x["start"] < 30 for x in s["segments"])


async def test_08_full_paging_test1(client):
    first = await call(client, "get_transcript", {"video": TEST_1, "format": "segments"}, "t1-cold")
    assert first.is_error is False, first.content
    total = first.structured_content["total_segments"]
    assert total > 1000
    assert first.structured_content["cached"] is False

    segs: list[dict] = []
    cursor = None
    pages = 0
    t0 = time.perf_counter()
    while True:
        args: dict[str, Any] = {"video": TEST_1, "format": "segments"}
        if cursor:
            args["cursor"] = cursor
        res = await call(client, "get_transcript", args, "t1-seg-page")
        assert res.is_error is False, res.content
        sc = res.structured_content
        assert sc["cached"] is True
        assert sc["total_segments"] == total
        segs.extend(sc["segments"])
        pages += 1
        cursor = sc["next_cursor"]
        if cursor is None:
            break
        assert pages < 200
    print("T1 segments pages", pages, "total", total, "s", round(time.perf_counter() - t0, 2))
    ids = [s["id"] for s in segs]
    assert ids == list(range(total)), "gap or duplicate across page boundaries"

    # Text format paging: line count equals segment count, every page within the cap.
    lines: list[str] = []
    cursor = None
    chars = 0
    tpages = 0
    while True:
        args = {"video": TEST_1}
        if cursor:
            args["cursor"] = cursor
        res = await call(client, "get_transcript", args, "t1-text-page")
        sc = res.structured_content
        assert len(sc["content"]) <= 20_500, len(sc["content"])
        chars += len(sc["content"])
        lines.extend(sc["content"].split("\n"))
        tpages += 1
        cursor = sc["next_cursor"]
        if cursor is None:
            break
        assert tpages < 200
    print("T1 text pages", tpages, "chars", chars, "lines", len(lines))
    assert len([ln for ln in lines if ln.strip()]) == total
    assert tpages > 1


async def test_09_window_test1(client):
    res = await call(
        client,
        "get_transcript",
        {"video": TEST_1, "format": "segments", "start_s": 600, "end_s": 700},
    )
    s = res.structured_content
    assert s["next_cursor"] is None
    assert 10 < s["total_segments"] < 200
    assert all(x["end"] > 600 and x["start"] < 700 for x in s["segments"])


async def test_10_wrong_language_test2(client):
    res = await call(
        client, "get_transcript", {"video": TEST_2, "languages": ["de"]}, "lang-de-cold"
    )
    if res.is_error:
        err = error_of(res)
        print("LANG_DE_ERROR", err)
        assert err["code"] == "LANGUAGE_NOT_AVAILABLE"
    else:
        print("LANG_DE_FALLBACK", res.structured_content["meta"])
        assert res.structured_content["meta"]["language"] == "tr"


async def test_11_translation_test2(client):
    res = await call(
        client, "get_transcript", {"video": TEST_2, "translate_to": "en"}, "translate-en"
    )
    if res.is_error:
        err = error_of(res)
        print("TRANSLATE_ERROR", err)
        assert err["code"] == "TRANSLATION_UNAVAILABLE"
        assert err["retryable"] is False
    else:
        m = res.structured_content["meta"]
        print("TRANSLATE_OK", m)
        assert m["language"] == "en" and m["is_translation"] is True
        assert m["translated_from"] == "tr"
        again = await call(
            client, "get_transcript", {"video": TEST_2, "translate_to": "en"}, "translate-again"
        )
        assert again.structured_content["cached"] is True
    plain = await call(client, "get_transcript", {"video": TEST_2}, "after-translate-plain")
    assert plain.is_error is False, plain.content
    assert plain.structured_content["meta"]["language"] == "tr"
    assert plain.structured_content["meta"]["is_translation"] is False
    plain2 = await call(client, "get_transcript", {"video": TEST_2}, "plain-cached")
    assert plain2.structured_content["cached"] is True
    # also the next *different* video still works
    other = await call(client, "get_transcript", {"video": TEST_3}, "after-translate-other")
    assert other.is_error is False


# ---- 5. search ------------------------------------------------------------------------


def _check_hits(res, video_id: str) -> list[dict]:
    assert res.is_error is False, res.content
    sc = res.structured_content
    hits = sc["hits"]
    assert sc["total_hits"] >= len(hits)
    for h in hits:
        assert_link(h["link"], video_id, h["start"])
        assert h["text"]
    return hits


async def test_12_search_test1(client):
    kw = await call(
        client, "search_transcript", {"video": TEST_1, "query": "transformer", "mode": "keyword"}
    )
    kw_hits = _check_hits(kw, TEST_1)
    print("T1 keyword 'transformer' total_hits", kw.structured_content["total_hits"])
    assert kw_hits, "no keyword hits for 'transformer' (is the topic right?)"

    fz = await call(client, "search_transcript", {"video": TEST_1, "query": "transformer"})
    fz_hits = _check_hits(fz, TEST_1)
    assert fz_hits

    typo = await call(client, "search_transcript", {"video": TEST_1, "query": "tranformer"})
    typo_hits = _check_hits(typo, TEST_1)
    print("T1 fuzzy typo total_hits", typo.structured_content["total_hits"])
    assert typo_hits, "fuzzy search did not tolerate the typo 'tranformer'"

    limited = await call(client, "search_transcript", {"video": TEST_1, "query": "the", "limit": 3})
    assert len(limited.structured_content["hits"]) <= 3
    assert limited.structured_content["total_hits"] >= 3

    none = await call(
        client, "search_transcript", {"video": TEST_1, "query": "zqxjvkwpxx", "mode": "keyword"}
    )
    assert none.is_error is False
    assert none.structured_content["hits"] == []
    assert none.structured_content["total_hits"] == 0

    blank = await call(client, "search_transcript", {"video": TEST_1, "query": "   "})
    assert blank.is_error is True


async def test_13_search_turkish_test2(client):
    # Pick a diacritic-bearing word that really occurs in the transcript.
    all_segs: list[dict] = []
    cur = None
    while True:
        a: dict[str, Any] = {"video": TEST_2, "format": "segments"}
        if cur:
            a["cursor"] = cur
        r = await call(client, "get_transcript", a, "t2-seg-page")
        all_segs.extend(r.structured_content["segments"])
        cur = r.structured_content["next_cursor"]
        if cur is None:
            break
    words: dict[str, int] = {}
    for s in all_segs:
        for w in re.findall(r"[a-zçğıöşü]{5,}", s["text"].lower()):
            if re.search(r"[çğıöşü]", w):
                words[w] = words.get(w, 0) + 1
    assert words, "no diacritic words in the Turkish transcript"
    word = max(words, key=lambda w: words[w])
    plain = word.translate(str.maketrans("çğıöşü", "cgiosu"))
    print("TR word", word, "->", plain, "occurrences", words[word])
    with_d = await call(client, "search_transcript", {"video": TEST_2, "query": word})
    without = await call(client, "search_transcript", {"video": TEST_2, "query": plain})
    h1, h2 = _check_hits(with_d, TEST_2), _check_hits(without, TEST_2)
    assert h1 and h2
    assert with_d.structured_content["total_hits"] == without.structured_content["total_hits"]
    for mode in ("keyword", "fuzzy"):
        r = await call(client, "search_transcript", {"video": TEST_2, "query": plain, "mode": mode})
        assert r.structured_content["total_hits"] >= 1, mode
    # Upper-case dotted/dotless I handling.
    up = await call(client, "search_transcript", {"video": TEST_2, "query": word.upper()})
    print("TR upper-case total_hits", up.structured_content["total_hits"])
    assert up.structured_content["total_hits"] >= 1


# ---- 6. chunks ------------------------------------------------------------------------


async def _all_chunks(client, args: dict, label: str) -> tuple[list[dict], dict]:
    chunks: list[dict] = []
    cursor = None
    last: dict = {}
    for _ in range(200):
        a = dict(args)
        if cursor:
            a["cursor"] = cursor
        res = await call(client, "get_chunks", a, label)
        assert res.is_error is False, res.content
        last = res.structured_content
        chunks.extend(last["chunks"])
        cursor = last["next_cursor"]
        if cursor is None:
            break
    else:
        pytest.fail("chunk paging did not terminate")
    assert last["total_chunks"] == len(chunks)
    return chunks, last


def _check_chunks(chunks: list[dict], video_id: str, duration_hint: float) -> None:
    assert [c["index"] for c in chunks] == list(range(len(chunks)))
    starts = [c["start"] for c in chunks]
    assert starts == sorted(starts)
    for c in chunks:
        assert c["end"] >= c["start"]
        assert c["text"].strip()
        assert_link(c["link"], video_id, c["start"])
    assert chunks[0]["start"] < 10
    assert chunks[-1]["end"] > duration_hint * 0.9


async def test_14_chunks_test1(client):
    all_segs: list[dict] = []
    cur = None
    while True:
        a: dict[str, Any] = {"video": TEST_1, "format": "segments"}
        if cur:
            a["cursor"] = cur
        r = await call(client, "get_transcript", a, "t1-seg-page")
        all_segs.extend(r.structured_content["segments"])
        cur = r.structured_content["next_cursor"]
        if cur is None:
            break
    full = "".join(s["text"] for s in all_segs)
    words_total = len(" ".join(s["text"] for s in all_segs).split())

    auto, meta = await _all_chunks(client, {"video": TEST_1}, "chunks-auto")
    print("T1 auto strategy", meta["strategy_used"], "chunks", len(auto), meta["warnings"])
    assert meta["strategy_used"] == "tokens"  # no API key -> no chapters
    _check_chunks(auto, TEST_1, 3500)

    small, meta2 = await _all_chunks(
        client, {"video": TEST_1, "strategy": "tokens", "max_tokens": 200}, "chunks-tokens-200"
    )
    _check_chunks(small, TEST_1, 3500)
    sizes = [len(c["text"]) for c in small]
    print(
        "T1 tokens=200 chunks",
        len(small),
        "max chars",
        max(sizes),
        "mean",
        sum(sizes) // len(sizes),
    )
    assert max(sizes) <= 200 * 4 * 1.5, f"chunk of {max(sizes)} chars for max_tokens=200"
    chunk_words = sum(len(c["text"].split()) for c in small)
    assert abs(chunk_words - words_total) <= words_total * 0.01, (chunk_words, words_total)
    assert len(full) > 0

    wide, _ = await _all_chunks(
        client, {"video": TEST_1, "strategy": "tokens", "max_tokens": 2000}, "chunks-tokens-2000"
    )
    sizes2 = [len(c["text"]) for c in wide]
    print("T1 tokens=2000 chunks", len(wide), "max chars", max(sizes2))
    assert max(sizes2) <= 2000 * 4 * 1.5

    chap = await call(client, "get_chunks", {"video": TEST_1, "strategy": "chapters"}, "chapters")
    assert chap.is_error is False
    print(
        "T1 chapters request ->",
        chap.structured_content["strategy_used"],
        chap.structured_content["warnings"],
    )
    assert chap.structured_content["strategy_used"] == "tokens"
    assert chap.structured_content["warnings"], "silent fallback from chapters to tokens"

    bad = await call(client, "get_chunks", {"video": TEST_1, "cursor": "garbage"})
    assert bad.is_error is True


async def test_15_chunks_test3(client):
    chunks, meta = await _all_chunks(client, {"video": TEST_3}, "chunks-short")
    assert meta["strategy_used"] == "tokens"
    assert len(chunks) >= 1
    _check_chunks(chunks, TEST_3, 50)
    ov, _ = await _all_chunks(
        client, {"video": TEST_3, "max_tokens": 200, "overlap_s": 5}, "chunks-short-overlap"
    )
    assert [c["start"] for c in ov] == sorted(c["start"] for c in ov)


# ---- 7. status ------------------------------------------------------------------------


async def test_99_status_after(client):
    res = await call(client, "server_status", {}, "status-after")
    s = res.structured_content
    print("cache size before/after", getattr(pytest, "size_before", None), s["cache"]["size_bytes"])
    assert s["cache"]["size_bytes"] > getattr(pytest, "size_before", 0)
    assert s["quota"]["reset_at"]
    assert s["package_version"] and s["mcp_sdk_version"]
