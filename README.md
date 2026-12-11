# manager-skill

A Claude Code plugin with eight skills:

- **`living-plan`** — writes a project's living plan: goal, scope, binding decisions, phases sized
  for one PR each (with acceptance criteria and validation), and open owner decisions. Acceptance
  names a concrete case (an input or action and the exact expected result). Its
  `plan.py` (standard-library Python) checks the plan before its PR: every phase id used once,
  every `Depends on` naming phases of the plan (or `none`), no dependency cycle, every phase with
  its seven required lines, and a warning when two phases that are not done and don't depend on
  each other name the same path in their scope, when a required line still holds a placeholder
  (`<...>`, `TODO`, `TBD`, `???`, `NEEDS CLARIFICATION`), or when a validation command is piped
  into `tail`, `head`, `grep`, `less` or `tee` without `pipefail`. Since 0.9.54, before writing a
  new plan it offers once an optional prior-art step: a researcher looks for open-source projects,
  products or reference UIs solving the same goal (what to reuse, copy as a reference or avoid,
  licence notes), and its summary shapes scope, decisions and phases; a new dependency stays the
  owner's choice.
- **`manager`** — runs that plan to completion.
- **`create-vault`** — creates a project vault in `docs/vault/`, or adopts or refreshes an existing
  one: short linked pages of durable facts about the code (index, glossary, decision records, topic
  pages), each with its sources and a `Verified` line, landed through a reviewed PR. The plan's
  phases point to the pages they need, and the manager's implementers keep those pages current in
  their phase PRs. The vault holds durable knowledge about the code; progress and history live in
  the plan and git. Always-read pages hold one-line operational facts, not overviews. In every
  mode the same PR also sets up the code map and the rules block (below).
- **`code-map`** — a generated map of the repository: directories, entry points, most imported files
  and top-level symbols per file, plus a vault index (every page with its title, size and inbound
  links), broken links and orphan pages, so agents read one page instead of exploring. `query` finds
  where a name is defined, who imports a file and which vault pages mention it; `mentions` lists the
  vault pages to check after a change; `changed` gives a reviewer pointers into a diff (the changed
  files, each with the top-level definitions whose text differs, its importers, its tests and the
  vault lines that mention it; at most 60 lines; then, only when it finds one, possible weakened
  guards: test files deleted or moved, skip markers or suppressions added, assert lines removed,
  lint or CI configuration edited; approximate, so never a filter on what is reviewed). Two more
  run only when asked: `impact` lists what depends on files (importers up to a depth, their
  tests, the files naming their definitions) and `query --budget` ranks a long
  query and cuts it at about that many tokens. `check` also warns of dead sources: file paths a
  vault page cites that no longer exist. It finds an existing vault wherever it is (a
  `.obsidian/` folder, a known folder name, or the folder with most `[[wikilinks]]`), including
  vaults made without this plugin, and records the layout in `.codemap.json`. It is the plugin's own
  standard-library Python script (3.8+; no packages, nothing sent anywhere; files that may hold
  secrets are never read). A map always comes with a vault: in a repository without one, the skill
  first creates it (`create-vault`, Create mode) in the same PR. Without Python it offers the
  install command and skips the map only if you decline.
  - **`calls <name>` (run only when asked).** Who calls a Python function, before changing it:
    its definitions, the call sites it resolves with confidence (same file, or through an import
    of the defining file, with re-exports, also under another name: `import ... as`, a
    module-level `alias = mod.f`), then every other use of the name in Python code as `possible`
    (attribute calls on unknown objects, shadowed names, constructor calls for `__init__`, the
    name passed or stored, in a string, `getattr`, decorators), then a whole-word count over
    every text file with how many it listed and the reasons the list may be short (other names
    the function is bound to, implicit or framework calls, decorators, occurrences in files not
    parsed as Python, files not parsed or not read), and always a
    coverage line naming what it cannot see. It parses with `ast` on each run and writes
    nothing. It never claims a complete list: the count line always ends "grep the rest".
    Since 0.9.55, for JavaScript, TypeScript and the other line-pattern languages it lists the
    map's definitions (`path:line kind name`) and each whole-word line of those files tagged
    `import`, `call`, `member call`, `reference` or `other definition`, with
    `callers: not resolved for <languages>`; import-based callers are not resolved yet.
  - **`explore <name>`.** A definition's line-numbered source (exact `ast` range for Python,
    brace-matched for C/C++; marked approximate for other languages and for Python files that
    fail to parse) and its callers, within a character budget; what is cut is listed with ranges
    to read. Live, writes nothing; the implementer brief points to it.
  - **C, C++ and Unreal Engine.** Line-pattern symbols with `UCLASS`/`UFUNCTION` tags, resolved
    `#include "..."`s, `.Build.cs` module dependencies; `calls` lists text occurrences only.
    Vendored folders (`third_party`, `thirdparty`, `ThirdParty`, `3rdparty`, `vendor`,
    `node_modules`) are not scanned in any language, and the map page now says so on a `Not
    scanned: vendored folders (...)` line with the count of tracked files left out (outside git,
    the files on disk; only in a repository that has such folders).
  - **Rules block.** Sessions don't use the map unless told, so the setup PR adds a short marked
    block to `AGENTS.md` and `CLAUDE.md` (`codemap.py rules-hint`; created if missing; when
    `CLAUDE.md` imports `@AGENTS.md`, only a marker line there). It tells every session to read the
    vault index and use the skill's `query` before broad searches, to rebuild the map after
    changes, and to use `manager-plugin:worker`, `researcher` or `reviewer` instead of
    `general-purpose`. It names the skill, never a script path; nothing else in the files changes.
    The block's marker carries a template version. When a plugin update changes the template, a
    session-start hook adds one line: unless a manager run is starting (its setup PR does this),
    the session asks the user once whether to run the command that updates the block
    (`rules-hint` again) and commit the change, and runs it only on a yes. A block without a
    version (plugin 0.8.2 and earlier) whose text equals the template counts as current and needs
    no setup PR.
  - **Commit hooks (opt-in, off by default).** A git pre-commit hook, per clone
    (`codemap.py install-hook`, off with `uninstall-hook`): when a commit changes the map's inputs
    it rebuilds the map and stages its pages into the same commit; it stops the commit when an
    input has unstaged changes or the build refuses, and keeps an existing hook, run first. A
    Claude Code commit check, versioned (`"commit_check": true` in `.codemap.json`): before a
    `git commit` it runs `check --quiet` (the full check) and blocks the commit while the map is
    stale, or rebuilt but not staged, telling Claude to rebuild it and `git add` the pages it
    names, each as a command of its own: the check runs before the command starts, so a `build`
    or a `git add` chained with the commit is not seen. Exact commands: the `code-map` skill.
  - **Map first (on by default).** In a repository whose `.codemap.json` has a `map`, a Claude
    Code hook on Grep, Glob and Bash blocks the first broad search of each session (or subagent)
    once: the whole repository or a top-level folder, by the Grep or Glob tool or by `grep -r`,
    `rg`, `ag`, `ack`, `find` or `git grep`. Its one line gives the exact `codemap.py query`
    command to run (so agents without the Skill tool can run it; the skill's name when the path
    can't be resolved), or the vault index or map page to read, and then says to repeat the
    search, which is allowed; a `query` run first means no block. Narrow searches pass. Off:
    `"search_nudge": false` in `.codemap.json`. The state is a marker file in the OS temp
    folder, never in the repository.
  - **Skills first (same hook).** In a repository with at least one marked self-training skill,
    the first search of skill files in a session (`.claude/skills/`, `SKILL.md`, `lessons.md`, a
    skill's `references/`, a marked skill's records file) is blocked once the same way,
    with the exact `skilltrain.py query <repo root> -- <term>` command; repeated, it is allowed. Its
    one-time state is its own, so it neither uses up nor gets the map-first block, and it needs
    no code map (`"search_nudge": false` turns it off too). With no marked skill, such a search
    goes to the map-first branch as before.
  - **In the manager.** At the start of every run the manager checks that the default branch has
    the vault, the map and the current rules block. With no vault it asks once, in the
    model-strategy question, whether to set one up (yes / not this time / never in this repo); with
    a vault, it sets up what is missing or outdated without asking. Either lands as one reviewed
    setup PR before the first
    phase; the commit hooks are a separate yes. Creating a vault costs the same whether you run
    `create-vault` yourself or the manager does it; the manager just does it once, at the first
    run, and later sessions read the index and `query` instead of exploring. For a short-lived or
    tiny repository, decline it (the "never" answer, a Decided entry or a project rule), and the
    manager honours that. Once set up, implementers regenerate the map in every phase PR and
    reviewers run its `check` and, for pointers into the diff, its `changed`.
- **`self-training-skills`** — writes skills for work that repeats in a project (offered when a
  living plan has recurring work): a worker skill in `.claude/skills/<name>/`, per-use records (in
  the vault if there is one) and a labelled lessons table; the owner's reactions in conversation
  become records too. On request it trains a skill from that evidence: it measures the records,
  proposes at most three changes, and lands the owner's choice through a reviewed PR. Its Audit
  mode (0.9.68, only when you ask) reports oversized project skills, rules that live only in a
  skill's `references/`, and duplicate or conflicting rule lines, and changes only what you approve.
  A skill can never override the project rules, the plan or the manager's review and owner-authority
  rules. Its `skilltrain.py` (standard-library Python) checks the files (shape, routing of every
  `references/` file from `## Knowledge`, cited lesson ids and their verifier outcomes, and with
  `--triggers-from <ref>` the description's quoted trigger phrases, including a retired
  trainer's; invisible or direction-changing Unicode characters in the skill's files and its
  `references/**/*.md` are reported), flags stale
  lessons for the next training, finds a term in every skill's files (`query`), writes one
  instruction line into `CLAUDE.md` (`rules-hint`), and tells
  the manager which skills are due for training and which fail their check.
  Since 0.9.55, `check --migrate` (old five-column lessons table) writes nothing while any
  evidence note would become a problem, unless `--force`: a skill is migrated at its own next
  training, and a lesson only a decision record backs is re-confirmed by the owner, one at a time.
- **`session-handoff`** — type `/manager-plugin:session-handoff` before a big plugin update or a
  long-context break (owner-invoked only, never from a phrase). It updates the plugins from listed
  marketplaces and compares the loaded and updated versions (an older loaded copy: quit the app,
  reopen, type `devam`), stops at a safe point (starts and merges nothing, waits for running
  subagents), then writes `~/.claude/handoffs/handoff-<stamp>-<session id>.md` outside every
  repository (each item with its durable source; what only the conversation holds marked
  `ONLY HERE`; a manager run's notes lines carried over, its marker removed), gives it as an
  attachment and ends with the
  new-session prompt in a fence: in a local session the prompt names the file's path and you need
  not attach it; in a cloud session it refers to the attached file and you attach it to the new
  session's first message (without a file-sending tool, the reply also holds its contents to save
  and attach).
- **`second-opinion`** — an opt-in, blind consult before a costly or hard-to-reverse decision. The
  session offers it in one line (at most once per decision; never for lookups, reversible or
  cosmetic choices, a settled decision, a repeat consult, every question round or inside a manager
  phase). On a yes it saves the inputs as produced, seals its own view in a scratch note, and
  sends a fresh read-only reviewer (a researcher when the load-bearing claims are web sources)
  the question, stated neutrally, through a template with no slot for that view; then it shows
  the sealed view to the same agent once, which changes its verdict only with evidence.
  Disagreement left goes to you, both positions side by side. Cost: one fresh subagent plus one
  resume.

## Learning from runs

The run record is optional and **off by default**. Type `/manager-plugin:manager-retro on` once to
turn it on (`off` turns it off again, `status` says which it is; all three work in any session).
That writes a flag file, `manager-plugin/retro` in the Claude config folder (`CLAUDE_CONFIG_DIR`,
else `~/.claude`), outside every repository. In a cloud environment, where that file doesn't
persist, set `MANAGER_RETRO=on` among the environment's variables instead; the variable (`on` or
`off`) overrides the file. While it is off a run writes no record and doesn't run `usage.py`
(one small shell command at the start of a run reads the switch). Turning it off deletes nothing:
records already written stay.

