# Audit mode

Read by the self-training-skills skill in Audit mode. Bold mode names, step numbers and `<cmd>`
are that skill's.

**Audit** runs only when the owner asks for it: it is never scheduled and is not part of `due`.
It works in the repository it runs in and proposes; it changes nothing on its own.

Scope: the project's `CLAUDE.md`, `AGENTS.md`, `.claude/CLAUDE.md`, `.claude/rules/*.md`, the
files they import with `@path`, and its own skills (`.claude/skills/*/`). Out of scope, never
changed: plugin-owned text (the rules-hint line ending in
`<!-- manager-plugin:self-training-skills -->`; the code-map block, every line from
`<!-- manager-plugin:code-map:begin` through `<!-- manager-plugin:code-map:end -->`, and its
single-line form `<!-- manager-plugin:code-map: the code-map block comes via @AGENTS.md -->`),
plugin skills, personal `~/.claude` files, hooks and scheduled tasks. The code-map block is
rewritten on the next map refresh, so an edit there is lost and a broken marker fails the
refresh; a duplicate between it and a project rule is never fixed by deleting the project's copy.

1. **Size.** Measure each `.claude/skills/*/SKILL.md` in characters. Flag one over about 14,000
   characters: that is an estimate of the 5,000-token cap on what is re-injected of a skill after
   a compaction, not a measurement, and the finding says so. For each flagged skill, propose a diff
   that moves its binding rules into a short block at the top of its body.
2. **Rules only in references.** List the binding rules that live only in a skill's `references/`
   files: a file read during a session is summarized at compaction, not re-injected, so such a
   rule can be lost. A list, not a diff.
3. **Duplicates and conflicts.** List duplicate or conflicting lines across `CLAUDE.md`,
   `AGENTS.md`, `.claude/CLAUDE.md`, `.claude/rules/*.md`, their `@path` imports and the project
   skills, each with its evidence (file:line of every copy) and a proposed fix. Call nothing
   "unused" without records: only marked worker skills have records (`<cmd> stats`); for
   anything else, say there are no records to tell.
4. **Report.** One page of findings, numbered so the owner can choose per item, each with its
   evidence and the proposed change. End the turn.
5. **Apply.** Change nothing without the owner's approval of that item; an approval covers only
   the item it names. Approved changes land as in Train, step 8 (checkout check as in Train,
   step 7; a PR with an independent reviewer), whose reviewer checks only the hard limits,
   evidence, project-rule conflicts and the required validation (`<cmd> check`, size budget and
   `records:` only for a marked worker skill). Never propose or apply a change that weakens a
   project rule (**Hard limits**): such a finding is dropped, not offered.
