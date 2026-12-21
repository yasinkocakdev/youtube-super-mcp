---
name: yt-kod
description: Extract code shown or dictated in a programming video, with language, timestamps and commands to run. Use for /yt-kod <video> [language] or when the user gives a YouTube URL or video ID and asks for this. Takes a YouTube URL or ID.
---

# /yt-kod

Extract the code shown or dictated in the YouTube video given in the arguments (`$ARGUMENTS`: a YouTube URL or video ID, optionally followed by an output language) from its transcript.

Write your answer in the user's language (the language of their messages), unless the arguments name another language.

Steps:
1. Call `get_video_info` for the title, channel, description and chapters.
2. Call `get_chunks` with the video (chapters when available, otherwise token chunks). If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. For each place where code is dictated or discussed, re-read it with `get_transcript` using `start_s` and `end_s`.
4. If the user has a local copy of the video, suggest the extract_frames tool (local video files, if available) with OCR to read code shown on screen. A transcript contains only what is said, not what is displayed.

Output (Markdown):
- Title, and the programming language or languages.
- Code blocks in fenced Markdown with the language tag, each preceded by the timestamp link where it appears. Cite every moment as a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (use the chunk or hit `link` values, which carry the `&t=` parameter).
- Label any code you rebuilt from speech as "reconstructed from narration, verify". Do not present it as exact.
- Commands to run (install, build, run), in order, each with a timestamp link.
- If the video does not contain code, or shows it only on screen without saying it, say so plainly instead of inventing it. Base everything on the transcript only.
