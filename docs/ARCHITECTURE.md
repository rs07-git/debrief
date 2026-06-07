# Architecture

`say-aloud` lets you hear Claude Code responses, get an audible cue when one is
ready or needs approval, and follow along in a floating read-along panel. macOS
only. See `PRIOR-ART.md` for what already existed and honest positioning, and
`PORTABILITY.md` for taking it to other agent CLIs.

## Components

```
commands/say.md        Registers /say (so the client accepts it + autocompletes).
hooks/hooks.json       Wires three Claude Code hooks to the scripts below.
scripts/say_hook.py    The brain. UserPromptSubmit hook + the whole /say command family.
scripts/chime.sh       Stop/Notification chime player (afplay).
scripts/say_panel.swift The floating read-along panel (AppKit + AVAudioPlayer). Compiled to `say_panel` on first use.
```

## Data flow

- **`/say` (and its subcommands):** typed by the user → the `UserPromptSubmit`
  hook (`say_hook.py`) sees the raw prompt. If it is a `/say*` command, the hook
  handles it and **stops the prompt from reaching the model** by writing
  `{"continue": false, "suppressOutput": true}` to stdout (exit 0). No model turn,
  no tokens, and no "blocked by hook" error banner. Any non-`/say` prompt → the
  hook exits 0 with no output and passes straight through.
- **Reading the response:** the hook reads the session transcript JSONL, takes the
  last main-agent response (split into "●" text blocks), cleans markdown, and
  either speaks it with macOS `say` (audio-only `/say`) or hands the blocks to the
  panel (`/say show`).
- **Chimes:** the `Stop` hook fires when a response is ready → `chime.sh stop`
  plays a sound. The `Notification` hook fires for permission/approval prompts →
  `chime.sh notify` plays only for action-needed notifications (it inspects the
  payload, staying silent on idle/auth).
- **The panel:** `say_hook.py` writes `{blocks, voice, rate, start_block}` JSON and
  launches the compiled `say_panel`, which synthesizes each sentence via `say -o`
  to an AIFF, plays it with `AVAudioPlayer`, and highlights words proportionally to
  playback position.

## Key design decisions (and why)

- **`continue:false` instead of exit code 2** to suppress the prompt. Exit 2 shows
  an error-styled "operation blocked by hook" banner; `continue:false` is a clean
  stop with no banner. Same effect (no model turn), better UX.
- **Audio via the `say` CLI, not AVSpeechSynthesizer.** Probing showed AVSpeech
  cannot access macOS **Siri voices** (only Zoe Premium is a high-quality English
  voice it exposes). The `say` command with no `-v` uses the **system voice**,
  which is the user's selected Siri Voice. So the panel drives `say` to get that
  voice. Cost: Siri voices give apps no per-word timing callbacks, so the panel
  highlights words **proportionally** to the audio clip's progress (sentence-
  accurate, smooth, not frame-exact). For frame-exact highlighting you would have
  to use a non-Siri AVSpeech voice.
- **Block-level scope.** A response is multiple text blocks (the "●" blobs). Plain
  `/say` reads only the **last** block (the final answer — usually what you want);
  `/say full` reads everything.
- **Prefetch all sentences up front on a serial queue.** Every sentence is
  synthesized in order in the background (one `say` at a time, so it stays light
  even for long reads), so skipping anywhere is instant once warmed. The first
  sentence plays immediately; the rest fill in behind it.
- **Floating panel over fullscreen.** `NSPanel` with `level = .floating`,
  `collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]`,
  `.nonactivatingPanel`, accessory activation policy — so it overlays a fullscreen
  editor without stealing focus. Default 680×330 landscape, bottom-right, min
  440×220, resizable with dynamic text re-wrap.
- **Ship the panel as source, self-compile.** `say_hook.py` compiles
  `say_panel.swift` → `say_panel` on first `/say show` if missing/stale and
  `swiftc` is present. Avoids distributing an unsigned binary (no Gatekeeper
  prompt). Falls back to a browser read-along popup if `swiftc` is unavailable.

## Command reference

| Command | Effect |
|---|---|
| `/say` | Speak the last block (audio only) |
| `/say full` | Speak the entire response |
| `/say show` | Open the floating read-along panel (final block) |
| `/say show full` | Panel, starting from the top |
| `/say web` | Force the browser popup instead of the native panel |
| `/say panel on` / `panel off` | Make plain `/say` open the panel by default / revert to audio |
| `/say stop` | Stop speech |
| `/say voice <name>` | Set + persist the voice (validates, plays a sample) |
| `/say rate <wpm>` | Set + persist the speech rate |
| `/say browser <name>` | Set the browser used for the `/say web` popup |
| `/say voices` | List installed English voices |
| `/say config` / `/say reset` | Show settings / clear them |

Panel keys: space play/pause, ←/→ prev/next sentence, R restart, `[` `]` slower/faster, Esc close. Click a sentence to read from there.

## Config and runtime files

- `~/.claude/say.conf` — persisted settings (`voice`, `rate`, `visual`, `browser`),
  values run through `unquote()` on read.
- Runtime artifacts (the panel JSON, the browser HTML, synthesized AIFFs) live in a
  temp cache; nothing personal is persisted beyond `say.conf`.
- Env overrides: `CLAUDE_SAY_VOICE`, `CLAUDE_SAY_RATE`, `CLAUDE_SAY_MAXCHARS`,
  `CLAUDE_SAY_CONFIG`, `CLAUDE_SAY_VIEW_PATH`, `CLAUDE_SAY_PANEL_JSON`,
  `CLAUDE_SAY_DRYRUN` (print instead of speaking/opening — for testing),
  `CLAUDE_CHIME_SOUND` (override the chime sound file).

## Constraints

- **macOS only** (`say`, `afplay`, AppKit, AVFoundation).
- The native panel needs **Xcode Command Line Tools** (`swiftc`) to self-compile;
  without them it falls back to the browser popup (`/say web`).
- Siri voices are reachable only through the `say` command, not AVSpeech — hence
  proportional (not frame-exact) word highlighting in the panel.
- The clean, no-model-turn `/say` relies on Claude Code's `UserPromptSubmit`
  `continue:false`. Other CLIs may not support blocking a prompt — see
  `PORTABILITY.md`.
