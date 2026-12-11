#!/bin/sh
# manager-plugin PreCompact and SessionStart (matcher `compact`) hook: carries a manager run across
# a compaction. The manager skill writes a marker file, ~/.claude/manager-runs/active/<session id>,
# once the run's model strategy is settled, keeps its working-notes lines in a notes file,
# ~/.claude/manager-runs/notes/<session id>.md, and removes both when the run ends; this hook
# tests that the marker exists for the session in the hook input and reads the notes file. The
# event is the argument:
#   PreCompact    stdout becomes extra instructions for the summary: with a notes file, that the
#                 notes are in it and come back after the compaction; without one, keep the run's
#                 working-notes lines verbatim (Claude Code cuts a hook's output at 10,000
#                 characters); both: keep unacted subagent results, decisions with their
#                 reasons and unresolved error lines exactly, mark an owner quote not word for
#                 word "(paraphrased)", leave out repository code;
#   SessionStart  added to the context after the compaction: one line, re-read the manager skill
#                 and the references whose triggers apply; when the transcript shows the
#                 previous compaction under 3 minutes before this one (since 0.9.99, `thrash`
#                 below), one line: tell the owner the auto-compact window is too small for a
#                 manager run; then, with a notes file, its lines verbatim, whole lines up to
#                 8,000 characters (a cut: one line says so and names the line to read on from).
# Without a marker, PreCompact only: when the hook input's transcript_path is a readable file
# that dispatched one of this plugin's agents (a `"subagent_type": "manager-plugin:...` field),
# instructions for a session that delegates without a manager run: keep the owner's decisions in
# their words, unacted subagents, the work in flight with its ids and SHAs, working-file paths,
# uncommitted work, decisions with reasons, failed approaches, unresolved error lines, open
# objectives and open questions; leave out code and file text. Silent everywhere else: no
# marker for this session (and, for PreCompact, no such transcript), a subagent's own compaction
# (the input carries an agent id), no session id or one that is not a plain name, no HOME,
# another argument. Plain POSIX sh with grep and sed (and awk and date for the 3-minute check,
# skipped without them); it reads the hook input, tests the marker's
# path, reads the notes file and greps the transcript, writes nothing and fails open (exit 0, no
# output) on any error.

input=$(cat) || exit 0
command -v grep >/dev/null 2>&1 || exit 0
command -v sed >/dev/null 2>&1 || exit 0
[ -n "${HOME:-}" ] || exit 0
printf '%s' "$input" | grep -q '"agent_id"[[:space:]]*:[[:space:]]*"' && exit 0
key='"session_id"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9_-]\{1,\}\)"'
id=$(printf '%s' "$input" | sed -n -e "/$key/{" -e "s/.*$key.*/\\1/p" -e q -e '}' 2>/dev/null) ||
  exit 0
[ -n "$id" ] || exit 0
if [ ! -f "$HOME/.claude/manager-runs/active/$id" ]; then
  # No manager run: a PreCompact in a session whose transcript dispatched a plugin agent. The
  # path's JSON `\\` back to `\`; grep -q stops at the first match.
  [ "${1:-}" = PreCompact ] || exit 0
  tkey='"transcript_path"[[:space:]]*:[[:space:]]*"\([^"]\{1,\}\)"'
  tp=$(printf '%s' "$input" | sed -n -e "/$tkey/{" -e "s/.*$tkey.*/\\1/p" -e q -e '}' \
    2>/dev/null | sed 's/\\\\/\\/g' 2>/dev/null) || exit 0
  [ -n "$tp" ] && [ -f "$tp" ] && [ -r "$tp" ] || exit 0
  grep -q '"subagent_type"[[:space:]]*:[[:space:]]*"manager-plugin:' "$tp" 2>/dev/null || exit 0
  cat <<'EOF'
manager-plugin: this session delegates work to manager-plugin agents (no manager run). In the
summary, under a heading "Delegation notes", keep verbatim, one item per line:
- the owner's decisions and standing instructions, in the owner's exact words;
- every subagent still running or whose result was not yet acted on: its agent id, role, task,
  brief file path, last known state, and findings not yet sent to a fix round;
