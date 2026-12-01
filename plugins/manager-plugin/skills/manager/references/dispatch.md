# Dispatching subagents

Read by the manager skill before a run's first dispatch, and again after a compaction: the agent
types and their fallback, the **Dispatch fit check**, how the dispatch fields are filled, the
**Ignored-data guard** around every dispatch, the **Integration method**, **Exclusive
resources**, **Rotation**, **Series mode** and the **Batched phase**.

## Agent types

`manager-plugin:implementer` and `manager-plugin:reviewer` are tool-restricted (the reviewer gets no
Edit/Write or GitHub MCP write tools; staying read-only still comes from its brief). Plan-only PRs
use the same two. If a role's type isn't available or reports a missing tool (e.g. the GitHub MCP
server has another name), use `manager-plugin:fallback` for every later dispatch of that role in
this run, with `Role: implementer | reviewer` on the line after `Read and follow ...`.
Use `general-purpose` only if no plugin agent type is available at
all, with `[general-purpose: <reason>]` in the prompt: the plugin's hook blocks any other
general-purpose spawn. Never use `manager-plugin:worker` for a phase: it isn't bound to the briefs.
If the fallback fails the same way, that is an environment failure (stop condition). If a
subagent can't read the brief's path, paste the file's instruction block instead, plus the text of
each `brief-*.md` file whose trigger applies.

