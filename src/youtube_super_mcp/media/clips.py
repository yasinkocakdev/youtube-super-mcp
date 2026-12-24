"""Cut clips out of a LOCAL video with the ffmpeg CLI (frame-accurate re-encode).

Optionally center-crops to vertical 9:16 and burns in captions from an SRT that covers the
full source timeline. Nothing here ever touches a URL or downloads anything.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PurePath

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import files

MAX_CLIPS = 20
MIN_CLIP_S = 1.0
MAX_CLIP_S = 180.0
_END_SLACK_S = 0.5
_MAX_SLUG = 40
_PROBE_TIMEOUT_S = 30.0
_CUT_TIMEOUT_S = 1800.0
_TRANSLIT = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u"})

_HINT_FFMPEG = (
    "Install it: `brew install ffmpeg` (macOS), `apt install ffmpeg` (Debian/Ubuntu) "
    "or `winget install ffmpeg` (Windows), then retry."
)
_HINT_LIBASS = (
    "Burning captions needs an ffmpeg built with libass (the `subtitles` filter): on macOS try "
    "`brew install ffmpeg-full` or a build from https://evermeet.cx/ffmpeg/, or leave "
    "`subtitles_path` out."
)

_TIME_RE = re.compile(
    r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
)


@dataclass(frozen=True)
class ClipSpec:
    start: float
    end: float
    label: str


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class ClipOutput:
    index: int
    label: str
    start: float
    end: float
    duration_s: float
    path: Path
    size_bytes: int


@dataclass(frozen=True)
class CutResult:
    output_dir: Path
    clips: list[ClipOutput]
    notes: list[str]
    elapsed_s: float


def _bad(message: str, hint: str) -> YTSMError:
    return YTSMError(ErrorCode.INVALID_ARGUMENT, message, hint)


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
            "Try fewer or shorter clips.",
        ) from None
    except OSError as exc:
        raise YTSMError(
            ErrorCode.DEPENDENCY_MISSING, f"Could not start {cmd[0]!r}: {exc}.", _HINT_FFMPEG
        ) from None


def _run_checked(cmd: Sequence[str], timeout: float) -> subprocess.CompletedProcess[str]:
    proc = _run(cmd, timeout)
    if proc.returncode != 0:
        if refused := files.input_refused(proc.stderr or ""):
            raise refused
        tail = "\n".join((proc.stderr or "").strip().splitlines()[-5:])
        raise YTSMError(
            ErrorCode.UPSTREAM_ERROR,
            f"{Path(cmd[0]).name} failed (exit {proc.returncode}): {tail or 'no output'}",
            "Check that the file is a readable, non-corrupt video.",
        )
    return proc


def require_tools() -> tuple[str, str]:
    found = {name: shutil.which(name) for name in ("ffmpeg", "ffprobe")}
    missing = [name for name, path in found.items() if path is None]
    if missing:
        raise YTSMError(
            ErrorCode.DEPENDENCY_MISSING,
            f"{' and '.join(missing)} not found on PATH; cutting clips needs both.",
            _HINT_FFMPEG,
        )
    return str(found["ffmpeg"]), str(found["ffprobe"])


def has_subtitles_filter(ffmpeg: str) -> bool:
    proc = _run_checked([ffmpeg, "-hide_banner", "-nostdin", "-filters"], _PROBE_TIMEOUT_S)
    return any(
        len(parts := line.split()) >= 2 and parts[1] == "subtitles"
        for line in proc.stdout.splitlines()
    )


def probe_duration(ffprobe: str, path: Path) -> float:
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
        raise _bad(
            "Could not read a duration from this file; it does not look like a video.",
            "Pass a readable video file (mp4, mov, mkv, webm, avi, m4v).",
        )
    return duration


def slugify(label: str) -> str:
    """Lowercase ascii slug (Turkish letters transliterated), at most 40 chars."""
    text = label.replace("İ", "i").replace("I", "ı").lower().translate(_TRANSLIT)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:_MAX_SLUG].strip("-") or "clip"


def validate_clips(clips: Sequence[ClipSpec], duration_s: float | None = None) -> None:
    if not 1 <= len(clips) <= MAX_CLIPS:
        raise _bad(
            f"`clips` must hold 1 to {MAX_CLIPS} items, got {len(clips)}.",
            "Cut in batches of at most 20 clips.",
        )
    for i, c in enumerate(clips, start=1):
        if not (math.isfinite(c.start) and math.isfinite(c.end)) or c.start < 0 or c.end <= c.start:
            raise _bad(
                f"Clip {i}: need 0 <= start < end, got start={c.start}, end={c.end}.",
                "Use seconds from the start of the video.",
            )
        length = round(c.end - c.start, 3)  # 1.001 - 0.001 is 0.9999999999999999
        if not MIN_CLIP_S <= length <= MAX_CLIP_S:
            raise _bad(
                f"Clip {i}: length {length:.1f} s is outside {MIN_CLIP_S:g} to {MAX_CLIP_S:g} s.",
                "Pick clips between 1 and 180 seconds.",
            )
        if duration_s is not None and c.end > duration_s + _END_SLACK_S:
            raise _bad(
                f"Clip {i}: end {c.end:.1f} s is past the end of the video ({duration_s:.1f} s).",
                "Use times inside the video.",
            )


def _stamp(seconds: float) -> str:
    ms = round(max(seconds, 0.0) * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(text: str) -> list[Cue]:
    cues: list[Cue] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").lstrip("﻿").strip()):
        lines = block.split("\n")
        for i, line in enumerate(lines):
            m = _TIME_RE.search(line)
            if m is None:
                continue
            g = m.groups()
            start = int(g[0]) * 3600 + int(g[1]) * 60 + int(g[2]) + int(g[3].ljust(3, "0")) / 1000
            end = int(g[4]) * 3600 + int(g[5]) * 60 + int(g[6]) + int(g[7].ljust(3, "0")) / 1000
            body = "\n".join(lines[i + 1 :]).strip()
            if body and end > start:
                cues.append(Cue(start, end, body))
            break
    return cues


def shift_cues(cues: Sequence[Cue], start: float, end: float) -> list[Cue]:
    """Cues inside [start, end], clipped at the edges and moved so the clip starts at 0."""
    out: list[Cue] = []
    for cue in cues:
        if cue.end <= start or cue.start >= end:
            continue
        out.append(Cue(max(cue.start, start) - start, min(cue.end, end) - start, cue.text))
    return out


def render_srt(cues: Sequence[Cue]) -> str:
    return "".join(
        f"{i}\n{_stamp(c.start)} --> {_stamp(c.end)}\n{c.text}\n\n"
        for i, c in enumerate(cues, start=1)
    )


def _escape_filter_path(path: str) -> str:
    """Escape a path for `subtitles=filename='...'` inside an ffmpeg `-vf` graph."""
    level1 = re.sub(r"([\\':])", r"\\\1", path)  # filter option value
    return re.sub(r"([\\',;\[\]])", r"\\\1", level1)  # filtergraph


def build_filter(*, vertical: bool, subtitles: PurePath | None) -> str | None:
    parts: list[str] = []
    if vertical:
        parts += ["crop='min(iw,ih*9/16)':'min(ih,iw*16/9)'", "scale=1080:1920", "setsar=1"]
    if subtitles is not None:
        parts.append(f"subtitles=filename={_escape_filter_path(subtitles.as_posix())}")
    return ",".join(parts) or None


def build_command(
    ffmpeg: str,
    source: Path,
    clip: ClipSpec,
    out: Path,
    *,
    vf: str | None,
) -> list[str]:
    cmd = [
        ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-ss", f"{clip.start:.3f}", "-t", f"{clip.end - clip.start:.3f}",
        *files.MEDIA_INPUT, "-i", str(source),
    ]  # fmt: skip
    if vf:
        cmd += ["-vf", vf]
    cmd += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out),
    ]  # fmt: skip
    return cmd


def _check_targets(targets: Sequence[Path], inputs: Sequence[Path], overwrite: bool) -> None:
    """Refuse targets that would destroy an input, go through a link or replace unasked."""
    for target in targets:
        if target.exists() and any(target.samefile(path) for path in inputs):
            raise _bad(
                f"{files.shown(target)!r} is the source or subtitles file itself.",
                "Choose another `output_dir` or label.",
            )
        if target.is_symlink():
            raise _bad(
                f"{files.shown(target)!r} is a symbolic link; clips are not written through links.",
                "Remove the link or choose another `output_dir`.",
            )
        if target.exists():
            if not overwrite:
                raise _bad(
                    f"{files.shown(target)!r} already exists.",
                    "Pass overwrite=true or choose another `output_dir`.",
                )
            if not target.is_file() or not os.access(target, os.W_OK):
                raise _bad(
                    f"{files.shown(target)!r} is not a writable file.",
                    "Choose another `output_dir` or label.",
                )


def _cut_one(cmd_for: Callable[[Path], list[str]], target: Path, overwrite: bool, n: int) -> int:
    """Render to a temp file and only then take the target's name; returns the size in bytes."""
    temp = files.temp_sibling(target)
    try:
        temp.touch(exist_ok=False)  # an unwritable folder fails here, with the real reason
        try:
            _run_checked(cmd_for(temp), _CUT_TIMEOUT_S)
        except YTSMError as exc:  # ffmpeg names the temp file; show the clip instead
            message = exc.message.replace(str(temp), str(target))
            raise YTSMError(exc.code, message, exc.hint, retryable=exc.retryable) from None
        size = temp.stat().st_size
        if size == 0:
            raise YTSMError(
                ErrorCode.UPSTREAM_ERROR,
                f"ffmpeg produced no file for clip {n}.",
                "Check the clip times.",
            )
        if overwrite and target.is_file():
            temp.chmod(stat.S_IMODE(target.stat().st_mode))
        files.commit(temp, target, overwrite=overwrite)
        return size
    except FileExistsError:
        raise _bad(
            f"{files.shown(target)!r} already exists.",
            "Pass overwrite=true or choose another `output_dir`.",
        ) from None
    except OSError as exc:
        raise files.fs_error(exc, target, "write") from None
    finally:
        files.discard(temp)


