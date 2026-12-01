# Context cost: MCP servers you don't use

Every MCP server a session can reach puts its tool schemas into the context before the first
message. On a desktop-app setup with the in-app browser and the remote-session server, that was
a large share of an empty session's size (42.4k of 113.2k tokens, about 37%); this plugin's own
share at start is small (its hook output and its agents' descriptions). So the fix is a user
setting, not a plugin change.

## Measured (one desktop-app setup, 2026-12-01)

- A server-level deny entry in `permissions.deny` (`"mcp__<server>"`) removes that server's tool
  schemas from the context, not only its calls.
- After a project-level deny of `claude-code-remote` and `Claude_Browser`: an empty session went
  from 113.2k to 85k tokens (about 28k less), and the MCP tools from 42.4k to 11.8k.
- `"disableClaudeAiConnectors": true` did not remove the connectors the app injects on that setup;
  it may not reach them on yours either.

## Where to deny

- A deny at user level (`~/.claude/settings.json`) cannot be re-allowed per project. So deny the
  in-app browser (`mcp__Claude_Browser`) per project, in `.claude/settings.local.json`, only where
  that file is git-ignored, and leave it on in projects that need it (web apps).
- Deny `mcp__claude-code-remote` at user level.

What denying `claude-code-remote` loses: creating sessions, scheduled tasks and `send_later`, the
PR-activity watch, and the environment tools. On that setup the built-in `ListAgents` still listed
local and cloud sessions, and `SendMessage` stayed available (deferred; no message was sent, so
delivery is untested).

The plugin's agents already exclude both servers: `fallback` lists them in `disallowedTools`, and
`implementer`, `worker`, `reviewer` and `researcher` have a `tools:` allowlist that names neither
(see `plugins/manager-plugin/agents/*.md`).

## The prompt

Paste this into a Claude Code session, after filling in the two placeholders:

````
Apply MCP deny rules for my Claude Code setup. Do every edit yourself; if an edit needs my
permission, ask through the normal approval prompt. Never work around a denial by another route.
Do not commit or push anything.

Part 1: user level
- Edit ~/.claude/settings.json: add "mcp__claude-code-remote" to permissions.deny (create
  permissions/deny if missing, no duplicates). Keep every other key and entry. Do NOT add
  mcp__Claude_Browser here: a deny at user level cannot be re-allowed per project.

Part 2: project level
- Projects root = <the folder that holds my repositories>. Consider every direct subfolder that is
  a git repository.
- Exclude these folders (they need the in-app browser): <list, or "none">.
- For each remaining project, in <project>/.claude/settings.local.json (create the file and .claude/
  if missing): add "mcp__Claude_Browser" and "mcp__claude-code-remote" to permissions.deny. Merge
  with existing content, keep every other key, no duplicates.
- Before writing, run `git -C <project> check-ignore -q .claude/settings.local.json`. If it is NOT
  ignored, skip that project and report it; do not edit any .gitignore.
- Validate every file you wrote parses as JSON.

Report as a table: project | action (edited / created / already had it / skipped + reason). Then
list any project that looks like a web app (package.json with a dev server, index.html, or a
frontend framework) so I can decide whether it needs the browser back.

End with one line: "Takes effect in new sessions; open sessions keep their tools."
````

## Undo

To undo: delete the deny entries (or the project's `.claude/settings.local.json` file). It takes
effect in new sessions; open sessions keep their tools.
