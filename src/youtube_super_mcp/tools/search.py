"""In-video tools: search_transcript, get_chunks, get_moment_signals."""

from __future__ import annotations

import base64
import binascii
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import AfterValidator, BaseModel, Field

from youtube_super_mcp.core.chunking import build_chunks
from youtube_super_mcp.core.formats import clock
from youtube_super_mcp.core.moments import WEIGHTS, cap_text, compute_windows, pick_top
from youtube_super_mcp.core.search import search_segments
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import OUTPUT_CHAR_CAP, Chunk, TimeLabel, TranscriptMeta
from youtube_super_mcp.refs import parse_video_id, video_link
from youtube_super_mcp.services import transcripts, videos


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("query must contain at least one non-space character")
    return value


Query = Annotated[str, Field(min_length=1), AfterValidator(_not_blank)]


class SearchHitOut(BaseModel):
    start: float
    text: str
    context: str
    link: str
    time: TimeLabel
    score: float


class SearchTranscriptResult(BaseModel):
    video_id: str
    meta: TranscriptMeta
    query: str
    mode: Literal["keyword", "fuzzy"]
    total_hits: int
    hits: list[SearchHitOut]
    cached: bool


class GetChunksResult(BaseModel):
    video_id: str
    meta: TranscriptMeta
    strategy_used: Literal["chapters", "tokens"]
    total_chunks: int
    chunks: list[Chunk]
    next_cursor: str | None
    warnings: list[str]
    cached: bool


class MomentSignalsOut(BaseModel):
    words_per_min: float
    z_density: float
    pause_before_s: float
    questions: int
    hooks: int
    hook_phrases: list[str]
    numbers: int
    markers: dict[str, int]
    chapter_start: bool
    chapter_title: str | None


class MomentWindowOut(BaseModel):
    start: float
    end: float
    score: float
    signals: MomentSignalsOut
    text: str
    link: str
    time: TimeLabel


class ChapterStartOut(BaseModel):
    start: float
    title: str
    link: str
    time: TimeLabel


class GetMomentSignalsResult(BaseModel):
    video_id: str
    meta: TranscriptMeta
    window_s: int
    duration_s: float
    top: list[MomentWindowOut]
    chapters: list[ChapterStartOut]
    weights: dict[str, float]
    warnings: list[str]
    notes: list[str]
    cached: bool


MOMENT_NOTES = [
    "The score is a heuristic score, not a judgement: it only orders windows by measurable "
    "signals. You decide which moments are actually good.",
    "Read the top windows' text, and their neighbours with get_transcript (start_s/end_s), "
    "then choose.",
    "For a Short pick a 15-60 s span inside or around a chosen window and cite its link.",
]


def encode_cursor(index: int) -> str:
    return base64.urlsafe_b64encode(f"c:{index}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str, total: int) -> int:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode()).decode()
        prefix, _, num = raw.partition(":")
        index = int(num)
    except (binascii.Error, UnicodeDecodeError, ValueError):
        index = -1
        prefix = ""
    if prefix != "c" or not 0 <= index < total:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "Invalid cursor.",
            "Pass the next_cursor value from a previous get_chunks response unchanged, with the "
            "same video, strategy, max_tokens and overlap_s; or omit cursor to start from the "
            "first chunk.",
        )
    return index


def page_of(chunks: list[Chunk], start: int) -> tuple[list[Chunk], str | None]:
    """Whole chunks from `start` while their text stays within OUTPUT_CHAR_CAP (at least one)."""
    page: list[Chunk] = []
    size = 0
    i = start
    while i < len(chunks):
        if page and size + len(chunks[i].text) > OUTPUT_CHAR_CAP:
            break
        page.append(chunks[i])
        size += len(chunks[i].text)
        i += 1
    return page, (encode_cursor(i) if i < len(chunks) else None)


