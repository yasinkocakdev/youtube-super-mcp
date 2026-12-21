import re
from datetime import UTC, datetime

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

VIDEO = "https://youtu.be/dQw4w9WgXcQ"
NEW_PROMPTS = (
    "recipe_card",
    "tutorial_steps",
    "code_extraction",
    "product_list",
    "sponsor_segments",
    "seo_pack",
    "thumbnail_brief",
    "shorts_plan",
)
EXPECTED_TOOLS = {
    "recipe_card": ("get_video_info", "get_chunks", "get_transcript"),
    "tutorial_steps": ("get_video_info", "get_chunks", "get_transcript"),
    "code_extraction": ("get_video_info", "get_chunks", "get_transcript"),
    "product_list": ("get_video_info", "get_chunks", "get_transcript"),
    "sponsor_segments": ("get_video_info", "search_transcript", "get_transcript"),
    "seo_pack": ("get_video_info", "get_chunks", "list_videos"),
    "thumbnail_brief": ("get_video_info", "get_chunks"),
    "shorts_plan": ("get_video_info", "get_moment_signals", "get_transcript", "cut_clips"),
}


@pytest.fixture
def server(tmp_path):
    settings = Settings(cache_dir=str(tmp_path))
    deps = build_deps(settings, now=lambda: datetime(2026, 12, 16, tzinfo=UTC))
    return create_server(deps)


async def render(server, name, args):
    async with Client(server) as client:
        result = await client.get_prompt(name, args)
    return "\n".join(m.content.text for m in result.messages)


async def test_exactly_thirteen_prompts_with_expected_arguments(server):
    async with Client(server) as client:
        prompts = {p.name: p for p in (await client.list_prompts()).prompts}
    assert set(prompts) == {
        "summary",
        "translate",
        "ask",
        "notes",
        "comment_insights",
        *NEW_PROMPTS,
    }
    required = {
        name: {a.name for a in p.arguments or [] if a.required} for name, p in prompts.items()
    }
    optional = {
        name: {a.name for a in p.arguments or [] if not a.required} for name, p in prompts.items()
    }
    assert required == {
        "summary": {"video"},
        "translate": {"video", "target_language"},
        "ask": {"video", "question"},
        "notes": {"video"},
        "comment_insights": {"video"},
        **{name: {"video"} for name in NEW_PROMPTS},
    }
    assert optional["summary"] == {"language"}
    assert optional["notes"] == {"language"}
    assert optional["comment_insights"] == {"language"}
    for name in NEW_PROMPTS:
        assert optional[name] == {"language"}
    assert optional["translate"] == set()
    assert optional["ask"] == set()


async def test_summary_renders_workflow(server):
    text = await render(server, "summary", {"video": VIDEO})
    assert VIDEO in text
    for tool in ("get_video_info", "get_chunks", "next_cursor"):
        assert tool in text
    assert "&t=" in text
    assert "user's language" in text


async def test_summary_language_is_used(server):
    text = await render(server, "summary", {"video": VIDEO, "language": "Turkish"})
    assert "Turkish" in text
    assert "user's language" not in text


async def test_translate_uses_segments_and_never_translate_to(server):
    text = await render(server, "translate", {"video": VIDEO, "target_language": "German"})
    assert VIDEO in text
    assert "German" in text
    assert "get_transcript" in text
    assert "segments" in text
    assert "SRT" in text
    assert "translate_to" not in text


async def test_ask_searches_first_and_cites(server):
    text = await render(server, "ask", {"video": VIDEO, "question": "What is the main claim?"})
    assert VIDEO in text
    assert "What is the main claim?" in text
    assert text.index("search_transcript") < text.index("get_chunks")
    assert "start_s" in text
    assert "&t=" in text


async def test_notes_renders_structure(server):
    text = await render(server, "notes", {"video": VIDEO, "language": "French"})
    assert VIDEO in text
    assert "French" in text
    assert "get_chunks" in text
    assert "&t=" in text


