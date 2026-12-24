"""Environment-driven settings. Secrets are read only from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from platformdirs import user_cache_dir, user_config_dir

_TRUE = {"true", "1", "yes"}
_FALSE = {"false", "0", "no"}
_PROXY_SCHEMES = {"http", "https"}  # SOCKS needs packages that are not installed


@dataclass(frozen=True)
class Settings:
    youtube_api_key: str | None = None
    allow_media_download: bool = False
    allow_youtube_write: bool = False
    cache_dir: str = ""
    quota_budget_percent: int = 100
    proxy_url: str | None = None
    timedtext_rps: float = 1.0
    oauth_client_id: str | None = None
    oauth_client_secret: str | None = None
    token_path: str = ""

    @property
    def oauth_configured(self) -> bool:
        return self.oauth_client_id is not None and self.oauth_client_secret is not None


def _get(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(name)
    if value is None or not value.strip():
        return None
    return value.strip()


def _bool(env: Mapping[str, str], name: str) -> bool:
    raw = _get(env, name)
    if raw is None:
        return False
    low = raw.lower()
    if low in _TRUE:
        return True
    if low in _FALSE:
        return False
    raise ValueError(f"{name}={raw!r} is invalid: use true/false, 1/0 or yes/no.")


def _proxy(env: Mapping[str, str]) -> str | None:
    raw = _get(env, "YTSM_PROXY_URL")
    if raw is None:
        return None
    try:
        parts = urlsplit(raw)
        _ = parts.port  # raises on a port that is not a number
        usable = parts.scheme in _PROXY_SCHEMES and bool(parts.hostname)
    except ValueError:
        usable = False
    if not usable:
        # The value is not shown: it may hold a password.
        raise ValueError(
            "YTSM_PROXY_URL is invalid: use a URL such as http://host:port (http or https)."
        ) from None
    return raw


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build Settings from `env` (defaults to os.environ). Raises ValueError on bad values."""
    e = os.environ if env is None else env

    budget = 100
    raw_budget = _get(e, "YTSM_QUOTA_BUDGET")
    if raw_budget is not None:
        try:
            budget = int(raw_budget)
        except ValueError:
            raise ValueError(
                f"YTSM_QUOTA_BUDGET={raw_budget!r} is invalid: use an integer from 1 to 100."
            ) from None
        if not 1 <= budget <= 100:
            raise ValueError(f"YTSM_QUOTA_BUDGET={budget} is out of range: use 1 to 100.")

    rps = 1.0
    raw_rps = _get(e, "YTSM_TIMEDTEXT_RPS")
    if raw_rps is not None:
        try:
            rps = float(raw_rps)
        except ValueError:
            raise ValueError(
                f"YTSM_TIMEDTEXT_RPS={raw_rps!r} is invalid: use a positive number."
            ) from None
        if not rps > 0:
            raise ValueError(f"YTSM_TIMEDTEXT_RPS={raw_rps!r} must be greater than 0.")

    return Settings(
        youtube_api_key=_get(e, "YOUTUBE_API_KEY"),
        allow_media_download=_bool(e, "ALLOW_MEDIA_DOWNLOAD"),
        allow_youtube_write=_bool(e, "ALLOW_YOUTUBE_WRITE"),
        cache_dir=os.path.expanduser(
            _get(e, "YTSM_CACHE_DIR") or user_cache_dir("youtube-super-mcp")
        ),
        quota_budget_percent=budget,
        proxy_url=_proxy(e),
        timedtext_rps=rps,
        oauth_client_id=_get(e, "YOUTUBE_OAUTH_CLIENT_ID"),
        oauth_client_secret=_get(e, "YOUTUBE_OAUTH_CLIENT_SECRET"),
        token_path=os.path.expanduser(
            _get(e, "YTSM_TOKEN_PATH")
            or os.path.join(user_config_dir("youtube-super-mcp"), "oauth_token.json")
        ),
    )
