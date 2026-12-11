"""record_row.py: appends a phase row built from ledger lines in the format record_check.py
accepts; idempotent, refuses a bad row, safe under concurrent calls.
python3 -m unittest discover -s <this folder>"""
import contextlib
import io
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

import record_check
import record_row

RUNNING = record_row.running_version  # setUp replaces it with self.running
HEADER = "# shop R2026-01-01-0900 · plugin 0.9.54 · model strategy: balanced"
L = "review-ledger R2026-01-01-0900 "
SID = "5e55a1d0-0000-4000-8000-000000000001"
CLOSE = ["usage | orchestrator | main | sonnet | 1 | 1 | 1 | 1 | 0 | 1 | 1 | 0 | 0 | 1",
         "summary: phases landed 1, blocked 0; context impl unknown, review unknown; "
         "compactions 0; owner questions 0"]


class RecordRowTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.record = os.path.join(self.tmp.name, "run.md")
        self.running = "0.9.54"  # HEADER's: no `version` line unless a test changes it
        patch = mock.patch.object(record_row, "running_version", lambda: self.running)
        patch.start()
        self.addCleanup(patch.stop)

    def run_row(self, *argv, bare=False):
        """`bare`: as given; else `--no-agents` is added when no agent option is."""
        named = ("--impl-agent", "--review-agent", "--no-agents")
        if not bare and not any(arg in named for arg in argv):
            argv += ("--no-agents", "a fixture")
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

    def test_context_from_the_same_agents_usage_line(self):
        """Without --session, the record's own `usage` lines give the figures (0.9.58); since
        0.9.59 they replace a typed context."""
        usage = "usage | %s | %s | m | 3 | 1 | 1 | 1 | 0 | 1 | %s | 0 | 0 | 9 | 0 | 0"
        with open(self.record, "w", encoding="utf-8") as fh:
            fh.write("\n".join([HEADER] + list(record_check.COLUMNS) + [
                usage % ("a1", "implementer", "150000"), usage % ("r1", "reviewer", "90000"),
                usage % ("a2", "implementer", "unknown"),
                usage % ("r2", "reviewer", "70000") + " | 2"]) + "\n")
        one = "--line", L + "round 1: PASS at 0123abc; blockers: none"
        code, out, err = self.run_row("1", "--outcome", "landed", *one, "--impl-agent", "a1",
                                      "--review-agent", "r1")
        self.assertEqual((code, out.split(" | ")[4:6]), (0, ["150000", "90000"]))
        self.assertIn("context from usage: impl 150000; review 90000", err)
        # an id without a line (or a line without a number): unknown, or the typed value
        code, out, err = self.run_row("2", "--outcome", "landed", *one, "--impl-agent", "zz",
                                      "--review-agent", "a1x")
        self.assertEqual((code, out.split(" | ")[4:6]), (0, ["unknown", "unknown"]))
        self.assertNotIn("context from usage", err)
        code, out, _ = self.run_row("3", "--outcome", "landed", *one, "--impl-agent", "a2",
                                    "--impl-context", "5", "--review-agent", "r2",
                                    "--review-context", "6")
        self.assertEqual(out.split(" | ")[4:6], ["5", "70000"])  # typed 6 replaced
        # two rounds, one reviewer named: the last round; the first from the typed list
        two = ("--line", L + "round 1: CHANGES REQUIRED at 0123abc; blockers: x",
               "--line", L + "round 2: PASS at 0456def; blockers: none")
        code, out, _ = self.run_row("5", "--outcome", "landed", *two, "--impl-agent", "a1",
                                    "--review-agent", "r2")
        self.assertEqual(out.split(" | ")[5], "unknown, 70000")
        code, out, _ = self.run_row("6", "--outcome", "landed", *two, "--impl-agent", "a1",
                                    "--review-agent", "r2", "--review-context", "80000, 1")
        self.assertEqual(out.split(" | ")[5], "80000, 70000")
        code, out, _ = self.run_row("7", "--outcome", "landed", *two, "--impl-agent", "a1",
                                    "--impl-agent", "a2", "--impl-context", "262000+343000",
                                    "--review-agent", "r1", "--review-agent", "r2")
        self.assertEqual(out.split(" | ")[4:6], ["150000+343000", "90000, 70000"])
        code, out, _ = self.run_row("8", "--outcome", "landed", *two, "--impl-agent", "a1",
                                    "--impl-agent", "a2", "--impl-context", "262000",
                                    "--review-agent", "r1", "--review-agent", "r2")
        # can't be aligned: the measured figure is kept, the other part unknown
        self.assertEqual(out.split(" | ")[4], "150000+unknown")
        code, out, _ = self.run_row("8b", "--outcome", "landed", *two, "--impl-agent", "a2",
                                    "--impl-agent", "zz", "--impl-context", "262000",
                                    "--review-agent", "r1", "--review-agent", "r2")
        self.assertEqual(out.split(" | ")[4], "262000")  # nothing measured: stays as typed
        code, _, err = self.run_row("9", "--outcome", "landed", *one, "--impl-agent", "a1",
                                    "--review-agent", "r1", "--review-agent", "r2")
        self.assertEqual(code, 1)
        self.assertIn("2 --review-agent for 1 review round", err)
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

    def test_a_light_row_of_another_risk_is_kept_and_named(self):
        """0.9.99: a light row whose risk is not standard is written as it happened, with a
        note on stderr; a standard one gets no such note."""
        light = ("--line", L + "round 1: PASS (light check) at 0123abc; blockers: none")
        code, _, err = self.run_row("plan-7", "--outcome", "landed", "--header", HEADER,
                                    "--models", "sonnet", *light)
        self.assertEqual(code, 0)
        self.assertNotIn("light gate:", err)
        code, _, err = self.run_row("8", "--outcome", "landed", "--risk", "critical",
                                    "--models", "sonnet", *light)
        self.assertEqual(code, 0)
        self.assertEqual(self.lines()[-1], "8 | critical | sonnet/none | 0 | unknown | 0 | "
                                           "PASS (light check) | none | none | none")
        self.assertIn("light gate: phase 8 is Risk: critical; the gate needs standard", err)
        self.clean()
        found = record_check.check_light_risk(self.lines())
        self.assertEqual([rule for _, rule, _ in found], ["light-risk"])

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

    def test_blocked_row_from_a_later_ledger(self):
        ledger = [L + "round 1: CHANGES REQUIRED at 0123abc; blockers: a", L + "blocked: D1",
                  L + "round 2: PASS at 0456def; blockers: none"]
        args = ["8", "--outcome", "blocked", "--header", HEADER]
        for line in ledger:
            args += ["--line", line]
        code, out, err = self.run_row(*args)
        self.assertEqual(code, 0, err)
        self.assertIn(" | 1 | unknown | unknown | CHANGES REQUIRED, blocked | ", out)
        args[2] = "landed"
        self.assertIn(" | 1 | unknown | unknown | PASS | ", self.run_row(*args)[1])
        self.clean()

    def test_phase_id_phase_is_not_the_column_line(self):
        code, out, err = self.run_row("phase", "--outcome", "landed", "--header", HEADER,
                                      "--line", L + "round 1: PASS at 0123abc; blockers: none")
        self.assertEqual(code, 0, err)
        self.assertTrue(out.startswith("appended: phase | "))
        self.assertEqual(len(self.lines()), 4)

    def test_idempotent(self):
        args = ["2", "--outcome", "landed", "--header", HEADER, "--line",
                L + "round 1: PASS at 0123abc; blockers: none", "--impl-context", "50000"]
        self.assertEqual(self.run_row(*args)[0], 0)
        code, out, _ = self.run_row(*args[:-2])  # the reconcile: no contexts known
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("already recorded: 2 | standard | unknown/unknown | 1 | "
                                       "50000 |"))
        self.assertEqual(len(self.lines()), 4)

    def audit_ledger(self, verdict):
        path = os.path.join(self.tmp.name, "pr.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("%sround 1: PASS (light check) at 0123abc; blockers: none\n\n"
                     "**%sround 2: %s at 0fedcba; blockers: %s**\n\n"
                     "Run-end audit of 0001111..0fedcba (PRs #8, #9); lands nothing.\n"
                     % (L, L, verdict, "none" if verdict == "PASS" else "B1 a defect"))
        return path

    def test_run_end_audit_line_is_no_phase_verdict(self):
        for verdict in ("PASS", "CHANGES REQUIRED"):
            if os.path.exists(self.record):
                os.remove(self.record)
            args = ["9", "--outcome", "landed", "--ledger", self.audit_ledger(verdict)]
            code, out, err = self.run_row(*(args + ["--header", HEADER]))
            self.assertEqual(code, 0, err)
            self.assertIn("| 0 | unknown | 0 | PASS (light check) |", out)
            code, out, err = self.run_row(*args)  # the run-close reconcile
            self.assertEqual((code, len(self.lines())), (0, 4), err)
            self.assertTrue(out.startswith("already recorded: 9 | "))
            self.clean()
        line = L + "round 2: PASS at 0fedcba; blockers: none Run-end audit of 0001111..0fedcba"
        self.assertEqual(record_row.ledger_lines([line]), [])

    def test_light_row_reconcile_without_options(self):
        args = ["3", "--outcome", "landed", "--line",
                L + "round 1: PASS (light check) at 0123abc; blockers: none"]
        code, out, err = self.run_row(*(args + ["--header", HEADER]))
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "appended: 3 | standard | unknown/none | 0 | unknown | 0 | "
                              "PASS (light check) | none | none | none\n")
        self.assertEqual(self.run_row(*args)[0], 0)
        self.assertEqual(len(self.lines()), 4)
        self.clean()

    def test_idempotent_per_phase_and_outcome(self):
        printf_row = ("4 | standard | sonnet/opus | 1 | unknown | unknown | PASS | none | none | "
                      "none")
        batched = ("5+6+7 | standard | sonnet/none | 0 | unknown | 0 | PASS (light check) | "
                   "none | none | none")
        with open(self.record, "w", encoding="utf-8") as fh:
            fh.write("\n".join([HEADER] + list(record_check.COLUMNS) + [printf_row, batched])
                     + "\n")
        ledger = ["--line", L + "round 1: CHANGES REQUIRED at 0123abc; blockers: x",
                  "--line", L + "round 2: PASS at 0456def; blockers: none"]
        code, out, _ = self.run_row("4", "--outcome", "landed", *ledger)
        self.assertEqual((code, out), (0, "already recorded: %s\n" % printf_row))
        code, out, _ = self.run_row("6", "--outcome", "landed", *ledger)
        self.assertEqual((code, out), (0, "already recorded: %s\n" % batched))
        self.assertEqual(len(self.lines()), 5)
        code, out, _ = self.run_row("4", "--outcome", "blocked", *ledger[:2])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("appended: 4 | "))
        self.assertEqual(len(self.lines()), 6)

    def test_exit_codes(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as usage:
            record_row.main([self.record, "1"])  # no --outcome
        self.assertEqual(usage.exception.code, 2)
        code, _, err = self.run_row("1", "--outcome", "landed", "--header", HEADER, "--ledger",
                                    os.path.join(self.tmp.name, "missing.txt"))
        self.assertEqual(code, 3, err)
        line = ["--line", L + "round 1: PASS at 0123abc; blockers: none", "--header", HEADER]
        with open(self.record + ".lock", "w"):
            pass
        wait, record_row.LOCK_WAIT = record_row.LOCK_WAIT, 0.1
        self.addCleanup(setattr, record_row, "LOCK_WAIT", wait)
        code, _, err = self.run_row("1", "--outcome", "landed", *line)
        self.assertEqual(code, 3)
        self.assertIn("lock held", err)

    def test_stale_lock_is_moved_aside(self):
        lock = self.record + ".lock"
        with open(lock, "w"):
            pass
        old = os.stat(lock).st_mtime - record_row.LOCK_STALE - 5
        os.utime(lock, (old, old))
        code, _, err = self.run_row("1", "--outcome", "landed", "--header", HEADER, "--line",
                                    L + "round 1: PASS at 0123abc; blockers: none")
        self.assertEqual(code, 0, err)
        self.assertEqual(os.listdir(self.tmp.name), ["run.md"])

    def denied_lock(self, windows, times):
        """The lock's exclusive create raises PermissionError `times` times (as a Windows lock
        left "delete pending" does); `windows` patches record_row.WINDOWS."""
        real, left = os.open, [times]

        def fake(path, *args, **kwargs):
            if str(path).endswith(".lock") and left[0] > 0:
                left[0] -= 1
                raise PermissionError(13, "Permission denied", path)
            return real(path, *args, **kwargs)
        for patch in (mock.patch.object(record_row, "WINDOWS", windows),
                      mock.patch.object(record_row.os, "open", fake)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_windows_delete_pending_lock_is_waited_for(self):
        self.denied_lock(True, 1)
        code, out, err = self.run_row("1", "--outcome", "landed", "--header", HEADER, "--line",
                                      L + "round 1: PASS at 0123abc; blockers: none")
        self.assertEqual(code, 0, err)
        self.assertTrue(out.startswith("appended: 1 | "))
        self.assertTrue(self.lines()[-1].startswith("1 | "))

    def test_windows_lock_denied_until_deadline(self):
        self.denied_lock(True, 10 ** 6)
        wait, record_row.LOCK_WAIT = record_row.LOCK_WAIT, 0.1
        self.addCleanup(setattr, record_row, "LOCK_WAIT", wait)
        code, _, err = self.run_row("1", "--outcome", "landed", "--header", HEADER, "--line",
                                    L + "round 1: PASS at 0123abc; blockers: none")
        self.assertEqual(code, 3)
        self.assertIn("Permission denied", err)
        self.assertNotIn("lock held", err)
        self.assertFalse(os.path.exists(self.record))

    def test_posix_lock_denied_fails_at_once(self):
        self.denied_lock(False, 10 ** 6)
        with mock.patch.object(record_row.time, "sleep") as sleep:
            code, _, err = self.run_row("1", "--outcome", "landed", "--header", HEADER, "--line",
                                        L + "round 1: PASS at 0123abc; blockers: none")
        self.assertEqual(code, 3)
        self.assertIn("Permission denied", err)
        sleep.assert_not_called()
        self.assertFalse(os.path.exists(self.record))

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
                                          L + "round 1: PASS at 0123abc; blockers: none",
                                          "--no-agents", "a fixture"]))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            threads = [threading.Thread(target=one, args=(str(n % 10 + 1),)) for n in range(40)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(codes, [0] * 40)
        phases = sorted(int(line.split(" | ")[0]) for line in self.lines()[3:])
        self.assertEqual(phases, list(range(11)))

    def transcripts(self):
        """A session with two implementers (one compacted 3 times) and a reviewer."""
        config = os.path.join(self.tmp.name, "config")
        sub = os.path.join(config, "projects", "-p", SID, "subagents")
        os.makedirs(sub)

        def ask(at, key, prompt):
            return {"type": "assistant", "timestamp": "2026-01-01T09:%02d:00.000Z" % at,
                    "message": {"id": key, "model": "model-a", "usage": {
                        "input_tokens": 0, "cache_read_input_tokens": prompt,
                        "cache_creation_input_tokens": 0, "output_tokens": 100}}}

        def boundary(at):
            return {"type": "system", "subtype": "compact_boundary",
                    "timestamp": "2026-01-01T09:%02d:30.000Z" % at}
        files = {os.path.join(sub, "agent-i1.jsonl"): [
                     ask(1, "m1", 250000), boundary(1), ask(2, "m2", 90000), boundary(2),
                     ask(3, "m3", 70000), boundary(3), ask(4, "m4", 60000)],
                 os.path.join(sub, "agent-i2.jsonl"): [ask(5, "m5", 40000)],
                 os.path.join(sub, "agent-v1.jsonl"): [ask(6, "m6", 30000)],
                 os.path.join(config, "projects", "-p", SID + ".jsonl"): [ask(0, "o1", 9)]}
        for path, records in files.items():
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("".join(json.dumps(record) + "\n" for record in records))
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config})
        patch.start()
        self.addCleanup(patch.stop)

    def test_agent_ids_are_required(self):
        """0.9.59: no ids and no --no-agents: refused, the record unchanged."""
        with open(self.record, "w", encoding="utf-8") as fh:
            fh.write("\n".join([HEADER] + list(record_check.COLUMNS)) + "\n")
        before = self.lines()
        one = ("--line", L + "round 1: PASS at 0123abc; blockers: none")
        for extra in ((), ("--impl-agent", "i1"), ("--review-agent", "v1"),
                      ("--no-agents", " ")):
            code, _, err = self.run_row("1", "--outcome", "landed", *(one + extra), bare=True)
            self.assertEqual(code, 1, extra)
            self.assertIn("refused", err)
            self.assertEqual(self.lines(), before)
        light = ("--line", L + "round 1: PASS (light check) at 0123abc; blockers: none")
        code, _, err = self.run_row("2", "--outcome", "landed", *light, "--impl-agent", "i1",
                                    "--review-agent", "v1", bare=True)
        self.assertEqual((code, self.lines()), (1, before))
        code, _, _ = self.run_row("2", "--outcome", "landed", *light, "--impl-agent", "i1",
                                  bare=True)  # a light row has no reviewer
        self.assertEqual(code, 0)
        code, _, _ = self.run_row("1", "--outcome", "landed", *one, "--no-agents", "compacted",
                                  bare=True)
        self.assertEqual(code, 0)

    def test_session_writes_usage_lines_and_row_in_one_write(self):
        self.transcripts()
        writes = []
        real = os.write

        def counted(fd, data):
            writes.append(data)
            return real(fd, data)
        two = ("--line", L + "round 1: CHANGES REQUIRED at 0123abc; blockers: x",
               "--line", L + "round 2: PASS at 0456def; blockers: none")
        with mock.patch.object(record_row.os, "write", counted):
            code, out, err = self.run_row(
                "3", "--outcome", "landed", "--header", HEADER, *two, "--session", SID,
                "--impl-agent", "i1=model-a", "--impl-agent", "i2", "--review-agent", "v1",
                "--review-agent", "v1", "--impl-context", "262000+343000", bare=True)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(writes), 1)
        lines = self.lines()
        self.assertEqual([line.split(" | ")[1] for line in lines[3:6]], ["i1", "i2", "v1"])
        self.assertEqual([line.split(" | ")[10] for line in lines[3:6]],
                         ["60100", "40100", "30100"])
        self.assertEqual([line.split(" | ")[-1] for line in lines[3:6]], ["3", "0", "0"])
        self.assertEqual(lines[6].split(" | ")[4:6], ["60100+40100", "unknown, 30100"])
        self.assertIn("context from usage: impl 60100+40100 (typed 262000+343000 replaced); "
                      "review unknown, 30100", err)
        self.assertEqual(err.count("context from usage:"), 1)
        self.assertNotIn("open light range", err)
        self.clean()
        # a run-close reconcile writes nothing more
        code, out, _ = self.run_row("3", "--outcome", "landed", *two, "--session", SID,
                                    "--impl-agent", "i1", bare=True)
        self.assertTrue(out.startswith("already recorded: 3 | "))
        self.assertEqual(self.lines(), lines)
        # an id with no transcript: its line is unknown, and a note says so
        code, out, err = self.run_row("4", "--outcome", "landed", *two, "--session", SID,
                                      "--impl-agent", "zz", "--review-agent", "v1", bare=True)
        self.assertEqual(code, 0, err)
        self.assertIn("no transcript of agent zz", err)
        self.assertEqual(out.split(" | ")[4], "unknown")
        code, _, err = self.run_row("5", "--outcome", "landed", *two, "--session", "../x",
                                    "--impl-agent", "i1", "--review-agent", "v1", bare=True)
        self.assertEqual(code, 1)

    def test_research_step_agents_get_usage_lines(self):
        """0.9.95: the research step's researcher and critic get `usage` lines with the row, the
        critic's role `critic`; neither fills a context field."""
        self.transcripts()
        sub = os.path.join(self.tmp.name, "config", "projects", "-p", SID, "subagents")
        for name, kind in (("r1", "manager-plugin:researcher"),
                           ("c1", "manager-plugin:researcher")):
            with open(os.path.join(sub, "agent-%s.jsonl" % name), "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"type": "assistant", "timestamp": "2026-01-01T09:07:00.000Z",
                                     "message": {"id": "m" + name, "model": "model-a", "usage": {
                                         "input_tokens": 0, "cache_read_input_tokens": 20000,
                                         "cache_creation_input_tokens": 0,
                                         "output_tokens": 100}}}) + "\n")
            with open(os.path.join(sub, "agent-%s.meta.json" % name), "w",
                      encoding="utf-8") as fh:
                json.dump({"agentType": kind}, fh)
        one = ("--line", L + "round 1: PASS at 0123abc; blockers: none")
        code, out, err = self.run_row(
            "3", "--outcome", "landed", "--header", HEADER, *one, "--session", SID,
            "--impl-agent", "i2", "--review-agent", "v1", "--research-agent", "r1",
            "--critic-agent", "c1", bare=True)
        self.assertEqual(code, 0, err)
        usage = {line.split(" | ")[1]: line.split(" | ")[2] for line in self.lines()
                 if line.startswith("usage | ") and not line.startswith("usage | agent")}
        self.assertEqual(usage["r1"], "manager-plugin:researcher")
        self.assertEqual(usage["c1"], "critic")
        self.assertEqual(sorted(usage), ["c1", "i2", "r1", "v1"])
        self.assertEqual(out.split(" | ")[4:6], ["40100", "30100"])
        self.clean()
        code, _, err = self.run_row("4", "--outcome", "landed", *one, "--impl-agent", "i2",
                                    "--review-agent", "v1", "--critic-agent", "../x", bare=True)
        self.assertEqual(code, 1)

    def test_a_resumed_reviewer_fills_only_its_last_round(self):
        """Review fix: `--review-agent v1` twice (resumed for round 2): its usage line holds
        round 2's size, so round 1 keeps its typed value (or `unknown`), never round 2's."""
        self.transcripts()
        two = ("--line", L + "round 1: CHANGES REQUIRED at 0123abc; blockers: x",
               "--line", L + "round 2: PASS at 0456def; blockers: none")
        for typed, want in (("30000, 55100", "30000, 30100"), (None, "unknown, 30100")):
            if os.path.exists(self.record):
                os.remove(self.record)
            extra = ("--review-context", typed) if typed else ()
            code, _, err = self.run_row(
                "3", "--outcome", "landed", "--header", HEADER, *two, "--session", SID,
                "--impl-agent", "i1", "--review-agent", "v1", "--review-agent", "v1", *extra,
                bare=True)
            self.assertEqual(code, 0, err)
            self.assertEqual(self.lines()[-1].split(" | ")[5], want, typed)

    def test_a_repeated_id_with_one_typed_part_keeps_the_figure(self):
        """Round-2 fix: a repeated id and a typed field of one part: the measured figure is
        written at the id's last place, earlier places `unknown`; the note says what was
        written, never the typed figure as if measured."""
        self.transcripts()
        two = ("--line", L + "round 1: CHANGES REQUIRED at 0123abc; blockers: x",
               "--line", L + "round 2: PASS at 0456def; blockers: none")
        for extra, field, want, said in (
                (("--impl-agent", "i1", "--impl-agent", "i1", "--impl-context", "300000",
                  "--review-agent", "v1"), 4, "unknown+60100",
                 "impl unknown+60100 (typed 300000 replaced)"),
                (("--impl-agent", "i2", "--review-agent", "v1", "--review-agent", "v1",
                  "--review-context", "250000"), 5, "unknown, 30100",
                 "review unknown, 30100 (typed 250000 replaced)")):
            if os.path.exists(self.record):
                os.remove(self.record)
            code, _, err = self.run_row("3", "--outcome", "landed", "--header", HEADER, *two,
                                        "--session", SID, *extra, bare=True)
            self.assertEqual(code, 0, err)
            self.assertEqual(self.lines()[-1].split(" | ")[field], want)
            self.assertIn(said, err)
            self.assertNotIn("300000;", err)
            self.assertNotIn("review 250000", err)

    def test_plugin_version_line(self):
        """0.9.70: a `version | <running>` line goes before the row, in the same append, when
        the record's current version (last `version` line, else the header's) differs; never
        on a match, a repeat at the same version, a duplicate skip or an unknown running
        version; the header is never rewritten."""
        with open(record_row.PLUGIN_JSON, encoding="utf-8") as fh:
            self.assertEqual(RUNNING(), json.load(fh)["version"])
        row = ("--line", L + "round 1: PASS at 0123abc; blockers: none")
        self.running = "0.9.70"
        _, out, err = self.run_row("1", "--outcome", "landed", "--header", HEADER, *row)
        self.assertEqual(self.lines()[0], HEADER)
        self.assertEqual(self.lines()[3:], ["version | 0.9.70", out.split(": ", 1)[1].strip()])
        self.assertIn("note: the record was at plugin 0.9.54; wrote `version | 0.9.70`", err)
        self.run_row("2", "--outcome", "landed", *row)  # same version: no second line
        _, _, err = self.run_row("2", "--outcome", "landed", *row)  # duplicate: no write
        self.assertEqual(len(self.lines()), 6)
        self.running = "0.9.71"
        _, _, err = self.run_row("3", "--outcome", "landed", *row)
        self.run_row("4", "--outcome", "landed", *row)
        self.assertEqual(self.lines()[6], "version | 0.9.71")
        self.assertIn("was at plugin 0.9.70; wrote `version | 0.9.71`", err)
        self.assertEqual([line for line in self.lines() if line.startswith("version")],
                         ["version | 0.9.70", "version | 0.9.71"])
        self.assertEqual(self.lines()[0], HEADER)
        self.clean()
        for version in ("0.9.54", None):  # a match, or the running version unknown
            os.remove(self.record)
            self.running = version
            _, _, err = self.run_row("1", "--outcome", "landed", "--header", HEADER, *row)
            self.assertEqual(len(self.lines()), 4)
            self.assertNotIn("version", err)
        self.assertEqual(record_row.record_version([HEADER, "version | 1.2", "x"]), "1.2")
        self.assertEqual(self.run_row("version", "--outcome", "landed", *row)[0], 1)

    def test_light_row_prints_the_open_range(self):
        light = ("--line", L + "round 1: PASS (light check) at 0123abc; blockers: none")
        full = ("--line", L + "round 1: PASS at 0123abc; blockers: none")
        note = "open light range: phases %s; the next reviewer dispatch carries " \
               "Light-checked since last full review:"
        _, _, err = self.run_row("1", "--outcome", "landed", "--header", HEADER, *light)
        self.assertIn(note % "1", err)
        _, _, err = self.run_row("2+3", "--outcome", "landed", *light)
        self.assertIn(note % "1, 2, 3", err)
        _, _, err = self.run_row("4", "--outcome", "landed", *full)
        self.assertNotIn("open light range", err)
        _, _, err = self.run_row("5", "--outcome", "landed", *light)
        self.assertIn(note % "5", err)
        _, _, err = self.run_row("5", "--outcome", "landed", *light)  # already recorded
        self.assertNotIn("open light range", err)
        # 0.9.60: a clean integration's landing joins the range and the note names it
        clean = ("--line", L + "round 2: PASS at 0456def; blockers: none", "--line",
                 L + "round 3: INTEGRATE at 0789abc; blockers: none", "--line",
                 L + "round 4: PASS (clean integration) at 0789abc; reviewed 0456def; "
                     "blockers: none")
        _, _, err = self.run_row("6", "--outcome", "landed", *clean)
        self.assertIn(note % "5, 6", err)
        self.assertIn("record_check.phase_outcomes", " ".join(record_row.__doc__.split()))

    def test_audit_line_with_phases_is_still_left_out(self):
        path = os.path.join(self.tmp.name, "pr.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("%sround 1: PASS (light check) at 0123abc; blockers: none\n\n"
                     "%sround 2: PASS at 0fedcba; blockers: none\n\n"
                     "Run-end audit of 0001111..0fedcba (PRs #8, #9; phases 8, 9); lands "
                     "nothing.\n" % (L, L))
        code, out, err = self.run_row("9", "--outcome", "landed", "--ledger", path, "--header",
                                      HEADER)
        self.assertEqual(code, 0, err)
        self.assertIn("| 0 | unknown | 0 | PASS (light check) |", out)

    def test_rules_text(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "..", "references", "run-record.md"),
                  encoding="utf-8") as fh:
            rules = " ".join(fh.read().split())
        self.assertIn("scripts/record_row.py", rules)
        self.assertIn("A blocked phase's verdicts end with `blocked`", rules)
        self.assertIn("post its `blocked:` ledger comment first, then run the helper", rules)
        self.assertIn("every landed or blocked phase PR's row", rules)
        self.assertIn("Exit 2: a usage error; exit 3: a file error", rules)


if __name__ == "__main__":
    unittest.main()
