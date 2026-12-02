#!/usr/bin/env python3
"""record_row: appends one phase row to a run record, built from the phase's review-ledger lines.

Usage:
  record_row.py RECORD PHASE --outcome landed|blocked (--ledger FILE | --line TEXT ...)
                [--risk R] [--models IMPL/REV] [--impl-context N] [--review-context N,...]
                [--blockers TAGS] [--skipped TEXT] [--fallback TEXT] [--header LINE]

The row is `references/run-record.md`'s phase line. From the ledger (`--ledger`: the phase PR's
comment bodies, pasted, `-` for stdin; `--line`: one ledger line, repeatable) come `rounds` and
`verdicts`: the round lines of this record's run id (from its header) in round order, `INTEGRATE`
left out; `rounds` counts the reviewers' verdicts (`PASS`, `PASS WITH NOTES`, `CHANGES
REQUIRED`). A phase blocked earlier keeps only the lines after its last `blocked:` line when it
lands. A light-checked phase (no reviewer verdict) gets rounds `0`, review context `0` and model
rev `none`. A blocked row's verdicts end with `blocked`. The other fields come from the options;
contexts default to `unknown`, the rest to `none`.

Before writing, the row is checked with `record_check.py`'s own rules; a row it would flag, a
ledger line not in the ledger's form, a landed outcome whose last verdict is not a pass, or a
missing record without `--header` is refused (exit 1, nothing written). A row for the same phase
with the same verdicts already in the record is not written again (exit 0, `already recorded:`),
so a re-run or the run-close reconcile (`references/final-report.md`) is safe. The check and the
append run under a lock file beside the record (`<record>.lock`), and the row is one appended
write, so two calls close together never interleave or duplicate. Exit 2: a file error.
Standard library only; prints one line: `appended: <row>` or `already recorded: <row>`.
"""
import argparse
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # beside it, also under `-I`
import record_check  # noqa: E402

PASSES = ("PASS", "PASS WITH NOTES", "PASS (light check)", "PASS (clean integration)")
REVIEWS = ("PASS", "PASS WITH NOTES", "CHANGES REQUIRED")
ROUND = re.compile(r"review-ledger (\S+) round (\d+): (PASS WITH NOTES|CHANGES REQUIRED|PASS "
                   r"\((?:light check|clean integration)\)|PASS|INTEGRATE)"
                   r"( \(validation not run\))? at ")
BLOCKED = re.compile(r"review-ledger (\S+) blocked: ")
LOCK_WAIT, LOCK_STALE = 20.0, 120.0


class Refused(Exception):
    """The row is not written: the message says why."""


def ledger_lines(lines):
    """The ledger-like lines among pasted comment bodies, Markdown signs stripped; a drifted one
    (not in record_check's ledger form) is refused."""
    found = []
    for line in lines:
        if not record_check.LEDGER_START.match(line):
            continue
        if record_check.check_ledger([line]):
            raise Refused("ledger line not in the ledger's form: %s" % line.strip()[:80])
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
    elif outcome == "blocked" and len(marks) > 1:
        events = events[marks[-2] + 1:]
    rounds = sorted(e for e in events if e[0] != "blocked")
    verdicts = [verdict for _, verdict in rounds]
    if outcome == "landed" and (not verdicts or verdicts[-1] not in PASSES):
        raise Refused("landed, but the last verdict is not a pass: %s"
                      % (", ".join(verdicts) or "no ledger line of run %s" % run_id))
    if outcome == "blocked":
        verdicts.append("blocked")
    return sum(1 for v in verdicts if v.split(" (validation")[0] in REVIEWS), verdicts


def build_row(args, run_id, lines):
    rounds, verdicts = verdicts_from(lines, run_id, args.outcome)
    models, review = args.models, args.review_context
    if rounds == 0 and "PASS (light check)" in verdicts:
        impl, _, rev = models.partition("/")
        if rev not in ("", "none") or review not in (None, "0"):
            raise Refused("a light-checked row has model rev `none` and review context 0")
        models, review = impl + "/none", "0"
    fields = [args.phase, args.risk, models, str(rounds), args.impl_context,
              review if review is not None else "unknown", ", ".join(verdicts) or "none",
              args.blockers, args.skipped, args.fallback]
    for field in fields:
        if not field.strip() or "|" in field or "\n" in field:
            raise Refused("a field is empty or holds `|` or a line break: %r" % field)
    if re.search(r"\s", args.phase) or args.phase in ("usage", "summary:"):
        raise Refused("phase id with a space, or `usage`/`summary:`: %r" % args.phase)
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


def same_phase(lines, row):
    """The row already recorded for this phase with the same verdicts, else None."""
    new = record_check.fields(row)
    key = (new[0], [v.strip() for v in new[6].split(",")])
    for line in lines:
        old = record_check.fields(line)
        if len(old) == record_check.PHASE_FIELDS and old[0] not in ("usage", "summary:"):
            if (old[0], [v.strip() for v in old[6].split(",")]) == key:
                return line
    return None


class Lock(object):
    """`<record>.lock`, created exclusively; a lock older than LOCK_STALE seconds is stale."""

    def __init__(self, path):
        self.path = path + ".lock"

    def __enter__(self):
        deadline = time.time() + LOCK_WAIT
        while True:
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > LOCK_STALE:
                        os.remove(self.path)
                        continue
                except OSError:
                    continue
                if time.time() > deadline:
                    raise OSError("lock held: %s" % self.path)
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            os.remove(self.path)
        except OSError:
            pass


def append(path, row, header):
    """('appended' | 'already recorded', row) and a note when a summary: line precedes it."""
    with Lock(path):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except FileNotFoundError:
            text = ""
        lines = text.splitlines()
        if not lines:
            if not header:
                raise Refused("no record at %s: give --header to start it" % path)
            chunk = "\n".join([header, record_check.COLUMNS[0], record_check.COLUMNS[1]]) + "\n"
        else:
            if not record_check.HEADER.match(lines[0]):
                raise Refused("the record's first line is not its header")
            old = same_phase(lines, row)
            if old:
                return "already recorded", old, False
            chunk = "" if text.endswith("\n") else "\n"
        data = (chunk + row + "\n").encode("utf-8")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
        return "appended", row, any(line.startswith("summary:") for line in lines)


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
    ap.add_argument("--models", default="unknown/unknown", help="<impl model>/<review model>")
    ap.add_argument("--impl-context", default="unknown")
    ap.add_argument("--review-context", default=None, help="one value per round, `, ` joined")
    ap.add_argument("--blockers", default="none", help="blocker classes, kebab-case tags")
    ap.add_argument("--skipped", default="none")
    ap.add_argument("--fallback", default="none")
    ap.add_argument("--header", metavar="LINE", help="the record's header, if it has none yet")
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
        row = build_row(args, run_id, ledger_lines(pasted + args.line))
        validate(row, header)
        status, line, late = append(args.record, row, header)
    except Refused as why:
        print("record_row.py: refused: %s" % why, file=sys.stderr)
        return 1
    except OSError as error:
        print("record_row.py: %s" % error, file=sys.stderr)
        return 2
    print("%s: %s" % (status, line))
    if late:
        print("note: a summary: line precedes this row; append a new summary: line",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
