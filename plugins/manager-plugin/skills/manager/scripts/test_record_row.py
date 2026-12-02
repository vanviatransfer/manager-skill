"""record_row.py: appends a phase row built from ledger lines in the format record_check.py
accepts; idempotent, refuses a bad row, safe under concurrent calls.
python3 -m unittest discover -s <this folder>"""
import contextlib
import io
import os
import tempfile
import threading
import unittest

import record_check
import record_row

HEADER = "# shop R2026-01-01-0900 · plugin 0.9.54 · model strategy: balanced"
L = "review-ledger R2026-01-01-0900 "
CLOSE = ["usage | orchestrator | main | sonnet | 1 | 1 | 1 | 1 | 0 | 1 | 1 | 0 | 0 | 1",
         "summary: phases landed 1, blocked 0; context impl unknown, review unknown; "
         "compactions 0; owner questions 0"]


class RecordRowTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.record = os.path.join(self.tmp.name, "run.md")

    def run_row(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = record_row.main([self.record] + list(argv))
        return code, out.getvalue(), err.getvalue()

    def lines(self):
        with open(self.record, encoding="utf-8") as fh:
            return fh.read().splitlines()

    def clean(self):
        """record_check finds nothing once the run's closing lines are added."""
        found, _ = record_check.check_record(self.lines() + CLOSE)
        self.assertEqual(found, [])

    def test_full_review_round_trip(self):
        ledger = os.path.join(self.tmp.name, "pr.txt")
        with open(ledger, "w", encoding="utf-8") as fh:
            fh.write("Some prose.\n> **%sround 1: CHANGES REQUIRED at 0123abc; blockers: x**\n"
                     "%sround 2: INTEGRATE at 0456def; blockers: none\n"
                     "`%sround 3: PASS WITH NOTES at 0789abc; blockers: none`\n" % (L, L, L))
        code, out, _ = self.run_row("1", "--outcome", "landed", "--ledger", ledger, "--header",
                                    HEADER, "--models", "sonnet/opus", "--impl-context",
                                    "150000+90000", "--review-context", "120000, 80000",
                                    "--blockers", "validation-gap")
        self.assertEqual(code, 0)
        row = ("1 | standard | sonnet/opus | 2 | 150000+90000 | 120000, 80000 | "
               "CHANGES REQUIRED, PASS WITH NOTES | validation-gap | none | none")
        self.assertEqual(out, "appended: %s\n" % row)
        self.assertEqual(self.lines(), [HEADER] + list(record_check.COLUMNS) + [row])
        self.clean()

    def test_light_check_and_plan_only_rows(self):
        self.run_row("plan-12", "--outcome", "landed", "--header", HEADER, "--line",
                     L + "round 1: PASS at 0123abc; blockers: none", "--models", "haiku/haiku")
        code, out, _ = self.run_row("3+4", "--outcome", "landed", "--models", "sonnet", "--line",
                                    L + "round 1: PASS (light check) at 0123abc; blockers: none")
        self.assertEqual(code, 0)
        self.assertEqual(self.lines()[3:], [
            "plan-12 | standard | haiku/haiku | 1 | unknown | unknown | PASS | none | none | "
            "none",
            "3+4 | standard | sonnet/none | 0 | unknown | 0 | PASS (light check) | none | none | "
            "none"])
        self.clean()
        code, _, err = self.run_row("5", "--outcome", "landed", "--models", "sonnet/opus",
                                    "--line", L + "round 1: PASS (light check) at 0123abc; "
                                    "blockers: none")
        self.assertEqual((code, len(self.lines())), (1, 5))
        self.assertIn("model rev `none`", err)

    def test_clean_integration_and_blocked_then_landed(self):
        self.run_row("6", "--outcome", "blocked", "--header", HEADER, "--line",
                     L + "round 1: CHANGES REQUIRED at 0123abc; blockers: a", "--line",
                     L + "blocked: same blockers twice")
        ledger = [L + "round 1: CHANGES REQUIRED at 0123abc; blockers: a",
                  L + "blocked: same blockers twice",
                  L + "round 2: PASS at 0456def; blockers: none",
                  L + "round 3: INTEGRATE at 0789abc; blockers: none",
                  L + "round 4: PASS (clean integration) at 0789abc; reviewed 0456def; "
                      "blockers: none"]
        args = ["6", "--outcome", "landed"]
        for line in ledger:
            args += ["--line", line]
        self.assertEqual(self.run_row(*args)[0], 0)
        rows = [record_check.fields(line) for line in self.lines()[3:]]
        self.assertEqual([(r[3], r[6]) for r in rows],
                         [("1", "CHANGES REQUIRED, blocked"),
                          ("1", "PASS, PASS (clean integration)")])
        self.clean()

    def test_idempotent(self):
        args = ["2", "--outcome", "landed", "--header", HEADER, "--line",
                L + "round 1: PASS at 0123abc; blockers: none", "--impl-context", "50000"]
        self.assertEqual(self.run_row(*args)[0], 0)
        code, out, _ = self.run_row(*args[:-2])  # the reconcile: no contexts known
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("already recorded: 2 | standard | unknown/unknown | 1 | "
                                       "50000 |"))
        self.assertEqual(len(self.lines()), 4)

    def test_refuses_malformed_input(self):
        good = ["--header", HEADER, "--line", L + "round 1: PASS at 0123abc; blockers: none"]
        for extra in (["--line", L + "round 2: LGTM at 0123abc; blockers: none"],
                      ["--impl-context", "193k"], ["--review-context", "?"],
                      ["--blockers", "Locking Bug"], ["--skipped", "a | b"]):
            code, _, err = self.run_row("1", "--outcome", "landed", *(good + extra))
            self.assertEqual(code, 1, extra)
            self.assertIn("refused", err)
        code, _, err = self.run_row("1", "--outcome", "landed", "--line",
                                    L + "round 1: CHANGES REQUIRED at 0123abc; blockers: x",
                                    "--header", HEADER)
        self.assertEqual(code, 1)
        self.assertIn("last verdict is not a pass", err)
        code, _, err = self.run_row("1", "--outcome", "landed", "--line", good[3])
        self.assertEqual(code, 1)
        self.assertIn("header", err)
        self.assertFalse(os.path.exists(self.record))
        other = "review-ledger R2026-02-02-0900 round 1: PASS at 0123abc; blockers: none"
        code, _, err = self.run_row("1", "--outcome", "landed", "--line", other, "--header",
                                    HEADER)
        self.assertEqual(code, 1)  # another run's ledger line is not this run's verdict
        self.assertFalse(os.path.exists(self.record + ".lock"))

    def test_note_after_summary(self):
        with open(self.record, "w", encoding="utf-8") as fh:
            fh.write("\n".join([HEADER] + list(record_check.COLUMNS) + CLOSE))  # no final \n
        code, _, err = self.run_row("7", "--outcome", "landed", "--line",
                                    L + "round 1: PASS at 0123abc; blockers: none")
        self.assertEqual(code, 0)
        self.assertTrue(self.lines()[-1].startswith("7 | "))
        self.assertIn("append a new summary: line", err)

    def test_concurrent_appends(self):
        self.run_row("0", "--outcome", "blocked", "--header", HEADER)
        codes = []

        def one(phase):
            codes.append(record_row.main([self.record, phase, "--outcome", "landed", "--line",
                                          L + "round 1: PASS at 0123abc; blockers: none"]))
        with contextlib.redirect_stdout(io.StringIO()):
            threads = [threading.Thread(target=one, args=(str(n % 10 + 1),)) for n in range(40)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(codes, [0] * 40)
        phases = sorted(int(line.split(" | ")[0]) for line in self.lines()[3:])
        self.assertEqual(phases, list(range(11)))

    def test_rules_text(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "..", "references", "run-record.md"),
                  encoding="utf-8") as fh:
            rules = " ".join(fh.read().split())
        self.assertIn("scripts/record_row.py", rules)
        self.assertIn("A blocked phase's verdicts end with `blocked`", rules)


if __name__ == "__main__":
    unittest.main()
