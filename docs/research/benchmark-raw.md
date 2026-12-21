# Benchmark raw research (Phase 5, research half)

Date: 2026-12-16. Scope: competitors from Groups A, B and C of `competitors.md` (Group D excluded). Purpose: raw, honest inputs for the benchmark; no ranking.

## Method and legend

- Every cell ends with `[tested]` or `[docs]` plus a source. `[tested]` means something was run or fetched live today; `[docs]` means a vendor page, README or third-party page was read. No account was created, no key used, no media downloaded. Hosted MCP behaviour was not run (OAuth/keys needed); the only `[tested]` facts are the two local CLI runs in the baselines section.
- `unknown` = could not verify. `P1` = Phase 1 note in `competitors.md`. "same as P1" = page re-fetched, nothing differing found.
- Our system (for comparison): 21-22 tools planned in `docs/architecture.md` section 4 (real names in `src/youtube_super_mcp/tools/*.py`: get_video_info, list_transcript_languages, get_transcript, search_transcript, get_chunks, server_status, export_subtitles, transcribe_local, download_media, list_videos, get_channel_info, index_videos, search_library, get_comments, post_comment_reply, extract_frames, get_moment_signals, cut_clips, get_trending, track_stats, my_channel_analytics). Local, open source, free.
- Competitors re-checked on the web today: 19 (MSApps, TubeAlfred, sum.video, Arcmira, Supadata, Video Transcriber, transcribe-so, HappyScribe (third-party only), Watch Any Video, Game From Video, ThoughtLeaders, Adzviser, Trends MCP, Upfluence, Rakko, ClipSpeed, Sandcastles, Creative Claw, Epidemic Sound). Not re-checked (carried from P1, marked): AI YouTube OS, Social Media Skills, AITOPIA. Not found in P1 (not retried): Recipe Cards, Abracadabrax, ReplyTide.

## 1. Table

Columns: competitor | price today | languages | ASR | source transparency | formats/links | account/key | local? | changed since P1 | evidence.

### Group A

