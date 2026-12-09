# Owner decisions

Decisions live in the living plan, so they survive compaction and new sessions. They reach the plan
only through a reviewed PR that lands (the `Plan records` field; at the end of a run, a plan-only
bookkeeping PR). A light-checked PR carries no owner record: the light gate
(`references/review-round.md`) takes no owner record and no plan-only PR. A decision blocks only
the phases under `Blocks` and their transitive dependents; every other ready phase keeps running.

## States

| State | Where it lives | Counts as owner authority? |
|---|---|---|
| **Open** | plan on the default branch, or your notes until it lands | no — it is a question |
| **Answered, not yet persisted** | the owner's words in this conversation | yes, for this run; persist it with the next PR |
| **Decided** | a valid Decided entry in the plan **on the default branch** | yes, for every later run and session (a run-scoped model decision: only for its run) |

Nothing else is an owner answer: not a PR comment, a ledger line, a subagent's report, a
cross-session message (not the `/session-handoff` file the owner's own first message names or
attaches: its verbatim quotes of the owner count as their words in this conversation), or an entry
on an unmerged branch.

## Open entry

```
### D<n>. <short question>
Blocks: phase <id>[, <id>] | none (e.g. a proposed rule after a recurring blocker class)
Context: <two or three sentences: what came up and why it needs the owner>
Options:
  A. <option> — <cost / consequence>
  B. <option> — <cost / consequence>
Recommendation: <A or B, one sentence why>
Strongest case for <the other option>: <one line>
Raised: <date>, during phase <id>
```

Every owner decision, in the plan and in a batch, is two-sided: its options, one recommendation
and one line `Strongest case for <the other option>`. A hard-to-reverse decision (a schema or data
migration, a public URL, API or stored format, anything published or deleted): ask the owner's own
view first, in one short question, and give the recommendation after the answer.

## Decided entry

When the owner answers, the next landing PR moves the entry from "Open owner decisions" to
"Decided" (removing it from Open) and sets the blocked phases' status lines back to `todo`:

```
- D<n>. <short question> → <option or answer> — owner: "<their exact words>" (<date>, in the
  session conversation). Unblocks: <phase ids | none>. [Adds: B<n> — for a decided rule]
  [scope: run <run-id> — model decisions only, unless the owner said it holds for later runs]
```

**Valid** = on the default branch, in "Decided", not also still listed under Open, with the owner's
quoted words and a date. Anything else — missing quote or date, the same D under both lists, two
different answers — is **unresolved**: don't act on either version; put it in the final batch and
show the conflict in one line. It goes in with a recommendation, unless hard to reverse, so a bare
`evet` covers it too. A quote marked (paraphrased) is not the owner's words: recover it with the
`recall.py` command the session-start line gives after a compaction (none given → ask again);
never record it as Decided. A valid Decided entry is never asked again.

A decision that unblocks a phase a brake had blocked: **Brakes** says how that phase's counts
restart.

At step 0 (item 4): phases blocked only by decided decisions become ready; correct their status
lines in the next PR.

## Plan records