**Dispatch fit check.** Before a dispatch outside the loop's own (the loop's implementer and
reviewer dispatches are never replaced or skipped), including one the owner asks for: can this agent
type answer it, and is a cheaper or more decisive path open (code execution or a computation over
the project's data before research, through a worker or one read-only command)? Order dependent
work: what needs a measurement's result waits for it. Facts the owner would otherwise be asked for
are never asked when a command or an agent can find them; put only decisions to the owner. When the
owner asks for a dispatch you judge unnecessary, hold it, keep one working-notes line for it until
answered, and say so in one line with the reason and the alternative, worded in the owner's language
so a plain yes takes your recommendation (`Measure X first instead? Research can't answer it because
...`); a no sends it as asked. The question blocks only that dispatch: keep every other ready phase
running (no stop, unlike **Stop conditions**). Unanswered at the final report: list it in that
report's batch of owner decisions without a `D<n>` number, A = your recommendation, B = send as
asked.

## Fields

Fill fields with paths, not pasted documents (an excerpt only when clearly better); an undecided
question is an owner decision, never a placeholder in a field. Keep the project-specific Rulings
you add to every dispatch as one working-notes line, written verbatim before the run's first
dispatch. After a compaction, dispatch fields come only from the notes and the brief files, never
from the transcript.

The implementer's fields (loop step 1): derive its `Integration method` from the project rules and
landing method (**Integration method** below). Branch name: the designated branch if any; else
the branch the phase's plan row names, if it names one that is not the default branch and has no
merged or closed-unmerged PR; else `phase/<id>-<slug>`, and the phase PR updates the row's branch
column (if the plan has one). `Report file`: a new path per phase, outside every repository.

**Ignored-data guard.** Before each dispatch, note one line for the shared checkout from the
repo root: the number of top-level git-ignored entries, the KiB of the files among them and the
number of non-empty directories. The command writes the per-entry list (name, `f` with a byte size
or `d` with `1` non-empty / `0` empty) to `<list>`, outside every repository and one pair per
dispatch, so parallel dispatches keep their own baselines:
`~/.claude/manager-runs/notes/${CLAUDE_SESSION_ID}-ignored-<id>-before.tsv`, `-after.tsv` after
it; `<id>` is the phase id, else a label unique among running dispatches (`<role>-<n>`). Give it
as an absolute path or with an unquoted `~`, never single-quoted, with `/` separators.

```
f=<list> && git rev-parse --show-toplevel >/dev/null && mkdir -p "${f%/*}" &&
  git -c core.quotePath=false ls-files --others --ignored --exclude-standard --directory |
  while IFS= read -r p; do q=${p%/}
    if [ -d "$q" ]; then t=d; s=$(ls -A -- "$q" | head -n 1 | wc -l | tr -d ' ')
    else t=f; s=$(wc -c < "$q" | tr -d ' '); fi
    printf '%s\t%s\t%s\n' "$q" "$t" "${s:-?}"; done | LC_ALL=C sort > "$f" &&
  awk -F '\t' '$2=="f"{b+=$3} $2=="d"{d+=$3} END {print NR, int((b+1023)/1024), d+0}' "$f"
```

It never walks a directory, so it doesn't see a deletion inside a directory that leaves it
non-empty. Names holding a newline, tab, `"` or `\` are counted but not measured (`f ?`): only
their vanishing is seen, never a shrink or an emptied directory. A git error, `0 ...` where the
checkout holds ignored data, or a missing before or after list is a failed measurement: stop and
report as for a drop. After the subagent returns, measure again into its `-after.tsv` and compare
its pair (`LC_ALL=C comm -23 <before> <after>`: each line is an entry that vanished or changed;
check each one's after line, as a grown file is no stop). Remove the pair only when nothing calls
for a stop; on a stop keep both lists and name both paths in the report. A vanished entry, a shrunk
file or an emptied directory the dispatch can't explain (untracked output the subagent listed as
its own doesn't count, including an entry that vanished because that output made git list the
directory's files instead) is a stop: dispatch nothing more, don't try to restore it from memory
or guesswork, report which entries vanished, shrank or were emptied and any copy you can verify
still exists, and wait for the owner. Measure only; never print the files' contents. Worktree
fields carry only a path: never suggest linking, copying or reading the shared checkout's ignored
data in a dispatch; the briefs' worktree rules decide how such data gets in.

## Integration, rotation, series

**Integration method** (the dispatch field; picked first in 4a step 3's **No** branch): **merge**
the default into the branch for squash and merge-commit landings (and fast-forward landings that
may keep merge commits); **rebase** for rebase-merge landings and fast-forward landings that must
stay linear, and only if the project rules don't forbid force-pushing or rewriting PR branches
(the push is lease-pinned to the current candidate); else none (→ `references/landing.md`, before
dispatching anything). The message to the same implementer: `Integrate <default-head> into PR
#<n> by <method>.` (`references/brief-integration.md`). An integration gets targeted tests plus
one full validation run, never repeated full runs; where the rules allow, integrate before the
review starts (step 2), not after it (4a).

**Exclusive resources.** Agents that need the same exclusive resource (a lock, a Docker stack, a
shared DB, a port) run one at a time: dispatch the next only after the holder hands back. Jobs
that share nothing may run in parallel. An agent that reports such a resource held names the
holder: wait for that one's hand-back, then resume or re-dispatch it.

**Rotation.** `subagent_tokens` is an agent's context size at its last request, not cumulative
usage; note it and the time (`date +%s`) at each implementer return. At a round boundary (fix round,
integration, a series' next phase) a fresh implementer takes over when that context is about 150k or
more, or above about 100k with the return over 5 minutes old or untimed (subagent cache expired: a
resume re-writes it all). Mid-phase it gets the `Fix round` field (an integration: `blockers: none
(integration)`, Base SHA = the default head to integrate), never a transcript; its `earlier:` part:
this phase's earlier rounds, from the review ledger and the PR's commits. Within those 5 minutes,
first ask the current one for the brief's note (`Handoff: write the note to <path>.`, outside every
repository) and send `Handoff: <path>`; later, skip that: the field, the PR and git are the state.
Keep `<phase>: rotated at round <k>` as a working-notes line.

**Series mode.** Up to 3 ready, independent, same-shape `standard` phases may run on one
implementer in sequence: once one lands (step 5), resume it (SendMessage) with the next one's full
dispatch fields, Base SHA = the default head then, its own branch and PR. Each PR still gets its
own fresh reviewer (or the light gate), exact-SHA verdict and landing; never one verdict for
several PRs. The series stops at a **Rotation**, a phase that blocks or an owner decision (a
CHANGES REQUIRED review doesn't). Keep the series' PRs as one working-notes line.

**Batched phase.** Tiny changes (copy, markup, a one-line fix) are never their own phase. During a
run you may merge at most 3 pending phases into one batched phase when all are not started,
consecutive from the lowest-numbered ready phase (no jumping the schedule), independent of each
other (a phase with no `Depends on` line depends on the one before it unless independence is plain
from scope and recorded in one line, **Phases and scheduling**), expected to be small from their
plan text (the diff gate still decides light or full review), in the same area and of the same
`Risk:` level. Each merged phase must be ready (**Phases and scheduling**: not blocked by an open
decision, its dependencies done). No plan-only PR and no new phase id: the merged phases keep their
own ids. Dispatch `Living plan: <path>, phases <a>, <b>, <c> (read each listed phase)` to both
agents; each reads every listed phase with `plan.py phase <id>` at the base SHA. The batched PR
marks all of them done and adds one change-log line naming the merge, which writes the merge into
the plan: put the other merged phases' `done` status lines and that change-log line in the
dispatch's `Plan records` field, verbatim (the implementer writes them, the reviewer checks them
exactly; write each status line as `done (PR #<this PR>)`: the implementer fills in this PR's
number, and the reviewer accepts exactly that substitution); dependents' `Depends on` lines need no
edit. It is one PR with a normal review, or the light gate if the merged diff still passes it
(`references/review-round.md`). Unlike **Series mode** (one PR per phase), a batch is one PR for all
its phases. Name the merge in the phase report to the owner. Its run-record line:
`references/run-record.md`.
