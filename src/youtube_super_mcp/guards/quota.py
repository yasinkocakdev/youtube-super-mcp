"""YouTube Data API quota ledger (costs verified 2026-12-16, architecture section 6)."""

from __future__ import annotations

import contextlib
import logging
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TypedDict
from zoneinfo import ZoneInfo

from youtube_super_mcp.errors import ErrorCode, YTSMError

_log = logging.getLogger(__name__)

PT = ZoneInfo("America/Los_Angeles")

# Daily limit per bucket. `search` and `upload` count calls (1 unit each).
BUCKET_LIMITS: dict[str, int] = {"general": 10_000, "search": 100, "upload": 100}

# method -> (bucket, units)
COSTS: dict[str, tuple[str, int]] = {
    "videos.list": ("general", 1),
    "channels.list": ("general", 1),
    "playlistItems.list": ("general", 1),
    "playlists.list": ("general", 1),
    "commentThreads.list": ("general", 1),
    "comments.list": ("general", 1),
    "videoCategories.list": ("general", 1),
    "i18nLanguages.list": ("general", 1),
    "captions.list": ("general", 50),
    "captions.download": ("general", 200),
    "commentThreads.insert": ("general", 50),
    "comments.insert": ("general", 50),
    "search.list": ("search", 1),
    "videos.insert": ("upload", 1),
}


class BucketUsage(TypedDict):
    used: int
    limit: int
    remaining: int


def _utcnow() -> datetime:
    return datetime.now(UTC)


class QuotaLedger:
    """Tracks API units per Pacific-time day and bucket in the `quota_ledger` table."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        budget_percent: int = 100,
        *,
        now: Callable[[], datetime] = _utcnow,
    ) -> None:
        if not 1 <= budget_percent <= 100:
            raise ValueError("budget_percent must be between 1 and 100")
        self._conn = conn
        self._budget = budget_percent
        self._now = now
        # Units the database refused to take, kept so the budget still holds in this process.
        self._unsaved: dict[tuple[str, str], int] = {}

    @staticmethod
    def _pt(dt: datetime) -> datetime:
        if dt.tzinfo is None:
            raise ValueError("datetime must be timezone-aware")
        return dt.astimezone(PT)

    def day_pt(self, now: datetime | None = None) -> str:
        """The Pacific-time calendar day (YYYY-MM-DD) that quota is counted against."""
        return self._pt(now or self._now()).date().isoformat()

    def reset_at(self, now: datetime | None = None) -> datetime:
        """Next Pacific-time midnight (aware datetime)."""
        local = self._pt(now or self._now())
        tomorrow = local.date() + timedelta(days=1)
        return datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=PT)

    def _limit(self, bucket: str) -> int:
        return BUCKET_LIMITS[bucket] * self._budget // 100

    def _used(self, bucket: str) -> int:
        row = self._conn.execute(
            "SELECT units FROM quota_ledger WHERE day_pt = ? AND bucket = ?",
            (self.day_pt(), bucket),
        ).fetchone()
        stored = int(row[0]) if row else 0
        return stored + self._unsaved.get((self.day_pt(), bucket), 0)

    @staticmethod
    def _cost(method: str) -> tuple[str, int]:
        try:
            return COSTS[method]
        except KeyError:
            raise ValueError(f"Unknown YouTube API method {method!r}; add it to COSTS.") from None

    def check(self, method: str) -> None:
        """Raise QUOTA_EXCEEDED if `method` would push its bucket past the budget."""
        bucket, units = self._cost(method)
        used, limit = self._used(bucket), self._limit(bucket)
        if used + units > limit:
            reset = self.reset_at()
            raise YTSMError(
                ErrorCode.QUOTA_EXCEEDED,
                f"The daily YouTube API quota for the '{bucket}' bucket is used up "
                f"({used}/{limit} units, budget {self._budget}%). It resets at midnight "
                f"Pacific Time ({reset.isoformat(timespec='minutes')}).",
                "Wait for the reset, raise YTSM_QUOTA_BUDGET (max 100), or use cached data.",
                retryable=False,
            )

    def record(self, method: str) -> None:
        """Add the cost of `method` to today's usage (in memory if it cannot be written)."""
        bucket, units = self._cost(method)
        day = self.day_pt()
        try:
            self._conn.execute(
                "INSERT INTO quota_ledger(day_pt, bucket, units, calls) VALUES (?, ?, ?, 1) "
                "ON CONFLICT(day_pt, bucket) DO UPDATE SET "
                "units = units + excluded.units, calls = calls + 1",
                (day, bucket, units),
            )
            self._conn.commit()
        except sqlite3.OperationalError as exc:
            with contextlib.suppress(sqlite3.Error):
                self._conn.rollback()
            self._unsaved[day, bucket] = self._unsaved.get((day, bucket), 0) + units
            _log.warning("could not write the quota count, keeping it in memory: %s", exc)

    def usage(self) -> dict[str, BucketUsage]:
        """Per-bucket used / limit (after budget) / remaining for the current PT day."""
        out: dict[str, BucketUsage] = {}
        for bucket in BUCKET_LIMITS:
            used, limit = self._used(bucket), self._limit(bucket)
            out[bucket] = {"used": used, "limit": limit, "remaining": max(0, limit - used)}
        return out
