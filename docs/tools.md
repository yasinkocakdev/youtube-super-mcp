[← README](../README.md)

# Tools and commands

## Tools (21)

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
| `post_comment_reply` | Reply to one comment on your own channel's videos. Requires a second, confirmed call. Preview: 2 quota units; post: 50. | OAuth `--write`, `ALLOW_YOUTUBE_WRITE=true` |
| **Status** | | |
| `server_status` | Config flags (never secrets), quota per bucket, cache size, versions. | nothing |

A video can be given as a URL (`watch`, `youtu.be`, `shorts`, `live`, `embed`) or a bare 11-character ID.

## Good to know

- Search hits, chunks, moment windows, chapter starts and library hits have a `time` label next to each `link`, for the same second.
- Without an API key, the `get_video_info` result (title, channel, thumbnail) is cached for 1 hour. It is ignored once a key is set.
- If YouTube cannot be reached or blocks you, an expired caption list is still used, so cached transcripts keep working.
- A damaged cache file is never deleted. It is kept next to the new one as `cache.sqlite3.corrupt-<date>`, because it holds your library.
- `cut_clips` and `export_subtitles` do not write through symbolic links. `cut_clips` never replaces the source video or the subtitles file.
- `download_media` saves audio as `<id>.audio.<ext>` and video as `<id>.<ext>` (`<id>.video.<ext>` if an audio file from an older version has that name).
- The local media tools refuse playlist files (HLS, DASH, concat lists and the like).

## Skills and slash commands

The commands summarize and translate a video and answer questions about it; extract study notes, recipes, steps, code, products and sponsor reads; analyze comments; and prepare SEO, thumbnail and Shorts ideas for your own video. They answer in the language you write in.

Upgrading from 0.1.x: the skills had Turkish names before 0.2.0. The [changelog](../CHANGELOG.md) lists the old and new names.

The plugin ships 13 Claude Code skills. The same 13 workflows exist as MCP prompts (for other MCP clients), with the prompt names below. Skills take a YouTube URL or ID, and most take an optional language.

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

The output language follows your messages, or the language you pass.
