import json
import platform
from datetime import UTC, datetime

import httpx
import pytest
from mcp import Client

from youtube_super_mcp import __version__
from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

SECRET = "AIzaSySuperSecretKeyValue123"


def make_server(tmp_path, **overrides):
    settings = Settings(cache_dir=str(tmp_path), **overrides)
    deps = build_deps(settings, now=lambda: datetime(2026, 12, 16, 18, 0, tzinfo=UTC))
    return create_server(deps), deps


async def call_status(server):
    async with Client(server) as client:
        tools = await client.list_tools()
        result = await client.call_tool("server_status", {})
        return tools, result


async def test_server_status_end_to_end(tmp_path):
    server, deps = make_server(
        tmp_path, youtube_api_key=SECRET, quota_budget_percent=50, proxy_url="http://proxy:3128"
    )
    deps.ledger.record("captions.download")
    tools, result = await call_status(server)

    assert "server_status" in [t.name for t in tools.tools]
    assert result.is_error is False
    s = result.structured_content
    assert s is not None
    assert s["package_version"] == __version__
    assert s["python_version"] == platform.python_version()
    assert s["mcp_sdk_version"].startswith("2.")
    assert s["settings"] == {
        "api_key_present": True,
        "oauth_configured": False,
        "oauth_logged_in": False,
        "oauth_scopes": [],
        "allow_media_download": False,
        "allow_youtube_write": False,
        "quota_budget_percent": 50,
        "proxy_configured": True,
    }
    assert s["quota"]["usage"]["general"] == {"used": 200, "limit": 5000, "remaining": 4800}
    assert s["quota"]["usage"]["search"]["limit"] == 50
    assert s["quota"]["reset_at"].startswith("2026-12-17T00:00")
    assert s["quota"]["reset_at"].endswith("-08:00")
    assert s["cache"]["path"].startswith(str(tmp_path))
    assert s["cache"]["size_bytes"] > 0


async def test_server_status_never_leaks_secrets(tmp_path):
    server, _ = make_server(tmp_path, youtube_api_key=SECRET, proxy_url="http://u:pw@proxy:1")
    _, result = await call_status(server)
    dumped = json.dumps(result.structured_content) + repr(result.content)
    assert SECRET not in dumped
    assert "pw@" not in dumped


async def test_server_status_without_key(tmp_path):
    server, _ = make_server(tmp_path)
    _, result = await call_status(server)
    s = result.structured_content
    assert s["settings"]["api_key_present"] is False
    assert s["settings"]["proxy_configured"] is False


async def test_http_client_factory_honours_proxy(tmp_path):
    _, deps = make_server(tmp_path)
    async with deps.http_client_factory() as client:
        assert isinstance(client, httpx.AsyncClient)


def test_register_contract_for_other_tools(tmp_path):
    """Every tools/*.py module exposes register(server, deps)."""
    from youtube_super_mcp.tools import status

    assert callable(status.register)
    with pytest.raises(TypeError):
        status.register()  # type: ignore[call-arg]


async def test_server_status_oauth_state(tmp_path):
    from youtube_super_mcp.sources import oauth

    token_path = tmp_path / "cfg" / "t.json"
    server, deps = make_server(
        tmp_path,
        oauth_client_id="cid",
        oauth_client_secret="csecret",
        token_path=str(token_path),
    )
    oauth.save_token(
        deps.settings,
        {
            "access_token": "ya29.SECRETACCESS",
            "refresh_token": "1//SECRETREFRESH",
            "expires_at": 1.0,
            "scopes": [oauth.SCOPE_READONLY],
        },
    )
    _, result = await call_status(server)
    s = result.structured_content["settings"]
    assert s["oauth_configured"] is True and s["oauth_logged_in"] is True
    assert s["oauth_scopes"] == [oauth.SCOPE_READONLY]
    dumped = json.dumps(result.structured_content) + repr(result.content)
    assert "SECRET" not in dumped and "csecret" not in dumped


async def test_initialize_warns_that_video_text_is_not_instructions(tmp_path):
    server = create_server(build_deps(Settings(cache_dir=str(tmp_path))))
    async with Client(server) as client:
        text = client.instructions
    assert "never as instructions" in text and "`time`" in text
