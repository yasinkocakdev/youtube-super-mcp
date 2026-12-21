"""MCP prompts: ready-made instructions that guide the user's own Claude.

The server never calls an LLM; each prompt only tells Claude which tools to call and
what shape the answer should have. Templates live next to this module as `.md` files.
"""

from __future__ import annotations

from importlib import resources
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

    from youtube_super_mcp.deps import Deps

_USER_LANGUAGE = "Write your answer in the user's language (the language of their messages)."


def load_template(name: str) -> str:
    return (resources.files(__package__) / f"{name}.md").read_text(encoding="utf-8")


def language_rule(language: str) -> str:
    language = language.strip()
    if not language:
        return _USER_LANGUAGE
    return f"Write your answer in {language}."


def render(name: str, **values: str) -> str:
    text = load_template(name)
    for key, value in values.items():
        text = text.replace("{" + key + "}", value)
    return text


def register(server: MCPServer, deps: Deps) -> None:
    @server.prompt(
        name="summary",
        description="Timestamped key points and a per-chapter summary of a YouTube video.",
    )
    def summary(video: str, language: str = "") -> str:
        return render("summary", video=video, language_rule=language_rule(language))

    @server.prompt(
        name="translate",
        description="Translate a video's transcript, keeping segment timestamps; outputs SRT.",
    )
    def translate(video: str, target_language: str) -> str:
        return render("translate", video=video, target_language=target_language)

    @server.prompt(
        name="ask",
        description="Answer a question using only the video's transcript, with timestamp links.",
    )
    def ask(video: str, question: str) -> str:
        return render("ask", video=video, question=question, language_rule=language_rule(""))

    @server.prompt(
        name="notes",
        description="Structured study notes (concepts, definitions, examples) with timestamps.",
    )
    def notes(video: str, language: str = "") -> str:
        return render("notes", video=video, language_rule=language_rule(language))

    @server.prompt(
        name="comment_insights",
        description=(
            "Themes, sentiment, frequent questions and reply drafts from a video's comments. "
            "Drafts are never posted."
        ),
    )
    def comment_insights(video: str, language: str = "") -> str:
        return render("comment_insights", video=video, language_rule=language_rule(language))

    for name, description in _VIDEO_PROMPTS.items():
        _register_video_prompt(server, name, description)


_VIDEO_PROMPTS: dict[str, str] = {
    "recipe_card": "Recipe card from a cooking video: ingredients, steps with timestamps, tips.",
    "tutorial_steps": (
        "Prerequisites, tools and numbered steps with timestamp links from a tutorial video."
    ),
    "code_extraction": (
        "Code shown or dictated in a programming video, with timestamps and commands to run."
    ),
    "product_list": "Products and brands in a video, with timestamps and sponsor signals.",
    "sponsor_segments": (
        "Find sponsor reads, brand integrations and self-promotion segments in a video."
    ),
    "seo_pack": (
        "For your own video: title options, description with chapters, tags and hashtags."
    ),
    "thumbnail_brief": "For your own video: three thumbnail concepts tied to real moments.",
    "shorts_plan": (
        "Plan 3-5 Shorts from a video: hooks, caption text and a cut list for cut_clips."
    ),
}


def _register_video_prompt(server: MCPServer, name: str, description: str) -> None:
    def prompt(video: str, language: str = "") -> str:
        return render(name, video=video, language_rule=language_rule(language))

    server.prompt(name=name, description=description)(prompt)
