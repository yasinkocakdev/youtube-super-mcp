"""Phase 4 end-to-end checks through the real MCP protocol (`pytest -m live`).

Everything goes through `client.call_tool` on an in-memory client (one fresh client per call).
One module-scoped `deps` (shared cache) keeps the YouTube request count low. Tests are numbered so
the order is stable: each video is fetched from YouTube at most once per file. Wall times are
appended as JSON lines to the file named by E2E_TIMINGS_FILE (if set) for the report.
No media is ever downloaded from YouTube; local media is generated with `say` and ffmpeg.
"""

import difflib
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

pytestmark = pytest.mark.live

TEST_1 = "zjkBMFhNj_g"  # en auto, 59:48
TEST_2 = "iLAQaJH0Esw"  # tr auto, 15:27
TEST_3 = "rnZ_rEMj6ms"  # tr auto, Shorts, 55 s
LINK_RE = re.compile(r"^https://www\.youtube\.com/watch\?v=([\w-]{11})&t=(\d+)s?$")
SECRET_RE = re.compile(
    r"AIza[0-9A-Za-z_-]{30,}|sk-[A-Za-z0-9]{20,}|ya29\.[0-9A-Za-z_-]{20,}|GOCSPX-[0-9A-Za-z_-]+"
    r"|1//[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY|Bearer [A-Za-z0-9._-]{20,}"
)
HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


@pytest.fixture(scope="module")
def deps(tmp_path_factory):
    return build_deps(Settings(cache_dir=str(tmp_path_factory.mktemp("p4-cache"))))


@pytest.fixture(scope="module")
def media_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("p4-media")


def _record(label: str, tool: str, video: str, seconds: float, cached: Any, ok: bool) -> None:
    path = os.environ.get("E2E_TIMINGS_FILE")
    if path:
        row = {"label": label, "tool": tool, "video": video, "s": round(seconds, 3)}
        row.update({"cached": cached, "ok": ok})
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")


async def call(deps, tool: str, args: dict, label: str = ""):
    t0 = time.perf_counter()
    async with Client(create_server(deps)) as client:
        res = await client.call_tool(tool, args)
    dt = time.perf_counter() - t0
    sc = res.structured_content or {}
    vid = str(args.get("video") or args.get("path") or args.get("videos") or "")
    _record(label or tool, tool, vid, dt, sc.get("cached"), not res.is_error)
    return res


def error_of(res) -> dict:
    assert res.is_error is True, "expected an error result"
    text = "".join(getattr(c, "text", "") for c in res.content)
    match = re.search(r"\{[^{}]*\"code\"[^{}]*\}\s*$", text)
    assert match, f"no JSON error object in: {text[:300]}"
    return json.loads(match.group(0))


def is_ip_blocked(res) -> bool:
    if not res.is_error:
        return False
    return "IP_BLOCKED" in "".join(getattr(c, "text", "") for c in res.content)


def assert_link(link: str, video_id: str, start: float) -> None:
    m = LINK_RE.match(link)
    assert m, f"bad link {link}"
    assert m.group(1) == video_id
    assert int(m.group(2)) == int(start), f"{link} vs start {start}"


def norm(text: str) -> str:
    text = text.lower().replace("ı", "i")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", text)


# ---- a. export_subtitles round trip ---------------------------------------------------


async def _all_segments(deps, video: str) -> list[dict]:
    segs: list[dict] = []
    cursor = None
    while True:
        args: dict = {"video": video, "format": "segments", "prefer": "any"}
        if cursor:
            args["cursor"] = cursor
        res = await call(deps, "get_transcript", args, "segments-cold")
        if is_ip_blocked(res):
            pytest.skip("IP_BLOCKED by YouTube")
        assert res.is_error is False, res.content
        s = res.structured_content
        segs.extend(s["segments"])
        cursor = s["next_cursor"]
        if not cursor:
            return segs


