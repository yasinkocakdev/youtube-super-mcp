"""`get_comments` tool (Phase 4 task A3). Registered by server.create_server."""

from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import parse_video_id
from youtube_super_mcp.services.comments import MAX_LIMIT, CommentsResult, load_comments

DESCRIPTION = (
    "Read the top-level comments of a YouTube video (display names only, no channel IDs). "
    "Needs YOUTUBE_API_KEY; costs 1 quota unit per 100 threads, cached results (1 hour) cost "
    "nothing. mode: 'top' (most relevant, default), 'recent' (newest first) or 'questions' "
    "(relevance order, keeping only comments that look like questions in English or Turkish; "
    "scans at most limit*5 threads, see `scanned`). limit: 1 to 1000 threads (default 100). "
    "include_replies=true adds inline replies, but the API returns at most 5 replies per "
    "thread; `reply_count` is the true number. Each item has a `link` that opens the comment "
    "on YouTube. Comments turned off by the owner give the error COMMENTS_DISABLED. For an "
    "analysis (themes, sentiment, FAQ, reply drafts) use the `comment_insights` prompt or "
    "/yt-comments. This server never posts to YouTube. Set refresh=true to bypass the cache."
)

_MODES = ("top", "recent", "questions")


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(
        name="get_comments",
        description=DESCRIPTION,
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def get_comments(
        video: Annotated[
            str, Field(description="YouTube video URL or 11-character video ID. Required.")
        ],
        mode: Annotated[
            str,
            Field(
                description="'top' (most relevant, default), 'recent' (newest first) or "
                "'questions' (only comments that look like questions)."
            ),
        ] = "top",
        include_replies: Annotated[
            bool,
            Field(
                description="Add inline replies to each thread (at most 5 per thread). "
                "Default false."
            ),
        ] = False,
        limit: Annotated[
            int, Field(description="Max top-level threads to return, 1 to 1000. Default 100.")
        ] = 100,
        refresh: Annotated[
            bool, Field(description="Ignore the 1-hour cache and re-fetch. Default false.")
        ] = False,
    ) -> CommentsResult:
        if mode not in _MODES:
            raise YTSMError(
                ErrorCode.INVALID_ARGUMENT,
                f"Unknown mode {mode[:80]!r}.",
                "Use one of: top, recent, questions.",
            )
        if not 1 <= limit <= MAX_LIMIT:
            raise YTSMError(
                ErrorCode.INVALID_ARGUMENT,
                f"limit must be between 1 and {MAX_LIMIT}, got {limit}.",
                f"Pass a limit from 1 to {MAX_LIMIT}.",
            )
        return await load_comments(
            deps,
            parse_video_id(video),
            mode,  # type: ignore[arg-type]
            include_replies,
            limit,
            refresh,
        )
