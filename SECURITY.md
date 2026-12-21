# Security Policy

## Reporting a vulnerability

Please use GitHub private vulnerability reporting: open the repository at
`https://github.com/yasinkocakdev/youtube-super-mcp`, go to the **Security** tab and choose
**Report a vulnerability**. Do not open a public issue for security problems, and do not include
real API keys or tokens in a report.

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.1.x   | Yes       |

## Security design

- **API key in a header.** The YouTube Data API key is sent in the `X-Goog-Api-Key` header, not in
  the URL, so it does not appear in request logs or URLs. Errors raised from the Data API helper are
  built without the underlying HTTP exception text, so keys stay out of error messages.
- **OAuth** (optional, for your own channel): installed-app loopback flow on `127.0.0.1` with PKCE
  (S256) and a random `state` that is checked on return.
- **Token file** is written with permissions `0600` (its directory `0700`). Logout revokes the token
  at Google and deletes the file.
- **Write access is opt-in.** The write scope is requested only by
  `youtube-super-mcp auth login --write`.
- **Comment replies need two steps.** The first call returns a preview and a `confirmation_id`; the
  reply is sent only on a second call with the same comment, identical text and that id, and only
  when `ALLOW_YOUTUBE_WRITE=true`. There are no bulk replies.
- **Media download is gated.** `download_media` needs `ALLOW_MEDIA_DOWNLOAD=true` and
  `rights_confirmed=true`. No cookies or logins are passed to yt-dlp.
- **Local-media tools refuse URLs.** `transcribe_local`, `extract_frames` and `cut_clips` accept
  local file paths only.
- **The server never calls an LLM**, so no prompt or transcript is sent to a model provider by the
  server itself.
