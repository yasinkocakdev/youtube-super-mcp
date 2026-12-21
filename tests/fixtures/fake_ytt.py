"""Offline fake of `youtube_transcript_api.YouTubeTranscriptApi` with synthetic tracks."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

from youtube_transcript_api import (
    FetchedTranscript,
    FetchedTranscriptSnippet,
    NotTranslatable,
    TranslationLanguageNotAvailable,
)

DEFAULT_TARGETS = (("en", "English"), ("tr", "Turkish"), ("de", "German"))


def snippets(prefix: str, n: int = 3) -> list[FetchedTranscriptSnippet]:
    return [
        FetchedTranscriptSnippet(text=f"{prefix} {i} çğış", start=i * 2.0, duration=1.5)
        for i in range(n)
    ]


class FakeTranscript:
    def __init__(
        self,
        api: FakeApi,
        code: str,
        *,
        generated: bool,
        name: str | None = None,
        targets: tuple[tuple[str, str], ...] = DEFAULT_TARGETS,
        n: int = 3,
        translated: bool = False,
    ) -> None:
        self._api = api
        self.video_id = "vid"
        self.language_code = code
        self.language = name or f"Lang-{code}"
        self.is_generated = generated
        self.translation_languages = [
            SimpleNamespace(language=name_, language_code=code_) for code_, name_ in targets
        ]
        self._targets = targets
        self._n = n
        self._translated = translated

    @property
    def is_translatable(self) -> bool:
        return bool(self.translation_languages)

    def translate(self, code: str) -> FakeTranscript:
        if not self.is_translatable:
            raise NotTranslatable("vid")
        names = dict(self._targets)
        if code not in names:
            raise TranslationLanguageNotAvailable("vid")
        return FakeTranscript(
            self._api,
            code,
            generated=True,
            name=names[code],
            targets=(),
            n=self._n,
            translated=True,
        )

    def fetch(self, preserve_formatting: bool = False) -> FetchedTranscript:
        self._api.calls.append(("fetch", self.language_code, self._translated))
        if self._api.fetch_error is not None:
            raise self._api.fetch_error
        if self._translated and self._api.translate_error is not None:
            raise self._api.translate_error
        tag = f"{self.language_code}{'*' if self._translated else ''}"
        return FetchedTranscript(
            snippets=snippets(tag, self._n),
            video_id="vid",
            language=self.language,
            language_code=self.language_code,
            is_generated=self.is_generated,
        )


@dataclass
class FakeApi:
    tracks: list[FakeTranscript] = field(default_factory=list)
    list_errors: list[BaseException] = field(default_factory=list)  # popped one per list() call
    fetch_error: BaseException | None = None  # raised by every fetch
    translate_error: BaseException | None = None  # raised only by fetches of translated tracks
    calls: list[tuple] = field(default_factory=list)
    proxy_urls: list[str | None] = field(default_factory=list)

    def add(self, code: str, *, generated: bool, **kw) -> FakeTranscript:
        track = FakeTranscript(self, code, generated=generated, **kw)
        self.tracks.append(track)
        return track

    def list(self, video_id: str):
        self.calls.append(("list", video_id))
        if self.list_errors:
            raise self.list_errors.pop(0)
        # The real library iterates manual tracks first, then generated ones.
        return sorted(self.tracks, key=lambda t: t.is_generated)

    @property
    def list_calls(self) -> int:
        return sum(1 for c in self.calls if c[0] == "list")

    @property
    def fetch_calls(self) -> int:
        return sum(1 for c in self.calls if c[0] == "fetch")
