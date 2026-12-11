"""Tests for what carries a manager run across a compaction: manager-run-compact.sh (the PreCompact
and SessionStart `compact` hook), the size ceilings of the manager texts, the manager skill's
pointers to its references and the step-0 commands in `references/establish-state.md`:
python3 -m unittest discover -s <this folder>"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))  # portability.py, in the plugin folder
import portability  # noqa: E402
from test_prefer_plugin_agents import ENV, MANAGER, SKILLS, command_in, snapshot  # noqa: E402

HOOK = os.path.join(HERE, "manager-run-compact.sh")
REFS = os.path.join(MANAGER, "references")
SESSION = "0f3c9a1e-5b7d-4c2a-9e1f-0123456789ab"
MARKER = "~/.claude/manager-runs/active/${CLAUDE_SESSION_ID}"
NOTES = "~/.claude/manager-runs/notes/${CLAUDE_SESSION_ID}.md"


needs_sh = unittest.skipUnless(shutil.which("sh"), "needs sh")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def manager_texts():
    """{file name: text with single spaces} of the manager skill and its references."""
    paths = [os.path.join(MANAGER, "SKILL.md")] + sorted(glob.glob(os.path.join(REFS, "*.md")))
    return {os.path.basename(p): " ".join(read(p).split()) for p in paths}


def dispatch(agent):
    """An assistant line of a session transcript that calls the Agent tool, as Claude Code
    writes it."""
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "toolu_01", "name": "Agent",
         "input": {"description": "d", "subagent_type": agent, "prompt": "p"}}]}},
        separators=(",", ":"))


class ManagerRunCompactHookTest(unittest.TestCase):
    """manager-run-compact.sh: speaks only while this session's run marker exists; silent, exit 0
    and nothing written everywhere else."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.home = os.path.join(self.tmp, "my home")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.home)
        os.makedirs(os.path.join(self.repo, ".git"))
        self.env = dict(ENV, HOME=self.home)
        self.env.pop("CLAUDE_PLUGIN_ROOT", None)

    def mark(self, session=SESSION):
        """Write the run marker where the manager skill says, for this session id."""
        self.assertIn("`%s`" % MARKER,
                      read(os.path.join(MANAGER, "references", "establish-state.md")))
        path = MARKER.replace("~", self.home).replace("${CLAUDE_SESSION_ID}", session)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("R2026-01-01-0000\n")
        return path

    def notes(self, text, session=SESSION):
        """Write the run's notes file where the manager skill says, for this session id."""
        self.assertIn("`%s`" % NOTES,
                      read(os.path.join(MANAGER, "references", "establish-state.md")))
        path = NOTES.replace("~", self.home).replace("${CLAUDE_SESSION_ID}", session)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return path

    def hook(self, event, raw=None, args=None, env=None, **fields):
        payload = {"session_id": SESSION, "transcript_path": "/t/s.jsonl", "cwd": self.repo,
                   "hook_event_name": event}
        payload.update({"trigger": "auto", "custom_instructions": ""} if event == "PreCompact"
                       else {"source": "compact"})
        payload.update(fields)
        data = raw if raw is not None else json.dumps(payload)
        p = subprocess.run(["sh", HOOK] + ([event] if args is None else args),
                           input=data if isinstance(data, bytes) else data.encode(),
                           capture_output=True, env=env or self.env, cwd=self.repo)
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")

    def assert_silent(self, event, **kw):
        self.assertEqual(self.hook(event, **kw), (0, "", ""), (event, kw))

    @needs_sh
    def test_without_a_run_marker_both_events_are_silent(self):
        for event in ("PreCompact", "SessionStart"):
            self.assert_silent(event)
        os.makedirs(os.path.join(self.home, ".claude", "manager-runs", "active"))
        with open(os.path.join(self.home, ".claude", "manager-runs", "2026-01-01.md"), "w",
                  encoding="utf-8") as fh:
            fh.write("a run record is not a marker\n")
        for event in ("PreCompact", "SessionStart"):
            self.assert_silent(event)

    @needs_sh
    def test_pre_compact_keeps_the_working_notes_lines(self):
        self.mark()
        code, out, err = self.hook("PreCompact")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith("manager-plugin: a manager run is in progress"))
        self.assertLess(len(out), 10000, "Claude Code cuts a hook's output at 10,000 characters")
        text = " ".join(out.split())
        self.assertIn("keep every working-notes line of the run verbatim", text)
        self.assertIn("re-read the manager skill", text)
        corpus = " ".join(manager_texts().values())
        spans = re.findall(r"`([^`]+)`", out)
        for line in ("Run <id>: model strategy ...", "Run <id>: code map ...",
                     "Run <id>: improvement pass: ...", "Project rules",
                     "D<n> → <answer>: \"<owner's words>\"", "<phase>: rotated at round <k>",
                     "Risks:", "subagent_tokens"):
            self.assertIn(line, spans)
        for span in spans:  # the hook names only lines the skill really keeps
            self.assertIn(span.replace(" ...", ""), corpus, span)

    @needs_sh
    def test_session_start_prints_one_line(self):
        self.mark()
        code, out, err = self.hook("SessionStart")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.count("\n"), 1)
        self.assertTrue(out.endswith("\n"))
        self.assertTrue(out.startswith("manager-plugin: "))
        self.assertIn("re-read the manager skill", out)
        self.assertIn("every file in its references/ whose trigger applies", out)
        # A condition, never a statement: read as one, it ended a live run's notes.
        self.assertTrue(out.endswith(
            "(If no manager run is in progress any more, ignore this line and remove "
            "~/.claude/manager-runs/active/%s and ~/.claude/manager-runs/notes/%s.md.)\n"
            % (SESSION, SESSION)), out)
        self.assertNotIn("has ended", out)
        pretty = json.dumps({"session_id": SESSION, "cwd": self.repo, "source": "compact"},
                            indent=2)
        self.assertEqual(self.hook("SessionStart", raw=pretty), (code, out, err))

    @needs_sh
    def test_only_this_sessions_marker_counts(self):
        self.mark("another-session")
        for event in ("PreCompact", "SessionStart"):
            self.assert_silent(event)
            self.assertNotEqual(self.hook(event, session_id="another-session")[1], "")

    @needs_sh
    def test_the_run_ends_when_the_marker_is_removed(self):
        path = self.mark()
        self.assertNotEqual(self.hook("SessionStart")[1], "")
        os.remove(path)
        for event in ("PreCompact", "SessionStart"):
            self.assert_silent(event)

    @needs_sh
    def test_a_subagents_own_compaction_is_silent(self):
        self.mark()
        for event in ("PreCompact", "SessionStart"):
            self.assert_silent(event, agent_id="a1b2c3", agent_type="manager-plugin:implementer")
            quoted = 'keep "agent_id": "x" and "session_id": "another-session" in the summary'
            self.assertNotEqual(self.hook(event, custom_instructions=quoted)[1], "",
                                "text inside a field is not the field")

    @needs_sh
    def test_errors_fail_open(self):
        self.mark()
        self.mark("x")
        for event in ("PreCompact", "SessionStart"):
            for raw in ("not json", "", "[]", "{", '{"session_id": 7}', '{"session_id": null}',
                        '{"session_id": ""}', '{"session_id": "../active/x"}',
                        '{"session_id": "a b"}', '{"session_id": "x/../x"}',
                        b'\xff\xfe {"session_id": "\xff"}'):
                self.assertEqual(self.hook(event, raw=raw), (0, "", ""), (event, raw))
            self.assert_silent(event, args=[])
            self.assert_silent(event, args=["Stop"])
            self.assert_silent(event, args=[event.lower()])
            self.assert_silent(event, env={k: v for k, v in self.env.items() if k != "HOME"})
            self.assert_silent(event, env=dict(self.env, HOME=""))
            self.assert_silent(event, env=dict(self.env, HOME=os.path.join(self.tmp, "nowhere")))
        os.makedirs(os.path.join(self.home, ".claude", "manager-runs", "active", "a-folder"))
        self.assert_silent("SessionStart", session_id="a-folder")

    def test_it_needs_only_sh_cat_grep_and_sed(self):
        self.mark()
        tools = os.path.join(self.tmp, "bin")
        os.makedirs(tools)
        for name in ("sh", "cat", "grep", "sed"):
            found = shutil.which(name)
            if not found or not hasattr(os, "symlink"):
                self.skipTest("needs sh, cat, grep, sed and symlinks")
            portability.symlink(self, found, os.path.join(tools, name))
        self.env["PATH"] = tools
        self.assertEqual(self.hook("SessionStart")[1].count("\n"), 1)
        self.assertNotEqual(self.hook("PreCompact")[1], "")
        path = self.notes("Run R1: model strategy fixed\n" * 400)
        self.assertIn("cut here", self.hook("SessionStart")[1])
        self.assertIn("/notes/%s.md" % SESSION, self.hook("PreCompact")[1])
        os.remove(path)
        os.remove(self.mark())
        plugin = self.transcript(dispatch("manager-plugin:worker"))
        self.assertIn("delegates", self.hook("PreCompact", transcript_path=plugin)[1])
        for name in ("grep", "sed"):
            os.rename(os.path.join(tools, name), os.path.join(tools, name + ".off"))
            for event in ("PreCompact", "SessionStart"):
                self.assert_silent(event)
                self.assert_silent(event, transcript_path=plugin)
            os.rename(os.path.join(tools, name + ".off"), os.path.join(tools, name))

    @needs_sh
    def test_nothing_is_written(self):
        self.mark()
        self.notes("Run R1: model strategy fixed\n")
        before = snapshot(self.tmp), sorted(os.listdir(HERE))
        for event in ("PreCompact", "SessionStart"):
            self.assertNotEqual(self.hook(event)[1], "")
            self.hook(event, session_id="no-run-here")
            self.hook(event, raw="not json")
            self.hook(event, agent_id="a1")
        self.assertEqual((snapshot(self.tmp), sorted(os.listdir(HERE))), before)
        self.assertEqual(os.listdir(self.repo), [".git"])

    def test_hook_entries(self):
        hooks = json.loads(read(os.path.join(HERE, "hooks.json")))["hooks"]
        compact = [e for e in hooks["SessionStart"] if e.get("matcher") == "compact"]
        self.assertEqual(len(compact), 1, "SessionStart: one entry, matcher exactly `compact`")
        self.assertEqual(len(hooks["PreCompact"]), 1)
        self.assertNotIn("matcher", hooks["PreCompact"][0], "manual and automatic compactions")
        for event, entries in (("SessionStart", compact), ("PreCompact", hooks["PreCompact"])):
            self.assertEqual(len(entries[0]["hooks"]), 1)
            entry = entries[0]["hooks"][0]
            self.assertEqual(entry["type"], "command")
            self.assertEqual(entry["command"],
                             'sh "${CLAUDE_PLUGIN_ROOT}/hooks/manager-run-compact.sh" ' + event)
            self.assertEqual(entry.get("onFailure"), "continue")
            self.assertLessEqual(entry["timeout"], 10)
        self.assertTrue(os.access(HOOK, os.X_OK))

    def test_the_skill_writes_the_marker_the_hook_tests(self):
        skill = " ".join(read(os.path.join(MANAGER, "SKILL.md")).split())
        # 0.9.53: the marker and notes detail moved to establish-state.md's **Run marker**.
        state = " ".join(read(os.path.join(MANAGER, "references", "establish-state.md")).split())
        # 0.9.81: "the hooks read both" left SKILL.md; establish-state.md's section says it.
        self.assertIn("(`references/establish-state.md`, **Run marker**). Remove both", skill)
        self.assertIn("The hooks read both.", state.split("## Run marker")[1])
        self.assertIn("write the run id to this session's marker file, `%s`" % MARKER, state)
        self.assertIn("outside every repository", state)
        self.assertIn("can't be written → go on without it", state)
        self.assertIn("Remove both (`rm -f`) with a final report that leaves no decision batch "
                      "open, or when the owner ends the run", skill)
        self.assertIn('"$HOME/.claude/manager-runs/active/$id"', read(HOOK))

    def test_the_skill_keeps_the_notes_in_the_file_the_hook_reads(self):
        skill = " ".join(read(os.path.join(MANAGER, "SKILL.md")).split())
        state = " ".join(read(os.path.join(MANAGER, "references", "establish-state.md")).split())
        self.assertIn("Keep your working-notes lines in `%s`, written then (`mkdir -p`; a new run "
                      "starts it fresh, carrying its `Owner standing:` lines over verbatim; a "
                      "compaction keeps it); edit only the line that changed, "
                      "never print the block. Can't be written → state each line once, when set "
                      "or changed." % NOTES, state)
        self.assertIn('notes="$HOME/.claude/manager-runs/notes/$id.md"\n', read(HOOK))
        # Its own folder, beside the markers': a notes file is never a run marker.
        self.assertNotEqual(os.path.dirname(NOTES), os.path.dirname(MARKER))
        self.assertIn("your working-notes lines (the notes file, as the hook prints it)", skill)

    @needs_sh
    def test_session_start_prints_the_notes_verbatim(self):
        self.mark()
        alone = self.hook("SessionStart")[1]
        text = ("Run R2026-01-01-0000: model strategy fixed (owner: \"aynı modelle devam\")\n"
                "Project rules: CLAUDE.md, AGENTS.md\n\n"
                "  P3: PR #12, base 0123abc, a \\n and a %s stay as they are\n"
                "D2 → A: \"şöyle olsun\"")  # the last line without its newline
        self.notes(text)
        code, out, err = self.hook("SessionStart")
        self.assertEqual((code, err), (0, ""))
        first, header, rest = out.split("\n", 2)
        self.assertEqual(first + "\n", alone)
        self.assertEqual(header, "manager-plugin: the run's working notes, verbatim from "
                                 "~/.claude/manager-runs/notes/%s.md (keep that file current; "
                                 "never print it):" % SESSION)
        self.assertEqual(rest, text + "\n")
        self.assertNotIn("cut here", out)
        self.notes("")
        self.assertEqual(self.hook("SessionStart")[1], alone + header + "\n")

    @needs_sh
    def test_session_start_keeps_the_improvement_pass_suffix(self):
        """The strategy line with the pass on, off or without the suffix (an older run: off), and
        the pass's own state line, come back exactly as written."""
        self.mark()
        for suffix in ("; improvement pass: on", "; improvement pass: off", ""):
            text = ("Run R2026-01-01-0000: model strategy Sonnet (owner: \"Sonnet\")%s\n"
                    "Run R2026-01-01-0000: improvement pass: dispatched — 0123abc..4567def\n"
                    % suffix)
            self.notes(text)
            code, out, err = self.hook("SessionStart")
            with self.subTest(suffix=suffix):
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out.split("\n", 2)[2], text)

    @needs_sh
    def test_session_start_caps_the_notes(self):
        self.mark()
        for row in ("x" * 99, "ş" * 99, "→" * 60):
            lines = ["%03d %s" % (n, row) for n in range(300)]
            self.notes("\n".join(lines) + "\n")
            code, out, err = self.hook("SessionStart")
            self.assertEqual((code, err), (0, ""))
            self.assertLess(len(out), 10000,
                            "Claude Code cuts a hook's output at 10,000 characters")
            kept = out.split("\n")[2:-2]
            self.assertGreater(len(kept), 10)
            self.assertEqual(kept, lines[:len(kept)], "whole lines, from the first")
            self.assertEqual(out.split("\n")[-2], "manager-plugin: the notes were cut here (8,000 "
                                                  "characters): read the rest from that file, "
                                                  "from line %d on (the lines above are already "
                                                  "here)." % (len(kept) + 1))
        self.notes("y" * 9000 + "\n")  # a line longer than the cap: none of it, and the cut said
        out = self.hook("SessionStart")[1]
        self.assertEqual(out.count("\n"), 3)
        self.assertNotIn("yyy", out)
        self.assertIn("cut here", out)
        fits = "z" * 7999 + "\n"  # exactly the cap: not cut
        self.notes(fits)
        self.assertTrue(self.hook("SessionStart")[1].endswith("):\n" + fits))

    @needs_sh
    @unittest.skipUnless(shutil.which("awk") and shutil.which("date"), "needs awk and date")
    def test_session_start_names_compactions_under_3_minutes_apart(self):
        """The transcript's last two compact_boundary lines: under 3 minutes apart, one line
        tells the owner the window is too small; 3 minutes or more, or one boundary, none."""
        import datetime
        self.mark()

        def boundary(seconds_ago):
            t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(
                seconds=seconds_ago)
            return json.dumps({"type": "system", "subtype": "compact_boundary",
                               "timestamp": t.strftime("%Y-%m-%dT%H:%M:%S.000Z")})
        cases = {"130s apart": ([boundary(140), boundary(10)], True),
                 "580s apart": ([boundary(590), boundary(10)], False),
                 "this one not written, the last 130s ago": ([boundary(130)], True),
                 "this one not written, the last 600s ago": ([boundary(600)], False),
                 "one boundary, this one": ([boundary(10)], False)}
        for name, (lines, said) in cases.items():
            path = self.transcript(*lines)
            code, out, err = self.hook("SessionStart", transcript_path=path)
            with self.subTest(name):
                self.assertEqual((code, err), (0, ""))
                self.assertEqual("under 3 minutes after the previous one" in out, said, out)
                if said:
                    self.assertIn("/autocompact 200k", out)
                    self.assertIn("Keep the re-reads", out)
        self.assertNotIn("under 3 minutes", self.hook("SessionStart",
                                                      transcript_path="/no/such.jsonl")[1])

    @needs_sh
    def test_pre_compact_with_a_notes_file_points_to_it(self):
        self.mark()
        fallback = self.hook("PreCompact")[1]
        self.notes("Run R1: model strategy fixed\n", "another-session")  # not this session's
        self.assertEqual(self.hook("PreCompact")[1], fallback)
        self.notes("Run R1: model strategy fixed\n")
        code, out, err = self.hook("PreCompact")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.count("\n"), 1)
        self.assertLess(len(out), 800, "short: the notes come back from the file")
        self.assertIn(" and uncommitted work. Keep unresolved error lines verbatim, and decisions "
                      "with reasons; mark an inexact owner quote \"(paraphrased)\". Leave out "
                      "code,", out)
        self.assertTrue(out.startswith("manager-plugin: a manager run is in progress"))
        self.assertIn("Its working-notes lines are in ~/.claude/manager-runs/notes/%s.md and "
                      "come back verbatim after the compaction: don't copy them into the summary"
                      % SESSION, out)
        self.assertNotIn("keep every working-notes line", out)
        self.assertNotIn("Run R1", out)
        self.assertTrue(out.endswith('"Before the next action, re-read the manager skill and every '
                                     'file in its references/ whose trigger applies; never work '
                                     'from a summary of a file."\n'), out)
        self.assertIn("keep every working-notes line of the run verbatim",
                      " ".join(fallback.split()))

    @needs_sh
    def test_pre_compact_leaves_out_what_the_repository_holds(self):
        """Both forms: no code, file contents or diffs that the repository holds and no plugin
        skill or brief text in the summary; a subagent result not yet acted on (a reviewer's
        blockers, only in the conversation) and uncommitted work kept verbatim; ids, SHAs, paths
        and owner quotes still kept exactly."""
        self.mark()
        fallback = " ".join(self.hook("PreCompact")[1].split())
        self.notes("Run R1: model strategy fixed\n")
        short = " ".join(self.hook("PreCompact")[1].split())
        leave = ("Leave out code, file contents and diffs in the repository, and plugin skill or "
                 "brief text: re-read them there.")
        keep = ("any subagent result not yet acted on (reviewer blockers not yet sent to a fix "
                "round) and uncommitted work.")
        for out in (fallback, short):
            self.assertEqual(out.count(leave), 1, out)
            self.assertEqual(out.count(keep), 1, out)
            self.assertLess(out.index(keep), out.index(leave), out)
        self.assertIn("keep verbatim only a working-notes line not yet in that file, " + keep,
                      short)
        self.assertIn("Keep verbatim, too, " + keep, fallback)
        self.assertIn("Keep owner quotes, SHAs, ids and paths exactly", fallback)
        self.assertIn("Keep verbatim, too, " + keep + " Keep each decision with its reason in "
                      "one clause. Keep verbatim each unresolved error or failing-test line, "
                      "exactly as printed; an owner quote not word for word is marked "
                      "\"(paraphrased)\". Leave out code,", fallback)
        for out in (fallback, short):  # the notes file carries these: no second copy
            self.assertNotIn("tried <X>", out)
            self.assertNotIn("objective", out)

    def transcript(self, *lines, name="t s.jsonl"):
        """A session transcript, one JSON line per entry, in the shape Claude Code writes."""
        path = os.path.join(self.home, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("".join(line + "\n" for line in lines))
        return path

    @needs_sh
    def test_pre_compact_without_a_run_keeps_the_delegation_state(self):
        """No marker, but the transcript dispatched a plugin agent: instructions for a session
        that delegates without a manager run; SessionStart stays manager-only."""
        path = self.transcript(json.dumps({"type": "user", "message": {"content": "hi"}}),
                               dispatch("manager-plugin:worker"))
        before = snapshot(self.tmp)
        code, out, err = self.hook("PreCompact", transcript_path=path)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(snapshot(self.tmp), before)
        self.assertTrue(out.startswith("manager-plugin: this session delegates work to "
                                       "manager-plugin agents (no manager run)."), out)
        self.assertLess(len(out), 10000, "Claude Code cuts a hook's output at 10,000 characters")
        text = " ".join(out.split())
        for part in ("the owner's decisions and standing instructions, in the owner's exact words",
                     "every subagent still running or whose result was not yet acted on: its "
                     "agent id, role, task, brief file path, last known state, and findings not "
                     "yet sent to a fix round",
                     "repository, branch, PR number, base and head SHAs, review round and verdict",
                     "the paths of brief, report and other working files", "uncommitted work",
                     "open questions to the owner",
                     "never paraphrase, merge, translate or drop them",
                     "- each decision with its reason in one clause; each failed approach as "
                     "\"tried <X>: failed because <Y>\";",
                     "- each unresolved error or failing-test line, exactly as printed, one per "
                     "line;",
                     "- each objective still open, with its completion condition;",
                     "drop them; an owner quote you no longer have word for word: keep it, "
                     "marked \"(paraphrased)\".",
                     "Leave out code, file contents, diffs, and brief or skill text: "
                     "re-read them."):
            self.assertIn(part, text)
        self.assertTrue(text.endswith('"Before the next action, re-read the brief and report '
                                      'files the next step needs; never work from a summary of '
                                      'a file."'), text)
        self.assertNotIn("manager run is in progress", out)
        for role in ("researcher", "reviewer"):  # any plugin agent; spaces around the colon
            spaced = self.transcript(dispatch("manager-plugin:" + role).replace(
                '"subagent_type":', '"subagent_type" :\t '))
            self.assertEqual(self.hook("PreCompact", transcript_path=spaced), (code, out, err))
        pretty = json.dumps({"session_id": SESSION, "transcript_path": path,
                             "hook_event_name": "PreCompact"}, indent=2)
        self.assertEqual(self.hook("PreCompact", raw=pretty), (code, out, err))
        self.assert_silent("SessionStart", transcript_path=path)
        self.assert_silent("PreCompact", transcript_path=path, agent_id="a1",
                           agent_type="manager-plugin:worker")
        self.assert_silent("PreCompact", transcript_path=path, session_id="a b")
        self.assert_silent("PreCompact", transcript_path=path, args=["Stop"])
        self.assert_silent("PreCompact", transcript_path=path,
                           env={k: v for k, v in self.env.items() if k != "HOME"})
        if os.name != "nt":  # a JSON-escaped backslash in the path is read back as one
            odd = self.transcript(dispatch("manager-plugin:worker"), name="a\\b.jsonl")
            self.assertEqual(self.hook("PreCompact", transcript_path=odd)[1], out)

    @needs_sh
    def test_pre_compact_without_a_run_or_a_plugin_dispatch_is_silent(self):
        quoted = json.dumps({"type": "user", "message": {"content": "use \"subagent_type\": "
                                                                    "\"manager-plugin:worker\""}})
        schema = '{"tools":[{"name":"Agent","input_schema":{"properties":{"subagent_type":' \
                 '{"description":"manager-plugin:worker"}}}}]}'
        for lines in ((), ("",), (json.dumps({"type": "user", "message": {"content": "hi"}}),),
                      (dispatch("general-purpose"),), (dispatch("Explore"), quoted, schema),
                      (dispatch("other-plugin:manager-plugin:worker"),)):
            path = self.transcript(*lines)
            self.assert_silent("PreCompact", transcript_path=path)
        self.assert_silent("PreCompact", transcript_path=os.path.join(self.home, "none.jsonl"))
        self.assert_silent("PreCompact", transcript_path=self.home)  # a folder
        self.assert_silent("PreCompact", transcript_path="")
        self.assert_silent("PreCompact", transcript_path=None)
        self.assert_silent("PreCompact", raw=json.dumps({"session_id": SESSION}))
        path = self.transcript(dispatch("manager-plugin:worker"))
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o600)
        if not os.access(path, os.R_OK):  # root reads it anyway
            self.assert_silent("PreCompact", transcript_path=path)

    @needs_sh
    def test_a_run_marker_keeps_the_manager_output_whatever_the_transcript(self):
        self.mark()
        path = self.transcript(dispatch("manager-plugin:worker"))
        for notes in (False, True):
            if notes:
                self.notes("Run R1: model strategy fixed\n")
            for event in ("PreCompact", "SessionStart"):
                alone = self.hook(event)
                self.assertTrue(alone[1].startswith("manager-plugin: "), alone)
                self.assertNotIn("delegates", alone[1])
                self.assertEqual(self.hook(event, transcript_path=path), alone)

    @needs_sh
    def test_a_notes_file_without_a_marker_is_silent(self):
        self.notes("Run R1: model strategy fixed\n")
        for event in ("PreCompact", "SessionStart"):
            self.assert_silent(event)
        os.makedirs(os.path.join(self.home, ".claude", "manager-runs", "active"))
        for event in ("PreCompact", "SessionStart"):
            self.assert_silent(event)
            self.assert_silent(event, agent_id="a1")
        self.mark()
        for event in ("PreCompact", "SessionStart"):
            self.assert_silent(event, agent_id="a1", agent_type="manager-plugin:implementer")
        path = self.notes("x\n")
        os.remove(path)
        os.makedirs(path)  # a folder is no notes file: as without one
        self.assertEqual(self.hook("SessionStart")[1].count("\n"), 1)

    @needs_sh
    def test_the_marker_is_written_only_once(self):
        """Step 0 runs again after a compaction; a second write would move the marker's time,
        which bounds the orchestrator's usage line (`usage.py --since <marker>`)."""
        skill = " ".join(read(os.path.join(MANAGER, "references", "establish-state.md")).split())
        form = "[ -e <file> ] || echo <id> > <file>"
        self.assertIn("`%s`, only once (`%s`; `mkdir -p` its folder;" % (MARKER, form), skill)
        tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, tmp)
        marker = os.path.join(tmp, "active", SESSION)
        os.makedirs(os.path.dirname(marker))
        write = form.replace("<file>", '"%s"' % marker)
        subprocess.run(["sh", "-c", write.replace("<id>", "R2026-01-01-0900")], check=True)
        self.assertEqual(read(marker), "R2026-01-01-0900\n")
        os.utime(marker, (1000, 1000))
        for run in ("R2026-01-01-0900", "R2026-01-02-1000"):  # step 0 again; a wrong id
            subprocess.run(["sh", "-c", write.replace("<id>", run)], check=True)
        self.assertEqual(read(marker), "R2026-01-01-0900\n")
        self.assertEqual(os.path.getmtime(marker), 1000)


