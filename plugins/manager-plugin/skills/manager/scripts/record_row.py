#!/usr/bin/env python3
"""record_row: appends one phase row to a run record, built from the phase's review-ledger lines.

Usage:
  record_row.py RECORD PHASE --outcome landed|blocked (--ledger FILE | --line TEXT ...)
                (--impl-agent ID[=MODEL] ... [--review-agent ID[=MODEL] ...] | --no-agents WHY)
                [--research-agent ID[=MODEL] ...] [--critic-agent ID[=MODEL] ...]
                [--session SID] [--risk R] [--models IMPL/REV] [--impl-context N]
                [--review-context N,...] [--blockers TAGS] [--skipped TEXT] [--fallback TEXT]
                [--header LINE]

The row is `references/run-record.md`'s phase line. From the ledger (`--ledger`: the phase PR's
comment bodies, pasted, `-` for stdin; `--line`: one ledger line, repeatable) come `rounds` and
`verdicts`: the round lines of this record's run id (from its header) in round order, `INTEGRATE`
and the run-end audit's line left out (a round line that holds `Run-end audit of`, or whose next
non-blank line starts with it: `references/review-round.md` posts that line right after the
audit's round line, in the same comment); `rounds` counts the
reviewers' verdicts (`PASS`, `PASS WITH NOTES`, `CHANGES REQUIRED`). A phase blocked earlier
keeps only the lines after its last `blocked:` line when it lands; a blocked row only those
between the previous `blocked:` line (or the start) and its last one. A light-checked phase (no
reviewer verdict) gets rounds `0`, review context `0` and model rev `none` (`--models` without
a rev, or not given: impl `unknown`). A blocked row's verdicts end with `blocked`. The other
fields come from the options; models and contexts default to `unknown`, the rest to `none`.

Agent ids (since plugin 0.9.59): `--impl-agent` once per implementer of the phase, in order, and
`--review-agent` once per review round (the last rounds, when fewer are given; a reviewer resumed
for a second round is named twice), each an id as the Agent tool returned it, `=MODEL` as
`usage.py` takes it. Without `--impl-agent`, or with review rounds and no `--review-agent`, the
row is refused unless `--no-agents WHY` says why no id is held (a compaction lost it). With
`--session SID` (the **Run marker** file's name), `usage.py` runs in-process for those agents and
their `usage` lines are written with the row, before it, in the same locked append. Each agent's
`context at return` (from those lines; without `--session`, from the record's last `usage` line
of that id) then replaces a typed `--impl-context` (joined by `+`) or round's
`--review-context`: a figure measured after a compaction is the real one, a typed one may be a
size from before it. A repeated id (a resumed agent) gives its figure only to its last place;
earlier places count as having none. A part with no figure keeps its typed value when the typed
field has one part per agent (per round), else `unknown`; a measured figure is never dropped (a
typed field that can't be aligned stays as typed only when no part has a figure).
Research step (since 0.9.95): `--research-agent` once per researcher of the phase's research
step and `--critic-agent` once per critic (`references/research-step.md`); with `--session`
their `usage` lines are written with the row too, the critic's with role `critic` (a researcher
type, kept apart from the researchers). They fill no context field.

Plugin version (since 0.9.70): when the record's current version (its last `version | <v>` line,
else the header's `plugin <v>`) differs from this plugin's (`plugin.json`), a `version |
<running>` line is written first in the same append (rows after it ran on that version); none
when equal, when the running version can't be read, or when the row is already recorded. The
header is never rewritten. Notes on stderr: `context from usage: ...` when a figure was used;
`note: the record was at plugin <old>; wrote ...` when that line was written;
after a `PASS (light check)` or (since 0.9.60) `PASS
(clean integration)` row, `open light range: phases <a>, <b>; the next reviewer dispatch
carries Light-checked since last full review:` (the landed light and clean-integration rows at
the record's end); after a `PASS (light check)` row whose `--risk` is not `standard` (since
0.9.99), `light gate: phase <p> is Risk: <risk>; the gate needs standard: unless an owner's
Light checks: line covers it, name it in the final report` (`record_check.py`'s `light-risk`,
which this script does not refuse: the row records what happened).

Before writing, the row is checked with `record_check.py`'s own rules; a row it would flag, a
ledger line not in the ledger's form, a landed outcome whose last verdict is not a pass, or a
missing record without `--header` is refused (exit 1, nothing written). A phase and outcome already
in the record is not written again (exit 0, `already recorded:`), whatever its other fields: a
row's outcome is `blocked` when its verdicts end with `blocked`, else `landed`, and a batched row
`<a>+<b>+<c>` holds each of its parts (`record_check.phase_outcomes`). This lookup runs first, so a
re-run or the run-close reconcile (`references/final-report.md`) with no options is safe. The
lookup and the append run under a lock file beside the record (`<record>.lock`; one older than 120
s is stale and moved aside atomically before removal; on Windows a lock just removed by its holder
is "delete pending" for a moment and counts as held), and the row is one appended write, so two
calls close together never interleave or duplicate. Exit 2: a usage error (argparse's own); exit 3:
a file error (unreadable record or ledger, a lock held over 20 s, or on Windows a lock create
still refused at 20 s, naming the permission error).
Standard library only; prints one line: `appended: <row>` or `already recorded: <row>`; notes
go to stderr.
"""
import argparse
import json
import os
import re
import sys
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # beside it, also under `-I`
import record_check  # noqa: E402
import usage  # noqa: E402

