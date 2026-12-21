"""Opt-in guards for risky capabilities (media download, writing to YouTube)."""

from __future__ import annotations

from youtube_super_mcp.config import Settings
from youtube_super_mcp.errors import ErrorCode, YTSMError


def require_media_download(settings: Settings) -> None:
    if not settings.allow_media_download:
        raise YTSMError(
            ErrorCode.DOWNLOAD_DISABLED,
            "Media download is disabled.",
            "Downloading media may violate YouTube's Terms of Service. If you have the rights "
            "to the content, set ALLOW_MEDIA_DOWNLOAD=true and restart the server.",
        )


def require_youtube_write(settings: Settings, confirm: bool) -> None:
    if not settings.allow_youtube_write:
        raise YTSMError(
            ErrorCode.WRITE_DISABLED,
            "Writing to YouTube is disabled.",
            "Set ALLOW_YOUTUBE_WRITE=true and restart the server to enable it.",
        )
    if not confirm:
        raise YTSMError(
            ErrorCode.CONFIRMATION_REQUIRED,
            "This action writes to YouTube and needs your explicit confirmation.",
            "Review the preview with the user, then repeat the call with confirm=true.",
        )
