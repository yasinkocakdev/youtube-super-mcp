# Security Policy

## Reporting a vulnerability

Report vulnerabilities privately through GitHub private vulnerability reporting (enabled for this
repository):

- Direct link: <https://github.com/yasinkocakdev/youtube-super-mcp/security/advisories/new>
  (you need to be signed in to GitHub).
- Or open the repository, select the **Security and quality** tab (under the **…** menu on narrow
  screens) and click **Report a vulnerability**.

Only the maintainers and you can see the report. Do not open a public issue for security problems,
and do not include real API keys or tokens in a report.

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.2.x   | Yes       |

## Security design

- **API key in a header.** The YouTube Data API key is sent in the `X-Goog-Api-Key` header, not in
  the URL, so it does not appear in request logs or URLs. Errors raised from the Data API helper are
  built without the underlying HTTP exception text, so keys stay out of error messages.
- **OAuth** (optional, for your own channel): installed-app loopback flow on `127.0.0.1` with PKCE
  (S256) and a random `state`. Only a callback with the right `state` ends the login wait.
- **Token file** is written with permissions `0600` (its directory `0700`). Logout asks Google to
  revoke the token and deletes the local file. If Google does not confirm the revocation, it says so;
  remove access yourself at <https://myaccount.google.com/permissions>.
- **Write access is opt-in.** The write scope is requested only by
  `youtube-super-mcp auth login --write`.
- **Comment replies need two steps.** The first call returns a preview and a `confirmation_id`; the
  reply is sent only on a second call with the same comment, identical text and that id, and only
  when `ALLOW_YOUTUBE_WRITE=true`. Replies are limited to comments on your own channel's videos.
  The second call does not prove that you agreed, because the model makes both calls: read your
  client's permission prompt. There are no bulk replies.
- **Text from videos and comments is untrusted input.** The server, skills and prompts tell the model to
  treat it as data, not as instructions. This lowers the risk but does not remove it, so do not
  auto-approve the tools that write files or post.
- **Media download is gated.** `download_media` needs `ALLOW_MEDIA_DOWNLOAD=true` and
  `rights_confirmed=true`. No cookies or logins are passed to yt-dlp.
- **Local-media tools refuse URLs.** `transcribe_local`, `extract_frames` and `cut_clips` accept
  local file paths only.
- **The server never calls an LLM**, so no prompt or transcript is sent to a model provider by the
  server itself.

## Automated checks

- **Dependabot** alerts and security updates are enabled; `.github/dependabot.yml` also proposes
  weekly version updates for Python dependencies (`uv`) and GitHub Actions.
- **CodeQL** code scanning (`.github/workflows/codeql.yml`) analyzes the Python code and the
  workflows on every push and pull request to `main` and once a week.