PLUGIN_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..",
                           ".claude-plugin", "plugin.json")

PASSES = ("PASS", "PASS WITH NOTES", "PASS (light check)", "PASS (clean integration)")
REVIEWS = ("PASS", "PASS WITH NOTES", "CHANGES REQUIRED")
ROUND = re.compile(r"review-ledger (\S+) round (\d+): (PASS WITH NOTES|CHANGES REQUIRED|PASS "
                   r"\((?:light check|clean integration)\)|PASS|INTEGRATE)"
                   r"( \(validation not run\))? at ")
BLOCKED = re.compile(r"review-ledger (\S+) blocked: ")
AUDIT = re.compile(r"[\s>*_`#]*Run-end audit of ")
LOCK_WAIT, LOCK_STALE = 20.0, 120.0
WINDOWS = os.name == "nt"


class Refused(Exception):
    """The row is not written: the message says why."""


def ledger_lines(lines):
    """The ledger-like lines among pasted comment bodies, Markdown signs stripped; a drifted one
    (not in record_check's ledger form) is refused. The run-end audit's round line (it holds
    `Run-end audit of`, or its next non-blank line starts with it) is left out: no phase's."""
    found = []
    for number, line in enumerate(lines):
        if not record_check.LEDGER_START.match(line):
            continue
        if record_check.check_ledger([line]):
            raise Refused("ledger line not in the ledger's form: %s" % line.strip()[:80])
        after = next((text for text in lines[number + 1:] if text.strip()), "")
        if "Run-end audit of " in line or AUDIT.match(after):
            continue
        text = re.sub(r"^[\s>*_`#]+", "", line).rstrip()
        found.append(text.rstrip(record_check.LEDGER_END).rstrip())
    return found


def verdicts_from(lines, run_id, outcome):
    """(rounds, [verdict]) for this run's ledger lines of one phase and the row's outcome."""
    events = []
    for text in lines:
        blocked = BLOCKED.match(text)
        if blocked:
            if blocked.group(1) == run_id and events[-1:] != [("blocked", None)]:
                events.append(("blocked", None))
            continue
        found = ROUND.match(text)
        if found and found.group(1) == run_id and found.group(3) != "INTEGRATE":
            event = (int(found.group(2)), found.group(3) + (found.group(4) or ""))
            if event not in events:
                events.append(event)
    marks = [i for i, (kind, _) in enumerate(events) if kind == "blocked"]
    if outcome == "landed" and marks:
        events = events[marks[-1] + 1:]
    elif outcome == "blocked" and marks:  # between the previous mark (or the start) and the last
        events = events[(marks[-2] + 1 if len(marks) > 1 else 0):marks[-1]]
    rounds = sorted(e for e in events if e[0] != "blocked")
    verdicts = [verdict for _, verdict in rounds]
    if outcome == "landed" and (not verdicts or verdicts[-1] not in PASSES):
        raise Refused("landed, but the last verdict is not a pass: %s"
                      % (", ".join(verdicts) or "no ledger line of run %s" % run_id))
    if outcome == "blocked":
        verdicts.append("blocked")
    return sum(1 for v in verdicts if v.split(" (validation")[0] in REVIEWS), verdicts


