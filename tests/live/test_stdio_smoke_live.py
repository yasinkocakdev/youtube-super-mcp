"""Real stdio smoke test: start `uv run youtube-super-mcp` as a subprocess and talk MCP to it.

One YouTube transcript request (TEST_3) in total. Stderr of the server is captured in a file and
must not contain a Python traceback.
"""

import json
import os
import re
import time
from pathlib import Path

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

pytestmark = pytest.mark.live

TEST_3 = "rnZ_rEMj6ms"
ROOT = Path(__file__).resolve().parents[2]


async def test_stdio_roundtrip(tmp_path):
    errfile = tmp_path / "server-stderr.log"
    params = StdioServerParameters(
        command="uv",
        args=["run", "--project", str(ROOT), "youtube-super-mcp"],
        cwd=str(ROOT),
        env={
            "YTSM_CACHE_DIR": str(tmp_path / "cache"),
            "YOUTUBE_API_KEY": "",
            "PATH": os.environ.get("PATH", ""),
            "HOME": os.environ.get("HOME", ""),
        },
    )
    timings: dict[str, float] = {}
    t0 = time.perf_counter()
    with errfile.open("w") as err:
        async with Client(stdio_client(params, errlog=err)) as client:
            timings["start+initialize"] = time.perf_counter() - t0
            t = time.perf_counter()
            tools = (await client.list_tools()).tools
            timings["list_tools"] = time.perf_counter() - t
            names = sorted(x.name for x in tools)
            print("STDIO_TOOLS", len(names), names)
            assert len(names) >= 18
            assert {"server_status", "get_transcript"} <= set(names)

            t = time.perf_counter()
            status = await client.call_tool("server_status", {})
            timings["server_status"] = time.perf_counter() - t
            assert status.is_error is False, status.content
            assert status.structured_content["settings"]["api_key_present"] is False

            t = time.perf_counter()
            tr = await client.call_tool("get_transcript", {"video": TEST_3, "prefer": "any"})
            timings["get_transcript"] = time.perf_counter() - t
            if tr.is_error and "IP_BLOCKED" in "".join(getattr(c, "text", "") for c in tr.content):
                pytest.skip("IP_BLOCKED by YouTube")
            assert tr.is_error is False, tr.content
            body = tr.structured_content
            assert body["total_segments"] > 5 and body["content"].startswith("[00:")
    print("STDIO_TIMINGS", json.dumps({k: round(v, 2) for k, v in timings.items()}))
    stderr = errfile.read_text(encoding="utf-8", errors="replace")
    print("STDIO_STDERR_BYTES", len(stderr))
    assert "Traceback (most recent call last)" not in stderr, stderr[-2000:]
    assert not re.search(r"\b(Exception|Error):", stderr), stderr[-2000:]
