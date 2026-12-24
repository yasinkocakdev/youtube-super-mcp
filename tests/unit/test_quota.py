import sqlite3
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from youtube_super_mcp.cache.db import open_db
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.quota import COSTS, QuotaLedger

PT = ZoneInfo("America/Los_Angeles")


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


class Clock:
    def __init__(self, dt: datetime):
        self.dt = dt

    def __call__(self) -> datetime:
        return self.dt


@pytest.fixture
def conn(tmp_path):
    return open_db(tmp_path)


def make(conn, pct=100, dt=None):
    clock = Clock(dt or utc(2026, 12, 16, 18, 0))
    return QuotaLedger(conn, pct, now=clock), clock


def test_cost_table():
    one = [
        "videos.list", "channels.list", "playlistItems.list", "playlists.list",
        "commentThreads.list", "comments.list", "videoCategories.list", "i18nLanguages.list",
    ]  # fmt: skip
    for m in one:
        assert COSTS[m] == ("general", 1)
    assert COSTS["captions.list"] == ("general", 50)
    assert COSTS["captions.download"] == ("general", 200)
    assert COSTS["commentThreads.insert"] == ("general", 50)
    assert COSTS["comments.insert"] == ("general", 50)
    assert COSTS["search.list"] == ("search", 1)
    assert COSTS["videos.insert"] == ("upload", 1)


def test_record_and_usage(conn):
    led, _ = make(conn)
    led.record("videos.list")
    led.record("captions.download")
    led.record("search.list")
    u = led.usage()
    assert u["general"] == {"used": 201, "limit": 10000, "remaining": 9799}
    assert u["search"] == {"used": 1, "limit": 100, "remaining": 99}
    assert u["upload"] == {"used": 0, "limit": 100, "remaining": 100}
    row = conn.execute("SELECT units, calls FROM quota_ledger WHERE bucket='general'").fetchone()
    assert row == (201, 2)


def test_unknown_method_is_programming_error(conn):
    led, _ = make(conn)
    with pytest.raises(ValueError, match="nope.list"):
        led.check("nope.list")
    with pytest.raises(ValueError):
        led.record("nope.list")


def test_check_blocks_when_over_budget(conn):
    led, _ = make(conn, pct=1)  # 100 units of general
    for _ in range(2):
        led.record("captions.list")  # 100 units
    with pytest.raises(YTSMError) as ei:
        led.check("videos.list")
    e = ei.value
    assert e.code is ErrorCode.QUOTA_EXCEEDED and e.retryable is False
    assert "2026-12-17" in e.message and "Pacific" in e.message


def test_check_allows_exactly_to_limit(conn):
    led, _ = make(conn, pct=1)
    led.record("captions.list")
    led.check("captions.list")  # 50 + 50 == 100, allowed
    led.record("captions.list")
    with pytest.raises(YTSMError):
        led.check("videos.list")


def test_search_bucket_100_calls(conn):
    led, _ = make(conn)
    for _ in range(100):
        led.check("search.list")
        led.record("search.list")
    with pytest.raises(YTSMError) as ei:
        led.check("search.list")
    assert ei.value.code is ErrorCode.QUOTA_EXCEEDED
    led.check("videos.list")  # other buckets unaffected


def test_budget_percent_applies_to_every_bucket(conn):
    led, _ = make(conn, pct=50)
    assert led.usage()["general"]["limit"] == 5000
    assert led.usage()["search"]["limit"] == 50


def test_invalid_budget(conn):
    for bad in (0, 101):
        with pytest.raises(ValueError):
            QuotaLedger(conn, bad)


def test_day_pt_rollover_summer(conn):
    led, _ = make(conn)
    assert led.day_pt(utc(2026, 6, 15, 6, 59, 59)) == "2026-06-14"  # 23:59:59 PDT
    assert led.day_pt(utc(2026, 6, 15, 7, 0, 0)) == "2026-06-15"  # 00:00 PDT


def test_day_pt_rollover_winter(conn):
    led, _ = make(conn)
    assert led.day_pt(utc(2026, 12, 16, 7, 59, 59)) == "2026-12-15"
    assert led.day_pt(utc(2026, 12, 16, 8, 0, 0)) == "2026-12-16"


def test_reset_at_is_next_pt_midnight_aware(conn):
    led, _ = make(conn)
    r = led.reset_at(utc(2026, 12, 16, 18, 0))
    assert r.tzinfo is not None and r.utcoffset() is not None
    assert r == datetime(2026, 12, 17, 0, 0, tzinfo=PT)
    assert r.astimezone(UTC) == utc(2026, 12, 17, 8, 0)


def test_reset_at_across_dst_spring_forward(conn):
    led, _ = make(conn)
    # 2026-03-08 is a 23 hour day in PT; midnight after it is PDT (UTC-7).
    r = led.reset_at(utc(2026, 3, 8, 20, 0))
    assert r.astimezone(UTC) == utc(2026, 3, 9, 7, 0)
    # Exactly at midnight, the reset is the following midnight.
    assert led.reset_at(utc(2026, 3, 9, 7, 0)).astimezone(UTC) == utc(2026, 3, 10, 7, 0)


def test_reset_at_across_dst_fall_back(conn):
    led, _ = make(conn)
    # 2026-11-01 is a 25 hour day; next midnight is PST (UTC-8).
    assert led.reset_at(utc(2026, 11, 1, 12, 0)).astimezone(UTC) == utc(2026, 11, 2, 8, 0)


def test_usage_resets_on_new_day(conn):
    led, clock = make(conn, dt=utc(2026, 12, 16, 7, 0))  # 23:00 PST on 12-15
    led.record("captions.download")
    assert led.usage()["general"]["used"] == 200
    clock.dt = utc(2026, 12, 16, 8, 0)  # PT midnight
    assert led.usage()["general"]["used"] == 0


def test_persistence_across_instances(conn):
    a, _ = make(conn)
    a.record("captions.download")
    b, _ = make(conn)
    assert b.usage()["general"]["used"] == 200


def test_naive_datetime_rejected(conn):
    led, _ = make(conn)
    with pytest.raises(ValueError, match="timezone"):
        led.day_pt(datetime(2026, 1, 1))


class DiskFull:
    """A connection whose writes fail the way a full disk does."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, *args):
        if sql.startswith("INSERT"):
            raise sqlite3.OperationalError("database or disk is full")
        return self.conn.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self.conn, name)


@pytest.mark.parametrize("how", ["full", "locked", "read_only"])
def test_usage_is_still_counted_when_it_cannot_be_written(conn, tmp_path, caplog, how):
    led, _ = make(DiskFull(conn) if how == "full" else conn, pct=1)
    other = None
    if how == "locked":
        conn.execute("PRAGMA busy_timeout=0")
        other = sqlite3.connect(tmp_path / "cache.sqlite3")
        other.execute("BEGIN IMMEDIATE")
    elif how == "read_only":
        conn.execute("PRAGMA query_only=ON")

    led.record("captions.list")
    led.record("captions.list")

    assert led.usage()["general"]["used"] == 100
    with pytest.raises(YTSMError):
        led.check("videos.list")
    assert conn.in_transaction is False
    assert "quota" in caplog.text
    if other is not None:
        other.close()