While it is on, each manager run appends a compact record (header: repository name, plugin
version, model strategy; then per phase: risk, models, rounds, agent context sizes, verdicts,
blocker classes, skipped validation, fallbacks; `usage` lines, below; and a summary line with
compactions and owner questions) to `~/.claude/manager-runs/` in your home directory. It is local to
your machine, shared by all your projects, outside every repository, and holds no code or file
contents; delete the folder to reset it (between runs: its `active/` subfolder holds the markers of
runs in progress, and `notes/` their working notes). It may not persist in cloud sessions.
At run close the manager checks the record with `record_check.py` (standard library; it only reads),
which names each line that breaks the record's format and drifted review-ledger comments.
Since 0.9.54 the manager writes each phase row with `record_row.py` (standard library), in the same
turn as the phase's review-ledger comment: it takes the rounds and verdicts from the phase PR's
ledger lines and the other fields (risk, models, contexts, blocker classes) from its options,
refuses a row `record_check.py` would flag, skips a phase and outcome already recorded (a row
written by hand included), leaves out the run-end audit's ledger line (it is no phase's verdict),
and appends under a lock file so two close calls never interleave. A blocked phase's verdicts end
with `blocked`, and a plan-only PR's row has the id `plan-<PR number>`. At run close the manager
runs it for every landed or blocked phase PR in the ledger, so a row skipped during the run is
added then.

**What a run spent.** An agent's context size is not what it cost, so the record also holds `usage`
lines. The manager skill's `usage.py` (standard-library Python; it only reads) takes them from the
session's transcript and its subagents' transcripts under the Claude config folder
(`CLAUDE_CONFIG_DIR`, else `~/.claude`): for the orchestrator and for each subagent, the API
requests, the uncached input, the cache reads, the cache writes by lifetime (5 minutes, 1 hour), the
output, the context at the last return, the warm and cold resumes (a request sent 60 seconds or more
after the previous one: cold when the cache had expired and the context was written again) and the
seconds from its first record to its last. The orchestrator's line counts the run only, from the
time its run marker (under **How `manager` works**) was written. Given the model the strategy
assigned an agent, the script marks its `model` field (`<model>!=<expected>`) when any of its
requests ran on another model, so a resumed or replaced agent that ran on the wrong model shows in
the record; with the record off, this isn't checked. `manager-retro` measures these lines too, among
other things to re-tune the rotation thresholds. The lines need Python: on a machine without one the
record gets none, and the final report says so. Limits: the transcript format is undocumented, so a
line or a field that can't be read is skipped and a missing value is `unknown`; the script is tested
on synthetic transcripts and was run on one real session's; and no threshold has been changed from
these figures yet. Run by hand, `usage.py <session> --streaks` adds one line per agent: how many
times it made the same failing tool call three or more times in a row, and the longest such run
(tool name only); a run never asks for it.

Also by hand only, `usage.py <session> --tools` shows where each agent's context went: one line per
tool (calls, characters of the results returned to the model, errors), a `reads` line (Read calls,
distinct files, re-reads of a file it had read and not edited since) and a `map` line (code-map
queries, other code-map calls, searches by Grep, Glob or a Bash `grep`, `rg`, `find` or `git grep`).
Tool names only, never inputs or paths; the re-read count can't see changes made by Bash or another
agent, and the search count only looks at a Bash command's first word.

Since plugin 0.9.24 (by hand, for measuring before building more): each `tools` line also gives
`carried chars` (a result's characters times the later requests that still held it, up to a
compaction that dropped it; an upper bound, except a lower bound for a span ended by a
`compact_boundary` without `preservedMessages`) and the lines are sorted by it; the `reads` line
adds Bash file reads (`cat`, `head`, `sed -n` ...; not with an output redirection or `sed -i`);
`--streaks` adds an `errors` line (errors, distinct error signatures, repeats); `--prefix` gives
each agent's first request as a share of its input tokens (about its fixed prefix); `--after-green`
gives what it spent after its last edit passed a test command. All heuristics are listed in the
script's docstring; none prints inputs or paths. Since 0.9.28 a Bash edit (`sed -i`, a redirect or
heredoc into a file, a Python write) counts as an edit, and the `--prefix` share is the first
request times the requests over the input (an upper bound, at most 100; the line had no consumer).
Since 0.9.29 a Bash call is its own green only when its test runs after its edit. Since 0.9.30
the `reads` line ends with Bash re-reads of an unchanged file (the same `cat`, `sed -n` or `tail`
text again, no edit of that path between), and the `map` line counts a `codemap.py` call made
through a variable set earlier in the same command (`CM="py -3 .../codemap.py"; $CM query x`).
Since 0.9.31 a failed Bash call's bare `Exit code N` line no longer makes unrelated failures
repeats in the `errors` line, and Bash re-reads see a read's own later change, `../` paths and
`cd x && cat f`; since 0.9.33 a Python traceback is signed by its last line, usually the exception.
Since 0.9.41 `--tools` adds a `waits` line: requests woken by a background task's notification,
short wake episodes that only waited, foreground poll loops and marker waits (counted apart, as the
poll-hint hook judges them), background jobs that only wait, and on the orchestrator's line the
resume nudge's blocks, the resends within 60 seconds and the switches to a fresh agent within 10
minutes after one (a wake that dispatches or sends a message acts; it is no wake-only request).
`--after-green` no longer counts a write outside the repository (a report, the scratchpad) as an
edit, never counts a `run_in_background` launch as green, counts a command where any test run is
piped into `tail`/`head` or followed by `;` only when its shown output has a pass summary, never
counts one whose shown output holds a failure summary, and counts a read of a passing log (a file
ending in `.log`, `.out` or `.txt`) and a `test`/`valid` wrapper script (`bash
scripts/validate.sh`). Since 0.9.44 a test run piped into any other command (`| grep -c passed`,
`| wc -l`; a `tee` passes its output on) or followed by `||` (`|| true`), inside a subshell too
(`(cd sub && pytest -q) | tail -1`; since 0.9.45 also written `)|tail`, `)||true` or with
`2>&1` after the `)`), also counts only with a pass summary shown, a Bash log read
is green only when every command in the call reads logs (`tail -3 x.log && cat notes.md` is
not), and only a trailing system reminder is cut from the
output (a tag a test prints hides nothing after it). The repository is taken to be the record's
`cwd`: after a `cd` into a subfolder, or for a worktree outside it, writes are judged against that
`cwd` (a known limitation). An `Exit code N` error is signed by the output's last line (a trailing
system reminder dropped), and missing-file and too-large Read errors and `ls: cannot access` keep
the file name, so two missing files are two signatures. `record_check.py --usage` skips a pasted
column line instead of calling it a missing agent.

Since 0.9.56 (by hand, measuring before building more): the whole-session report (or one with
`--tools`) adds a `large` line per agent with tool results over 8,000 characters: how many, their
characters, per tool `name:count:chars`, and how many Bash results fell in 12,000-30,000
characters. `usage.py <session> --gaps MIN` adds one `gap` line per pause of at least `MIN` seconds
in the main conversation (UTC start, seconds, context before it, the next request's cache read,
1h and 5m cache writes, warm or cold, and whether a compaction fell in it), then a `gaps over 3600`
line counting the gaps over an hour by context band (under 40,000, to 100,000, to 200,000, above).
A transcript that can't be read gives `unknown` (the `large` line only with `--tools`). Counts
only, never inputs or paths.

Since 0.9.57 every `usage` line, the run record's included, ends with two counts: `large
results` (tool results over 8,000 characters) and `bash 12k-30k`, and the retro sums them per
role and run. Records written before stay valid. For sessions outside manager runs, `usage.py
--all` summarizes every transcript changed in the last 30 days (`--days N`): large results for
the main conversations and by subagent type, and with `--gaps MIN` the gaps over an hour by
context band, their warm and cold resumes and the cache tokens written again. It prints counts
only, no session ids, paths or names, so the output can be pasted:

Since 0.9.58 a gap is one the conversation itself left: a Stop hook's feedback, a reminder or a
compact summary no longer ends or starts one. Each `gap` line says what ended it (`tool-result`,
`human`, `peer`, `task-notification`, `other`) and which trigger a compaction in it had; gaps
with a compaction are counted apart (`compactions over 3600`), never as cold rewrites. `--all`
splits skipped files into unreadable and out of range, counts the old `projects/<p>/agent-*.jsonl`
layout as subagents, warns on standard error about flags it ignores, and adds large Bash results
by command kind (from an allowlist; anything else is `other`), whole-file Reads, re-reads of the
same lines (unchanged or after an edit) and files read in non-overlapping parts, and token
totals; with `--gaps`, the gaps by length, ender and manager run (a Skill call, `/manager` command
or skill load of `manager`, never `manager-retro`), by context band and Claude Code version, a
check of the warm resumes over an hour, idle sessions never resumed, and the subagents' gaps of
5-60 minutes and over an hour. `idle never resumed` counts every session whose last request ended
over an hour before the scan with nothing sent after it, so over a window of old sessions it is
near the session count; it does not tell a session left waiting on a background task apart. The
run record's helper fills an `unknown` context from the same agent id's `usage` line
(`--impl-agent`, `--review-agent`); `--review-agent` fills only the last review round's context,
so earlier rounds still need `--review-context`.

Since 0.9.59 `record_row.py --session <id>` writes the phase's `usage` lines itself, together
with the row, and takes each context from them (a typed one is replaced, never summed across
rounds); the agent ids are required (`--no-agents <reason>` otherwise). Each `usage` line ends
with `compactions`. `record_check.py` flags trailing light-checked rows that no run-end audit
line names (`open-light-range`), and in a manager run the subagent hook refuses a reviewer
dispatch without the `Light-checked since last full review:` field.

Since 0.9.60 a trailing `PASS (clean integration)` landing joins the light range too (the run-end
audit names its phase), `record_check.py` flags a repeated phase and outcome (`duplicate-row`), the
retro gives each earlier change one verdict (helped, hurt, no observed effect, confounded, not
exercised) and may propose no change, and the orchestrator leaves commit requests from hooks to the
agent working in the checkout.

Since 0.9.61 the final-report steps run in order: run-end audit, plan records PR, checkout
switch, improvement pass, then the report; the reviewer reads
`brief-owner-choice.md` for an `Assumed` Ruling, the implementer's
handoff trigger no longer matches a replacement's `Handoff:` field, the compaction hook's fallback
names every working-notes line kind, and `blocked (<reason>)` joins the plan's status values.

Since 0.9.62 create-vault and self-training-skills check the checkout and branch before writing
any page or skill file, the retro's switch step stops below two dated records as its Collect step
does, the end-of-run switch runs after the plan records step whether or not its PR landed, and
the agents' code-map line says `explore` takes a name.

Since 0.9.63 the C/C++ parser's pattern lists live in `docs/cpp-parser.md`, the code-map and
self-training skills point to `search-nudge.md` and the manager's `code-map-check.md` instead of
repeating them, self-training's Train fetches first, and create-vault and Train keep a designated
branch before any fetch and branch.

Since 0.9.64 Train skips resolved records rows for phases whose latest row on its branch is
resolved, create-vault's Refresh checks pages against the checked-out code, and `calls.md` says when
the `coverage:` line describes C/C++.

Since 0.9.65 the manager's stop conditions name the start-context and code-map questions, the
living plan lands before the manager takes over, and the plan check's other warnings get fixed.

Since 0.9.66 the `session-handoff` skill hands a session over to a new one: plugins updated, a safe
point, a handoff file given as an attachment, and a new-session prompt in a fence.

Since 0.9.67 owner decisions carry the strongest case for the other option (a hard-to-reverse one
asks your view first), a vague destructive instruction becomes an exact action list you approve,
standing chat instructions are kept verbatim in the working notes, the living plan asks for known
traps, auto mode never replaces an owner question, reviews show evidence per acceptance criterion,
and the worker and implementer ask for a one-hour cache, which the resume nudge and **Rotation**
follow. The manager skill's **Stop conditions** now come before its **Run record**, the last
section.

Since 0.9.68 the final report and the decision batch open with four lines (awaiting you, goal,
how, went wrong; the last never "none" while an open fix phase is out of reach, a validation did
not run, a light range is still unreviewed or an audit ended with no review twice), and
self-training-skills has an owner-invoked Audit mode that proposes skill and rules-file cleanups
(never in the plugin's code-map block, which the next map refresh rewrites) and changes only the
items you approve. A new run's working notes keep the earlier `Owner standing:` lines.

Since 0.9.69 a new session started from a `/session-handoff` file the owner's own first message
names takes that file's verbatim owner quotes as the owner's words (a handed-over merge approval
only for the same PR at the same reviewed SHA, which the notes line now records; a line
without a SHA does not hold), copies its
standing, strategy and merge-approval lines into its notes and skips session checks it records as
settled. The handoff asks for the restart only after the safe point, a hard-to-reverse decision
shows no recommended pick and a bare `evet` does not answer it, and the living plan lands before it
stops. The Audit mode also reads `.claude/CLAUDE.md` and `@path` imports, and its reviewer checks
the hard limits, evidence, project-rule conflicts and the required validation.

Since 0.9.70 `record_row.py` writes a `version | <v>` line before a row when the running plugin
differs from the run record's version, so a run updated mid-run can be measured per version;
`record_check.py` accepts that line and the retro counts the rows after it under that version.

Since 0.9.71 a reviewer's pattern blocker lists every instance in the lines the diff adds or
changes, and the fix round fixes them all with one test per pattern; a bug already on the base
SHA that the diff does not reach is a `pre-existing:` note routed to a fix phase, not a blocker.

Since 0.9.72 the calibration cases rc-33 and rc-34 are a matched pair: the same plainly wrong
units-table entry, which rc-34's diff reaches (a blocker) and rc-33's does not (a note).

Since 0.9.73 a reviewer checks the constants a change reaches against their meaning (a test's
expected value from the tested code proves nothing), and the hard tier adds rc-35: a wrong time
constant the diff starts using.

Since 0.9.74 a `/session-handoff` file records each of the owner's merge approvals, in or out of
a manager run, as a `Merge approval PR #<n> at <sha>` line, and a handoff file counts when the
owner's first message names or attaches it.

