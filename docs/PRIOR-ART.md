# Prior art and positioning

This document records what already exists in this space, so the project credits
the people who got here first and frames its own contribution honestly. It is
written for another agent (or person) to distill into the public README and any
"motivation / related work" section. Research date: 2026-06-07.

## The problem this project addresses

When you run one or more Claude Code agents, you spend a lot of time reading long
responses on screen — and when you run several agents in parallel, you also have
to notice *which* one needs you. The goal is to make that review hands-free and
glanceable:

1. Hear an agent's response read aloud instead of reading it.
2. Get an audible cue when a response is ready or an approval gate needs action,
   so you can keep your eyes elsewhere across parallel sessions.
3. Follow along visually when you do look — a karaoke-style read-along that shows
   exactly where the voice is, that floats over a fullscreen editor.

This is an accessibility and multitasking aid (eyes-free review, following along,
working while a long answer plays). None of those motivations are new; see below.

## What already exists (and we are NOT first to)

### Reading the last reply aloud via a slash command — already built
- **Bin-Huang/claude-code-speak** — a `/speak` slash command for Claude Code that
  reads the last assistant reply aloud, audio-only, with a `/stop-speak` to halt,
  markdown stripping, and background playback; macOS, installed by copying scripts
  into `~/.claude/`. Uses `edge-tts` (Microsoft Edge online voices, no API key).
  This is essentially our `/say` + `/say stop` in all but name. The core
  "slash command reads the last reply" idea is prior art.
  https://github.com/Bin-Huang/claude-code-speak

### Auto-speaking responses via the Stop hook — a crowded category
- **ybouhjira/claude-code-tts** — TTS via OpenAI's API, Stop hook speaks responses.
  https://github.com/ybouhjira/claude-code-tts
- **ktaletsk/claude-code-tts (Kokoro)** — local Kokoro TTS, Stop hook, smart
  interruption on new prompt, markdown stripping from the transcript.
  https://github.com/ktaletsk/claude-code-tts
- A "voice mode toggle" pattern (a `/voice` skill flips a flag file; a Stop hook
  pipes responses through TTS; a UserPromptSubmit hook tells the model its output
  will be spoken so it writes shorter, spoken-style replies). Documented at
  https://www.mandalivia.com/obsidian/adding-voice-mode-to-claude-code-with-a-stop-hook/

### Notification chimes / audio feedback — well covered
- **ChanMeng666/echook** — audio notifications for Claude Code / Cursor / Codex CLI:
  many hooks, voice + chime themes, TTS that can speak the final message, rate-limit
  alerts, status line. https://github.com/ChanMeng666/claude-code-audio-hooks
- **husniadil/cc-hooks** — audio feedback plugin: TTS announcements, sound effects,
  contextual messages, multiple providers/languages. https://github.com/husniadil/cc-hooks
- Write-ups: "claude-sounds" (https://daveschumaker.net/claude-sounds-better-notifications-for-claude-code/),
  alexop.dev sound-effects-with-hooks (https://alexop.dev/posts/how-i-added-sound-effects-to-claude-code-with-hooks/),
  scalebloom notification sounds (https://www.scalebloom.com/blog/claude-code-notification-sounds/).
  Our Stop/Notification chime is a reimplementation of this established pattern.

### Anthropic's own direction
- **Claude Code Voice Mode** — built-in spoken conversations + dictation (`/voice`,
  hold space, talk). https://support.claude.com/en/articles/11101966-use-voice-mode
- **Open accessibility request, anthropics/claude-code issue #58429** — "Built-in
  option to speak Claude's responses aloud." A native version may eventually ship,
  which would overlap the audio half of this project.
  https://github.com/anthropics/claude-code/issues/58429

### Karaoke read-along + floating control bar — standard in TTS / accessibility apps
- **Speechify**, **Voice Dream Reader**, **Natural Reader**, **Calibre** all do
  word-highlight read-along with a floating control bar (play/pause, speed). macOS
  **Spoken Content** has built-in word/sentence highlighting with configurable
  colors. The karaoke idea itself is old and well-established — but tied to ebooks,
  web pages, and documents, not to a coding agent's output.
  https://speechify.com/blog/best-text-to-speech-for-mac-os/

## What appears to be genuinely new here

A targeted web search (community forums, GitHub, vendor blogs) found no existing
project that combines:

- a floating, always-on-top, Apple-Music-style read-along panel (per-sentence
  focus, the spoken word highlighted, smooth scroll-centering) that
- is synchronized to **Claude Code agent responses**, using the macOS **system
  voice** (including Siri voices, which apps/`say -v` normally can't select — we
  reach it by driving the system `say` command with no `-v`), with
- click-a-sentence-to-jump, prev/next, speed, scroll-pause, and
- the parallel-agent attention workflow (chime to notice which agent needs you,
  then read-along to review it).

The defensible original contribution is **the read-along panel + the parallel-agent
attention workflow**, not "reading responses aloud" or "chimes," which are prior
art. Treat the audio `/say` and the chime as table-stakes plumbing that re-walks
ground others have covered.

## Recommended honest positioning (for the README)

- Lead with the **floating read-along panel**; describe the audio command and the
  chime as supporting plumbing, not as the innovation.
- State plainly that reading responses aloud and notification chimes are **prior
  art**, and link the projects above (especially `claude-code-speak`, the closest).
- Credit the read-along apps (Speechify, Voice Dream Reader, macOS Spoken Content)
  as the inspiration for the karaoke UI.
- Note Anthropic's own Voice Mode and issue #58429 — if a native "speak responses"
  lands, the audio half becomes redundant and the panel remains the differentiator.
- Frame the novelty as a **new combination for the Claude Code parallel-agent
  workflow**, not a brand-new idea. That is accurate and avoids overclaiming.

## Sources

- https://github.com/Bin-Huang/claude-code-speak
- https://github.com/ChanMeng666/claude-code-audio-hooks
- https://github.com/husniadil/cc-hooks
- https://github.com/ybouhjira/claude-code-tts
- https://github.com/ktaletsk/claude-code-tts
- https://www.mandalivia.com/obsidian/adding-voice-mode-to-claude-code-with-a-stop-hook/
- https://daveschumaker.net/claude-sounds-better-notifications-for-claude-code/
- https://alexop.dev/posts/how-i-added-sound-effects-to-claude-code-with-hooks/
- https://www.scalebloom.com/blog/claude-code-notification-sounds/
- https://support.claude.com/en/articles/11101966-use-voice-mode
- https://github.com/anthropics/claude-code/issues/58429
- https://speechify.com/blog/best-text-to-speech-for-mac-os/
