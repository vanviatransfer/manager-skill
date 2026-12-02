# Parallel phase

Read by either brief on a `Parallel: yes` dispatch field: this phase runs beside up to two
others, each in its own clone or worktree, and lands without touching the plan.

**Implementer.**
- Work only in the `Project` path (your own clone or worktree), never in another checkout. Touch
  only the paths the `Rulings` list for this phase; a change needed outside them → `RESULT:
  BLOCKED`, Blocker `paths outside the list: <paths>`.
- Leave the living plan untouched: no status line, no change-log line, no plan record
  (`Plan records` is `none`). Put the phase's plan-row text (its status line as `done (PR #<n>)`
  and any change-log line you would have written) under `Changes` in the report; the
  orchestrator lands it in a plan-only PR after the phase lands. Generated code-map pages still
  ride your PR (step 5's `<code map> build`).
- An `Integrate ... by merge` message (any other method: `brief-integration.md` alone): exactly
  one merge commit on top of the reviewed head, nothing after it: `git merge --no-ff --no-commit
  <default-head>`; with a `Code map` command, then run `<code map> build` and stage its pages (a
  conflict only in those pages is resolved that way); a conflict elsewhere → resolve it within
  scope as `brief-integration.md` says; then `git commit` and push. Report `conflicts: none |
  code-map pages only | <files>` under `Changes`, and with a `Code map` command run `<code map>
  check` at the new head and list it under `Validation`. One exception: when the full validation
  on the integrated tree fails, fix it in commits after the merge (in scope, listed under
  `Changes`); they forfeit the clean integration, so the candidate gets a fresh review.

**Reviewer.** The PR leaves the living plan untouched: any plan edit is an out-of-scope blocker,
and a missing `done` status line is neither a blocker nor a note. A change outside the paths the
`Rulings` list for this phase is an out-of-scope blocker.
