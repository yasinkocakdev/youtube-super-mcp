import json
import re
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp import Client

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.server import create_server

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / "skills"
SKILL_NAMES = [
    "yt-ozet",
    "yt-cevir",
    "yt-sor",
    "yt-notlar",
    "yt-yorumlar",
    "yt-tarif",
    "yt-adimlar",
    "yt-kod",
    "yt-urunler",
    "yt-sponsor",
    "yt-seo",
    "yt-kapak",
    "yt-shorts",
]
PROMPT_OF = {
    "yt-ozet": "summary",
    "yt-cevir": "translate",
    "yt-sor": "ask",
    "yt-notlar": "notes",
    "yt-yorumlar": "comment_insights",
    "yt-tarif": "recipe_card",
    "yt-adimlar": "tutorial_steps",
    "yt-kod": "code_extraction",
    "yt-urunler": "product_list",
    "yt-sponsor": "sponsor_segments",
    "yt-seo": "seo_pack",
    "yt-kapak": "thumbnail_brief",
    "yt-shorts": "shorts_plan",
}
ARGS_OF = {
    "yt-ozet": {"video": "dQw4w9WgXcQ"},
    "yt-cevir": {"video": "dQw4w9WgXcQ", "target_language": "German"},
    "yt-sor": {"video": "dQw4w9WgXcQ", "question": "q"},
    "yt-notlar": {"video": "dQw4w9WgXcQ"},
    "yt-yorumlar": {"video": "dQw4w9WgXcQ"},
    **{
        name: {"video": "dQw4w9WgXcQ"}
        for name in (
            "yt-tarif",
            "yt-adimlar",
            "yt-kod",
            "yt-urunler",
            "yt-sponsor",
            "yt-seo",
            "yt-kapak",
            "yt-shorts",
        )
    },
}
TOOL_RE = re.compile(r"`([a-z]+(?:_[a-z]+)+)`")


def parse_skill(path: Path) -> tuple[dict[str, str], str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    assert match, f"{path} has no frontmatter"
    meta = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip("\"'")
    return meta, match.group(2)


@pytest.fixture
def server(tmp_path):
    settings = Settings(cache_dir=str(tmp_path))
    deps = build_deps(settings, now=lambda: datetime(2026, 12, 16, tzinfo=UTC))
    return create_server(deps)


def test_skill_folders_are_exactly_the_expected():
    assert sorted(p.name for p in SKILLS.iterdir() if p.is_dir()) == sorted(SKILL_NAMES)


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_frontmatter(name):
    meta, body = parse_skill(SKILLS / name / "SKILL.md")
    assert meta["name"] == name
    assert meta["description"]
    assert f"/{name}" in meta["description"]
    assert body.strip()


@pytest.mark.parametrize("name", SKILL_NAMES)
async def test_mentioned_tools_exist(server, name):
    async with Client(server) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
    _, body = parse_skill(SKILLS / name / "SKILL.md")
    assert any(f"`{t}`" in body for t in tools), "skill mentions no tools"
    for candidate in TOOL_RE.findall(body):
        # snake_case identifiers that look like tool names must be real tools or known params
        if candidate in {"next_cursor", "start_s", "end_s", "video_id", "translate_to"}:
            continue
        assert candidate in tools, f"{candidate} is not a server tool"


@pytest.mark.parametrize("name", SKILL_NAMES)
async def test_skill_and_prompt_use_the_same_tools(server, name):
    async with Client(server) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
        prompt = await client.get_prompt(
            PROMPT_OF[name],
            ARGS_OF[name],
        )
    prompt_text = "\n".join(m.content.text for m in prompt.messages)
    _, body = parse_skill(SKILLS / name / "SKILL.md")
    in_prompt = {t for t in tools if f"`{t}`" in prompt_text}
    in_skill = {t for t in tools if f"`{t}`" in body}
    assert in_prompt == in_skill


def test_yt_cevir_never_uses_translate_to():
    meta, body = parse_skill(SKILLS / "yt-cevir" / "SKILL.md")
    assert "translate_to" not in body
    assert "translate_to" not in meta["description"]
    assert 'format="segments"' in body


def test_yt_ozet_key_points_use_segment_level_links():
    # A short video without chapters is one chunk, so chunk links alone give every key
    # point the same timestamp; the summary must locate points with search_transcript.
    _, body = parse_skill(SKILLS / "yt-ozet" / "SKILL.md")
    prompt = (ROOT / "src" / "youtube_super_mcp" / "prompts" / "summary.md").read_text()
    for text in (body, prompt):
        assert "`search_transcript`" in text


def test_plugin_manifest_and_mcp_json():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert plugin["name"] == "youtube-super-mcp"
    assert plugin["version"] == version
    assert plugin["description"]
    mcp = json.loads((ROOT / ".mcp.json").read_text())
    server = mcp["mcpServers"]["youtube-super-mcp"]
    assert server["command"] == "uv"
    assert "${CLAUDE_PLUGIN_ROOT}" in " ".join(server["args"])
    assert server["args"][-1] == "youtube-super-mcp"
    # Plugin users only need runtime deps, and the lock file must be used as is.
    assert "--no-dev" in server["args"] and "--frozen" in server["args"]
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    assert market["name"] == "youtube-super-mcp"
    entry = market["plugins"][0]
    assert entry["name"] == plugin["name"] and entry["source"] == "./"
    assert entry["version"] == version
