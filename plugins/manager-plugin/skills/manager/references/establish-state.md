# Establishing state

Read by the manager skill at step 0, at the start of every run (a new session included) and again
after a compaction: the detail of its items 1, 3 and 5, the run-start context check, the state
lines, the context hook and the **Run marker** files. Item 3's rules-files list is read again when
loop step 1 or step 2 lists the rules files again.

## Item 1: the plugin copy and the retro switch

One Bash call with these three lines (they only read), at every run start and again after a
compaction; the skill's item 1 names the first, the retro switch:

```
sh "${CLAUDE_SKILL_DIR}/scripts/retro.sh"
grep '"version"' "${CLAUDE_SKILL_DIR}/../../.claude-plugin/plugin.json"
ls "${CLAUDE_SKILL_DIR}/references"
```

- The first output line is the retro switch: `on` or `off`, then in brackets what decided it.
  Note that line for the final report. `on` → this run keeps a run record (**Run record**);
  anything else, an error or no output included → no run record and no `usage.py`.
- Note the plugin version (the `version` line, if the file resolves) for the final report, as a
  working-notes line `Plugin version: <v>`. When item 1 runs again in the run (after a compaction)
  and the version differs, the loaded plugin changed during the run: append ` → <new>` to that
  line (`Plugin version: <old> → <new>`, then ` → <newer>`), never rewriting earlier values, and
  give that line in the final report.
- The listing must hold both brief files, the fourteen `brief-*.md` files and
  `github-backends.md`: a missing one means an incomplete plugin copy (environment failure:
  report it). A listing that fails as a whole (a sandboxed shell that can't read the plugin's
  folder) settles nothing: look for those files with Glob instead.

## Run start: the context check

At the start of a run only, after item 1 and before item 6 (the model-strategy gate) and any
dispatch; never after a compaction or on resume of the same run. One Bash call:

```
<python> "${CLAUDE_SKILL_DIR}/scripts/context_watch.py" --start <session id>
```

`<python>`: the first of `python3`, `python`, `py -3` whose `--version` exits 0 and prints
`Python 3.8` or later (`code-map-check.md`'s rule); `<session id>`: this session's id as SKILL.md
gives it (**Run marker** paragraph), written in literally. That id empty or still in `${...}`
form → the session has no id: skip the check and write no marker or notes file; state the notes
lines once instead (**Run marker**, "Can't be written"), among them `Start context: none (no
session id); owner: not told`. With no id the ignored-data lists take the run id (`dispatch.md`),
the run skips the `usage` lines (`record_row.py` without `--session`, no `usage.py`), and the final
report says the session id was missing; the gate's message (no gate asked → the first message to
the owner or before the first dispatch, whichever comes first) also says so once, in one line, a
statement and not a question: no run marker, notes file, compaction or context hooks this run.
After a compaction such a run rebuilds its notes lines from the plan (its `Model strategy:` run line
as `model-strategy.md` takes it), the PR bodies, the ledger comments and the compaction summary (its
`Owner standing:` and Rulings lines verbatim; a line marked (paraphrased) or only paraphrased is
not the owner's words: recover it with the `recall.py` command the session-start line gives after
a compaction (none given → ask again)), states the rebuilt lines once, and asks the owner
again only for answers none of them holds; none of them holds the run id → the gate again
(`model-strategy.md`), a new run id, said in one line. Otherwise it prints `start context | first
<n> | latest <n> | growth <n> | over|under 40000`: the input tokens of this session's first request
(its own floor: system prompt, tools, skills), of its latest, and the growth between them; the
threshold is the script's `GROWTH` constant, 40,000 tokens. `over` → tell the owner once, in their
language, in the gate's message (no gate asked → in the first message to the owner or before the
first dispatch, whichever comes first): one line, a statement, never a question, no stop and no file
of its own: the numbers; the reason in one clause: every orchestrator request re-reads the whole
context; the run continues here, or they may start it in a fresh session (giving the same request
there) or later interrupt (Esc), run `/compact` and say "continue". `under` → say nothing and
continue. No output, or an error → say nothing and continue (it fails open); the notes line is
`Start context: none (<reason>); owner: not told`. Working-notes line, written with the others at
the gate: `Start context: first <n>, latest <n>, growth <n>; owner: <told | not told>`, `told` for
`over`. The owner moves to a fresh session → the run starts again there.

