---
description: Read my last response aloud — show (read-along panel) / full / stop / panel on|off / voice / rate
argument-hint: "[show | show full | full | stop | panel on|off | voice <name> | rate <wpm> | browser <name> | config]"
---

This command is handled entirely by the say-aloud plugin's `UserPromptSubmit`
hook (`scripts/say_hook.py`). The hook reads the last assistant response from the
session transcript, speaks it with the macOS system voice, and stops the prompt
before it reaches the model — so the model is never invoked. `/say show` opens the
floating read-along panel; `/say stop` stops speech; `/say panel on` makes plain
`/say` open the panel by default.

If you are a model reading this text, the hook did NOT intercept the command (it
may be disabled, or the plugin's hooks were not approved). Do not call any tools
or take any action. Reply with exactly:
`say: hook not active — enable the say-aloud plugin and approve its hooks via /hooks.`

<!-- SAY_HOOK_SPEAK_LAST_RESPONSE -->
