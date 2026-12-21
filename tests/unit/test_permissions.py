import pytest

from youtube_super_mcp.config import Settings
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.guards.permissions import require_media_download, require_youtube_write


def test_media_download_disabled_by_default():
    with pytest.raises(YTSMError) as ei:
        require_media_download(Settings())
    assert ei.value.code is ErrorCode.DOWNLOAD_DISABLED
    assert "ALLOW_MEDIA_DOWNLOAD=true" in ei.value.hint


def test_media_download_enabled():
    require_media_download(Settings(allow_media_download=True))


def test_write_disabled():
    for confirm in (True, False):
        with pytest.raises(YTSMError) as ei:
            require_youtube_write(Settings(), confirm=confirm)
        assert ei.value.code is ErrorCode.WRITE_DISABLED
        assert "ALLOW_YOUTUBE_WRITE=true" in ei.value.hint


def test_write_requires_confirmation():
    with pytest.raises(YTSMError) as ei:
        require_youtube_write(Settings(allow_youtube_write=True), confirm=False)
    assert ei.value.code is ErrorCode.CONFIRMATION_REQUIRED


def test_write_allowed_when_flag_and_confirm():
    require_youtube_write(Settings(allow_youtube_write=True), confirm=True)
