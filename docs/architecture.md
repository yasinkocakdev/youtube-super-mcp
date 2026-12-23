# Architecture

Status: **accepted, Phase 2** (2026-12-16). Implementation language: **Python** (decided by the maintainer, section 1). The unofficial timedtext transcript source (principle 2) was approved by the maintainer.

This is the design record from Phase 2. For the tools and commands as they are now, see [Tools and commands](tools.md).

## 0. Principles

1. **The server never calls an LLM.** It returns clean, timestamped, chunked data. Summaries, translation, Q&A, theme grouping, SEO ideas and extraction are done by the user's own Claude through MCP **prompts** (Claude Desktop and other clients) and Claude Code **skills/slash commands**. No extra LLM bill.
2. **Official APIs first.** Metadata, comments, playlists, channels, search, trending: YouTube Data API v3. Own-channel analytics: YouTube Analytics API (OAuth).
   *Exception, by necessity:* transcripts of videos you do not own are not available from any official API (`captions.download` works only for the owner). For those the server reads the public caption track (the "timedtext" text the YouTube player itself loads): text only, no audio/video download, nothing private, age-restricted or paid is forced. This is documented as unofficial and may break.
3. **Local and free by default.** No account, no hosted backend. An API key is optional (without it, transcripts and basic oEmbed metadata still work).
4. **Safe by default.** Media download off (`ALLOW_MEDIA_DOWNLOAD=false`). Anything that writes to YouTube is off (`ALLOW_YOUTUBE_WRITE=false`) and, when on, needs a two-step confirmation per call. No bulk or automatic replies.
5. **Provenance on every transcript:** source, caption kind (`manual` / `auto` / `asr-local`), language, translated-from. Never silently mix kinds.
6. **Honest errors.** Every error has a code, a plain message, a hint telling the user what to do, and a `retryable` flag.
7. **Small tool surface.** Budget of about 25 tools; related variants are parameters, not new tools. Templates are prompts, not tools.

## 1. Language decision: Python

| | Python (official `mcp` SDK v2) | TypeScript (official SDK v2) | C# (official `ModelContextProtocol` v2) |
|---|---|---|---|
| MCP SDK maturity | v2.3.0 stable (2026-10-02), tools/prompts/resources, stdio + Streamable HTTP. `MCPServer` replaces the 1.x `FastMCP` API | v2.5.0 stable (2026-12-08) | v2.4.1 stable (2026-12-04), Apache-2.0, hosting/DI integration |
| Transcript library | `youtube-transcript-api` 1.2.6, MIT, released 2026-12-03, actively maintained, proxy support built in | community libs exist (not evaluated in this research) | NuGet: only stale forks (`*.YoutubeTranscriptApi` 0.4.2, 2023–2024) or tools built on YoutubeExplode / yt-dlp; we would write and maintain the timedtext client ourselves |
| Media / ASR / vision (Phase 4) | `yt-dlp`, `faster-whisper`, `mlx-whisper` (Apple Silicon), PySceneDetect, OCR bindings: all native Python | `yt-dlp` via subprocess; Whisper only via native bindings or subprocess | `yt-dlp` via subprocess; whisper.cpp bindings exist (not verified here); no `mlx-whisper` equivalent; realistic path is a Python sidecar |
| Install for end users | `uvx youtube-super-mcp` (one line in Claude config, uv installs Python) | `npx` (Node required) | `dotnet tool` / NuGet (.NET SDK required); self-contained binaries possible but large per platform |
| Testing | pytest, mature HTTP mocking | vitest/jest | xUnit, mature |
| Maintainer fit | maintainer is a C# backend developer: lower fluency | lower fluency | **highest fluency**, best for long-term ownership and learning |
| Contributor pool for a YouTube/ASR tool | largest | large | smallest |

**Recommendation: Python.** Every Phase 4 feature (Whisper fallback, frames/OCR, clipping helpers) lives in the Python ecosystem; the core transcript dependency is maintained and MIT; install is one `uvx` line. C# is a viable choice for the MVP (Phase 3) only, at the cost of writing our own transcript client and adding a Python sidecar later, which means two runtimes to install and test.

**If C# is chosen:** keep the same tool contracts (sections 3–5); implement the timedtext client ourselves with recorded-fixture tests; move Phase 4 media/ASR/OCR into an optional Python helper invoked as a subprocess and documented as an extra.

> ✅ **Decision (2026-12-16):** Python, official `mcp` SDK v2, packaged with uv and run with `uvx`. Base stack: `httpx` (async), `pydantic` v2 models, stdlib `sqlite3`, `platformdirs`; tests with `pytest`, `pytest-asyncio`, `respx`; lint `ruff`, types `mypy`.

