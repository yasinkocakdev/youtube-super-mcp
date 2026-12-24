"""Key-frame extraction from a local video with the ffmpeg CLI (no Python video libraries)."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import files
from youtube_super_mcp.media.whisper import file_key

Mode = Literal["scene", "interval"]
VIDEO_EXTENSIONS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")

_PROBE_TIMEOUT_S = 30.0
_SCENE_TIMEOUT_S = 1800.0  # scene detection decodes the whole video
_FRAME_TIMEOUT_S = 120.0
_MANIFEST = "manifest.json"
_SHOWINFO_RE = re.compile(r"pts_time:\s*(-?[0-9]+(?:\.[0-9]+)?)")
_MIN_GAP_S = 0.05  # scene hits closer than this to a kept frame are duplicates

_HINT_FFMPEG = (
    "Install it: `brew install ffmpeg` (macOS), `apt install ffmpeg` (Debian/Ubuntu) "
    "or `winget install ffmpeg` (Windows), then retry."
)


class _NoFrame(YTSMError):
    """ffmpeg ran but gave no frame (not a timeout or a missing binary)."""


@dataclass(frozen=True)
class Frame:
    index: int
    time_s: float
    path: Path


@dataclass(frozen=True)
class FrameSet:
    duration_s: float
    frames: list[Frame]
    dir: Path
    cached: bool


def _run(cmd: Sequence[str], timeout: float) -> subprocess.CompletedProcess[str]:
    """Run a command without a shell; a hang or a missing binary becomes a clean error."""
    try:
        return subprocess.run(  # noqa: S603 - argv list, shell is never used
            list(cmd), capture_output=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False, stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"{Path(cmd[0]).name} did not finish within {int(timeout)} s and was stopped.",
            "Try a shorter video, a higher `threshold`, or interval mode.",
        ) from None
    except OSError as exc:
        raise YTSMError(
            ErrorCode.DEPENDENCY_MISSING,
            f"Could not start {cmd[0]!r}: {exc}.",
            _HINT_FFMPEG,
        ) from None


def _run_checked(cmd: Sequence[str], timeout: float) -> subprocess.CompletedProcess[str]:
    proc = _run(cmd, timeout)
    if proc.returncode != 0:
        if refused := files.input_refused(proc.stderr or ""):
            raise refused
        tail = "\n".join((proc.stderr or "").strip().splitlines()[-5:])
        raise _NoFrame(
            ErrorCode.UPSTREAM_ERROR,
            f"{Path(cmd[0]).name} failed (exit {proc.returncode}): {tail or 'no output'}",
            "Check that the file is a readable, non-corrupt video.",
        )
    return proc


def require_tools() -> tuple[str, str]:
    """Resolve ffmpeg and ffprobe or raise DEPENDENCY_MISSING."""
    found = {name: shutil.which(name) for name in ("ffmpeg", "ffprobe")}
    missing = [name for name, path in found.items() if path is None]
    if missing:
        raise YTSMError(
            ErrorCode.DEPENDENCY_MISSING,
            f"{' and '.join(missing)} not found on PATH; frame extraction needs both.",
            _HINT_FFMPEG,
        )
    return str(found["ffmpeg"]), str(found["ffprobe"])


def parse_showinfo(stderr: str) -> list[float]:
    """`pts_time` of every frame the showinfo filter logged."""
    return [float(m.group(1)) for m in _SHOWINFO_RE.finditer(stderr)]


def select_evenly[T](times: Sequence[T], max_n: int) -> list[T]:
    """Keep at most `max_n` items, evenly spread, always including the first."""
    if len(times) <= max_n:
        return list(times)
    if max_n <= 1:
        return [times[0]]
    last = len(times) - 1
    return [times[round(i * last / (max_n - 1))] for i in range(max_n)]


def interval_times(duration_s: float, interval_s: float) -> list[float]:
    count = max(1, math.ceil(duration_s / interval_s)) if duration_s > 0 else 1
    return [round(i * interval_s, 3) for i in range(count)]


def _probe_duration(ffprobe: str, path: Path) -> float:
    proc = _run_checked(
        [
            ffprobe, "-v", "error", *files.MEDIA_INPUT,
            "-show_entries", "format=duration", "-of", "csv=p=0", str(path),
        ],
        _PROBE_TIMEOUT_S,
    )  # fmt: skip
    try:
        duration = float(proc.stdout.strip().splitlines()[0])
    except (ValueError, IndexError):
        duration = math.nan
    if not math.isfinite(duration) or duration <= 0:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            "Could not read a duration from this file; it does not look like a video.",
            "Pass a readable video file (mp4, mov, mkv, webm, avi, m4v).",
        )
    return duration


def _scene_times(ffmpeg: str, path: Path, threshold: float) -> list[float]:
    proc = _run_checked(
        [
            ffmpeg, "-hide_banner", "-nostdin", *files.MEDIA_INPUT, "-i", str(path),
            "-vf", f"select='gt(scene,{threshold})',showinfo",
            "-an", "-f", "null", "-",
        ],
        _SCENE_TIMEOUT_S,
    )  # fmt: skip
    times = [0.0]
    for t in sorted(parse_showinfo(proc.stderr)):
        if t - times[-1] >= _MIN_GAP_S:
            times.append(round(t, 3))
    return times


def _scale_filter(width: int) -> str:
    """Downscale so the longest side is at most `width` (never upscale, keep even sizes)."""
    return f"scale=w='if(gt(iw,ih),min({width},iw),-2)':h='if(gt(iw,ih),-2,min({width},ih))'"


def _extract_one(ffmpeg: str, path: Path, t: float | None, width: int, out: Path) -> None:
    """One JPEG at time `t` (None for an image input, where seeking would drop the frame)."""
    seek = [] if t is None else ["-ss", f"{t:.3f}"]
    limits = files.IMAGE_INPUT if t is None else files.MEDIA_INPUT
    _run_checked(
        [
            ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            *seek, *limits, "-i", str(path), "-frames:v", "1",
            "-vf", _scale_filter(width), "-q:v", "3", str(out),
        ],
        _FRAME_TIMEOUT_S,
    )  # fmt: skip
    if not out.is_file():
        raise _NoFrame(
            ErrorCode.UPSTREAM_ERROR,
            "ffmpeg produced no frame" + ("." if t is None else f" at {t:.1f} s."),
            "Try interval mode or a different `threshold`.",
        )


def _past_last_frame(ffprobe: str, path: Path, t: float) -> bool:
    """True if the video stream provably ends before `t` (e.g. the audio is longer).

    A damaged file or a failing probe is not proof: then the error of ffmpeg stands.
    """
    proc = _run(
        [
            ffprobe, "-v", "error", *files.MEDIA_INPUT, "-select_streams", "v:0",
            "-read_intervals", f"{t:.3f}%", "-show_entries", "packet=pts_time",
            "-of", "csv=p=0", str(path),
        ],
        _PROBE_TIMEOUT_S,
    )  # fmt: skip
    if proc.returncode != 0 or (proc.stderr or "").strip():
        return False
    found = [float(m) for m in re.findall(r"^-?\d+(?:\.\d+)?", proc.stdout, re.MULTILINE)]
    return bool(found) and max(found) < t


def _params_dir(
    mode: Mode, threshold: float, interval_s: float, max_frames: int, width: int
) -> str:
    knob = f"t{threshold:g}" if mode == "scene" else f"i{interval_s:g}"
    return f"{mode}-{knob}-n{max_frames}-w{width}"


def _load_manifest(directory: Path) -> FrameSet | None:
    try:
        data = json.loads((directory / _MANIFEST).read_text())
        items = [
            Frame(int(f["index"]), float(f["time_s"]), directory / str(f["file"]))
            for f in data["frames"]
        ]
        duration = float(data["duration_s"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not items or not all(f.path.is_file() for f in items):
        return None
    return FrameSet(duration, items, directory, cached=True)


def extract(
    path: Path,
    *,
    mode: Mode,
    threshold: float,
    interval_s: float,
    max_frames: int,
    max_width: int,
    cache_dir: Path,
) -> FrameSet:
    """Extract key frames (blocking: call through `asyncio.to_thread`)."""
    ffmpeg, ffprobe = require_tools()
    path = path.absolute()
    cache_dir = cache_dir.absolute()
    key = file_key(path)[:16]
    directory = (
        cache_dir / "frames" / key / _params_dir(mode, threshold, interval_s, max_frames, max_width)
    )
    hit = _load_manifest(directory)
    if hit is not None:
        return hit

    duration = _probe_duration(ffprobe, path)
    times = (
        _scene_times(ffmpeg, path, threshold)
        if mode == "scene"
        else interval_times(duration, interval_s)
    )
    times = select_evenly(times, max_frames)

    try:
        directory.mkdir(parents=True, exist_ok=True)
        for stale in directory.glob("frame_*.jpg"):
            stale.unlink()
    except (OSError, ValueError) as exc:
        raise files.fs_error(exc, directory, "write frames to") from None
    items: list[Frame] = []
    for t in times:
        index = len(items)
        out = directory / f"frame_{index:03d}_{round(t * 1000)}.jpg"
        at = min(t, max(duration - 0.05, 0.0))
        try:
            _extract_one(ffmpeg, path, at, max_width, out)
        except _NoFrame:
            if not items or not _past_last_frame(ffprobe, path, at):
                raise
            break  # times ascend, so the rest lies past the last frame too
        items.append(Frame(index, t, out))
    manifest = {
        "duration_s": duration,
        "frames": [{"index": f.index, "time_s": f.time_s, "file": f.path.name} for f in items],
    }
    try:
        (directory / _MANIFEST).write_text(json.dumps(manifest))
    except OSError as exc:
        raise files.fs_error(exc, directory, "write frames to") from None
    return FrameSet(duration, items, directory, cached=False)


def make_thumbnail(frame: Path, *, width: int = 512) -> Path:
    """Downscaled JPEG copy next to the frame (reused when it already exists)."""
    thumb = frame.with_name(f"{frame.stem}.w{width}.jpg")
    if not thumb.is_file():
        ffmpeg, _ = require_tools()
        _extract_one(ffmpeg, frame, None, width, thumb)
    return thumb
