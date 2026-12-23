---
name: yt-ask
description: Answer a question about a YouTube video using only its transcript, citing timestamp links. Use for /yt-ask <video> <question> or when the user asks what a given YouTube video says about something. Takes a YouTube URL or ID plus the question.
---

# /yt-ask

Answer a question about a YouTube video. The arguments (`$ARGUMENTS`) are a YouTube URL or video ID followed by the question, for example `/yt-ask <video> <question>`.

Answer only from the video's transcript, not from your own knowledge.

Steps:
1. Call `search_transcript` with the video and a few well-chosen keywords or phrases from the question (try synonyms and a second query if the first finds nothing). Each hit has a start time and a link.
2. For the best hits, read the surrounding context: call `get_chunks` (use `next_cursor` to page if needed) or `get_transcript` with `start_s` and `end_s` set to a window of 60 to 120 seconds around the hit.
3. For broad questions ("what does the video say about X overall"), run several searches and read all relevant windows before answering.

Output:
- A direct answer first, then supporting detail.
- Cite every claim with a clickable timestamp link, for example `[12:34](https://www.youtube.com/watch?v=VIDEO_ID&t=754s)`. Use the `link` values from the tools (they carry the `&t=` parameter).
- Quote briefly when the exact wording matters.
- If the video does not answer the question, say so clearly. You may mention the closest related passage with its link, but do not guess or fill in from outside knowledge.

Write your answer in the user's language (the language of their messages), unless the arguments name another language.
