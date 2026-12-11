#!/usr/bin/env python3
"""record_check: flags where a run record breaks the format `references/run-record.md` sets.

Usage:
  record_check.py RECORD [--usage FILE] [--ledger FILE] [--no-marker] [--open-range BASE..END]
                  [--owner-light PHASES]

Reads the files, writes nothing and never edits the record: it checks only the rules that file
already states, at run close (`references/final-report.md`), and invents none. One line per
violation, `<file>:<line>: <rule>: <text>` (the text cut to 80 characters), then exit 1; a clean
record prints nothing and exits 0; a file that can't be read exits 2 with a message on stderr.

The rules, by name:
- free-text: a line that is none of the header (`# <repo> <run-id> · plugin <version> · model
  strategy: <strategy>`), the two column lines, a phase line (10 fields between ` | `), a `usage`
  line (17 fields, as `usage.py` prints them; 16, without `compactions`, as before plugin
  0.9.59; 14, without `large results` and `bash 12k-30k` either, as before 0.9.57; one record
  may mix them), a `version` line or a `summary:` line. Blank lines are not counted.
- version (since plugin 0.9.70): a line whose first field is `version` that is not `version |
  <v>`, `<v>` one token of digits and dots (`0.9.70`); `record_row.py` writes it when the
  running plugin differs from the record's, and the rows after it ran on that version. It is
  no phase line.
- header, columns: the header missing from the first line; a column line missing (the `usage`
  one in any of its three forms).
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
  is skipped); the line number is the usage file's. Since 0.9.95 the run's agents include a
  research step's researchers and critics (`record_row.py --research-agent / --critic-agent`).
- ledger (`--ledger FILE`: the run's PR comment bodies, pasted): a line that starts, after
  Markdown signs (`>`, `*`, `_`, `` ` ``, `#`, spaces), with `review-ledger` or `review ledger`
  (any case) and is neither `review-ledger <run-id> round <k>: <PASS | PASS WITH NOTES | CHANGES
  REQUIRED | INTEGRATE | PASS (light check)> at <sha>; blockers: <...>[; same]`, nor
  `review-ledger <run-id> round <k>: PASS (clean integration) at <sha>; reviewed <sha>; blockers:
  <...>[; same]`, nor `review-ledger <run-id> blocked: <...>`; a run-end audit whose validation
  was not run adds ` (validation not run)` to its PASS, PASS WITH NOTES or CHANGES REQUIRED. A
  ledger comment whose first words are something else (`Round 2: review-ledger ...`) is not seen:
  the check finds drifted ledger lines, not every comment that should be one.
- open-light-range (since plugin 0.9.59): the record ends with landed `PASS (light check)` or
  (since 0.9.60) `PASS (clean integration)` phase lines (no phase line after them with a full
  review: a PASS, PASS WITH NOTES or CHANGES REQUIRED verdict without `(validation not run)`;
  a clean integration's landing joins the light range, `references/review-round.md`: its
  review predates the integrated tree, so the run-end audit or `--open-range` covers it) and
  the `--ledger` file holds
  no run-end audit line of this run that names each of their phases (`Run-end audit of
  <base>..<end> (PRs #a, #b; phases a, b); lands nothing.`, a batched `<a>+<b>` line's every
  part) after a round line whose verdict is not `(validation not run)`. Without `--ledger` no
  audit is seen. `--open-range <base>..<end>`: the range stays open (the owner ended the run,
  the audit's validation stayed not run, or it ended no review twice;
  `references/final-report.md` names it in the final report): no finding.
- duplicate-row (since 0.9.60): a phase line repeating a phase and outcome an earlier one holds
  (`references/run-record.md`: never repeat a phase-and-outcome): the outcome is `blocked` when
  its verdicts end with `blocked`, else `landed`, and a batched `<a>+<b>` line counts for each
  part. A phase blocked and later landed, or split phases (other ids), pass.
- light-risk (since 0.9.99): a phase line whose last verdict is `PASS (light check)` and whose
  risk is not `standard`: the light gate (`references/review-round.md`) needs `Risk: standard`.
  `--owner-light <a>,<b>`: phases an owner's `Light checks:` working-notes line covers (an
  owner-ordered light check, which the gate allows): no finding for them; a batched line needs
  all its parts there. The row itself is a true record: the finding is handled in the final
  report, never by editing the row, and `record_row.py` (which refuses a row this check flags)
  does not apply this rule.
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
    "large results | bash 12k-30k | compactions")
USAGE_COLUMNS = (  # the `usage` column lines a record may hold: now, before 0.9.59, before 0.9.57
    COLUMNS[1],
    "usage | agent | role | model | requests | input | cache read | cache write 5m | "
    "cache write 1h | output | context at return | warm resumes | cold resumes | seconds | "
    "large results | bash 12k-30k",
    "usage | agent | role | model | requests | input | cache read | cache write 5m | "
    "cache write 1h | output | context at return | warm resumes | cold resumes | seconds")
HEADER = re.compile(r"# \S+ \S+ · plugin \S+ · model strategy: .+$")
NUMBER = re.compile(r"(?:\d+|unknown)$")
VERSION = re.compile(r"\d+(?:\.\d+)*$")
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
PHASE_FIELDS, USAGE_FIELDS = 10, (17, 16, 14)
LIGHT = "PASS (light check)"
CLEAN = "PASS (clean integration)"
REVIEWED = ("PASS", "PASS WITH NOTES", "CHANGES REQUIRED")  # a full review's verdicts
AUDIT_LINE = re.compile(r"[\s>*_`#]*Run-end audit of \S+ \(PRs [^;)]*(?:; phases ([^)]*))?\)")
RANGE = re.compile(r"\S+\.\.\S+$")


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
    if COLUMNS[0] not in lines:
        found.append((1, "columns", "missing: phase | ..."))
    if not any(column in lines for column in USAGE_COLUMNS):
        found.append((1, "columns", "missing: usage | ..."))
    for number, line in enumerate(lines, 1):
        if not line.strip() or line in COLUMNS + USAGE_COLUMNS \
                or (number == 1 and HEADER.match(line)):
            continue
        parts = fields(line)
        if line.startswith("summary:"):
            summaries.append(number)
            if not SUMMARY.match(line):
                bad = SUMMARY_BAD.search(line)
                found.append((number, "integer" if bad else "summary-format", line))
        elif parts[0] == "version":
            if len(parts) != 2 or not VERSION.match(parts[1]) or line != "version | " + parts[1]:
                found.append((number, "version", line))
        elif parts[0] == "usage" and len(parts) in USAGE_FIELDS:
            agents.add(parts[1])
            for value in parts[4:]:
                if not NUMBER.match(value):
                    found.append((number, "integer", line))
                    break
        elif len(parts) == PHASE_FIELDS and parts[0] not in ("usage", "summary:", "version"):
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
        if parts in [fields(column) for column in USAGE_COLUMNS]:
            continue
        if parts[0] == "usage" and len(parts) in USAGE_FIELDS and parts[1] not in agents:
            found.append((number, "missing-agent", line))
    return found


def phase_lines(lines):
    """[(line number, fields)] of a record's phase lines."""
    found = []
    for number, line in enumerate(lines, 1):
        parts = fields(line)
        if len(parts) == PHASE_FIELDS and parts[0] not in ("usage", "summary:", "version") \
                and line not in COLUMNS and not (number == 1 and HEADER.match(line)):
            found.append((number, parts))
    return found


