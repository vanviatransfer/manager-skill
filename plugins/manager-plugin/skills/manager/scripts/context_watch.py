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
(`hookSpecificOutput.additionalContext`): at the next phase boundary, never mid-phase, make sure
the run's notes file (`~/.claude/manager-runs/notes/<session id>.md`) is current, without
printing the notes, then tell the owner in one line, without stopping or waiting, that they may
interrupt, run `/compact` and say "continue" (the manager's `references/establish-state.md`,
**Context hook**). So the line comes once per crossing, not after every subagent return above
the budget. Only the requests after the transcript's last
`compact_boundary` record count: no earlier such request since then, or in the end read at all
→ the line comes, as for a first crossing. Several subagents spawned in one request: the line
comes only at the hook whose input's `tool_use_id` is that request's first Agent or Task call
(no id, or one not among them → it comes). Stateless: nothing but the transcript records
whether the line came before.

The budget is relative (plugin 0.9.50): the floor + GROWTH_RUN (100,000 tokens). The floor is
the input tokens (input + cache read + cache writes, as `--start` counts them) of the first
request after the transcript's last `compact_boundary` record (none → from its start) that called
the Agent or Task tool (plugin 0.9.51): what every request of this context carries (system prompt,
tools, skills, the compaction's summary, and the skill, references, briefs and notes the manager
re-reads before its first dispatch), so no absolute number fits every client and the re-reads
don't eat the growth. To find it the whole transcript is read, line by line, parsing only a line
that names a compaction, or a usage and a tool call before the floor is found (`head`); no such
request there yet → silent. The line names both terms. The environment variable
`MANAGER_CONTEXT_BUDGET` (a whole number above 0) sets an absolute budget instead, which wins;
anything else in it is ignored. It is no `.codemap.json` setting: an orchestrator has one
context, whichever repository the run works in.

Nothing is printed otherwise: no marker for the session, a subagent's own tool call (the input
carries an agent id), a context at or under the budget, one already over it at the previous
Agent call, no transcript, no request in its end or no floor, an input that can't be read. Only the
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

GROWTH_RUN = 100000  # tokens a run's context may grow over its floor before the line comes
GROWTH = 40000  # `--start`: tokens a session may have grown over its first request before a run
LINE = ("manager-plugin: this session's context is {size:,} tokens, over the manager run's "
        "budget of {budget:,}{basis}: at the next phase boundary, update your notes file "
        "(never print it), then tell the owner, no question, of `/compact`; go on "
        "(establish-state.md, Context hook). (If no manager run is in progress any more, "
        "ignore this line and remove ~/.claude/manager-runs/active/{session} and "
        "~/.claude/manager-runs/notes/{session}.md.)")
BASIS = " (floor {floor:,} + {growth:,})"  # the relative budget's terms
SPAWN = ("Agent", "Task")  # the tools this hook follows (hooks.json: `Agent|Task`)


def budget(path):
    """(the budget, its floor or None): `MANAGER_CONTEXT_BUDGET` when it is a whole number above
    0 (no floor), else the floor (`head` with `compaction`) + GROWTH_RUN; (None, None) when the
    transcript has no floor yet."""
    try:
        value = int(os.environ.get("MANAGER_CONTEXT_BUDGET", ""))
    except ValueError:
        value = 0
    if value > 0:
        return value, None
    found = head(path, compaction=True)
    return (None, None) if found is None else (found[1] + GROWTH_RUN, found[1])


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
    size, before, ids = sizes(path)
    if size is None:
        return None
    limit, floor = budget(path)
    if limit is None or size <= limit or (before is not None and before > limit):
        return None
    # Subagents spawned in one message: the line comes once, at the hook of that message's first
    # Agent or Task call. An id not among that request's calls (or no id) can't be placed: it
    # comes, as before.
    call = data.get("tool_use_id")
    if isinstance(call, str) and call in ids and call != ids[0]:
        return None
    basis = "" if floor is None else BASIS.format(floor=floor, growth=GROWTH_RUN)
    return LINE.format(size=size, budget=limit, basis=basis, session=session)


def head(path, compaction=False):
    """(time or None, input tokens) of a transcript's first request, or None: none, or a file
    that can't be read. With `compaction`, the first request after its last `compact_boundary`
    record (none → from its start) that called the Agent or Task tool, the first dispatch, made
    once the manager's re-reads are done: the whole file is read, line by line, parsing only a
    line that names a compaction, or a usage and a tool call before that request is found.
    Without, the file is read up to its first request."""
    found = None
    try:
        with open(path, "rb") as fh:
            for text in fh:
                bound = compaction and b"compact_boundary" in text
                if not bound and (found is not None or b'"usage"' not in text
                                  or compaction and b'"tool_use"' not in text):
                    continue
                try:
                    record = json.loads(text.decode("utf-8", "replace"))
                except (ValueError, RecursionError):
                    continue
                if not isinstance(record, dict):
                    continue
                if bound and record.get("type") == "system" \
                        and record.get("subtype") == "compact_boundary":
                    found = None
                    continue
                request = usage.request(record) if found is None else None
                if request and (not compaction or calls(record)):
                    found = (usage.when(record), prompt(request[1]))
                    if not compaction:
                        break
    except (OSError, ValueError):
        return None
    return found


def ends(path):
    """(the first request's (time or None, input tokens), the last one's) of a transcript, each
    None when it has none. The file is read up to its first request, and its end."""
    tail = None
    for record, _ in usage.back(path):
        tail = (usage.when(record), prompt(record["message"]["usage"]))
        break
    return head(path), tail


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
