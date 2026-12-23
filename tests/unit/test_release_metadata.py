"""Release metadata consistency (no network).

Plugin/marketplace vs pyproject version equality is already covered in test_skills.py;
this module covers __version__, server.json, PyPI metadata and the release workflow.
"""

import json
import re
import tomllib
from pathlib import Path

import youtube_super_mcp

ROOT = Path(__file__).resolve().parents[2]
MCP_NAME = "io.github.yasinkocakdev/youtube-super-mcp"


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())


def _server() -> dict:
    return json.loads((ROOT / "server.json").read_text())


def test_versions_match_everywhere() -> None:
    version = _pyproject()["project"]["version"]
    server = _server()
    assert youtube_super_mcp.__version__ == version
    assert server["version"] == version
    assert server["packages"][0]["version"] == version
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    assert plugin["version"] == version
    assert market["plugins"][0]["version"] == version


def test_server_json_identity() -> None:
    server = _server()
    assert server["name"] == MCP_NAME
    assert len(server["description"]) <= 100
    pkg = server["packages"][0]
    assert pkg["registryType"] == "pypi"
    assert pkg["identifier"] == _pyproject()["project"]["name"]


def test_readme_has_mcp_name_marker() -> None:
    readme = (ROOT / "README.md").read_text()
    assert re.search(re.escape(f"mcp-name: {MCP_NAME}") + r"(\s|-->)", readme)


def test_pyproject_has_no_email() -> None:
    project = _pyproject()["project"]
    assert "maintainers" not in project
    for person in project.get("authors", []):
        assert "email" not in person
    assert "@" not in json.dumps(project.get("authors", []))


def test_release_workflow_essentials() -> None:
    text = (ROOT / ".github/workflows/release.yml").read_text()
    for needle in (
        "id-token: write",
        "pypa/gh-action-pypi-publish@",
        "environment:",
        "login github-oidc",
    ):
        assert needle in text


def test_windows_gets_time_zone_data() -> None:
    # Without it `ZoneInfo("America/Los_Angeles")` fails at import and the server cannot start.
    deps = _pyproject()["project"]["dependencies"]
    assert any(d.startswith("tzdata") and "win32" in d for d in deps)
