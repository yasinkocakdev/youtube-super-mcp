import sys
import types

import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import ocr


@pytest.fixture(autouse=True)
def _clear_cache():
    ocr._rapid_engine.cache_clear()
    yield
    ocr._rapid_engine.cache_clear()


def test_pick_engine_by_platform(monkeypatch):
    monkeypatch.setattr(ocr.sys, "platform", "darwin")
    monkeypatch.setattr(ocr, "_importable", lambda n: n == "ocrmac")
    assert ocr.pick_engine() == "ocrmac"
    monkeypatch.setattr(ocr.sys, "platform", "linux")
    monkeypatch.setattr(ocr, "_importable", lambda n: n == "rapidocr_onnxruntime")
    assert ocr.pick_engine() == "rapidocr"


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_missing_engine_is_dependency_missing(monkeypatch, platform):
    monkeypatch.setattr(ocr.sys, "platform", platform)
    monkeypatch.setattr(ocr, "_importable", lambda n: False)
    with pytest.raises(YTSMError) as e:
        ocr.pick_engine()
    assert e.value.code == ErrorCode.DEPENDENCY_MISSING
    assert "uv sync --extra vision" in e.value.hint
    assert "youtube-super-mcp[vision]" in e.value.hint


def test_ocrmac_orders_top_to_bottom_and_joins(monkeypatch, tmp_path):
    seen = {}

    class FakeOCR:
        def __init__(self, image, framework, recognition_level, language_preference):
            seen.update(image=image, languages=language_preference, framework=framework)

        def recognize(self):
            # Vision boxes: [x, y, w, h] with y measured from the bottom.
            return [
                ("bottom  ", 0.9, [0.1, 0.1, 0.5, 0.1]),
                (" top", 0.9, [0.1, 0.8, 0.5, 0.1]),
                ("   ", 0.9, [0.1, 0.5, 0.5, 0.1]),
            ]

    monkeypatch.setitem(
        sys.modules, "ocrmac", types.SimpleNamespace(ocrmac=types.SimpleNamespace(OCR=FakeOCR))
    )
    monkeypatch.setattr(ocr.sys, "platform", "darwin")
    monkeypatch.setattr(ocr, "_importable", lambda n: True)
    img = tmp_path / "a.jpg"
    out = ocr.ocr_image(img, ["tr-TR", "en-US"])
    assert out.text == "top\nbottom"
    assert out.note is None
    assert seen["languages"] == ["tr-TR", "en-US"]
    assert seen["framework"] == "vision"


def test_ocrmac_bad_language_is_invalid_argument(monkeypatch, tmp_path):
    class FakeOCR:
        def __init__(self, *a, **k):
            pass

        def recognize(self):
            raise ValueError("Invalid language preference")

    monkeypatch.setitem(
        sys.modules, "ocrmac", types.SimpleNamespace(ocrmac=types.SimpleNamespace(OCR=FakeOCR))
    )
    monkeypatch.setattr(ocr.sys, "platform", "darwin")
    monkeypatch.setattr(ocr, "_importable", lambda n: True)
    with pytest.raises(YTSMError) as e:
        ocr.ocr_image(tmp_path / "a.jpg", ["xx-XX"])
    assert e.value.code == ErrorCode.INVALID_ARGUMENT


def test_rapidocr_orders_and_notes_ignored_languages(monkeypatch, tmp_path):
    class FakeRapid:
        def __call__(self, path):
            return (
                [
                    [[[0, 50], [10, 50], [10, 60], [0, 60]], "second", 0.9],
                    [[[0, 5], [10, 5], [10, 15], [0, 15]], " first ", 0.9],
                ],
                [0.1],
            )

    monkeypatch.setitem(
        sys.modules, "rapidocr_onnxruntime", types.SimpleNamespace(RapidOCR=FakeRapid)
    )
    monkeypatch.setattr(ocr.sys, "platform", "linux")
    monkeypatch.setattr(ocr, "_importable", lambda n: True)
    out = ocr.ocr_image(tmp_path / "a.jpg", ["tr-TR"])
    assert out.text == "first\nsecond"
    assert out.note and "ocr_languages" in out.note
    assert ocr.ocr_image(tmp_path / "a.jpg", None).note is None


def test_rapidocr_no_text(monkeypatch, tmp_path):
    monkeypatch.setitem(
        sys.modules,
        "rapidocr_onnxruntime",
        types.SimpleNamespace(RapidOCR=lambda: lambda p: (None, None)),
    )
    monkeypatch.setattr(ocr.sys, "platform", "linux")
    monkeypatch.setattr(ocr, "_importable", lambda n: True)
    assert ocr.ocr_image(tmp_path / "a.jpg", None).text == ""
