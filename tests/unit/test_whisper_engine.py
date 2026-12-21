import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.media import whisper


def patch_env(monkeypatch, *, arm_mac: bool, importable: set[str]):
    monkeypatch.setattr(whisper, "_is_apple_silicon", lambda: arm_mac)
    monkeypatch.setattr(whisper, "_importable", lambda name: name in importable)


def test_auto_prefers_mlx_on_apple_silicon(monkeypatch):
    patch_env(monkeypatch, arm_mac=True, importable={"mlx_whisper", "faster_whisper"})
    assert whisper.resolve_engine("auto") == "mlx"


def test_auto_falls_back_to_faster(monkeypatch):
    patch_env(monkeypatch, arm_mac=True, importable={"faster_whisper"})
    assert whisper.resolve_engine("auto") == "faster"
    patch_env(monkeypatch, arm_mac=False, importable={"mlx_whisper", "faster_whisper"})
    assert whisper.resolve_engine("auto") == "faster"


def test_auto_nothing_installed(monkeypatch):
    patch_env(monkeypatch, arm_mac=True, importable=set())
    with pytest.raises(YTSMError) as e:
        whisper.resolve_engine("auto")
    assert e.value.code == ErrorCode.DEPENDENCY_MISSING
    assert "uv sync --extra asr" in e.value.hint
    assert "uvx --with 'youtube-super-mcp[asr]' youtube-super-mcp" in e.value.hint


def test_explicit_engine_missing(monkeypatch):
    patch_env(monkeypatch, arm_mac=True, importable={"faster_whisper"})
    with pytest.raises(YTSMError) as e:
        whisper.resolve_engine("mlx")
    assert e.value.code == ErrorCode.DEPENDENCY_MISSING


def test_ffmpeg_missing(monkeypatch):
    monkeypatch.setattr(whisper.shutil, "which", lambda name: None)
    with pytest.raises(YTSMError) as e:
        whisper.require_ffmpeg()
    assert e.value.code == ErrorCode.DEPENDENCY_MISSING
    assert "ffmpeg" in e.value.hint


def test_ffmpeg_present(monkeypatch):
    monkeypatch.setattr(whisper.shutil, "which", lambda name: "/bin/ffmpeg")
    whisper.require_ffmpeg()


def test_model_ids():
    assert whisper.MODEL_SIZES == ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo")
    assert whisper.MLX_REPOS["small"] == "mlx-community/whisper-small-mlx"
    assert whisper.MLX_REPOS["large-v3-turbo"] == "mlx-community/whisper-large-v3-turbo"
    assert set(whisper.MLX_REPOS) == set(whisper.MODEL_SIZES)


def test_build_segments_drops_empty_and_strips():
    raw = [(0.0, 1.0, "  hi "), (1.0, 2.0, "   "), (2.0, 3.5, "there")]
    segs = whisper.build_segments(raw)
    assert [(s.id, s.start, s.end, s.text) for s in segs] == [
        (0, 0.0, 1.0, "hi"),
        (1, 2.0, 3.5, "there"),
    ]


def test_file_key_is_content_hash(tmp_path):
    a = tmp_path / "a.wav"
    b = tmp_path / "b.mp3"
    a.write_bytes(b"x" * 3_000_000)
    b.write_bytes(b"x" * 3_000_000)
    c = tmp_path / "c.wav"
    c.write_bytes(b"y")
    assert whisper.file_key(a) == whisper.file_key(b)
    assert whisper.file_key(a) != whisper.file_key(c)
    assert len(whisper.file_key(a)) == 64


async def test_transcribe_runs_selected_runner(monkeypatch, tmp_path):
    patch_env(monkeypatch, arm_mac=True, importable={"mlx_whisper"})
    monkeypatch.setattr(whisper.shutil, "which", lambda name: "/bin/ffmpeg")
    calls = []

    def fake(path, model, language):
        calls.append((path.name, model, language))
        return whisper.RawResult(segments=[(0.0, 1.0, " ok ")], language="en")

    monkeypatch.setitem(whisper.RUNNERS, "mlx", fake)
    f = tmp_path / "a.wav"
    f.write_bytes(b"1")
    res = await whisper.transcribe_file(f, model="tiny", language=None, engine="auto")
    assert res.engine == "mlx"
    assert res.language == "en"
    assert res.segments[0].text == "ok"
    assert calls == [("a.wav", "tiny", None)]