| competitor | price today | languages | ASR | source transparency | formats/links | account/key | local? | changed since P1 | evidence |
|---|---|---|---|---|---|---|---|---|---|
| YouTube Transcriber (MSApps) | free, MIT | "any language YouTube generates captions for" (no count) | no (needs existing captions) | partly: says auto-generated or manual captions work; does not label output | timestamped transcript saved as formatted document; no SRT/VTT/JSON listed; no deep links stated | no key; needs Claude in Chrome extension | runs in user's browser via extension | no (same as P1) | [docs] https://github.com/MSApps-Mobile/claude-plugins/tree/main/plugins/youtube-transcriber |
| TubeAlfred | Free 50 credits/mo (60 req/min); Creator Plus $15/mo 5,000 credits; Creator Pro $29/mo 12,000; packs 39k/$69, 69k/$99, 249k/$249, 1M/$699 (no expiry); transcript 1 credit, unavailable transcript free | unknown (pricing page lists none) | unknown (page silent; P1 says `kind` manual/auto/any, no ASR found) | P1: `kind` manual/auto/any parameter; repo README today does not state it (claims tagged Observed/Inferred/Calculated/Unavailable) | default is summary with `[Observed HH:MM:SS]` citations; raw segments on request; other formats unknown | account (OAuth) or API key; free tier needs no card | no, hosted (skills repo MIT, backend closed) | pricing same as P1; v2.0.4 removed per-skill `apiKey` settings and aliases `yt`, `youtube-api`, `youtube-data` | [docs] https://tubealfred.com/pricing.md ; https://github.com/tubealfred/youtube-skills |
| sum.video (Questly) | Free forever: 3 summaries + 3 chats/week; Pro price not shown on page (annual with 15-day trial, monthly); Transcript API price not on page today (P1: from $0.030/video) | 75 (summaries) | unknown | unknown | summaries, chapters, key moments (linked, per P1); formats unknown | account (OAuth) | no, hosted | Transcript API price no longer visible on pricing page; Pro price still not shown | [docs] https://sum.video/en/pricing |
| Arcmira | Pricing page returned HTTP 403 today. llms.txt: Free 300 credits/mo (P1 said 1,000), newest 30 days withheld, premium transcripts included; Pro (7-day trial), Pro+, Ultra prices not on page (P1: $20/$60/$200). Metering: captions read 4 credits per 15 min; premium transcript 300 credits per 15 min; search 4 credits/passage past 5 | `language` parameter exists, no list | yes: `quality: "premium"` starts transcription if none exists; engine and accuracy not named | `source` field and filter exist; values not documented; speaker labels shown where known ("may be incomplete") | JSON + lines `[second] Speaker: words`; `watch_url`, `start_seconds` in results (deep-link capable); 12,000 char windows | OAuth or `arc_sk_` key; account | no, hosted index (MCP wrapper Apache-2.0) | free credits 300 vs 1,000 in P1 (conflict between sources, unresolved); 7-day dedupe cache | [docs] https://github.com/arcmira/mcp ; https://arcmira.com/llms.txt ; pricing page 403 |
| Supadata | Free 100 credits/mo (1/s); Basic $5/mo (300, annual billing $60/yr); Pro $17/mo (3,000); Mega $47 (30,000); Giga $297 (300,000); Supa $897 (1M); Enterprise custom. Native transcript 1 credit; AI-generated 2 credits/min of video; translation 30 credits/min of transcript. Batch and translate endpoints need Pro+ | `lang` ISO 639-1; falls back to first available and lists `availableLangs`; count unknown | yes: `mode=generate` (or `auto` fallback); language is video's own | no: docs say no response field marks native vs generated (but mode tells what was requested) | `text=true` string, or segments with `offset`/`duration` in ms; no SRT/VTT stated; no deep links stated | account + API key (free tier no card) | no, hosted | Basic is annual-only at $5/mo; Giga now 300,000 credits; otherwise same | [docs] https://supadata.ai/pricing ; https://docs.supadata.ai/youtube/get-transcript |
| Video Transcriber (assumed nhatvu148) | free, MIT | 90+ via Whisper, auto-detect | yes, local whisper.cpp; also needs yt-dlp audio download | n/a (always ASR) | TXT, JSON, Markdown; timestamps not mentioned; no SRT | no account, no key | yes (or optional remote Whisper URL) | no; claims whisper.cpp 4-10x faster than Python openai-whisper (relative claim only, no absolute latency) | [docs] https://github.com/nhatvu148/video-transcriber-mcp |
| transcribe-so | Pay-as-you-go $1/audio hour, $3 free credit no card; Free plan max file 1.5 h; Starter $9/mo 20 h; Pro $19/mo 50 h; Business $49/mo 140 h; Enterprise from $0.49/h; clips $0.05/min; translation 60/300/1,200/3,000 min per month by plan | 52 languages and dialects | yes (core product) | n/a (ASR; P1 notes speaker labels and word timing) | P1: SRT/VTT/JSON, word timing, speaker labels; no deep-link claim found | account (OAuth) or `tsk_live_*` key | hosted service; local stdio proxy only (P1 tested: keyless `npx transcribe-so mcp` lists 28 tools, quote call asks for key) | pricing same as P1; no speed claim published on page | [docs] https://transcribe.so/pricing ; [tested in P1] stdio probe |
| HappyScribe | Official pages blocked (403 in P1). Third-party (Sonix, a competitor) reports: free 10-min trial; Basic $17/mo 120 AI min; Pro $29/mo 600; Business $89/mo 6,000; overage $0.20/min; human from $2.00/min. Unverified | unknown (no reliable count; P1 snippet: 150+) | yes (AI transcription is the product) | unknown | unknown | account (OAuth) | no, hosted | unverified | [docs] third-party only: https://sonix.ai/resources/happy-scribe-pricing/ |
| Watch Any Video | Free: 10 min of video total; Pro yearly $3/mo ($36/yr, 7-day trial with 30 min), 20 h/mo; monthly price not stated on page (P1 said $5); extra 10 h for $5 | page does not state video languages (UI: EN/ES/PT/FR) | yes, via Gemini watching the video (P1) | n/a | P1: timestamped answers; formats unknown | account (OAuth); no API key stated | no, hosted | monthly price now unstated; follow-ups cost no minutes; only speed claim "follow-ups ~2 s", none for first watch | [docs] https://watchanyvideo.com/pricing |
| Game From Video | Free: 1 spec per account (lifetime), videos up to 5 min; Pro $6.58/mo or $79/yr, 20 specs/mo, up to 8 min, 7-day card trial with 5 specs | unknown | n/a (Gemini visual analysis) | n/a | game spec output, timestamped (P1) | account | no, hosted | monthly equivalent shown as $6.58 | [docs] https://gamefromvideo.com/pricing |

