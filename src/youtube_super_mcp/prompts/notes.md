Write structured study notes for the YouTube video {video} from its transcript.

{language_rule}

Steps:
1. Call `get_video_info` for the title, channel and chapters.
2. Call `get_chunks` with the video (chapters when available, otherwise token chunks). If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. If a section is unclear, re-read it with `get_transcript` using `start_s` and `end_s`.

Output (Markdown):
- Title, channel and a one-sentence overview.
- One section per chapter or topic, each heading carrying a clickable start-time link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (use the chunk `link` values, which carry the `&t=` parameter). Inside each section:
  - Concepts: the main ideas, in short bullets.
  - Definitions: terms the speaker defines, in their own words.
  - Examples: concrete examples, numbers or demos, each with a timestamp link.
- Key takeaways: 5 to 8 bullets at the end.
- Open questions or things worth checking, if the speaker left any.
- Base everything on the transcript only. Do not add outside facts.
