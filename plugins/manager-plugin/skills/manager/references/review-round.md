# Review round

Read by the manager skill at loop step 3, before every reviewer dispatch, and before a
review-ledger line posted elsewhere (an integration round, a phase with a PR that blocks, the
run-end audit): the light gate, the pre-dispatch checkout, the reviewer's extra fields, verdict
checks, the brake, two retries, the ledger, the notes, the run-end audit.

## Light check

**Light gate.** A phase may land on your light check instead of a reviewer only when all hold:
- small change: added + deleted lines in `git diff --numstat <base>..<head>` <= 20, no `-` row
  (`<base>`: the base SHA; `<head>`: the candidate; a `-` row is a binary file, never small);
- light files only: every changed file is a light file (`.md .txt .html .htm .css .scss .po .pot`,
  or `.json .yml .yaml` under a path segment named `locale`, `locales`, `i18n`, `lang` or
  `translations`; never code, config, migrations, tests or lockfiles), the list
  `agents/worker.md` keeps; `CLAUDE.md`, `AGENTS.md` and anything under `.claude/` are never
  light files;
- no test file deleted;
- full validation green at the candidate SHA: the implementer's reported `Validation`, plus green
  CI check-runs on that SHA when the project has CI (read once, never waited for). Without CI the
  implementer's `Validation` is the only evidence at landing; the next full review or the run-end
  audit verifies independently;
- the dispatch's `Plan change` and `Setup` were `none`, and its `Plan records` `none` or only a
  batched phase's own `done` status and merge change-log lines (`references/dispatch.md`): a
  plan-only or setup PR, or one carrying an owner record, never takes the light gate;
- the diff's living-plan edits are only this phase's status line and the `Plan records` lines (a
  `Parallel: yes` phase: none at all; any other plan edit, e.g. a later phase's scope or acceptance
  → a normal review);
- the phase had no earlier review round (no ledger line for it except `INTEGRATE`): a phase that
  had a review, a "no review" round or a `not run` round always gets a fresh reviewer;
- the phase is `Risk: standard`; a plan-only diff (nothing shipped) changes neither this rule
  nor the plan-only one above (`scripts/record_row.py` notes, and `scripts/record_check.py`'s
  `light-risk` flags, a light row of another risk).

Any miss, or any doubt → a normal review. You read the diff and the validation result yourself.
**Owner-ordered light checks.** When the owner orders light checks for a set of phases or by a
rule, keep a working-notes line `Light checks: <scope>; owner: "<words>"`; it applies to that
scope only, as the owner worded it, never extended by you. A light check outside
that line and outside the light gate is an owner question, never your judgment call.
A phase that passes: first post its ledger line (below) on its PR, with one more line in the
same comment: `Light check: validation <implementer | implementer + CI>; light range base <sha>`
(it needs only the base); then land it as in 4a, pinned to the candidate SHA (it stands for the
reviewed SHA). If that landing fails, the line on the unmerged PR is harmless: the open-range scan
(`references/establish-state.md`) reads merged PRs only. Its run-record line:
`references/run-record.md`.

