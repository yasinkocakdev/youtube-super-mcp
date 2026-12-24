import pytest

from youtube_super_mcp import server
from youtube_super_mcp.config import Settings
from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.sources import oauth

SECRET_TOKEN = "ya29.SECRET_ACCESS"


@pytest.fixture
def settings(tmp_path):
    s = Settings(
        cache_dir=str(tmp_path / "c"),
        oauth_client_id="id",
        oauth_client_secret="sec",
        token_path=str(tmp_path / "cfg" / "t.json"),
    )
    return s


@pytest.fixture(autouse=True)
def patch_settings(monkeypatch, settings):
    monkeypatch.setattr(server, "load_settings", lambda: settings)


def test_no_args_runs_stdio_server(monkeypatch):
    calls = []

    class FakeServer:
        def run(self, transport):
            calls.append(transport)

    monkeypatch.setattr(server, "build_deps", lambda s: object())
    monkeypatch.setattr(server, "create_server", lambda d: FakeServer())
    assert server.main([]) in (None, 0)
    assert calls == ["stdio"]


def test_login_passes_flags(monkeypatch, capsys):
    seen = {}

    async def fake_login(settings, write, open_browser, **kw):
        seen.update(write=write, open_browser=open_browser)
        return [oauth.SCOPE_READONLY, oauth.SCOPE_WRITE]

    monkeypatch.setattr(oauth, "login", fake_login)
    assert server.main(["auth", "login", "--write", "--no-browser"]) == 0
    assert seen == {"write": True, "open_browser": False}
    out = capsys.readouterr().out
    assert oauth.SCOPE_WRITE in out


def test_login_defaults(monkeypatch):
    seen = {}

    async def fake_login(settings, write, open_browser, **kw):
        seen.update(write=write, open_browser=open_browser)
        return [oauth.SCOPE_READONLY]

    monkeypatch.setattr(oauth, "login", fake_login)
    assert server.main(["auth", "login"]) == 0
    assert seen == {"write": False, "open_browser": True}


def test_login_error_is_printed_without_traceback(monkeypatch, capsys):
    async def fake_login(settings, write, open_browser, **kw):
        raise YTSMError(ErrorCode.OAUTH_REQUIRED, "Login timed out.", "Try again.")

    monkeypatch.setattr(oauth, "login", fake_login)
    assert server.main(["auth", "login"]) == 1
    err = capsys.readouterr().err
    assert "Login timed out." in err and "Try again." in err


def test_status_prints_no_tokens(settings, capsys):
    oauth.save_token(
        settings,
        {
            "access_token": SECRET_TOKEN,
            "refresh_token": "1//SECRET_REFRESH",
            "expires_at": 1.0,
            "scopes": [oauth.SCOPE_READONLY],
        },
    )
    assert server.main(["auth", "status"]) == 0
    out = capsys.readouterr().out
    assert "logged in" in out.lower() and oauth.SCOPE_READONLY in out
    assert "SECRET" not in out


def test_status_logged_out(capsys):
    assert server.main(["auth", "status"]) == 0
    assert "not logged in" in capsys.readouterr().out.lower()


def test_logout(monkeypatch, capsys):
    async def fake_logout(settings):
        return oauth.LogoutResult(removed=True, revoked=True)

    monkeypatch.setattr(oauth, "logout", fake_logout)
    assert server.main(["auth", "logout"]) == 0
    out = capsys.readouterr().out
    assert "logged out" in out.lower() and "myaccount" not in out


def test_logout_unconfirmed_revocation_is_said(monkeypatch, capsys):
    async def fake_logout(settings):
        return oauth.LogoutResult(removed=True, revoked=False)

    monkeypatch.setattr(oauth, "logout", fake_logout)
    assert server.main(["auth", "logout"]) == 0
    out = capsys.readouterr().out
    assert "did not confirm" in out and "https://myaccount.google.com/permissions" in out


def test_logout_without_login(capsys):
    assert server.main(["auth", "logout"]) == 0
    assert "not logged in" in capsys.readouterr().out.lower()


def test_unknown_command_exits_nonzero():
    with pytest.raises(SystemExit) as exc:
        server.main(["auth", "bogus"])
    assert exc.value.code == 2


@pytest.mark.parametrize("problem", ["bad_setting", "cache_is_a_file"])
def test_server_start_problem_is_one_line_and_exit_code_2(tmp_path, monkeypatch, capsys, problem):
    if problem == "bad_setting":

        def load():
            raise ValueError("ALLOW_MEDIA_DOWNLOAD='ture' is invalid: use true/false.")

        expected = "ALLOW_MEDIA_DOWNLOAD"
    else:
        blocker = tmp_path / "not-a-folder"
        blocker.write_text("x")

        def load():
            return Settings(cache_dir=str(blocker))

        expected = "not-a-folder"
    monkeypatch.setattr(server, "load_settings", load)
    assert server.main([]) == 2
    err = capsys.readouterr().err
    assert err.startswith("Configuration error: ") and err.count("\n") == 1
    assert expected in err
