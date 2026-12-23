# Benchmark data

`2026-12-23/` is the raw data of the [performance report](../performance-report.md): `sessions.json`
(12 Claude Code sessions), `server.json` (the server alone), `questions.json` (expected answers,
committed before the runs), `accuracy.json` (graded links and facts with transcript lines), `regrade.json` (a second, blind grading of everything) and
`summary.json` (median and range). The transcript lines are from "Lesson 9 - Lecture 1 - Atomic
Theory - OpenStax" by Introduction to Physical Science, CC BY.

`ours-2026-12-17.json` is the output of `scripts/bench/run_bench.py` (our system, through the
real MCP protocol, in memory).

Rerun:

```bash
# offline part: say recordings -> transcribe_local (tiny/base/small), frames, clips. No YouTube request.
uv run --extra asr python scripts/bench/run_bench.py --part offline > offline.json

# online part: fetches each of the 3 videos ONCE into --cache-dir (cold numbers), then measures
# everything else from that cache. At most ~9 transcript operations + 3 oEmbed requests.
# Do not run it while YouTube blocks your IP.
uv run --extra asr python scripts/bench/run_bench.py --part online --cache-dir /path/to/empty-dir > online.json

# merge
uv run python scripts/bench/run_bench.py --merge offline.json online.json > ours-2026-12-17.json
```

Notes: a cache dir that already holds the videos makes the "cold" numbers cached (the report
records `cached_flag`). `small` Whisper is downloaded on its first run (~87 s here); that run is
flagged `includes_model_download`. Wall times include opening an in-memory MCP client per call.