## State lines

Two working-notes lines, written at the gate and kept current like the others: `Next: <the exact
next action> until <its completion condition>`, and `Dead ends: <approach: why rejected (PR #<n>
or comment link)>; …`, one clause each for the approaches tried and rejected this run (`none`
until one is). A `Run <id>: research: <ids>; owner: "<words>" | plan` line
(`references/research-step.md`) is kept like them: after a compaction it says which phases have
the research step; for a phase whose research is in flight, re-read research-step.md for that
phase; the step reached is the last of v1 / critique / v2 that exists at its path; a lost
researcher id → step 3's fresh-researcher path.

## Context hook

The plugin's context hook may add a line to your context: it is over the run's budget (the input
tokens of its first dispatch since the last compaction + 100,000; `MANAGER_CONTEXT_BUDGET` sets an
absolute one). Never stop or wait for it, and never act on it mid-phase. At the next phase
boundary (after a landing or when a phase blocks, before the next dispatch), first bring the notes
file current, `Next:` included, then write one line to the owner, in their language, and go on
with the next dispatch: the context size; the reason in one clause (every orchestrator request
re-reads the whole context); and that they may at any time interrupt (Esc), run `/compact`, then
say "continue" (or its equivalent in their language) to resume from the notes, best when the next
agent returns, since an interrupt stops the one just dispatched. Once per crossing:
no new line until the hook's next one. Already at a stop (a decision batch, the final report) →
put the same line there instead of a separate one. Either way it is a statement, never a question
or a `D<n>` item, and it writes no file but the notes file; never end a turn for it. Resumed after
such an interrupt and `/compact`: as after any compaction (step 0), the notes file and the brief
files are the state; subagents the interrupt did not stop keep running and their results still
arrive, so check which are alive before relaunching anything (`no-report.md`, its interrupted-turn
check).

## Item 3: the project rules and the plan

The rules are every rules file the repository has: `CLAUDE.md`, `AGENTS.md`, `.claude/CLAUDE.md`,
`.claude/rules/*.md` and the files they import with `@path`. Keep their paths as one working-notes
line: it is the `Project rules` field of every dispatch, both roles (`none` when there is no such
file). The plugin's agents set `omitClaudeMd`, which drops the whole instruction block, so a
subagent knows only the rules files that field lists.

The field lists the rules files as on that dispatch's Base SHA, so the line is taken again
whenever the base moves: a landing may add, remove or rename a rules file. Loop step 1 lists them
as on the phase's base SHA when the default head has moved since the line was taken, and step 2
as on the new base after an integration; replace the working-notes line with the result. The
files a commit has (then the files those import with `@path`):

```
git ls-tree -r --name-only <base-sha> -- CLAUDE.md AGENTS.md .claude/CLAUDE.md .claude/rules
```

Ask once if the plan's location isn't obvious. Of the plan, read the headings and every phase's
`Status`, `Depends on` and `Risk` lines:

```
git show origin/<default>:<plan-path> | grep -nE '^(#|(Status|Depends on|Risk):)'
```

and only these parts: binding decisions, open and decided owner decisions, the model-strategy
record, the fix-round limit. No phase's section is read here: a phase's section is read when the
phase is scheduled (loop step 1), as on its base SHA. Read the rest only when a decision needs it.

## Item 5: in-flight work

- open PR → that phase resumes at loop step 2, checking the Git/PR facts only (there is no
  report, and its Plan records are unknown: send the reviewer `unknown (resumed)`), with base
  SHA = `git merge-base origin/<default> <headRefOid>`; first read the PR's review-ledger
  comments (`gh pr view <n> --json comments`; MCP: `pull_request_read` `method: get_comments`):
  the fix-round and integration counts (**Brakes**) and any `blocked` entry come from them, the
  rounds of earlier sessions included, never from memory or from the commits; then a fresh
  review; a ledger PASS is never a reason to skip it, and a ledger `blocked` entry keeps the
  phase parked unless the decision behind it is now decided; loop step 1 is skipped, so first
  read the phase's section as on that base SHA (the `plan.py` command in the implementer brief's
  step 1, or its `awk`): step 2's scope check needs it;