- the work in flight: repository, branch, PR number, base and head SHAs, review round and
  verdict;
- the paths of brief, report and other working files;
- uncommitted work;
- each decision with its reason in one clause; each failed approach as "tried <X>: failed
  because <Y>";
- each unresolved error or failing-test line, exactly as printed, one per line;
- each objective still open, with its completion condition;
- open questions to the owner.
Keep owner quotes, SHAs, ids and paths exactly: never paraphrase, merge, translate or drop them;
an owner quote you no longer have word for word: keep it, marked "(paraphrased)".
Leave out code, file contents, diffs, and brief or skill text: re-read them. End the summary
with: "Before the next action, re-read the brief and report files the next step needs; never
work from a summary of a file."
EOF
  exit 0
fi
notes="$HOME/.claude/manager-runs/notes/$id.md"
[ -f "$notes" ] && [ -r "$notes" ] || notes=

# thrash: one line when the previous compaction came under 3 minutes before this one, from the
# transcript's last two compact_boundary timestamps (UTC ISO): the newest is this compaction's
# when it is under 2 minutes old, else this one is not written yet and the gap runs to now.
# Whether Claude Code writes this compaction's boundary before SessionStart is not verified: if
# it does not and the previous one is under 2 minutes old, the line is missed (accepted: advice
# only, it fails toward silence). Silent without a readable transcript, awk or date.
thrash() {
  command -v awk >/dev/null 2>&1 || return 0
  command -v date >/dev/null 2>&1 || return 0
  tkey='"transcript_path"[[:space:]]*:[[:space:]]*"\([^"]\{1,\}\)"'
  tp=$(printf '%s' "$input" | sed -n -e "/$tkey/{" -e "s/.*$tkey.*/\\1/p" -e q -e '}' \
    2>/dev/null | sed 's/\\\\/\\/g' 2>/dev/null) || return 0
  [ -n "$tp" ] && [ -f "$tp" ] && [ -r "$tp" ] || return 0
  now=$(date -u +%Y-%m-%dT%H:%M:%S 2>/dev/null) || return 0
  grep '"subtype":[[:space:]]*"compact_boundary"' "$tp" 2>/dev/null |
    sed -n 's/.*"timestamp":[[:space:]]*"\([0-9]\{4\}-[0-9][0-9]-[0-9][0-9]T[0-9:]\{8\}\).*/\1/p' \
      2>/dev/null |
    awk -v now="$now" '
      function ep(t,  y, m) {
        y = substr(t, 1, 4) + 0; m = substr(t, 6, 2) + 0
        if (m < 3) { y--; m += 12 }
        return (365 * y + int(y / 4) - int(y / 100) + int(y / 400) \
          + int((153 * (m - 3) + 2) / 5) + substr(t, 9, 2)) * 86400 \
          + substr(t, 12, 2) * 3600 + substr(t, 15, 2) * 60 + substr(t, 18, 2)
      }
      { prev = last; last = $0; n++ }
      END {
        if (!n) exit
        t = ep(now); l = ep(last)
        if (t - l < 120) { if (n < 2) exit; gap = l - ep(prev) } else gap = t - l
        if (gap >= 0 && gap < 180)
          print "manager-plugin: this compaction came under 3 minutes after the previous one:" \
            " the auto-compact window leaves too little room for the re-reads after a" \
            " compaction. Tell the owner in one line, without stopping or waiting, to raise the" \
            " orchestrator window to 200k or more (`/autocompact 200k`; their choice). Keep the" \
            " re-reads the manager skill requires."
      }' 2>/dev/null
  return 0
}

