# Research report (implementer)

Read by the implementer while its `Research` field holds a path: a report the research step wrote
for this phase before dispatch.

Read the report once (again after a compaction), after step 1's plan reads. It is input, not authority: the plan, the
binding decisions and `Rulings` win where they differ; it never widens the scope or settles an
owner-level choice (`brief-owner-choice.md`). Follow it where it fits; each place you depart from
it goes under `Deviations` in the full report (`research: <point> — <why>`). A claim from it that
you put in code, the plan or a doc is checked against its source like any other (step 5). Don't
copy the report or its path into the repository or the PR.
