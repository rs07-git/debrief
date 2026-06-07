# Portability: making this work across coding-agent CLIs

Research date: 2026-06-07. Question: what does it take to run this on other agent
CLIs (OpenAI Codex CLI, Gemini CLI, Google Antigravity) instead of only Claude
Code? Short answer: largely doable — those tools all now have the same three
primitives this is built on (lifecycle hooks, custom commands, on-disk
transcripts). The heavy pieces (the read-along panel and the chime) are already
tool-agnostic; only thin glue is Claude-specific.

## The three things we depend on, per tool

| Need | Claude Code | OpenAI Codex CLI | Gemini CLI | Antigravity 2.0 |
|---|---|---|---|---|
| Chime on "response ready" / approval | `Stop` + `Notification` hooks | `Stop` + `PermissionRequest` hooks; also built-in `notify` program + `tui.notifications` (`agent-turn-complete`, `approval-requested`) | `Stop` + tool hooks (v0.26+) | JSON hooks (inspect/decide/transform) |
| Trigger the read-aloud | slash command | `~/.codex/prompts/*.md` (front matter + `argument-hint`) | TOML custom commands | slash commands |
| Read the last response | `~/.claude/.../*.jsonl` | `~/.codex/history.jsonl` / session JSONL (`--json` stream: `turn.completed`, `item.*`) | session logs (`GEMINI_SESSION_ID`) | not yet documented |

Codex is nearly 1:1 — it even shares the hook event names (`UserPromptSubmit`,
`Stop`, `PermissionRequest`).

## What is portable as-is

- `say_panel` (the read-along panel) and `chime.sh` take text / play a sound. They
  do not care which CLI invoked them. ~90% of the value is already tool-agnostic.
- The markdown-cleaning and "extract the last assistant message" logic is reusable;
  only the *source location/format* differs per tool.

## What needs a thin per-tool adapter (the actual work)

1. **Transcript adapter** — one small "get the last assistant message" function per
   tool (locate + parse its log). Claude's is done. Codex and Gemini have documented
   JSONL/session formats. Antigravity needs discovery.
2. **Hook + command config** in each tool's format — mechanical:
   Claude `settings.json` / Codex `config.toml` or `hooks.json` / Gemini
   `settings.json` / Antigravity JSON hooks; command files in each tool's location.

## The one thing that does NOT port cleanly

The "`/say` with no model turn" trick (Claude `UserPromptSubmit` + `continue:false`
blocking the prompt) depends on the tool letting a prompt-submit hook *block* the
turn. Unconfirmed whether Codex/Gemini allow that. Two options:

- Accept a model turn for `/say` on those tools (works, slightly less clean), or
- **Decouple the trigger** — a global hotkey or menu-bar helper that reads "the
  latest assistant message from whichever tool's transcript" and speaks it. This is
  the most universal design: independent of any CLI's command/block support, one
  hotkey works everywhere. Response-ready chimes can likewise be made universal by
  **watching the transcript file** for a new assistant message rather than relying
  on each tool's hook.

## Recommended universal architecture

- **Core** (tool-agnostic): `say_panel` + `chime.sh` + extractor + markdown-cleaner.
- **Adapters** (per tool): transcript locator/parser + a hooks/command config file.
- **Optional common trigger layer**: global hotkey / menu-bar app + transcript
  file-watcher, for tools without a blocking command or to avoid per-tool command
  systems entirely.

## Per-tool verdict

- **Codex CLI** — strong. Hooks (`Stop`, `PermissionRequest`), `notify`/`tui.notifications`,
  JSONL transcript, prompt commands. Chime + read-aloud both feasible; verify whether
  a prompt hook can block before promising the in-chat (no-model-turn) `/say` (else
  use the hotkey trigger).
- **Gemini CLI** — strong. Hooks (v0.26+), TOML commands, session transcript. Same
  caveat on blocking.
- **Antigravity 2.0** — probable. Has JSON hooks, slash commands, plugins, subagents.
  It is an IDE+CLI; transcript format least documented — needs investigation first.

## Two caveats that bound all of the above

- **Cross-CLI is not cross-OS.** Everything still rides on macOS (`say`, `afplay`,
  AppKit). Supporting Linux/Windows users of these CLIs is a separate, larger lift
  (different TTS engine + a non-AppKit window). The portability here is about *which
  agent tool*, on macOS.
- These capabilities were read from current vendor docs (2026-06); none of the
  non-Claude adapters has been built or tested yet, and the "can a prompt hook block
  the turn" question on Codex/Gemini is the specific item to validate first.

## Sources

- https://developers.openai.com/codex/hooks
- https://developers.openai.com/codex/cli/slash-commands
- https://developers.openai.com/codex/config-reference
- https://geminicli.com/docs/hooks/
- https://developers.googleblog.com/tailor-gemini-cli-to-your-workflow-with-hooks/
- https://antigravity.google/blog/google-io-2026-feature-deep-dive
