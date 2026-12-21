"""YouTube Analytics API `reports.query` for the user's own channel (OAuth Bearer token).

Analytics has its own quota; nothing here is recorded in the Data API ledger.
"""

from __future__ import annotations

from typing import Any

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.sources.oauth import authorized_json

REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"


async def query_report(
    deps: Deps,
    *,
    start_date: str,
    end_date: str,
    metrics: list[str],
    dimensions: list[str] | None = None,
    filters: str | None = None,
    sort: str | None = None,
    max_results: int | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "ids": "channel==MINE",
        "startDate": start_date,
        "endDate": end_date,
        "metrics": ",".join(metrics),
    }
    if dimensions:
        params["dimensions"] = ",".join(dimensions)
    if filters:
        params["filters"] = filters
    if sort:
        params["sort"] = sort
    if max_results is not None:
        params["maxResults"] = max_results
    return await authorized_json(
        deps, "GET", REPORTS_URL, subject="the Analytics report", params=params
    )
