#!/usr/bin/env python3
"""context_watch: tells a manager run's orchestrator once when its own context crosses the budget.

Usage:
  context_watch.py MARKERS < the hook input
  context_watch.py --start SESSION_ID

The logic of `hooks/manager-context-watch.sh`, the plugin's PostToolUse hook on the Agent tool.
MARKERS is the folder of the run markers (`~/.claude/manager-runs/active`): one file per session
with a manager run in progress, named by the session id. When the hook input's session has one,
the last request in its transcript (the input's `transcript_path`; `usage.back` reads only the
file's end) held more tokens than the budget, and the request before it that called the Agent
or Task tool (this hook's previous chance to speak) held no more than the budget, one line of
JSON is printed, the hook output that adds one line to the session's context
(`hookSpecificOutput.additionalContext`): make sure the run's notes file
(`~/.claude/manager-runs/notes/<session id>.md`) is current, without printing the notes, and
suggest `/compact` to the owner once, at the next stop. So the line comes once per crossing, not
after every subagent return above the budget. Only the requests after the transcript's last
`compact_boundary` record count: no earlier such request since then, or in the end read at all
→ the line comes, as for a first crossing. Several subagents spawned in one request: the line
comes only at the hook whose input's `tool_use_id` is that request's first Agent or Task call
(no id, or one not among them → it comes). Stateless: nothing but the transcript records
whether the line came before.

The budget is 200,000 tokens; the environment variable `MANAGER_CONTEXT_BUDGET` (a whole number
above 0) sets another. It is no `.codemap.json` setting: an orchestrator has one context,
whichever repository the run works in.

Nothing is printed otherwise: no marker for the session, a subagent's own tool call (the input
carries an agent id), a context at or under the budget, one already over it at the previous
Agent call, no transcript or no request in its end, an input that can't be read. Only the
Python standard library is used (Python 3.8+); the marker and the transcript are only read,
nothing is written and nothing is sent anywhere. Exit status 0, whatever happens.

`--start SESSION_ID` (plugin 0.9.49), the run-start context check the manager runs at step 0,
before the model-strategy gate: one line,

  start context | first <tokens> | latest <tokens> | growth <tokens> | over|under <GROWTH>

- first: the input tokens (input + cache read + cache writes, as `usage.py --prefix` counts them)
  of the session's first request, the floor every request of this session carries (system
  prompt, tools, skills: about 85k in a fresh Desktop session; a CLI one may be lower), so no
  absolute threshold fits every client. latest: the same of the session's latest request (the
  one that ran this command); growth: latest - first. `over` when growth is above GROWTH
  (40,000 tokens: what the session added before the run, which every orchestrator request of
  the run would re-read), else `under`. Every transcript of the session is read
  (`usage.find`, as `usage.py` finds them): the first request is the earliest-stamped first
  request of the files, the latest the latest-stamped last one (`usage.back`, the files' ends).
- Nothing is printed for a session id that is no name, no transcript, or no request in one:
  the check fails open, and so does any error.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # usage.py: beside this file
import usage  # noqa: E402

BUDGET = 200000
GROWTH = 40000  # `--start`: tokens a session may have grown over its first request before a run
LINE = ("manager-plugin: this session's context is {size:,} tokens, over the manager run's "
        "budget of {budget:,}: make sure your notes file is current (never print the notes), "
        "and when you next stop for the owner, suggest once that they run `/compact` before "
        "they answer. (If no manager run is in progress any more, ignore this line and remove "
        "~/.claude/manager-runs/active/{session} and ~/.claude/manager-runs/notes/{session}.md.)")
SPAWN = ("Agent", "Task")  # the tools this hook follows (hooks.json: `Agent|Task`)


def budget():
    try:
        value = int(os.environ.get("MANAGER_CONTEXT_BUDGET", ""))
    except ValueError:
        return BUDGET
    return value if value > 0 else BUDGET


def calls(record):
    """The ids of the Agent or Task tool calls in a request record's content, in its order."""
    content = record["message"].get("content")
    return [part.get("id") for part in content if isinstance(part, dict)
            and part.get("type") == "tool_use" and part.get("name") in SPAWN] \
        if isinstance(content, list) else []


def sizes(path):
    """(the last request's context size, the one of the last request before it that called the
    Agent or Task tool or None, the ids of the last request's Agent and Task calls in order), or
    (None, None, []): no request in the transcript's end since its last compaction. A request
    has a record per content block, all with its message id; the last one read is complete.
    Nothing from before a `compact_boundary` record counts: the context began again there."""
    current = key = None
    ids = []
    seen = {}  # message id -> its size, from its last record
    for record, size in usage.back(path, compaction=True):
        name = record["message"]["id"]
        if current is None:
            current, key = size, name
        if name == key:
            ids[:0] = calls(record)  # read from the end back: an earlier record goes first
            continue
        seen.setdefault(name, size)
        if calls(record):
            return current, seen[name], ids
    return current, None, ids


def line(data, markers):
    """The context line for a hook input, or None."""
    if not isinstance(data, dict) or data.get("agent_id"):
        return None
    session, path = data.get("session_id"), data.get("transcript_path")
    if not isinstance(session, str) or not usage.NAME.fullmatch(session) \
            or not isinstance(path, str) \
            or not os.path.isfile(os.path.join(markers, session)):
        return None
    (size, before, ids), limit = sizes(path), budget()
    if size is None or size <= limit or (before is not None and before > limit):
        return None
    # Subagents spawned in one message: the line comes once, at the hook of that message's first
    # Agent or Task call. An id not among that request's calls (or no id) can't be placed: it
    # comes, as before.
    call = data.get("tool_use_id")
    if isinstance(call, str) and call in ids and call != ids[0]:
        return None
    return LINE.format(size=size, budget=limit, session=session)


def ends(path):
    """(the first request's (time or None, input tokens), the last one's) of a transcript, each
    None when it has none. The file is read up to its first request, and its end."""
    head = tail = None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for text in fh:
                if '"usage"' not in text:
                    continue
                try:
                    record = json.loads(text)
                except (ValueError, RecursionError):
                    continue
                found = usage.request(record) if isinstance(record, dict) else None
                if found:
                    head = (usage.when(record), prompt(found[1]))
                    break
    except OSError:
        return None, None
    for record, _ in usage.back(path):
        tail = (usage.when(record), prompt(record["message"]["usage"]))
        break
    return head, tail


def prompt(use):
    return sum(usage.count(use, key) for key in usage.PROMPT)


def start_line(session):
    """The `--start` line of a session, or None."""
    if not isinstance(session, str) or not usage.NAME.fullmatch(session):
        return None
    found = [ends(path) for path in usage.find(session)[0]]
    heads = [head for head, _ in found if head]
    tails = [tail for _, tail in found if tail]
    if not heads or not tails:
        return None
    first = min(heads, key=lambda item: (item[0] is None, item[0] or 0))[1]
    latest = max(tails, key=lambda item: (item[0] is not None, item[0] or 0))[1]
    growth = latest - first
    return "start context | first %d | latest %d | growth %d | %s %d" % (
        first, latest, growth, "over" if growth > GROWTH else "under", GROWTH)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--start"]:
        try:
            text = start_line(argv[1])
            if text:
                print(text)
        except Exception:  # an advisory check: it fails open
            pass
        return 0
    try:
        markers = argv[0]
        text = line(json.loads(sys.stdin.buffer.read()), markers)
        if text:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                                     "additionalContext": text}}))
    except Exception:  # an advisory hook: it fails open
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
