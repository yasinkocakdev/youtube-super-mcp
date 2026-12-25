[← README](../README.md)

# Install

## Requirements

- Python 3.12 or newer, and [uv](https://docs.astral.sh/uv/).
- On Windows the time zone data package (`tzdata`) is installed with the server, but only macOS and Linux are tested in CI.
- `ffmpeg` and `ffprobe`, only for the local media tools (`transcribe_local`, `extract_frames`, `cut_clips`). Burning subtitles into clips needs an ffmpeg built with libass.
- Optional extras: `asr` (Whisper: mlx-whisper on Apple Silicon, faster-whisper elsewhere), `vision` (OCR for `extract_frames`), `download` (yt-dlp).

## Claude Code plugin

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) (it fetches Python for you) and `git`.

Run these two commands inside Claude Code:

```text
/plugin marketplace add yasinkocakdev/youtube-super-mcp
/plugin install youtube-super-mcp@youtube-super-mcp
```

Or run the terminal equivalents:

```bash
claude plugin marketplace add yasinkocakdev/youtube-super-mcp
claude plugin install youtube-super-mcp@youtube-super-mcp
```

The plugin is installed for your user (all projects) by default. It starts the server with `uv run --no-dev --frozen --project ${CLAUDE_PLUGIN_ROOT} youtube-super-mcp`.

> [!NOTE]
> The first start downloads dependencies and can take up to about 30 seconds. Type `/mcp` inside Claude Code to see the server status. If it shows as failed on the very first start, restart Claude Code.

Claude Code names the tools like this. Plugin install: `mcp__plugin_youtube-super-mcp_youtube-super-mcp__<tool>`. Plain MCP install: `mcp__youtube-super-mcp__<tool>`. You need these names for `--allowedTools` and permissions.

Then try:

```text
/yt-summary https://www.youtube.com/watch?v=VIDEO_ID
```

## Update

Plugin: run these in a terminal, then restart Claude Code. The first command fetches the new plugin list, and without it the second one can say you are already at the latest version.

```bash
claude plugin marketplace update youtube-super-mcp
claude plugin update youtube-super-mcp@youtube-super-mcp
```

`claude plugin list` shows the installed version.

PyPI (`claude mcp add` or `claude_desktop_config.json`): `uvx youtube-super-mcp` keeps using the version it cached, even after a new release. Run this once in a terminal, then restart your client:

```bash
uvx youtube-super-mcp@latest --help
```

If your setup uses extras, keep them in the command:

```bash
uvx --from "youtube-super-mcp[asr,vision]@latest" youtube-super-mcp --help
```

- To check the installed version, ask Claude to run `server_status` and read `package_version`.
- You can also write `@latest` in the client setup itself. Then every start checks PyPI, and the server does not start when PyPI is unreachable.
- If you installed it with `uv tool install`, run `uv tool upgrade youtube-super-mcp` instead. If you pinned a version there, run `uv tool install youtube-super-mcp@latest`.
- If you run it from git (`uvx --from git+https://...`), uvx checks the repository on every start, so restarting the client is enough.

**`Unknown command: /yt-summary`?** You have a plugin version older than 0.2.0, where the commands had [other names](../CHANGELOG.md#020---2026-12-23). Update the plugin as above.

## Other install options

Claude Code without the plugin:

```bash
claude mcp add youtube-super-mcp -- uvx youtube-super-mcp
```

Claude Desktop and other MCP clients (stdio). Add this to `claude_desktop_config.json`. On macOS it is `~/Library/Application Support/Claude/claude_desktop_config.json`. On Windows it is `%APPDATA%\Claude\claude_desktop_config.json`. Restart Claude Desktop after editing.

```json
{
  "mcpServers": {
    "youtube-super-mcp": {
      "command": "uvx",
      "args": ["youtube-super-mcp"],
      "env": { "YOUTUBE_API_KEY": "optional-your-key" }
    }
  }
}
```

With optional extras:

```bash
uvx --from "youtube-super-mcp[asr,vision]" youtube-super-mcp
```

> [!TIP]
> The PyPI package is the released version. To run the latest unreleased code instead, use `uvx --from git+https://github.com/yasinkocakdev/youtube-super-mcp youtube-super-mcp`.

From source (development):

```bash
git clone https://github.com/yasinkocakdev/youtube-super-mcp
cd youtube-super-mcp
uv sync
bash scripts/check.sh
```
