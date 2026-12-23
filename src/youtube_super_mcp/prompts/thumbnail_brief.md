Write a thumbnail brief for the user's own YouTube video {video} from its transcript.

{language_rule}

Steps:
1. Call `get_video_info` for the title, description and chapters.
2. Read the whole transcript with `get_transcript` and `format="text"`. Every line starts with its own time, `[mm:ss]` or `[h:mm:ss]`. If `next_cursor` is not null, call again with the same arguments plus `cursor=<next_cursor>` until it is null. Read every page before writing.
3. Take each timestamp from the transcript line where that moment starts and convert it to seconds for the link: `[12:34]` is 12 x 60 + 34, so `&t=754s`. Only when you cannot tell which line a moment belongs to, call `search_transcript` with a short exact phrase and use the `link` of the hit. Never invent a timestamp.
4. If the user has a local copy of the video, suggest the extract_frames tool (local video files, if available) to pick real frames for the thumbnail.

Output (Markdown): 3 thumbnail concepts, each with:
- Main subject.
- Text overlay of at most 4 words.
- Composition (where the subject and text sit).
- Colour and contrast.
- Emotion it should evoke.
- The video moment it represents, as a timestamp link. Cite every moment as a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)` (the time comes from the transcript line, see step 3).
- If the video does not contain a clear visual moment, say so plainly instead of inventing it. Base everything on the transcript only.
