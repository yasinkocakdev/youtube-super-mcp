Extract a recipe card from the YouTube video {video} from its transcript.

{language_rule}

Steps:
1. Call `get_video_info` for the title, channel and description.
2. Call `get_chunks` with the video (chapters when available, otherwise token chunks). If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. If a quantity or step is unclear, re-read it with `get_transcript` using `start_s` and `end_s`.

Output (Markdown):
- Title, and servings if stated.
- Total time and active time, only if the speaker states them.
- Ingredients: a list with quantities and units. Write "not stated" when the speaker gives no quantity. Never invent or estimate a quantity.
- Steps: numbered, each with a timestamp link. Cite every moment as a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (use the chunk or hit `link` values, which carry the `&t=` parameter).
- Tips: warnings, substitutions and tricks the speaker mentions, each with a timestamp link.
- If the video does not contain a recipe, or lacks a detail such as servings or times, say so plainly instead of inventing it. Base everything on the transcript only.
