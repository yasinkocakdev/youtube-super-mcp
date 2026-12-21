"""SQLite cache: connection setup, numbered migrations and a tiny TTL get/put helper."""

from __future__ import annotations

import json
import sqlite3
import time
from importlib import resources
from pathlib import Path
from typing import Any

DB_FILENAME = "cache.sqlite3"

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


def open_db(cache_dir: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) the cache database and apply pending migrations."""
    directory = Path(cache_dir)
    directory.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(directory / DB_FILENAME, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        "version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL)"
    )
    conn.commit()
    applied = {r[0] for r in conn.execute("SELECT version FROM schema_version")}
    for version, sql in _migrations():
        if version in applied:
            continue
        conn.executescript(sql)  # DDL; commits implicitly
        conn.execute(
            "INSERT INTO schema_version(version, applied_at) VALUES (?, ?)",
            (version, int(time.time())),
        )
        conn.commit()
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
