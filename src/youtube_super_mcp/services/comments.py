"""Comment loading: paging, question filter, de-duplication and a 1-hour cache."""

from __future__ import annotations

import contextlib
import time
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from youtube_super_mcp.cache.db import get_cached, put_cached
from youtube_super_mcp.core.chapters import int_or_none
from youtube_super_mcp.core.comments import looks_like_question
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.refs import video_link
from youtube_super_mcp.sources.comments_api import fetch_thread_page

COMMENTS_TTL_S = 3600
MAX_LIMIT = 1000
SCAN_FACTOR = 5

Mode = Literal["top", "recent", "questions"]


class Comment(BaseModel):
    comment_id: str
    author: str
    text: str
    likes: int
    published_at: str | None
    updated: bool
    reply_count: int
    replies: list[Comment]
    link: str


class CommentsResult(BaseModel):
    video_id: str
    mode: Mode
    items: list[Comment]
    total: int
    scanned: int
    cached: bool
    quota_units: int
    comments_disabled: bool = False


def _comment(
    video_id: str, raw: dict[str, Any], reply_count: int, replies: list[Comment]
) -> Comment:
    snippet = raw.get("snippet", {})
    published = snippet.get("publishedAt")
    cid = str(raw.get("id", ""))
    return Comment(
        comment_id=cid,
        author=str(snippet.get("authorDisplayName", "")),
        text=str(snippet.get("textDisplay", "")),
        likes=int_or_none(snippet.get("likeCount")) or 0,
        published_at=published,
        updated=bool(snippet.get("updatedAt")) and snippet.get("updatedAt") != published,
        reply_count=reply_count,
        replies=replies,
        link=f"{video_link(video_id)}&lc={cid}",
    )


def _thread(video_id: str, raw: dict[str, Any], include_replies: bool) -> Comment:
    snippet = raw.get("snippet", {})
    top = snippet.get("topLevelComment", {})
    replies: list[Comment] = []
    if include_replies:
        for r in raw.get("replies", {}).get("comments", []):
            replies.append(_comment(video_id, r, 0, []))
    return _comment(video_id, top, int_or_none(snippet.get("totalReplyCount")) or 0, replies)


async def load_comments(
    deps: Deps,
    video_id: str,
    mode: Mode,
    include_replies: bool,
    limit: int,
    refresh: bool = False,
) -> CommentsResult:
    """Top-level comment threads of a video (needs a Data API key; 1 unit per 100 threads).

    `questions` mode scans relevance-ordered threads (at most limit*5, cap 1000) and keeps
    those that look like questions. Cached for 1 hour per (mode, replies, limit).
    """
    request = f"{mode}|replies={int(include_replies)}|limit={limit}"
    key = (video_id, request)
    now = int(time.time())
    if not refresh:
        payload = get_cached(deps.db, "comments", key, ttl_s=COMMENTS_TTL_S, now=now)
        if payload is not None:
            with contextlib.suppress(ValidationError):  # an unreadable row is a miss
                return CommentsResult.model_validate(payload).model_copy(
                    update={"cached": True, "quota_units": 0}
                )

    order: Literal["relevance", "time"] = "time" if mode == "recent" else "relevance"
    scan_cap = min(limit * SCAN_FACTOR, MAX_LIMIT)
    items: list[Comment] = []
    seen: set[str] = set()
    scanned = 0
    pages = 0
    token: str | None = None
    while True:
        body = await fetch_thread_page(
            deps, video_id, order=order, include_replies=include_replies, page_token=token
        )
        pages += 1
        for raw in body.get("items", []):
            comment = _thread(video_id, raw, include_replies)
            if not comment.comment_id or comment.comment_id in seen:
                continue
            seen.add(comment.comment_id)
            scanned += 1
            if mode == "questions" and not looks_like_question(comment.text):
                continue
            items.append(comment)
        token = body.get("nextPageToken")
        if not token or len(items) >= limit:
            break
        if mode == "questions" and scanned >= scan_cap:
            break
    items = items[:limit]
    result = CommentsResult(
        video_id=video_id,
        mode=mode,
        items=items,
        total=len(items),
        scanned=scanned,
        cached=False,
        quota_units=pages,
    )
    put_cached(deps.db, "comments", key, result.model_dump(), now=now)
    return result
