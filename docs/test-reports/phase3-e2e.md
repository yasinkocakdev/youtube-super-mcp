# Phase 3 end-to-end live report (T5)

Date: 2026-12-16 (evening, local time +03). Branch: worktree-agent-acaafc49938e0dc03 (checkout of `main`).
No YouTube Data API key, no proxy, fresh temporary cache dir per run. No media downloaded.

## Commands

```
uv run pytest -m live tests/live/test_e2e_live.py -v -s     # run 1 and run 2 (2 live runs in total)
bash scripts/check.sh                                       # ruff + format + mypy + 342 unit tests: passed
```

- Run 1 (23:15): 5 failed, 16 passed, 21 errors. All of them were MY test bugs, not product bugs:
  async-generator client fixture broke anyio cancel scopes at teardown (21 errors); I asserted `cached`
  for oEmbed video info (by design never cached) and for a plain TEST_2 fetch that had never been fetched;
  I used only page 1 of the segments as the whole transcript. Fixed in the test file.
- Run 2 (23:16): **20 passed, 1 failed** (`test_13_search_turkish_test2`). The failure is again my own
  mistake (I read only page 1 of the TEST_2 segments and asserted `next_cursor is None`; the transcript is
  bigger than one 20,000-char page). I fixed the test afterwards but, because of the 2-run budget, the
  fixed `test_13` has NOT been run live. The Turkish diacritic search (with/without diacritics) is
  therefore **UNVERIFIED**.
- No `IP_BLOCKED` seen in either run.

## Results (run 2)

| test | expected | actual | pass/fail |
|---|---|---|---|
| status before: no key, download off | api_key_present false, cache info | as expected | pass |
| invalid refs (garbage, foreign host, too short, empty) | `INVALID_VIDEO_REF` | `INVALID_VIDEO_REF` for all 4 | pass |
| non-existent well-formed ID `aaaaaaaaaaa` | clear error code | `VIDEO_UNAVAILABLE` ("unavailable or the ID is invalid", retryable false) | pass |
| `get_video_info` x3 | title+channel, `is_short` true for Shorts URL, API_KEY_MISSING warning | all present, `source` = oembed | pass |
| `get_video_info` second call | (my expectation was cached) | `cached=false` every time, by design (oEmbed not cached) | pass (see B3) |
| `list_transcript_languages` x3 | en auto / tr auto / tr auto, no manual | as expected; second call cached | pass |
| input forms (watch, bare ID, youtu.be, shorts, `&t=30s`, `&list=..&index=2`, `youtu.be/..?t=10`) | same video id | all resolve to `rnZ_rEMj6ms` | pass |
| formats on TEST_3: text, text no timestamps, segments, srt, vtt | valid structure | SRT numbered 1..N with `HH:MM:SS,mmm -->`; VTT starts `WEBVTT`, `.` separators; counts equal total_segments; ids 0..N-1 | pass |
| `start_s`/`end_s` window (TEST_3 10-30 s, TEST_1 600-700 s) | only overlapping segments | all inside window, `total_segments` matches | pass |
| full paging TEST_1 (segments) | no gaps/duplicates | 9 pages, 1704 segments, ids exactly 0..1703 | pass |
| full paging TEST_1 (text) | pages within cap, line count = segments | 4 pages, 77,985 chars total, every page <= 20,500 chars, 1704 non-empty lines | pass |
| `languages=["de"]` on TEST_2 | record behaviour | error `LANGUAGE_NOT_AVAILABLE`, hint lists `tr (auto)` (no silent fallback) | pass |
| `translate_to="en"` on TEST_2 | success or `TRANSLATION_UNAVAILABLE`, later calls work | run 2: `TRANSLATION_UNAVAILABLE`, retryable false; plain fetch afterwards OK (tr, not translation), then cached; other video OK | pass (see B1) |
| cached flag | second identical call cached | true everywhere except oEmbed info | pass |
| search TEST_1 keyword "transformer" | hits with correct links | 1 hit, link `&t=` equals int(start), right id | pass |
| search TEST_1 fuzzy "transformer" / typo "tranformer" | hits | 1 hit each; typo tolerated | pass |
| search limit=3 on "the" | <=3 hits, total_hits larger | ok | pass |
| search no-hit query | empty list, no error | `hits=[]`, `total_hits=0`, is_error false | pass |
| search blank query "   " | error | is_error true | pass |
| search Turkish word with/without diacritics on TEST_2 | same hits | **not run successfully** (test bug, fixed after run 2, not re-run) | UNVERIFIED |
| `get_chunks` TEST_1 `auto` | tokens fallback, no key | `strategy_used=tokens`, 9 chunks (default 2000 tokens), warnings `[]` | pass (see B2) |
| `get_chunks` TEST_1 `tokens`, max_tokens=200 | sizes ~ 800 chars | 83 chunks, max 800 chars, mean 774; word count of chunks within 1% of transcript | pass |
| `get_chunks` TEST_1 `tokens`, max_tokens=2000 | sizes <= ~8000 chars | 9 chunks, max 7,997 chars | pass |
| `get_chunks` TEST_1 `chapters` | fallback with warning | `tokens` + warning "No chapters available ... used token-based chunks instead" | pass |
| `get_chunks` bad cursor | error | is_error true | pass |
| `get_chunks` TEST_3 (also overlap_s=5) | ordered, links valid | 1+ chunks, links `&t=` match start, starts ascending | pass |
| `server_status` after run | cache grew | size 123,416 -> 391,216 bytes; quota reset_at and versions present | pass |