### Group B

| competitor | price today | languages | ASR | source transparency | formats/links | account/key | local? | changed since P1 | evidence |
|---|---|---|---|---|---|---|---|---|---|
| ThoughtLeaders `tl` | credits per query (weekly credits + 5-hour session limits); `db pg` per row (default 1.0/row), recommender 25 credits flat, `channels-with-tag` 1 credit/result, `--pricing` preview 1 credit; plan prices unknown | unknown | unknown (P1: transcripts indexed in Elasticsearch) | unknown | JSON/CSV/MD (P1) | account; OAuth, device code or API key | CLI local, data hosted | none found; no release version visible | [docs] https://github.com/thoughtleaders-io/thoughtleaders-cli |
| Adzviser | Starter $48.99/mo (3 data sources); Growth $148.99/mo (7); Enterprise custom; 14-day trial; yearly ~10% off | n/a (analytics) | n/a | n/a | metrics/dimensions via MCP; P1: 38 metrics, 34 dimensions | account; OAuth to own channel | no, hosted | P1 "$0.99 trial" not seen on pricing page; 14-day trial shown instead | [docs] https://adzviser.com/pricing |
| Trends MCP | Free 100 req/mo; Starter $19 (1,000); Pro $49 (5,000); Business $199 (25,000); pay-as-you-go packs from $15 | n/a | n/a | n/a | time series, growth, top trends; page says 5 tools, names 3 | sign-in account or free Bearer key | no, hosted | pay-as-you-go packs now shown; yearly 2 months free | [docs] https://trendsmcp.ai |
| Upfluence | no MCP price stated; account required; beta, access on request | n/a | n/a | n/a | tools: 9 read (search, fetch_influencer_from_id, fetch_audience_features, fetch_brand_mentions, ...) + 6 write (shortlist, approve, reject, send emails, reply) | Upfluence account, OAuth, no key; `https://mcp.upfluence.co/mcp` | no, hosted | beta + tool list "expected to change" | [docs] https://docs.upfluence.co/docs/mcp |
| Rakko Keyword MCP | MCP needs Standard plan or higher, 2,475 yen/mo; API key issued for plans from 2026-02-25 onward | Japanese-focused | n/a | n/a | 20+ SEO functions incl. monthly search volume (paid) | Rakko ID + API key + paid plan | no, hosted | MCP announced 2026-05-28 (press release) | [docs] https://prtimes.jp/main/html/rd/p/000000066.000040858.html |

### Group C

