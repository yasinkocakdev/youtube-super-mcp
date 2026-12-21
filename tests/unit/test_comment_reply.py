import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import replies
from youtube_super_mcp.sources import oauth

COMMENTS_URL = "https://www.googleapis.com/youtube/v3/comments"
ACCESS = "ya29.ACCESS_TOKEN_SECRET"
CID = "UgxParentComment123"
V = "abcdefghijk"
T0 = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def make_deps(tmp_path, *, write=True, scopes=None):
    settings = Settings(
        cache_dir=str(tmp_path / "c"),
        allow_youtube_write=write,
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
            "scopes": scopes or [oauth.SCOPE_READONLY, oauth.SCOPE_ANALYTICS, oauth.SCOPE_WRITE],
        },
    )
    return build_deps(settings)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": T0}
    monkeypatch.setattr(replies, "_now", lambda: state["now"])
    return state


@pytest.fixture
def deps(tmp_path, clock):
    return make_deps(tmp_path)


def parent_response(**snippet):
    base = {"authorDisplayName": "Alice", "textDisplay": "Great video, how long did it take?"}
    base.update(snippet, videoId=V)
    return httpx.Response(200, json={"items": [{"id": CID, "snippet": base}]})


def insert_response():
    return httpx.Response(
        201, json={"id": f"{CID}.reply1", "snippet": {"videoId": V, "parentId": CID}}
    )


def mock_google():
    get = respx.get(COMMENTS_URL).mock(return_value=parent_response())
    post = respx.post(COMMENTS_URL).mock(return_value=insert_response())
    return get, post


async def test_write_disabled(tmp_path, clock):
    d = make_deps(tmp_path, write=False)
    with respx.mock as m:
        with pytest.raises(YTSMError) as exc:
            await replies.post_comment_reply(d, CID, "thanks!")
        assert exc.value.code == ErrorCode.WRITE_DISABLED
        assert len(m.calls) == 0


@respx.mock
async def test_preview_makes_no_insert(deps):
    get, post = mock_google()
    out = await replies.post_comment_reply(deps, CID, "  Thanks a lot!  ")
    assert out.status == "preview"
    assert out.comment_author == "Alice"
    assert out.comment_text == "Great video, how long did it take?"
    assert out.reply_text == "Thanks a lot!"
    assert out.confirmation_id and out.quota_cost == 50
    assert out.expires_at == (T0 + timedelta(minutes=10)).isoformat()
    assert "publicly" in out.warning and "explicitly agree" in out.warning
    assert post.call_count == 0
    assert get.calls[0].request.url.params["id"] == CID
    assert deps.ledger.usage()["general"]["used"] == 1


@respx.mock
async def test_confirm_posts_once_and_records_quota(deps):
    get, post = mock_google()
    preview = await replies.post_comment_reply(deps, CID, "Thanks!")
    done = await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)
    assert done.status == "posted"
    assert done.new_comment_id == f"{CID}.reply1"
    assert done.link == f"https://www.youtube.com/watch?v={V}&lc={CID}.reply1"
    assert post.call_count == 1
    req = post.calls[0].request
    assert req.url.params["part"] == "snippet"
    assert json.loads(req.content) == {"snippet": {"parentId": CID, "textOriginal": "Thanks!"}}
    assert req.headers["Authorization"] == f"Bearer {ACCESS}"
    assert deps.ledger.usage()["general"]["used"] == 51
    assert deps.pending_actions == {}


@respx.mock
async def test_confirmation_is_single_use(deps):
    _, post = mock_google()
    preview = await replies.post_comment_reply(deps, CID, "Thanks!")
    await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)
    assert exc.value.code == ErrorCode.CONFIRMATION_REQUIRED
    assert post.call_count == 1


@respx.mock
async def test_changed_text_or_comment_is_refused(deps):
    _, post = mock_google()
    preview = await replies.post_comment_reply(deps, CID, "Thanks!")
    for cid, text in [(CID, "Thanks!!"), ("UgxOther", "Thanks!")]:
        with pytest.raises(YTSMError) as exc:
            await replies.post_comment_reply(deps, cid, text, preview.confirmation_id)
        assert exc.value.code == ErrorCode.CONFIRMATION_REQUIRED
        assert "preview" in exc.value.hint
    assert post.call_count == 0
    # the original, unchanged request still works
    done = await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)
    assert done.status == "posted"


@respx.mock
async def test_unknown_id_refused(deps):
    _, post = mock_google()
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "Thanks!", "nope")
    assert exc.value.code == ErrorCode.CONFIRMATION_REQUIRED
    assert post.call_count == 0


@respx.mock
async def test_expired_id_refused(deps, clock):
    _, post = mock_google()
    preview = await replies.post_comment_reply(deps, CID, "Thanks!")
    clock["now"] = T0 + timedelta(minutes=10, seconds=1)
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)
    assert exc.value.code == ErrorCode.CONFIRMATION_REQUIRED
    assert "expired" in exc.value.message
    assert post.call_count == 0


@respx.mock
async def test_write_flag_rechecked_on_confirm(deps):
    mock_google()
    preview = await replies.post_comment_reply(deps, CID, "Thanks!")
    object.__setattr__(deps.settings, "allow_youtube_write", False)
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)
    assert exc.value.code == ErrorCode.WRITE_DISABLED


async def test_missing_write_scope(tmp_path, clock):
    d = make_deps(tmp_path, scopes=[oauth.SCOPE_READONLY, oauth.SCOPE_ANALYTICS])
    with respx.mock as m:
        with pytest.raises(YTSMError) as exc:
            await replies.post_comment_reply(d, CID, "Thanks!")
        assert len(m.calls) == 0
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert exc.value.hint.endswith("youtube-super-mcp auth login --write")


@pytest.mark.parametrize("text", ["", "   \n", "x" * 10_001])
async def test_text_validation(deps, text):
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, text)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


async def test_comment_id_validation(deps):
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, "bad id&x=1", "hi")
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


@respx.mock
async def test_comment_not_found(deps):
    respx.get(COMMENTS_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "hi")
    assert exc.value.code == ErrorCode.NOT_FOUND
    assert deps.pending_actions == {}


@respx.mock
async def test_reply_to_reply_refused(deps):
    respx.get(COMMENTS_URL).mock(return_value=parent_response(parentId="UgxTop"))
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "hi")
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT
    assert "top-level" in exc.value.hint


@respx.mock
async def test_insert_failure_is_not_retried_and_consumes_id(deps):
    respx.get(COMMENTS_URL).mock(return_value=parent_response())
    post = respx.post(COMMENTS_URL).mock(return_value=httpx.Response(503))
    preview = await replies.post_comment_reply(deps, CID, "Thanks!")
    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)
    assert exc.value.code == ErrorCode.UPSTREAM_ERROR
    assert post.call_count == 1
    assert ACCESS not in str(exc.value)
    assert deps.pending_actions == {}


@respx.mock
async def test_tool_two_step_end_to_end(deps):
    mock_google()
    server = create_server(deps)
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        d = tools["post_comment_reply"].description
        assert "never posts" in d and "confirmation_id" in d
        first = await client.call_tool("post_comment_reply", {"comment_id": CID, "text": "Hi!"})
        cid = first.structured_content["confirmation_id"]
        second = await client.call_tool(
            "post_comment_reply", {"comment_id": CID, "text": "Hi!", "confirmation_id": cid}
        )
    assert first.structured_content["status"] == "preview"
    assert second.structured_content["status"] == "posted"
    assert ACCESS not in json.dumps(second.structured_content)
