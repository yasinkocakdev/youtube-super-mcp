"""The plugin's start command must keep the user's working folder (no network)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")
def test_plugin_server_starts_in_the_users_folder(tmp_path: Path) -> None:
    """Otherwise a relative `output_path` is written into the plugin's own folder."""
    config = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]["youtube-super-mcp"]
    assert config["args"][0] == "run"
    assert config["args"][-1] == "youtube-super-mcp"
    options = [a.replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT)) for a in config["args"][1:-1]]
    show_folder = ["python", "-c", "import os; print(os.getcwd())"]

    result = subprocess.run(
        [config["command"], "run", "--no-sync", *options, *show_folder],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )

    assert Path(result.stdout.strip()).resolve() == tmp_path.resolve()
