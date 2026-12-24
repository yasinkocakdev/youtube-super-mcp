import contextlib
import json
import multiprocessing
import sqlite3

import pytest

from youtube_super_mcp.cache import db
from youtube_super_mcp.cache.db import _migrations, get_cached, open_db, put_cached


def test_fresh_db(tmp_path):
    d = tmp_path / "nested" / "cache"
    conn = open_db(d)
    assert (d / "cache.sqlite3").exists()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"videos", "caption_tracks", "transcripts", "transcript_fts", "quota_ledger"} <= tables
    assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == max(
        v for v, _ in _migrations()
    )


def test_reopen_is_idempotent(tmp_path):
    conn = open_db(tmp_path)
    put_cached(conn, "videos", ("abc",), {"x": 1}, now=100)
    conn.close()
    conn2 = open_db(tmp_path)
    assert conn2.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == len(_migrations())
    assert get_cached(conn2, "videos", ("abc",), ttl_s=10, now=105) == {"x": 1}


def test_fts5_available(tmp_path):
    conn = open_db(tmp_path)
    conn.execute(
        "INSERT INTO transcript_fts(video_id, language, segment_id, start, text) "
        "VALUES ('v','en',0,1.5,'hello brave new world')"
    )
    rows = conn.execute("SELECT video_id FROM transcript_fts WHERE transcript_fts MATCH 'brave'")
    assert rows.fetchall() == [("v",)]


def test_transcripts_key_uses_empty_string_for_not_translated(tmp_path):
    conn = open_db(tmp_path)
    put_cached(conn, "transcripts", ("v", "en", "auto", ""), [1], now=1)
    put_cached(conn, "transcripts", ("v", "en", "auto", ""), [2], now=2)  # upsert, same key
    put_cached(conn, "transcripts", ("v", "tr", "auto", "en"), [3], now=2)
    assert conn.execute("SELECT COUNT(*) FROM transcripts").fetchone()[0] == 2
    assert get_cached(conn, "transcripts", ("v", "en", "auto", ""), ttl_s=100, now=3) == [2]


def test_ttl_expiry(tmp_path):
    conn = open_db(tmp_path)
    put_cached(conn, "caption_tracks", ("v",), {"a": 1}, now=1000)
    assert get_cached(conn, "caption_tracks", ("v",), ttl_s=60, now=1060) == {"a": 1}
    assert get_cached(conn, "caption_tracks", ("v",), ttl_s=60, now=1061) is None
    assert get_cached(conn, "caption_tracks", ("missing",), ttl_s=60, now=1000) is None


def test_payload_is_json_with_fetched_at(tmp_path):
    conn = open_db(tmp_path)
    put_cached(conn, "videos", ("v",), {"t": "é"}, now=42)
    payload, fetched = conn.execute("SELECT payload, fetched_at FROM videos").fetchone()
    assert json.loads(payload) == {"t": "é"} and fetched == 42


def test_table_whitelist_and_key_arity(tmp_path):
    conn = open_db(tmp_path)
    with pytest.raises(ValueError, match="not a cache table"):
        put_cached(conn, "videos; DROP TABLE videos", ("v",), 1, now=1)
    with pytest.raises(ValueError, match="not a cache table"):
        get_cached(conn, "quota_ledger", ("v",), ttl_s=1, now=1)
    with pytest.raises(ValueError, match="key"):
        put_cached(conn, "transcripts", ("v",), 1, now=1)
    assert isinstance(conn, sqlite3.Connection)


def test_phase4a_cache_tables_round_trip(tmp_path):
    conn = open_db(tmp_path / "c.sqlite")
    put_cached(conn, "channels", ("handle:@someone",), {"id": "UC1"}, now=100)
    put_cached(conn, "comments", ("abcdefghijk", "top|replies=0|limit=100"), [1, 2], now=100)
    assert get_cached(conn, "channels", ("handle:@someone",), ttl_s=10, now=105) == {"id": "UC1"}
    assert get_cached(
        conn, "comments", ("abcdefghijk", "top|replies=0|limit=100"), ttl_s=10, now=105
    ) == [1, 2]


def _open_behind_barrier(directory, barrier):
    barrier.wait()
    open_db(directory).close()


