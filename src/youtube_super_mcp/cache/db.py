"""SQLite cache: connection setup, numbered migrations and a tiny TTL get/put helper."""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import sys
import time
from collections.abc import Iterator
from importlib import resources
from pathlib import Path
from typing import Any

_log = logging.getLogger(__name__)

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


def _prepare(conn: sqlite3.Connection) -> None:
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


def _is_damaged(exc: sqlite3.DatabaseError) -> bool:
    """Not a database or malformed; never "locked", "readonly" or a full disk."""
    code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
    return code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def _free_name(path: Path) -> Path:
    stem = f"{path.name}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}"
    target = path.with_name(stem)
    number = 1
    while target.exists():
        number += 1
        target = path.with_name(f"{stem}-{number}")
    return target


def _sibling(path: Path, suffix: str) -> Path:
    return path.with_name(path.name + suffix)


def _read_sidecars(path: Path) -> dict[str, bytes]:
    found = {}
    for suffix in ("-wal", "-shm"):
        with contextlib.suppress(FileNotFoundError):
            found[suffix] = _sibling(path, suffix).read_bytes()
    return found


def _set_aside(path: Path, sidecars: dict[str, bytes]) -> None:
    """Rename a damaged cache (never delete it: it holds the library and stats history)."""
    target = _free_name(path)
    for suffix, data in sidecars.items():
        _sibling(target, suffix).write_bytes(data)
    for suffix in ("-wal", "-shm"):
        _sibling(path, suffix).unlink(missing_ok=True)
    path.replace(target)
    print(
        f"youtube-super-mcp: the cache database was damaged; it is kept as {target} "
        "and a new one was created.",
        file=sys.stderr,
    )


@contextlib.contextmanager
def _recovery_lock(path: Path) -> Iterator[None]:
    """One process at a time. The lock is a second SQLite file, so the OS releases it when
    its owner dies, on every platform."""
    lock = sqlite3.connect(_sibling(path, ".lock"), timeout=BUSY_TIMEOUT_S)
    try:
        lock.execute("BEGIN EXCLUSIVE")
        yield
    finally:
        lock.close()


def _connect(path: Path) -> sqlite3.Connection:
    """Open and migrate. A damaged file raises, with its -wal/-shm bytes on the exception:
    closing the connection can delete those files."""
    conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_S, check_same_thread=False)
    try:
        _prepare(conn)
    except sqlite3.DatabaseError as exc:
        if _is_damaged(exc):
            exc.sidecars = _read_sidecars(path)  # type: ignore[attr-defined]
        conn.close()
        raise
    except BaseException:
        conn.close()
        raise
    return conn


def _open(path: Path) -> sqlite3.Connection:
    try:
        return _connect(path)
    except sqlite3.DatabaseError as exc:
        if not _is_damaged(exc):
            raise
        seen: dict[str, bytes] = getattr(exc, "sidecars", {})
    with _recovery_lock(path):
        # Another server may have recovered while we waited: look again before renaming.
        try:
            return _connect(path)
        except sqlite3.DatabaseError as exc:
            if not _is_damaged(exc):
                raise
            _set_aside(path, getattr(exc, "sidecars", {}) | seen)
        return _connect(path)


def open_db(cache_dir: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) the cache database and apply pending migrations."""
    directory = Path(cache_dir)
    directory.mkdir(parents=True, exist_ok=True)
    return _open(directory / DB_FILENAME)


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
    """Return the decoded payload if present, readable and younger than `ttl_s`, else None."""
    columns = _key_columns(table, key)
    where = " AND ".join(f"{c} = ?" for c in columns)
    row = conn.execute(f"SELECT payload, fetched_at FROM {table} WHERE {where}", key).fetchone()  # noqa: S608
    if row is None or now - row[1] > ttl_s:
        return None
    try:
        return json.loads(row[0])
    except (ValueError, TypeError):
        return None


def put_cached(
    conn: sqlite3.Connection, table: str, key: tuple[str, ...], payload: Any, *, now: float
) -> None:
    """Insert or replace the payload (JSON-encoded) for `key`, stamped with `now`.

    A database that cannot be written (full, locked, read-only) is only logged: the caller
    already has the result.
    """
    columns = _key_columns(table, key)
    cols = ", ".join((*columns, "payload", "fetched_at"))
    marks = ", ".join("?" for _ in range(len(columns) + 2))
    values = (*key, json.dumps(payload, ensure_ascii=False), int(now))
    try:
        conn.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({marks})", values)  # noqa: S608
        conn.commit()
    except sqlite3.OperationalError as exc:
        with contextlib.suppress(sqlite3.Error):
            conn.rollback()
        _log.warning("could not write to the cache (%s table): %s", table, exc)