def cut(
    source: Path,
    clips: Sequence[ClipSpec],
    *,
    vertical: bool,
    subtitles: Path | None,
    output_dir: Path | None,
    overwrite: bool,
) -> CutResult:
    """Cut every clip (blocking: call through `asyncio.to_thread`)."""
    started = time.monotonic()
    validate_clips(clips)  # cheap checks first, before any external tool runs
    ffmpeg, ffprobe = require_tools()
    source = source.absolute()
    cues: list[Cue] | None = None
    if subtitles is not None:
        if not has_subtitles_filter(ffmpeg):
            raise YTSMError(
                ErrorCode.DEPENDENCY_MISSING,
                "This ffmpeg build has no `subtitles` filter (libass); captions cannot be burned.",
                _HINT_LIBASS,
            )
        try:
            cues = parse_srt(subtitles.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            raise files.fs_error(exc, subtitles, "read") from None
    validate_clips(clips, probe_duration(ffprobe, source))

    target_dir = output_dir if output_dir is not None else source.parent / f"{source.stem}_clips"
    target_dir = target_dir.absolute()
    targets = [target_dir / f"{i:02d}_{slugify(c.label)}.mp4" for i, c in enumerate(clips, 1)]
    inputs = [source] if subtitles is None else [source, subtitles]
    try:
        _check_targets(targets, inputs, overwrite)
        target_dir.mkdir(parents=True, exist_ok=True)
        _check_targets(targets, inputs, overwrite)  # "new/.." only resolves once "new" exists
    except (OSError, ValueError) as exc:
        raise files.fs_error(exc, target_dir, "write clips to") from None

    notes: list[str] = []
    outputs: list[ClipOutput] = []
    with tempfile.TemporaryDirectory(prefix="yt-clips-") as tmp:
        for i, (clip, target) in enumerate(zip(clips, targets, strict=True), 1):
            srt: Path | None = None
            if cues is not None:
                shifted = shift_cues(cues, clip.start, clip.end)
                if shifted:
                    srt = Path(tmp) / f"clip{i:02d}.srt"
                    srt.write_text(render_srt(shifted), encoding="utf-8")
                else:
                    notes.append(f"Clip {i}: no subtitle cues in this range, captions skipped.")
            vf = build_filter(vertical=vertical, subtitles=srt)
            size = _cut_one(
                partial(build_command, ffmpeg, source, clip, vf=vf), target, overwrite, i
            )
            outputs.append(
                ClipOutput(
                    index=i,
                    label=clip.label,
                    start=clip.start,
                    end=clip.end,
                    duration_s=round(clip.end - clip.start, 3),
                    path=target,
                    size_bytes=size,
                )
            )
    return CutResult(target_dir, outputs, notes, round(time.monotonic() - started, 3))
