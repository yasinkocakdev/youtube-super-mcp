# Benchmark (Phase 5)

Date: 2026-12-17. Machine: Apple Silicon Mac, Python 3.13, no YouTube API key, no OAuth.
Raw numbers: [`benchmark-data/ours-2026-12-17.json`](benchmark-data/ours-2026-12-17.json)
(script: `scripts/bench/run_bench.py`). Competitor research: [`research/benchmark-raw.md`](research/benchmark-raw.md).

## What was compared, and what was not

| system | how it was measured |
|---|---|
| **youtube-super-mcp (ours)** | Through the real MCP protocol (in-memory client), on the 3 project videos plus local test media. |
| **B1: `youtube-transcript-api` CLI 1.2.6** (free, MIT) | Run on the same 3 videos with `uvx`, timed with `time`. |
| **B2: `yt-dlp --list-subs`** (free) | Listing only, TEST_2, `--skip-download`. No media or caption files fetched. |
| Hosted competitors (Supadata, Arcmira, TubeAlfred, transcribe-so, sum.video, ...) | **Not run.** All need an account, OAuth or a paid key. Their numbers below come from their own pricing pages and docs (`[docs]`), not from our measurement. |

Test videos: TEST_1 `zjkBMFhNj_g` (59:48, English, auto captions), TEST_2 `iLAQaJH0Esw`
(15:27, Turkish, auto captions), TEST_3 `rnZ_rEMj6ms` (55 s Shorts, Turkish, auto captions).
None has hand-written captions.

Sample sizes are small: cold network numbers are n=1, cached numbers n=3 (median), ASR n=1 per model.
Treat them as orders of magnitude, not as precise rankings.

## 1. Accuracy

| check | ours | B1 CLI | hosted competitors |
|---|---|---|---|
| Transcript text vs B1, segment by segment | **identical**: 1704/1704, 385/385, 24/24 | (reference) | not measured |
| Completeness (coverage of video length, gaps > 5 s) | 99.8–100.7 %, 0 gaps, ids contiguous | same data | not measured |
| `&t=` deep links point to the right second | 159/159 correct | no links | Arcmira returns `start_seconds`; others not stated `[docs]` |
| Search, exact phrase (5 per video), top-3 hit | 15/15 (keyword and fuzzy) | no search | not measured |
| Search, one typo, top-3 hit, fuzzy mode | 12/15 (EN 4/5, TR long video 3/5, Shorts 5/5) | no search | not measured |
| Search, Turkish without diacritics (`ş→s`, `ı→i`), top-3 | 10/10 | no search | not measured |
| Local ASR WER, English (synthetic `say` voice, 98 words) | tiny 3.1 %, base 0.0 %, small 1.0 % | no ASR | Supadata/Arcmira/transcribe-so have hosted ASR; no WER published |
| Local ASR WER, Turkish (synthetic `say` voice, 62 words) | tiny 14.5 %, base 14.5 %, small 9.7 % | no ASR | not measured |
| ASR language auto-detect | en → en, tr → tr | – | – |

Notes:
- Our transcript comes from the same public timedtext source as B1, so **text accuracy is equal by
  construction**; what we add is structure (ids, pages, links, search), not better words.
- Keyword mode finds 0/15 typo queries. That is by design (exact match); fuzzy mode is the answer.
- ASR WER is on clean synthetic speech, which flatters every model. Real speech will be worse.
  Turkish errors are mostly compound words split or merged ("bilgi sayarların", "siniralı").

## 2. Speed

