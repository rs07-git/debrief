# Handoff

This package was built on a work laptop (GitHub blocked by enterprise controls).
It is a self-contained copy meant to be unzipped on a personal machine to continue
development and publish. Nothing here depends on the original machine — paths are
resolved relative to the plugin, and the only persistent user file is
`~/.claude/say.conf`.

## Status (2026-06-07)

Working and in daily use on the build machine via a user-level install. Confirmed
by the user: floats over fullscreen, uses Siri Voice 4, word highlight tracks,
chimes fire, gap-free playback after warm-up. Packaged here as a Claude Code plugin
+ marketplace. Not yet published; not tested on a second machine; the native panel
GUI was iterated via screenshots (no automated UI test).

## File map

```
.claude-plugin/marketplace.json     Marketplace manifest (points at plugins/say-aloud)
plugins/say-aloud/
  .claude-plugin/plugin.json         Plugin manifest
  commands/say.md                    /say command registration (+ argument-hint)
  hooks/hooks.json                   UserPromptSubmit + Stop + Notification, via ${CLAUDE_PLUGIN_ROOT}
  scripts/say_hook.py                The /say brain (paths are __file__-relative — portable)
  scripts/chime.sh                   Chime player
  scripts/say_panel.swift            The floating read-along panel (self-compiles on first use)
docs/ARCHITECTURE.md                 How it works, design decisions, command/config reference
docs/PRIOR-ART.md                    Related work + honest positioning (for the README)
docs/PORTABILITY.md                  Taking it to Codex / Gemini CLI / Antigravity
README.md                            Public-facing intro + install
HANDOFF.md                           This file
```

## Dev loop

- **`say_hook.py`** is read fresh on every invocation — edit and the next `/say`
  uses it. No restart.
- **`say_panel.swift`** must be compiled: `swiftc -O -o say_panel say_panel.swift`
  (run inside `scripts/`). `say_hook.py` also auto-compiles it on first `/say show`
  if the binary is missing or older than the source.
- **`hooks.json` / `commands/say.md` / manifests** are read at Claude Code startup;
  changing them needs a restart (or `/hooks` to re-approve hooks).
- **Headless testing without audio/GUI:** `CLAUDE_SAY_DRYRUN=1` makes `say_hook.py`
  print what it would do instead of speaking/opening. Override paths with
  `CLAUDE_SAY_CONFIG`, `CLAUDE_SAY_VIEW_PATH`, `CLAUDE_SAY_PANEL_JSON` for tests.

## Publish (on the personal machine)

1. `git init` in this folder, commit, push to a personal GitHub repo.
2. Share the repo. Colleagues: `/plugin marketplace add <your-repo-url>` then
   `/plugin install say-aloud@say-aloud`, and approve the hooks.
3. Add a LICENSE (MIT suggested) before sharing. Consider distilling
   `docs/PRIOR-ART.md` into a README "Related work" section so credit is explicit.

## Open items / roadmap

- **Apple-Music polish:** the current-line size change is per-line (discrete). A
  continuous glyph-size morph would need per-line custom layout. Word sync is
  proportional (Siri voices expose no per-word timing) — tightening it would mean
  switching to a non-Siri AVSpeech voice (loses the Siri voice) or a forced-aligner.
- **Cross-CLI support:** see `docs/PORTABILITY.md`. Refactor into core + per-tool
  transcript adapters; validate whether Codex/Gemini let a prompt hook block the
  turn (else use a global-hotkey trigger). Antigravity transcript format needs
  discovery.
- **Cross-OS:** macOS-only today (`say`/`afplay`/AppKit). Linux/Windows is a larger
  rewrite (different TTS + non-AppKit window).
- **Distribution of a prebuilt binary** (to skip the Xcode-CLT requirement) would
  need code signing + notarization; currently avoided by shipping source.

## Hard-won gotchas (don't relearn these)

- **Siri voices are not reachable by AVSpeechSynthesizer** — only via the `say` CLI
  with no `-v` (which uses the system voice). That is why the panel shells out to
  `say` and highlights proportionally.
- **`continue:false`** (not exit code 2) suppresses the prompt cleanly — exit 2
  shows an error-styled "operation blocked by hook" banner.
- **Arc cannot open a chromeless `--app` window** (single-instance; throws "Arc is
  already open"). The browser fallback defaults to Google Chrome for chromeless.
- **Config values can arrive quoted** (`/say browser "Google Chrome"` → the hook
  sees the quotes), so `say_hook.py` strips surrounding quotes on read.
- **Per-tool config formats differ** (Claude `settings.json` vs the plugin
  `hooks.json` via `${CLAUDE_PLUGIN_ROOT}`); the plugin form is the portable one.