def returned(lines, agent):
    """`context at return` of the last `usage` line of `agent` in the record's lines, as text,
    or None: no such line, or no number there."""
    found = None
    for line in lines:
        parts = record_check.fields(line)
        if parts[0] == "usage" and len(parts) in record_check.USAGE_FIELDS \
                and parts[1] == agent:
            found = parts[10] if parts[10].isdigit() else None
    return found


def agent_id(value):
    return value.partition("=")[0]


def require_agents(args, rounds):
    """Refuses a row without the agent ids it needs, unless `--no-agents` says why."""
    if args.no_agents is not None:
        if not args.no_agents.strip():
            raise Refused("--no-agents needs a reason")
        return
    if not args.impl_agent:
        raise Refused("no --impl-agent: name each implementer's id, or --no-agents <why>")
    if rounds and not args.review_agent:
        raise Refused("no --review-agent for %d review round(s): name each round's reviewer, "
                      "or --no-agents <why>" % rounds)


def usage_lines(session, agents):
    """`usage.py`'s lines for the agents (`ID[=MODEL]`, each once), and the ids of those it
    found no transcript of."""
    if not usage.NAME.fullmatch(session):
        raise Refused("--session is no session id: %r" % session)
    expected = dict(usage.expect(agent) for agent in agents)
    found, missing = [], []
    for row in usage.rows(session, list(expected)):
        if row[2] is None:
            missing.append(row[0])
        big = usage.large(usage.paths(session, row[0]))
        found.append(usage.render(*row, expected=expected.get(row[0], ()), big=big))
    return found, missing


def critic_role(lines, critics):
    """The `usage` lines, a critic's with role `critic` (it runs as a researcher type)."""
    found = []
    for line in lines:
        parts = line.split(" | ")
        if len(parts) > 2 and parts[1] in critics:
            parts[2] = "critic"
        found.append(" | ".join(parts))
    return found


def merged(typed, values, joiner):
    """A context field: each agent's figure (None: none), a part without one from the typed
    field when it has one part per value, else `unknown`. A measured figure is never dropped:
    a typed field that can't be aligned stays as typed only when no place has a figure."""
    split = r"\s*\+\s*" if joiner == "+" else r"\s*,\s*"
    given = typed not in (None, "unknown")
    parts = re.split(split, typed.strip()) if given else None
    aligned = parts if parts and len(parts) == len(values) else None
    if given and aligned is None and not any(values):
        return typed
    return joiner.join(value or (aligned[i] if aligned else "unknown")
                       for i, value in enumerate(values))


def last_only(lines, agents):
    """Each agent's `context at return`, only at the last place of a repeated id (a resumed
    agent's line holds its last round's size); earlier places get None."""
    ids = [agent_id(agent) for agent in agents]
    return [returned(lines, name) if name not in ids[i + 1:] else None
            for i, name in enumerate(ids)]


def fill(args, lines, rounds):
    """The contexts from the agents' `context at return` in `lines` (see the docstring); a note
    for stderr, or None when no figure was used."""
    impl = last_only(lines, args.impl_agent)
    review = last_only(lines, args.review_agent)
    if len(review) > rounds:
        raise Refused("%d --review-agent for %d review round(s)" % (len(review), rounds))
    said = []
    if impl:
        old, args.impl_context = args.impl_context, merged(args.impl_context, impl, "+")
        said.append(("impl", old, args.impl_context, any(impl)))
    if review:
        values = [None] * (rounds - len(review)) + review
        old = args.review_context
        args.review_context = merged(old, values, ", ")
        said.append(("review", old, args.review_context, any(review)))
    parts = ["%s %s%s" % (kind, new, " (typed %s replaced)" % old
                          if old not in (None, "unknown", new) else "")
             for kind, old, new, used in said if used]
    return "context from usage: " + "; ".join(parts) if parts else None