def register(server: MCPServer, deps: Deps) -> None:
    @server.tool(
        name="search_transcript",
        description=(
            "Search inside one video's transcript and return matching moments. mode 'fuzzy' "
            "(default) ignores case and diacritics, matches word stems and tolerates typos; "
            "'keyword' matches the exact phrase (still case/diacritic-insensitive). Each hit "
            "has start (seconds), the matching text, `context` (neighbouring segments), a "
            "score, and a link: the link jumps straight to that moment in the video (the &t= "
            "parameter), so cite it when answering. total_hits counts all matches even when "
            "`limit` trims the list. Use it to find where ONE video mentions something; to "
            "search many videos at once, index them with index_videos and use search_library."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def search_transcript(
        video: Annotated[
            str, Field(description="YouTube video URL or 11-character video ID. Required.")
        ],
        query: Annotated[
            Query, Field(description="Text to look for; must not be blank. Required.")
        ],
        mode: Annotated[
            Literal["keyword", "fuzzy"],
            Field(
                description="'fuzzy' (default): ignores case and diacritics, matches stems, "
                "tolerates typos; 'keyword': exact phrase (still case/diacritic-insensitive)."
            ),
        ] = "fuzzy",
        context: Annotated[
            int,
            Field(
                ge=0,
                le=5,
                description="Neighbouring segments on each side added to a hit, 0 to 5. Default 1.",
            ),
        ] = 1,
        limit: Annotated[
            int,
            Field(ge=1, le=100, description="Max hits returned, 1 to 100. Default 20."),
        ] = 20,
        languages: Annotated[
            list[str] | None,
            Field(
                description="Caption language codes in priority order. Default: ['en'], then any."
            ),
        ] = None,
        prefer: Annotated[
            Literal["manual", "auto", "any"],
            Field(
                description="'manual' (default): creator captions first, auto as fallback; "
                "'auto': the reverse; 'any': language order first."
            ),
        ] = "manual",
    ) -> SearchTranscriptResult:
        video_id = parse_video_id(video)
        result = await transcripts.load_transcript(
            deps, video_id, languages=languages, prefer=prefer
        )
        found = search_segments(
            result.segments, query, mode=mode, context=context, limit=max(len(result.segments), 1)
        )
        return SearchTranscriptResult(
            video_id=video_id,
            meta=result.meta,
            query=query,
            mode=mode,
            total_hits=len(found),
            hits=[
                SearchHitOut(
                    start=h.start,
                    text=h.text,
                    context=h.context,
                    link=video_link(video_id, h.start),
                    time=clock(h.start),
                    score=round(h.score, 3),
                )
                for h in found[:limit]
            ],
            cached=result.cached,
        )

    @server.tool(
        name="get_chunks",
        description=(
            "Split a video's transcript into ordered chunks (index, start, end, optional "
            "title, text, link) sized for you to read. This is the building block for "
            "summaries, notes, translation and Q&A: YOU do the summarising or answering from "
            "the chunk text; this server never calls an LLM. Each chunk link jumps to that "
            "moment (&t=), so cite it. strategy 'auto' (default) uses the video's chapters "
            "when it has any, otherwise token-sized chunks (about 4 characters per token); "
            "chapters need a YouTube API key, without one you get token chunks and a warning. "
            "max_tokens caps chunk size; overlap_s repeats the "
            "last seconds of a chunk at the start of the next (token chunks only). Long videos "
            "page: if next_cursor is not null, call again with the same arguments plus "
            "cursor=next_cursor until it is null. Pick this over get_transcript when you want "
            "readable, chapter-aware pieces and one link per piece is enough; pick "
            "get_transcript when you cite moments inside a piece (every line has its own time), "
            "or need a specific time window or srt/vtt output."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def get_chunks(
        video: Annotated[
            str, Field(description="YouTube video URL or 11-character video ID. Required.")
        ],
        strategy: Annotated[
            Literal["auto", "chapters", "tokens"],
            Field(
                description="'auto' (default): chapters if the video has any, else token chunks; "
                "'chapters': split by chapter (falls back to tokens with a warning when "
                "there are none); 'tokens': fixed-size chunks."
            ),
        ] = "auto",
        max_tokens: Annotated[
            int,
            Field(
                ge=200,
                le=8000,
                description="Approximate max tokens per chunk (about 4 characters each), "
                "200 to 8000. Default 2000.",
            ),
        ] = 2000,
        overlap_s: Annotated[
            int,
            Field(
                ge=0,
                le=120,
                description="Seconds repeated at the start of the next chunk, 0 to 120 "
                "(token chunks only, at most half a chunk). Default 0.",
            ),
        ] = 0,
        languages: Annotated[
            list[str] | None,
            Field(
                description="Caption language codes in priority order. Default: ['en'], then any."
            ),
        ] = None,
        prefer: Annotated[
            Literal["manual", "auto", "any"],
            Field(
                description="'manual' (default): creator captions first, auto as fallback; "
                "'auto': the reverse; 'any': language order first."
            ),
        ] = "manual",
        cursor: Annotated[
            str | None,
            Field(
                description="next_cursor of the previous page, unchanged, with the same other "
                "arguments. Default: first page."
            ),
        ] = None,
    ) -> GetChunksResult:
        video_id = parse_video_id(video)
        result = await transcripts.load_transcript(
            deps, video_id, languages=languages, prefer=prefer
        )
        chapters = [] if strategy == "tokens" else await videos.load_chapters(deps, video_id)
        chunks, used, warnings = build_chunks(
            result.segments, chapters, strategy, max_tokens, overlap_s, video_id=video_id
        )
        failed = getattr(chapters, "unknown", None)
        if failed:
            warnings = [
                f"Chapters could not be checked because {failed}, so token chunks were used."
            ]
        elif strategy == "auto" and used == "tokens" and deps.settings.youtube_api_key is None:
            warnings.append(
                "Chapters could not be checked because no YouTube API key is set "
                "(YOUTUBE_API_KEY), so token chunks were used. Set the key to split by chapters."
            )
        start = decode_cursor(cursor, len(chunks)) if cursor is not None else 0
        page, next_cursor = page_of(chunks, start)
        return GetChunksResult(
            video_id=video_id,
            meta=result.meta,
            strategy_used="chapters" if used == "chapters" else "tokens",
            total_chunks=len(chunks),
            chunks=page,
            next_cursor=next_cursor,
            warnings=warnings,
            cached=result.cached,
        )

    @server.tool(
        name="get_moment_signals",
        description=(
            "Measurable signals to help YOU pick the best moments of a long video for Shorts "
            "or clips. The server splits the transcript into fixed windows (window_s seconds) "
            "and computes per window: words_per_min and z_density (speech density, and its "
            "z-score versus the whole video); pause_before_s (silence before the window, a "
            "long pause often marks a new idea); questions (question-like segments, English "
            "and Turkish); hooks and hook_phrases (opening-line phrases such as 'the secret', "
            "'here's why', 'en önemli'); numbers (list/number cues: digits, first, second, "
            "birinci); markers (caption cues like [Music], [Applause], [Laughter], counted "
            "per kind); chapter_start (a chapter begins inside the window; needs a YouTube "
            "API key). `score` is a heuristic score, not a judgement: a weighted sum of "
            "these signals (the weights are returned) used only to rank windows. The server "
            "never judges content: read the `top` windows (best first, no two closer than "
            "min_gap_s) and their neighbours via get_transcript start_s/end_s, then decide. "
            "Shorts are at most 60 s, so pick a 15-60 s span inside or around a window. "
            "Cutting a clip needs a local video file (cut_clips). Each window has a link "
            "that jumps to it (&t=)."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def get_moment_signals(
        video: Annotated[
            str, Field(description="YouTube video URL or 11-character video ID. Required.")
        ],
        languages: Annotated[
            list[str] | None,
            Field(
                description="Caption language codes in priority order. Default: ['en'], then any."
            ),
        ] = None,
        prefer: Annotated[
            Literal["manual", "auto", "any"],
            Field(
                description="'manual' (default): creator captions first, auto as fallback; "
                "'auto': the reverse; 'any': language order first."
            ),
        ] = "manual",
        window_s: Annotated[
            int,
            Field(ge=10, le=120, description="Window length in seconds, 10 to 120. Default 30."),
        ] = 30,
        top: Annotated[
            int,
            Field(
                ge=1, le=100, description="Number of best windows returned, 1 to 100. Default 15."
            ),
        ] = 15,
        min_gap_s: Annotated[
            int,
            Field(
                ge=0,
                le=3600,
                description="Minimum seconds between the starts of returned windows, 0 to 3600. "
                "Default 60.",
            ),
        ] = 60,
    ) -> GetMomentSignalsResult:
        video_id = parse_video_id(video)
        result = await transcripts.load_transcript(
            deps, video_id, languages=languages, prefer=prefer
        )
        chapters = await videos.load_chapters(deps, video_id)
        windows = compute_windows(result.segments, chapters, window_s)
        picked = pick_top(windows, top, min_gap_s)
        warnings: list[str] = []
        reason = getattr(chapters, "unknown", None)
        if not chapters and reason is None and deps.settings.youtube_api_key is None:
            reason = "no YouTube API key is set (YOUTUBE_API_KEY)"
        if reason:
            warnings.append(
                f"Chapters could not be checked because {reason}, so chapter_start is false "
                "everywhere and chapters is empty."
            )
        return GetMomentSignalsResult(
            video_id=video_id,
            meta=result.meta,
            window_s=window_s,
            duration_s=max((s.end for s in result.segments), default=0.0),
            top=[
                MomentWindowOut(
                    start=w.start,
                    end=w.end,
                    score=round(w.score, 3),
                    signals=MomentSignalsOut(
                        words_per_min=w.words_per_min,
                        z_density=round(w.z_density, 3),
                        pause_before_s=round(w.pause_before_s, 2),
                        questions=w.questions,
                        hooks=w.hooks,
                        hook_phrases=w.hook_phrases,
                        numbers=w.numbers,
                        markers=w.markers,
                        chapter_start=w.chapter_start,
                        chapter_title=w.chapter_title,
                    ),
                    text=cap_text(w.text),
                    link=video_link(video_id, w.start),
                    time=clock(w.start),
                )
                for w in picked
            ],
            chapters=[
                ChapterStartOut(
                    start=c.start,
                    title=c.title,
                    link=video_link(video_id, c.start),
                    time=clock(c.start),
                )
                for c in chapters
            ],
            weights=WEIGHTS,
            warnings=warnings,
            notes=MOMENT_NOTES,
            cached=result.cached,
        )
