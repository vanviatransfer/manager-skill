"""record_check.py: flags run-record lines that break `references/run-record.md`'s format and
ledger comments not in the ledger's form; silent with exit 0 on a clean record, never edits.
python3 -m unittest discover -s <this folder>"""
import contextlib
import io
import os
import re
import tempfile
import time
import unittest

import record_check

HERE = os.path.dirname(os.path.abspath(__file__))
REFS = os.path.join(HERE, "..", "references")
USAGE = ("usage | %s | %s | sonnet | 12 | 100 | 2000 | 300 | 0 | 50 | 45000 | 0 | 1 | 600 | 3 | 1")
OLD = USAGE.rsplit(" | ", 2)[0]  # a line written before plugin 0.9.57
GOOD = "\n".join([
    "# shop R2026-01-01-0900 · plugin 0.9.31 · model strategy: balanced",
    record_check.COLUMNS[0],
    record_check.COLUMNS[1],
    "1 | standard | sonnet/opus | 2 | 150000+90000 | 120000, 80000 | CHANGES REQUIRED, PASS | "
    "validation-gap, plan-record | none | none",
    USAGE % ("a1b2", "manager-plugin:implementer"),
    USAGE % ("c3d4", "manager-plugin:reviewer"),
    "2 | high | sonnet/opus | 1 | unknown | 70000 | PASS WITH NOTES | none | e2e (no browser) "
    "| fallback",
    USAGE % ("orchestrator", "main"),
    "summary: phases landed 2, blocked 0; context impl 240000 (+1 unknown), review 270000; "
    "compactions 1; owner questions 0",
]) + "\n"


def line_no(line):
    """The line number in a `<path>:<n>: ...` finding (a Windows path holds `C:`)."""
    return re.search(r":(\d+):", line).group(1)


class RecordCheckTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def run_check(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = record_check.main(list(args))
        return code, out.getvalue().splitlines()

    def rules(self, text, *args):
        code, out = self.run_check(self.write("r.md", text), *args)
        return code, [line.split(": ")[1] for line in out]

    def test_a_clean_record_is_silent(self):
        path = self.write("r.md", GOOD)
        self.assertEqual(self.run_check(path), (0, []))
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), GOOD)  # never edited

    def test_spaced_plus_in_impl_context_is_clean(self):
        """`a + b` after a rotation is integers joined by `+` (run-record.md); a bad part still
        counts."""
        spaced = GOOD.replace("| 150000+90000 |", "| 150000 + 90000 |")
        self.assertEqual(self.run_check(self.write("r.md", spaced)), (0, []))
        bad = GOOD.replace("| 150000+90000 |", "| 150000 + 90k |")
        code, out = self.run_check(self.write("r.md", bad))
        self.assertEqual((code, [line.split(": ")[1] for line in out]), (1, ["integer"]))

    def test_free_text_and_numbers(self):
        bad = GOOD.replace(USAGE % ("orchestrator", "main"), "\n".join([
            "note: waiting for the owner on D3",  # free text
            USAGE.replace("| 12 |", "| ~12 |") % ("orchestrator", "main")]))
        bad = bad.replace("| 2 | 150000+90000 | 120000, 80000 |", "| 2.5 | ~150k | 120000, ? |")
        code, out = self.run_check(self.write("r.md", bad))
        self.assertEqual(code, 1)
        self.assertEqual([line.split(": ")[1] for line in out],
                         ["rounds", "integer", "free-text", "integer"])
        self.assertTrue(out[0].startswith(os.path.join(self.tmp.name, "r.md") + ":4: rounds: "))
        self.assertTrue(all(len(line.split(": ", 2)[2]) <= 80 for line in out))

    def test_blocker_tags(self):
        for tags, ok in (("locking", True), ("validation-gap, pii", True), ("none", True),
                         ("data loss", False), ("locking (db)", False), ("Plan-Record", False),
                         ("plan_record", False)):
            text = GOOD.replace("validation-gap, plan-record", tags)
            self.assertEqual(self.rules(text), (0, []) if ok else (1, ["blocker-tag"]), tags)

    def test_summary_and_orchestrator_at_close(self):
        no_close = "\n".join(line for line in GOOD.splitlines()
                             if not line.startswith(("summary:", "usage | orchestrator")))
        self.assertEqual(self.rules(no_close),
                         (1, ["missing-summary", "missing-orchestrator"]))
        self.assertEqual(self.rules(no_close, "--no-marker"), (1, ["missing-summary"]))

    def test_no_marker_lets_a_record_without_orchestrator_pass(self):
        """run-record.md: no run marker -> no `orchestrator` line; the record shows no sign of
        it, so `--no-marker` says it, and only then the record is clean."""
        unmarked = GOOD.replace(USAGE % ("orchestrator", "main") + "\n", "")
        self.assertEqual(self.rules(unmarked), (1, ["missing-orchestrator"]))
        self.assertEqual(self.rules(unmarked, "--no-marker"), (0, []))
        self.assertEqual(self.rules(GOOD, "--no-marker"), (0, []))

    def test_long_lines_take_linear_time(self):
        """A 200k-character line (pasted comments, a runaway field) is checked well under 1 s:
        no pattern backtracks quadratically."""
        size = 200000
        cases = (
            (record_check.check_record, ["summary: " + "1" * size], True),
            (record_check.check_record, ["summary: " + "1." * (size // 2)], True),
            (record_check.check_ledger, ["review-ledger " + " " * size + "x"], True),
            (record_check.check_ledger, ["review-ledger " + "_* `" * (size // 4) + "x"], True),
            (record_check.check_ledger,
             ["review-ledger r round 1: PASS at abcdef1; blockers: " + "; same" * (size // 6)
              + " x"], False),
        )
        for check, lines, flagged in cases:
            start = time.time()
            found = check(lines)
            self.assertLess(time.time() - start, 0.5, lines[0][:30])
            self.assertEqual(bool(found), flagged, lines[0][:30])
        self.assertEqual(record_check.check_ledger(
            ["review-ledger R1 round 1: PASS at 0123abc; blockers: none" + " `*_" * 1000]), [])
        self.assertEqual(self.rules(GOOD.replace("compactions 1", "compactions 1.5k")),
                         (1, ["integer"]))
        later = GOOD + ("3 | standard | sonnet/opus | 1 | 50000 | 40000 | PASS | none | none | "
                        "none\n")
        self.assertEqual(self.rules(later), (1, ["phase-after-summary"]))
        self.assertEqual(self.rules(GOOD.replace("compactions 1", "compactions ~1")),
                         (1, ["integer"]))
        self.assertEqual(self.rules(GOOD.replace("owner questions 0", "owner questions: none")),
                         (1, ["summary-format"]))

    def test_header_and_columns(self):
        lines = GOOD.splitlines()
        self.assertEqual(self.rules("\n".join(lines[1:]) + "\n"), (1, ["header"]))
        self.assertEqual(self.rules("\n".join(lines[:2] + lines[3:]) + "\n"), (1, ["columns"]))

    def test_large_counts_in_usage_lines(self):
        """Plugin 0.9.57: `large results` and `bash 12k-30k` end the `usage` line; a record
        written before, its column line and its 14-field lines, still passes."""
        self.assertEqual(record_check.COLUMNS[1].split(" | ")[-4:-1],
                         ["seconds", "large results", "bash 12k-30k"])
        old = GOOD.replace(record_check.COLUMNS[1], record_check.USAGE_COLUMNS[2])
        for line in set(USAGE % (a, b) for a, b in (
                ("a1b2", "manager-plugin:implementer"), ("c3d4", "manager-plugin:reviewer"),
                ("orchestrator", "main"))):
            old = old.replace(line, line.rsplit(" | ", 2)[0])
        self.assertNotIn(" | 3 | 1\n", old)
        self.assertEqual(self.rules(old), (0, []))
        mixed = GOOD.replace(USAGE % ("c3d4", "manager-plugin:reviewer"),
                             OLD % ("c3d4", "manager-plugin:reviewer"))
        self.assertEqual(self.rules(mixed), (0, []))
        for bad, rule in ((" | 3 | 1\n", " | 3k | 1\n"), (" | 3 | 1\n", " | 3 | ~1\n")):
            text = GOOD.replace(USAGE % ("orchestrator", "main") + "\n",
                                (USAGE % ("orchestrator", "main") + "\n").replace(bad, rule))
            self.assertEqual(self.rules(text), (1, ["integer"]), rule)
        fifteen = GOOD.replace(USAGE % ("c3d4", "manager-plugin:reviewer"),
                               USAGE % ("c3d4", "manager-plugin:reviewer") + " | 0 | 0")
        self.assertEqual(self.rules(fifteen), (1, ["free-text"]))
        usage = self.write("u.txt", "\n".join([
            record_check.USAGE_COLUMNS[2], record_check.COLUMNS[1], OLD % ("orchestrator", "main"),
            OLD % ("e5f6", "x"), USAGE % ("a1b2", "y")]) + "\n")
        code, out = self.run_check(self.write("r.md", GOOD), "--usage", usage)
        self.assertEqual((code, [line_no(line) for line in out]), (1, ["4"]))

    def test_agents_missing_from_the_record(self):
        usage = self.write("u.txt", "\n".join([
            USAGE % ("orchestrator", "main"), USAGE % ("a1b2", "manager-plugin:implementer"),
            USAGE % ("e5f6", "manager-plugin:reviewer")]) + "\n")
        code, out = self.run_check(self.write("r.md", GOOD), "--usage", usage)
        self.assertEqual(code, 1)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith(usage + ":3: missing-agent: usage | e5f6 |"))

    def test_research_step_agents_are_counted(self):
        """0.9.95: a research step's researcher and critic (role `critic`) pass when the record
        holds their lines and are flagged when it lacks them."""
        lines = [USAGE % ("r1", "manager-plugin:researcher"), USAGE % ("c1", "critic")]
        usage = self.write("u.txt", "\n".join(
            [USAGE % ("r1", "manager-plugin:researcher"),
             USAGE % ("c1", "manager-plugin:reviewer")]) + "\n")
        with_them = GOOD.replace(USAGE % ("orchestrator", "main"),
                                 "\n".join(lines + [USAGE % ("orchestrator", "main")]))
        self.assertEqual(self.run_check(self.write("r.md", with_them), "--usage", usage),
                         (0, []))
        code, out = self.run_check(self.write("s.md", GOOD), "--usage", usage)
        self.assertEqual(code, 1)
        self.assertEqual([line.split("missing-agent: ")[1][:10] for line in out],
                         ["usage | r1", "usage | c1"])

    def test_the_usage_column_line_is_no_agent(self):
        """Plugin 0.9.41: the column line pasted with usage.py's lines is skipped."""
        usage = self.write("u.txt", "\n".join([
            record_check.COLUMNS[1], record_check.COLUMNS[1].replace(" | ", "  |  "),
            USAGE % ("orchestrator", "main")]) + "\n")
        self.assertEqual(self.run_check(self.write("r.md", GOOD), "--usage", usage), (0, []))

    def test_empty_number_parts(self):
        """Plugin 0.9.41: an empty part of a number field (`150000 +`, `++`) is no integer."""
        for old, new in (("| 150000+90000 |", "| 150000 + |"),
                         ("| 150000+90000 |", "| 150000++90000 |"),
                         ("| 150000+90000 |", "| +90000 |"),
                         ("| 120000, 80000 |", "| 120000++80000 |"),
                         ("| 120000, 80000 |", "| 120000, |")):
            self.assertEqual(self.rules(GOOD.replace(old, new)), (1, ["integer"]), new)
        for new in ("| 120000 / 80000 |", "| 120000 80000 |", "| 120000 + 80000 |",
                    "| 120000;80000 |"):
            self.assertEqual(self.rules(GOOD.replace("| 120000, 80000 |", new)), (0, []), new)

    def test_ledger_comments(self):
        ledger = self.write("l.txt", "\n".join([
            "review-ledger R2026-01-01-0900 round 1: CHANGES REQUIRED at 0123abc; blockers: B1 "
            "missing test",
            "`review-ledger R2026-01-01-0900 round 2: PASS at 0123abcd; blockers: none; same`",
            "review-ledger R2026-01-01-0900 round 3: INTEGRATE at 89abcdef; blockers: none",
            "review-ledger R2026-01-01-0900 blocked: D4",
            "Some reply that mentions the review ledger in passing.",
            "Review ledger — round 4: PASS at 0123abc",  # drifted
            "review-ledger round 5 (R2026-01-01-0900): PASS",  # drifted
            "**review-ledger** R2026-01-01-0900 round 6: PASS at 0123abc; blockers: none",
            "review-ledger R2026-01-01-0900 round 7: LGTM at 0123abc; blockers: none"]) + "\n")
        code, out = self.run_check(self.write("r.md", GOOD), "--ledger", ledger)
        self.assertEqual(code, 1)
        self.assertEqual([line_no(line) for line in out], ["6", "7", "8", "9"])
        self.assertTrue(all(": ledger: " in line for line in out))

    def test_light_check_row_and_ledger(self):
        """0.9.42: a phase landed on a light check gets rounds 0, verdicts `PASS (light check)`,
        review context 0 and model rev `none`; a batched phase's id joins the merged ids with
        `+`. Its ledger line keeps the standard shape with the light verdict text."""
        light = ("3+4+5 | standard | sonnet/none | 0 | 40000 | 0 | PASS (light check) | none | "
                 "none | none")
        record = GOOD.replace(USAGE % ("orchestrator", "main"),
                              light + "\n" + USAGE % ("orchestrator", "main"))
        self.assertIn(light, record)
        self.assertEqual(self.rules(record, "--open-range", "0123abc..89abcdef"), (0, []))
        with open(os.path.join(REFS, "run-record.md"), encoding="utf-8") as fh:
            rules = " ".join(fh.read().split())
        self.assertIn("gets rounds `0`, verdicts `PASS (light check)`, review context `0` and "
                      "model rev `none` (`<impl>/none`)", rules)
        ledger = self.write("l.txt", "\n".join([
            "review-ledger R2026-01-01-0900 round 1: PASS (light check) at 0123abc; blockers: "
            "none",
            "Light check: validation implementer; light range base 89abcdef",
            "review-ledger R2026-01-01-0900 round 2: PASS at 89abcdef; blockers: none",
            "review-ledger R2026-01-01-0900 round 3: PASS (light-check) at 0123abc; blockers: "
            "none",  # drifted
            "review-ledger R2026-01-01-0900 round 4: PASS (light check) at main; blockers: "
            "none"]) + "\n")  # no sha
        code, out = self.run_check(self.write("r.md", GOOD), "--ledger", ledger)
        self.assertEqual(code, 1)
        self.assertEqual([line_no(line) for line in out], ["4", "5"])

    def test_light_risk(self):
        """0.9.99: a light-checked phase line whose risk is not standard is flagged, unless
        `--owner-light` names every phase of it (an owner-ordered light check)."""
        rows = ["7 | high | sonnet/none | 0 | 40000 | 0 | PASS (light check) | none | none | none",
                "8+9 | critical | sonnet/none | 0 | 40000 | 0 | PASS (light check) | none | "
                "none | none",
                "10 | high | sonnet/opus | 1 | 40000 | 50000 | PASS (light check), PASS | none | "
                "none | none"]  # a full review last: not a light landing
        record = GOOD.replace(USAGE % ("orchestrator", "main"),
                              "\n".join(rows) + "\n" + USAGE % ("orchestrator", "main"))
        code, out = self.run_check(self.write("r.md", record), "--open-range", "0123abc..89ab")
        self.assertEqual(code, 1)
        self.assertEqual([line.split(": ")[1] for line in out], ["light-risk", "light-risk"])
        self.assertIn("phase 8+9 is critical; the light gate needs standard", out[1])
        self.assertEqual(self.rules(record, "--open-range", "0123abc..89ab", "--owner-light",
                                    "7,8")[1], ["light-risk"])
        self.assertEqual(self.rules(record, "--open-range", "0123abc..89ab", "--owner-light",
                                    "7, 8,9"), (0, []))
        self.assertEqual(record_check.check_record(record.splitlines())[0], [],
                         "the row stays recordable")
        with open(os.path.join(REFS, "review-round.md"), encoding="utf-8") as fh:
            gate = " ".join(fh.read().split())
        self.assertIn("- the phase is `Risk: standard`;", gate)
        self.assertIn("`Light checks:", gate)
        with open(os.path.join(REFS, "final-report.md"), encoding="utf-8") as fh:
            report = " ".join(fh.read().split())
        self.assertIn("`light-risk`", report)
        self.assertIn("`--owner-light", report)

    def test_clean_integration_row_and_ledger(self):
        """0.9.53: a clean integration posts `PASS (clean integration) at <new>; reviewed
        <reviewed>; blockers: none`; the run-record row keeps its reviews in `rounds` and adds the
        verdict after theirs."""
        row = ("6 | standard | sonnet/opus | 1 | 60000 | 70000 | PASS, PASS (clean integration) | "
               "none | none | none")
        record = GOOD.replace(USAGE % ("orchestrator", "main"),
                              row + "\n" + USAGE % ("orchestrator", "main"))
        self.assertIn(row, record)
        # 0.9.60: a trailing clean landing is an open light range; the row's format passes
        self.assertEqual(self.rules(record), (1, ["open-light-range"]))
        self.assertEqual(self.rules(record, "--open-range", "0123abc..89abcdef"), (0, []))
        with open(os.path.join(REFS, "run-record.md"), encoding="utf-8") as fh:
            rules = " ".join(fh.read().split())
        self.assertIn("A phase landed on a clean integration (`references/dispatch.md`) keeps its "
                      "reviews in `rounds` (the clean integration adds none)", rules)
        ledger = self.write("c.txt", "\n".join([
            "review-ledger R2026-01-01-0900 round 2: INTEGRATE at 0123abc; blockers: none",
            "review-ledger R2026-01-01-0900 round 3: PASS (clean integration) at 89abcdef; "
            "reviewed 0123abc; blockers: none",
            "Light check: validation implementer; light range base 4567abc",
            "review-ledger R2026-01-01-0900 round 4: PASS (clean integration) at 89abcdef; "
            "blockers: none",  # no reviewed sha
            "review-ledger R2026-01-01-0900 round 5: PASS (clean integration) at 89abcdef; "
            "reviewed HEAD; blockers: none",  # not a sha
            "review-ledger R2026-01-01-0900 PASS (clean integration) at 89abcdef; reviewed "
            "0123abc; blockers: none"]) + "\n")  # no round
        code, out = self.run_check(self.write("r.md", GOOD), "--ledger", ledger)
        self.assertEqual(code, 1)
        self.assertEqual([line_no(line) for line in out], ["4", "5", "6"])

    def test_unrun_audit_ledger_form(self):
        """0.9.44: a run-end audit whose validation was not run posts `<verdict> (validation not
        run)`, never a plain verdict; the check accepts that form and no other suffix."""
        ledger = self.write("a.txt", "\n".join([
            "review-ledger R2026-01-01-0900 round 2: PASS (validation not run) at 0123abc; "
            "blockers: none",
            "review-ledger R2026-01-01-0900 round 3: PASS WITH NOTES (validation not run) at "
            "0123abc; blockers: none",
            "review-ledger R2026-01-01-0900 round 4: CHANGES REQUIRED (validation not run) at "
            "0123abc; blockers: B1 broken link",
            "review-ledger R2026-01-01-0900 round 5: PASS (validation skipped) at 0123abc; "
            "blockers: none",  # drifted
            "review-ledger R2026-01-01-0900 round 6: INTEGRATE (validation not run) at 0123abc; "
            "blockers: none",  # not a reviewer verdict
            "review-ledger R2026-01-01-0900 round 7: PASS (light check) (validation not run) at "
            "0123abc; blockers: none"]) + "\n")
        code, out = self.run_check(self.write("r.md", GOOD), "--ledger", ledger)
        self.assertEqual(code, 1)
        self.assertEqual([line_no(line) for line in out], ["4", "5", "6"])
        with open(os.path.join(REFS, "review-round.md"), encoding="utf-8") as fh:
            rules = " ".join(fh.read().split())
        self.assertIn("posts its verdict as `<verdict> (validation not run)` (e.g. `PASS "
                      "(validation not run)`), never a plain `PASS`.", rules)

    def test_unreadable_file(self):
        self.assertEqual(self.run_check(os.path.join(self.tmp.name, "none.md"))[0], 2)

    def test_the_rules_it_checks_are_run_records(self):
        """The checker enforces run-record.md; it changes none of its rules. Its column lines
        and integer rule are the file's own."""
        with open(os.path.join(REFS, "run-record.md"), encoding="utf-8") as fh:
            text = fh.read()
        for column in record_check.COLUMNS:
            self.assertIn(column, text)
        self.assertIn("Numbers are\nintegers (`193000`, not `193k`) or `unknown` (never `?`)", text)
        self.assertIn("no spaces (`locking`, `pii`, `validation-gap`,\n`plan-record`)", text)

    def test_wired_at_run_close(self):
        def text(name):
            with open(os.path.join(REFS, name), encoding="utf-8") as fh:
                return " ".join(fh.read().split())
        final = text("final-report.md")
        self.assertIn('run `<python> "${CLAUDE_SKILL_DIR}/scripts/record_check.py" <record> '
                      '--usage <file> --ledger <file>`', final)
        self.assertIn("add `--no-marker` only when this run wrote no **Run marker** file, so no "
                      "`orchestrator` line is due", final)
        with open(os.path.join(REFS, "final-report.md"), encoding="utf-8") as fh:
            raw = fh.read()
        # 0.9.68: the four-line header paragraph sits between the check and the report
        self.assertIn("`orchestrator` line).\n\nOpen the final report and the decision batch", raw)
        self.assertIn("The full report follows unchanged.\n\nFinal report, compact:", raw)
        self.assertIn("in this run's record only (never an earlier run's)", final)
        self.assertIn("At run close, `references/final-report.md` reconciles the ledger with "
                      "this file (every landed or blocked phase PR's row, through "
                      "`record_row.py`) and checks the format with `scripts/record_check.py`.",
                      text("run-record.md"))
        self.assertIn("first reconcile it with the review ledger", final)

    def test_lines_fit(self):
        for name in ("record_check.py", "test_record_check.py", "record_row.py",
                     "test_record_row.py"):
            with open(os.path.join(HERE, name), encoding="utf-8") as fh:
                for number, line in enumerate(fh, 1):
                    self.assertLessEqual(len(line.rstrip("\n")), 100, "%s:%d" % (name, number))


    def test_compactions_column(self):
        """0.9.59: `compactions` ends the `usage` line; 17-, 16- and 14-field lines and the
        three column lines pass, in one record too."""
        self.assertEqual(record_check.COLUMNS[1].split(" | ")[-2:],
                         ["bash 12k-30k", "compactions"])
        self.assertEqual(record_check.USAGE_FIELDS, (17, 16, 14))
        self.assertEqual([len(c.split(" | ")) for c in record_check.USAGE_COLUMNS], [17, 16, 14])
        new = USAGE + " | 3"
        mixed = GOOD.replace(USAGE % ("a1b2", "manager-plugin:implementer"),
                             new % ("a1b2", "manager-plugin:implementer"))
        mixed = mixed.replace(USAGE % ("c3d4", "manager-plugin:reviewer"),
                              OLD % ("c3d4", "manager-plugin:reviewer"))
        self.assertEqual(self.rules(mixed), (0, []))
        for column in record_check.USAGE_COLUMNS:
            self.assertEqual(self.rules(mixed.replace(record_check.COLUMNS[1], column)), (0, []))
        self.assertEqual(self.rules(mixed.replace(record_check.COLUMNS[1] + "\n", "")),
                         (1, ["columns"]))
        self.assertEqual(self.rules(mixed.replace(" | 1 | 3\n", " | 1 | x\n")), (1, ["integer"]))

    def test_clean_landings_join_the_light_range(self):
        """0.9.60: a trailing `PASS (clean integration)` landing joins the light range
        (`references/review-round.md`), so it needs the run-end audit too."""
        clean = "%s | standard | sonnet/opus | 1 | 1 | 2 | PASS, PASS (clean integration) | " \
                "none | none | none"
        light = "3 | standard | sonnet/none | 0 | 40000 | 0 | PASS (light check) | none | none " \
                "| none"
        reviewed = "9 | standard | sonnet/opus | 1 | 1 | 2 | PASS | none | none | none"
        round_line = "review-ledger R2026-01-01-0900 round 2: PASS at 89abcdef; blockers: none"
        audit = "Run-end audit of 0123abc..89abcdef (PRs #3, #8; phases %s); lands nothing."
        record = self.light_record(clean % "8")
        self.assertEqual(self.light_rules(record), (1, ["open-light-range"]))
        self.assertEqual(self.light_rules(record, round_line, audit % "8"), (0, []))
        both = self.light_record(light, clean % "8")
        code, out = self.run_check(self.write("r.md", both))
        self.assertEqual(code, 1)
        self.assertIn("phases 3, 8", out[0])
        self.assertEqual(self.light_rules(both, round_line, audit % "3"),
                         (1, ["open-light-range"]))
        self.assertEqual(self.light_rules(both, round_line, audit % "8"),
                         (1, ["open-light-range"]))
        self.assertEqual(self.light_rules(both, round_line, audit % "3, 8"), (0, []))
        # a full review after them closes the range
        self.assertEqual(self.light_rules(self.light_record(light, clean % "8", reviewed)),
                         (0, []))
        self.assertEqual(self.light_rules(self.light_record(clean % "8", reviewed)), (0, []))
        with open(os.path.join(REFS, "review-round.md"), encoding="utf-8") as fh:
            self.assertIn("its landing joins the **Light range** like a light-checked PR's",
                          " ".join(fh.read().split()))
        self.assertIn("a clean integration's landing joins the light range",
                      " ".join(record_check.__doc__.split()))

    def test_duplicate_rows(self):
        """0.9.60: a phase line repeating a phase and outcome (run-record.md: never repeat a
        phase-and-outcome) is `duplicate-row`; blocked then landed, split phases, a clean
        integration and distinct plan rows pass."""
        row = "%s | standard | sonnet/opus | 1 | 1 | 2 | %s | none | none | none"
        landed, blocked = row % ("4", "PASS"), row % ("4", "CHANGES REQUIRED, blocked")
        clean = row % ("5", "PASS, PASS (clean integration)")
        fine = (blocked, landed, row % ("4a", "PASS"), row % ("4b", "PASS"), clean,
                row % ("plan-1", "PASS"), row % ("plan-2", "PASS"))
        self.assertEqual(self.rules(self.light_record(*fine)), (0, []))
        for extra in (landed, blocked, row % ("3+4", "PASS"), row % ("5", "PASS"),
                      row % ("plan-2", "PASS WITH NOTES")):
            record = self.light_record(*(fine + (extra,)))
            self.assertEqual(self.rules(record), (1, ["duplicate-row"]), extra)
        code, out = self.run_check(self.write("r.md", self.light_record(landed, landed)))
        self.assertEqual((code, line_no(out[0])), (1, "9"))
        self.assertIn("phase 4 landed also at line 8", out[0])
        # a batched row counts for each part; a blocked batch then a landed part passes
        batch = row % ("6+7", "PASS (light check)")
        self.assertEqual(self.rules(self.light_record(batch, row % ("7", "PASS"))),
                         (1, ["duplicate-row"]))
        self.assertEqual(self.rules(self.light_record(row % ("6+7", "blocked"),
                                                      row % ("7", "PASS"))), (0, []))
        self.assertEqual(record_check.phase_outcomes(record_check.fields(batch)),
                         [("6", "landed"), ("7", "landed")])
        with open(os.path.join(REFS, "run-record.md"), encoding="utf-8") as fh:
            self.assertIn("never repeat a phase-and-outcome already listed",
                          " ".join(fh.read().split()))

    def test_version_lines(self):
        """0.9.70: `version | <v>` (digits and dots, one token) is accepted anywhere after the
        header and is no phase line; a malformed one is `version`."""
        row = "%s | standard | sonnet/opus | 1 | 1 | 2 | PASS | none | none | none"
        fine = (row % "7", "version | 0.9.70", row % "8", "version | 1.0")
        self.assertEqual(self.rules(self.light_record(*fine)), (0, []))
        for bad in ("version | 0.9.70-beta", "version | 0.9.70 extra", "version | ",
                    "version | 0.9.70 | x", "version |  0.9.70", "version | v0.9.70"):
            record = self.light_record(row % "7", bad)
            self.assertEqual(self.rules(record), (1, ["version"]), bad)
        ten = "version | " + " | ".join(["1"] * 9)
        lines = self.light_record(row % "7", "version | 0.9.70", ten).splitlines()
        self.assertEqual([parts[0] for _, parts in record_check.phase_lines(lines)],
                         ["1", "2", "7"])
        self.assertEqual(record_check.check_duplicates(lines), [])
        self.assertEqual(record_check.light_tail(lines), [])

    def light_record(self, *rows):
        return GOOD.replace(USAGE % ("orchestrator", "main"),
                            "\n".join(rows + (USAGE % ("orchestrator", "main"),)))

    def light_rules(self, record, *ledger):
        args = ("--ledger", self.write("l.txt", "\n".join(ledger) + "\n")) if ledger else ()
        return self.rules(record, *args)

    def test_open_light_range(self):
        """0.9.59: landed light rows at the record's end need a run-end audit naming them."""
        light = "%s | standard | sonnet/none | 0 | 40000 | 0 | PASS (light check) | none | none " \
                "| none"
        reviewed = "5 | standard | sonnet/opus | 1 | 1 | 2 | PASS | none | none | none"
        audit = ("review-ledger R2026-01-01-0900 round 2: PASS at 89abcdef; blockers: none",
                 "Run-end audit of 0123abc..89abcdef (PRs #3, #4; phases 3, 4a, 4b); lands "
                 "nothing.")
        record = self.light_record(light % "3", light % "4a+4b")
        self.assertEqual(self.light_rules(record), (1, ["open-light-range"]))
        code, out = self.run_check(self.write("r.md", record))
        self.assertIn("phases 3, 4a, 4b", out[0])
        self.assertEqual(line_no(out[0]), "8")
        self.assertEqual(self.light_rules(record, *audit), (0, []))
        # in one ledger line, with Markdown signs
        self.assertEqual(self.light_rules(record, "> **" + audit[0] + " " + audit[1] + "**"),
                         (0, []))
        other = audit[1].replace("phases 3, 4a, 4b", "phases 3, 4a")
        self.assertEqual(self.light_rules(record, audit[0], other), (1, ["open-light-range"]))
        old = audit[1].replace("; phases 3, 4a, 4b", "")
        self.assertEqual(self.light_rules(record, audit[0], old), (1, ["open-light-range"]))
        unrun = audit[0].replace("PASS at", "PASS (validation not run) at")
        self.assertEqual(self.light_rules(record, unrun, audit[1]), (1, ["open-light-range"]))
        foreign = audit[0].replace("R2026-01-01-0900", "R2025-01-01-0900")
        self.assertEqual(self.light_rules(record, foreign, audit[1]), (1, ["open-light-range"]))
        # a reviewed row after them closes the range; a light row after it opens a new one
        self.assertEqual(self.light_rules(self.light_record(light % "3", reviewed)), (0, []))
        self.assertEqual(self.light_rules(self.light_record(light % "3", reviewed, light % "6"),
                                          *audit), (1, ["open-light-range"]))
        blocked = "7 | standard | sonnet/opus | 0 | 1 | unknown | blocked | none | none | none"
        self.assertEqual(self.light_rules(self.light_record(light % "3", blocked)),
                         (1, ["open-light-range"]))
        # review fix: a clean-integration landing (since 0.9.60 it joins the range) and a
        # blocked row whose only review ran no validation leave the range open
        clean = "8 | standard | sonnet/opus | 1 | 1 | 2 | PASS, PASS (clean integration) | none " \
                "| none | none"
        unrun_row = "9 | standard | sonnet/opus | 1 | 1 | 2 | CHANGES REQUIRED (validation not " \
                    "run), blocked | none | none | none"
        for row in (clean, unrun_row):
            self.assertEqual(self.light_rules(self.light_record(light % "3", row)),
                             (1, ["open-light-range"]), row)
        # 0.9.60: the clean landing joins the range; the run-end audit must name it too
        audit3 = audit[1].replace("phases 3, 4a, 4b", "phases 3")
        self.assertEqual(self.light_rules(self.light_record(light % "3", clean), audit[0],
                                          audit3), (1, ["open-light-range"]))
        audit38 = audit[1].replace("phases 3, 4a, 4b", "phases 3, 8")
        self.assertEqual(self.light_rules(self.light_record(light % "3", clean), audit[0],
                                          audit38), (0, []))
        self.assertIn("the run-end audit or `--open-range` covers it",
                      " ".join(record_check.__doc__.split()))
        # INTEGRATE is no full review verdict: an integration round does not close the range
        self.assertNotIn("INTEGRATE", record_check.REVIEWED)
        integrate = "10 | standard | sonnet/opus | 0 | 1 | unknown | INTEGRATE, blocked | none " \
                    "| none | none"
        self.assertEqual(self.light_rules(self.light_record(light % "3", integrate)),
                         (1, ["open-light-range"]))
        # the owner ended the run with the range open, or its audit stayed unreviewed
        self.assertEqual(self.rules(record, "--open-range", "0123abc..89abcdef"), (0, []))
        args = ("--ledger", self.write("l.txt", unrun + "\n" + audit[1] + "\n"),
                "--open-range", "0123abc..89abcdef")
        self.assertEqual(self.rules(record, *args), (0, []))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            record_check.main([self.write("r.md", record), "--open-range", "0123abc"])
        with open(os.path.join(REFS, "review-round.md"), encoding="utf-8") as fh:
            rules = " ".join(fh.read().split())
        self.assertIn("`Run-end audit of <base>..<end> (PRs #a, #b; phases <a>, <b>); lands "
                      "nothing.`", rules)
        with open(os.path.join(REFS, "final-report.md"), encoding="utf-8") as fh:
            final = " ".join(fh.read().split())
        self.assertIn("`--open-range <base>..<end>`", final)
        self.assertIn("the audit's validation stayed `not run`, or it ended **no review** twice) "
                      "→ add `--open-range", final)


if __name__ == "__main__":
    unittest.main()
