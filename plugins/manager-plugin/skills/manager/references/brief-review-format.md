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
Acceptance: <criterion → met / not met>
Validation: <command → pass/fail (exit code) at the candidate | fail, known flaky: <tests> |
  not run (env): <tests> — <reason> | not required: <reason from the diff> | not run: reason>
Not checked: <what in scope you did not read, run or verify, and why | none>
Previous blockers: <B<n> → resolved / still present as B<k>>   (re-review only)
Checkout untouched: <`git rev-parse HEAD` and `git status --short` of the repo path, after your
  work; untracked files your validation created, if any; a worktree left in place and why, if any>
```
