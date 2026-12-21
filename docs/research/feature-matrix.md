# Feature matrix

Date: 2026-12-16. Rows are features; columns are every Group A, B and C product from `competitors.md` (Group D is out of scope), and the last column is this project's plan.

## Legend

Cell values for competitors: ✅ yes, ◐ partial, ❌ no, ? unknown.

- Values come from the feature checklists in the three raw reports. Where a product was not in a group's checklist for a feature, the value was derived only when the product's section text (for example a complete tool inventory) makes it explicit; otherwise it is `?`.
- Most values are from documentation, not from running the product (see "Test result" in `competitors.md`). The three test videos could not be run through any competitor.
- `Requires account / API key`: ✅ means an account or key is required; ❌ means none is needed; ◐ means partial or depends on third-party tools.

Values for "Our system" (from the project brief, phases 3 and 4):

- `MVP`: planned for Phase 3.
- `P4`: planned for Phase 4.
- `opt-in`: Phase 4 but off by default (media download or ASR on downloaded/local media, OAuth).
- `no`: not planned.
- `impossible*`: not achievable with the official APIs.

Column abbreviations:

| Abbrev. | Product | Group |
|---|---|---|
| MSA | YouTube Transcriber (MSApps) | A |
| TA | TubeAlfred | A |
| SV | Video Summarizer / sum.video (Questly) | A |
| ARC | Arcmira | A |
| SUP | Supadata | A |
| VT | Video Transcriber (assumed nhatvu148) | A |
| TSO | transcribe-so | A |
| HS | HappyScribe | A |
| WAV | Watch Any Video | A |
| GFV | Game From Video | A |
| RC | Recipe Cards for YouTube (not found) | A |
| TL | ThoughtLeaders | B |
| ADZ | Adzviser YouTube | B |
| TMC | Trends MCP | B |
| UPF | Upfluence | B |
| RKK | Rakko Keyword | B |
| AYT | AI YouTube OS | C |
| ABX | Abracadabrax Thumbnail Maker (not found) | C |
| CS | ClipSpeed | C |
| SC | Sandcastles | C |
| RT | ReplyTide (not found) | C |
| SMS | Social Media Skills | C |
| AIT | AITOPIA | C |
| CC | Creative Claw | C |
| ES | Epidemic Sound | C |

## Matrix