@pytest.mark.parametrize("fmt", ["srt", "vtt"])
async def test_a_export_round_trip(deps, tmp_path, fmt):
    segs = await _all_segments(deps, TEST_3)
    assert [s["id"] for s in segs] == list(range(len(segs)))
    assert len(segs) >= 4
    tr = [{"id": s["id"], "text": s["text"].upper()} for s in segs]
    half = len(tr) // 2
    two = tmp_path / f"two-batch.{fmt}"
    one = tmp_path / f"one-shot.{fmt}"
    common = {"video": TEST_3, "prefer": "any", "format": fmt}

    r1 = await call(
        deps,
        "export_subtitles",
        {**common, "translations": tr[:half], "output_path": str(two)},
        "export-b1",
    )
    assert r1.is_error is False, r1.content
    s1 = r1.structured_content
    assert (s1["first_id"], s1["last_id"], s1["next_id"], s1["is_complete"]) == (
        0,
        half - 1,
        half,
        False,
    )
    r2 = await call(
        deps,
        "export_subtitles",
        {**common, "translations": tr[half:], "output_path": str(two), "append": True},
        "export-b2",
    )
    assert r2.is_error is False, r2.content
    s2 = r2.structured_content
    assert s2["next_id"] is None and s2["is_complete"] is True
    assert s2["last_id"] == len(segs) - 1

    r3 = await call(
        deps,
        "export_subtitles",
        {**common, "translations": tr, "output_path": str(one)},
        "export-oneshot",
    )
    assert r3.is_error is False, r3.content
    assert two.read_bytes() == one.read_bytes(), "two-batch file differs from one-shot export"
    body = two.read_text(encoding="utf-8")
    if fmt == "vtt":
        assert body.startswith("WEBVTT")
    cues = re.findall(r"\d\d:\d\d:\d\d[.,]\d{3} --> ", body)
    assert len(cues) == len(segs)
    assert segs[0]["text"].upper() in body

    # appending again from the wrong id must be refused
    bad = await call(
        deps,
        "export_subtitles",
        {**common, "translations": tr[:2], "output_path": str(two), "append": True},
        "export-bad-append",
    )
    assert error_of(bad)["code"] == "INVALID_ARGUMENT"


async def test_a_export_gap_in_ids(deps, tmp_path):
    res = await call(
        deps,
        "export_subtitles",
        {
            "video": TEST_3,
            "prefer": "any",
            "translations": [
                {"id": 0, "text": "a"},
                {"id": 1, "text": "b"},
                {"id": 3, "text": "d"},
            ],
        },
        "export-gap",
    )
    err = error_of(res)
    assert err["code"] == "INVALID_ARGUMENT" and err["hint"]


async def test_a_export_inline_and_bad_extension(deps, tmp_path):
    res = await call(deps, "export_subtitles", {"video": TEST_3, "prefer": "any"}, "export-inline")
    assert res.is_error is False
    assert res.structured_content["content"].startswith("1\n")
    bad = await call(
        deps,
        "export_subtitles",
        {"video": TEST_3, "prefer": "any", "output_path": str(tmp_path / "x.txt")},
        "export-bad-ext",
    )
    assert error_of(bad)["code"] == "INVALID_ARGUMENT"


# ---- b. library -----------------------------------------------------------------------


async def test_b1_index_three_videos(deps):
    args = {"videos": [TEST_1, TEST_2, TEST_3], "prefer": "any"}
    res = await call(deps, "index_videos", args, "index-cold")
    assert res.is_error is False, res.content
    r = res.structured_content
    print(
        "INDEX_RESULT",
        {k: (v if k != "indexed" else [i["video_id"] for i in v]) for k, v in r.items()},
    )
    if r["pending"] and any("IP_BLOCKED" in f.get("code", "") for f in r["failed"]):
        pytest.skip("IP_BLOCKED while indexing")
    assert sorted(i["video_id"] for i in r["indexed"]) == sorted([TEST_1, TEST_2, TEST_3]), r
    assert r["failed"] == [] and r["pending"] == []
    assert r["library_size"] == 3
    again = await call(deps, "index_videos", args, "index-skip")
    a = again.structured_content
    assert a["indexed"] == [] and sorted(a["skipped_already_indexed"]) == sorted(
        [TEST_1, TEST_2, TEST_3]
    )


async def test_b2_search_english(deps):
    res = await call(deps, "search_library", {"query": "transformer"}, "search-en")
    assert res.is_error is False
    s = res.structured_content
    assert s["hits"], "no hits for 'transformer'"
    for h in s["hits"]:
        assert_link(h["link"], h["video_id"], h["start"])
    assert any(h["video_id"] == TEST_1 for h in s["hits"])


async def test_b3_search_turkish_diacritics(deps):
    # pick a Turkish word with a diacritic from TEST_2 itself so the test needs no guessing
    page = await call(
        deps, "get_transcript", {"video": TEST_2, "prefer": "any", "timestamps": False}, "tr-text"
    )
    text = page.structured_content["content"]
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ]{5,}", text)
    word = next((w for w in words if re.search(r"[çğıöşü]", w)), None)
    assert word, "no Turkish word with a diacritic found"
    plain = norm(word).strip()
    r1 = await call(deps, "search_library", {"query": word, "video_ids": [TEST_2]}, "search-tr")
    r2 = await call(deps, "search_library", {"query": plain, "video_ids": [TEST_2]}, "search-tr2")
    print(
        "TR_WORD",
        word,
        "->",
        plain,
        len(r1.structured_content["hits"]),
        len(r2.structured_content["hits"]),
    )
    assert r1.structured_content["hits"], word
    assert [h["start"] for h in r1.structured_content["hits"]] == [
        h["start"] for h in r2.structured_content["hits"]
    ]
    for h in r1.structured_content["hits"]:
        assert_link(h["link"], h["video_id"], h["start"])


