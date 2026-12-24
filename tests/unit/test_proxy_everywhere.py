"""YTSM_PROXY_URL protects the user's IP address: every client must go through it.

Two local servers that refuse every tunnel stand in for the configured proxy and for the proxy
of the environment (the trap), so nothing leaves the machine even when the code is wrong.
"""

import contextlib
import socketserver
import threading

import pytest

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import YTSMError
from youtube_super_mcp.services import transcripts
from youtube_super_mcp.sources import data_api, oauth, oembed

VID = "abcdefghijk"


class _Proxy(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self):
        self.hosts: set[str] = set()  # CONNECT targets seen
        super().__init__(("127.0.0.1", 0), _Refuse)
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.02}).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class _Refuse(socketserver.StreamRequestHandler):
    def handle(self):
        request = self.rfile.readline().decode()
        while self.rfile.readline().strip():
            pass
        self.server.hosts.add(request.split()[1].split(":")[0])
        self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")


async def _data_api(deps):
    await data_api.get_json(
        deps,
        "videos.list",
        "https://www.googleapis.com/youtube/v3/videos",
        {"id": VID},
        subject="video",
    )


async def _oembed(deps):
    await oembed.fetch_oembed(deps, VID)


async def _captions(deps):
    await transcripts.list_tracks(deps, VID)


async def _oauth_api(deps):
    await oauth.authorized_json(
        deps, "GET", "https://youtubeanalytics.googleapis.com/v2/reports", subject="report"
    )


async def _oauth_refresh(deps):
    oauth.save_token(deps.settings, {**oauth.read_token(deps.settings), "expires_at": 0})
    await oauth.get_access_token(deps)


async def _oauth_logout(deps):
    await oauth.logout(deps.settings)


@pytest.fixture
def proxies(monkeypatch):
    configured, trap = _Proxy(), _Proxy()
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
        if name != "NO_PROXY":
            monkeypatch.setenv(name, trap.url)
    yield configured, trap
    for server in (configured, trap):
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize(
    ("call", "host"),
    [
        (_data_api, "www.googleapis.com"),
        (_oembed, "www.youtube.com"),
        (_captions, "www.youtube.com"),
        (_oauth_api, "youtubeanalytics.googleapis.com"),
        (_oauth_refresh, "oauth2.googleapis.com"),
        (_oauth_logout, "oauth2.googleapis.com"),
    ],
)
async def test_request_goes_through_the_configured_proxy(
    tmp_path, monkeypatch, proxies, call, host
):
    async def no_sleep(_):
        pass

    for module in (data_api, oembed, oauth):
        monkeypatch.setattr(module, "RETRY_SLEEP", no_sleep)
    monkeypatch.setattr(transcripts, "_sleep", no_sleep)
    configured, trap = proxies
    settings = Settings(
        cache_dir=str(tmp_path / "c"),
        proxy_url=configured.url,
        timedtext_rps=1000.0,
        youtube_api_key="k",
        oauth_client_id="id",
        oauth_client_secret="secret",
        token_path=str(tmp_path / "t.json"),
    )
    oauth.save_token(settings, {"access_token": "a", "refresh_token": "r", "expires_at": 9e12})

    with contextlib.suppress(YTSMError):  # the proxy refuses; logout reports no error at all
        await call(build_deps(settings))

    assert configured.hosts == {host}
    assert trap.hosts == set()
