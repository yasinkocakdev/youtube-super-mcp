---
name: yt-sponsor
description: Find sponsor reads, brand integrations and self-promotion in a video, with start and end links and confidence. Use for /yt-sponsor <video> [language] or when the user gives a YouTube URL or video ID and asks for this. Takes a YouTube URL or ID.
---

# /yt-sponsor

Find sponsor reads, brand integrations and self-promotion in the YouTube video given in the arguments (`$ARGUMENTS`: a YouTube URL or video ID, optionally followed by an output language) from its transcript.

Write your answer in the user's language (the language of their messages), unless the arguments name another language.

Steps:
1. Call `get_video_info` for the title, channel and description.
2. Call `search_transcript` once per cue phrase. English: "sponsored by", "brought to you by", "use code", "link in the description", "promo code", "sponsor". Turkish: "iş birliği", "indirim kodu", "açıklamadaki link", "reklam".
3. For each cluster of hits, call `get_transcript` with `start_s` and `end_s` around it to read the context, and find where the segment starts and ends. For a long video also scan with `get_chunks`; if `next_cursor` is not null, call again with `cursor=<next_cursor>` until it is null.

Output (Markdown), one entry per segment:
- Start and end as timestamp links, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` to `[13:20](https://www.youtube.com/watch?v=VIDEO_ID&t=800s)` (use `link` values with the `&t=` parameter).
- Brand.
- Type: sponsor, affiliate or self-promo.
- Confidence: high, medium or low, with the phrase that led you to it.
- If no segment is found, say so plainly instead of inventing one. A cue phrase alone is not proof, so lower the confidence when the context is unclear. Base everything on the transcript only.
