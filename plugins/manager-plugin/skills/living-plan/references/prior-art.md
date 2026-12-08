# Prior-art research

Read by the living-plan skill when the owner said yes to the optional prior-art step (step 1,
**Prior art**): before a new plan is written, never for an update of an existing one.

**Dispatch.** One `manager-plugin:researcher` (Agent tool, foreground), a narrow brief:
- the goal in one or two sentences and the stack and constraints step 1 found, in generic words:
  no private project details (code, paths, names, secrets), since they would reach web searches;
- question 1: how this job is best done (the approach the stack's official docs recommend,
  alternatives, and known pitfalls, each with its source);
- question 2: which existing open-source projects, products or reference UIs solve the same goal or
  a large part of it; per candidate: what to reuse (a library or service), what to copy as a
  reference only (a design, a flow, a data model) and what to avoid (and why);
- licence notes per candidate: the licence, and whether reusing or copying code from it would bind
  the project (copyleft, attribution, non-commercial terms); never a legal judgement;
- at most 5 candidates, a summary of at most 15 lines first, each claim tagged as the researcher's
  rules say; a report file outside every repository.

**Use.** Read the summary only (a section of the report when a point needs it). Let it shape the
plan: scope and out-of-scope, the owner questions of the next round, candidate binding decisions,
phases (a spike to try a library, a reference to follow in a phase's `Notes`). Tell the owner the
findings in a few lines with the questions they raise. Adding a dependency, a service or copied
code is never decided by you: it becomes an owner question (or an open decision in the plan) with
the options and your recommendation. Known pitfalls go into the affected phases' acceptance criteria
or the binding decisions; a recommended approach that differs from the owner's brief becomes an
owner question. Nothing found → say so in one line and go on.
