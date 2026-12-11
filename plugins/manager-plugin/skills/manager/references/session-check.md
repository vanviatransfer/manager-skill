# Overhead and session checks

Read by the manager skill at step 0 item 3, once per run, and again after a compaction until their
recommendations are given.

Overhead check (read-only): list what the repo itself enables — `enabledPlugins` in
`.claude/settings.json` / `settings.local.json`, servers in `.mcp.json`, skills under
`.claude/skills` — other than this plugin. Never change them. They load into the main session
and into a `general-purpose` fallback (`manager-plugin:fallback` drops skills and the MCP
servers it denies); user-level settings aren't covered.

Session check (read-only; never edit settings yourself, except (e) on the owner's yes): (a) the
auto-compact window, from
`CLAUDE_CODE_AUTO_COMPACT_WINDOW` and the `autoCompactWindow` keys (top level, or under
`modelSettings` for this session's model) in `~/.claude/settings.json` and the project's settings; a
value is in tokens, as an integer or in `300k` style. If none is set, or one is set above 300k
(often a larger window an older plugin version recommended), recommend an orchestrator window of
300k: the owner runs `/autocompact 300k` if they haven't already (you can't run a built-in command,
and a `--autocompact` flag isn't visible to you), and for a value above 300k you name it (`şu an
<değer>`); if the environment variable is above 300k, recommend lowering it too (the variable may
win over `/autocompact`). Below 200k, recommend 200k (`/autocompact 200k`): after a
compaction a run starts again at about 85-100k (one run measured), so a smaller window leaves
too little room for the re-reads a compaction requires and compactions can follow each other
within minutes. A value of 200k to 300k is the owner's choice: leave it. It sets the main
session's window only; never say it covers subagents. (b) Whether
`cc-plugin-you-should-know@builtin` is enabled (`true`) in an `enabledPlugins` of those files: its
side checks are extra requests to the same model and its notes wait for a human at the prompt, so
recommend disabling it for the run. (c) The MCP servers and connectors this session shows (names
from its deferred-tool list and MCP server instruction blocks): each loads into the main session
every turn, while the restricted plugin agents don't get them. From the plan's remaining phases and
the project rules, name the ones this project's work won't use and recommend `/mcp disable <name>`
for each: it turns the server off for this project only, from the next session on, and `/mcp enable
<name>` turns it back on. Never recommend the GitHub backend's server or any server the plan or
project rules use; when unsure, leave it out. You can't run `/mcp`; the owner types these commands.
(d) Idle compaction, in a local session only (not a cloud session, where `CLAUDE_CODE_REMOTE` is
`true`). Claude Code compacts an idle conversation by itself shortly before its one-hour prompt
cache expires (about 54 minutes after the last request; the delay is not a setting), so the
summary reads the cache and the owner's next message starts on a small context. It runs only when
the context has reached `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS` (default 200000; a value below
100000 counts as 100000), `idleCompaction` isn't `false`, auto-compact is on, the session is on
the one-hour cache (a subscription's main session, by default) and the computer stays awake. Read
that variable (the environment, and the `env` block of the settings files above) and the
`idleCompaction` key: recommend `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS=100000` in the `env` block of
`~/.claude/settings.json` (it counts from the next session on) unless the variable is already
100000 or less; and if `idleCompaction` is `false` or `DISABLE_AUTO_COMPACT` is set, say that this
keeps idle compaction off. It doesn't replace the final report's `/compact` line: don't count on
it in a cloud session, below the threshold, on a five-minute cache or on a computer that sleeps.
(e) Agent teams. Read `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` in the environment and in the `env`
block of each settings file: managed settings, `~/.claude/settings.json`, the project's
`.claude/settings.json` and `.claude/settings.local.json`. The environment value is the effective
one: settings `env` values reach the environment, and a shell export was seen to win over them.
Not `1` there: nothing, even if some file holds `1` (a stronger `0` shadows it). Effective `1`: a
subagent spawned with a `name` in an interactive session starts as a teammate, which loads
CLAUDE.md, MCP servers and skills the plugin agents leave out. The `prefer-plugin-agents.sh` hook
already blocks a named plugin agent spawn; this item covers named spawns of other agent types
(`general-purpose` and the like) and sessions where the hook does not run. The target comes from
the strongest settings file that sets it at all, any value (managed > local > project > user).
That file holds `1`: managed → name that file, no write; project or local → that project's
`.claude/settings.local.json` (first run `git check-ignore` on it; if git does not ignore it, say
the write would be committable); user → `~/.claude/settings.json`; also say that a shell export of
`1`, if any, would still win. It holds `0`, or no file sets it → the `1` comes from the shell: tell
the owner to unset it where it is set, no write. For a target file, ask the owner for permission to write
`"CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "0"` into its `env` block; it takes effect once Claude
Code reads its settings again, at the latest in the next session. On the owner's yes, write it
yourself, keeping every other key and valid JSON.
Put these recommendations in the model-strategy question when you ask it, otherwise in the final
report, once per run, none that the `/session-handoff` file records as applied or declined.
