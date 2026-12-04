#!/usr/bin/env python3
"""record_check: flags where a run record breaks the format `references/run-record.md` sets.

Usage:
  record_check.py RECORD [--usage FILE] [--ledger FILE] [--no-marker]

Reads the files, writes nothing and never edits the record: it checks only the rules that file
already states, at run close (`references/final-report.md`), and invents none. One line per
violation, `<file>:<line>: <rule>: <text>` (the text cut to 80 characters), then exit 1; a clean
record prints nothing and exits 0; a file that can't be read exits 2 with a message on stderr.

The rules, by name:
- free-text: a line that is none of the header (`# <repo> <run-id> · plugin <version> · model
  strategy: <strategy>`), the two column lines, a phase line (10 fields between ` | `), a `usage`
  line (16 fields, as `usage.py` prints them; 14, without `large results` and `bash 12k-30k`, as
  before plugin 0.9.57) or a `summary:` line. Blank lines are not counted.
- header, columns: the header missing from the first line; a column line missing (the `usage`
  one in either form).
- integer: a number field that is not an integer or `unknown` (`193k`, `~150000`, `?`, `1.5`):
  a phase line's `impl context` (parts joined by `+`) and `review context per round` (one
  value per round; parts split at `+`, `,`, `/`, `;` or spaces); an empty part (`150000 +`,
  `1++2`) too; a `usage` line's `requests`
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
- missing-orchestrator: no `usage | orchestrator | ...` line, unless `--no-marker` says the run
  wrote no **Run marker** file (the rules' exception: no marker, no `orchestrator` line). The
  record itself has no sign of that, so the caller says it.
- missing-agent (`--usage FILE`: `usage.py` output for the run's agents): an agent of a `usage`
  line there with no `usage` line in the record (its column line, `usage | agent | role | ...`,
  is skipped); the line number is the usage file's.
- ledger (`--ledger FILE`: the run's PR comment bodies, pasted): a line that starts, after
  Markdown signs (`>`, `*`, `_`, `` ` ``, `#`, spaces), with `review-ledger` or `review ledger`
  (any case) and is neither `review-ledger <run-id> round <k>: <PASS | PASS WITH NOTES | CHANGES
  REQUIRED | INTEGRATE | PASS (light check)> at <sha>; blockers: <...>[; same]`, nor
  `review-ledger <run-id> round <k>: PASS (clean integration) at <sha>; reviewed <sha>; blockers:
  <...>[; same]`, nor `review-ledger <run-id> blocked: <...>`; a run-end audit whose validation
  was not run adds ` (validation not run)` to its PASS, PASS WITH NOTES or CHANGES REQUIRED. A
  ledger comment whose first words are something else (`Round 2: review-ledger ...`) is not seen:
  the check finds drifted ledger lines, not every comment that should be one.
Every pattern is anchored or starts only where a run of digits starts, so a long line (pasted
comments) costs time linear in its length.
"""
import argparse
import re
import sys

COLUMNS = (
    "phase | risk | model impl/rev | rounds | impl context | review context per round | "
    "verdicts | blocker classes | skipped (when:) | fallback",
    "usage | agent | role | model | requests | input | cache read | cache write 5m | "
    "cache write 1h | output | context at return | warm resumes | cold resumes | seconds | "
    "large results | bash 12k-30k")
OLD_USAGE = COLUMNS[1].rsplit(" | ", 2)[0]  # a record started before plugin 0.9.57
HEADER = re.compile(r"# \S+ \S+ · plugin \S+ · model strategy: .+$")
NUMBER = re.compile(r"(?:\d+|unknown)$")
TAG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*$")
TOTAL = r"(?:\d+(?: \(\+\d+ unknown\))?|unknown)"
SUMMARY = re.compile(r"summary: phases landed \d+, blocked \d+; context impl %s, review %s; "
                     r"compactions \d+; owner questions \d+$" % (TOTAL, TOTAL))