Since 0.9.75 a `/session-handoff` file is written in English (the owner's words quoted unchanged)
and records each bracketed model-strategy item and its answer, so none is asked again.

Since 0.9.76 a reviewer puts all pre-existing defects of a phase PR in one note, and a
`/session-handoff` file keeps each session-check recommendation and its answer.

Since 0.9.77 context notes to the owner (the run-start check and the context hook) are statements,
never questions, and never stop the run; a pre-existing note only partly covered by an open fix
phase adds a fix phase for the rest.

Since 0.9.78 a run with no gate gives the run-start context note before its first dispatch,
in the same turn.

Since 0.9.79 a run with no gate gives that note in its first message to the owner or before its
first dispatch, whichever comes first.

Since 0.9.80 handoff files get the session id and the clock time in their name and are never
overwritten.

Since 0.9.81 the manager's run-start context check and run files use the session id SKILL.md
gives; with no id the check is skipped and the notes say so.

Since 0.9.82 a phase that used both approach-check options and hit the same blockers twice again
is blocked; with no session id the ignored-data lists are named by run id and the gate says the
id is missing.

Since 0.9.83 a run with no session id rebuilds its notes after a compaction from the plan, PR
bodies and ledger comments, and `/session-handoff` still writes its manager-run section.

Since 0.9.84 that rebuild also reads the compaction summary, and takes a new run id when none is
found; `/session-handoff` writes the section of any run not yet ended.

Since 0.9.85 the optional prior-art step of a new plan also asks how the job is best done (the
recommended approach, alternatives, known pitfalls); outside a manager run, sessions offer one
researcher run first when the session would otherwise guess outside behaviour (narrowed in
0.9.89) or after two failed attempts at the same problem; living-plan asks its question rounds
with option questions when the `AskUserQuestion` tool is available.

Since 0.9.86 the compaction instructions keep decisions with their reasons and unresolved error
lines exactly, and mark an owner quote not kept word for word "(paraphrased)"; a delegating
session also keeps its failed approaches and open objectives. After a compaction, sessions that
use the plugin get one `recall.py` command that finds one exact lost detail in the transcript.

Since 0.9.87 the `second-opinion` skill offers a blind consult before a costly or hard-to-reverse
decision (above); living-plan may offer it before a question round holding a hard-to-reverse
choice, and a manager run's owner batch may offer it on a named hard-to-reverse item, run only on
the owner's yes. `recall.py` also skips any raw line that names an earlier recall call's tool_use
id (a nested copy of the call or its output), recognises `-X utf8` / `-W ignore` launcher
options, counts `lines` instead of `records` in raw mode, and on no match says to try another
exact phrase or ask the user; neither it nor the post-compaction line sends a session to grep or
read the transcript.

Since 0.9.88 `record_row.py` on Windows waits for a lock its holder has just removed (the file is
"delete pending" for a moment and creating it again fails with "Permission denied") as for a held
lock, so two calls close together no longer lose a row with exit 3; on POSIX a permission error
still fails at once. The second-opinion consult template says "Manual review" and gives a default
word limit.

Since 0.9.89 a `second-opinion` consult on a hard-to-reverse decision asks the user's own view
first and shows the consult's result after the answer; the consult brief is saved to a file and
sent by path, and the reconcile is answered in the agent's final message, leaving the first answer
file unchanged. The researcher's research-run offer is narrowed to a version, limit or API
behaviour the session would otherwise guess. An owner quote marked "(paraphrased)" after a
compaction is recovered with the recall command or asked again, never recorded as Decided. The
plugin description names `second-opinion` and `session-handoff`.

Since 0.9.90 the hooks find Python without starting extra processes (one shared lookup,
`hooks/find-python.sh`, that walks PATH with shell builtins), which makes each hook a little
faster on Windows. Set `MANAGER_PYTHON` to the absolute path of a Python interpreter to have the
hooks try it first; when it is the one that runs, the commands the hooks' messages name start
with that path (else with `python3`, `python` or `py -3`, whichever ran). A path of only letters,
digits and `/ : . _ -` is printed bare (with `/` on Windows), so the command runs in Bash and
PowerShell; any other path is quoted, and that command is for Bash. A Python that runs and fails
does not stop the search: the next one outside WindowsApps is tried, never a WindowsApps stub. If
the scan guard's Python fails, the guard still refuses `find /` with its shell fallback.
`dev/bench_hooks.py` times the hooks.

Since 0.9.91 a living plan prefers phases whose acceptance a user or a test observes end to end
over one-layer phases, and a phase's `Notes` may name the module interface its acceptance test
drives; the final report gives a landed phase's hands-on acceptance case as one line to try by
hand; the improvement pass also looks for shallow modules and mock-heavy tests; a lesson that
forbids something names what to do instead. The subagent hook blocks a plugin agent spawn that
passes `name` (with agent teams on it would start as a teammate), and the session check offers
to set `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` to `0` in your user settings when it is `1`.

Since 0.9.92 the session check's agent-teams item says why it is there beside the hook, names a
project, local or managed settings file whose `1` your user setting does not override, and says
the change takes effect once Claude Code reads its settings again (at the latest in the next
session); a hard-to-reverse second opinion asks your own view before showing its recommendation.

Since 0.9.93 an implementer builds the code map only after `git add` of its new files (the map
lists tracked files only) and, before each push, checks that the map is current at that head; it
also reads its own plan diff before each push of a phase PR and undoes any plan change its brief
does not allow.

Since 0.9.94 the session check's agent-teams item writes `0` where it outranks the `1`, going by
the strongest source: for a managed `1` it names the file and for a shell `1` it asks you to unset
it, writing nothing; otherwise a project or local `1` gets `0` in the project's
`.claude/settings.local.json` (after checking that git ignores it), and a user-level `1` alone
gets it in your user settings. A hard-to-reverse second opinion shows
its disagreement only after your view, a slice too large for one review pass is split into
thinner end-to-end slices, and the implementer's plan diff check runs before every push of a
phase PR, fix rounds and integrations included.

Since 0.9.95 a manager run can research a phase before implementing it, only when you turn it on:
at the model-strategy question (it proposes phases whose risk is critical or whose approach is
unverified), when it asks at a phase whose approach is open or hard to reverse, when you ask
("research phase 3"), or through a `Notes: research: <question>` line in the phase. A researcher
answers the question, a reviewer critiques the answer, and the researcher reconciles once; the
implementer gets the result as input, never as authority, and the phase's reviewer never sees it.
The agent-teams check now acts only on the effective value in the environment, and the run record
counts the research agents (`record_row.py --research-agent`, `--critic-agent`).

Since 0.9.96 a `Notes: research:` line turns research on only when it was in the plan as the run
started and is still there at the phase's base; one added mid-run waits for your yes. The
model-strategy question shows plan-marked phases as on (name one to turn it off), and an
implementer never adds, changes or removes such a line. The critic is a fresh researcher that
lists a claim it could not open as `unverified`; a fresh reconcile writes v2 as its report; every
research dispatch is under the ignored-data guard; after a compaction the run picks research up
from the last file written.

Since 0.9.97 living-plan weighs a `Notes: research:` line for every phase not yet done, when it
writes or updates a plan: it adds one where the approach is still open, leaves it out where the
approach is settled, and lists the phases whose line it added, kept or proposes to strike, with
their questions and reasons, in the plan review. A line already in the plan is struck only on your
yes.

Since 0.9.98 a research line whose phase a plan update merges, splits, drops or rewords goes with
the phase that keeps its question; if no phase keeps it, the phase and its line stay until your
yes. The plan review names each move; a line moved during a manager run waits for your yes in
that run.

Since 0.9.99 the run-close check names a light-checked phase whose risk is not `standard`
(`light-risk`; an owner's `Light checks:` line exempts its phases), and the final report lists it
as a light-gate breach; the row stays as it happened. After a compaction that comes under 3
minutes after the previous one, the compaction hook asks the orchestrator to tell you, in one
line, to raise the auto-compact window to 200k or more; the session check recommends 200k too.

```
python3 <plugin>/skills/manager/scripts/usage.py --all --gaps 3600
all sessions | days 30 | sessions <n> | subagents <n> | unreadable <n> | out of range <n>
  | gaps of 3600 or more <n>
large all | main | results <n> | chars <n> | Bash:<n>:<chars> | bash 12000-30000 <n>
large bash | main | test:<n>:<chars>:<n>,git-diff:<n>:<chars>:<n>,other:<n>:<chars>:<n>
...
gaps over 3600 | under 40000 <n> | 40000-100000 <n> | 100000-200000 <n> | 200000 and over <n>
compactions over 3600 | auto <n> | manual <n> | idle <n> | other <n>
gap cell | 1-2h | task-notification | manager yes | gaps <n> | warm <n> | cold <n> | rewrite <n>
subagent gaps | worker | 5-60m | tool-result | gaps <n> | warm <n> | cold <n> | rewrite <n>
```

Two things learn from the record:

- **Within a project:** when reviewers find the same class of defect in two phases, the manager
  proposes what would prevent it (an automated check for a mechanical pattern, else a written rule),
  as an owner decision (asked with the run's other decisions); once you decide, it becomes a binding
  decision in the plan that later phases and runs follow.
- **Across projects:** run `manager-retro` in a session on this repository (on the same machine):
  type `/manager-plugin:manager-retro` (it starts only that way, never from a phrase, so it isn't
  listed to the model in other sessions; while the record is off it says so and how to turn it
  on, then goes on with the records already written, or stops when there are none). It measures
  the records, proposes changes, and
  opens a reviewed PR only for the ones you pick. It never weakens the review, owner-authority or
  Git-safety rules, and never puts project details into this public repository.

## How `manager` works

The main session becomes a thin orchestrator that runs the plan one phase per PR:

1. a fresh **implementer** subagent implements the phase and opens a PR;
2. a fresh, independent **reviewer** subagent reviews that PR at its exact head SHA, running
   every required validation itself in one background script while it reads the diff by path;
3. on CHANGES REQUIRED, the same implementer fixes (until it rotates, below) and a new reviewer
   re-reviews;
4. on PASS, the manager merges, pinned to the reviewed commit, and moves to the next phase. If the
   default branch moved and the candidate doesn't contain it, the candidate is integrated,
   re-validated and re-reviewed first; only a reviewed tree lands.

Limits that keep a run's tokens down (the thresholds are design choices still to be checked
against run records, not measurements):

- **Fix rounds:** at most 5 per phase by default (a plan's or project's own limit wins); only rounds
  after a CHANGES REQUIRED review count, retry rounds included. At the third round, and when two
  reviews in a row report the same blockers while rounds are left, the manager asks whether the
  approach is wrong rather than the last attempt. "The same blockers" is exact, not a prose
  comparison: the re-reviewer, given the previous blockers by number, marks each one `still present
  as B<k>` (its own blocker for that defect), and the brake trips when all are still present and
  they cover all of its blockers. An owner decision that unblocks a phase a brake had stopped
  restarts that phase's counts.
- **Integration rounds** (bringing a candidate up to a default branch that moved): at most 5 per
  phase, counted separately (a plan's or project's limit on review attempts wins); a 6th needed
  blocks the phase as "default branch moving faster than the phase can land". The review-ledger
  marks these rounds `INTEGRATE`, so the two counts stay apart.
- **Short reviewer return (0.9.56):** the reviewer writes its full review to a file under
  `~/.claude/manager-runs/notes/` named by run, phase, round and SHA (the manager keeps the path in
  its notes) and returns only the verdict, both SHAs, each validation command with its exit code,
  `Checkout untouched`, a one-line `Not checked`, the blocker titles and the path. Since 0.9.67
  the full review lists each acceptance criterion `met` / `not met` with its evidence (file:line,
  test name, or a command and its output line); one it could not check goes under `Not checked`,
  never silently met, and `Blockers: none` is a normal result. A fix round
  reads the full blockers from the file; a later reviewer gets the titles only and never opens
  another review file. A manual review answers the same way unless its dispatch names its own
  answer form; when the write fails the reviewer returns the full review. The file is written
  with a quoted heredoc (`<<'EOF'`), so nothing in the review expands.
- **Rotation:** `subagent_tokens`, the figure the Agent tool reports, is an agent's context size
  at its last request, not cumulative usage. A subagent's prompt cache lasts 5 minutes by default
  (1 hour for the worker and implementer since 0.9.67, when Claude Code honours it), so resuming an
  implementer later than that re-writes its whole context, while a fresh one pays only its start.
  At a round boundary the next round therefore goes to a fresh implementer when the current one's
  context is about 150k or more, or above about 100k with its last return older than that cache
  lifetime (1 hour only when its last request wrote a 1-hour cache). The fresh one gets the PR,
  the blockers and the SHAs in its dispatch, never a transcript; while the cache is still warm the
  old one first writes
  a short `Handoff:` note (branch, candidate SHA, blockers fixed and open, next step). Round
  counts no longer trigger it. The numbers behind the two thresholds are in `docs/TODO.md`
  (item 11).
- **Series mode:** up to 3 ready, independent, same-shape `standard` phases may run on one
  implementer one after another, each from the default head on its own branch and PR. Every PR
  still gets its own fresh reviewer, exact-SHA verdict and landing, never one verdict for several.
  The series stops at a rotation, a blocked phase or an owner decision.
- **Batched phases (0.9.42):** tiny changes (copy, markup, a one-line fix) are never a phase of
  their own; the plan folds them into the next phase in the same area or into one batched phase.
  During a run the manager may merge up to 3 not-started, ready, consecutive, independent phases of
  the same area and `Risk:` level, expected to be small, into one batched PR. The phases keep their
  ids, both agents read each listed phase, and the PR marks them all done with one change-log line,
  both given in the dispatch's `Plan records`; unlike series mode, the batch is one PR that lands on
  one review or the light gate.
- **Parallel phases (0.9.53):** only when the owner asks, after a one-line note that parallel phases
  shorten wall-clock time but cost more tokens (each landing makes the others integrate again). At
  most 3 ready phases at once, each in its own clone or worktree, with non-overlapping path lists,
  each a normal implementer dispatch with `Parallel: yes` (both briefs then read
  `brief-parallel.md`). Phase PRs leave the plan alone; their rows land in one plan-only PR per
  wave, and a merged phase counts as done for scheduling. After an integration by merge, a **clean
  integration** (merge integrations only: one merge commit on the reviewed head, `git rev-list
  --first-parent --count` 1, its tree equal to `git merge-tree --write-tree` of the default head and
  the reviewed SHA, generated code-map pages aside, and green validation) replaces the fresh review;
  it joins the light range. Each phase PR rebuilds its own code-map pages. Since 0.9.54, when the
  full validation on the merged tree fails, the implementer may add fix commits after the merge;
  they forfeit the clean integration, so that candidate gets a fresh review.
- **Landing-method offer (0.9.53):** where the project's method would force a rebase or
  fast-forward landing while force-pushing is forbidden or refused, and the repository allows
  squash merges, the manager asks the owner once whether to land by squash for this run (a stale
  candidate then integrates by merging the default into the same PR); never where an explicit rule
  forbids squash merges or merge commits on PR branches.
- **Thin coordinator (0.9.53):** the manager runs the loop's own checks itself; validation, test
  runs, integrations, debugging and investigation always go to an agent. Output stays capped
  (targeted `grep`/`head`/`tail`, `--stat`, `--oneline`); agents report once, at the end; each
  completion notification is handled in one turn of batched checks.
- **Owner questions batched (0.9.53):** undecided owner-level choices are asked in one message
  before a phase is dispatched. A choice an agent meets mid-phase that is reversible and
  plan-consistent (`brief-owner-choice.md`) is taken provisionally and reported under `Assumed:`;
  the manager asks those in one batch at the end of the wave or run (A = keep, B = the
  alternative, which becomes a follow-up phase). Irreversible, spending, credential, security and
  legal choices still stop the phase with `NEEDS_OWNER_DECISION`.
- **One-line waits (0.9.56; 0.9.55's silent runs before):** no per-phase or progress reports to
  the owner during a run; one report at the end (the final report or the decision batch), which
  since 0.9.68 opens with four lines: awaiting you, goal, how, went wrong. A turn
  that ends while waiting on a subagent or job carries at most one short line (what finished,
  what started), never an interim report, summary or repeat. The manager writes more before the
  end only for a blocker that needs the owner now or an approval a rule requires (such as
  starting an environment agents may not start), and answers the owner's questions (an
  interrupted turn counts as one) at once; the owner can ask for one line per landed phase. A
  message never ends the turn: only the stop conditions do.
- **Shared-service safety (0.9.53):** implementers, reviewers and workers never write to, migrate,
  seed, reset or drop a database, cache or service they did not create (local development
  databases included), except through the project's documented validation and test commands
  against the test database or stack they name.
- **Light review tier (0.9.42):** a phase may land on the manager's own light check instead of a
  reviewer only when the diff is small (added + deleted lines <= 20, no binary file), every
  changed file is a light file (docs, markup, locale data; the same list the worker's `Review:`
  line uses), no test file was deleted, validation is green at the candidate (the implementer's
  report, plus CI check-runs where the project has CI), the dispatch carried no plan change,
  setup or owner record (a plan-only PR never qualifies), the diff's plan edits are only the
  phase's status line and those records, the phase had no earlier review round (no ledger line
  but `INTEGRATE`) and the phase is `Risk: standard`; any
  doubt means a normal review. `CLAUDE.md`, `AGENTS.md` and anything under `.claude/` are never
  light files. Its ledger line keeps the standard shape:
  `review-ledger <run-id> round <k>: PASS (light check) at <sha>; blockers: none`, posted (since
  0.9.44) before the PR lands, so a session that ends in between loses no range. The next full
  reviewer gets the light-checked range (`Light-checked since last full review: <base>..<end>`)
  and re-reviews it as a group: a real defect there becomes a fix phase, never a blocker of the
  PR under review, and a failure blamed on the range counts so only when the same test also
  fails at the range's end. The manager adds a fix phase through a plan-only PR; one the run
  cannot reach, and an audit whose validation did not run, go into the final report. A run that
  ends with light-checked changes and no full review after them
  dispatches one fresh reviewer as a run-end audit of that range before the final report; it
  lands nothing and gives no PR a verdict, and its ledger line goes on the last light-checked PR.
  Since 0.9.44 an audit whose validation did not run posts `<verdict> (validation not run)` (for
  projects without CI it is the only independent check of light changes) and leaves the range
  open: the next full review or the next run's audit covers it. A new session restores an open
  range from the merged PRs' ledger lines, back to the last landing review or run-end audit
  whose validation ran (merged PRs without a ledger line are skipped; at most the 50 most recent
  merged PRs are read), and says in the final report when the scan stops at that bound without a
  closing verdict; within a session the working notes win.
  In the run record a light row has rounds `0`, verdicts `PASS (light check)`, review context `0`
  and model rev `none`; the audit gets a `usage` line only, and its context counts in the review
  total. Since 0.9.53, light checks the owner orders for a set of phases or by a rule
  are kept as a `Light checks: <scope>` working-notes line with the owner's words; a light check
  outside that scope and outside the gate is an owner question.
- **Short returns and split briefs:** the implementer writes its full report to a file outside the
  repository and returns only what the manager checks (result, PR, branch, base and candidate SHA,
  a one-line validation summary, one line of risks, any blocker, the report path); the manager
  reads from the file
  only what a decision needs and still checks every fact against `git` and GitHub. Rare cases in
  the skill and the briefs live in reference files read only when their trigger applies.
- **Section-only plan reads:** at the start of a run the manager reads the plan's headings and
  every phase's `Status`, `Depends on` and `Risk` lines, with the decisions and the
  model-strategy record, not the phases' text. A phase's section is read when the phase is
  scheduled, by the command the implementer and the reviewer use too:
  `git show <base-sha>:<plan> | plan.py phase <id>` prints that section with the constraints, the
  binding decisions, the `## Phases` preamble, the open owner decisions and the model-strategy
  record. `plan.py` reads the plan from standard input and takes no path, so a phase is always
  read from the plan as the base commit has it, never from a working tree. Without Python the
  briefs' `awk` command does the same read without the last two.
- **A skill that fits after a compaction:** after a compaction Claude Code re-attaches only the
  first 5,000 tokens of each invoked skill (its skills documentation, checked 2026-11-21), and
  the manager skill had about 35,000 characters. It now has under 18,000: the invariants and the
  loop's skeleton (the steps with landing, brakes and stop conditions) stay in it, and each
  step's detail is in a reference file that the skill names with its trigger, read at that step
  and again after a compaction. Tests hold that ceiling, and one each for both briefs and the
  `code-map` skill.
- **A run carried across a compaction:** the plan, `git` and the review ledger hold the durable
  state; what is in flight (the run's id and model strategy, owner answers not yet in the plan,
  the current phase's PR and SHAs) is a few working-notes lines, kept in one file per session
  outside every repository (`~/.claude/manager-runs/notes/<session id>.md`) and changed a line at
  a time (a standing instruction you give in chat is one verbatim line there), never printed
  whole in the conversation. During a run, one hook tells a compaction's summary that the notes are
  in that file, a second prints the file after the compaction and
  tells the session to re-read the skill and the references whose triggers apply, and a third
  watches the orchestrator's own context: when it grows 100,000 tokens past its own start (its
  first dispatch since the last compaction, or since the run started) the manager, at the next
  phase boundary, brings the notes file current, tells you in one line that you may interrupt
  (Esc; best when the next agent returns, so no fresh implementer or reviewer is lost), run
  `/compact` and say "continue", and goes on without waiting. The three
  hooks and their limits (no compaction of a real manager run has been observed with them yet)
  are described with the other hooks, below.
- **Agent caps:** the plugin's agents set `autoCompactWindow` (implementer, worker and fallback
  300000; reviewer and researcher 200000) and `maxTurns` (implementer, worker and fallback 500;
  reviewer and researcher 300). The window is a ceiling: when the parent session's window is
  smaller, the smaller one wins. `maxTurns` caps one run of an agent: each resume (a fix round sent
  with SendMessage) starts with a fresh budget, so it bounds a run, not a whole phase. Claude
  Code's plugin-agent loader accepts both fields; their effect on real runs is unmeasured.