**Light range.** Base = the default head just before the first light-checked PR since the last
full review landed (carried forward to each later light check's comment); end = the default head
just after the last one landed (you know both at landing, `--match-head-commit`). Keep `Light
range: <base>..<end> (PRs #a, #b)` as one working-notes line. Every reviewer dispatch until a
full review clears it carries `Light-checked since last full review: <base>..<end> (PRs #a, #b)`
(`none` when there is no range), and reads `brief-light-range.md`. In a manager run, the
plugin's subagent hook refuses a reviewer dispatch that names `reviewer-brief.md` without that
field. A reviewer's verdict you accept, its validation run, clears the range. A real defect it notes
in the range (`light range:` note) becomes a fix phase, not a fix round of this PR. A required
command that fails only by a change in the range (`fail, light range: <tests>`) counts so only when
the same test also fails at `<end>` and the reviewer says so with that evidence: then it does not
count against the current diff, and becomes a fix phase too. Otherwise it counts against the current
diff.

## Before dispatch

The shared checkout should be on the candidate with a clean tree (`git rev-parse HEAD` =
candidate, `git status --short` empty), so the reviewer can validate there. If it isn't:
1. a live implementer → ask it once to leave the checkout so; still not so → 2 or 3;
2. no implementer (resumed PR, can't be resumed) or step 1 failed, and the tree is clean →
   `git switch --detach <candidate>` yourself, only if the project rules allow switching the
   shared checkout;
3. otherwise (dirty tree — never discard anyone's changes — or the move is forbidden) → give the
   reviewer a worktree if the project allows one; else don't dispatch: block that landing and
   record why as an unresolved risk.

Note both values (`git rev-parse HEAD`, `git status --short --untracked-files=no`). The reviewer's
dispatch fields also carry: a worktree location only if the project allows worktrees; the rulings
and plan records the implementer got; `Validation env`.

**Validation env.** Before the dispatch, settle whether each environment-gated required command
(a DB, Docker, a service, credentials) can run here (e.g. `docker info`, the implementer's
`Validation` line) and put the answer in that field, so the review runs everything in one pass,
never a second round for availability found late.

## The verdict

The return is the reviewer brief's short one: verdict, SHAs, blocker titles, validation, `Not
checked`, `Checkout untouched` and the `Review file` path (a full review instead: its write failed;
check that one the same way, and a fix round gets its blockers verbatim). From the file read only
what a decision needs: the notes to carry forward, the blockers for an approach check or a blocker
class.

- `Validation`: a `when:` command reported `not required` with a reason from the diff counts as
  satisfied.
- `Checkout untouched`: New untracked files are acceptable only if the reviewer listed them as
  created by its validation (it deletes them); remove any still present, each by its listed path,
  never recursively through a link. A worktree it reports left in place goes into the final
  report's unresolved risks; don't remove it yourself.

**Same blockers twice** (the brake) holds when a re-review's `Previous blockers` are all `still
present as B<k>` and cover all its blockers (ledger: `same`); untagged → compare titles.

`Not checked` never blocks by itself; anything listed there goes into the final report's unresolved
risks.

Clean-tree route only: if the reviewer reports tracked files changed by its validation, the result
is invalid (`not run`). Restore them from the repo root with `git restore --staged --worktree :/`,
then retry the validation once, in a worktree if the project allows one, else block as below.
Never restore or remove anything on a tree that was dirty before the review.

**Validation `not run`**: fix the cause (usually the checkout state), redo the pre-dispatch
check, note both values again, and resume the **same** reviewer (SendMessage) with the candidate
unchanged, to run only the missing validation and re-report the full verdict, only while it is
small and warm by **Rotation**'s thresholds (`references/dispatch.md`; the resume nudge reads
its context size and return time from the transcript). Larger or colder, or if it can't be resumed,
dispatch a new reviewer (previous blockers by title, as in 4b). If the validation still can't run,
block that landing and
record it as an unresolved risk.

**No review**: redo the pre-dispatch check and dispatch one new reviewer; if that also fails, an
environment failure for this phase: move on to independent work.

## The ledger and the notes

The **review-ledger** PR comment: `review-ledger <run-id> round <k>: <verdict | INTEGRATE> at
<sha>; blockers: <B<n> titles | none>[; same]`; `<k>` counts every `round` line; an integration
round posts `INTEGRATE` at the candidate it integrates. When a phase with a PR blocks (owner
decision, tripped brake), add one ledger line `review-ledger <run-id> blocked: <Dn | reason>`,
before its run-record row (`references/run-record.md`).
A light check posts `review-ledger <run-id> round <k>: PASS (light check) at <candidate sha>;
blockers: none`, `<k>` counted the same way (normally 1; never `round 0`). A clean integration
(`references/dispatch.md`) posts `PASS (clean integration) at <new>; reviewed <reviewed>;
blockers: none` after its `INTEGRATE` line, with the same `Light check: ...; light range base
<sha>` line, and its landing joins the **Light range** like a light-checked PR's.

Non-blocking notes, except `pre-existing:` ones (**Fix phase** below), go to the next relevant
phase's brief (lean notes only to a phase whose scope covers that file) or the plan's notes; never
a fix round of their own.

## Run-end audit

A run that ends with light-checked changes and no full review after them (a light range is still
open) dispatches one fresh reviewer before the final report: an audit, not a landing review. Its
dispatch fields are the reviewer brief's, with:
- `PR: #<the last light-checked PR>, head branch <default>` (no `gh pr diff` fallback: it would
  show only that PR);
- `Base SHA: <the range's base>   Candidate SHA: <the default head>`;
- `Living plan: <path>, phase run-end audit (phases <a>, <b>)`, the light phases by their own plan
  ids (a batched phase: each merged id, never the run record's `<a>+<b>+<c>`);
- `Light-checked since last full review: <base>..<end> (PRs #a, #b)`, so it reads
  `brief-light-range.md`; the other fields as for any review (Rulings and Plan records `none`).

Check its verdict as in step 3. It lands nothing and gives those PRs no verdict of their own
(each landed through its own gate). Its ledger line goes on the last light-checked PR, the next
`<k>` there: `review-ledger <run-id> round <k>: <verdict> at <default head sha>; blockers: <B<n>
titles | none>`, with one more line in the same comment, right after that round line (the order
`scripts/record_row.py` relies on): `Run-end audit of <base>..<end> (PRs #a, #b; phases <a>, <b>);
lands nothing.` (the phases as in `Living plan`; `scripts/record_check.py` checks them at run
close).
A real defect it finds becomes a fix phase with its own PR and review. Run record:
its `usage` line only (`references/run-record.md`).

**Unrun audit.** An audit whose validation stays `not run` posts its verdict as `<verdict>
(validation not run)` (e.g. `PASS (validation not run)`), never a plain `PASS`. It does not close
the range: keep the `Light range:` working-notes line; the next full review's dispatch carries it,
or, at the next run end, a new audit.

**Fix phase.** A fix phase from a light-range note, a `pre-existing:` note (defects a phase review
found already at its base) or an audit blocker is yours to add: put it in the living plan through
`references/plan-only-pr.md` (a plan-only PR whose `Plan change` is the new phase), then run it like
any phase. A note whose defects an open fix phase of the plan already covers adds none; one it
covers only in part adds a fix phase for its other defects. If the run cannot go on to it, the final
report names it to the owner as an open fix phase. How it reports an unrun audit and its range:
`references/final-report.md`.
