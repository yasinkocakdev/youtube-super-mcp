# Performance report: 0.2.0 against 0.1.2

Measured on 2026-12-23. This report covers only this plugin. A tested comparison with other tools is planned for a later release.

**Three numbers, for one summary of a 19-minute video (median of 3 runs):**

- **17.6 seconds**, down from 23.0 (23% less).
- **3 tool calls**, down from 13.
- **174 of 180** links and **325 of 330** statements in the new version's answers were right, in a second, blind check of everything. The first check, on a sample, found 88 of 89.

**The sample is small:** 1 video, 1 model, 3 runs per command. Read the numbers as a direction, not as a promise.

![Bar chart: old and new version of the summary command](performance-chart.svg)

## Results

Median, with the lowest and highest run in brackets. All 12 runs succeeded and all 12 are counted.

| | Old `/yt-ozet` | New `/yt-summary` | New `/yt-notes` | New `/yt-ask` |
|---|---|---|---|---|
| Time (s) | 23.0 (21.6–24.1) | 17.6 (17.3–20.4) | 30.9 (29.5–31.7) | 10.1 (8.5–11.3) |
| Tool calls | 13 (13–13) | 3 (3–3) | 3 (3–3) | 4 (3–4) |
| Input tokens, cached | 81,839 (81,806–92,194) | 54,184 (52,969–54,184) | 54,174 (52,959–54,174) | 77,738 (76,989–83,464) |
| Input tokens, not cached | 21,675 (21,643–27,842) | 16,787 (16,787–18,005) | 16,788 (16,788–18,000) | 14,190 (13,159–19,892) |
| Output tokens | 3,506 (3,274–3,513) | 2,584 (2,578–2,966) | 5,164 (4,689–5,242) | 1,125 (832–1,348) |
| API-equivalent cost (USD) | 0.130 (0.127–0.156) | 0.102 (0.098–0.103) | 0.125 (0.119–0.129) | 0.076 (0.069–0.101) |

- **Cost is not an extra bill.** It is what the same tokens would cost through the paid API. On a Claude plan, a run counts towards your usage limit instead.
- **Tool calls** include one `ToolSearch` call per run, which Claude Code makes to load the plugin's tools.
- **Not cached** is new input plus input written to the prompt cache.

**The server alone, without Claude:**

| | Time | Runs |
|---|---|---|
| First transcript fetch from YouTube | 1,775 ms | 1 |
| Same transcript from the local cache | 2.2 ms (1.8–3.5) | 10 |
| One search in the cached transcript | 4.0 ms (3.1–9.1) | 10 |

## Old and new

Every summary metric went down, and the old and new ranges do not overlap. The old version searched the transcript once for each key point. The new version reads the times from the transcript itself.

**Where the new version is not better, or we cannot say:**

- **Time and cost fell much less than tool calls.** Tool calls fell by 76%, time by 23% and cost by 21%.
- **The fastest old run (21.6 s) and the slowest new run (20.4 s) are only 1.2 seconds apart.**
- **The server is not faster.** The changes are in the instructions Claude follows.
- **Notes and questions have no old runs here,** so this report does not claim they improved.
- **We did not grade the old answers,** so this report does not claim better accuracy. A script did compare every time label with its link: 30 of 30 match in the old answers, 147 of 148 in the new ones.

## Accuracy of the new version

| | Links right | Facts right |
|---|---|---|
| `/yt-summary` | 15 of 15 | 15 of 15 |
| `/yt-notes` | 15 of 15 | 15 of 15 |
| `/yt-ask` | 13 of 14 | 15 of 15 |

- We checked 5 links and 5 facts per answer. One `/yt-ask` answer had only 4 different links.
- All three `/yt-ask` answers matched the expected answers, which were written and committed before the runs.
- A fixed rule picked the links and facts, and doubtful ones count as wrong. The rule and the transcript lines are in [`accuracy.json`](benchmark-data/2026-12-23/accuracy.json).

**Two mistakes:**

- One `/yt-ask` link says 11:25 but opens at 11:20.
- Outside the sample, one summary says newer coins are "mostly zinc". The lecturer only says "far more zinc".

### Second check, 2026-12-24

The first check was a sample graded by the session that ran the benchmark. So a separate Claude session, which saw only the captions and the answers, graded every link and every statement.

| | Links right | Statements right |
|---|---|---|
| `/yt-summary` | 54 of 57 | 104 of 106 |
| `/yt-notes` | 103 of 105 | 193 of 196 |
| `/yt-ask` | 17 of 18 | 28 of 28 |
| **All** | **174 of 180** (97%) | **325 of 330** (98%) |

- **The result is a little worse than the sample** (88 of 89, 99%). The first check had one of the doubtful links in its sample and called it right.
- **Links:** 1 wrong, the same 11:25 label. 5 doubtful: they open where a topic starts, but the exact claim comes 14 to 57 seconds later. All three summaries do this for isotopes at 17:04 or 17:06.
- **Statements:** none contradicts the lecture or comes from outside it. 5 are too strong or too weak, for example "mostly zinc" for "far more zinc". 12 more were the answers' own remarks, such as the 1.92 calculation. They are not claims about the lecture, so they are not counted.
- What counts as one statement, and which links are doubtful, is partly a matter of judgment. All verdicts are in [`regrade.json`](benchmark-data/2026-12-23/regrade.json).

## What surprised us

- **Ten fewer tool calls saved only one round trip.** The old version sent its 10 searches together, so it needed 4 requests to the model and the new one needs 3.
- **The new summaries are longer** (4,227–4,982 characters, before 3,022–3,443) but use fewer output tokens.
- **The one wrong link came from `/yt-ask`,** the command that gets ready-made links from the search tool.
- **All three notes answers pointed out a mismatch in the lecture:** 1.116 g and 0.58 g are called "a factor of two", but the ratio is about 1.92.

## Limits

- One English lecture with hand-made captions and no chapters. Long videos, automatic captions and other languages may behave differently.
- The transcript was already in the local cache. A first use adds the fetch time above. Every summary and notes run, old and new, still asked YouTube for the video title (about 0.3 seconds).
- An AI assistant (Claude) ran the benchmark and graded the answers. The first check was not blind, the second was. No person has checked the grades.
- After these runs, 0.2.0 got one more fix: how the plugin finds the folder for relative file paths. We did not measure again.
- **Isolation:** login does not work in a new, empty Claude config, so we used the normal login and switched everything else off with flags. Before the first run we checked what a session loads: one plugin, one MCP server, no hooks, no `CLAUDE.md`, no memory. The script checks the plugin and server list again in every run. Claude Code's own built-in tools and skills stay on.

## How to repeat it

- **Video:** ["Lesson 9 - Lecture 1 - Atomic Theory - OpenStax"](https://www.youtube.com/watch?v=59QDwgguggM) by Introduction to Physical Science, 19:16, CC BY.
- **Setup:** Claude Code 2.1.357, `claude-sonnet-5-6`, medium effort, macOS on Apple Silicon. Old version: tag `v0.1.2`. New version: commit `73aa659`.
- **Runs:** every run is a new session in an empty folder, with its own copy of the cache. The commands took turns.
- **Steps:** the commands are at the top of [`run_sessions.py`](../scripts/bench/run_sessions.py). Then run [`report.py`](../scripts/bench/report.py) for the medians and the chart. The 12 runs cost about 1.34 USD in API-equivalent usage.
- **Raw data:** [`benchmark-data/2026-12-23/`](benchmark-data/2026-12-23/) has every answer, tool call and token count.