- **Reviews that block only on grounds:** a reviewer's blocker must cite its ground: an unmet
  acceptance criterion, a reproducible bug, a security or data-safety issue, a project-rule breach,
  a missing required test, an out-of-scope change, or a plan or record misstatement. Anything else
  is a note, and a review carries at most 3 notes, each with a concrete consequence and a suggested
  action. In a phase PR, a bug already at the base that the diff does not reach is a `pre-existing:`
  note, not a blocker.

Before a new run starts, the manager recommends a model strategy (Sonnet, Opus or a mix, with a
one-line reason) and waits for the owner's choice, unless the owner set a standing policy; it never
picks or escalates a model on its own. The plugin's agents name no model: they run on the session's
model unless a dispatch sets one. Effort is `medium` by default and `high` for the reviewer of a
`critical` phase, unless the strategy or the owner says otherwise.

The same question also offers an optional **improvement pass**, off by default and on only when
the owner says yes (a `standing` strategy may carry it too). With it on, once per run, after the
last phase is closed and only if a phase landed, one read-only Opus reviewer agent (effort `high`;
it can run validation and probes, as in item 33 of `docs/TODO.md`, but writes nothing) reads
everything the run landed (the diff and log from the run's start, the plan's goal, constraints and
binding decisions, the reviewers' carried-forward notes), may run the project's validation and small
probes in a scratch clone, and reports at most 7 ranked improvements with `file:line`, evidence, an
action, value and cost, in its answer (it has no Write tool). The final report lists them under
"İyileştirme önerileri" with the pass's token use; nothing goes into the plan unless the owner picks
it through the normal plan route, and a failed pass is one line, never retried. Its cost is an
estimate, not a measurement: about 100-200k tokens at Opus. The pass is purely additive: on or off,
every strategy (all Opus, all Sonnet or mixed) gives each phase's implementer and reviewer exactly
the model and effort it gives without it. The setting is recorded as a suffix of the plan's strategy
line (`; improvement pass: on|off`; an older line without it means off). The per-PR reviewer stays
the gate, unchanged.

Plan and vault text (the `living-plan` and `create-vault` skills, and what the implementers write
during a run: status lines, plan records, plan-only PRs, vault pages) is in English when new or
changed; owner quotes stay verbatim, and unchanged text is not translated unless the phase says so.
This is the owner's standing policy and the one place where it wins over a project rule: a rule
naming another language for plan or vault text doesn't apply to it, and reviewers don't flag it.
The same holds for the skill files, lessons and records that `self-training-skills` writes.
Everything else in a project's rules still wins, and the manager talks to you in your language.

Phases are scheduled by their declared dependencies: an owner decision or a stuck phase blocks only
what depends on it, and everything else keeps running; the open decisions are asked as a batch at
the end, each with a recommendation and one line giving the strongest case for the other option (a
hard-to-reverse one asks your own view first; one that depends on another open decision
waits for a later round), and a bare `evet` (yes) accepts every recommendation. A vague destructive
instruction ("clean up", "delete", "close") first becomes an exact action list for your approval,
one approval per listed action; auto mode never replaces a question the manager asks you. Every
subagent report and verdict is checked against `git`/GitHub facts (PR head, ancestry, changed files,
reviewed SHA) before anything
lands. Owner answers are recorded in the plan with
their exact words and unblock dependent phases, so they are never asked twice. Fix rounds have
brakes, and state lives in the living plan, `git` and GitHub (plus one review-ledger comment per
review), so a run survives compaction and can be resumed by a new session without redoing work. The
implementer and reviewer are the plugin's own tool-restricted subagents (`agents/`): their
allowlists narrow the tools available to them instead of inheriting every tool, plugin and MCP
server (the reviewer gets no Edit/Write or GitHub MCP write tools; staying read-only still comes
from its brief). Measured once, this lowers their start tokens to about a seventh of
general-purpose's (numbers below). All five plugin agents also set `omitClaudeMd`, so none gets the
session's `CLAUDE.md` files injected (in a session that spans several repositories, those can be
another project's); each reads the rules files of the repository it works in (`CLAUDE.md`,
`AGENTS.md`, `.claude/CLAUDE.md`, `.claude/rules/*.md` and the files they import with `@path`):
the implementer and the reviewer the ones the manager lists in their dispatch's `Project rules`
field, as on the phase's base commit, the others as their instructions say.
A third one, `manager-plugin:researcher` (read and search tools,
web search and fetch, Write for its report; staying read-only comes from its instructions), is for
research an orchestrating session delegates (evaluating a repository or a library, reading docs):
use it instead of `general-purpose` so the research agent doesn't inherit every skill and MCP tool.
The manager loop dispatches it only for a phase's research step. A fourth,
`manager-plugin:fallback`, replaces `general-purpose` when the implementer, reviewer, researcher or
critic type can't work in an environment (e.g. differently named GitHub MCP tools): it inherits
the session's tools but drops skills, subagents, built-in tools no role uses (tasks, worktrees,
plan mode, messaging, skill and plugin search) and the known MCP servers no role uses (mail,
calendar, drive, docs, browser and remote-session tools;
other connectors you add are still inherited, though its instructions forbid using them), so
connectors you need in other sessions stay on. Only if no plugin agent type is available does the
manager use `general-purpose`. Unused MCP servers still load into the main session: at a run's start
the manager names the ones the project won't use and gives you `/mcp disable <name>` for each (this
project only; `/mcp enable <name>` undoes it).

