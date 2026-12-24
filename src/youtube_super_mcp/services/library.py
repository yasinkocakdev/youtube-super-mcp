"""Local transcript library: index many videos once, then full-text search all of them."""

from __future__ import annotations

import contextlib
import sqlite3
import time
from collections.abc import Iterator

from pydantic import BaseModel

from youtube_super_mcp.core.formats import clock
from youtube_super_mcp.core.fts_query import build_match, fold_for_index
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import TimeLabel
from youtube_super_mcp.refs import parse_video_id, video_link
from youtube_super_mcp.services.channels import list_videos
from youtube_super_mcp.services.transcripts import Prefer, load_transcript
from youtube_super_mcp.services.videos import load_video_info

DEFAULT_MAX_PER_CALL = 20
MAX_MAX_PER_CALL = 100
MAX_SEARCH_LIMIT = 100
MAX_PER_VIDEO = 20
_SOFT_ERRORS = {
    ErrorCode.NO_TRANSCRIPT,
    ErrorCode.VIDEO_UNAVAILABLE,
    ErrorCode.LANGUAGE_NOT_AVAILABLE,
}


class IndexedVideo(BaseModel):
    video_id: str
    title: str | None
    language: str
    kind: str
    segment_count: int
    link: str


class FailedVideo(BaseModel):
    video_id: str
    code: str
    message: str


class IndexResult(BaseModel):
    indexed: list[IndexedVideo]
    skipped_already_indexed: list[str]
    failed: list[FailedVideo]
    pending: list[str]
    library_size: int
    message: str
    removed: list[str] = []  # only filled by remove_from_library via the tool
    not_found: list[str] = []


class RemoveResult(BaseModel):
    removed: list[str]
    not_found: list[str]
    library_size: int


class LibraryVideo(BaseModel):
    video_id: str
    title: str | None
    channel_title: str | None
    language: str
    kind: str
    segment_count: int
    duration_s: float | None
    indexed_at: int
    link: str


class LibraryHit(BaseModel):
    video_id: str
    title: str | None
    start: float
    text: str
    snippet: str
    link: str
    time: TimeLabel


class VideoMatchCount(BaseModel):
    video_id: str
    title: str | None
    total_matches: int


class SearchResult(BaseModel):
    query: str
    hits: list[LibraryHit]
    videos: list[VideoMatchCount]
    videos_matched: int
    library: list[LibraryVideo]
    library_size: int
    message: str


def _bad(message: str, hint: str) -> YTSMError:
    return YTSMError(ErrorCode.INVALID_ARGUMENT, message, hint)


@contextlib.contextmanager
def _saving(deps: Deps) -> Iterator[None]:
    """One transaction; a database that cannot be written leaves nothing partial."""
    try:
        with deps.db:
            yield
    except sqlite3.Error as exc:
        with contextlib.suppress(sqlite3.Error):
            deps.db.rollback()
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"The library could not be saved ({exc}).",
            "Free disk space or close other sessions using this server, then call again. "
            "Videos saved earlier are kept.",
            retryable=True,
        ) from exc


def _library_size(deps: Deps) -> int:
    return int(deps.db.execute("SELECT count(*) FROM library_videos").fetchone()[0])


def _delete_video(deps: Deps, video_id: str) -> None:
    db = deps.db
    db.execute("DELETE FROM transcript_fts WHERE video_id = ?", (video_id,))
    db.execute("DELETE FROM library_segments WHERE video_id = ?", (video_id,))
    db.execute("DELETE FROM library_videos WHERE video_id = ?", (video_id,))


async def _resolve(
    deps: Deps,
    video_refs: list[str] | None,
    source: str | None,
    ref: str | None,
    limit: int,
) -> list[tuple[str, str | None, str | None]]:
    """Ordered, de-duplicated (video_id, title, channel_title) of what to index."""
    if (video_refs is not None) == (source is not None):
        raise _bad(
            "Give exactly one of video_refs or source+ref.",
            "Pass a list of video URLs/IDs, or source='playlist'|'channel' with ref.",
        )
    found: dict[str, tuple[str | None, str | None]] = {}
    if video_refs is not None:
        for raw in video_refs:
            found.setdefault(parse_video_id(raw), (None, None))
    else:
        if source not in ("playlist", "channel") or not (ref or "").strip():
            raise _bad(
                "source must be 'playlist' or 'channel' and ref must be given.",
                "Example: source='playlist', ref='PL...'.",
            )
        listing = await list_videos(deps, source, ref or "", limit=limit)
        for item in listing.items:
            found.setdefault(item.video_id, (item.title, item.channel_title))
    return [(vid, t, c) for vid, (t, c) in found.items()]