| operation | ours | B1 CLI | hosted competitors |
|---|---|---|---|
| Cold transcript fetch (network), TEST_1 / TEST_2 / TEST_3 | 1.29 / 1.10 / 1.13 s | 2.20 / 1.29 / 1.36 s (incl. `uvx` start) | not measured; Supadata says AI generation can take ~100 s before async `[docs]` |
| Cold language list | 0.99–1.94 s | – | – |
| Cached `get_transcript` first page (any format) | 3–9 ms | no cache | – |
| Cached `search_transcript` (keyword / fuzzy), 1-hour video | 9 / 14 ms | – | – |
| `get_chunks`, `get_moment_signals`, `export_subtitles` (1-hour video) | 5 / 25 / 7 ms | – | – |
| `index_videos` (3 videos) / `search_library` | 1.1 s (3 oEmbed calls) / ~4 ms | – | Arcmira has a hosted index `[docs]` |
| Local ASR (mlx-whisper, model cached), ~30 s audio | 0.2–1.1 s (realtime factor 0.007–0.037) | – | Video Transcriber claims whisper.cpp is 4–10x faster than Python Whisper `[docs]` |
| `extract_frames` 60 s video (interval / scene) | 0.28 / 0.50 s; 12 ms cached | – | – |
| `cut_clips`, 3 clips (horizontal / vertical 1080x1920) | 1.4 / 2.8 s | – | ClipSpeed is hosted; no number published `[docs]` |

Wall times include opening an MCP client per call.

## 3. Supported languages

| | ours | B1 CLI | B2 yt-dlp | hosted competitors |
|---|---|---|---|---|
| Caption tracks | whatever the video has (1 per test video) | same | same | – |
| Translation targets YouTube reports | **TEST_1: 16, TEST_2: 1, TEST_3: 1** | same library, same numbers | **TEST_2: 157** | – |
| Translation actually used | done by the user's Claude (YouTube `tlang` returns 429) | YouTube translation (429 seen) | not tested | Supadata, transcribe-so, sum.video (75) sell translation `[docs]` |
| Local ASR languages | 100 (Whisper) | – | – | transcribe-so 52, Video Transcriber 90+ `[docs]` |

## 4. Cost

| | ours | B1 CLI | hosted competitors `[docs]` |
|---|---|---|---|
| Price | free, open source | free, MIT | Supadata free 100 credits/mo, then from $5/mo; TubeAlfred free 50 credits/mo, then $15/mo; transcribe-so $1/audio hour; Adzviser (channel analytics) from $48.99/mo |
| Account / key needed | none for transcripts; Data API key optional; OAuth only for own-channel tools | none | account + key/OAuth for all of them |
| This run | 0 Data API units, 0 USD, 0 server-side LLM calls, ~9 YouTube requests, ~0.9 MB cache | ~6 YouTube requests | – |

## 5. Output quality

| check | ours | B1 CLI |
|---|---|---|
| SRT / VTT validity (blocks = segments, well-formed times) | 0 bad blocks / cues, all 3 videos, both from `get_transcript` and `export_subtitles` file | SRT/VTT only through the Python library, not the CLI |
| Text output | every line timestamped; 20 000-char pages (TEST_1: 4 pages) | one JSON or plain blob |
| Token chunks | always within the limit (500 / 2000 / 8000) | – |
| Source label | `kind: auto/manual`, `source: youtube-timedtext`, `is_translation` on every result | list command shows manual/generated; fetch output does not |
| Chapter chunks | **not available without an API key** (falls back to token chunks, with a warning) | – |

## Where we lose (honest)

1. **No ASR for public videos without captions.** Supadata, Arcmira and Watch Any Video transcribe
   any public URL on their servers. We only transcribe local files (or opt-in downloads of content
   the user has rights to).
2. **Translation target list is incomplete.** Our list reports 1–16 targets where `yt-dlp` sees 157.
   The cause is the transcript library's view of the player data, not our code (B1 shows the same).
   Impact is small because we never rely on YouTube translation, but the field is misleading.
3. **Setup is heavier.** Hosted tools are a browser connector with a free tier; we need Python/uv
   and a local install.
4. **Chapters need a Data API key.** Without one, `get_chunks` and `get_moment_signals` cannot use
   chapters (TEST_1 has 21). Competitors that return chapters do it on their servers.
5. **No speaker labels.** Arcmira and transcribe-so label speakers; we did not build diarization.
6. **Typo search on long Turkish videos is the weakest search case** (3/5 top-3 in fuzzy mode).
7. **No proprietary data** (search volume, sponsor or creator databases). Out of scope by design.
8. **IP rate limits are on the user.** About 90 requests in one evening triggered a YouTube IP block
   on 2026-12-16 (lifted by 2026-12-17). Hosted services absorb this for their users.

