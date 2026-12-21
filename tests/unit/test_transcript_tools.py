import json

import pytest
from mcp import Client
from youtube_transcript_api import IpBlocked, TranscriptsDisabled

from tests.fixtures.fake_ytt import FakeApi
from youtube_super_mcp.config import Settings
from youtube_super_mcp.core import formats
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.models import Segment
from youtube_super_mcp.server import create_server
from youtube_super_mcp.services import transcripts
from youtube_super_mcp.sources import timedtext

VID = "zjkBMFhNj_g"


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(timedtext, "_make_api", lambda proxy_url: fake)

    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(transcripts, "_sleep", no_sleep)
    return fake


@pytest.fixture
def server(tmp_path, api):
    deps = build_deps(Settings(cache_dir=str(tmp_path), timedtext_rps=1000.0))
    return create_server(deps)


async def call(server, tool, args):
    async with Client(server) as client:
        return await client.call_tool(tool, args)


def error_payload(result):
    assert result.is_error is True
    text = result.content[0].text
    return json.loads(text[text.index("{") :])


async def test_tools_are_registered_with_guiding_descriptions(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert {"list_transcript_languages", "get_transcript", "server_status"} <= set(tools)
    desc = tools["get_transcript"].description.lower()
    assert "unofficial" in desc and "caption" in desc
    assert "next_cursor" in desc and "cursor" in desc
    assert "summar" in desc and "translat" in desc and "llm" in desc
    assert "unofficial" in tools["list_transcript_languages"].description.lower()
    schema = tools["get_transcript"].input_schema
    assert schema["properties"]["format"]["enum"] == ["text", "segments", "srt", "vtt"]
    assert schema["properties"]["prefer"]["enum"] == ["manual", "auto", "any"]
    # `video` or its alias `url` is enforced in code (INVALID_ARGUMENT), so the schema
    # cannot mark `video` required; its description says so instead.
    assert "required" not in schema
    assert "Required" in schema["properties"]["video"]["description"]
    assert "Alias of `video`" in schema["properties"]["url"]["description"]


async def test_list_transcript_languages(server, api):
    api.add("tr", generated=False, name="Turkish", targets=(("en", "English"), ("de", "German")))
    api.add("en", generated=True, name="English (auto-generated)", targets=(("en", "English"),))
    res = await call(server, "list_transcript_languages", {"video": "https://youtu.be/" + VID})
    assert res.is_error is False
    s = res.structured_content
    assert s["video_id"] == VID
    assert s["tracks"] == [
        {"language": "tr", "name": "Turkish", "kind": "manual", "translatable": True},
        {
            "language": "en",
            "name": "English (auto-generated)",
            "kind": "auto",
            "translatable": True,
        },
    ]
    assert s["translation_targets_partial"] == ["en", "de"]
    assert s["cached"] is False and isinstance(s["fetched_at"], int)
    again = await call(server, "list_transcript_languages", {"video": VID})
    assert again.structured_content["cached"] is True
    assert api.list_calls == 1


async def test_get_transcript_text_default(server, api):
    api.add("tr", generated=True, n=3)
    res = await call(server, "get_transcript", {"video": "https://www.youtube.com/shorts/" + VID})
    assert res.is_error is False
    s = res.structured_content
    assert s["meta"]["video_id"] == VID
    assert s["meta"]["kind"] == "auto" and s["meta"]["language"] == "tr"
    assert s["meta"]["source"] == "youtube-timedtext"
    assert s["content"].splitlines()[0] == "[00:00] tr 0 çğış"
    assert s["segments"] is None
    assert s["next_cursor"] is None
    assert s["total_segments"] == 3
    assert s["cached"] is False
    again = await call(server, "get_transcript", {"video": VID})
    assert again.structured_content["cached"] is True


async def test_get_transcript_formats(server, api):
    api.add("tr", generated=True, n=3)
    seg = await call(server, "get_transcript", {"video": VID, "format": "segments"})
    s = seg.structured_content
    assert s["content"] is None
    assert [x["id"] for x in s["segments"]] == [0, 1, 2]
    assert s["segments"][1] == {"id": 1, "start": 2.0, "end": 3.5, "text": "tr 1 çğış"}

    srt = await call(server, "get_transcript", {"video": VID, "format": "srt"})
    assert srt.structured_content["content"].startswith("1\n00:00:00,000 --> 00:00:01,500\n")
    vtt = await call(server, "get_transcript", {"video": VID, "format": "vtt"})
    assert vtt.structured_content["content"].startswith("WEBVTT\n\n1\n00:00:00.000")
    plain = await call(server, "get_transcript", {"video": VID, "timestamps": False})
    assert "[" not in plain.structured_content["content"]


async def test_get_transcript_window(server, api):
    api.add("tr", generated=True, n=10)  # segment i spans [2i, 2i+1.5]
    res = await call(
        server, "get_transcript", {"video": VID, "format": "segments", "start_s": 4, "end_s": 9}
    )
    assert [x["id"] for x in res.structured_content["segments"]] == [2, 3, 4]
    assert res.structured_content["total_segments"] == 3


async def test_pagination_round_trip_through_the_client(server, api):
    api.add("tr", generated=True, n=2500)
    full = None
    pages = []
    cursor = None
    async with Client(server) as client:
        while True:
            args = {"video": VID, "format": "srt"}
            if cursor:
                args["cursor"] = cursor
            res = await client.call_tool("get_transcript", args)
            assert res.is_error is False
            s = res.structured_content
            assert len(s["content"]) <= 20_000
            pages.append(s["content"])
            cursor = s["next_cursor"]
            assert s["total_segments"] == 2500
            if cursor is None:
                break
    assert len(pages) > 2
    segs = [
        Segment(id=i, start=i * 2.0, end=i * 2.0 + 1.5, text=f"tr {i} çğış") for i in range(2500)
    ]
    full = formats.to_srt(segs)
    assert "".join(pages) == full
    assert api.fetch_calls == 1  # later pages come from the cache


async def test_translation_through_tool(server, api):
    api.add("tr", generated=True)
    res = await call(server, "get_transcript", {"video": VID, "translate_to": "en"})
    m = res.structured_content["meta"]
    assert m["language"] == "en" and m["is_translation"] is True
    assert m["translated_from"] == "tr" and m["kind"] == "auto"


async def test_refresh_flag(server, api):
    api.add("tr", generated=True)
    await call(server, "get_transcript", {"video": VID})
    res = await call(server, "get_transcript", {"video": VID, "refresh": True})
    assert res.structured_content["cached"] is False
    assert api.fetch_calls == 2


async def test_errors_reach_client_as_json_codes(server, api):
    bad_ref = await call(server, "get_transcript", {"video": "https://example.com/x"})
    assert error_payload(bad_ref)["code"] == "INVALID_VIDEO_REF"

    api.list_errors.append(TranscriptsDisabled(VID))
    none = await call(server, "get_transcript", {"video": VID})
    p = error_payload(none)
    assert p["code"] == "NO_TRANSCRIPT" and p["hint"] and p["retryable"] is False

    api.add("tr", generated=True)
    lang = await call(server, "get_transcript", {"video": VID, "languages": ["fr"]})
    p = error_payload(lang)
    assert p["code"] == "LANGUAGE_NOT_AVAILABLE" and "tr (auto)" in p["hint"]

    listing = await call(server, "list_transcript_languages", {"video": "nope"})
    assert error_payload(listing)["code"] == "INVALID_VIDEO_REF"


async def test_argument_validation(server, api):
    api.add("tr", generated=True)
    assert (await call(server, "get_transcript", {"video": VID, "prefer": "best"})).is_error
    assert (await call(server, "get_transcript", {"video": VID, "format": "pdf"})).is_error
    assert (await call(server, "get_transcript", {"video": VID, "cursor": "garbage"})).is_error
    assert (await call(server, "get_transcript", {"video": VID, "start_s": 9, "end_s": 3})).is_error


async def test_refused_translation_surfaces_translation_unavailable(server, api):
    api.add("tr", generated=True)
    api.translate_error = IpBlocked(VID)
    res = await call(server, "get_transcript", {"video": VID, "translate_to": "en"})
    payload = error_payload(res)
    assert payload["code"] == "TRANSLATION_UNAVAILABLE"
    assert payload["retryable"] is False
    assert payload["hint"]


async def test_get_transcript_accepts_url_as_alias_of_video(server, api):
    # Models sometimes pass `url` instead of `video`; accept it instead of failing.
    api.add("tr", generated=True, n=2)
    res = await call(server, "get_transcript", {"url": "https://www.youtube.com/shorts/" + VID})
    assert res.is_error is False
    assert res.structured_content["meta"]["video_id"] == VID

    same = await call(server, "get_transcript", {"video": VID, "url": "https://youtu.be/" + VID})
    assert same.is_error is False


async def test_get_transcript_video_and_url_errors(server, api):
    api.add("tr", generated=True)
    neither = await call(server, "get_transcript", {})
    p = error_payload(neither)
    assert p["code"] == "INVALID_ARGUMENT" and "`video`" in p["hint"]

    conflict = await call(server, "get_transcript", {"video": VID, "url": "dQw4w9WgXcQ"})
    p = error_payload(conflict)
    assert p["code"] == "INVALID_ARGUMENT" and "`url`" in p["message"]

    bad = await call(server, "get_transcript", {"url": "https://example.com/x"})
    assert error_payload(bad)["code"] == "INVALID_VIDEO_REF"