| competitor | price today | languages | ASR | source transparency | formats/links | account/key | local? | changed since P1 | evidence |
|---|---|---|---|---|---|---|---|---|---|
| AI YouTube OS | free plugin (carried from P1; not re-checked) | n/a | n/a | n/a | local ffmpeg production/preflight | none | yes | not re-checked | [docs] P1 only |
| ClipSpeed | no free plan; $1 3-day trial (30 min watermark-free, sources up to 30 min); Starter $19/mo, Pro $39, Ultra $99; annual 25% off; API key needs plan with API (free account gets 403) | unknown | n/a (clipping) | n/a | clips; `publish_to_youtube` defaults private; 10 tools (4 livestream) | account; claude.ai connector OAuth, no key | no, hosted | tool count now 10 (P1 listed fewer); no quantified speed claim | [docs] https://www.clipspeed.ai/mcp/claude-ai.html |
| Sandcastles | MCP included in Pro/Visionary/Titan, Starter must upgrade; amounts unknown; analysing a video not in library = 1 credit, questions free | unknown | unknown | unknown | research database; tool names unpublished | paid account | no, hosted | none | [docs] https://sandcastles.ai/mcp |
| Social Media Skills | free skills (carried from P1; not re-checked) | n/a | n/a | n/a | instructions only | publishing needs WoopSocial | yes (skills) | not re-checked | [docs] P1 only |
| AITOPIA | unknown (not re-checked) | unknown | unknown | unknown | unknown | unknown | unknown | not re-checked | [docs] P1 only |
| Creative Claw | no subscription; $10 = 1,000 credits, no expiry; 100 free credits, no card; $100 pack = team up to 20 | unknown | n/a | n/a | thumbnails, voiceover (20 credits/1,000 chars), video | account | no, hosted | none | [docs] https://creativeclaw.co |
| Epidemic Sound | free account can search/preview; downloads need paid subscription; adaptation spends quota | n/a | n/a | n/a | server `https://mcp.epidemicsound.com/mcp-service/mcp`; OAuth (allowlisted clients) or account API key (Claude Code needs the key); edits capped 5 min (beta) | account; key valid one year | no, hosted | Claude directory connector lacks voiceover/adaptation tools; edits beta | [docs] https://developers.epidemicsound.com/docs/mcp/ |

## 2. Runnable baselines (no account, no key)

Both were run today for listing only (no video/audio download). Test video: `dQw4w9WgXcQ` (public).

### B1. `youtube-transcript-api` CLI (transcripts, no ASR, no key)

- Run without installing: `uvx --from youtube-transcript-api youtube_transcript_api --list-transcripts <VIDEO_ID>` [tested]. Output: sections `(MANUALLY CREATED)`, `(GENERATED)`, `(TRANSLATION LANGUAGES)` with codes and `[TRANSLATABLE]` flags. For the test video: manual en, de-DE, ja, pt-BR, es-419; generated en; translation list of about a dozen languages shown (output truncated to 25 lines by tester).
- Fetch text: `uvx --from youtube-transcript-api youtube_transcript_api <VIDEO_ID> --languages en` (plain output); `--format json` for JSON; `--exclude-generated` / `--exclude-manually-created` to force manual or auto; `--languages en --translate de` for translation [docs] https://github.com/jdepoix/youtube-transcript-api (fetch command itself not run). Library formatters also include SRT and WebVTT (library only, not CLI per the README). Timing: wrap the command with `time` for latency. Known risk: YouTube blocks cloud/IP-heavy use (`RequestBlocked`); MIT license.
- Measures: availability, manual/auto distinction, language count, latency, output shape.

### B2. `yt-dlp --list-subs` (metadata only, no download)

- `uvx yt-dlp --list-subs --skip-download "https://www.youtube.com/watch?v=<VIDEO_ID>"` [tested]. Prints "Available automatic captions" and subtitle tables (language, formats vtt/srt/ttml/srv3/srv2/srv1/json3; auto-translated entries appear as `xx-en`, "from English"). Emits a warning that no JavaScript runtime (deno) was found; listing still worked. Do not add `--write-subs` unless the tester accepts fetching caption files (captions are text, not media; still not run by us).
- Measures: the track list and format variety as YouTube exposes it.

### B3 (candidates, not run)

