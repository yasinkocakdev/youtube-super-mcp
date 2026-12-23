"""Thin wrapper over `youtube-transcript-api` (YouTube's public caption track, unofficial).

Blocking code: callers run it with `asyncio.to_thread` and put the breaker, rate limiter and
retry around it (see `services.transcripts`). This module returns plain data and maps the
library's exceptions to `YTSMError`. Transient network failures are re-raised as httpx errors so
`guards.retry.with_retry` recognises them. Nothing here tries to bypass age, login, private or
paid-content restrictions.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal

import httpx
import requests
from youtube_transcript_api import (
    AgeRestricted,
    FailedToCreateConsentCookie,
    InvalidVideoId,
    NotTranslatable,
    RequestBlocked,
    TranscriptsDisabled,
    TranslationLanguageNotAvailable,
    VideoUnavailable,
    VideoUnplayable,
    YouTubeDataUnparsable,
    YouTubeRequestFailed,
    YouTubeTranscriptApi,
    YouTubeTranscriptApiException,
)
from youtube_transcript_api.proxies import GenericProxyConfig

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.models import Segment

Kind = Literal["manual", "auto"]
Prefer = Literal["manual", "auto", "any"]

REQUEST_TIMEOUT_S = 15.0
_NO_CAPTIONS_HINT = (
    "If you have the audio or video file (content you have the rights to), transcribe it "
    "with transcribe_local; otherwise try another video."
)


@dataclass(frozen=True)
class TranslationTarget:
    code: str
    name: str


@dataclass(frozen=True)
class TrackInfo:
    language_code: str
    name: str
    kind: Kind
    translation_targets: tuple[TranslationTarget, ...]

    @property
    def translatable(self) -> bool:
        return bool(self.translation_targets)


@dataclass(frozen=True)
class FetchedTrack:
    language_code: str
    language_name: str
    segments: list[Segment]


class _TimeoutSession(requests.Session):
    """The library sets no timeout on its requests; without one a stalled socket hangs forever."""

    def request(self, method: str, url: str | bytes, **kwargs: Any) -> requests.Response:  # type: ignore[override]
        kwargs.setdefault("timeout", REQUEST_TIMEOUT_S)
        # HTTP(S)_PROXY of the environment beats `session.proxies`, not per-request ones.
        kwargs.setdefault("proxies", dict(self.proxies))
        return super().request(method, url, **kwargs)


def _make_api(proxy_url: str | None) -> YouTubeTranscriptApi:
    """Build the library client. Uses a proxy only when `proxy_url` is set."""
    proxy = GenericProxyConfig(http_url=proxy_url, https_url=proxy_url) if proxy_url else None
    return YouTubeTranscriptApi(proxy_config=proxy, http_client=_TimeoutSession())


def is_unreadable(error: YTSMError) -> bool:
    """The answer was not a YouTube page or JSON at all, as behind a captive portal."""
    return isinstance(
        error.__cause__,
        YouTubeDataUnparsable | FailedToCreateConsentCookie | requests.exceptions.InvalidJSONError,
    )


def describe_tracks(tracks: Sequence[TrackInfo]) -> str:
    """`en (manual), tr (auto)` for error hints."""
    return ", ".join(f"{t.language_code} ({t.kind})" for t in tracks) or "none"


def select_track(
    tracks: Sequence[TrackInfo], languages: Sequence[str] | None, prefer: Prefer
) -> TrackInfo | None:
    """Pick the track to load.

    `languages=None` means ["en"] followed by every available track. `manual`: a manual track in
    any requested language first, then an auto one; `auto`: the reverse; `any`: language order
    is primary, manual before auto within a language.
    """
    order = list(languages) if languages is not None else ["en", *(t.language_code for t in tracks)]

    def find(code: str, kind: Kind) -> TrackInfo | None:
        return next((t for t in tracks if t.language_code == code and t.kind == kind), None)

    if prefer == "any":
        candidates = (find(code, kind) for code in order for kind in ("manual", "auto"))
    else:
        kinds: tuple[Kind, Kind] = ("manual", "auto") if prefer == "manual" else ("auto", "manual")
        candidates = (find(code, kind) for kind in kinds for code in order)
    return next((c for c in candidates if c is not None), None)


def _blocked() -> YTSMError:
    return YTSMError(
        ErrorCode.IP_BLOCKED,
        "YouTube is blocking transcript requests from this IP address.",
        "Wait about 10 minutes (the server pauses requests meanwhile), use transcripts that are "
        "already cached, or set YTSM_PROXY_URL to route requests through a proxy you control.",
        retryable=True,
    )


def _translation_refused(video_id: str, target: str) -> YTSMError:
    """YouTube answers caption translation requests with 429 even when plain fetches work."""
    return YTSMError(
        ErrorCode.TRANSLATION_UNAVAILABLE,
        f"YouTube refused the machine translation to {target!r} for video {video_id}.",
        "Fetch the transcript without translate_to (original language) and translate the text "
        "yourself; the /yt-translate skill / `translate` prompt does this and keeps the "
        "timestamps.",
        retryable=False,
    )


def _unplayable(video_id: str, exc: VideoUnplayable) -> YTSMError:
    reason = exc.reason or "no reason given"
    if re.search(r"\b(sign in|log ?in|age)\b", reason.lower()):
        return YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"YouTube asks for sign-in or age verification for video {video_id} ({reason}).",
            "This server only reads public captions and does not bypass restrictions. "
            "Try a public video.",
        )
    return YTSMError(
        ErrorCode.VIDEO_UNAVAILABLE,
        f"Video {video_id} cannot be played: {reason}.",
        "Check the link in a browser. Private, removed or region-locked videos have no "
        "readable captions here.",
    )


def map_exception(video_id: str, exc: Exception) -> Exception:
    """Map a library or `requests` exception to a YTSMError, or to an httpx error to be retried."""
    if isinstance(exc, RequestBlocked):  # includes IpBlocked
        return _blocked()
    if isinstance(exc, VideoUnavailable | InvalidVideoId):
        return YTSMError(
            ErrorCode.VIDEO_UNAVAILABLE,
            f"Video {video_id} is unavailable or the ID is invalid.",
            "Check that the link is right and that the video is public and not removed.",
        )
    if isinstance(exc, VideoUnplayable):
        return _unplayable(video_id, exc)
    if isinstance(exc, TranscriptsDisabled):
        return YTSMError(
            ErrorCode.NO_TRANSCRIPT,
            f"Video {video_id} has no captions (the uploader disabled them or none exist).",
            _NO_CAPTIONS_HINT,
        )
    if isinstance(exc, NotTranslatable | TranslationLanguageNotAvailable):
        return YTSMError(
            ErrorCode.LANGUAGE_NOT_AVAILABLE,
            f"YouTube does not offer the requested translation for video {video_id}.",
            "Call list_transcript_languages to see which tracks are translatable and the "
            "translation_targets_partial list (partial; YouTube may offer more).",
        )
    if isinstance(exc, AgeRestricted):
        return YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Video {video_id} is age-restricted, so its captions need a signed-in session.",
            "This server only reads public captions and does not bypass restrictions.",
        )
    if isinstance(exc, YouTubeRequestFailed):
        if exc.reason.startswith("5"):
            return httpx.NetworkError(f"YouTube returned a server error: {exc.reason}")
        return YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"YouTube rejected the caption request for video {video_id}: {exc.reason}",
            "Try again later. If it keeps failing, YouTube may have changed its caption format.",
        )
    if isinstance(exc, YouTubeTranscriptApiException):
        return YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Could not read captions for video {video_id}: {type(exc).__name__}.",
            "Try again later. If it keeps failing, the unofficial caption source may have "
            "changed and the transcript library needs an update.",
        )
    if isinstance(exc, requests.exceptions.Timeout):
        return httpx.ReadTimeout(str(exc))
    if isinstance(exc, requests.exceptions.ConnectionError):
        return httpx.ConnectError(str(exc))
    return YTSMError(
        ErrorCode.UPSTREAM_ERROR,
        f"The caption request for video {video_id} failed: {type(exc).__name__}.",
        "Check your network connection (and YTSM_PROXY_URL if set), then try again.",
    )


@contextmanager
def _mapped(video_id: str) -> Iterator[None]:
    try:
        yield
    except YTSMError:
        raise
    except (YouTubeTranscriptApiException, requests.exceptions.RequestException) as exc:
        raise map_exception(video_id, exc) from exc
    except Exception as exc:
        # The library crashes on empty, HTML or reshaped answers (ParseError, KeyError, ...).
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"YouTube sent unreadable caption data for video {video_id} ({type(exc).__name__}).",
            "Try again later. If it keeps failing, YouTube may have changed its caption format.",
            retryable=True,
        ) from exc


class TimedTextClient:
    """One per `load_transcript` call; not thread-safe, used from one worker thread at a time."""

    def __init__(self, proxy_url: str | None) -> None:
        self._proxy_url = proxy_url
        self._api: YouTubeTranscriptApi | None = None
        self._listing: tuple[str, list[Any]] | None = None

    def _client(self) -> YouTubeTranscriptApi:
        if self._api is None:
            self._api = _make_api(self._proxy_url)
        return self._api

    def _list(self, video_id: str) -> list[Any]:
        with _mapped(video_id):
            return list(self._client().list(video_id))

    def list_tracks(self, video_id: str) -> list[TrackInfo]:
        raw = self._list(video_id)
        if not raw:
            raise YTSMError(
                ErrorCode.NO_TRANSCRIPT,
                f"Video {video_id} has no caption tracks.",
                _NO_CAPTIONS_HINT,
            )
        self._listing = (video_id, raw)  # lets fetch_track skip a second listing request
        return [
            TrackInfo(
                language_code=tr.language_code,
                name=tr.language,
                kind="auto" if tr.is_generated else "manual",
                translation_targets=tuple(
                    TranslationTarget(code=x.language_code, name=x.language)
                    for x in tr.translation_languages
                ),
            )
            for tr in raw
        ]

    def fetch_track(
        self, video_id: str, language_code: str, kind: Kind, translate_to: str | None = None
    ) -> FetchedTrack:
        if self._listing is not None and self._listing[0] == video_id:
            raw = self._listing[1]
        else:
            raw = self._list(video_id)
        self._listing = None
        wanted_generated = kind == "auto"
        source = next(
            (
                t
                for t in raw
                if t.language_code == language_code and t.is_generated == wanted_generated
            ),
            None,
        )
        if source is None:
            raise YTSMError(
                ErrorCode.LANGUAGE_NOT_AVAILABLE,
                f"Video {video_id} has no {kind} caption track in {language_code!r} any more.",
                "Call list_transcript_languages (refresh=true is not needed, the list is "
                "re-read) and choose one of the tracks it shows.",
            )
        with _mapped(video_id):
            transcript = source.translate(translate_to) if translate_to else source
            try:
                fetched = transcript.fetch()
            except RequestBlocked as exc:  # includes IpBlocked
                if translate_to:
                    raise _translation_refused(video_id, translate_to) from exc
                raise
        return FetchedTrack(
            language_code=transcript.language_code,
            language_name=transcript.language,
            segments=[
                Segment(id=i, start=s.start, end=s.start + s.duration, text=s.text)
                for i, s in enumerate(fetched)
            ],
        )
