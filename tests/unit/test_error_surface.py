"""A YTSMError raised inside a tool must reach the client with its code, hint and retryable flag."""

import json

from mcp import Client
from mcp.server.mcpserver import MCPServer

from youtube_super_mcp.errors import ErrorCode, YTSMError


async def test_ytsm_error_reaches_client_with_code_and_hint():
    server = MCPServer("t")

    @server.tool(name="boom")
    async def boom() -> str:
        raise YTSMError(
            ErrorCode.IP_BLOCKED,
            "YouTube is blocking requests.",
            "Wait 10 minutes.",
            retryable=True,
        )

    async with Client(server) as client:
        result = await client.call_tool("boom", {})

    assert result.is_error is True
    text = result.content[0].text
    payload = json.loads(text[text.index("{") :])
    assert payload == {
        "code": "IP_BLOCKED",
        "message": "YouTube is blocking requests.",
        "hint": "Wait 10 minutes.",
        "retryable": True,
    }