async def test_b4_empty_query_lists_library(deps):
    res = await call(deps, "search_library", {}, "search-empty")
    s = res.structured_content
    assert s["hits"] == [] and s["library_size"] == 3
    assert sorted(v["video_id"] for v in s["library"]) == sorted([TEST_1, TEST_2, TEST_3])
    assert all(v["title"] for v in s["library"])


@pytest.mark.parametrize(
    "query",
    [
        '"',
        "NEAR(",
        "*",
        "-",
        '"unbalanced',
        "a OR",
        "transformer AND",
        "'; DROP TABLE x;--",
        "NEAR(a b)",
        "(((",
        "col:val",
        "^x",
        "\\",
        "",
        "   ",
        "çalış*",
        '"transformer"',
    ],
)
async def test_b5_hostile_queries(deps, query):
    res = await call(deps, "search_library", {"query": query}, "search-hostile")
    text = "".join(getattr(c, "text", "") for c in res.content)
    assert res.is_error is False, f"{query!r}: {text[:300]}"
    for h in res.structured_content["hits"]:
        assert_link(h["link"], h["video_id"], h["start"])


async def test_b6_search_limits_and_filters(deps):
    res = await call(deps, "search_library", {"query": "the", "limit": 2, "per_video": 1}, "s-lim")
    s = res.structured_content
    assert len(s["hits"]) <= 2
    assert len({h["video_id"] for h in s["hits"]}) == len(s["hits"])
    bad = await call(deps, "search_library", {"query": "x", "limit": 0}, "s-lim0")
    print("LIMIT0", bad.is_error)


# ---- c. moment signals ----------------------------------------------------------------


@pytest.mark.parametrize("vid", [TEST_1, TEST_2])
async def test_c_moment_signals(deps, vid):
    args = {"video": vid, "prefer": "any", "top": 12, "min_gap_s": 90}
    res = await call(deps, "get_moment_signals", args, "moments")
    assert res.is_error is False, res.content
    s = res.structured_content
    top = s["top"]
    assert 0 < len(top) <= 12
    scores = [t["score"] for t in top]
    assert scores == sorted(scores, reverse=True)
    starts = sorted(t["start"] for t in top)
    assert all(b - a >= 90 for a, b in zip(starts, starts[1:], strict=False)), starts
    for t in top:
        assert_link(t["link"], vid, t["start"])
        assert t["end"] > t["start"] and t["text"]
    assert s["weights"] and all(isinstance(v, int | float) for v in s["weights"].values())
    joined = " ".join(s["warnings"])
    assert "API key" in joined or "YOUTUBE_API_KEY" in joined, s["warnings"]
    again = await call(deps, "get_moment_signals", args, "moments-cached")
    assert again.structured_content["top"] == top


# ---- d. transcribe_local --------------------------------------------------------------

SPEECH_TR = (
    "Merhaba, bu yerel konuşma tanıma için kısa bir deneme. Bugün hava çok güzel ve güneşli."
)
SPEECH_EN = "Hello, this is a short test of local transcription. The weather today is sunny."


def _voice() -> tuple[str, str, str]:
    out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout
    if re.search(r"^Yelda\b.*\btr_TR\b", out, re.M):
        return "Yelda", "tr", SPEECH_TR
    return "", "en", SPEECH_EN