- `yt-mcp-server` (PyPI 0.1.2, zero-config, yt-dlp based, search/transcripts/channels, per its description; license field empty on PyPI): `uvx yt-mcp-server` [docs] https://pypi.org/project/yt-mcp-server/ ; tool names unknown.
- `youtube-context-mcp` (PyPI 0.6.0, MIT, Python 3.12+, wraps youtube-transcript-api + yt-dlp, transcripts/deep links/metadata): `uvx youtube-context-mcp` [docs, PyPI JSON metadata fetched; tool names and run command not verified]. Tester should confirm with `tools/list` over stdio.
- `video-transcriber-mcp` (ASR, local): `npx -y video-transcriber-mcp`; requires yt-dlp audio download, so excluded from our run rules.

## 3. Where they beat us (honest)

1. Hosted ASR for any public video without captions: Supadata `mode=generate` at 2 credits/min [docs: https://supadata.ai/pricing]; Arcmira premium; Watch Any Video (Gemini). We do ASR only on local files or opt-in downloads (architecture section 4).
2. Zero-setup hosted use: OAuth/API key in a browser connector, no Python, no yt-dlp; free tiers (Supadata 100, TubeAlfred 50, Arcmira 300 credits/mo) [docs, links above].
3. Speaker labels: Arcmira shows `Speaker:` per line (incomplete per its docs) [docs: https://github.com/arcmira/mcp]; transcribe-so lists speaker labels (P1). Ours is opt-in diarization only.
4. Cross-video indexed search at scale: Arcmira's index of many programs (claims 59.7x fewer tokens per answer, 1,606 episodes; vendor claim, unverified) [docs: https://arcmira.com/llms.txt]; ours indexes only what the user fetches.
5. Search volume / trend data: Trends MCP (52 sources, years of history), Rakko search volume (Japanese), ThoughtLeaders sponsorship/channel databases, Adzviser multi-source analytics [docs, links above]. Our design marks search volume impossible with official APIs.
6. Translation as a service: Supadata 30 credits/min, transcribe-so monthly translation minutes, sum.video 75 languages [docs]. Ours delegates translation to the user's Claude.
7. Polished UI/ecosystem: sum.video web app, Chrome extension and mobile apps; Watch Any Video and Game From Video web products [docs: https://sum.video/en/pricing]. We are an MCP server only.
8. Async jobs for long media with documented behaviour (Supadata 202 after 20 min, polling) [docs: https://docs.supadata.ai/youtube/get-transcript].

Where we are not behind, for balance (design claims, unmeasured): free and local, quota-free caption listing, manual/auto/ASR labelled per transcript, `&t=` deep links. Phase 5 must measure these, not assume them.

## 4. Unknown / could not verify

- TubeAlfred: supported languages, ASR behaviour, whether output labels manual vs auto (README silent today); latency.
- sum.video: Pro price, Transcript API price today (not on pricing page), transcript formats, ASR.
- Arcmira: current free credits (300 vs P1 1,000), paid plan prices (pricing page 403), ASR engine, language list, `source` field values.
- Supadata: language count, source field (docs say absent), SRT/VTT.
- HappyScribe: all official data (blocked); third-party figures only; language count; YouTube support; tool list.
- Watch Any Video: video languages, monthly price, first-watch latency, any-public-video guarantee, output formats.
- Game From Video: languages, latency.
- ThoughtLeaders: plan prices, transcript languages, release version.
- Upfluence, Sandcastles: prices and tool/plan detail.
- Rakko: whether YouTube suggest is exposed through MCP; tool list.
- Trends MCP: names of 2 of 5 tools; YouTube data depth.
- AITOPIA, Social Media Skills, AI YouTube OS: not re-checked today.
- Recipe Cards, Abracadabrax, ReplyTide: not found in P1, not retried.
- No competitor latency was measured; only published claims exist (Video Transcriber relative 4-10x vs Python Whisper; Watch Any Video follow-ups ~2 s; Supadata AI generation up to ~100 s before async). No hosted MCP tool was executed.
- `yt-mcp-server` and `youtube-context-mcp`: tool names, license (first), run command (second), and actual no-key behaviour unverified.
