# Contributing to youtube-super-mcp

Thanks for helping. This is an MCP server and Claude Code plugin for YouTube, written in Python
(uv, the official `mcp` SDK, pytest, ruff, mypy).

## Development setup

```bash
git clone https://github.com/yasinkocakdev/youtube-super-mcp
cd youtube-super-mcp
uv sync
```

## The one check command

```bash
bash scripts/check.sh
```

It runs, in order: `ruff check .`, `ruff format --check .`, `mypy src`, `pytest`. All four must
pass before you open a PR. Check the real exit code; do not pipe the result through `tail`.

## Tests

- **Unit tests** live in `tests/unit/` and run by default. HTTP is always mocked with `respx`;
  unit tests never touch the network.
- **Live tests** live in `tests/live/` and are marked `live`. They are skipped by default
  (`addopts = "-m 'not live'"` in `pyproject.toml`). Run them with:

  ```bash
  uv run pytest -m live
  ```

  They hit the real network. Keep them few and cheap: YouTube IP-blocks a client after roughly
  90 requests, and a block stops everyone working on the project for a day or more.
- **TDD is expected.** Write the failing test first, watch it fail for the right reason, then
  write the code. Every feature and bug fix comes with tests.

## Code style

- ruff, line length 100 (configured in `pyproject.toml`); `ruff format` is the formatter.
- mypy must pass on `src`.
- Code, comments, docstrings, docs and commit messages are in English.
- Small, focused PRs: one change per PR, with its tests.

## How to add a tool

1. Create or extend a module in `src/youtube_super_mcp/tools/` (for example `video.py`,
   `library.py`). A module exposes `register(server: MCPServer, deps: Deps)` and declares each tool
   inside it with `@server.tool(name="...", description=...)`.
2. If it is a new module, import it in `src/youtube_super_mcp/server.py` and add it to the
   `TOOL_MODULES` tuple. `create_server` calls `module.register(server, deps)` for each one.
3. Keep the tool thin. Put logic in `services/` or `core/`, and network access in `sources/`.
4. Fail with `YTSMError(code, message, hint, retryable=...)` using a code from `ErrorCode` in
   `src/youtube_super_mcp/errors.py`. Raise `YTSMError`, not a bare exception: it subclasses the SDK's
   `ToolError`, so the client sees the code, message and hint. Any other exception reaches the
   client only as "Error executing tool". If you need a new code, add it to `ErrorCode`.
5. YouTube Data API v3 calls go through `get_json` in
   `src/youtube_super_mcp/sources/data_api.py`. It sends the key in a header, records quota in the
   ledger, retries, and maps Google errors to `YTSMError`. Do not build your own request.
6. Write tests in `tests/unit/` (a `test_<area>_tool.py` file, calling the tool through
   `mcp.Client` against `create_server(build_deps(Settings(...)))`, as `tests/unit/test_media_urls.py`
   does).

## How to add a prompt and a skill

- The prompt template is a Markdown file in `src/youtube_super_mcp/prompts/` (for example
  `summary.md`), registered in `src/youtube_super_mcp/prompts/__init__.py`.
- The skill is `skills/yt-<name>/SKILL.md`.
- A skill and its prompt must mention the same tools. `tests/unit/test_skills.py` checks this
  (together with `tests/unit/test_prompts.py`). Add your pair to the lists at the top of
  `test_skills.py`.

## Project rules (not negotiable)

- **Official APIs first.** Use the YouTube Data API v3 and the YouTube Analytics API. Users bring
  their own API key and OAuth client.
- **Media download is off by default.** It stays behind `ALLOW_MEDIA_DOWNLOAD=true` and an explicit
  rights confirmation, and is only for content the user has the rights to.
- **No DRM or access-restriction bypass.** No forcing private, age-restricted, members-only or
  paid content. No cookies or logins passed to downloaders.
- **No automatic posting or bulk replies.** Every action that writes to YouTube needs explicit
  user confirmation (and `ALLOW_YOUTUBE_WRITE=true`).
- **The server never calls an LLM.** It returns data; the client model does the reasoning.
- **Do not copy competitors' code.** Take ideas, write your own. If you must include code, follow
  its license and give attribution.
- Output is for personal use and analysis. This is not a tool for republishing transcripts.

## Releasing

For maintainers.

1. Bump the version in `pyproject.toml`, `src/youtube_super_mcp/__init__.py`,
   `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` and `server.json` (both version
   fields), then run `uv lock`. A test checks that they all match, and CI fails on an old lock
   file.
2. Fill in `CHANGELOG.md`.
3. Tag `vX.Y.Z` and push the tag.
4. The release workflow builds the package and waits for approval in the `pypi` environment. After
   approval it publishes to PyPI with Trusted Publishing, then publishes `server.json` to the MCP
   Registry.
