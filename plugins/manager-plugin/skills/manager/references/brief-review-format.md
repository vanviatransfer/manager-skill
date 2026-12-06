# Full review format

Read by the reviewer before its answer (`reviewer-brief.md`, **Answer**): the full review, written
to the `Review file` (one Bash heredoc with a quoted delimiter, `<<'EOF'`; or answered in full
without one), in exactly this form:

```
VERDICT: PASS | PASS WITH NOTES | CHANGES REQUIRED
Reviewed SHA: <full candidate sha>
Base SHA: <full base sha>
Blockers:
  B1. <title> — <ground> — <file:line> — <what is wrong, how to reproduce, what would fix it>
  (or "none"; any blocker means CHANGES REQUIRED)
Notes (non-blocking):
  N1. <title> — <file:line> — <consequence> — <suggested action>
  (or "none")
Acceptance:
  A1. <criterion, as the plan words it> — met | not met — <evidence: file:line, test name, or
      command and its output line>
  (one line per acceptance criterion of the phase; a criterion you could not check goes under
  `Not checked`, never marked met)
Validation: <command → pass/fail (exit code) at the candidate | fail, known flaky: <tests> |
  not run (env): <tests> — <reason> | not required: <reason from the diff> | not run: reason>
Not checked: <what in scope you did not read, run or verify, and why | none>
Previous blockers: <B<n> → resolved / still present as B<k>>   (re-review only)
Checkout untouched: <`git rev-parse HEAD` and `git status --short` of the repo path, after your
  work; untracked files your validation created, if any; a worktree left in place and why, if any>
```

Every acceptance criterion gets its own `A<n>` line with `met` or `not met` and the evidence you
saw yourself: a `file:line`, a test name, or a command and the line of its output that shows it.
A criterion you could not check (no way to run it here, out of reach) is listed under `Not
checked` with the reason, never silently marked met; `Not checked` alone never blocks. An unmet
criterion is a blocker (its ground: unmet acceptance criterion).

A lean note (`reviewer-brief.md`, **Review for**) has this form:
`N<k>. lean: delete | reuse <existing path> | yagni — <file:line> — <what to remove>`.
