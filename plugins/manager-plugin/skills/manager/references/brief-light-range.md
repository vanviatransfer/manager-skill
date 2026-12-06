# Light-checked range

Read when the dispatch has a `Light-checked since last full review:` range (not `none`). The
changes in `<base>..<end>` landed on the orchestrator's light check, with no reviewer (a small
change to docs, markup or locale files, its validation green). You are the first full reviewer
after them.

**Landing review** (a phase's PR): review the phase's own diff as the brief says. Read the range
too (`git diff <base>..<end>`, `--stat` first) and only note it, unless it holds a real defect
(one of the brief's blocker grounds): then add the note `N<k>. light range: <title> — <file:line>
— <what is wrong> — fix phase`, never a blocker of this PR; the orchestrator makes it a fix
phase. A required validation command that fails because of a change in that range: report it as
`fail, light range: <tests>` with that note only when the same test also fails at `<end>` (the
default head after the last light PR) and you give that evidence; then it does not count against
the current diff. Get it only when a Worktree dir is given: a second worktree at `<end>`
(`git worktree add --detach <worktree-dir>-end <end>`, outside the repo; remove it as
`brief-worktrees.md` says), run the test there. Without a Worktree dir, or otherwise, report it as
a failure of the current diff.

**Run-end audit** (`Living plan: <path>, phase run-end audit (phases <a>, <b>)`): an audit, not a
landing review. `PR` is the last light-checked PR with head branch = the default branch, Base SHA
= `<base>`, Candidate SHA = the default head. Fetch the default branch; never read the diff with
`gh pr diff` or MCP `get_diff` (it shows only that PR). Read each listed phase by its own id, one
by one (`plan.py phase <id>` at the base SHA, as the brief's command), acceptance criteria
included, and review `git diff <base>...<candidate>` against them; validate at the candidate as
the brief says. Your verdict lands nothing and judges no PR: each blocker is a real defect in the
range, and the orchestrator makes it a fix phase with its own PR and review. The brief's
`pre-existing:` note is for a phase PR only: here a real defect stays a blocker.
