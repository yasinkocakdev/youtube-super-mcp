"""Trending videos and locally tracked public statistics snapshots."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from youtube_super_mcp.core.chapters import duration_or_none, int_or_none
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import parse_video_id, shown, video_link
from youtube_super_mcp.services.videos import SHORT_MAX_S
from youtube_super_mcp.sources.channels_api import fetch_video_details
from youtube_super_mcp.sources.data_api import items_of
from youtube_super_mcp.sources.trending_api import fetch_trending_page

DEFAULT_TRENDING_LIMIT = 25
MAX_TRENDING_LIMIT = 200
MAX_SNAPSHOT_VIDEOS = 500
_REGION = re.compile(r"[A-Za-z]{2}")


class TrendingItem(BaseModel):
    rank: int
    video_id: str
    title: str | None
    channel_id: str | None
    channel_title: str | None
    published_at: str | None
    duration_s: int | None
    views: int | None
    likes: int | None
    comments: int | None
    link: str
    is_short: bool | None


class Trending(BaseModel):
    region_code: str
    category_id: str | None
    items: list[TrendingItem]
    quota: dict[str, int]


class StatRow(BaseModel):
    video_id: str
    taken_at: int
    views: int | None
    likes: int | None
    comments: int | None


class SnapshotResult(BaseModel):
    taken_at: int
    stored: list[StatRow]
    not_found: list[str]
    quota: dict[str, int]


class Delta(BaseModel):
    from_taken_at: int
    to_taken_at: int
    hours_elapsed: float
    views_gained: int | None
    likes_gained: int | None
    comments_gained: int | None
    views_per_day: float | None


class VideoHistory(BaseModel):
    video_id: str
    link: str
    snapshots: list[StatRow]
    deltas: list[Delta]
    overall: Delta | None


class History(BaseModel):
    videos: list[VideoHistory]
    no_data: list[str]


class TrackStatsResult(BaseModel):
    """Result of `track_stats`: snapshot fields or history fields, depending on `mode`."""

    mode: str
    taken_at: int | None = None
    stored: list[StatRow] | None = None
    not_found: list[str] | None = None
    quota: dict[str, int] | None = None
    videos: list[VideoHistory] | None = None
    no_data: list[str] | None = None


def _bad_arg(message: str, hint: str) -> YTSMError:
    return YTSMError(ErrorCode.INVALID_ARGUMENT, message, hint)


def _used(deps: Deps) -> dict[str, int]:
    return {bucket: u["used"] for bucket, u in deps.ledger.usage().items()}


def _quota_diff(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    return {b: after[b] - before[b] for b in after if after[b] != before[b]}


def _trending_item(rank: int, item: dict[str, Any]) -> TrendingItem:
    video_id = str(item["id"])
    snippet = item.get("snippet", {})
    stats = item.get("statistics", {})
    duration = duration_or_none(item.get("contentDetails", {}).get("duration"))
    return TrendingItem(
        rank=rank,
        video_id=video_id,
        title=snippet.get("title"),
        channel_id=snippet.get("channelId"),
        channel_title=snippet.get("channelTitle"),
        published_at=snippet.get("publishedAt"),
        duration_s=duration,
        views=int_or_none(stats.get("viewCount")),
        likes=int_or_none(stats.get("likeCount")),
        comments=int_or_none(stats.get("commentCount")),
        link=video_link(video_id),
        # Project rule: only "longer than 180 s" proves a video is not a Short.
        is_short=False if duration is not None and duration > SHORT_MAX_S else None,
    )


async def get_trending(
    deps: Deps,
    region_code: str = "US",
    category_id: str | None = None,
    limit: int = DEFAULT_TRENDING_LIMIT,
) -> Trending:
    """Most popular videos of a region (1 quota unit per 50 videos), ranked from 1."""
    region = region_code.strip()
    if not _REGION.fullmatch(region):
        raise _bad_arg(
            f"region_code {shown(region_code)!r} is not a two-letter country code.",
            "Use an ISO 3166-1 alpha-2 code such as US, GB, DE or TR.",
        )
    region = region.upper()
    if not 1 <= limit <= MAX_TRENDING_LIMIT:
        raise _bad_arg(
            f"limit {limit} is out of range.", f"Use a limit from 1 to {MAX_TRENDING_LIMIT}."
        )
    category = category_id.strip() if category_id else None
    if category is not None and not category.isdigit():
        raise _bad_arg(
            f"category_id {shown(category)!r} is not a numeric category ID.",
            "Use a YouTube video category ID such as 10 (Music) or 20 (Gaming).",
        )

    before = _used(deps)
    items: list[TrendingItem] = []
    token: str | None = None
    while len(items) < limit:
        body = await fetch_trending_page(deps, region, category or None, token)
        for raw in items_of(body, f"the trending videos of {region}"):
            if len(items) == limit:
                break
            items.append(_trending_item(len(items) + 1, raw))
        token = body.get("nextPageToken")
        if not token:
            break
    return Trending(
        region_code=region,
        category_id=category or None,
        items=items,
        quota=_quota_diff(before, _used(deps)),
    )


def _parse_refs(video_refs: list[str]) -> list[str]:
    ids: list[str] = []
    for ref in video_refs:
        video_id = parse_video_id(ref)
        if video_id not in ids:
            ids.append(video_id)
    return ids


async def snapshot(
    deps: Deps,
    video_refs: list[str],
    *,
    now: Callable[[], float] = time.time,
) -> SnapshotResult:
    """Record the current public view/like/comment counts of 1..500 videos."""
    if not 1 <= len(video_refs) <= MAX_SNAPSHOT_VIDEOS:
        raise _bad_arg(
            f"Got {len(video_refs)} videos; a snapshot takes 1 to {MAX_SNAPSHOT_VIDEOS}.",
            "Split the list into several calls.",
        )
    ids = _parse_refs(video_refs)
    before = _used(deps)
    found = await fetch_video_details(deps, ids)
    taken_at = int(now())
    stored: list[StatRow] = []
    for video_id in ids:
        item = found.get(video_id)
        if item is None:
            continue
        stats = item.get("statistics", {})
        # likeCount is absent when the owner hides likes; commentCount when comments are off.
        stored.append(
            StatRow(
                video_id=video_id,
                taken_at=taken_at,
                views=int_or_none(stats.get("viewCount")),
                likes=int_or_none(stats.get("likeCount")),
                comments=int_or_none(stats.get("commentCount")),
            )
        )
    deps.db.executemany(
        "INSERT OR REPLACE INTO video_stats(video_id, taken_at, views, likes, comments) "
        "VALUES (?, ?, ?, ?, ?)",
        [(r.video_id, r.taken_at, r.views, r.likes, r.comments) for r in stored],
    )
    deps.db.commit()
    return SnapshotResult(
        taken_at=taken_at,
        stored=stored,
        not_found=[v for v in ids if v not in found],
        quota=_quota_diff(before, _used(deps)),
    )


def parse_since(since: str) -> int:
    """ISO date or datetime to epoch seconds; naive values are taken as UTC."""
    try:
        moment = datetime.fromisoformat(since.strip().replace("Z", "+00:00"))
    except ValueError:
        raise _bad_arg(
            f"since {shown(since)!r} is not an ISO date or time.",
            "Use e.g. 2026-01-31 or 2026-01-31T12:00:00Z.",
        ) from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return int(moment.timestamp())


def _gain(new: int | None, old: int | None) -> int | None:
    return new - old if new is not None and old is not None else None


def _delta(a: StatRow, b: StatRow) -> Delta:
    hours = (b.taken_at - a.taken_at) / 3600
    views = _gain(b.views, a.views)
    return Delta(
        from_taken_at=a.taken_at,
        to_taken_at=b.taken_at,
        hours_elapsed=round(hours, 2),
        views_gained=views,
        likes_gained=_gain(b.likes, a.likes),
        comments_gained=_gain(b.comments, a.comments),
        views_per_day=round(views / (hours / 24), 1) if views is not None and hours > 0 else None,
    )


def history(deps: Deps, video_refs: list[str], since: str | None = None) -> History:
    """Stored snapshots per video with deltas between neighbours and first to last. No network."""
    if not 1 <= len(video_refs) <= MAX_SNAPSHOT_VIDEOS:
        raise _bad_arg(
            f"Got {len(video_refs)} videos; history takes 1 to {MAX_SNAPSHOT_VIDEOS}.",
            "Split the list into several calls.",
        )
    ids = _parse_refs(video_refs)
    since_ts = parse_since(since) if since else None
    videos: list[VideoHistory] = []
    no_data: list[str] = []
    for video_id in ids:
        rows = [
            StatRow(video_id=video_id, taken_at=r[0], views=r[1], likes=r[2], comments=r[3])
            for r in deps.db.execute(
                "SELECT taken_at, views, likes, comments FROM video_stats "
                "WHERE video_id = ? AND taken_at >= ? ORDER BY taken_at",
                (video_id, since_ts if since_ts is not None else 0),
            )
        ]
        if not rows:
            no_data.append(video_id)
            continue
        videos.append(
            VideoHistory(
                video_id=video_id,
                link=video_link(video_id),
                snapshots=rows,
                deltas=[_delta(a, b) for a, b in zip(rows, rows[1:], strict=False)],
                overall=_delta(rows[0], rows[-1]) if len(rows) > 1 else None,
            )
        )
    return History(videos=videos, no_data=no_data)