class SizeCeilingTest(unittest.TestCase):
    """Claude Code re-attaches about the first 5,000 tokens (some 20,000 characters) of an invoked
    skill after a compaction, and every dispatch reads a brief. A phase that adds text may raise a
    ceiling by what it adds. Words are counted as `str.split()` does (`wc -w` in a UTF-8 locale)."""

    def test_manager_skill_fits_the_reattach_budget(self):
        self.assertLessEqual(len(read(os.path.join(MANAGER, "SKILL.md"))), 17741)

    def test_code_map_skill(self):
        """9,108 characters at 0.9.10, after its rare paths moved to `references/`; 9,347 at
        0.9.11; 9,615 at 0.9.55 (the `calls` line names the other languages)."""
        self.assertLessEqual(len(read(os.path.join(SKILLS, "code-map", "SKILL.md"))), 9615)

    def test_self_training_skill(self):
        """12,660 characters at 0.9.68, with the Audit mode line."""
        self.assertLessEqual(
            len(read(os.path.join(SKILLS, "self-training-skills", "SKILL.md"))), 12660)

    def test_rare_path_pointers_resolve(self):
        """A rare-path block moved out of a SKILL.md leaves a pointer: every `references/<file>`
        the skill names exists, and every file in its `references/` is named there."""
        for skill in ("code-map", "self-training-skills", "second-opinion"):
            folder = os.path.join(SKILLS, skill)
            text = " ".join(read(os.path.join(folder, "SKILL.md")).split())
            named = set(re.findall(r"`references/([a-z0-9-]+\.md)`", text))
            here = set(os.listdir(os.path.join(folder, "references")))
            self.assertEqual(named, here, skill)

    def test_briefs(self):
        """0.9.14 added the 30-word zero-tests rule to each brief (1327 -> 1357, 1347 -> 1377).
        0.9.30 added the implementer's text-accuracy rules (step 4's `Rulings` scope, step 5's
        old-statement search and backing check, the `Claims checked` field, the `Fix round`
        field's `earlier:` rounds, step 5's background runs and script files: 1357 -> 1467).
        0.9.31 added the implementer's request-economy line (planned, batched reads, capped
        output, small edits) and step 5's targeted tests (1467 -> 1509), then the
        exclusive-resource hand-back (1509 -> 1534); and the reviewer's one-pass validation
        script, diff by path with notes and the `Validation env` field (1376 -> 1435, counted at
        0.9.30; owner approved ~+60). 0.9.33 starts that script before the diff (1435 -> 1436,
        the +60). 0.9.34 settles `(when:)` triggers from `--stat` before it starts and runs one a
        later hunk matches (1436 -> 1451; owner approved +20). 0.9.38: a synchronously
        dispatched subagent's background job dies when its turn ends, so both briefs say never to
        end the turn while it runs and how to wait in the foreground (1534 -> 1567, 1451 -> 1481;
        owner approved those exact ceilings). 0.9.71: the reviewer's pattern-blocker and
        `pre-existing:` note rules (1481 -> 1525; owner approved at most 1525; the lean-note form
        moved to brief-review-format.md). 0.9.93: the implementer builds the code map only after
        new files are tracked, checks it before each push, and reads its plan diff before each
        push of a phase PR (1567 -> 1619; owner approved this raise). 0.9.95: the `Research`
        field and its trigger line, and the Ruling clause restored (1619 -> 1634; owner approved
        at most 1640). 0.9.96: the implementer never adds, changes or removes a `Notes:
        research:` line (1634 -> 1639; within the owner's 1640). Counted with split(), as here,
        never `wc -w`."""
        for name, words in (("implementer-brief.md", 1639), ("reviewer-brief.md", 1525)):
            self.assertLessEqual(len(read(os.path.join(REFS, name)).split()), words, name)

    def test_briefs_keep_the_zero_tests_rule(self):
        """A test command that exits 0 but ran no tests is a fail, in both briefs, once each."""
        for name in ("implementer-brief.md", "reviewer-brief.md"):
            text = " ".join(read(os.path.join(REFS, name)).split())
            self.assertEqual(text.count("exits 0 while its log shows zero tests run"), 1, name)
            self.assertIn("`collected 0 items`, `# tests 0`, `0 passing`) is a fail.", text, name)


