#!/bin/sh
# manager-plugin SessionStart (startup, resume, clear, compact) and SubagentStart hook: in a
# repository that uses the plugin (a .codemap.json, a manager-plugin rules marker in AGENTS.md or
# CLAUDE.md, or a marked self-training skill), adds one line to the session's or the subagent's
# context: the absolute, runnable `codemap.py query` and `skilltrain.py query` commands, and never
# to search the disk for them (an agent that doesn't know where a plugin script is tends to scan the
# whole disk for it). After a compaction, also in a manager run or a session that dispatched a
# plugin agent, one more line: the runnable `recall.py` command for one exact detail the summary
# lost. JSON `hookSpecificOutput.additionalContext`; silent elsewhere. The argument is
# the event. Plain POSIX sh; the logic is `scan_guard.py start`. It finds Python with
# find-python.sh, no forks (MANAGER_PYTHON, python3, python, py -3; a python3 or python under
# WindowsApps last), writes nothing and fails open (exit 0, no output) on any error.

input=$(cat) || exit 0
# This script's folder: $0 up to its last / or \ (Git Bash on Windows may pass C:\...\x.sh).
here=${0%[/\\]*}
script="$here/../skills/code-map/scripts/scan_guard.py"
[ -f "$script" ] || exit 0
root=${CLAUDE_PLUGIN_ROOT:-}
case "$root:$0" in
  :/* | :[A-Za-z]:[/\\]* | :\\\\*) root="$here/.." ;;
esac
[ -f "$here/find-python.sh" ] || exit 0
# The Python lookup (MANAGER_PYTHON, python3, python, py -3, WindowsApps last), no forks.
. "$here/find-python.sh"
event=${1:-SessionStart}
run_py() {
  out=$(printf '%s' "$input" | CODEMAP_NUDGE_PYTHON="$mp_name" CODEMAP_NUDGE_ROOT="$root" \
    PYTHONDONTWRITEBYTECODE=1 "$mp_exe" $mp_arg "$script" start "$event" 2>/dev/null) || return
  case "$out" in
    '{"hookSpecificOutput"'*) printf '%s\n' "$out" ;;
  esac
}
mp_python run_py
exit 0
