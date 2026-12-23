"""SQLite cache: connection setup, numbered migrations and a tiny TTL get/put helper."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from importlib import resources
from pathlib import Path
from typing import Any

DB_FILENAME = "cache.sqlite3"
BUSY_TIMEOUT_S = 10.0

# Whitelisted cache tables and their key columns (never interpolate caller-supplied names).
CACHE_TABLES: dict[str, tuple[str, ...]] = {
    "videos": ("video_id",),
    "caption_tracks": ("video_id",),
    "transcripts": ("video_id", "language", "kind", "translated_from"),
    "channels": ("lookup",),
    "comments": ("video_id", "request"),
    "local_transcripts": ("file_key", "model", "language"),
}


def _migrations() -> list[tuple[int, str]]:
    folder = resources.files("youtube_super_mcp.cache").joinpath("migrations")
    found = [
        (int(f.name.split("_", 1)[0]), f.read_text(encoding="utf-8"))
        for f in folder.iterdir()
        if f.name.endswith(".sql")
    ]
    return sorted(found)


def _enable_wal(conn: sqlite3.Connection) -> None:
    # The busy timeout does not cover this pragma: a second server starting at the same
    # time gets "database is locked" at once.
    deadline = time.monotonic() + BUSY_TIMEOUT_S
    while True:
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


def _statements(sql: str) -> Iterator[str]:
    pending = ""
    for line in sql.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.strip():
        yield pending


def _migrate(conn: sqlite3.Connection, version: int, sql: str) -> None:
    """Apply one migration and record it in a single transaction.

    Not `executescript`: it commits, so an interrupted run would leave tables without their
    version row. The version is re-read under the write lock: another process may have won.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        done = conn.execute("SELECT 1 FROM schema_version WHERE version = ?", (version,))
        if done.fetchone() is None:
            for statement in _statements(sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_version(version, applied_at) VALUES (?, ?)",
                (version, int(time.time())),
            )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def open_db(cache_dir: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) the cache database and apply pending migrations."""
    directory = Path(cache_dir)
    directory.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        directory / DB_FILENAME, timeout=BUSY_TIMEOUT_S, check_same_thread=False
    )
    _enable_wal(conn)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        "version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL)"
    )
    conn.commit()
    applied = {r[0] for r in conn.execute("SELECT version FROM schema_version")}
    for version, sql in _migrations():
        if version not in applied:
            _migrate(conn, version, sql)
    return conn


def _key_columns(table: str, key: tuple[str, ...]) -> tuple[str, ...]:
    columns = CACHE_TABLES.get(table)
    if columns is None:
        raise ValueError(f"{table!r} is not a cache table; use one of {sorted(CACHE_TABLES)}.")
    if len(key) != len(columns):
        raise ValueError(f"{table} key needs {len(columns)} values {columns}, got {len(key)}.")
    return columns


def get_cached(
    conn: sqlite3.Connection, table: str, key: tuple[str, ...], *, ttl_s: float, now: float
) -> Any | None:
    """Return the decoded payload if present and younger than `ttl_s`, else None."""
    columns = _key_columns(table, key)
    where = " AND ".join(f"{c} = ?" for c in columns)
    row = conn.execute(f"SELECT payload, fetched_at FROM {table} WHERE {where}", key).fetchone()  # noqa: S608
    if row is None or now - row[1] > ttl_s:
        return None
    return json.loads(row[0])


def put_cached(
    conn: sqlite3.Connection, table: str, key: tuple[str, ...], payload: Any, *, now: float
) -> None:
    """Insert or replace the payload (JSON-encoded) for `key`, stamped with `now`."""
    columns = _key_columns(table, key)
    cols = ", ".join((*columns, "payload", "fetched_at"))
    marks = ", ".join("?" for _ in range(len(columns) + 2))
    conn.execute(
        f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({marks})",  # noqa: S608
        (*key, json.dumps(payload, ensure_ascii=False), int(now)),
    )
    conn.commit()