- a remote `phase/*` branch, a branch a plan row names or the designated branch with no open
  PR: look up closed PRs for it
  (`gh pr list --state closed --head <branch> --json number,headRefOid,mergedAt`). Head =
  a merged PR's head → landed work, at most a designated branch still to reconcile (loop step
  5). Head = a PR closed unmerged → abandoned: report it, don't resume it (a new attempt at that
  phase uses `phase/<id>-<slug>`, with a new slug if that was the abandoned branch, and its PR
  updates the plan row's branch column if it has one, as `dispatch.md` says; on a designated
  branch, report it). Otherwise, if it has
  changes against the default (`git diff --stat origin/<default>...origin/<branch>`), that
  phase resumes from the branch (the implementer opens the PR), not from scratch;
- work on a designated branch from an earlier session that this session can't push to →
  report it; don't resume or duplicate it;
- PRs merged but the phase not marked done → mark it done in the next PR;
- an open plan-only PR (`phase/plan-*`) → resume it like a phase if its Plan change is still
  needed; otherwise report it rather than open a duplicate;
- an open setup PR (`setup/code-map*`, or `Setup: code map` work on the designated branch) →
  resume it like a plan-only PR if step 6 still needs it; else report it, untouched (on a
  designated branch it occupies the branch: stop, as **Sequential phases** says);
- an open PR that matches no phase → say so; don't touch it;
- an open light range (`references/review-round.md`): read the ledger comments of the PRs merged
  since the last full review; a `PASS (light check)` or `PASS (clean integration)` ledger line
  with no reviewer verdict after it means the range is open (the review before a clean integration
  did not land its PR). Base = its `Light check: ...; light range base <sha>` line; end = the
  default head just after the last such PR landed. Restore the `Light range: <base>..<end> (PRs
  #a, #b)` working-notes line. Only a reviewer verdict whose validation ran closes the range: a
  full review that landed a PR, or an audit line without `(validation not run)`. The scan walks
  the merged PRs newest first and skips those without a `review-ledger` line (a PR merged by hand
  or by a bot is never a stop). It stops at the first PR whose ledger holds a closing verdict (a
  landing review or a run-end audit line whose validation ran), or after the 50 most recent
  merged PRs (a fixed bound). Reaching the bound without a closing verdict, say in the final
  report that the light-range check stopped at the bound. Within one session the working-notes
  `Light range:` line wins over the scan.

## Run marker

Once the strategy is settled (step 0 item 6), write the run id to this session's marker file,
`~/.claude/manager-runs/active/${CLAUDE_SESSION_ID}`, only once (`[ -e <file> ] || echo <id> >
<file>`; `mkdir -p` its folder; outside every repository; can't be written → go on without it). Keep
your working-notes lines in `~/.claude/manager-runs/notes/${CLAUDE_SESSION_ID}.md`, written then
(`mkdir -p`; a new run starts it fresh, carrying its `Owner standing:` lines over verbatim; a
compaction keeps it); edit only the line that changed, never print the block. Can't be written →
state each line once, when set or changed. The hooks read both. A session the owner started with a
`/session-handoff` file writes that file's `Owner standing:`, model-strategy and `Merge approval`
lines into its notes at once. `${CLAUDE_SESSION_ID}` in these paths is the literal id: the one
SKILL.md gave at load (**Run marker** paragraph); after a compaction, the file name in the
`~/.claude/manager-runs/active/<id>` path the compaction hook prints; neither available → invoke
the manager skill again for the substituted id, once per compaction (a run already known to have
no id skips it); this is the same run (no context check, no new run id); still empty or still in
`${...}` form → the session has no id: the no-id rules of **Run start: the context check**
apply. Never a shell variable.

**Standing owner instructions.** Every standing instruction the owner gives in chat (e.g. "don't
dispatch without asking me") is a working-notes line of its own, written at once with the owner's
words verbatim, one line each: `Owner standing: "<words>"`. The compaction hook brings the notes
back verbatim, so the instruction outlives the summary; one given before the notes file exists is
written there when it is started.
