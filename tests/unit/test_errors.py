from youtube_super_mcp.errors import ErrorCode, YTSMError

EXPECTED = {
    "INVALID_VIDEO_REF", "VIDEO_UNAVAILABLE", "NO_TRANSCRIPT", "LANGUAGE_NOT_AVAILABLE",
    "IP_BLOCKED", "QUOTA_EXCEEDED", "API_KEY_MISSING", "OAUTH_REQUIRED", "DOWNLOAD_DISABLED",
    "WRITE_DISABLED", "CONFIRMATION_REQUIRED", "FILE_NOT_FOUND", "DEPENDENCY_MISSING",
    "UPSTREAM_ERROR", "TRANSLATION_UNAVAILABLE", "INVALID_ARGUMENT", "NOT_FOUND",
    "COMMENTS_DISABLED",
}  # fmt: skip


def test_codes_match_architecture():
    assert {c.value for c in ErrorCode} == EXPECTED
    assert all(c.value == c.name for c in ErrorCode)


def test_error_to_dict_and_str():
    e = YTSMError(ErrorCode.NO_TRANSCRIPT, "No captions.", "Try another video.", retryable=False)
    assert e.to_dict() == {
        "code": "NO_TRANSCRIPT",
        "message": "No captions.",
        "hint": "Try another video.",
        "retryable": False,
    }
    assert "NO_TRANSCRIPT" in str(e) and "No captions." in str(e)
    assert isinstance(e, Exception)


def test_retryable_default_false():
    assert YTSMError(ErrorCode.UPSTREAM_ERROR, "m", "h").retryable is False
