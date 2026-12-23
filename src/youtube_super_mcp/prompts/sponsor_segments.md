Find sponsor reads, brand integrations and self-promotion in the YouTube video {video} from its transcript.

{language_rule}

Steps:
1. Call `get_video_info` for the title, channel and description.
2. Read the whole transcript with `get_transcript` and `format="text"`. Every line starts with its own time, `[mm:ss]` or `[h:mm:ss]`. If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. Take each timestamp from the transcript line where that moment starts and convert it to seconds for the link: `[12:34]` is 12 x 60 + 34, so `&t=754s`. Only when you cannot tell which line a moment belongs to, call `search_transcript` with a short exact phrase and use the `link` of the hit. Never invent a timestamp.
4. While reading, look for cue phrases. English: "sponsored by", "brought to you by", "use code", "link in the description", "promo code", "sponsor". Turkish: "iş birliği", "indirim kodu", "açıklamadaki link", "reklam". Do not search for each phrase separately. Read the lines around each cue to find where the segment starts and ends.

Output (Markdown), one entry per segment:
- Start and end as timestamp links, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` to `[13:20](https://www.youtube.com/watch?v=VIDEO_ID&t=800s)` (the times come from the transcript lines, see step 3).
- Brand.
- Type: sponsor, affiliate or self-promo.
- Confidence: high, medium or low, with the phrase that led you to it.
- If no segment is found, say so plainly instead of inventing one. A cue phrase alone is not proof, so lower the confidence when the context is unclear. Base everything on the transcript only.
