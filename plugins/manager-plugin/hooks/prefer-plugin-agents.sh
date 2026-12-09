#!/bin/sh
# manager-plugin PreToolUse hook for subagent spawns (Agent / Task tool).
# Blocks a general-purpose spawn (also one with no subagent_type, which defaults to it) and tells
# the model which restricted plugin agent to use instead. Exit 2 = block, stderr goes to the model.
# Escape hatch: a prompt containing "[general-purpose: <reason>]" is let through.
# In a manager run it also blocks a reviewer's reviewer-brief.md dispatch lacking the light-range
# field. It blocks a manager-plugin agent spawn with a non-empty top-level "name" in tool_input:
# with agent teams on, a named spawn starts as a teammate, which loads what the agents leave out.
# Plain POSIX sh + grep/sed, no other runtime; on any unexpected input it lets the call through.

command -v grep >/dev/null 2>&1 && command -v sed >/dev/null 2>&1 || exit 0
input=$(cat) || exit 0
case "$input" in
  *'"tool_input"'*) ;;
  *) exit 0 ;;
esac

# A missing or null subagent_type means general-purpose. The CLI matches names loosely (case,
# spaces, "-" and "_"), so compare a normalised form.
field=$(printf '%s' "$input" | grep -o '"subagent_type"[[:space:]]*:[[:space:]]*"[^"]*"' | head -n 1)
if [ -n "$field" ]; then
  type=$(printf '%s' "$field" | sed 's/.*:[[:space:]]*"\([^"]*\)"$/\1/')
else
  type=general-purpose
fi
norm=$(printf '%s' "$type" | tr 'A-Z' 'a-z' | tr -d ' _-')

# Named plugin spawn (0.9.91): a "name" key of tool_input with a non-empty string value. A key
# starts after "{" or ","; inside a JSON string its quotes are escaped, so prompt text never
# matches. Blocked whatever CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS says: the plugin never needs it.
case "$norm" in
  managerplugin:* | worker | researcher | reviewer | implementer | fallback)
    rest=${input#*'"tool_input"'}
    if printf '%s' "$rest" | tr '\r\n' '  ' |
      grep -q '[{,][[:space:]]*"name"[[:space:]]*:[[:space:]]*"[^"]'; then
      echo 'manager-plugin: drop "name" from this plugin agent call and dispatch again (address' \
        'the agent by its id later). With agent teams on, a named spawn starts as a teammate,' \
        'which loads CLAUDE.md, MCP servers and skills the plugin agents are built without.' >&2
      exit 2
    fi ;;
esac

# Reviewer gate (0.9.59): in a manager run (the session's marker exists), a reviewer dispatch
# (manager-plugin:reviewer or reviewer, or manager-plugin:fallback or general-purpose with
# "Role: reviewer") built from reviewer-brief.md must carry the light-range field. Other agents
# naming the file pass; a general-purpose reviewer then still meets the general-purpose rule.
key='"session_id"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9_-]\{1,\}\)"'
case "$norm:$input" in
  managerplugin:reviewer:*reviewer-brief.md* | reviewer:*reviewer-brief.md* | \
  managerplugin:fallback:*'Role: reviewer'*reviewer-brief.md* | \
  managerplugin:fallback:*reviewer-brief.md*'Role: reviewer'* | \
  generalpurpose:*'Role: reviewer'*reviewer-brief.md* | \
  generalpurpose:*reviewer-brief.md*'Role: reviewer'*)
    if [ -n "${HOME:-}" ] && ! printf '%s' "$input" | grep -q '"agent_id"[[:space:]]*:'; then
      id=$(printf '%s' "$input" | sed -n -e "/$key/{" -e "s/.*$key.*/\\1/p" -e q -e '}' \
        2>/dev/null) || id=
      if [ -n "$id" ] && [ -f "$HOME/.claude/manager-runs/active/$id" ] &&
        ! printf '%s' "$input" | grep -qF 'Light-checked since last full review:'; then
        echo 'manager-plugin: a reviewer-brief.md dispatch in a manager run needs the field' \
          '"Light-checked since last full review:" (references/review-round.md "Light range").' >&2
        exit 2
      fi
    fi
    [ "$norm" = generalpurpose ] || exit 0 ;;
esac

case "$input" in
  *'[general-purpose:'*) exit 0 ;;
esac

[ "$norm" = "generalpurpose" ] || exit 0

cat >&2 <<'MSG'
manager-plugin: general-purpose is blocked here because it loads every skill, MCP server and tool
(about 77k start tokens measured once, against about 9k for manager-plugin:worker). Re-dispatch
with the agent that fits the task:
- manager-plugin:worker: a task that changes files (implement, fix, refactor, docs, tests, a PR),
  or one that runs code to measure something;
- manager-plugin:researcher: read-only research or a lookup that ends in a report;
- manager-plugin:reviewer: an independent review of a change.
If none can do it (it needs a tool they don't have), add "[general-purpose: <reason>]" to the
prompt and dispatch general-purpose again.
MSG
exit 2