## Timing (run 2, wall time per call through the in-memory client, seconds)

| tool / call | TEST_1 (60 min) | TEST_2 (15 min) | TEST_3 (Shorts) |
|---|---|---|---|
| `get_video_info` first | 0.29 | 0.23 | 0.24 |
| `get_video_info` second (not cached, oEmbed) | 0.24 | 0.29 | 0.23 |
| `list_transcript_languages` cold | 1.04 | 0.95 | 0.92 |
| `list_transcript_languages` cached | 0.023 | 0.019 | 0.020 |
| `get_transcript` cold (tracks already cached) | 1.46 | 2.26 | 1.21 |
| `get_transcript` cached, one page | 0.010-0.029 | 0.011-0.023 | 0.010-0.021 |
| `search_transcript` (cached transcript) | 0.017 avg (max 0.020) | ~0.002-0.004 (run 1) | not run |
| `get_chunks` (cached, per page) | ~0.010 | not run | 0.008 |
| `get_transcript` with `translate_to` (refused) | not run | 1.07 | not run |
| unavailable ID `aaaaaaaaaaa` | 0.68 (single measurement) | | |
| invalid ref | 0.005-0.012 | | |
| `server_status` | 0.008-0.037 | | |

Raw rows (run 2) were written as JSON lines via `E2E_TIMINGS_FILE` to the scratchpad; set that env var when
running the live file to regenerate them. In run 1 the TEST_2 translation call succeeded in 1.6 s.

## Bugs and observations

**B1 (medium, flaky behaviour, root cause unknown). `translate_to` is not deterministic.**
Run 1: `get_transcript(TEST_2, translate_to="en")` returned a translation (`is_error=false`, 1.6 s, not cached).
Run 2, minutes later: `TRANSLATION_UNAVAILABLE`. The meta of the run-1 success was not recorded (my test only
printed it in run 2 where it errored), so I cannot say whether it was a real translation. Not a defect in the
error handling (the refusal path works, retryable false, later requests unaffected); it matters for docs/skills
that assume translation is "always refused". Suspect: YouTube-side rate/abuse behaviour (GUESSED).

**B2 (low, UX). `get_chunks` strategy `auto` without chapters gives no warning.**
For TEST_1 `auto` returns `strategy_used=tokens`, `warnings=[]`, although the video has 21 chapters in its
description that cannot be read without an API key. Only an explicit `strategy="chapters"` warns. The model has
no signal that better chapter-based chunks exist if a key is added. Suspect: `core/chunking.py::build_chunks`
(GUESSED, not read in detail).

**B3 (low, performance/by design). `get_video_info` without API key is never cached.**
Every call is a network round trip (0.23-0.29 s). Documented in `services/videos.py::load_video_info`
docstring ("oEmbed results never are"), so the tool description's "cached results (6 hours)" is true only with a key.
Also `get_chunks`/`load_chapters` cannot get chapters without a key at all.

**B4 (low, observation). Cold `get_transcript` does a second network fetch after `list_transcript_languages`.**
After the track list is cached (0.9-1.0 s), the first `get_transcript` still costs 1.2-2.3 s, i.e. the track
list cache does not save the transcript fetch. Expected from the design, but it doubles the request count for the
typical "list then get" flow (IP-rate-limit relevant). Not confirmed whether the same HTTP page is fetched twice
(GUESSED).

**B5 (info). Search recall on TEST_1:** "transformer" gives only 1 hit in a 60-minute English video. I could not
verify whether the word really occurs more often (no ground truth); the typo "tranformer" also found 1 hit, so
fuzzy matching works at least for this case.

**Could not confirm / looked odd:**
- Text-format paging produced 1708 lines when split on `\n` versus 1704 non-empty lines; the 4 extra are blank
  lines (page joins or trailing newline). I did not investigate; it is cosmetic at most.
- Turkish diacritic search (TEST_2) is untested live (see above); unit tests elsewhere may cover it.
- Nothing seen about dotted/dotless I (`İ`/`ı`) beyond my untested upper-case assertion in `test_13`.
- `IP_BLOCKED` never appeared; breaker behaviour under blocking not exercised.

## Test file

`tests/live/test_e2e_live.py` (marker `live`, 21 tests, module-scoped `deps` with temp cache dir, a fresh
in-memory `Client(create_server(deps))` per call). Order matters: tests are numbered so each video hits the network
once. `E2E_TIMINGS_FILE=<path>` records per-call timings.