## 2. Diagram

```mermaid
flowchart LR
  subgraph Client["User's Claude (Claude Code / Desktop)"]
    SK["Skills & slash commands<br/>/yt-summary /yt-translate /yt-ask /yt-notes ..."]
    PR["MCP prompts<br/>summary, notes, translate, recipe_card, ..."]
    LLM(("Claude does all LLM work"))
    SK --> LLM
    PR --> LLM
  end

  subgraph Server["youtube-super-mcp (local, stdio)"]
    T["Tools layer<br/>(input validation, refs parsing)"]
    C["Core<br/>formats · chunking · search · chapters · comments prep · moments"]
    G["Guards<br/>quota ledger · rate limiter · retry/backoff · circuit breaker<br/>ALLOW_MEDIA_DOWNLOAD · ALLOW_YOUTUBE_WRITE + confirm"]
    DB[("SQLite cache<br/>metadata · tracks · transcripts + FTS5<br/>comments · stats snapshots · quota ledger")]
    M["Local media (opt-in / local files)<br/>Whisper · frames+OCR · ffmpeg clips"]
    T --> C --> G
    C <--> DB
    T --> M
  end

  subgraph YouTube
    DAPI["Data API v3<br/>(API key)"]
    AAPI["Analytics API<br/>(OAuth, own channel)"]
    TT["Public caption track<br/>(timedtext, text only)"]
    OE["oEmbed<br/>(no key)"]
  end

  LLM <-- "MCP (tools, prompts)" --> T
  G --> DAPI
  G --> AAPI
  G --> TT
  G --> OE
```

## 3. Shared types

- **VideoRef** (input string): accepts `https://www.youtube.com/watch?v=ID`, `youtu.be/ID`, `/shorts/ID`, `/live/ID`, `/embed/ID`, `m.youtube.com`, `music.youtube.com`, extra query params (`&t=`, `&list=`, `si=`), and a bare 11-char ID. Invalid input returns `INVALID_VIDEO_REF` with the accepted forms in the hint.
- **Segment**: `{ id: int, start: float, end: float, text: str }` (`id` is stable per transcript; used for translation round-trips).
- **TranscriptMeta**: `{ video_id, language, language_name, kind: "manual"|"auto"|"asr-local", is_translation, translated_from?, source: "youtube-timedtext"|"youtube-captions-api"|"whisper", fetched_at }`.
- **Link**: `https://www.youtube.com/watch?v=ID&t=SECONDSs` (integer seconds).
- **Error**: `{ code, message, hint, retryable }`. Codes: `INVALID_VIDEO_REF`, `VIDEO_UNAVAILABLE`, `NO_TRANSCRIPT`, `LANGUAGE_NOT_AVAILABLE`, `IP_BLOCKED`, `TRANSLATION_UNAVAILABLE`, `INVALID_ARGUMENT` (arguments well-formed but inconsistent, e.g. subtitle ids not covering the segments), `NOT_FOUND` (channel or playlist does not exist), `COMMENTS_DISABLED`, `QUOTA_EXCEEDED`, `API_KEY_MISSING`, `OAUTH_REQUIRED`, `DOWNLOAD_DISABLED`, `WRITE_DISABLED`, `CONFIRMATION_REQUIRED`, `FILE_NOT_FOUND`, `DEPENDENCY_MISSING`, `UPSTREAM_ERROR`.
- **Pagination**: large outputs return `next_cursor`; default output cap about 20k characters per call so a 1-hour transcript never floods context.

## 4. Tools (budget ≈ 25)

### Phase 3 — MVP
| Tool | Input | Output | Source / cost |
|---|---|---|---|
| `get_video_info` | `video` | title, description, channel {id,title}, published_at, duration_s, views, likes, comments, tags, category, default/audio language, thumbnails, **chapters** [{start,end,title}] (parsed from description), `is_short` | Data API `videos.list` (1 unit); without key: oEmbed (title, channel, thumbnail) + `API_KEY_MISSING` hint in `warnings` |
| `list_transcript_languages` | `video` | tracks [{language, name, kind, translatable}], translation_targets [codes] | timedtext track list (no quota) |
| `get_transcript` | `video`, `languages` (ordered list, default `["en"]` + video default), `prefer` = `manual`\|`auto`\|`any` (default `manual`, falls back to auto), `translate_to?`, `format` = `text`\|`segments`\|`srt`\|`vtt` (default `text`), `timestamps` (bool, for `text`), `start_s?`, `end_s?`, `cursor?` | `meta: TranscriptMeta`, `content`, `next_cursor?` | timedtext; cached |
| `search_transcript` | `video`, `query`, `mode` = `keyword`\|`fuzzy` (default `fuzzy`: case/diacritic-insensitive, stemming-light, typo-tolerant), `context` (segments around hit, default 1), `limit` (default 20) | hits [{start, text, context, link}] | cached transcript |
| `get_chunks` | `video`, `strategy` = `chapters`\|`tokens`\|`auto` (default `auto`: chapters if present else tokens), `max_tokens` (default 2000), `overlap_s` (default 0), `languages`, `prefer` | chunks [{index, start, end, title?, text, link}], `meta` | cached transcript + chapters |
| `server_status` | – | config summary (key present? OAuth? flags), quota used/remaining per bucket and reset time (PT), cache size, versions | local |

