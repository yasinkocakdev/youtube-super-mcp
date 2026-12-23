"""Pydantic models shared by sources, core logic and tools (architecture sections 3 and 4)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

# The label that belongs to a `link`, so callers never compute one from seconds.
TimeLabel = Annotated[
    str, Field(description="Start as m:ss or h:mm:ss; use it as the label of `link`.")
]


class Segment(BaseModel):
    id: int
    start: float
    end: float
    text: str


class TranscriptMeta(BaseModel):
    video_id: str
    language: str
    language_name: str
    kind: Literal["manual", "auto", "asr-local"]
    is_translation: bool
    translated_from: str | None = None
    source: Literal["youtube-timedtext", "youtube-captions-api", "whisper"]
    fetched_at: int


class Chunk(BaseModel):
    index: int
    start: float
    end: float
    title: str | None = None
    text: str
    link: str
    time: TimeLabel


class Hit(BaseModel):
    start: float
    text: str
    context: str
    link: str


class Chapter(BaseModel):
    start: float
    end: float
    title: str


# Max characters a single tool response puts in its text payload; larger outputs paginate
# with an opaque `cursor` / `next_cursor` pair (architecture section 3).
OUTPUT_CHAR_CAP = 20_000


class TranscriptResult(BaseModel):
    """What `services.transcripts.load_transcript` returns: one full transcript."""

    meta: TranscriptMeta
    segments: list[Segment]
    cached: bool
