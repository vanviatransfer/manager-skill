# Run record

Read by the manager skill before the run record's first write in a run, and again after a
compaction, only while the retro switch is on.

**Retro switch.** The run record is opt-in: the owner turns it on once with
`/manager-plugin:manager-retro on` (and off with `off`), which writes a flag file,
`manager-plugin/retro` in the Claude config folder (`$CLAUDE_CONFIG_DIR`, else `~/.claude`),
user-level and outside every repository; `MANAGER_RETRO=on` or `off` in the environment overrides
the file (a cloud environment, where the file doesn't persist). The default is off.
`sh "${CLAUDE_SKILL_DIR}/scripts/retro.sh"` (step 0, so after a compaction too; it only reads)
prints `on` or `off` and what decided it. Only `on` starts or continues a record. Anything else,
an error or no output included → write no run record and run no `usage.py` in this run. Never turn
the switch on or off yourself, and never delete or change a record an earlier run wrote, whatever
the switch says.

So that runs can be compared and the skill improved from evidence (`manager-retro` skill), keep a
compact record of each run in the owner's home directory, shared by all projects on this machine and
outside every repository: `~/.claude/manager-runs/<YYYY-MM-DD>-<repo>-<run-id>.md`, where `<repo>`
is the bare repository name (no owner, no slash). Write it through Bash (`mkdir -p
~/.claude/manager-runs` once, then append with `>>`), which resolves `~` on every platform. Never
spend a tool call on it alone: put the write at the front of the next Bash command you run anyway,
separated by `;` (`printf '%s\n' '<line>' >> <file>; <your command>`, with no `'` inside the line),
so that command's exit status stays its own; an error from the append is not that command's failure
(then follow the skip rule). Only the final `summary:` line may need a call of its own. If it can't
be written, skip the record and say so in the final report; in a cloud session it may not outlive
the session. After a compaction, find the file by this run's id. Append one line per phase outcome
(landed or blocked) with the next Bash command after it, so an interrupted run still leaves its
data, and never repeat a phase-and-outcome already listed (a phase blocked and later landed gets
both lines). Write a phase line in the same turn as its ledger comment, through
`<python> "${CLAUDE_SKILL_DIR}/scripts/record_row.py" <file> <phase> --outcome <landed | blocked>
--ledger <file of the phase PR's comment bodies> --header '<header line>'` (the code-map skill's
`<python>`; none → `printf` as above) plus `--session <session id>` (the literal id; Usage
lines, below), `--impl-agent <id>[=<model>]` once per implementer of the phase and
`--review-agent <id>[=<model>]` once per review round (ids as the Agent tool returned them;
`=<model>` as for `usage.py`), `--research-agent` and `--critic-agent` (same form) once per
researcher and critic of its research step (`references/research-step.md`; the critic's `usage`
role is written `critic`), and `--risk`, `--models <impl>/<rev>`, `--blockers`, `--skipped`
and `--fallback` for what the ledger lacks. Without ids it refuses, unless `--no-agents <why>`
(an id lost to a compaction). It writes those agents' `usage` lines and the row in one append, and
takes each context from `context at return`: never typed, never summed across rounds, never a size
from before a compaction (a typed `--impl-context` or `--review-context` is replaced, with one
`context from usage:` note; it stays only for an agent without a figure; a reviewer resumed
for a later round, named once per round, gets its figure in its last round only, the earlier
rounds keep their typed part or `unknown`; a measured figure is never dropped). After a
light-checked or clean-integration row it also writes the open light range (its phases) that the
next reviewer dispatch carries. It takes `rounds`
and `verdicts` from this run's ledger lines (not the run-end audit's: a round line holding `Run-end
audit of`, or followed by a line starting with it), refuses (exit 1, writes
nothing) a row `scripts/record_check.py` would flag, and appends atomically. It first skips a
phase-and-outcome already listed, whatever its other fields (a row's outcome: `blocked` when its
verdicts end with `blocked`, else landed; a batched `<a>+<b>` row lists `a` and `b`), so a row
written by `printf` is not repeated (`record_check.py` flags a repeat: `duplicate-row`). Exit 2:
a usage error; exit 3: a file error or a held lock.
For a blocked phase, post its `blocked:` ledger comment first, then run the helper. A
plan-only PR's line has phase id `plan-<PR number>`. A blocked phase's verdicts end with `blocked`
(`CHANGES REQUIRED, CHANGES REQUIRED, blocked`). Append a `summary:` line when the run stops,
and a new one after any phase line written after it: the last `summary:` line is the current one.
Tag each reported blocker with a generic class (below), from its title (its review file
only when the title does not settle it). Format:

```
# <repo> <run-id> · plugin <version> · model strategy: <strategy>
phase | risk | model impl/rev | rounds | impl context | review context per round | verdicts | blocker classes | skipped (when:) | fallback
usage | agent | role | model | requests | input | cache read | cache write 5m | cache write 1h | output | context at return | warm resumes | cold resumes | seconds | large results | bash 12k-30k | compactions
<one line per phase; contexts from `usage.py` through `record_row.py`, else unknown>
<`usage` lines, as `scripts/usage.py` prints them (Usage lines, below)>
summary: phases landed <n>, blocked <n>; context impl <n> (+<k> unknown) | unknown, review <n> (+<k> unknown) | unknown; compactions <n>; owner questions <n>
```

