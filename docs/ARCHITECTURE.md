# Architecture

Debrief lets you hear Claude Code responses, get an audible cue when one is
ready or needs approval, and follow along in a floating read-along panel.
macOS only. See `PRIOR-ART.md` for positioning and `PORTABILITY.md` for
taking it to other agent CLIs.

## Components

```
commands/say.md          Registers /say (autocomplete + argument-hint).
hooks/hooks.json         Wires three Claude Code hooks to the scripts below.
scripts/debrief_hook.py  The brain. UserPromptSubmit hook + the whole /say command family.
scripts/chime.sh         Stop/Notification chime player (afplay).
scripts/debrief_panel.swift  The floating read-along panel (AppKit + AVAudioPlayer).
                             Compiled to `debrief_panel` on first use.
```

## Data flow

- **`/say` (and its subcommands):** typed by the user → the `UserPromptSubmit`
  hook (`debrief_hook.py`) sees the raw prompt. If it is a `/say*` command, the
  hook handles it and **stops the prompt from reaching the model** by writing
  `{"continue": false, "suppressOutput": true}` to stdout (exit 0). No model
  turn, no tokens, no "blocked by hook" banner. Any non-`/say` prompt → the
  hook exits 0 with no output and passes straight through.
- **Reading the response:** the hook reads the session transcript JSONL, takes
  the last main-agent response (split into "●" text blocks), cleans markdown,
  and either speaks it with macOS `say` (audio-only) or hands the blocks to the
  panel.
- **Chimes:** the `Stop` hook fires when a response is ready → `chime.sh stop`
  plays a sound. The `Notification` hook fires for permission/approval prompts →
  `chime.sh notify` plays only for action-needed notifications (it inspects the
  payload, staying silent on idle/auth).
- **The panel:** `debrief_hook.py` writes `{blocks, voice, rate, start_block}`
  JSON and launches the compiled `debrief_panel`, which synthesizes each
  sentence via `say -o` to an AIFF, plays it with `AVAudioPlayer`, and
  highlights words proportionally to playback position.

## Key design decisions (and why)

- **`continue:false` instead of exit code 2** to suppress the prompt. Exit 2
  shows an error-styled "operation blocked by hook" banner; `continue:false` is
  a clean stop with no banner. Same effect (no model turn), better UX.
- **Audio via the `say` CLI, not AVSpeechSynthesizer.** AVSpeech cannot access
  macOS Siri voices (only Zoe Premium is exposed). The `say` command with no
  `-v` uses the system voice, which is the user's selected Siri Voice. So the
  panel drives `say` to get that voice. Cost: Siri voices give no per-word
  timing callbacks, so the panel highlights words **proportionally** to the
  audio clip's progress (sentence-accurate, smooth, not frame-exact).
- **Block-level scope.** A response is multiple text blocks (the "●" blobs).
  Plain `/say` reads only the **last** block (the final answer — usually what
  you want); `/say full` reads everything.
- **Prefetch all sentences up front on a serial queue.** Every sentence is
  synthesized in order in the background (one `say` at a time), so skipping is
  instant once warmed. The first sentence plays immediately; the rest fill in
  behind it.
- **Floating panel over fullscreen.** `NSPanel` with `level = .floating`,
  `collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]`,
  `.nonactivatingPanel`, accessory activation policy — overlays a fullscreen
  editor without stealing focus. Default 680×330, bottom-right, min 440×220,
  resizable with dynamic text re-wrap.
- **Ship the panel as source, self-compile.** `debrief_hook.py` compiles
  `debrief_panel.swift` → `debrief_panel` on first `/say` if missing/stale and
  `swiftc` is present. Avoids distributing an unsigned binary (no Gatekeeper
  prompt). Falls back to a browser popup if `swiftc` is unavailable.

## Command reference

| Command | Effect |
|---|---|
| `/say` | Open the read-along panel (last block) |
| `/say full` | Panel reading the entire response |
| `/say audio` | Speak the last block, audio-only |
| `/say audio full` | Speak the entire response, audio-only |
| `/say web` | Force the browser popup |
| `/say stop` | Stop speech |
| `/say voice NAME` | Set + persist the voice (validates, plays a sample) |
| `/say rate WPM` | Set + persist the speech rate |
| `/say browser NAME` | Set the browser used for the popup |
| `/say voices` | List installed English voices |
| `/say config` | Show current settings |
| `/say reset` | Clear saved settings |

Panel keys: Space play/pause, ←/→ prev/next sentence, R restart, Esc close.
Click a sentence to jump to it.

## Config and runtime files

- `~/.claude/say.conf` — persisted settings (`voice`, `rate`, `browser`).
- Runtime artifacts (panel JSON, browser HTML, synthesized AIFFs) live in a
  temp cache; nothing personal is persisted beyond `say.conf`.
- Env overrides: `DEBRIEF_VOICE`, `DEBRIEF_RATE`, `DEBRIEF_MAXCHARS`,
  `DEBRIEF_CONFIG`, `DEBRIEF_VIEW_PATH`, `DEBRIEF_PANEL_JSON`,
  `DEBRIEF_DRYRUN` (print instead of speaking/opening — for testing),
  `CLAUDE_CHIME_SOUND` (override the chime sound file).

## Constraints

- **macOS only** (`say`, `afplay`, AppKit, AVFoundation).
- The native panel needs **Xcode Command Line Tools** (`swiftc`) to self-compile;
  without them it falls back to the browser popup.
- Siri voices are reachable only through the `say` command, not AVSpeech — hence
  proportional (not frame-exact) word highlighting.
- The no-model-turn `/say` relies on Claude Code's `UserPromptSubmit`
  `continue:false`. Other CLIs may not support blocking a prompt — see
  `PORTABILITY.md`.
