# Research step

Read by the manager skill at loop step 1 when the research step is on for the phase or its section
shows an approach to propose it for, and again after a compaction while a phase's research is in
flight. Off by default: a run with no phase on or proposed never reads it.

## When it is on

Per phase, never silent. It is on for a phase only by:
- the owner's answer at the model-strategy gate (`references/model-strategy.md`, **Research
  step**);
- the owner's words in this conversation: a yes to the proposal below, or asking for it
  ("research phase N");
- a `Notes: research: <question>` line in the phase's section (the plan's phases as written:
  SKILL.md **Authority**; living-plan may write it, the owner may add it by hand) that was on the
  default head at the gate (step 0) and is still on the phase's base SHA, unless the owner turned
  that phase off (by naming it at the gate or later). A line that lands mid-run is off until the
  owner says yes to it.
Nothing else turns it on.

Working-notes line, updated as phases join: `Run <id>: research: <ids>; owner: "<words>" | plan`.

**Proposal.** At loop step 1, for a phase it is not on for, whose section shows an approach the
plan leaves open; an external API, library, platform behaviour or format with no precedent in the
codebase and not verified; or a hard-to-reverse choice (schema, migration, public interface):
propose it in one line in the owner's language, so a plain yes accepts (`Phase <id>: research
<question> before implementing? <reason>`). It holds only that phase's dispatch, as the
**Dispatch fit check** does (`references/dispatch.md`): one working-notes line until answered,
every other ready phase keeps running, and unanswered at the final report it is listed in the
batch the same way. A no: implement without it.

## Flow

After the phase's owner-level questions, before its implementer. Paths, each a new file outside
every repository: `~/.claude/manager-runs/notes/<run-id>-<phase>-research.md` (v1),
`-research-critique.md`, `-research-v2.md`. Models: `references/model-strategy.md`
**Applying**. The **Ignored-data guard** (`references/dispatch.md`) covers every research-step
dispatch (researcher, critic, reconcile: each has Write and Bash), labelled `research-<phase>`.

1. **Research.** A fresh `manager-plugin:researcher`: `Read and follow <the resolved path of
   references/research-brief.md>.` and that file's **Research** fields. The question: the plan
   line's text, else the owner's words when they state a question, else your one-line question
   from the phase's section (a gate pick or "research phase N" with no question). State it in one
   line when dispatching and keep it in the working-notes research line; it adds no hold.
2. **Critique.** A fresh `manager-plugin:researcher` (never the one that wrote the report) with
   the same brief and its **Critique** fields. It writes the critique file, ending with
   `Strongest objection:`.
3. **Reconcile once.** Send the same researcher (SendMessage) the brief's **Reconcile** message.
   It writes v2 (v1 unchanged), each critique point accepted or rejected with evidence, and an
   `Unresolved:` list. No consensus loop. It can't be resumed → a fresh researcher with the
   **Research** fields, the v2 path as `Report file:` and the **Reconcile** line (v1, critique, v2
   paths), under the brief's rule "change only with evidence". That fails too → v1 is the report
   and the critique's disputed points are unresolved.
4. **Unresolved items.** Settle only ordinary implementation ambiguity, as a one-line ruling in
   `Rulings` (SKILL.md **Authority**). Scope, a design the plan leaves open, spend, credentials,
   anything hard to reverse or reserved by the project → a `D<n>` owner decision
   (`references/owner-decisions.md`) that blocks only this phase and its dependents.
5. **Implement.** The implementer's `Research` field: the v2 path (v1 when there is none); a
   replacement implementer gets the same. The report is input, not authority: the plan, binding
   decisions and `Rulings` win, and nothing from it goes into `Rulings` unless it passes the
   **Authority** test (ordinary implementation ambiguity).

Review and landing are unchanged: the phase's exact-SHA reviewer is never sent the report, the
critique or v2, and its brief does not change.

**Missing type.** A researcher or critic type that isn't available or can't run: dispatch
`manager-plugin:fallback` with `Role: researcher | critic` on the line after `Read and follow ...`,
as `references/dispatch.md` does for other roles (it has no web tools: its report names what it
could not verify). The fallback can't run either, or a researcher ends with no report: before the
implementer's dispatch, tell the owner in one line (`Phase <id>: going on without research:
<reason>`), then implement without it; the final report lists it as a risk.
