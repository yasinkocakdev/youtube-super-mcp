"""Own-channel analytics reports built on YouTube Analytics `reports.query`."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import parse_video_id
from youtube_super_mcp.sources.analytics_api import query_report

DEFAULT_LIMIT = 25
MAX_LIMIT = 200
DEFAULT_DAYS = 28

NOTE = "Analytics data lags about 2 to 3 days; the most recent days may be incomplete or missing."

_CORE = [
    "views",
    "estimatedMinutesWatched",
    "averageViewDuration",
    "averageViewPercentage",
    "subscribersGained",
    "subscribersLost",
    "likes",
    "comments",
    "shares",
]


class _Spec(BaseModel):
    metrics: list[str]
    dimensions: list[str] = []
    sort: str | None = None
    limited: bool = False  # honours maxResults


SPECS: dict[str, _Spec] = {
    "overview": _Spec(metrics=_CORE),
    "daily": _Spec(metrics=_CORE, dimensions=["day"], sort="day"),
    "top_videos": _Spec(
        metrics=[
            "views",
            "estimatedMinutesWatched",
            "averageViewDuration",
            "averageViewPercentage",
            "likes",
            "comments",
            "shares",
            "subscribersGained",
        ],
        dimensions=["video"],
        sort="-views",
        limited=True,
    ),
    "traffic_sources": _Spec(
        metrics=["views", "estimatedMinutesWatched"],
        dimensions=["insightTrafficSourceType"],
        sort="-views",
    ),
    "countries": _Spec(
        metrics=["views", "estimatedMinutesWatched", "averageViewDuration", "subscribersGained"],
        dimensions=["country"],
        sort="-views",
        limited=True,
    ),
    "retention": _Spec(
        metrics=["audienceWatchRatio", "relativeRetentionPerformance"],
        dimensions=["elapsedVideoTimeRatio"],
    ),
}


class Period(BaseModel):
    start_date: str
    end_date: str


class AnalyticsResult(BaseModel):
    report: str
    period: Period
    columns: list[str]
    rows: list[dict[str, Any]]
    note: str


def _today() -> date:
    return date.today()


def _parse_date(name: str, raw: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"{name}={raw[:80]!r} is not a valid date.",
            "Use ISO format YYYY-MM-DD, e.g. 2026-01-31.",
        ) from None


async def run_report(
    deps: Deps,
    report: str,
    start_date: str | None = None,
    end_date: str | None = None,
    video: str | None = None,
    limit: int = DEFAULT_LIMIT,
    *,
    today: date | None = None,
    today_fn: Callable[[], date] = _today,
) -> AnalyticsResult:
    spec = SPECS.get(report)
    if spec is None:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"Unknown report {report[:80]!r}.",
            "Use one of: " + ", ".join(SPECS) + ".",
        )
    if not 1 <= limit <= MAX_LIMIT:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"limit must be between 1 and {MAX_LIMIT}, got {limit}.",
            f"Pass a limit from 1 to {MAX_LIMIT}.",
        )
    if report == "retention" and not video:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "The retention report needs a video.",
            "Pass video=<video URL or ID> (retention is reported for one video at a time).",
        )
    if report == "top_videos" and video:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "top_videos ranks all videos and cannot be filtered by video.",
            "Remove the video argument, or use the overview/daily report for one video.",
        )
    video_id = parse_video_id(video) if video else None

    ref = today or today_fn()
    end = _parse_date("end_date", end_date) if end_date else ref - timedelta(days=1)
    start = (
        _parse_date("start_date", start_date)
        if start_date
        else end - timedelta(days=DEFAULT_DAYS - 1)
    )
    if start > end:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"start_date {start} is after end_date {end}.",
            "Pass start_date on or before end_date.",
        )

    body = await query_report(
        deps,
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        metrics=spec.metrics,
        dimensions=spec.dimensions or None,
        filters=f"video=={video_id}" if video_id else None,
        sort=spec.sort,
        max_results=limit if spec.limited else None,
    )
    columns = [str(h["name"]) for h in body.get("columnHeaders", [])]
    rows = [dict(zip(columns, row, strict=False)) for row in body.get("rows") or []]
    return AnalyticsResult(
        report=report,
        period=Period(start_date=start.isoformat(), end_date=end.isoformat()),
        columns=columns,
        rows=rows,
        note=NOTE,
    )
