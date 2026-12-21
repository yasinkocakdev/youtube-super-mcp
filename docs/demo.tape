# Demo recording for the README. Re-record with: vhs docs/demo.tape
# (run from the repository root; needs vhs, ttyd, ffmpeg, glow and a logged-in claude CLI)
# glow renders Claude's markdown answer; docs/demo-glow-style.json shows links as their
# clickable timestamp text only.
Output docs/demo.gif

Set Shell "bash"
Set Width 1200
Set Height 880
Set FontSize 15
Set Padding 20
Set Theme "Catppuccin Mocha"
Set WindowBar Colorful
Set TypingSpeed 35ms

# Setup, not shown: clean prompt, empty temp dir, permission for the plugin tools in headless mode
Hide
Type "exec env PS1='$ ' bash --norc --noprofile"
Enter
Type `S="$PWD/docs/demo-glow-style.json"; cd "$(mktemp -d)"`
Enter
Type `glow() { command glow -s "$S" -w 108 "$@"; }`
Enter
Type `claude() { if [ "$1" = -p ]; then command claude "$@" --allowedTools mcp__plugin_youtube-super-mcp_youtube-super-mcp 2>/dev/null; else command claude "$@" 2>/dev/null; fi; }`
Enter
Type "clear"
Enter
Sleep 500ms
Show

Type "claude plugin marketplace add yasinkocakdev/youtube-super-mcp"
Sleep 400ms
Enter
Wait+Screen@60s /Successfully/
Sleep 600ms

Type "claude plugin install youtube-super-mcp@youtube-super-mcp"
Sleep 400ms
Enter
Wait+Screen@60s /nstalled/
Sleep 800ms

Type `claude -p "/yt-ozet https://www.youtube.com/watch?v=zCRKvDyyHmI Türkçe" | glow`
Sleep 400ms
Enter

# claude -p prints nothing until it is done, so the wait is cut from the GIF
Hide
Wait+Screen@180s /[Dd]öngüsel/
Sleep 1s
Show
Sleep 2s
ScrollUp 60
Sleep 5s
