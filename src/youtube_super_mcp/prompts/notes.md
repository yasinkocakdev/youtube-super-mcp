Write structured study notes for the YouTube video {video} from its transcript.

{language_rule}

Steps:
1. Call `get_video_info` for the title, channel and chapters.
2. Read the whole transcript with `get_transcript` and `format="text"`. Every line starts with its own time, `[mm:ss]` or `[h:mm:ss]`. If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. Take each timestamp from the transcript line where that moment starts and convert it to seconds for the link: `[12:34]` is 12 x 60 + 34, so `&t=754s`. Only when you cannot tell which line a moment belongs to, call `search_transcript` with a short exact phrase and use the `link` of the hit. Never invent a timestamp.

Output (Markdown):
- Title, channel and a one-sentence overview.
- One section per chapter or topic, each heading carrying a clickable start-time link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (the time comes from the transcript line, see step 3). Inside each section:
  - Concepts: the main ideas, in short bullets.
  - Definitions: terms the speaker defines, in their own words.
  - Examples: concrete examples, numbers or demos, each with a timestamp link.
- Key takeaways: 5 to 8 bullets at the end.
- Open questions or things worth checking, if the speaker left any.
- Base everything on the transcript only. Do not add outside facts.