def running_version():
    """This plugin's version (`plugin.json`), or None when it can't be read."""
    try:
        with open(PLUGIN_JSON, encoding="utf-8") as fh:
            running = json.load(fh).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return running if isinstance(running, str) and record_check.VERSION.match(running) else None


def record_version(lines):
    """The record's current plugin version: its last `version | <v>` line's, else the
    header's, else None."""
    found = None
    for line in lines[1:]:
        parts = record_check.fields(line)
        if parts[0] == "version" and len(parts) == 2:
            found = parts[1]
    if found is None and lines:
        header = re.search(r" · plugin (\S+) · ", lines[0])
        found = header.group(1) if header else None
    return found


def version_line(lines, running):
    """`version | <running>` when the record's current version differs from the running one,
    else None (equal, or the running version unknown)."""
    old = record_version(lines)
    if running and old != running:
        return "version | " + running
    return None


def version_note(lines, written):
    """The stderr note for a written `version` line."""
    return ("note: the record was at plugin %s; wrote `%s` before this row"
            % (record_version(lines) or "unknown", written))


def light_note(lines):
    """The open light range note for the record's lines (light and clean-integration rows),
    or None."""
    tail = record_check.light_tail(lines)
    if not tail:
        return None
    phases = [part for _, parts in tail for part in parts[0].split("+")]
    return ("open light range: phases %s; the next reviewer dispatch carries Light-checked "
            "since last full review:" % ", ".join(phases))


def build_row(args, rounds, verdicts):
    models, review = args.models, args.review_context
    if rounds == 0 and "PASS (light check)" in verdicts:
        impl, _, rev = (models or "unknown").partition("/")
        if rev not in ("", "none") or review not in (None, "0"):
            raise Refused("a light-checked row has model rev `none` and review context 0")
        models, review = impl + "/none", "0"
    models = models or "unknown/unknown"
    fields = [args.phase, args.risk, models, str(rounds), args.impl_context,
              review if review is not None else "unknown", ", ".join(verdicts) or "none",
              args.blockers, args.skipped, args.fallback]
    for field in fields:
        if not field.strip() or "|" in field or "\n" in field:
            raise Refused("a field is empty or holds `|` or a line break: %r" % field)
    if re.search(r"\s", args.phase) or args.phase in ("usage", "summary:", "version"):
        raise Refused("phase id with a space, or `usage`/`summary:`/`version`: %r" % args.phase)
    return " | ".join(fields)


def validate(row, header):
    """record_check's findings for the row alone, in a record otherwise clean."""
    probe = [header, record_check.COLUMNS[0], record_check.COLUMNS[1], row,
             "summary: phases landed 0, blocked 0; context impl unknown, review unknown; "
             "compactions 0; owner questions 0"]
    found, _ = record_check.check_record(probe, no_marker=True)
    bad = ["%s: %s" % (rule, text) for number, rule, text in found if number == 4]
    if bad:
        raise Refused("record_check would flag the row: " + bad[0])


def same_phase(lines, phase, outcome):
    """The row already recorded for this phase and outcome, else None (record_check's
    `phase_outcomes`: a batched `<a>+<b>` row holds `a`)."""
    for number, old in record_check.phase_lines(lines):
        held = record_check.phase_outcomes(old)
        if number > 1 and held[0][1] == outcome and phase in [old[0]] + [p for p, _ in held]:
            return lines[number - 1]
    return None


