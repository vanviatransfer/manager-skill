#!/bin/sh
# manager-plugin SessionStart hook: when the code-map rules block in AGENTS.md or CLAUDE.md at the
# top of the session's repository is older than this plugin's template (its begin marker carries a
# lower version, or none and the block's text differs from the template), print one line on stdout,
# which Claude Code adds to the session's context. The line is an offer: unless a manager run is
# starting (its setup PR updates the block), the session asks the user once whether to run the
# named `codemap.py rules-hint` command and commit the change, and runs it only on a yes. Silent
# everywhere else (no repository, no block, a current block, an unversioned block with the
# template's text). Plain POSIX sh; it finds Python with find-python.sh, no forks (MANAGER_PYTHON,
# python3, python, py -3; a python3 or python under WindowsApps last), reads those two files only,
# writes nothing and fails open (exit 0, no output) on any error.

input=$(cat) || exit 0
# This script's folder: $0 up to its last / or \ (Git Bash on Windows may pass C:\...\x.sh).
here=${0%[/\\]*}
script="$here/../skills/code-map/scripts/codemap.py"
[ -f "$script" ] || exit 0
[ -f "$here/find-python.sh" ] || exit 0
# The Python lookup (MANAGER_PYTHON, python3, python, py -3, WindowsApps last), no forks.
. "$here/find-python.sh"
run_py() {
  out=$(printf '%s' "$input" | PYTHONDONTWRITEBYTECODE=1 "$mp_exe" $mp_arg "$script" \
    session-hook --python "$mp_name" 2>/dev/null) || return
  case "$out" in
    manager-plugin:*) printf '%s\n' "$out" ;;
  esac
}
mp_python run_py
exit 0
