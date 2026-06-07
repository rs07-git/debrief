# say-aloud

Hear and follow along with Claude Code responses. A floating, always-on-top
read-along panel (Apple-Music-style word highlight, using your macOS system /
Siri voice) plus attention chimes when a response is ready or an approval is
needed — handy when you run several agents at once and need to notice which one
wants you. **macOS only.**

> This is a handoff package. It contains the working plugin plus design docs. See
> `HANDOFF.md` to continue development, `docs/ARCHITECTURE.md` for how it works,
> `docs/PRIOR-ART.md` for related work and honest positioning, and
> `docs/PORTABILITY.md` for taking it to other agent CLIs.

## What you get

- **`/say`** — read the last response aloud (system/Siri voice).
- **`/say show`** — a floating read-along panel that highlights each word as it is
  read, with play/pause, prev/next sentence, click-to-jump, and a speed slider.
- **Chimes** — a sound when a response is ready (Stop) and when an approval is
  needed (Notification).

## Requirements

- macOS, Claude Code.
- For the floating panel: Xcode Command Line Tools (`xcode-select --install`) so it
  can self-compile. Without them it falls back to a browser read-along popup.

## Install

```
# In Claude Code, from the unzipped folder (or your Git URL after publishing):
/plugin marketplace add /absolute/path/to/say-aloud
/plugin install say-aloud@say-aloud
# Approve the plugin's hooks when prompted (or run /hooks).
```

First `/say show` compiles the panel once (a few seconds); subsequent runs are
instant.

## Quick start

- `/say` — speak the final block of the last response.
- `/say show` — open the read-along panel.
- `/say panel on` — make plain `/say` open the panel by default.
- `/say voice <name>` / `/say rate <wpm>` — set voice and speed.
- `/say config` — see current settings. Full list in `docs/ARCHITECTURE.md`.

To use a specific Siri voice, set it as your macOS system voice (System Settings →
Accessibility → Spoken Content → System Voice) and leave `/say voice` unset — the
plugin uses the system voice via the `say` command.

## Credit / related work

Reading agent responses aloud and notification chimes are prior art (see
`docs/PRIOR-ART.md`); the closest is [`Bin-Huang/claude-code-speak`](https://github.com/Bin-Huang/claude-code-speak).
The differentiated piece here is the floating read-along panel tied to Claude Code
and the parallel-agent attention workflow. The karaoke UI is inspired by read-along
apps like Speechify, Voice Dream Reader, and macOS Spoken Content.

## License

Add a license before publishing (MIT suggested).