| Feature | MSA | TA | SV | ARC | SUP | VT | TSO | HS | WAV | GFV | RC | TL | ADZ | TMC | UPF | RKK | AYT | ABX | CS | SC | RT | SMS | AIT | CC | ES | Our system |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Transcript** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |
| Transcript fetch | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ◐ | ❌ | ❌ | ? | ◐ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ◐ | ? | ? | ❌ | ◐ | ❌ | ❌ | MVP |
| Manual-vs-auto caption preference | ❌ | ✅ | ? | ? | ◐ | ❌ | ❌ | ? | ❌ | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ? | ? | ? | ❌ | ? | ❌ | ❌ | MVP |
| Language selection | ❌ | ✅ | ◐ | ✅ | ✅ | ✅ | ✅ | ? | ? | ❌ | ? | ? | ❌ | ❌ | ❌ | ◐ | ❌ | ? | ? | ? | ? | ❌ | ? | ◐ | ❌ | MVP |
| Timestamps | ✅ | ✅ | ✅ | ✅ | ✅ | ? | ✅ | ? | ✅ | ✅ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ◐ | ? | ? | ❌ | ? | ❌ | ❌ | MVP |
| SRT / VTT / JSON formats | ❌ | ◐ | ◐ | ◐ | ◐ | ? | ✅ | ? | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ◐ | ◐ | ? | ? | ? | ? | ❌ | ? | ❌ | ❌ | MVP |
| Translation | ❌ | ❌ | ✅ | ✅ | ✅ | ? | ✅ | ◐ | ? | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ? | ? | ? | ◐ | ? | ◐ | ❌ | MVP (`/yt-cevir` skill, done by the user's Claude); timestamp-preserving SRT/VTT export P4 |
| Search inside one transcript | ❌ | ❌ | ◐ | ◐ | ❌ | ❌ | ✅ | ? | ◐ | ◐ | ? | ◐ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ? | ? | ❌ | ? | ❌ | ❌ | MVP |
| Search across videos | ❌ | ❌ | ◐ | ✅ | ❌ | ❌ | ◐ | ? | ❌ | ❌ | ? | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ? | ? | ❌ | ? | ❌ | ❌ | P4 |
| Chapters | ❌ | ? | ✅ | ? | ? | ❌ | ✅ | ? | ❌ | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ? | ? | ◐ | ? | ❌ | ❌ | MVP |
| Chunking for LLM | ❌ | ❌ | ? | ◐ | ◐ | ❌ | ❌ | ? | ❌ | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ? | ? | ❌ | ? | ❌ | ❌ | MVP |
| **Metadata & discovery** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |
| Video metadata | ◐ | ✅ | ? | ◐ | ✅ | ❌ | ◐ | ❌ | ❌ | ❌ | ? | ✅ | ◐ | ❌ | ? | ❌ | ❌ | ? | ◐ | ◐ | ? | ❌ | ? | ❌ | ❌ | MVP |
| Shorts URL support | ? | ✅ | ? | ? | ? | ? | ? | ? | ✅ | ? | ? | ? | ? | ❌ | ? | ❌ | ❌ | ? | ? | ? | ? | ❌ | ? | ❌ | ❌ | MVP |
| Playlist / channel listing | ✅ | ✅ | ✅ | ◐ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ◐ | ◐ | ❌ | ◐ | ❌ | ❌ | ? | ❌ | ◐ | ? | ❌ | ? | ❌ | ❌ | P4 |
| Trends | ❌ | ✅ | ❌ | ◐ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ◐ | ❌ | ✅ | ❌ | ◐ | ❌ | ? | ✅ | ✅ | ? | ◐ | ? | ❌ | ❌ | P4 |
| Keyword / SEO research | ❌ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ◐ | ❌ | ◐ | ❌ | ✅ | ? | ? | ? | ? | ? | ◐ | ? | ❌ | ❌ | P4 (suggestions only); volume data impossible* |
| Creator discovery | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ✅ | ❌ | ❌ | ✅ | ❌ | ❌ | ? | ❌ | ✅ | ? | ? | ? | ❌ | ❌ | no |
| **Comments** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |
| Comments fetch | ❌ | ✅ | ✅ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ◐ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ❌ | ? | ❌ | ❌ | P4 |
| Comment theme / sentiment grouping | ❌ | ◐ | ◐ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ◐ | ? | ❌ | ❌ | P4 |
| Reply drafts | ❌ | ? | ? | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ✅ | ? | ❌ | ❌ | P4 |
| Auto-reply that writes to YouTube | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ◐ | ❌ | ❌ | ? | ❌ | ❌ | ? | ❌ | ? | ❌ | ❌ | no (by design) |
| **Audio / visual** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |
| Audio ASR for no-caption videos | ❌ | ❌ | ? | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ◐ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ◐ | ◐ | ? | ❌ | ◐ | ❌ | ❌ | P4 for local files; opt-in (`ALLOW_MEDIA_DOWNLOAD`) for downloads |
| Speaker diarization | ❌ | ❌ | ❌ | ✅ | ? | ❌ | ✅ | ? | ? | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ? | ? | ? | ❌ | ? | ❌ | ❌ | opt-in |
| Visual frames / OCR | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ✅ | ✅ | ? | ◐ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ◐ | ◐ | ? | ❌ | ? | ❌ | ❌ | P4 for local files; opt-in (`ALLOW_MEDIA_DOWNLOAD`) for downloads |
| **Structured output** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |
| Summaries | ❌ | ✅ | ✅ | ❌ | ◐ | ❌ | ✅ | ? | ✅ | ◐ | ? | ◐ | ❌ | ❌ | ❌ | ◐ | ❌ | ? | ◐ | ◐ | ? | ❌ | ? | ❌ | ❌ | MVP (skills; summarising is done by the user's Claude) |
| Structured extraction templates | ❌ | ◐ | ◐ | ◐ | ✅ | ❌ | ◐ | ❌ | ❌ | ✅ | ? | ◐ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ◐ | ◐ | ? | ❌ | ? | ❌ | ❌ | P4 |
| Brand / sponsor mention detection | ❌ | ? | ? | ✅ | ? | ❌ | ❌ | ? | ❌ | ❌ | ? | ✅ | ❌ | ❌ | ✅ | ❌ | ❌ | ? | ❌ | ? | ? | ? | ? | ❌ | ❌ | P4 |
| **Creator** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |
| Best-moments for Shorts | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | ? | ? | ❌ | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ✅ | ❌ | ? | ◐ | ❌ | ❌ | ❌ | P4 |
| Shorts clipping | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ◐ | ? | ✅ | ❌ | ? | ❌ | ? | ❌ | ❌ | opt-in (local files only) |
| Burned-in captions | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ✅ | ? | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ✅ | ? | ? | ◐ | ? | ❌ | ❌ | no |
| Thumbnail generation / brief | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ✅ | ◐ | ✅ | ❌ | P4 (brief only; no image generation) |
| SEO title / description / tags | ❌ | ✅ | ? | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ? | ? | ❌ | ❌ | ? | ◐ | ? | ◐ | ❌ | ? | ✅ | ? | ❌ | ❌ | P4 |
| Script writing | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ | ✅ | ? | ✅ | ? | ◐ | ❌ | no |
| Upload / publish | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ◐ | ❌ | ◐ | ◐ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ◐ | ? | ✅ | ❌ | ? | ◐ | ❌ | ❌ | ❌ | no |
| Scheduling | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ❌ | ❌ | ❌ | ❌ | ❌ | ◐ | ? | ◐ | ❌ | ? | ◐ | ❌ | ❌ | ❌ | no |
| **Analytics** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |
| Own-channel analytics | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | ◐ | ? | ❌ | ❌ | ? | ◐ | ? | ❌ | ❌ | opt-in (OAuth) |
| View-count history snapshots | ❌ | ❌ | ? | ? | ❌ | ❌ | ❌ | ? | ❌ | ❌ | ? | ✅ | ◐ | ❌ | ? | ❌ | ◐ | ? | ❌ | ? | ? | ? | ? | ❌ | ❌ | opt-in (OAuth) |
| **Platform** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |
| Caching | ❌ | ? | ◐ | ✅ | ◐ | ◐ | ✅ | ✅ | ✅ | ✅ | ? | ? | ? | ? | ? | ? | ◐ | ? | ? | ◐ | ? | ❌ | ? | ❌ | ❌ | MVP (SQLite; see note 3) |
| Works free / local | ✅ | ◐ | ◐ | ◐ | ◐ | ✅ | ◐ | ❌ | ◐ | ◐ | ? | ❌ | ❌ | ◐ | ❌ | ◐ | ◐ | ? | ❌ | ❌ | ? | ◐ | ? | ❌ | ❌ | MVP |
| Open source | ✅ | ◐ | ❌ | ◐ | ◐ | ✅ | ◐ | ❌ | ❌ | ❌ | ? | ◐ | ❌ | ❌ | ❌ | ❌ | ✅ | ? | ◐ | ❌ | ? | ✅ | ? | ? | ❌ | MVP (MIT) |
| Requires account / API key | ❌ | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ | ? | ✅ | ✅ | ✅ | ✅ | ✅ | ◐ | ? | ✅ | ✅ | ? | ◐ | ? | ✅ | ✅ | user's own YouTube API key (OAuth only for opt-in own-channel features) |

Notes on the table:

1. `impossible*`: search volume, keyword difficulty and YouTube search-suggest data are not available from the official YouTube Data API or Analytics API. Trends MCP and Rakko Keyword fill this gap with proprietary data. Our "Keyword / SEO research" cell covers only suggestions built from official API data (titles, tags, categories). Search-volume data is impossible* for us.
2. Translation row: for Social Media Skills and Creative Claw the ◐ refers to voice dubbing or voiceover language, as stated in the raw report, not transcript translation.
3. Caching: SQLite caching is specified in the Phase 2 architecture of the project brief rather than in the Phase 3 list; it is marked MVP as the intended first release behavior.
4. Abracadabrax "Thumbnail generation / brief": the raw report says "yes by name, not verified", so it is shown as `?`.
5. "Own-channel analytics" for AI YouTube OS and Social Media Skills (◐) means manual metric logging or reading from YouTube Studio, not API access.
6. Columns RC, ABX and RT are products that could not be found (see `competitors.md`); their `?` cells reflect that.
7. A "Creator discovery" `no` for our system means it is not planned in the project brief, even though it could be built from official search and channel endpoints.
8. Brand/sponsor detection (P4) is listed under structured extraction templates ("brand mentions") in the project brief.

## Reading notes

1. Group B products do not offer transcripts, caption selection, SRT/VTT or ASR (all ❌ or `?` except ThoughtLeaders' stored transcripts for indexed videos). Transcript depth is concentrated in Group A.
2. Only TubeAlfred documents a manual-versus-auto caption choice (`kind`); Supadata has a native-versus-AI `mode` instead. For most other products this is `?` or ❌. All three test videos have only auto-generated captions, so this choice did not affect test results.
3. SRT/VTT/JSON export is complete for only one product (transcribe-so, a paid ASR service). Several others offer JSON segments or an API-only format.
4. Cross-video transcript search exists in hosted indexes (Arcmira, ThoughtLeaders) and partly elsewhere; none is documented as a local, user-owned index. This is planned for our Phase 4.
5. Own-channel analytics is offered by Adzviser (paid, hosted) and not by the transcript products. View-count history is offered by ThoughtLeaders from its own database; the official API only returns current counts, so our snapshots only start when the user begins caching.
6. Writing to YouTube is rare in the products reviewed: ClipSpeed publishes (default private); several Group C items only plan or instruct. Our design does not plan upload, scheduling or auto-reply; drafts require user approval.
7. Account or API key is required by almost every hosted product; the no-account products are the Chrome-based skill (needs Claude in Chrome) and the local Whisper candidate (downloads audio). A local, user-key product is a documented gap.
8. ASR for videos without captions is available in several products, but through paid hosted services or audio download. In our system it is opt-in only (`ALLOW_MEDIA_DOWNLOAD`) or for local files.
9. Visual understanding (frames/OCR) appears only in Watch Any Video and Game From Video, both hosted and sending video to Google Gemini. Ours is opt-in and local.
10. Thumbnail work is mostly generation (Creative Claw) or a brief (Social Media Skills). Our plan covers only a brief; thumbnail upload and SEO are tied to user-confirmed API calls.
