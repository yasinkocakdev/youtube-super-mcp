import base64
import hashlib
import json
import logging
import os
import socket
import stat
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import httpx
import pytest
import respx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources import oauth

ACCESS = "ya29.ACCESS_TOKEN_SECRET"
REFRESH = "1//REFRESH_TOKEN_SECRET"
CLIENT_SECRET = "GOCSPX-client-secret-value"


@pytest.fixture
def settings(tmp_path):
    return Settings(
        cache_dir=str(tmp_path / "cache"),
        oauth_client_id="cid.apps.googleusercontent.com",
        oauth_client_secret=CLIENT_SECRET,
        token_path=str(tmp_path / "cfg" / "oauth_token.json"),
    )


@pytest.fixture
def deps(settings):
    return build_deps(settings)


def token_response(**extra):
    body = {
        "access_token": ACCESS,
        "refresh_token": REFRESH,
        "expires_in": 3600,
        "scope": f"{oauth.SCOPE_READONLY} {oauth.SCOPE_ANALYTICS}",
        "token_type": "Bearer",
    }
    body.update(extra)
    return httpx.Response(200, json=body)


def test_pkce_challenge_matches_verifier():
    verifier, challenge = oauth.make_pkce()
    assert 43 <= len(verifier) <= 128
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    assert challenge == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert oauth.make_pkce()[0] != verifier


def test_scopes_depend_on_write():
    assert oauth.scopes_for(write=False) == [oauth.SCOPE_READONLY, oauth.SCOPE_ANALYTICS]
    assert oauth.scopes_for(write=True)[-1] == "https://www.googleapis.com/auth/youtube.force-ssl"


def drive_redirect(announce_log, *, state_override=None, code="AUTHCODE"):
    """Return an `announce` callback that plays the browser against the loopback server."""

    def announce(message: str) -> None:
        url = urllib.parse.urlsplit(message)
        if (url.scheme, url.hostname) != ("https", "accounts.google.com"):
            return
        announce_log.append(message)
        params = dict(urllib.parse.parse_qsl(url.query))
        state = state_override or params["state"]
        target = (
            params["redirect_uri"] + "?" + urllib.parse.urlencode({"code": code, "state": state})
        )
        threading.Thread(target=lambda: browse(target)).start()

    return announce


def browse(url):
    """GET like a browser: return (status, page), also for error pages."""
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


@respx.mock
async def test_login_happy_path(settings):
    route = respx.post(oauth.TOKEN_URL).mock(return_value=token_response())
    urls: list[str] = []
    scopes = await oauth.login(
        settings, write=False, open_browser=False, announce=drive_redirect(urls)
    )
    assert scopes == [oauth.SCOPE_READONLY, oauth.SCOPE_ANALYTICS]

    auth = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(urls[0]).query))
    assert urls[0].startswith(oauth.AUTH_URL)
    assert auth["code_challenge_method"] == "S256"
    assert auth["access_type"] == "offline" and auth["prompt"] == "consent"
    assert auth["response_type"] == "code"
    assert auth["redirect_uri"].startswith("http://127.0.0.1:")
    assert oauth.SCOPE_WRITE not in auth["scope"]
    assert len(auth["state"]) >= 20

    form = dict(urllib.parse.parse_qsl(route.calls[0].request.content.decode()))
    assert form["grant_type"] == "authorization_code" and form["code"] == "AUTHCODE"
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    assert auth["code_challenge"] == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert form["redirect_uri"] == auth["redirect_uri"]

    saved = json.loads(Path(settings.token_path).read_text())
    assert saved["refresh_token"] == REFRESH
    assert saved["scopes"] == scopes


@respx.mock
async def test_login_write_requests_force_ssl_scope(settings):
    respx.post(oauth.TOKEN_URL).mock(
        return_value=token_response(
            scope=f"{oauth.SCOPE_READONLY} {oauth.SCOPE_ANALYTICS} {oauth.SCOPE_WRITE}"
        )
    )
    urls: list[str] = []
    await oauth.login(settings, write=True, open_browser=False, announce=drive_redirect(urls))
    assert oauth.SCOPE_WRITE in urls[0].replace("%3A", ":").replace("%2F", "/")


@respx.mock
async def test_login_rejects_state_mismatch(settings):
    route = respx.post(oauth.TOKEN_URL).mock(return_value=token_response())
    with pytest.raises(YTSMError) as exc:
        await oauth.login(
            settings,
            write=False,
            open_browser=False,
            announce=drive_redirect([], state_override="forged"),
            timeout=0.5,
        )
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert "state" in exc.value.message
    assert route.call_count == 0
    assert not os.path.exists(settings.token_path)


@respx.mock
async def test_login_rejects_non_ascii_state_without_crashing(settings):
    route = respx.post(oauth.TOKEN_URL).mock(return_value=token_response())
    with pytest.raises(YTSMError) as exc:
        await oauth.login(
            settings,
            write=False,
            open_browser=False,
            announce=drive_redirect([], state_override="sahte-ş"),
            timeout=0.5,
        )
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert route.call_count == 0


