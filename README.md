<!-- mcp-name: io.github.yasinkocakdev/youtube-super-mcp -->

<div align="center">

# youtube-super-mcp

[![CI](https://github.com/yasinkocakdev/youtube-super-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/yasinkocakdev/youtube-super-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/yasinkocakdev/youtube-super-mcp)](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/LICENSE)
[![Release](https://img.shields.io/github/v/release/yasinkocakdev/youtube-super-mcp)](https://github.com/yasinkocakdev/youtube-super-mcp/releases)
[![PyPI](https://img.shields.io/pypi/v/youtube-super-mcp)](https://pypi.org/project/youtube-super-mcp/)

Give Claude any captioned YouTube video as a timestamped, searchable, cached transcript.\
Summaries, translation, Q&A and notes run in your own Claude through 13 skills; the server never calls an LLM.\
Local, free and MIT licensed: no account, and no API key needed for transcripts.

![Demo: install the plugin, then /yt-summary writes a summary of a YouTube video](https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/demo.gif)

<sub>Demo: plugin install, then a summary with <code>/yt-summary</code> (Claude's markdown answer is rendered with <code>glow</code>; the wait for Claude is cut). Video: <a href="https://www.youtube.com/watch?v=zCRKvDyyHmI">"Explaining the Circular Economy and How Society Can Re-think Progress"</a> by Ellen MacArthur Foundation, CC BY.</sub>

[Türkçe](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/README.tr.md)

</div>

## Contents

- [Quick start (Claude Code plugin)](#quick-start-claude-code-plugin)
- [What can you do with it?](#what-can-you-do-with-it)
- [Example](#example)
- [Architecture](#architecture)
- [Tools (21)](#tools-21)
- [Skills and slash commands](#skills-and-slash-commands)
- [Configuration](#configuration)
- [YouTube Data API key](#youtube-data-api-key)
- [Your own channel (OAuth)](#your-own-channel-oauth)
- [Videos without captions](#videos-without-captions)
- [Rate limits and request budget](#rate-limits-and-request-budget)
- [Legal and ethics](#legal-and-ethics)
- [What I got wrong and how I fixed it](#what-i-got-wrong-and-how-i-fixed-it)
- [Honest limits](#honest-limits)
- [Glama listing](#glama-listing)
- [Development](#development)
- [License](#license)

What makes it different:

- **Local and free.** It runs on your machine. No account, no hosted service, no LLM cost. Transcripts need no API key.
- **Every transcript is labeled.** Each result says where the text came from: `manual`, `auto`, `asr-local` or a translation (`kind`, `is_translation`, `source`).
- **Structure on top of the text.** Segment ids, pages, `&t=` links, search and chunking. In our benchmark (2026-12-17, 3 test videos) the transcript text was identical to the free `youtube-transcript-api` CLI (1704/1704, 385/385, 24/24 segments), and all 159 checked `&t=` links pointed to the right second.
- **Fast once cached.** A cached transcript page takes 3-9 ms. A cold fetch took about 1.1-1.3 s.
- **Turkish-aware search.** Diacritic folding found 10/10 test queries typed without diacritics.
- **Local speech recognition.** Whisper on your machine, 100 languages, 30-140x realtime on Apple Silicon (measured with mlx-whisper).

Numbers come from [docs/benchmark.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/benchmark.md). 
> [!NOTE]
> Sample sizes are small; treat them as orders of magnitude.

**0.2.0 against 0.1.2:** one summary of a 19-minute video, median of 3 runs.

| | 0.1.2 | 0.2.0 |
|---|---|---|
| Time | 23.0 s | 17.6 s |
| Tool calls | 13 | 3 |
| Input tokens, not cached | 21,675 | 16,787 |
| Output tokens | 3,506 | 2,584 |
| API-equivalent cost (not an extra bill on a Claude plan) | $0.130 | $0.102 |

Ranges, accuracy, limits and raw data: [performance report](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/performance-report.md).

## Quick start (Claude Code plugin)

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

### Other install options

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

### Requirements

- Python 3.12 or newer, and [uv](https://docs.astral.sh/uv/).
- `ffmpeg` and `ffprobe`, only for the local media tools (`transcribe_local`, `extract_frames`, `cut_clips`). Burning subtitles into clips needs an ffmpeg built with libass.
- Optional extras: `asr` (Whisper: mlx-whisper on Apple Silicon, faster-whisper elsewhere), `vision` (OCR for `extract_frames`), `download` (yt-dlp).

## What can you do with it?

Never used an MCP tool before? Install the plugin, open Claude Code, copy a line, and replace `<url>` with a YouTube link. 🔑 means you need a free [YouTube API key](#youtube-data-api-key); everything else works without one.

| You are | Type this | You get |
|---|---|---|
| **Student** | `/yt-notes <url>` | Study notes: concepts, definitions, examples and takeaways. |
| | `/yt-ask <url> What is the difference between a stack and a queue?` | An answer from the video only, with links to the moments it comes from. |
| | `/yt-summary <url>` | Key points and a section-by-section summary. |
| **Developer** | `/yt-steps <url>` | A tutorial as prerequisites, tools and numbered steps. |
| | `/yt-code <url>` | Code and commands that are said in the video. Code rebuilt from speech is marked "verify". |
| **Content creator** | `/yt-shorts <url>` | 3-5 ideas for Shorts, with hooks, captions and a cut list. |
| | `/yt-seo <url>` | Titles, a description with chapters, tags and hashtags for your own video. |
| | `/yt-comments <url>` 🔑 | Themes, frequent questions and reply drafts. Nothing is posted. |
| **Researcher** | `Index these videos, then find where they mention inflation: <url> <url>` | Matching moments from all the videos, with links. |
| | `/yt-sponsors <url>` | Sponsor reads and self-promotion, with start and end links. |
| | `List the last 20 videos of @handle` 🔑 | The channel's latest uploads. |
| **Language learner** | `/yt-translate Spanish <url>` | A Spanish subtitle file (SRT) with the original timing. |
| | `/yt-ask <url> Where do they say "by the way"?` | The moments where the phrase is said, so you can listen to it. |

**Language.** Answers come in the language you write in. For another one, add it at the end: `/yt-summary <url> Spanish`.

**Opening timestamp links.** Cmd+click on macOS, Ctrl+click on Windows and Linux. Some terminals use Option/Alt+click. Or just ask Claude: `open 20:40`.

The `/yt-...` commands come with the Claude Code plugin. In other MCP clients, use the [MCP prompts](#skills-and-slash-commands) with the same workflows, or ask in plain words.

## Example

Real output captured while testing, not mocked. Transcript metadata for a 55-second Turkish Shorts video (from `docs/benchmark-data/ours-2026-12-17.json`):

```json
{"video_id": "rnZ_rEMj6ms", "language": "tr", "language_name": "Turkish (auto-generated)",
 "kind": "auto", "is_translation": false, "translated_from": null,
 "source": "youtube-timedtext", "fetched_at": 1797486853}
```

The same run: 24 segments, ids contiguous, no gap over 5 s, first cold fetch 1.127 s, cached first page 3.2 ms.

Local speech recognition of a Turkish test sentence (macOS `say` voice, mlx-whisper `base`, from `docs/test-reports/phase4-e2e.md`):

```text
spoken: Merhaba, bu yerel konuşma tanıma için kısa bir deneme. Bugün hava çok güzel ve güneşli.
base:   Merhaba, bu yer al konuşma tanımayı için kısa bir deneme, bugün hava çok güzel ve güneşli.
```

87 % of the spoken words were found. This is one clean synthetic sentence; real speech will be worse.

## Architecture

The server runs locally over stdio and never calls an LLM: your own Claude does all the language work. It reads from YouTube's public caption track and, with the optional keys, the official APIs, and caches everything in SQLite. See [docs/architecture.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/architecture.md) for details.

```mermaid
flowchart TD
  A["Claude / MCP client"]
  subgraph S["youtube-super-mcp (local)"]
    T["Tools"]
    C["Search, chunks"]
    M["Local media"]
    DB[("SQLite cache")]
    G["Quota, rate limits"]
  end
  subgraph Y["YouTube"]
    TT["Captions"]
    DAPI["Data API"]
    AAPI["Analytics API"]
    OE["oEmbed"]
  end
  A <-->|"stdio"| S
  T --> C
  T --> M
  C <--> DB
  C --> G
  G --> TT
  G --> DAPI
  G --> AAPI
  G --> OE
```

## Tools (21)

<details>
<summary><b>All 21 tools</b></summary>

| Tool | What it does | Needs |
|---|---|---|
| **Transcripts and search** | | |
| `get_transcript` | Timestamped transcript (`text`, `segments`, `srt`, `vtt`), paged, with source label. Optional `translate_to`. | nothing |
| `list_transcript_languages` | Caption tracks of a video, and a partial list of YouTube translation targets (`translation_targets_partial`). | nothing |
| `search_transcript` | Keyword or fuzzy search inside one transcript, with context and `&t=` links. | nothing |
| `get_chunks` | Transcript in chunks by chapters or by token size. Chapters need the API key; without it you get token chunks and a warning. | key for chapters |
| `get_moment_signals` | Measurable signals (speech density, pauses, questions, hooks) to pick clip moments. Claude decides. | key for `chapter_start` |
| `index_videos` | Fetch and cache transcripts of many videos into a local full-text index. | key for `source=playlist/channel` |
| `search_library` | Full-text search across all indexed videos. | nothing |
| **Subtitles** | | |
| `export_subtitles` | Write SRT/VTT, optionally with Claude's translations keyed by segment id; timestamps are kept. | nothing |
| **Channel and library** | | |
| `get_video_info` | Title, channel, stats, tags, chapters. Without a key: title, channel and thumbnail only (oEmbed). | key (optional) |
| `get_channel_info` | Public info of a channel (ID, `@handle` or URL). | `YOUTUBE_API_KEY` |
| `list_videos` | List a playlist, a channel's uploads, or a search (`source=playlist/channel/search`). Search uses a small daily bucket. | `YOUTUBE_API_KEY` |
| **Comments** | | |
| `get_comments` | Comments (`top`, `recent`, `questions`), optional replies. | `YOUTUBE_API_KEY` |
| **Trends and stats** | | |
| `get_trending` | Most popular videos by region and category. | `YOUTUBE_API_KEY` |
| `track_stats` | Save view/like/comment snapshots (`mode=snapshot`) and read the history (`mode=history`, local, no key). | key for `snapshot` |
| **Local media** | | |
| `transcribe_local` | Whisper speech-to-text on a local audio/video file. Never downloads anything. | `[asr]`, ffmpeg |
| `extract_frames` | Key frames from a local video (scene or interval), optional OCR. | ffmpeg; `[vision]` for `ocr=true` |
| `cut_clips` | Cut clips from a local video with ffmpeg, optional 9:16 crop and burned subtitles. | ffmpeg (libass for subtitles) |
| `download_media` | Download audio/video of ONE video you have rights to. Off by default. | `[download]`, `ALLOW_MEDIA_DOWNLOAD=true`, `rights_confirmed=true` |
| **Own channel (OAuth)** | | |
| `my_channel_analytics` | YouTube Analytics for your own channel (`overview`, `daily`, `top_videos`, `traffic_sources`, `countries`, `retention`). Read-only. | OAuth login |
| `post_comment_reply` | Reply to one comment on your own channel. Two steps, with confirmation. | OAuth `--write`, `ALLOW_YOUTUBE_WRITE=true` |
| **Status** | | |
| `server_status` | Config flags (never secrets), quota per bucket, cache size, versions. | nothing |

</details>

A video can be given as a URL (`watch`, `youtu.be`, `shorts`, `live`, `embed`) or a bare 11-character ID.

## Skills and slash commands

The commands summarize and translate a video and answer questions about it; extract study notes, recipes, steps, code, products and sponsor reads; analyze comments; and prepare SEO, thumbnail and Shorts ideas for your own video. They answer in the language you write in.

Upgrading from 0.1.x: the skills had Turkish names before 0.2.0. The [changelog](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/CHANGELOG.md) lists the old and new names.

The plugin ships 13 Claude Code skills. The same 13 workflows exist as MCP prompts (for other MCP clients), with the prompt names below. Skills take a YouTube URL or ID, and most take an optional language.

<details>
<summary><b>13 skills and MCP prompts</b></summary>

| Skill | MCP prompt | What it does |
|---|---|---|
| `/yt-summary` | `summary` | Timestamped key points and a per-chapter summary. |
| `/yt-translate <lang> <video>` | `translate` | Translate the transcript to another language, SRT with original timestamps. |
| `/yt-ask <video> <question>` | `ask` | Answer a question using only the transcript, with timestamp links. |
| `/yt-notes` | `notes` | Structured study notes with timestamps. |
| `/yt-comments` | `comment_insights` | Comment themes, sentiment, frequent questions, reply drafts (never posted). |
| `/yt-recipe` | `recipe_card` | Recipe card: ingredients, steps with links, tips. |
| `/yt-steps` | `tutorial_steps` | Prerequisites, tools and numbered steps from a tutorial. |
| `/yt-code` | `code_extraction` | Code shown or dictated in a programming video. |
| `/yt-products` | `product_list` | Products and brands mentioned, with sponsor signals. |
| `/yt-sponsors` | `sponsor_segments` | Sponsor reads, integrations and self-promotion with start/end links. |
| `/yt-seo` | `seo_pack` | For your own video: titles, description with chapters, tags, hashtags. |
| `/yt-thumbnail` | `thumbnail_brief` | For your own video: three thumbnail concepts tied to real moments. |
| `/yt-shorts` | `shorts_plan` | Plan 3-5 Shorts with hooks, captions and a cut list for `cut_clips`. |

</details>

The output language follows your messages, or the language you pass.

## Configuration

Set these as environment variables or in your MCP client's `env` block. See [.env.example](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/.env.example).

> [!WARNING]
> Never commit real values.

<details>
<summary><b>All configuration variables</b></summary>

| Variable | Default | Meaning |
|---|---|---|
| `YOUTUBE_API_KEY` | empty | YouTube Data API v3 key. Optional. Without it transcripts and oEmbed basics still work. |
| `ALLOW_MEDIA_DOWNLOAD` | `false` | Allow `download_media`. May violate YouTube's Terms of Service. Accepts `true/false`, `1/0`, `yes/no`. |
| `ALLOW_YOUTUBE_WRITE` | `false` | Allow writing to YouTube (comment replies). Each write also needs per-call confirmation. |
| `YTSM_CACHE_DIR` | platform cache dir (macOS: `~/Library/Caches/youtube-super-mcp`) | Where the cache lives. |
| `YTSM_QUOTA_BUDGET` | `100` | Percent (1-100) of the daily API quota this server may use. |
| `YTSM_PROXY_URL` | empty | Optional HTTP(S) proxy for transcript requests. Used only if set. |
| `YTSM_TIMEDTEXT_RPS` | `1.0` | Max transcript requests per second. |
| `YOUTUBE_OAUTH_CLIENT_ID` | empty | OAuth client ID for your own channel (Desktop app type). |
| `YOUTUBE_OAUTH_CLIENT_SECRET` | empty | OAuth client secret. |
| `YTSM_TOKEN_PATH` | `<user config dir>/youtube-super-mcp/oauth_token.json` | Token file location (mode 0600). |

</details>

### Setting your API key

How you set `YOUTUBE_API_KEY` (and the other variables) depends on how you installed the server.

- **Plugin.** Set the variables in the shell that starts Claude Code, for example `export YOUTUBE_API_KEY=YOUR_KEY` in your shell profile. The plugin's server inherits Claude Code's environment.
- **Plain MCP in Claude Code.** Pass the variable with `-e`, after the server name (before it, `-e` would also swallow the name):

  ```bash
  claude mcp add youtube-super-mcp -e YOUTUBE_API_KEY=YOUR_KEY -- uvx youtube-super-mcp
  ```

  `claude mcp add` uses the `local` scope (this project only) by default. Add `-s user` for all projects.
- **Claude Desktop.** Use the `env` block shown above.

## YouTube Data API key

The key is free and optional. To get one: open Google Cloud Console, create or pick a project, enable "YouTube Data API v3", then create an API key under APIs & Services > Credentials. Set it as `YOUTUBE_API_KEY`.

It unlocks:

- **Chapters.** Chapters live in the video description, and the description is only available through the Data API. We do not scrape pages. Without a key, `get_chunks` falls back to token chunks with a warning, and `get_moment_signals` has no chapter signal.
- Full video info and stats (`get_video_info`).
- Comments (`get_comments`).
- Channel and playlist data (`get_channel_info`, `list_videos`, `index_videos` from a playlist or channel).
- Trending (`get_trending`) and stat snapshots (`track_stats`).

Quota: the Data API gives 10,000 units per day (resets at midnight Pacific Time). Most reads cost 1 unit. `search.list` (used by `list_videos` with `source=search`) has its own bucket of 100 calls per day. Results are cached, and a cache hit costs no quota. `server_status` shows what you used. `YTSM_QUOTA_BUDGET` lets you cap the share this server may spend.

## Your own channel (OAuth)

Optional. Needed only for `my_channel_analytics` and `post_comment_reply`. Create an OAuth client of type "Desktop app" in Google Cloud Console, enable YouTube Data API v3 and YouTube Analytics API, add yourself as a test user, and set `YOUTUBE_OAUTH_CLIENT_ID` and `YOUTUBE_OAUTH_CLIENT_SECRET`. Set them in the shell where you run `auth login`, and also in the server's environment (see [Setting your API key](#setting-your-api-key)). Then:

<details>
<summary><b>OAuth login commands</b></summary>

```bash
youtube-super-mcp auth login            # opens a browser; read-only access
youtube-super-mcp auth login --write    # only if you want comment replies
youtube-super-mcp auth status           # logged in? which scopes?
youtube-super-mcp auth logout           # revoke the token at Google and delete the local file
```

`youtube-super-mcp` is only on your PATH if you install it as a tool: `uv tool install youtube-super-mcp`. Otherwise run it through uvx, for example `uvx youtube-super-mcp auth login`, or prefix with `uv run` in a source checkout. The token file is stored with mode 0600.

</details>

> [!NOTE]
> Comment replies are two steps. The first call returns a preview and a `confirmation_id` (valid 10 minutes). Only after you explicitly agree does a second call, with the same text and the `confirmation_id`, post the reply. It needs `ALLOW_YOUTUBE_WRITE=true` and a `--write` login. One reply per call. There are no bulk or automatic replies, and nothing is ever posted without your explicit confirmation.

## Videos without captions

There is no default download. Two paths:

1. Get the audio or video file yourself, then run `transcribe_local` on the local path. Needs the `[asr]` extra and ffmpeg.
2. Only for content you own or have permission to download: set `ALLOW_MEDIA_DOWNLOAD=true`, call `download_media` with `rights_confirmed=true`, then run `transcribe_local` on the saved file. Needs the `[download]` and `[asr]` extras.

`download_media` refuses private, age-restricted, members-only, paid, live and DRM-protected videos, and never uses cookies or logins. See [Legal and ethics](#legal-and-ethics).

## Rate limits and request budget

> [!WARNING]
> Transcripts come from YouTube's public timedtext endpoint. This is **not an official API**. It can change or block you without notice.

What the server does for you:

- Caches everything. A cache hit costs no network request and no quota.
- Rate limits transcript requests (`YTSM_TIMEDTEXT_RPS`, default 1 per second).
- Has a circuit breaker. On an IP-block response it stops calling for 10 minutes and returns `IP_BLOCKED` with hints.
- Optionally uses a proxy (`YTSM_PROXY_URL`), only if you set it.

> [!NOTE]
> In our tests, about 90 requests in one evening triggered a temporary IP block (it lifted by the next day). So keep batches small, rely on the cache, and use `index_videos` with a modest `max_per_call`. YouTube also answers caption translation requests (`translate_to`) with 429, so translation is better done by Claude.

### Translation

`list_transcript_languages` returns `translation_targets_partial`. The list is partial: YouTube usually offers about 150 targets, and we often see fewer (1-16 in our tests). Do not treat it as the full list. The recommended path is to fetch the original transcript and let Claude translate: use `/yt-translate`, and `export_subtitles` keeps the timestamps.

## Legal and ethics

> [!WARNING]
> **Media download is OFF by default** and may violate YouTube's Terms of Service. Turn it on only for content you own or have permission to download.

- No bypass of DRM or access restrictions. No private, age-restricted or paid content.
- Outputs are for your personal use and analysis. Do not republish transcripts.
- Nothing is ever posted to YouTube without your explicit confirmation. No bulk replies, no spam.
- Transcripts use an unofficial public endpoint. You are responsible for how you use it.

## What I got wrong and how I fixed it

| Mistake | How I noticed | Fix | Version |
|---|---|---|---|
| The command names were Turkish (`/yt-ozet`) in a tool meant for everyone. | I used it myself. | English names, such as `/yt-summary`. | 0.2.0 |
| The summary called the search tool 15 times on a 22-minute video (18 tool calls in total). | One real use. Hundreds of passing tests did not show it. | It reads the times from the transcript itself: 3 tool calls and no searches on the same video. | 0.2.0 |
| In short videos without chapters, every key point linked to the same second. | A fresh install from GitHub, tried like a new user. | One search per key point. That fixed the links and caused the 15 searches above. | 0.1.0 |
| A refused caption translation was treated as an IP block, so all transcript requests paused for 10 minutes. | Tests against real YouTube. | It is now a separate error and does not pause anything. | 0.1.0 |
| I sent about 90 transcript requests in one evening, and YouTube blocked my IP temporarily. | Requests started to fail with `IP_BLOCKED`. | The cache, rate limit and circuit breaker were already there and did not prevent it. They only reduce requests and stop calling after a block. I added a [request budget warning](#rate-limits-and-request-budget). | 0.1.0 |

What is still not solved is listed in [Honest limits](#honest-limits). Found something else that is wrong? Please [open an issue](https://github.com/yasinkocakdev/youtube-super-mcp/issues).

## Honest limits

From [docs/benchmark.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/benchmark.md) ("Where we lose"):

- No automatic speech recognition for public videos without captions (hosted tools do this; we only transcribe local files or opt-in downloads).
- The translation target list is incomplete.
- Setup is heavier than a hosted connector: you need Python, uv and a local install.
- Chapters need a Data API key.
- No speaker labels.
- Typo search on long Turkish videos is the weakest search case (3/5 top-3 hits in fuzzy mode).
- No proprietary data (search volume, sponsor or creator databases).
- IP rate limits are on you. Hosted services absorb this for their users.
- Local speech recognition was measured only on clean synthetic speech.

## Glama listing

[![youtube-super-mcp on Glama](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp/badge)](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp)

The server is listed on [Glama](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp). There you can browse its tools, check its quality score and try it online with [MCP Inspector](https://glama.ai/mcp/inspector) before installing it.

## Development

```bash
bash scripts/check.sh    # ruff, ruff format --check, mypy, pytest (unit tests)
uv run pytest            # unit tests only (default: -m "not live")
uv run pytest -m live    # live tests: these hit the real network (YouTube)
```

Run live tests sparingly (see the rate limit notes above).

- [CONTRIBUTING.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/CONTRIBUTING.md)
- [SECURITY.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/SECURITY.md)
- [CHANGELOG.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/CHANGELOG.md)
- [docs/architecture.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/architecture.md)
- [docs/benchmark.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/benchmark.md)
- [docs/performance-report.md](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/performance-report.md)

## License

MIT. See [LICENSE](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/LICENSE).