## Where we win (measured)

- Same transcript text as the best free library, with ids, pages, `&t=` links (159/159 correct),
  search and chunking on top, all in milliseconds once cached.
- Free, local, no account; 0 Data API units used for transcripts.
- Turkish-aware search (diacritic folding, 10/10).
- Local ASR at 30–140x realtime on Apple Silicon, 100 languages.
- Every result says where the text came from (manual / auto / ASR / translation).

## Fix plan

| # | problem | fix | phase |
|---|---|---|---|
| 1 | Translation target list incomplete | Rename the field to say it is a partial list, add a note in `list_transcript_languages`, and stop presenting the count as YouTube's full list. Optional later: read the list from the player response ourselves. | Phase 6 (small) |
| 2 | Chapters need a key | The description (where chapters live) is only available through the Data API; page scraping is against our rules. So: README explains that a free Data API key unlocks chapters, and the existing warning stays. | Phase 6 (docs) |
| 3 | Fuzzy typo search on long Turkish videos | Try a token-level fuzzy score (`partial_token_set_ratio`) plus folding before scoring; measure on the same 5 phrases. | after Phase 6 |
| 4 | No ASR for caption-less public videos | Keep the rule (no default download). README explains the opt-in `download_media` + `transcribe_local` path for content the user has rights to. | Phase 6 (docs) |
| 5 | Setup weight | `uvx youtube-super-mcp` one-line install, plugin manifest, short README section. | Phase 6 |
| 6 | IP limits | Already: cache, rate limit, breaker. Add a README note on request budgets. | Phase 6 (docs) |
| 7 | Speaker labels | Optional `[diarize]` extra (pyannote, HF token). Only if users ask. | backlog |
| 8 | ASR measured only on synthetic speech | Re-measure WER on a real recording the user provides (TEST_LOCAL). | when a file is given |

## Moved from the README (2026-12-23)

What makes it different:

- **Local and free.** It runs on your machine. No account, no hosted service, no LLM cost. Transcripts need no API key.
- **Every transcript is labeled.** Each result says where the text came from: `manual`, `auto`, `asr-local` or a translation (`kind`, `is_translation`, `source`).
- **Structure on top of the text.** Segment ids, pages, `&t=` links, search and chunking. In our benchmark (2026-12-17, 3 test videos) the transcript text was identical to the free `youtube-transcript-api` CLI (1704/1704, 385/385, 24/24 segments), and all 159 checked `&t=` links pointed to the right second.
- **Fast once cached.** A cached transcript page takes 3-9 ms. A cold fetch took about 1.1-1.3 s.
- **Turkish-aware search.** Diacritic folding found 10/10 test queries typed without diacritics.
- **Local speech recognition.** Whisper on your machine, 100 languages, 30-140x realtime on Apple Silicon (measured with mlx-whisper).

> [!NOTE]
> Sample sizes are small; treat them as orders of magnitude.

### Example

Real output captured while testing, not mocked. Transcript metadata for a 55-second Turkish Shorts video (from `docs/benchmark-data/ours-2026-12-17.json`):

```json
{"video_id": "rnZ_rEMj6ms", "language": "tr", "language_name": "Turkish (auto-generated)",
 "kind": "auto", "is_translation": false, "translated_from": null,
 "source": "youtube-timedtext", "fetched_at": 1797486853}
```

The same run: 24 segments, ids contiguous, no gap over 5 s, first cold fetch 1.127 s, cached first page 3.2 ms.

Local speech recognition of a Turkish test sentence (macOS `say` voice, mlx-whisper `base`, from `docs/test-reports/phase4-e2e.md`):

```text
spoken: Merhaba, bu yerel konuşma tanıma için kısa bir deneme. Bugün hava çok güzel ve güneşli.
base:   Merhaba, bu yer al konuşma tanımayı için kısa bir deneme, bugün hava çok güzel ve güneşli.
```

87 % of the spoken words were found. This is one clean synthetic sentence; real speech will be worse.