async def _title(
    deps: Deps, video_id: str, title: str | None, channel: str | None
) -> tuple[str | None, str | None]:
    if title:
        return title, channel
    try:
        info = await load_video_info(deps, video_id)
    except Exception:  # noqa: BLE001 - a missing title must never fail the video
        return None, channel
    return info.title, channel or info.channel.title


async def index_videos(
    deps: Deps,
    *,
    video_refs: list[str] | None = None,
    source: str | None = None,
    ref: str | None = None,
    limit: int = 50,
    languages: list[str] | None = None,
    prefer: Prefer = "manual",
    refresh: bool = False,
    max_per_call: int = DEFAULT_MAX_PER_CALL,
) -> IndexResult:
    """Fetch and index transcripts; resumable (already indexed videos are skipped)."""
    if not 1 <= max_per_call <= MAX_MAX_PER_CALL:
        raise _bad(
            f"max_per_call {max_per_call} is out of range.",
            f"Use a value from 1 to {MAX_MAX_PER_CALL}.",
        )
    entries = await _resolve(deps, video_refs, source, ref, limit)
    indexed_ids = {r[0] for r in deps.db.execute("SELECT video_id FROM library_videos")}
    skipped = [] if refresh else [e[0] for e in entries if e[0] in indexed_ids]
    todo = [e for e in entries if refresh or e[0] not in indexed_ids]
    batch, overflow = todo[:max_per_call], todo[max_per_call:]

    indexed: list[IndexedVideo] = []
    failed: list[FailedVideo] = []
    pending = [e[0] for e in overflow]
    blocked = False
    for position, (video_id, listed_title, listed_channel) in enumerate(batch):
        try:
            result = await load_transcript(
                deps, video_id, languages=languages, prefer=prefer, refresh=refresh
            )
        except YTSMError as exc:
            if exc.code is ErrorCode.IP_BLOCKED:
                pending = [e[0] for e in batch[position:]] + pending
                blocked = True
                break
            failed.append(FailedVideo(video_id=video_id, code=exc.code.value, message=exc.message))
            continue
        title, channel = await _title(deps, video_id, listed_title, listed_channel)
        segments = result.segments
        with _saving(deps):  # one transaction per video
            _delete_video(deps, video_id)
            deps.db.executemany(
                "INSERT INTO transcript_fts(video_id, language, segment_id, start, text) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (video_id, result.meta.language, s.id, s.start, fold_for_index(s.text))
                    for s in segments
                ],
            )
            deps.db.executemany(
                "INSERT INTO library_segments(video_id, segment_id, text) VALUES (?, ?, ?)",
                [(video_id, s.id, s.text) for s in segments],
            )
            deps.db.execute(
                "INSERT INTO library_videos(video_id, title, channel_title, language, kind, "
                "segment_count, duration_s, indexed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    video_id,
                    title,
                    channel,
                    result.meta.language,
                    result.meta.kind,
                    len(segments),
                    max((s.end for s in segments), default=None),
                    int(time.time()),
                ),
            )
        indexed.append(
            IndexedVideo(
                video_id=video_id,
                title=title,
                language=result.meta.language,
                kind=result.meta.kind,
                segment_count=len(segments),
                link=video_link(video_id),
            )
        )

    message = f"Indexed {len(indexed)} video(s), {len(failed)} failed."
    if blocked:
        message += (
            " YouTube is blocking this IP, so the run stopped. Wait a while (or set "
            "YTSM_PROXY_URL), then call again with the same arguments: "
            f"{len(pending)} video(s) are still pending and indexed ones are skipped."
        )
    elif pending:
        message += (
            f" {len(pending)} video(s) are still pending: call again with the same arguments "
            "(already indexed videos are skipped)."
        )
    return IndexResult(
        indexed=indexed,
        skipped_already_indexed=skipped,
        failed=failed,
        pending=pending,
        library_size=_library_size(deps),
        message=message,
    )


def remove_from_library(deps: Deps, video_ids: list[str]) -> RemoveResult:
    removed: list[str] = []
    not_found: list[str] = []
    ids = list(dict.fromkeys(parse_video_id(v) for v in video_ids))
    with _saving(deps):
        for video_id in ids:
            exists = deps.db.execute(
                "SELECT 1 FROM library_videos WHERE video_id = ?", (video_id,)
            ).fetchone()
            (removed if exists else not_found).append(video_id)
            _delete_video(deps, video_id)
    return RemoveResult(removed=removed, not_found=not_found, library_size=_library_size(deps))


