#!/usr/bin/env python3
"""usage: what a Claude Code session's orchestrator and its subagents spent, from the transcripts.

Usage:
  usage.py SESSION_ID [AGENT[=MODEL] ...] [--since WHEN] [--streaks] [--tools] [--prefix]
          [--after-green] [--gaps MIN]
  usage.py --all [--gaps MIN] [--days N] [--since WHEN]

Prints one line for the session's main conversation (`orchestrator`) and one per subagent, oldest
first; with AGENT names (`orchestrator`, or a subagent's id as the Agent tool returns it) only
those, in that order. `AGENT=MODEL` names the model the agent should have run on (the model
strategy's, as dispatched: `sonnet`, a full model id; several: `a,b`; `inherit`: none, no
check): when a request it counts ran on a model matching none of them, its `model` field ends in
`!=MODEL`. Both sides are lower-cased and lose a context suffix (`[1m]`), a trailing `-YYYYMMDD`
or `@YYYYMMDD` date and a provider prefix (up to the last `.` or `/` before the first digit). A
name with a version digit must then equal the id or end it after a `-`; a name with no letters
never matches (it is marked); an alias (no digit: `sonnet`) need only be part of it. A suffix
after the version (`-v1:0`) is a mismatch: a false mark, never a false pass. When every name given
(`inherit` aside) is empty after that (`=`, `=,`, `=.`, `=[1m]`, `=-20260101`), the line is marked
`!=unknown`: the check is never turned off by a name that names nothing. With `--since WHEN` a
line counts only the records stamped at or after WHEN, a file's modification time (the manager's
run marker: the run, not the whole session) or an ISO 8601 time; the first request counted is
then no resume. Each line, with ` | ` between its fields:

  usage | agent | role | model | requests | input | cache read | cache write 5m | cache write 1h |
  output | context at return | warm resumes | cold resumes | seconds | large results |
  bash 12k-30k | compactions

- agent: `orchestrator` or the subagent's id; role: `main`, or the subagent's type from its
  `.meta.json`; model: the last request's (and `!=MODEL`, above).
- requests: API requests. A transcript holds one record per content block, each with its
  request's message id and usage, so a request is counted once, by message id.
- input, cache read, cache write 5m, cache write 1h, output: tokens, summed over the requests
  (input: the uncached part). A request without the split by lifetime counts as 5-minute writes,
  the API's default.
- context at return: the last request's input + cache write + cache read + output, the figure the
  Agent tool reports as `subagent_tokens`.
- warm resumes, cold resumes: requests sent 60 seconds or more after the agent's previous one
  ended. For a subagent, only those a prompt started (a message that resumed it): a request
  that a tool result started (a `user` record whose content holds a `tool_result`) is no
  resume, however long the tool call took. For the orchestrator those count too (a wait for a
  subagent, a long tool call), beside the owner's prompts. A record is stamped when its content
  block ends, so a request counts as sent at the prompt or tool result that started it (the
  last `user` record before its first record), and its own time, thinking included, is no gap.
  Cold: it read less than half of the previous request's prompt from the cache, so the cache
  had expired and the context was written again; warm otherwise. The first request after a
  compaction (a `compact_boundary` record between the two) is not counted. Since plugin 0.9.58
  a compact summary (`isCompactSummary`) and an `isMeta` record without an `origin.kind` (a Stop
  hook's feedback, a reminder) start no request: the one before them does. A subagent's
  hand-back (`peer`) and a message to a subagent (`coordinator`) are `isMeta` with one: they do.
- seconds: from the transcript's first record to its last (a reviewer's: how long the review
  took; a resumed agent's includes the waits between its rounds).
- large results, bash 12k-30k (since plugin 0.9.57; a line written before has neither): the
  tool results over 8,000 characters, all tools, and the Bash results of 12,000 to 30,000
  characters, counted as for the `large` line (below; the same code).
- compactions (since plugin 0.9.59, the last field; a line written before has none): the
  `compact_boundary` records in the line's window (with `--since`, from WHEN on). Above 0, the
  `context at return` is the size after the last of them, never the size before it.

With `--streaks`, each `usage` line is followed by one more (off by default):

  streaks | agent | failure streaks | longest | tool

- failure streaks: the runs of 3 or more consecutive tool calls with the same tool and the same
  input, each ending in an error (its tool result has `is_error`); a call without a result ends
  a run. longest: the calls in the longest run; tool: its tool's name (never the input), `none`
  without a run; `unknown` for a transcript that can't be read. `--since` bounds them too.

Since plugin 0.9.24 each `streaks` line is followed by an `errors` line:

  errors | agent | errors | distinct signatures | repeated errors | requests after first repeat

- errors: the tool results with `is_error` (of calls counted). A signature is the tool's name
  and the result's first line with quoted strings, paths, hex ids (6 or more hex digits, with a
  digit and a letter) and digits replaced by a placeholder; signatures are never printed. A
  first line that is only `Exit code N` (how every failed Bash call's result begins) tells no
  failure from another, so since plugin 0.9.31 such a signature is the tool, the command's first
  word (found as for searches, below) and, since 0.9.41, the output's last non-blank line before
  a system reminder (a trailing reminder dropped, as for a pass summary; before 0.9.41 the first
  line after `Exit code N`; only that line: that word and the line); for an output
  holding a Python traceback (0.9.33), its exception: the last unindented non-blank line after
  the final `File "...` frame (since 0.9.41; before, the output's last line). Since 0.9.41 the
  file's basename stays in the signature (taken before quoted strings and paths are replaced) of
  a Read `File does not exist` or `File content (N tokens) exceeds` error (the call's
  `file_path`) and of an `ls: cannot access '<path>'` line: two missing files are two
  signatures, the same file twice one. repeated errors: those whose signature an earlier error of
  this agent had (consecutive or not); requests after first repeat: the agent's requests after
  the first one's result (0 without a repeat).

With `--tools`, each agent's lines (`usage`, then `streaks` if asked) are followed by where its
context went (off by default):

  tools | agent | tool | calls | result chars | errors | carried chars
  bash | agent | program | calls | result chars | carried chars
  reads | agent | Read calls | distinct files | re-reads unchanged | bash reads | bash read chars |
    bash re-reads unchanged
  map | agent | map queries | other map calls | searches
  waits | agent | notification wakes | wake-only requests | foreground poll commands |
    foreground marker waits | background poll-loop commands | resume-nudge blocks |
    resume resends | blocks then fresh dispatch

(`carried chars`, `bash reads` and `bash read chars` are new in plugin 0.9.24, which also
changed the order of the `tools` lines; the lines had no consumer. `bash re-reads unchanged` is
new in 0.9.30, a trailing field: the fields before it are unchanged. The `waits` line is new in
0.9.41. The `bash` lines are new in 0.9.49.)

- tools: one line per tool the agent called, the most carried characters first (then the most
  result characters, the most calls, by name); none for an agent that called none. result
  chars: the characters of the tool results returned to the model (a text result's length, or
  its text parts' summed; an image or any other part counts 0), exact, no token estimate;
  errors: the results with `is_error`. A call without a result counts as a call only; a result
  whose call is not counted (before `--since`) is not counted. carried chars: each result's
  characters times the agent's later requests that still carried it: every request after it,
  up to the first compaction (a `compact_boundary` record) after it that does not list its
  record's uuid as preserved (`compactMetadata.preservedMessages`); a `compact_boundary`
  without `preservedMessages` counts as dropping everything, so for that span the figure is a
  lower bound. Context dropped any other way (old tool results cleared without such a record, a
  compaction not recorded) is not seen: the result counts as carried to the agent's end, so the
  figure is an upper bound there. Characters
  re-read from the cache cost less than new ones; this counts characters, not price.
- bash (since plugin 0.9.49): the agent's Bash calls by program, one line each, after its `tools`
  lines: the first word of the first simple command (as `pieces` splits it: after leading
  `VAR=value` assignments, `timeout`, `env`, `sudo`, `nohup`, `command`, `exec` and `xargs`, a
  leading `cd ...` or assignment-only `export A=1` command ended by `&&` or `;`, leading
  redirections and a leading `time` skipped), its base name
  (`cd x && /usr/bin/pytest -q | tail`: `pytest`; no word: `unknown`); calls, result chars and
  carried chars as on the `tools` lines. The most carried characters first (then result
  characters, calls, name); the first 10 programs get a line of their own, the rest one `other`
  line with their sums. None for an agent without a Bash call. The program's name is printed,
  never the command.
- reads: the Read calls, the distinct paths they read, and the re-reads unchanged: a Read of a
  path with the same offset and limit as an earlier Read by this agent that did not fail, with no
  Edit, MultiEdit, Write or NotebookEdit call (failed or not) of that path by this agent between
  them. A Read of another range of the file is no re-read. Changes made by another agent, by a
  Bash command or outside the transcript are not seen, so such a Read counts as a re-read.
- bash re-reads unchanged: bash reads (below) with the same command text as an earlier bash read
  by this agent that did not fail and named a path (`cat f`, `sed -n '1,9p' f`, `tail -5 f.log`:
  another range is another text), with no change of that path between them: an Edit, MultiEdit,
  Write or NotebookEdit of it (its path equal to the read's, or ending in `/` and the read's
  relative path, leading `../` steps dropped), a Bash change (as `--after-green` finds one) whose
  command text holds the path or a redirection into it (`>> run.log`: here a log is a change
  too), or a git `checkout`, `reset`, `rebase`, `merge`, `pull`, `stash`, `switch` or `restore`
  (every path). Since plugin 0.9.31 such a change later in the read's own command counts too
  (`cat f; sed -i s/a/b/ f` is no read of an unchanged `f` next time). The paths: the first
  command's words that are no option, option value (`head -n 5`), redirection or `sed` script;
  after a leading `cd x &&`, relative ones are taken in `x` (`cd x && cat f` reads `x/f`; `cd -`,
  `cd ~...` and a target with `$` or a backtick, `cd "$D"`, leave them as written). A heuristic,
  like the Read count: a change by another agent or a script is not seen (a re-read too many);
  the same text reads the same range, a different text of the same range is not matched (a
  re-read too few).
- map: map queries, Bash calls whose command runs `codemap.py` with the action `query` or
  `mentions` (the first action word after `codemap.py`); other map calls, those with another
  action or none found. One Bash call is one map call at most, judged at its first `codemap.py`
  word: `codemap.py build && codemap.py query x` is one, a query (the first action word after
  it). Since plugin 0.9.30 an assignment's word (`CM=/x/codemap.py`) is no call, and a call
  through a variable assigned earlier in the same command counts (`CM="py -3 /x/codemap.py";
  $CM query y`, `"$CM" explore z`, `${CM}`; variables of earlier Bash calls are not followed: a
  call's shell starts without them). Any word naming `codemap.py` counts, as written or through such
  a variable, whatever reads it: a `sed -n` or `grep` of the script (`S=/x/codemap.py; grep -n def
  $S`) and an `echo $S` too, not only calls; searches, Grep and Glob calls and Bash calls whose
  first command is `grep`, `rg`, `find` or `git grep`. The first command is the first word after any
  leading
  `cd ... &&`, variable assignments (`A=b`, `A=b;`) and `timeout [options] N` (with an option's
  value word: `-s KILL`, `-k 5`, `--signal KILL`, `--kill-after 5`); a search later in a
  pipeline or after another command is not seen.
- bash reads: Bash calls whose first command (found as for searches) is `cat`, `head`,
  `tail`, `nl`, `less`, `more` or `bat`, or `sed` with `-n` (also in `-ne`, or
  `--quiet`/`--silent`) and without `-i` (`sed -ni`, `sed -n -i` edit), and that do not redirect
  its output to a file (`cat > f`, `cat f>out`, `cat f 1> out`, `&> f` write; `2>/dev/null` and
  `1>&2` do not), nor read a here-document (`cat <<EOF`); bash read chars: their results'
  characters. Only the first command is judged: it ends at an unquoted `;`, `|`, `&`, `&&`,
  `||` or newline, and a quoted `>` is text. A read later in a pipeline or after another command
  is not seen.

- waits (since plugin 0.9.41): how the agent waited. notification wakes: requests started by a
  harness task notification (the last `user` record before the request, one that carries no
  tool result, holds `<task-notification>`), not by a tool result or another prompt (the owner's,
  a SendMessage). wake-only requests: the requests of the wake episodes (a notification wake and
  the requests after it up to the next prompt) of at most 3 requests that made no change (an
  Edit, MultiEdit, Write or NotebookEdit call or a Bash change, as `--after-green` finds them),
  no SubagentHandback, Agent, Task or SendMessage call (a dispatch or a message is action), and
  whose text says it waits (`wait`, `waiting`, `still running`,
  `not done yet` ...). The three command counts are `poll_hint.py`'s (the plugin's poll-hint
  hook, imported: the hook and this line agree) on each Bash or PowerShell call: foreground poll
  commands, those the hook blocks in the foreground (a sleep/poll loop, more than one, a
  PowerShell loop with a sleep); foreground marker waits, apart and in no poll count, the form the
  implementer and reviewer briefs prescribe (exactly one loop, in the foreground, inside `timeout
  N` with N <= 600, every sleep >= 10 s, testing a marker or summary file); background poll-loop
  commands, the `run_in_background` calls that only wait. A service readiness wait (the hook's
  other allowed form) counts in none. The last three count on the sender's line (the agent whose
  transcript holds the SendMessage calls, usually the orchestrator; 0 on the others):
  resume-nudge blocks, SendMessage results that are an error (or say blocked) and hold the resume
  nudge's line (`resume_nudge.py`'s `LINE`: its fixed opening and `ended its turn`); resume
  resends, blocks whose next SendMessage to the same target sends the same message within 60
  seconds of the block; blocks then fresh dispatch, blocks followed by an Agent (or Task) call
  within 10 minutes (600 seconds) after the block and before the next SendMessage to that target
  (the caller switched to a fresh agent; a later dispatch is another phase's; without timestamps
  none counts). Changes are judged against the call record's `cwd` as the repository's root, as
  for `--after-green` (and with its limitation).

The tool names are printed, never their inputs, paths or commands; `unknown` (one `tools` line)
for a transcript that can't be read (and every `waits` field). `--since` bounds them too.

With `--prefix`, each agent's lines end with (off by default):

  prefix | agent | first request input tokens | total input tokens | share %

- input tokens: a request's input + cache read + cache writes. The first request counted
  approximates the fixed prefix (system prompt, tool schemas, the brief), which every later
  request sends again; it also holds the first prompt's own text, so it is an upper bound of
  the prefix. share: the most of the input the fixed prefix can account for, as it is sent
  again with every request: min(100, first x requests / total), one decimal. An upper bound:
  the first request also holds the first prompt, and compaction (a later request may send less)
  and the cache (a re-sent prefix is mostly a cheaper cache read) are ignored. `none` for an
  agent without a request. (Plugin 0.9.28 changed share from first / total, which understated
  the prefix; the line is opt-in and had no consumer.)

With `--after-green`, after them (off by default):

  after green | agent | green at request k of n | requests after | tool calls after |
  output tokens after | input tokens after

- What an agent spent after its last change already passed validation. The last change: the
  last Edit, MultiEdit, Write or NotebookEdit call, or Bash call that changes a file (below),
  whose result is no error. Green: the first later Bash call (or that Bash call itself when a
  simple command after its last change runs the test: `sed -i ... && pytest`, not `pytest &&
  sed -i ...`; a test run is not its last change, whether it writes its output to a file or
  the whole-text Python rule below takes it for one; since plugin 0.9.29; a `tee` right after
  the test run, `pytest | tee out.txt`, writes its output: no change either, since 0.9.30) that
  ran a test or validation command and did not error: its command has the word `unittest`,
  `pytest` or `ctest` (not before a `.`: `pytest.ini`), or `npm test`, `npm run test`, `yarn
  test`, `pnpm test`, `go test`, `cargo test`, `mvn test`, `gradle test`, `make test` or `make
  check`, or (since 0.9.41) runs a wrapper script whose name holds `test` or `valid` (`.sh`,
  `.ps1`, `.py`; not `check`) by sh, bash, pwsh, powershell, python or py (`bash
  scripts/validate.sh`), in a simple command that runs it (not `echo`, `printf`, `sed`, `perl`,
  `tee`, `mv`, `cp`, `git` or `patch`: `echo "import pytest" > test_x.py` is no test run; since
  0.9.30); or it redirects output to a `.log` file and later runs `echo $?`, and then its
  result's last non-blank line must be `0` (the call itself does not fail). Since 0.9.41: a
  `run_in_background` launch is never green; a command where any test run's status may not be
  the call's (its output piped into `tail` or `head`, or more commands after it past a `;`, a
  newline or a lone `&`: `pytest a; pytest b`; before, `| tail` counted as passed; since 0.9.44
  also its output piped, through any `tee`, into another command, `| grep -c passed`, `| wc -l`,
  or a `||` after it, `|| true`, `|| :`; a test run in a subshell like a bare one: `(cd sub &&
  pytest -q) || true`) is green only when the result's
  shown end (its last 20 non-blank lines, before a trailing system reminder: since 0.9.44 only a
  block that runs to the result's end, from a line that starts with the tag; a tag a test prints
  cuts nothing) has a pass summary: pytest's
  `N passed` with no `N failed` or `N error`, unittest's `OK` after `Ran N tests`, cargo's `test
  result: ok`, go's `ok  <package>  <time>`, and no failure line (`FAILED (`, `FAIL`, `ERROR`,
  `test result: FAILED`), and a result whose shown text (before a trailing system reminder)
  holds such a failure line anywhere is never green (the logged form aside); a read of a log (a
  Read call, or a Bash call whose every command, since 0.9.44, is a bash read as `--tools` finds
  one, every path it names a log, a `cd` or a `tail` or `head` reading the pipe aside: `tail -3
  x.log && cat notes.md` is none) whose shown end has a pass summary is green too (a Read's
  line-number prefixes dropped). A log here is a file whose name ends in
  `.log`, `.out` or `.txt`: a Read of `test_doc.py` or `notes.md` that says `5 passed` is not.
- k: the requests up to the one that made that call, of the agent's n; after: the requests,
  tool calls and tokens (input as for `--prefix`) after the call, the request that read its
  result included. `none` when there is no change or no green call after the last one.
- A Bash change (since plugin 0.9.28; before, Bash edits were not seen): the command, split into
  simple commands at unquoted `;`, `|`, `&`, `&&`, `||`, parentheses and newlines (quotes
  respected; here-document bodies are skipped), has one that runs `sed` or `gsed` with `-i`
  (`-ni`, `-i.bak`) or `--in-place`, or `perl` with `-i` in an option cluster before its script
  (`-pi`, `-i.bak`; not a letter of a `-M`, `-I` or `-e` argument: `perl -Mstrict -ne` is no
  change); writes standard output to a file (`>`, `>>`, `>|`, `&>`, `1>`, `>&f`, also a leading `>
  f.py` or `exec > f.py`; `2>` and `>&2` do not), or `tee` (`-a`) into one, the target written;
  runs `python`, `python3`, `python3.N` or `py` while the whole command text (a `-c` string or a
  here-document body included) has `open(` with a `w`, `a`, `x` or `r+` mode string, `write_text(`
  or `write_bytes(`; runs `git apply` (not `--check`, `--stat`) or `patch` (not `--dry-run`); or
  runs `mv` or `cp` with two or more operands onto a target (the last operand, or `-t`'s value). A
  target counts unless it is under `/dev/`, ends in `.log` or `.out`, or is under a temp folder
  (`/tmp`, `/var/tmp`, `$TMPDIR`, `$TMP`, `${TMPDIR:-...}`, `%TEMP%`, `%TMP%`, `C:\\Temp\\`, Git
  Bash's `/c/temp/`, `...\\AppData\\Local\\Temp\\`, any case): a heredoc into a source file (`cat
  > a.py <<EOF`) is a change, one into `/tmp/x` is not. A `$VAR` or `${VAR}` in a target is first
  replaced by the value an earlier simple command of the same call assigned it (`S=/tmp/x; cat >
  "$S/a.py"`, `export S=...`). The command words are judged after leading assignments, `timeout`,
  `env` (and the value of its `-u`, `-C`), `sudo` (and the value of its `-u`, `-g`, `-C` ...
  options), `nohup`, `command`, `exec` and `xargs` (and the value of its `-I`, `-L`, `-n`, `-P`,
  `-s`, `-d`, `-E`, `-a` ...) (and their option words). Since 0.9.41 a write outside the
  repository is none: an edit tool's path, or a redirection, `tee`, `mv` or `cp` target, that is
  absolute and not under the call record's `cwd` (taken as the repository's root; a relative
  target is inside): a report file, the scratchpad. A known limitation: the `cwd` follows a `cd`,
  so after a `cd` into a subfolder an edit of a file above it, or any edit in a worktree outside
  the `cwd`, is judged outside and no change. Up to 256 variables of 4,096 characters
  each are followed per command (`A=$A$A` doubling, thousands of assignments: the rest are
  unknown), so an adversarial command stays quick. `perl -V:i` (a `-V` argument) is no `-i`. `git
  commit`, `git add`, `git push`, `git rebase` and any other command are no change. A heuristic:
  it over-counts (a Python write of a report file, the whole command text judged; a copy into the
  repository of what is not a source; a target still holding a `$VAR` not assigned in the call,
  `$(mktemp -d)` too, judged as written) and under-counts (a script file that writes, `bash -c
  '...'`, `find -exec sed -i`, `git checkout`, `git restore`, `rm`).

Since plugin 0.9.56, with no AGENT named (the whole session) or with `--tools`, an agent with a
tool result over 8,000 characters gets one more line (none otherwise: the run record's lines,
which name their agents, carry only the counts, in the `usage` line's last two columns; with
`--tools`, a transcript that can't be read gets the line with `unknown` values):

  large | agent | results | chars | tool:results:chars,... | bash 12000-30000

- results, chars: the tool results over 8,000 characters and their characters (as `result
  chars` counts them); then the same by tool, the most characters first; bash 12000-30000: the
  Bash results of 12,000 to 30,000 characters, the band in which a hook that moves long output
  to a file would save context (longer ones Claude Code already saves to a file itself).

With `--gaps MIN` (seconds; new in 0.9.56), after all agents' lines, one line per gap of MIN
seconds or more in the main conversation, oldest first, then two summary lines:

  gap | start | seconds | context before | cache read | cache write 1h | cache write 5m |
    warm|cold | compaction <trigger>|no compaction | ender
  gaps over 3600 | under 40000 <n> | 40000-100000 <n> | 100000-200000 <n> | 200000 and over <n>
  compactions over 3600 | auto <n> | manual <n> | idle <n> | other <n>

- a gap runs from a request's last record to the prompt or tool result that started the next
  request, as for resumes (start: that last record's time, UTC); context before: the earlier
  request's context, as `context at return` counts it; cache read and writes: the resuming
  request's tokens; warm or cold as for resumes; compaction: a `compact_boundary` record falls
  in the gap, with its `compactMetadata.trigger` (`auto`, `manual`, `idle`, else `other`; since
  0.9.58). ender (since 0.9.58): what ended the gap, `tool-result` (a foreground tool call, an
  Agent or Bash wait, returned), else the starting record's `origin.kind`: `human`, `peer` (a
  subagent's hand-back), `task-notification`, or `other` (another kind, none). The `gaps over
  3600` line counts the gaps longer than an hour (whatever MIN) by context before; since 0.9.58
  without those with a compaction in them (the context was replaced, not cached or rewritten),
  which the `compactions over 3600` line counts by trigger. `--since` bounds them too. No main
  transcript that can be read, or none with timestamps: only the summary lines, `unknown`.

The order after each `usage` line: `streaks`, `errors`, the `tools` lines, the `bash` lines,
`reads`, `map`, `waits`, `prefix`, `after green`, `large`, each only with its flag (`large` as
above). `--since` bounds them all; each is `unknown` for a transcript that can't be read.

With `--all` (since 0.9.57; no SESSION_ID or AGENT), only a summary over every main-session
transcript (`projects/*/*.jsonl`, as above; its `isSidechain` records skipped) and every
subagent transcript (`projects/*/*/subagents/agent-*.jsonl`, and since 0.9.58 an older layout's
`projects/*/agent-*.jsonl`) changed in the last N days (`--days`, default 30; by modification
time). Since 0.9.58 the header splits the skipped files: unreadable (it can't be opened, or no
line of it can be read) and out of range (a main one with no timed request after `--since`:
empty, or only sidechain records); `--streaks`, `--tools`, `--prefix` and `--after-green` are
ignored, with a warning on standard error. No session, path, name, command or content is printed
(an MCP tool counts as `mcp`), so the lines can be pasted:

  all sessions | days <N> | sessions <n> | subagents <n> | unreadable <n> | out of range <n>
    [| gaps of MIN or more <n>]
  large all | <group> | results <n> | chars <n> | tool:results:chars,... | bash 12000-30000 <n>
  large bash | <group> | kind:results:chars:in-band,... (or none)
  large read | <group> | whole over 8000 <n>:<chars> | re-read unchanged <n>:<chars> |
    re-read after edit <n>:<chars> | ranged parts <n>:<chars>
  tokens | main|subagents | input <n> | output <n> | cache read <n> | cache write 5m <n> |
    cache write 1h <n>
  gaps over 3600 | under 40000 <n> | 40000-100000 <n> | 100000-200000 <n> | 200000 and over <n>
  warm over 3600 | ... (the same bands)
  cold over 3600 | ...
  rewrite over 3600 | ...
  compactions over 3600 | auto <n> | manual <n> | idle <n> | other <n>
  warm over 3600 check | warm <n> | read under 40000 <n> | another session active <n> |
    wrote over a tenth <n> | none of these <n>
  gap cell | <length> | <ender> | manager yes|no | gaps <n> | warm <n> | cold <n> | rewrite <n>
  gap band | <ender> | under 40000 <n> | ... (the same bands)
  gap version | <ender> | before 2.1.332 <n> | 2.1.332 and later <n> | unknown <n>
  idle never resumed | sessions <n>
  subagent gaps | <group> | 5-60m|over 1h | tool-result|message | gaps <n> | warm <n> |
    cold <n> | rewrite <n>

- large all: one line per group, `main` (the main conversations), then the subagents by type
  (`.meta.json`; `manager-plugin:worker` is `worker`): `worker`, `implementer`, `researcher`,
  `reviewer`, `other` (any other type, or none known); counted as the `large` line counts.
- large bash (since 0.9.58): the Bash results over 8,000 characters by command kind, the most
  characters first; in-band: those of 12,000-30,000 characters. The kind comes from an
  allowlist, never from the command's own words: `test` (a test run as `--after-green` finds
  one, or `pytest`, `ctest`, `jest`, `vitest`, `mocha`, `phpunit`, `rspec`, `tox`, `nox`),
  `git-diff`, `git-log`, `git-show`, `git-status`, `git-grep`, `git-blame`, `cat`, `sed`,
  `head`, `tail`, `grep`, `rg`, `find`, `ls` (the program as the `bash` lines find it); any
  other command (a script, another program or git command) is `other`.
- large read (since 0.9.58): Read calls without `offset` or `limit` whose result is over 8,000
  characters; re-reads: Reads (that did not fail) of lines an earlier one of the path read too
  (their ranges overlap: Read's default limit is 2000 lines, so a Read without `limit` covers
  2000 lines from its `offset`, or from line 1), unchanged when no Edit,
  MultiEdit, Write or NotebookEdit call of the path came between, else after an edit; ranged
  parts: later Reads of the path that overlap no earlier one (a file read in parts). Paths are
  compared as hashes in memory, never printed.
- tokens (since 0.9.58): the window's token sums, main conversations and subagents apart.
- the lines after `tokens` and the header's gap count only with `--gaps MIN`: the main
  conversations' gaps as `--gaps` reads them. gaps over 3600: the gaps longer than an hour
  with no compaction in them, by context before; warm, cold: the resumes after them, as for
  `gap` lines; rewrite: the resuming requests' cache writes (1h and 5m) in tokens; compactions
  over 3600: the others, by trigger (since 0.9.58; before, they counted as cold rewrites).
  warm over 3600 check: of those warm resumes, the ones that read under 40,000 tokens (a prefix
  other sessions share, system prompt and tools, can stay cached), those with a request of
  another main transcript inside the gap, those that still wrote over a tenth of the context
  before (a partial hit, warm only by the half rule), and those with none of these.
- gap cell, gap band, gap version (since 0.9.58): the gaps of MIN or more with no compaction,
  by length (`under 1h`, `1-2h`, `2-4h`, `4-8h`, `over 8h`; up to and including the top), ender
  (as on `gap` lines) and whether the session started the `manager` skill (a Skill call of
  `manager` or `<plugin>:manager`, the `/manager` or `/<plugin>:manager` command outside a
  hand-back (a `user` record with `origin.kind` `peer`), or the `isMeta` record without an
  `origin.kind` loading the skill; never `manager-retro`), each non-empty cell with its warm and
  cold resumes and rewrite tokens; then per ender, by context band and by the Claude Code version of
  the record
  that ended the gap (`version`; 2.1.332 fixed idle compaction for subscribers).
- idle never resumed: main sessions whose last request ended over an hour before the scan with
  no prompt or tool result after it: every session left alone, so in a window of old sessions
  near the session count (not only those left waiting on a background task or subagent).
- subagent gaps: the subagents' gaps (as `--gaps` reads a main one; no compaction in them) of
  5-60 minutes (300 to 3,600 seconds; 300 s is the 5-minute cache life, the shortest; an agent
  whose last request wrote a 1h cache keeps it 1 hour) and over an hour, by type and by ender:
  `tool-result` (a long tool call returned) or `message` (a resume or another message); only
  non-empty lines.

A value that can't be read is `unknown`: every value of a missing transcript, the role without a
`.meta.json`, the resumes and seconds of a transcript without timestamps.

The transcripts are `projects/<project>/<SESSION_ID>.jsonl` and, beside it,
`<SESSION_ID>/subagents/agent-<id>.jsonl` under the Claude config folder (`CLAUDE_CONFIG_DIR`, else
`~/.claude`). A session that moved between working folders has them under several project
folders: all are read as one. The format is undocumented: a line or a field that can't be read is
skipped, and only the requests a transcript records are counted.

Only the Python standard library is used (Python 3.8+). The files are only read; nothing is
written but the lines on standard output, and nothing is sent anywhere. Exit status 0, whatever
is missing (2 for a command line without a session id, with a `--since` that is neither, or
with a `--gaps` that is no number of seconds, an `--all` with a SESSION_ID, or a `--days` that
is no number above 0).
"""
import argparse
import bisect
import datetime
import glob
import hashlib
import json
import os
import posixpath
import re
import shlex
import sys
import time