### Phase 4
| Tool | Purpose | Notes |
|---|---|---|
| `export_subtitles` | Write SRT/VTT for a transcript, optionally with Claude-provided translations `[{id, text}]` keyed by segment id, timestamps preserved | output to a user path; validates every id is covered |
| `transcribe_local` | Whisper ASR on a local audio/video file (`mlx-whisper` on Apple Silicon, else `faster-whisper`) | returns the same Segment/TranscriptMeta with `kind=asr-local` |
| `download_media` | Audio (or video) download for content the user has rights to | refuses with `DOWNLOAD_DISABLED` unless `ALLOW_MEDIA_DOWNLOAD=true` |
| `list_videos` | `source` = `playlist`\|`channel`\|`search`, filters, `limit` | `playlistItems.list` / channel uploads playlist (1 unit/page); `search` uses the 100/day bucket |
| `get_channel_info` | Channel by URL, `@handle` or ID | `channels.list` (1 unit) |
| `index_videos` | Fetch + cache transcripts for many videos (playlist/channel/list) into the FTS5 index | throttled; resumable |
| `search_library` | Full-text search across all indexed transcripts | local FTS5; returns `&t=` links |
| `get_comments` | `mode` = `top`\|`recent`\|`questions` (heuristic question filter), `include_replies`, `limit` | `commentThreads.list` (1 unit/page); de-duplicated, author names kept only as display names |
| `post_comment_reply` | Post one reply **after confirmation** | requires OAuth + `ALLOW_YOUTUBE_WRITE=true`; first call returns a preview + `confirmation_id`, second call must echo it; 50 units |
| `extract_frames` | Scene-change or interval frames from a local file, optional OCR, `max_frames` | returns image paths + small thumbnails + OCR text with timestamps |
| `get_moment_signals` | Signals for "best moments": chapter boundaries, speech density, question/hook phrases | Claude picks moments; server does not judge |
| `cut_clips` | ffmpeg cuts on a **local file** from `[{start,end,label}]`, optional vertical crop and burned captions | never on remote URLs |
| `get_trending` | `videos.list chart=mostPopular` by region/category | 1 unit |
| `track_stats` | `mode` = `snapshot`\|`history`: store and read public view/like/comment counts over time | local snapshots; 1 unit per 50 videos |
| `my_channel_analytics` | YouTube Analytics `reports.query` for the user's own channel | OAuth |

Total: 6 (MVP) + 15 = 21 tools.

### Prompts (MCP) and skills (Claude Code)
MVP: `summary` (`/yt-summary`: timestamped key points + per-chapter summary, times read from the `get_transcript` lines), `translate` (`/yt-translate <lang>`), `ask` (`/yt-ask <question>`: answer with `&t=` citations, uses `search_transcript`/`get_transcript`), `notes` (`/yt-notes`: study notes).
Phase 4: `recipe_card`, `tutorial_steps`, `code_extraction`, `product_list`, `sponsor_segments`, `comment_insights` (themes, sentiment, FAQ, reply drafts, never sent), `seo_pack` (title/description/tags), `thumbnail_brief`, `shorts_plan`.
Each skill states which tools to call, the output shape, and to cite timestamps as links.

## 5. Cache (SQLite)

Location: platform user cache dir (override `YTSM_CACHE_DIR`). WAL mode. Schema versioned with simple numbered migrations.

| Table | Key | TTL |
|---|---|---|
| `videos` | video_id | 6 h (counts change); chapters/description reused |
| `caption_tracks` | video_id | 24 h |
| `transcripts` | (video_id, language, kind, translated_from) | 30 days (rarely changes); `refresh=true` bypasses |
| `transcript_fts` (FTS5) | rowid → (video_id, language, segment id, start) | follows `transcripts` |
| `comments` | (video_id, mode, page) | 1 h |
| `channels`, `playlists` | id | 24 h |
| `stats_snapshots` | (video_id, taken_at) | kept forever (user data) |
| `quota_ledger` | (day_pt, bucket) | kept 30 days |

