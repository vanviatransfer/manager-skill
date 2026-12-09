---
name: second-opinion
description: Use when about to ask the user a costly or hard-to-reverse decision, one they asked the best way for, or one a research report feeds; offer a blind second opinion once, in one line a yes accepts. Never for lookups, reversible, cosmetic or settled decisions, a repeat consult, every question round, or inside a manager phase.
---

# Second opinion

One independent consult on one decision: a fresh read-only agent answers the question without
seeing the session's view, then weighs that view once. The user still decides.

## When

- Offer it in one line a yes accepts, at most once per decision, and only when the session is
  about to ask the user a decision: one that is costly or hard to reverse, one the user asked the
  best way for, or one a research report feeds. A hard task alone is no trigger.
- Never for lookups, reversible or cosmetic choices, a decision already made, a second consult on
  the same question, every question round, or inside a manager phase (a manager run offers it
  only in its owner batch: the manager skill's owner-decisions reference, **Asking the batch**).
- Cost, said in the offer: one fresh subagent that reads the rules and inputs, plus one resume.

## Procedure

1. **Inputs as produced.** Save them to files outside the repository (the session scratchpad, or
   a temp folder): the user's words as stated, a research report as produced. Never a summary.
2. **Sealed view.** Before dispatch, write the session's own view (its answer and why) to a
   scratch note. It never goes into the consult brief.
3. **Consult.** Fill `references/consult-template.md` (next to this file), save it to a file next
   to the inputs, and dispatch one line, "Manual review (a consult): read the brief at <path>
   and follow it exactly.", to a fresh `manager-plugin:reviewer`, or a fresh
   `manager-plugin:researcher` when the load-bearing claims are web sources. State the question
   neutrally; pass the inputs by path; never the session's view or a paraphrase of it.
4. **One reconcile.** After the answer, send the sealed view to the same agent (SendMessage):
   compare, and change the verdict only with evidence. Tell it to answer the reconcile in its
   final message (verdict, changed or not, and why) and to leave the first answer file
   unchanged. If a resume is unavailable or cold, give a fresh agent of the same type the
   consult's output and the sealed view, under the same rule.
5. **To the user.** One recommendation; for a hard-to-reverse decision, ask the user's own view
   first with no recommendation shown, then show the recommendation after the answer (as
   owner-decisions **Asking the batch** does).
   Any disagreement left after the reconcile goes to the user with the recommendation, both
   positions side by side: the options, the recommendation and one line `Strongest case for <the
   other option>`. For a hard-to-reverse decision, show the options alone and ask the user's view;
   only after the answer show the recommendation and the `Strongest case` line. No consensus loop
   and no tie-break consult: the user is the tie-break.

## Research consult

When the input is a research report, the consult also checks: does the report answer the
question it was given and the decision it feeds; are the load-bearing claims backed by cited
sources (spot-check the 2-3 the recommendation depends on); what alternative or known pitfall is
missing; does it fit the repository; the strongest objection. List these in the template's
**Research checks**.
