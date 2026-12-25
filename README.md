<!-- mcp-name: io.github.yasinkocakdev/youtube-super-mcp -->

<div align="center">

<a href="#install"><img src="https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/hero.webp" alt="youtube-super-mcp: a video turns into its transcript, then into a list of key points with timestamps" width="100%"></a>

[![Release](https://img.shields.io/github/v/release/yasinkocakdev/youtube-super-mcp?style=flat-square&labelColor=0b0b0c&color=c8ff00)](https://github.com/yasinkocakdev/youtube-super-mcp/releases)
[![PyPI](https://img.shields.io/pypi/v/youtube-super-mcp?style=flat-square&labelColor=0b0b0c&color=c8ff00)](https://pypi.org/project/youtube-super-mcp/)
[![License: MIT](https://img.shields.io/github/license/yasinkocakdev/youtube-super-mcp?style=flat-square&labelColor=0b0b0c&color=c8ff00)](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/LICENSE)
[![CI](https://github.com/yasinkocakdev/youtube-super-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/yasinkocakdev/youtube-super-mcp/actions/workflows/ci.yml)

### Paste a YouTube link. Ask a question. Click the second it was said.

A free, open-source plugin that lets Claude read captioned YouTube videos.\
Answers link to the moment they come from. No API key needed for transcripts.

<a href="#install"><img alt="Install" src="https://img.shields.io/badge/Install-c8ff00?style=for-the-badge" height="40"></a> <a href="#see-it-work"><img alt="See it work" src="https://img.shields.io/badge/See%20it%20work-1b1b1e?style=for-the-badge" height="40"></a> <a href="https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/performance-report.md"><img alt="Raw numbers" src="https://img.shields.io/badge/Raw%20numbers-1b1b1e?style=for-the-badge" height="40"></a>

<sub>**English** · [Türkçe](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/README.tr.md)</sub>

</div>

## Install

You need [Claude Code](https://code.claude.com/docs), [uv](https://docs.astral.sh/uv/getting-started/installation/) and `git`. Run these inside Claude Code:

```text
/plugin marketplace add yasinkocakdev/youtube-super-mcp
/plugin install youtube-super-mcp@youtube-super-mcp
```

Then paste a video:

```text
/yt-summary <url>
```

The first start downloads what it needs and can take about 30 seconds. If `/mcp` shows the server as failed the first time, restart Claude Code.

Claude Code itself needs a Claude plan or an API account.

**Claude Desktop or another MCP client** (an app that can use outside tools)? The server runs with `uvx youtube-super-mcp`. See [all install options](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/install.md).

Already installed? [Update to the latest version](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/install.md#update).

<details>
<summary>Watch it run in a terminal</summary>
<br>

![Terminal recording: install the plugin, then /yt-summary writes a summary](https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/demo.gif)

<sub>Waiting times are cut. Claude's markdown answer is shown with <code>glow</code>. Video: <a href="https://www.youtube.com/watch?v=zCRKvDyyHmI">"Explaining the Circular Economy and How Society Can Re-think Progress"</a> by Ellen MacArthur Foundation, CC BY.</sub>

</details>

> **This project is new, and it gets better as people try it.** It is tested on macOS and Linux. Windows has not been officially tested. Signing in with your own channel (analytics and comment replies) has not been tried with a real YouTube account yet. If something breaks, [open an issue](https://github.com/yasinkocakdev/youtube-super-mcp/issues): every report helps.

## See it work

Real answers about one 19-minute chemistry lecture. **Click a picture and the video opens at that second,** so you can check it yourself.

### It finds the answer, and the second it was said

<a href="https://www.youtube.com/watch?v=59QDwgguggM&t=1071s"><img src="https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/showcase-ask.webp" alt="/yt-ask: In what year was the neutron discovered, and what did it explain? Answer: 1932, it explains why isotopes exist. Proof at 17:51, where the caption says the neutron was discovered in 1932." width="100%"></a>

```text
/yt-ask <url> In what year was the neutron discovered, and what did it explain?
```

### It notices when a number does not add up

<a href="https://www.youtube.com/watch?v=59QDwgguggM&t=468s"><img src="https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/showcase-notes.webp" alt="/yt-notes: the lecture calls 1.116 g and 0.58 g a factor of two. The notes did the math: 1.92, not 2. Check the slide at 07:48." width="100%"></a>

The lecture says 1.116 g and 0.58 g differ by "a factor of two". The notes flagged it in all 3 runs. It may be a wrong number or a wrong caption, so they tell you to check the slide.

### It turns 19 minutes into 9 moments

<a href="https://www.youtube.com/watch?v=59QDwgguggM&t=867s"><img src="https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/showcase-summary.webp" alt="/yt-summary: a 19-minute lecture becomes 9 key points, each with its second, placed on the timeline of the video. 17.6 seconds, median of 3 runs." width="100%"></a>

<details>
<summary>Read four of the nine points</summary>

- [02:30](https://www.youtube.com/watch?v=59QDwgguggM&t=150s) Chemical reactions rearrange atoms without creating or destroying them. Nuclear chemistry is treated separately.
- [05:40](https://www.youtube.com/watch?v=59QDwgguggM&t=340s) Law of definite proportions: a given compound always has its elements in the same ratio.
- [12:26](https://www.youtube.com/watch?v=59QDwgguggM&t=746s) Combining the two results gives an electron mass of 9.107 × 10⁻³¹ kg.
- [14:27](https://www.youtube.com/watch?v=59QDwgguggM&t=867s) Rutherford's experiment showed that atoms are mostly empty space, with a tiny, heavy, positive nucleus.

</details>

<sub>The questions and answers in the pictures are shortened. The full ones are in the <a href="https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/benchmark-data/2026-12-23/sessions.json">raw data</a>. Video: "Lesson 9 - Lecture 1 - Atomic Theory - OpenStax" by Introduction to Physical Science, CC BY. The pictures are drawings, not frames from the video.</sub>

Found something interesting with it? [Share it in an issue](https://github.com/yasinkocakdev/youtube-super-mcp/issues): the video, your question and the answer.

## What you can type

Replace `<url>` with a YouTube link. 🔑 needs a free [YouTube API key](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/configuration.md#youtube-data-api-key).

| | Type this | You get |
|---|---|---|
| **Learn** | `/yt-summary <url>` | Key points and a summary of each section |
| | `/yt-notes <url>` | Study notes: concepts, definitions, examples |
| | `/yt-ask <url> What is a stack?` | An answer from the video only, with links |
| | `/yt-translate Spanish <url>` | A Spanish subtitle file with the original timing |
| **Build** | `/yt-steps <url>` | A tutorial as numbered steps |
| | `/yt-code <url>` | The code and commands said in the video. Guesses are marked "verify". |
| | `/yt-recipe <url>` | A recipe card with ingredients and steps |
| **Create** | `/yt-shorts <url>` | 3-5 ideas for Shorts, with hooks and a cut list |
| | `/yt-seo <url>` | For your own video: titles, a description with chapters, and tags |
| | `/yt-thumbnail <url>` | For your own video: three thumbnail ideas tied to real moments |
| | `/yt-comments <url>` 🔑 | Common questions and reply drafts. Nothing is posted. |
| **Check** | `/yt-sponsors <url>` | Where the sponsor parts start and end |
| | `/yt-products <url>` | The products and brands mentioned |

These commands come with the Claude Code plugin. In other MCP clients the same 13 workflows are [MCP prompts](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/tools.md#skills-and-slash-commands).

You can also just ask: `Index these videos, then find where they mention inflation: <url> <url>`

Answers come in the language you write in. For another one, add it at the end: `/yt-summary <url> Spanish`.

**To open a timestamp link,** use Cmd+click on macOS or Ctrl+click on Windows and Linux. Some terminals use Option/Alt+click. Or just ask Claude: `open 20:40`.

## Why this one

- **Runs on your computer.** No account and no hosted service. The server never calls a language model, your own Claude does the thinking.
- **Shows where the text came from.** Manual captions, automatic captions or a translation: every transcript is labeled.
- **Remembers.** The second time you open a transcript it comes from a local cache, in a few milliseconds.
- **Searches across videos.** Index several videos and search all of them at once.
- **Works on your own files too.** Optional Whisper speech recognition for local audio and video.

## The numbers

One summary of a 19-minute lecture, median of 3 runs:

| | 0.1.2 | 0.2.0 |
|---|---:|---:|
| Time | 23.0 s | **17.6 s** |
| Tool calls | 13 | **3** |
| Cost at API prices | $0.130 | **$0.102** |

In the 0.2.0 answers, **174 of 180** links and **325 of 330** statements held up when a second Claude session checked them all without seeing the first grades. This is a small test: 1 video, 3 runs per command, run and graded by Claude, not by a person. On a Claude plan the cost is not an extra bill. The ranges, the mistakes and the raw data are in the [performance report](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/performance-report.md).

## What I got wrong

| My mistake | What I did |
|---|---|
| I gave the commands Turkish names, in a tool meant for everyone. | English names since 0.2.0. |
| One summary called the search tool 15 times. Hundreds of passing tests did not show it, using it once did. | Claude now reads the times from the transcript. The same 22-minute video went from 18 tool calls to 3. |
| In short videos, every key point linked to the same second. | One search per point. That fixed the links and caused the 15 searches above. |
| A refused translation was treated as an IP block, so everything paused for 10 minutes. | It is now a separate error and pauses nothing. |
| I sent about 90 requests in one evening, and YouTube blocked my IP for a while. | I added a [request budget warning](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/limits.md#rate-limits-and-request-budget). The block can still happen. |

Found something else? [Open an issue](https://github.com/yasinkocakdev/youtube-super-mcp/issues).

## Honest limits

- The video needs captions. Without them you need the file itself and Whisper.
- Transcripts come from an **unofficial** YouTube endpoint. It can change, or block you if you send too many requests.
- Chapters, comments and channel data need a free API key.
- There are no speaker names.

The [full list](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/limits.md#honest-limits) also says where other tools are better.

## Docs

- [Install](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/install.md): Claude Desktop, other clients, extras, from source
- [Tools and commands](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/tools.md): All 21 tools, 13 commands and MCP prompts
- [Configuration](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/configuration.md): API key, environment variables, your own channel
- [Limits](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/limits.md): Videos without captions, rate limits, what is missing
- [Architecture](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/architecture.md): How it works inside
- [Performance](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/performance-report.md) · [Benchmark](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/benchmark.md): Measurements and raw data
- [Contributing](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/CONTRIBUTING.md) · [Security](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/SECURITY.md) · [Changelog](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/CHANGELOG.md): For contributors

## Your own channel (OAuth)

Optional, only for your own channel's analytics and comment replies. The setup is in [Configuration](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/configuration.md#your-own-channel-oauth). Posting a reply requires a second, confirmed call.

## Legal and ethics

- No bypass of DRM or access restrictions. No private, age-restricted or paid content.
- Media download is **off by default** and may violate YouTube's Terms of Service. Turn it on only for content you own or have permission to download.
- Outputs are for your personal use and analysis. Do not republish transcripts.
- No bulk replies, no spam. You are responsible for how you use it.

## License

[MIT](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/LICENSE). Free to use, change and share.

[![youtube-super-mcp on Glama](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp/badge)](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp)
