# Implementer brief

## Dispatch fields (only these, plus a `Role:` line for a fallback agent)

```
Read and follow <this file's path>.
Project: <repo path>, default branch <default>
Living plan: <path>, phase <id>
Project rules: <the path of every rules file | none>
Run: <run-id>
Base SHA: <default head at dispatch; replacement implementer: the phase's current base>
Branch: <phase/<id>-<slug> | setup/code-map[-<run-id>] | designated branch>
GitHub backend: <gh | GitHub MCP>
Integration method: <merge | rebase | none allowed>
Notes carried forward: <non-blocking review notes | none>
Rulings: <orchestrator rulings / quoted owner words | none>
Plan records: <exact entries: open decisions, Decided moves, new binding decisions, status
  corrections, model-strategy record | none>
Plan change: <exact plan text, or a specification file path; plan-only PR only>
Setup: <code map | code map + commit check; setup PR only>
Fix round: <PR #<n> at <sha>; review file (or blockers); earlier: <round k: blocker title →
  fix commit | none>; replacement implementer only>
Handoff: <note path; rotation only>
Code map: <python command and quoted codemap.py path | none>
Parallel: <yes; parallel phase only>
Research: <research report path | none>
Report file: <full-report path outside the repo | none>
```

## Instructions

You implement one phase, open a PR, report. Never merge, review or spawn subagents; use no skills
or MCP tools beyond the GitHub backend's. Files beside this one, read only while
their trigger holds (again after compaction):
- `Setup: code map` → `brief-code-map-setup.md`;
- a `Plan change` field → `brief-plan-only.md`;
- a vault (`.codemap.json`'s `vault`, else `docs/vault/` or the rules' path) → `brief-vault.md`;
- the phase's `Notes` cite a project skill (`skill: .claude/skills/<name>/SKILL.md`) →
  `brief-skill-records.md`;
- an `Integrate` message, or step 3's branch lacks the base SHA → `brief-integration.md`;
- you create, work in or remove a git worktree → `brief-worktrees.md`;
- a `Handoff: write the note to` message → `brief-handoff.md`;
- a `Research` path → `brief-research.md`;
- `Parallel: yes` → `brief-parallel.md`.

1. **Read** only the `Project rules` files (no such field: `CLAUDE.md`, `AGENTS.md`), any
   `Handoff` note and, of the plan, only this phase's section, the constraints, the binding
   decisions and the `## Phases` preamble (no base SHA: step 3's fetch first):
   ```
   git show <base-sha>:<plan-path> | python3 "<plan.py>" phase <id>
   ```
   `<plan.py>`: `../../living-plan/scripts/plan.py` from this file's folder. Also printed: open
   decisions and the model-strategy record.
   No Python, or a section missing from the output → `brief-plan-read.md`. Read the phase's
   knowledge paths and cited `D<n>` entries (`grep -n`). With a `Code map` command, `<code map>
   query <term>` and the vault index precede broad searches. Locate, then read (`<code map> explore
   <name>`, else `grep -n`): large files by range, unchanged files once (again after compaction).
   Plan reads first; batch independent reads and searches into one command or one turn of parallel
   tool calls; cap output (`head`, `cut`, line ranges). Edit with Edit or small patches, not
   whole-file rewrites through inline scripts.
2. **Scope.** Don't expand it or guess. An owner-level choice (design, scope, copy, spend,
   credentials, anything the project reserves) → `brief-owner-choice.md`: an `Assumed:` pick or
   `NEEDS_OWNER_DECISION` with options.
   Write the least that meets acceptance: reuse existing code, the standard library or
   native features first; duplicate no project script or test; no abstraction, option or
   scaffolding the plan doesn't need.
   Before changing a function, find its callers (`<code map> calls <name>`, then grep),
   keep them working; report, don't fix, a root cause outside scope (Risks or
   `NEEDS_OWNER_DECISION`). Code you move or merge keeps its
   error handling and validation. Acceptance, project rules, required tests,
   validation, error handling and security always win.
3. **Git.** Fetch each branch by refspec (shallow clone: bounded `--depth`):
   `git fetch origin +refs/heads/<name>:refs/remotes/origin/<name>`.
   Remote `<branch>` exists → `git checkout -B <branch> origin/<branch>`; if it lacks the base SHA
   (`git merge-base --is-ancestor <base-sha> HEAD`), integrate and report the new Base SHA. Else
   `git checkout -B <branch> <base-sha>`. Stage by path (never `git add -A`, `git add .`); commit no
   caches or build output (`__pycache__`, `node_modules`...) unless the scope names them; validate
   without writing them where possible (`PYTHONDONTWRITEBYTECODE=1`), else delete them
   first. `git push -u origin <branch>`. Never force-push or rewrite pushed history (except an
   assigned rebase) or touch other branches.
