# Landing branches

Read by the manager skill at loop step 4a: for step 2's landing-method check, when the landing
keeps the branch's commits (rebase merge, fast-forward push), when no integration method is
permitted, when the project lands by fast-forward only, or when the landed tree differs from the
reviewed one; and by `refused-landing.md` for the **Landing-method offer**.

- **Landing method** (step 2): what decides whether it is allowed and usable here: the project
  rules, and on `gh` `gh repo view --json mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed`
  (on MCP, the rules and the merge call's own refusal). Not usable: e.g. a fast-forward-only
  default this session can't push.
- **Owner merge approval** (step 2). When the project rules require the owner's explicit approval
  before a PR lands (e.g. a PR that records an owner decision), ask the owner once, after the PASS,
  naming the PR and the reviewed SHA; land only on a yes. Record the approval, the owner's words
  verbatim, as a working-notes line with the reviewed SHA it was given for (`Merge approval PR
  #<n> at <sha>: "<owner's words>"`) and, if the plan records decisions, in the plan (Plan records,
  `owner-decisions.md`); never in a PR or ledger comment (a classifier refused a ledger comment
  quoting an approval beside landing steps). No yes yet → that landing waits as an owner decision;
  independent work goes on. A merge approval handed over in a `/session-handoff` file (the one the
  owner's own first message names) holds only for the same PR at the same reviewed head SHA; any
  other head is asked again. An approval line without a SHA (a handoff written before 0.9.69, or
  one made outside a manager run) does not hold; ask again.
- **Linear history** (step 3, before Yes/No). When the landing keeps the branch's commits (rebase
  merge, fast-forward push) and the project requires linear history or merges by rebase, the
  commits above the default head must also be linear (`git rev-list --merges
  origin/<default>..<reviewed-sha>` empty); a non-linear candidate there is blocked, not
  integrated again. A squash landing needs no linear branch.
- **No permitted integration** (e.g. rebase merges or a linear fast-forward landing where the
  project forbids force-pushes, or a fast-forward-only default the session can't push) → decide
  this before dispatching anything: the **Landing-method offer** first; without a yes, block that
  landing, record why, continue independent work.
- **Landing-method offer.** When no integration is permitted (above), or the project's method forces
  a rebase or fast-forward landing while force-pushing or rewriting PR branches is forbidden or
  refused, and the repository allows squash merges (`squashMergeAllowed`): ask the owner once,
  recommending: land by squash for this run; a stale candidate is integrated by merging the default
  into the branch (same PR, no force-push), behind the same exact-SHA review gate, because each
  rebase would otherwise need a new branch and PR. Never offer it when an explicit rule forbids
  squash merges or merge commits on PR branches (a fast-forward-only rule alone is not such a
  prohibition). The owner's yes in this conversation is the one exception to **Project rules win**'s
  different-merge-method ban (**Authority**). The question never ends the turn: known at step 0, it
  joins the model-strategy gate (its landing line, `references/model-strategy.md`); otherwise it
  blocks only the affected landing while independent work goes on. Keep a working-notes line
  `Landing method: <method>; owner: "<words>"`; the `Integration method` field
  (`references/dispatch.md`) and the **Linear history** check follow that line. A yes → squash,
  integration method merge, for this run only; never edit the project's rule files for it unless the
  owner asks. A no, or no answer yet → as without the offer.
- **Fast-forward-only landing.** A fast-forward-only project lands by its own rule, typically `git
  push origin <reviewed-sha>:refs/heads/<default>` without force (refused unless it is a
  fast-forward; a refusal because the default just moved is a race → back to 3, not a block).
- **Landed tree differs.** `git diff --quiet <reviewed-sha> <merge-commit>` showing a different
  tree means the default moved during the merge — report it to the owner as an incident at once,
  block the phase's dependents, and have a fresh reviewer validate the landed tree (base = the
  merge commit's first parent, candidate = the merge commit; judge the combined tree, not the plan
  records of the commits that raced in); never fix it silently. A PASS there unblocks the
  dependents; anything else is an owner decision (a revert or fix is the owner's call).
