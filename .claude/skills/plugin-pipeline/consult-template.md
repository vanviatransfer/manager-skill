# Consult brief template

This template has no field for the orchestrator's view; do not add one.

You are consulted read-only: do not edit, commit, push, or touch the working tree, and write
no file; answer in your reply. Check claims about external behaviour (Claude Code, docs, APIs)
on the web.

## Question

<the single question to answer>

## Inputs

<paths to the original inputs: retro or research outputs, the owner's idea as stated>

## Code at

<origin/main SHA>. Read files with `git show <sha>:<path>`; do not check out or modify the
working tree.

## Rules files

<paths to the project rules and plugin files that bind the answer>

## Output

Within <word limit> words:
- Verdict: one line.
- Recommendation: what to do, and what not to do.
- Risks.
- Checked facts, each with `file:line` at the SHA above or a source URL, kept apart from opinion.
- Final line: `Strongest objection: <the strongest case against your recommendation>`, or
  `Strongest objection: none found - <why>`.
