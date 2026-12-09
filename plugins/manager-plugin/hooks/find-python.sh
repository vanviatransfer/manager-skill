# manager-plugin: the hook wrappers' Python lookup. Not a hook: each wrapper sources it
# with `.` from its own folder and calls `mp_python <function>`. Plain POSIX sh, builtins only
# (no `command -v` subshells: each costs a process start, slow on Windows); it writes nothing.
#
# Candidates, in order: MANAGER_PYTHON (an absolute path to an executable file; else ignored),
# then python3, python and `py -3`, each the first match on PATH (`name` or `name.exe`); a
# python3 or python under WindowsApps (often a Microsoft Store stub, slow to fail) is tried
# only last, after `py -3`, and a `py` there not at all. For each, mp_python sets mp_exe (the
# interpreter's path), mp_arg (`-3` for py, else empty: expand it unquoted) and mp_name (the
# command the hook's messages print: python3, python or py -3; for MANAGER_PYTHON, the name of
# the first other candidate, else python3) and calls the function, which returns the
# interpreter's exit status (it may exit itself). 2, 126, 127 or 9009 (49 in sh: the Store
# stub's "not found") → the next candidate; any other status → exit 0 (fail open) at once. No
# candidate left → mp_python returns and the wrapper goes on.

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

mp_try() {  # $1 path, $2 argument, $3 name, $4 function
  mp_exe=$1
  mp_arg=$2
  mp_name=$3
  "$4"
  case $? in
    2 | 126 | 127 | 49 | 9009) return 0 ;;
  esac
  exit 0
}

mp_python() {  # $1 the function that runs Python with mp_exe, mp_arg and mp_name
  mp_p3=
  mp_p=
  mp_py=
  mp_rest=${PATH:-}
  while [ -n "$mp_rest" ]; do
    mp_dir=${mp_rest%%:*}
    case "$mp_rest" in
      *:*) mp_rest=${mp_rest#*:} ;;
      *) mp_rest= ;;
    esac
    [ -n "$mp_dir" ] || mp_dir=.
    if [ -z "$mp_p3" ] && mp_at "$mp_dir" python3; then mp_p3=$mp_hit; fi
    if [ -z "$mp_p" ] && mp_at "$mp_dir" python; then mp_p=$mp_hit; fi
    if [ -z "$mp_py" ] && mp_at "$mp_dir" py; then mp_py=$mp_hit; fi
    if [ -n "$mp_p3" ] && [ -n "$mp_p" ] && [ -n "$mp_py" ]; then break; fi
  done
  mp_label=python3
  if [ -n "$mp_p3" ] && ! mp_store "$mp_p3"; then mp_label=python3
  elif [ -n "$mp_p" ] && ! mp_store "$mp_p"; then mp_label=python
  elif [ -n "$mp_py" ] && ! mp_store "$mp_py"; then mp_label="py -3"
  elif [ -z "$mp_p3" ] && [ -n "$mp_p" ]; then mp_label=python
  fi
  case "${MANAGER_PYTHON:-}" in
    /* | [A-Za-z]:[/\\]* | \\\\*)
      if [ -f "$MANAGER_PYTHON" ] && [ -x "$MANAGER_PYTHON" ]; then
        mp_try "$MANAGER_PYTHON" "" "$mp_label" "$1"
      fi ;;
  esac
  if [ -n "$mp_p3" ] && ! mp_store "$mp_p3"; then mp_try "$mp_p3" "" python3 "$1"; fi
  if [ -n "$mp_p" ] && ! mp_store "$mp_p"; then mp_try "$mp_p" "" python "$1"; fi
  if [ -n "$mp_py" ] && ! mp_store "$mp_py"; then mp_try "$mp_py" -3 "py -3" "$1"; fi
  if [ -n "$mp_p3" ] && mp_store "$mp_p3"; then mp_try "$mp_p3" "" python3 "$1"; fi
  if [ -n "$mp_p" ] && mp_store "$mp_p"; then mp_try "$mp_p" "" python "$1"; fi
  return 0
}