def light_tail(lines):
    """[(line number, fields)] of the landed `PASS (light check)` and `PASS (clean
    integration)` phase lines at the record's end: after the last phase line with a full review
    (a `REVIEWED` verdict whose validation ran) that is neither (a clean landing joins the
    light range: its review predates the integrated tree)."""
    tail = []
    for number, parts in phase_lines(lines):
        verdicts = [verdict.strip() for verdict in parts[6].split(",")]
        if verdicts[-1] in (LIGHT, CLEAN):
            tail.append((number, parts))
        elif any(verdict in REVIEWED for verdict in verdicts):
            tail = []
    return tail


def phase_outcomes(parts):
    """[(phase, outcome)] a phase line's fields record: the outcome is `blocked` when its
    verdicts end with `blocked`, else `landed`; a batched `<a>+<b>` line counts for each part."""
    outcome = "blocked" if parts[6].split(",")[-1].strip() == "blocked" else "landed"
    return [(phase, outcome) for phase in parts[0].split("+")]


def check_duplicates(lines):
    """[(line number, rule, text)]: a phase line repeating an earlier one's phase and outcome
    (`duplicate-row`)."""
    found, seen = [], {}
    for number, parts in phase_lines(lines):
        for key in phase_outcomes(parts):
            if key in seen:
                found.append((number, "duplicate-row", "phase %s %s also at line %d"
                              % (key[0], key[1], seen[key])))
                break
        for key in phase_outcomes(parts):
            seen.setdefault(key, number)
    return found


