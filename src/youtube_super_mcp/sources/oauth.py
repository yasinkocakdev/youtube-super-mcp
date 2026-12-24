"""OAuth 2.0 for the user's own channel: installed-app loopback flow with PKCE, token store,
refresh, and an authorized HTTP helper.

Security rules: tokens, codes and the client secret are never logged, never put in URLs, and
never included in error messages (Google's error bodies are reduced to their `error` code).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import html
import http.server
import json
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser
from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple

import httpx

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import Deps, make_http_client_factory
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.retry import with_retry

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"

SCOPE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
SCOPE_ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"
SCOPE_WRITE = "https://www.googleapis.com/auth/youtube.force-ssl"

LOGIN_TIMEOUT_S = 300.0
CALLBACK_READ_TIMEOUT_S = 5.0
EXPIRY_SKEW_S = 60.0

LOGIN_HINT = "Run: youtube-super-mcp auth login"
WRITE_LOGIN_HINT = "Run: youtube-super-mcp auth login --write"

# Indirections so tests can control time and skip backoff delays.
_now: Callable[[], float] = time.time
RETRY_SLEEP: Callable[[float], Awaitable[None]] = asyncio.sleep


# --- PKCE and scopes ---------------------------------------------------------------------


def make_pkce() -> tuple[str, str]:
    """Return (code_verifier, S256 code_challenge)."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def scopes_for(*, write: bool) -> list[str]:
    scopes = [SCOPE_READONLY, SCOPE_ANALYTICS]
    if write:
        scopes.append(SCOPE_WRITE)
    return scopes


# --- Token store -------------------------------------------------------------------------


def save_token(settings: Settings, data: dict[str, Any]) -> None:
    """Write the token file atomically with mode 0600 (directory 0700 when we create it)."""
    path = settings.token_path
    directory = os.path.dirname(path) or "."
    existed = os.path.isdir(directory)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    if not existed:
        os.chmod(directory, 0o700)
    tmp = f"{path}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read_token(settings: Settings) -> dict[str, Any] | None:
    try:
        with open(settings.token_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (FileNotFoundError, ValueError, OSError):
        return None
    if not isinstance(data, dict) or not data.get("refresh_token"):
        return None
    return data


def status(settings: Settings) -> dict[str, Any]:
    """Login state from the token file only (no network, no token values)."""
    data = read_token(settings)
    if data is None:
        return {"logged_in": False, "scopes": []}
    return {"logged_in": True, "scopes": [str(s) for s in data.get("scopes", [])]}


def _login_required(message: str, *, write: bool = False) -> YTSMError:
    return YTSMError(ErrorCode.OAUTH_REQUIRED, message, WRITE_LOGIN_HINT if write else LOGIN_HINT)


# --- Token endpoint ----------------------------------------------------------------------


def _error_code(response: httpx.Response) -> str:
    try:
        return str(response.json().get("error", ""))
    except (ValueError, AttributeError):
        return ""


def _client_credentials(settings: Settings) -> tuple[str, str]:
    if settings.oauth_client_id is None or settings.oauth_client_secret is None:
        raise YTSMError(
            ErrorCode.OAUTH_REQUIRED,
            "OAuth is not configured.",
            "Create a 'Desktop app' OAuth client in Google Cloud Console and set "
            "YOUTUBE_OAUTH_CLIENT_ID and YOUTUBE_OAUTH_CLIENT_SECRET. See "
            "https://github.com/yasinkocakdev/youtube-super-mcp#your-own-channel-oauth",
        )
    return settings.oauth_client_id, settings.oauth_client_secret


async def _post_token(settings: Settings, form: dict[str, str]) -> httpx.Response:
    factory = make_http_client_factory(settings)
    failure: YTSMError | None = None
    response: httpx.Response | None = None
    try:
        async with factory() as client:
            response = await client.post(TOKEN_URL, data=form)
    except httpx.HTTPError as exc:
        failure = YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Could not reach Google's token endpoint ({type(exc).__name__}).",
            "Check your internet connection and try again.",
            retryable=True,
        )
    if failure is not None:
        raise failure
    assert response is not None
    return response