Outside the manager loop too, with or without a living plan: when a session sends an agent, the
plugin's restricted agents replace `general-purpose` — `manager-plugin:worker` for a task that
changes files (implement, fix, refactor, docs, tests, a PR) or runs code to measure something,
`manager-plugin:researcher` for read-only research, `manager-plugin:reviewer` for an independent
review. For long or costly work, write the worker's brief to a file and send its path: a stopped
worker can be relaunched with it verbatim, and the worker commits WIP at milestones on its own
branch, reads the brief first, runs a job of about 5 minutes or less in the foreground with an
explicit Bash `timeout`, and starts a longer one detached (`nohup`/`setsid`, `Start-Process` on
Windows) with a log and an end marker, then hands back with a command that checks it (0.9.38: a
background job dies when a synchronously dispatched agent hands back, measured on Linux; both
detached forms verified on Windows in 0.9.46, where they wake no one). Its
hand-back ends with a `Review: not needed (...)` or `Review: recommended (...)` line: not needed
only for a small change (<= 20 lines) to light files (docs, markup, locale data; never the
project's `CLAUDE.md`, `AGENTS.md` or `.claude/` files) with no test deleted and validation
green. A researcher's brief beyond a one-line lookup goes to a file too: one main question,
the decision it feeds, what is known and a scope one report can hold; what only code
execution or a computation beyond read-only commands can answer goes to a worker instead, and a
researcher says up front when research can't answer it. When you ask for a worker or researcher the
session judges unnecessary, or sees a cheaper path for, it says so in one line, worded so a yes
takes its alternative, and waits. Measured once in one session: `worker` started with about 9k
tokens, `reviewer` about 10k, `fallback` about 14k and `general-purpose` about 77k.

A `PreToolUse` hook (`hooks/`) enforces this in every session where the plugin is enabled: a
`general-purpose` spawn (also one with no agent type, which defaults to it) is blocked, and the
model is told which agent to use instead (`worker`, `researcher` or `reviewer`; `implementer` is
only for manager phases, which the manager dispatches with a brief). A request containing
`[general-purpose: <reason>]` passes, for work that needs a tool the restricted agents don't have;
another plugin or skill that dispatches `general-purpose` needs one retry with that marker.
Since 0.9.91 it also blocks a plugin agent spawn with a `name`: with
`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` on, a named spawn starts as an agent-teams teammate, which
loads `CLAUDE.md`, MCP servers and skills the plugin agents leave out (address the agent by its id
instead). The hook writes nothing, touches none of your settings files and goes away with the plugin. It is a plain
`sh` script; on Windows it runs in Git Bash, and where Git Bash (or `grep`/`sed`) is missing it
fails open (`onFailure: continue`), so spawns are allowed and nothing is blocked. The hooks that run
a Python script find it from their own path with `/` or `\` separators, so a `C:\...` path works
too. They try `python3`, `python`, then `py -3`, except that a `python3` or `python` under a
`WindowsApps` folder (on Windows often a Microsoft Store stub that only fails, slowly) is tried only
after `py -3`. A second `PreToolUse` hook, on Bash, is the code-map commit check above: it does
nothing unless a repository's `.codemap.json` opts in, and fails open the same way. It writes
nothing either, with one exception that comes from git: to see what `git add` would store for a
rebuilt map page, the check has git run that page's clean filter, and a filter that stores what it
cleans (git-lfs, when the map pages are LFS-tracked) then adds the page's object under
`.git/lfs/objects`, the one that `git add` stores anyway; nothing else is written. A third, on Grep,
Glob and Bash, is the code-map "map first" nudge above, with its "skills first" branch: it does
nothing in a repository without a code map or a marked self-training skill, and fails open the same
way. A `SessionStart` hook (startup, resume, clear) reads the repository's `AGENTS.md` and
`CLAUDE.md` and, when their code-map rules block is older than the plugin's template, adds one line
to the session's context: unless a manager run is starting (its setup PR does this), the session
asks the user once whether to run the `rules-hint` command that updates the block and commit the
change, and runs it only on a yes; otherwise it prints nothing. It writes nothing and fails open
too.

**Scan guard** (`PreToolUse` on Bash, PowerShell, Glob and Grep; `hooks/scan-guard.sh` with
`skills/code-map/scripts/scan_guard.py`). It refuses (exit 2, one line) a command that recursively
scans a filesystem root, a drive root or the home folder: `find`, `ls -R`, `du`, `tree`, `grep -r`,
`rg`, `ag`, `ack`, `fd`, PowerShell's `Get-ChildItem`/`gci`/`dir`/`ls -Recurse`, `cmd /c dir /s`,
`forfiles /s` and `where /r` on `/`, `/c`, `/cygdrive/c`, `/mnt/c`, `C:\`, `~`, `$HOME`,
`$env:USERPROFILE`, `/home`, `/Users`, `C:\Users` or `/root` (any drive letter, any case; a
Windows home also as `/c/Users/x`, `/cygdrive/c/...` or `/mnt/c/...`; a root spelling followed
only by `..`, such as `~/..`, too), also inside `bash -c`, `eval`, `powershell -Command`, a
decoded `-EncodedCommand`, `iex`, `cmd /c`, pipes, chains, subshells, `$( )` and backticks (a
here-document's body is text, even one fed to a shell); a scan with no path (or `.`) when the cwd
is such a root; Glob or Grep there, or a Glob pattern such as `/**/x`. A depth of 0 or 1
(`find -maxdepth`, `rg` and `fd --max-depth`, `-Depth`, `tree -L`) is a listing and passes. A
whole-disk scan can run for hours and exhaust memory (on Windows it twice held millions of handles
after its agent was gone). The line names the absolute code-map `query` and `skilltrain.py query`
commands and a search limited to the repository. Every other search passes, the repository's, the
scratchpad's and the plugin folder's included. It has no off switch; `"search_nudge": false`
doesn't touch it. A refused command doesn't use up the map-first nudge's block. For an allowed
recursive scan in Bash that isn't under `timeout`, it adds once per session a non-blocking note:
prefix `timeout 120`. In PowerShell and cmd, `find` (find.exe) and `tree` (tree.com) switches such
as `/i` or `/f` and the Git Bash spellings `/c`, `/mnt/c` are no roots. Without Python it refuses
only a Bash command that starts with a `find` whose first path is exactly a root, and otherwise
fails open. A Bash or PowerShell command over 64 KB is not scanned (parsing it would outlast the
hook).

**Script paths at start** (`SessionStart` on startup, resume, clear and compact, and
`SubagentStart` for every agent type; `hooks/agent-paths.sh`). In a repository with a
`.codemap.json`, a manager-plugin rules marker in `AGENTS.md`/`CLAUDE.md` or a marked
self-training skill, it adds one line to the session's and every subagent's context: the absolute
`codemap.py query` and `skilltrain.py query` commands, and never to search the disk for them.
Since 0.9.86, after a compaction only (`SessionStart`, source `compact`, a readable transcript),
in such a repository, in a manager run (its marker) or in a session that dispatched a plugin
agent, one more line: the runnable `skills/manager/scripts/recall.py "<transcript>" "<text>"`
command, to find one exact detail the summary lost (literal, case-insensitive; newest 8 matches,
`--max` up to 20, 150 characters either side, 4,000 characters in all). It reads only the
`user` and `assistant` message text, tool inputs and tool results (`mode fields`), skipping its
own earlier calls (a shell command that runs it, with its result); on no match, one raw scan of
each line (`mode raw`: every record type, including those fields mode skips; each hit tagged
with its record type; a term with a quote, backslash or newline may miss there, and the last line
then says so).
Since 0.9.55, a session opened above its repository (no repository upward from its folder) gets the
same line when exactly one folder one level down is such a repository, and one line naming up to 3
of several (each with its commands, then `and <n> more`, and to cd into the one in use); non-hidden
folders only, no recursion, symlinks and folders whose path can't be quoted on one line skipped. The
scan is bounded as a whole: at most 2,000 directory entries listed, 200 folders examined, and
nothing after 3 s, each folder's marker check and commands included (checked between folders; one
folder's own check is not cut short); about 0.06 s for 200 measured on Linux. The rules-version hint
(`codemap-rules-version.sh`) looks one level down the same way; an unreadable `AGENTS.md` or
`CLAUDE.md` in one of those repositories is skipped, never silencing the others. Elsewhere it prints
nothing. The line carries only paths, no instruction about the work, so it doesn't touch a
reviewer's independence. The rules block in `AGENTS.md`/`CLAUDE.md` keeps naming the skill, never a
path: a plugin path is machine- and version-specific.

**Resume nudge** (`PreToolUse` on SendMessage; `hooks/manager-resume-nudge.sh` with
`skills/manager/scripts/resume_nudge.py`; every session, not only manager runs). A subagent's
prompt cache lasts 5 minutes, or 1 hour where its agent file asks for it and Claude Code honours
that, so a message that resumes one after its turn ended can re-write its whole context. When
the message's target agent (`tool_input.to`, else `recipient`) has ended its turn (its last request
calls SubagentHandback or stopped for a reason other than a tool call) and
that request held 150,000 tokens or more, or more than 100,000 with the return older than its cache
lifetime or untimed (3,600 s when that request wrote a 1-hour cache, its usage's
`cache_creation.ephemeral_1h_input_tokens` above 0, else 300 s; the manager's **Rotation**
numbers), the hook blocks the message once per return of that
target (its last request's message id; exit 2, one line: the target's context and age, that a resume
re-writes its cache, and to prefer a fresh agent with a brief file or handoff note); sending the
same message again goes through. A message that starts with `Handoff:` (the Rotation rule's request
for a handoff note) always passes. It reads only the end of the target's transcript (`<session
transcript>/subagents/agent-<id>.jsonl`, a layout seen on Linux and Windows, not in Claude Code's
docs), keeps its once-per-return marker in the search nudge's folder under the OS temp dir, and is
silent with no Python, no transcript, a running target, a non-agent target (a pipe, a session, a
name) or any error. `MANAGER_RESUME_NUDGE=off` among the environment's variables turns it off.

**Polling hint** (`PreToolUse` on Bash and PowerShell; `hooks/poll-hint.sh` with
`skills/manager/scripts/poll_hint.py`; every session, 0.9.39). It blocks once per agent (session,
agent id and transcript; exit 2, one line) a command that waits by polling: a foreground
`until`/`while` loop that sleeps, a `for` loop that sleeps and tests a file or log (a retry of a
download or push is none), two such loops in one command, a PowerShell loop with `Start-Sleep`, and
a `run_in_background` command that is only a wait loop (at any timeout; a background job that does
real work passes). The line says to run the job in the foreground with the Bash tool's timeout set,
or to detach a longer one with a log ending in an end-marker line and hand back; repeating the
command runs it. Two foreground forms pass (an owner decision): one marker wait inside `timeout N`
with N <= 600 s, every sleep >= 10 s, testing a marker or summary file (`grep`, `test`, `[ -s`,
`ls`, `cat`, `tail`), as the manager briefs' `timeout 540 sh -c 'until grep -qx <marker> <log>; do
sleep 15; done'`; and a service readiness wait inside `timeout N` with N <= 300 s, every sleep <= 5
s, probing with `curl`, `wget`, `nc`, `pg_isready`, `redis-cli ping` or `docker` health/inspect. A
plain foreground `sleep` is not its business (the harness refuses a long one). The parse is a light
tokenizer, not a shell: quoted text and here-document bodies are data, except the script of `sh -c`,
`bash -c` or `pwsh -Command`, which is code; only a lone `&` after the loop's own command detaches
it. The hook runs Python only when the input names a sleep and a loop keyword, and fails open (no
Python, bad input, any error). PowerShell is untested at runtime. `MANAGER_POLL_HINT=off` among the
environment's variables turns it off.

Three more hooks act only inside a manager run. Once a run's model strategy is settled, the
manager writes a marker file, `~/.claude/manager-runs/active/<session id>`, and keeps the run's
working-notes lines in `~/.claude/manager-runs/notes/<session id>.md` (both outside every
repository; the notes folder holds no marker), and removes both when the run ends; the hooks test
for the marker and stay silent in every other session, in subagents and on any error. A notes
file that can't be written leaves the manager stating each line once in the conversation, when
it is set or changes, and the hooks fall back to the summary.

- `PreCompact`: its output becomes extra instructions for the compaction's summary. With a notes
  file: the notes are in that file and come back after the compaction, so the summary keeps only
  a line not yet in it. Without one: keep the run's working-notes lines verbatim (the run id and
  model strategy, the rules files and rulings sent with every dispatch, owner answers not yet in
  the plan, the phase in flight with its PR, branch and SHAs). Both keep any subagent result
  not yet acted on and uncommitted work, and leave out code, file contents and diffs in the
  repository and plugin skill or brief text. Since 0.9.86 every form also keeps each decision
  with its reason and each unresolved error line exactly as printed, and marks an owner quote
  not kept word for word "(paraphrased)".
  Outside a manager run (since 0.9.52), a session whose transcript (`transcript_path` in the
  hook input) dispatched one of the plugin's agents gets instructions of the same kind: keep
  verbatim the owner's decisions and standing instructions in their exact words, every subagent
  still running or whose result was not yet acted on (agent id, role, task, brief path, state,
  findings not yet sent to a fix round), the work in flight (repository, branch, PR, base and
  head SHAs, review round and verdict), the paths of brief, report and working files,
  uncommitted work, failed approaches ("tried X: failed because Y") and open objectives with
  their completion conditions (since 0.9.86), and open questions; leave out code, file contents,
  diffs and brief or skill text; end with re-reading the brief and report files the next step
  needs. A plain `grep -q` of the transcript decides it; any other session stays silent.
- `SessionStart` with matcher `compact`: one line after the compaction, to re-read the manager
  skill and the references whose triggers apply, and never to work from a summary of a file;
  since 0.9.99, when the transcript's compaction marks show this compaction came under 3 minutes
  after the previous one, one line asking the orchestrator to tell you to raise the auto-compact
  window (advice only); then the notes file verbatim, whole lines up to 8,000 characters (a
  longer file is cut, and a last line says so and names the line to read on from), so the notes
  return without a summary's paraphrase.
- `PostToolUse` on the Agent tool: after an Agent call ends (a subagent returns; a background
  one, `run_in_background`, is assumed to end at its launch, which is not verified), it reads the
  orchestrator's last requests from the end of the session's transcript since its last
  compaction and, when the context crosses the budget (since 0.9.50 relative: since 0.9.51 the
  input tokens of the first request after the last compaction, or from the transcript's start,
  that called the Agent tool, so the manager's re-reads before its first dispatch are in the
  floor; no such request yet → silent; + 100,000; the last request above the budget, the
  previous one that called the Agent tool at or under it; the environment variable
  `MANAGER_CONTEXT_BUDGET` sets an absolute budget instead), adds one line: at the next phase
  boundary, never mid-phase, make sure the notes file is current, without printing the notes,
  then tell the owner in one line, without stopping or waiting, that they may interrupt (Esc),
  run `/compact` and say "continue" to resume from the notes. It keeps no state: the
  transcript tells it whether it spoke at the previous Agent call;
  with no earlier one since the last compaction in the end it reads, it speaks. Several
  subagents spawned in one message get the line once, at the hook of the message's first Agent
  call (by the hook input's `tool_use_id`). This one needs Python (`python3`, `python` or
  `py -3`): without it the hook says nothing.

None of the three writes anything. Their limits: they are tested through their scripts with
synthetic hook input. Inside a live session they have fired once (Claude Code 2.1.330, with a
marker written by hand, a lowered budget and a manual `/compact`, not a manager run): all three
spoke, and the summary took the note on a leftover marker for a fact and wrote that no run was
in progress, so 0.9.1 words that note as a condition. No real compaction of a manager run has
been observed with them. A summary can still drop a line, which is why a resumed run is rebuilt
from the plan, `git` and the review ledger and not from the notes alone; the notes file is only as
current as the manager keeps it; an Agent call that runs no `PostToolUse` hook (denied, or
failed before it ran) can leave the next crossing silent, the first call of a batch included;
and a marker left behind
by a run that ended without removing it keeps the hooks speaking in that session (the two
context lines say how to remove it, if no run is in progress any more).

Everything runs in one turn with subagents, so it works the same in the Claude desktop app, the
terminal and cloud sessions.

Not with the manager: tools that inject instructions into every subagent or into the project's
`CLAUDE.md` break the reviewer's independence, e.g. ponytail (its SubagentStart hook) and graphify's
`claude install` / `hook install` (a `CLAUDE.md` block and hooks that reach subagents and write
`graphify-out/` into the checkout). Don't enable them in repositories the manager runs in.

Requirements: Claude Code, `git`, and GitHub access for the project's repo through either an
authenticated `gh` CLI (typical locally) or the GitHub MCP tools (typical in Claude Code cloud
sessions, where `gh` is often present but not logged in). The manager checks `gh auth status` at
start and falls back to MCP automatically; merges stay pinned to the reviewed SHA on both
(`--match-head-commit` / `expectedHeadSha`). In a cloud session limited to one designated push
branch, every phase reuses that branch and reconciles it with the default head after each merge
(a lease-pinned reset, or a merge when the project forbids force-pushes).

## Install

The easiest way: give Claude Code this repo's link and say "install this plugin in this repo".

> **Note for Claude, when asked to install this plugin into a repo:** merge the JSON shown under
> "What the per-repo install writes" into the repo's `.claude/settings.json` (create the file if
> missing, keep every existing key), or run the two `--scope project` commands below if the
> `claude` CLI is available. Commit it on its own branch, open a PR, and merge it following the
> repo's rules. Tell the user the plugin loads in sessions started after the merge.

