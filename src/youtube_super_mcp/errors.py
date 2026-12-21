"""Error codes and the single exception type used across the server."""

from __future__ import annotations

import json
from enum import StrEnum

from mcp.server.mcpserver.exceptions import ToolError


class ErrorCode(StrEnum):
    """Machine-readable error codes (architecture section 3)."""

    INVALID_VIDEO_REF = "INVALID_VIDEO_REF"
    VIDEO_UNAVAILABLE = "VIDEO_UNAVAILABLE"
    NO_TRANSCRIPT = "NO_TRANSCRIPT"
    LANGUAGE_NOT_AVAILABLE = "LANGUAGE_NOT_AVAILABLE"
    IP_BLOCKED = "IP_BLOCKED"
    TRANSLATION_UNAVAILABLE = "TRANSLATION_UNAVAILABLE"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    NOT_FOUND = "NOT_FOUND"
    COMMENTS_DISABLED = "COMMENTS_DISABLED"
    QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
    API_KEY_MISSING = "API_KEY_MISSING"
    OAUTH_REQUIRED = "OAUTH_REQUIRED"
    DOWNLOAD_DISABLED = "DOWNLOAD_DISABLED"
    WRITE_DISABLED = "WRITE_DISABLED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    FILE_NOT_FOUND = "FILE_NOT_FOUND"
    DEPENDENCY_MISSING = "DEPENDENCY_MISSING"
    UPSTREAM_ERROR = "UPSTREAM_ERROR"


class YTSMError(ToolError):
    """A user-facing error: what failed (message), what to do (hint), and whether to retry.

    Subclasses the SDK's `ToolError` so a raise inside a tool reaches the client as an
    `is_error` result whose text ends with the JSON of `to_dict()`. Any other exception is
    treated by the SDK as a crash and the client only sees "Error executing tool <name>".
    """

    def __init__(
        self, code: ErrorCode, message: str, hint: str, *, retryable: bool = False
    ) -> None:
        self.code = code
        self.message = message
        self.hint = hint
        self.retryable = retryable
        super().__init__(json.dumps(self.to_dict(), ensure_ascii=False))

    def to_dict(self) -> dict[str, str | bool]:
        return {
            "code": self.code.value,
            "message": self.message,
            "hint": self.hint,
            "retryable": self.retryable,
        }