def read_record(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except FileNotFoundError:
        return ""


def same_file(one, two):
    return (one.st_ino, one.st_mtime_ns) == (two.st_ino, two.st_mtime_ns)


class Lock(object):
    """`<record>.lock`, created exclusively; a lock older than LOCK_STALE seconds is stale."""

    def __init__(self, path):
        self.path = path + ".lock"
        self.mine = None

    def __enter__(self):
        deadline = time.time() + LOCK_WAIT
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    self.mine = os.fstat(fd)
                finally:
                    os.close(fd)
                return self
            except (FileExistsError, PermissionError) as error:
                # Windows: a lock just removed is "delete pending" for a moment, and creating it
                # again fails with EACCES, not EEXIST: wait as for a held lock, no stale check.
                if isinstance(error, PermissionError) and not WINDOWS:
                    raise
                if isinstance(error, FileExistsError) and self.clear_stale():
                    continue
                if time.time() > deadline:
                    if isinstance(error, PermissionError):
                        raise
                    raise OSError("lock held: %s" % self.path)
                time.sleep(0.05)

    def clear_stale(self):
        """True when the lock is gone or was stale and is removed. The stale file is first renamed
        to a name of this call's own, so of two callers that both saw it stale only one moves it;
        a file that is not the one judged stale (a fresh lock made meanwhile) is put back. Never
        removed unless it is the stale one: when the put-back fails (a third caller's lock already
        there, no hard links), it stays under its `.stale` name, harmless; that one time its holder
        and the newcomer may overlap (the remaining limit)."""
        try:
            seen = os.stat(self.path)
        except OSError:
            return True
        if time.time() - seen.st_mtime <= LOCK_STALE:
            return False
        aside = "%s.%s.stale" % (self.path, uuid.uuid4().hex)
        try:
            os.rename(self.path, aside)
        except OSError:
            return True  # another caller moved it first
        try:
            if not same_file(os.stat(aside), seen):
                os.link(aside, self.path)  # not the stale one: put it back
            os.remove(aside)
        except OSError:
            pass  # put-back failed: keep the other caller's lock, and the newcomer's
        return True

    def __exit__(self, *exc):
        try:
            if same_file(os.stat(self.path), self.mine):
                os.remove(self.path)
        except OSError:
            pass


def append(path, row, header, phase, outcome, before=(), running=None):
    """('appended' | 'already recorded', row, whether a summary: line precedes it, the record's
    lines after the write, the note on a written `version` line or None); `before`: lines (the
    agents' `usage` lines) written with the row, before it, in the same write; `running`: this
    plugin's version: a `version | <running>` line goes first when the record's differs."""
    with Lock(path):
        text = read_record(path)
        lines = text.splitlines()
        if not lines:
            if not header:
                raise Refused("no record at %s: give --header to start it" % path)
            chunk = "\n".join([header, record_check.COLUMNS[0], record_check.COLUMNS[1]]) + "\n"
            seen = [header]
        else:
            if not record_check.HEADER.match(lines[0]):
                raise Refused("the record's first line is not its header")
            old = same_phase(lines, phase, outcome)
            if old:
                return "already recorded", old, False, lines, None
            chunk = "" if text.endswith("\n") else "\n"
            seen = lines
        written = version_line(seen, running)
        note = version_note(seen, written) if written else None
        before = ([written] if written else []) + list(before)
        data = (chunk + "".join(line + "\n" for line in before) + row + "\n").encode("utf-8")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
        late = any(line.startswith("summary:") for line in lines)
        return "appended", row, late, (text + data.decode("utf-8")).splitlines(), note


def run_id_of(path, header):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            first = fh.readline().rstrip("\n")
    except FileNotFoundError:
        first = ""
    first = first or header or ""
    if not record_check.HEADER.match(first):
        raise Refused("no header (`# <repo> <run-id> · plugin <version> · model strategy: "
                      "<strategy>`) in the record or --header")
    return first, first.split()[2]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="record_row.py", description="Append one phase row to a "
                                 "run record from its review-ledger lines; refuses a bad row.")
    ap.add_argument("record", metavar="RECORD")
    ap.add_argument("phase", metavar="PHASE")
    ap.add_argument("--outcome", choices=("landed", "blocked"), required=True)
    ap.add_argument("--ledger", metavar="FILE", help="the phase PR's comment bodies; - = stdin")
    ap.add_argument("--line", action="append", default=[], help="one ledger line (repeatable)")
    ap.add_argument("--risk", default="standard")
    ap.add_argument("--models", default=None, help="<impl model>/<review model>; default "
                    "unknown/unknown (light check: unknown/none)")
    ap.add_argument("--impl-context", default="unknown")
    ap.add_argument("--review-context", default=None, help="one value per round, `, ` joined")
    ap.add_argument("--blockers", default="none", help="blocker classes, kebab-case tags")
    ap.add_argument("--skipped", default="none")
    ap.add_argument("--fallback", default="none")
    ap.add_argument("--header", metavar="LINE", help="the record's header, if it has none yet")
    ap.add_argument("--impl-agent", metavar="ID[=MODEL]", action="append", default=[],
                    help="an implementer's agent id, one per implementer (repeatable); its "
                         "`context at return` is the impl context")
    ap.add_argument("--review-agent", metavar="ID[=MODEL]", action="append", default=[],
                    help="a round's reviewer id, one per round (repeatable)")
    ap.add_argument("--research-agent", metavar="ID[=MODEL]", action="append", default=[],
                    help="a research-step researcher's id (repeatable)")
    ap.add_argument("--critic-agent", metavar="ID[=MODEL]", action="append", default=[],
                    help="a research-step critic's id (repeatable); its usage role: critic")
    ap.add_argument("--no-agents", metavar="WHY", help="no agent id held: why")
    ap.add_argument("--session", metavar="SID", help="the session id (the run marker's name): "
                    "write the agents' usage lines with the row")
    args = ap.parse_args(argv)
    try:
        if args.ledger == "-":
            pasted = sys.stdin.read().splitlines()
        elif args.ledger:
            with open(args.ledger, encoding="utf-8", errors="replace") as fh:
                pasted = fh.read().splitlines()
        else:
            pasted = []
        header, run_id = run_id_of(args.record, args.header)
        recorded = read_record(args.record).splitlines()
        old = same_phase(recorded, args.phase, args.outcome)
        if old:
            print("already recorded: %s" % old)
            return 0
        rounds, verdicts = verdicts_from(ledger_lines(pasted + args.line), run_id, args.outcome)
        require_agents(args, rounds)
        agents = (args.impl_agent + args.review_agent + args.research_agent
                  + args.critic_agent)
        for agent in agents:
            if not usage.NAME.fullmatch(agent_id(agent)):
                raise Refused("no agent id: %r" % agent)
        before, missing = [], []
        if args.session and agents:
            before, missing = usage_lines(args.session, agents)
            before = critic_role(before, {agent_id(agent) for agent in args.critic_agent})
        said = fill(args, before if args.session else recorded, rounds)
        row = build_row(args, rounds, verdicts)
        validate(row, header)
        status, line, late, after, version = append(args.record, row, header, args.phase,
                                                    args.outcome, before, running_version())
    except Refused as why:
        print("record_row.py: refused: %s" % why, file=sys.stderr)
        return 1
    except OSError as error:
        print("record_row.py: %s" % error, file=sys.stderr)
        return 3
    print("%s: %s" % (status, line))
    notes = [said, version] if status == "appended" else []
    notes += ["note: no transcript of agent %s in session %s" % (name, args.session)
              for name in missing]
    if status == "appended" and verdicts[-1:] in (["PASS (light check)"],
                                                  ["PASS (clean integration)"]):
        notes.append(light_note(after))
    if (status == "appended" and verdicts[-1:] == ["PASS (light check)"]
            and args.risk != "standard"):
        notes.append("light gate: phase %s is Risk: %s; the gate needs standard: unless an "
                     "owner's Light checks: line covers it, name it in the final report"
                     % (args.phase, args.risk))
    for note in notes:
        if note:
            print(note, file=sys.stderr)
    if late:
        print("note: a summary: line precedes this row; append a new summary: line",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
