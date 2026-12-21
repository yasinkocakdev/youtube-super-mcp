"""Dependency container shared by all tool modules."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from youtube_super_mcp.cache.db import open_db
from youtube_super_mcp.config import Settings
from youtube_super_mcp.guards.quota import QuotaLedger
from youtube_super_mcp.guards.ratelimit import CircuitBreaker, RateLimiter

HttpClientFactory = Callable[[], httpx.AsyncClient]


@dataclass
class Deps:
    """Everything a tool needs. Build with `build_deps`; tests may construct it directly."""

    settings: Settings
    db: sqlite3.Connection
    ledger: QuotaLedger
    limiter: RateLimiter
    breaker: CircuitBreaker
    http_client_factory: HttpClientFactory
    # Single-use confirmations for writes to YouTube (id -> pending action). Memory only.
    pending_actions: dict[str, Any] = field(default_factory=dict)


def make_http_client_factory(settings: Settings) -> HttpClientFactory:
    """Factory of fresh `httpx.AsyncClient`s (use as `async with deps.http_client_factory()`).

    A proxy is used only when YTSM_PROXY_URL is set.
    """

    def factory() -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(15.0),
            proxy=settings.proxy_url,
            headers={"User-Agent": "youtube-super-mcp"},
            follow_redirects=True,
        )

    return factory


def build_deps(settings: Settings, *, now: Callable[[], datetime] | None = None) -> Deps:
    db = open_db(settings.cache_dir)
    ledger = QuotaLedger(db, settings.quota_budget_percent, now=now or (lambda: datetime.now(UTC)))
    return Deps(
        settings=settings,
        db=db,
        ledger=ledger,
        limiter=RateLimiter(settings.timedtext_rps),
        breaker=CircuitBreaker(),
        http_client_factory=make_http_client_factory(settings),
    )
