#!/usr/bin/env python3
"""resume_nudge: asks once before a message resumes a subagent at a large, cold context.

Usage:
  resume_nudge.py < the hook input

The logic of `hooks/manager-resume-nudge.sh`, the plugin's PreToolUse hook on the SendMessage
tool. A subagent's prompt cache lasts 5 minutes, or 1 hour where its agent file asks for it
(`experimental.cacheTtl: 1h`, the plugin's worker and implementer; Claude Code may ignore it):
a message that resumes one after its turn ended re-writes its whole context into the cache once
that cache has expired. This script reads the target agent's transcript and blocks the message
once (exit 2, one line on stderr) when the target has ended its turn and its last request held
150,000 tokens or more, or more than 100,000 with its return older than the cache's life (or
untimed): the numbers of the manager skill's **Rotation** rule (`references/dispatch.md`). The
cache's life is 3,600 seconds when that last request wrote a 1-hour cache
(`usage.cache_creation.ephemeral_1h_input_tokens` above 0), else 300: a request without that
split, or that wrote none, counts as the 5-minute cache. The line gives the target's context and
age, says that a resume re-writes its cache, and to prefer a fresh agent given a brief file or a
handoff note (git and the PR are the state); sending the same message again is allowed.

Hook input (measured on one session, not in Claude Code's docs, so every field may be absent):
`tool_input.to` is the target agent id (`recipient` holds the same; `to` wins); the input's
`transcript_path` is the session's transcript, and the target's is
`<transcript_path without .jsonl>/subagents/agent-<to>.jsonl`, joined with the separator the
path itself uses (a Windows path keeps its backslashes). Only the end of that file is read
(`usage.back`). Its last request is the last assistant record's message id (the records of one
message repeat its usage; the last one counts); after a `compact_boundary`, only requests after
it count. Context = input + cache creation + cache read + output tokens of that request (its
1-hour write: the same record's usage); its return time is that record's timestamp. The target
has ended its turn when that request calls SubagentHandback or its `stop_reason` is a value
other than `tool_use`; a running target gets the message queued mid-run (no cache cost):
nothing is said. A message whose text
(`tool_input.message`, else `content`) starts with `Handoff:` always passes: the Rotation rule
itself asks a large agent for its handoff note that way, within the cache's life.

State: once per (session, target, return): the return is the target's last request's message
id, so each new return over the thresholds asks again (0.9.38; before, one block per session and
target let a later, larger resume through). An empty marker file in the search nudge's state folder
under the OS temp dir (`search_nudge.mark`, which writes nothing when that dir is inside a
repository). The environment variable MANAGER_RESUME_NUDGE=off (also 0, false, no) turns the
hook off.

Silent, exit 0: that variable, no target or one that is no agent id (a `uds:` pipe, a name, a
`recipient_kind` without "agent" in it, such as "session"), no transcript or no request in its
end, a running target, a context under the thresholds, the second message to that target after
the same return, a state file that can't be written, any parse error or exception. Standard library
only (Python 3.8+); nothing is sent anywhere.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # usage.py: beside this file
import usage  # noqa: E402

FULL = 150000  # a resume at or above this always re-writes too much (dispatch.md, Rotation)
COLD = 100000  # above this, a return older than the cache's life is costly too
CACHE_SECONDS = 300  # a subagent's prompt cache: the 5-minute one
HOUR_SECONDS = 3600  # its 1-hour one, when its last request wrote a 1-hour cache
OFF = ("off", "0", "false", "no")
HANDBACK = "SubagentHandback"
LINE = ("manager-plugin: agent {agent} ended its turn {age} with {size:,} tokens of context; "
        "a message now resumes it and re-writes its whole prompt cache (its cache lasts about "
        "{life}). Prefer a fresh agent given a brief file or a handoff note (git and the "
        "PR are the state; the manager skill's Rotation rule); to resume this one anyway, send the "
        "same message again and it will be allowed.")


def target(data):
    """The target agent id of a SendMessage hook input, or None."""
    ti = data.get("tool_input")
    if not isinstance(ti, dict):
        return None
    kind = ti.get("recipient_kind")
    if isinstance(kind, str) and "agent" not in kind.lower():
        return None  # a session, a pipe: no subagent transcript
    to = ti.get("to") if isinstance(ti.get("to"), str) and ti.get("to") else ti.get("recipient")
    if not isinstance(to, str) or not usage.NAME.fullmatch(to):
        return None
    return to


def handoff(data):
    """True for the Rotation rule's own request for a handoff note: a message whose text starts
    with `Handoff:` (`tool_input.message`, else `content`), which must reach the agent."""
    ti = data["tool_input"]
    for field in ("message", "content"):
        if isinstance(ti.get(field), str):
            return ti[field].lstrip().startswith("Handoff:")
    return False


def transcript_of(path, agent):
    """`<path without .jsonl>/subagents/agent-<agent>.jsonl`, with the path's own separator."""
    if not isinstance(path, str) or not path.endswith(".jsonl"):
        return None
    base = path[:-len(".jsonl")]
    sep = "\\" if base.rfind("\\") > base.rfind("/") else "/"
    return sep.join((base, "subagents", "agent-%s.jsonl" % agent))