def _list_library(deps: Deps) -> list[LibraryVideo]:
    rows = deps.db.execute(
        "SELECT video_id, title, channel_title, language, kind, segment_count, duration_s, "
        "indexed_at FROM library_videos ORDER BY indexed_at DESC, video_id"
    ).fetchall()
    return [LibraryVideo(link=video_link(r[0]), **_row(r)) for r in rows]


def _row(r: tuple[object, ...]) -> dict[str, object]:
    keys = (
        "video_id",
        "title",
        "channel_title",
        "language",
        "kind",
        "segment_count",
        "duration_s",
        "indexed_at",
    )
    return dict(zip(keys, r, strict=True))


_SEARCH_SQL = """
WITH m AS (
    SELECT video_id, segment_id, start, bm25(transcript_fts) AS r,
           snippet(transcript_fts, 4, '[', ']', '...', 16) AS snip
    FROM transcript_fts WHERE transcript_fts MATCH ?{filter}
), ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY video_id ORDER BY r, start) AS rn,
           COUNT(*) OVER (PARTITION BY video_id) AS total
    FROM m
)
SELECT ranked.video_id, v.title, ranked.start, s.text, ranked.snip, ranked.total
FROM ranked
JOIN library_videos v ON v.video_id = ranked.video_id
JOIN library_segments s ON s.video_id = ranked.video_id AND s.segment_id = ranked.segment_id
WHERE ranked.rn <= ?
ORDER BY ranked.r, ranked.video_id, ranked.start
LIMIT ?
"""


def search_library(
    deps: Deps,
    query: str = "",
    *,
    limit: int = 20,
    video_ids: list[str] | None = None,
    per_video: int = 3,
) -> SearchResult:
    """Full-text search over indexed transcripts; an empty query lists the library."""
    if not 1 <= limit <= MAX_SEARCH_LIMIT:
        raise _bad(f"limit {limit} is out of range.", f"Use 1 to {MAX_SEARCH_LIMIT}.")
    if not 1 <= per_video <= MAX_PER_VIDEO:
        raise _bad(f"per_video {per_video} is out of range.", f"Use 1 to {MAX_PER_VIDEO}.")
    try:
        query.encode()
    except UnicodeEncodeError:  # a lone surrogate: SQLite cannot take it
        raise _bad(
            "The query has characters that are not valid text.", "Pass plain text."
        ) from None
    size = _library_size(deps)
    if not query.strip():
        return SearchResult(
            query=query,
            hits=[],
            videos=[],
            videos_matched=0,
            library=_list_library(deps),
            library_size=size,
            message=f"The library holds {size} video(s). Pass a query to search them.",
        )
    match = build_match(query)
    if match is None:
        return SearchResult(
            query=query,
            hits=[],
            videos=[],
            videos_matched=0,
            library=[],
            library_size=size,
            message="The query has no searchable words (only punctuation or operators).",
        )
    params: list[object] = [match]
    video_filter = ""
    if video_ids:
        ids = list(dict.fromkeys(parse_video_id(v) for v in video_ids))
        video_filter = f" AND video_id IN ({', '.join('?' for _ in ids)})"
        params.extend(ids)
    params.extend([per_video, limit])
    rows = deps.db.execute(_SEARCH_SQL.format(filter=video_filter), params).fetchall()
    hits = [
        LibraryHit(
            video_id=r[0],
            title=r[1],
            start=r[2],
            text=r[3],
            snippet=r[4],
            link=video_link(r[0], r[2]),
            time=clock(r[2]),
        )
        for r in rows
    ]
    counts: dict[str, VideoMatchCount] = {}
    for r in rows:
        counts.setdefault(r[0], VideoMatchCount(video_id=r[0], title=r[1], total_matches=r[5]))
    matched = int(
        deps.db.execute(
            "SELECT count(DISTINCT video_id) FROM transcript_fts "  # noqa: S608
            f"WHERE transcript_fts MATCH ?{video_filter}",
            params[:-2],
        ).fetchone()[0]
    )
    if matched > len(counts):
        summary = f"{len(hits)} hit(s) shown from {len(counts)} of {matched} matching video(s)."
    else:
        summary = f"{len(hits)} hit(s) in {matched} video(s)."
    return SearchResult(
        query=query,
        hits=hits,
        videos=list(counts.values()),
        videos_matched=matched,
        library=[],
        library_size=size,
        message=(
            summary
            if hits
            else "No matches. Try fewer words, a prefix like word*, or check the library "
            "with an empty query."
        ),
    )
