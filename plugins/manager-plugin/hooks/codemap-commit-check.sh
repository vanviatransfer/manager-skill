#!/bin/sh
# manager-plugin PreToolUse hook for Bash: before a `git commit`, in a repository whose
# .codemap.json has "commit_check": true, block the commit while the code map is stale, or while its
# rebuilt pages are not staged (exit 2, one line on stderr telling the model to rebuild the map and
# `git add` its pages, each as a command of its own: the hook runs before the command starts, so it
# does not see what is chained in front of the commit). Off unless a repository opts in. Plain POSIX
# sh; it finds Python with find-python.sh, no forks (MANAGER_PYTHON, python3, python, py -3; a
# python3 or python under WindowsApps last) and fails open (exit 0) when there is no Python, no
# opt-in, or any error. It writes nothing (one exception, from git: a map page's clean filter that
# stores what it cleans, git-lfs, may add that page's object under .git/lfs/objects when the check
# has git hash the page).

input=$(cat) || exit 0
case "$input" in
  *commit*) ;;
  *) exit 0 ;;
esac
# This script's folder: $0 up to its last / or \ (Git Bash on Windows may pass C:\...\x.sh).
here=${0%[/\\]*}
script="$here/../skills/code-map/scripts/codemap.py"
[ -f "$script" ] || exit 0
[ -f "$here/find-python.sh" ] || exit 0
# The Python lookup (MANAGER_PYTHON, python3, python, py -3, WindowsApps last), no forks.
. "$here/find-python.sh"
run_py() {
  err=$(printf '%s' "$input" | PYTHONDONTWRITEBYTECODE=1 "$mp_exe" $mp_arg "$script" \
    claude-hook --python "$mp_name" 2>&1 >/dev/null)
  status=$?
  case "$status:$err" in
    2:codemap:*) printf '%s\n' "$err" >&2; exit 2 ;;
  esac
  return $status
}
mp_python run_py
exit 0