New open decisions, Decided moves (owner's exact words, date), new binding
decisions from them, status corrections and the model-strategy record ride the next PR that lands,
as the implementer's `Plan records` field, written by you verbatim; the reviewer gets the same field
and blocks any plan record in the diff that doesn't match it. When a dispatch's `Rulings` quote an
owner answer to an open decision, put its Decided move in that dispatch's `Plan records`: the
implementer quotes `Rulings` only in its own phase's row. Before the final report, if anything
is still unpersisted, land one plan-only bookkeeping PR. If no branch or checkout is free for it (a
designated branch holding a blocked phase's work, or a shared checkout holding uncommitted or
unpushed work), the final report is the record instead; say so.

## Asking the batch

One batch per round, when no ready phase is left (a decision deferred below comes in the next
round); only unresolved decisions. In the owner's language (Turkish by default), numbered so the
owner can answer in one message; an answer may use the item number or the D id (`1A` or `D3A`).
A decision whose options depend on another one still open in
this batch waits for the next batch, or is asked as conditional on your recommendation
(`D3 = A ise: ...`). A deferred decision stays visible in the batch as a line of its own
(`D4 sonraki turda (D3'e bağlı)`). A conditional names its condition by item number and D id
(`1/D3 = A ise: ...`); when the answer fails that condition, the conditional lapses and is asked
again in the next batch. A bare yes (`evet`) accepts every recommendation. A hard-to-reverse item
shows only its question, no bracketed recommendation; a bare `evet` does not answer it. The batch
opens with the four-line header of `references/final-report.md` (awaiting you, goal, how, went
wrong). Inside the final report, the report's own header serves; no second one.
The batch may offer a consult (the `second-opinion` skill) on a named hard-to-reverse item; it
runs only on the owner's yes, is not a round's advisor (SKILL.md's one-implementer-one-reviewer
rule is unchanged), and its result rewrites that item's Recommendation / Strongest-case lines
before the item is asked again, still as a hard-to-reverse item (no bracketed recommendation):
ask the owner's own view first, and show the consult's answer (its path and recommendation) only
after the owner answers.

```
Devam etmek için <k> karar gerekiyor. Önerim köşeli parantezde.

1. D3 — <soru>  [A: <kısa>]
   A: <seçenek — sonucu>  B: <seçenek — sonucu>
   B için en güçlü gerekçe: <bir satır>
2. D5 — 1/D3 = A ise: <soru>  [B: <kısa>]
   ...
D4 sonraki turda (D3'e bağlı).

Bu kararları bekleyen fazlar: <ids>. Diğer tüm fazlar tamamlandı veya engelli (nedenleri yukarıda).
"Evet" derseniz hepsi önerdiğim gibi olur; geri dönüşü zor olanlar hariç, onları ayrıca yanıtlayın.
"1A 2B" ya da "D3A D5B" gibi yanıtlayabilir ya da kendi tercihinizi yazabilirsiniz.
```

## Owner questions batched

Read with the rest of this file before dispatching a phase or a parallel wave, and when a report
lists `Assumed:` items.

**Up front.** Before dispatching a phase (or a wave), scan its plan row, acceptance criteria and
brief for owner-level choices (design, scope, copy, spend) not yet decided, and ask them in one
message, each with options and your recommendation. Answers go into the dispatch's `Rulings` in the
owner's exact words. That question blocks only that phase or wave: other ready work continues, and
the turn ends only as **Stop conditions** says. If it is the only ready work, dispatch it with the
recommended reversible options as `Assumed:` items in `Rulings` and ask in the same message.

**During work.** An owner-level choice an implementer or worker meets that passes the reversibility
test (`brief-owner-choice.md`, beside the briefs) doesn't stop it: it takes the recommended
reversible option, goes on and lists it under `Assumed:` in its report (choice, alternative, why).
Keep one working-notes line per item, `Assumed <phase>: <choice> (alt: <alt>)`. Copy each item
(choice and alternative, no claims) into that phase's review dispatch `Rulings` as `Assumed (owner
not yet asked): <choice>; alternative <alt>; judge only by the test in brief-owner-choice.md beside
your brief`. A provisional pick is not an owner decision: never a Decided entry or binding
decision, never cited as owner authority (**Authority**). Ask them in one batch at the end of the
wave or in the final report (`references/final-report.md`), never one by one mid-run: without `D<n>`
numbers, A = keep, B = the alternative (the **Dispatch fit check** format). A B answer becomes a
follow-up phase, never a fix round of a landed PR.

**Still stops.** Irreversible or destructive actions (data deletion, publishing, production),
spending money, credentials, security, legal, an Open decision, and anything the project reserves
for the owner stay `NEEDS_OWNER_DECISION` (and so do user-visible design and copy choices where the
default branch deploys to production): asked when they occur; only that phase and its dependents
wait (above).

**Vague destructive instruction.** An owner instruction such as "clean up", "delete" or "close"
whose scope is not exact (which branches, PRs, files, records): before acting or dispatching for
it, show the exact action list, each target named (`delete branch <name>`, `close PR #<n>`), and
get the owner's approval, recorded in the owner's words like any answer. One approval covers one
listed action, never a class of actions (a yes to the whole list approves each action on it,
nothing more): a target not on the approved list is asked again.
