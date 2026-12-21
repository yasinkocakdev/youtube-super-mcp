import json
from datetime import date

import httpx
import pytest
import respx
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import analytics as svc
from youtube_super_mcp.sources import oauth
from youtube_super_mcp.sources.analytics_api import REPORTS_URL

ACCESS = "ya29.ACCESS_TOKEN_SECRET"
V = "abcdefghijk"


@pytest.fixture
def deps(tmp_path):
    settings = Settings(
        cache_dir=str(tmp_path / "c"),
        oauth_client_id="id",
        oauth_client_secret="secret",
        token_path=str(tmp_path / "cfg" / "t.json"),
    )
    oauth.save_token(
        settings,
        {
            "access_token": ACCESS,
            "refresh_token": "r",
            "expires_at": 9e12,
            "scopes": [oauth.SCOPE_READONLY, oauth.SCOPE_ANALYTICS],
        },
    )
    return build_deps(settings)


def table(headers, rows):
    return {
        "kind": "youtubeAnalytics#resultTable",
        "columnHeaders": [
            {"name": h, "columnType": "METRIC", "dataType": "INTEGER"} for h in headers
        ],
        "rows": rows,
    }


TODAY = date(2026, 12, 16)


@respx.mock
async def test_overview_defaults_to_last_28_days_ending_yesterday(deps):
    route = respx.get(REPORTS_URL).mock(
        return_value=httpx.Response(200, json=table(["views", "likes"], [[100, 7]]))
    )
    res = await svc.run_report(deps, "overview", today=TODAY)
    req = route.calls[0].request
    p = req.url.params
    assert p["ids"] == "channel==MINE"
    assert (p["startDate"], p["endDate"]) == ("2026-11-18", "2026-12-15")
    assert "dimensions" not in p
    assert p["metrics"].split(",")[:2] == ["views", "estimatedMinutesWatched"]
    assert req.headers["Authorization"] == f"Bearer {ACCESS}"
    assert ACCESS not in str(req.url)
    assert res.period.start_date == "2026-11-18" and res.period.end_date == "2026-12-15"
    assert res.columns == ["views", "likes"]
    assert res.rows == [{"views": 100, "likes": 7}]
    assert "2" in res.note and "3 days" in res.note
    assert deps.ledger.usage()["general"]["used"] == 0  # Analytics quota is separate


@pytest.mark.parametrize(
    ("report", "dims", "sort", "extra"),
    [
        ("daily", "day", "day", {}),
        ("top_videos", "video", "-views", {"maxResults": "10"}),
        ("traffic_sources", "insightTrafficSourceType", "-views", {}),
        ("countries", "country", "-views", {"maxResults": "10"}),
    ],
)
@respx.mock
async def test_report_param_mapping(deps, report, dims, sort, extra):
    route = respx.get(REPORTS_URL).mock(return_value=httpx.Response(200, json=table(["views"], [])))
    res = await svc.run_report(
        deps, report, start_date="2026-01-01", end_date="2026-01-31", limit=10, today=TODAY
    )
    p = route.calls[0].request.url.params
    assert p["dimensions"] == dims
    assert p["sort"] == sort
    assert p["startDate"] == "2026-01-01" and p["endDate"] == "2026-01-31"
    for k, v in extra.items():
        assert p[k] == v
    assert "filters" not in p
    assert res.rows == []


@respx.mock
async def test_retention_requires_video(deps):
    with pytest.raises(YTSMError) as exc:
        await svc.run_report(deps, "retention", today=TODAY)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


@respx.mock
async def test_retention_mapping(deps):
    route = respx.get(REPORTS_URL).mock(
        return_value=httpx.Response(
            200,
            json=table(
                ["elapsedVideoTimeRatio", "audienceWatchRatio", "relativeRetentionPerformance"],
                [[0.01, 1.0, 0.6]],
            ),
        )
    )
    res = await svc.run_report(deps, "retention", video=f"https://youtu.be/{V}", today=TODAY)
    p = route.calls[0].request.url.params
    assert p["dimensions"] == "elapsedVideoTimeRatio"
    assert p["metrics"] == "audienceWatchRatio,relativeRetentionPerformance"
    assert p["filters"] == f"video=={V}"
    assert res.rows[0]["audienceWatchRatio"] == 1.0


@respx.mock
async def test_video_filter_on_overview(deps):
    route = respx.get(REPORTS_URL).mock(return_value=httpx.Response(200, json=table(["views"], [])))
    await svc.run_report(deps, "overview", video=V, today=TODAY)
    assert route.calls[0].request.url.params["filters"] == f"video=={V}"


async def test_top_videos_rejects_video_filter(deps):
    with pytest.raises(YTSMError) as exc:
        await svc.run_report(deps, "top_videos", video=V, today=TODAY)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


@pytest.mark.parametrize(
    "kwargs",
    [
        {"report": "bogus"},
        {"report": "overview", "start_date": "2026-13-01"},
        {"report": "overview", "start_date": "yesterday"},
        {"report": "overview", "start_date": "2026-02-01", "end_date": "2026-01-01"},
        {"report": "overview", "limit": 0},
        {"report": "top_videos", "limit": 201},
    ],
)
async def test_validation(deps, kwargs):
    with pytest.raises(YTSMError) as exc:
        await svc.run_report(deps, today=TODAY, **kwargs)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


async def test_not_logged_in(tmp_path):
    d = build_deps(Settings(cache_dir=str(tmp_path), token_path=str(tmp_path / "none.json")))
    with pytest.raises(YTSMError) as exc:
        await svc.run_report(d, "overview", today=TODAY)
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert "auth login" in exc.value.hint


@respx.mock
async def test_api_errors_mapped(deps):
    respx.get(REPORTS_URL).mock(return_value=httpx.Response(401, json={"error": {}}))
    with pytest.raises(YTSMError) as exc:
        await svc.run_report(deps, "overview", today=TODAY)
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert ACCESS not in str(exc.value)


@respx.mock
async def test_unsupported_query_is_upstream_error(deps):
    respx.get(REPORTS_URL).mock(
        return_value=httpx.Response(400, json={"error": {"message": "The query is not supported."}})
    )
    with pytest.raises(YTSMError) as exc:
        await svc.run_report(deps, "overview", today=TODAY)
    assert exc.value.code == ErrorCode.UPSTREAM_ERROR


@respx.mock
async def test_tool_end_to_end(deps):
    respx.get(REPORTS_URL).mock(return_value=httpx.Response(200, json=table(["views"], [[5]])))
    server = create_server(deps)
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        result = await client.call_tool(
            "my_channel_analytics",
            {"report": "overview", "start_date": "2026-01-01", "end_date": "2026-01-07"},
        )
    desc = tools["my_channel_analytics"].description
    assert "OAuth" in desc and "own channel" in desc
    assert result.is_error is False
    assert result.structured_content["rows"] == [{"views": 5}]
    assert ACCESS not in json.dumps(result.structured_content)