`context at return` (the figure `subagent_tokens` reports) is an agent's context size at its
last request, not cumulative usage. `impl context` is the implementer's at its last return in the
phase (after a rotation, each implementer's, joined by `+`); `review context per round` is each
round's reviewer's. Numbers are
integers (`193000`, not `193k`) or `unknown` (never `?`); `rounds` counts the phase's reviews;
verdicts in full (`PASS WITH NOTES`). A phase landed on a light check (`references/review-round.md`)
gets rounds `0`, verdicts `PASS (light check)`, review context `0` and model rev `none`
(`<impl>/none`). A phase landed on a clean integration (`references/dispatch.md`) keeps its
reviews in `rounds` (the clean integration adds none) and gets `PASS (clean integration)` after its
reviewers' verdicts (`PASS, PASS (clean integration)`); its review context lists only those
reviews. A batched phase (`references/dispatch.md`) gets one line with id `<a>+<b>+<c>`,
counted as 1 in `phases landed`. The run-end audit gets a `usage` line only: no phase line and no
free-text row.

In the `summary:` line, each context total is the sum of the known values in this file's phase
lines (for review, every round's value, plus the run-end audit's `context at return` from its
`usage` line), followed by the count of unknown ones (`context impl
1840000 (+3 unknown)`); write `unknown` only when no value is known. A later line for a phase
already listed (blocked, then landed) records only what came since its earlier line (new agents'
values; for an implementer resumed across both, its growth), so
nothing is counted twice. The file holds only the header, the two column lines, phase lines,
`usage` lines, `version | <v>` lines and `summary:` lines: no free-text notes. Rows after a
`version` line ran on that plugin version; `record_row.py` writes it (with a note), never by
hand; a `printf` row gets none, so it counts under the version above it. Progress, open work
and decisions go in the living plan and the review ledger, not here.

Blocker classes are short generic kebab-case tags, no spaces (`locking`, `pii`, `validation-gap`,
`plan-record`), never names of products, vendors, customers or code. Apart from the repository name
and the model strategy in the header, record numbers and tags only: no secrets, code, file contents
or the owner's words.

At run close, `references/final-report.md` reconciles the ledger with this file (every landed or
blocked phase PR's row, through `record_row.py`) and checks the format with
`scripts/record_check.py`.

## Usage lines

A script reads this session's transcripts (writing nothing) and prints one `usage` line per agent,
in the `usage` columns above: `<python> "${CLAUDE_SKILL_DIR}/scripts/usage.py" <session id>
<agent>[=<model>]... >> <file>`. For a phase, `record_row.py` runs it in-process (`--session`)
and writes the lines with the row. `<python>` is the Python as the code-map skill's rule picks it
(none → no `usage` lines; say so in the final report); `<session id>` is this session's id as
SKILL.md gives it (**Run marker** paragraph), written in literally; an `<agent>` is an agent id
as the Agent tool returned it, or `orchestrator` for you; `=<model>` (subagents only): the
strategy's model.

- With a phase's line: that phase's agents (every implementer, every round's reviewer and its
  research step's agents),
  written by `record_row.py`, so an interrupted run still leaves them. The run-end audit's
  reviewer (no phase line): in front of the next Bash command after it returns.
  `usage.py` writes that line.
- Before each `summary:` line, in the same Bash call and before the marker is removed:
  `orchestrator --since <the **Run marker** file>`. Its line then counts the run, from the
  moment that file was written (never write it twice), not the session before it. No marker
  file → no `orchestrator` line; say so in the final report.
- An id you no longer hold (a compaction): leave it out. Always name the agents: with none, the
  script prints every subagent of the session, another run's and other work's included.

A later line for the same agent replaces its earlier one (an implementer resumed after its phase's
line, a run that continues). The column line above names the fields (`scripts/usage.py`'s
docstring defines each); to judge a figure: `model` is the last request's, ending `!=<model>` when
a request ran on another; `input` (uncached), `cache read`, `cache write 5m`, `cache write 1h` and
`output` are token sums, each priced differently. `warm resumes` and `cold resumes` count the
requests sent 60 seconds or more after the agent's previous one: cold when the cache had expired
and the context was written again, warm when it was read; a compaction's first request is neither.
A subagent's are only those a message to it started (a resume), however long a tool call took;
yours also count waits for a subagent or a long command, beside the owner's prompts. `seconds`
runs from the agent's first record to its last (yours: from the marker's time). `large results`
counts tool results over 8,000 characters, `bash 12k-30k` Bash results of 12,000 to 30,000
(since 0.9.57); `compactions` (since 0.9.59): above 0, `context at return` is the size after
them. An older line lacking a field still passes. `unknown` marks what the transcripts don't show.
