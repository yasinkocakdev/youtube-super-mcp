# Phase 4 end-to-end, stdio smoke and regression report (wave D, tester)

Date: 2026-12-16. Checkout of `main` at 4dd57b2 (C4 merged; C2 OAuth/analytics not present yet).

## Environment

- macOS (Darwin, Apple Silicon), Python 3.13.18 in `.venv` (uv 0.13.6), MCP python-sdk v2 `MCPServer`.
- `uv sync --extra asr --extra vision`: mlx-whisper (engine `mlx`) and ocrmac installed.
- ffmpeg/ffprobe present; filters `drawtext`, `subtitles` and `ass` are NOT built in (no libass).
- No YouTube Data API key, no OAuth client, no proxy. Fresh temp cache per run. No media downloaded from YouTube.
- macOS voice `Yelda` (tr_TR) found by `say -v '?'`.

## Commands and runs

```
uv sync --extra asr --extra vision
uv run pytest -m live tests/live/test_stdio_smoke_live.py -q -s          # 1 run: 1 passed
uv run pytest -m live tests/live/test_phase4_e2e_live.py -v -s           # 1 YouTube run: 43 passed
uv run pytest -m live tests/live/test_phase4_e2e_live.py -k "test_d or test_e or test_f or test_g"   # offline-only dry run BEFORE (15 passed) and test_d re-run AFTER (see ASR note)
bash scripts/check.sh                                                    # exit 0: ruff, format, mypy, 859 unit tests passed
uv run pytest -m live -q -rfEs                                           # full live suite: 81 passed, 5 skipped, 0 failed (47.8 s)
```

- `IP_BLOCKED` was never seen (grep over the full-suite log: 0 hits). No YouTube request problems.
- The offline dry run (before the YouTube run) covered only local-media, key-gated, surface tests: no YouTube request, but it did download Whisper models from Hugging Face.
- Test-file bug I fixed (my own): the Yelda voice regex expected `Yelda  tr_TR` but `say -v '?'` printed `Yelda (Turkish (Turkiye)) tr_TR` in the later run, so the full-file run silently fell back to the English sentence; regex fixed and `test_d` re-run (offline, no YouTube).
- Per-file result of the full live suite (81 passed / 5 skipped): `-q` hides per-file results, so these are derived from collected test counts and skip lines: all files fully passed except the 5 skips, which are all `YOUTUBE_API_KEY not set` (test_library_live.py 1, test_stats_live.py 1, test_video_live.py 3). Files: clips 2, e2e 21, frames 2, library_index 1, library 1 (skipped), moments 1, phase4_e2e 43, smoke 1, stats 1 (skipped), stdio_smoke 1, transcribe 1, transcript 3, video 8 (3 skipped).

## Results

