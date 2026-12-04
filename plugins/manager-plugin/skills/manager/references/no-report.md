# No report from an implementer

Read by the manager skill at loop step 2 when an implementer ends with no report at all (an error,
a crash, a stop or a usage limit).

No report also covers two cases that look like an ending: a resume the harness refuses because the
agent "was stopped and won't be resumed" (an interrupt, e.g. the owner's stop button), and an agent
that ends `completed` with no hand-back or report and an empty output file. Neither is ever
counted as done. Any replacement below gets the same brief file.

After an interrupted orchestrator turn, before acting: check which in-flight agents are still
alive (ListAgents, or one resume each); in the reply to the owner (an interrupted turn is the
owner's question, SKILL.md **Talking to the owner**), say which stopped and what each relaunch
will be, then follow this file for each stopped one.

Resume it once (skip this when the harness says it won't be resumed). If that
fails, judge from facts, not its last words. Fetch `<branch>` (`github-backends.md`, **Fetching a
branch**), then the shared checkout:
a dirty tree (whoever left it) or local commits on no remote ref (`git log --oneline HEAD
--not --remotes`; also `<branch>` if it exists locally) → never discard them; every phase shares
this checkout, so stop the run and report it (**Stop conditions**). Otherwise, the remote branch
and the PR:
- an open PR whose head is a new candidate (not the one last reviewed) → step 2's fact checks,
  then a fresh review (previous blockers by title, as in 4b);
- a remote branch with no open PR, or one whose head was already reviewed → a replacement
  implementer on it (its own step 3 continues from the remote branch), with its `Fix round` field
  if it ended mid fix round (4b);
- no remote branch → nothing was delivered: restart step 1 (new base SHA = current default head).
At most one such replacement or restart per phase: if that agent also ends with no report, do the
same checkout check, then treat the phase as an environment failure (move on to independent work,
unless **Sequential phases** says stop). A usage limit that persists is an environment failure
(**Stop conditions**), not a reason to keep dispatching.
