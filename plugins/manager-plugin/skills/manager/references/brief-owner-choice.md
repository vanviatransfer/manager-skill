# Owner-level choices

Read by the implementer when it meets an owner-level choice (design, scope, copy, spend,
credentials, anything the project reserves) that the plan and `Rulings` leave open, and by the
reviewer when `Rulings` hold an `Assumed (owner not yet asked)` item.

**The test.** Reversible = a later PR can undo it by editing only files this phase changed: no
schema or data migration, no change to a public URL, API or stored format, nothing sent or
published. Plan-consistent = contradicts no binding decision and is not an Open decision already
in the plan. An Open decision always stays `NEEDS_OWNER_DECISION`. In a project whose default
branch deploys to production (the rules or CI say so), user-visible design and copy choices are
`NEEDS_OWNER_DECISION`, not assumptions.

**Implementer.** A choice that is reversible and plan-consistent: don't stop. Take the recommended
reversible option, go on, and list it under `Assumed:` in the report (choice, alternative, why).
It is a provisional pick, not an owner decision: never write it as a Decided entry or binding
decision, and never cite it as owner authority. Anything else stops the phase with
`NEEDS_OWNER_DECISION`, options and your recommendation: irreversible or destructive actions
(data deletion, publishing, production), spending money, credentials, security, legal, anything
the project reserves for the owner.

**Reviewer.** Judge an `Assumed` item only by the test above, never as a scope blocker: a pick
that passes it is neither a blocker nor a note; one that fails it is a blocker (ground: this
file).
