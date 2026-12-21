import os

import pytest
from platformdirs import user_cache_dir, user_config_dir

from youtube_super_mcp.config import Settings, load_settings


def test_defaults():
    s = load_settings({})
    assert s == Settings(
        youtube_api_key=None,
        allow_media_download=False,
        allow_youtube_write=False,
        cache_dir=user_cache_dir("youtube-super-mcp"),
        quota_budget_percent=100,
        proxy_url=None,
        timedtext_rps=1.0,
        oauth_client_id=None,
        oauth_client_secret=None,
        token_path=os.path.join(user_config_dir("youtube-super-mcp"), "oauth_token.json"),
    )


def test_all_values():
    s = load_settings(
        {
            "YOUTUBE_API_KEY": "k",
            "ALLOW_MEDIA_DOWNLOAD": "TRUE",
            "ALLOW_YOUTUBE_WRITE": "yes",
            "YTSM_CACHE_DIR": "/tmp/c",
            "YTSM_QUOTA_BUDGET": "50",
            "YTSM_PROXY_URL": "http://p:1",
            "YTSM_TIMEDTEXT_RPS": "0.5",
        }
    )
    assert s.youtube_api_key == "k"
    assert s.allow_media_download and s.allow_youtube_write
    assert s.cache_dir == "/tmp/c"
    assert s.quota_budget_percent == 50
    assert s.proxy_url == "http://p:1"
    assert s.timedtext_rps == 0.5


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("true", True), ("1", True), ("Yes", True), ("false", False), ("0", False), ("NO", False)],
)
def test_bool_parsing(raw, expected):
    assert load_settings({"ALLOW_MEDIA_DOWNLOAD": raw}).allow_media_download is expected


def test_empty_values_count_as_unset():
    s = load_settings({"YOUTUBE_API_KEY": "  ", "ALLOW_MEDIA_DOWNLOAD": "", "YTSM_PROXY_URL": ""})
    assert s.youtube_api_key is None and s.proxy_url is None
    assert s.allow_media_download is False


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ALLOW_MEDIA_DOWNLOAD", "maybe"),
        ("ALLOW_YOUTUBE_WRITE", "2"),
        ("YTSM_QUOTA_BUDGET", "0"),
        ("YTSM_QUOTA_BUDGET", "101"),
        ("YTSM_QUOTA_BUDGET", "abc"),
        ("YTSM_TIMEDTEXT_RPS", "0"),
        ("YTSM_TIMEDTEXT_RPS", "fast"),
    ],
)
def test_invalid_values_name_variable(name, value):
    with pytest.raises(ValueError, match=name):
        load_settings({name: value})


def test_defaults_to_os_environ(monkeypatch):
    monkeypatch.setenv("YTSM_QUOTA_BUDGET", "7")
    assert load_settings().quota_budget_percent == 7


def test_settings_is_frozen():
    with pytest.raises(AttributeError):
        load_settings({}).quota_budget_percent = 5  # type: ignore[misc]


def test_oauth_settings():
    s = load_settings(
        {
            "YOUTUBE_OAUTH_CLIENT_ID": "cid",
            "YOUTUBE_OAUTH_CLIENT_SECRET": "sec",
            "YTSM_TOKEN_PATH": "/tmp/t.json",
        }
    )
    assert (s.oauth_client_id, s.oauth_client_secret, s.token_path) == ("cid", "sec", "/tmp/t.json")
    assert s.oauth_configured is True
    assert load_settings({"YOUTUBE_OAUTH_CLIENT_ID": "cid"}).oauth_configured is False
