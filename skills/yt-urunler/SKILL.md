---
name: yt-urunler
description: List products and brands mentioned in a video with timestamps, what is said about each, and sponsorship signals. Use for /yt-urunler <video> [language] or when the user gives a YouTube URL or video ID and asks for this. Takes a YouTube URL or ID.
---

# /yt-urunler

List the products and brands mentioned in the YouTube video given in the arguments (`$ARGUMENTS`: a YouTube URL or video ID, optionally followed by an output language) from its transcript.

Write your answer in the user's language (the language of their messages), unless the arguments name another language.

Steps:
1. Call `get_video_info` for the title, channel and description.
2. Call `get_chunks` with the video (chapters when available, otherwise token chunks). If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. If a mention is unclear, re-read it with `get_transcript` using `start_s` and `end_s`.

Output (Markdown), a table or list with one entry per product or brand:
- Name, and the timestamp link of the first mention. Cite every moment as a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (use the chunk or hit `link` values, which carry the `&t=` parameter).
- What the speaker says: claims, opinions and the price only if the speaker states it.
- Whether it sounds like a sponsorship or paid promotion (yes, no or unclear) and why.
- Do not add affiliate links or prices from outside the video.
- If the video does not contain any products or brands, say so plainly instead of inventing it. Base everything on the transcript only.