@pytest.mark.skipif(
    shutil.which("say") is None or not HAS_FFMPEG, reason="needs macOS say and ffmpeg"
)
async def test_d_transcribe_local(deps, media_dir):
    voice, lang, spoken = _voice()
    aiff, m4a = media_dir / "speech.aiff", media_dir / "speech.m4a"
    cmd = ["say", "-o", str(aiff)] + (["-v", voice] if voice else []) + [spoken]
    subprocess.run(cmd, check=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff), "-c:a", "aac", str(m4a)], check=True
    )
    for model in ("tiny", "base"):
        args = {
            "path": str(m4a),
            "model": model,
            "language": lang,
            "format": "text",
            "timestamps": False,
        }
        t0 = time.perf_counter()
        res = await call(deps, "transcribe_local", args, f"asr-{model}-cold")
        cold = time.perf_counter() - t0
        assert res.is_error is False, res.content
        out = res.structured_content
        assert out["cached"] is False and out["content"].strip()
        want, got = norm(spoken).split(), norm(out["content"]).split()
        overlap = sum(1 for w in want if w in got) / len(want)
        ratio = difflib.SequenceMatcher(None, " ".join(want), " ".join(got)).ratio()
        print(
            f"ASR model={model} lang={lang} voice={voice or 'default'} engine={out['engine']} "
            f"cold={cold:.1f}s overlap={overlap:.0%} similarity={ratio:.0%}\n"
            f"  spoken:     {spoken}\n  recognised: {out['content'].strip()}"
        )
        again = await call(deps, "transcribe_local", args, f"asr-{model}-cached")
        assert again.structured_content["cached"] is True
        assert again.structured_content["elapsed_s"] < 1.0
        assert overlap >= 0.5, f"{model}: only {overlap:.0%} of the spoken words recognised"


# ---- e. frames and clips --------------------------------------------------------------


@pytest.fixture(scope="module")
def test_video(media_dir):
    if not HAS_FFMPEG:
        pytest.skip("ffmpeg/ffprobe missing")
    path = media_dir / "gen.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=25",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100",
            "-t",
            "20",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
    )
    return path


def _probe(path: str) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    data = json.loads(out)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return {
        "w": video["width"],
        "h": video["height"],
        "dur": float(data["format"]["duration"]),
        "audio": any(s["codec_type"] == "audio" for s in data["streams"]),
    }


async def test_e1_extract_frames_interval(deps, test_video):
    args = {"path": str(test_video), "mode": "interval", "interval_s": 5, "include_images": 2}
    res = await call(deps, "extract_frames", args, "frames-cold")
    assert res.is_error is False, res.content
    kinds = [c.type for c in res.content]
    print("FRAME_CONTENT_TYPES", kinds)
    assert kinds.count("image") == 2 and kinds[0] == "text"
    s = res.structured_content
    assert 3 <= len(s["frames"]) <= 5, [f["time_s"] for f in s["frames"]]
    assert abs(s["duration_s"] - 20) < 1
    assert all(Path(f["path"]).is_file() for f in s["frames"])
    assert s["cached"] is False
    again = await call(deps, "extract_frames", args, "frames-cached")
    assert again.structured_content["cached"] is True


async def test_e2_extract_frames_ocr(deps, test_video):
    res = await call(
        deps,
        "extract_frames",
        {"path": str(test_video), "mode": "interval", "interval_s": 10, "ocr": True},
        "frames-ocr",
    )
    print(
        "OCR_RESULT",
        res.is_error,
        [f.get("ocr_text") for f in (res.structured_content or {}).get("frames", [])][:3],
    )
    if res.is_error:
        assert error_of(res)["code"] == "DEPENDENCY_MISSING"


async def test_e3_cut_clips(deps, test_video, media_dir):
    out = media_dir / "clips"
    clips = [{"start": 2, "end": 8, "label": "plain"}, {"start": 10, "end": 16, "label": "tall"}]
    # one call per orientation: vertical applies to the whole call
    r1 = await call(
        deps,
        "cut_clips",
        {"path": str(test_video), "clips": clips[:1], "output_dir": str(out)},
        "clips-plain",
    )
    assert r1.is_error is False, r1.content
    p1 = r1.structured_content["clips"][0]
    pr1 = _probe(p1["path"])
    print("CLIP_PLAIN", p1["size_bytes"], pr1)
    assert abs(pr1["dur"] - 6) < 0.5 and pr1["audio"]
    r2 = await call(
        deps,
        "cut_clips",
        {"path": str(test_video), "clips": clips[1:], "vertical": True, "output_dir": str(out)},
        "clips-vertical",
    )
    assert r2.is_error is False, r2.content
    pr2 = _probe(r2.structured_content["clips"][0]["path"])
    print("CLIP_VERTICAL", pr2)
    assert (pr2["w"], pr2["h"]) == (1080, 1920) and abs(pr2["dur"] - 6) < 0.5
    # refusing to overwrite
    r3 = await call(
        deps,
        "cut_clips",
        {"path": str(test_video), "clips": clips[:1], "output_dir": str(out)},
        "clips-exists",
    )
    print("CLIP_OVERWRITE_BEHAVIOUR", r3.is_error)
    # invalid ranges
    r4 = await call(
        deps,
        "cut_clips",
        {"path": str(test_video), "clips": [{"start": 15, "end": 40, "label": "past-end"}]},
        "clips-bad",
    )
    assert error_of(r4)["code"] == "INVALID_ARGUMENT"


