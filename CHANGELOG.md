# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- README: a shorter page that starts with a real answer and the install steps. The long reference
  sections moved to `docs/install.md`, `docs/tools.md`, `docs/configuration.md` and
  `docs/limits.md`. The demo GIF no longer shows the idle wait.

## [0.2.0] - 2026-12-23

### Breaking changes

- The skills now have English names. The old names are gone; there are no aliases. `yt-seo` and
  `yt-shorts` keep their names.

  | Old name | New name |
  |---|---|
  | `/yt-ozet` | `/yt-summary` |
  | `/yt-cevir` | `/yt-translate` |
  | `/yt-sor` | `/yt-ask` |
  | `/yt-notlar` | `/yt-notes` |
  | `/yt-yorumlar` | `/yt-comments` |
  | `/yt-tarif` | `/yt-recipe` |
  | `/yt-adimlar` | `/yt-steps` |
  | `/yt-kod` | `/yt-code` |
  | `/yt-urunler` | `/yt-products` |
  | `/yt-sponsor` | `/yt-sponsors` |
  | `/yt-kapak` | `/yt-thumbnail` |

  MCP tool names, MCP prompt names and all tool parameters are unchanged. The skills still answer
  in the language you write in.

### Changed

- `/yt-summary` and the `summary` prompt make far fewer tool calls: they read the timestamped
  transcript once, page by page, and build the `&t=` links from its lines, instead of calling
  `search_transcript` for every key point. The search is now only a fallback for an unclear time.
  Measured on one 22-minute video: 18 tool calls before, 3 after.
- The same change in the other workflows that link many moments: `/yt-notes`, `/yt-recipe`,
  `/yt-steps`, `/yt-code`, `/yt-products`, `/yt-sponsors`, `/yt-seo`, `/yt-thumbnail` and their
  prompts. `/yt-sponsors` no longer runs one search per cue phrase.
- The descriptions of `get_transcript` and `get_chunks` say which one to pick when you cite many
  moments.
- README (EN/TR): a copy-paste guide by audience ("What can you do with it?") and a list of my
  mistakes and their fixes ("What I got wrong and how I fixed it"). The demo GIF is in English.
- A performance report, 0.2.0 against 0.1.2, with raw data and the scripts to repeat it:
  `docs/performance-report.md`.

### Fixed

- Plugin install: a relative file path, such as the `<video_id>.<language>.srt` that
  `/yt-translate` asks for, was resolved inside the plugin's own folder. It now resolves in the
  folder where you started Claude Code. The plugin starts the server with `uv run --project`
  instead of `uv run --directory`.

## [0.1.2] - 2026-12-21

### Added

- MCP tool annotations on all 21 tools (`readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint`). `post_comment_reply` and the tools that write local files or state are not
  marked read-only.
- Security: Dependabot version updates (`uv`, GitHub Actions), CodeQL code scanning (Python and
  workflows), and private vulnerability reporting (see `SECURITY.md`).
- `glama.json` naming the maintainer for the Glama listing.

### Changed

- Every tool parameter now has a description with its default and valid range.
- Tool descriptions say when to use `get_transcript` or `get_chunks`, `search_transcript` or
  `search_library`, and when to call `server_status`.
- README (EN/TR): new presentation with a table of contents, alert boxes, collapsible reference
  sections and an architecture diagram. The content is unchanged.

No tool, parameter or output schema changed; existing clients keep working.

## [0.1.1] - 2026-12-21

### Added

- Published on PyPI: `uvx youtube-super-mcp`.
- `server.json` for the official MCP Registry (`io.github.yasinkocakdev/youtube-super-mcp`).
- Release workflow that publishes with PyPI Trusted Publishing (no stored token) and then to the
  MCP Registry.

### Changed

- Install instructions use the PyPI package.
- README links are absolute so they work on PyPI.
- README has a Glama listing section.

## [0.1.0] - 2026-12-21

First public release.

### Added

- 21 MCP tools:
  - Status and video: `server_status`, `get_video_info`, `get_trending`, `track_stats`
  - Transcripts: `list_transcript_languages`, `get_transcript`, `search_transcript`, `get_chunks`,
    `get_moment_signals`, `export_subtitles`
  - Channel and library: `get_channel_info`, `list_videos`, `index_videos`, `search_library`
  - Comments and your channel: `get_comments`, `my_channel_analytics`, `post_comment_reply`
  - Local media: `transcribe_local`, `extract_frames`, `cut_clips`, and `download_media`
    (disabled unless `ALLOW_MEDIA_DOWNLOAD=true`)
- 13 MCP prompts: `summary`, `translate`, `ask`, `notes`, `comment_insights`, `recipe_card`,
  `tutorial_steps`, `code_extraction`, `product_list`, `sponsor_segments`, `seo_pack`,
  `thumbnail_brief`, `shorts_plan`.
- 13 skills: `yt-ozet`, `yt-cevir`, `yt-sor`, `yt-notlar`, `yt-yorumlar`, `yt-tarif`,
  `yt-adimlar`, `yt-kod`, `yt-urunler`, `yt-sponsor`, `yt-seo`, `yt-kapak`, `yt-shorts`.
- SQLite cache with numbered migrations.
- Quota ledger for YouTube Data API units.
- Rate limiter and circuit breaker for YouTube requests.
- OAuth CLI: `youtube-super-mcp auth login [--write]`, `auth status`, `auth logout`.
- Claude Code plugin manifest and marketplace entry.
- `get_transcript` also accepts `url` as an alias of `video` (giving both for different videos,
  or neither, returns `INVALID_ARGUMENT`; the schema therefore does not mark `video` required).
- The plugin starts the server with `uv run --no-dev --frozen`: a first start installs only runtime
  dependencies and uses the lock file as is.
- `/yt-ozet` and the `summary` prompt link each key point to the second it is said
  (`search_transcript`), also for short videos without chapters.
- README in English and Turkish with a demo GIF: install routes (plugin, `claude mcp add`, Claude
  Desktop, uvx), setting `YOUTUBE_API_KEY` per route, OAuth, legal rules and honest limits.
- Continuous integration.

### Known limitations

- The translation target list from `list_transcript_languages` is partial
  (`translation_targets_partial`): it can report far fewer targets than YouTube offers.
- Chapters need a YouTube Data API key; without one, chapter-aware tools cannot use them.
- No speaker labels (no diarization).
- The `faster-whisper` and `rapidocr` paths have not been run on a real Linux machine.
- `rapidocr` is not available on Python 3.13 or newer outside macOS, so OCR returns
  `DEPENDENCY_MISSING` there.
- Subtitle burn-in in `cut_clips` needs an ffmpeg build with libass.
- Data API and OAuth tools have not been tested against live YouTube yet.
- YouTube may IP-block heavy request volume; this is outside the server's control.

[Unreleased]: https://github.com/yasinkocakdev/youtube-super-mcp/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/yasinkocakdev/youtube-super-mcp/compare/v0.1.2...v0.2.0
[0.1.2]: https://github.com/yasinkocakdev/youtube-super-mcp/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/yasinkocakdev/youtube-super-mcp/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/yasinkocakdev/youtube-super-mcp/releases/tag/v0.1.0