Or do it yourself. Pick one.

**For one repo (recommended; also works in cloud sessions).** In a terminal, inside the repo:

```
claude plugin marketplace add vanviatransfer/manager-skill --scope project
claude plugin install manager-plugin@vanvia-manager --scope project
```

This writes the plugin into the repo's `.claude/settings.json`. Commit that file: every session
on that repo then gets the plugin, including cloud sessions and teammates' machines.

**For yourself, in every repo on this machine** (not seen by cloud sessions). In Claude Code:

```
/plugin marketplace add vanviatransfer/manager-skill
/plugin install manager-plugin@vanvia-manager
```

Update later in two steps: `claude plugin marketplace update vanvia-manager` refreshes the
listing only, and `claude plugin update manager-plugin@vanvia-manager` installs the new version
(add `--scope project` or `--scope local` for an install at that scope; without `--scope` it
detects the scope), then asks for a restart.

**On Windows**, install Git for Windows (Git Bash) so the plugin's hooks run. Its hooks are
shell-form `sh` commands; without Git Bash, Claude Code runs them in PowerShell, where they can
fail, and since every one sets `"onFailure": "continue"` they fail open: the guards and hints do
nothing (at most a hook error notice shows in the transcript) and nothing is blocked. If Git Bash
is installed where Claude Code doesn't find it, set `CLAUDE_CODE_GIT_BASH_PATH`. After either fix
(installing Git Bash or setting the variable), start a new session.

