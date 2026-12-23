import json

import httpx
import respx
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server
from youtube_super_mcp.sources.comments_api import COMMENT_THREADS_URL

KEY = "AIzaSyTopSecretKey_0123456789"
VID = "abcdefghijk"


def thread(cid, text, *, likes=1, replies=None, total_replies=0, edited=False):
    top = {
        "id": cid,
        "snippet": {
            "authorDisplayName": f"User {cid}",
            "authorChannelUrl": "http://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx",
            "authorProfileImageUrl": "https://example.invalid/a.jpg",
            "textDisplay": text,
            "likeCount": likes,
            "publishedAt": "2026-01-01T00:00:00Z",
            "updatedAt": "2026-01-02T00:00:00Z" if edited else "2026-01-01T00:00:00Z",
        },
    }
    item = {
        "id": cid,
        "snippet": {"topLevelComment": top, "totalReplyCount": total_replies},
    }
    if replies:
        item["replies"] = {"comments": [{**top, "id": r} for r in replies]}
    return item


def page(items, token=None):
    body = {"items": items}
    if token:
        body["nextPageToken"] = token
    return httpx.Response(200, json=body)


def make(tmp_path):
    deps = build_deps(Settings(cache_dir=str(tmp_path), youtube_api_key=KEY))
    return create_server(deps), deps


async def call(server, args):
    async with Client(server) as client:
        return await client.call_tool("get_comments", {"video": VID, **args})


@respx.mock
async def test_top_mode_result_shape_and_privacy(tmp_path):
    route = respx.get(COMMENT_THREADS_URL).mock(
        return_value=page([thread("c1", "Nice", likes=5, edited=True, total_replies=2)])
    )
    server, deps = make(tmp_path)
    result = await call(server, {})
    s = result.structured_content
    assert s["video_id"] == VID
    assert s["mode"] == "top"
    assert s["total"] == 1
    assert s["scanned"] == 1
    assert s["cached"] is False
    assert s["quota_units"] == 1
    assert s["comments_disabled"] is False
    item = s["items"][0]
    assert item["comment_id"] == "c1"
    assert item["author"] == "User c1"
    assert item["text"] == "Nice"
    assert item["likes"] == 5
    assert item["updated"] is True
    assert item["reply_count"] == 2
    assert item["replies"] == []
    assert item["link"] == f"https://www.youtube.com/watch?v={VID}&lc=c1"
    dumped = json.dumps(s)
    assert "UCxxxx" not in dumped
    assert "example.invalid" not in dumped
    assert KEY not in dumped
    assert route.calls[0].request.url.params["order"] == "relevance"


@respx.mock
async def test_recent_mode_uses_time_order(tmp_path):
    route = respx.get(COMMENT_THREADS_URL).mock(return_value=page([thread("c1", "x")]))
    server, _ = make(tmp_path)
    await call(server, {"mode": "recent"})
    assert route.calls[0].request.url.params["order"] == "time"


@respx.mock
async def test_paging_until_limit_and_truncation(tmp_path):
    route = respx.get(COMMENT_THREADS_URL).mock(
        side_effect=[
            page([thread(f"a{i}", "t") for i in range(100)], "P2"),
            page([thread(f"b{i}", "t") for i in range(100)], "P3"),
            page([thread("never", "t")]),
        ]
    )
    server, _ = make(tmp_path)
    s = (await call(server, {"limit": 150})).structured_content
    assert s["total"] == 150
    assert s["quota_units"] == 2
    assert len(route.calls) == 2
    assert route.calls[1].request.url.params["pageToken"] == "P2"


@respx.mock
async def test_stops_when_no_next_page(tmp_path):
    route = respx.get(COMMENT_THREADS_URL).mock(return_value=page([thread("c1", "t")]))
    server, _ = make(tmp_path)
    s = (await call(server, {"limit": 500})).structured_content
    assert s["total"] == 1
    assert len(route.calls) == 1


@respx.mock
async def test_replies_on_and_off(tmp_path):
    route = respx.get(COMMENT_THREADS_URL).mock(
        return_value=page([thread("c1", "t", replies=["r1", "r2"], total_replies=2)])
    )
    server, _ = make(tmp_path)
    off = (await call(server, {})).structured_content["items"][0]
    assert off["replies"] == []
    on = (await call(server, {"include_replies": True})).structured_content["items"][0]
    assert [r["comment_id"] for r in on["replies"]] == ["r1", "r2"]
    assert on["replies"][0]["link"].endswith("&lc=r1")
    assert route.calls[-1].request.url.params["part"] == "snippet,replies"