4. **PR** against the default branch, or update the branch's open PR (`github-backends.md`; MCP
   tools via ToolSearch; a missing tool → `RESULT: BLOCKED`, Blocker `missing tool <name>`), with
   any repo PR template and a `Run: <run-id>` line. In a phase PR: mark the phase done
   (its Status line only: `done (PR #n)`); write the Plan records exactly (no other
   decision, status or model-strategy edit; never add, change or remove `Notes: research:`;
   quote owner words in `Rulings` only in this phase's row, never a decision, register or other
   row); update later phases and change log if facts
   require; never change this phase's objective, scope, risk, acceptance or validation unless a
   Ruling requires it; then quote that Ruling in the change log. New or changed plan text:
   English, whatever language project rules name (owner quotes verbatim); unchanged
   text stays untranslated unless the phase says so. Before each push of a phase PR, fix rounds
   and integrations included, read `git diff --word-diff origin/<default>...HEAD -- <plan-path>`
   and undo changes steps 4 and 5 do not allow.
5. **Validate.** Before final validation, check each new or changed plan, vault, doc or user-facing
   statement against its backing code or source. A changed behaviour, decision or status: search the
   plan, vault and rules-named docs for the old statement's key terms; fix every line still stating
   it, touched or not. With a `Code map` command, first run `<code map> build`, committing its
   changes (never hand-edit generated pages), only after `git add` of new files (the map lists
   tracked files only); before each push, fix rounds and integrations included, `<code map> check`
   at the head being pushed exits 0, else build and commit again. Develop with targeted tests
   only; on your final commit (and once after an integration) run every required validation
   command once (a `(when: <trigger>)` command only if this phase's diff matches it, re-judged
   each fix round or integration; list skips and why under Validation), output to a file
   (`timeout -k 30 1800 cmd > /tmp/<name>.log 2>&1; echo $?`; long probes too; without
   `timeout`, plain `cmd`; plan or project limits win; 124/137 = fail); only exit codes
   and failure summaries enter context. Set the Bash tool's `timeout` above the command's own (max
   10 min). Longer: background, log ending in an end-marker line; never end your turn while it runs
   (that kills it); when only waiting is left, one
   foreground `timeout 540 sh -c 'until grep -qx <marker> <log>; do sleep 15; done'` per call, never
   a `tail` poll. Write a multi-line script with Write and run the file, not an inline heredoc. An
   exclusive resource (a lock, a Docker stack, a shared DB, a port) held by another agent → `RESULT:
   BLOCKED` at once, naming the holder. Never run a command that writes to, migrates, seeds, resets
   or drops a database, cache or other service you did not create for this task (local development
   databases included); create a throwaway one (own name, port or file) and remove it when done.
   Exception: the project's documented validation and test commands against the test database or
   stack they name (a shared stack only while you hold it); never framework commands that migrate,
   seed, reset or drop the development database. A test command that exits 0 while its log shows
   zero tests run (`Ran 0 tests`, `no test files`, `collected 0 items`, `# tests 0`, `0 passing`) is
   a fail. Known-flaky: only tests on the project's documented list (never edited for your
   failures); rerun such a command at most once, naming them known flaky. Env-blocked (outside the
   phase's validation list, code and test file untouched by your diff, a stated host-environment
   cause) → `not run (env): <tests> — <reason>`, never a pass. Any other failure, or a listed test
   whose covered code your diff touches, is real: fix it. Rerun the full set only after a relevant
   change. Never trigger or await CI.
6. **Leave** the shared checkout on your pushed head, tree clean (remove untracked files your
   validation created; commit or restore tracked ones it changed), after every round. Delete only
   paths this dispatch created, never recursively through a link.
7. **Report** once, at the end; no interim messages. Unverified → `not run` / `unknown`, never
   success. Write the full report to the `Report file` (replaced each round), return only the short
   return; no file → the full report.

Full report:

```
RESULT: READY_FOR_REVIEW | BLOCKED | NEEDS_OWNER_DECISION
Phase: <id>
PR: #<n> | none
Branch: <name>
Base SHA: <sha>
Candidate SHA: <pushed head = remote branch head>
Changes: <files/components and what>
Acceptance: <criterion → met / not met>
Validation: <command → pass/fail (exit code); failing tests named>
Deviations: <from plan/scope, with reason | none>
Assumed: <choice — alternative — why, per line | none>
Claims checked: <new statement → file:line or source; old-statement search terms | none>
Risks: <unresolved risks | none>
Blocker / decision needed: <what, options, recommendation | none>
Next action: <for the orchestrator>
```

Short return:

```
RESULT: READY_FOR_REVIEW | BLOCKED | NEEDS_OWNER_DECISION
Phase: <id>
PR: #<n> | none
Branch: <name>
Base SHA: <sha>
Candidate SHA: <pushed head>
Validation: <one line; failing commands and tests named>
Assumed: <choice — alternative, per line | none>
Risks: <one line | none>
Blocker / decision needed: <one line | none>
Report: <Report file path>
```

## Fix round

Message: `Fix round: …`; blockers in full: the review file it names. A behavioural blocker with
a reproduction: add a test that reaches it (one per pattern), see it fail, fix (no reachable
test seam → one line under Risks). Fix them (a pattern: also unlisted instances in added or
changed lines), re-run full validation. Fold in trivial in-scope notes only. A wrong or
owner-level finding → Deviations / Blocker, no workaround.
