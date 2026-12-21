"""Benchmark of OUR system (youtube-super-mcp) through the real MCP protocol, in memory.

Prints one JSON report on stdout. Parts:
  --part offline   local ASR (say recordings), frames, clips: no YouTube request at all
  --part online    the 3 project videos; fetches each video ONCE into --cache-dir (cold numbers),
                   everything else is measured from that cache (cached numbers)
  --part all       both
  --merge A.json B.json   merge two earlier reports into one (no measurement)

Run with the ASR extra:  uv run --extra asr python scripts/bench/run_bench.py --part offline
Never downloads media from YouTube. YouTube requests: <= 2 per video (track list + transcript)
plus 1 oEmbed request per video for the title when `index_videos` runs.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import math
import re
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Any

from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

VIDEOS = {
    "TEST_1": {"id": "zjkBMFhNj_g", "duration_s": 59 * 60 + 48, "lang": "en"},
    "TEST_2": {"id": "iLAQaJH0Esw", "duration_s": 15 * 60 + 27, "lang": "tr"},
    "TEST_3": {"id": "rnZ_rEMj6ms", "duration_s": 55, "lang": "tr"},
}
LINK_RE = re.compile(r"^https://www\.youtube\.com/watch\?v=([\w-]{11})&t=(\d+)s?$")
TS_RE = re.compile(r"^\[(\d+:)?\d\d:\d\d\]")
SRT_TIME = re.compile(r"^\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}$")
VTT_TIME = re.compile(r"^\d\d:\d\d:\d\d\.\d{3} --> \d\d:\d\d:\d\d\.\d{3}$")

EN_TEXT = (
    "The quick brown fox jumps over the lazy dog near the river bank. "
    "Today we are going to talk about how computers learn from examples. "
    "A neural network is made of many small units that pass numbers to each other. "
    "During training the network sees thousands of pictures and slowly improves its guesses. "
    "When the training is finished we can ask it about a new picture it has never seen before. "
    "The answer is not magic, it is just a lot of careful arithmetic done very quickly. "
    "Thank you for listening and see you in the next video."
)
TR_TEXT = (
    "Merhaba arkadaşlar, bugün sizlere bilgisayarların örneklerden nasıl öğrendiğini anlatacağım. "
    "Yapay sinir ağı birbirine sayı gönderen çok sayıda küçük birimden oluşur. "
    "Eğitim sırasında ağ binlerce resim görür ve tahminlerini yavaş yavaş geliştirir. "
    "Eğitim bittiğinde ona daha önce hiç görmediği yeni bir resmi sorabiliriz. "
    "Cevap bir sihir değildir, sadece çok hızlı yapılan dikkatli bir hesaplamadır. "
    "Dinlediğiniz için teşekkür ederim, bir sonraki videoda görüşmek üzere."
)


# ------------------------------------------------------------------ helpers


def tr_lower(s: str) -> str:
    return unicodedata.normalize("NFC", s).replace("İ", "i").replace("I", "ı").lower()


def words(s: str) -> list[str]:
    return re.findall(r"\w+", tr_lower(s))


def fold(s: str) -> str:
    return s.translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))


def wer(ref: str, hyp: str, ascii_fold: bool = False) -> dict[str, Any]:
    r, h = words(ref), words(hyp)
    if ascii_fold:
        r, h = [fold(w) for w in r], [fold(w) for w in h]
    prev = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        cur = [i]
        for j, hw in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rw != hw)))
        prev = cur
    edits = prev[-1]
    return {
        "ref_words": len(r),
        "hyp_words": len(h),
        "edits": edits,
        "wer": round(edits / max(len(r), 1), 4),
    }


def med(xs: list[float]) -> float:
    return round(statistics.median(xs), 4)


def structured(res: Any) -> dict[str, Any]:
    return res.structured_content or {}


class Bench:
    def __init__(self, cache_dir: str):
        self.deps = build_deps(Settings(cache_dir=cache_dir))
        self.calls = 0

    async def call(self, tool: str, args: dict[str, Any]) -> tuple[Any, float]:
        async with Client(create_server(self.deps)) as c:
            t0 = time.perf_counter()
            res = await c.call_tool(tool, args)
            dt = time.perf_counter() - t0
        self.calls += 1
        return res, dt

    async def timed(self, tool: str, args: dict[str, Any], n: int = 3) -> dict[str, Any]:
        times, last = [], None
        for _ in range(n):
            res, dt = await self.call(tool, args)
            if res.is_error:
                return {"error": "".join(getattr(c, "text", "") for c in res.content)[:300]}
            times.append(dt)
            last = res
        return {
            "median_s": med(times),
            "runs_s": [round(t, 4) for t in times],
            "_res": structured(last),
        }

    async def pages(
        self, tool: str, args: dict[str, Any], key: str
    ) -> tuple[list[Any], list[dict]]:
        items: list[Any] = []
        raw: list[dict] = []
        cursor = None
        for _ in range(300):
            a = dict(args)
            if cursor:
                a["cursor"] = cursor
            res, _ = await self.call(tool, a)
            if res.is_error:
                raise RuntimeError("".join(getattr(c, "text", "") for c in res.content)[:300])
            sc = structured(res)
            raw.append(sc)
            part = sc.get(key)
            if isinstance(part, list):
                items.extend(part)
            elif part:
                items.append(part)
            cursor = sc.get("next_cursor")
            if not cursor:
                break
        return items, raw


def strip(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if k != "_res"}


def link_ok(link: str, vid: str, start: float) -> bool:
    m = LINK_RE.match(link)
    return bool(m and m.group(1) == vid and int(m.group(2)) == math.floor(start))


# ------------------------------------------------------------------ offline


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def duration_of(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return round(float(out.stdout.strip()), 2)


def hf_has(model: str) -> bool:
    return (
        Path.home() / ".cache/huggingface/hub" / f"models--mlx-community--whisper-{model}-mlx"
    ).exists()


async def offline(work: Path, models: list[str]) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    b = Bench(str(work / "cache"))
    out: dict[str, Any] = {}
    # whisper language list
    try:
        from mlx_whisper.tokenizer import LANGUAGES

        out["asr_languages"] = {
            "count": len(LANGUAGES),
            "source": "mlx_whisper.tokenizer.LANGUAGES",
            "has_en_tr": "en" in LANGUAGES and "tr" in LANGUAGES,
        }
    except Exception as exc:  # noqa: BLE001
        out["asr_languages"] = {"error": repr(exc)}

    # recordings
    rec: dict[str, Any] = {}
    for lang, voice, text in (("en", "Samantha", EN_TEXT), ("tr", "Yelda", TR_TEXT)):
        aiff, wav = work / f"{lang}.aiff", work / f"{lang}.wav"
        run(["say", "-v", voice, "-o", str(aiff), text])
        run(["ffmpeg", "-y", "-i", str(aiff), "-ar", "16000", "-ac", "1", str(wav)])
        rec[lang] = {
            "voice": voice,
            "path": str(wav),
            "duration_s": duration_of(wav),
            "ref_words": len(words(text)),
            "text": text,
        }
    out["recordings"] = {
        k: {kk: vv for kk, vv in v.items() if kk != "path"} for k, v in rec.items()
    }

    asr: list[dict[str, Any]] = []
    for model in models:
        for lang in ("en", "tr"):
            ref = EN_TEXT if lang == "en" else TR_TEXT
            existed = hf_has(model)
            res, wall = await b.call(
                "transcribe_local",
                {
                    "path": rec[lang]["path"],
                    "language": lang,
                    "model": model,
                    "format": "text",
                    "timestamps": False,
                },
            )
            if res.is_error:
                asr.append({"model": model, "lang": lang, "error": str(res.content)[:300]})
                continue
            sc = structured(res)
            res2, wall2 = await b.call(
                "transcribe_local",
                {
                    "path": rec[lang]["path"],
                    "language": lang,
                    "model": model,
                    "format": "text",
                    "timestamps": False,
                },
            )
            asr.append(
                {
                    "model": model,
                    "lang": lang,
                    "engine": sc["engine"],
                    "model_in_hf_cache_before_run": existed,
                    "first_run_wall_s": round(wall, 2),
                    "first_run_elapsed_s": sc["elapsed_s"],
                    "includes_model_download": not existed,
                    "cached_rerun_wall_s": round(wall2, 3),
                    "cached_flag": structured(res2)["cached"],
                    "audio_s": rec[lang]["duration_s"],
                    "realtime_factor": round(wall / rec[lang]["duration_s"], 3),
                    "total_segments": sc["total_segments"],
                    "wer": wer(ref, sc["content"]),
                    "wer_ascii_fold": wer(ref, sc["content"], True),
                    "hypothesis": sc["content"],
                }
            )
    # auto-detect language (tiny only)
    for lang in ("en", "tr"):
        res, wall = await b.call(
            "transcribe_local",
            {"path": rec[lang]["path"], "model": models[0], "format": "segments"},
        )
        sc = structured(res)
        asr.append(
            {
                "model": models[0],
                "lang": f"{lang} (auto-detect)",
                "detected": sc.get("meta", {}).get("language"),
                "wall_s": round(wall, 2),
            }
        )
    out["asr"] = asr

    # frames and clips on a generated 60 s lavfi video (3 distinct colour scenes + sine audio)
    vid = work / "gen60.mp4"
    run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1280x720:rate=25:duration=60",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=60",
            "-vf",
            "hue=h=t*6",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(vid),
        ]
    )
    media: dict[str, Any] = {"video_s": duration_of(vid)}
    for label, args in (
        ("extract_frames_interval_10s", {"path": str(vid), "mode": "interval", "interval_s": 10}),
        ("extract_frames_scene_0.3", {"path": str(vid), "mode": "scene", "threshold": 0.3}),
    ):
        res, wall = await b.call("extract_frames", args)
        if res.is_error:
            media[label] = {"error": str(res.content)[:300]}
            continue
        sc = structured(res)
        res2, wall2 = await b.call("extract_frames", args)
        media[label] = {
            "first_s": round(wall, 3),
            "cached_s": round(wall2, 3),
            "frames": len(sc.get("frames", [])),
            "cached_flag": structured(res2).get("cached"),
        }
    clips = [
        {"start": 5, "end": 15, "label": "a"},
        {"start": 20, "end": 35, "label": "b"},
        {"start": 40, "end": 55, "label": "c"},
    ]
    for label, vertical in (
        ("cut_clips_3_horizontal", False),
        ("cut_clips_3_vertical_1080x1920", True),
    ):
        outdir = work / f"clips_{'v' if vertical else 'h'}"
        res, wall = await b.call(
            "cut_clips",
            {
                "path": str(vid),
                "clips": clips,
                "vertical": vertical,
                "output_dir": str(outdir),
                "overwrite": True,
            },
        )
        media[label] = (
            {"error": str(res.content)[:300]}
            if res.is_error
            else {"wall_s": round(wall, 3), "n_files": len(list(outdir.glob("*.mp4")))}
        )
    out["media"] = media
    out["tool_calls_made"] = b.calls
    return out


# ------------------------------------------------------------------ online


def pick_phrases(segs: list[dict[str, Any]], prefer_diacritics: bool) -> list[dict[str, Any]]:
    """5 phrases of 3 words taken from the transcript; each occurs in exactly one segment."""
    norm = [" ".join(words(s["text"])) for s in segs]
    picked: list[dict[str, Any]] = []
    for frac in (0.1, 0.3, 0.5, 0.7, 0.9):
        base = int(frac * len(segs))
        found = None
        for idx in range(base, min(base + 60, len(segs))):
            ws = words(segs[idx]["text"])
            if len(ws) < 5:
                continue
            cands = [ws[i : i + 3] for i in range(0, len(ws) - 2)]
            if prefer_diacritics:
                cands.sort(key=lambda c: 0 if re.search("[çğıöşü]", " ".join(c)) else 1)
            for c in cands:
                ph = " ".join(c)
                if (
                    len(ph) >= 12
                    and sum(ph in n for n in norm) == 1
                    and idx == [i for i, n in enumerate(norm) if ph in n][0]
                ):
                    found = (idx, ph)
                    break
            if found:
                break
        if found:
            picked.append(
                {"segment_id": found[0], "start": segs[found[0]]["start"], "phrase": found[1]}
            )
    return picked


def typo(phrase: str) -> str:
    ws = phrase.split()
    i = max(range(len(ws)), key=lambda k: len(ws[k]))
    w = ws[i]
    mid = len(w) // 2
    ws[i] = w[:mid] + w[mid + 1 :]  # delete one letter from the longest word
    return " ".join(ws)


def validate_srt(body: str, total: int | None = None) -> dict[str, Any]:
    blocks = [x for x in body.strip().split("\n\n") if x.strip()]
    bad = 0
    for i, blk in enumerate(blocks, 1):
        ln = blk.split("\n")
        if len(ln) < 3 or ln[0] != str(i) or not SRT_TIME.match(ln[1]):
            bad += 1
    return {
        "blocks": len(blocks),
        "bad_blocks": bad,
        "count_matches_segments": total is None or total == len(blocks),
    }


def validate_vtt(body: str, total: int | None = None) -> dict[str, Any]:
    cues = [ln for ln in body.split("\n") if "-->" in ln]
    return {
        "starts_with_WEBVTT": body.startswith("WEBVTT"),
        "cues": len(cues),
        "bad_cue_times": sum(not VTT_TIME.match(c) for c in cues),
        "count_matches_segments": total is None or total == len(cues),
    }


async def online(cache_dir: str, out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    b = Bench(cache_dir)
    res: dict[str, Any] = {"cache_dir": cache_dir, "videos": {}}
    st, _ = await b.call("server_status", {})
    status_before = structured(st)
    youtube_requests = 0
    ids = [v["id"] for v in VIDEOS.values()]
    link_checks = {"checked": 0, "bad": 0, "bad_examples": []}

    def chk(link: str, vid: str, start: float) -> None:
        link_checks["checked"] += 1
        if not link_ok(link, vid, start):
            link_checks["bad"] += 1
            if len(link_checks["bad_examples"]) < 5:
                link_checks["bad_examples"].append({"link": link, "start": start})

    blocked = False
    for n, (name, v) in enumerate(VIDEOS.items()):
        vid = v["id"]
        r: dict[str, Any] = {"expected_duration_s": v["duration_s"], "expected_lang": v["lang"]}
        res["videos"][name] = r
        if blocked:
            r["not_measured"] = "IP blocked on an earlier video"
            continue
        if n:
            await asyncio.sleep(5)
        # ---- cold
        lg, dt = await b.call("list_transcript_languages", {"video": vid})
        if lg.is_error:
            r["cold_list_error"] = "".join(getattr(c, "text", "") for c in lg.content)[-300:]
            blocked = True
            continue
        lgs = structured(lg)
        r["cold_list_transcript_languages"] = {
            "wall_s": round(dt, 3),
            "cached_flag": lgs.get("cached"),
        }
        youtube_requests += 0 if lgs.get("cached") else 1
        r["languages"] = {
            "tracks": [
                {k: t[k] for k in ("language", "name", "kind", "translatable")}
                for t in lgs["tracks"]
            ],
            "n_tracks": len(lgs["tracks"]),
            "n_translation_targets": len(lgs.get("translation_targets", [])),
            "translation_targets_sample": lgs.get("translation_targets", [])[:8],
        }
        await asyncio.sleep(5)
        tr, dt = await b.call("get_transcript", {"video": vid, "format": "segments"})
        if tr.is_error:
            r["cold_get_transcript_error"] = "".join(getattr(c, "text", "") for c in tr.content)[
                -300:
            ]
            blocked = True
            continue
        first = structured(tr)
        youtube_requests += 0 if first.get("cached") else 1
        r["cold_get_transcript"] = {
            "wall_s": round(dt, 3),
            "cached_flag": first.get("cached"),
            "total_segments": first["total_segments"],
        }

        # ---- all segments (cached paging)
        segs, _ = await b.pages("get_transcript", {"video": vid, "format": "segments"}, "segments")
        total = len(segs)
        last_end = max(s["end"] for s in segs)
        gaps = [
            round(b2["start"] - a["end"], 2)
            for a, b2 in zip(segs, segs[1:], strict=False)
            if b2["start"] - a["end"] > 5
        ]
        r["completeness"] = {
            "segments": total,
            "ids_contiguous": [s["id"] for s in segs] == list(range(total)),
            "first_start_s": segs[0]["start"],
            "last_end_s": round(last_end, 2),
            "video_duration_s": v["duration_s"],
            "coverage_last_end_over_duration": round(last_end / v["duration_s"], 4),
            "gaps_over_5s": len(gaps),
            "max_gap_s": max(gaps) if gaps else 0,
            "starts_sorted": [s["start"] for s in segs] == sorted(s["start"] for s in segs),
            "meta": first.get("meta"),
        }

        # ---- cached speed
        sp: dict[str, Any] = {}
        for label, args in (
            ("get_transcript_text_first_page", {"video": vid}),
            ("get_transcript_segments_first_page", {"video": vid, "format": "segments"}),
            ("get_transcript_srt_first_page", {"video": vid, "format": "srt"}),
        ):
            sp[label] = strip(await b.timed("get_transcript", args))
        # search phrases
        phrases = pick_phrases(segs, v["lang"] == "tr")
        kw = phrases[0]["phrase"].split()[0] if phrases else "the"
        sp["search_transcript_keyword"] = strip(
            await b.timed(
                "search_transcript",
                {"video": vid, "query": phrases[0]["phrase"] if phrases else kw, "mode": "keyword"},
            )
        )
        sp["search_transcript_fuzzy"] = strip(
            await b.timed(
                "search_transcript",
                {"video": vid, "query": typo(phrases[0]["phrase"]) if phrases else kw},
            )
        )
        ch = await b.timed("get_chunks", {"video": vid, "strategy": "auto"})
        sp["get_chunks_auto"] = strip(ch)
        sp["get_moment_signals"] = strip(await b.timed("get_moment_signals", {"video": vid}))
        r["speed_cached"] = sp
        ex_path = out_dir / f"{vid}.srt"
        ex = await b.timed(
            "export_subtitles",
            {"video": vid, "format": "srt", "output_path": str(ex_path), "overwrite": True},
        )
        r["speed_cached"]["export_subtitles_srt_file"] = strip(ex)
        r["export_result"] = {
            k: (ex.get("_res") or {}).get(k) for k in ("path", "is_complete", "next_id", "last_id")
        }

        # ---- search accuracy
        sa: dict[str, Any] = {"phrases": [], "mode_fuzzy": {}, "mode_keyword": {}}
        variants = ["exact", "one_typo"] + (["no_diacritics"] if v["lang"] == "tr" else [])
        score = {
            (m, var): [0, 0, []] for m in ("fuzzy", "keyword") for var in variants
        }  # top3,top1,n
        for p in phrases:
            sa["phrases"].append(p)
            for var in variants:
                q = (
                    p["phrase"]
                    if var == "exact"
                    else typo(p["phrase"])
                    if var == "one_typo"
                    else fold(p["phrase"])
                )
                if var == "no_diacritics" and q == p["phrase"]:
                    continue
                for m in ("fuzzy", "keyword"):
                    s, _ = await b.call(
                        "search_transcript",
                        {"video": vid, "query": q, "mode": m, "limit": 3, "context": 0},
                    )
                    hits = structured(s).get("hits", [])
                    for h in hits:
                        chk(h["link"], vid, h["start"])
                    starts = [h["start"] for h in hits[:3]]
                    sc_ = score[(m, var)]
                    sc_[2].append(1)
                    sc_[0] += p["start"] in starts
                    sc_[1] += bool(starts) and starts[0] == p["start"]
        for (m, var), (t3, t1, n_) in score.items():
            sa[f"mode_{m}"][var] = {
                "queries": len(n_),
                "top3": t3,
                "top1": t1,
                "precision_at_3": round(t3 / len(n_), 3) if n_ else None,
            }
        r["search_accuracy"] = sa

        # ---- output quality
        q: dict[str, Any] = {}
        text_pages, _ = await b.pages("get_transcript", {"video": vid}, "content")
        lines = [ln for page in text_pages for ln in page.split("\n") if ln.strip()]
        q["text_lines"] = len(lines)
        q["text_lines_with_timestamp"] = sum(bool(TS_RE.match(ln)) for ln in lines)
        q["text_pages"] = len(text_pages)
        q["text_max_page_chars"] = max(len(p) for p in text_pages)
        srt_pages, _ = await b.pages("get_transcript", {"video": vid, "format": "srt"}, "content")
        q["srt_get_transcript"] = validate_srt("\n\n".join(p.strip() for p in srt_pages), total)
        vtt_pages, _ = await b.pages("get_transcript", {"video": vid, "format": "vtt"}, "content")
        q["vtt_get_transcript"] = validate_vtt("\n".join(vtt_pages), total)
        if ex_path.exists():
            q["srt_export_file"] = {
                **validate_srt(ex_path.read_text(encoding="utf-8"), total),
                "bytes": ex_path.stat().st_size,
            }
        # chunks
        cq: dict[str, Any] = {}
        for mt in (500, 2000, 8000):
            chunks, raws = await b.pages(
                "get_chunks", {"video": vid, "strategy": "auto", "max_tokens": mt}, "chunks"
            )
            est = [math.ceil(len(c["text"]) / 4) for c in chunks]
            for c in chunks:
                chk(c["link"], vid, c["start"])
            cq[f"max_tokens_{mt}"] = {
                "chunks": len(chunks),
                "max_est_tokens": max(est),
                "median_est_tokens": med(est),
                "all_within_limit": max(est) <= mt,
                "pages": len(raws),
                "strategy_used": raws[0]["strategy_used"],
                "warnings": raws[0]["warnings"],
            }
        q["chunks"] = cq
        q["chapters_available_without_key"] = bool(
            cq["max_tokens_2000"]["strategy_used"] == "chapters"
        )
        ms, _ = await b.call("get_moment_signals", {"video": vid})
        msc = structured(ms)
        for w in msc.get("top", []):
            chk(w["link"], vid, w["start"])
        q["moment_signals"] = {
            "top": len(msc.get("top", [])),
            "warnings": msc.get("warnings"),
            "all_have_link": all(w.get("link") for w in msc.get("top", [])),
        }
        r["output_quality"] = q

    # ---- library
    lib: dict[str, Any] = {}
    if not blocked:
        t, dt = await b.call("index_videos", {"videos": ids, "prefer": "auto"})
        isc = structured(t)
        lib["index_videos_3"] = {
            "wall_s": round(dt, 3),
            "note": (
                "transcripts from cache; titles via oEmbed "
                "(3 network requests, not transcript endpoint); n=1"
            ),
            "indexed": len(isc.get("indexed", [])),
            "failed": isc.get("failed"),
        }
        youtube_requests += 3
        noop = await b.timed("index_videos", {"videos": ids, "prefer": "auto"})
        lib["index_videos_noop_rerun"] = strip(noop)
        sl = {}
        for qy in ("transformer", "yapay zeka", '"neural network"'):
            tm = await b.timed("search_library", {"query": qy, "limit": 10})
            sc_ = tm.get("_res", {})
            sl[qy] = {**strip(tm), "hits": len(sc_.get("hits", []))}
            for h in sc_.get("hits", []):
                if h.get("link"):
                    link_checks["checked"] += 1
                    m = LINK_RE.match(h["link"])
                    if not (m and "start" in h and int(m.group(2)) == math.floor(h["start"])):
                        link_checks["bad"] += 1 if "start" in h else 0
        lib["search_library"] = sl
    res["library"] = lib
    res["link_check_floor_start"] = link_checks
    st2, _ = await b.call("server_status", {})
    s2 = structured(st2)
    res["cost"] = {
        "youtube_data_api_units_used": {k: v["used"] for k, v in s2["quota"]["usage"].items()},
        "api_key_present": s2["settings"]["api_key_present"],
        "usd": 0,
        "server_side_llm_calls": 0,
        "youtube_requests_made_by_this_run_estimate": youtube_requests,
        "cache_size_bytes_before": status_before["cache"]["size_bytes"],
        "cache_size_bytes_after": s2["cache"]["size_bytes"],
    }
    res["ip_blocked_during_run"] = blocked
    return res


# ------------------------------------------------------------------ main


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=["offline", "online", "all"], default="all")
    ap.add_argument("--work-dir", default=str(Path(tempfile.gettempdir()) / "ytsm-bench-work"))
    ap.add_argument("--cache-dir", default=str(Path(tempfile.gettempdir()) / "ytsm-bench-cache"))
    ap.add_argument("--models", default="tiny,base,small")
    ap.add_argument("--merge", nargs="*")
    a = ap.parse_args()
    if a.merge:
        merged: dict[str, Any] = {}
        for p in a.merge:
            merged.update(json.loads(Path(p).read_text(encoding="utf-8")))
        print(json.dumps(merged, ensure_ascii=False, indent=2))
        return
    report: dict[str, Any] = {
        "date": datetime.date.today().isoformat(),
        "python": sys.version.split()[0],
    }
    work = Path(a.work_dir)
    if a.part in ("offline", "all"):
        report["offline"] = asyncio.run(offline(work / "offline", a.models.split(",")))
    if a.part in ("online", "all"):
        report["online"] = asyncio.run(online(a.cache_dir, work / "online"))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
