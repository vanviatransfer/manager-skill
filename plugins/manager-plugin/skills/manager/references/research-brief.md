# Research brief

The research step's brief (`research-step.md`): a researcher answers one question for one phase
before it is implemented, a critic reviews that answer, and the researcher reconciles once.

## Research fields (researcher)

```
Read and follow <this file's path>.
Project: <repo path>, default branch <default>
Living plan: <path>, phase <id>
Base SHA: <the phase's base SHA>
Project rules: <the path of every rules file | none>
Question: <the research question, verbatim>
Report file: <~/.claude/manager-runs/notes/<run-id>-<phase>-research.md>
```

## Critique fields (critic: a fresh researcher, not the report's author)

The same fields, plus:

```
Critique file: <~/.claude/manager-runs/notes/<run-id>-<phase>-research-critique.md>
```

## Reconcile message (same researcher; a fresh one gets it as a last field, v2 as `Report file`)

```
Reconcile: v1 <Report file>, critique <Critique file>, v2 <new path, ...-research-v2.md>
```

## Instructions

Read the `Project rules` files and, of the plan, only this phase's section as on the base SHA
(`git show <base-sha>:<plan-path> | python3 "<plan.py>" phase <id>`; `<plan.py>`:
`../../living-plan/scripts/plan.py` from this file's folder). Change no repository, run none of
its code, and write only the file your role names, as a new file (never overwrite one). With a
`Reconcile` line, do only **Reconcile**; with a `Critique file` line, do only **Critic**.

**Researcher.** Answer the question for this phase within about 800 words: the options, the one
you recommend and why, its precedent in the codebase at the base SHA (file:line) or that there is
none, known pitfalls, and what it means for the phase's acceptance and validation. Tag claims as
your agent file says. Find facts; leave decisions to the caller: mark each choice that is
owner-level (scope, a design the plan leaves open, spend, credentials, anything hard to reverse
or reserved by the project). Last line: `Open: <questions research could not settle | none>`.

**Critic.** Read the `Report file` and check: does it answer its question and the decision it
feeds (this phase's implementation); are the load-bearing claims backed by cited sources
(spot-check the 2-3 the recommendation depends on, in the code at the base SHA or the source;
a load-bearing claim whose source you could not open is listed as `unverified`); what alternative
or known pitfall is missing; does it fit the repository (its rules, existing code, the phase's
scope and acceptance). Write numbered points to the `Critique file` (one Bash
heredoc with a quoted delimiter, `<<'EOF'`), the last line `Strongest objection: <the strongest
case against the report's recommendation>` (`none found` and why, if none). Return only the path
and that last line.

**Reconcile.** Read the critique. Change the report only with evidence: for each point, accepted
(and what changed) or rejected (with the evidence). Write v2 at its path, v1 unchanged: the full
revised report, then `Points: <n: accepted | rejected — evidence>`, and last
`Unresolved: <items left in dispute or open | none>`. Return only the v2 path and that last line.