def calls_handback(record):
    content = record["message"].get("content")
    return isinstance(content, list) and any(
        isinstance(part, dict) and part.get("type") == "tool_use" and part.get("name") == HANDBACK
        for part in content)


def wrote_hour(record):
    """True when a request record's usage shows a 1-hour cache write (its split by lifetime);
    no split, or none written for 1 hour: False, the 5-minute cache."""
    written = record["message"].get("usage")
    written = written.get("cache_creation") if isinstance(written, dict) else None
    return usage.count(written, "ephemeral_1h_input_tokens") > 0


def last_return(path):
    """(context size, return time or None, ended, message id, cache seconds) of a transcript's
    last request since its last compaction, or None: no request there."""
    key = found = None
    ended = False
    for record, size in usage.back(path, compaction=True):
        name = record["message"].get("id")
        if found is None:
            key, stop = name, record["message"].get("stop_reason")
            # a last request that wrote no cache at all counts as 5 minutes, even for a 1-hour
            # agent: the safe direction (an early block, which a resend clears)
            life = HOUR_SECONDS if wrote_hour(record) else CACHE_SECONDS
            found = (size, usage.when(record))
            ended = isinstance(stop, str) and stop != "tool_use"
        elif name != key:
            break
        if calls_handback(record):
            ended = True
    return None if found is None else found + (ended, key, life)


def age_text(seconds):
    if seconds is None:
        return "at an unknown time"
    minutes = int(seconds // 60)
    if minutes < 1:
        return "%d s ago" % max(0, int(seconds))
    return "%d min ago" % minutes


def line(data, now=None, mark=None):
    """The blocking line for a hook input, or None. `mark(key)` records the block (True: first
    time); by default `search_nudge.mark`."""
    if not isinstance(data, dict):
        return None
    if os.environ.get("MANAGER_RESUME_NUDGE", "").strip().lower() in OFF:
        return None
    session, agent = data.get("session_id"), target(data)
    if not isinstance(session, str) or not session or agent is None or handoff(data):
        return None
    path = transcript_of(data.get("transcript_path"), agent)
    if not path or not os.path.isfile(path):
        return None
    found = last_return(path)
    if found is None:
        return None
    size, returned, ended, key, life = found
    if not ended:
        return None
    now = time.time() if now is None else now
    age = None if returned is None else now - returned
    if not (size >= FULL or (size > COLD and (age is None or age > life))):
        return None
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "code-map",
                                    "scripts"))
    import search_nudge
    mark = search_nudge.mark if mark is None else mark
    cwd = data.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        cwd = os.getcwd()
    # As the search nudge: no record at or below the repository, the input cwd or this cwd.
    keep_out = tuple(d for d in (search_nudge.find_top(cwd), cwd, os.getcwd()) if d)
    # Keyed on the return (its message id, never its time: that may be missing), so each new
    # return over the thresholds asks once again.
    if not mark("resume-nudge\0%s\0%s\0%s" % (session, agent, key), keep_out):
        return None
    return LINE.format(agent=agent, age=age_text(age), size=size,
                       life="1 hour" if life == HOUR_SECONDS else "5 minutes")


def main():
    try:
        text = line(json.loads(sys.stdin.buffer.read().decode("utf-8", "replace")))
    except Exception:  # an advisory hook: it fails open
        return 0
    if not text:
        return 0
    print(text, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