class ReferencePointerTest(unittest.TestCase):
    """Step detail lives in `references/`, each file read at a trigger the skill names; a rule that
    moved out of the skill exists exactly once."""

    def setUp(self):
        self.texts = manager_texts()
        self.skill = self.texts["SKILL.md"]

    def test_every_reference_is_named_and_every_named_one_exists(self):
        named = set(re.findall(r"`references/([a-z0-9-]+\.md)`", self.skill))
        self.assertIn("`${CLAUDE_SKILL_DIR}/references/implementer-brief.md` and "
                      "`reviewer-brief.md`", self.skill)
        named.update(("implementer-brief.md", "reviewer-brief.md"))
        briefs = self.texts["implementer-brief.md"] + self.texts["reviewer-brief.md"]
        # Reached through final-report.md, which the skill names: the ceiling has no room for
        # its own pointer.
        self.assertIn("`references/improvement-pass.md`", self.texts["final-report.md"])
        named.add("improvement-pass.md")
        # The research step's brief, reached through research-step.md (0.9.95).
        self.assertIn("references/research-brief.md",
                      " ".join(self.texts["research-step.md"].split()))
        named.add("research-brief.md")
        for name in self.texts:
            if name == "SKILL.md":
                continue
            if name == "brief-improvement.md":  # the pass's brief, named by its rules
                self.assertIn("references/%s>" % name, self.texts["improvement-pass.md"])
            elif name.startswith("brief-"):
                self.assertIn("`%s`" % name, briefs, name)
            else:
                self.assertIn(name, named, "%s: no pointer from the skill" % name)
        for name in named:
            self.assertIn(name, self.texts, "%s: named by the skill, missing" % name)

    def test_references_state_their_trigger(self):
        for name in ("approach-check.md", "code-map-check.md", "dispatch.md", "establish-state.md",
                     "final-report.md", "improvement-pass.md", "landing.md",
                     "model-strategy.md", "no-report.md",
                     "plan-only-pr.md", "recurring-blocker.md", "review-round.md",
                     "research-step.md", "run-record.md", "self-training-due.md",
                     "session-check.md", "verify-candidate.md"):
            self.assertRegex(self.texts[name], r"^# [^#]+? Read by the manager skill ", name)

    def test_section_names_the_references_cite_resolve_in_the_skill(self):
        # Series mode and Ignored-data guard are dispatch.md sections; SKILL.md reads that whole
        # file (0.9.69).
        dispatch = read(os.path.join(REFS, "dispatch.md"))
        for name in ("Series mode", "Ignored-data guard"):
            self.assertIn("**%s.**" % name, dispatch)
        for name in ("Rotation", "Integration method",
                     "Which strategy applies", "Asking", "Applying", "Not enough model",
                     "Plan records", "Plan-only PR", "Brakes", "Stop conditions",
                     "Sequential phases", "Phases and scheduling", "Owner decisions",
                     "Run record", "Code map", "Run marker"):
            self.assertRegex(self.skill, r"(\*\*%s\b|## %s\b)" % (name, name), name)

    def test_moved_rules_exist_exactly_once(self):
        for rule, home in (
                ("ls-files --others --ignored --exclude-standard --directory", "dispatch.md"),
                ("an emptied directory the dispatch can't explain", "dispatch.md"),
                ("Never use `manager-plugin:worker` for a phase", "dispatch.md"),
                ("only if the project rules don't forbid force-pushing", "dispatch.md"),
                ("never one verdict for several PRs", "dispatch.md"),
                ("about 150k or more", "dispatch.md"),
                ("a recorded `run` strategy is never applied by inference", "model-strategy.md"),
                ("never fall back to a standing policy for a run already under way",
                 "model-strategy.md"),
                ("Model tercihiniz hangisi?", "model-strategy.md"),
                ("don't escalate", "model-strategy.md"),
                ("an incomplete plugin copy", "establish-state.md"),
                ("a ledger PASS is never a reason to skip it", "establish-state.md"),
                ("the files they import with `@path`", "establish-state.md"),
                ("on MCP the PR read is its own call", "verify-candidate.md"),
                ("never the living plan or the project rules files", "verify-candidate.md"),
                ("never discard anyone's changes", "review-round.md"),
                ("Never restore or remove anything on a tree that was dirty before the review",
                 "review-round.md"),
                ("resume the **same** reviewer", "review-round.md"),
                ("`<k>` counts every `round` line", "review-round.md"),
                ("never a fix round of their own", "review-round.md"),
                ("never abandon a sound approach over them", "approach-check.md"),
                ("a design change is an owner decision", "approach-check.md"),
                ("the default branch's final head SHA", "final-report.md"),
                ("`git switch --detach origin/<default>`", "final-report.md"),
                ("blocks any plan record in the diff that doesn't match it",
                 "owner-decisions.md"),
                ("land one plan-only bookkeeping PR", "owner-decisions.md"),
                ("green validation alone is not acceptance", "plan-only-pr.md"),
                ("the rules and the merge call's own refusal", "landing.md"),
                ("never for the hooks line alone", "code-map-check.md")):
            found = {name: text.count(rule) for name, text in self.texts.items() if rule in text}
            self.assertEqual(found, {home: 1}, rule)
        # Moved out of a SKILL.md in 0.9.10: one key sentence each, counted in every skill's
        # SKILL.md and references.
        paths = sorted(glob.glob(os.path.join(SKILLS, "*", "SKILL.md"))
                       + glob.glob(os.path.join(SKILLS, "*", "references", "*.md")))
        texts = {os.path.relpath(p, SKILLS).replace(os.sep, "/"): " ".join(read(p).split())
                 for p in paths}
        for rule, home in (
                ("the deepest folder holding at least 80% of the pages with `[[wikilinks]]`",
                 "code-map/references/layout.md"),
                ("Install only after the owner agrees in this conversation",
                 "code-map/references/python-install.md"),
                ("`--remove` deletes only such a file, and only when nothing but its title is left",
                 "code-map/references/setup.md"),
                ("An existing `pre-commit` hook is kept as `pre-commit.codemap-chained` and runs "
                 "first", "code-map/references/commit-hooks.md"),
                ("Each subagent counts on its own", "code-map/references/search-nudge.md"),
                ("No living plan \u2192 the run can't start", "manager/references/no-plan.md"),
                ("stops that landing only", "manager/references/refused-landing.md"),
                ("an unmarked one is never checked or trained by this skill",
                 "self-training-skills/references/adopt.md")):
            found = {name: text.count(rule) for name, text in texts.items() if rule in text}
            self.assertEqual(found, {home: 1}, rule)

    def test_the_final_report_step_reaches_the_bookkeeping_pr(self):
        """The skill sends the final-report step to `final-report.md` alone; the end-of-run
        bookkeeping PR's rule is in `owner-decisions.md`."""
        self.assertIn("still unpersisted (an owner's answer, a status correction) → first "
                      "`references/owner-decisions.md`, **Plan records**: the end-of-run "
                      "bookkeeping PR.", self.texts["final-report.md"])

    def test_idle_compaction_is_recommended_and_the_compact_line_stays(self):
        """Idle compaction covers only a local session whose context has reached its threshold:
        the session check recommends the lowest threshold, and the line at a stop stays."""
        check = self.texts["session-check.md"]
        for words in ("(d) Idle compaction, in a local session only",
                      "recommend `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS=100000`",
                      "the delay is not a setting",
                      "It doesn't replace the final report's `/compact` line"):
            self.assertIn(words, check, words)
        self.assertIn("answering after more than about 50 minutes → run `/compact` now, or answer "
                      "in a new session", self.texts["final-report.md"])

    def test_what_a_compaction_re_reads(self):
        """A reference whose rules the later steps still need says "again after a compaction", in
        the skill's pointer and in its own first lines; the in-flight phase's section is re-read
        too, and read first by a phase that resumes at step 2 (step 1 never read it)."""
        for name in ("dispatch.md", "establish-state.md", "model-strategy.md"):
            pointer = re.search(r"[^.]* read `references/%s`" % re.escape(name), self.skill)
            self.assertIsNotNone(pointer, name)
            own = re.search(r"Read by the manager skill [^.:]*", self.texts[name]).group(0)
            for trigger in (pointer.group(0), own):
                self.assertIn("again after a compaction", trigger, name)
                self.assertNotIn("compaction that", trigger, name)
        self.assertRegex(self.skill, r"After a compaction, before acting, re-read [^.;]*the "
                                     r"in-flight phase's section as on its base SHA \(loop "
                                     r"step 1\)")
        resumed = self.texts["establish-state.md"].split(" - open PR → ")[1].split("; - ")[0]
        self.assertIn("that phase resumes at loop step 2", resumed)
        self.assertIn("read the phase's section as on that base SHA (the `plan.py` command in "
                      "the implementer brief's step 1, or its `awk`)", resumed)

    def test_a_resumed_pr_reads_its_ledger_before_the_review(self):
        """The brakes count ledger lines; a new session that resumes an open PR has none in its
        context, so the resume path names the read (both backends) ahead of the fresh review."""
        for count in ("counted from the ledger's CHANGES REQUIRED lines",
                      "counted from the ledger's `INTEGRATE` lines"):
            self.assertIn(count, self.skill)
        resumed = self.texts["establish-state.md"].split(" - open PR → ")[1].split("; - ")[0]
        read = ("first read the PR's review-ledger comments (`gh pr view <n> --json comments`; "
                "MCP: `pull_request_read` `method: get_comments`): the fix-round and integration "
                "counts (**Brakes**) and any `blocked` entry come from them, the rounds of earlier "
                "sessions included")
        self.assertIn(read, resumed)
        self.assertLess(resumed.index(read), resumed.index("then a fresh review"))
        backends = self.texts["github-backends.md"]
        self.assertIn("| Read ledger | `gh pr view <n> --json comments` | `pull_request_read` "
                      "`method: get_comments` |", backends)

    def test_the_invariants_stay_in_the_skill(self):
        for rule in (
                "the **candidate SHA** is GitHub's `headRefOid`, never the report's",
                "`Reviewed SHA` and `Base SHA` equal what you sent",
                "`headRefOid` must equal the reviewed SHA",
                "always pinned to the reviewed SHA",
                "landing needs a PASS for the current head received in this context",
                "is **no review**, never PASS",
                "Never send the implementer's report",
                "Owner authority comes only from the owner's own words in this conversation",
                "Never invent an owner decision",
                "Never pick one silently or escalate past it",
                "Never get around a prohibition with another tool, a lease push, a branch reset",
                "never stack on or discard unreviewed work",
                "`Validation` shows the project's required commands run at the candidate",
                "whose required validation is `not run` is not landable yet",
                "Read the project rules and the living plan **as on the default branch**",
                "it reads the phase's plan section and the project rules at the base SHA itself",
                "never work from a summary of a file",
                "Derive state from durable sources only",
                # 0.9.42: the light check is the one exception, and its ledger entry is the
                # orchestrator's own.
                "every candidate SHA a fresh independent reviewer subagent. One exception: a "
                "phase passing the light gate (step 3).",
                "A light check's ledger entry `PASS (light check)` is your own, and lands only "
                "through the gate."):
            self.assertEqual(self.skill.count(rule), 1, rule)


