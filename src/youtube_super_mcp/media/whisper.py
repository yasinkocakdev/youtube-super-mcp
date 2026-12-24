"""Local Whisper transcription behind a tiny engine registry (optional `asr` extra).

The heavy libraries (mlx-whisper, faster-whisper) are imported lazily inside the runner
functions, so the base install works without them.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import files
from youtube_super_mcp.models import Segment

EngineName = Literal["mlx", "faster"]
MODEL_SIZES = ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo")

# Hugging Face repos used by mlx-whisper (all verified to exist under mlx-community).
MLX_REPOS: dict[str, str] = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
}

_HINT_INSTALL = (
    "Install the optional ASR extra: from a clone run `uv sync --extra asr`; with uvx run "
    "`uvx --with 'youtube-super-mcp[asr]' youtube-super-mcp`."
)


@dataclass
class RawResult:
    """What an engine returns: (start, end, text) tuples and the detected language code."""

    segments: Sequence[tuple[float, float, str]]
    language: str


@dataclass
class Transcription:
    segments: list[Segment]
    language: str
    engine: str


Runner = Callable[[Path, str, str | None], RawResult]


def _is_apple_silicon() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


def _importable(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def resolve_engine(engine: str) -> EngineName:
    """Pick the engine ("auto" prefers mlx on Apple Silicon, then faster-whisper)."""
    if engine == "mlx":
        if _importable("mlx_whisper"):
            return "mlx"
        raise YTSMError(
            ErrorCode.DEPENDENCY_MISSING,
            "Engine 'mlx' needs the mlx-whisper package (Apple Silicon only), which is not "
            "installed.",
            _HINT_INSTALL,
        )
    if engine == "faster":
        if _importable("faster_whisper"):
            return "faster"
        raise YTSMError(
            ErrorCode.DEPENDENCY_MISSING,
            "Engine 'faster' needs the faster-whisper package, which is not installed.",
            _HINT_INSTALL,
        )
    if engine != "auto":
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"Unknown engine {engine!r}.",
            "Use one of: auto, mlx, faster.",
        )
    if _is_apple_silicon() and _importable("mlx_whisper"):
        return "mlx"
    if _importable("faster_whisper"):
        return "faster"
    raise YTSMError(
        ErrorCode.DEPENDENCY_MISSING,
        "No local Whisper engine is installed (mlx-whisper or faster-whisper).",
        _HINT_INSTALL,
    )


def require_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise YTSMError(
            ErrorCode.DEPENDENCY_MISSING,
            "ffmpeg was not found on PATH; Whisper needs it to decode audio and video.",
            "Install it: `brew install ffmpeg` (macOS), `apt install ffmpeg` (Debian/Ubuntu) "
            "or `winget install ffmpeg` (Windows), then retry.",
        )


def file_key(path: Path) -> str:
    """sha256 of the file content (streamed), so renames hit the cache and edits do not."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            while chunk := fh.read(1024 * 1024):
                digest.update(chunk)
    except OSError as exc:
        raise files.fs_error(exc, path, "read") from None
    return digest.hexdigest()


def check_input(path: Path) -> None:
    """Refuse playlists before an engine, whose ffmpeg options we do not control, opens them.

    Only that refusal is raised here; every other problem is left for the engine to report.
    """
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return
    cmd = [ffprobe, "-v", "error", *files.MEDIA_INPUT, str(path.absolute())]
    try:
        proc = subprocess.run(  # noqa: S603 - argv list, shell is never used
            cmd, capture_output=True, text=True, errors="replace", timeout=30.0, check=False,
            stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return
    if refused := files.input_refused(proc.stderr):
        raise refused


def build_segments(raw: Sequence[tuple[float, float, str]]) -> list[Segment]:
    kept = [(s, e, t.strip()) for s, e, t in raw if t.strip()]
    return [Segment(id=i, start=s, end=e, text=t) for i, (s, e, t) in enumerate(kept)]


def _run_mlx(path: Path, model: str, language: str | None) -> RawResult:
    import mlx_whisper  # type: ignore[import-not-found,unused-ignore]

    out = mlx_whisper.transcribe(
        str(path), path_or_hf_repo=MLX_REPOS[model], language=language, verbose=None
    )
    return RawResult(
        segments=[(float(s["start"]), float(s["end"]), str(s["text"])) for s in out["segments"]],
        language=str(out.get("language") or language or ""),
    )


def _run_faster(path: Path, model: str, language: str | None) -> RawResult:
    from faster_whisper import WhisperModel  # type: ignore[import-not-found,unused-ignore]

    wm = WhisperModel(model, device="auto", compute_type="int8")
    segments, info = wm.transcribe(str(path), language=language)
    return RawResult(
        segments=[(float(s.start), float(s.end), str(s.text)) for s in segments],
        language=str(info.language or language or ""),
    )


RUNNERS: dict[str, Runner] = {"mlx": _run_mlx, "faster": _run_faster}


async def transcribe_file(
    path: Path, *, model: str, language: str | None, engine: str
) -> Transcription:
    """Transcribe `path` in a worker thread (the engines block for the whole run)."""
    if model not in MODEL_SIZES:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"Unknown model {model!r}.",
            f"Use one of: {', '.join(MODEL_SIZES)}.",
        )
    name = resolve_engine(engine)
    require_ffmpeg()
    await asyncio.to_thread(check_input, path)
    raw = await asyncio.to_thread(RUNNERS[name], path.absolute(), model, language)
    return Transcription(build_segments(raw.segments), raw.language, name)
