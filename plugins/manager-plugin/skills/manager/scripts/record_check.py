#!/usr/bin/env python3
"""record_check: flags where a run record breaks the format `references/run-record.md` sets.

Usage:
  record_check.py RECORD [--usage FILE] [--ledger FILE]

Reads the files, writes nothing and never edits the record: it checks only the rules that file
already states, at run close (`references/final-report.md`), and invents none. One line per
violation, `<file>:<line>: <rule>: <text>` (the text cut to 80 characters), then exit 1; a clean
record prints nothing and exits 0; a file that can't be read exits 2 with a message on stderr.

The rules, by name:
- free-text: a line that is none of the header (`# <repo> <run-id> · plugin <version> · model
  strategy: <strategy>`), the two column lines, a phase line (10 fields between ` | `), a `usage`
  line (14 fields, as `usage.py` prints them) or a `summary:` line. Blank lines are not counted.
- header, columns: the header missing from the first line; a column line missing.
- integer: a number field that is not an integer or `unknown` (`193k`, `~150000`, `?`, `1.5`):
  a phase line's `impl context` (parts joined by `+`) and `review context per round` (one
  value per round; parts split at `+`, `,`, `/`, `;` or spaces); a `usage` line's `requests`
  to `seconds`; a `summary:` line's counts and totals.
- rounds: a phase line's `rounds` that is not one integer (or `unknown`).
- blocker-tag: a `blocker classes` entry (entries split at `,`, `;`, `/` or `+`) that is not a
  short kebab-case tag (`locking`, `validation-gap`): spaces, parentheses, capitals or other
  signs; `none` or an empty field passes.
- summary-format: a `summary:` line not in the format's shape (`summary: phases landed <n>,
  blocked <n>; context impl <n> (+<k> unknown) | unknown, review ... ; compactions <n>; owner
  questions <n>`).
- missing-summary: no `summary:` line; phase-after-summary: a phase line after the last one (the
  rules ask for a new `summary:` line then).
- missing-orchestrator: no `usage | orchestrator | ...` line (the rules' exception, no run
  marker, is still reported: say so in the final report).
- missing-agent (`--usage FILE`: `usage.py` output for the run's agents): an agent of a `usage`
  line there with no `usage` line in the record; the line number is the usage file's.
- ledger (`--ledger FILE`: the run's PR comment bodies, pasted): a line that starts, after
  Markdown signs (`>`, `*`, `_`, `` ` ``, `#`, spaces), with `review-ledger` or `review ledger`
  (any case) and is neither `review-ledger <run-id> round <k>: <PASS | PASS WITH NOTES | CHANGES
  REQUIRED | INTEGRATE> at <sha>; blockers: <...>[; same]` nor `review-ledger <run-id> blocked:
  <...>`. A ledger comment whose first words are something else (`Round 2: review-ledger ...`)
  is not seen: the check finds drifted ledger lines, not every comment that should be one.
"""
import argparse
import re
import sys

COLUMNS = (
    "phase | risk | model impl/rev | rounds | impl context | review context per round | "
    "verdicts | blocker classes | skipped (when:) | fallback",
    "usage | agent | role | model | requests | input | cache read | cache write 5m | "
    "cache write 1h | output | context at return | warm resumes | cold resumes | seconds")
HEADER = re.compile(r"# \S+ \S+ · plugin \S+ · model strategy: .+$")
NUMBER = re.compile(r"(?:\d+|unknown)$")
TAG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*$")
TOTAL = r"(?:\d+(?: \(\+\d+ unknown\))?|unknown)"
SUMMARY = re.compile(r"summary: phases landed \d+, blocked \d+; context impl %s, review %s; "
                     r"compactions \d+; owner questions \d+$" % (TOTAL, TOTAL))
LEDGER_START = re.compile(r"[\s>*_`#]*review[- ]ledger\b", re.I)
LEDGER = re.compile(r"review-ledger \S+ (?:round \d+: (?:PASS|PASS WITH NOTES|CHANGES REQUIRED|"
                    r"INTEGRATE) at [0-9a-f]{7,40}; blockers: \S.*?(?:; same)?|blocked: \S.*)$")
PHASE_FIELDS, USAGE_FIELDS = 10, 14


def fields(line):
    return [field.strip() for field in line.split(" | ")]


