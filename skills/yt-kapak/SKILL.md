---
name: yt-kapak
description: Write 3 thumbnail concepts (subject, short text overlay, composition, colour, emotion, source moment) for your own video. Use for /yt-kapak <video> [language] or when the user gives a YouTube URL or video ID and asks for this. Takes a YouTube URL or ID.
---

# /yt-kapak

Write a thumbnail brief for the user's own YouTube video given in the arguments (`$ARGUMENTS`: a YouTube URL or video ID, optionally followed by an output language) from its transcript.

Write your answer in the user's language (the language of their messages), unless the arguments name another language.

Steps:
1. Call `get_video_info` for the title, description and chapters.
2. Call `get_chunks` with the video (chapters when available, otherwise token chunks). If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. If the user has a local copy of the video, suggest the extract_frames tool (local video files, if available) to pick real frames for the thumbnail.

Output (Markdown): 3 thumbnail concepts, each with:
- Main subject.
- Text overlay of at most 4 words.
- Composition (where the subject and text sit).
- Colour and contrast.
- Emotion it should evoke.
- The video moment it represents, as a timestamp link. Cite every moment as a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (use the chunk or hit `link` values, which carry the `&t=` parameter).
- If the video does not contain a clear visual moment, say so plainly instead of inventing it. Base everything on the transcript only.
