# Debrief

Hear and follow along with Claude Code responses. A floating, always-on-top
read-along panel (Apple-Music-style word highlight, using your macOS system /
Siri voice) plus attention chimes when a response is ready or an approval is
needed — handy when you run several agents at once and need to notice which one
wants you. **macOS only.**

## What you get

- **`/say`** — opens a floating read-along panel that highlights each word as
  it's spoken, with play/pause, prev/next sentence, click-to-jump, and a speed
  slider. The panel floats above every fullscreen app and uses your system /
  Siri voice.
- **`/say audio`** — audio-only (no panel), reads the last part of the response.
- **`/say full`** — panel reading the entire response from the top.
- **Chimes** — a Glass sound when a response is ready (Stop) and when an
  approval is needed (Notification), so you can hear which agent wants you
  without looking.

## Requirements

- macOS, Claude Code.
- For the floating panel: Xcode Command Line Tools (`xcode-select --install`).
  Without them, `/say` falls back to a chromeless browser popup.

## Install

### Option A — Plugin marketplace (recommended)

```
# In Claude Code, from the cloned folder (or the GitHub URL after publishing):
/plugin marketplace add /absolute/path/to/say-aloud
/plugin install debrief@debrief
# Restart Claude Code, then approve the plugin's hooks via /hooks.
```

### Option B — Manual (hook directly into settings)

Add three hooks to `~/.claude/settings.json` under `"hooks"`:

```json
"UserPromptSubmit": [
  { "matcher": "", "hooks": [
    { "type": "command",
      "command": "python3 \"/path/to/say-aloud/plugins/debrief/scripts/debrief_hook.py\"" }
  ]}
],
"Stop": [
  { "matcher": "", "hooks": [
    { "type": "command",
      "command": "bash \"/path/to/say-aloud/plugins/debrief/scripts/chime.sh\" stop",
      "async": true }
  ]}
],
"Notification": [
  { "matcher": "", "hooks": [
    { "type": "command",
      "command": "bash \"/path/to/say-aloud/plugins/debrief/scripts/chime.sh\" notify",
      "async": true }
  ]}
]
```

Then copy the command file so `/say` is available:

```sh
cp /path/to/say-aloud/plugins/debrief/commands/say.md ~/.claude/commands/say.md
```

Restart Claude Code for hooks to take effect.

## Commands

| Command | What it does |
|---|---|
| `/say` | Open the floating read-along panel (last part of response) |
| `/say full` | Panel reading the entire response from the top |
| `/say audio` | Read the last part aloud only (no panel) |
| `/say audio full` | Read the entire response aloud only |
| `/say web` | Force the browser popup instead of the native panel |
| `/say stop` | Stop any in-progress speech |
| `/say voice NAME` | Set and persist the voice (plays a sample) |
| `/say rate WPM` | Set and persist the speech rate in words per minute |
| `/say browser NAME` | Set the browser for the popup (e.g. `"Google Chrome"`, `Brave`) |
| `/say voices` | List installed English voices |
| `/say config` | Show current settings |
| `/say reset` | Clear saved settings (back to system defaults) |

Settings are saved to `~/.claude/say.conf`. To use a specific Siri voice, set
it as your macOS system voice in **System Settings → Accessibility → Spoken
Content → System Voice** and leave `/say voice` unset — Debrief reaches the
system/Siri voice through the macOS `say` command with no `-v` flag.

## Panel controls

Once the panel is open:

- **Space** — play / pause
- **← →** — previous / next sentence
- **R** — restart from the top
- **Click a sentence** — jump to that sentence
- **Speed slider** — adjust playback rate live
- **Esc** — close

## Configuration file

`~/.claude/say.conf` (auto-created on first `/say voice` or `/say rate`):

```
voice=Ava
rate=200
browser=Google Chrome
```

All three keys are optional. `voice` accepts any name from `/say voices`.
`rate` is in words per minute (typical range 150–260). `browser` can be
`Google Chrome`, `Brave`, `Microsoft Edge`, `Chromium`, or any other browser
name (non-Chromium browsers open as a normal tab, not a chromeless popup).

## Panel compilation

The first `/say` compiles the native panel from `debrief_panel.swift` (takes a
few seconds; requires `swiftc` from Xcode Command Line Tools). The compiled
binary is gitignored and not distributed. If compilation fails, `/say` falls
back to the browser popup automatically.

## Credit / related work

Reading agent responses aloud and notification chimes are prior art — the
closest existing tool is [`Bin-Huang/claude-code-speak`](https://github.com/Bin-Huang/claude-code-speak).
The differentiated piece in Debrief is the floating read-along panel tied to
Claude Code and the parallel-agent attention workflow. The karaoke UI is
inspired by read-along apps like Speechify, Voice Dream Reader, and macOS
Spoken Content. See `docs/PRIOR-ART.md` for full attribution.

## License

MIT (add LICENSE file before publishing).