def audited(ledger, run_id):
    """The phase ids that this run's run-end audit lines in `ledger` name, from audits whose
    round line (the same line, or the last ledger line before it) is not `(validation not
    run)`."""
    named, round_line = set(), ""
    for line in ledger:
        if LEDGER_START.match(line):
            round_line = line
        found = AUDIT_LINE.search(line) if "Run-end audit of " in line else None
        if not found or found.group(1) is None:
            continue
        own = re.search(r"review-ledger (\S+) round \d+: ", round_line)
        if not own or own.group(1) != run_id or "(validation not run)" in round_line:
            continue
        named.update(part.strip() for part in found.group(1).split(","))
    return named


def check_light(lines, ledger, open_range=None):
    """[(line number, rule, text)]: an open light range at the record's end that no run-end
    audit of the ledger names (`open-light-range`); none with `open_range`."""
    tail = light_tail(lines)
    if not tail or open_range:
        return []
    run_id = lines[0].split()[2] if lines and HEADER.match(lines[0]) else None
    named = audited(ledger or [], run_id)
    phases = [part for _, parts in tail for part in parts[0].split("+")]
    if all(phase in named for phase in phases):
        return []
    return [(tail[0][0], "open-light-range", "no run-end audit names phases " + ", ".join(phases))]


def check_light_risk(lines, owner_light=()):
    """[(line number, rule, text)]: light-checked phase lines whose risk is not `standard`
    (`light-risk`), except those whose every phase is in `owner_light`."""
    found = []
    for number, parts in phase_lines(lines):
        verdicts = [verdict.strip() for verdict in parts[6].split(",")]
        if verdicts[-1] != LIGHT or parts[1] == "standard":
            continue
        if all(phase in owner_light for phase in parts[0].split("+")):
            continue
        found.append((number, "light-risk", "phase %s is %s; the light gate needs standard"
                      % (parts[0], parts[1])))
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


def open_range(text):
    """`--open-range`: `<base>..<end>`."""
    if not RANGE.match(text):
        raise argparse.ArgumentTypeError("%r is no <base>..<end> range" % text)
    return text


def phase_list(text):
    """`--owner-light`: `<a>,<b>`, phase ids split at commas."""
    phases = {part.strip() for part in text.split(",") if part.strip()}
    if not phases:
        raise argparse.ArgumentTypeError("%r names no phase" % text)
    return phases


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
    ap.add_argument("--open-range", metavar="BASE..END", type=open_range,
                    help="the owner ended the run with this light range open: no "
                         "open-light-range finding")
    ap.add_argument("--owner-light", metavar="PHASES", type=phase_list, default=set(),
                    help="phases an owner's Light checks: line covers: no light-risk finding")
    args = ap.parse_args(argv)
    try:
        record = load(args.record)
        usage = load(args.usage) if args.usage else None
        ledger = load(args.ledger) if args.ledger else None
    except OSError as error:
        print("record_check.py: %s" % error, file=sys.stderr)
        return 2
    found, agents = check_record(record, args.no_marker)
    found += check_duplicates(record) + check_light(record, ledger, args.open_range)
    found += check_light_risk(record, args.owner_light)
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
