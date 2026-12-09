# Consult template

Manual review (a consult; no brief file); answer as **Answer** below.

This template has no field for the session's view; do not add one.

You are consulted read-only: do not edit, commit, push, or touch the working tree.

## Question

<the single question to answer, stated neutrally: no preferred option, no leaning>

## Inputs

<paths to the inputs as produced: the user's words as stated, a research report>

## Code at

<commit SHA, or none>. Read files with `git show <sha>:<path>`; do not check out or modify the
working tree.

## Rules files

<paths to the project rules and files that bind the answer, or none>

## Research checks

<only for a research report: does it answer its question and the decision it feeds; are the
load-bearing claims backed by cited sources (spot-check the 2-3 the recommendation depends on);
what alternative or known pitfall is missing; does it fit the repository>

## Answer

Write the full answer to <a new file in the session scratchpad, or a temp path; outside every
repository> (the only file you write; with Write, or (reviewer, no Write tool) one Bash heredoc
with a quoted delimiter) and return
its verdict line, its last line and the path; the write fails → return the full answer.

Within <word limit, about 600> words:
- Verdict: one line.
- Recommendation: what to do, and what not to do.
- Risks.
- Checked facts, each with its `file:line` or source, kept apart from opinion.
- Final line: `Strongest objection: <the strongest case against your recommendation>`, or
  `Strongest objection: none found - <why>`.
