[← README](../README.md)

# Configuration

Set these as environment variables or in your MCP client's `env` block. See [.env.example](../.env.example).

> [!WARNING]
> Never commit real values.

| Variable | Default | Meaning |
|---|---|---|
| `YOUTUBE_API_KEY` | empty | YouTube Data API v3 key. Optional. Without it transcripts and oEmbed basics still work. |
| `ALLOW_MEDIA_DOWNLOAD` | `false` | Allow `download_media`. May violate YouTube's Terms of Service. Accepts `true/false`, `1/0`, `yes/no`. |
| `ALLOW_YOUTUBE_WRITE` | `false` | Allow writing to YouTube (comment replies). Each write requires a second, confirmed call. |
| `YTSM_CACHE_DIR` | platform cache dir (macOS: `~/Library/Caches/youtube-super-mcp`) | Where the cache lives. |
| `YTSM_QUOTA_BUDGET` | `100` | Percent (1-100) of the daily API quota this server may use. |
| `YTSM_PROXY_URL` | empty | Optional HTTP(S) proxy for all of the server's YouTube and Google API requests, not only transcripts, and for `download_media`. Used only if set. |
| `YTSM_TIMEDTEXT_RPS` | `1.0` | Max transcript requests per second. |
| `YOUTUBE_OAUTH_CLIENT_ID` | empty | OAuth client ID for your own channel (Desktop app type). |
| `YOUTUBE_OAUTH_CLIENT_SECRET` | empty | OAuth client secret. |
| `YTSM_TOKEN_PATH` | `<user config dir>/youtube-super-mcp/oauth_token.json` | Token file location (mode 0600). |

## Setting your API key

How you set `YOUTUBE_API_KEY` (and the other variables) depends on how you installed the server.

- **Plugin.** Set the variables in the shell that starts Claude Code, for example `export YOUTUBE_API_KEY=YOUR_KEY` in your shell profile. The plugin's server inherits Claude Code's environment.
- **Plain MCP in Claude Code.** Pass the variable with `-e`, after the server name (before it, `-e` would also swallow the name):

  ```bash
  claude mcp add youtube-super-mcp -e YOUTUBE_API_KEY=YOUR_KEY -- uvx youtube-super-mcp
  ```

  `claude mcp add` uses the `local` scope (this project only) by default. Add `-s user` for all projects.
- **Claude Desktop.** Use the `env` block shown in [Install](install.md#other-install-options).

## YouTube Data API key

The key is free and optional. To get one: open Google Cloud Console, create or pick a project, enable "YouTube Data API v3", then create an API key under APIs & Services > Credentials. Set it as `YOUTUBE_API_KEY`.

It unlocks:

- **Chapters.** Chapters live in the video description, and the description is only available through the Data API. We do not scrape pages. Without a key, `get_chunks` falls back to token chunks with a warning, and `get_moment_signals` has no chapter signal.
- Full video info and stats (`get_video_info`).
- Comments (`get_comments`).
- Channel and playlist data (`get_channel_info`, `list_videos`, `index_videos` from a playlist or channel).
- Trending (`get_trending`) and stat snapshots (`track_stats`).

Quota: the Data API gives 10,000 units per day (resets at midnight Pacific Time). Most reads cost 1 unit. `search.list` (used by `list_videos` with `source=search`) has its own bucket of 100 calls per day. Results are cached, and a cache hit costs no quota. `server_status` shows what you used. `YTSM_QUOTA_BUDGET` lets you cap the share this server may spend.

## Your own channel (OAuth)

> [!NOTE]
> These features were tested only with fake Google responses. They have not been tried with a real YouTube account yet.

Optional. Needed only for `my_channel_analytics` and `post_comment_reply`. Create an OAuth client of type "Desktop app" in Google Cloud Console, enable YouTube Data API v3 and YouTube Analytics API, add yourself as a test user, and set `YOUTUBE_OAUTH_CLIENT_ID` and `YOUTUBE_OAUTH_CLIENT_SECRET`. Set them in the shell where you run `auth login`, and also in the server's environment (see [Setting your API key](#setting-your-api-key)). Then:

```bash
youtube-super-mcp auth login            # opens a browser; read-only access
youtube-super-mcp auth login --write    # only if you want comment replies
youtube-super-mcp auth status           # logged in? which scopes?
youtube-super-mcp auth logout           # revoke the token at Google and delete the local file
```

`youtube-super-mcp` is only on your PATH if you install it as a tool: `uv tool install youtube-super-mcp`. Otherwise run it through uvx, for example `uvx youtube-super-mcp auth login`, or prefix with `uv run` in a source checkout. The token file is stored with mode 0600.

> [!NOTE]
> Comment replies are two steps. The first call returns a preview and a `confirmation_id` (valid 10 minutes). A second call with the same text and the `confirmation_id` posts the reply. The tool tells the model to make it only after you agree, but the model makes both calls, so read your client's permission prompt. It needs `ALLOW_YOUTUBE_WRITE=true` and a `--write` login. Replies are limited to comments on your own channel's videos. The preview costs 2 quota units and the post 50. One reply per call. There are no bulk or automatic replies, and posting requires a second, confirmed call.
