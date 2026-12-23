"""Behaviour that no other test would notice losing."""

import respx

from tests.fixtures.fake_ytt import FakeApi
from tests.unit.test_comments_tool import call, make, page, thread
from youtube_super_mcp.config import Settings, load_settings
from youtube_super_mcp.deps import build_deps, make_http_client_factory
from youtube_super_mcp.services import comments, transcripts
from youtube_super_mcp.sources import timedtext
from youtube_super_mcp.sources.comments_api import COMMENT_THREADS_URL


async def test_translated_transcript_is_not_served_as_the_native_one(tmp_path, monkeypatch):
    api = FakeApi()
    monkeypatch.setattr(timedtext, "_make_api", lambda proxy_url: api)
    api.add("en", generated=False)
    api.add("tr", generated=False)
    deps = build_deps(Settings(cache_dir=str(tmp_path), timedtext_rps=1000.0))
    video = "abcdefghijk"

    await transcripts.load_transcript(deps, video, languages=["en"])
    translated = await transcripts.load_transcript(deps, video, languages=["tr"], translate_to="en")

    assert translated.meta.translated_from == "tr"
    assert translated.cached is False


@respx.mock
async def test_cached_comments_expire_after_an_hour(tmp_path, monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(comments.time, "time", lambda: now[0])
    route = respx.get(COMMENT_THREADS_URL).mock(return_value=page([thread("c1", "t")]))
    server, _ = make(tmp_path)

    await call(server, {})
    now[0] += 3601
    again = (await call(server, {})).structured_content

    assert again["cached"] is False
    assert route.call_count == 2


def test_http_requests_cannot_hang_forever():
    timeout = make_http_client_factory(Settings())().timeout
    assert None not in (timeout.connect, timeout.read, timeout.write, timeout.pool)


def test_tilde_in_paths_means_the_home_folder(tmp_path, monkeypatch):
    for name in ("HOME", "USERPROFILE"):  # POSIX, Windows
        monkeypatch.setenv(name, str(tmp_path))

    s = load_settings({"YTSM_CACHE_DIR": "~/cache", "YTSM_TOKEN_PATH": "~/cfg/token.json"})

    assert s.cache_dir == f"{tmp_path}/cache"
    assert s.token_path == f"{tmp_path}/cfg/token.json"