case "${1:-}" in
  PreCompact)
    if [ -n "$notes" ]; then
      printf '%s %s %s %s %s %s %s %s %s %s\n' \
        'manager-plugin: a manager run is in progress. Its working-notes lines are in' \
        "~/.claude/manager-runs/notes/$id.md and come back verbatim after the compaction: don't" \
        'copy them into the summary; keep verbatim only a working-notes line not yet in that' \
        'file, any subagent result not yet acted on (reviewer blockers not yet sent to a fix' \
        'round) and uncommitted work. Keep unresolved error lines verbatim, and decisions with' \
        'reasons; mark an inexact owner quote "(paraphrased)". Leave out code, file contents' \
        'and diffs in the repository,' \
        'and plugin skill or brief text: re-read them there. End the summary with: "Before the' \
        'next action, re-read the manager skill and every file in its references/ whose trigger' \
        'applies; never work from a summary of a file."'
      exit 0
    fi
    cat <<'EOF'
manager-plugin: a manager run is in progress in this session. In the summary, under a heading
"Manager working notes", keep every working-notes line of the run verbatim, one per line, each as
it was last written, including:
- `Run <id>: model strategy ...`, `Run <id>: code map ...` and `Run <id>: improvement pass: ...`;
- `Plugin version: ...`, `Start context: ...`, `Next: ...` and `Dead ends: ...`;
- `Light range: ...`, `Light checks: ...`, `Landing method: ...`, `Parallel phases: ...`,
  `Merge approval PR #<n> at <sha>: ...`, each `Assumed <phase>: ...` and
  `Review <phase> r<k>: ...` line;
- the `Project rules` paths and the Rulings added to every dispatch;
- each `D<n> → <answer>: "<owner's words>"` line (an owner answer not yet persisted) and the plan
  records still to be written;
- each `<phase>: rotated at round <k>` line and the series' PRs;
- the phases whose short return's `Risks:` line is not `none`, the blocked phases with their
  one-line reasons, the non-blocking notes carried forward;
- for the phase in flight: its id, PR number, branch, base SHA and candidate SHA; the
  implementer's agent id, its last `subagent_tokens` and return time; the checkout values noted
  before the review; the last ignored-data measurement; the report file's path.
Keep owner quotes, SHAs, ids and paths exactly: never paraphrase, merge, translate or drop these
lines. Keep verbatim, too, any subagent result not yet acted on (reviewer blockers not yet sent
to a fix round) and uncommitted work. Keep each decision with its reason in one clause. Keep
verbatim each unresolved error or failing-test line, exactly as printed; an owner quote not word
for word is marked "(paraphrased)". Leave out code, file contents and diffs in the
repository, and plugin skill or brief text: re-read them there. End the notes with: "Before the
next action, re-read the manager skill and every file in its references/ whose trigger applies;
never work from a summary of a file."
EOF
    ;;
  SessionStart)
    printf '%s %s %s %s %s\n' \
      'manager-plugin: this session was compacted during a manager run: before the next action,' \
      're-read the manager skill (invoke it again if its text is missing or cut short) and every' \
      'file in its references/ whose trigger applies now; never work from a summary of a file.' \
      '(If no manager run is in progress any more, ignore this line and remove' \
      "~/.claude/manager-runs/active/$id and ~/.claude/manager-runs/notes/$id.md.)"
    thrash
    [ -n "$notes" ] || exit 0
    # Whole lines while they fit in 8,000 (`${#var}`: bytes or characters, as the shell counts;
    # 8,000 characters at most either way), so the whole output stays under Claude Code's 10,000
    # characters. The shell's own `read`, no other tool.
    nl='
'
    kept=
    cut=
    rows=0
    while IFS= read -r row || [ -n "$row" ]; do
      if [ $((${#kept} + ${#row} + 1)) -gt 8000 ]; then
        cut=1
        break
      fi
      kept="$kept$row$nl"
      rows=$((rows + 1))
    done <"$notes"
    printf '%s %s\n' "manager-plugin: the run's working notes, verbatim from" \
      "~/.claude/manager-runs/notes/$id.md (keep that file current; never print it):"
    printf '%s' "$kept"
    [ -z "$cut" ] ||
      printf '%s %s\n' 'manager-plugin: the notes were cut here (8,000 characters): read the rest' \
        "from that file, from line $((rows + 1)) on (the lines above are already here)."
    ;;
esac
exit 0
