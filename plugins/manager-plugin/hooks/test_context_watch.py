"""Tests for manager-context-watch.sh and context_watch.py, the PostToolUse hook on the Agent tool
that tells a manager run's orchestrator when its own context is over the budget:
python3 -m unittest discover -s <this folder>"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))  # portability.py, in the plugin folder
import portability  # noqa: E402
from test_manager_compaction import MARKER, NOTES, SESSION, manager_texts  # noqa: E402
from test_prefer_plugin_agents import ENV, MANAGER, snapshot  # noqa: E402

HOOK = os.path.join(HERE, "manager-context-watch.sh")
SCRIPTS = os.path.join(MANAGER, "scripts")
sys.path.insert(0, SCRIPTS)
import context_watch  # noqa: E402

BUDGET = 200000  # the budget over FLOOR, the first request every `transcript` writes


needs_sh = unittest.skipUnless(shutil.which("sh"), "needs sh")


def request(key, fresh, cached, written, output, model="model-a", tool="Agent"):
    """A request's record: the orchestrator's message that calls the Agent tool (or another)."""
    return {"type": "assistant", "timestamp": "2026-01-01T09:00:00.000Z",
            "message": {"id": key, "model": model, "role": "assistant",
                        "content": [{"type": "tool_use", "id": "toolu_1", "name": tool}],
                        "usage": {"input_tokens": fresh, "cache_read_input_tokens": cached,
                                  "cache_creation_input_tokens": written,
                                  "output_tokens": output}}}


def floor(tokens, key="f1", tool="Agent"):
    """A first dispatch (an Agent call) of that many input tokens: the floor; with another tool,
    a re-read before it."""
    return request(key, 3, tokens - 1003, 1000, 50, tool=tool)


def sized(tokens, key="m1", tool="Agent"):
    """A request whose context is that many tokens."""
    return request(key, 3, tokens - 1203, 1000, 200, tool=tool)


# The first dispatch: its input tokens are the floor, 100,000, so the budget is BUDGET.
FLOOR = floor(100000, "f0")

RETURNED = {"type": "user", "timestamp": "2026-01-01T09:05:00.000Z",
            "message": {"role": "user", "content": [{"type": "tool_result", "content": "done"}]},
            "toolUseResult": {"agentId": "a1b2c3", "totalTokens": 999999,
                              "usage": {"input_tokens": 999999, "output_tokens": 999999}}}


class ContextWatchHookTest(unittest.TestCase):
    """manager-context-watch.sh: one context line when the session has a run marker and its last
    request held more than the budget; silent, exit 0 and nothing written everywhere else."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.home = os.path.join(self.tmp, "my home")
        self.repo = os.path.join(self.tmp, "repo")
        self.path = os.path.join(self.home, ".claude", "projects", "-work", SESSION + ".jsonl")
        os.makedirs(os.path.dirname(self.path))
        os.makedirs(os.path.join(self.repo, ".git"))
        self.env = dict(ENV, HOME=self.home)
        for name in ("CLAUDE_PLUGIN_ROOT", "MANAGER_CONTEXT_BUDGET"):
            self.env.pop(name, None)

    def mark(self, session=SESSION):
        """Write the run marker where the manager skill says, for this session id."""
        path = MARKER.replace("~", self.home).replace("${CLAUDE_SESSION_ID}", session)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("R2026-01-01-0000\n")
        return path

    def transcript(self, *records, **kw):
        """Write the records, after FLOOR unless `floor=False` or there are none."""
        if records and kw.get("floor", True):
            records = (FLOOR,) + records
        with open(kw.get("path", self.path), "w", encoding="utf-8", newline="\n") as fh:
            for record in records:
                fh.write(record if isinstance(record, str) else json.dumps(record) + "\n")

    def hook(self, raw=None, env=None, **fields):
        payload = {"session_id": SESSION, "transcript_path": self.path, "cwd": self.repo,
                   "permission_mode": "default", "hook_event_name": "PostToolUse",
                   "tool_name": "Agent", "tool_use_id": "toolu_1",
                   "tool_input": {"description": "a phase", "prompt": "Read and follow the brief.",
                                  "subagent_type": "manager-plugin:implementer"},
                   "tool_response": {"status": "completed", "agentId": "a1b2c3",
                                     "content": [{"type": "text", "text": "RESULT: READY"}],
                                     "totalTokens": 999999,
                                     "usage": {"input_tokens": 999999, "output_tokens": 999999}}}
        payload.update(fields)
        data = raw if raw is not None else json.dumps(payload)
        p = subprocess.run(["sh", HOOK], input=data if isinstance(data, bytes) else data.encode(),
                           capture_output=True, env=env or self.env, cwd=self.repo)
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")

    def assert_silent(self, **kw):
        self.assertEqual(self.hook(**kw), (0, "", ""), kw)

    def line(self, **kw):
        """The one line the hook adds to the context."""
        code, out, err = self.hook(**kw)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.count("\n"), 1, out)
        output = json.loads(out)
        self.assertEqual(list(output), ["hookSpecificOutput"])
        self.assertEqual(sorted(output["hookSpecificOutput"]),
                         ["additionalContext", "hookEventName"])
        self.assertEqual(output["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        text = output["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("\n", text)
        self.assertTrue(text.startswith("manager-plugin: this session's context is "), text)
        return text

    @needs_sh
    def test_at_or_below_the_budget_it_is_silent(self):
        self.mark()
        for tokens in (9000, BUDGET - 1, BUDGET):
            self.transcript(sized(tokens))
            self.assert_silent()

    @needs_sh
    def test_above_the_budget_it_adds_one_line(self):
        self.mark()
        self.transcript(sized(BUDGET + 1))
        text = self.line()
        self.assertTrue(text.startswith(
            "manager-plugin: this session's context is 200,001 tokens, over the manager run's "
            "budget of 200,000 (floor 100,000 + 100,000): at the next phase boundary, update "
            "your notes file (never print it), then tell the owner, no question, of "
            "`/compact`; go on (establish-state.md, Context hook). "), text)
        self.assertEqual(NOTES, "~/.claude/manager-runs/notes/${CLAUDE_SESSION_ID}.md")
        self.assertIn("then tell the owner, no question, of `/compact`; go on "
                      "(establish-state.md, Context hook).", text)
        self.assertNotIn("next stop", text)
        self.assertNotIn("ask the owner", text)  # it never stops the run (0.9.51)
        self.assertIn("## Context hook", manager_texts()["establish-state.md"])
        hook = " ".join(manager_texts()["establish-state.md"].split(
            "## Context hook")[1].split("\n## ")[0].split())
        for part in ("Never stop or wait for it, and never act on it mid-phase.",
                     "first bring the notes file current, `Next:` included, then write one line "
                     "to the owner, in their language, and go on with the next dispatch",
                     "every orchestrator request re-reads the whole context",
                     "interrupt (Esc), run `/compact`, then say \"continue\"",
                     "best when the next agent returns, since an interrupt stops the one just "
                     "dispatched", "Once per crossing", "(a decision batch, the final report)",
                     "the notes file and the brief files are the state",
                     "their results still arrive", "`no-report.md`"):
            self.assertIn(part, hook)
        self.assertNotIn("ask the owner", hook)
        self.assertNotIn("write every working-notes line", text)
        # A condition, never a statement: read as one, it ended a live run's notes.
        self.assertTrue(text.endswith(
            "(If no manager run is in progress any more, ignore this line and remove "
            "~/.claude/manager-runs/active/%s and ~/.claude/manager-runs/notes/%s.md.)"
            % (SESSION, SESSION)), text)
        self.assertNotIn("has ended", text)
        self.assertIn("working-notes line", " ".join(manager_texts().values()))
        self.assertLess(len(text), 500)
        pretty = json.dumps({"session_id": SESSION, "transcript_path": self.path}, indent=2)
        self.assertEqual(self.line(raw=pretty), text)
        self.transcript(request("m1", 12, 640000, 3500, 700))
        self.assertIn(" is 644,212 tokens, over ", self.line())

    @needs_sh
    def test_the_last_request_counts(self):
        self.mark()
        large, small = sized(BUDGET + 50000, "m1"), sized(30000, "m2")
        compacted = {"type": "system", "subtype": "compact_boundary",
                     "timestamp": "2026-01-01T09:10:00.000Z"}
        self.transcript(large, RETURNED, compacted, small)  # after a compaction: small again
        self.assert_silent()
        self.transcript(small, RETURNED, large)
        self.assertIn(" is 250,000 tokens, ", self.line())
        # What follows the request in the transcript is not a request: the subagent's return
        # (with its own usage), an attachment, an error message, a line that is not a record.
        after = (RETURNED, {"type": "attachment", "attachment": {"usage": 1}},
                 request("e1", 0, 0, 0, 0, model="<synthetic>"), "not json\n", '"usage"\n')
        self.transcript(small, large, *after)
        self.assertIn(" is 250,000 tokens, ", self.line())
        self.transcript(large, small, *after)
        self.assert_silent()

    @needs_sh
    def test_it_speaks_once_per_crossing(self):
        """Stateless: the line comes when the last request is over the budget and the request
        before it that called the Agent or Task tool (the hook's previous chance) was not."""
        self.mark()
        under, at, over = sized(BUDGET - 1, "m1"), sized(BUDGET, "m1"), sized(BUDGET + 1, "m1")
        now = sized(BUDGET + 9000, "m9")
        for before in (under, at, sized(9000, "m1", tool="Task")):  # crossing now
            self.transcript(before, RETURNED, now)
            self.assertIn(" is 209,000 tokens, ", self.line())
        self.transcript(over, RETURNED, now)  # already over at the previous return: silent
        self.assert_silent()
        self.transcript(sized(BUDGET + 5, "m1", tool="Task"), RETURNED, now)
        self.assert_silent()
        # Requests that call no subagent don't count: the hook never ran after them.
        tools = [sized(BUDGET + 100 * n, "b%d" % n, tool="Bash") for n in range(1, 4)]
        self.transcript(under, RETURNED, *tools, now)
        self.assertIn(" is 209,000 tokens, ", self.line())
        self.transcript(over, RETURNED, *tools, now)
        self.assert_silent()
        self.transcript(sized(9000, "b0", tool="Bash"), now)  # the previous Agent call: FLOOR's
        self.assertIn(" is 209,000 tokens, ", self.line())
        self.transcript(now)
        self.assertIn(" is 209,000 tokens, ", self.line())
        self.transcript(now, floor=False)  # no earlier Agent call: it is the floor, never over
        self.assert_silent()
        self.env["MANAGER_CONTEXT_BUDGET"] = str(BUDGET)  # no earlier Agent call at all: speaks
        self.transcript(sized(9000, "b0", tool="Bash"), now, floor=False)
        self.assertIn(" is 209,000 tokens, ", self.line())
        del self.env["MANAGER_CONTEXT_BUDGET"]
        # A compaction brings the context under the budget; the next crossing speaks again.
        compacted = {"type": "system", "subtype": "compact_boundary"}
        self.transcript(over, compacted, sized(40000, "m2"), RETURNED, now)
        self.assertIn(" is 209,000 tokens, ", self.line())
        # One request, several records (one per content block, the last complete): the request
        # before it is another message id, not an earlier block of the same one.
        blocks = [request("m9", 3, 200, 100, 7), request("m9", 3, BUDGET, 1000, 200)]
        self.transcript(under, RETURNED, *blocks)
        self.assertIn(" is 201,203 tokens, ", self.line())
        self.transcript(over, RETURNED, *blocks)
        self.assert_silent()
        partial = request("m1", 3, BUDGET, 1000, 200)  # m1's last record: over
        self.transcript(request("m1", 0, 10, 0, 0), partial, RETURNED, now)
        self.assert_silent()
        # The previous Agent call before the end that is read: as without one.
        filler = json.dumps({"type": "attachment", "text": "x" * 4000}) + "\n"
        self.transcript(over, filler * 300, now)
        self.assertIn(" is 209,000 tokens, ", self.line())

    @needs_sh
    def test_a_compaction_bounds_the_scan(self):
        """Only the requests after the last `compact_boundary` record count: an Agent call from
        before it, under or over the budget, is no earlier chance in this context."""
        self.mark()
        now = sized(BUDGET + 9000, "m9")
        compacted = {"type": "system", "subtype": "compact_boundary",
                     "timestamp": "2026-01-01T09:10:00.000Z"}
        for before in (sized(BUDGET + 1, "m1"), sized(9000, "m1")):
            self.transcript(before, RETURNED, compacted, FLOOR, now)
            self.assertIn(" is 209,000 tokens, ", self.line())
            self.transcript(before, RETURNED, compacted, FLOOR, sized(BUDGET + 1, "m2"),
                            RETURNED, now)
            self.assert_silent()  # over already at an Agent call after the compaction
            self.transcript(before, compacted, FLOOR, sized(9000, "m2", tool="Bash"), now)
            self.assertIn(" is 209,000 tokens, ", self.line())
        # Only the record itself bounds it: not the word in a tool result or a text field.
        quoted = dict(RETURNED, message={"role": "user", "content": [
            {"type": "tool_result",
             "content": '{"type": "system", "subtype": "compact_boundary"}'}]})
        self.transcript(sized(BUDGET + 1, "m1"), quoted, now)
        self.assert_silent()
        self.transcript(sized(BUDGET + 1, "m1"), compacted)  # no request since: silent
        self.assert_silent()

    @needs_sh
    def test_spawns_in_one_message_bring_the_line_once(self):
        """Several Agent calls in one request: one hook each; the line comes only at the hook of
        the request's first call, by the input's `tool_use_id`."""
        self.mark()
        def batch(key, tokens, ids, split):
            """One request's records: its calls in one record, or one record per call."""
            parts = [{"type": "tool_use", "id": i, "name": "Agent" if n else "Task"}
                     for n, i in enumerate(ids)]
            records = []
            for chunk in ([[p] for p in parts] if split else [parts]):
                record = sized(tokens, key)
                record["message"]["content"] = [{"type": "text", "text": "three phases"}] + chunk
                records.append(record)
            return records
        ids = ["toolu_a", "toolu_b", "toolu_c"]
        for split in (False, True):
            self.transcript(sized(9000, "m1"), RETURNED, *batch("m2", BUDGET + 1, ids, split))
            spoke = [i for i in ids if self.hook(tool_use_id=i)[1]]
            self.assertEqual(spoke, ["toolu_a"], split)
            # Ids that can't be placed: as before, the line comes.
            for call in (None, 7, "", "toolu_other"):
                self.assertIn(" is 200,001 tokens, ", self.line(tool_use_id=call))
            payload = {"session_id": SESSION, "transcript_path": self.path}
            self.assertIn(" is 200,001 tokens, ", self.line(raw=json.dumps(payload)))
        # A request whose calls carry no id: nothing to place, the line comes.
        record = sized(BUDGET + 1, "m2")
        record["message"]["content"] = [{"type": "tool_use", "name": "Agent"}]
        self.transcript(sized(9000, "m1"), record)
        self.assertIn(" is 200,001 tokens, ", self.line(tool_use_id="toolu_b"))
        # Another tool first in the message: the first Agent call is the one.
        record = sized(BUDGET + 1, "m2")
        record["message"]["content"] = [{"type": "tool_use", "id": "toolu_x", "name": "Bash"},
                                        {"type": "tool_use", "id": "toolu_b", "name": "Agent"},
                                        {"type": "tool_use", "id": "toolu_c", "name": "Agent"}]
        self.transcript(sized(9000, "m1"), record)
        self.assertIn(" is 200,001 tokens, ", self.line(tool_use_id="toolu_b"))
        self.assert_silent(tool_use_id="toolu_c")

    @needs_sh
    def test_the_notes_folder_is_no_marker(self):
        self.transcript(sized(BUDGET + 1))
        notes = NOTES.replace("~", self.home).replace("${CLAUDE_SESSION_ID}", SESSION)
        os.makedirs(os.path.dirname(notes))
        with open(notes, "w", encoding="utf-8") as fh:
            fh.write("Run R1: model strategy fixed\n")
        with open(os.path.join(os.path.dirname(notes), SESSION), "w", encoding="utf-8") as fh:
            fh.write("R1\n")
        self.assert_silent()
        os.makedirs(os.path.join(self.home, ".claude", "manager-runs", "active"))
        self.assert_silent()
        self.mark()
        self.assertIn(" is 200,001 tokens, ", self.line())

    @needs_sh
    def test_only_the_end_of_the_transcript_is_read(self):
        self.mark()
        filler = json.dumps({"type": "attachment", "text": "x" * 4000}) + "\n"
        self.transcript("not a record at all\n" * 150000, sized(BUDGET + 1), RETURNED)
        self.assertGreater(os.path.getsize(self.path), 2 << 20)
        self.assertIn(" is 200,001 tokens, ", self.line())
        self.transcript(sized(BUDGET + 1), filler * 300)  # the request: over 1 MiB before the end
        self.assertGreater(os.path.getsize(self.path), 1 << 20)
        self.assert_silent()
        self.transcript(sized(BUDGET + 1), filler * 200)
        self.assertIn(" is 200,001 tokens, ", self.line())

    @needs_sh
    def test_outside_a_manager_run_it_is_silent(self):
        self.transcript(sized(BUDGET + 1))
        self.assert_silent()  # no marker folder
        active = os.path.join(self.home, ".claude", "manager-runs", "active")
        os.makedirs(active)
        with open(os.path.join(self.home, ".claude", "manager-runs", "2026-01-01.md"), "w",
                  encoding="utf-8") as fh:
            fh.write("a run record is not a marker\n")
        self.assert_silent()  # no marker
        other = self.mark("another-session")
        self.assert_silent()  # another session's run
        self.transcript(sized(BUDGET + 1), path=other + ".jsonl")
        self.assertIn("/active/another-session and "
                      "~/.claude/manager-runs/notes/another-session.md.)",
                      self.line(session_id="another-session", transcript_path=other + ".jsonl"))
        path = self.mark()
        self.assertIn("/notes/%s.md.)" % SESSION, self.line())
        os.remove(path)  # the run has ended
        self.assert_silent()
        os.makedirs(path)  # a folder is not a marker
        self.assert_silent()

    def test_without_any_marker_python_is_not_started(self):
        """The common path, any session that is no manager run: `sh` and `cat` only."""
        tools = os.path.join(self.tmp, "bin")
        os.makedirs(tools)
        for name in ("sh", "cat"):
            found = shutil.which(name)
            if not found or not hasattr(os, "symlink"):
                self.skipTest("needs sh, cat and symlinks")
            portability.symlink(self, found, os.path.join(tools, name))
        started = os.path.join(self.tmp, "started")
        for name in ("python3", "python", "py"):  # `py -3`: the launcher's own option
            with open(os.path.join(tools, name), "w", encoding="utf-8") as fh:
                fh.write('#!/bin/sh\necho %s >> "%s"\n%sexec "%s" "$@"\n'
                         % (name, started, "shift\n" if name == "py" else "", sys.executable))
            os.chmod(os.path.join(tools, name), 0o755)
        self.env["PATH"] = tools
        self.transcript(sized(BUDGET + 1))
        self.assert_silent()
        os.makedirs(os.path.join(self.home, ".claude", "manager-runs", "active"))
        self.assert_silent()
        self.assertFalse(os.path.exists(started))
        self.mark()
        self.assertIn(" is 200,001 tokens, ", self.line())
        with open(started, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "python3\n")
        # It finds Python as the other hooks do: python3, python, py -3; none: silent.
        for gone, expected in (("python3", "python3\npython\n"),
                               ("python", "python3\npython\npy\n")):
            os.remove(os.path.join(tools, gone))
            self.assertIn(" is 200,001 tokens, ", self.line())
            with open(started, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), expected)
        os.remove(os.path.join(tools, "py"))
        self.assert_silent()

    @needs_sh
    def test_a_missing_transcript_is_silent(self):
        self.mark()
        self.assert_silent()  # the file does not exist
        self.transcript()  # an empty one
        self.assert_silent()
        self.transcript(RETURNED, "not json\n", {"type": "user", "message": {
            "id": "u1", "usage": {"input_tokens": 999999}}}, floor=False)  # one without a request
        self.assert_silent()
        self.transcript(sized(BUDGET + 1))
        self.assertNotEqual(self.hook()[1], "")
        for path in (None, 0, 1, True, ["a list"], "", os.path.dirname(self.path),
                     os.path.join(self.tmp, "nowhere", "s.jsonl"), self.path + "\0"):
            self.assert_silent(transcript_path=path)
        payload = {"session_id": SESSION, "hook_event_name": "PostToolUse"}
        self.assert_silent(raw=json.dumps(payload))  # no path in the input
        # A number is no path: Python would read the open file that has it.
        markers, fd = os.path.dirname(self.mark()), os.open(self.path, os.O_RDONLY)
        try:
            payload["transcript_path"] = self.path
            self.assertIn(" is 200,001 tokens, ", context_watch.line(payload, markers))
            payload["transcript_path"] = fd
            self.assertIsNone(context_watch.line(payload, markers))
        finally:
            os.close(fd)

    @needs_sh
    def test_the_budget_can_be_set(self):
        self.mark()
        self.transcript(sized(150001))
        self.assert_silent()
        for value in ("150000", " 150000 ", "150_000"):
            self.env["MANAGER_CONTEXT_BUDGET"] = value
            self.assertIn(" is 150,001 tokens, over the manager run's budget of 150,000: ",
                          self.line())
        self.env["MANAGER_CONTEXT_BUDGET"] = "150001"
        self.assert_silent()
        self.transcript(sized(250000))
        self.env["MANAGER_CONTEXT_BUDGET"] = "400000"
        self.assert_silent()
        for value in ("", "0", "-5", "abc", "1.5", "2e5", "200k"):  # not a budget: the default
            self.env["MANAGER_CONTEXT_BUDGET"] = value
            self.assertIn(" is 250,000 tokens, over the manager run's budget of 200,000 "
                          "(floor 100,000 + 100,000): ", self.line(), value)
            self.transcript(sized(BUDGET))
            self.assert_silent()
            self.transcript(sized(250000))

    @needs_sh
    def test_the_budget_is_the_floor_plus_growth(self):
        """The budget: the input tokens of the first request after the last `compact_boundary`
        record (none: from the start) that called the Agent or Task tool + GROWTH_RUN; its output
        tokens don't count."""
        self.mark()
        first = floor(60000)
        self.transcript(first, sized(160000, "m1"), floor=False)
        self.assert_silent()
        self.transcript(first, sized(9000, "b1", tool="Bash"), sized(160001, "m1"), floor=False)
        self.assertIn(" is 160,001 tokens, over the manager run's budget of 160,000 "
                      "(floor 60,000 + 100,000): ", self.line())
        # Once per crossing, as with any budget.
        self.transcript(first, sized(160001, "m1"), RETURNED, sized(170000, "m2"), floor=False)
        self.assert_silent()
        self.transcript(first, sized(150000, "m1"), RETURNED, sized(170000, "m2"), floor=False)
        self.assertIn(" is 170,000 tokens, ", self.line())

    @needs_sh
    def test_the_floor_after_a_compaction(self):
        """After a compaction the floor is its first dispatch; only the last boundary counts, and
        only the record itself, wherever it stands in the file."""
        self.mark()
        compacted = {"type": "system", "subtype": "compact_boundary"}
        before = (floor(60000), sized(300000, "m1"), RETURNED, compacted)
        self.transcript(*before, floor(120000, "f2"), sized(200000, "m3"), floor=False)
        self.assert_silent()  # over the floor before the compaction + 100,000: no matter
        self.transcript(*before, floor(120000, "f2"), sized(220001, "m3"), floor=False)
        self.assertIn(" is 220,001 tokens, over the manager run's budget of 220,000 "
                      "(floor 120,000 + 100,000): ", self.line())
        self.transcript(*before, floor(120000, "f2"), compacted, floor(80000, "f3"),
                        sized(180001, "m4"), floor=False)
        self.assertIn(" budget of 180,000 (floor 80,000 + 100,000): ", self.line())
        quoted = dict(RETURNED, message={"role": "user", "content": [
            {"type": "tool_result",
             "content": '{"type": "system", "subtype": "compact_boundary"}'}]})
        self.transcript(floor(60000), quoted, floor(120000, "f2"), sized(160001, "m3"),
                        floor=False)
        self.assertIn(" budget of 160,000 (floor 60,000 + 100,000): ", self.line())
        # The boundary and the floor far before the end that `back` reads: the whole file counts.
        filler = json.dumps({"type": "attachment", "text": "x" * 4000}) + "\n"
        self.transcript(*before, floor(120000, "f2"), filler * 300, sized(220001, "m3"),
                        floor=False)
        self.assertGreater(os.path.getsize(self.path), 1 << 20)
        self.assertIn(" budget of 220,000 (floor 120,000 + 100,000): ", self.line())

    @needs_sh
    def test_the_floor_is_the_first_dispatch(self):
        """The floor: the first Agent or Task request after the boundary, not the re-reads
        before it, however large; `--start`'s first request stays the transcript's first."""
        self.mark()
        rereads = (floor(60000, "r1", tool="Bash"), floor(95000, "r2", tool="Read"))
        for tool in ("Agent", "Task"):
            self.transcript(*rereads, floor(110000, "f1", tool=tool), sized(210000, "m1"),
                            floor=False)
            self.assertEqual(context_watch.head(self.path, compaction=True)[1], 110000)
            self.assertEqual(context_watch.head(self.path)[1], 60000)
            self.assert_silent()  # under the dispatch + 100,000, over every re-read's
            self.transcript(*rereads, floor(110000, "f1", tool=tool), sized(210001, "m1"),
                            floor=False)
            self.assertIn(" is 210,001 tokens, over the manager run's budget of 210,000 "
                          "(floor 110,000 + 100,000): ", self.line())
        # Larger re-reads before the dispatch: still the dispatch.
        self.transcript(floor(150000, "r1", tool="Bash"), floor(90000, "f1"),
                        sized(190001, "m1"), floor=False)
        self.assertIn(" (floor 90,000 + 100,000): ", self.line())
        # No dispatch after the boundary (or at all): no floor, silent.
        compacted = {"type": "system", "subtype": "compact_boundary"}
        markers = os.path.dirname(self.mark())
        payload = {"session_id": SESSION, "transcript_path": self.path}
        for records in ((floor(60000), sized(300000, "m1"), RETURNED, compacted,
                         floor(70000, "r1", tool="Bash"), sized(400000, "b1", tool="Bash")),
                        (floor(60000, "r1", tool="Bash"), sized(400000, "b1", tool="Bash"))):
            self.transcript(*records, floor=False)
            self.assertIsNone(context_watch.head(self.path, compaction=True))
            self.assertIsNone(context_watch.line(payload, markers))
        # Compaction, re-reads, then a dispatch: the new floor.
        self.transcript(floor(60000), sized(300000, "m1"), RETURNED, compacted,
                        floor(70000, "r1", tool="Bash"), floor(130000, "r2", tool="Read"),
                        floor(100000, "f2", tool="Task"), RETURNED, sized(200001, "m2"),
                        floor=False)
        self.assertEqual(context_watch.head(self.path, compaction=True)[1], 100000)
        self.assertIn(" is 200,001 tokens, over the manager run's budget of 200,000 "
                      "(floor 100,000 + 100,000): ", self.line())

    @needs_sh
    def test_the_set_budget_wins(self):
        """`MANAGER_CONTEXT_BUDGET` is an absolute budget: the floor plays no part."""
        self.mark()
        self.transcript(floor(60000), sized(170000, "m1"), floor=False)
        self.assertIn(" budget of 160,000 (floor 60,000 + 100,000): ", self.line())
        self.env["MANAGER_CONTEXT_BUDGET"] = "300000"
        self.assert_silent()
        self.env["MANAGER_CONTEXT_BUDGET"] = "150000"
        text = self.line()
        self.assertIn(" is 170,000 tokens, over the manager run's budget of 150,000: at ", text)
        self.assertNotIn("floor", text)
        self.transcript(sized(170000, "m1"), floor=False)  # its own floor: never over without
        self.assertIn(" budget of 150,000: ", self.line())
        del self.env["MANAGER_CONTEXT_BUDGET"]
        self.assert_silent()

    def test_an_odd_transcript_has_no_floor(self):
        """No floor to read → silent, as for any error; odd lines before it are skipped."""
        markers = os.path.dirname(self.mark())
        payload = {"session_id": SESSION, "transcript_path": self.path}
        odd = ("[1]\n", '"usage"\n', "not json\n", b"\xff\xfe usage\n".decode("latin-1"),
               '{"type": "assistant", "message": {"usage": 7}}\n',
               '{"type": "system", "subtype": "compact_boundary", "usage": []}\n')
        self.transcript(*odd, floor(60000), sized(160001, "m1"), floor=False)
        self.assertEqual(context_watch.head(self.path, compaction=True)[1], 60000)
        self.assertIn(" budget of 160,000 (floor 60,000 + 100,000): ",
                      context_watch.line(payload, markers))
        for path in (os.path.dirname(self.path), os.path.join(self.tmp, "nowhere.jsonl")):
            self.assertIsNone(context_watch.head(path, compaction=True))
        with mock.patch.object(context_watch, "head", return_value=None):
            self.assertIsNone(context_watch.line(payload, markers))
        with mock.patch.object(context_watch, "head", side_effect=MemoryError):
            self.assertRaises(MemoryError, context_watch.line, payload, markers)
            with mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(
                    json.dumps(payload).encode()))), \
                    mock.patch.object(sys, "stdout", io.StringIO()) as out:
                self.assertEqual(context_watch.main([markers]), 0)
                self.assertEqual(out.getvalue(), "")

    @needs_sh
    def test_a_subagents_own_tool_call_is_silent(self):
        self.mark()
        self.transcript(sized(BUDGET + 1))
        self.assert_silent(agent_id="a1b2c3", agent_type="manager-plugin:implementer")
        # Only the input's own field counts: not one inside the tool's input or response.
        for fields in ({"agent_id": None}, {"agent_id": ""},
                       {"tool_response": {"agent_id": "a1b2c3", "session_id": "another-session"}},
                       {"tool_input": {"prompt": 'keep "agent_id": "x", "session_id": "y"'}}):
            self.assertIn(" is 200,001 tokens, ", self.line(**fields))

    @needs_sh
    def test_errors_fail_open(self):
        self.mark()
        self.mark("x")
        self.transcript(sized(BUDGET + 1))
        self.assertNotEqual(self.hook()[1], "")
        for raw in ("not json", "", "[]", "{", "null", '"text"', '{"session_id": 7}',
                    '{"session_id": null}', '{"session_id": ""}', '{"session_id": "../active/x"}',
                    '{"session_id": "a b"}', '{"session_id": "x/../x"}', '{"session_id": "*"}',
                    b'\xff\xfe {"session_id": "\xff"}'):
            self.assertEqual(self.hook(raw=raw), (0, "", ""), raw)
        for session in (7, None, "", "../active/x", "x/../x", "*", ["x"], "no-run-here"):
            self.assert_silent(session_id=session)
        self.assert_silent(env={k: v for k, v in self.env.items() if k != "HOME"})
        self.assert_silent(env=dict(self.env, HOME=""))
        self.assert_silent(env=dict(self.env, HOME=os.path.join(self.tmp, "nowhere")))
        # Python finds usage.py beside the script, whatever the environment says.
        with open(os.path.join(self.tmp, "usage.py"), "w", encoding="utf-8") as fh:
            fh.write("raise SystemExit('not this one')\n")
        self.assertNotEqual(self.hook(env=dict(self.env, PYTHONPATH=self.tmp,
                                               PYTHONSAFEPATH="1"))[1], "")

    @needs_sh
    def test_nothing_is_written(self):
        self.mark()
        self.transcript(sized(BUDGET + 1))
        other = os.path.join(self.tmp, "small.jsonl")
        self.transcript(sized(9000), path=other)
        before = snapshot(self.tmp), sorted(os.listdir(HERE)), sorted(os.listdir(SCRIPTS))
        del self.env["PYTHONDONTWRITEBYTECODE"]  # the hook's own: no bytecode beside the scripts
        if not os.path.exists(os.path.join(SCRIPTS, "__pycache__")):
            self.addCleanup(shutil.rmtree, os.path.join(SCRIPTS, "__pycache__"), True)
        self.assertNotEqual(self.hook()[1], "")
        self.assert_silent(transcript_path=other)
        self.assert_silent(session_id="no-run-here")
        self.assert_silent(raw="not json")
        self.assert_silent(agent_id="a1")
        self.assertEqual((snapshot(self.tmp), sorted(os.listdir(HERE)),
                          sorted(os.listdir(SCRIPTS))), before)
        self.assertEqual(os.listdir(self.repo), [".git"])

    def test_hook_entry(self):
        with open(os.path.join(HERE, "hooks.json"), encoding="utf-8") as fh:
            entries = json.load(fh)["hooks"]["PostToolUse"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["matcher"], "Agent|Task")
        self.assertEqual(len(entries[0]["hooks"]), 1)
        entry = entries[0]["hooks"][0]
        self.assertEqual(entry["type"], "command")
        self.assertEqual(entry["command"],
                         'sh "${CLAUDE_PLUGIN_ROOT}/hooks/manager-context-watch.sh"')
        self.assertEqual(entry.get("onFailure"), "continue")
        self.assertLessEqual(entry["timeout"], 10)
        self.assertTrue(os.access(HOOK, os.X_OK))

    def test_the_hook_reads_the_marker_the_skill_writes(self):
        with open(os.path.join(MANAGER, "references", "establish-state.md"),
                  encoding="utf-8") as fh:
            self.assertIn("`%s`" % MARKER, fh.read())
        self.assertEqual(MARKER, "~/.claude/manager-runs/active/${CLAUDE_SESSION_ID}")
        with open(HOOK, encoding="utf-8") as fh:
            hook = fh.read()
        self.assertIn('runs="$HOME/.claude/manager-runs/active"\n', hook)
        self.assertIn("+ 100,000 tokens (GROWTH_RUN)", " ".join(hook.replace("\n#", "").split()))
        self.assertIn("MANAGER_CONTEXT_BUDGET", hook)
        with open(os.path.join(SCRIPTS, "context_watch.py"), encoding="utf-8") as fh:
            script = fh.read()
        self.assertEqual(context_watch.GROWTH_RUN, 100000)
        self.assertIn("\nGROWTH_RUN = 100000  #", script)
        self.assertIn("The budget is relative (plugin 0.9.50): the floor + GROWTH_RUN (100,000 "
                      "tokens).", " ".join(script.split()))
        self.assertIn("`MANAGER_CONTEXT_BUDGET` (a whole number above 0) sets an absolute budget "
                      "instead, which wins", " ".join(script.split()))