async def test_login_times_out(settings):
    with pytest.raises(YTSMError) as exc:
        await oauth.login(
            settings, write=False, open_browser=False, announce=lambda m: None, timeout=0.2
        )
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED


@pytest.fixture
def idle_client():
    """Open a connection that never sends a request (closed after 3 s so nothing hangs)."""
    opened = []

    def connect(port):
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        timer = threading.Timer(3, sock.close)
        timer.start()
        opened.append((sock, timer))

    yield connect
    for sock, timer in opened:
        timer.cancel()
        sock.close()


def redirect_of(message):
    """(redirect_uri, state) from the announced sign-in URL, or None for other messages."""
    if not message.startswith(oauth.AUTH_URL):
        return None
    params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(message).query))
    return params["redirect_uri"], params["state"]


async def test_login_timeout_holds_with_idle_connection(settings, idle_client):
    def announce(message):
        if found := redirect_of(message):
            idle_client(urllib.parse.urlsplit(found[0]).port)

    started = time.monotonic()
    with pytest.raises(YTSMError) as exc:
        await oauth.login(settings, write=False, open_browser=False, announce=announce, timeout=0.3)
    assert "timed out" in exc.value.message
    assert time.monotonic() - started < 2


@respx.mock
async def test_login_idle_connection_does_not_block_the_redirect(settings, idle_client):
    respx.post(oauth.TOKEN_URL).mock(return_value=token_response())
    play = drive_redirect([])

    def announce(message):
        if found := redirect_of(message):
            idle_client(urllib.parse.urlsplit(found[0]).port)
            play(message)

    started = time.monotonic()
    await oauth.login(settings, write=False, open_browser=False, announce=announce, timeout=10)
    assert time.monotonic() - started < 2


@respx.mock
async def test_login_ignores_callbacks_without_the_right_state(settings):
    route = respx.post(oauth.TOKEN_URL).mock(return_value=token_response())
    seen = []

    def play(redirect_uri, state):
        for query in (
            "error=access_denied",
            "error=access_denied&state=forged",
            "code=EVIL",
            "code=EVIL&state=forged",
        ):
            seen.append(browse(f"{redirect_uri}/?{query}"))
        seen.append(browse(f"{redirect_uri}/?code=GOOD&state={state}"))

    def announce(message):
        if found := redirect_of(message):
            threading.Thread(target=play, args=found).start()

    await oauth.login(settings, write=False, open_browser=False, announce=announce, timeout=10)
    assert [status for status, _ in seen] == [400, 400, 400, 400, 200]
    assert all("Login failed" in page for _, page in seen[:4])
    form = dict(urllib.parse.parse_qsl(route.calls[0].request.content.decode()))
    assert form["code"] == "GOOD" and route.call_count == 1


async def test_login_google_error_with_right_state_ends_the_wait(settings):
    def announce(message):
        if found := redirect_of(message):
            target = f"{found[0]}/?error=access_denied&state={found[1]}"
            threading.Thread(target=browse, args=(target,)).start()

    with pytest.raises(YTSMError) as exc:
        await oauth.login(settings, write=False, open_browser=False, announce=announce, timeout=10)
    assert "access_denied" in exc.value.message


async def test_login_needs_client_credentials(tmp_path):
    with pytest.raises(YTSMError) as exc:
        await oauth.login(
            Settings(token_path=str(tmp_path / "t.json")), write=False, open_browser=False
        )
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert "YOUTUBE_OAUTH_CLIENT_ID" in exc.value.hint
    # uvx/plugin users have no .env.example on disk: point to the README instead.
    assert ".env.example" not in exc.value.hint
    assert "github.com/yasinkocakdev/youtube-super-mcp#" in exc.value.hint


@respx.mock
async def test_login_exchange_failure_does_not_leak(settings):
    respx.post(oauth.TOKEN_URL).mock(
        return_value=httpx.Response(400, json={"error": "invalid_grant"})
    )
    with pytest.raises(YTSMError) as exc:
        await oauth.login(settings, write=False, open_browser=False, announce=drive_redirect([]))
    text = str(exc.value) + repr(exc.value.__context__)
    assert CLIENT_SECRET not in text and "AUTHCODE" not in text