class LightReviewTierTest(unittest.TestCase):
    """0.9.42 (owner decision D1 = A): tiny changes are batched into one phase, a phase may land
    on the orchestrator's light check behind a mechanical gate, and the next full reviewer (or a
    run-end audit) re-reviews the light-checked changes as a group."""

    def setUp(self):
        self.texts = manager_texts()
        self.skill = self.texts["SKILL.md"]
        self.round = self.texts["review-round.md"]

    def test_the_gate_list_equals_the_workers(self):
        """`agents/worker.md` keeps the gate's master wording; review-round.md's copy equals it."""
        worker = " ".join(read(os.path.join(os.path.dirname(HERE), "agents",
                                            "worker.md")).split())
        small = re.search(r"added \+ deleted lines in `git diff --numstat <base>\.\.<head>` <= "
                          r"20, no `-` row", worker).group(0)
        files = re.search(r"every changed file is a light file \(`\.md [^(]*?lockfiles\)",
                          worker).group(0)
        self.assertIn("never code, config, migrations, tests or lockfiles", files)
        self.assertIn("- small change: " + small, self.round)
        self.assertIn("- light files only: " + files + ", the list `agents/worker.md` keeps;",
                      self.round)
        # Fix round 1 (N2): the project's rules and agent files are never light, in both copies.
        never = ("`CLAUDE.md`, `AGENTS.md` and anything under `.claude/` are never light files")
        self.assertIn(never + ".", worker)
        self.assertIn(", the list `agents/worker.md` keeps; " + never + ";", self.round)

    def test_the_gate(self):
        for rule in ("**Light gate.** A phase may land on your light check instead of a "
                     "reviewer only when all hold:",
                     "a `-` row is a binary file, never small",
                     "- no test file deleted;",
                     "- full validation green at the candidate SHA: the implementer's reported "
                     "`Validation`, plus green CI check-runs on that SHA when the project has CI",
                     "Without CI the implementer's `Validation` is the only evidence at landing; "
                     "the next full review or the run-end audit verifies independently;",
                     "- the phase is `Risk: standard`; a plan-only diff (nothing shipped) "
                     "changes neither this rule nor the plan-only one above",
                     "`scripts/record_check.py`'s `light-risk` flags, a light row of another "
                     "risk",
                     "Any miss, or any doubt → a normal review. You read the diff and the "
                     "validation result yourself.",
                     "`Light check: validation <implementer | implementer + CI>; light range "
                     "base <sha>`"):
            self.assertEqual(self.round.count(rule), 1, rule)
        self.assertIn("(the light gate, the values to note, the ledger)", self.skill)

    def test_the_light_range(self):
        for rule in ("Base = the default head just before the first light-checked PR since the "
                     "last full review landed",
                     "end = the default head just after the last one landed (you know both at "
                     "landing, `--match-head-commit`)",
                     "`Light-checked since last full review: <base>..<end> (PRs #a, #b)` "
                     "(`none` when there is no range), and reads `brief-light-range.md`",
                     "becomes a fix phase, not a fix round of this PR",
                     "does not count against the current diff"):
            self.assertIn(rule, self.round, rule)
        self.assertNotIn("squash commit", self.round)
        brief = self.texts["reviewer-brief.md"]
        self.assertIn("Light-checked since last full review: <base>..<end> (PRs #a, #b) | none",
                      brief)
        self.assertIn("- a `Light-checked` range → `brief-light-range.md`;", brief)
        light = self.texts["brief-light-range.md"]
        for rule in ("Read when the dispatch has a `Light-checked since last full review:` range "
                     "(not `none`).",
                     "only note it, unless it holds a real defect",
                     "never a blocker of this PR",
                     "`fail, light range: <tests>`",
                     "it does not count against the current diff",
                     "never read the diff with `gh pr diff` or MCP `get_diff` (it shows only that "
                     "PR)",
                     "Read each listed phase by its own id, one by one (`plan.py phase <id>`",
                     "acceptance criteria included",
                     "Your verdict lands nothing and judges no PR"):
            self.assertIn(rule, light, rule)

    def test_the_ledger_forms(self):
        self.assertIn("A light check posts `review-ledger <run-id> round <k>: PASS (light check) "
                      "at <candidate sha>; blockers: none`, `<k>` counted the same way (normally "
                      "1; never `round 0`).", self.round)
        self.assertIn("Its ledger line goes on the last light-checked PR, the next `<k>` there: "
                      "`review-ledger <run-id> round <k>: <verdict> at <default head sha>; "
                      "blockers: <B<n> titles | none>`, with one more line in the same comment, "
                      "right after that round line (the order `scripts/record_row.py` relies on): "
                      "`Run-end audit of <base>..<end> (PRs #a, #b; phases <a>, <b>); lands "
                      "nothing.`", self.round)

    def test_the_gate_takes_no_owner_record(self):
        """Fix round 1 (B2): owner and plan records never reach the default branch unreviewed."""
        self.assertIn("- the dispatch's `Plan change` and `Setup` were `none`, and its `Plan "
                      "records` `none` or only a batched phase's own `done` status and merge "
                      "change-log lines (`references/dispatch.md`): a plan-only or setup PR, or "
                      "one carrying an owner record, never takes the light gate;", self.round)
        # Fix round 3: the light gate never replaces a re-review.
        self.assertIn("- the phase had no earlier review round (no ledger line for it except "
                      "`INTEGRATE`): a phase that had a review, a \"no review\" round or a `not "
                      "run` round always gets a fresh reviewer;", self.round)
        self.assertIn("doesn't match Plan records exactly (placeholders filled)",
                      self.texts["reviewer-brief.md"])
        # Fix round 2 (N3): no other plan edit rides a light check.
        self.assertIn("- the diff's living-plan edits are only this phase's status line and the "
                      "`Plan records` lines (a `Parallel: yes` phase: none at all; any other "
                      "plan edit, e.g. a later phase's scope or "
                      "acceptance → a normal review);", self.round)
        self.assertIn("They reach the plan only through a reviewed PR that lands (the `Plan "
                      "records` field; at the end of a run, a plan-only bookkeeping PR). A "
                      "light-checked PR carries no owner record: the light gate "
                      "(`references/review-round.md`) takes no owner record and no plan-only PR.",
                      self.texts["owner-decisions.md"])

    def test_a_light_range_failure_needs_evidence_at_end(self):
        """Fix round 1 (N1): a failure blamed on the light range must also fail at `<end>`."""
        self.assertIn("A required command that fails only by a change in the range (`fail, light "
                      "range: <tests>`) counts so only when the same test also fails at `<end>` "
                      "and the reviewer says so with that evidence: then it does not count "
                      "against the current diff, and becomes a fix phase too. Otherwise it "
                      "counts against the current diff.", self.round)
        self.assertIn("report it as `fail, light range: <tests>` with that note only when the "
                      "same test also fails at `<end>` (the default head after the last light "
                      "PR) and you give that evidence; then it does not count against the current "
                      "diff.", self.texts["brief-light-range.md"])
        # Fix round 2 (N1): the `<end>` evidence needs a Worktree dir.
        self.assertIn("Get it only when a Worktree dir is given: a second worktree at `<end>` "
                      "(`git worktree add --detach <worktree-dir>-end <end>`, outside the repo; "
                      "remove it as `brief-worktrees.md` says), run the test there. Without a "
                      "Worktree dir, or otherwise, report it as a failure of the current diff.",
                      self.texts["brief-light-range.md"])

    def test_the_fix_phase_and_an_unrun_audit(self):
        """Fix round 1 (N2): who adds a fix phase, and how the final report shows it."""
        self.assertIn("**Fix phase.** A fix phase from a light-range note, a `pre-existing:` "
                      "note (defects a phase review found already at its base) or an audit "
                      "blocker is yours to add: put it in the living plan through "
                      "`references/plan-only-pr.md` (a plan-only PR whose `Plan change` is the new "
                      "phase), then run it like any phase. A note whose defects an open fix phase "
                      "of the plan already covers adds none; one it covers only in part adds a "
                      "fix phase for its other defects. If the run cannot go on to it, the "
                      "final report names it to the owner as an open fix phase. How it reports an "
                      "unrun audit and its range: `references/final-report.md`.", self.round)
        self.assertIn("A fix phase the run cannot reach is named to the owner as an open fix "
                      "phase; an audit whose validation is `not run` is reported so, never as "
                      "clean.", self.texts["final-report.md"])

    def test_an_open_light_range_survives_a_new_session(self):
        """Fix round 4: a resumed run restores an open range; the final report names one left."""
        self.assertIn("- an open light range (`references/review-round.md`): read the ledger "
                      "comments of the PRs merged since the last full review; a `PASS (light "
                      "check)` or `PASS (clean integration)` ledger line with no reviewer verdict "
                      "after it means the range is open (the review before a clean integration "
                      "did not land its PR). Base = its `Light check: ...; light range base "
                      "<sha>` line; end = the "
                      "default head just after the last such PR landed. Restore the `Light range: "
                      "<base>..<end> (PRs #a, #b)` working-notes line.",
                      self.texts["establish-state.md"])
        final = self.texts["final-report.md"]
        self.assertIn("An audit that ends **no review** twice is reported so too, never as "
                      "clean.", final)
        self.assertIn("A light range still open with no review after it (no audit ran, e.g. the "
                      "owner ended the run) is named in the final report: `<base>..<end> (PRs #a, "
                      "#b)`, not yet reviewed.", final)
        self.assertIn("Each PR still gets its own fresh reviewer (or the light gate), exact-SHA "
                      "verdict and landing; never one verdict for several PRs.",
                      self.texts["dispatch.md"])

    def test_an_unrun_audit_never_closes_the_range(self):
        """0.9.44: without CI the audit is the only independent check of light changes, so one
        whose validation was not run shows it in its ledger line and leaves the range open."""
        self.assertIn("**Unrun audit.** An audit whose validation stays `not run` posts its "
                      "verdict as `<verdict> (validation not run)` (e.g. `PASS (validation not "
                      "run)`), never a plain `PASS`. It does not close the range: keep the `Light "
                      "range:` working-notes line; the next full review's dispatch carries it, "
                      "or, at the next run end, a new audit.", self.round)
        self.assertIn("A reviewer's verdict you accept, its validation run, clears the range.",
                      self.round)
        self.assertIn("So is the range of an audit whose validation stayed `not run`: still "
                      "open, not reviewed (review-round.md **Unrun audit**).",
                      self.texts["final-report.md"])
        self.assertIn("Only a reviewer verdict whose validation ran closes the range: a full "
                      "review that landed a PR, or an audit line without `(validation not run)`.",
                      self.texts["establish-state.md"])

    def test_the_light_ledger_line_comes_before_landing(self):
        """0.9.44: a session that ends between landing and the ledger line lost the range; the
        scan has a lower bound, and the working-notes line wins within one session."""
        self.assertIn("A phase that passes: first post its ledger line (below) on its PR, with "
                      "one more line in the same comment: `Light check: validation <implementer "
                      "| implementer + CI>; light range base <sha>` (it needs only the base); then "
                      "land it as in 4a, pinned to the candidate SHA (it stands for the reviewed "
                      "SHA). If that landing fails, the line on the unmerged PR is harmless: the "
                      "open-range scan (`references/establish-state.md`) reads merged PRs only.",
                      self.round)
        self.assertIn("Within one session the working-notes `Light range:` line wins over the "
                      "scan.", self.texts["establish-state.md"])

    def test_the_scan_skips_ledger_less_prs(self):
        """0.9.44 fix round 1: a PR merged by hand or by a bot (no ledger line) must not end the
        scan, or a later session drops an open range; audits whose validation ran close it."""
        state = self.texts["establish-state.md"]
        self.assertIn("The scan walks the merged PRs newest first and skips those without a "
                      "`review-ledger` line (a PR merged by hand or by a bot is never a stop). It "
                      "stops at the first PR whose ledger holds a closing verdict (a landing "
                      "review or a run-end audit line whose validation ran), or after the 50 most "
                      "recent merged PRs (a fixed bound).", state)
        self.assertNotIn("first merged PR without any `review-ledger` line", state)
        self.assertNotIn("such a full review verdict", state)
        root = os.path.join(MANAGER, "..", "..", "..", "..")
        readme = " ".join(read(os.path.join(root, "README.md")).split())
        self.assertIn("back to the last landing review or run-end audit whose validation ran "
                      "(merged PRs without a ledger line are skipped; at most the 50 most recent "
                      "merged PRs are read)", readme)
        self.assertNotIn("the first merged PR without a ledger line", readme)

    def test_the_owner_hears_when_the_scan_hits_its_bound(self):
        """0.9.45 (0.9.44 review N3): a scan that reaches the 50-PR bound without a closing
        verdict is reported, not silent."""
        # 0.9.56: in the final report, not mid-run
        self.assertIn("Reaching the bound without a closing verdict, say in the final report "
                      "that the light-range check stopped at the bound.",
                      " ".join(self.texts["establish-state.md"].split()))
        root = os.path.join(MANAGER, "..", "..", "..", "..")
        readme = " ".join(read(os.path.join(root, "README.md")).split())
        self.assertIn("says in the final report when the scan stops at that bound without a "
                      "closing verdict", readme)

    def test_marketplace_mirrors_the_plugin_description(self):
        """0.9.44 fix round 1: marketplace.json carries plugin.json's new wording."""
        root = os.path.join(MANAGER, "..", "..", "..", "..")
        with open(os.path.join(root, ".claude-plugin", "marketplace.json"),
                  encoding="utf-8") as handle:
            market = json.load(handle)
        with open(os.path.join(MANAGER, "..", "..", ".claude-plugin", "plugin.json"),
                  encoding="utf-8") as handle:
            plugin = json.load(handle)
        texts = [market["description"]] + [p["description"] for p in market["plugins"]]
        for text in texts + [plugin["description"]]:
            self.assertIn("fresh implementers, exact-SHA reviewers or light checks", text)
            self.assertNotIn("independent exact-SHA reviewer subagents", text)
        self.assertEqual(len(market["description"].split()), 17)
        self.assertLessEqual(len(texts[1].split()), 254)

    def test_the_retro_counts_light_rows_apart(self):
        """Fix round 4: light rows don't dilute the reviewed phases' averages."""
        retro = " ".join(read(os.path.join(SKILLS, "manager-retro", "SKILL.md")).split())
        self.assertIn("Light rows (verdict `PASS (light check)`, rounds `0`) count apart from "
                      "reviewed phases: leave them out of the reviewer-context and round averages "
                      "and give their number on its own; a batched `<a>+<b>+<c>` row is one row "
                      "covering N plan phases; the run-end audit's usage-only line has no phase.",
                      retro)

    def test_the_run_end_audit(self):
        for rule in ("A run that ends with light-checked changes and no full review after them",
                     "dispatches one fresh reviewer before the final report: an audit, not a "
                     "landing review.",
                     "- `PR: #<the last light-checked PR>, head branch <default>` (no `gh pr "
                     "diff` fallback: it would show only that PR);",
                     "- `Base SHA: <the range's base> Candidate SHA: <the default head>`;",
                     "- `Living plan: <path>, phase run-end audit (phases <a>, <b>)`, the light "
                     "phases by their own plan ids (a batched phase: each merged id, never the "
                     "run record's `<a>+<b>+<c>`);",
                     "It lands nothing and gives those PRs no verdict of their own",
                     "A real defect it finds becomes a fix phase with its own PR and review.",
                     "Run record: its `usage` line only"):
            self.assertIn(rule, self.round, rule)
        self.assertIn("Light-checked changes with no full review after them → first the run-end "
                      "audit (`references/review-round.md`, **Run-end audit**)",
                      self.texts["final-report.md"])
        self.assertIn("no extra advisors or audits but the run-end one and the owner-chosen "
                      "research step (`references/research-step.md`).", self.skill)

    def test_the_run_record(self):
        record = self.texts["run-record.md"]
        for rule in ("A phase landed on a light check (`references/review-round.md`) gets rounds "
                     "`0`, verdicts `PASS (light check)`, review context `0` and model rev "
                     "`none` (`<impl>/none`).",
                     "A batched phase (`references/dispatch.md`) gets one line with id "
                     "`<a>+<b>+<c>`, counted as 1 in `phases landed`.",
                     "The run-end audit gets a `usage` line only: no phase line and no free-text "
                     "row.",
                     "(for review, every round's value, plus the run-end audit's `context at "
                     "return` from its `usage` line)",
                     "The run-end audit's reviewer (no phase line): in front of the next Bash "
                     "command after it returns."):
            self.assertIn(rule, record, rule)

    def test_the_batched_phase(self):
        dispatch = self.texts["dispatch.md"]
        for rule in ("Tiny changes (copy, markup, a one-line fix) are never their own phase.",
                     "you may merge at most 3 pending phases into one batched phase when all are "
                     "not started, consecutive from the lowest-numbered ready phase (no jumping "
                     "the schedule), independent of each other",
                     "expected to be small from their plan text (the diff gate still decides "
                     "light or full review), in the same area and of the same `Risk:` level.",
                     "No plan-only PR and no new phase id: the merged phases keep their own ids.",
                     "Dispatch `Living plan: <path>, phases <a>, <b>, <c> (read each listed "
                     "phase)` to both agents;",
                     "The batched PR marks all of them done and adds one change-log line naming "
                     "the merge",
                     # Fix round 1 (B1): the briefs allow and check these edits only through
                     # `Plan records`.
                     "put the other merged phases' `done` status lines and that change-log line "
                     "in the dispatch's `Plan records` field, verbatim (the implementer writes "
                     "them, the reviewer checks them exactly; write each status line as `done (PR "
                     "#<this PR>)`: the implementer fills in this PR's number, and the reviewer "
                     "accepts exactly that substitution);",
                     "dependents' `Depends on` lines need no edit.",
                     "Unlike **Series mode** (one PR per phase), a batch is one PR for all its "
                     "phases.",
                     "Name the merge in the final report."):
            self.assertIn(rule, dispatch, rule)
        # Fix round 3 (N2): every merged phase is ready.
        self.assertIn("Each merged phase must be ready (**Phases and scheduling**: not blocked by "
                      "an open decision, its dependencies done).", dispatch)
        self.assertIn("**Series mode**, the **Batched phase**, **Parallel phases** and the "
                      "**Thin coordinator**.", dispatch)
        plan = " ".join(read(os.path.join(SKILLS, "living-plan", "SKILL.md")).split())
        self.assertIn("Tiny changes (copy, markup, a one-line fix) are never their own phase: fold "
                      "them into the next phase that touches the same area, or collect them into "
                      "one batched phase.", plan)

    def test_new_text_fits_100_columns(self):
        for name in ("brief-light-range.md", "dispatch.md", "review-round.md",
                     "final-report.md", "establish-state.md"):
            for number, line in enumerate(read(os.path.join(REFS, name)).splitlines(), 1):
                self.assertLessEqual(len(line), 100, "%s:%d" % (name, number))


