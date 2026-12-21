# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `get_transcript` accepts `url` as an alias of `video`. Giving both is fine when they name the
  same video; different videos, or neither, return `INVALID_ARGUMENT`. Because of the alias, the
  input schema no longer lists `video` as required; the server enforces it.

### Changed

- The plugin starts the server with `uv run --no-dev --frozen`, so a first start installs only
  runtime dependencies (39 instead of 52 packages) and uses the lock file as is.
- `/yt-ozet` and the `summary` prompt place each key point with `search_transcript` links, so
  short videos without chapters no longer get the same timestamp on every point.
- The OAuth "not configured" hint links to the README instead of `.env.example`, which uvx and
  plugin installs do not have.

### Documentation

- README: prerequisites (uv, git) first, terminal equivalents of the `/plugin` commands, first-start
  note and `/mcp` check, tool names as Claude Code shows them, how to set `YOUTUBE_API_KEY` for each
  install route, Claude Desktop config paths, running `auth` without a source checkout, and a
  glossary of the Turkish skill names.

## [0.1.0] - unreleased

Release date not set yet.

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