def numbers(value, splitter):
    """The parts of a number field that are not an integer or `unknown`."""
    parts = [part for part in re.split(splitter, value) if part]
    return [part for part in parts if not NUMBER.match(part)] if parts else [value]


def check_record(lines):
    """[(line number, rule, text)] for a record's lines (without line ends)."""
    found, summaries, phases, agents = [], [], [], set()
    if not lines or not HEADER.match(lines[0]):
        found.append((1, "header", lines[0] if lines else ""))
    for column in COLUMNS:
        if column not in lines:
            found.append((1, "columns", "missing: " + column.split(" | ")[0] + " | ..."))
    for number, line in enumerate(lines, 1):
        if not line.strip() or line in COLUMNS or (number == 1 and HEADER.match(line)):
            continue
        parts = fields(line)
        if line.startswith("summary:"):
            summaries.append(number)
            if not SUMMARY.match(line):
                bad = re.search(r"~|\?|\d+(?:\.\d+)?[kKmM]\b|\d\.\d", line)
                found.append((number, "integer" if bad else "summary-format", line))
        elif parts[0] == "usage" and len(parts) == USAGE_FIELDS:
            agents.add(parts[1])
            for value in parts[4:]:
                if not NUMBER.match(value):
                    found.append((number, "integer", line))
                    break
        elif len(parts) == PHASE_FIELDS and parts[0] not in ("usage", "summary:"):
            phases.append(number)
            if not NUMBER.match(parts[3]):
                found.append((number, "rounds", line))
            if numbers(parts[4], r"\+") or numbers(parts[5], r"[+,/;\s]+"):
                found.append((number, "integer", line))
            tags = [tag.strip() for tag in re.split(r"[,;/+]", parts[7])]
            if parts[7] not in ("", "none") and not all(TAG.match(tag) for tag in tags):
                found.append((number, "blocker-tag", line))
        else:
            found.append((number, "free-text", line))
    if not summaries:
        found.append((len(lines) or 1, "missing-summary", "no summary: line"))
    elif phases and phases[-1] > summaries[-1]:
        found.append((phases[-1], "phase-after-summary", lines[phases[-1] - 1]))
    if "orchestrator" not in agents:
        found.append((len(lines) or 1, "missing-orchestrator", "no usage | orchestrator line"))
    return found, agents


def check_usage(lines, agents):
    """[(line number, rule, text)]: `usage` lines of usage.py output whose agent the record
    lacks."""
    found = []
    for number, line in enumerate(lines, 1):
        parts = fields(line)
        if parts[0] == "usage" and len(parts) == USAGE_FIELDS and parts[1] not in agents:
            found.append((number, "missing-agent", line))
    return found


def check_ledger(lines):
    """[(line number, rule, text)]: ledger-like lines not in the ledger's form."""
    found = []
    for number, line in enumerate(lines, 1):
        if not LEDGER_START.match(line):
            continue
        text = re.sub(r"[\s`*_]+$", "", re.sub(r"^[\s>*_`#]+", "", line))
        if not LEDGER.match(text):
            found.append((number, "ledger", line.strip()))
    return found


def load(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read().splitlines()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="record_check.py",
                                 description="Flag run-record lines that break run-record.md's "
                                             "format; never edits. Exit 1 on any violation.")
    ap.add_argument("record", metavar="RECORD")
    ap.add_argument("--usage", metavar="FILE", help="usage.py output for the run's agents")
    ap.add_argument("--ledger", metavar="FILE", help="the run's PR comment bodies, pasted")
    args = ap.parse_args(argv)
    try:
        record = load(args.record)
        usage = load(args.usage) if args.usage else None
        ledger = load(args.ledger) if args.ledger else None
    except OSError as error:
        print("record_check.py: %s" % error, file=sys.stderr)
        return 2
    found, agents = check_record(record)
    report = [(args.record, item) for item in found]
    if usage is not None:
        report += [(args.usage, item) for item in check_usage(usage, agents)]
    if ledger is not None:
        report += [(args.ledger, item) for item in check_ledger(ledger)]
    for path, (number, rule, text) in report:
        text = text if len(text) <= 80 else text[:77] + "..."
        print("%s:%d: %s: %s" % (path, number, rule, text))
    return 1 if report else 0


if __name__ == "__main__":
    sys.exit(main())
