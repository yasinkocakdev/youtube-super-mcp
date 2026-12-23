"""Reply to one comment on the user's own channel, behind a two-step confirmation.

Step 1 (no confirmation_id) only reads the comment and returns a preview. Step 2 must repeat
the same comment_id and text plus the confirmation_id; only then is anything posted.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel

from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.permissions import require_youtube_write
from youtube_super_mcp.sources.oauth import SCOPE_WRITE, authorized_json, get_access_token

COMMENTS_URL = "https://www.googleapis.com/youtube/v3/comments"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
QUOTA_COST = 50
MAX_TEXT = 10_000
MAX_SHOWN = 1_000
EXPIRY = timedelta(minutes=10)
MAX_PENDING = 50

WARNING = (
    "This posts publicly under your channel. Show this preview to the user and only call "
    "again with confirmation_id after they explicitly agree."
)

_USED = "The confirmation_id is unknown, expired or already used."
_COMMENT_ID = re.compile(r"[A-Za-z0-9_.\-]{1,100}")

_now: Callable[[], datetime] = lambda: datetime.now(UTC)  # noqa: E731  (tests patch this)


@dataclass(frozen=True)
class PendingReply:
    comment_id: str
    text_hash: str
    video_id: str | None
    expires_at: datetime


class ReplyOutcome(BaseModel):
    status: str  # "preview" or "posted"
    comment_id: str
    reply_text: str
    comment_author: str | None = None
    comment_text: str | None = None
    confirmation_id: str | None = None
    expires_at: str | None = None
    quota_cost: int = QUOTA_COST
    warning: str | None = None
    new_comment_id: str | None = None
    link: str | None = None


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _confirmation_error(message: str) -> YTSMError:
    return YTSMError(
        ErrorCode.CONFIRMATION_REQUIRED,
        message,
        "Call post_comment_reply again without confirmation_id to get a fresh preview, show "
        "it to the user, and confirm only after they explicitly agree.",
    )


def _purge(deps: Deps) -> None:
    now = _now()
    for key in [k for k, v in deps.pending_actions.items() if v.expires_at <= now]:
        del deps.pending_actions[key]


def _validate(comment_id: str, text: str) -> str:
    if not _COMMENT_ID.fullmatch(comment_id):
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "comment_id does not look like a YouTube comment ID.",
            "Use the `id` of a top-level comment from get_comments.",
        )
    cleaned = text.strip()
    if not cleaned:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT, "The reply text is empty.", "Write the reply text."
        )
    if len(cleaned) > MAX_TEXT:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"The reply is {len(cleaned)} characters; the limit is {MAX_TEXT}.",
            "Shorten the reply.",
        )
    return cleaned


async def _require_own_channel(deps: Deps, snippet: dict[str, Any]) -> None:
    """Refuse unless the comment sits on the signed-in channel; unknown counts as not ours."""

    async def channel_ids(url: str, method: str, params: dict[str, str]) -> list[str]:
        body = await authorized_json(
            deps,
            "GET",
            url,
            subject="the channel ownership check",
            params=params,
            quota_method=method,
            required_scope=SCOPE_WRITE,
        )
        found = body.get("items") or []
        if method == "channels.list":
            return [str(i["id"]) for i in found if i.get("id")]
        return [str(c) for i in found if (c := i.get("snippet", {}).get("channelId"))]

    mine = await channel_ids(CHANNELS_URL, "channels.list", {"part": "id", "mine": "true"})
    video_id = snippet.get("videoId")
    if video_id:
        owners = await channel_ids(
            VIDEOS_URL, "videos.list", {"part": "snippet", "id": str(video_id)}
        )
    else:  # a comment on the channel itself, not on a video
        owners = [str(snippet["channelId"])] if snippet.get("channelId") else []
    if not owners or owners[0] not in mine:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "That comment is not on your own channel, or this could not be verified.",
            "Replies are limited to comments on the signed-in channel and its videos.",
        )


async def _preview(deps: Deps, comment_id: str, text: str) -> ReplyOutcome:
    body = await authorized_json(
        deps,
        "GET",
        COMMENTS_URL,
        subject=f"comment {comment_id}",
        params={"part": "snippet", "id": comment_id, "textFormat": "plainText"},
        quota_method="comments.list",
        required_scope=SCOPE_WRITE,
    )
    items = body.get("items") or []
    if not items:
        raise YTSMError(
            ErrorCode.NOT_FOUND,
            f"No comment found for ID {comment_id}.",
            "Check the comment ID (use get_comments); it may have been deleted.",
        )
    snippet = items[0].get("snippet", {})
    if snippet.get("parentId"):
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "That comment is itself a reply; YouTube cannot reply to replies.",
            "Pass the top-level comment ID of the thread.",
        )
    await _require_own_channel(deps, snippet)
    _purge(deps)
    if len(deps.pending_actions) >= MAX_PENDING:
        raise _confirmation_error("Too many unconfirmed previews are waiting.")
    confirmation_id = secrets.token_urlsafe(16)
    expires = _now() + EXPIRY
    deps.pending_actions[confirmation_id] = PendingReply(
        comment_id=comment_id,
        text_hash=_hash(text),
        video_id=snippet.get("videoId"),
        expires_at=expires,
    )
    shown = str(snippet.get("textDisplay", ""))
    return ReplyOutcome(
        status="preview",
        comment_id=comment_id,
        comment_author=snippet.get("authorDisplayName"),
        comment_text=shown[:MAX_SHOWN],
        reply_text=text,
        confirmation_id=confirmation_id,
        expires_at=expires.isoformat(),
        warning=WARNING,
    )


async def _post(deps: Deps, comment_id: str, text: str, confirmation_id: str) -> ReplyOutcome:
    _purge(deps)
    pending = deps.pending_actions.get(confirmation_id)
    if pending is None:
        raise _confirmation_error(_USED)
    if pending.comment_id != comment_id or not secrets.compare_digest(
        pending.text_hash, _hash(text)
    ):
        raise _confirmation_error(
            "The comment or text differs from the one in the preview that was confirmed."
        )
    # Fail before consuming the id if the login cannot write.
    await get_access_token(deps, required_scope=SCOPE_WRITE)
    # Single use, even if the insert then fails. A concurrent call may have taken it meanwhile.
    if deps.pending_actions.pop(confirmation_id, None) is None:
        raise _confirmation_error(_USED)
    body = await authorized_json(
        deps,
        "POST",
        COMMENTS_URL,
        subject="the reply",
        params={"part": "snippet"},
        json_body={"snippet": {"parentId": comment_id, "textOriginal": text}},
        quota_method="comments.insert",
        required_scope=SCOPE_WRITE,
    )
    new_id = str(body.get("id", ""))
    video_id = body.get("snippet", {}).get("videoId") or pending.video_id
    link = f"https://www.youtube.com/watch?v={video_id}&lc={new_id}" if video_id else None
    return ReplyOutcome(
        status="posted", comment_id=comment_id, reply_text=text, new_comment_id=new_id, link=link
    )


async def post_comment_reply(
    deps: Deps, comment_id: str, text: str, confirmation_id: str | None = None
) -> ReplyOutcome:
    # The write flag is the first gate; the two-step confirmation is handled here.
    require_youtube_write(deps.settings, confirm=True)
    cleaned = _validate(comment_id, text)
    if confirmation_id is None:
        return await _preview(deps, comment_id, cleaned)
    return await _post(deps, comment_id, cleaned, confirmation_id)
