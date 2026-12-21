"""Live transcript checks against the 3 project videos (run with `pytest -m live`).

Keep the request count low: YouTube blocks IPs after many requests. The cache is shared across
the tests in this module on purpose.
"""

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import parse_video_id
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import transcripts

pytestmark = pytest.mark.live

EN_AUTO = "zjkBMFhNj_g"
TR_AUTO = "iLAQaJH0Esw"
SHORT_URL = "https://www.youtube.com/shorts/rnZ_rEMj6ms"


@pytest.fixture(scope="module")
def deps(tmp_path_factory):
    return build_deps(Settings(cache_dir=str(tmp_path_factory.mktemp("live-cache"))))


async def test_english_auto_video(deps):
    first = await transcripts.load_transcript(deps, EN_AUTO)
    assert (first.meta.language, first.meta.kind) == ("en", "auto")
    assert first.meta.source == "youtube-timedtext"
    assert first.cached is False
    assert len(first.segments) > 1000  # ~1704 when this was written
    assert [s.id for s in first.segments[:3]] == [0, 1, 2]
    second = await transcripts.load_transcript(deps, EN_AUTO)
    assert second.cached is True
    assert len(second.segments) == len(first.segments)


async def test_turkish_auto_video_and_translation(deps):
    first = await transcripts.load_transcript(deps, TR_AUTO)
    assert (first.meta.language, first.meta.kind) == ("tr", "auto")
    assert (await transcripts.load_transcript(deps, TR_AUTO)).cached is True

    # YouTube often refuses machine translation; both outcomes are acceptable.
    try:
        translated = await transcripts.load_transcript(deps, TR_AUTO, translate_to="en")
    except YTSMError as exc:
        assert exc.code is ErrorCode.TRANSLATION_UNAVAILABLE
    else:
        assert translated.meta.language == "en"
        assert translated.meta.is_translation is True
        assert translated.meta.translated_from == "tr"
        assert translated.meta.kind == "auto"
        assert translated.segments
        again = await transcripts.load_transcript(deps, TR_AUTO, translate_to="en")
        assert again.cached is True

    # A refused translation must not have tripped the breaker: a plain fetch still works.
    deps.breaker.check("timedtext")
    short = await transcripts.load_transcript(deps, "rnZ_rEMj6ms")
    assert short.segments


async def test_shorts_url_through_the_tools(deps):
    assert parse_video_id(SHORT_URL) == "rnZ_rEMj6ms"
    server = create_server(deps)
    async with Client(server) as client:
        langs = await client.call_tool("list_transcript_languages", {"video": SHORT_URL})
        assert langs.is_error is False
        tracks = langs.structured_content["tracks"]
        assert any(t["language"] == "tr" and t["kind"] == "auto" for t in tracks)

        res = await client.call_tool("get_transcript", {"video": SHORT_URL})
        assert res.is_error is False
        s = res.structured_content
        assert (s["meta"]["language"], s["meta"]["kind"]) == ("tr", "auto")
        assert 5 <= s["total_segments"] <= 100  # ~24 when this was written
        assert s["next_cursor"] is None and s["content"].startswith("[00:")

        again = await client.call_tool("get_transcript", {"video": SHORT_URL})
        assert again.structured_content["cached"] is True
