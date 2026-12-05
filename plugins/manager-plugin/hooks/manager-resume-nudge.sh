#!/bin/sh
# manager-plugin PreToolUse hook on SendMessage: asks once before a message resumes a subagent at a
# large, cold context. A subagent's prompt cache lasts 5 minutes, or 1 hour where its agent file
# asks for it (the plugin's worker and implementer; Claude Code may ignore that), so a resume after
# it re-writes its whole context. When the message's target (`tool_input.to`, else `recipient`) is
# an agent whose transcript (<session transcript without .jsonl>/subagents/agent-<id>.jsonl) shows
# it has ended its turn with a last request of 150,000 tokens or more, or above 100,000 with its
# return older than its cache's life (3,600 s when that request wrote a 1-hour cache, its usage's
# `cache_creation.ephemeral_1h_input_tokens` above 0; else 300 s; untimed counts as old; the
# manager skill's Rotation numbers), it blocks the message once per return
# of that target (its last request's message id; exit 2, one `manager-plugin:` line on stderr: the
# context and age, prefer a fresh agent with a brief file or handoff note; send the same message
# again to resume it anyway). In every session, not only manager runs; MANAGER_RESUME_NUDGE=off
# turns it off. Plain POSIX sh; the logic is resume_nudge.py beside the manager skill's usage.py,
# run with the Python found much as the code-map skill's rule does (python3, python, py -3; on
# Windows, a python3 or python under WindowsApps is tried last, after py -3). It reads the hook
# input and the target's transcript end, writes only its once-per-return marker under the OS temp
# dir and fails open (exit 0, no output) on any error: no Python, no transcript, a running target, a
# target that is no agent.

input=$(cat) || exit 0
case "${MANAGER_RESUME_NUDGE:-}" in
  off | OFF | Off | 0 | false | FALSE | False | no | NO | No) exit 0 ;;
esac
# This script's folder: $0 up to its last / or \ (Git Bash on Windows may pass C:\...\x.sh).
here=${0%[/\\]*}
script="$here/../skills/manager/scripts/resume_nudge.py"
[ -f "$script" ] || exit 0
# A python3 or python under WindowsApps (often a Microsoft Store stub, slow to fail) is
# tried only last (`+`), after `py -3`.
for c in python3 python "py -3" +python3 +python; do
  case "$c:$(command -v "${c#+}" 2>/dev/null)" in
    +*[/\\][Ww][Ii][Nn][Dd][Oo][Ww][Ss][Aa][Pp][Pp][Ss][/\\]*) c=${c#+} ;;
    +* | *[/\\][Ww][Ii][Nn][Dd][Oo][Ww][Ss][Aa][Pp][Pp][Ss][/\\]*) continue ;;
  esac
  err=$(printf '%s' "$input" | PYTHONDONTWRITEBYTECODE=1 $c "$script" 2>&1 >/dev/null)
  status=$?
  case "$status:$err" in
    0:*) exit 0 ;;
    2:manager-plugin:*) printf '%s\n' "$err" >&2; exit 2 ;;
  esac
done
exit 0
