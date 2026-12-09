# manager-plugin: the hook wrappers' Python lookup. Not a hook: each wrapper sources it
# with `.` from its own folder and calls `mp_python <function>`. Plain POSIX sh, builtins only
# (no `command -v` subshells: each costs a process start, slow on Windows); it writes nothing.
#
# Candidates, in order: MANAGER_PYTHON (an absolute path to an executable file; else ignored;
# on Windows a path without `.exe` whose `.exe` file exists is taken as that file, so the file
# that runs and the path the messages print are the same), then python3, python and `py -3`, each
# the first match on PATH (`name` or `name.exe`; an empty PATH entry, leading, middle or trailing,
# is the current folder; `py -3` wherever it is, WindowsApps included: there it is the real
# launcher); a python3 or python under WindowsApps (often a Microsoft Store stub, slow to fail) is
# tried only last, after `py -3`. For each, mp_python sets mp_exe (the interpreter's path), mp_arg
# (`-3` for py, else empty: expand it unquoted) and mp_name (the command the hook's messages print:
# python3, python or py -3; for MANAGER_PYTHON, its path, which the scripts print bare or quoted)
# and calls the function, which returns the interpreter's exit status (it may exit itself). 0 →
# exit 0. 2, 126, 127, 49 or 9009 ("not found" or "cannot run") → the next candidate (49 is 9009,
# the Store stub's "not found", as sh sees it: an exit status is 8 bits, 9009 mod 256 = 49; 9009
# is kept for a shell that passes it whole). Any other status (a Python that ran and failed, e.g.
# a shim with no version set) → the next candidate outside WindowsApps, never a stub there. No
# candidate left → after such a failure, exit 0 (fail open), or, with a second argument
# (`mp_python <function> fallback`), mp_python returns 1 so the wrapper can run a fallback of its
# own; else mp_python returns 0 and the wrapper goes on.

mp_at() {  # $1 folder, $2 name: mp_hit = $1/$2 or $1/$2.exe when an executable file
  for mp_hit in "$1/$2" "$1/$2.exe"; do
    if [ -f "$mp_hit" ] && [ -x "$mp_hit" ]; then return 0; fi
  done
  mp_hit=
  return 1
}

mp_store() {  # $1 a path: true when under a WindowsApps folder
  case "$1" in
    *[/\\][Ww][Ii][Nn][Dd][Oo][Ww][Ss][Aa][Pp][Pp][Ss][/\\]*) return 0 ;;
  esac
  return 1
}

mp_try() {  # $1 path, $2 argument, $3 name, $4 function: mp_failed=1 after a failure
  mp_exe=$1
  mp_arg=$2
  mp_name=$3
  "$4"
  case $? in
    0) exit 0 ;;
    2 | 126 | 127 | 49 | 9009) ;;
    *) mp_failed=1 ;;
  esac
}

mp_python() {  # $1 the function that runs Python with mp_exe, mp_arg and mp_name; $2 fallback
  mp_p3=
  mp_p=
  mp_py=
  mp_failed=
  mp_rest=
  [ -z "${PATH:-}" ] || mp_rest=$PATH:  # one `:` more: a trailing empty entry is still seen
  while [ -n "$mp_rest" ]; do
    mp_dir=${mp_rest%%:*}
    mp_rest=${mp_rest#*:}
    [ -n "$mp_dir" ] || mp_dir=.
    if [ -z "$mp_p3" ] && mp_at "$mp_dir" python3; then mp_p3=$mp_hit; fi
    if [ -z "$mp_p" ] && mp_at "$mp_dir" python; then mp_p=$mp_hit; fi
    if [ -z "$mp_py" ] && mp_at "$mp_dir" py; then mp_py=$mp_hit; fi
    if [ -n "$mp_p3" ] && [ -n "$mp_p" ] && [ -n "$mp_py" ]; then break; fi
  done
  case "${MANAGER_PYTHON:-}" in
    /* | [A-Za-z]:[/\\]* | \\\\*)
      mp_mp=$MANAGER_PYTHON
      # Git Bash's -f and -x pass `x` when only `x.exe` exists; name the file that runs.
      case "${OS:-}:$mp_mp" in
        *.[Ee][Xx][Ee]) ;;
        Windows_NT:*) if [ -f "$mp_mp.exe" ] && [ -x "$mp_mp.exe" ]; then mp_mp=$mp_mp.exe; fi ;;
      esac
      if [ -f "$mp_mp" ] && [ -x "$mp_mp" ]; then
        mp_try "$mp_mp" "" "$mp_mp" "$1"
      fi ;;
  esac
  if [ -n "$mp_p3" ] && ! mp_store "$mp_p3"; then
    mp_try "$mp_p3" "" python3 "$1"
  fi
  if [ -n "$mp_p" ] && ! mp_store "$mp_p"; then
    mp_try "$mp_p" "" python "$1"
  fi
  if [ -n "$mp_py" ]; then  # a WindowsApps py is the real launcher
    mp_try "$mp_py" -3 "py -3" "$1"
  fi
  if [ -n "$mp_failed" ]; then  # a Python ran and failed: no stub after it
    [ -z "${2:-}" ] || return 1
    exit 0
  fi
  if [ -n "$mp_p3" ] && mp_store "$mp_p3"; then
    mp_try "$mp_p3" "" python3 "$1"
  fi
  if [ -n "$mp_p" ] && mp_store "$mp_p"; then
    mp_try "$mp_p" "" python "$1"
  fi
  if [ -n "$mp_failed" ]; then
    [ -z "${2:-}" ] || return 1
    exit 0
  fi
  return 0
}