def _token_record(body: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    scope = body.get("scope")
    scopes = str(scope).split() if scope else list((previous or {}).get("scopes", []))
    return {
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token") or (previous or {}).get("refresh_token"),
        "expires_at": _now() + float(body.get("expires_in", 3600)),
        "scopes": scopes,
    }


# --- Login (loopback + PKCE) -------------------------------------------------------------


class _Loopback:
    """HTTP server on 127.0.0.1 (random free port) that receives the redirect.

    Only a callback carrying our `state` ends the wait: any local process can reach the port.
    """

    def __init__(self, state: str) -> None:
        self.params: dict[str, str] | None = None
        self.rejected = False
        self._event = threading.Event()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = CALLBACK_READ_TIMEOUT_S

            def do_GET(self) -> None:
                parsed = urllib.parse.urlsplit(self.path)
                query = dict(urllib.parse.parse_qsl(parsed.query))
                if parsed.path != "/" or not ({"code", "error"} & query.keys()):
                    self.send_error(404)
                    return
                ours = secrets.compare_digest(query.get("state", "").encode(), state.encode())
                if not ours:
                    outer.rejected = True
                    text = "Login failed: this request did not come from your sign-in."
                elif "code" in query:
                    text = "Login complete. You can close this tab."
                else:
                    text = f"Login failed: {html.escape(query.get('error', ''))}."
                body = f"<!doctype html><title>youtube-super-mcp</title><p>{text}</p>".encode()
                self.send_response(200 if ours else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                if ours:
                    outer.params = query
                    outer._event.set()

            def log_message(self, format: str, *args: Any) -> None:
                pass

        # One thread per connection, so an idle one blocks neither the redirect nor close().
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(
            target=lambda: self._server.serve_forever(poll_interval=0.02), daemon=True
        )

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def start(self) -> None:
        self._thread.start()

    def wait(self, timeout: float) -> bool:
        return self._event.wait(timeout)

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


async def login(
    settings: Settings,
    write: bool,
    open_browser: bool,
    *,
    announce: Callable[[str], None] = print,
    timeout: float = LOGIN_TIMEOUT_S,
) -> list[str]:
    """Run the installed-app loopback flow and store the token. Returns the granted scopes."""
    client_id, client_secret = _client_credentials(settings)
    verifier, challenge = make_pkce()
    state = secrets.token_urlsafe(24)
    server = _Loopback(state)
    try:
        server.start()
        redirect_uri = f"http://127.0.0.1:{server.port}"
        query = urllib.parse.urlencode(
            {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": " ".join(scopes_for(write=write)),
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": state,
                "access_type": "offline",
                "prompt": "consent",
            }
        )
        url = f"{AUTH_URL}?{query}"
        announce(f"Open this URL to sign in (waiting up to {int(timeout)} s):")
        announce(url)
        if open_browser:
            webbrowser.open(url)
        arrived = await asyncio.to_thread(server.wait, timeout)
    finally:
        server.close()
    if not arrived or server.params is None:
        reason = (
            "only redirects with a wrong or missing OAuth state arrived."
            if server.rejected
            else "no redirect arrived."
        )
        raise _login_required(f"Login timed out: {reason}", write=write)
    params = server.params
    if "code" not in params:
        raise _login_required(
            f"Google reported an error: {params.get('error', 'unknown')}.", write=write
        )

    response = await _post_token(
        settings,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": params["code"],
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
    )
    if response.status_code != 200:
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Google refused the login code (HTTP {response.status_code}, "
            f"{_error_code(response) or 'no error code'}).",
            "Check the client ID/secret and that you added yourself as a test user; then retry.",
        )
    record = _token_record(response.json(), None)
    if not record["refresh_token"]:
        raise _login_required("Google returned no refresh token.", write=write)
    save_token(settings, record)
    scopes: list[str] = record["scopes"]
    return scopes


class LogoutResult(NamedTuple):
    removed: bool  # a saved login existed and its file is gone
    revoked: bool  # Google confirmed the revocation


async def logout(settings: Settings) -> LogoutResult:
    """Revoke the token at Google (best effort) and delete the file."""
    data = read_token(settings)
    if data is None:
        return LogoutResult(removed=False, revoked=False)
    revoked = False
    try:
        factory = make_http_client_factory(settings)
        async with factory() as client:
            response = await client.post(REVOKE_URL, data={"token": data["refresh_token"]})
        revoked = response.status_code == 200
    except httpx.HTTPError:
        pass  # local deletion still happens; the caller tells the user to revoke by hand
    with contextlib.suppress(FileNotFoundError):
        os.unlink(settings.token_path)
    return LogoutResult(removed=True, revoked=revoked)


# --- Access token for tools --------------------------------------------------------------


async def get_access_token(deps: Deps, *, required_scope: str | None = None) -> str:
    """Return a valid access token, refreshing it when it expires within 60 s."""
    settings = deps.settings
    data = read_token(settings)
    if data is None:
        raise _login_required("You are not logged in to YouTube (OAuth).")
    scopes = [str(s) for s in data.get("scopes", [])]
    if required_scope is not None and required_scope not in scopes:
        raise _login_required(
            "The saved login does not include permission to post comments.", write=True
        )
    if float(data.get("expires_at", 0)) - EXPIRY_SKEW_S > _now():
        return str(data["access_token"])

    client_id, client_secret = _client_credentials(settings)
    response = await _post_token(
        settings,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": str(data["refresh_token"]),
            "grant_type": "refresh_token",
        },
    )
    if response.status_code != 200:
        if _error_code(response) == "invalid_grant":
            raise _login_required(
                "Google no longer accepts the saved login (expired or revoked).",
                write=SCOPE_WRITE in scopes,
            )
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Refreshing the login failed (HTTP {response.status_code}, "
            f"{_error_code(response) or 'no error code'}).",
            "Try again later; if it persists run: youtube-super-mcp auth login",
            retryable=response.status_code >= 500,
        )
    record = _token_record(response.json(), data)
    save_token(settings, record)
    return str(record["access_token"])


# --- Authorized requests -----------------------------------------------------------------


def _reason(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["errors"][0]["reason"])
    except (ValueError, KeyError, IndexError, TypeError):
        return ""


def _map_api_error(response: httpx.Response, subject: str, deps: Deps) -> YTSMError:
    status_code = response.status_code
    reason = _reason(response)
    if reason in {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
        reset = deps.ledger.reset_at().isoformat(timespec="minutes")
        return YTSMError(
            ErrorCode.QUOTA_EXCEEDED,
            "Google reports the API quota as used up.",
            f"The Data API quota resets at midnight Pacific Time ({reset}); try again later.",
        )
    if status_code == 401 or reason in {"insufficientPermissions", "forbidden"}:
        return _login_required(
            f"Google rejected the saved login for {subject} (HTTP {status_code}"
            + (f", {reason}" if reason else "")
            + ")."
        )
    if status_code == 404:
        return YTSMError(
            ErrorCode.NOT_FOUND,
            f"Google found no {subject}.",
            "Check the ID; the item may be deleted or not visible to your account.",
        )
    return YTSMError(
        ErrorCode.UPSTREAM_ERROR,
        f"Google answered HTTP {status_code} for {subject}" + (f" ({reason})." if reason else "."),
        "Try again later; if it persists, check the arguments.",
        retryable=status_code == 429 or status_code >= 500,
    )


async def authorized_json(
    deps: Deps,
    method: str,
    url: str,
    *,
    subject: str,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    quota_method: str | None = None,
    required_scope: str | None = None,
) -> dict[str, Any]:
    """Call a Google API with `Authorization: Bearer`; return the JSON body.

    `quota_method` (a key of `guards.quota.COSTS`) is checked first and recorded once the
    request reached Google; leave it None for APIs outside the Data API quota (Analytics).
    GET is retried on 429/5xx; POST is sent exactly once (a retried insert could post twice).
    """
    token = await get_access_token(deps, required_scope=required_scope)
    if quota_method is not None:
        deps.ledger.check(quota_method)
    headers = {"Authorization": f"Bearer {token}"}

    async def attempt() -> httpx.Response:
        async with deps.http_client_factory() as client:
            response = await client.request(
                method, url, params=params, json=json_body, headers=headers
            )
        if quota_method is not None:
            deps.ledger.record(quota_method)
        if method == "GET" and (response.status_code == 429 or response.status_code >= 500):
            response.raise_for_status()
        return response

    failure: YTSMError | None = None
    response: httpx.Response | None = None
    try:
        if method == "GET":
            response = await with_retry(attempt, sleep=lambda s: RETRY_SLEEP(s))
        else:
            response = await attempt()
    except httpx.HTTPStatusError as exc:
        failure = _map_api_error(exc.response, subject, deps)
    except httpx.HTTPError as exc:
        failure = YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Could not reach Google ({type(exc).__name__}).",
            "Check your internet connection (or YTSM_PROXY_URL) and try again.",
            retryable=method == "GET",
        )
    if failure is not None:
        raise failure
    assert response is not None
    if response.status_code >= 400:
        raise _map_api_error(response, subject, deps)
    body: dict[str, Any] = response.json()
    return body
