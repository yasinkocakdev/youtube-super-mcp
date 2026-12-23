"""A reply is public: it must reach Google at most once, and a confirmation is not wasted."""

import httpx
import pytest
import respx

from tests.unit.test_comment_reply import (
    CID,
    COMMENTS_URL,
    make_deps,
    mock_ownership,
    parent_response,
)
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.services import replies
from youtube_super_mcp.sources import oauth


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(429), httpx.Response(503), httpx.ReadTimeout, httpx.ConnectError],
    ids=["429", "503", "timeout", "connect"],
)
@respx.mock
async def test_reply_post_is_sent_once_whatever_fails(tmp_path, monkeypatch, failure):
    async def no_sleep(_):
        pass

    monkeypatch.setattr(oauth, "RETRY_SLEEP", no_sleep)
    mock_ownership()
    respx.get(COMMENTS_URL).mock(return_value=parent_response())
    post = respx.post(COMMENTS_URL).mock(side_effect=[failure] * 5)
    deps = make_deps(tmp_path)
    preview = await replies.post_comment_reply(deps, CID, "Thanks!")

    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)

    assert exc.value.code == ErrorCode.UPSTREAM_ERROR
    assert post.call_count == 1


@respx.mock
async def test_login_without_write_scope_keeps_the_confirmation(tmp_path):
    mock_ownership()
    respx.get(COMMENTS_URL).mock(return_value=parent_response())
    post = respx.post(COMMENTS_URL)
    deps = make_deps(tmp_path)
    preview = await replies.post_comment_reply(deps, CID, "Thanks!")
    token = oauth.read_token(deps.settings)
    oauth.save_token(deps.settings, {**token, "scopes": [oauth.SCOPE_READONLY]})

    with pytest.raises(YTSMError) as exc:
        await replies.post_comment_reply(deps, CID, "Thanks!", preview.confirmation_id)

    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert preview.confirmation_id in deps.pending_actions  # usable after `auth login --write`
    assert post.call_count == 0
