[← README](../README.md)

# Limits

## Videos without captions

There is no default download. Two paths:

1. Get the audio or video file yourself, then run `transcribe_local` on the local path. Needs the `[asr]` extra and ffmpeg.
2. Only for content you own or have permission to download: set `ALLOW_MEDIA_DOWNLOAD=true`, call `download_media` with `rights_confirmed=true`, then run `transcribe_local` on the saved file. Needs the `[download]` and `[asr]` extras.

`download_media` refuses private, age-restricted, members-only, paid, live and DRM-protected videos, and never uses cookies or logins. See [Legal and ethics](../README.md#legal-and-ethics).

## Rate limits and request budget

> [!WARNING]
> Transcripts come from YouTube's public timedtext endpoint. This is **not an official API**. It can change or block you without notice.

What the server does for you:

- Caches transcripts and API results, and the keyless video title for 1 hour. A cache hit costs no network request and no quota.
- Keeps using an expired caption list when YouTube cannot be reached, so cached transcripts keep working.
- Rate limits transcript requests (`YTSM_TIMEDTEXT_RPS`, default 1 per second).
- Has a circuit breaker. On an IP-block response it stops calling for 10 minutes and returns `IP_BLOCKED` with hints.
- Optionally uses a proxy (`YTSM_PROXY_URL`), only if you set it.

> [!NOTE]
> In our tests, about 90 requests in one evening triggered a temporary IP block (it lifted by the next day). So keep batches small, rely on the cache, and use `index_videos` with a modest `max_per_call`. YouTube also answers caption translation requests (`translate_to`) with 429, so translation is better done by Claude.

### Translation

`list_transcript_languages` returns `translation_targets_partial`. The list is partial: YouTube usually offers about 150 targets, and we often see fewer (1-16 in our tests). Do not treat it as the full list. The recommended path is to fetch the original transcript and let Claude translate: use `/yt-translate`, and `export_subtitles` keeps the timestamps.

## Honest limits

From [docs/benchmark.md](benchmark.md) ("Where we lose"):

- No automatic speech recognition for public videos without captions (hosted tools do this; we only transcribe local files or opt-in downloads).
- The translation target list is incomplete.
- Setup is heavier than a hosted connector: you need Python, uv and a local install.
- Chapters need a Data API key.
- No speaker labels.
- Typo search on long Turkish videos is the weakest search case (3/5 top-3 hits in fuzzy mode).
- No proprietary data (search volume, sponsor or creator databases).
- IP rate limits are on you. Hosted services absorb this for their users.
- Local speech recognition was measured only on clean synthetic speech.
- The OAuth features (login, `my_channel_analytics`, `post_comment_reply`) were tested only with fake Google responses, not with a real YouTube account.
