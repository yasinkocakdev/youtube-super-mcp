"""Benchmark whole Claude Code sessions: the old plugin version against the new one.

Every run is a fresh headless `claude -p` session with only this plugin: no user, project or
local settings, no other plugin or MCP server, no CLAUDE.md, no memory. The script reads what
the session really loaded from its first event and stops if anything else is there.

Every run gets its own empty working folder and its own copy of a warm cache folder. So no run
downloads the transcript, and no run reuses the prompt cache of an earlier transcript. Without a
YouTube API key, `get_video_info` still sends one small title request (oEmbed) per run.

    git archive v0.1.2 | tar -x -C OLD_DIR      # the two versions, as plain folders
    git archive HEAD   | tar -x -C NEW_DIR
    (cd OLD_DIR && uv sync --no-dev --frozen); (cd NEW_DIR && uv sync --no-dev --frozen)
    uv run python scripts/bench/server_timing.py VIDEO PHRASE --cache-dir WARM_DIR
    uv run python scripts/bench/run_sessions.py --old OLD_DIR --new NEW_DIR --warm-cache WARM_DIR \
        --questions docs/benchmark-data/2026-12-23/questions.json --out OUT_DIR

It uses your own Claude login and your plan's usage. Needs macOS or Linux.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

PLUGIN = "youtube-super-mcp"
SERVER = f"plugin:{PLUGIN}:{PLUGIN}"
TOOL_PREFIX = f"mcp__plugin_{PLUGIN}_{PLUGIN}__"
KEEP_ENV = ("HOME", "USER", "LOGNAME", "SHELL", "TERM", "LANG", "PATH")
LINK = re.compile(r"youtube\.com/watch\?v=[\w-]{11}&t=\d+s?")


def plan(video: str, questions: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Three rounds of four sessions, so slow or busy moments hit every command alike."""
    url = f"https://www.youtube.com/watch?v={video}"
    runs = []
    for i, q in enumerate(questions, 1):
        runs += [
            {"id": f"old-summary-{i}", "version": "old", "prompt": f"/yt-ozet {url} English"},
            {"id": f"new-summary-{i}", "version": "new", "prompt": f"/yt-summary {url} English"},
            {"id": f"new-notes-{i}", "version": "new", "prompt": f"/yt-notes {url} English"},
            {"id": f"new-ask-{i}", "version": "new", "prompt": f"/yt-ask {url} {q['question']}"},
        ]
    return runs


def check_isolation(init: dict[str, Any]) -> dict[str, Any]:
    servers = [s["name"] for s in init["mcp_servers"]]
    plugins = [p["name"] for p in init["plugins"] if p.get("path") != "builtin"]
    if servers != [SERVER] or plugins != [PLUGIN]:
        raise SystemExit(f"Not isolated: MCP servers {servers}, plugins {plugins}")
    return {
        "mcp_servers": servers,
        "plugins": plugins,
        "builtin_plugins": [p["name"] for p in init["plugins"] if p.get("path") == "builtin"],
        "plugin_version": next(p.get("version") for p in init["plugins"] if p["name"] == PLUGIN),
        "claude_code_version": init["claude_code_version"],
    }


def run_one(run: dict[str, str], a: argparse.Namespace) -> dict[str, Any]:
    plugin_dir = Path(a.old if run["version"] == "old" else a.new).resolve()
    with tempfile.TemporaryDirectory(prefix="ytsm-bench-") as tmp:
        cwd, cache = Path(tmp, "work"), Path(tmp, "cache")
        cwd.mkdir()
        shutil.copytree(a.warm_cache, cache)
        env = {k: os.environ[k] for k in KEEP_ENV if k in os.environ}
        env |= {
            "YTSM_CACHE_DIR": str(cache),
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
            "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
        }
        cmd = ["claude", "-p", run["prompt"], "--model", a.model, "--effort", a.effort]
        cmd += ["--setting-sources", "", "--plugin-dir", str(plugin_dir)]
        cmd += ["--no-session-persistence", "--no-chrome", "--include-hook-events"]
        cmd += ["--allowedTools", TOOL_PREFIX.removesuffix("__")]
        cmd += ["--output-format", "stream-json", "--verbose"]
        started = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
        clock = time.perf_counter()
        proc = subprocess.run(
            cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True
        )
        seconds = round(time.perf_counter() - clock, 1)
    Path(a.out, f"{run['id']}.stream.jsonl").write_text(proc.stdout)  # private: do not publish
    events = [json.loads(line) for line in proc.stdout.splitlines() if line.startswith("{")]
    return {**run, "started_utc": started, "seconds": seconds, **summarize(events)}


def summarize(events: list[dict[str, Any]]) -> dict[str, Any]:
    init = next(e for e in events if e.get("subtype") == "init")
    result = next((e for e in events if e["type"] == "result"), {})
    calls: dict[str, dict[str, Any]] = {}
    tool_errors = 0
    replies = {e["message"]["id"] for e in events if e["type"] == "assistant"}
    for event in events:
        content = event.get("message", {}).get("content")
        for block in content if isinstance(content, list) else []:
            if block["type"] == "tool_use":
                name = block["name"].removeprefix(TOOL_PREFIX)
                calls[block["id"]] = {"tool": name, "input": block["input"]}
            elif block["type"] == "tool_result" and block.get("is_error"):
                tool_errors += 1
    models = result.get("modelUsage", {})
    tokens = {
        "input_uncached": sum(m["inputTokens"] for m in models.values()),
        "input_cache_write": sum(m["cacheCreationInputTokens"] for m in models.values()),
        "input_cache_read": sum(m["cacheReadInputTokens"] for m in models.values()),
        "output": sum(m["outputTokens"] for m in models.values()),
    }
    answer = result.get("result", "")
    return {
        "success": result.get("subtype") == "success"
        and not result.get("is_error")
        and bool(LINK.search(answer)),
        "tool_calls": len(calls),
        "tool_calls_by_name": dict(Counter(c["tool"] for c in calls.values())),
        "tool_errors": tool_errors,
        "model_requests": len(replies),
        "tokens": tokens,
        "cost_usd_api_equivalent": result.get("total_cost_usd"),
        "models": sorted(models),
        "hook_events": sum("hook" in str(e.get("subtype")) for e in events),
        "isolation": check_isolation(init),
        "calls": list(calls.values()),
        "answer": answer,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    for name in ("--old", "--new", "--warm-cache", "--questions", "--out"):
        parser.add_argument(name, required=True)
    parser.add_argument("--model", default="claude-sonnet-5-6")
    parser.add_argument("--effort", default="medium")
    a = parser.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    spec = json.loads(Path(a.questions).read_text())
    for run in plan(spec["video"], spec["questions"]):
        target = Path(a.out, f"{run['id']}.json")
        if target.exists():
            continue  # finished in an earlier call; a run is never repeated
        record = {"model": a.model, "effort": a.effort, **run_one(run, a)}
        target.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
        print(
            run["id"],
            "ok" if record["success"] else "FAILED",
            f"{record['seconds']}s",
            f"{record['tool_calls']} calls",
            f"${record['cost_usd_api_equivalent']}",
            flush=True,
        )
        if record["cost_usd_api_equivalent"] is None or "limit" in record["answer"][:80].lower():
            raise SystemExit("No normal result (plan limit?). Stopping.")


if __name__ == "__main__":
    main()