def stamped(key, prompt, at, tool="Bash"):
    """A request of `prompt` input tokens (most read from the cache), stamped at second `at`."""
    record = request(key, 2, prompt - 502, 500, 40, tool=tool)
    record["timestamp"] = "2026-01-01T09:%02d:%02d.000Z" % divmod(at, 60)
    return record


class StartContextTest(unittest.TestCase):
    """`context_watch.py --start SESSION_ID`: the session's first request's input tokens, its
    latest one's and the growth, over or under GROWTH; nothing when it can't tell."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.config = os.path.join(self.tmp, "config")
        self.folder = os.path.join(self.config, "projects", "-work")
        os.makedirs(self.folder)
        self.env = dict(ENV, CLAUDE_CONFIG_DIR=self.config)

    def transcript(self, *records, folder=None, name=SESSION):
        with open(os.path.join(folder or self.folder, name + ".jsonl"), "w", encoding="utf-8",
                  newline="\n") as fh:
            for record in records:
                fh.write(record if isinstance(record, str) else json.dumps(record) + "\n")

    def start(self, session=SESSION):
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "context_watch.py"),
                            "--start", session], capture_output=True, text=True, env=self.env)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout

    def test_first_latest_growth_above_the_threshold(self):
        self.assertEqual(context_watch.GROWTH, 40000)
        self.transcript("not json\n", RETURNED, stamped("m1", 85000, 1), stamped("m1", 85000, 2),
                        stamped("m2", 100000, 3), RETURNED, stamped("m3", 146437, 4))
        self.assertEqual(self.start(), "start context | first 85000 | latest 146437 | "
                                       "growth 61437 | over 40000\n")

    def test_at_or_below_the_threshold(self):
        self.transcript(stamped("m1", 85000, 1), stamped("m2", 125000, 2))
        self.assertEqual(self.start(), "start context | first 85000 | latest 125000 | "
                                       "growth 40000 | under 40000\n")
        self.transcript(stamped("m1", 85000, 1))
        self.assertEqual(self.start(), "start context | first 85000 | latest 85000 | "
                                       "growth 0 | under 40000\n")

    def test_a_session_in_two_project_folders(self):
        moved = os.path.join(self.config, "projects", "-other")
        os.makedirs(moved)
        self.transcript(stamped("m3", 90000, 30), stamped("m4", 200000, 40), folder=moved)
        self.transcript(stamped("m1", 80000, 10), stamped("m2", 95000, 20))
        self.assertEqual(self.start(), "start context | first 80000 | latest 200000 | "
                                       "growth 120000 | over 40000\n")

    def test_missing_or_empty_is_silent(self):
        self.assertEqual(self.start(), "")  # no transcript
        self.transcript(RETURNED, "not json\n")  # no request
        self.assertEqual(self.start(), "")
        for session in ("../x", "a/b", "*", ""):
            self.assertEqual(self.start(session), "", session)
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "context_watch.py"),
                            "--start"], capture_output=True, text=True, env=self.env)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_nothing_is_written(self):
        self.transcript(stamped("m1", 85000, 1), stamped("m2", 185000, 2))
        before = snapshot(self.tmp)
        self.assertIn(" | over 40000", self.start())
        self.assertEqual(snapshot(self.tmp), before)

    def test_the_manager_runs_it_at_run_start(self):
        with open(os.path.join(MANAGER, "references", "establish-state.md"),
                  encoding="utf-8") as fh:
            text = " ".join(fh.read().split())
        self.assertIn('scripts/context_watch.py" --start ', text)
        self.assertIn("40,000", text)


if __name__ == "__main__":
    unittest.main()
