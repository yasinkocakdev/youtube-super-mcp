# Phase 6 release verification (G4)

Date: 2026-12-21. Tested commit: 5f04925 (main; only HATIRLA.md differs from 0e841bf). No request was made to YouTube.

Resolution after this report: B1 fixed (sdist now ships only src, tests, READMEs, LICENSE, CHANGELOG, pyproject and uv.lock), B3 placeholder replaced with the real repository URL, B4 README note updated. The internal working files listed below (HATIRLA.md, PROMPT.md, CLAUDE.md, .claude/agents, docs/research/raw) were removed from the published tree.

## Results

| # | Check | Expected | Actual | Result |
|---|---|---|---|---|
| 1 | `bash scripts/check.sh` | exit 0 | ruff "All checks passed!", "184 files already formatted", mypy "no issues found in 58 source files", `969 passed, 86 deselected in 9.25s`, EXIT=0 | pass |
| 2a | Linux CI replica, Python 3.12 (docker, `git archive HEAD` tree, uv image bookworm-slim) | all steps green | `uv lock --check`, `uv sync --locked`, ruff, ruff format, mypy OK; `969 passed, 86 deselected in 16.84s` | pass |
| 2b | Same, Python 3.13 | all steps green | same; `969 passed, 86 deselected in 16.15s` | pass |
| 2c | Test failing only on Linux | none | none (969 passed on both, same count as macOS) | pass |
| 3a | `uv build` | sdist + wheel | youtube_super_mcp-0.1.0.tar.gz and -py3-none-any.whl built | pass |
| 3b | Wheel has prompts/*.md and migrations | 13 md, 5 sql | 13 prompt .md files (ask ... translate, tutorial_steps), 0001..0005 *.sql present | pass |
| 3c | Wheel has no secrets/.env/cache/tests/HATIRLA.md | none | none (grep of `unzip -l` for env/cache/test/HATIRLA/.db/key/secret: only `cache/` package source files, which are code). Wheel = package code + dist-info + LICENSE only | pass |
| 3d | sdist content | (not specified) | sdist includes tests/ (75 files), HATIRLA.md, PROMPT.md, CLAUDE.md, .claude/agents, docs/research/raw, .mcp.json | see bug B1 |
| 4a | `uvx --from <wheel> youtube-super-mcp --help` | usage text | usage text printed, exit 0 | pass |
| 4b | `uvx --from git+file://$HOME/Desktop/youtube-super-mcp ... --help` | works | built `youtube-super-mcp @ git+file:///Users/.../youtube-super-mcp@5f04925...`, usage printed | pass |
| 4c | MCP stdio handshake via uvx(wheel), `YTSM_CACHE_DIR`=scratch | initialize, 21 tools, 13 prompts, `server_status` ok | `server: youtube-super-mcp 0.1.0 proto 2025-11-25`; `tools: 21`; `prompts: 13`; `server_status` is_error False, api_key_present false, quota general 0/10000, cache path in scratch | pass |
| 5 | `uvx --from "youtube-super-mcp[download] @ git+file://..."` | uv accepts syntax | accepted, `--help` printed. Note: `[asr,vision]` form from README not run (heavy: mlx-whisper, ocrmac); same PEP 508 syntax | pass (download extra) |
| 6a | `claude plugin validate .` | pass | "Validation passed with warnings", exit 0. 1 warning: `root: CLAUDE.md at the plugin root is not loaded as project context...`. Provides 1 mcpServer + 13 skills | pass (warning) |
| 6b | `claude plugin validate . --profile directory` | pass | "Validation passed with warnings", exit 0. 3 directory warnings: ICON_MISSING, homepage and repository `https://github.com/<OWNER>/...` rejected (LISTING_URL_SCHEME, placeholder) | pass (warnings) |
| 6c | `claude plugin marketplace add ~/Desktop/youtube-super-mcp` | add, list, remove | "Successfully added marketplace: youtube-super-mcp (declared in user settings)"; `claude plugin list --available --json` showed `youtube-super-mcp` 0.1.0 from marketplace `youtube-super-mcp`; removed with "Successfully removed marketplace"; marketplace list identical to before (diff empty). Plugin was NOT installed | pass |
| 7a | README.md vs README.tr.md | same structure | 16 headings 1:1; tables 58 rows each; 21 tool rows, 13 skills/13 prompts, 10 env vars identical in both; only differences: localized placeholders (`<lang>`/`<dil>`, `<video> <question>`/`<soru>`, `<user config dir>`) and decimal separators (1.127 vs 1,127; 10,000 vs 10.000) | pass |
| 7b | README tool/env/skill names vs code | match | 21 tools = server tool list; 13 skills dirs = 13 README rows; env names in README = names in `config.py` and `.env.example` | pass |
| 7c | Relative links + anchors in README.md, README.tr.md, CONTRIBUTING.md, SECURITY.md, CHANGELOG.md | all exist | all OK, incl. `#legal-and-ethics`, `#hukuk-ve-etik`; CONTRIBUTING/SECURITY/CHANGELOG have no broken relative links (CHANGELOG has 2 external links only) | pass |
| 8 | Secret scan (tree + history) | no real secrets | no real secrets; fake test fixtures only (see below) | pass |

### README command audit

| Block | Status |
|---|---|
| `/plugin marketplace add <OWNER>/youtube-super-mcp`, `/plugin install ...` | not runnable here (needs `<OWNER>` on GitHub). Local equivalent `claude plugin marketplace add <path>` run OK (6c); install not run (would change user config) |
| `/yt-ozet https://www.youtube.com/watch?v=VIDEO_ID` | not runnable here (needs plugin install + YouTube) |
| `claude mcp add ... -- uvx --from git+https://github.com/<OWNER>/...` | not runnable (needs `<OWNER>`; would change user config). Local git+file equivalent run OK (4b) |
| Claude Desktop JSON config | not run (config snippet); the underlying `uvx --from git+... youtube-super-mcp` equivalent run OK via MCP handshake (4c, wheel source) |
| `uvx --from "youtube-super-mcp[asr,vision] @ git+https://..."` | not runnable (needs `<OWNER>`); `[download]` variant run OK (5); asr/vision not run |
| From source: `git clone`, `cd`, `uv sync`, `bash scripts/check.sh` | clone not run (needs `<OWNER>`); `uv sync --locked` + `scripts/check.sh` run OK (1, 2) |
| Example JSON (transcript metadata) and spoken/base text | not commands; data cross-checked to exist at docs/benchmark-data/ours-2026-12-17.json and docs/test-reports/phase4-e2e.md |
| `youtube-super-mcp auth login / login --write / logout` | not run (opens browser / needs OAuth client / network to Google) |
| `youtube-super-mcp auth status` | run OK via `uv run` ("Not logged in. Run: youtube-super-mcp auth login", exit 0) |
| `bash scripts/check.sh` | run OK |
| `uv run pytest` | run OK (as part of check.sh and Docker, 969 passed) |
| `uv run pytest -m live` | not run on purpose (hits YouTube) |

## Bugs and findings

None blocking. All low/medium, repro included.

- B1 (medium, packaging). The sdist ships internal working files. Repro: `uv build --out-dir X; tar tzf X/*.tar.gz | grep -E "HATIRLA|PROMPT|CLAUDE.md|\.claude/agents|docs/research/raw|/tests/"`. Contains HATIRLA.md, PROMPT.md, CLAUDE.md, .claude/agents/*, docs/research/*, docs/test-reports/*, 75 files under tests/, .mcp.json. The wheel is clean, and `uvx --from git+...` does not use the sdist, so this only matters if the project is ever uploaded to PyPI. Fix idea: `[tool.hatch.build.targets.sdist]` include/exclude (not done, per rules).
- B2 (low, plugin). `claude plugin validate` warns that root CLAUDE.md "is not loaded as project context". Harmless, but if CLAUDE.md is an internal file it would be best left out of the first public commit.
- B3 (low, plugin/listing). `plugin.json` `homepage` and `repository` still contain `https://github.com/<OWNER>/youtube-super-mcp`; directory profile rejects them as non-https (placeholder). Replace `<OWNER>` before publishing; also no plugin icon (ICON_MISSING, optional).
- B4 (low, README). README says the extras syntax "is not tested here". `[download] @ git+file://` is now verified accepted by this uv; `[asr,vision]` is still untested. The note could be softened.
- B5 (info, CI replica). In the Docker replica the printed `EXIT=` is the exit of the last command in the `&&` chain (a `| tail`), so pytest failures would have shown only through the printed summary. Summary lines show `969 passed` and no failures for both versions, so the result stands.
- B6 (info, privacy). All 119 commits are authored as `Yasin Koçak <151248307+yasinkocakdev@users.noreply.github.com>` (GitHub noreply address, real name). Not a leak of a private email, but the name and a GitHub numeric ID become public with the history.
- Placeholders `<OWNER>` appear in README.md, README.tr.md and plugin.json and must be replaced before the repo is public.

## Published file list

`git ls-files | cut -d/ -f1 | sort -u` (204 tracked files):

```
.claude  .claude-plugin  .env.example  .github  .gitignore  .mcp.json  CHANGELOG.md  CLAUDE.md
CONTRIBUTING.md  docs  HATIRLA.md  LICENSE  PROMPT.md  pyproject.toml  README.md  README.tr.md
scripts  SECURITY.md  skills  src  tests  uv.lock
```

Internal working files that the lead should ask the user about before the first public commit:
- `HATIRLA.md` (project memory, Turkish), `PROMPT.md` (original mission prompt, Turkish; contains `~/Desktop/youtube-super-mcp` paths), `CLAUDE.md` (agent instructions; also triggers validator warning B2).
- `.claude/agents/*.md` (4 sub-agent definitions; contain `~/Desktop/youtube-super-mcp` paths).
- `docs/research/` (benchmark-raw.md, competitors.md, feature-matrix.md, gaps.md, raw/A-core.md, B-data.md, C-creator.md), and `docs/test-reports/` (phase3/4/6 reports). README links only to docs/benchmark.md, docs/architecture.md and cites docs/benchmark-data/ and docs/test-reports/phase4-e2e.md as sources, so keep those.
- Needed for the product: `src`, `skills`, `.claude-plugin`, `.mcp.json`, `pyproject.toml`, `uv.lock`, `LICENSE`, `README*`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `.env.example`, `.github`, `.gitignore`, `scripts`, `tests`.
- Ignored and untracked (not published): `.venv`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`, `__pycache__`.

## Secret scan

Scope: `git ls-files` (204 files) and `git log -p --all`. Patterns: `AIza[0-9A-Za-z_-]{35}`, `ya29\.`, `client_secret`, `-----BEGIN`, `GOCSPX-`, `@icloud.com`, `@gmail.com`, `/Users/`, `yasin` (case-insensitive), `sk-...`, `ghp_...`, any e-mail address.

- Real AIza-format key (35 chars after prefix): 0 hits. `-----BEGIN`: 0. `@icloud.com` / `@gmail.com` / any e-mail address in tree: 0. `/Users/`: 0. `yasin`: 0 hits outside the placeholders listed below. `sk-`/`ghp_`: 0.
- `ya29.` hits (all fake test fixtures): tests/unit/test_analytics.py:17, tests/unit/test_cli.py:8, tests/unit/test_comment_reply.py:17, tests/unit/test_oauth.py:21,230,233,237, tests/unit/test_server_status.py:106.
- `GOCSPX-` hits (fake): tests/unit/test_oauth.py:23 (`GOCSPX-client-secret-value`); tests/live/test_phase4_e2e_live.py:35 is a redaction regex, not a secret.
- `client_secret` hits: variable names in src/youtube_super_mcp/config.py:25,30,89; sources/oauth.py:126,133,232,274,329,334; tests (fake values "secret"/"sec"/"csecret"); .gitignore:7 (`client_secret*.json` ignore rule). No values.
- History (`git log -p --all | grep -E 'AIza|ya29\.|GOCSPX-'`): 26 hits, all in test fixtures (`KEY = "AIzaSyTopSecretKey_0123456789"`, `SECRET = "AIzaSySuperSecretKeyValue123"`, the `ya29.*` and `GOCSPX-client-secret-value` fixtures above, and the live-test regex). None has the length of a real key (25 or 27 chars total after prefix less than 35) and none looks real. No `.env` or token file was ever matched.
- Local path references: `~/Desktop/youtube-super-mcp` (tilde, not absolute `/Users/...`) in .claude/agents/*.md (doc-writer:7, implementer:7, researcher:8, tester:7) and PROMPT.md:8,9,10,19,206. Not secrets.
- `.env.example` has empty variable names only (fine).
- Author identity: noreply GitHub address with real name (B6).
