---
name: plugin-pipeline
description: Runs this repository's change loop (consult -> worker -> exact-SHA review -> merge ->
  audits) after a manager change idea, a retro or a research report. Use when the owner says
  "pipeline" or "pipeline'ı çalıştır". Not for use inside a manager run.
---

# Plugin pipeline

The recurring development loop of this repository. It refers to plugin files by path; read them
there instead of copying their text here.

## When, and when not

- Use it after a manager change idea from the owner, a `/manager-retro` output or a research
  report, when the owner asks for the pipeline.
- This is not a manager run. The "no extra advisors" rule of
  `plugins/manager-plugin/skills/manager/SKILL.md` (**Subagents**) applies to manager runs, not
  here: consults and audits are part of this loop.
- Talk to the owner in Turkish; write every file (briefs, notes, PR text, code) in English.

## Roles

- `manager-plugin:worker`: edits, commits, pushes and opens the PR.
- `manager-plugin:reviewer`: read-only; reviews at an exact SHA and runs the prompt-audit.
- `manager-plugin:researcher`: read-only research; answers every consult, checking external
  facts (Claude Code behaviour, docs, APIs) on the web.

Briefs are files outside the repo, passed by path. The orchestrator stays thin: agents return
verdict lines, the details stay in their files.

## Authority

- Owner decisions come only from the owner in this conversation (see **Ground rules**,
  **Authority** in `plugins/manager-plugin/skills/manager/SKILL.md`).
- A pre-authorised loop covers only the items, version(s) and caps the owner named. Record the
  authorisation verbatim in private notes outside the repo (for example
  `~/.claude/manager-runs/notes/pipeline-<session id>.md`, never `<session id>.md`, a manager
  run's notes file), never in the repo. If the notes are lost, ask again.
- Always owner-gated: starting a pipeline and its scope (unless pre-authorised); design changes a
  consult raises beyond the authorised scope; more than 3 new items per release; every paid eval
  and its cap; anything the owner reserved.

## Stage 1: Consult (independence first)

1. Save the original inputs outside the repo: retro or research outputs as produced, the owner's
   idea as stated. Never substitute the orchestrator's summary.
2. Before dispatch, write the orchestrator's own view to the private notes (the "sealed view").
3. Dispatch a fresh researcher with `consult-template.md` (next to this file): question, input
   paths, origin/main SHA, rules files. The template has no slot for the orchestrator's view.
4. Every consult ends with a mandatory `Strongest objection:` line ("none found" plus why, if
   none).

## Stage 2: Reconcile

- After the verdict, send the sealed view to the same researcher: compare, and change the verdict
  only with evidence. The orchestrator's view is weighed, not dropped.
- If that researcher cannot be resumed, give a fresh researcher the consult's output and the sealed
  view, under the same rule: change the verdict only with evidence.
- Material disagreement left: park it for the owner, or run one tie-break consult that gets only
  the disputed question and neither earlier opinion.

## Stage 3: Build

- One worker PR at a time, on the session's work branch. The brief states the hard rules:
  privacy, word ceilings, stdlib only, tests, validators.
- A plugin change bumps the plugin version once per PR (one PR open at a time, so versions do not
  conflict).
- A fresh reviewer per round, at the exact head SHA, never shown the worker's report, the PR
  description's claims or earlier reviews (as in step **3. Independent review** of
  `plugins/manager-plugin/skills/manager/SKILL.md`).
- Fix rounds go back to the same worker. Brakes: at most 3 fix rounds. After the 2nd failed fix
  round, before the 3rd, run
  `plugins/manager-plugin/skills/manager/references/approach-check.md`. The 3rd round is the last:
  blockers left after it, stop and report. The manager's same-blockers brake (**Brakes** in the
  manager SKILL.md) also applies as written there.

## Stage 4: New items

- A finding outside the consulted scope gets one fresh consult (Stage 1 rules). If the fresh consult
  confirms it, it joins the SAME release, not the TODO list.
- Depth 1: findings of that consult are listed for the owner, not consulted again.

## Stage 5: Land

Only if authorised.

1. Squash merge pinned to the reviewed SHA:
   `gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge -f merge_method=squash -f sha=<head>`.
2. Verify `git diff --quiet <head> <merge-commit>`, where `<merge-commit>` is the `sha` the
   merge call returns (fetch it first).
3. Reset the work branch to origin/main and push it with `--force-with-lease`.

## Stage 6: Paid eval (optional)

- Only with the owner's cap, asked per run.
- Reviewer calibration: `plugins/manager-plugin/evals/reviewer-calibration/run.py`, before and
  after on the same cases, with `--max-cost-usd`, from a worktree under `$HOME`. In a cloud
  container it needs `bubblewrap` and `socat`.
- Results go to a Stage 1 consult before any follow-up release.

## Stage 7: Audits

Triggers:
- a change to the manager SKILL.md, the agents, the hooks or a reviewer or implementer brief;
- about 300 or more changed prose lines since the last prompt-audit;
- before a series of releases is declared done.

Audits:
- `claude plugin details`, `/skill-doctor`, and `/doctor` on a `git archive` copy of the plugin
  loaded with `--plugin-dir`;
- a prompt-audit: a reviewer text audit of the plugin prose changed since the last-audit SHA
  (`git diff <sha>..`).

Findings go to Stage 1.

## Records

- PR body: the consult verdict lines, the reviewed SHA, the last-audit SHA.
- Private notes (outside the repo): run state, sealed views, owner quotes.
- Nothing private in the repo.

## Stop and report

Stop and report to the owner when:
- a cap or a brake trips;
- consults stay in material disagreement;
- the environment is still broken after one repair;
- owner approval is needed and was not pre-authorised.
