#!/bin/sh
# manager-plugin PreToolUse hook for Bash and PowerShell: blocks once per agent a command that waits
# by polling: a foreground `until`/`while` loop that sleeps (or a `for` loop that sleeps and tests a
# file or log), two such loops in one command, any PowerShell loop with Start-Sleep, and a
# `run_in_background` command that is only a wait loop. Two forms pass: one foreground marker wait
# (`timeout N` <= 600 s, every sleep >= 10 s, testing a marker or summary file with grep, test, [,
# ls, cat or tail) and a service readiness wait (`timeout N` <= 300 s, every sleep <= 5 s, probing
# with curl, wget, nc, pg_isready, `redis-cli ping` or docker health/inspect). Exit 2, one
# `manager-plugin:` line on stderr (run the job in the foreground with the Bash tool's timeout set,
# or detach it and hand back; repeat the command to run it anyway). In every session;
# MANAGER_POLL_HINT=off (also 0, false, no) turns it off. Plain POSIX sh; the logic is poll_hint.py
# beside the manager skill's usage.py, run only when the input names a sleep and a loop keyword,
# with the Python found with find-python.sh, no forks (MANAGER_PYTHON, python3, python, py -3; a
# python3 or python under WindowsApps last). It writes only its once-per-
# agent marker under the OS temp dir and fails open (exit 0, no output) on any error.

input=$(cat) || exit 0
case "${MANAGER_POLL_HINT:-}" in
  off | OFF | Off | 0 | false | FALSE | False | no | NO | No) exit 0 ;;
esac
command -v grep >/dev/null 2>&1 || exit 0
printf '%s' "$input" | grep -iq 'sleep' || exit 0
printf '%s' "$input" | grep -Eiq '(until|while|do)' || exit 0
# This script's folder: $0 up to its last / or \ (Git Bash on Windows may pass C:\...\x.sh).
here=${0%[/\\]*}
script="$here/../skills/manager/scripts/poll_hint.py"
[ -f "$script" ] || exit 0
[ -f "$here/find-python.sh" ] || exit 0
# The Python lookup (MANAGER_PYTHON, python3, python, py -3, WindowsApps last), no forks.
. "$here/find-python.sh"
run_py() {
  err=$(printf '%s' "$input" | PYTHONDONTWRITEBYTECODE=1 "$mp_exe" $mp_arg "$script" \
    2>&1 >/dev/null)
  status=$?
  case "$status:$err" in
    2:manager-plugin:*) printf '%s\n' "$err" >&2; exit 2 ;;
  esac
  return $status
}
mp_python run_py
exit 0