COLUMNS = ("agent", "role", "model", "requests", "input", "cache read", "cache write 5m",
           "cache write 1h", "output", "context at return", "warm resumes", "cold resumes",
           "seconds", "large results", "bash 12k-30k", "compactions")
FIELDS = ("model", "requests", "input", "read", "write_5m", "write_1h", "output", "context",
          "warm", "cold", "seconds")
GAP = 60  # seconds after the previous request's end from which the next one counts as a resume
PROMPT = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
TAIL = 1 << 20  # the bytes of a transcript's end that `back` and `last` read
NAME = re.compile(r"[A-Za-z0-9_-]+")  # a session id, an agent id: never a path or a pattern
HERE = os.path.dirname(os.path.abspath(__file__))  # poll_hint.py and resume_nudge.py beside it


def when(record):
    """A record's time in seconds, or None."""
    try:
        text = record["timestamp"].replace("Z", "+00:00")
        return datetime.datetime.fromisoformat(text).timestamp()
    except (KeyError, AttributeError, TypeError, ValueError, OverflowError, OSError):
        return None


def count(usage, key):
    value = usage.get(key) if isinstance(usage, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def request(record):
    """(message id, usage, model) of a record that belongs to an API request, else None."""
    message = record.get("message") if record.get("type") == "assistant" else None
    if not isinstance(message, dict):
        return None
    key, usage, model = (message.get(k) for k in ("id", "usage", "model"))
    if not isinstance(key, str) or not isinstance(usage, dict) \
            or model == "<synthetic>":  # an error message, not a request
        return None
    return key, usage, model


def answer(record):
    """True for a `user` record that carries a tool result, not a prompt."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return isinstance(content, list) and any(
        isinstance(part, dict) and part.get("type") == "tool_result" for part in content)


def read(paths, since=None, waits=True, gaps=None, sidechains=True):
    """The totals of one conversation's transcript files: a dict with the keys of FIELDS and
    `start`, the time of the first record (None: unknown), or None when no file can be read.
    With `since`, a time in seconds, only the records stamped at or after it count. Without
    `waits`, a request that a tool result started is no resume. A `gaps` list gets one dict per
    request sent after an earlier one (`--gaps`): `start` (the earlier one's end), `seconds`,
    `context` (the earlier one's, as `context at return` counts it), `read`, `write_1h`,
    `write_5m`, `cold` (as for resumes) and `compacted` (a compaction in between). Without
    `sidechains`, a record marked `isSidechain` (a subagent's, in an older main file) is skipped.
    `compactions`: the timed compactions counted (with `since`, those at or after it)."""
    requests = {}  # message id -> [time of its first record, of its last, model, usage]
    models = set()  # every model a counted request ran on
    sent = []  # (time, whether a tool result) of the prompts and tool results
    compacted = []  # the times of the compactions
    start = end = None
    opened, parsed = False, 0  # parsed: the records read, before any is skipped
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                opened = True
                for line in fh:
                    try:
                        record = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    parsed += isinstance(record, dict)
                    if not isinstance(record, dict) \
                            or not sidechains and record.get("isSidechain") is True:
                        continue
                    at = when(record)
                    if since is not None and (at is None or at < since):
                        continue
                    if at is not None:
                        start = at if start is None else min(start, at)
                        end = at if end is None else max(end, at)
                    kind = record.get("type")
                    cause = sender(record) if at is not None and kind == "user" else None
                    if cause:
                        sent.append((at,) + cause)
                    elif at is not None and kind == "system" \
                            and record.get("subtype") == "compact_boundary":
                        compacted.append((at, trigger(record)))
                    found = request(record)
                    if not found:
                        continue
                    key, usage, model = found
                    entry = requests.setdefault(key, [at, at, None, None])
                    if at is not None:
                        entry[0] = at if entry[0] is None else min(entry[0], at)
                        entry[1] = at if entry[1] is None else max(entry[1], at)
                    entry[2:] = model, usage  # the last record's: the complete one
                    if isinstance(model, str):
                        models.add(model)
        except OSError:
            continue
    if not opened:
        return None
    timed = start is not None
    total = dict.fromkeys(FIELDS, 0)
    compacted.sort(key=lambda item: item[0])
    marks = [at for at, _ in compacted]  # their times, for a bisect: no scan per request
    total.update(model=None, context=None, start=start, models=models, parsed=parsed,
                 compactions=len(compacted),
                 seconds=int(end - start) if timed else None,
                 warm=0 if timed else None, cold=0 if timed else None)
    sent.sort(key=lambda item: item[0])
    times = [item[0] for item in sent]
    before = None  # the previous request: (its last record's time, its prompt, its context)
    for first, ended, model, usage in sorted(requests.values(),
                                             key=lambda r: (r[0] is None, r[0] or 0)):
        fresh, cached, written = (count(usage, key) for key in PROMPT)
        hour = min(written, count(usage.get("cache_creation"), "ephemeral_1h_input_tokens"))
        output = count(usage, "output_tokens")
        prompt = fresh + cached + written
        total["requests"] += 1
        total["input"] += fresh
        total["read"] += cached
        total["write_5m"] += written - hour
        total["write_1h"] += hour
        total["output"] += output
        total["context"] = prompt + output
        total["model"] = model
        if before and None not in (first, before[0]):
            asked = bisect.bisect_right(times, first)  # what started it: the last before
            cause = sent[asked - 1] if asked else None
            gap = cause[0] - before[0] if cause else None
            after = bisect.bisect_right(marks, before[0])  # the first one after the earlier end
            crossed = compacted[after][1] \
                if after < len(marks) and marks[after] <= first else None
            if gap is not None and gap >= GAP and (waits or cause[1] != "tool-result") \
                    and crossed is None:
                total["cold" if cached * 2 < before[1] else "warm"] += 1
            if gaps is not None and gap is not None:
                gaps.append({"start": before[0], "seconds": gap, "context": before[2],
                             "read": cached, "write_1h": hour, "write_5m": written - hour,
                             "cold": cached * 2 < before[1], "compacted": crossed is not None,
                             "trigger": crossed, "ender": cause[1], "version": cause[2]})
        before = (ended, prompt, prompt + output)
    total["last"] = before[0] if before else None  # the last request's end
    total["resumed"] = bool(before and before[0] is not None and times and times[-1] > before[0])
    total["times"] = sorted(r[0] for r in requests.values() if r[0] is not None)
    return total


ORIGINS = ("human", "peer", "task-notification")  # a `user` record's `origin.kind`
TRIGGERS = ("auto", "manual", "idle")  # a `compact_boundary` record's `compactMetadata.trigger`


def sender(record):
    """(ender, Claude Code version or None) of a `user` record that can start a request, or None
    for one that cannot: a compact summary (`isCompactSummary`), or an `isMeta` record (a Stop
    hook's feedback, a reminder, a skill's text) without an `origin.kind` (a hand-back, `peer`,
    and a message to a subagent, `coordinator`, are `isMeta` with one). The ender: `tool-result`
    (a foreground wait ended), the record's `origin.kind` if one of ORIGINS, else `other`."""
    origin = record.get("origin")
    kind = origin.get("kind") if isinstance(origin, dict) else None
    version = record.get("version") if isinstance(record.get("version"), str) else None
    if answer(record):
        return "tool-result", version
    if record.get("isCompactSummary") is True or record.get("isMeta") is True \
            and not isinstance(kind, str):
        return None
    return (kind if kind in ORIGINS else "other"), version


def trigger(record):
    """A compaction's trigger: `auto`, `manual`, `idle`, else `other`."""
    meta = record.get("compactMetadata")
    how = meta.get("trigger") if isinstance(meta, dict) else None
    return how if how in TRIGGERS else "other"


def back(path, tail=TAIL, compaction=False):
    """The request records in a transcript's last `tail` bytes, from the last back: (record,
    context size) for each, the size counted as `context at return` counts it. With
    `compaction`, none from before the last `compact_boundary` record. Only that end of the file
    is read, so a long transcript costs no more than a short one; no file that can be read →
    nothing."""
    try:
        with open(path, "rb") as fh:
            cut = max(0, fh.seek(0, os.SEEK_END) - tail - 1)  # with the byte before them
            fh.seek(cut)
            lines = fh.read().split(b"\n")
    except (OSError, ValueError):
        return
    for line in reversed(lines[1:] if cut else lines):  # after a cut, the first is a part
        bound = compaction and b"compact_boundary" in line
        if b'"usage"' not in line and not bound:
            continue
        try:
            record = json.loads(line.decode("utf-8", "replace"))
        except (ValueError, RecursionError):
            continue
        if bound and isinstance(record, dict) and record.get("type") == "system" \
                and record.get("subtype") == "compact_boundary":
            return
        found = request(record) if isinstance(record, dict) else None
        if found:
            yield record, sum(count(found[1], key) for key in PROMPT + ("output_tokens",))


STREAK = 3  # identical failing tool calls in a row from which they count as a failure streak


def blocks(record, kind):
    """The content blocks of type `kind` in a record's message."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [part for part in content if isinstance(part, dict) and part.get("type") == kind] \
        if isinstance(content, list) else []


def streaks(paths, since=None):
    """(the failure streaks, the calls in the longest, its tool's name) of one conversation's
    transcript files, or None when no file can be read (see `--streaks`)."""
    calls, failed, opened = [], set(), False  # calls: (id, tool, its input as JSON), in order
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                opened = True
                for line in fh:
                    try:
                        record = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(record, dict):
                        continue
                    if since is not None and (when(record) or -1) < since:
                        continue
                    for use in blocks(record, "tool_use"):
                        key = use.get("id")
                        key = key if isinstance(key, str) else object()  # no id: its own call
                        try:
                            calls.append((key, use.get("name"),
                                          json.dumps(use.get("input"), sort_keys=True)))
                        except (TypeError, ValueError, RecursionError):
                            calls.append((key, use.get("name"), None))
                    for done in blocks(record, "tool_result"):
                        if done.get("is_error") is True and isinstance(done.get("tool_use_id"),
                                                                       str):
                            failed.add(done["tool_use_id"])
        except OSError:
            continue
    if not opened:
        return None
    seen, found, longest, tool = set(), 0, 0, None
    run, before = 0, None
    for key, name, given in calls + [(None, None, None)]:  # the last one ends the last run
        if key in seen:
            continue  # the same call in two files (a session that moved) counts once
        if key is not None:
            seen.add(key)
        same = key in failed and given is not None and (name, given) == before
        if not same:
            if run >= STREAK:
                found += 1
                if run > longest:
                    longest, tool = run, before[0]
            run = 1 if key in failed and given is not None else 0
        else:
            run += 1
        before = (name, given) if run else None
    return found, longest, tool


def streak_line(agent, found):
    values = ["unknown"] * 3 if found is None else [str(found[0]), str(found[1]),
                                                     tag(found[2]) if found[2] else "none"]
    return " | ".join(["streaks", tag(agent)] + values)


EDITS = ("Edit", "MultiEdit", "Write", "NotebookEdit")  # the tools that change a file
SEARCHES = ("grep", "rg", "find")  # a Bash command that starts with one is a search
ACTIONS = ("build", "check", "query", "mentions", "changed", "impact", "calls", "detect",
           "install-hook", "uninstall-hook", "pre-commit", "claude-hook", "rules-hint",
           "session-hook")
ASSIGNED = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
TIMEOUT_VALUED = ("-s", "-k", "--signal", "--kill-after")  # `timeout` options with a value word


def size(content):
    """The characters of a tool result's content: a text, or its text parts' summed."""
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(part["text"]) for part in content if isinstance(part, dict)
                   and part.get("type") == "text" and isinstance(part.get("text"), str))
    return 0


def words(command):
    try:
        return shlex.split(command)
    except ValueError:  # an unclosed quote
        return command.split()


def first(command, found=None):
    """The first command's words, without a leading `cd ... &&`, assignments and `timeout`
    (`found`: the command's words already split)."""
    found = words(command) if found is None else found
    at, end = 0, len(found)  # an index, not slices: 16,000 leading assignments stay linear
    while at < end:
        if found[at] == "cd" and "&&" in found[at:]:
            at = found.index("&&", at) + 1
        elif ASSIGNED.match(found[at]):
            at += 1
            if at < end and found[at] in (";", "&&", "\n"):  # `S=x; cat f`: cat is the first
                at += 1
        elif found[at] == "timeout":
            at += 1
            while at < end and found[at].startswith("-"):
                at += 2 if found[at] in TIMEOUT_VALUED else 1  # `-s KILL`: two words
            at += 1  # the duration
        else:
            break
    return found[at:]


def search(command):
    found = first(command)
    name = os.path.basename(found[0]) if found else ""
    return name in SEARCHES or (name == "git" and found[1:2] == ["grep"])


READERS = ("cat", "head", "tail", "nl", "less", "more", "bat")  # a Bash command that reads a file
PUNCTUATION = ";&|<>()\n"  # shell operators, split from the words around them


def tokens(command):
    """The command's words and unquoted operators (`;`, `|`, `&&`, a newline, `>`, `2`, `>&`
    ...), quotes removed; an unclosed quote: split at white space."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=PUNCTUATION)
    lexer.whitespace, lexer.whitespace_split = " \t\r", True
    try:
        return list(lexer)
    except ValueError:
        return command.split()


def operator(token):
    return token != "" and all(char in PUNCTUATION for char in token)


def bash_read(command):
    """True for a command whose first command (as `search` finds it; it ends at an unquoted `;`,
    `|`, `&`, `&&`, `||` or a newline) reads a file and does not write its output to one: one
    of READERS, or `sed` with `-n` and without `-i` (`sed -ni` edits the file). `> f`, `f>out`,
    `1> out`, `>> f`, `&> f` and `>&f` write; `2> f` and `1>&2` do not; a reader given a
    here-document (`<<`, `<<<`) reads no file."""
    found = first(command, tokens(command))
    name = os.path.basename(found[0]) if found else ""
    own = []
    for token in found[1:]:
        if operator(token) and not token.startswith((">", "<", "&>")):
            break  # the end of the first command
        own.append(token)
    for at, token in enumerate(own):
        if not operator(token):
            continue
        if token.startswith("<<"):
            return False  # a here-document or here-string
        before = own[at - 1] if at else ""
        target = own[at + 1] if at + 1 < len(own) else ""
        if token.startswith("&>"):
            return False
        if token.startswith(">"):
            if before.isdigit() and before != "1":
                continue  # another descriptor: `2>/dev/null`, `2>&1`
            if token == ">&" and (target.isdigit() or target == "-"):
                continue  # a duplication: `1>&2`
            return False
    if name in READERS:
        return True
    flags = [re.match(r"-([A-Za-z]*)", word).group(1) for word in own
             if word.startswith("-") and not word.startswith("--")]
    if any("i" in flag for flag in flags) or any(word.startswith("--in-place") for word in own):
        return False
    return name == "sed" and ("--quiet" in own or "--silent" in own or any(
        "n" in flag for flag in flags))


HEREDOC = re.compile(r"<<(?!<)-?\s*([\"']?)([A-Za-z0-9_.-]+)\1")
WRITES = re.compile(r"\bopen\([^)]*?[\"'](?:[wax]|r\+)[bt+]*[\"']|\bwrite_(?:text|bytes)\(")
PYTHON = re.compile(r"(?:python[0-9.]*|py)(?:\.exe)?$")
TEMP = ("/tmp", "/var/tmp", "$TMPDIR", "${TMPDIR", "$TMP", "${TMP", "%TEMP%", "%TMP%")
WINDOWS_TEMP = re.compile(r"^(?:[a-z]:|/[a-z])[\\/]+te?mp[\\/]"  # C:\Temp\, Git Bash /c/temp/
                          r"|[\\/]appdata[\\/]+local[\\/]+temp[\\/]", re.I)
WRAPPERS = ("env", "sudo", "nohup", "command", "exec", "xargs")  # run the next word's command
SUDO_VALUED = ("-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-T", "-U", "-R", "--user",
               "--group", "--close-from", "--chdir", "--host", "--prompt", "--role", "--type",
               "--command-timeout", "--other-user", "--chroot")  # `sudo` options with a value
ENV_VALUED = ("-u", "--unset", "-C", "--chdir")  # `env -u X cmd`: X is no command
XARGS_VALUED = ("-I", "-L", "-n", "-P", "-s", "-d", "-E", "-a", "--arg-file", "--delimiter",
                "--max-args", "--max-procs", "--max-chars", "--max-lines", "--eof",
                "--process-slot-var")  # `xargs -I {} cmd`: {} is no command
VALUED = {"sudo": SUDO_VALUED, "env": ENV_VALUED, "xargs": XARGS_VALUED}
MAX_VALUES = 256  # assigned variables tracked per command; more are unknown
MAX_VALUE = 4096  # characters of one tracked value (`A=$A$A` doubles): longer is unknown
DECLARES = ("export", "declare", "typeset", "local", "readonly")  # `export S=x`: an assignment
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
ENDS = (";", "|", "&", "&&", "||", "|&", ";;", "(", ")", "\n")  # end a simple command
SEDS = ("sed", "gsed")


def bodiless(command):
    """The command without its here-documents' bodies (the lines after a `<<WORD` line, up to
    the one that is WORD)."""
    kept, until = [], []
    for line in command.split("\n"):
        if until:
            if line.lstrip("\t") == until[0]:
                until.pop(0)
            continue
        kept.append(line)
        until = [found[1] for found in HEREDOC.findall(line)]
    return "\n".join(kept)


def expand(word, values):
    """The word with the `$VAR` and `${VAR}` of `values` replaced; others are kept."""
    return VARIABLE.sub(lambda m: values.get(m.group(1) or m.group(2), m.group(0)), word)


def assign(current, values):
    """`values` with the assignments of a simple command that only assigns (`S=x`, `export
    S=x`) added, a new dict; a value holding another `$` (`$(mktemp)`, a backquote) unknown."""
    words = current[1:] if current[:1] and current[0] in DECLARES else current
    if not words or not all(ASSIGNED.match(w) or w.startswith("-") for w in words):
        return values
    values = dict(values)
    for word in words:
        if ASSIGNED.match(word):
            name, _, value = word.partition("=")
            value = expand(value, values)
            if "`" in value or re.search(r"\$(?![{A-Za-z_])", value) \
                    or len(value) > MAX_VALUE or (name not in values
                                                  and len(values) >= MAX_VALUES):
                values.pop(name, None)
            else:
                values[name] = value
    return values


def redirection(token):
    """True for a redirection operator: `>`, `>>`, `<`, `>&`, `&>`, `<<<` ..."""
    return operator(token) and token.startswith(("<", ">", "&>"))


def unwrap(run):
    """The words without leading assignments, `timeout` and `WRAPPERS` (and their options)."""
    run = first("", run)
    while run and os.path.basename(run[0]) in WRAPPERS:
        valued = VALUED.get(os.path.basename(run[0]), ())
        run = first("", run[1:])
        while run and run[0].startswith("-"):
            run = run[2 if run[0] in valued else 1:]
    return run


def pieces(command):
    """The command's simple commands, each (its tokens (as `tokens`) without its leading
    assignments, `timeout` and `WRAPPERS`, the variables assigned before it, the operator that
    ends it), split at `ENDS`. A subshell's last command ends with the operator after its `)`:
    in `(cd sub && pytest) | tail -1` the test run is piped, as a bare one is; `)|`, `)||` and
    `)` with a newline count as `)` and the operator, and a redirection after `)` (`2>&1`) is
    the last command's, as `pytest 2>&1 | tail -1`'s; any other word after a `)` (`case` arms,
    `$(...)`) starts a command as before."""
    found, current, values, closed, target = [], [], {}, False, False
    split = []
    for token in tokens(bodiless(command)) + [";"]:
        while len(token) > 1 and token.startswith(")") and operator(token):
            split.append(")")
            token = token[1:]
        split.append(token)
    for at, token in enumerate(split):
        if closed and not current:  # after a subshell's `)`: only a redirection is its own
            if redirection(token) or (token.isdigit() and redirection(split[at + 1])):
                found[-1] = (found[-1][0] + [token],) + found[-1][1:]
                target = redirection(token)
                continue
            if target and not operator(token):
                found[-1] = (found[-1][0] + [token],) + found[-1][1:]
                target = False
                continue
            closed = target = False
        if token in ENDS or (operator(token) and not token.startswith(("<", ">", "&>"))):
            if not current and found and set(found[-1][2]) == {")"} and token != "(":
                found[-1] = found[-1][:2] + (token,)
            run = unwrap(current)
            if run:
                found.append((run, values, token))
            closed = token == ")" and bool(found) and found[-1][2] == ")" \
                and (bool(run) or not current)
            values = assign(current, values)
            current = []
        else:
            current.append(token)
    return found


def simple(command):
    """`pieces` without the operators: (tokens, variables) of each simple command."""
    return [(run, values) for run, values, _ in pieces(command)]


def outside(path, root):
    """True for an absolute path not under `root` (the records' `cwd`, taken as the repository);
    a relative path, `~...` or one starting with a variable is inside; no root: nothing is."""
    if not root or not isinstance(path, str):
        return False
    path, root = path.replace("\\", "/"), root.replace("\\", "/").rstrip("/")
    if not path.startswith("/") and not re.match(r"[A-Za-z]:/", path):
        return False
    if re.match(r"[A-Za-z]:", root) or re.match(r"[A-Za-z]:", path):
        path, root = path.lower(), root.lower()
    path = posixpath.normpath(path)
    return not (path == root or path.startswith(root + "/"))


def written(target, values=None, root=None):
    """True for a target a write is a change of: not under `/dev/`, not a `.log` or `.out`
    file, not under a temp folder (`${TMPDIR:-/tmp}/x` too; a Windows one: `C:\\Temp\\`,
    `...\\AppData\\Local\\Temp\\`), not outside `root` (`outside`). `values`: the variables to
    expand in it first."""
    target = expand(target, values) if values else target
    if not target or operator(target) or target.startswith("/dev/") or outside(target, root):
        return False
    if target.endswith((".log", ".out")) or WINDOWS_TEMP.search(target):
        return False
    return not any(target == t or target.startswith((t + "/", t + "\\", t + "}"))
                   or (t.startswith("${") and target.startswith((t + ":", t + "-")))
                   or (t.startswith("%") and target.startswith(t)) for t in TEMP)


def perl_in_place(own):
    """True for `perl` words with `-i` in an option cluster before the script: `-pi`, `-i.bak`;
    not a letter of a `-M`, `-I`, `-e` ... argument (`-Mstrict`, `-MList::Util=sum`)."""
    at = 0
    while at < len(own):
        word = own[at]
        if operator(word) or not word.startswith("-") or word in ("-", "--"):
            break
        for k, char in enumerate(word[1:] if not word.startswith("--") else ""):
            if char == "i":
                return True
            if char in "eE":  # the code: the rest of the word, or the next one
                at += k == len(word) - 2
                break
            if char in "MmIFxdDCV":  # the rest of the word is its argument (`-V:i`)
                break
        at += 1
    return False


def changed(found, values, command, root=None):
    """True for a simple command (`simple`'s) that changes a file (see `--after-green`)."""
    name = os.path.basename(found[0])
    own = found[1:]
    flags = [w[1:] for w in own if w.startswith("-") and not w.startswith("--")]
    for at, token in enumerate(found):  # `> f.py` alone: the redirection comes first
        if not operator(token) or not token.startswith((">", "&>")):
            continue
        before = found[at - 1] if at else ""
        target = found[at + 1] if at + 1 < len(found) else ""
        if token.startswith(">") and before.isdigit() and before != "1":
            continue  # another descriptor: `2>/dev/null`, `2>&1`
        if token == ">&" and (target.isdigit() or target == "-"):
            continue  # a duplication: `>&2`
        if written(target, values, root):
            return True
    if name in SEDS and (any("i" in f for f in flags) or any(
            w.startswith("--in-place") for w in own)):
        return True
    if name == "perl" and perl_in_place(own):
        return True
    if name == "tee" and any(written(w, values, root) for w in own if not w.startswith("-")):
        return True
    if PYTHON.match(name) and WRITES.search(command):
        return True
    if name == "git":
        rest = list(own)
        while rest and rest[0].startswith("-"):
            rest = rest[2 if rest[0] in ("-C", "-c") else 1:]
        if rest[:1] == ["apply"] and not {"--check", "--stat", "--numstat"} & set(rest):
            return True
    if name == "patch" and "--dry-run" not in own:
        return True
    if name in ("mv", "cp"):
        operands = [w for w in own if not w.startswith("-") and not operator(w)]
        if "-t" in own and own.index("-t") + 1 < len(own):
            target = own[own.index("-t") + 1]
        else:
            target = operands[-1] if len(operands) >= 2 else ""
        if written(target, values, root):
            return True
    return False


def bash_change(command, root=None):
    """True for a Bash command that changes a file (see `--after-green`); `root`: as `outside`."""
    return any(changed(run, values, command, root) for run, values in simple(command))


def mapped(command):
    """None for a command that does not run `codemap.py`, else whether it runs a query: the
    first `codemap.py` word decides, one map call per command (see `--tools`)."""
    if "codemap.py" not in command:
        return None
    found = words(command)
    for at, word in enumerate(found):
        if os.path.basename(word) == "codemap.py" and not ASSIGNED.match(word):
            action = next((w for w in found[at + 1:] if w in ACTIONS), None)
            return action in ("query", "mentions")
    for run, values in simple(command):  # `CM="py -3 /x/codemap.py"; $CM query y`
        expanded, made = [], set()  # made: the words a variable's value gave
        for word in run:
            value = expand(word, values) if "$" in word else word
            if value != word:
                made.update(range(len(expanded), len(expanded) + len(words(value))))
            expanded += words(value) if value != word else [word]
        for at, word in enumerate(expanded):
            if at in made and os.path.basename(word) == "codemap.py":
                action = next((w for w in expanded[at + 1:] if w in ACTIONS), None)
                return action in ("query", "mentions")
    return None


GIT_RESETS = ("checkout", "reset", "rebase", "merge", "pull", "stash", "switch", "restore")
LINE_VALUED = ("-n", "-c", "--lines", "--bytes")  # `head -n 5 f`: 5 is no path


def read_paths(command):
    """The paths the first command of a Bash read (`bash_read`) names: its words that are no
    option, operator or option value (`head -n 5`), and for `sed` not its script (the first
    such word, unless an `-e` or `-f` gives it)."""
    found = first(command, tokens(command))
    name = os.path.basename(found[0]) if found else ""
    own = []
    for token in found[1:]:
        if operator(token) and not token.startswith((">", "<", "&>")):
            break
        own.append(token)
    paths, skip, script = [], False, name in SEDS
    for at, word in enumerate(own):
        if skip:
            skip = False
            continue
        if operator(word):
            skip = not word.startswith("<")  # `> out`, `2>/dev/null`: no read; `< f`: one
            continue
        if word.isdigit() and at + 1 < len(own) and own[at + 1].startswith((">", "<")):
            continue  # a descriptor: the `2` of `2>/dev/null`
        if word.startswith("-") and word != "-":
            skip = word in LINE_VALUED and name in ("head", "tail")
            if name in SEDS and word in ("-e", "-f", "--expression", "--file"):
                skip, script = True, False
            continue
        if script:
            script = False  # sed's script, not a path
            continue
        paths.append(word)
    return paths


def cd_dir(command):
    """The folder a leading `cd ... &&` (or several) moves the first command to (`cd x && cat
    f` reads `x/f`), `` without one; `cd` alone, `cd -`, `cd ~...` or a target with `$` or a
    backtick (`cd "$D"`, `cd $(pwd)`) is unknown: ``."""
    found, place = words(command), ""
    while len(found) > 2 and found[0] == "cd" and found[2] == "&&":
        if found[1] == "-" or found[1].startswith("~") or "$" in found[1] or "`" in found[1]:
            return ""
        place = found[1] if found[1].startswith("/") else posixpath.join(place, found[1])
        found = found[3:]
    return place


def placed(path, place):
    """A read's path as seen from the folder its command moved to (`cd_dir`)."""
    if not place or path.startswith(("/", "~", "\\")) or re.match(r"[A-Za-z]:", path):
        return path
    return posixpath.join(place, path)


def same_file(edited, read):
    """True when an edit tool's path (absolute) is a Bash read's path (as written: absolute
    or relative to some folder; `../` steps up from some folder too)."""
    read = posixpath.normpath(read.replace("\\", "/")) if read else read
    while read.startswith("../"):
        read = read[3:]
    edited = edited.replace("\\", "/")
    return bool(read) and read not in (".", "..") and (edited == read
                                                       or edited.endswith("/" + read))


def rewrites(command, path, change):
    """True when a Bash command may change a read path: a Bash change (`change`) whose text
    holds the path, or a redirection into it (`>> run.log` too: a log is a change here)."""
    return path in command and (change or re.search(
        r">\|?\s*[\"']?" + re.escape(path) + r"(?![^\s;&|)\"'])", command) is not None)


def resets(command):
    """True for a command with a git simple command that can change any file of the checkout
    (`checkout`, `reset`, `rebase`, `merge`, `pull`, `stash`, `switch`, `restore`)."""
    for run, _ in simple(command):
        if os.path.basename(run[0]) != "git":
            continue
        rest = run[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[2 if rest[0] in ("-C", "-c") else 1:]
        if rest[:1] and rest[0] in GIT_RESETS:
            return True
    return False


def tools(paths, since=None):
    """({tool: [calls, result chars, errors]}, (Read calls, distinct files, re-reads
    unchanged, bash reads, bash read chars), (map queries, other map calls, searches)) of one
    conversation's transcript
    files, or None when no file can be read (see `--tools`)."""
    calls, results, opened = {}, {}, False  # id -> (tool, input); id -> (chars, error)
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                opened = True
                for line in fh:
                    try:
                        record = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(record, dict):
                        continue
                    if since is not None and (when(record) or -1) < since:
                        continue
                    for use in blocks(record, "tool_use"):
                        key = use.get("id")
                        key = key if isinstance(key, str) else object()  # no id: its own call
                        given = use.get("input")
                        calls.setdefault(key, (use.get("name"),
                                               given if isinstance(given, dict) else {}))
                    for done in blocks(record, "tool_result"):
                        key = done.get("tool_use_id")
                        if isinstance(key, str):  # the same result in two files counts once
                            results.setdefault(key, (size(done.get("content")),
                                                     done.get("is_error") is True))
        except OSError:
            continue
    if not opened:
        return None
    by_tool = {}
    reads, files, again, read = 0, set(), 0, set()  # read: (path, offset, limit) since a change
    shown_again, shown_read = 0, {}  # a Bash read's command text -> its paths, since a change
    queries = others = searches = shown = shown_chars = 0
    for key, (name, given) in calls.items():  # in the order the calls were made
        entry = by_tool.setdefault(tag(name), [0, 0, 0])
        chars, error = results.get(key, (0, False))
        entry[0] += 1
        entry[1] += chars
        entry[2] += error
        target = given.get("notebook_path" if name == "NotebookEdit" else "file_path")
        if name == "Read":
            reads += 1
            if isinstance(target, str):
                files.add(target)
                span = (target, repr(given.get("offset")), repr(given.get("limit")))
                again += span in read
                if not error:
                    read.add(span)
        elif name in EDITS and isinstance(target, str):
            read = {span for span in read if span[0] != target}
            shown_read = {text: paths for text, paths in shown_read.items()
                          if not any(same_file(target, where) for _, where in paths)}
        elif name in ("Grep", "Glob"):
            searches += 1
        command = given.get("command")
        if name == "Bash" and isinstance(command, str):
            query = mapped(command)
            queries += query is True
            others += query is False
            searches += search(command)
            if bash_read(command):
                shown += 1
                shown_chars += chars
                if command in shown_read:
                    shown_again += 1
                elif not error:
                    place = cd_dir(command)
                    paths = [(path, placed(path, place)) for path in read_paths(command)]
                    if paths:
                        shown_read[command] = paths
            # A read's own later change counts too: `cat f; sed -i s/a/b/ f`.
            if shown_read and resets(command):
                shown_read = {}
            elif shown_read:
                change = bash_change(command)
                shown_read = {text: paths for text, paths in shown_read.items()
                              if not any(rewrites(command, path, change) for path, _ in paths)}
    return by_tool, (reads, len(files), again, shown, shown_chars, shown_again), \
        (queries, others, searches)


def tool_lines(agent, found, events=None):
    if found is None:
        return [" | ".join(["tools", tag(agent)] + ["unknown"] * 5),
                " | ".join(["reads", tag(agent)] + ["unknown"] * 6),
                " | ".join(["map", tag(agent)] + ["unknown"] * 3)]
    by_tool, reads, maps = found
    held = carried(events) if events is not None else {}
    order = sorted(by_tool.items(), key=lambda item: (-held.get(item[0], 0), -item[1][1],
                                                      -item[1][0], item[0]))
    return [" | ".join(["tools", tag(agent), name] + [str(int(v)) for v in values]
                       + [str(held.get(name, 0))]) for name, values in order] \
        + [" | ".join(["reads", tag(agent)] + [str(v) for v in reads]),
           " | ".join(["map", tag(agent)] + [str(v) for v in maps])]


def text(content):
    """A tool result's text: the text itself, or its text parts joined by line breaks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part["text"] for part in content if isinstance(part, dict)
                         and part.get("type") == "text" and isinstance(part.get("text"), str))
    return ""


def kept(record):
    """The uuids a `compact_boundary` record lists as preserved (kept in the context)."""
    meta = record.get("compactMetadata")
    meta = meta.get("preservedMessages") if isinstance(meta, dict) else None
    found = set()
    for key in ("uuids", "allUuids"):
        given = meta.get(key) if isinstance(meta, dict) else None
        if isinstance(given, list):
            found.update(u for u in given if isinstance(u, str))
    return found


NOTIFICATION = "<task-notification>"  # a harness task notification's prompt holds it
END = 20  # the non-blank lines at a result's end that a pass summary is looked for in
FRAME = re.compile(r"\s+File \"")  # a Python traceback's frame line


REMINDER, REMINDER_END = "<system-reminder>", "</system-reminder>"


def unreminded(said):
    """The result's text without a TRAILING system reminder: from the last line that starts
    with the tag, when that block runs to the end (closed by the end tag at the very end, or
    never closed). A tag printed inside the output (a test's assertion text) cuts nothing."""
    lines = said.splitlines()
    for at in range(len(lines) - 1, -1, -1):
        if lines[at].strip().startswith(REMINDER):
            block = "\n".join(lines[at:]).strip()
            if block.endswith(REMINDER_END) or REMINDER_END not in block:
                return "\n".join(lines[:at])
            break
    return said


def shown(said):
    """A result's last END non-blank lines, stripped, without a trailing system reminder."""
    rest = [part.strip() for part in unreminded(said).splitlines()]
    return [part for part in rest if part][-END:]


def failing(said):
    """True for a result whose shown text (before a trailing system reminder) has a failure line
    anywhere (`FAILS`: pytest's `N failed`, unittest's `FAILED (`, ...)."""
    return any(FAILS.search(NUMBERED.sub("", part).strip())
               for part in unreminded(said).splitlines())


def traceback_end(said):
    """A Python traceback's exception line: the last unindented non-blank line after the final
    `File "...` frame of an output holding a traceback; `` without one."""
    if "Traceback (most recent call last):" not in said:
        return ""
    found = said.splitlines()
    frames = [at for at, part in enumerate(found) if FRAME.match(part)]
    if not frames:
        return ""
    rest = [part for part in found[frames[-1] + 1:] if part.strip() and not part[:1].isspace()]
    return rest[-1].strip() if rest else ""


NUDGE = []  # the resume nudge's fixed parts, read once from `resume_nudge.LINE`


def nudged(said):
    """True for a text that holds the resume nudge's line (`resume_nudge.py`): its fixed
    opening and its `ended its turn` part."""
    if not NUDGE:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import resume_nudge
        parts = re.split(r"\{[^}]*\}", resume_nudge.LINE)
        NUDGE.extend([parts[0], next(p for p in parts if "ended its turn" in p)])
    return all(part in said for part in NUDGE)


def timeline(paths, since=None):
    """One conversation's transcript files as events in time order (records without a time
    last, then in file order), or None when no file can be read. Each event is a dict with
    `kind`: `request` (`prompt`, `output`, `text`: its text blocks), `call` (`id`, `name`,
    `input`, `at`: its time or None, `cwd`: its record's working folder or None), `result` (`id`,
    `chars`, `error`, `head`: its first line, `after`: the first non-blank line after that,
    `tail`: its last non-blank line, `end`: its last `END` non-blank lines, `exception`: a Python
    traceback's (`traceback_end`), `nudge`: whether it holds the resume nudge's line, `at`,
    `uuid`: its record's), `prompt` (a `user` record that carries no tool result; `notification`:
    whether it holds a task notification) or `compact` (`kept`: the uuids it preserved). A
    request, call, result or prompt (by uuid) in two files counts once, at its first record;
    `since` as in `read`."""
    requests, calls, results, compactions, opened, seq = {}, {}, {}, [], False, 0
    prompts, prompted = [], set()
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                opened = True
                for line in fh:
                    try:
                        record = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(record, dict):
                        continue
                    at = when(record)
                    if since is not None and (at is None or at < since):
                        continue
                    seq += 1
                    place = (at is None, at or 0, seq)
                    if record.get("type") == "system" \
                            and record.get("subtype") == "compact_boundary":
                        compactions.append((place, {"kind": "compact", "kept": kept(record)}))
                    uuid = record.get("uuid")
                    if record.get("type") == "user" and not answer(record) \
                            and (not isinstance(uuid, str) or uuid not in prompted):
                        prompted.add(uuid)
                        message = record.get("message")
                        said = text(message.get("content") if isinstance(message, dict) else "")
                        prompts.append((place + (0,), {"kind": "prompt",
                                                       "notification": NOTIFICATION in said}))
                    found = request(record)
                    if found:
                        key, use, _ = found
                        entry = requests.setdefault(key, [place, None, []])
                        entry[0] = min(entry[0], place)
                        entry[1] = use  # the last record's: the complete one
                        entry[2] += [part["text"] for part in blocks(record, "text")
                                     if isinstance(part.get("text"), str)]
                    for n, use in enumerate(blocks(record, "tool_use")):
                        key = use.get("id")
                        key = key if isinstance(key, str) else object()  # no id: its own call
                        given = use.get("input")
                        cwd = record.get("cwd")
                        calls.setdefault(key, (place + (n + 1,), {
                            "kind": "call", "id": key, "name": use.get("name"),
                            "input": given if isinstance(given, dict) else {}, "at": at,
                            "cwd": cwd if isinstance(cwd, str) else None}))
                    for done in blocks(record, "tool_result"):
                        key = done.get("tool_use_id")
                        if not isinstance(key, str) or key in results:
                            continue
                        said = text(done.get("content"))
                        rest = [part for part in said.splitlines() if part.strip()]
                        results[key] = (place + (0,), {
                            "kind": "result", "id": key, "chars": size(done.get("content")),
                            "error": done.get("is_error") is True,
                            "head": said.splitlines()[0] if said else "",
                            "after": next((part for part in said.splitlines()[1:]
                                           if part.strip()), ""),
                            "tail": rest[-1].strip() if rest else "",
                            "end": shown(said), "failed": failing(said),
                            "exception": traceback_end(said), "nudge": nudged(said),
                            "at": at, "uuid": record.get("uuid")})
        except OSError:
            continue
    if not opened:
        return None
    events = [(place + (0,), {"kind": "request",
                              "prompt": sum(count(use, key) for key in PROMPT),
                              "output": count(use, "output_tokens"), "text": "\n".join(said)})
              for place, use, said in requests.values()]
    events += prompts
    events += [(place + (0,), event) for place, event in compactions]
    events += list(calls.values()) + list(results.values())
    events.sort(key=lambda item: item[0])
    return [event for _, event in events]


def counted(events):
    """{call id: tool name} of the calls counted, and before[i]: the requests among events[:i]."""
    names = {e["id"]: e["name"] for e in events if e["kind"] == "call"}
    before = [0]
    for event in events:
        before.append(before[-1] + (event["kind"] == "request"))
    return names, before


def carried(events, group=None):
    """{tool: carried chars}: each counted result's characters times the requests after it,
    up to the first compaction that did not preserve its record (see `--tools`). With `group`,
    a function of a call event to its group's name or None (not counted), by that group."""
    names, before = counted(events)
    if group is not None:
        names = {e["id"]: group(e) for e in events if e["kind"] == "call"}
        names = {key: name for key, name in names.items() if name is not None}
    marks = [i for i, event in enumerate(events) if event["kind"] == "compact"]
    held = {}
    for at, event in enumerate(events):
        if event["kind"] != "result" or event["id"] not in names:
            continue
        # The compactions after it, in order, until one that dropped it: no scan of the events.
        stop = next((marks[j] for j in range(bisect.bisect_right(marks, at), len(marks))
                     if event["uuid"] not in events[marks[j]]["kept"]), len(events))
        name = names[event["id"]] if group is not None else tag(names[event["id"]])
        held[name] = held.get(name, 0) + event["chars"] * (before[stop] - before[at + 1])
    return held


BASH_TOP = 10  # programs with a `bash` line of their own; the rest share the `other` line


def program(event):
    """A Bash call's program: the first word of its first simple command as `pieces` finds it
    (after leading assignments, `timeout` and `WRAPPERS`), its base name, a leading `cd ...` or
    assignment-only `export A=1` command ended by `&&` or `;`, leading redirections and a leading
    `time` (and its options) skipped (`cd x && pytest`, `> o.log pytest`, `export A=1; time
    pytest`: `pytest`); `unknown` without one. Not a Bash call: None."""
    command = event["input"].get("command")
    if event["name"] != "Bash" or not isinstance(command, str):
        return None
    run = leading(command)
    return tag(os.path.basename(run[0])) if run else "unknown"


def leading(command):
    """The words of a command's first simple command as `program` finds it (its program first),
    or an empty list."""
    found = pieces(command)
    while len(found) > 1 and found[0][2] in ("&&", ";") and (
            found[0][0][:1] == ["cd"] or (found[0][0][0] == "export" and len(found[0][0]) > 1
                                          and all(ASSIGNED.match(w) for w in found[0][0][1:]))):
        found = found[1:]
    run = found[0][0] if found else []
    while run:  # `> o.log 2>&1 pytest`: `>` and `o.log`, `2`, `>&` and `1`
        if run[0].isdigit() and len(run) > 1 and redirection(run[1]):
            run = run[1:]
        elif redirection(run[0]):
            run = run[2:]
        elif run[0] == "time":  # `time -p env A=1 pytest`: `pytest`; a bare `time -p`: `time`
            rest = run[1:]
            while rest and rest[0].startswith("-"):
                rest = rest[1:]
            if not rest:
                break
            run = unwrap(rest)
        else:
            break
    return run


def bash_lines(agent, events):
    """The `bash` lines: the agent's Bash calls by program, the most carried characters first
    (then result characters, calls, name), the first BASH_TOP, then `other` for the rest."""
    if events is None:
        return [" | ".join(["bash", tag(agent)] + ["unknown"] * 4)]
    names = {e["id"]: program(e) for e in events if e["kind"] == "call"}
    by = {}
    for event in events:
        name = names.get(event["id"]) if event["kind"] in ("call", "result") else None
        if name:
            entry = by.setdefault(name, [0, 0])
            entry[0 if event["kind"] == "call" else 1] += \
                1 if event["kind"] == "call" else event["chars"]
    held = carried(events, program)
    order = sorted(by, key=lambda n: (-held.get(n, 0), -by[n][1], -by[n][0], n))
    rows = [(n, by[n][0], by[n][1], held.get(n, 0)) for n in order[:BASH_TOP]]
    rest = order[BASH_TOP:]
    if rest:
        rows.append(("other", sum(by[n][0] for n in rest), sum(by[n][1] for n in rest),
                     sum(held.get(n, 0) for n in rest)))
    return [" | ".join(["bash", tag(agent)] + [str(v) for v in row]) for row in rows]


def prefix_line(agent, events):
    if events is None:
        return " | ".join(["prefix", tag(agent)] + ["unknown"] * 3)
    prompts = [e["prompt"] for e in events if e["kind"] == "request"]
    if not prompts:
        return " | ".join(["prefix", tag(agent), "none"])
    total = sum(prompts)
    share = "%.1f" % min(100.0, 100.0 * prompts[0] * len(prompts) / total) if total \
        else "unknown"
    return " | ".join(["prefix", tag(agent), str(prompts[0]), str(total), share])


TESTS = re.compile(r"\b(?:unittest|pytest|ctest)\b(?!\.)|\bmake (?:test|check)\b"
                   r"|\b(?:npm(?: run)?|yarn|pnpm|go|cargo|mvn|gradle) test\b")
LOGGED = re.compile(r">>?\s*[^\s;&|]+\.log\b.*\becho \$\?", re.S)
RUNNERS = ("sh", "bash", "pwsh", "powershell")  # with Python's, run a wrapper script
WRAPPER_SCRIPT = re.compile(r"(?i)(?:test|valid)[^\\/]*\.(?:sh|ps1|py)$")
SHOWN = ("tail", "head")  # a test's output piped into one hides its status
PASSES = (re.compile(r"\b\d+ passed\b"), re.compile(r"test result: ok\b"),
          re.compile(r"ok\s+\S+\s+(?:\d|\(cached\))"))
FAILS = re.compile(r"\b[1-9]\d* (?:failed|errors?)\b|^FAILED \(|test result: FAILED"
                   r"|^FAIL\b|^ERROR\b")
LOGS = (".log", ".out", ".txt")  # a log's endings: only a read of one can be green
NUMBERED = re.compile(r"^\s*\d+(?:\t|\u2192)")  # a Read result's line-number prefix


def passed(lines):
    """True when the lines (a result's shown end) hold a pass summary and no failure: pytest's
    `N passed` (no `failed` or `error`), unittest's `OK` after `Ran N tests`, cargo's `test
    result: ok`, go's `ok  <package>  <time>`."""
    found, ran = False, False
    for line in lines:
        line = NUMBERED.sub("", line).strip()
        if FAILS.search(line):
            return False
        if re.match(r"Ran \d+ tests?\b", line):
            ran = True
        elif ran and re.fullmatch(r"OK(?: \(.*\))?", line):
            found = True
        elif PASSES[0].search(line) or PASSES[1].search(line) or PASSES[2].match(line):
            found = True
    return found


def green(event, result):
    """True for a call that ran a test or validation command that passed, or read a log whose
    shown end has a pass summary (see `--after-green`)."""
    command = event["input"].get("command")
    if result is None or result["error"]:
        return False
    end = result.get("end") or [result.get("tail", "")]
    if event["name"] == "Read":
        return log_file(event["input"].get("file_path")) and not result.get("failed") \
            and passed(end)
    if event["name"] != "Bash" or not isinstance(command, str):
        return False
    if event["input"].get("run_in_background") is True:
        return False  # a launch: nothing has run yet
    if LOGGED.search(command):  # the status is printed, the call itself does not fail
        return result["tail"] == "0"
    if result.get("failed"):
        return False  # a failure summary shown anywhere: never green
    if not any(test_run(run) for run, _ in simple(command)):
        return log_read(command) and passed(end)
    return not (masked(command) or filtered(command)) or passed(end)


def log_read(command):
    """True for a Bash call whose every command reads only logs (`log_file`): each one a read
    (`bash_read`) whose paths (`read_paths`) are all logs, a `cd` aside, or `tail` or `head`
    reading a pipe (`cat a.log | tail -5`). `tail -3 x.log && cat notes.md` is no log read."""
    found, after = pieces(command), ""
    for run, _, sep in found:
        name = os.path.basename(run[0])
        text = " ".join(word if operator(word) else shlex.quote(word) for word in run)
        if name == "cd" and after not in ("|", "|&"):
            pass
        elif after in ("|", "|&"):
            if name not in SHOWN or read_paths(text):
                return False
        else:
            paths = read_paths(text) if bash_read(text) else []
            if not paths or not all(log_file(path) for path in paths):
                return False
        after = sep.strip("\n") or "\n"
    return bool(found)


def log_file(path):
    """True for a path whose name ends in one of LOGS (`.log`, `.out`, `.txt`): a log a pass
    summary in which counts; a source or a note (`test_doc.py`, `notes.md`) does not."""
    return isinstance(path, str) and path.lower().endswith(LOGS)


def wrapper_test(words):
    """True for a run of a wrapper script whose name holds `test` or `valid` (`.sh`, `.ps1`,
    `.py`) by sh, bash, pwsh, powershell or Python: `bash scripts/validate.sh`."""
    name = re.split(r"[\\/]", words[0])[-1].lower()
    name = name[:-4] if name.endswith(".exe") else name
    if name not in RUNNERS and not PYTHON.match(name):
        return False
    script = next((word for word in words[1:] if not word.startswith("-")), "")
    return bool(WRAPPER_SCRIPT.search(re.split(r"[\\/]", script)[-1]))


def test_run(run):
    """True for a simple command (`simple`'s) that runs a test: `TESTS` in its words before a
    redirection, or a wrapper script (`wrapper_test`); not one of the commands that change a
    file by their own words. Redirections before the command word (`> o.log pytest`, `2>&1`)
    are skipped; a run of redirections only is no test run."""
    while run and (redirection(run[0]) or (run[0].isdigit() and len(run) > 1
                                           and redirection(run[1]))):
        run = run[1:] if run[0].isdigit() else run[2:]  # the operator and its target
    words = next((run[:at] for at, w in enumerate(run) if operator(w)), run)
    if not words:  # only a redirection (`> o.log`): no command, no test run
        return False
    return os.path.basename(run[0]) not in SEDS + ("perl", "tee", "mv", "cp", "git", "patch",
                                                   "echo", "printf") \
        and (bool(TESTS.search(" ".join(words))) or wrapper_test(words))


def masked(command):
    """True when the call's status may not be one of its test runs': any test run's output is
    piped into `tail` or `head`, or more commands follow it after a `;`, a newline or a lone
    `&` (`pytest a; pytest b`: the call's status is `b`'s alone)."""
    found = pieces(command)
    for at in (at for at, (run, _, _) in enumerate(found) if test_run(run)):
        piped = True
        for step in range(at, len(found) - 1):
            sep = found[step][2].strip("\n") or "\n"
            if sep in ("|", "|&") and piped:
                if os.path.basename(found[step + 1][0][0]) in SHOWN:
                    return True
            else:
                piped = False
            if ";" in sep or sep in ("\n", "&"):
                return True
    return False


def filtered(command):
    """True when a test run's shown output may not be its own, or a failure is excused: its
    output piped (through any `tee`) into a command other than `tee` (`grep -c`, `grep`, `wc`;
    `tail` and `head`: `masked`), or a `||` after it (`|| true`, `|| :`); `; true` is
    `masked`'s."""
    found = pieces(command)
    for at in (at for at, (run, _, _) in enumerate(found) if test_run(run)):
        piped = True
        for step in range(at, len(found) - 1):
            sep = found[step][2].strip("\n") or "\n"
            if sep == "||":
                return True
            if sep in ("|", "|&") and piped:
                if os.path.basename(found[step + 1][0][0]) != "tee":
                    return True
            else:
                piped = False
    return False


def tee_of_test(found, at):
    """True for a `tee` simple command right after a test run: `pytest | tee out.txt` writes
    the test's output, no change of its own."""
    return at > 0 and os.path.basename(found[at][0][0]) == "tee" and test_run(found[at - 1][0])


def tested_after(command, root=None):
    """True for a command that runs its test after its last change (`sed -i ... && pytest`;
    not `pytest && sed -i ...`), as `green` finds a test in the simple commands after it. A
    test run is no change here: its output written to a file, or the whole-text Python rule
    (`python3 -m pytest` beside a Python edit)."""
    found = simple(command)
    at = max((at for at, (run, values) in enumerate(found) if changed(run, values, command, root)
              and not test_run(run) and not tee_of_test(found, at)), default=-1)
    rest = " ; ".join(" ".join(run) for run, _ in found[at + 1:])
    return bool(TESTS.search(rest) or LOGGED.search(rest)) \
        or any(test_run(run) for run, _ in found[at + 1:])


def changes(event):
    """True for a call that changes a file: an edit tool's, or a Bash change; a write outside
    the call's working folder (its record's `cwd`, as `outside`) is none."""
    command = event["input"].get("command")
    root = event.get("cwd")
    if event["name"] in EDITS:
        return not outside(event["input"].get(
            "notebook_path" if event["name"] == "NotebookEdit" else "file_path"), root)
    return event["name"] == "Bash" and isinstance(command, str) and bash_change(command, root)


def after_green_line(agent, events):
    if events is None:
        return " | ".join(["after green", tag(agent), "unknown"])
    results = {e["id"]: e for e in events if e["kind"] == "result"}
    _, before = counted(events)
    edited = max((at for at, e in enumerate(events) if e["kind"] == "call"
                  and changes(e) and not results.get(e["id"], {}).get("error")),
                 default=None)
    found = None if edited is None else next(  # a Bash change can be its own green
        (at for at in range(edited, len(events)) if events[at]["kind"] == "call"
         and green(events[at], results.get(events[at]["id"])) and (
             at > edited or tested_after(events[at]["input"]["command"],
                                         events[at].get("cwd")))), None)
    if found is None:
        return " | ".join(["after green", tag(agent), "none"])
    later = events[found + 1:]
    asked = [e for e in later if e["kind"] == "request"]
    return " | ".join(["after green", tag(agent), "%d of %d" % (before[found], before[-1]),
                       str(len(asked)), str(sum(e["kind"] == "call" for e in later)),
                       str(sum(e["output"] for e in asked)), str(sum(e["prompt"] for e in asked))])


WAITING = re.compile(r"(?i)\bwait(?:s|ed|ing)?\b|\bstill (?:running|going|in progress|pending)\b"
                     r"|\bnot (?:yet )?(?:done|finished|complete)\b")
WAKE = 3  # requests at most in a wake episode that only waits
HANDBACK = "SubagentHandback"
DISPATCHES = ("Agent", "Task")  # a fresh agent
ACTS = (HANDBACK, "SendMessage") + DISPATCHES  # a wake that calls one acts
FRESH = 600  # seconds after a block within which a dispatch is a fresh one
RESEND = 60  # seconds after a block within which the same message again is a resend


def target_of(given):
    """(target, message) of a SendMessage call's input."""
    to = given.get("to") if isinstance(given.get("to"), str) and given.get("to") \
        else given.get("recipient")
    said = given.get("message", given.get("content"))
    try:
        said = said if isinstance(said, str) else json.dumps(said, sort_keys=True)
    except (TypeError, ValueError, RecursionError):
        said = repr(said)
    return (to if isinstance(to, str) else None), said


def waits(events):
    """(notification wakes, wake-only requests, foreground poll commands, foreground marker
    waits, background poll-loop commands, resume-nudge blocks, resume resends, blocks then fresh
    dispatch) of a conversation's events (see `--tools`)."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import poll_hint
    results = {e["id"]: e for e in events if e["kind"] == "result"}
    wakes = alone = polls = markers = background = 0
    starter, episode = None, None  # episode: [requests, acted, waiting text]

    def close():
        return episode[0] if episode and episode[0] <= WAKE and not episode[1] \
            and episode[2] else 0
    sends = []  # (index, target, message, block result or None) of the SendMessage calls
    for at, event in enumerate(events):
        kind = event["kind"]
        if kind == "prompt":
            alone += close()
            starter, episode = "notification" if event["notification"] else "prompt", None
        elif kind == "result":
            starter = "result"
        elif kind == "request":
            if starter == "notification":
                wakes += 1
                episode = [0, False, False]
            starter = None
            if episode:
                episode[0] += 1
                episode[2] = episode[2] or bool(WAITING.search(event["text"]))
        elif kind == "call":
            name, given = event["name"], event["input"]
            if episode and (name in ACTS or changes(event)):
                episode[1] = True
            command = given.get("command")
            if name in ("Bash", "PowerShell") and isinstance(command, str):
                try:
                    found = poll_hint.classify(name, command,
                                               given.get("run_in_background") is True)
                except Exception:  # its parse fails open, as the hook's
                    found = None
                polls += found == "poll"
                markers += found == "marker"
                background += found == "background"
            elif name == "SendMessage":
                done = results.get(event["id"])
                blocked = done if done and done["nudge"] and (
                    done["error"] or "block" in done["head"].lower()) else None
                sends.append((at, *target_of(given), blocked))
    alone += close()
    blocks = resends = fresh = 0
    for n, (at, to, said, blocked) in enumerate(sends):
        if not blocked:
            continue
        blocks += 1
        again = next((s for s in sends[n + 1:] if s[1] == to), None)
        if again and again[2] == said and None not in (blocked["at"], events[again[0]]["at"]) \
                and events[again[0]]["at"] - blocked["at"] <= RESEND:
            resends += 1
        stop = again[0] if again else len(events)
        fresh += blocked["at"] is not None and any(
            e["kind"] == "call" and e["name"] in DISPATCHES and e["at"] is not None
            and 0 <= e["at"] - blocked["at"] <= FRESH for e in events[at:stop])
    return wakes, alone, polls, markers, background, blocks, resends, fresh


def waits_line(agent, events):
    if events is None:
        return " | ".join(["waits", tag(agent)] + ["unknown"] * 8)
    return " | ".join(["waits", tag(agent)] + [str(v) for v in waits(events)])


NORMAL = ((re.compile(r"\"[^\"]*\"|'[^']*'|`[^`]*`"), "Q"),  # quoted strings
          (re.compile(r"(?:[A-Za-z]:)?[\w.~-]*[/\\][^\s:,;()\[\]]*"), "P"),  # paths
          (re.compile(r"\b(?:0x)?(?=[0-9a-fA-F]*\d)(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{6,}\b"),
           "H"),  # hex ids
          (re.compile(r"\d+"), "N"))


BARE_EXIT = re.compile(r"\s*Exit code -?\d+\s*$")  # how a failed Bash call's result begins
TRACEBACK = re.compile(r"\s*Traceback \(most recent call last\):\s*$")  # says nothing either
MISSING = "File does not exist"  # a Read of a missing file: the path is the call's
TOO_BIG = re.compile(r"File content \(\d+ tokens\) exceeds")  # a Read too large: the same
LS_MISSING = re.compile(r"ls: cannot access (?:'([^']*)'|\"([^\"]*)\"|(\S+?)):")


def signature(name, line, after="", command=None, tail="", exception="", path=None):
    """An error's signature: its tool and its first line without quoted strings, paths, hex ids
    and digits. A bare `Exit code N` first line (every failed Bash call's) says nothing of the
    failure: then the command's first word (as for searches) and the output's last non-blank
    line (`tail`; none given: the first non-blank line after the first, `after`), so unrelated
    failures are no repeats; for a Python traceback, its exception line (`traceback_end`). The
    file's basename stays in the signature of a Read `File does not exist` or `File content (N
    tokens) exceeds` (`path`: the call's) and of an `ls: cannot access` line."""
    base = ""
    if name == "Read" and isinstance(path, str) and (MISSING in line or TOO_BIG.search(line)):
        base = re.split(r"[\\/]", path)[-1]
    if BARE_EXIT.match(line):
        word = first(command) if isinstance(command, str) else []
        chosen = exception or tail or after
        line = " ".join([os.path.basename(word[0]) if word else "", chosen or line])
    missing = LS_MISSING.search(line)
    if missing:
        base = re.split(r"[\\/]", next(g for g in missing.groups() if g is not None))[-1]
    for pattern, mark in NORMAL:
        line = pattern.sub(mark, line)
    return tag(name), " ".join(line.split() + ([base] if base else []))


def error_line(agent, events):
    if events is None:
        return " | ".join(["errors", tag(agent)] + ["unknown"] * 4)
    names, before = counted(events)
    given = {e["id"]: e["input"] for e in events if e["kind"] == "call"}
    seen, errors, repeated, first_repeat = set(), 0, 0, None
    for at, event in enumerate(events):
        if event["kind"] != "result" or not event["error"] or event["id"] not in names:
            continue
        errors += 1
        use = given.get(event["id"], {})
        mark = signature(names[event["id"]], event["head"], event["after"], use.get("command"),
                         (event.get("end") or [event.get("tail", "")])[-1],
                         event.get("exception", ""), use.get("file_path"))
        if mark in seen:
            repeated += 1
            first_repeat = at if first_repeat is None else first_repeat
        seen.add(mark)
    after = 0 if first_repeat is None else before[-1] - before[first_repeat + 1]
    return " | ".join(["errors", tag(agent)] + [str(v) for v in (errors, len(seen), repeated,
                                                                  after)])


LARGE = 8000  # a tool result over this many characters is a large one (`large` line)
BAND = (12000, 30000)  # Bash results in this range: what an output-spilling hook would catch


COMMAND = re.compile(r"<command-name>/?(?:[\w.-]+:)?manager</command-name>")  # `/manager`
LOADED = re.compile(r"Base directory for this skill: \S*[/\\]skills[/\\]manager[/\\]?(?:\s|$)")


def starts_manager(record):
    """Whether a record starts the `manager` skill (never `manager-retro` or another one): a
    Skill call of `manager` or `<plugin>:manager`, the `/manager` or `/<plugin>:manager` command,
    outside a hand-back (`origin.kind` `peer`), or the `isMeta` record without an `origin.kind`
    that loads the skill ("Base directory for this skill: .../skills/manager"): a hand-back or a
    subagent's message quoting either is no start."""
    for use in blocks(record, "tool_use"):
        given = use.get("input")
        skill = given.get("skill") if isinstance(given, dict) else None
        if use.get("name") == "Skill" and isinstance(skill, str) \
                and skill.lstrip("/").rsplit(":", 1)[-1] == "manager":
            return True
    message = record.get("message")
    if record.get("type") != "user" or not isinstance(message, dict):
        return False
    origin = record.get("origin")
    kind = origin.get("kind") if isinstance(origin, dict) else None
    said = text(message.get("content"))
    if kind != "peer" and COMMAND.search(said):
        return True
    return record.get("isMeta") is True and not isinstance(kind, str) \
        and bool(LOADED.search(said))


def scan(paths, since=None, sidechains=True):
    """(calls, results, manager) of one conversation's transcript files, or None when no file
    can be read. calls: {call id: its `tool_use` block}, in file order; results: {call id:
    (chars, is_error)}, each once, by its call's id; manager: whether the conversation invoked
    the `manager` skill (`starts_manager`). `sidechains` as in
    `read`."""
    uses, results, manager, opened = {}, {}, False, False
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                opened = True
                for line in fh:
                    try:
                        record = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(record, dict) \
                            or since is not None and (when(record) or -1) < since \
                            or not sidechains and record.get("isSidechain") is True:
                        continue
                    for use in blocks(record, "tool_use"):
                        if isinstance(use.get("id"), str):
                            uses.setdefault(use["id"], use)
                    for done in blocks(record, "tool_result"):
                        if isinstance(done.get("tool_use_id"), str):
                            results.setdefault(done["tool_use_id"], (
                                size(done.get("content")), done.get("is_error") is True))
                    manager = manager or starts_manager(record)
        except OSError:
            continue
    return (uses, results, manager) if opened else None


def large(paths, since=None, sidechains=True):
    """({tool: [large results, their chars]}, Bash results within BAND) of one conversation's
    transcript files, or None when no file can be read. A result counts once, by its call's id.
    `sidechains` as in `read`."""
    found = scan(paths, since, sidechains)
    return None if found is None else sized(found)


def sized(found):
    """What `large` returns, from what `scan` found."""
    uses, results, _ = found
    by_tool, band = {}, 0
    for key, (chars, _) in results.items():
        if key not in uses:  # its call is not counted (before `--since`)
            continue
        name = uses[key].get("name")
        band += name == "Bash" and BAND[0] <= chars <= BAND[1]
        if chars > LARGE:
            entry = by_tool.setdefault(tag(name), [0, 0])
            entry[0] += 1
            entry[1] += chars
    return by_tool, band


GIT_KINDS = ("diff", "log", "show", "status", "grep", "blame")  # `git-<kind>`; other git: other
KINDS = ("cat", "sed", "head", "tail", "grep", "rg", "find", "ls")  # printed as they are
TEST_PROGRAMS = ("pytest", "ctest", "jest", "vitest", "mocha", "phpunit", "rspec", "tox", "nox")
GIT_VALUED = ("-C", "-c", "--git-dir", "--work-tree", "--namespace")  # git options with a value


def command_kind(command):
    """A Bash command's kind from an allowlist, never a word of the command itself: `test` (a
    simple command `--after-green` takes for a test run, or a test runner's program), `git-diff`,
    `git-log`, `git-show`, `git-status`, `git-grep`, `git-blame`, or the program when it is one of
    KINDS; anything else (a script, another program, another git command) is `other`."""
    if not isinstance(command, str):
        return "other"
    run = leading(command)
    name = os.path.basename(run[0]) if run else ""
    if name in TEST_PROGRAMS or any(test_run(words) for words, _ in simple(command)):
        return "test"
    if name == "git":
        rest = run[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[2 if rest[0] in GIT_VALUED else 1:]
        return "git-" + rest[0] if rest and rest[0] in GIT_KINDS else "other"
    return name if name in KINDS else "other"


def outputs(found):
    """({kind: [results, chars, of them within BAND]} of the Bash results over LARGE characters
    by `command_kind`, [whole reads, chars, re-reads unchanged, chars, re-reads after a change,
    chars, ranged parts, chars]) from what `scan` found. A whole read: a Read call without
    `offset` or `limit` whose result is over LARGE characters; a re-read: a Read of lines an
    earlier Read call (that did not fail) of the path read too (either one whole, or their
    ranges overlap), unchanged when no Edit, MultiEdit, Write or NotebookEdit call of the path
    came between them, else after a change; a ranged part: a later Read of the path that
    overlaps none before. Paths are compared as hashes and never kept."""
    uses, results, _ = found
    kinds, reads, seen = {}, [0] * 8, {}  # seen: {path hash: [[span, edited since], ...]}
    for key, use in uses.items():
        given = use.get("input") if isinstance(use.get("input"), dict) else {}
        path = given.get("file_path", given.get("notebook_path"))
        mark = hashlib.sha256(path.encode("utf-8", "replace")).digest() \
            if isinstance(path, str) else None
        if use.get("name") in EDITS:
            for before in seen.get(mark, ()):
                before[1] = True
            continue
        if key not in results:
            continue
        chars, error = results[key]
        if use.get("name") == "Bash" and chars > LARGE:
            entry = kinds.setdefault(command_kind(given.get("command")), [0, 0, 0])
            entry[0] += 1
            entry[1] += chars
            entry[2] += BAND[0] <= chars <= BAND[1]
        elif use.get("name") == "Read" and mark is not None and not error:
            if "offset" not in given and "limit" not in given and chars > LARGE:
                reads[0] += 1
                reads[1] += chars
            lines = span(given)
            if mark in seen:
                shared = [changed for before, changed in seen[mark] if overlap(lines, before)]
                at = (4 if shared[-1] else 2) if shared else 6  # the latest one that overlaps
                reads[at] += 1
                reads[at + 1] += chars
            seen.setdefault(mark, []).append([lines, False])
    return kinds, reads


READ_LIMIT = 2000  # the lines a Read call without a `limit` returns


def span(given):
    """The lines a Read call asks for: (first, last), None for whole (no `offset` or `limit`:
    lines 1 to READ_LIMIT); without a `limit` (or one that is no number) READ_LIMIT lines,
    without an `offset` from line 1."""
    if "offset" not in given and "limit" not in given:
        return None
    first = given.get("offset")
    first = first if isinstance(first, int) and not isinstance(first, bool) else 1
    count = given.get("limit")
    if isinstance(count, int) and not isinstance(count, bool) and count > 0:
        return first, first + count - 1
    return first, first + READ_LIMIT - 1


def overlap(one, two):
    """Whether two `span`s share a line (a whole read: lines 1 to READ_LIMIT)."""
    one, two = (part or (1, READ_LIMIT) for part in (one, two))
    return one[0] <= two[1] and two[0] <= one[1]


def large_line(agent, found):
    """`large | agent | results | chars | tool:results:chars,... | bash 12000-30000`, or None
    when the agent has no result over LARGE characters; `unknown` values (`found` None) for a
    transcript that can't be read."""
    if found is None:
        return " | ".join(["large", tag(agent)] + ["unknown"] * 4)
    if not found[0]:
        return None
    by_tool, band = found
    ranked = sorted(by_tool.items(), key=lambda item: (-item[1][1], item[0]))
    return " | ".join(["large", tag(agent), str(sum(v[0] for v in by_tool.values())),
                       str(sum(v[1] for v in by_tool.values())),
                       ",".join("%s:%d:%d" % (name, v[0], v[1]) for name, v in ranked),
                       str(band)])


BANDS = ((40000, "under 40000"), (100000, "40000-100000"), (200000, "100000-200000"),
         (None, "200000 and over"))
HOUR = 3600  # the longest prompt-cache lifetime: a longer gap re-writes the context
LENGTHS = ((HOUR, "under 1h"), (2 * HOUR, "1-2h"), (4 * HOUR, "2-4h"), (8 * HOUR, "4-8h"),
           (None, "over 8h"))  # a main gap's length: up to and including the top
ENDERS = ("human", "peer", "task-notification", "tool-result", "other")
FIXED = (2, 1, 332)  # the Claude Code release that fixed idle compaction for subscribers
RELEASES = ("before 2.1.332", "2.1.332 and later", "unknown")
SHORT = 300  # the 5-minute cache life, the shortest (a 1h cache write keeps 1 hour): 5 min on


def utc(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def band(context):
    return next(label for top, label in BANDS if top is None or context < top)


def length(seconds):
    return next(label for top, label in LENGTHS if top is None or seconds <= top)


def release(version):
    """A Claude Code version's bucket in RELEASES."""
    found = re.match(r"(\d+)\.(\d+)\.(\d+)", version) if isinstance(version, str) else None
    if not found:
        return RELEASES[2]
    return RELEASES[1] if tuple(int(part) for part in found.groups()) >= FIXED else RELEASES[0]


def tally(gaps):
    """The gaps longer than an hour, shared by `--gaps` and `--all`: ({band: [gaps, warm, cold,
    rewrite tokens]} of those with no compaction in them, {trigger: gaps} of those with one (no
    resume and no rewrite: the context was replaced))."""
    over = dict((label, [0, 0, 0, 0]) for _, label in BANDS)
    crossed = dict.fromkeys(TRIGGERS + ("other",), 0)
    for gap in gaps:
        if gap["seconds"] <= HOUR:
            continue
        if gap["compacted"]:
            crossed[gap["trigger"]] += 1
            continue
        entry = over[band(gap["context"])]
        entry[0] += 1
        entry[2 if gap["cold"] else 1] += 1
        entry[3] += gap["write_1h"] + gap["write_5m"]
    return over, crossed


def tally_lines(over, crossed, columns=((0, "gaps over %d"),)):
    """The band lines of `tally`'s `over` (one per column) and its compaction line."""
    out = [" | ".join([name % HOUR] + ["%s %d" % (label, over[label][column])
                                       for _, label in BANDS]) for column, name in columns]
    return out + [" | ".join(["compactions over %d" % HOUR] + ["%s %d" % (how, crossed[how])
                                                               for how in crossed])]


def gap_lines(found, least):
    """The `gap` lines of the main conversation's gaps of `least` seconds or more, oldest
    first, then the `gaps over 3600` line (the gaps longer than an hour with no compaction, by
    context band) and the `compactions over 3600` line (those with one, by trigger). `found`
    None (no transcript that can be read, or none with timestamps): only those two, `unknown`."""
    if found is None:
        return [" | ".join(["gaps over %d" % HOUR] + ["%s unknown" % label
                                                      for _, label in BANDS]),
                " | ".join(["compactions over %d" % HOUR] + ["%s unknown" % how
                                                             for how in TRIGGERS + ("other",)])]
    out = []
    for gap in sorted(found, key=lambda g: g["start"]):
        if gap["seconds"] >= least:
            out.append(" | ".join([
                "gap", utc(gap["start"]), str(int(gap["seconds"])), str(gap["context"]),
                str(gap["read"]), str(gap["write_1h"]), str(gap["write_5m"]),
                "cold" if gap["cold"] else "warm",
                "compaction " + gap["trigger"] if gap["compacted"] else "no compaction",
                gap["ender"]]))
    return out + tally_lines(*tally(found))


GROUPS = ("main", "worker", "implementer", "researcher", "reviewer", "other")
TOKENS = (("input", "input"), ("output", "output"), ("read", "cache read"),
          ("write_5m", "cache write 5m"), ("write_1h", "cache write 1h"))


def group(kind):
    """The `--all` group of a subagent's type (`manager-plugin:worker` → `worker`)."""
    name = kind.rsplit(":", 1)[-1] if isinstance(kind, str) else None
    return name if name in GROUPS[1:] else "other"


def add_large(into, found):
    """Adds what `large` found to a group's [{tool: [results, chars]}, band]; an MCP tool
    counts as `mcp`, so no server's name is printed."""
    for name, (results, chars) in found[0].items():
        entry = into[0].setdefault("mcp" if name.startswith("mcp__") else name, [0, 0])
        entry[0] += results
        entry[1] += chars
    into[1] += found[1]


def add(into, values):
    """Adds a list of numbers into another, place by place."""
    for at, value in enumerate(values):
        into[at] += value


def every_session(days, since=None, now=None, gaps=True):
    """What `--all` counts over every main-session transcript under the projects folder
    (`projects/*/*.jsonl`, as `find` looks for one session; an old layout's `agent-*.jsonl`
    there is a subagent's) and every subagent transcript (`projects/*/*/subagents/agent-*.jsonl`)
    changed in the last `days` days: a dict with `sessions` (main transcripts with a timed
    request; `read`'s, sidechain records skipped), `subagents`, `unreadable` (files that can't
    be opened, or with no record that can be read), `range` (main ones with no timed request in
    the window), `large`: {group: [{tool: [results, chars]}, band]}, `bash`: {group: {kind:
    [results, chars, band]}}, `reads`: {group: `outputs`'s reads}, `tokens`: {`main` or
    `subagents`: the TOKENS sums}, `idle` (sessions whose last request ended over an hour before
    `now` with nothing sent after it), with `gaps` the main transcripts' gaps (each with `manager`
    and `file`, its transcript's number), `requests` [(a main request's start, its file's
    number)] and `subgaps`: {(group, `5-60m` or `over 1h`, `tool-result` or `message`): [gaps,
    warm, cold, rewrite tokens]} of the subagents' gaps from 5 minutes on (no compaction)."""
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"),
                                                                 ".claude")
    now = time.time() if now is None else now
    oldest = now - days * 86400
    out = {"sessions": 0, "subagents": 0, "unreadable": 0, "range": 0, "idle": 0, "gaps": [],
           "requests": [], "subgaps": {}, "large": dict((name, [{}, 0]) for name in GROUPS),
           "bash": dict((name, {}) for name in GROUPS),
           "reads": dict((name, [0] * 8) for name in GROUPS),
           "tokens": {"main": [0] * len(TOKENS), "subagents": [0] * len(TOKENS)}}
    projects = os.path.join(glob.escape(config), "projects")

    def recent(path):
        try:
            return os.path.getmtime(path) >= oldest
        except OSError:
            out["unreadable"] += 1
            return False

    def count_in(name, found, total, side):
        add_large(out["large"][name], sized(found))
        kinds, reads = outputs(found)
        for kind, values in kinds.items():
            add(out["bash"][name].setdefault(kind, [0, 0, 0]), values)
        add(out["reads"][name], reads)
        add(out["tokens"][side], [total[key] for key, _ in TOKENS])

    mains, subs = [], []
    for path in sorted(glob.glob(os.path.join(projects, "*", "*.jsonl"))):
        (subs if os.path.basename(path).startswith("agent-") else mains).append(path)
    subs += sorted(glob.glob(os.path.join(projects, "*", "*", "subagents", "agent-*.jsonl")))
    for number, path in enumerate(mains):
        if not recent(path):
            continue
        found = []
        total = read([path], since, gaps=found if gaps else None, sidechains=False)
        seen = scan([path], since, sidechains=False) if total else None
        if seen is None or not total["parsed"]:
            out["unreadable"] += 1
            continue
        if not total["requests"] or total["start"] is None:
            out["range"] += 1
            continue
        out["sessions"] += 1
        for gap in found:
            gap.update(manager=seen[2], file=number)
        out["gaps"] += found
        out["requests"] += [(at, number) for at in total["times"]]
        out["idle"] += total["last"] is not None and not total["resumed"] \
            and now - total["last"] > HOUR
        count_in("main", seen, total, "main")
    for path in subs:
        if not recent(path):
            continue
        found = []
        total = read([path], since, waits=False, gaps=found if gaps else None)
        seen = scan([path], since) if total else None
        if seen is None or not total["parsed"]:
            out["unreadable"] += 1
            continue
        out["subagents"] += 1
        name = group(role([os.path.dirname(path)],
                          os.path.basename(path)[len("agent-"):-len(".jsonl")]))
        count_in(name, seen, total, "subagents")
        for gap in found:
            if gap["seconds"] < SHORT or gap["compacted"]:
                continue
            entry = out["subgaps"].setdefault((
                name, "5-60m" if gap["seconds"] <= HOUR else "over 1h",
                "tool-result" if gap["ender"] == "tool-result" else "message"), [0, 0, 0, 0])
            add(entry, (1, not gap["cold"], gap["cold"], gap["write_1h"] + gap["write_5m"]))
    out["requests"].sort()
    return out


def cells(found, least):
    """`--all`'s per-gap breakdown of the main gaps of `least` seconds or more without a
    compaction: the `gap cell`, `gap band` and `gap version` lines, non-empty ones only."""
    by_cell, by_band, by_release = {}, {}, {}
    for gap in found["gaps"]:
        if gap["seconds"] < least or gap["compacted"]:
            continue
        key = (length(gap["seconds"]), gap["ender"], gap["manager"])
        add(by_cell.setdefault(key, [0, 0, 0, 0]),
            (1, not gap["cold"], gap["cold"], gap["write_1h"] + gap["write_5m"]))
        by_band.setdefault(gap["ender"], dict.fromkeys([label for _, label in BANDS], 0))[
            band(gap["context"])] += 1
        by_release.setdefault(gap["ender"], dict.fromkeys(RELEASES, 0))[
            release(gap["version"])] += 1
    order = [label for _, label in LENGTHS]
    out = [" | ".join(["gap cell", span, ender, "manager " + ("yes" if run else "no")]
                      + ["%s %d" % pair for pair in zip(("gaps", "warm", "cold", "rewrite"),
                                                        by_cell[span, ender, run])])
           for span, ender, run in sorted(by_cell, key=lambda k: (
               order.index(k[0]), ENDERS.index(k[1]), not k[2]))]
    for name, table in (("gap band", by_band), ("gap version", by_release)):
        out += [" | ".join([name, ender] + ["%s %d" % pair for pair in table[ender].items()])
                for ender in ENDERS if ender in table]
    return out


def warm_check(found):
    """`warm over 3600 check`: the warm resumes after main gaps longer than an hour with no
    compaction, and of them those that read under 40,000 tokens (a prefix that other sessions
    share, the system prompt and tools, can stay cached), those with a request of another main
    transcript inside the gap (it may have kept that shared prefix cached), those that still
    wrote over a tenth of the earlier context (a partial hit: warm only by the half rule), and
    those with none of these."""
    warm = small = other = partial = neither = 0
    starts = [at for at, _ in found["requests"]]
    for gap in found["gaps"]:
        if gap["seconds"] <= HOUR or gap["compacted"] or gap["cold"]:
            continue
        warm += 1
        low = gap["read"] < BANDS[0][0]
        at = bisect.bisect_right(starts, gap["start"])
        busy = False
        while at < len(starts) and starts[at] < gap["start"] + gap["seconds"]:
            if found["requests"][at][1] != gap["file"]:
                busy = True
                break
            at += 1
        part = (gap["write_1h"] + gap["write_5m"]) * 10 > gap["context"]
        small += low
        other += busy
        partial += part
        neither += not (low or busy or part)
    return " | ".join(["warm over %d check" % HOUR, "warm %d" % warm, "read under 40000 %d"
                       % small, "another session active %d" % other, "wrote over a tenth %d"
                       % partial, "none of these %d" % neither])


def all_lines(days, least, found):
    """The `--all` summary: no session, path, name or content, only counts. The `large all`,
    `large bash` and `large read` lines by group and the `tokens` lines; with `least`
    (`--gaps`), the gaps over an hour by context band (`tally`'s lines), the per-gap breakdown
    (`cells`), the idle sessions, `warm_check` and the subagents' gaps."""
    gaps = found["gaps"]
    head = ["all sessions", "days %g" % days, "sessions %d" % found["sessions"],
            "subagents %d" % found["subagents"], "unreadable %d" % found["unreadable"],
            "out of range %d" % found["range"]]
    if least is not None:
        head.append("gaps of %g or more %d" % (least, sum(g["seconds"] >= least for g in gaps)))
    out = [" | ".join(head)]
    for name in GROUPS:
        by_tool, in_band = found["large"][name]
        ranked = sorted(by_tool.items(), key=lambda item: (-item[1][1], item[0]))
        out.append(" | ".join([
            "large all", name, "results %d" % sum(v[0] for v in by_tool.values()),
            "chars %d" % sum(v[1] for v in by_tool.values()),
            ",".join("%s:%d:%d" % (tool, v[0], v[1]) for tool, v in ranked) or "none",
            "bash 12000-30000 %d" % in_band]))
    for name in GROUPS:
        kinds = found["bash"][name]
        ranked = sorted(kinds.items(), key=lambda item: (-item[1][1], item[0]))
        out.append(" | ".join(["large bash", name, ",".join(
            "%s:%d:%d:%d" % ((kind,) + tuple(v)) for kind, v in ranked) or "none"]))
    for name in GROUPS:
        reads = found["reads"][name]
        out.append(" | ".join(["large read", name] + ["%s %d:%d" % (label, reads[at],
                                                                     reads[at + 1])
                                                       for at, label in (
            (0, "whole over 8000"), (2, "re-read unchanged"), (4, "re-read after edit"),
            (6, "ranged parts"))]))
    for side in ("main", "subagents"):
        out.append(" | ".join(["tokens", side] + ["%s %d" % (label, value) for (_, label), value
                                                  in zip(TOKENS, found["tokens"][side])]))
    if least is None:
        return out
    out += tally_lines(*tally(gaps), columns=((0, "gaps over %d"), (1, "warm over %d"),
                                              (2, "cold over %d"), (3, "rewrite over %d")))
    out.append(warm_check(found))
    out += cells(found, least)
    out.append("idle never resumed | sessions %d" % found["idle"])
    for (name, span, ender), values in sorted(found["subgaps"].items(), key=lambda item: (
            GROUPS.index(item[0][0]), item[0][1] != "5-60m", item[0][2])):
        out.append(" | ".join(["subagent gaps", name, span, ender] + [
            "%s %d" % pair for pair in zip(("gaps", "warm", "cold", "rewrite"), values)]))
    return out


def last(path, tail=TAIL):
    """The context size at the last request in a transcript's last `tail` bytes (the figure
    `context at return` gives), or None: no request there, or no file that can be read (`back`
    reads the records)."""
    for _, size in back(path, tail):
        return size
    return None


def tag(value):
    """A value as one word that is safe in a ` | `-separated line."""
    text = re.sub(r"[^A-Za-z0-9_.:-]+", "_", value) if isinstance(value, str) else ""
    return text or "unknown"


def role(folders, agent):
    for folder in folders:
        try:
            with open(os.path.join(folder, "agent-%s.meta.json" % agent),
                      encoding="utf-8") as fh:
                return json.load(fh)["agentType"]
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            continue
    return None


def find(session):
    """(the session's transcripts, its subagents folders), one of each per project folder."""
    if not NAME.fullmatch(session):
        return [], []
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"),
                                                                 ".claude")
    base = os.path.join(glob.escape(config), "projects", "*", session)
    return sorted(glob.glob(base + ".jsonl")), sorted(glob.glob(os.path.join(base, "subagents")))


def paths(session, agent):
    """The transcript files of a session's agent (`orchestrator` or a subagent's id)."""
    transcripts, folders = find(session)
    if agent == "orchestrator":
        return transcripts
    return [os.path.join(folder, "agent-%s.jsonl" % agent) for folder in folders] \
        if NAME.fullmatch(agent) else []


def rows(session, agents=(), since=None):
    """[(agent, role, totals or None)]: the named agents in that order, else the orchestrator and
    then every subagent of the session, oldest first; `since` as in `read`."""
    transcripts, folders = find(session)
    names = list(dict.fromkeys(agents))
    if not names:
        files = [os.path.basename(path) for folder in folders
                 for path in glob.glob(os.path.join(glob.escape(folder), "agent-*.jsonl"))]
        names = ["orchestrator"] + sorted({name[len("agent-"):-len(".jsonl")] for name in files})
    found = []
    for name in names:
        if name == "orchestrator":
            found.append((name, "main", read(transcripts, since)))
        elif NAME.fullmatch(name):
            found.append((name, role(folders, name), read(
                (os.path.join(folder, "agent-%s.jsonl" % name) for folder in folders), since,
                waits=False)))
        else:
            found.append((name, None, None))
    if not agents:
        found[1:] = sorted(found[1:], key=age)
    return found


def age(row):
    start = row[2]["start"] if row[2] else None
    return start is None, start or 0, row[0]


DATED = re.compile(r"[-@]\d{8}$")  # a full model id's date: `vendor-x-1-20250101`


def family(model):
    """A model id or name in lower case, without a context suffix (`[1m]`), a trailing date or
    a provider prefix (up to the last `.` or `/` before the first digit, so `4.6` stays)."""
    name = DATED.sub("", model.split("[")[0].strip().lower())
    head = re.split(r"\d", name, maxsplit=1)[0]
    return name[max(head.rfind("."), head.rfind("/")) + 1:]


def matches(name, model):
    """A name with a version digit must equal the id or end it after a `-`; an alias need only
    be in it. Anything after the version (`-v1:0`) is a mismatch: a false mark, never a pass."""
    model = family(model)
    if not any(c.isalpha() for c in name):
        return False  # a bare version (`4-6`, `4.6`) names no family: marked, never a pass
    if any(c.isdigit() for c in name):
        return model == name or model.endswith("-" + name)
    return name in model


def off(totals, expected):
    """True when a request in `totals` ran on a model that matches none of `expected` (both as
    `family` gives them: `big` and `vendor-big-4-6[1m]` match `prov.vendor-big-4-6@20260101`;
    `big-4` does not match `vendor-big-4-6`)."""
    return bool(expected and totals) and any(
        not any(matches(name, model) for name in expected) for model in totals["models"])


def render(agent, kind, totals, expected=(), big=None):
    """A `usage` line; `big`: what `large` found for the agent (None: `unknown`), the columns
    before the last, the results over LARGE characters and the Bash results within BAND; then
    `compactions` (from `totals`)."""
    values = [totals[key] if totals else None for key in FIELDS]
    values += [sum(v[0] for v in big[0].values()), big[1]] if big else [None, None]
    values.append(totals["compactions"] if totals else None)
    model = tag(values[0]) + ("!=" + ",".join(map(tag, expected)) if off(totals, expected) else "")
    return " | ".join(["usage", tag(agent), tag(kind), model]
                      + ["unknown" if value is None else str(value) for value in values[1:]])


def expect(arg):
    """`AGENT[=MODEL[,MODEL...]]`: (AGENT, the models as `family` gives them). `inherit` (the
    session's model, whatever it is) expects nothing, and makes the agent's line unmarked. With
    `=` but every name empty after `family` (`a1=`, `a1=,`, `a1=[1m]`), it expects `("",)`, which
    matches no model: the line is marked, never silently unchecked."""
    name, sep, models = arg.partition("=")
    names = tuple(family(m) for m in models.split(","))
    if "inherit" in names or not sep:
        return name, ()
    return name, tuple(m for m in names if m) or ("",)


def moment(text):
    """`--since`: a file's modification time, else an ISO 8601 time, in seconds."""
    try:
        return os.path.getmtime(text)
    except (OSError, ValueError):
        at = when({"timestamp": text})
    if at is None:
        raise argparse.ArgumentTypeError("%r is neither a file nor an ISO 8601 time" % text)
    return at


def least_seconds(text):
    """`--gaps`: a number of seconds, 0 or more."""
    try:
        value = float(text)
    except ValueError:
        value = -1
    if not value >= 0 or value == float("inf"):
        raise argparse.ArgumentTypeError("%r is no number of seconds" % text)
    return value


def positive_days(text):
    """`--days`: a number of days, more than 0."""
    try:
        value = float(text)
    except ValueError:
        value = 0
    if not value > 0 or value == float("inf"):
        raise argparse.ArgumentTypeError("%r is no number of days" % text)
    return value


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="usage.py", description="What a session's orchestrator and subagents spent: one "
                                     "`usage` line each (" + " | ".join(COLUMNS) + ").")
    ap.add_argument("session", metavar="SESSION_ID", nargs="?")
    ap.add_argument("agents", metavar="AGENT", nargs="*", type=expect,
                    help="`orchestrator` or a subagent's id, with =MODEL the model it should "
                         "have run on (mismatch: `model` ends in !=MODEL); none: all of them")
    ap.add_argument("--since", metavar="WHEN", type=moment,
                    help="count only the records stamped at or after WHEN: a file's "
                         "modification time (the run marker's: the run) or an ISO 8601 time")
    ap.add_argument("--streaks", action="store_true",
                    help="after each line, one `streaks` line: runs of 3 or more identical tool "
                         "calls in a row that each ended in an error, and the longest; then an "
                         "`errors` line: errors, distinct signatures, repeats")
    ap.add_argument("--tools", action="store_true",
                    help="after each agent's lines, its `tools` lines (calls, result characters "
                         "errors and carried characters by tool), `bash` lines (the same by "
                         "Bash program, top 10 and `other`), a `reads` line, a `map` line and a "
                         "`waits` line")
    ap.add_argument("--prefix", action="store_true",
                    help="after each agent's lines, a `prefix` line: its first request's input "
                         "tokens, all its requests' and the first one's share")
    ap.add_argument("--after-green", action="store_true",
                    help="after each agent's lines, an `after green` line: what it spent after "
                         "its last change passed a test command")
    ap.add_argument("--gaps", metavar="MIN", type=least_seconds,
                    help="at the end, one `gap` line per main-conversation gap of MIN seconds "
                         "or more, then the gaps over an hour by context band")
    ap.add_argument("--all", action="store_true",
                    help="no SESSION_ID: only a summary over every session's transcripts, the "
                         "large results by agent group and, with --gaps, the gaps (counts only)")
    ap.add_argument("--days", metavar="N", type=positive_days, default=30.0,
                    help="with --all: the transcripts changed in the last N days (default 30)")
    args = ap.parse_intermixed_args(argv)
    if args.all:
        if args.session is not None:
            ap.error("--all takes no SESSION_ID or AGENT")
        for flag in ("streaks", "tools", "prefix", "after_green"):
            if getattr(args, flag):
                print("usage.py: --all ignores --%s" % flag.replace("_", "-"), file=sys.stderr)
        for line in all_lines(args.days, args.gaps, every_session(
                args.days, args.since, gaps=args.gaps is not None)):
            print(line)
        return 0
    if args.session is None:
        ap.error("the following arguments are required: SESSION_ID")
    expected = dict(args.agents)  # the last =MODEL given for an agent
    for row in rows(args.session, [name for name, _ in args.agents], args.since):
        files = paths(args.session, row[0])
        result = large(files, args.since)
        print(render(*row, expected=expected.get(row[0], ()), big=result))
        events = timeline(files, args.since) \
            if args.streaks or args.tools or args.prefix or args.after_green else None
        if args.streaks:
            print(streak_line(row[0], streaks(files, args.since)))
            print(error_line(row[0], events))
        if args.tools:
            found = tool_lines(row[0], tools(files, args.since), events)
            for line in found[:-2] + bash_lines(row[0], events) + found[-2:]:  # reads, map
                print(line)
            print(waits_line(row[0], events))
        if args.prefix:
            print(prefix_line(row[0], events))
        if args.after_green:
            print(after_green_line(row[0], events))
        if args.tools or not args.agents:
            line = large_line(row[0], result) if result is not None or args.tools else None
            if line:
                print(line)
    if args.gaps is not None:
        found = []
        total = read(find(args.session)[0], args.since, gaps=found)
        for line in gap_lines(found if total and total["start"] is not None else None,
                              args.gaps):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