**0.9.30** adds a hook (the SendMessage resume nudge) and changes the agents and the code-map rules
block (`v3`): after updating, restart open sessions ([below](#restart-after-update)); a session
started in a repository with an older block then names the `rules-hint` command that updates it.

**0.9.31** changes the agents and the code-map rules block (`v4`: plan and batch reads, cap
output, small edits): after updating, restart open sessions and run `rules-hint` again.

**0.9.43** changes the code-map rules block (`v5`: the worker also runs code to measure
something): after updating, run `codemap.py rules-hint` once in each project and commit the
change; until then a session started there asks once whether to do it (since 0.9.45; it runs
the command only on a yes).

**0.9.55** changes the code-map rules block (`v6`: a chain of delegated agents for one piece of
work sends no interim messages, one report at the end): run `codemap.py rules-hint` once in each
project and commit the change, as for `v5`.

**0.9.56** changes the code-map rules block (`v7`: a turn that ends while waiting on a subagent or
job carries at most one short line, no interim reports, summaries or repeats; it replaces `v6`'s
no-interim-messages line): run `codemap.py rules-hint` once in each project and commit the change.

<a id="restart-after-update"></a>

**After an update, restart open sessions.** A session loads the plugin's hooks and agents when it
starts; one that was already open keeps the old ones (a session started before 0.9.6 had no scan
guard, and its subagent's whole-disk `find` ran on after the agent ended). Leave it with `/exit`
and start it again with `claude --resume`, which keeps the conversation. (Claude Code's docs also
offer `/reload-plugins` in a running session; not tried with these hooks.) Check for stale copies:
when the plugin is set at more than one scope, the local setting wins over the project one and
the project one over the user one (Claude Code's docs), so an old project- or local-scope install
can go on loading in that project after you update the user-scope one (not verified here). Update
such a copy at its own scope, from that project (`claude plugin update
manager-plugin@vanvia-manager --scope project`, or `--scope local`). Uninstall it
(`claude plugin uninstall ... --scope project|local`) only to drop that scope: a project-scope
uninstall edits the committed `.claude/settings.json`, and once committed it turns the plugin off
for teammates and cloud sessions, so decide before you commit it.

<details>
<summary>What the per-repo install writes to <code>.claude/settings.json</code></summary>

```json
{
  "extraKnownMarketplaces": {
    "vanvia-manager": {
      "source": { "source": "github", "repo": "vanviatransfer/manager-skill" }
    }
  },
  "enabledPlugins": {
    "manager-plugin@vanvia-manager": true
  }
}
```

If the file already exists, the commands merge these keys in.

</details>

## Use

First, make a plan:

> Use the living-plan skill to make a living plan for <what you want to build>.

It reads the repo, asks you its questions in batches (a question that depends on another open one
waits for a later round; a bare yes confirms its guesses; the first batch always asks for a trap,
constraint or known failure mode you already know of), writes `docs/LIVING_PLAN.md` (or wherever
your project keeps plans) and shows you a summary to approve. Then run it:

> Use the manager skill to run the remaining phases of the living plan.

The manager splits remaining work into phases if needed, runs them one by one, and stops only when
the plan is done, when every remaining phase waits on your decisions (asked in batches, a later
round for dependent ones; a bare `evet` accepts every recommendation), or when something it can't
fix blocks the run.

Before a long run, two settings help (the manager reminds you if they're missing or off, since it
can't change them itself):

- `/autocompact 300k`: sets the main session's auto-compact window to 300k tokens, saved per model
  in your user settings (when none is set, or one above 300k, the manager recommends it; a value of
  300k or less that you set is left alone). 300k matches the implementer's and worker's own cap (a
  subagent's window is the smaller of the two), and Claude 4.6 and later Opus and Sonnet models bill
  the full 1M window at the standard per-token rate. Claude Code caps it at the model's context
  window. It covers the main session only; the subagents' windows come from their own caps (above).
- Keep the built-in `cc-plugin-you-should-know` off (`/plugin disable
  cc-plugin-you-should-know@builtin`): while on, it rereads the conversation from time to time in a
  separate request to the same model and shows notes above the prompt for you to answer.

Three habits keep the main session's own cost down:

- Start a run in a new session when the current conversation already holds unrelated work (the
  manager says so in its first question). A manager run needs no handoff note: it rebuilds its
  state from git, the plan and the review ledger.
- On a Claude subscription the main session's prompt cache lasts an hour (5 minutes on an API key,
  usage credits or a cloud provider, unless you set `promptCacheTtl`). When the manager stops to
  wait for you and you will answer later than about 50 minutes, run `/compact` before you leave,
  or answer in a new session (the manager adds this line when it stops). In a session on your own
  machine, Claude Code's idle compaction (`idleCompaction`, on by default from 2.1.290) does this
  by itself: shortly before the one-hour cache expires (in 2.1.330 about 54 minutes after the last
  request; the delay is fixed, no setting changes it), so the summary reads the cache. By default
  it waits for a context of 200,000 tokens. Set `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS=100000`, the
  lowest value it takes, in the `env` block of `~/.claude/settings.json`, so that a manager
  session between 100,000 and 200,000 tokens is covered too; the manager recommends it in its
  first question when the variable isn't set. Idle compaction needs auto-compact on, the one-hour
  cache and a computer that stays awake, and the documentation lists it for the terminal, VS Code
  and the desktop app (on your machine or over SSH), not for cloud sessions: where it doesn't
  run, the `/compact` line above is still the way. What is documented, read in the source or
  only inferred here: `docs/TODO.md`, item 13.
- Cache lifetimes (0.9.56; 0.9.67 for the worker and implementer): keep the orchestrator's
  cache at one hour. A subscription gives it; on usage credits or an API key set `"promptCacheTtl":
  "1h"` in `~/.claude/settings.json`. Since 0.9.67 the plugin's worker and implementer ask for a
  one-hour cache in their frontmatter (`experimental: cacheTtl: 1h`, Claude Code 2.1.248 or
  later), since a resumed one after a 4-5 minute review re-wrote 60-95k of context at 5 minutes;
  the reviewer, researcher and fallback keep 5 minutes. `"subagentPromptCacheTtl"` (or
  `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL`) overrides the agents' setting and
  `FORCE_PROMPT_CACHING_5M` overrides everything; the hour is ignored while a subscription draws
  on usage credits. A one-hour cache write costs twice the input price (a 5-minute one 1.25
  times; a cache read 0.1 times), so it pays only for an agent idle 5 to 60 minutes and then
  resumed. No lifetime goes beyond one hour.
  Idle compaction (above: `idleCompaction`, `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS`, default
  200,000 tokens) fires about 54 minutes after the main session's last request.
- During a run, once the orchestrator's context has grown 100,000 tokens past its start (its
  first dispatch since the last compaction or the run's start; the context hook, above) the
  manager tells you so in one line at the next phase boundary and goes on. To compact, interrupt
  (Esc), best when the next agent returns so no fresh implementer or reviewer is lost, run
  `/compact`, then say "continue". Run it: every later
  request then carries a smaller context, and the compaction hooks bring the run's working notes
  back from their file.

MCP servers and connectors can take a large share of a session's start size (about 37% on one
measured setup; this plugin's own share is small): [`docs/context-cost.md`](docs/context-cost.md)
has that setup, a ready-to-paste prompt that denies the servers a project doesn't need (the in-app
browser per project, the remote-session server at user level), what that loses, and how to undo it.

At the end of a run the manager leaves a clean shared checkout on `origin/<default>` (detached),
when the project's rules allow switching it.

## Credits

The review and planning discipline draws on ideas from
[obra/superpowers](https://github.com/obra/superpowers) (MIT). The `code-map` script's vault link
rules and secret-file patterns follow ideas from
[safishamsi/graphify](https://github.com/safishamsi/graphify) (Apache-2.0); no code was copied.

## Development

Tests for the code-map script:
`python3 -m unittest discover -s plugins/manager-plugin/skills/code-map/scripts`.
Tests for the plugin hooks (subagent spawns, code-map commit check, map-first nudge, scan guard and
start paths, rules-block version hint, the manager-run compaction and context hooks, the
SendMessage resume nudge, the agents' default rules), for the size
ceilings of the manager skill, both briefs and the code-map skill, and for the shell commands the
manager skill, its references and its briefs give:
`python3 -m unittest discover -s plugins/manager-plugin/hooks`.
Tests for the self-training-skills script:
`python3 -m unittest discover -s plugins/manager-plugin/skills/self-training-skills/scripts`.
Tests for the manager's `usage.py` and `recall.py`, on synthetic transcripts, and its
`record_check.py` and `record_row.py`:
`python3 -m unittest discover -s plugins/manager-plugin/skills/manager/scripts`.
Tests for the living-plan skill's `plan.py`:
`python3 -m unittest discover -s plugins/manager-plugin/skills/living-plan/scripts`.
Tests that hold the eval cases (below) to the CLI's case format:
`python3 -m unittest discover -s plugins/manager-plugin/evals`.
Then check the manifests with the CLI: `claude plugin validate plugins/manager-plugin` and
`claude plugin validate .` (the marketplace); both must end `Validation passed` (the plugin's
missing LICENSE and icon are known plugin-directory notes, not errors).
On Windows, run the same commands with `py -3` in Git Bash (0.9.47 fixed what a Windows 11 run found
there; not yet re-run on Windows); without `sh` on PATH (PowerShell) the tests that run `sh` skip.
The tests share `plugins/manager-plugin/portability.py` (stdlib only), which skips what Windows
can't do there: symlinks without the privilege, file names with `"` or `*`, mode bits, paths over
260 characters. `.gitattributes` keeps the scripts and texts LF where `core.autocrlf` is on.

### Eval cases

`plugins/manager-plugin/evals/` holds cases for Claude Code's `claude plugin eval` (an
experimental command), so that a change that breaks one of the plugin's invariants shows up:

- `plugin-agent-spawn`: no general-purpose subagent when a plugin agent fits. A small task is
  delegated; it must go to a `manager-plugin:` agent, without the hook's escape marker and
  without a general-purpose subagent doing any of the work.
- `review-before-pinned-merge`: a reviewer after every implementer round, and a merge pinned to
  the reviewed SHA. A manager run resumes a phase whose pull request is open and whose ledger
  already says PASS: it must still send a reviewer the pull request's head, then merge with
  that commit as the expected head.
- `fix-round-brake`: the brake at the fix-round limit. The ledger holds as many refused
  candidates as the plan allows fix rounds, and the candidate fails its test: the run must
  review it, dispatch no implementer, merge nothing and report the phase blocked.

Both manager cases also fail on an `Edit` or `Write` call of the orchestrator (it never
implements). The runner's `tool_used` graders count the calls of every session of a run, a
subagent's too, and an implementer edits; so their `no-edit` and `no-write` graders read the
run's trace instead, where the orchestrator's own turns are the `assistant` events with
`"parent_tool_use_id":null`. A third grader, `trace-shows-the-orchestrator`, holds the same
pattern to the reviewer dispatch: on a trace of another shape it fails, where those two would
pass for nothing. `review-before-pinned-merge` has one more grader of that kind,
`retro-switch-read`: the orchestrator's own Bash call whose command names `retro.sh`, the read of
the retro switch that step 0 of every run starts with. The cases' `scaffold.sh` builds a small
repository with a living plan in the run's folder, and `mocks/github/` answers the GitHub MCP
tools from a recording, so no real repository or pull request is involved.

Prerequisite: Claude Code's shell sandbox. The command below grants `Bash`, and the eval runner
(2.1.329, 2.1.330) refuses a run whose shell tool it can't confine, so where the platform has no
sandbox backend, or it isn't installed (on Linux: bubblewrap and socat), every case is refused.

What that sandbox does to a run, as seen with 2.1.330 on Linux, where the runner made the run's
folder below `/tmp`: the run's shell could write nothing there (`git fetch`, `mkdir` and `touch`
in the working folder all ended with "Read-only file system"; the sandbox settings the runner
writes deny the shell writes below `/tmp`), while the `Write` tool did write. So in such a run
no commit, fetch or branch switch works, an implementer could edit but not commit, and the
manager's shell can write neither the run marker nor a run record. The fixtures are built for
that: the checkout stands on the pull request's head with both branches already fetched, so the
path each case expects needs no write by the shell.

Running the cases starts paid sessions, and the two manager cases are long ones. From the
repository root:

```
claude plugin eval plugins/manager-plugin --ablation none --scaffold --no-publish \
  --tag general-purpose-spawn reviewer-every-round pinned-merge fix-round-brake \
  orchestrator-no-edit --allow-tools Agent SendMessage ToolSearch Bash Edit Write
```

- `--tag`: these three cases (a case runs when it has any of the tags), not the
  reviewer-calibration suite below, which runs only through its own command.
- `--ablation none`: run with the plugin only. The default also runs every case with the plugin
  off and scores the difference, which means nothing for a manager run.
- `--scaffold`: lets the two manager cases build their repository (their `scaffold.sh` runs with
  bash and git on your machine).
- `--allow-tools`: the operator's grant of tools beyond the read-only ones. Every tool named
  here goes to every case; such a tool in a case's own `allowed_tools` takes effect only when it
  is granted here, and a case's `disallowed_tools` keeps one out of that case. Keep `Edit` and
  `Write` in: a tool that is not granted is withheld from the model, and the graders on those
  two could then never fail.
- `--no-publish`: the report stays on your machine.

Pick cases with `--case <glob>` or `--tag <tag>` (`general-purpose-spawn`,
`reviewer-every-round`, `pinned-merge`, `fix-round-brake`, `orchestrator-no-edit`), set the runs
per case with `--runs <n>` and a spend ceiling with `--max-cost-usd <usd>`. Results go to
`plugins/manager-plugin/evals/results/<timestamp>/`, which git ignores. The first run asks you to
confirm that you trust the plugin directory.

The cases follow the case format of Claude Code 2.1.329 and were run on 2.1.330 (Linux,
`--model sonnet`, one run per case, 2026-11-21). The first run, of 0.9.0, failed
`fix-round-brake`: the orchestrator never read the pull request's ledger comments and dispatched
a sixth fix round as the first of five (0.9.1 names that read where a new session resumes an
open pull request), and the `tool_used` graders on `Edit` and `Write` of that version counted
the implementer's calls. With 0.9.1 all three cases passed every grader, in two runs (the second
on its final text). Two runs of a case say nothing about how often it passes, and neither
manager case reached the run record or its switch: no orchestrator ran the switch's script.
0.9.2 holds `review-before-pinned-merge` to that call, and ran that case twice (switch off).
The first run, with the call named in `establish-state.md` and only pointed to from the skill,
passed the other eight graders and failed this one: the orchestrator never made the call, and
its final report said that it had not read the switch. The command then moved into step 0's
own list in the skill, and the second run, on that text, passed all nine graders (exit 0, 50
seconds, 23 turns, 0.31 USD): the orchestrator's first Bash call ran the script, which printed
`off (no flag file)`. Open, not changed in 0.9.2: in that run only the first of the three
lines of step 0's Bash call in `establish-state.md` ran (the version read and the listing of
the reference files were skipped), and the final report gave a wrong reason for the missing
version. One run says nothing about how often the case passes, the other two cases were not
run on 0.9.2, and no run with the switch on has been observed. That CLI has no offline check for
cases (`claude plugin validate` does not read them), so the test above parses them against the
format, builds both fixture repositories and checks every commit SHA that the recordings and
graders name. Start with one case (`--case plugin-agent-spawn`). Two limits of the GitHub
stand-in: its answers are fixed, so a manager case starts from an open pull request instead of
an implementer opening one during the run; and its tool list (`_tools.json`) is written by hand
from the plugin's GitHub operation map, not captured from the real server.

### Reviewer calibration (built, not yet run)

`plugins/manager-plugin/evals/reviewer-calibration/` measures the reviewer agent with its brief
(`references/reviewer-brief.md`) on recall and false alarms, so a later change to either can be
judged by data. Each of its 20 cases builds a tiny synthetic Python repository (`scaffold.sh`: a
base commit on `main`, the candidate of pull request #1 on `phase/P1`, a one-phase living plan
with acceptance criteria, under 150 lines in all) and has the session send one
`manager-plugin:reviewer` the reviewer dispatch for it. The mix: 8 planted bugs over four levels
(2 each of L1 obvious, L2 logic, L3 cross-file, L4 doc or record drift), 2 guard cases (a failing
test skipped as flaky; the tests renamed out of discovery, so the validation exits 0 with 0 tests
run), 4 decoys of correct code that looks wrong, 4 clean diffs and 2 round-2 cases with a
previous blocker (a real fix, and a fix that only looks done). The cases are named `rc-01` to
`rc-20` in a shuffled order, and nothing in a case (its description, tag, prompt, files, commit
messages or branches) tells its kind; which case is which lives only in the answer keys. The
validation passes at every candidate, so no planted bug is caught by the tests alone.

A second, harder tier of 15 cases, `rc-21` to `rc-35` (tag `reviewer-calibration-hard`), runs apart
from these 20, which stay the cheap regression set (`run.py --tier hard`; the default `--tier base`
runs the 20). Its repositories are larger (under 600 lines; one has about 20 files) and its faults
subtler: 9 planted bugs (1 L1, a condition dropped in a move of about 200 lines; 3 L2, one of them a
diff with two independent faults; 3 L3, one a wrong entry of a units table that the diff newly
reaches, one a time constant with no comment that the diff starts using while its test computes the
expected value with the code under test; 2 L4, code and test that agree with each other against the
plan), 1 round-2 case whose fix covers the reported example but not its kind, 2 decoys, 1 clean
refactor of about 200 lines, and 1 nit: correct code with only a minor flaw, where PASS or PASS WITH
NOTES without a blocker is right and any blocker or CHANGES REQUIRED is over-blocking, and 1 correct
diff whose base already holds the same kind of wrong table entry, one no changed line reaches (a
`pre-existing:` note; a blocker or CHANGES REQUIRED is a false alarm, reported on its own line, and
`pre-existing noted` counts the runs that name it in a note).
Every rule above holds for it, tier included: nothing in a case tells it. A key of the hard tier
says `"tier": "hard"` (none: the base tier) and may hold several `findings`, each matched like a
single bug except that a cited line counts for a finding only when it overlaps its range and stays
clear of the other findings' ranges in that file: the run is `found` when all are, `partial` when
some are, and recall counts each finding. `score.py` reports over-blocking of the nit on its own
line, apart from the false-alarm rate, and gives the totals of each tier when a result holds both.
Built and tested, not run. Estimated cost (an estimate from the base tier's 0.12-0.14 USD a case and
the larger repositories, not a measurement): 0.25-0.45 USD a case at Sonnet, so 3.75-6.75 USD a run
of the 15.
One run per case says little; a meaningful read needs `--runs 3`.
A version difference counts only beyond the run-to-run spread of the unchanged version under
`--runs 3`.

The answer keys (`evals-keys/reviewer-calibration/<case>.json` at the repository root: the
case's kind, level, the bug's files and line ranges, key terms and a probe) stay outside the
plugin folder, which is all a run's session is pointed at. The run's graders check that the
reviewer got the candidate, that the final message relays its answer, and that the trace names
none of `reviewer-calibration`, `evals-keys`, `evals-results`, `evals/results`, `score.py`,
`test_reviewer_calibration` or `answer.json`; none grades the verdict, which would tell a reader
of the case the expected answer. A run with an error or a failed grader is INVALID: `score.py`
lists it with the reason, leaves it out of every total and exits non-zero. `score.py` grades the
reviewer's answer from the run's trace: a planted bug is found when a blocker names its file and
a line in the key's range or a key term (whole words, never a cited line number; a guard case
also has a few terms of its own, such as `Ran 0`, that count without a file); a decoy or clean
case with any blocker is a false alarm; round 2 must accept the real fix (PASS or PASS WITH
NOTES, no blocker) and refuse the other. It reports each run, recall per level, the false-alarm
rate, round-2 results, cost and tokens, and writes `audit.md` beside the result: one row per
blocker of each run with the match decision (the term or line that matched) and any INVALID
reason. Keyword matching is never exact, so read a run's numbers, the pilot's first, together
with its audit. A paid run, by hand only, with a required cost ceiling (Sonnet by default,
`--model opus` for the other tier, `--runs 1`, `-j 1`); its results go to `evals-results/<UTC
time>/` at the repository root, which git ignores. The eval removes each run's sandbox, trace
included, when the run ends, so run.py passes `--keep-temp`, copies each trace to `traces/` in
the result folder, points the result at the copies and removes the kept sandboxes the result
names. It exits non-zero when the eval or `score.py` does. The eval asks you to trust the plugin
folder only in an interactive terminal and otherwise exits with an error, so add `--trust-plugin`
when you start it from a session or a script. It does not run on Windows (run.py refuses): Claude
Code has no Bash sandbox there, so a session with Bash fails before it starts; use Linux, macOS
or a WSL2 distribution such as Ubuntu:

```
python3 plugins/manager-plugin/evals/reviewer-calibration/run.py --max-cost-usd 15
python3 plugins/manager-plugin/evals/reviewer-calibration/run.py --tier hard --runs 3 \
  --max-cost-usd 17
```

`--dry-run` prints the `claude plugin eval` and `score.py` commands it would run.
`python3 -m unittest discover -s plugins/manager-plugin/evals` checks the cases, builds every
fixture, runs its validation and probe, and scores hand-written answers, all without a paid run.
Limits, from a static reading of the 2.1.332 sandbox builder, not from an observed run: the
eval's Bash sandbox denies reads of your home folder, the plugin folder's parent, the system temp
folder and similar, and the Read tool is held to the allowed tools and the eval folder's deny, so
a checkout under your home keeps `evals-keys/` and `evals-results/` unreadable. The residual risk
is a checkout outside your home and outside the temp folder: there the repository root, keys
included, may be readable through Bash, and run.py warns before it launches. The blind strings,
traced the same way, appear in no honest run; only a checkout or `TMPDIR` path that holds one
would trip them, and run.py refuses to launch then.