# `(?<!\d)`: a digit run is tried from its first digit only (linear on a long run of digits).
SUMMARY_BAD = re.compile(r"~|\?|(?<!\d)\d+(?:\.\d+)?[kKmM]\b|\d\.\d")
LEDGER_END = "`*_"
LEDGER_START = re.compile(r"[\s>*_`#]*review[- ]ledger\b", re.I)
LEDGER = re.compile(r"review-ledger \S+ (?:round \d+: (?:(?:(?:PASS|PASS WITH NOTES|CHANGES "
                    r"REQUIRED)(?: \(validation not run\))?|INTEGRATE|PASS \(light check\)) at "
                    r"[0-9a-f]{7,40}|PASS \(clean integration\) at [0-9a-f]{7,40}; reviewed "
                    r"[0-9a-f]{7,40}); blockers: \S.*?(?:; same)?|blocked: \S.*)$")
PHASE_FIELDS, USAGE_FIELDS = 10, (16, 14)


def fields(line):
    return [field.strip() for field in line.split(" | ")]


def numbers(value, splitter):
    """The parts of a number field that are not an integer or `unknown`; an empty part (`150000
    +`, `1++2`, an empty field) is one too."""
    return [part for part in re.split(splitter, value) if not NUMBER.match(part)]


def check_record(lines, no_marker=False):
    """[(line number, rule, text)] for a record's lines (without line ends); `no_marker`: the run
    wrote no run marker, so no `orchestrator` line is due."""
    found, summaries, phases, agents = [], [], [], set()
    if not lines or not HEADER.match(lines[0]):
        found.append((1, "header", lines[0] if lines else ""))
    for column in COLUMNS:
        if column not in lines and (column != COLUMNS[1] or OLD_USAGE not in lines):
            found.append((1, "columns", "missing: " + column.split(" | ")[0] + " | ..."))
    for number, line in enumerate(lines, 1):
        if not line.strip() or line in COLUMNS + (OLD_USAGE,) \
                or (number == 1 and HEADER.match(line)):
            continue
        parts = fields(line)
        if line.startswith("summary:"):
            summaries.append(number)
            if not SUMMARY.match(line):
                bad = SUMMARY_BAD.search(line)
                found.append((number, "integer" if bad else "summary-format", line))
        elif parts[0] == "usage" and len(parts) in USAGE_FIELDS:
            agents.add(parts[1])
            for value in parts[4:]:
                if not NUMBER.match(value):
                    found.append((number, "integer", line))
                    break
        elif len(parts) == PHASE_FIELDS and parts[0] not in ("usage", "summary:"):
            phases.append(number)
            if not NUMBER.match(parts[3]):
                found.append((number, "rounds", line))
            if numbers(parts[4], r"\s*\+\s*") or numbers(parts[5], r"\s*[+,/;]\s*|\s+"):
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
    if "orchestrator" not in agents and not no_marker:
        found.append((len(lines) or 1, "missing-orchestrator", "no usage | orchestrator line"))
    return found, agents


def check_usage(lines, agents):
    """[(line number, rule, text)]: `usage` lines of usage.py output whose agent the record
    lacks; the column line (`usage | agent | role | ...`) is no agent."""
    found = []
    for number, line in enumerate(lines, 1):
        parts = fields(line)
        if parts in (fields(COLUMNS[1]), fields(OLD_USAGE)):
            continue
        if parts[0] == "usage" and len(parts) in USAGE_FIELDS and parts[1] not in agents:
            found.append((number, "missing-agent", line))
    return found


def check_ledger(lines):
    """[(line number, rule, text)]: ledger-like lines not in the ledger's form."""
    found = []
    for number, line in enumerate(lines, 1):
        if not LEDGER_START.match(line):
            continue
        text = re.sub(r"^[\s>*_`#]+", "", line)
        end = len(text)  # trailing spaces and Markdown signs, by hand: `[...]+$` is quadratic
        while end and (text[end - 1].isspace() or text[end - 1] in LEDGER_END):
            end -= 1
        if not LEDGER.match(text[:end]):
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
    ap.add_argument("--no-marker", action="store_true",
                    help="the run wrote no run marker: no orchestrator line is due")
    args = ap.parse_args(argv)
    try:
        record = load(args.record)
        usage = load(args.usage) if args.usage else None
        ledger = load(args.ledger) if args.ledger else None
    except OSError as error:
        print("record_check.py: %s" % error, file=sys.stderr)
        return 2
    found, agents = check_record(record, args.no_marker)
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
