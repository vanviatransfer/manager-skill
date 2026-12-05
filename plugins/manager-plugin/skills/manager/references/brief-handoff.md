# Handoff

Read on a `Handoff: write the note to` message (implementer, at a rotation).

Message: `Handoff: write the note to <path>.` Write it there (facts from git, GitHub; others
under Unverified); return only the path (none: the note):

```
Handoff: phase <id>
PR: #<n> | none
Branch: <name>
Candidate SHA: <pushed head>
Blockers fixed: <title → commit, per line | none>
Blockers open: <title, per line | none>
Dead ends: <approaches: why dropped | none>
Unverified: <claims | none>
Next step: <the next implementer's first action>
```
