"""`server_status` tool: configuration summary, quota usage and cache info. Local only."""

from __future__ import annotations

import platform
from importlib import metadata
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from youtube_super_mcp import __version__
from youtube_super_mcp.cache.db import DB_FILENAME
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.sources import oauth


class SettingsSummary(BaseModel):
    api_key_present: bool
    oauth_configured: bool
    oauth_logged_in: bool
    oauth_scopes: list[str]
    allow_media_download: bool
    allow_youtube_write: bool
    quota_budget_percent: int
    proxy_configured: bool


class BucketUsageModel(BaseModel):
    used: int
    limit: int
    remaining: int


class QuotaSummary(BaseModel):
    usage: dict[str, BucketUsageModel]
    reset_at: str


class CacheSummary(BaseModel):
    path: str
    size_bytes: int


class ServerStatus(BaseModel):
    package_version: str
    python_version: str
    mcp_sdk_version: str
    settings: SettingsSummary
    quota: QuotaSummary
    cache: CacheSummary


def build_status(deps: Deps) -> ServerStatus:
    s = deps.settings
    db_path = Path(s.cache_dir) / DB_FILENAME
    size = sum(
        p.stat().st_size
        for p in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm"))
        if p.exists()
    )
    oauth_state = oauth.status(s)
    return ServerStatus(
        package_version=__version__,
        python_version=platform.python_version(),
        mcp_sdk_version=metadata.version("mcp"),
        settings=SettingsSummary(
            api_key_present=s.youtube_api_key is not None,
            oauth_configured=s.oauth_configured,
            oauth_logged_in=oauth_state["logged_in"],
            oauth_scopes=oauth_state["scopes"],
            allow_media_download=s.allow_media_download,
            allow_youtube_write=s.allow_youtube_write,
            quota_budget_percent=s.quota_budget_percent,
            proxy_configured=s.proxy_url is not None,
        ),
        quota=QuotaSummary(
            usage={k: BucketUsageModel(**v) for k, v in deps.ledger.usage().items()},
            reset_at=deps.ledger.reset_at().isoformat(),
        ),
        cache=CacheSummary(path=str(db_path), size_bytes=size),
    )


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(
        name="server_status",
        description=(
            "Show server configuration (flags only, never secrets), YouTube API quota used "
            "and remaining per bucket with the reset time (Pacific Time), cache location and "
            "size, and component versions. Local only: it makes no network call and costs no "
            "quota. Call it first when another tool fails or you are unsure what is set up: it "
            "shows whether a YouTube API key and OAuth login are present, whether media "
            "download and YouTube writes are enabled, and how much quota is left."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    async def server_status() -> ServerStatus:
        return build_status(deps)