async def test_e4_subtitles_need_libass(deps, test_video, tmp_path):
    srt = tmp_path / "s.srt"
    srt.write_text("1\n00:00:02,000 --> 00:00:05,000\nhello\n", encoding="utf-8")
    filters = subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True
    ).stdout
    has_subs = re.search(r"\bsubtitles\b", filters) is not None
    res = await call(
        deps,
        "cut_clips",
        {
            "path": str(test_video),
            "clips": [{"start": 1, "end": 6, "label": "sub"}],
            "subtitles_path": str(srt),
            "output_dir": str(tmp_path / "subclips"),
        },
        "clips-subs",
    )
    if has_subs:
        assert res.is_error is False
    else:
        err = error_of(res)
        assert err["code"] == "DEPENDENCY_MISSING" and err["hint"]


async def test_e5_urls_refused(deps):
    url = "https://www.youtube.com/watch?v=" + TEST_3
    r1 = await call(
        deps,
        "cut_clips",
        {"path": url, "clips": [{"start": 0, "end": 5, "label": "x"}]},
        "clips-url",
    )
    assert r1.is_error is True
    for tool, extra in (("extract_frames", {}), ("transcribe_local", {})):
        r = await call(deps, tool, {"path": url, **extra}, f"{tool}-url")
        assert r.is_error is True
        print("URL_REFUSED", tool, error_of(r)["code"])


# ---- f. key-gated tools ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("get_channel_info", {"channel": "@Google"}),
        ("list_videos", {"source": "playlist", "ref": "PLbpi6ZahtOH6Ar_3GPy3workZm5uDY8Zd"}),
        ("list_videos", {"source": "search", "ref": "python"}),
        ("get_comments", {"video": TEST_3}),
        ("get_trending", {}),
        ("track_stats", {"mode": "snapshot", "videos": [TEST_3]}),
    ],
    ids=["channel", "list-playlist", "list-search", "comments", "trending", "snapshot"],
)
async def test_f_key_gated(deps, tool, args):
    res = await call(deps, tool, args, "keygated")
    err = error_of(res)
    assert err["code"] == "API_KEY_MISSING", err
    assert err["message"] and "YOUTUBE_API_KEY" in err["hint"]


async def test_f_track_stats_history_offline(deps):
    res = await call(deps, "track_stats", {"mode": "history", "videos": [TEST_3]}, "history")
    assert res.is_error is False, res.content
    s = res.structured_content
    assert s["no_data"] == [TEST_3] and s["videos"] == []
    bad = await call(
        deps,
        "track_stats",
        {"mode": "history", "videos": [TEST_3], "since": "not-a-date"},
        "history-bad-since",
    )
    assert error_of(bad)["code"] == "INVALID_ARGUMENT"


# ---- g. surface -----------------------------------------------------------------------


async def test_g1_list_tools():
    async with Client(create_server(build_deps(Settings(cache_dir="/tmp/p4-surface")))) as c:
        tools = (await c.list_tools()).tools
    names = sorted(t.name for t in tools)
    print("TOOL_COUNT", len(names))
    print("TOOL_NAMES", names)
    assert len(names) == len(set(names))
    for t in tools:
        assert t.description and len(t.description) > 40, t.name
        assert t.input_schema, t.name
        assert not SECRET_RE.search(t.description), t.name
        assert not SECRET_RE.search(json.dumps(t.input_schema)), t.name
    for expected in (
        "export_subtitles",
        "index_videos",
        "search_library",
        "get_moment_signals",
        "transcribe_local",
        "extract_frames",
        "cut_clips",
        "track_stats",
        "get_channel_info",
        "list_videos",
        "get_comments",
        "get_trending",
    ):
        assert expected in names


async def test_g2_prompts_render(deps):
    async with Client(create_server(deps)) as c:
        prompts = (await c.list_prompts()).prompts
        names = sorted(p.name for p in prompts)
        print("PROMPT_COUNT", len(names), names)
        assert len(names) == 13
        for p in prompts:
            assert p.description and not SECRET_RE.search(p.description)
            args = {}
            for a in p.arguments or []:
                if a.required:
                    args[a.name] = {
                        "video": TEST_3,
                        "target_language": "English",
                        "question": "What is this about?",
                    }.get(a.name, "x")
            got = await c.get_prompt(p.name, args)
            text = "\n".join(getattr(m.content, "text", "") for m in got.messages)
            assert len(text) > 100, p.name
            assert "{" + "video" + "}" not in text and "{language_rule}" not in text, p.name
            assert not SECRET_RE.search(text), p.name
            if "video" in args:
                assert TEST_3 in text, p.name