@unittest.skipUnless(all(shutil.which(t) for t in ("git", "grep", "sh")),
                     "needs git, grep and sh")
class StepZeroCommandTest(unittest.TestCase):
    """The step-0 commands of `references/establish-state.md`: the retro switch read with the
    plugin copy, the plan's headings and state lines without any phase's section, and the rules
    files a commit has."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.env = dict(ENV, HOME=self.tmp)
        source = os.path.join(REFS, "establish-state.md")
        self.state = command_in(source, "Status|Depends on|Risk")
        self.rules = command_in(source, "ls-tree")
        self.assertTrue(self.state.startswith("git show origin/<default>:<plan-path> | grep "))
        self.assertIn(" <base-sha> -- ", self.rules)
        self.git("init", "-q")

    def git(self, *args):
        p = subprocess.run(["git", "-C", self.tmp] + list(args), check=True,
                           capture_output=True, env=self.env)
        return p.stdout.decode().strip()

    def commit(self, files, remove=()):
        for rel, text in files.items():
            path = os.path.join(self.tmp, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            self.git("add", "--", rel)
        for rel in remove:
            self.git("rm", "-q", "--", rel)
        self.git("commit", "-qm", "c", "--allow-empty")
        return self.git("rev-parse", "HEAD")

    def sh(self, command):
        p = subprocess.run(["sh", "-c", command], capture_output=True, env=self.env, cwd=self.tmp)
        self.assertEqual((p.returncode, p.stderr.decode()), (0, ""), command)
        return p.stdout.decode("utf-8")

    def test_item_1_reads_the_retro_switch_the_version_and_the_plugin_copy(self):
        """One Bash call, as the orchestrator runs it with the skill's folder filled in: the
        switch's line first, then the plugin's version line and the reference files; it writes
        nothing, in the home folder or in the repository."""
        command = command_in(os.path.join(REFS, "establish-state.md"), "retro.sh")
        self.assertEqual(command.split("\n"), [
            'sh "${CLAUDE_SKILL_DIR}/scripts/retro.sh"',
            'grep \'"version"\' "${CLAUDE_SKILL_DIR}/../../.claude-plugin/plugin.json"',
            'ls "${CLAUDE_SKILL_DIR}/references"'])
        command = command.replace("${CLAUDE_SKILL_DIR}", os.path.abspath(MANAGER))
        with open(os.path.join(MANAGER, "..", "..", ".claude-plugin", "plugin.json"),
                  encoding="utf-8") as fh:
            version = json.load(fh)["version"]
        flag = os.path.join(self.tmp, ".claude", "manager-plugin", "retro")
        os.makedirs(os.path.dirname(flag))
        for name in ("MANAGER_RETRO", "CLAUDE_CONFIG_DIR"):
            self.env.pop(name, None)
        for switch, setting in (("off (no flag file)", None), ("on (flag file)", flag),
                                ("off (MANAGER_RETRO)", "off"), ("on (MANAGER_RETRO)", "on")):
            if setting == flag:
                with open(flag, "w", encoding="utf-8"):
                    pass
            elif setting:
                self.env["MANAGER_RETRO"] = setting
            before = snapshot(self.tmp)
            lines = self.sh(command).splitlines()
            with self.subTest(switch=switch):
                self.assertEqual(lines[0], switch)
                self.assertEqual(json.loads("{%s}" % lines[1].strip().rstrip(",")),
                                 {"version": version})
                self.assertEqual(sorted(lines[2:]), sorted(os.listdir(REFS)))
                self.assertLessEqual({"implementer-brief.md", "reviewer-brief.md",
                                      "github-backends.md", "establish-state.md"}, set(lines[2:]))
                self.assertEqual(len([name for name in lines[2:]
                                      if name.startswith("brief-")]), 14)
                self.assertEqual(snapshot(self.tmp), before)

    def plan_state(self, plan):
        sha = self.commit({"docs/LIVING PLAN.md": plan})
        out = self.sh(self.state.replace("origin/<default>:<plan-path>",
                                         '%s:"docs/LIVING PLAN.md"' % sha))
        lines = plan.split("\n")
        found = []
        for row in out.splitlines():
            number, text = row.split(":", 1)
            self.assertEqual(lines[int(number) - 1], text)
            found.append(text)
        return found

    def test_plan_state_of_the_template_shape(self):
        template = command_in(os.path.join(SKILLS, "living-plan", "references",
                                           "plan-template.md"), "## Binding decisions")
        self.assertIn("### P2. <title>\n...\n", template)
        plan = template.replace(
            "### P2. <title>\n...\n",
            "### P2. Second\nStatus: blocked (D1)\nObjective: the second thing\n"
            "Depends on: P1\nRisk: critical — numbers\nAcceptance: Status: shown\n")
        found = self.plan_state(plan)
        for kept in ("## Binding decisions", "## Phases", "### P1. <title>", "Status: todo",
                     "### P2. Second", "Status: blocked (D1)", "Depends on: P1",
                     "Risk: critical — numbers", "## Open owner decisions", "### D1. <question>"):
            self.assertIn(kept, found)
        self.assertEqual([t for t in found if not t.startswith("#")],
                         [t for t in plan.split("\n")
                          if t.startswith(("Status: ", "Depends on: ", "Risk: "))])
        for text in found:  # no line of a phase's section but its three state lines
            self.assertRegex(text, r"^(#|Status: |Depends on: |Risk: )")
        self.assertLess(len(" ".join(found).split()), len(plan.split()) * 0.3)

    def test_the_skill_reads_a_phase_section_only_when_the_phase_is_scheduled(self):
        skill = " ".join(read(os.path.join(MANAGER, "SKILL.md")).split())
        self.assertIn("of the plan, no phase's section before that phase is scheduled", skill)
        self.assertIn("Read the phase's section as on it (the implementer brief's step 1: "
                      "`plan.py`)", skill)
        self.assertNotIn("the remaining phases' sections", " ".join(manager_texts().values()))

    def rules_files(self, sha):
        return self.sh(self.rules.replace("<base-sha>", sha)).splitlines()

    def test_rules_files_are_listed_as_on_each_base(self):
        first = self.commit({"README.md": "x\n", "src/CLAUDE.md": "not a rules file here\n"})
        self.assertEqual(self.rules_files(first), [])  # the `Project rules` field: none
        second = self.commit({"CLAUDE.md": "@AGENTS.md\n", "AGENTS.md": "rules\n"})
        self.assertEqual(self.rules_files(second), ["AGENTS.md", "CLAUDE.md"])
        third = self.commit({".claude/rules/api style.md": "r\n", ".claude/CLAUDE.md": "r\n"},
                            remove=["AGENTS.md"])
        self.assertEqual(sorted(self.rules_files(third)),
                         [".claude/CLAUDE.md", ".claude/rules/api style.md", "CLAUDE.md"])
        self.assertEqual(self.rules_files(second), ["AGENTS.md", "CLAUDE.md"])
        skill = " ".join(read(os.path.join(MANAGER, "SKILL.md")).split())
        self.assertIn("when the default head has moved since the `Project rules` line was taken, "
                      "list the rules files again as on it (`references/establish-state.md`",
                      skill)


class ImprovementPassTest(unittest.TestCase):
    """The opt-in end-of-run improvement pass (0.9.20): asked at the gate, off unless the owner
    says yes, recorded as a suffix older records lack, read from one reference before the final
    report, one read-only Opus reviewer agent, no retry."""

    SUFFIX = re.compile(r"; improvement pass: (on|off)$")

    def setUp(self):
        self.texts = manager_texts()
        self.strategy = self.texts["model-strategy.md"]

    def improvement_pass(self, line):
        """The pass's setting, as the skill defines the suffix: absent is off."""
        found = self.SUFFIX.search(line)
        return found.group(1) if found else "off"

    def test_the_suffix_is_on_off_or_absent(self):
        plan = ('Model strategy: Sonnet — scope: run R2026-01-01-0000 — owner: '
                '"Sonnet" | standing (2026-01-01)')
        notes = 'Run R2026-01-01-0000: model strategy Sonnet (owner: "Sonnet")'
        for line in (plan, notes):
            self.assertEqual(self.improvement_pass(line + "; improvement pass: on"), "on")
            self.assertEqual(self.improvement_pass(line + "; improvement pass: off"), "off")
            self.assertEqual(self.improvement_pass(line), "off")
            # an older reader's view: the prefix is unchanged, the suffix only follows it
            self.assertTrue((line + "; improvement pass: on").startswith(line))
        self.assertEqual(self.improvement_pass(plan + "; improvement pass: maybe"), "off")
        for line in ("`; improvement pass: on` or `; improvement pass: off`; absent (every older "
                     "record) means off.",
                     "Never inferred.",
                     "Anything else is off: no answer, a strategy given without that line being "
                     "asked, a line without the suffix."):
            self.assertIn(line, self.strategy, line)
        self.assertIn("Both lines, and the working-notes line, may end with", self.strategy)

    def test_the_fixtures_strategy_lines_leave_the_pass_off(self):
        """The eval fixtures record standing strategies without the suffix: no eval run starts a
        paid Opus pass."""
        evals = os.path.join(HERE, "..", "evals")
        for name in ("manager-run", "reviewer-calibration"):
            text = read(os.path.join(evals, name, "fixture.sh"))
            lines = re.findall(r"Model strategy: [^\n']*", text)
            self.assertTrue(lines, name)
            for line in lines:
                self.assertEqual(self.improvement_pass(line.replace("\\n", "")), "off", line)

    def test_the_gate_asks_it_and_the_skill_points_to_it(self):
        self.assertIn("Sonda Opus iyileştirme turu (tek ajan, salt okunur, öneriler rapora; "
                      "~100–200k token): Evet / Hayır Model tercihiniz hangisi?", self.strategy)
        self.assertNotIn("improvement", self.texts["SKILL.md"].lower())  # no room under 17,600
        strategy = " ".join(read(os.path.join(MANAGER, "references", "model-strategy.md")).split())
        # after a compaction, the kept state line keeps the owner's yes even if a line lacks it
        self.assertIn("or a `Run <id>: improvement pass:` line for this run is kept", strategy)
        self.assertIn("The `run` line and the working-notes strategy line always carry it",
                      strategy)
        self.assertIn("Improvement pass on → read `references/improvement-pass.md` and run the "
                      "pass before",
                      self.texts["final-report.md"])

    def test_the_pass_rules(self):
        rules = self.texts["improvement-pass.md"]
        for words in ("`subagent_type: manager-plugin:reviewer`, `model: opus`, `effort: high`",
                      "the items come in its final answer, not in a file",
                      "**Ignored-data guard** before and after",
                      "only when at least one phase PR (not a setup or plan-only PR) landed",
                      "never dispatch it again",
                      "No retry, no second dispatch, no fallback agent",
                      "Nothing goes into the plan automatically",
                      "the pass's token use"):
            self.assertIn(words, rules, words)
        brief = self.texts["brief-improvement.md"]
        for words in ("at most 7 items, ranked by value", "End with what you did not check.",
                      "Never copy, link or read the checkout's git-ignored data",
                      "You write nothing else.", "No \"for awareness\" items",
                      "you have no Write tool; write no file", "no verdict line",
                      "Range: <default head at the run's step 0>..<default head now>",
                      "Notes carried forward: <the run's non-blocking review notes | none>"):
            self.assertIn(words, brief, words)

    def test_the_pass_leaves_every_strategy_s_phase_models_alone(self):
        """Purely additive: the per-role model and effort rules read as in 0.9.19, the pass's
        Opus and `high` are only its own dispatch's, and the gate's recommendation guide (all
        Opus, all Sonnet, mixed by `Risk`) names no pass."""
        for words in ("**Applying.** The approved strategy fixes, per role (and per phase or "
                      "condition for a mixed one), the `model` and the `effort` (`medium`, a "
                      "`critical` phase's reviewer `high`, unless the strategy or the owner says "
                      "otherwise). It covers every dispatch of the run: phases, fix rounds, "
                      "integrations, plan-only PRs, brake retries.",
                      "Default to mixed by the plan's `Risk` field: `standard` phases Sonnet for "
                      "both roles, `critical` phases Opus for both, unmarked phases standard",
                      "The pass's own dispatch is outside the strategy: `model: opus`, `effort: "
                      "high`, by the owner's yes."):
            self.assertEqual(self.strategy.count(words), 1, words)
        guide = self.strategy.split("Guide for the recommendation:")[1].split("**Applying.**")[0]
        applying = self.strategy.split("**Applying.**")[1].split("Both lines, and the")[0]
        for text in (guide, applying):
            self.assertNotIn("improvement", text)
        self.assertIn("It is purely additive: on or off, every strategy (all Opus, all Sonnet or "
                      "mixed) gives each phase's implementer and reviewer exactly the model and "
                      "effort it gives without the pass (**Applying**); the pass only adds its "
                      "own dispatch at the end.", self.texts["improvement-pass.md"])
        # The pass's model appears only in its own rules and its own line in model-strategy.md.
        for name, text in self.texts.items():
            if "model: opus" in text:
                self.assertIn(name, ("improvement-pass.md", "model-strategy.md"), name)

    def test_new_text_fits_100_columns(self):
        for name in ("improvement-pass.md", "brief-improvement.md", "model-strategy.md"):
            for number, line in enumerate(read(os.path.join(REFS, name)).splitlines(), 1):
                if line.startswith("[") or line.startswith("Bu çalışma"):
                    continue  # the gate template's older lines
                self.assertLessEqual(len(line), 100, "%s:%d" % (name, number))


if __name__ == "__main__":
    unittest.main()
