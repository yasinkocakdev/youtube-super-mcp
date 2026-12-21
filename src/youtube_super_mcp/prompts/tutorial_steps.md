Extract prerequisites, tools and numbered steps from the tutorial video {video} from its transcript.

{language_rule}

Steps:
1. Call `get_video_info` for the title, channel, description and chapters.
2. Call `get_chunks` with the video (chapters when available, otherwise token chunks). If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. If a step is unclear, re-read it with `get_transcript` using `start_s` and `end_s`.

Output (Markdown):
- Title and a one-sentence goal of the tutorial.
- Prerequisites: knowledge, accounts or files the viewer needs first.
- Tools and software, with versions only if the speaker states them.
- Steps: numbered, each with a timestamp link. Cite every moment as a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (use the chunk or hit `link` values, which carry the `&t=` parameter). For each step give the action and the expected result the speaker shows or describes.
- Common pitfalls: mistakes or errors the speaker warns about, with timestamp links.
- If the video does not contain prerequisites, versions, expected results or pitfalls, say so plainly instead of inventing it. Base everything on the transcript only.