Rule: a cache hit never costs quota or network. Every tool response includes `cached: true/false` and `fetched_at`.

## 6. Quota, rate limits, retries

- Costs come from one table (verified 2026-12-16 at developers.google.com/youtube/v3/determine_quota_cost): `videos.list`, `channels.list`, `playlistItems.list`, `playlists.list`, `commentThreads.list`, `comments.list`, `videoCategories.list`, `i18nLanguages.list` = 1; `captions.list` = 50; `captions.download` = 200; `commentThreads.insert` / `comments.insert` = 50; **`search.list` and `videos.insert` have their own buckets: 100 calls/day each, 1 unit per call**. General bucket: 10,000 units/day. Every request, even an invalid one, costs at least 1. Reset at midnight Pacific Time.
- Ledger: before each call, check the bucket; if it would exceed the configured budget (default 100%, user can lower via `YTSM_QUOTA_BUDGET`), fail fast with `QUOTA_EXCEEDED` and the reset time. Record after each call. Google's own `quotaExceeded` 403 also maps to `QUOTA_EXCEEDED`.
- Retries: exponential backoff with jitter on timeouts, 429 and 5xx; max 3 attempts; never retry 4xx validation errors.
- Timedtext: per-host rate limiter (default 1 request/s) and a circuit breaker: on an IP-block response, stop calling for 10 minutes and return `IP_BLOCKED` with hints (wait; use cache; optional `YTSM_PROXY_URL`). No proxy is used unless the user sets one. YouTube answers caption translation requests (`translate_to`) with 429 even when plain fetches work; that is reported as `TRANSLATION_UNAVAILABLE` (not retryable) and does not trip the breaker or get cached.
- Batch tools (`index_videos`) are throttled and resumable; they report progress and partial results.

## 7. Repository layout

```
youtube-super-mcp/
├─ .claude-plugin/            plugin.json, marketplace.json   (Claude Code plugin manifest)
├─ .mcp.json                  starts the server via `uv run`
├─ skills/                    yt-summary/ yt-translate/ yt-ask/ yt-notes/ ... (SKILL.md each)
├─ src/youtube_super_mcp/
│  ├─ server.py               MCP wiring: registers tools + prompts
│  ├─ config.py               env vars, flags, paths
│  ├─ deps.py                 shared dependencies of the tools
│  ├─ errors.py               error codes + hints
│  ├─ refs.py                 VideoRef / channel / playlist parsing
│  ├─ models.py               Segment, TranscriptMeta, Chunk, Hit
│  ├─ cache/                  db.py, migrations/
│  ├─ guards/                 quota.py, ratelimit.py, retry.py, permissions.py
│  ├─ sources/                data_api.py, channels_api.py, comments_api.py, trending_api.py, timedtext.py, oembed.py, analytics_api.py, oauth.py
│  ├─ services/               caching and quota-aware logic behind the tools
│  ├─ core/                   formats.py, chapters.py, chunking.py, search.py, fts_query.py, subtitles.py, comments.py, moments.py
│  ├─ media/                  download.py, whisper.py, frames.py, ocr.py, clips.py, files.py   (optional extras)
│  ├─ tools/                  video.py, transcript.py, search.py, subtitles.py, library.py, comments.py, media.py, analytics.py, status.py
│  └─ prompts/                *.md prompt templates
├─ tests/
│  ├─ unit/                   pure logic + mocked HTTP (default run)
│  ├─ fixtures/               small synthetic / excerpted responses (no full third-party transcripts committed)
│  └─ live/                   marked `live`, hit real YouTube with the 3 test videos; skipped by default
├─ docs/                      architecture.md, research/, benchmark.md
├─ pyproject.toml             uv; extras: [asr], [vision], [download]
└─ .env.example
```

Optional dependencies are extras so the base install stays small: `uvx youtube-super-mcp` (core), `uvx --with 'youtube-super-mcp[asr]'` etc. Missing extras give `DEPENDENCY_MISSING` with the exact install command.

## 8. Testing strategy

- TDD per tool. Unit tests use mocked HTTP and small fixtures; they run offline in CI.
- Live tests (`-m live`) use TEST_1/2/3 and run locally; outputs are not committed (we do not redistribute transcripts).
- Fixtures for the `manual` caption path are synthetic until a test video with manual captions is provided.
- Lint: ruff; types: mypy (strict on `core/`, `guards/`, `refs.py`).

## 9. Phase 3 and 4 task plan

The phase 3 and 4 task plan (agents, waves, dependencies) was kept in the maintainers' working notes, which are not published.
