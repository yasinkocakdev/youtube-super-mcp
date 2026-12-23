"""Transcript loading (owner: task T1). Other tools depend only on `load_transcript`."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from pydantic import ValidationError

from youtube_super_mcp.cache.db import get_cached, put_cached
from youtube_super_mcp.deps import Deps
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.retry import with_retry
from youtube_super_mcp.models import Segment, TranscriptMeta, TranscriptResult
from youtube_super_mcp.refs import shown
from youtube_super_mcp.sources.timedtext import (
    TimedTextClient,
    TrackInfo,
    TranslationTarget,
    describe_tracks,
    is_unreadable,
    select_track,
)

Prefer = Literal["manual", "auto", "any"]

NETWORK_KEY = "timedtext"
TRACKS_TTL_S = 24 * 3600
TRANSCRIPT_TTL_S = 30 * 24 * 3600


@dataclass(frozen=True)
class TrackListResult:
    tracks: list[TrackInfo]
    cached: bool
    fetched_at: int


def _now() -> float:
    return time.time()


async def _sleep(delay: float) -> None:
    await asyncio.sleep(delay)


async def _network[T](deps: Deps, fn: Callable[[], T]) -> T:
    """Run blocking `fn` in a thread behind the circuit breaker, rate limiter and retries."""

    async def attempt() -> T:
        deps.breaker.check(NETWORK_KEY)
        await deps.limiter.acquire(NETWORK_KEY)
        try:
            return await asyncio.to_thread(fn)
        except YTSMError as exc:
            if exc.code is ErrorCode.IP_BLOCKED:
                deps.breaker.trip(NETWORK_KEY)
            raise

    try:
        return await with_retry(attempt, sleep=lambda delay: _sleep(delay))
    except httpx.HTTPError as exc:
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"Could not reach YouTube for captions after several attempts ({exc}).",
            "Check your internet connection (and YTSM_PROXY_URL if set), then try again.",
            retryable=True,
        ) from exc


def _tracks_to_json(tracks: list[TrackInfo], fetched_at: int) -> dict[str, Any]:
    return {
        "fetched_at": fetched_at,
        "tracks": [
            {
                "language_code": t.language_code,
                "name": t.name,
                "kind": t.kind,
                "translation_targets": [
                    {"code": x.code, "name": x.name} for x in t.translation_targets
                ],
            }
            for t in tracks
        ],
    }


def _tracks_from_json(payload: Any) -> TrackListResult | None:
    try:
        tracks = [
            TrackInfo(
                language_code=str(t["language_code"]),
                name=str(t["name"]),
                kind="auto" if t["kind"] == "auto" else "manual",
                translation_targets=tuple(
                    TranslationTarget(code=str(x["code"]), name=str(x["name"]))
                    for x in t["translation_targets"]
                ),
            )
            for t in payload["tracks"]
        ]
        return TrackListResult(tracks, cached=True, fetched_at=int(payload["fetched_at"]))
    except (KeyError, TypeError, ValueError):
        return None


def _stale_tracks(deps: Deps, key: tuple[str]) -> TrackListResult | None:
    # A track list can be up to one list TTL older than a transcript fetched through it.
    ttl = TRANSCRIPT_TTL_S + TRACKS_TTL_S
    payload = get_cached(deps.db, "caption_tracks", key, ttl_s=ttl, now=_now())
    return _tracks_from_json(payload) if payload is not None else None


async def _track_list(
    deps: Deps, client: TimedTextClient, video_id: str, refresh: bool
) -> TrackListResult:
    key = (video_id,)
    if not refresh:
        payload = get_cached(deps.db, "caption_tracks", key, ttl_s=TRACKS_TTL_S, now=_now())
        hit = _tracks_from_json(payload) if payload is not None else None
        if hit is not None:
            return hit
    try:
        tracks = await _network(deps, lambda: client.list_tracks(video_id))
    except YTSMError as exc:
        # Blocked or offline: an expired list still leads to the cached transcripts.
        unreachable = exc.code is ErrorCode.IP_BLOCKED or (
            exc.code is ErrorCode.UPSTREAM_ERROR and (exc.retryable or is_unreadable(exc))
        )
        stale = None if refresh or not unreachable else _stale_tracks(deps, key)
        if stale is None:
            raise
        return stale
    now = int(_now())
    put_cached(deps.db, "caption_tracks", key, _tracks_to_json(tracks, now), now=now)
    return TrackListResult(tracks, cached=False, fetched_at=now)


async def list_tracks(deps: Deps, video_id: str, *, refresh: bool = False) -> TrackListResult:
    """Caption tracks of a video (cached 24 h). Used by `list_transcript_languages`."""
    return await _track_list(deps, TimedTextClient(deps.settings.proxy_url), video_id, refresh)


def _read_cached_transcript(deps: Deps, key: tuple[str, str, str, str]) -> TranscriptResult | None:
    payload = get_cached(deps.db, "transcripts", key, ttl_s=TRANSCRIPT_TTL_S, now=_now())
    if payload is None:
        return None
    try:
        return TranscriptResult(
            meta=TranscriptMeta.model_validate(payload["meta"]),
            segments=[Segment.model_validate(s) for s in payload["segments"]],
            cached=True,
        )
    except (KeyError, TypeError, ValidationError):
        return None


def _language_not_available(
    video_id: str, languages: list[str] | None, tracks: list[TrackInfo]
) -> YTSMError:
    wanted = shown(", ".join(languages)) if languages else "(none given)"
    return YTSMError(
        ErrorCode.LANGUAGE_NOT_AVAILABLE,
        f"Video {video_id} has no caption track in the requested language(s): {wanted}.",
        f"Available tracks: {describe_tracks(tracks)}. Use one of these codes in `languages`, "
        "or keep your languages and set `translate_to` to get YouTube's own translation of an "
        "available track.",
    )


def _check_translation(video_id: str, track: TrackInfo, target: str) -> None:
    if not track.translatable:
        raise YTSMError(
            ErrorCode.LANGUAGE_NOT_AVAILABLE,
            f"The {track.kind} {track.language_code!r} track of video {video_id} cannot be "
            "translated by YouTube.",
            "Omit translate_to and translate the text yourself, or choose another track with "
            "`languages` / `prefer` (list_transcript_languages shows which are translatable).",
        )
    codes = [x.code for x in track.translation_targets]
    if target not in codes:
        raise YTSMError(
            ErrorCode.LANGUAGE_NOT_AVAILABLE,
            f"YouTube does not offer a translation to {shown(target)!r} for this track.",
            f"Offered translation targets: {', '.join(codes)}. Pick one, or omit translate_to "
            "and translate the text yourself.",
        )


async def load_transcript(
    deps: Deps,
    video_id: str,
    *,
    languages: list[str] | None = None,
    prefer: Prefer = "manual",
    translate_to: str | None = None,
    refresh: bool = False,
) -> TranscriptResult:
    """Return the full transcript of `video_id`, from cache when fresh.

    Raises `YTSMError` (NO_TRANSCRIPT, LANGUAGE_NOT_AVAILABLE, VIDEO_UNAVAILABLE, IP_BLOCKED,
    UPSTREAM_ERROR) on failure. Contract fixed by the lead; T1 implements the body.
    """
    client = TimedTextClient(deps.settings.proxy_url)
    listing = await _track_list(deps, client, video_id, refresh)
    track = select_track(listing.tracks, languages, prefer)
    if track is None:
        raise _language_not_available(video_id, languages, listing.tracks)

    # Translating a track into its own language is just the track itself.
    target = translate_to if translate_to and translate_to != track.language_code else None
    if target:
        _check_translation(video_id, track, target)
    language = target or track.language_code
    key = (video_id, language, track.kind, track.language_code if target else "")

    if not refresh:
        hit = _read_cached_transcript(deps, key)
        if hit is not None:
            return hit

    fetched = await _network(
        deps, lambda: client.fetch_track(video_id, track.language_code, track.kind, target)
    )
    if not fetched.segments:
        raise YTSMError(
            ErrorCode.NO_TRANSCRIPT,
            f"The {track.kind} {language!r} caption track of video {video_id} is empty.",
            "Try another track (list_transcript_languages) or another video.",
        )
    now = int(_now())
    meta = TranscriptMeta(
        video_id=video_id,
        language=language,
        language_name=fetched.language_name,
        kind=track.kind,
        is_translation=target is not None,
        translated_from=track.language_code if target else None,
        source="youtube-timedtext",
        fetched_at=now,
    )
    put_cached(
        deps.db,
        "transcripts",
        key,
        {
            "meta": meta.model_dump(),
            "segments": [s.model_dump() for s in fetched.segments],
        },
        now=now,
    )
    return TranscriptResult(meta=meta, segments=fetched.segments, cached=False)
