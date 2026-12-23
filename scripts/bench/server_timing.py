"""Time the MCP server alone (no LLM): one cold transcript fetch, then cached calls.

Starts the real server over stdio with an empty cache folder and prints one JSON report.
YouTube traffic: one cold `get_transcript` and one `get_video_info`; the rest is cached.

    uv run python scripts/bench/server_timing.py VIDEO "search phrase" --cache-dir EMPTY_DIR
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import time
from pathlib import Path
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[2]


async def timed(client: Any, tool: str, args: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    start = time.perf_counter()
    result = await client.call_tool(tool, args)
    elapsed_ms = (time.perf_counter() - start) * 1000
    if result.is_error:
        raise SystemExit(f"{tool} failed: {result.content[0].text}")
    return round(elapsed_ms, 2), result.structured_content


def spread(values: list[float]) -> dict[str, Any]:
    return {
        "n": len(values),
        "median_ms": round(statistics.median(values), 2),
        "min_ms": min(values),
        "max_ms": max(values),
        "all_ms": values,
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("phrase")
    parser.add_argument("--cache-dir", required=True)
    parser.add_argument("--repeat", type=int, default=10)
    a = parser.parse_args()

    params = StdioServerParameters(
        command="uv",
        args=["run", "--no-dev", "--frozen", "--directory", str(ROOT), "youtube-super-mcp"],
        env={**os.environ, "YTSM_CACHE_DIR": a.cache_dir},
    )
    transcript = {"video": a.video, "format": "text"}
    search = {"video": a.video, "query": a.phrase}
    async with Client(stdio_client(params)) as client:
        cold_ms, page = await timed(client, "get_transcript", transcript)
        info_ms, info = await timed(client, "get_video_info", {"video": a.video})
        cached = [(await timed(client, "get_transcript", transcript))[0] for _ in range(a.repeat)]
        hits = [await timed(client, "search_transcript", search) for _ in range(a.repeat)]
    if not hits[0][1]["hits"]:
        raise SystemExit("The search phrase has no hit; use one that the video contains.")
    warm = page["cached"]  # a folder that already holds the video gives no cold numbers
    print(
        json.dumps(
            {
                "video": a.video,
                "transport": "stdio",
                "cold_transcript": None if warm else {"n": 1, "ms": cold_ms},
                "cold_video_info": None if warm else {"n": 1, "ms": info_ms},
                "cached_transcript": spread(cached),
                "cached_search": {"phrase": a.phrase, **spread([ms for ms, _ in hits])},
                "transcript": {
                    "segments": page["total_segments"],
                    "first_page_chars": len(page["content"]),
                    "more_pages": page["next_cursor"] is not None,
                    "meta": page["meta"],
                },
                "video_info": info,
                "first_search_result": hits[0][1],
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