| test | expected | actual | pass/fail |
|---|---|---|---|
| a. export SRT, TEST_3: 2 batches (append) vs one-shot, upper-cased translations | byte-identical files, cue count = segments | identical; batch 1 `next_id`=half, batch 2 `is_complete` true | pass |
| a. same for VTT | identical, starts `WEBVTT` | identical | pass |
| a. append from wrong id | `INVALID_ARGUMENT` | `INVALID_ARGUMENT` | pass |
| a. gap in translation ids (0,1,3) | `INVALID_ARGUMENT` + hint | as expected | pass |
| a. inline content, bad extension `.txt` | content starts `1\n`; `INVALID_ARGUMENT` | as expected | pass |
| b. `index_videos` 3 IDs (`prefer=any`) | all indexed | indexed 3, failed 0, pending 0, library_size 3 | pass |
| b. second `index_videos` | all skipped | `skipped_already_indexed` = 3, `indexed` empty | pass |
| b. search "transformer" | hit in TEST_1, link `&t=` | hits, links valid, TEST_1 present | pass |
| b. Turkish word with diacritic ("böyle") vs plain ("boyle") on TEST_2 | same hits | 3 hits both ways, same start times | pass |
| b. empty query | lists 3 videos | `library` has 3 videos with titles, `hits` empty | pass |
| b. hostile queries (17: `"`, `NEAR(`, `*`, `-`, unbalanced quote, `a OR`, SQL, `(((`, `col:val`, `^x`, `\`, empty, blanks, `çalış*`, `"transformer"`) | no error | no error for all 17 | pass |
| b. `limit=2,per_video=1`; `limit=0` | <=2 hits one per video; error for 0 | as expected (`limit=0` -> is_error) | pass |
| c. `get_moment_signals` TEST_1 and TEST_2 (top 12, min gap 90) | sorted by score, gap respected, links valid, weights, key warning | all true; warning mentions YOUTUBE_API_KEY; repeat call returns identical top | pass |
| d. `transcribe_local` Turkish (Yelda) tiny / base, m4a | recognised text, cache hit on 2nd call | see ASR note; cache hit true, `elapsed_s` < 1 | pass |
| e. `extract_frames` interval 5 s, `include_images=2` on 20 s lavfi video | 3-5 frames, 2 image blocks | content types `['text','image','image']`; 2nd call `cached` true | pass |
| e. `extract_frames ocr=true` | works with vision extra | OK, text found in frames was only the testsrc2 timecodes (`00:00:10.000`) | pass |
| e. `cut_clips` plain 2-8 s; vertical 10-16 s (ffprobe) | 6 s each; vertical 1080x1920 | 640x360, 6.0 s, audio; 1080x1920, 6.0 s, audio | pass |
| e. `cut_clips` onto existing file; out-of-range clip | error; `INVALID_ARGUMENT` | is_error true; `INVALID_ARGUMENT` | pass |
| e. `subtitles_path` without libass | `DEPENDENCY_MISSING` + hint | as expected | pass |
| e. URL as `path` (cut_clips, extract_frames, transcribe_local) | refused | all is_error; codes `INVALID_ARGUMENT` (cut_clips), `FILE_NOT_FOUND` (other two, see B2) | pass |
| f. `get_channel_info`, `list_videos` (playlist, search), `get_comments`, `get_trending`, `track_stats` snapshot | `API_KEY_MISSING`, hint with YOUTUBE_API_KEY | as expected for all 6 | pass |
| f. `track_stats` history, no snapshots | `no_data`=[id], no error; bad `since` -> `INVALID_ARGUMENT` | as expected | pass |
| g. `list_tools` | non-empty descriptions, no secrets | 18 tools, all described, none secret-like | pass |
| g. `list_prompts` + render with TEST_3 | 13 prompts, rendered, no placeholders, no secrets | 13, all rendered (>100 chars), video id substituted | pass |
| stdio smoke: `uv run youtube-super-mcp`, initialize, list tools, `server_status`, `get_transcript` TEST_3, clean exit | all OK, empty stderr | 18 tools; stderr 0 bytes; transcript fetched | pass |
| regression `check.sh` | green | exit 0, 859 unit tests | pass |
| regression full live suite | green | 81 passed, 5 skipped (no API key), 0 failed | pass |

## Timing (seconds, in-memory client unless noted)

| call | cold | cached / repeat |
|---|---|---|
| `get_transcript` TEST_3 over stdio (incl. server already running) | 2.3 | n/a |
| stdio start + initialize | 0.53 | n/a |
| `get_transcript` segments TEST_3 (first page) | 1.3 | 0.02 |
| `index_videos` 3 videos (3 YouTube fetches, TEST_1 is 59 min) | 4.1 | 0.05 (all skipped) |
| `search_library` (any query) | 0.02-0.05 | n/a |
| `get_moment_signals` TEST_1 / TEST_2 (transcript already fetched by index) | 0.03-0.04 | 0.03-0.04 |
| `export_subtitles` (any) | 0.02-0.04 | n/a |
| `transcribe_local` tiny, 6 s clip | 1.2-1.4 (17.1 first ever, model load) | 0.02 |
| `transcribe_local` base | 0.4-0.5 (28.4 first ever, includes HF model download) | 0.02 |
| `extract_frames` 20 s video | 0.25 | 0.03 |
| `extract_frames` + OCR (3 frames) | 0.47 | n/a |
| `cut_clips` plain 6 s / vertical 6 s | 0.15 / 0.41 | n/a |
| key-gated tools | 0.02 (fail fast, no network) | n/a |

Cold vs cached for the moment tool is not a pure compute comparison: the transcript came from the cache in both calls.

## Tools (18) and prompts (13)

Tools: cut_clips, export_subtitles, extract_frames, get_channel_info, get_chunks, get_comments, get_moment_signals, get_transcript, get_trending, get_video_info, index_videos, list_transcript_languages, list_videos, search_library, search_transcript, server_status, track_stats, transcribe_local.
(OAuth / analytics / comment-reply tools are not in `main` yet, so they are absent.)

Prompts: ask, code_extraction, comment_insights, notes, product_list, recipe_card, seo_pack, shorts_plan, sponsor_segments, summary, thumbnail_brief, translate, tutorial_steps.

## ASR accuracy note

Spoken (Yelda, macOS `say`): "Merhaba, bu yerel konuşma tanıma için kısa bir deneme. Bugün hava çok güzel ve güneşli."

- tiny (mlx): "Merhaba bu yerhal konuşmatanı mayı için kısa bir deneme bugün hava çok güzel ve güneşli": 80 % of spoken words found, 96 % character similarity. Errors on "yerel konuşma tanıma".
- base (mlx): "Merhaba, bu yer al konuşma tanımayı için kısa bir deneme, bugün hava çok güzel ve güneşli.": 87 % words, 97 % similarity. "yerel" misheard as "yer al".
- English fallback sentence (full-file run, default voice): tiny and base both 100 %.
- One clean synthetic voice, one 6 s sentence: this says nothing about noisy or long real speech. `language="tr"` was given explicitly; auto-detect was not tested here.

## Bugs found

No high or medium bug found. Observations (low):

1. LOW, `search_library` snippet shows `ı` as `i` (known, accepted deviation by the chef: the index stores folded text). GUESSED location: `services/library.py` snippet builder. Not re-tested here beyond the diacritic-insensitive hits.
2. LOW, URL passed as `path` to `extract_frames` and `transcribe_local` returns `FILE_NOT_FOUND` (hint says URLs are not supported) whereas `cut_clips` returns `INVALID_ARGUMENT`; inconsistent but safe. Reproduction: call either tool with `path="https://www.youtube.com/watch?v=rnZ_rEMj6ms"`. Suspected `_validate_path` in `tools/media.py` (I read it: only `cut_clips` has the `"://"` pre-check).
3. LOW, `extract_frames ocr=true` on a synthetic video returned the timecode text only; fine. The OCR engine used was not asserted.
4. LOW (environment), `say -v '?'` output format varies between runs on this Mac (once `Yelda  tr_TR`, later `Yelda (Turkish (Türkiye)) tr_TR`, two tr_TR entries); the test regex is now tolerant.

## Could not verify

- OAuth, analytics, comment-reply tools (absent in this checkout).
- Any real YouTube Data API behaviour (no key): only the `API_KEY_MISSING` surface; channel/playlist indexing (`index_videos source=...`) untested; `chapter_start` signal untested (needs key).
- `faster-whisper` engine path (Apple Silicon: only mlx ran).
- Burned-in subtitles in `cut_clips` (no libass in this ffmpeg); only the `DEPENDENCY_MISSING` path.
- IP-block recovery behaviour (never blocked); translation `translate_to` (covered by phase 3 report).
- Whisper accuracy on real speech, long files, `auto` language detection, `large-v3`.
- Per-file pass counts of the full live run are derived (see above), not printed by pytest `-q`.
