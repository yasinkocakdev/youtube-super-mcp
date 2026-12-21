"""Own-channel tools (Phase 4 task C2): `my_channel_analytics` and `post_comment_reply`."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.services.analytics import AnalyticsResult, run_report
from youtube_super_mcp.services.replies import ReplyOutcome, post_comment_reply

ANALYTICS_DESCRIPTION = (
    "YouTube Analytics for your own channel (read-only; needs OAuth: run "
    "`youtube-super-mcp auth login` once). report: 'overview' (totals), 'daily' (per day), "
    "'top_videos' (best videos by views), 'traffic_sources', 'countries', or 'retention' "
    "(audience retention curve of ONE video, needs `video`). Metrics include views, "
    "estimatedMinutesWatched, averageViewDuration, averageViewPercentage, subscribersGained, "
    "subscribersLost, likes, comments, shares. start_date/end_date are ISO dates; the default "
    "is the last 28 days ending yesterday. limit (1-200, default 25) applies to top_videos and "
    "countries. Analytics data lags about 2 to 3 days. Uses the separate Analytics API quota, "
    "not the Data API quota."
)

REPLY_DESCRIPTION = (
    "Reply to ONE comment on your own channel's video, in two steps. It never posts without "
    "the second, confirmed call. Step 1: call with comment_id (a top-level comment ID from "
    "get_comments) and text; you get a PREVIEW (the comment, the reply, a confirmation_id valid "
    "for 10 minutes). Show it to the user. Step 2: only after the user explicitly agrees, call "
    "again with the same comment_id, the identical text and the confirmation_id; the reply is "
    "then posted publicly under the user's channel (50 quota units, single use). One reply per "
    "call; no bulk or automatic replies. Needs ALLOW_YOUTUBE_WRITE=true and an OAuth login with "
    "write access (`youtube-super-mcp auth login --write`). Text: 1 to 10000 characters."
)


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(name="my_channel_analytics", description=ANALYTICS_DESCRIPTION)
    async def my_channel_analytics(
        report: str,
        start_date: str | None = None,
        end_date: str | None = None,
        video: str | None = None,
        limit: int = 25,
    ) -> AnalyticsResult:
        return await run_report(deps, report, start_date, end_date, video, limit)

    @server.tool(name="post_comment_reply", description=REPLY_DESCRIPTION)
    async def post_comment_reply_tool(
        comment_id: str, text: str, confirmation_id: str | None = None
    ) -> ReplyOutcome:
        return await post_comment_reply(deps, comment_id, text, confirmation_id)
