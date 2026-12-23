import pytest
from pydantic import ValidationError

from youtube_super_mcp.models import Chapter, Chunk, Hit, Segment, TranscriptMeta


def test_segment():
    s = Segment(id=0, start=1.5, end=3.0, text="hi")
    assert s.model_dump() == {"id": 0, "start": 1.5, "end": 3.0, "text": "hi"}
    with pytest.raises(ValidationError):
        Segment(id="x", start=0, end=1, text="a")  # type: ignore[arg-type]


def test_transcript_meta():
    m = TranscriptMeta(
        video_id="zjkBMFhNj_g",
        language="en",
        language_name="English",
        kind="auto",
        is_translation=False,
        source="youtube-timedtext",
        fetched_at=1700000000,
    )
    d = m.model_dump()
    assert d["translated_from"] is None and d["kind"] == "auto"
    with pytest.raises(ValidationError):
        TranscriptMeta(**{**d, "kind": "weird"})
    with pytest.raises(ValidationError):
        TranscriptMeta(**{**d, "source": "elsewhere"})


def test_chunk_hit_chapter():
    c = Chunk(
        index=0,
        start=0,
        end=10,
        text="t",
        link="https://www.youtube.com/watch?v=x&t=0s",
        time="00:00",
    )
    assert c.title is None
    assert set(c.model_dump()) == {"index", "start", "end", "title", "text", "link", "time"}
    h = Hit(start=1, text="a", context="b", link="l")
    assert set(h.model_dump()) == {"start", "text", "context", "link"}
    ch = Chapter(start=0, end=60, title="Intro")
    assert ch.model_dump_json() == '{"start":0.0,"end":60.0,"title":"Intro"}'