@respx.mock
async def test_dedupe_by_comment_id(tmp_path):
    respx.get(COMMENT_THREADS_URL).mock(
        side_effect=[
            page([thread("c1", "a"), thread("c2", "b")], "P2"),
            page([thread("c2", "b"), thread("c3", "c")]),
        ]
    )
    server, _ = make(tmp_path)
    s = (await call(server, {"limit": 10})).structured_content
    assert [i["comment_id"] for i in s["items"]] == ["c1", "c2", "c3"]


@respx.mock
async def test_questions_mode_filters_and_reports_scanned(tmp_path):
    respx.get(COMMENT_THREADS_URL).mock(
        return_value=page(
            [
                thread("c1", "Great video"),
                thread("c2", "How does this work"),
                thread("c3", "Kimse bilmiyor"),
                thread("c4", "Bunu yapabilir miyiz"),
            ]
        )
    )
    server, _ = make(tmp_path)
    s = (await call(server, {"mode": "questions"})).structured_content
    assert [i["comment_id"] for i in s["items"]] == ["c2", "c4"]
    assert s["scanned"] == 4
    assert s["total"] == 2


@respx.mock
async def test_questions_scan_cap(tmp_path):
    # limit=2 -> scan at most 10 threads; pages hold 100 threads, so one page is read
    # and the cap stops further paging even though no question was found.
    route = respx.get(COMMENT_THREADS_URL).mock(
        return_value=page([thread(f"c{i}", "nice") for i in range(100)], "NEXT")
    )
    server, _ = make(tmp_path)
    s = (await call(server, {"mode": "questions", "limit": 2})).structured_content
    assert len(route.calls) == 1
    assert s["total"] == 0
    assert s["scanned"] == 100


@respx.mock
async def test_questions_scan_cap_pages(tmp_path):
    # limit=30 -> cap 150: two pages (200 scanned) then stop.
    route = respx.get(COMMENT_THREADS_URL).mock(
        side_effect=lambda r: page(
            [thread(f"{r.url.params.get('pageToken', 'p')}{i}", "nice") for i in range(100)],
            "N" + r.url.params.get("pageToken", ""),
        )
    )
    server, _ = make(tmp_path)
    s = (await call(server, {"mode": "questions", "limit": 30})).structured_content
    assert len(route.calls) == 2
    assert s["scanned"] == 200


@respx.mock
async def test_cache_hit_makes_no_http_and_refresh_refetches(tmp_path):
    route = respx.get(COMMENT_THREADS_URL).mock(return_value=page([thread("c1", "t")]))
    server, deps = make(tmp_path)
    await call(server, {})
    second = (await call(server, {})).structured_content
    assert second["cached"] is True
    assert second["quota_units"] == 0
    assert len(route.calls) == 1
    await call(server, {"refresh": True})
    assert len(route.calls) == 2
    # a different request key is a different cache entry
    await call(server, {"mode": "recent"})
    assert len(route.calls) == 3


@respx.mock
async def test_comments_disabled_is_error(tmp_path):
    respx.get(COMMENT_THREADS_URL).mock(
        return_value=httpx.Response(
            403,
            json={
                "error": {"code": 403, "message": "m", "errors": [{"reason": "commentsDisabled"}]}
            },
        )
    )
    server, _ = make(tmp_path)
    result = await call(server, {})
    assert result.is_error is True
    assert "COMMENTS_DISABLED" in result.content[0].text
    assert KEY not in result.content[0].text


async def test_invalid_args(tmp_path):
    server, _ = make(tmp_path)
    for args in ({"mode": "bogus"}, {"limit": 0}, {"limit": 1001}):
        result = await call(server, args)
        assert result.is_error is True
        assert "INVALID_ARGUMENT" in result.content[0].text


async def test_no_key_error(tmp_path):
    deps = build_deps(Settings(cache_dir=str(tmp_path)))
    result = await call(create_server(deps), {})
    assert result.is_error is True
    assert "API_KEY_MISSING" in result.content[0].text


def test_description_mentions_essentials(tmp_path):
    server, _ = make(tmp_path)
    import asyncio

    async def go():
        async with Client(server) as client:
            return {t.name: t for t in (await client.list_tools()).tools}

    tool = asyncio.run(go())["get_comments"]
    for word in ("YOUTUBE_API_KEY", "comment_insights", "/yt-comments", "never posts", "5"):
        assert word in tool.description