def test_processes_starting_together_on_an_empty_folder_all_open(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    for round_no in range(3):
        directory = tmp_path / str(round_no)
        barrier = ctx.Barrier(3, timeout=20)
        procs = [
            ctx.Process(target=_open_behind_barrier, args=(directory, barrier)) for _ in range(3)
        ]
        for p in procs:
            p.start()
        for p in procs:
            p.join(timeout=30)
        assert [p.exitcode for p in procs] == [0, 0, 0]


def test_failed_migration_leaves_nothing_behind_and_succeeds_later(tmp_path, monkeypatch):
    real = db._migrations()
    broken = "CREATE TABLE extra (x);\nINSERT INTO missing VALUES (1);\n"
    monkeypatch.setattr(db, "_migrations", lambda: [*real, (99, broken)])
    with pytest.raises(sqlite3.OperationalError, match="missing"):
        open_db(tmp_path)
    fixed = "CREATE TABLE extra (x);\nINSERT INTO extra VALUES (1);\n"
    monkeypatch.setattr(db, "_migrations", lambda: [*real, (99, fixed)])
    conn = open_db(tmp_path)
    assert conn.execute("SELECT COUNT(*) FROM extra").fetchone()[0] == 1
    assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 99


def test_database_left_half_migrated_by_older_versions_opens(tmp_path):
    raw = sqlite3.connect(tmp_path / "cache.sqlite3")
    for _, sql in _migrations():
        raw.executescript(sql)  # every table exists, no version row
    raw.close()
    conn = open_db(tmp_path)
    assert conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == len(_migrations())


@pytest.mark.parametrize("damage", ["not_a_database", "malformed"])
def test_damaged_cache_is_set_aside_and_replaced(tmp_path, capsys, damage):
    path = tmp_path / "cache.sqlite3"
    if damage == "not_a_database":
        path.write_bytes(b"garbage " * 500)
    else:
        open_db(tmp_path).close()
        data = bytearray(path.read_bytes())
        data[100:4096] = b"\xff" * 3996  # header intact, schema page destroyed
        path.write_bytes(bytes(data))
    original = path.read_bytes()
    (tmp_path / "cache.sqlite3-wal").write_bytes(b"old wal")
    (tmp_path / "cache.sqlite3-shm").write_bytes(b"old shm")

    conn = open_db(tmp_path)

    put_cached(conn, "videos", ("v",), 1, now=1)
    (kept,) = [
        p for p in tmp_path.glob("cache.sqlite3.corrupt-*") if not p.name.endswith(("-wal", "-shm"))
    ]
    assert kept.read_bytes() == original
    assert kept.with_name(kept.name + "-wal").read_bytes() == b"old wal"
    assert kept.with_name(kept.name + "-shm").exists()
    err = capsys.readouterr().err
    assert kept.name in err and err.count("\n") == 1


@pytest.mark.parametrize("message", ["database is locked", "attempt to write a readonly database"])
def test_locked_or_readonly_cache_is_not_set_aside(tmp_path, monkeypatch, message):
    open_db(tmp_path).close()

    def fail(conn):
        raise sqlite3.OperationalError(message)

    monkeypatch.setattr(db, "_enable_wal", fail)
    with pytest.raises(sqlite3.OperationalError):
        open_db(tmp_path)
    assert list(tmp_path.glob("*.corrupt-*")) == []


def test_migration_already_applied_by_another_process_is_not_run_again(tmp_path):
    # The list of applied versions is read before the lock: it can be stale by then.
    conn = open_db(tmp_path)
    db._migrate(conn, 1, "CREATE TABLE should_not_exist (x);")
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='should_not_exist'").fetchone()
    assert conn.in_transaction is False


def test_cache_replaced_while_waiting_for_the_lock_is_not_set_aside(tmp_path, monkeypatch):
    path = tmp_path / "cache.sqlite3"
    path.write_bytes(b"garbage " * 500)
    real_lock = db._recovery_lock

    @contextlib.contextmanager
    def lock_after_another_server_recovered(target):
        with real_lock(target):
            target.unlink()
            raw = sqlite3.connect(target)
            raw.execute("CREATE TABLE theirs (x)")
            raw.close()
            yield

    monkeypatch.setattr(db, "_recovery_lock", lock_after_another_server_recovered)
    conn = open_db(tmp_path)
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='theirs'").fetchone()
    assert list(tmp_path.glob("*.corrupt-*")) == []


def test_processes_starting_on_a_damaged_cache_keep_one_copy(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    (tmp_path / "cache.sqlite3").write_bytes(b"garbage " * 1000)
    barrier = ctx.Barrier(4, timeout=20)
    procs = [ctx.Process(target=_open_behind_barrier, args=(tmp_path, barrier)) for _ in range(4)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=30)
    assert [p.exitcode for p in procs] == [0, 0, 0, 0]
    assert len(list(tmp_path.glob("cache.sqlite3.corrupt-*"))) == 1