async def test_comment_insights_renders_workflow_and_never_posts(server):
    text = await render(server, "comment_insights", {"video": VIDEO, "language": "German"})
    assert VIDEO in text
    assert "German" in text
    for tool in ("get_video_info", "get_comments"):
        assert f"`{tool}`" in text
    assert "questions" in text
    assert "&lc=" in text
    assert "approximate" in text
    assert "DRAFT" in text
    assert "never post" in text.lower()


@pytest.mark.parametrize("name", NEW_PROMPTS)
async def test_new_prompts_render_with_tools_and_rules(server, name):
    text = await render(server, name, {"video": VIDEO})
    assert VIDEO in text
    assert "user's language" in text
    for tool in EXPECTED_TOOLS[name]:
        assert f"`{tool}`" in text
    assert "&t=" in text
    assert "instead of inventing" in text
    assert not re.search(r"\{[a-z_]+\}", text), "unreplaced placeholder"


@pytest.mark.parametrize("name", NEW_PROMPTS)
async def test_new_prompts_use_language_argument(server, name):
    text = await render(server, name, {"video": VIDEO, "language": "Turkish"})
    assert "Write your answer in Turkish." in text
    assert "user's language" not in text


@pytest.mark.parametrize(
    "name",
    [
        "recipe_card",
        "tutorial_steps",
        "code_extraction",
        "product_list",
        "seo_pack",
        "thumbnail_brief",
    ],
)
async def test_chunk_based_prompts_page_through_long_transcripts(server, name):
    text = await render(server, name, {"video": VIDEO})
    assert "next_cursor" in text


async def test_recipe_card_never_invents_quantities(server):
    text = await render(server, "recipe_card", {"video": VIDEO})
    assert "not stated" in text
    assert "Never invent" in text


async def test_code_extraction_labels_reconstructed_code_and_suggests_frames(server):
    text = await render(server, "code_extraction", {"video": VIDEO})
    assert "reconstructed from narration, verify" in text
    assert "extract_frames tool" in text
    assert "`extract_frames`" not in text


async def test_sponsor_segments_has_english_and_turkish_cues(server):
    text = await render(server, "sponsor_segments", {"video": VIDEO})
    for cue in ("sponsored by", "brought to you by", "use code", "link in the description"):
        assert cue in text
    for cue in ("iş birliği", "indirim kodu", "açıklamadaki link", "reklam"):
        assert cue in text
    assert text.index("search_transcript") < text.index("get_transcript")
    for kind in ("sponsor", "affiliate", "self-promo"):
        assert kind in text


async def test_seo_pack_has_chapter_rules_and_honest_note(server):
    text = await render(server, "seo_pack", {"video": VIDEO})
    assert "0:00 Title" in text
    assert "starts at 0:00" in text
    assert "ascend" in text
    assert "10 seconds" in text
    assert "at least 3" in text
    assert "70 characters" in text
    assert "no search-volume" in text
    assert "search quota" in text


async def test_thumbnail_brief_shape(server):
    text = await render(server, "thumbnail_brief", {"video": VIDEO})
    assert "4 words" in text
    assert "extract_frames tool" in text
    assert "`extract_frames`" not in text


async def test_shorts_plan_workflow_and_safety_rules(server):
    text = await render(server, "shorts_plan", {"video": VIDEO})
    for tool in ("get_moment_signals", "cut_clips", "transcribe_local", "export_subtitles"):
        assert f"`{tool}`" in text
    assert text.index("`get_moment_signals`") < text.index("`get_transcript`")
    assert "3 to 5" in text
    assert "15 to 60" in text
    assert "hook" in text
    assert "vertical=true" in text
    assert "Ask first" in text
    assert "LOCAL" in text
    assert "Never suggest downloading" in text
    assert '"start"' in text
    assert '"label"' in text
