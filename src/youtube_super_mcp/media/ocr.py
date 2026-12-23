"""Optional OCR for extracted frames (extra `vision`).

macOS uses Apple Vision through `ocrmac`; every other platform uses `rapidocr-onnxruntime`.
Both libraries are imported lazily so the base install works without them.
"""

from __future__ import annotations

import functools
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import files

EngineName = Literal["ocrmac", "rapidocr"]

_HINT_INSTALL = (
    "Install the optional vision extra: from a clone run `uv sync --extra vision`; with uvx run "
    "`uvx --with 'youtube-super-mcp[vision]' youtube-super-mcp`."
)


@dataclass(frozen=True)
class OcrOutcome:
    text: str
    note: str | None = None


def _importable(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def pick_engine() -> EngineName:
    name: EngineName = "ocrmac" if sys.platform == "darwin" else "rapidocr"
    module = "ocrmac" if name == "ocrmac" else "rapidocr_onnxruntime"
    if _importable(module):
        return name
    raise YTSMError(
        ErrorCode.DEPENDENCY_MISSING,
        f"OCR needs the {'ocrmac' if name == 'ocrmac' else 'rapidocr-onnxruntime'} package, "
        "which is not installed.",
        _HINT_INSTALL,
    )


def _clean_lines(lines: list[str]) -> str:
    return "\n".join(s for s in (line.strip() for line in lines) if s)


def _run_ocrmac(path: Path, languages: list[str] | None) -> OcrOutcome:
    from ocrmac import ocrmac  # type: ignore[import-not-found,unused-ignore]

    try:
        found = ocrmac.OCR(
            str(path),
            framework="vision",
            recognition_level="accurate",
            language_preference=languages,
        ).recognize()
    except ValueError as exc:
        raise YTSMError(
            ErrorCode.INVALID_ARGUMENT,
            f"Apple Vision rejected ocr_languages {files.shown(languages)}: {files.shown(exc)}",
            "Use BCP-47 codes such as 'tr-TR' or 'en-US'.",
        ) from None
    # Vision boxes are [x, y, w, h] normalised with y measured from the bottom edge.
    ordered = sorted(found, key=lambda item: -(item[2][1] + item[2][3]))
    return OcrOutcome(_clean_lines([str(item[0]) for item in ordered]))


@functools.cache
def _rapid_engine() -> Any:
    from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found,unused-ignore]

    return RapidOCR()


def _run_rapidocr(path: Path, languages: list[str] | None) -> OcrOutcome:
    result, _ = _rapid_engine()(str(path))
    note = (
        "ocr_languages is ignored by the rapidocr engine (it uses its built-in Chinese/English "
        "model)."
        if languages
        else None
    )
    # Each item is [box (4 corner points), text, score]; order by the box's top edge.
    ordered = sorted(result or [], key=lambda item: min(p[1] for p in item[0]))
    return OcrOutcome(_clean_lines([str(item[1]) for item in ordered]), note)


def ocr_image(path: Path, languages: list[str] | None) -> OcrOutcome:
    """Recognise the text in one image (blocking: call through `asyncio.to_thread`)."""
    if pick_engine() == "ocrmac":
        return _run_ocrmac(path, languages)
    return _run_rapidocr(path, languages)
