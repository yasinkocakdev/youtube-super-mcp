Extract a recipe card from the YouTube video {video} from its transcript.

{language_rule}

Steps:
1. Call `get_video_info` for the title, channel and description.
2. Read the whole transcript with `get_transcript` and `format="text"`. Every line starts with its own time, `[mm:ss]` or `[h:mm:ss]`. If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. Take each timestamp from the transcript line where that moment starts and convert it to seconds for the link: `[12:34]` is 12 x 60 + 34, so `&t=754s`. Only when you cannot tell which line a moment belongs to, call `search_transcript` with a short exact phrase and use the `link` of the hit. Never invent a timestamp.

Output (Markdown):
- Title, and servings if stated.
- Total time and active time, only if the speaker states them.
- Ingredients: a list with quantities and units. Write "not stated" when the speaker gives no quantity. Never invent or estimate a quantity.
- Steps: numbered, each with a timestamp link. Cite every moment as a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (the time comes from the transcript line, see step 3).
- Tips: warnings, substitutions and tricks the speaker mentions, each with a timestamp link.
- If the video does not contain a recipe, or lacks a detail such as servings or times, say so plainly instead of inventing it. Base everything on the transcript only.
