#!/bin/bash
# Attention chime for Claude Code.
#
#   chime.sh stop     always play  -- used by the Stop hook (a response is ready)
#   chime.sh notify   play only for action-needed notifications (approval gates)
#
# The Notification payload arrives on stdin as JSON; we chime only when it is a
# permission/elicitation gate so idle/auth notifications stay quiet. Matching on
# the raw payload keeps this robust across notification_type naming differences.
#
# Sound is overridable:  export CLAUDE_CHIME_SOUND=/System/Library/Sounds/Hero.aiff
MODE="${1:-stop}"
SOUND="${CLAUDE_CHIME_SOUND:-/System/Library/Sounds/Glass.aiff}"

if [ "$MODE" = "notify" ]; then
  payload="$(cat)"
  case "$payload" in
    *permission*|*elicitation_dialog*|*tool_use*) : ;;  # action needed -> chime
    *) exit 0 ;;                                          # idle/auth/etc -> quiet
  esac
else
  cat >/dev/null 2>&1   # drain stdin so we never block the caller
fi

[ -f "$SOUND" ] || exit 0
( afplay "$SOUND" >/dev/null 2>&1 & ) >/dev/null 2>&1
exit 0
