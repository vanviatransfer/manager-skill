"""The manager texts' 0.9.30 rules: stopped or silent agents count as no report
(`references/no-report.md`), and the implementer brief's text-accuracy rules with the
`owner-decisions.md` Plan records rule for owner words quoted in `Rulings`; and 0.9.31's: the
reviewer's one-pass validation and diff reading.
python3 -m unittest discover -s <this folder>"""
import unittest

from test_manager_compaction import manager_texts


class NoReportTest(unittest.TestCase):

    def setUp(self):
        self.texts = manager_texts()
        self.no_report = self.texts["no-report.md"]

    def test_the_skill_trigger_names_a_stop(self):
        self.assertIn("No report at all (an error, crash, stop or usage limit) → "
                      "`references/no-report.md`", self.texts["SKILL.md"])

    def test_stopped_and_silent_agents_are_no_report(self):
        for needle in ('"was stopped and won\'t be resumed"', "the owner's stop button",
                       "ends `completed` with no hand-back or report and an empty output file",
                       "Neither is ever counted as done",
                       "Any replacement below gets the same brief file",
                       "skip this when the harness says it won't be resumed"):
            self.assertIn(needle, self.no_report)

    def test_interrupted_orchestrator_turn(self):
        for needle in ("After an interrupted orchestrator turn, before acting",
                       "ListAgents, or one resume each",
                       "tell the owner which stopped and what each relaunch will be"):
            self.assertIn(needle, self.no_report)


class TextAccuracyTest(unittest.TestCase):

    def setUp(self):
        self.texts = manager_texts()
        self.brief = self.texts["implementer-brief.md"]

    def test_step_five_searches_old_statements_and_checks_new_ones(self):
        for needle in ("check each new or changed plan, vault, doc or user-facing statement "
                       "against its backing code or source",
                       "A changed behaviour, decision or status: search the plan, vault and "
                       "rules-named docs for the old statement's key terms; fix every line still "
                       "stating it, touched or not"):
            self.assertIn(needle, self.brief)

    def test_claims_checked_field_is_one_line(self):
        field = [line for line in self.brief.split(" Claims checked: ")[1:]]
        self.assertEqual(len(field), 1)
        self.assertTrue(field[0].startswith("<new statement → file:line or source; "
                                            "old-statement search terms | none> Risks:"))

    def test_rulings_are_not_plan_records(self):
        self.assertIn("quote owner words in `Rulings` only in this phase's row, never a decision, "
                      "register or other row", self.brief)
        self.assertIn("When a dispatch's `Rulings` quote an owner answer to an open decision, put "
                      "its Decided move in that dispatch's `Plan records`",
                      self.texts["owner-decisions.md"])

    def test_fix_round_carries_earlier_rounds(self):
        self.assertIn("Fix round: <PR #<n> at <sha>; blockers verbatim; earlier: <round k: "
                      "blocker title → fix commit | none>; replacement implementer only>",
                      self.brief)
        self.assertIn("never a transcript; its `earlier:` part: this phase's earlier rounds, "
                      "from the review ledger and the PR's commits.", self.texts["dispatch.md"])

    def test_long_validation_runs_in_the_background(self):
        self.assertIn("A run that may take minutes goes in the background, output to its log; "
                      "wait once for its completion notification, never a sleep, `until` or "
                      "`tail` poll. Write a multi-line script with Write and run the file, not an "
                      "inline heredoc.", self.brief)

    def test_reviewer_brief_unchanged_by_this_rule(self):
        self.assertNotIn("Claims checked", self.texts["reviewer-brief.md"])


class ReviewerValidationTest(unittest.TestCase):
    """0.9.31: the reviewer starts one background validation script right after the SHA check,
    reads the diff by path with a notes file, and keeps every earlier validation rule."""

    def setUp(self):
        self.brief = manager_texts()["reviewer-brief.md"]

    def test_one_background_script(self):
        self.assertIn("After the SHA check below, one background script installs what is needed "
                      "and runs every required command (in parallel only if they share no port, "
                      "stub, install dir or DB) into one summary of exit codes and log paths; "
                      "review meanwhile, read it once when notified; never poll.", self.brief)

    def test_diff_by_path_with_notes(self):
        self.assertIn("Diff: `--stat` first, then every hunk by path, keeping a notes file "
                      "(findings, files done) to resume from after a compaction.", self.brief)

    def test_earlier_rules_kept(self):
        for needle in ("You are a new, independent reviewer of exactly the Candidate SHA",
                       "**Validate independently:** run every validation command the plan and "
                       "project require at the candidate",
                       "once each (SKILL.md's retry after an invalid run excepted)",
                       "exits 0 while its log shows zero tests run",
                       "Known-flaky list = the project's documented list **at the base SHA**",
                       "One unlisted failure, or a listed test whose covered code the diff "
                       "touches, is a real failure.", "the full `git diff <base>...<candidate>`",
                       "changed functions' callers: `<code map> calls <name>` plus grep",
                       "that doesn't match Plan records exactly",
                       "Not PR comments or reviews, the PR description or commit messages."):
            self.assertIn(needle, self.brief)


if __name__ == "__main__":
    unittest.main()
