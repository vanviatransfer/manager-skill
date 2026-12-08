---
name: session-handoff
description: "Update plugins, stop safely, write a handoff and a new-session prompt (devir)."
disable-model-invocation: true
---

# Hand this session over to a new one

Talk in the owner's language. Never uninstall anything.

## 0. Update plugins

Run `claude plugin list` and `claude plugin marketplace list`. For each installed plugin whose
marketplace appears in the marketplace list run `claude plugin marketplace update <marketplace>` and
`claude plugin update <plugin>@<marketplace>` (at least the marketplace and plugin this skill
belongs to; take both names from the lists, never assume them). Show the output in short. A
command that fails → show its error in one line and go on. `claude` not found → ask the owner to
type those lines in the chat themselves, each starting with `!`, and wait for them.

Then compare `version` in the loaded copy's `${CLAUDE_SKILL_DIR}/../../.claude-plugin/plugin.json`
with the updated copy of the same plugin: its `source` folder in
`~/.claude/plugins/marketplaces/<marketplace>/.claude-plugin/marketplace.json`, then
`<source>/.claude-plugin/plugin.json` under that marketplace folder; report both in one line. This
skill's plugin from no listed marketplace, a marketplace added from a local folder (no folder under
`marketplaces/`), a `source` that is not a relative path (a git or URL object, or
`metadata.pluginRoot`), or no marketplace copy → say the version can't be compared and go on. Loaded
one older → after step 1, tell the owner to quit the Claude app completely, reopen it and type
`devam` in this same session; end the turn. On `devam` check again; still older → say so and go
on. A version unreadable → say so and go on. Without that restart this session stays on its old
copy; a new session loads the update either way.

## 1. Safe point

Start nothing new, merge nothing. A subagent running → wait for its result; note any you cannot
wait for (role, PR, head SHA).

## 2. Handoff file

Write `~/.claude/handoffs/handoff-<YYYY-MM-DD-HHMM>-${CLAUDE_SESSION_ID}.md` (stamp from
`date`, `mkdir -p`; never overwrite a file: name taken → add `-2`, `-3`), outside every
repository; never commit it. The id empty or still `${...}` → the name ends at the stamp. Each
item names its durable source (file, plan section, PR number, commit SHA); anything that exists
only in this conversation is marked `ONLY HERE`. Point to what a file or PR already says instead
of copying it. No secrets, tokens or passwords. Write it in English, quoting the owner's words
unchanged. Sections:

- Goal of the work and what is done.
- Current state per repository: branch, open PRs with head SHAs, uncommitted changes, in flight.
- The owner's decisions, preferences and standing instructions, in their exact words: each merge
  approval as a line `Merge approval PR #<n> at <sha>: "<owner's words>"`, what needs their
  approval, what they declined and must not be asked again.
- Open questions waiting for the owner.
- The exact next step.
- Manager run, whenever this conversation holds one; with a session id (neither empty nor still
  `${...}`) only if `~/.claude/manager-runs/active/${CLAUDE_SESSION_ID}` exists: run id; the
  owner's model-strategy answer verbatim; the working-notes lines verbatim from
  `~/.claude/manager-runs/notes/${CLAUDE_SESSION_ID}.md` (the new session has another id and won't
  read this file by itself), with no id as last stated in this conversation, each marked `ONLY
  HERE`; phase in flight (PR, head SHA, review round, latest verdict, blockers); answered decisions
  and merge approvals (lines as above); each session-check recommendation and bracketed
  model-strategy item (vault, code map, Python, landing) and its answer; pending self-training
  records or a due retro.
  Then, only with an id, remove the active marker file and keep the notes file.
- Work outside any manager run that is half done, with enough to resume it.
- The language the owner wants used with them (`ONLY HERE`), e.g. Turkish.

## 3. New-session prompt

No prompt file: the prompt goes only into the reply (step 4). A cloud session is one where
`CLAUDE_CODE_REMOTE` is `true`; any other is local. Local → the prompt names the handoff file by
its full path; cloud → it refers to the attached handoff file, with no path.
Turkish, exactly, with `<FILE>` replaced: local → `Handoff dosyasını (<path>)`; cloud → `Ekteki
handoff dosyasını`.

"Bu oturum boyunca benimle Türkçe iletişim kur. <FILE> baştan sona oku ve işe oradan devam et.
Handoff git, dosyalar ya da PR'larla çelişirse onlar geçerlidir; her çelişkiyi bana tek satırla
söyle. ONLY HERE ile işaretli maddeler benim girdimdir: yeniden sorma. Bir manager run'ı varsa
manager skill'inin 0. adımını (Establish state) yürüt, sonra devam et; yoksa sıradaki adımı bana
söyle ve onayımı bekle."

## 4. Hand over

Give the handoff file as a downloadable attachment (the session's file-sending tool, when it has
one) and its full path; no such tool → the path only, and in a cloud session also the handoff's full
contents before the fence, telling the owner to save them as a file and attach it. Then one line:
local → the owner need not attach the file, the new local session reads it from the path; cloud →
the owner must attach the handoff file to the new session's first message. End the reply with only
the prompt inside a four-backtick fence, nothing after it.