@respx.mock
async def test_token_file_permissions(settings):
    respx.post(oauth.TOKEN_URL).mock(return_value=token_response())
    await oauth.login(settings, write=False, open_browser=False, announce=drive_redirect([]))
    assert stat.S_IMODE(os.stat(settings.token_path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(os.path.dirname(settings.token_path)).st_mode) == 0o700


def write_token(settings, *, expires_at, scopes=None):
    oauth.save_token(
        settings,
        {
            "access_token": ACCESS,
            "refresh_token": REFRESH,
            "expires_at": expires_at,
            "scopes": scopes or [oauth.SCOPE_READONLY, oauth.SCOPE_ANALYTICS],
        },
    )


def test_status_reads_file_only(settings):
    assert oauth.status(settings) == {"logged_in": False, "scopes": []}
    write_token(settings, expires_at=1.0)
    st = oauth.status(settings)
    assert st["logged_in"] is True and st["scopes"] == [oauth.SCOPE_READONLY, oauth.SCOPE_ANALYTICS]
    assert ACCESS not in json.dumps(st) and REFRESH not in json.dumps(st)


async def test_get_access_token_missing(deps):
    with pytest.raises(YTSMError) as exc:
        await oauth.get_access_token(deps)
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert "youtube-super-mcp auth login" in exc.value.hint


async def test_get_access_token_fresh_no_network(deps, settings, monkeypatch):
    monkeypatch.setattr(oauth, "_now", lambda: 1000.0)
    write_token(settings, expires_at=1000.0 + 61)
    with respx.mock:  # any request would raise
        assert await oauth.get_access_token(deps) == ACCESS


@respx.mock
async def test_get_access_token_refreshes_with_skew(deps, settings, monkeypatch):
    monkeypatch.setattr(oauth, "_now", lambda: 1000.0)
    write_token(settings, expires_at=1000.0 + 59)
    route = respx.post(oauth.TOKEN_URL).mock(
        return_value=httpx.Response(
            200, json={"access_token": "ya29.NEW", "expires_in": 3600, "token_type": "Bearer"}
        )
    )
    assert await oauth.get_access_token(deps) == "ya29.NEW"
    form = dict(urllib.parse.parse_qsl(route.calls[0].request.content.decode()))
    assert form["grant_type"] == "refresh_token" and form["refresh_token"] == REFRESH
    saved = json.loads(Path(settings.token_path).read_text())
    assert saved["access_token"] == "ya29.NEW"
    assert saved["refresh_token"] == REFRESH  # kept: Google omits it on refresh
    assert saved["expires_at"] == 1000.0 + 3600
    assert saved["scopes"] == [oauth.SCOPE_READONLY, oauth.SCOPE_ANALYTICS]


@respx.mock
async def test_refresh_invalid_grant_is_oauth_required(deps, settings, caplog):
    write_token(settings, expires_at=1.0)
    respx.post(oauth.TOKEN_URL).mock(
        return_value=httpx.Response(400, json={"error": "invalid_grant"})
    )
    with caplog.at_level(logging.DEBUG), pytest.raises(YTSMError) as exc:
        await oauth.get_access_token(deps)
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert "auth login" in exc.value.hint
    blob = str(exc.value) + caplog.text
    assert REFRESH not in blob and ACCESS not in blob and CLIENT_SECRET not in blob


@respx.mock
async def test_refresh_server_error_is_upstream_and_clean(deps, settings):
    write_token(settings, expires_at=1.0)
    respx.post(oauth.TOKEN_URL).mock(return_value=httpx.Response(503))
    with pytest.raises(YTSMError) as exc:
        await oauth.get_access_token(deps)
    assert exc.value.code == ErrorCode.UPSTREAM_ERROR
    assert REFRESH not in str(exc.value)


async def test_required_scope_missing(deps, settings):
    write_token(settings, expires_at=9e12)
    with pytest.raises(YTSMError) as exc:
        await oauth.get_access_token(deps, required_scope=oauth.SCOPE_WRITE)
    assert exc.value.code == ErrorCode.OAUTH_REQUIRED
    assert "--write" in exc.value.hint


@respx.mock
async def test_logout_revokes_and_deletes(settings):
    write_token(settings, expires_at=1.0)
    route = respx.post(oauth.REVOKE_URL).mock(return_value=httpx.Response(200))
    assert await oauth.logout(settings) == (True, True)
    assert not os.path.exists(settings.token_path)
    assert route.call_count == 1
    body = dict(urllib.parse.parse_qsl(route.calls[0].request.content.decode()))
    assert body == {"token": REFRESH}  # in the body, not the URL
    assert REFRESH not in str(route.calls[0].request.url)


@respx.mock
async def test_logout_deletes_even_if_revoke_fails(settings):
    write_token(settings, expires_at=1.0)
    respx.post(oauth.REVOKE_URL).mock(return_value=httpx.Response(400))
    assert await oauth.logout(settings) == (True, False)
    assert not os.path.exists(settings.token_path)


async def test_logout_without_token(settings):
    assert await oauth.logout(settings) == (False, False)


@respx.mock
async def test_logout_network_error_is_not_reported_as_revoked(settings):
    write_token(settings, expires_at=1.0)
    respx.post(oauth.REVOKE_URL).mock(side_effect=httpx.ConnectError("boom"))
    assert await oauth.logout(settings) == (True, False)
    assert not os.path.exists(settings.token_path)
