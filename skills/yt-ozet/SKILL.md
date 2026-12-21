---
name: yt-ozet
description: Summarize a YouTube video with timestamped key points and a per-chapter summary. Use for /yt-ozet <video> [language] or when the user gives a YouTube URL or video ID and asks for a summary. Takes a YouTube URL or ID.
---

# /yt-ozet

Summarize the YouTube video given in the arguments (`$ARGUMENTS`: a YouTube URL or video ID, optionally followed by an output language).

Write your answer in the user's language (the language of their messages), unless the arguments name another language.

You do the summarizing yourself; the youtube-super-mcp tools only return data.

Steps:
1. Call `get_video_info` with the video to get its title, channel, duration and chapters.
2. Call `get_chunks` with the video (strategy "auto": chapters when the video has them, otherwise token-sized chunks). Each chunk has a start time, text and a link.
3. If `next_cursor` is not null, call `get_chunks` again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing; never summarize from the first page only.
4. If the tool reports that no transcript is available, say so and stop. Do not invent content.

Output:
- One short paragraph: what the video is about.
- Key points: 5 to 10 bullets, each starting with a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)`. A chunk `link` only marks where the chunk starts, and a short video without chapters is a single chunk. So for each key point, call `search_transcript` with a short exact phrase from that part of the transcript (mode "keyword") and use the `link` of the hit (it carries the `&t=` parameter). The transcript is cached, so these searches make no new YouTube request.
- Per-chapter or per-section summary: for each chapter (or each chunk group when there are no chapters), a heading with the title and the start-time link, then 1 to 3 sentences.
- Base everything on the transcript only. Do not add outside facts.
