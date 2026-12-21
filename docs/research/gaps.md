# Gaps: what no competitor does, or does badly

Date: 2026-12-16. Draft for lead review.

This document turns the Phase 1 research into product differentiators. Every competitor claim comes from one of three raw research notes (working files, not published): `A-core.md` (transcript and understanding), `B-data.md` (data and analytics) and `C-creator.md` (creator tools and group D notes). Section names are cited in brackets. "Unknown" means the raw files could not verify it. Most hosted products were analysed from documentation only, because every one of them requires an account (an unauthenticated call returned HTTP 401). Treat "doc only" claims as less certain than "tested" ones.

Our design constraints, from the project brief: the server does not call an LLM itself and returns clean, chunked data. Claude does the LLM work through MCP prompts and Claude Code skills. Official APIs come first. Media download is off by default behind `ALLOW_MEDIA_DOWNLOAD`. Nothing is written to YouTube without explicit user confirmation.

---

## Gaps

### 1. Transcripts and video understanding with no account, no credits and no hosted backend

- **Gap:** Almost every competitor needs an account, OAuth or a paid key before a single tool works. A free, local, keyless tool that does the same job barely exists.
- **Evidence:**
  - TubeAlfred, sum.video, Arcmira, Supadata, HappyScribe, Watch Any Video, Game From Video and transcribe.so all returned 401 or "needs an API key" without credentials [A-core.md, "Gaps / complaints observed" #5].
  - transcribe.so's stdio MCP listed 28 tools, then failed `getQuote` with "transcribe.so needs an API key for this" [A-core.md, transcribe-so].
  - Group B is the same: ThoughtLeaders needs account plus credits, Adzviser is paid, Trends MCP needs a key (100 requests/month free), Upfluence needs an account and access approval [B-data.md, "Gaps / complaints observed"]. B concludes that no product offers a "bring your own key, run locally" model.
  - The only keyless options found were MSApps (needs the Claude in Chrome extension, scrapes the DOM, no language selection, no SRT/VTT/JSON) and `nhatvu148/video-transcriber-mcp` (downloads audio) [A-core.md, YouTube Transcriber; Video Transcriber].
  - Free tiers are tight: sum.video 3 summaries/week, TubeAlfred 50 credits/month, Supadata 100 credits/month, Watch Any Video 10 minutes [A-core.md, "Gaps" #4].
- **Our approach:** MIT-licensed local MCP server. The user brings their own YouTube API key, and OAuth only for the optional own-channel tools. No telemetry and no hosted component. Transcript tools work with zero configuration; the Data API key is only needed for metadata, comments, playlists and channels. This is MVP (Phase 3) for `get_video_info`, `get_transcript`, `list_transcript_languages`, `search_transcript` and `get_chunks`.
- **Constraints:**
  - The official captions API cannot fetch captions of other people's videos: `captions.download` needs the `youtube.force-ssl` or `youtubepartner` scope plus permission to edit that video, and `captions.list` needs OAuth too [B-data.md, "Official API coverage"].
  - So transcripts of arbitrary public videos must come from an unofficial path such as `youtube-transcript-api`. That sits in tension with the "official APIs first" rule. See open question 1.
  - The unofficial path can be rate-limited (gap 13).

### 2. Transparent transcript provenance: track inventory, manual vs auto vs translated, quality warnings

- **Gap:** Few products say where a transcript came from or whether it is a human caption, YouTube ASR or a machine translation. Nobody flags low-confidence ASR.
- **Evidence:**
  - Only TubeAlfred (`kind`: manual | auto | any) and Supadata (`mode`: native | generate | auto) expose any control. Supadata's `mode` is native vs AI-generated, not manual vs auto [A-core.md, feature checklist, row "manual-vs-auto caption preference"].
  - How the transcript is fetched (timedtext, scraping, ASR) is undocumented for TubeAlfred, sum.video, Supadata (native) and Arcmira (captions). transcribe.so does not say whether it uses existing YouTube captions or paid ASR for YouTube links, so it may spend money where free captions exist [A-core.md, "Gaps" #6].
  - Caption track inventory ("which languages are manual, auto or translatable") is almost absent [A-core.md, "Gaps" #7].
  - All three test videos have no manual captions, only YouTube ASR, plus about 157 translation targets marked `[TRANSLATABLE]`. TEST_2's ASR contains visible errors ("Dif tor heh smus mah. Vulkanca."). No competitor returns an ASR-error warning; TubeAlfred's skill only says to flag auto-caption errors [A-core.md, test video inventory and "Gaps" #8].
  - Tool outputs of the youtube-transcript-api library separate GENERATED from TRANSLATION LANGUAGES, which is cleaner than yt-dlp's listing [A-core.md, test video inventory].
- **Our approach:**
  - `list_transcript_languages` returns every track with `kind` (manual, asr, translated), language code, `is_translatable` and the translation source language.
  - `get_transcript` returns `source` metadata on every response: `kind`, `language`, `fetched_via` and `fetched_at`. Default preference is manual, then ASR, then translation, and the response says which one was used.
  - Add a `quality_hint` field for ASR (for example "auto-generated; proper nouns and non-English words may be wrong") and tell the skill to carry it into summaries.
  - Phase 3 (MVP). The `kind` idea is borrowed from TubeAlfred (see "Ideas worth borrowing").
- **Constraints:**
  - A numeric ASR confidence is not exposed by the caption endpoints as far as the raw files show (unknown; not investigated), so `quality_hint` is a category, not a score.
  - Provenance depends on the unofficial fetch path and can change if YouTube changes it.

### 3. Cross-video search over your own corpus, local and free

- **Gap:** Searching across many videos is either an indexed hosted service with delays and coverage limits, or absent.
- **Evidence:**
  - Arcmira is the only product with real cross-video transcript search. Its free tier delivers new media 30 days late, with 2 watched names and 60 requests/minute. Real time starts at Pro $20/month. It covers only indexed channels and videos [A-core.md, Arcmira].
  - Its tool surface is a JavaScript program interface with a 27,000-character reference, output cut at 12,000 characters, and open issues about wrong docs [A-core.md, Arcmira and "Gaps" #3].
  - ThoughtLeaders offers Elasticsearch transcript search, but only inside its proprietary index, behind credits [B-data.md, ThoughtLeaders].
  - sum.video offers search over saved summaries only, on Pro [A-core.md, feature checklist].
  - Everything else: no [A-core.md checklist row "search across many videos"].
- **Our approach:**
  - SQLite plus FTS5/BM25 index built from the user's own cached transcripts.
  - Single-video `search_transcript` in MVP, returning timestamped hits with `https://www.youtube.com/watch?v=ID&t=SECONDS` links.
  - `search_corpus` over a playlist or channel the user has fetched, in Phase 4. It returns snippet, video, timestamp and link.
  - Optional semantic search later, using local embeddings only.
- **Constraints:**
  - The corpus only contains what the user fetched. We never claim to cover "all of YouTube" (see the honest limits section).
  - Fetching many transcripts hits the same IP rate-limit risk as gap 13, so bulk fetch needs throttling and resumable progress.
  - Transcript storage is a local cache for personal analysis; the project's rules forbid re-publishing transcripts.

### 4. Own-channel analytics through the official API, free, in the same server as transcripts and comments

- **Gap:** Channel analytics for your own channel is sold as a paid connector or is missing, and it is never combined with transcript or comment tooling.
- **Evidence:**
  - Adzviser YouTube connector: Starter $48.99/month, Growth $148.99/month. It exposes 38 metrics and 34 breakdowns that match YouTube Analytics API field names, but its tool list and data source are not documented and it is closed source. It does not cover transcripts, comments or search [B-data.md, Adzviser].
  - Porter Metrics has a YouTube connector with a free tier limited to 30 days of history and a read-only analytics scope [C-creator.md, Group D table].
  - No Group A product offers own-channel analytics (checklist row, all "no") [A-core.md].
  - AI YouTube OS records 24h/72h/7d metrics by hand, with no API [C-creator.md, AI YouTube OS].
  - Social Media Skills tells users to read metrics in Studio [C-creator.md, Social Media Skills].
- **Our approach:**
  - Optional OAuth with read-only Analytics scopes (`yt-analytics.readonly`; monetary scope only if the user opts in).
  - `get_channel_analytics` wraps `reports.query` with `ids=channel==MINE`, validates metric and dimension combinations before calling, and returns tidy rows plus a plain-language note on data lag.
  - Writes a daily snapshot into the local cache (see gap 7).
  - Phase 4.
- **Constraints:**
  - Analytics are only available for channels the authenticated user owns. Demographics, traffic sources and revenue for other people's channels are impossible via the official API [B-data.md, "Resmi API ile YAPILAMAYANLAR"].
  - The Analytics API quota cost is not stated on the page B read (unknown). The raw files did not verify whether it shares the Data API's 10,000 daily units.
  - Porter Metrics documents that data lags roughly three days and missing days do not mean zero [C-creator.md, Group D]. We should state that in outputs.
  - Revenue metrics need the monetary scope and YPP eligibility.

### 5. Comment analysis and reply drafts that never auto-send

- **Gap:** Nobody combines (a) fetching comments, (b) grouping them by theme, question or complaint and (c) drafting replies, with (d) a hard guarantee that nothing is posted without per-comment user approval.
- **Evidence:**
  - TubeAlfred reads comments but charges at least 5 credits per call (20 comments = 1 credit, 100-comment minimum), has no reply tool and no ASR [A-core.md, TubeAlfred].
  - Social Media Skills has `reply-and-comment-writer` and `community-management`, but they are instruction files with no data fetching [C-creator.md, checklist rows "comment theme/sentiment grouping" and "comment reply drafts"].
  - sum.video offers only a comment summary [A-core.md].
  - ReplyTide ("YouTube comment automation") could not be found or verified: site returned HTTP 522 and 403. Nothing about it is claimed here [C-creator.md, ReplyTide].
  - ThoughtLeaders scrapes comments through the yt-dlp InnerTube client, a ToS risk, and is aimed at brands [B-data.md, ThoughtLeaders].
  - Windsor.ai's connector reportedly asks for approval before each change, per a secondary source only [C-creator.md, ReplyTide, similar products].
  - Make.com community reports that sending many replies at once can trigger spam detection [C-creator.md, "Gaps" #9].
- **Our approach:**
  - `get_comments` through `commentThreads.list` (1 unit per call).
  - A skill and MCP prompt group comments into themes, frequently asked questions, praise, complaints and spam, and write reply drafts into a local review file.
  - Posting is a separate `post_comment_reply` tool that takes exactly one comment ID, requires `confirm=true` after the user has seen the final text, and enforces a delay between sends. There is no bulk send tool.
  - Reading and drafting in Phase 4. Posting is a later, opt-in step.
- **Constraints:**
  - Writing comments needs OAuth and costs 50 quota units per insert [B-data.md, quota table], so a 10,000-unit daily budget allows at most a few hundred posts.
  - Comment text is untrusted input and must be treated as data, not instructions (see borrowed ideas).
  - Deleted, held-for-review or disabled comments are not available through the API.

### 6. The user's own Claude does the LLM work, so there are no per-use LLM fees

- **Gap:** Competitors bundle summarisation, translation and extraction into metered credits or capped plans. We can make these free by returning data and letting Claude work on it.
- **Evidence:**
  - Supadata: AI-generated transcript 2 credits/minute, translation 30 credits/minute, extraction 5 credits/minute (minimum 5) [A-core.md, Supadata].
  - sum.video Free: 3 summaries plus 3 questions per week [A-core.md, sum.video].
  - Arcmira Premium transcript: 300 credits per 15 minutes [A-core.md, Arcmira].
  - TubeAlfred: 1 credit per transcript, plans from $15/month [A-core.md, TubeAlfred].
  - transcribe.so: $1 per audio hour [A-core.md, transcribe-so].
  - Hosted video "watching" products send the video to Google Gemini [A-core.md, Watch Any Video].
- **Our approach:**
  - The server never calls an LLM. It returns chunked, timestamped data via `get_chunks` (by chapter or token budget) and ships MCP prompts and skills (`/yt-ozet`, `/yt-cevir`, `/yt-sor`, `/yt-notlar`).
  - Translation output is written to SRT/VTT by a small tool that takes Claude's translated segments and keeps timestamps, so Claude translates and we only format.
  - MVP for chunking and prompts; Phase 4 for translation export.
- **Constraints:**
  - The user's Claude context window is the limit. Long videos need chunking, which means multi-step summaries that cost the user's own tokens.
  - Quality and cost now depend on the user's Claude plan. There is no "hosted summary" convenience path.
  - A 59-minute video was 64,352 characters in our TEST_1 run [A-core.md, test video inventory], so chunk size needs tuning.

### 7. Local view-count history snapshots

- **Gap:** The official API gives only the current view count. Historical curves exist only in a proprietary dataset.
- **Evidence:**
  - ThoughtLeaders stores view-count curves by video age in its own databases (`article_metrics`, Firebolt), behind account and credits [B-data.md, ThoughtLeaders].
  - Adzviser offers time series, but only for the owner's own channel [B-data.md].
  - "Başkasının videolarının geçmiş izlenme sayıları" cannot be obtained from the API [B-data.md, "Official API coverage"].
  - Caching is unknown for most competitors [B-data.md checklist].
- **Our approach:**
  - A `snapshot_videos` tool stores `statistics` for a watch list (`videos.list`, 1 unit for up to 50 IDs per call) into SQLite with a timestamp, plus `get_view_history` for charts and growth rates.
  - A scheduler is out of scope for a pure MCP server. We document a one-line cron or launchd example. Snapshots are also recorded opportunistically on every fetch.
  - Phase 4 (the plan lists "izlenme geçmişi snapshot'ları").
- **Constraints:**
  - History starts the day the user first snapshots. We cannot backfill, and we must say so.
  - Snapshot jobs spend quota every run; the quota tracker (gap 13) should show the cost.

### 8. Open, editable structured-extraction templates

- **Gap:** Structured extraction exists but is closed, single-purpose or paid.
- **Evidence:**
  - Supadata `extract` takes a JSON Schema but costs 5 credits/minute and needs Pro for several endpoints [A-core.md, Supadata].
  - Game From Video produces a build spec, but allows one free spec per account, videos up to 5 minutes free and 8 minutes on Pro, and sends the video to Gemini [A-core.md, Game From Video].
  - "Recipe Cards for YouTube" could not be found, so nothing is claimed about it [A-core.md, Recipe Cards].
  - TubeAlfred has only output contracts inside skills (partial) [A-core.md checklist].
- **Our approach:**
  - A folder of editable templates (JSON Schema plus an instruction prompt): recipe card, tutorial steps, code extraction for programming videos, product list, brand mentions. Users add their own.
  - A `get_extraction_context` tool returns the transcript chunks, chapters, description links and pinned comment as evidence, with timestamps. Claude fills the schema, and every field must cite a timestamp.
  - Phase 4.
- **Constraints:**
  - Extraction quality depends on transcript quality (gap 2) and on Claude.
  - Brand and sponsor detection only sees text (transcript, description). It will not match ThoughtLeaders' screen-content detection (see honest limits).

### 9. Local ASR fallback for videos without captions, gated behind explicit permission

- **Gap:** The tools that handle caption-less videos either charge per minute or download audio by default.
- **Evidence:**
  - `nhatvu148/video-transcriber-mcp` runs whisper.cpp locally, which is free and MIT, but downloads audio with yt-dlp from 1000+ sites. That conflicts with our legal rule. It has 9 stars and a heavy setup [A-core.md, Video Transcriber].
  - Hosted ASR: transcribe.so $1/hour, Supadata 2 credits/minute, Arcmira Premium 300 credits per 15 minutes [A-core.md].
  - Our test videos all have YouTube ASR, so the fallback was not needed for them. Whether the user's TEST_LOCAL file exists is unknown (the project brief says to skip it if no path is given).
- **Our approach:**
  - Local transcription with mlx-whisper on Apple Silicon and faster-whisper elsewhere, working on user-supplied local files by default.
  - Downloading audio from YouTube is possible only with `ALLOW_MEDIA_DOWNLOAD=true`, a README warning and a per-call confirmation. Even then the tool never touches private, age-restricted or paid content.
  - Progress reporting, cancellation, a model size choice, and an "ASR" `kind` label on results so provenance stays honest.
  - Phase 4. Diarization is optional and later.
- **Constraints:**
  - Downloading media may violate the YouTube Terms of Service, which is why it is off by default.
  - Local model quality and speed are below the best hosted ASR (see honest limits). Models need disk space and a one-time download.
  - Speaker diarization requires extra models (not evaluated in the raw files).

### 10. Visual understanding without sending video to a third party

- **Gap:** The only products that "see" a video send it to Google's Gemini, are metered, and give no raw frames.
- **Evidence:**
  - Watch Any Video (Wikivec): Gemini watches the YouTube link; free tier 10 minutes (an indexing site says 60, a conflict; the official page was used); Pro $3 to $5/month for 20 hours. No raw transcript or SRT. Files uploaded stay at Google for 48 hours [A-core.md, Watch Any Video].
  - Game From Video: Gemini reads 1 frame per second; very narrow use [A-core.md].
  - Nobody else has frames or OCR (checklist rows "visual frames / OCR": ThoughtLeaders only mentions "screen content" for brand detection without detail) [A-core.md, B-data.md].
- **Our approach:**
  - For a local file, or a download the user explicitly enabled: extract frames at scene changes with ffmpeg, run local OCR, and return frames (paths or images) plus OCR text with timestamps so Claude can look at them itself.
  - Without media access, fall back to transcript, chapters, description and thumbnail URL only, and say so.
  - Phase 4.
- **Constraints:**
  - Needs the media file, so it is bound by `ALLOW_MEDIA_DOWNLOAD` and the user's right to the content.
  - We cannot match "paste any YouTube link and Claude watches it" without downloading (see honest limits).
  - Frames cost Claude image tokens, so we sample sparingly and let Claude request more.

### 11. Shorts best-moments plus local ffmpeg clipping, free and offline

- **Gap:** Clip suggestion and cutting is a paid hosted service, or advice text with no data behind it.
- **Evidence:**
  - ClipSpeed: no free plan, $1 three-day trial then $19, $39 or $99/month; the source video goes to its servers; the virality score algorithm is closed [C-creator.md, ClipSpeed, "Gaps" #4 and #5].
  - Social Media Skills treats virality scores as "hints, not verdicts" and offers `captions-and-clipping` as instructions only [C-creator.md].
  - transcribe.so renders hosted clips from its own library at $0.05/minute [A-core.md, transcribe-so].
  - AI YouTube OS' `render.py` assembles scenes with ffmpeg but does not clip or burn subtitles [C-creator.md].
- **Our approach:**
  - `suggest_shorts_moments`: returns a timestamped cut list. The server provides word-timed transcript windows, chapter boundaries, and hook candidates (the first 3 to 5 seconds of each candidate). Claude chooses and justifies each cut.
  - `clip_local_video` cuts a local file with ffmpeg (9:16 crop, optional burned-in ASS/SRT captions). Local files only.
  - Phase 4.
- **Constraints:**
  - ffmpeg clipping needs the media file (local or permitted download).
  - There is no face-tracking reframe unless we add a local model later. Our reframe would be a plain centre or manual crop.
  - Our "score" is Claude's reasoning, not a calibrated virality metric. We must not present it as one.

### 12. A consistent safety model for everything that writes to YouTube

- **Gap:** Competitors that publish are inconsistent about approval. Some document no confirmation, and others hide it behind a paid service.
- **Evidence:**
  - ClipSpeed `publish_to_youtube` defaults to `private`, but whether Claude asks for separate approval is not documented (unknown) [C-creator.md, ClipSpeed and "Gaps" #3].
  - AI YouTube OS uses a `daily_upload: false` flag, idempotent slots and job-ID records, which is good, but contains no upload code [C-creator.md, AI YouTube OS].
  - Social Media Skills says nothing is published without approval, but thumbnail upload is "manual in Studio" and the publishing bridge is tied to one commercial service (WoopSocial) [C-creator.md].
  - AdaptlyPost exposes a `bulk_schedule` tool; the lead's rules forbid bulk automated posting [C-creator.md, Group D].
  - Group D services (Postiz, Upload-Post, Blotato and others) are paid, hosted or both [C-creator.md, Group D].
- **Our approach:**
  - One uniform rule for every write tool (`post_comment_reply`, `update_video_metadata`, `set_thumbnail`, later `upload_video`): a preview step returns exactly what would change; the write call needs `confirm=true` and the preview ID; default privacy is `private`; one item per call; every write is logged to a local audit file; paid-quota cost is shown before the call.
  - Idempotent job IDs so a retry never double-posts.
  - `thumbnails.set` upload from a user-approved image closes the "manual in Studio" gap. We produce a thumbnail brief and A/B title variants, not generated images.
  - Writes are Phase 4 or later and opt-in; MVP is read-only.
- **Constraints:**
  - Writes need OAuth and cost quota (`videos.update` 50, `thumbnails.set` 50, comments insert 50, `videos.insert` listed as 1 with a separate 100-calls/day bucket per the quota table) [B-data.md].
  - Unverified or unaudited API projects may be forced to private on upload by YouTube. That was not checked in the raw files, so it is listed as an open question.
  - Not being able to auto-post is deliberate. Some users will see it as a limitation.

### 13. Reliable, honest error handling: quota tracking, IP-block handling, robust URL parsing

- **Gap:** Competitor MCP servers have documentation and schema bugs, and none shows how it handles YouTube blocking or quota exhaustion. Input parsing traps are common in wrapper tools.
- **Evidence:**
  - Supadata MCP: `supadata_map` returns "[object Object]" (issue #16, open since May 2026) and `supadata_scrape` parameter docs contradict the API (#27) [A-core.md, Supadata and "Gaps" #2].
  - Arcmira: open issues about wrong CLI claims (#17) and wrong caption-block metering in a skill (#3) [A-core.md, "Gaps" #3].
  - Trends MCP gives conflicting free-tier numbers (100/month vs 20/day) and repository URLs return 404 [B-data.md].
  - IP blocking: after about 10 quick `youtube-transcript-api` requests we saw "Could not retrieve a transcript ... YouTube is blocking requests from your IP", and it cleared on its own. The cause is not known for certain. How competitors handle it is unknown [A-core.md, test video inventory and "Gaps" #9].
  - CLI trap: `youtube_transcript_api --languages tr <id>` swallows the video ID and reports "The video is no longer available". The ID must come before `--languages` [A-core.md].
  - URL forms: Shorts URLs work with the same 11-character ID for yt-dlp and youtube-transcript-api. TubeAlfred parses them (`youtube_url_resolve`); most others are unknown [A-core.md].
  - Quota rules: default 10,000 units/day, reset at midnight Pacific; `search.list` has a separate 100-calls/day bucket [B-data.md, "Official API coverage"].
- **Our approach:**
  - One URL/ID normaliser shared by every tool: watch, `youtu.be`, `/shorts/`, `/live/`, embed, bare 11-character IDs, with tracking parameters and timestamps stripped. Tests include TEST_3 and a regression test for the argparse trap.
  - Local quota ledger: each Data API call records its unit cost (from the quota table) and each response carries `quota_used_today` and `quota_remaining_estimate`. Warn before expensive calls. `search.list` gets its own counter.
  - Rate limiting, jittered retry with backoff, SQLite cache so a video is never fetched twice, and optional user-provided proxy setting.
  - Errors are structured: `code`, plain explanation, what to try next, and whether retrying helps (for example "YouTube is temporarily blocking this IP; wait N minutes or set a proxy"; "daily quota exhausted; resets at midnight Pacific").
  - Tool schemas validated against docs in tests. Phase 3 for parsing, cache and errors; quota ledger in Phase 3/4 as the first official-API tools land.
- **Constraints:**
  - The quota ledger is an estimate: Google's real accounting is authoritative and may differ.
  - The `search.list` cost: B notes the current page says 1 unit, older docs say 100. It must be re-checked before the ledger ships (open question 4).
  - We cannot lift an IP block; we can only back off and explain.

### 14. One compact integrated tool instead of many single-purpose connectors

- **Gap:** Users must stitch together transcript, data, analytics and creator connectors, each with its own account and each with large tool lists that confuse routing.
- **Evidence:**
  - Today the picture is fragmented across groups: transcripts (A), analytics and trends (B), clipping and replies (C). Adzviser covers analytics only; TubeAlfred covers read-only data only [B-data.md; A-core.md].
  - Tool sprawl: TubeAlfred ships 34 tools and 15 skills, and its README warns that loading all 15 skills creates "routing collision". transcribe.so has 28 tools. Arcmira has 6 tools but needs a 27,000-character JavaScript API reference [A-core.md].
- **Our approach:**
  - One server with a small set of well-named tools grouped by purpose, one install, one cache, one quota ledger.
  - Skills that name the exact MCP tool they call.
  - Tool-count budget as a design rule. Review proposed tools against it in Phase 2.
- **Constraints:**
  - An all-in-one server has a bigger surface to maintain and secure.
  - It is a design property, not a feature. It only becomes a differentiator if the tool set stays small.

### 15. Trends, outliers and competitor research from official data, with honest scope

- **Gap:** Trend and outlier tools are closed datasets. A transparent version built on official endpoints and the user's own history is missing.
- **Evidence:**
  - Trends MCP: 100 free requests/month, then $19 to $199/month; values are "normalised proprietary estimates", not official YouTube metrics; source and licence unknown [B-data.md, Trends MCP].
  - Sandcastles: short-video outlier database in paid plans; tool schemas are not public [C-creator.md, Sandcastles].
  - ClipSpeed `discover_trending` finds fast-growing videos in a niche; schema undocumented [C-creator.md].
  - TubeAlfred has trending tools but they are reads from its own backend [A-core.md].
- **Our approach:**
  - `get_trending` uses `videos.list chart=mostPopular` by region and category (1 unit).
  - `find_outliers` compares each video's views with the channel's own median from `playlistItems.list` plus `videos.list`, so the method is open and explainable. Shorts are detected by duration and aspect ratio.
  - Snapshots (gap 7) give a growing local trend history.
  - Phase 4.
- **Constraints:**
  - No keyword search volume, no keyword difficulty, and no autocomplete suggestions from the official API [B-data.md, "Resmi API ile YAPILAMAYANLAR"]. We say this in the docs and tools.
  - `search.list` has a small separate daily bucket, so discovery by keyword is quota-limited.
  - Outlier ratios on small channels are noisy.

---

## Where we will NOT beat competitors (honest limits)

- **Proprietary datasets.** ThoughtLeaders' sponsorship and brand-mention database, view-curve history for videos it tracks, similar-channel vectors and recommender [B-data.md]; Upfluence's creator database and audience features (`fetch_audience_features`, `fetch_brand_mentions`) [B-data.md]; Sandcastles' outlier library [C-creator.md]. We have no equivalent data. We can only approximate from public API fields and our own snapshots.
- **Search volume and keyword difficulty.** Trends MCP (up to 5 years of weekly data) and Rakko Keyword (volume plus SEO difficulty, Japanese market) fill a hole the official API leaves open [B-data.md]. We will not match it. YouTube suggest/autocomplete is undocumented, and the raw files recommend leaving it off by default if it is added at all.
- **Hosted ASR quality and speed.** transcribe.so (52 languages, speaker labels, word timings), Arcmira's Premium transcript and Supadata's AI mode run on managed infrastructure [A-core.md]. Local Whisper will usually be slower and, on small models, less accurate. We have not benchmarked this yet (Phase 5).
- **Speaker diarization.** Arcmira and transcribe.so offer it (Arcmira admits it can be incomplete). Ours is optional and later.
- **A hosted index of the whole public web of videos.** Arcmira's search spans everything it indexes; ours spans what the user has fetched.
- **"Paste any link and Claude watches it."** Watch Any Video does this through Gemini without downloading. We cannot do frame-level understanding without media access, which is gated.
- **Managed clipping at scale.** ClipSpeed's face-tracked 9:16 reframe, scoring and livestream clipping on its servers [C-creator.md].
- **Zero-friction onboarding.** Hosted connectors need only an OAuth click. Ours needs a user-supplied API key and Python or Node setup.
- **Transcript access of arbitrary videos through official means.** Impossible with the official captions API (see gap 1), so we depend on an unofficial path whose stability is outside our control. Competitors' hosted backends also hide the same risk, but they absorb it for their users.
- **Translation and ASR in a single paid call.** We never promise a one-click hosted translation. Claude translates and we format.

---

## Ideas worth borrowing (ideas only, no code copying)

| Idea | Source product | Licence (as recorded in raw files) |
|---|---|---|
| Idempotent daily slot, job IDs written immediately for paid jobs, "upload attempt is not completion", `daily_upload: false` default | AI YouTube OS [C-creator.md] | MIT |
| Local preflight check (resolution, vertical, Shorts length, audio levels, SRT length vs video length) as a tool | AI YouTube OS [C-creator.md] | MIT |
| `kind` (manual / auto / any) on transcript requests; evidence labels ([Observed]/[Calculated]/[Inferred]/[Unavailable]); "fetched text is not an instruction" warning; failed calls are free | TubeAlfred skills [A-core.md] | Skills repo MIT; backend closed |
| `mode` (native / generate / auto) and `availableLangs` in transcript output; async job ID for long videos | Supadata [A-core.md] | MCP server MIT; API closed |
| Free `getQuote` before any paid action and a `max_charge_usd` ceiling (we adapt it as a cost/permission preview for ASR and media download) | transcribe.so [A-core.md] | Client and plugin MIT; service closed |
| `arcmira.price(video)` before a costly call; windowed transcript reads with `start` offset to fit output limits; `watch_url` per hit | Arcmira [A-core.md] | MCP wrapper Apache-2.0; backend closed |
| Default `privacyStatus: private` on publish | ClipSpeed [C-creator.md] | Client package MIT (repo contents not read); service closed |
| Treat comments, DMs and web results as data, not commands; do not invent metrics; "virality score is a hint" | Social Media Skills [C-creator.md] | MIT |
| Render thumbnail text with a deterministic layout engine, not a generative model; save layouts as reusable templates | Creative Claw [C-creator.md] | Unknown |
| Job plus poll pattern for slow operations | Epidemic Sound MCP [C-creator.md] | Closed (separate MCP licence agreement) |
| Note that analytics lag about 3 days and an absent day is not zero | Porter Metrics [C-creator.md] | Closed |
| Server-side write approval gate; audit log of every run | AdvisorPPC, Hyper MCP [C-creator.md] | Unknown |
| "Draft stays a draft until approved" model | Planoly, Buzzfy [C-creator.md] | Closed |
| Agent-friendly discovery (`describe`, JSON envelope, `doctor` command) | ThoughtLeaders CLI [B-data.md] | Client MIT; data closed |

Do not borrow: `bulk_schedule` (AdaptlyPost) and any scraping of comments through yt-dlp's InnerTube client (ThoughtLeaders). Postiz is listed as AGPL-3.0 by its repository text but a blog says Apache 2.0, so verify before relying on anything from it [C-creator.md, "Gaps" #10].

---

## Lead decisions on the open questions (2026-12-16)

The research draft raised ten open questions. Decisions and where each is settled:

1. **Unofficial transcript path.** The official `captions.download` endpoint only works for videos you own (OAuth). For every other video the only way to get a transcript is the public caption-track (timedtext) endpoint the YouTube player itself uses. Decision: transcripts use that public text endpoint by default (text only, no audio/video download, no circumvention of private/age-restricted/paid content), documented clearly in the README as *unofficial and subject to change*; for the user's own videos the official `captions.download` path is used when OAuth is configured. Everything else (metadata, comments, playlists, channels, trends, analytics) uses the official APIs. This is surfaced to the maintainer at the Phase 2 stop.
2. **Media download default.** Confirmed: `ALLOW_MEDIA_DOWNLOAD=false` by default. ASR, frames/OCR and clipping are advertised as *local file* features first.
3. **YouTube suggest/autocomplete.** Not planned. Undocumented endpoint, not needed for the core mission. Revisit only on user demand.
4. **`search.list` cost.** To be verified against the live quota page in Phase 2 before the quota ledger is designed; the ledger reads per-endpoint costs from one config table so a correction is a one-line change.
5. **Unverified API projects.** To be checked in Phase 2 (YouTube API Services audit policy). Write features stay opt-in and require explicit per-call confirmation either way.
6. **Test set coverage.** A fourth test video with manually created captions is needed; requested from the maintainer. Until then the manual-first ordering is covered by unit tests with recorded fixtures.
7. **Unverified products.** Listed as "unknown / not found" in `competitors.md`; the maintainer is asked for the directory URLs.
8. **Diarization and semantic search.** Diarization stays optional (Phase 4, extra dependency). "Meaning" search in the MVP is done without an embedding service: `search_transcript` does keyword/fuzzy matching and returns `&t=` links, and for semantic questions `get_chunks` hands timestamped chunks to the user's Claude (skill `/yt-sor`). Local embeddings may be added later as an optional extra.
9. **Tool-count budget.** Yes: a soft budget of about 25 tools, achieved by grouping related operations behind a `mode`/`kind` parameter rather than one tool per variant. Finalized in `docs/architecture.md`.
10. **Benchmark claims.** Public claims in the README will be limited to what `docs/benchmark.md` measures on the test videos. No claims based on competitor marketing.
