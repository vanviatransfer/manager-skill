"""Tests for usage.py, on a synthetic session written into a temporary Claude config folder:
python3 -m unittest discover -s <this folder>"""
import contextlib
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))  # portability.py, in the plugin folder
import portability  # noqa: E402
import usage  # noqa: E402

SCRIPT = os.path.join(HERE, "usage.py")
SESSION = "0f3c9a1e-5b7d-4c2a-9e1f-0123456789ab"
UNKNOWN = " | unknown" * 14
QUIET = " | 0" * 8  # a `waits` line with nothing to count

# What the fixture below adds up to, by hand.
ORCHESTRATOR = "usage | orchestrator | main | model-c | 4 | 10 | 47000 | 400 | 35500 | 650 | " \
               "21352 | 1 | 1 | 5020 | 0 | 0 | 0"
REVIEWER = "usage | b2 | manager-plugin:reviewer | model-b | 2 | 5 | 7000 | 7500 | 0 | 1100 | " \
           "8402 | 0 | 0 | 92 | 0 | 0 | 0"
IMPLEMENTER = "usage | a1 | manager-plugin:implementer | model-a | 7 | 17 | 29250 | 24600 | 0 | " \
              "5680 | 3092 | 1 | 1 | 900 | 0 | 0 | 1"
UNTIMED = "usage | c3 | unknown | model-a | 1 | 5 | 0 | 800 | 0 | 20 | 825 | unknown | unknown | " \
          "unknown | 0 | 0 | 0"


# The bounded lines (`--since`) of the same fixture, from the fixture's second 400 and 1700.
RUN = "usage | orchestrator | main | model-c | 3 | 6 | 47000 | 400 | 15500 | 350 | 21352 | 0 | " \
      "1 | 4620 | 0 | 0 | 0"
ROUND = "usage | a1 | manager-plugin:implementer | model-a | 4 | 10 | 10950 | 15100 | 0 | 5130 | " \
        "3092 | 0 | 0 | 200 | 0 | 0 | 1"
NOTHING = " | unknown | 0 | 0 | 0 | 0 | 0 | 0 | unknown | unknown | unknown | unknown | 0 | 0 | 0"


def stamp(seconds):
    moment = datetime.datetime(2026, 1, 1, 9, 0, 0) + datetime.timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def epoch(seconds):
    """The time `stamp(seconds)` names, as a file's modification time has it."""
    zero = datetime.datetime(2026, 1, 1, 9, 0, 0, tzinfo=datetime.timezone.utc)
    return zero.timestamp() + seconds


def other(at, kind="user", **fields):
    """A record that is not a request: a prompt, a system line."""
    record = dict({"type": kind, "message": {"role": "user", "content": "text"}}, **fields)
    if at is not None:
        record["timestamp"] = stamp(at)
    return [record]


def result(at, **fields):
    """A tool result: a `user` record too, but no prompt."""
    return other(at, message={"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": "text"}]}, **fields)


def request(at, key, fresh, cached, written, output, hour=0, blocks=1, model="model-a",
            split=True):
    """One request as a transcript holds it: a record per content block, each with the request's
    message id and usage (here the earlier ones with the output still at 1) and stamped when the
    block ends (here the first at `at`): later than the prompt or tool result that started it."""
    records = []
    for block in range(blocks):
        use = {"input_tokens": fresh, "cache_read_input_tokens": cached,
               "cache_creation_input_tokens": written, "service_tier": "standard",
               "output_tokens": output if block == blocks - 1 else 1,
               "server_tool_use": {"web_search_requests": 0}, "iterations": [{}]}
        if split:
            use["cache_creation"] = {"ephemeral_5m_input_tokens": written - hour,
                                     "ephemeral_1h_input_tokens": hour}
        record = {"type": "assistant", "requestId": "req-" + key, "isSidechain": True,
                  "message": {"id": key, "model": model, "role": "assistant", "usage": use,
                              "content": [{"type": "text", "text": "text"}]}}
        if at is not None:
            record["timestamp"] = stamp(at + block)
        records.append(record)
    return records


def lines(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = usage.main(list(args))
    assert code == 0, code
    return out.getvalue().splitlines()


def tree(root):
    found = {}
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            found[path] = (os.path.getsize(path), os.stat(path).st_mtime_ns)
    return found


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.config = os.path.join(self.tmp, "config [1] folder")
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.config})
        patch.start()
        self.addCleanup(patch.stop)
        # The session began in one working folder and went on in another (which sorts first).
        self.old = os.path.join(self.config, "projects", "-work-old")
        self.new = os.path.join(self.config, "projects", "-work-new")
        waited = request(410, "o2", 2, 20000, 600, 100, hour=500)
        self.write(self.old, SESSION + ".jsonl", (
            other(0),
            request(10, "o1", 4, 0, 20000, 300, hour=20000, blocks=3),
            result(400),  # a subagent returns 388 s after o1: the 1-hour cache is still there
            waited))
        self.write(self.new, SESSION + ".jsonl", (
            waited,  # the same request, in both files
            other(5000),  # the owner answers after 4,590 s: only a shared prefix is still cached
            request(5010, "o3", 2, 6000, 15000, 200, hour=15000),
            request(5020, "o4", 2, 21000, 300, 50, split=False, model="model-c")))
        self.write(self.new, "another-session.jsonl", (request(20, "x1", 9, 9, 9, 9),))
        self.agent(self.old, "b2", "manager-plugin:reviewer", (
            other(500),
            request(510, "r1", 3, 0, 7000, 200, model="model-b"),
            result(520),  # a tool result 10 s after r1: r2 is sent at once
            # ... and thinks for 70 s before its first block ends: its own time, not a resume
            request(590, "r2", 2, 7000, 500, 900, blocks=3, model="model-b")))
        self.agent(self.new, "a1", "manager-plugin:implementer", (
            other(1000),
            request(1005, "m1", 3, 0, 9000, 100, blocks=2),
            result(1020),  # 14 s after m1: not a resume
            request(1025, "m2", 2, 9000, 300, 50),
            other(1220),  # a message 195 s after m2, and m3 reads the context: warm
            request(1225, "m3", 2, 9300, 200, 400),
            other(1700),  # a message 475 s after m3, and m4 writes it again: cold
            request(1705, "m4", 4, 0, 9950, 60, blocks=2),
            request(1710, "m5", 2, 9950, 100, 5000),
            other(1800, kind="system", subtype="compact_boundary"),
            other(1801, isCompactSummary=True),  # 91 s after m5, but a compaction: not counted
            request(1805, "m6", 2, 1000, 2000, 30),
            request(1825, "m7", 2, 0, 3050, 40),  # nothing read, but nothing new started it
            request(1830, "e1", 0, 0, 0, 0, model="<synthetic>"),  # an error message
            other(1900)),
            junk=("not json\n", "\n", "[1, 2]\n", '"text"\n', '{"type": "assistant"\n',
                  '{"type": "assistant", "message": "text"}\n',
                  '{"type": "assistant", "message": {"usage": {"output_tokens": 7}}}\n',
                  '{"type": "assistant", "message": {"id": "u1", "usage": "n/a"}}\n',
                  '{"type": "user", "message": {"id": "u2", "usage": {"output_tokens": 7}}}\n'))
        self.agent(self.new, "c3", None, (other(None), request(None, "n1", 5, 0, 800, 20,
                                                               split=False)))
        self.write(os.path.join(self.new, SESSION, "subagents"), "agent-a1.prefix.json", ())
        self.write(os.path.join(self.new, SESSION, "subagents"), "notes-agent-zz.jsonl",
                   (request(30, "z1", 9, 9, 9, 9),))

    def write(self, folder, name, groups, junk=()):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as fh:
            for group in groups:
                for record in group:
                    fh.write(json.dumps(record) + "\n")
            fh.writelines(junk)
        return os.path.join(folder, name)

    def agent(self, project, name, kind, groups, junk=()):
        folder = os.path.join(project, SESSION, "subagents")
        path = self.write(folder, "agent-%s.jsonl" % name, groups, junk)
        if kind:
            with open(os.path.join(folder, "agent-%s.meta.json" % name), "w",
                      encoding="utf-8") as fh:
                json.dump({"agentType": kind, "description": "words that are never printed"}, fh)
        return path


class UsageTest(Fixture):
    def test_the_session_orchestrator_first_then_its_subagents_oldest_first(self):
        self.assertEqual(lines(SESSION), [ORCHESTRATOR, REVIEWER, IMPLEMENTER, UNTIMED])

    def test_named_agents_only_in_the_order_named(self):
        self.assertEqual(lines(SESSION, "a1"), [IMPLEMENTER])
        self.assertEqual(lines(SESSION, "orchestrator"), [ORCHESTRATOR])
        self.assertEqual(lines(SESSION, "c3", "orchestrator", "b2", "c3"),
                         [UNTIMED, ORCHESTRATOR, REVIEWER])

    def test_every_line_has_the_documented_fields(self):
        for line in lines(SESSION) + lines("no-such-session", "a1"):
            self.assertEqual(len(line.split(" | ")), 1 + len(usage.COLUMNS), line)
        row = "usage | " + " | ".join(usage.COLUMNS)
        self.assertIn(row, " ".join(usage.__doc__.split()))
        with open(os.path.join(HERE, "..", "references", "run-record.md"), encoding="utf-8") as fh:
            record = fh.read()
        self.assertIn("\n%s\n" % row, record)  # the run record's column line
        record_text = " ".join(record.split())
        self.assertIn('`<python> "${CLAUDE_SKILL_DIR}/scripts/usage.py" <session id> '
                      '<agent>[=<model>]... >> <file>`', record_text)
        self.assertIn("ending `!=<model>` when a request ran on another", record_text)
        self.assertIn("`orchestrator --since <the **Run marker** file>`", record_text)
        doc = " ".join(usage.__doc__.split()).split(row)[1]  # 0.9.63: it defines each column
        for column in usage.COLUMNS:
            self.assertIn(column, doc, column)
        usage_lines = record.split("\n## Usage lines\n")[1]  # what a figure means, kept here
        for column in usage.COLUMNS[2:]:
            if column not in ("requests", "context at return"):
                self.assertIn("`%s`" % column, usage_lines, column)
        self.assertIn("`scripts/usage.py`'s\ndocstring defines each", usage_lines)
        self.assertIn("`context at return` (the figure `subagent_tokens` reports) is an agent's "
                      "context size at its last request, not cumulative usage.", record_text)

    def test_what_is_missing_is_unknown(self):
        self.assertEqual(lines("no-such-session"), ["usage | orchestrator | main" + UNKNOWN])
        self.assertEqual(lines("no-such-session", "a1"), ["usage | a1 | unknown" + UNKNOWN])
        self.assertEqual(lines(SESSION, "zz"), ["usage | zz | unknown" + UNKNOWN])
        self.agent(self.new, "d4", "manager-plugin:worker", ())
        os.remove(os.path.join(self.new, SESSION, "subagents", "agent-d4.jsonl"))
        self.assertEqual(lines(SESSION, "d4"), ["usage | d4 | manager-plugin:worker" + UNKNOWN])
        for project in (self.old, self.new):  # without the main conversation's files
            os.remove(os.path.join(project, SESSION + ".jsonl"))
        self.assertEqual(lines(SESSION), ["usage | orchestrator | main" + UNKNOWN, REVIEWER,
                                          IMPLEMENTER, UNTIMED])
        shutil.rmtree(self.config)
        self.assertEqual(lines(SESSION), ["usage | orchestrator | main" + UNKNOWN])

    def test_a_name_is_never_a_path_or_a_pattern(self):
        os.mkdir(os.path.join(self.new, SESSION, "subagents", "agent-x"))
        self.assertEqual(lines(SESSION, "x/../agent-a1", "a*", "a1.meta", ""),
                         ["usage | x_.._agent-a1 | unknown" + UNKNOWN,
                          "usage | a_ | unknown" + UNKNOWN, "usage | a1.meta | unknown" + UNKNOWN,
                          "usage | unknown | unknown" + UNKNOWN])
        for session in ("*", SESSION[:8] + "*", "../-work-new/" + SESSION, SESSION + ".jsonl",
                        "[0-9a-f-]*", ""):
            self.assertEqual(lines(session, "orchestrator", "a1"),
                             ["usage | orchestrator | main" + UNKNOWN,
                              "usage | a1 | unknown" + UNKNOWN], session)

    def test_a_transcript_that_cannot_be_understood_counts_nothing(self):
        bad = {"input_tokens": "9", "cache_read_input_tokens": -5, "output_tokens": True,
               "cache_creation_input_tokens": 2.5, "cache_creation": "text"}
        path = self.write(os.path.join(self.new, SESSION, "subagents"), "agent-e5.jsonl", (), junk=(
            "{}\n", "null\n",
            json.dumps({"type": "assistant", "timestamp": 7, "message": {
                "id": "b1", "model": ["a list"], "usage": bad}}) + "\n",
            json.dumps({"type": "assistant", "timestamp": "yesterday", "message": {
                "id": "b2", "model": "model | a\nb", "usage": {"cache_creation": {
                    "ephemeral_1h_input_tokens": 50}}}}) + "\n"))
        with open(path, "ab") as fh:
            fh.write(b"\xff\xfe not utf-8 \x00\n")
        self.assertEqual(lines(SESSION, "e5"), [
            "usage | e5 | unknown | model_a_b | 2 | 0 | 0 | 0 | 0 | 0 | 0 | unknown | unknown | "
            "unknown | 0 | 0 | 0"])
        self.agent(self.new, "f6", ["not a type"], ())
        self.assertEqual(lines(SESSION, "f6"), [
            "usage | f6 | unknown | unknown | 0 | 0 | 0 | 0 | 0 | 0 | unknown | unknown | unknown"
            " | unknown | 0 | 0 | 0"])

    def test_the_default_config_folder_is_dot_claude_at_home(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        os.rename(self.config, os.path.join(home, ".claude"))
        self.assertEqual(lines(SESSION, "b2"), ["usage | b2 | unknown" + UNKNOWN])
        with mock.patch.dict(os.environ, {"HOME": home, "USERPROFILE": home,
                                          "CLAUDE_CONFIG_DIR": ""}):
            self.assertEqual(lines(SESSION, "b2"), [REVIEWER])
            del os.environ["CLAUDE_CONFIG_DIR"]
            self.assertEqual(lines(SESSION, "b2"), [REVIEWER])

    def test_the_command_prints_the_lines_and_writes_nothing(self):
        before = tree(self.tmp), sorted(os.listdir(HERE))
        env = dict(os.environ, CLAUDE_CONFIG_DIR=self.config)
        for args, expected in (([SESSION], [ORCHESTRATOR, REVIEWER, IMPLEMENTER, UNTIMED]),
                               ([SESSION, "a1", "zz"], [IMPLEMENTER,
                                                        "usage | zz | unknown" + UNKNOWN]),
                               (["no-such-session"], ["usage | orchestrator | main" + UNKNOWN])):
            p = subprocess.run([sys.executable, "-I", "-B", SCRIPT] + args, capture_output=True,
                               env=env, cwd=self.tmp)
            self.assertEqual((p.returncode, p.stderr.decode()), (0, ""), args)
            self.assertEqual(p.stdout.decode("ascii").splitlines(), expected)
        p = subprocess.run([sys.executable, "-I", "-B", SCRIPT], capture_output=True, env=env,
                           cwd=self.tmp)
        self.assertEqual((p.returncode, p.stdout), (2, b""))
        self.assertEqual((tree(self.tmp), sorted(os.listdir(HERE))), before)


class SinceTest(Fixture):
    """`--since WHEN`: only the records stamped at or after a file's modification time (the run
    marker's: the run, not the whole session) or an ISO 8601 time."""

    def marker(self, seconds, name="marker"):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("R2026-01-01-0906\n")
        os.utime(path, (epoch(seconds), epoch(seconds)))
        return path

    def test_the_orchestrator_line_counts_the_run_from_its_marker(self):
        marker = self.marker(400)
        self.assertEqual(lines(SESSION, "orchestrator", "--since", marker), [RUN])
        self.assertEqual(lines(SESSION, "orchestrator"), [ORCHESTRATOR])  # the whole session
        # A request counts whole with one record at or after the bound: o1's last, at second 12.
        for seconds, expected in ((12, ORCHESTRATOR.replace("5020", "5008")), (13, RUN)):
            self.assertEqual(lines(SESSION, "orchestrator", "--since", self.marker(seconds)),
                             [expected], seconds)

    def test_a_time_bounds_as_a_file_does(self):
        for text in (stamp(400), "2026-01-01T09:06:40+00:00", "2026-01-01T11:06:40.000+02:00"):
            self.assertEqual(lines(SESSION, "orchestrator", "--since", text), [RUN], text)
        local = datetime.datetime.fromtimestamp(epoch(400)).isoformat()  # no zone: local time
        self.assertEqual(lines(SESSION, "orchestrator", "--since", local), [RUN])
        self.assertEqual(usage.moment(stamp(400)), epoch(400))
        self.assertEqual(usage.moment(self.marker(400)), epoch(400))

    def test_the_option_stands_anywhere_and_bounds_every_line(self):
        marker = self.marker(1700)
        for args in ((SESSION, "a1", "--since", marker), (SESSION, "--since", marker, "a1"),
                     ("--since", marker, SESSION, "a1"), ("--since=" + marker, SESSION, "a1")):
            self.assertEqual(lines(*args), [ROUND], args)
        self.assertEqual(lines(SESSION, "--since", marker), [
            "usage | orchestrator | main | model-c | 2 | 4 | 27000 | 300 | 15000 | 250 | 21352 | "
            "0 | 0 | 20 | 0 | 0 | 0", ROUND, "usage | b2 | manager-plugin:reviewer" + NOTHING,
            "usage | c3 | unknown" + NOTHING])

    def test_a_record_without_a_time_is_not_counted(self):
        self.assertEqual(lines(SESSION, "c3"), [UNTIMED])
        self.assertEqual(lines(SESSION, "c3", "--since", stamp(0)), ["usage | c3 | unknown"
                                                                    + NOTHING])
        self.assertEqual(lines(SESSION, "orchestrator", "--since", stamp(9000)),
                         ["usage | orchestrator | main" + NOTHING])
        self.assertEqual(lines(SESSION, "zz", "--since", stamp(0)),
                         ["usage | zz | unknown" + UNKNOWN])

    def test_the_first_request_counted_is_no_resume(self):
        path = self.write(self.tmp, "one.jsonl", (
            other(0), request(5, "p1", 0, 0, 10000, 10),
            other(600), request(605, "p2", 0, 0, 10010, 10),
            other(1200), request(1205, "p3", 0, 10010, 10, 10)))
        for since, expected in ((None, (3, 1, 1, 1205)), (epoch(600), (2, 1, 0, 605)),
                                (epoch(601), (2, 1, 0, 600)), (epoch(1205), (1, 0, 0, 0))):
            totals = usage.read([path], since)
            self.assertEqual(tuple(totals[key] for key in ("requests", "warm", "cold", "seconds")),
                             expected, since)

    def test_a_bound_that_cannot_be_read_prints_no_line(self):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=self.config)
        for value in (os.path.join(self.tmp, "no-marker"), "yesterday", ""):
            p = subprocess.run([sys.executable, "-I", "-B", SCRIPT, SESSION, "orchestrator",
                                "--since", value], capture_output=True, env=env, cwd=self.tmp)
            self.assertEqual((p.returncode, p.stdout), (2, b""), value)
            self.assertIn("neither a file nor an ISO 8601 time", p.stderr.decode())
        p = subprocess.run([sys.executable, "-I", "-B", SCRIPT, SESSION, "orchestrator",
                            "--since", self.marker(400)], capture_output=True, env=env,
                           cwd=self.tmp)
        self.assertEqual((p.returncode, p.stdout.decode().splitlines(), p.stderr), (0, [RUN], b""))


class LastRequestTest(Fixture):
    """`last`: the context size at a transcript's last request, read from the file's end only."""

    def path(self, *groups, **kw):
        return self.write(self.tmp, "one.jsonl", groups, **kw)

    def test_it_is_the_context_at_return(self):
        for path in (os.path.join(self.new, SESSION + ".jsonl"),
                     os.path.join(self.old, SESSION, "subagents", "agent-b2.jsonl"),
                     os.path.join(self.new, SESSION, "subagents", "agent-a1.jsonl"),
                     os.path.join(self.new, SESSION, "subagents", "agent-c3.jsonl")):
            self.assertEqual(usage.last(path), usage.read([path])["context"], path)
        self.assertEqual(usage.last(os.path.join(self.new, SESSION + ".jsonl")), 21352)

    def test_the_last_request_counts_not_the_largest(self):
        big, small = request(5, "p1", 5, 300000, 2000, 400), request(905, "p2", 3, 0, 9000, 20)
        self.assertEqual(usage.last(self.path(other(0), big)), 302405)
        self.assertEqual(usage.last(self.path(other(0), big, other(900), small)), 9023)
        # Its last record is the complete one; what follows it is no request.
        blocks = request(5, "p3", 4, 100, 200, 3000, blocks=3)
        self.assertEqual(usage.last(self.path(other(0), blocks)), 3304)
        self.assertEqual(usage.last(self.path(other(0), blocks[:2])), 305)
        after = (result(9, toolUseResult={"usage": {"input_tokens": 999999}}),
                 other(10, kind="attachment"), request(11, "e1", 0, 0, 0, 0, model="<synthetic>"),
                 other(12, kind="system", subtype="stop_hook_summary"))
        self.assertEqual(usage.last(self.path(other(0), blocks, *after)), 3304)
        self.assertEqual(usage.last(self.path(other(0), blocks, *after, junk=(
            "not json\n", "\n", '"usage"\n', '[{"usage": 1}]\n', '{"type": "assistant"\n',
            '{"type": "assistant", "message": {"usage": {"output_tokens": 7}}}\n',
            '{"type": "user", "message": {"id": "u2", "usage": {"output_tokens": 7}}}\n'))), 3304)

    def test_only_the_end_of_the_file_is_read(self):
        early, late = request(5, "p1", 1, 2, 3, 4), request(9, "p2", 10, 20, 30, 40)
        padding = other(6, text="x" * 5000)
        path = self.path(early, padding, late)
        size, cut = os.path.getsize(path), len(json.dumps(late[0])) + 1
        self.assertEqual(usage.last(path), 100)
        self.assertEqual(usage.last(path, cut), 100)  # the whole record, from its first byte
        self.assertEqual(usage.last(path, cut + 1), 100)  # after the cut: a part of a line
        self.assertEqual(usage.last(path, cut - 1), None)  # a record cut short is not read
        path = self.path(early, padding)
        self.assertEqual(usage.last(path), 10)
        self.assertEqual(usage.last(path, 5000), None)  # the request lies before the end read
        self.assertEqual(usage.last(path, size), 10)

    def test_nothing_to_read_is_none(self):
        self.assertIsNone(usage.last(os.path.join(self.tmp, "no-such-file.jsonl")))
        self.assertIsNone(usage.last(self.tmp))  # a folder
        self.assertIsNone(usage.last("bad\0name"))
        self.assertIsNone(usage.last(self.path()))  # an empty file
        self.assertIsNone(usage.last(self.path(other(0), result(5))))
        self.assertIsNone(usage.last(self.path(junk=("not json\n", b"\xff\xfe".decode("latin-1")))))
        path = self.path(request(5, "p1", 1, 2, 3, 4))
        with open(path, "ab") as fh:
            fh.write(b'\xff\xfe "usage" not utf-8 \x00\n')
        self.assertEqual(usage.last(path), 10)
        before = tree(self.tmp), sorted(os.listdir(HERE))
        usage.last(path)
        self.assertEqual((tree(self.tmp), sorted(os.listdir(HERE))), before)


class ResumeTest(Fixture):
    """A resume: a request sent 60 s or more after the agent's previous one ended, by the prompt
    or tool result that started it (for a subagent: by a prompt only). Cold: under half of the
    previous prompt read from the cache. The first request after a compaction is not counted."""

    def resumes(self, *groups, **kw):
        path = self.write(self.tmp, "one.jsonl", groups)
        totals = usage.read([path], **kw)
        return totals["warm"], totals["cold"]

    def test_a_subagents_long_tool_call_is_no_resume(self):
        first = other(0) + request(5, "p1", 0, 0, 10000, 10)
        warm, cold = request(400, "p2", 0, 10000, 10, 10), request(400, "p2", 0, 0, 10010, 10)
        for started, expected in ((result(395), (0, 0)), (other(395), (1, 0)),
                                  (other(395, message={"role": "user", "content": [
                                      {"type": "text", "text": "a message"}]}), (1, 0)),
                                  (other(395, isMeta=True, origin={"kind": "coordinator"}), (1, 0)),
                                  (other(100) + result(395), (0, 0)),
                                  (result(100) + other(395), (1, 0)),
                                  (other(395) + result(396), (0, 0))):
            self.assertEqual(self.resumes(first, started, warm, waits=False), expected, started)
            self.assertEqual(self.resumes(first, started, cold, waits=False), expected[::-1])
            self.assertEqual(self.resumes(first, started, warm), (1, 0))  # the orchestrator's
        # A record that is not understood is no tool result.
        for content in (None, 7, [], ["tool_result"], [{"type": "text"}], {"type": "tool_result"}):
            odd = other(395, message={"role": "user", "content": content})
            self.assertEqual(self.resumes(first, odd, warm, waits=False), (1, 0), content)
        self.assertEqual(self.resumes(first, other(395, message="text"), warm, waits=False),
                         (1, 0))

    def test_the_lines_count_a_tool_wait_for_the_orchestrator_only(self):
        groups = (other(0), request(5, "t1", 0, 0, 10000, 10),
                  result(300), request(305, "t2", 0, 10000, 10, 10),  # a 295 s tool call
                  other(900), request(905, "t3", 0, 10010, 10, 10),  # a message 595 s later
                  result(2000), request(2005, "t4", 0, 0, 10030, 10))  # a 1,095 s tool call
        self.agent(self.new, "g7", "manager-plugin:implementer", groups)
        self.write(self.new, "tool-waits.jsonl", groups)
        counted = " | model-a | 4 | 0 | 20010 | 20050 | 0 | 40 | 10040 | "
        self.assertEqual(lines(SESSION, "g7"), [
            "usage | g7 | manager-plugin:implementer" + counted + "1 | 0 | 2005 | 0 | 0 | 0"])
        self.assertEqual(lines("tool-waits", "orchestrator"), [
            "usage | orchestrator | main" + counted + "2 | 1 | 2005 | 0 | 0 | 0"])

    def test_the_gap_runs_from_the_previous_requests_last_record_to_what_started_this_one(self):
        first = other(0) + request(5, "p1", 0, 0, 10000, 10, blocks=3)  # its last record: at 7 s
        warm, cold = request(70, "p2", 0, 10000, 10, 10), request(70, "p2", 0, 0, 10010, 10)
        self.assertEqual(self.resumes(first, other(66), warm), (0, 0))
        self.assertEqual(self.resumes(first, other(67), warm), (1, 0))
        self.assertEqual(self.resumes(first, other(66), cold), (0, 0))
        self.assertEqual(self.resumes(first, other(67), cold), (0, 1))
        # Several tool results: the last one before the request started it.
        self.assertEqual(self.resumes(first, other(8), other(67), warm), (1, 0))
        self.assertEqual(self.resumes(first, other(8), warm, other(75)), (0, 0))

    def test_a_requests_own_time_is_not_a_gap(self):
        first = other(0) + request(5, "p1", 3, 0, 9000, 10)
        slow = request(80, "p2", 0, 9000, 300, 10)  # its only record: 75 s after p1's
        self.assertEqual(self.resumes(first, other(6), slow), (0, 0))  # sent at 6 s
        self.assertEqual(self.resumes(first, other(6), request(80, "p2", 0, 0, 9300, 10)), (0, 0))
        self.assertEqual(self.resumes(first, other(65), slow), (1, 0))
        self.assertEqual(self.resumes(first, slow), (0, 0))  # no record of what started it
        # A prompt or a tool result starts a request, no other record does.
        self.assertEqual(self.resumes(first, other(6), other(70, kind="attachment"),
                                      other(71, kind="system", subtype="stop_hook_summary"),
                                      slow), (0, 0))
        self.assertEqual(self.resumes(first, other(6), slow, other(85),
                                      request(700, "p3", 0, 9300, 10, 10)), (0, 0))

    def test_cold_is_under_half_of_the_previous_prompt(self):
        first = other(0) + request(5, "p1", 0, 0, 10000, 10)
        for cached, expected in ((10000, (1, 0)), (5000, (1, 0)), (4999, (0, 1)), (0, (0, 1))):
            again = other(600) + request(605, "p2", 10, cached, 10000 - cached, 10)
            self.assertEqual(self.resumes(first, again), expected, cached)
        grown = request(605, "p2", 0, 10000, 30000, 10)  # a long tool result: all read, more new
        self.assertEqual(self.resumes(first, other(600), grown), (1, 0))

    def test_a_smaller_prompt_is_not_a_compaction(self):
        first = other(0) + request(5, "p1", 0, 0, 455000, 10)
        again = other(80000) + request(80005, "p2", 0, 46000, 372000, 10)
        self.assertEqual(self.resumes(first, again), (0, 1))
        self.assertEqual(self.resumes(first, other(80000),
                                      request(80005, "p2", 0, 400000, 18000, 10)), (1, 0))

    def test_the_first_request_after_a_compaction_is_not_counted(self):
        boundary = other(100, kind="system", subtype="compact_boundary")
        first = other(0) + request(5, "p1", 0, 0, 10000, 10)
        small = other(99) + request(105, "p2", 0, 1000, 2000, 10)
        self.assertEqual(self.resumes(first, small), (0, 1))
        # since 0.9.58 a compact summary starts nothing (nor does Stop-hook feedback, `isMeta`)
        for odd in (other(99, isCompactSummary=True), other(99, isMeta=True)):
            self.assertEqual(self.resumes(first, odd + small[1:]), (0, 0))
        self.assertEqual(self.resumes(first, other(99, isMeta=True, origin={"kind": "peer"})
                                      + small[1:]), (0, 1))
        self.assertEqual(self.resumes(first, boundary, small), (0, 0))
        self.assertEqual(self.resumes(first, small, boundary), (0, 0))  # by time, not by line
        later = other(700) + request(705, "p3", 0, 0, 3020, 10)  # counted: against p2's prompt
        self.assertEqual(self.resumes(first, boundary, small, later), (0, 1))
        # A compaction before the previous request, or after this one, hides nothing.
        self.assertEqual(self.resumes(other(1, kind="system", subtype="compact_boundary"), first,
                                      other(700), request(705, "p2", 0, 10000, 10, 10),
                                      other(710, kind="system", subtype="compact_boundary")),
                         (1, 0))
        # Another `system` record is not a compaction.
        self.assertEqual(self.resumes(first, other(100, kind="system", subtype="informational"),
                                      small), (0, 1))

    def test_every_resume_of_an_agent_is_counted(self):
        self.assertEqual(self.resumes(
            other(0), request(1, "p1", 0, 0, 10000, 10),
            other(100), request(101, "p2", 0, 10000, 10, 10),
            other(500), request(501, "p3", 0, 0, 10020, 10),
            other(900), request(901, "p4", 0, 0, 10030, 10),
            other(905), request(906, "p5", 0, 10030, 10, 10),
            other(1000), request(1001, "p6", 0, 10040, 10, 10)), (2, 2))


class ExpectedModelTest(Fixture):
    """`AGENT=MODEL`: the model the strategy gave the agent. A request counted on a model that
    matches none of the expected names (as `usage.matches` says) ends the `model` field in
    `!=MODEL`; the line keeps its fields, and nothing else changes."""

    def test_a_match_leaves_the_line_as_it_was(self):
        for arg in ("a1=model-a", "a1=MODEL-A", "a1=model", "a1=other,model-a"):
            self.assertEqual(lines(SESSION, arg), [IMPLEMENTER], arg)
        self.assertEqual(lines(SESSION, "b2=model-b", "orchestrator=model-a,model-c"),
                         [REVIEWER, ORCHESTRATOR])

    def test_another_model_is_marked_in_the_model_field(self):
        self.assertEqual(lines(SESSION, "a1=sonnet"),
                         [IMPLEMENTER.replace("| model-a |", "| model-a!=sonnet |")])
        self.assertEqual(lines(SESSION, "b2=Opus,Sonnet"),
                         [REVIEWER.replace("| model-b |", "| model-b!=opus,sonnet |")])
        for line in lines(SESSION, "a1=sonnet", "b2=x"):
            self.assertEqual(len(line.split(" | ")), 1 + len(usage.COLUMNS), line)

    def test_every_request_counts_not_only_the_last(self):
        # The orchestrator's last request ran on model-c, the three before it on model-a.
        self.assertEqual(lines(SESSION, "orchestrator=model-c"),
                         [ORCHESTRATOR.replace("| model-c |", "| model-c!=model-c |")])
        marker = os.path.join(self.tmp, "marker")
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("R\n")
        os.utime(marker, (epoch(5015), epoch(5015)))  # only o4 counts: model-c
        self.assertEqual(lines(SESSION, "orchestrator=model-c", "--since", marker)[0].split(
            " | ")[3], "model-c")

    def test_a_suffix_a_date_and_inherit_are_no_mismatch(self):
        self.agent(self.new, "g7", "manager-plugin:implementer", (
            other(10), request(20, "q1", 1, 0, 100, 10, model="vendor-big-4-6")))
        plain = lines(SESSION, "g7")[0]
        for arg in ("g7=big[1m]", "g7=vendor-big-4-6[1m]", "g7=vendor-big-4-6-20260101",
                    "g7=inherit", "g7=Big", "g7=small,inherit", "g7=big-4-6"):
            self.assertEqual(lines(SESSION, arg), [plain], arg)
        self.assertEqual(lines(SESSION, "g7=small[1m]"),
                         [plain.replace("| vendor-big-4-6 |", "| vendor-big-4-6!=small |")])
        self.assertEqual(lines(SESSION, "g7=vendor-big-4-5-20250101"), [plain.replace(
            "| vendor-big-4-6 |", "| vendor-big-4-6!=vendor-big-4-5 |")])
        self.agent(self.new, "h8", None, (request(5, "q2", 1, 0, 1, 1,
                                                  model="vendor-big-4-6-20260101[1m]"),))
        self.assertNotIn("!=", lines(SESSION, "h8=vendor-big-4-6")[0])

    def test_a_versioned_name_must_end_the_id(self):
        self.agent(self.new, "g7", None, (request(5, "q1", 1, 0, 1, 1, model="vendor-big-4-6"),))
        self.assertIn("| vendor-big-4-6!=big-4 |", lines(SESSION, "g7=big-4")[0])
        self.agent(self.new, "h8", None, (request(5, "q2", 1, 0, 1, 1,
                                                  model="prov.vendor-big-4-6@20260101"),))
        self.assertNotIn("!=", lines(SESSION, "h8=vendor-big-4-6")[0])
        self.assertNotIn("!=", lines(SESSION, "h8=big")[0])
        self.assertIn("!=small |", lines(SESSION, "h8=small")[0])  # an alias of another family
        self.assertIn("!=g-4-6 |", lines(SESSION, "g7=g-4-6")[0])  # only on a `-` boundary

    def test_a_dotted_version_is_not_a_provider_prefix(self):
        self.agent(self.new, "g7", None, (request(5, "q1", 1, 0, 1, 1,
                                                  model="vendor-small-4.6"),))
        self.assertIn("!=big-4.6 |", lines(SESSION, "g7=big-4.6")[0])
        self.agent(self.new, "h8", None, (request(5, "q2", 1, 0, 1, 1,
                                                  model="prov.vendor-big-4.6@20260101"),))
        self.assertNotIn("!=", lines(SESSION, "h8=vendor-big-4.6")[0])
        self.assertNotIn("!=", lines(SESSION, "h8=big-4.6")[0])

    def test_a_bare_version_is_marked(self):
        """A name with no letters (`4-6`, `4.6`) names no family: it is marked, never a pass."""
        self.agent(self.new, "g7", None, (request(5, "q1", 1, 0, 1, 1,
                                                  model="vendor-small-4-6"),))
        for name in ("4-6", "6", "4.6", "-4-6"):
            self.assertIn("!=" + name + " |", lines(SESSION, "g7=" + name)[0], name)
        self.assertNotIn("!=", lines(SESSION, "g7=4-6,small")[0])  # another name still matches

    def test_a_trailing_provider_suffix_is_marked(self):
        # A false mark is the safe side: `-v1:0` after the version never passes.
        self.agent(self.new, "g7", None, (request(5, "q1", 1, 0, 1, 1,
                                                  model="vendor-big-4-6-v1:0"),))
        self.assertIn("!=vendor-big-4-6 |", lines(SESSION, "g7=vendor-big-4-6")[0])

    def test_what_is_unknown_is_never_marked(self):
        self.assertEqual(lines(SESSION, "zz=sonnet"), ["usage | zz | unknown" + UNKNOWN])
        self.assertEqual(lines("no-such-session", "orchestrator=sonnet"),
                         ["usage | orchestrator | main" + UNKNOWN])
        self.assertEqual(lines(SESSION, "a1"), [IMPLEMENTER])  # no `=`: no model named

    def test_names_that_are_empty_once_normalised_are_marked(self):
        """`=` with every name empty after `family` (`.`, `[1m]`, a date, `,`) names no model: the
        line is marked `!=unknown`, never left unchecked; `inherit` still turns the check off, and
        one real name among empty ones is checked as usual."""
        marked = [IMPLEMENTER.replace("| model-a |", "| model-a!=unknown |")]
        for arg in ("a1=", "a1=,", "a1=.", "a1=[1m]", "a1=-20260101", "a1=@20260101",
                    "a1=.,[1m],-20260101"):
            self.assertEqual(usage.expect(arg), ("a1", ("",)), arg)
            self.assertEqual(lines(SESSION, arg), marked, arg)
        for arg in ("a1=inherit", "a1=,inherit", "a1=[1m],model-a", "a1=model-a,"):
            self.assertEqual(lines(SESSION, arg), [IMPLEMENTER], arg)
        self.assertEqual(lines(SESSION, "a1=,sonnet"),
                         [IMPLEMENTER.replace("| model-a |", "| model-a!=sonnet |")])
        self.assertEqual(lines(SESSION, "zz=,"), ["usage | zz | unknown" + UNKNOWN])

    def test_a_name_with_a_model_is_still_never_a_path(self):
        self.assertEqual(lines(SESSION, "../a1=model-a", "a*=x"),
                         ["usage | .._a1 | unknown" + UNKNOWN, "usage | a_ | unknown" + UNKNOWN])
        self.assertEqual(lines(SESSION, "a1=x|y z"),
                         [IMPLEMENTER.replace("| model-a |", "| model-a!=x_y_z |")])

    def test_the_command_takes_the_models(self):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=self.config)
        p = subprocess.run([sys.executable, "-I", "-B", SCRIPT, SESSION, "a1=sonnet", "b2=model-b"],
                           capture_output=True, env=env, cwd=self.tmp)
        self.assertEqual((p.returncode, p.stderr.decode()), (0, ""))
        self.assertEqual(p.stdout.decode("ascii").splitlines(),
                         [IMPLEMENTER.replace("| model-a |", "| model-a!=sonnet |"), REVIEWER])


def call(at, key, tool="Bash", given=None):
    """An assistant record holding one tool call."""
    return [{"type": "assistant", "timestamp": stamp(at), "message": {
        "id": "msg-" + key, "role": "assistant", "content": [
            {"type": "tool_use", "id": key, "name": tool,
             "input": given if given is not None else {"command": "make test"}}]}}]


def outcome(at, key, error=True):
    """The tool result of the call `key`, an error or not."""
    part = {"type": "tool_result", "tool_use_id": key, "content": "the secret output"}
    if error is not None:
        part["is_error"] = error
    return other(at, message={"role": "user", "content": [part]})


def failing(at, key, tool="Bash", given=None, error=True):
    return call(at, key, tool, given) + outcome(at + 1, key, error)


class StreakTest(Fixture):
    """`--streaks`: runs of 3 or more identical tool calls in a row, each ending in an error."""

    def streak(self, *groups, name="s1"):
        self.agent(self.new, name, "manager-plugin:worker", groups)
        return [line for line in lines(SESSION, name, "--streaks")
                if line.startswith("streaks ")]

    def test_off_by_default_the_lines_are_unchanged(self):
        self.assertEqual(lines(SESSION), [ORCHESTRATOR, REVIEWER, IMPLEMENTER, UNTIMED])
        self.assertEqual(lines(SESSION, "--streaks"), [
            ORCHESTRATOR, "streaks | orchestrator | 0 | 0 | none",
            "errors | orchestrator | 0 | 0 | 0 | 0",
            REVIEWER, "streaks | b2 | 0 | 0 | none", "errors | b2 | 0 | 0 | 0 | 0",
            IMPLEMENTER, "streaks | a1 | 0 | 0 | none", "errors | a1 | 0 | 0 | 0 | 0",
            UNTIMED, "streaks | c3 | 0 | 0 | none", "errors | c3 | 0 | 0 | 0 | 0"])
        self.assertEqual(lines(SESSION, "zz", "--streaks"),
                         ["usage | zz | unknown" + UNKNOWN, "streaks | zz | unknown | unknown | "
                                                            "unknown",
                          "errors | zz | unknown | unknown | unknown | unknown"])

    def test_three_identical_failures_are_a_streak(self):
        self.assertEqual(self.streak(failing(10, "t1"), failing(20, "t2"), failing(30, "t3")),
                         ["streaks | s1 | 1 | 3 | Bash"])
        self.assertEqual(self.streak(failing(10, "t1"), failing(20, "t2"), name="s2"),
                         ["streaks | s2 | 0 | 0 | none"])

    def test_count_and_longest(self):
        grep = {"pattern": "x", "path": "/somewhere/secret"}
        out = self.streak(
            failing(10, "t1"), failing(20, "t2"), failing(30, "t3"),
            failing(40, "t4", error=False),  # a success ends the run
            failing(50, "g1", "Grep", grep), failing(60, "g2", "Grep", grep),
            failing(70, "g3", "Grep", grep), failing(80, "g4", "Grep", grep),
            failing(90, "t5"))  # another call ends it too
        self.assertEqual(out, ["streaks | s1 | 2 | 4 | Grep"])
        self.assertNotIn("secret", "".join(out))

    def test_what_breaks_a_run(self):
        for label, middle in (
                ("another input", failing(25, "x", given={"command": "make lint"})),
                ("another tool", failing(25, "x", "Read", {"command": "make test"})),
                ("no is_error", failing(25, "x", error=None)),
                ("is_error false", failing(25, "x", error=False)),
                ("no result", call(25, "x"))):
            out = self.streak(failing(10, "t1"), failing(20, "t2"), middle, failing(30, "t3"),
                              failing(40, "t4"), name="b" + str(len(label)))
            self.assertEqual(out, ["streaks | b%d | 0 | 0 | none" % len(label)], label)

    def test_the_input_is_compared_whatever_its_key_order(self):
        one, two = {"a": 1, "b": [1, 2]}, {"b": [1, 2], "a": 1}
        self.assertEqual(self.streak(failing(10, "t1", "Edit", one), failing(20, "t2", "Edit", two),
                                     failing(30, "t3", "Edit", one)),
                         ["streaks | s1 | 1 | 3 | Edit"])

    def test_an_id_that_is_not_a_string_is_its_own_call(self):
        odd = failing(5, "o1")
        odd[0]["message"]["content"][0]["id"] = ["not", "a", "string"]
        nameless = call(6, "o2")
        nameless[0]["message"]["content"][0]["id"] = {"a": 1}
        self.assertEqual(self.streak(odd, nameless, failing(10, "t1"), failing(20, "t2"),
                                     failing(30, "t3")),
                         ["streaks | s1 | 1 | 3 | Bash"])

    def test_since_bounds_them(self):
        self.agent(self.new, "s1", None, (failing(10, "t1"), failing(20, "t2"),
                                          failing(30, "t3"), failing(40, "t4")))
        for since, expected in ((stamp(0), "1 | 4 | Bash"), (stamp(15), "1 | 3 | Bash"),
                                (stamp(25), "0 | 0 | none")):
            self.assertEqual(lines(SESSION, "s1", "--streaks", "--since", since)[1],
                             "streaks | s1 | " + expected, since)


def used(at, key, tool, given, content="", error=None):
    """A tool call and its result, the result's content as given (a text or a list of parts)."""
    part = {"type": "tool_result", "tool_use_id": key, "content": content}
    if error is not None:
        part["is_error"] = error
    return call(at, key, tool, given) + other(at + 1, message={"role": "user", "content": [part]})


def bash(at, key, command, content=""):
    return used(at, key, "Bash", {"command": command}, content)


def reading(at, key, path, content="", error=None, **span):
    return used(at, key, "Read", dict({"file_path": path}, **span), content, error)


class ToolsTest(Fixture):
    """`--tools`: calls, result characters and errors by tool; re-reads; code-map use."""

    def tools(self, *groups, name="t1", kind="tools"):
        self.agent(self.new, name, "manager-plugin:worker", groups)
        return [line for line in lines(SESSION, name, "--tools")
                if line.startswith(kind + " ")]

    def test_off_by_default_the_lines_are_unchanged(self):
        self.assertEqual(lines(SESSION), [ORCHESTRATOR, REVIEWER, IMPLEMENTER, UNTIMED])
        self.assertEqual(lines(SESSION, "--tools"), [
            ORCHESTRATOR, "reads | orchestrator | 0 | 0 | 0 | 0 | 0 | 0",
            "map | orchestrator | 0 | 0 | 0", "waits | orchestrator" + QUIET,
            REVIEWER, "reads | b2 | 0 | 0 | 0 | 0 | 0 | 0", "map | b2 | 0 | 0 | 0",
            "waits | b2" + QUIET,
            IMPLEMENTER, "reads | a1 | 0 | 0 | 0 | 0 | 0 | 0", "map | a1 | 0 | 0 | 0",
            "waits | a1" + QUIET,
            UNTIMED, "reads | c3 | 0 | 0 | 0 | 0 | 0 | 0", "map | c3 | 0 | 0 | 0",
            "waits | c3" + QUIET])

    def test_a_transcript_that_cannot_be_read_is_unknown(self):
        self.assertEqual(lines(SESSION, "zz", "--tools"), [
            "usage | zz | unknown" + UNKNOWN,
            "tools | zz | unknown | unknown | unknown | unknown | unknown",
            "bash | zz | unknown | unknown | unknown | unknown",
            "reads | zz | unknown | unknown | unknown | unknown | unknown | unknown",
            "map | zz | unknown | unknown | unknown", "waits | zz" + " | unknown" * 8,
            "large | zz | unknown | unknown | unknown | unknown"])

    def test_both_flags_streaks_first(self):
        self.agent(self.new, "t1", None, (failing(10, "x1"), failing(20, "x2"),
                                          failing(30, "x3")))
        self.assertEqual(lines(SESSION, "t1", "--tools", "--streaks")[1:], [
            "streaks | t1 | 1 | 3 | Bash", "errors | t1 | 3 | 1 | 2 | 0",
            "tools | t1 | Bash | 3 | 51 | 3 | 0", "bash | t1 | make | 3 | 51 | 0",
            "reads | t1 | 0 | 0 | 0 | 0 | 0 | 0",
            "map | t1 | 0 | 0 | 0", "waits | t1" + QUIET])

    def test_calls_chars_errors_most_chars_first(self):
        out = self.tools(
            reading(10, "r1", "/secret/a.py", "x" * 40),
            reading(20, "r2", "/secret/b.py", [{"type": "text", "text": "y" * 30},
                                               {"type": "image", "source": {"data": "z" * 999}},
                                               {"type": "text", "text": "y" * 5}]),
            bash(30, "b1", "make secret", "o" * 100),
            used(40, "g1", "Grep", {"pattern": "secret"}, "no matches", error=True),
            used(50, "g2", "Grep", {"pattern": "secret"}, "abc"),
            used(60, "w1", "Write", {"file_path": "/secret/c.py"}, "ok"),
            used(70, "e1", "Edit", {"file_path": "/secret/c.py"}, "ok"),
            call(80, "n1", "Glob", {"pattern": "*"}))  # no result: a call, no characters
        self.assertEqual(out, ["tools | t1 | Bash | 1 | 100 | 0 | 0",
                               "tools | t1 | Read | 2 | 75 | 0 | 0",
                               "tools | t1 | Grep | 2 | 13 | 1 | 0",
                               "tools | t1 | Edit | 1 | 2 | 0 | 0",
                               "tools | t1 | Write | 1 | 2 | 0 | 0",
                               "tools | t1 | Glob | 1 | 0 | 0 | 0"])
        self.assertNotIn("secret", "".join(lines(SESSION, "t1", "--tools")))

    def test_a_call_in_two_files_counts_once(self):
        both = reading(10, "r1", "/a.py", "x" * 7)
        self.agent(self.old, "t1", None, (both,))
        self.assertEqual(self.tools(both), ["tools | t1 | Read | 1 | 7 | 0 | 0"])

    def test_re_reads_unchanged(self):
        out = self.tools(
            reading(10, "r1", "/a.py"), reading(20, "r2", "/a.py"),  # a re-read
            reading(30, "r3", "/a.py", offset=10, limit=20),  # another range: no re-read
            reading(40, "r4", "/a.py", offset=10, limit=20),  # the same range: a re-read
            reading(50, "r5", "/b.py", error=True),  # failed: what follows is no re-read
            reading(60, "r6", "/b.py"),
            kind="reads")
        self.assertEqual(out, ["reads | t1 | 6 | 2 | 2 | 0 | 0 | 0"])

    def test_an_edit_between_two_reads(self):
        for tool, key in (("Edit", "file_path"), ("Write", "file_path"),
                          ("NotebookEdit", "notebook_path"), ("MultiEdit", "file_path")):
            name = "e" + str(len(tool))
            out = self.tools(reading(10, "r1", "/a.py"), reading(15, "r2", "/b.py"),
                             used(20, "e1", tool, {key: "/a.py"}),
                             reading(30, "r3", "/a.py"), reading(40, "r4", "/b.py"),
                             reading(50, "r5", "/a.py"), name=name, kind="reads")
            self.assertEqual(out, ["reads | %s | 5 | 2 | 2 | 0 | 0 | 0" % name], tool)

    def test_map_queries_other_map_calls_and_searches(self):
        out = self.tools(
            bash(10, "b1", "python3 /x/code-map/scripts/codemap.py query 'run loop' --budget 9"),
            bash(11, "b2", "cd /repo && python3 /x/codemap.py --root . mentions foo"),
            bash(12, "b3", "python3 /x/codemap.py build"),
            bash(13, "b4", "python3 /x/codemap.py"),  # no action: another map call
            bash(14, "b5", "grep -rn secret src"),
            bash(15, "b6", "cd /repo && LC_ALL=C rg secret"),
            bash(16, "b7", "timeout 120 find . -name '*.py'"),
            bash(17, "b8", "git grep -n secret"),
            bash(18, "b9", "make test | grep FAIL"),  # not the first command: no search
            bash(19, "b10", "echo 'unclosed"),
            bash(20, "b11", "git log --grep secret"),
            used(21, "g1", "Grep", {"pattern": "x"}), used(22, "g2", "Glob", {"pattern": "*"}),
            kind="map")
        self.assertEqual(out, ["map | t1 | 2 | 2 | 6"])

    def test_calls_is_another_map_call(self):
        out = self.tools(bash(10, "b1", "python3 /x/codemap.py calls helper --all"), kind="map")
        self.assertEqual(out, ["map | t1 | 0 | 1 | 0"])

    def test_timeout_options_with_a_value_word(self):
        out = self.tools(
            bash(10, "b1", "timeout -s KILL 120 grep -rn x ."),
            bash(11, "b2", "timeout -k 5 120 rg x"),
            bash(12, "b3", "timeout --signal KILL 60 find . -name x"),
            bash(13, "b4", "timeout --kill-after 5 --signal=TERM 60 git grep x"),
            bash(14, "b5", "timeout -sKILL --preserve-status 9 grep x f"),
            bash(15, "b6", "timeout -k 5 120 make test"),  # not a search
            kind="map")
        self.assertEqual(out, ["map | t1 | 0 | 0 | 5"])

    def test_since_bounds_them(self):
        self.agent(self.new, "t1", None, (
            reading(10, "r1", "/a.py", "abc"), reading(20, "r2", "/a.py", "abc"),
            bash(30, "b1", "rg x", "12345")))
        for since, expected in (
                (stamp(0), ["tools | t1 | Read | 2 | 6 | 0 | 0",
                            "tools | t1 | Bash | 1 | 5 | 0 | 0", "bash | t1 | rg | 1 | 5 | 0",
                            "reads | t1 | 2 | 1 | 1 | 0 | 0 | 0", "map | t1 | 0 | 0 | 1",
                            "waits | t1" + QUIET]),
                (stamp(15), ["tools | t1 | Bash | 1 | 5 | 0 | 0",
                             "tools | t1 | Read | 1 | 3 | 0 | 0", "bash | t1 | rg | 1 | 5 | 0",
                             "reads | t1 | 1 | 1 | 0 | 0 | 0 | 0", "map | t1 | 0 | 0 | 1",
                             "waits | t1" + QUIET]),
                (stamp(31), [  # only b1's result: not counted
                 "reads | t1 | 0 | 0 | 0 | 0 | 0 | 0", "map | t1 | 0 | 0 | 0",
                 "waits | t1" + QUIET])):
            self.assertEqual(lines(SESSION, "t1", "--tools", "--since", since)[1:], expected,
                             since)


def ask(at, key, prompt, output, *uses, cached=0):
    """A request of `prompt` input tokens (`cached` of them read from the cache) whose one
    record holds the tool calls `uses`: (id, tool, input)."""
    record = request(at, key, prompt - cached, cached, 0, output)[0]
    record["message"]["content"] = [{"type": "tool_use", "id": i, "name": t, "input": g}
                                    for i, t, g in uses]
    return [record]


def reply(at, key, content="", error=None, uuid=None):
    """The tool result of the call `key`, in a record with `uuid`."""
    part = {"type": "tool_result", "tool_use_id": key, "content": content}
    if error is not None:
        part["is_error"] = error
    extra = {"uuid": uuid} if uuid else {}
    return other(at, message={"role": "user", "content": [part]}, **extra)


def boundary(at, *preserved):
    record = other(at, kind="system", subtype="compact_boundary")
    if preserved:
        record[0]["compactMetadata"] = {"preservedMessages": {"uuids": list(preserved)}}
    return record


class MeasureTest(Fixture):
    """Plugin 0.9.24: carried characters, Bash reads, `--prefix`, `--after-green`, `errors`."""

    def out(self, *groups, flag="--tools", kind="tools", name="m1", extra=()):
        self.agent(self.new, name, "manager-plugin:worker", groups)
        return [line for line in lines(SESSION, name, flag, *extra)
                if line.startswith(kind + " ")]

    def test_a_result_is_carried_by_every_later_request(self):
        out = self.out(
            other(0), ask(1, "q1", 100, 5, ("r1", "Read", {"file_path": "/s/a.py"})),
            reply(2, "r1", "x" * 100), ask(3, "q2", 200, 5, ("b1", "Bash", {"command": "ls"})),
            reply(4, "b1", "y" * 30), ask(5, "q3", 300, 5), ask(6, "q4", 300, 5),
            ask(7, "q5", 300, 5), ask(8, "q6", 300, 5), ask(9, "q7", 300, 5))
        # r1: 6 requests after it (q2-q7), 600; b1: 30 chars, 5 requests (q3-q7), 150.
        self.assertEqual(out, ["tools | m1 | Read | 1 | 100 | 0 | 600",
                               "tools | m1 | Bash | 1 | 30 | 0 | 150"])

    def test_sorted_by_carried_chars(self):
        out = self.out(
            other(0), ask(1, "q1", 100, 5, ("r1", "Read", {"file_path": "/s/a.py"})),
            reply(2, "r1", "x" * 30), ask(3, "q2", 200, 5),
            ask(4, "q3", 200, 5), ask(5, "q4", 200, 5, ("b1", "Bash", {"command": "ls"})),
            reply(6, "b1", "y" * 100), ask(7, "q5", 300, 5))
        self.assertEqual(out, ["tools | m1 | Read | 1 | 30 | 0 | 120",
                               "tools | m1 | Bash | 1 | 100 | 0 | 100"])

    def test_a_compaction_drops_what_it_does_not_preserve(self):
        groups = (other(0), ask(1, "q1", 100, 5, ("r1", "Read", {"file_path": "/s/a.py"}),
                                ("r2", "Read", {"file_path": "/s/b.py"})),
                  reply(2, "r1", "x" * 10, uuid="u-r1"), reply(2, "r2", "y" * 10, uuid="u-r2"),
                  ask(3, "q2", 200, 5), ask(4, "q3", 200, 5))
        later = (ask(11, "q4", 50, 5), ask(12, "q5", 60, 5))
        self.assertEqual(self.out(*groups, boundary(10), *later),
                         ["tools | m1 | Read | 2 | 20 | 0 | 40"])  # q2, q3 only
        self.assertEqual(self.out(*groups, boundary(10, "u-r2"), *later, name="m2"),
                         ["tools | m2 | Read | 2 | 20 | 0 | 60"])  # r2 also in q4, q5
        # The next compaction that does not list it ends it too.
        self.assertEqual(self.out(*groups, boundary(10, "u-r2"), *later, boundary(20),
                                  ask(21, "q6", 10, 5), name="m3"),
                         ["tools | m3 | Read | 2 | 20 | 0 | 60"])  # not in q6

    def test_bash_reads(self):
        commands = (("cat /s/a.py", True), ("cd /s && head -n 5 a.py", True),
                    ("sed -n '1,5p' a.py", True), ("sed -ne 1p a.py", True),
                    ("timeout 9 tail -20 x.log", True), ("nl a.py", True), ("bat a.py", True),
                    ("less a.py", True), ("more a.py", True), ("sed --quiet 1p a.py", True),
                    ("sed 's/a/b/' a.py", False), ("cat > /s/a.py <<'EOF'\nx\nEOF", False),
                    ("grep x a.py | cat", False), ("make test", False),
                    ("cat a.py | sed -n 1p", True))
        groups = [other(0)]
        for n, (command, _) in enumerate(commands):
            groups.append(bash(10 + 2 * n, "b%d" % n, command, "z" * (n + 1)))
        out = self.out(*groups, kind="reads")
        chars = sum(n + 1 for n, (_, shown) in enumerate(commands) if shown)
        self.assertEqual(out, ["reads | m1 | 0 | 0 | 0 | %d | %d | 0" % (
            sum(shown for _, shown in commands), chars)])
        self.assertEqual(usage.bash_read("echo x; cat a.py"), False)

    def test_bash_writes_are_not_reads(self):
        """Any redirection of standard output, and `sed -i` with `-n`, write: no read."""
        for command in ("cat f>out", "cat f 1> out", "cat f >>out", "cat f 1>>out",
                        "cat f &>out", "cat > f", "head -5 f >out", "sed -n 1p f > out",
                        "sed -ni 1p f", "sed -in 1p f", "sed -i -n 1p f", "sed -n -i.bak 1p f",
                        "sed -n --in-place 1p f", "sed -i -n 1p a.py | cat"):
            self.assertEqual(usage.bash_read(command), False, command)
        for command in ("cat f 2>/dev/null", "cat f 2>&1", "sed -n 1p f 2>/dev/null",
                        "cat f | tee out > copy", "sed -ne 1p f"):
            self.assertEqual(usage.bash_read(command), True, command)

    def test_only_the_first_command_and_unquoted_operators_count(self):
        """A `;` glued to a word and a newline end the first command; a quoted `>` is text."""
        for command in ("sed -n 1,5p f; grep -i x g", "sed -n 1p f\ngrep -i x g",
                        "cat f; git log --format='<%ae>'", "sed -n '/<div>/p' f", "cat 'a>b'",
                        "cat f 1>&2", "cat f >&2", "cat f\necho a > b", "S=x; cat f",
                        "sed -n 1p f && sed -i s/a/b/ f", "cat f|head>out", "cat < f"):
            self.assertEqual(usage.bash_read(command), True, command)
        for command in ("S=x; sed -i s/a/b/ f", "S=x sed -i s/a/b/ f", "sed -n 1p f > out",
                        "sed -ni 1p f", "cat f>out", "cat f >&out", "cat f &>out; ls",
                        "cat <<'EOF'\nhi\nEOF", "cat <<EOF > f\nx\nEOF", "cat <<< x"):
            self.assertEqual(usage.bash_read(command), False, command)

    def test_carried_chars_of_a_long_transcript_are_quick(self):
        """Each result walks only the compactions after it, never the events: 20,000 results
        and a compaction halfway that preserves nothing, about a second here (the scan of the
        later events per result took some 15 s)."""
        size, half = 20000, 10000
        groups = [other(0)]
        for n in range(size):
            if n == half:
                groups.append(boundary(3 * n))
            groups += [ask(3 * n + 1, "q%d" % n, 10, 1, ("r%d" % n, "Read", {"file_path": "/a"})),
                       reply(3 * n + 2, "r%d" % n, "x", uuid="u%d" % n)]
        started = time.monotonic()
        out = self.out(*groups)
        self.assertLess(time.monotonic() - started, 5)
        # r<i> is carried by the requests after it up to the compaction (or the end).
        expected = half * (half - 1) // 2 + (size - half) * (size - half - 1) // 2
        self.assertEqual(out, ["tools | m1 | Read | %d | %d | 0 | %d" % (size, size, expected)])

    def test_prefix_share(self):
        groups = (other(0), request(1, "q1", 10, 0, 990, 5),  # 1,000: input + reads + writes
                  other(10), request(11, "q2", 2, 1000, 998, 5),
                  other(20), request(21, "q3", 0, 2000, 0, 5))
        self.assertEqual(self.out(*groups, flag="--prefix", kind="prefix"),
                         ["prefix | m1 | 1000 | 5000 | 60.0"])  # 1,000 x 3 / 5,000
        self.assertEqual(self.out(*groups, flag="--prefix", kind="prefix",
                                  extra=("--since", stamp(5))),
                         ["prefix | m1 | 2000 | 4000 | 100.0"])  # 2,000 x 2 / 4,000
        self.assertEqual(self.out(other(0), flag="--prefix", kind="prefix", name="m2"),
                         ["prefix | m2 | none"])
        self.assertEqual(lines(SESSION, "zz", "--prefix")[1],
                         "prefix | zz | unknown | unknown | unknown")
        # The total is the usage line's input + cache read + cache writes.
        line = lines(SESSION, "a1", "--prefix")
        fields = [int(v) for v in line[0].split(" | ")[5:9]]
        self.assertEqual(line[1].split(" | ")[3], str(sum(fields)))

    def test_prefix_share_is_capped(self):
        """Plugin 0.9.28: the first request's input times the requests, at most 100."""
        groups = (other(0), request(1, "q1", 1000, 0, 0, 5), other(10),
                  request(11, "q2", 100, 0, 0, 5))  # 1,000 x 2 / 1,100: over 100
        self.assertEqual(self.out(*groups, flag="--prefix", kind="prefix"),
                         ["prefix | m1 | 1000 | 1100 | 100.0"])
        self.assertEqual(self.out(other(0), request(1, "q1", 300, 0, 0, 5), other(10),
                                  request(11, "q2", 600, 0, 0, 5), other(20),
                                  request(21, "q3", 900, 0, 0, 5),
                                  flag="--prefix", kind="prefix", name="m2"),
                         ["prefix | m2 | 300 | 1800 | 50.0"])

    def green(self, *groups, name="m1", extra=()):
        return self.out(*groups, flag="--after-green", kind="after green", name=name,
                        extra=extra)

    TEST = ("t1", "Bash", {"command": "python3 -m unittest discover -s x -q"})

    def test_after_green(self):
        out = self.green(
            other(0), ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/s/a.py"})),
            reply(2, "e1", "ok"), ask(3, "q2", 200, 20, self.TEST), reply(4, "t1", "OK"),
            ask(5, "q3", 300, 30, ("r1", "Read", {"file_path": "/s/a.py"}),
                ("g1", "Grep", {"pattern": "x"})),
            reply(6, "r1", "x"), reply(6, "g1", "y"), ask(7, "q4", 400, 40))
        self.assertEqual(out, ["after green | m1 | 2 of 4 | 2 | 2 | 70 | 700"])

    def test_after_green_none(self):
        failed = (other(0), ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/s/a.py"})),
                  reply(2, "e1", "ok"), ask(3, "q2", 200, 20, self.TEST),
                  reply(4, "t1", "FAILED", error=True), ask(5, "q3", 300, 30))
        self.assertEqual(self.green(*failed), ["after green | m1 | none"])
        unchanged = (other(0), ask(3, "q2", 200, 20, self.TEST), reply(4, "t1", "OK"),
                     ask(5, "q3", 300, 30))
        self.assertEqual(self.green(*unchanged, name="m2"), ["after green | m2 | none"])
        edit_failed = (other(0), ask(1, "q1", 100, 10, ("e1", "Write", {"file_path": "/a"})),
                       reply(2, "e1", "no", error=True), ask(3, "q2", 200, 20, self.TEST),
                       reply(4, "t1", "OK"))
        self.assertEqual(self.green(*edit_failed, name="m3"), ["after green | m3 | none"])
        self.assertEqual(lines(SESSION, "zz", "--after-green")[1], "after green | zz | unknown")

    def test_green_then_edit_then_green(self):
        out = self.green(
            other(0), ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/s/a.py"})),
            reply(2, "e1", "ok"), ask(3, "q2", 200, 20, self.TEST), reply(4, "t1", "OK"),
            ask(5, "q3", 300, 30, ("e2", "MultiEdit", {"file_path": "/s/a.py"})),
            reply(6, "e2", "ok"),
            ask(7, "q4", 400, 40, ("t2", "Bash", {"command": "cd /r && npm run test"})),
            reply(8, "t2", "ok"), ask(9, "q5", 500, 50))
        self.assertEqual(out, ["after green | m1 | 4 of 5 | 1 | 0 | 50 | 500"])

    def test_green_by_a_log_and_its_status(self):
        logged = ("t1", "Bash", {"command": "python3 run.py > /tmp/x.log 2>&1; echo $?"})
        for status, expected in (("1", "none"), ("0", "2 of 3 | 1 | 0 | 30 | 300")):
            name = "l" + status
            out = self.green(
                other(0), ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/s/a.py"})),
                reply(2, "e1", "ok"), ask(3, "q2", 200, 20, logged),
                reply(4, "t1", status + "\n\n"), ask(5, "q3", 300, 30), name=name)
            self.assertEqual(out, ["after green | %s | %s" % (name, expected)], status)
        for command in ("pytest -q", "go test ./...", "cargo test", "make check", "ctest",
                        "mvn test", "gradle test", "yarn test", "pnpm test", "npm test",
                        "make test"):
            self.assertTrue(usage.TESTS.search(command), command)
        for command in ("make", "npm install", "echo test", "cat pytest.ini.bak"):
            self.assertFalse(usage.TESTS.search(command), command)

    def test_a_bash_change_counts(self):
        """Plugin 0.9.28: green, then `sed -i`, then green: the second green is the one."""
        out = self.green(
            other(0), ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/s/a.py"})),
            reply(2, "e1", "ok"), ask(3, "q2", 200, 20, self.TEST), reply(4, "t1", "OK"),
            ask(5, "q3", 300, 30, ("s1", "Bash", {"command": "sed -i 's/a/b/' /s/a.py"})),
            reply(6, "s1", ""),
            ask(7, "q4", 400, 40, ("t2", "Bash", {"command": "pytest -q"})),
            reply(8, "t2", "ok"), ask(9, "q5", 500, 50))
        self.assertEqual(out, ["after green | m1 | 4 of 5 | 1 | 0 | 50 | 500"])

    def test_bash_changes_without_an_edit_tool(self):
        """A Bash change alone has a green; a failed one is no change."""
        for n, command in enumerate((
                "python3 -c \"open('src/a.py', 'w').write('x')\"",
                "python3 - <<'EOF'\nfrom pathlib import Path\nPath('a.py').write_text('x')\nEOF",
                "cat > src/a.py <<'EOF'\nprint(1)\nEOF", "cd /r && perl -pi -e 's/a/b/' a.c",
                "git apply /tmp/p.diff", "ls | tee -a notes.md")):
            name = "w%d" % n
            out = self.green(other(0), ask(1, "q1", 100, 10, ("c1", "Bash", {"command": command})),
                             reply(2, "c1", ""), ask(3, "q2", 200, 20, self.TEST),
                             reply(4, "t1", "OK"), ask(5, "q3", 300, 30), name=name)
            self.assertEqual(out, ["after green | %s | 2 of 3 | 1 | 0 | 30 | 300" % name],
                             command)
        failed = (other(0), ask(1, "q1", 100, 10, ("c1", "Bash", {"command": "sed -i x a.py"})),
                  reply(2, "c1", "sed: no such file", error=True),
                  ask(3, "q2", 200, 20, self.TEST), reply(4, "t1", "OK"))
        self.assertEqual(self.green(*failed, name="f1"), ["after green | f1 | none"])
        both = ("c1", "Bash", {"command": "sed -i s/a/b/ a.py && python3 -m unittest"})
        self.assertEqual(self.green(other(0), ask(1, "q1", 100, 10, both), reply(2, "c1", "OK"),
                                    ask(3, "q2", 200, 20), name="f2"),
                         ["after green | f2 | 1 of 2 | 1 | 0 | 20 | 200"])  # its own green

    def test_what_is_no_bash_change(self):
        for command in ("python3 run.py > /tmp/x.log 2>&1; echo $?", "make > build.log",
                        "make test > /dev/null 2>&1", "pytest -q >out.out",
                        "echo 'a > b.py'", "grep -n \"x > y\" a.py", "git commit -m 'a > b'",
                        "git add -A && git commit -m x && git push -u origin b",
                        "git rebase origin/main", "git apply --check p.diff",
                        "cat <<'EOF'\nsed -i x f\necho a > b.py\nEOF", "sed -n 1p a.py",
                        "cat > /tmp/w/brief.md <<'EOF'\nx\nEOF", "echo x > $TMPDIR/a.py",
                        "python3 -c \"print(open('a.py').read())\"", "cp a.py /tmp/a.py",
                        "ls 2>/dev/null | tee /dev/stderr", "cat f >&2", "patch --dry-run -p1"):
            self.assertFalse(usage.bash_change(command), command)
        for command in ("sed -i s/a/b/ f", "sed -ni 1p f", "sed -i.bak s/a/b/ f",
                        "sed --in-place s/a/b/ f", "ls; sed -i s/a/b/ f", "echo x >> a.py",
                        "echo x>a.py", "echo x &> a.py", "cat f >&a.py", "A=1 sed -i x f",
                        "timeout 9 sed -i x f", "find . -name '*.py' | xargs sed -i s/a/b/",
                        "patch -p1 < /tmp/p.diff", "mv /tmp/a.py src/a.py", "cp -t src a.py",
                        "python3 -c \"open('r.md', 'a').write('x')\"",
                        "py -c \"open('r.md', mode='wb')\""):
            self.assertTrue(usage.bash_change(command), command)

    def test_variables_temp_forms_perl_sudo_and_redirects(self):
        """Plugin 0.9.29: what the 0.9.28 rules judged wrongly."""
        for command in ("S=/tmp/x; cat > \"$S/a.py\"", "export S=/tmp/x && cat > $S/a.py",
                        "A=/tmp; B=$A/y; echo x > \"${B}/z.py\"",
                        "echo x > ${TMPDIR:-/tmp}/a.py", "echo x > ${TMP-/tmp}/a.py",
                        "echo x > 'C:\\Temp\\a.py'", "echo x > 'c:/tmp/a.py'",
                        "echo x > \"C:\\Users\\u\\AppData\\Local\\Temp\\a.py\"",
                        "cp a.py /c/Users/u/appdata/local/TEMP/a.py",
                        "perl -Mstrict -ne 'print' f", "perl -MList::Util=sum -lane 'print' f",
                        "perl -e 'print' -- -i", "perl script.pl -i",
                        "sudo -u user grep -i x f"):
            self.assertFalse(usage.bash_change(command), command)
        for command in ("S=src; cat > $S/a.py", "cat > \"$S/a.py\"",
                        "D=$(mktemp -d); cat > $D/a.py", "S=/tmp cat > $S/a.py",
                        "S=/tmp; S=src; echo x > $S/a.py", "perl -pi -e s/a/b/ f",
                        "perl -i.bak -pe s/a/b/ f", "perl -w -i -pe s/a/b/ f",
                        "perl -e 'x' -i f", "sudo -u user sed -i s/a/b/ f",
                        "sudo -g staff -- sed -i s/a/b/ f", "gsed -i s/a/b/ f", "> f.py",
                        "exec > f.py", "cd /r && >> a.py"):
            self.assertTrue(usage.bash_change(command), command)

    def test_its_own_green_only_with_the_test_after_the_change(self):
        for n, (command, own) in enumerate((
                ("sed -i s/a/b/ a.py && pytest", True),
                ("pytest && sed -i s/a/b/ a.py", False),
                ("sed -i s/pytest/x/ a.py", False),
                ("sed -i s/a/b/ a.py; pytest > t.log 2>&1; echo $?", True),
                ("pytest -q && sed -i s/a/b/ a.py && echo > b.py && pytest -q", True),
                ("sed -i s/a/b/ a.py && pytest -q && echo > b.py", False),
                ("python3 - <<'EOF'\nopen('a.py', 'w')\nEOF\npython3 -m pytest -q", True),
                ("pytest -q; python3 -c \"open('a.py', 'w')\"", False),
                ("sed -i s/a/b/ a.py; pytest -q > results.txt", True),
                ("pytest -q > results.txt; sed -i s/a/b/ a.py", False))):
            name = "o%d" % n
            out = self.green(other(0), ask(1, "q1", 100, 10, ("c1", "Bash", {"command": command})),
                             reply(2, "c1", "0"), ask(3, "q2", 200, 20), name=name)
            self.assertEqual(out, ["after green | %s | %s" % (
                name, "1 of 2 | 1 | 0 | 20 | 200" if own else "none")], command)

    def errors(self, *groups, name="m1", extra=()):
        return self.out(*groups, flag="--streaks", kind="errors", name=name, extra=extra)

    def test_error_signatures(self):
        def fail(at, key, tool, said):
            return ask(at, "q" + key, 100, 5, (key, tool, {"command": key})) \
                + reply(at + 1, key, said, error=True)
        out = self.errors(
            other(0),
            fail(10, "a", "Bash", "Error: /s/a.py line 12 not found"),
            fail(20, "b", "Bash", "Error: /x/y/b.py line 99 not found\nmore"),  # a repeat
            fail(30, "c", "Read", "File 'abc' missing"),
            fail(40, "d", "Bash", "Permission denied"),
            fail(50, "e", "Read", 'File "def" missing'),  # a repeat, not consecutive
            fail(60, "f", "Bash", "id deadbeef12 failed"),
            fail(70, "g", "Bash", "id 0123abcd99 failed"),  # a repeat
            fail(80, "h", "Grep", "Error: /s/a.py line 12 not found"),  # another tool
            ask(90, "qz", 100, 5))
        # Requests after the first repeat's result (at 21): qc ... qh and qz.
        self.assertEqual(out, ["errors | m1 | 8 | 5 | 3 | 7"])
        self.assertNotIn("secret", " ".join(lines(SESSION, "m1", "--streaks")))
        self.assertEqual(self.errors(other(0), fail(10, "a", "Bash", "x"),
                                     fail(20, "b", "Bash", "y"), name="m2"),
                         ["errors | m2 | 2 | 2 | 0 | 0"])
        self.assertEqual(usage.signature("Bash", "at 0x1f2e3d4c: 'q' in C:\\x\\y.py, 42"),
                         ("Bash", "at H: Q in P, N"))

    def test_since_bounds_them(self):
        groups = (other(0), ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/s/a.py"})),
                  reply(2, "e1", "boom", error=True),
                  ask(3, "q2", 200, 20, ("e2", "Edit", {"file_path": "/s/a.py"})),
                  reply(4, "e2", "boom", error=True),
                  ask(5, "q3", 300, 30, ("e3", "Edit", {"file_path": "/s/a.py"})),
                  reply(6, "e3", "ok"), ask(7, "q4", 400, 40, self.TEST), reply(8, "t1", "OK"),
                  ask(9, "q5", 500, 50))
        self.agent(self.new, "m1", None, groups)
        flags = ("--streaks", "--tools", "--prefix", "--after-green")
        self.assertEqual(lines(SESSION, "m1", *flags)[1:], [
            "streaks | m1 | 0 | 0 | none", "errors | m1 | 2 | 1 | 1 | 3",
            "tools | m1 | Edit | 3 | 10 | 2 | 32", "tools | m1 | Bash | 1 | 2 | 0 | 2",
            "bash | m1 | python3 | 1 | 2 | 2", "reads | m1 | 0 | 0 | 0 | 0 | 0 | 0",
            "map | m1 | 0 | 0 | 0", "waits | m1" + QUIET,
            "prefix | m1 | 100 | 1500 | 33.3", "after green | m1 | 4 of 5 | 1 | 0 | 50 | 500"])
        self.assertEqual(lines(SESSION, "m1", *flags, "--since", stamp(3))[1:], [
            "streaks | m1 | 0 | 0 | none", "errors | m1 | 1 | 1 | 0 | 0",
            "tools | m1 | Edit | 2 | 6 | 1 | 16", "tools | m1 | Bash | 1 | 2 | 0 | 2",
            "bash | m1 | python3 | 1 | 2 | 2", "reads | m1 | 0 | 0 | 0 | 0 | 0 | 0",
            "map | m1 | 0 | 0 | 0", "waits | m1" + QUIET,
            "prefix | m1 | 200 | 1400 | 57.1", "after green | m1 | 3 of 4 | 1 | 0 | 50 | 500"])

    def test_unknown_transcript_all_flags(self):
        self.assertEqual(lines(SESSION, "zz", "--streaks", "--tools", "--prefix",
                               "--after-green"), [
            "usage | zz | unknown" + UNKNOWN,
            "streaks | zz | unknown | unknown | unknown",
            "errors | zz | unknown | unknown | unknown | unknown",
            "tools | zz | unknown | unknown | unknown | unknown | unknown",
            "bash | zz | unknown | unknown | unknown | unknown",
            "reads | zz | unknown | unknown | unknown | unknown | unknown | unknown",
            "map | zz | unknown | unknown | unknown", "waits | zz" + " | unknown" * 8,
            "prefix | zz | unknown | unknown | unknown", "after green | zz | unknown",
            "large | zz | unknown | unknown | unknown | unknown"])

    def test_without_the_flags_the_lines_are_unchanged(self):
        self.agent(self.new, "m1", None, (other(0), ask(1, "q1", 100, 10, self.TEST),
                                          reply(2, "t1", "OK")))
        self.assertEqual(lines(SESSION), [ORCHESTRATOR,
                                          "usage | m1 | unknown | model-a | 1 | 100 | 0 | 0 | "
                                          "0 | 10 | 110 | 0 | 0 | 2 | 0 | 0 | 0", REVIEWER,
                                          IMPLEMENTER, UNTIMED])
        env = dict(os.environ, CLAUDE_CONFIG_DIR=self.config)
        p = subprocess.run([sys.executable, "-I", "-B", SCRIPT, SESSION, "a1", "--prefix",
                            "--after-green"], capture_output=True, env=env, cwd=self.tmp)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual(p.stdout.decode("ascii").splitlines()[0], IMPLEMENTER)


class Release0930Test(Fixture):
    """Plugin 0.9.30: map calls through a variable, Bash re-reads, and the 0.9.29 review notes
    (tee of a test run, echoed test words, `/c/temp/`, wrapper option values, `perl -V:i`,
    bounded variable expansion)."""

    def out(self, *groups, flag="--tools", kind="map", name="v1"):
        self.agent(self.new, name, "manager-plugin:worker", groups)
        return [line for line in lines(SESSION, name, flag) if line.startswith(kind + " ")]

    def test_map_calls_through_a_variable(self):
        for command, query in (
                ('CM="py -3 /x/codemap.py"; $CM query y', True),
                ('CM="py -3 /x/codemap.py" ; "$CM" explore z', False),
                ("CM=/x/codemap.py; python3 \"$CM\" explore z", False),
                ('CM="python3 /x/codemap.py"\n${CM} mentions f', True),
                ("export CM=/x/codemap.py && python3 $CM calls f", False),
                ("CM=/x/codemap.py", None),  # assigned, never run
                ("echo $CM query", None),  # not assigned in this command
                ("python3 /x/codemap.py build; python3 /x/codemap.py query x", True),
                ("python3 /x/codemap.py query x; python3 /x/codemap.py build", True)):
            self.assertEqual(usage.mapped(command), query, command)
        out = self.out(bash(10, "b1", 'CM="py -3 /x/codemap.py"; $CM query y'),
                       bash(11, "b2", 'CM="py -3 /x/codemap.py"; "$CM" explore z'),
                       bash(12, "b3", "python3 /x/codemap.py build && "
                                      "python3 /x/codemap.py check"))  # one call, not two
        self.assertEqual(out, ["map | v1 | 1 | 2 | 0"])

    def test_bash_re_reads_unchanged(self):
        out = self.out(
            bash(10, "b1", "cat src/a.py", "x"), bash(11, "b2", "cat src/a.py", "x"),  # again
            bash(12, "b3", "sed -n '1,9p' src/a.py", "x"),  # another range: no re-read
            bash(13, "b4", "sed -n '1,9p' src/a.py", "x"),  # a re-read
            used(14, "e1", "Edit", {"file_path": "/r/src/a.py"}),  # a change of a.py
            bash(15, "b5", "cat src/a.py", "x"), bash(16, "b6", "tail -5 run.log", "x"),
            bash(17, "b7", "echo more >> run.log"),  # a Bash write to it
            bash(18, "b8", "tail -5 run.log", "x"), bash(19, "b9", "cat src/a.py", "x"),
            bash(20, "b10", "git stash"),  # every path may have changed
            bash(21, "b11", "cat src/a.py", "x"), bash(22, "b12", "head -n 3 b.py", "x"),
            used(23, "w1", "Write", {"file_path": "/r/b.py"}),
            bash(24, "b13", "head -n 3 b.py", "x"), kind="reads")
        # b2, b4, b9 are re-reads; b5 (after Edit), b8 (after the append), b11 (after
        # git stash) and b13 (after Write) are not.
        self.assertEqual(out, ["reads | v1 | 0 | 0 | 0 | 11 | 11 | 3"])

    def test_read_paths(self):
        for command, paths in (("cat /s/a.py", ["/s/a.py"]), ("head -n 5 a.py", ["a.py"]),
                               ("sed -n '1,5p' a.py", ["a.py"]),
                               ("sed -n -e 1p a.py b.py", ["a.py", "b.py"]),
                               ("tail -20 x.log 2>/dev/null", ["x.log"]), ("cat < f", ["f"]),
                               ("cd /r && nl a.py | head", ["a.py"])):
            self.assertEqual(usage.read_paths(command), paths, command)

    def test_tee_of_a_test_run_is_its_own_green(self):
        self.assertTrue(usage.tested_after("sed -i s/a/b/ a.py && pytest | tee out.txt"))
        self.assertFalse(usage.tested_after("pytest | tee out.txt; sed -i s/a/b/ a.py"))
        self.assertTrue(usage.bash_change("cat a | tee out.txt"))

    def test_echoed_test_words_are_no_test_run(self):
        self.assertFalse(usage.tested_after('echo "import pytest" > test_x.py'))
        result = {"error": False, "tail": "x"}
        for command, passed in (('echo "import pytest" > test_x.py', False),
                                ("printf 'pytest' > notes.md", False),
                                ("cd x && python3 -m pytest -q", True),
                                ("make test | tail", False)):  # 0.9.41: no pass summary shown
            event = {"name": "Bash", "input": {"command": command}}
            self.assertEqual(usage.green(event, result), passed, command)

    def test_git_bash_temp_and_wrapper_option_values(self):
        self.assertFalse(usage.bash_change("echo x > /c/temp/a.py"))
        self.assertFalse(usage.bash_change("echo x > /C/Tmp/a.py"))
        self.assertTrue(usage.bash_change("echo x > /c/src/a.py"))
        self.assertEqual([run[0] for run, _ in usage.simple("env -u X sed -i s/a/b/ f")],
                         ["sed"])
        self.assertEqual([run[0] for run, _ in usage.simple("xargs -I {} cp {} /r/src")],
                         ["cp"])
        self.assertEqual([run[0] for run, _ in usage.simple("env -C /r -u X tee f")], ["tee"])
        self.assertFalse(usage.bash_change("perl -V:i"))
        self.assertTrue(usage.bash_change("perl -w -i -pe s/a/b/ f"))

    def test_adversarial_commands_stay_quick(self):
        many = "; ".join("A%d=x" % n for n in range(16000)) + "; cat > $A1/a.py"
        double = "A=xx; " + "; ".join(["A=$A$A"] * 60) + "; cat > $A/a.py"
        glued = " ".join("A%d=x" % n for n in range(16000)) + " cat f"
        started = time.monotonic()
        usage.bash_change(many)
        usage.bash_change(double)
        usage.bash_read(glued)
        usage.mapped(many + "; python3 /x/codemap.py query y")
        self.assertLess(time.monotonic() - started, 10)
        values = usage.assign(["A=" + "x" * (usage.MAX_VALUE + 1)], {})
        self.assertNotIn("A", values)


class Release0931Test(Fixture):
    """Plugin 0.9.31: a bare `Exit code N` first line is no error signature, and the 0.9.30
    review notes on Bash re-reads (a read's own later change, `../` paths, `cd x && cat f`) and
    on map words through a variable."""

    def out(self, *groups, flag="--tools", kind="reads", name="w1"):
        self.agent(self.new, name, "manager-plugin:worker", groups)
        return [line for line in lines(SESSION, name, flag) if line.startswith(kind + " ")]

    def test_bare_exit_code_is_no_signature(self):
        def fail(at, key, command, said):
            return ask(at, "q" + key, 100, 5, (key, "Bash", {"command": command})) \
                + reply(at + 1, key, said, error=True)
        out = self.out(
            other(0),
            fail(10, "a", "pytest -q", "Exit code 1\nE   ImportError: no module x"),
            fail(20, "b", "pytest -q", "Exit code 2\n\nNameError: y is not defined"),
            fail(30, "c", "npm test", "Exit code 1\nE   ImportError: no module x"),  # another word
            fail(40, "d", "cd /r && pytest -x", "Exit code 1\nE   ImportError: no module x"),
            fail(50, "e", "git push", "Exit code 128"), fail(60, "f", "git pull", "Exit code 1"),
            fail(70, "g", "make", "make: *** [all] Error 2"),
            fail(80, "h", "make -k", "make: *** [all] Error 3"),  # a repeat: no bare first line
            ask(90, "qz", 100, 5), flag="--streaks", kind="errors")
        # d repeats a (`pytest` and the same line, digits and names aside); f repeats e (`git`,
        # no line after); h repeats g. Requests after the first repeat's result (at 41): qe..qz.
        self.assertEqual(out, ["errors | w1 | 8 | 5 | 3 | 5"])
        self.assertEqual(usage.signature("Bash", "Exit code 1", "Error: 'x' at /a/b.py:3",
                                         "timeout 60 /usr/bin/python3 t.py"),
                         ("Bash", "pythonN Error: Q at P:N"))
        self.assertEqual(usage.signature("Bash", "Exit code 1"), ("Bash", "Exit code N"))
        self.assertEqual(usage.signature("Bash", "Exit code 1 and more"),
                         ("Bash", "Exit code N and more"))  # not bare: as before

    def test_a_traceback_is_signed_by_its_exception(self):
        """Plugin 0.9.33: a Python traceback's first line says nothing either; its last line (the
        exception) signs it, so unrelated Python failures are no repeats."""
        def fail(at, key, said):
            return ask(at, "q" + key, 100, 5, (key, "Bash", {"command": "python3 t.py"})) \
                + reply(at + 1, key, said, error=True)
        tb = "Exit code 1\nTraceback (most recent call last):\n  File \"t.py\", line %d\n%s\n"
        out = self.out(
            other(0), fail(10, "a", tb % (3, "KeyError: 'x'")),
            fail(20, "b", tb % (9, "ValueError: bad")),
            fail(30, "c", tb % (5, "KeyError: 'y'")),  # repeats a: quotes and digits aside
            ask(40, "qz", 100, 5), flag="--streaks", kind="errors")
        self.assertEqual(out, ["errors | w1 | 3 | 2 | 1 | 1"])
        self.assertEqual(usage.signature("Bash", "Exit code 1", "Traceback (most recent call "
                                         "last):", "python3 t.py"),
                         ("Bash", "pythonN Traceback (most recent call last):"))  # no tail

    def test_a_reads_own_later_change(self):
        out = self.out(
            bash(10, "b1", "cat a.py; sed -i s/x/y/ a.py", "x"),
            bash(11, "b2", "cat a.py; sed -i s/x/y/ a.py", "x"),  # a.py changed since b1
            bash(12, "b3", "cat b.py && echo z >> b.py", "x"),
            bash(13, "b4", "cat b.py && echo z >> b.py", "x"),  # b.py changed since b3
            bash(14, "b5", "cat c.py; git stash", "x"),
            bash(15, "b6", "cat c.py; git stash", "x"),  # every path may have changed
            bash(16, "b7", "cat d.py; ls", "x"), bash(17, "b8", "cat d.py; ls", "x"))  # again
        self.assertEqual(out, ["reads | w1 | 0 | 0 | 0 | 8 | 8 | 1"])

    def test_parent_relative_paths_after_an_edit(self):
        out = self.out(
            bash(10, "b1", "cat ../src/a.py", "x"),
            used(11, "e1", "Edit", {"file_path": "/r/src/a.py"}),
            bash(12, "b2", "cat ../src/a.py", "x"),  # changed since b1: no re-read
            bash(13, "b3", "cat ./../../src/a.py", "x"),
            used(14, "e2", "Edit", {"file_path": "C:\\r\\src\\a.py"}),
            bash(15, "b4", "cat ./../../src/a.py", "x"))  # changed since b3
        self.assertEqual(out, ["reads | w1 | 0 | 0 | 0 | 4 | 4 | 0"])
        self.assertTrue(usage.same_file("/r/src/a.py", "../src/a.py"))
        self.assertTrue(usage.same_file("/r/src/a.py", "lib/../src/a.py"))
        self.assertFalse(usage.same_file("/r/src/a.py", "../src/b.py"))
        self.assertFalse(usage.same_file("/r/src/a.py", ".."))

    def test_cd_then_read_is_a_read_in_that_folder(self):
        self.assertEqual(usage.cd_dir("cd /r/x && cat f"), "/r/x")
        self.assertEqual(usage.cd_dir("cd /r && cd x && cat f"), "/r/x")
        self.assertEqual(usage.cd_dir("cd - && cat f"), "")
        self.assertEqual(usage.cd_dir("cat f"), "")
        self.assertEqual(usage.placed("f", "/r/x"), "/r/x/f")
        self.assertEqual(usage.placed("/s/f", "/r/x"), "/s/f")
        out = self.out(
            bash(10, "b1", "cd /r/x && cat f.py", "x"),
            used(11, "e1", "Edit", {"file_path": "/r/y/f.py"}),  # another folder's f.py
            bash(12, "b2", "cd /r/x && cat f.py", "x"),  # a re-read
            used(13, "e2", "Edit", {"file_path": "/r/x/f.py"}),
            bash(14, "b3", "cd /r/x && cat f.py", "x"),  # changed: no re-read
            bash(15, "b4", "cd /r/x && sed -i s/a/b/ f.py"),
            bash(16, "b5", "cd /r/x && cat f.py", "x"))  # changed by b4: no re-read
        self.assertEqual(out, ["reads | w1 | 0 | 0 | 0 | 4 | 4 | 1"])

    def test_cd_to_a_variable_is_unknown(self):
        """`cd "$D"` (or a backtick, `$(...)`) names no known folder: the read keeps the path as
        written, so an Edit of any folder's `f.py` is its change, as before 0.9.31."""
        for target in ('"$D"', "$D/sub", "$(pwd)", "`pwd`", "/r/${X}"):
            self.assertEqual(usage.cd_dir("cd %s && cat f.py" % target), "", target)
        self.assertEqual(usage.cd_dir('cd /r && cd "$D" && cat f'), "")
        out = self.out(
            bash(10, "b1", 'cd "$D" && cat f.py', "x"),
            used(11, "e1", "Edit", {"file_path": "/real/dir/f.py"}),
            bash(12, "b2", 'cd "$D" && cat f.py', "x"))  # changed: no re-read
        self.assertEqual(out, ["reads | w1 | 0 | 0 | 0 | 2 | 2 | 0"])

    def test_any_word_naming_the_script_through_a_variable(self):
        for command in ("S=/x/codemap.py; grep -n def $S", "S=/x/codemap.py; sed -n 1,5p $S",
                        "S=/x/codemap.py; echo $S"):
            self.assertIs(usage.mapped(command), False, command)  # other map calls
        self.assertIsNone(usage.mapped("S=/x/codemap.py"))



def talk(at, key, words, *uses):
    """A request whose text is `words`, with the tool calls `uses` as `ask` takes them."""
    record = ask(at, key, 100, 5, *uses)[0]
    record["message"]["content"].insert(0, {"type": "text", "text": words})
    return [record]


def note(at):
    """A harness task notification: the prompt that wakes an agent after a background job."""
    return other(at, message={"role": "user", "content": "<task-notification>\n<task-id>x9"
                                                         "</task-id>\n</task-notification>"})


def rooted(group, root="/r"):
    """The records of a group stamped with the working folder `root`."""
    for record in group:
        record["cwd"] = root
    return group


class Release0941Test(Fixture):
    """Plugin 0.9.41: the `waits` line, after-green fixes (outside the repository, background
    launches, hidden statuses, log reads, wrapper scripts) and error signatures."""

    def out(self, *groups, flag="--tools", kind="waits", name="n1"):
        self.agent(self.new, name, "manager-plugin:worker", groups)
        return [line for line in lines(SESSION, name, flag) if line.startswith(kind + " ")]

    def test_notification_wakes_and_wake_only_requests(self):
        launch = {"command": "make all > b.log 2>&1", "run_in_background": True}
        out = self.out(
            other(0), ask(1, "q1", 100, 5, ("b1", "Bash", launch)), reply(2, "b1", "started"),
            ask(3, "q2", 100, 5),
            note(10), talk(11, "q3", "Still running.", ("r0", "Read", {"file_path": "/w/a"})),
            reply(12, "r0", "x"), talk(13, "q4", "Waiting for the build."),  # wake-only: 2
            note(20), talk(21, "q5", "Waiting.", ("c1", "Bash", {"command": "sed -i x a.py"})),
            reply(22, "c1", ""), talk(23, "q6", "Fixed."),  # an edit: no wake-only
            note(30), talk(31, "q7", "The build finished."),  # no waiting text
            note(40), talk(41, "q8", "waiting", ("r1", "Read", {"file_path": "/w/a"})),
            reply(42, "r1", "x"), talk(43, "q9", "waiting", ("r2", "Read", {"file_path": "/w/b"})),
            reply(44, "r2", "x"), talk(45, "q10", "waiting", ("r3", "Read", {"file_path": "/c"})),
            reply(46, "r3", "x"), talk(47, "q11", "still waiting"),  # 4 requests: too many
            note(60), talk(61, "q12", "Not done yet; waiting.",
                            ("h1", "SubagentHandback", {"message": "x"})),  # a hand-back
            other(70), talk(71, "q13", "waiting"))  # a prompt, no notification: no wake
        self.assertEqual(out, ["waits | n1 | 5 | 2 | 0 | 0 | 0 | 0 | 0 | 0"])

    def test_poll_commands_and_marker_waits(self):
        marker = "timeout 540 sh -c 'until grep -qx END run.log; do sleep 15; done'"
        ready = "timeout 30 sh -c 'until curl -sf localhost:1; do sleep 1; done'"
        out = self.out(
            bash(10, "b1", "until [ -s r.txt ]; do sleep 20; done"),  # a poll
            bash(11, "b2", marker),  # a marker wait: no poll
            bash(12, "b3", marker + " &"),  # detached: a poll
            used(13, "b4", "Bash", {"command": "until grep -q x f; do sleep 30; done",
                                    "run_in_background": True}),  # a background wait
            used(14, "b5", "Bash", {"command": marker, "run_in_background": True}),
            used(15, "b6", "Bash", {"command": "make all > b.log 2>&1",
                                    "run_in_background": True}),  # real work
            bash(16, "b7", ready),  # a readiness wait: neither
            used(17, "p1", "PowerShell", {"command": "while ($true) { Start-Sleep 5 }"}),
            bash(18, "b8", "pytest -q"))
        self.assertEqual(out, ["waits | n1 | 0 | 0 | 3 | 1 | 2 | 0 | 0 | 0"])

    def test_resume_nudge_blocks_resends_and_fresh_dispatches(self):
        import resume_nudge
        said = "PreToolUse:SendMessage hook error: " + resume_nudge.LINE.format(
            agent="a9", age="10 minutes ago", size=160000, life="5 minutes")

        def send(at, key, to, message, content="queued", error=None):
            return used(at, key, "SendMessage", {"to": to, "message": message}, content, error)
        out = self.out(
            send(10, "s1", "a9", "go on", said, error=True),  # a block
            send(30, "s2", "a9", "go on"),  # its resend, 19 s after the block
            send(100, "s3", "b8", "fix", said, error=True),  # a block
            used(110, "d1", "Agent", {"prompt": "fix"}, "started"),  # then a fresh agent
            send(300, "s4", "b8", "fix"),  # the same message 199 s later: no resend
            send(400, "s5", "c7", "x", "No such agent", error=True),  # no nudge: no block
            send(500, "s6", "d6", "y", said, error=True),  # a block, nothing after
            send(510, "s7", "d6", "z"))  # another message: no resend
        self.assertEqual(out, ["waits | n1 | 0 | 0 | 0 | 0 | 0 | 3 | 1 | 1"])

    TEST = ("t1", "Bash", {"command": "python3 -m unittest discover -s x -q"})

    def test_writes_outside_the_repository_are_no_change(self):
        def run(name, *later):
            return self.out(
                rooted(other(0)),
                rooted(ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/r/src/a.py"}))),
                rooted(reply(2, "e1", "ok")), rooted(ask(3, "q2", 200, 20, self.TEST)),
                rooted(reply(4, "t1", "OK")), rooted(ask(5, "q3", 300, 30, *later)),
                rooted(reply(6, later[0][0], "ok")), rooted(ask(7, "q4", 400, 40)),
                flag="--after-green", kind="after green", name=name)
        self.assertEqual(run("o1", ("w1", "Write", {"file_path": "/w/notes/report.md"})),
                         ["after green | o1 | 2 of 4 | 2 | 1 | 70 | 700"])
        self.assertEqual(run("o2", ("c1", "Bash", {"command": "cat > /w/b.md <<'EOF'\nx\nEOF"})),
                         ["after green | o2 | 2 of 4 | 2 | 1 | 70 | 700"])
        self.assertEqual(run("o3", ("w1", "Write", {"file_path": "/r/src/b.py"})),
                         ["after green | o3 | none"])
        for path, root, out in (("/w/a.md", "/r", True), ("/r/a.md", "/r", False),
                                ("a.md", "/r", False), ("/rr/a.md", "/r", True),
                                ("/r/../w/a.md", "/r", True), ("C:\\R\\a.py", "c:\\r", False),
                                ("D:\\w\\a.py", "C:\\r", True), ("/w/a.md", None, False),
                                ("~/a.md", "/r", False), ("$D/a.md", "/r", False)):
            self.assertEqual(usage.outside(path, root), out, (path, root))
        self.assertFalse(usage.bash_change("cat > /w/a.md <<'EOF'\nx\nEOF", "/r"))
        self.assertFalse(usage.bash_change("cp a.py /w/b.py", "/r"))
        self.assertTrue(usage.bash_change("cat > /r/a.md", "/r"))
        self.assertTrue(usage.bash_change("echo x > notes.md", "/r"))
        self.assertTrue(usage.bash_change("cat > /w/a.md"))  # no root: as before

    def check(self, command, end, error=False, background=False):
        given = {"command": command}
        if background:
            given["run_in_background"] = True
        rest = [line for line in end if line.strip()]
        return usage.green({"name": "Bash", "input": given},
                           {"error": error, "tail": rest[-1] if rest else "", "end": rest,
                            "failed": usage.failing("\n".join(end))})

    def test_a_background_launch_is_never_green(self):
        self.assertFalse(self.check("pytest -q", ["3 passed"], background=True))
        self.assertFalse(self.check("pytest -q > t.log 2>&1; echo $?", ["0"], background=True))
        self.assertTrue(self.check("pytest -q", ["3 passed"]))

    def test_a_hidden_status_needs_a_pass_summary(self):
        for command, end, passed in (
                ("pytest -q | tail -5", ["== 3 passed in 0.1s =="], True),
                ("pytest -q | tail -5", ["x"], False),
                ("pytest -q 2>&1 | head -20", ["1 failed, 2 passed"], False),
                ("pytest -q 2>&1 | tee o.txt | tail -3", ["2 passed, 1 error"], False),
                ("pytest -q; echo done", ["done"], False),
                ("pytest -q; echo done", ["3 passed", "done"], True),
                ("pytest -q\necho done", ["done"], False),
                ("python3 -m unittest -q 2>&1 | tail -3", ["Ran 5 tests in 0.1s", "", "OK"],
                 True),
                ("python3 -m unittest 2>&1 | tail -3", ["Ran 5 tests", "FAILED (errors=1)"],
                 False),
                ("cargo test | tail -3", ["test result: ok. 3 passed; 0 failed"], True),
                ("go test ./... | tail -3", ["ok  \texample.com/x\t0.01s"], True),
                ("go test ./... | tail -3", ["FAIL\texample.com/x\t0.01s"], False),
                ("pytest -q && echo ok", ["ok"], True),  # `&&`: the status is the test's
                ("pytest -q > t.log 2>&1; echo $?", ["0"], True),  # the logged form, as before
                ("pytest -q > t.log 2>&1; echo $?", ["1"], False)):
            self.assertEqual(self.check(command, end), passed, (command, end))
        self.assertTrue(usage.masked("pytest | tail"))
        self.assertTrue(usage.masked("pytest a; pytest b"))
        self.assertTrue(usage.masked("pytest a | tail -3 && pytest b"))
        self.assertFalse(usage.masked("pytest a && pytest b"))
        self.assertFalse(usage.masked("sed -i x a.py; pytest -q"))
        self.assertFalse(usage.masked("ls | tail; pytest -q"))
        self.assertFalse(usage.masked("pytest | grep x"))

    def test_reading_a_passing_log_is_green(self):
        log = "     1\tcollected 5 items\n     2\t===== 5 passed in 0.2s =====\n"
        out = self.out(
            other(0), ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/s/a.py"})),
            reply(2, "e1", "ok"), ask(3, "q2", 200, 20, ("r1", "Read", {"file_path": "/s/t.log"})),
            reply(4, "r1", log), ask(5, "q3", 300, 30),
            flag="--after-green", kind="after green")
        self.assertEqual(out, ["after green | n1 | 2 of 3 | 1 | 0 | 30 | 300"])
        read = {"name": "Read", "input": {"file_path": "/s/t.log"}}
        self.assertFalse(usage.green(read, {"error": False, "tail": "", "end": [
            "1\t2 passed, 1 failed"]}))
        self.assertTrue(self.check("tail -5 t.log", ["4 passed in 1s"]))
        self.assertFalse(self.check("tail -5 t.log", ["4 passed", "1 failed"]))
        self.assertFalse(self.check("tail -5 t.log", ["x"]))
        self.assertFalse(self.check("echo '3 passed'", ["3 passed"]))  # no read, no test

    def test_wrapper_scripts_are_test_runs(self):
        for run, found in ((["bash", "scripts/validate.sh"], True), (["sh", "run_tests.sh"], True),
                           (["pwsh", "-File", "validate.ps1"], True),
                           (["python3", "test_x.py"], True), (["py", "-3", "validate.py"], True),
                           (["powershell.exe", "-File", "C:\\r\\run-tests.ps1"], True),
                           (["bash", "hooks/codemap-commit-check.sh"], False),
                           (["python3", "record_check.py"], False), (["./validate.sh"], False),
                           (["cat", "test.sh"], False), (["bash", "build.sh"], False)):
            self.assertEqual(usage.test_run(run), found, run)
        self.assertTrue(self.check("bash scripts/validate.sh", ["done"]))
        self.assertTrue(usage.tested_after("sed -i s/a/b/ a.py && bash scripts/validate.sh"))

    def test_error_signatures_keep_the_basename(self):
        def fail(at, key, tool, said, **given):
            return ask(at, "q" + key, 100, 5, (key, tool, given)) \
                + reply(at + 1, key, said, error=True)
        missing = "File does not exist. Note: your current working directory is /r."
        big = "File content (30000 tokens) exceeds maximum allowed tokens (25000)."
        lost = "Exit code 2\nls: cannot access '%s': No such file or directory"
        out = self.out(
            other(0),
            fail(10, "a", "Read", missing, file_path="/s/a.py"),
            fail(20, "b", "Read", missing, file_path="/s/b.py"),  # another file
            fail(30, "c", "Read", missing, file_path="/t/a.py"),  # a.py again: a repeat
            fail(40, "d", "Read", big, file_path="/s/big1.json"),
            fail(50, "e", "Read", big, file_path="/s/big2.json"),  # another file
            fail(60, "f", "Bash", lost % "/s/c.py", command="ls /s/c.py"),
            fail(70, "g", "Bash", lost % "/s/d.py", command="ls /s/d.py"),  # another file
            fail(80, "h", "Bash", lost % "/t/c.py", command="ls /t/c.py"),  # c.py again
            ask(90, "qz", 100, 5), flag="--streaks", kind="errors")
        # Requests after the first repeat's result (at 31): qd ... qh and qz.
        self.assertEqual(out, ["errors | n1 | 8 | 6 | 2 | 6"])
        self.assertEqual(usage.signature("Read", missing, path="/s/a.py"),
                         ("Read", "File does not exist. Note: your current working directory "
                                  "is P a.py"))
        self.assertEqual(usage.signature("Read", missing, path="C:\\s\\a.py")[1][-5:],
                         " a.py")

    def test_exit_code_signed_by_the_last_line(self):
        def fail(at, key, said):
            return ask(at, "q" + key, 100, 5, (key, "Bash", {"command": "make lint"})) \
                + reply(at + 1, key, said, error=True)
        out = self.out(
            other(0), fail(10, "a", "Exit code 1\nrunning 3 checks\nFAILED: lint"),
            fail(20, "b", "Exit code 1\nrunning 3 checks\nFAILED: types\n\n"),  # another
            fail(30, "c", "Exit code 2\nrunning 4 checks\nFAILED: lint"),  # a repeat of a
            ask(40, "qz", 100, 5), flag="--streaks", kind="errors")
        self.assertEqual(out, ["errors | n1 | 3 | 2 | 1 | 1"])
        tb = ("Exit code 1\nTraceback (most recent call last):\n  File \"t.py\", line 3\n"
              "    raise KeyError('x')\nKeyError: 'x'\n    detail\n")
        self.assertEqual(usage.traceback_end(tb), "KeyError: 'x'")
        self.assertEqual(usage.traceback_end("Exit code 1\nplain"), "")
        self.assertEqual(usage.signature("Bash", "Exit code 1", "Traceback (most recent call "
                                         "last):", "python3 t.py", "detail", "KeyError: 'x'"),
                         ("Bash", "pythonN KeyError: Q"))


class FixRound0941Test(Fixture):
    """Plugin 0.9.41, review round 1: every test run's status, logs only, the cleaned last line,
    wake actions and the fresh-dispatch window."""

    out, check = Release0941Test.out, Release0941Test.check

    def test_an_earlier_hidden_test_run_is_not_green(self):
        for command, out in (("pytest a; pytest b", "1 failed, 2 passed\n3 passed"),
                             ("python3 -m unittest a; python3 -m unittest b",
                              "FAILED (failures=1)\nOK"),
                             ("pytest a | tail -3 && pytest b", "1 failed, 2 passed\n3 passed")):
            given = {"name": "Bash", "input": {"command": command}}
            result = {"error": False, "end": usage.shown(out), "tail": out.split("\n")[-1],
                      "failed": usage.failing(out)}
            self.assertFalse(usage.green(given, result), command)
        # A failure shown anywhere: never green, though the last lines pass.
        self.assertFalse(self.check("pytest a && pytest b", ["1 failed"] + ["x"] * 30
                                    + ["3 passed"]))
        self.assertTrue(self.check("pytest a; pytest b", ["2 passed", "3 passed"]))
        self.assertTrue(self.check("pytest -q > t.log 2>&1; echo $?", ["0"]))  # logged: as before
        self.assertTrue(usage.failing("     4\t1 failed, 2 passed\n"))
        self.assertFalse(usage.failing("3 passed\n<system-reminder>\n1 failed\n"))

    def test_only_a_log_read_is_green(self):
        def read(path, said="     1\t===== 5 passed in 0.2s =====\n"):
            return usage.green({"name": "Read", "input": {"file_path": path}},
                               {"error": False, "tail": "", "end": usage.shown(said),
                                "failed": usage.failing(said)})
        self.assertTrue(read("/s/t.log"))
        self.assertTrue(read("/s/run.OUT"))
        self.assertTrue(read("/s/results.txt"))
        self.assertFalse(read("/s/test_doc.py", '     1\tx = "5 passed"\n'))
        self.assertFalse(read("/s/notes.md", "     1\tthe suite: 12 passed\n"))
        self.assertFalse(read("/s/t.log", "     1\t1 failed\n     2\t5 passed\n"))
        self.assertTrue(self.check("tail -5 run.out", ["4 passed"]))
        self.assertFalse(self.check("tail -5 test_doc.py", ["4 passed"]))
        self.assertFalse(self.check("cat notes.md", ["4 passed"]))
        self.assertFalse(self.check("cat t.log notes.md", ["4 passed"]))

    def test_exit_code_signed_by_the_cleaned_last_line(self):
        def fail(at, key, said):
            return ask(at, "q" + key, 100, 5, (key, "Bash", {"command": "make lint"})) \
                + reply(at + 1, key, said, error=True)
        tip = "\n<system-reminder>\nA note.\n</system-reminder>\n"
        out = self.out(
            other(0), fail(10, "a", "Exit code 1\nFAILED: lint" + tip),
            fail(20, "b", "Exit code 1\nFAILED: types" + tip),  # another failure
            fail(30, "c", "Exit code 1\nFAILED: lint" + tip),  # a repeat of a
            ask(40, "qz", 100, 5), flag="--streaks", kind="errors")
        self.assertEqual(out, ["errors | n1 | 3 | 2 | 1 | 1"])

    def test_a_wake_that_dispatches_or_messages_acts(self):
        out = self.out(
            other(0), ask(1, "q1", 100, 5),
            note(10), talk(11, "q2", "Waiting for the verdict.",
                           ("d1", "Agent", {"prompt": "review"})),
            reply(12, "d1", "started"), talk(13, "q3", "waiting"),  # a dispatch: acts
            note(20), talk(21, "q4", "waiting", ("s1", "SendMessage", {"to": "a1",
                                                                     "message": "go"})),
            reply(22, "s1", "queued"),  # a message: acts
            note(30), talk(31, "q5", "waiting", ("t1", "Task", {"prompt": "x"})),
            reply(32, "t1", "started"),  # a Task: acts
            note(40), talk(41, "q6", "Still waiting."))  # wake-only: 1
        self.assertEqual(out, ["waits | n1 | 4 | 1 | 0 | 0 | 0 | 0 | 0 | 0"])

    def test_a_fresh_dispatch_only_within_ten_minutes_of_the_block(self):
        import resume_nudge
        said = "PreToolUse:SendMessage hook error: " + resume_nudge.LINE.format(
            agent="a9", age="10 minutes ago", size=160000, life="5 minutes")

        def send(at, key, to, message, content="queued", error=None):
            return used(at, key, "SendMessage", {"to": to, "message": message}, content, error)
        out = self.out(
            send(10, "s1", "a9", "go on", said, error=True),  # a block
            used(500, "d1", "Agent", {"prompt": "fix"}, "started"),  # 490 s later: fresh
            send(1000, "s2", "b8", "fix", said, error=True),  # a block
            used(1700, "d2", "Agent", {"prompt": "next phase"}, "started"),  # 700 s: not
            send(2000, "s3", "c7", "x", said, error=True),  # a block
            send(2100, "s4", "c7", "x2"),  # the next message to c7 first
            used(2200, "d3", "Agent", {"prompt": "y"}, "started"))  # after it: not
        self.assertEqual(out, ["waits | n1 | 0 | 0 | 0 | 0 | 0 | 3 | 0 | 1"])


class Release0944Test(Fixture):
    """Plugin 0.9.44 (the 0.9.41 review's notes): a filtered or excused test run, every command
    of a log read, and only a trailing system reminder cut."""

    check = Release0941Test.check

    def test_a_filtered_or_excused_test_run_needs_a_pass_summary(self):
        for command, end, passed in (
                ("pytest -q | grep -c passed", ["1"], False),
                ("pytest -q | wc -l", ["12"], False),
                ("pytest -q | grep -q passed && echo ok", ["ok"], False),
                ("python3 -m unittest 2>/dev/null || true", [], False),
                ("pytest -q || :", ["x"], False),
                ("pytest -q; true", [], False),
                ("pytest -q 2>&1 | tee o.txt | grep -v warn", ["done"], False),
                ("pytest -q | grep passed", ["== 5 passed in 0.1s =="], True),
                ("pytest -q || true", ["5 passed in 0.1s"], True),
                ("pytest -q | tee o.txt", ["x"], True),  # tee: the test's own output
                ("pytest -q && echo ok", ["ok"], True)):
            self.assertEqual(self.check(command, end), passed, (command, end))
        self.assertTrue(usage.filtered("pytest | grep x"))
        self.assertTrue(usage.filtered("pytest || true"))
        self.assertFalse(usage.filtered("pytest | tee out.txt"))
        self.assertFalse(usage.filtered("ls | grep x; pytest -q"))
        self.assertFalse(usage.filtered("pytest a && pytest b"))

    def test_a_test_run_in_a_subshell_counts_like_a_bare_one(self):
        """Fix round 1: the operator after a subshell's `)` ends its last command."""
        for command, end, passed in (
                ("(cd sub && pytest -q) || true", [], False),
                ("(pytest -q) | wc -l", ["12"], False),
                ("(cd sub && pytest -q) | grep -c passed", ["1"], False),
                ("(cd sub && pytest -q) | tail -1", ["x"], False),
                ("((pytest -q)) | wc -l", ["12"], False),
                ("(pytest a); pytest b", [], False),
                ("(cd sub && pytest -q) & wait", [], False),
                ("(cd sub && pytest -q) | tail -1", ["5 passed in 0.1s"], True),
                ("(cd sub && pytest -q) || true", ["5 passed in 0.1s"], True),
                ("(pytest -q) | wc -l", ["== 5 passed in 0.1s =="], True),
                ("(cd sub && pytest -q) | tail -1", ["1 failed, 5 passed"], False),
                ("(cd sub && pytest -q) && echo ok", ["ok"], True),
                ("(cd sub && pytest -q)", ["x"], True)):
            self.assertEqual(self.check(command, end), passed, (command, end))
        self.assertTrue(usage.filtered("(cd sub && pytest -q) || true"))
        self.assertTrue(usage.masked("(cd sub && pytest -q) | tail -1"))
        self.assertFalse(usage.filtered("(cd sub && pytest -q) | tee o.txt"))
        self.assertEqual(usage.pieces("(cd a && pytest) | wc")[1], (["pytest"], {}, "|"))

    def test_every_command_of_a_log_read(self):
        for command, end, passed in (
                ("tail -3 x.log && cat notes.md", ["suite: 12 passed"], False),
                ("tail -3 x.log; cat test_doc.py", ["suite: 12 passed"], False),
                ("cat x.log; echo '5 passed'", ["suite: 12 passed"], False),
                ("cat x.log | grep passed", ["5 passed"], False),
                ("tail -3 x.log && tail -3 y.out", ["5 passed"], True),
                ("cat x.log | tail -5", ["5 passed"], True),
                ("cd /w && tail -5 x.log 2>/dev/null", ["5 passed"], True)):
            self.assertEqual(self.check(command, end), passed, (command, end))
        self.assertFalse(usage.log_read("cat x.log | tail -5 notes.md"))

    def test_only_a_trailing_reminder_is_cut(self):
        said = ("3 passed in 0.1s\nE AssertionError: '<system-reminder>...'\n"
                "1 failed in 0.2s")
        self.assertTrue(usage.failing(said))
        self.assertEqual(usage.shown(said)[-1], "1 failed in 0.2s")
        given = {"name": "Bash", "input": {"command": "pytest b; pytest a"}}
        self.assertFalse(usage.green(given, {"error": False, "tail": "1 failed in 0.2s",
                                             "end": usage.shown(said),
                                             "failed": usage.failing(said)}))
        early = "<system-reminder>\nx\n</system-reminder>\n1 failed\n3 passed"
        self.assertTrue(usage.failing(early))  # closed, then output: not trailing
        tip = "3 passed\n<system-reminder>\n1 failed note\n</system-reminder>\n"
        self.assertFalse(usage.failing(tip))
        self.assertEqual(usage.shown(tip), ["3 passed"])


class Release0945Test(Fixture):
    """Plugin 0.9.45 (the 0.9.44 review's notes): a subshell's `)` merged with the operator
    after it, a redirection after `)`, and an after-green record with a redirection piece."""

    check = Release0941Test.check
    out = Release0941Test.out

    def test_a_merged_or_redirected_subshell_counts_like_a_bare_one(self):
        for command, end, passed in (
                ("(cd sub && pytest -q)|tail -1", ["x"], False),
                ("(cd sub && pytest -q)|tail -1", ["5 passed in 0.1s"], True),
                ("(cd sub && pytest -q)||true", [], False),
                ("(cd sub && pytest -q)||true", ["5 passed in 0.1s"], True),
                ("(cd sub && pytest -q) 2>&1 | tail -1", ["x"], False),
                ("(cd sub && pytest -q) 2>&1 | tail -1", ["5 passed in 0.1s"], True),
                ("(cd sub && pytest -q) 2>&1 | grep -c passed", ["1"], False),
                ("(cd sub && pytest -q) 2>&1 | grep -c passed", ["5 passed"], True),
                ("(cd sub && pytest -q)\necho done", ["done"], False),
                ("(cd sub && pytest -q)\necho done", ["5 passed in 0.1s", "done"], True),
                ("(cd a && pytest) && echo ok", ["ok"], True),
                ("(cd a && pytest) | tee o.txt", ["x"], True),
                ("(cd a && pytest)", ["x"], True)):
            self.assertEqual(self.check(command, end), passed, (command, end))
        for merged, bare in (("(cd sub && pytest -q)|tail -1", "pytest -q | tail -1"),
                             ("(cd sub && pytest -q)||true", "pytest -q || true"),
                             ("(cd sub && pytest -q) 2>&1 | tail -1", "pytest -q 2>&1 | tail -1"),
                             ("(cd sub && pytest -q) 2>&1 | grep -c passed",
                              "pytest -q 2>&1 | grep -c passed"),
                             ("(cd sub && pytest -q)\necho done", "pytest -q\necho done")):
            self.assertEqual(usage.pieces(merged)[1:], usage.pieces(bare), merged)
            self.assertEqual((usage.masked(merged), usage.filtered(merged)),
                             (usage.masked(bare), usage.filtered(bare)), merged)

    def test_only_a_redirection_joins_a_subshell(self):
        """0.9.45 fix round 1: after a `)`, only redirections (and their targets) join the last
        command; a `case` arm or the words after `$(...)` start a command as in 0.9.44."""
        self.assertTrue(usage.bash_change("case $x in a) sed -i s/a/b/ f.py ;; esac", "/r"))
        self.assertEqual(usage.pieces("case $x in a) sed -i s/a/b/ f.py ;; esac")[1],
                         (["sed", "-i", "s/a/b/", "f.py"], {}, ";;"))
        self.assertEqual([run for run, _, _ in usage.pieces("echo $(date) cp a.py b.py")],
                         [["echo", "$"], ["date"], ["cp", "a.py", "b.py"]])
        self.assertTrue(usage.bash_change("echo $(date) cp a.py b.py", "/r"))
        self.assertEqual(usage.pieces("(a) 2> e.txt > o.txt && b"),
                         [(["a", "2", ">", "e.txt", ">", "o.txt"], {}, "&&"), (["b"], {}, ";")])
        self.assertEqual(usage.pieces("(cd sub && pytest -q) 2>&1 | tail -1")[1],
                         (["pytest", "-q", "2", ">&", "1"], {}, "|"))

    def test_a_leading_redirection_is_skipped(self):
        self.assertTrue(usage.test_run([">", "o.log", "pytest", "-q"]))
        self.assertTrue(usage.test_run(["2", ">&", "1", "pytest"]))
        self.assertTrue(self.check("> o.log pytest -q && tail -1 o.log", ["5 passed in 0.1s"]))

    def test_a_redirection_alone_is_no_test_run(self):
        self.assertFalse(usage.test_run([">", "o.log", "2", ">&", "1"]))
        self.assertTrue(usage.test_run(["pytest", "-q", ">", "o.log"]))
        self.assertEqual(usage.pieces("(pytest -q) > o.log 2>&1"),
                         [(["pytest", "-q", ">", "o.log", "2", ">&", "1"], {}, ";")])
        for name, command in (("g1", "(pytest -q) > o.log 2>&1"), ("g2", "> o.log 2>&1")):
            out = self.out(
                other(0), ask(1, "q1", 100, 10, ("e1", "Edit", {"file_path": "/s/a.py"})),
                reply(2, "e1", "ok"), ask(3, "q2", 200, 20, ("t1", "Bash", {"command": command})),
                reply(4, "t1", "ok"), ask(5, "q3", 300, 30),
                flag="--after-green", kind="after green", name=name)
            self.assertEqual(len(out), 1, (command, out))


class Release0949Test(Fixture):
    """Plugin 0.9.49: `--tools` groups each agent's Bash calls by program in `bash` lines."""

    def bash(self, *groups, name="h1"):
        self.agent(self.new, name, "manager-plugin:worker", groups)
        return [line for line in lines(SESSION, name, "--tools")
                if line.startswith("bash ")]

    def test_by_program_after_assignments_cd_and_redirections(self):
        out = self.bash(
            other(0),
            ask(1, "q1", 100, 10, ("b1", "Bash", {"command": "A=1 B=2 pytest -q | tail -3"})),
            reply(2, "b1", "x" * 10),
            ask(3, "q2", 100, 10, ("b2", "Bash", {"command": "cd /w && /usr/bin/pytest -x"}),
                ("b3", "Bash", {"command": "> o.log 2>&1 git status"})),
            reply(4, "b2", "y" * 4), reply(4, "b3", "z" * 50),
            ask(5, "q3", 100, 10, ("g1", "Grep", {"pattern": "secret"})),
            reply(6, "g1", "w" * 99),
            ask(7, "q4", 100, 10))
        # carried: b1 by q2, q3, q4 (30); b2 by q3, q4 (8); b3 by q3, q4 (100)
        self.assertEqual(out, ["bash | h1 | git | 1 | 50 | 100",
                               "bash | h1 | pytest | 2 | 14 | 38"])
        self.assertNotIn("secret", "".join(lines(SESSION, "h1", "--tools")))

    def test_after_the_tools_lines_and_none_without_bash(self):
        self.agent(self.new, "h2", None, (bash(10, "b1", "ls -la", "abc"),))
        out = lines(SESSION, "h2", "--tools")
        self.assertEqual(out[1:4], ["tools | h2 | Bash | 1 | 3 | 0 | 0",
                                    "bash | h2 | ls | 1 | 3 | 0",
                                    "reads | h2 | 0 | 0 | 0 | 0 | 0 | 0"])
        self.assertEqual(self.bash(reading(10, "r1", "/a.py", "x"), name="h3"), [])

    def test_top_ten_then_other(self):
        groups = [other(0)]
        for n in range(13):  # prog0 is carried most ... prog12 least
            key = "b%d" % n
            groups += [ask(1 + 2 * n, "q%d" % n, 100, 10,
                           (key, "Bash", {"command": "prog%d arg" % n})),
                       reply(2 + 2 * n, key, "x" * (100 - n))]
        groups.append(ask(40, "qz", 100, 10))
        out = self.bash(*groups)
        self.assertEqual([line.split(" | ")[2] for line in out],
                         ["prog%d" % n for n in range(10)] + ["other"])
        rest = [(100 - n, (100 - n) * (13 - n)) for n in (10, 11, 12)]
        self.assertEqual(out[-1], "bash | h1 | other | 3 | %d | %d"
                         % (sum(r[0] for r in rest), sum(r[1] for r in rest)))

    def test_program_names(self):
        for command, name in (("cd /x && git status", "git"), ("cd a; ls", "ls"),
                              ("timeout 60 python3 x.py", "python3"), ("sudo -u a ls", "ls"),
                              ("(cd a && pytest)", "pytest"), ("2>&1 make", "make"),
                              ("", "unknown"), ("cd /x", "cd"), (">", "unknown"),
                              ("export A=1; npm test", "npm"), ("A=1; npm test", "npm"),
                              ("time pytest", "pytest"), ("export A=1 B=2 && time -p make", "make"),
                              ("export A; ls", "export"), ("export", "export"), ("time", "time"),
                              ("export A=1 | cat", "export"), ("time env B=2 make", "make"),
                              ("time > o.log pytest", "pytest"), ("time -p", "time")):
            self.assertEqual(usage.program({"name": "Bash", "input": {"command": command}}),
                             name, command)
        self.assertIsNone(usage.program({"name": "Read", "input": {"command": "ls"}}))
        self.assertIsNone(usage.program({"name": "Bash", "input": {}}))


class Release0956Test(Fixture):
    """Plugin 0.9.56: `large` lines (tool results over 8,000 characters, and Bash results of
    12,000 to 30,000) and `--gaps MIN` (the main conversation's long gaps and their cost)."""

    def test_large_results_by_tool(self):
        self.agent(self.new, "k1", "manager-plugin:worker", (
            other(0),
            ask(1, "q1", 100, 10, ("b1", "Bash", {"command": "make"}),
                ("b2", "Bash", {"command": "make"}), ("b3", "Bash", {"command": "make"}),
                ("r1", "Read", {"file_path": "/a.py"}), ("g1", "Grep", {"pattern": "x"})),
            reply(2, "b1", "x" * 9000), reply(2, "b2", "x" * 15000), reply(2, "b3", "x" * 40000),
            reply(2, "r1", [{"type": "text", "text": "y" * 8001}]), reply(2, "g1", "z" * 8000),
            ask(3, "q2", 100, 10)))
        self.agent(self.new, "k2", "manager-plugin:worker", (bash(10, "b9", "ls", "x" * 8000),))
        line = "large | k1 | 4 | 72001 | Bash:3:64000,Read:1:8001 | 1"
        self.assertIn(line, lines(SESSION, "k1", "--tools"))
        self.assertIn(line, lines(SESSION))  # the whole session: the normal report
        self.assertEqual([x for x in lines(SESSION, "k1") if x.startswith("large")], [])
        self.assertEqual([x for x in lines(SESSION, "k2", "--tools") if x.startswith("large")],
                         [])
        self.assertEqual([x for x in lines(SESSION) if x.startswith("large")], [line])

    def test_a_band_result_at_the_edges(self):
        self.agent(self.new, "k3", None, (
            bash(10, "b1", "a", "x" * 12000), bash(20, "b2", "b", "x" * 30000),
            bash(30, "b3", "c", "x" * 30001), bash(40, "b4", "d", "x" * 11999)))
        self.assertIn("large | k3 | 4 | 84000 | Bash:4:84000 | 2", lines(SESSION, "k3", "--tools"))

    def gaps(self, *args):
        self.write(self.new, "gap-session.jsonl", (
            other(0), request(5, "g1", 0, 0, 30000, 100, hour=30000),
            other(4000), request(4005, "g2", 0, 30000, 500, 100, hour=500),
            other(9000, kind="system", subtype="compact_boundary"),
            other(9005), request(9010, "g3", 0, 0, 50000, 100),
            other(9100), request(9105, "g4", 0, 50000, 10, 10),
            other(20000), request(20005, "g5", 0, 0, 50020, 10)))
        return [x for x in lines("gap-session", *args) if x.startswith("gap")]

    def test_gaps(self):
        every = [
            "gap | 2026-01-01T09:00:05Z | 3995 | 30100 | 30000 | 500 | 0 | warm | no compaction"
            " | other",
            "gap | 2026-01-01T10:06:45Z | 5000 | 30600 | 0 | 0 | 50000 | cold | compaction other"
            " | other",
            "gap | 2026-01-01T11:30:10Z | 90 | 50100 | 50000 | 0 | 10 | warm | no compaction"
            " | other",
            "gap | 2026-01-01T11:31:45Z | 10895 | 50020 | 0 | 0 | 50020 | cold | no compaction"
            " | other"]
        # since 0.9.58 a gap with a compaction in it is no gap of the band line
        summary = ("gaps over 3600 | under 40000 1 | 40000-100000 1 | 100000-200000 0 | "
                   "200000 and over 0")
        self.assertEqual(self.gaps("--gaps", "60"), every + [summary])
        self.assertEqual(self.gaps("--gaps", "3600"), every[:2] + every[3:] + [summary])
        self.assertEqual(self.gaps("--gaps", "99999"), [summary])
        self.assertEqual(self.gaps(), [])
        # The same warm/cold and compaction logic as the resumes: the compaction's is no resume.
        self.assertTrue(lines("gap-session")[0].endswith(" | 2 | 1 | 20005 | 0 | 0 | 1"))

    def test_what_cannot_be_read_is_unknown(self):
        summary = ("gaps over 3600 | under 40000 unknown | 40000-100000 unknown | "
                   "100000-200000 unknown | 200000 and over unknown")
        found = lines("no-such-session", "--gaps", "60")
        self.assertEqual([x for x in found if x.startswith("gap")], [summary])
        self.assertEqual(found[-1], "compactions over 3600 | auto unknown | manual unknown | "
                                    "idle unknown | other unknown")
        self.assertNotIn("large", " ".join(found))  # the plain report: no line to claim
        self.assertIn("large | orchestrator | unknown | unknown | unknown | unknown",
                      lines("no-such-session", "--tools"))
        self.assertIn("large | zz | unknown | unknown | unknown | unknown",
                      lines(SESSION, "zz", "--tools"))
        # a main transcript without timestamps: the gaps can't be known either
        self.write(self.new, "untimed-gaps.jsonl", (request(None, "u1", 0, 0, 10, 1),
                                                    request(None, "u2", 0, 10, 0, 1)))
        self.assertEqual([x for x in lines("untimed-gaps", "--gaps", "60")
                          if x.startswith("gap")], [summary])

    def test_bad_gaps(self):
        for bad in ("x", "-1", "nan", "inf"):
            with self.assertRaises(SystemExit) as raised, \
                    contextlib.redirect_stderr(io.StringIO()):
                usage.main([SESSION, "--gaps", bad])
            self.assertEqual(raised.exception.code, 2, bad)


def main_side(*groups):
    """Records of a main conversation as Claude Code writes them: `isSidechain` false."""
    for group in groups:
        for record in group:
            record["isSidechain"] = False
    return groups


class Release0957Test(Fixture):
    """Plugin 0.9.57: the `large` counts in the `usage` line (the run record's), and the
    all-sessions gap summary (`--gaps MIN --all`)."""

    def test_the_usage_line_ends_with_the_large_counts_in_order(self):
        self.agent(self.new, "k1", "manager-plugin:worker", (
            other(0),
            ask(1, "q1", 100, 10, ("b1", "Bash", {"command": "make"}),
                ("b2", "Bash", {"command": "make"}), ("b3", "Bash", {"command": "make"}),
                ("r1", "Read", {"file_path": "/a.py"}), ("g1", "Grep", {"pattern": "x"})),
            reply(2, "b1", "x" * 9000), reply(2, "b2", "x" * 15000), reply(2, "b3", "x" * 40000),
            reply(2, "r1", [{"type": "text", "text": "y" * 8001}]), reply(2, "g1", "z" * 8000),
            ask(3, "q2", 100, 10)))
        self.agent(self.new, "k3", None, (
            bash(10, "b1", "a", "x" * 12000), bash(20, "b2", "b", "x" * 30000),
            bash(30, "b3", "c", "x" * 30001), bash(40, "b4", "d", "x" * 11999),
            bash(50, "b5", "e", "x" * 20000)))
        found = lines(SESSION, "k1", "k3=model-a")
        self.assertEqual([line.split(" | ")[-4:-1] for line in found],
                         [["3", "4", "1"], ["41", "5", "3"]])
        self.assertEqual(usage.COLUMNS[-3:-1], ("large results", "bash 12k-30k"))
        # the orchestrator's line too, bounded by --since like the rest
        self.write(self.old, SESSION + ".jsonl", main_side(
            other(0), ask(10, "o1", 100, 10, ("ob", "Bash", {"command": "make"})),
            reply(20, "ob", "x" * 13000), ask(30, "o2", 100, 10),
            ask(40, "o3", 100, 10, ("oc", "Bash", {"command": "make"})),
            reply(50, "oc", "x" * 8500), ask(60, "o4", 100, 10)))
        self.assertTrue(lines(SESSION, "orchestrator")[0].endswith(" | 2 | 1 | 0"))
        self.assertTrue(lines(SESSION, "orchestrator", "--since", stamp(35))[0]
                        .endswith(" | 1 | 0 | 0"))

    def test_the_same_count_as_the_large_line(self):
        with mock.patch.object(usage, "large", return_value=({"X": [7, 99], "Y": [2, 9]}, 3)):
            self.assertTrue(lines(SESSION, "a1")[0].endswith(" | 900 | 9 | 3 | 1"))
            self.assertIn("large | a1 | 9 | 108 | X:7:99,Y:2:9 | 3",
                          lines(SESSION, "a1", "--tools"))
        with mock.patch.object(usage, "large", return_value=None):
            self.assertTrue(lines(SESSION, "a1")[0].endswith(" | 900 | unknown | unknown | 1"))

    def all_sessions(self, *args):
        config = os.path.join(self.tmp, "all")
        one = os.path.join(config, "projects", "-home-someone-secret-shop")
        two = os.path.join(config, "projects", "-home-someone-other")
        self.write(one, "aaaa1111-session.jsonl", main_side(
            other(0), request(5, "a1", 0, 0, 30000, 100, hour=30000),
            other(4000), request(4005, "a2", 0, 30000, 500, 100, hour=500),  # warm, 3995 s
            other(4100), request(4105, "a3", 0, 0, 60000, 10),  # 95 s
            other(10000), request(10005, "a4", 0, 0, 60020, 10)))  # cold, 5895 s
        self.write(two, "bbbb2222-session.jsonl", main_side(
            request(0, "b1", 0, 0, 250000, 0),
            other(4000), request(4005, "b2", 0, 250000, 100, 0)))  # warm, 4000 s
        self.write(two, "cccc3333-sidechain.jsonl", (  # only a subagent's records
            request(0, "c1", 0, 0, 90000, 0), other(9000), request(9005, "c2", 0, 0, 90000, 0)))
        with open(os.path.join(one, "dddd4444-broken.jsonl"), "wb") as fh:
            fh.write(b"\xff\x00 not json\n{\n")
        old = self.write(one, "eeee5555-old.jsonl", main_side(
            request(0, "e1", 0, 0, 150000, 0), other(8000), request(8005, "e2", 0, 0, 150000, 0)))
        os.utime(old, (time.time() - 40 * 86400,) * 2)
        self.write(os.path.join(one, "aaaa1111-session", "subagents"), "agent-x1.jsonl", main_side(
            request(0, "x1", 0, 0, 150000, 0), other(8000), request(8005, "x2", 0, 0, 1, 0)))
        # large results: the main conversations' (a sidechain record in a main file aside) and
        # each subagent's by its type
        self.write(two, "ffff6666-large.jsonl", main_side(
            other(0), ask(1, "q1", 100, 10, ("b1", "Bash", {"command": "make"}),
                          ("m1", "mcp__private-server__lookup", {})),
            reply(2, "b1", "x" * 13000), reply(2, "m1", "x" * 9000), ask(3, "q2", 100, 10)))
        with open(os.path.join(two, "ffff6666-large.jsonl"), "a", encoding="utf-8") as fh:
            side = bash(4, "s1", "make", "x" * 20000)
            for record in side:
                record["isSidechain"] = True
                fh.write(json.dumps(record) + "\n")
        folder = os.path.join(two, "ffff6666-large", "subagents")
        for name, kind, chars in (("w1", "manager-plugin:worker", 9000),
                                  ("w2", "worker", 25000), ("r1", "manager-plugin:reviewer", 100),
                                  ("u1", None, 8001), ("g1", "general-purpose", 40000)):
            self.write(folder, "agent-%s.jsonl" % name, (bash(1, "t" + name, "make", "x" * chars),))
            if kind:
                with open(os.path.join(folder, "agent-%s.meta.json" % name), "w") as fh:
                    json.dump({"agentType": kind}, fh)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config}):
            return lines("--all", *args)

    LARGE_ALL = [
        "large all | main | results 2 | chars 22000 | Bash:1:13000,mcp:1:9000 | "
        "bash 12000-30000 1",
        "large all | worker | results 2 | chars 34000 | Bash:2:34000 | bash 12000-30000 1",
        "large all | implementer | results 0 | chars 0 | none | bash 12000-30000 0",
        "large all | researcher | results 0 | chars 0 | none | bash 12000-30000 0",
        "large all | reviewer | results 0 | chars 0 | none | bash 12000-30000 0",
        "large all | other | results 2 | chars 48001 | Bash:2:48001 | bash 12000-30000 0"]

    def test_all_sessions_large_results_without_gaps(self):
        found = self.all_sessions()
        self.assertEqual(found[:7], ["all sessions | days 30 | sessions 3 | subagents 6 | "
                                     "unreadable 1 | out of range 1"] + self.LARGE_ALL)
        for private in ("private", "server", "someone", "ffff6666", self.tmp):
            self.assertNotIn(private, " ".join(found))

    def test_all_sessions_counts_only(self):
        bands = "under 40000 %s | 40000-100000 %s | 100000-200000 %s | 200000 and over %s"
        found = self.all_sessions("--gaps", "3600")
        self.assertEqual(found[:7], [
            "all sessions | days 30 | sessions 3 | subagents 6 | unreadable 1 | out of range 1 | "
            "gaps of 3600 or more 3"] + self.LARGE_ALL)
        at = found.index("gaps over 3600 | " + bands % (1, 1, 0, 1))
        self.assertEqual(found[at:at + 5], [
            "gaps over 3600 | " + bands % (1, 1, 0, 1),
            "warm over 3600 | " + bands % (1, 0, 0, 1),
            "cold over 3600 | " + bands % (0, 1, 0, 0),
            "rewrite over 3600 | " + bands % (500, 60020, 0, 100),
            "compactions over 3600 | auto 0 | manual 0 | idle 0 | other 0"])
        text = " ".join(found)
        for private in ("someone", "secret", "shop", "aaaa1111", "session.jsonl", self.tmp):
            self.assertNotIn(private, text)
        self.assertTrue(self.all_sessions("--gaps", "60")[0].endswith(" | gaps of 60 or more 4"))
        wider = self.all_sessions("--days", "50", "--gaps", "3600")
        self.assertEqual(wider[0], "all sessions | days 50 | sessions 4 | subagents 6 | "
                                   "unreadable 1 | out of range 1 | gaps of 3600 or more 4")
        self.assertIn("gaps over 3600 | " + bands % (1, 1, 1, 1), wider)

    def test_all_sessions_command_line(self):
        for bad in (["--all", SESSION], ["--all", "--gaps", "60", SESSION],
                    ["--all", "--gaps", "60", "--days", "0"], ["--all", "--days", "x"],
                    ["--gaps", "60"]):
            with self.assertRaises(SystemExit) as raised, \
                    contextlib.redirect_stderr(io.StringIO()):
                usage.main(bad)
            self.assertEqual(raised.exception.code, 2, bad)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(self.tmp, "none")}):
            self.assertEqual(lines("--gaps", "60", "--all")[0],
                             "all sessions | days 30 | sessions 0 | subagents 0 | unreadable 0 "
                             "| out of range 0 | gaps of 60 or more 0")


def said(at, kind=None, version=None, **fields):
    """A `user` record: a prompt with `origin.kind` `kind` (None: no origin) and a `version`."""
    record = other(at, **fields)
    if kind:
        record[0]["origin"] = {"kind": kind}
    if version:
        record[0]["version"] = version
    return record


class Release0958Test(Fixture):
    """Plugin 0.9.58: gap semantics (Stop-hook feedback and compact summaries start no request,
    compaction gaps apart, enders), the `--all` gap breakdowns, the subagents' gaps and the
    large-output breakdown."""

    def main_gaps(self, *groups, least="60"):
        self.write(self.new, "gaps-0958.jsonl", groups)
        return [x for x in lines("gaps-0958", "--gaps", least)
                if x.startswith(("gap", "compactions"))]

    def test_hook_feedback_and_a_compact_summary_end_no_gap(self):
        first = other(0) + request(5, "g1", 0, 0, 50000, 100, hour=50000)
        later = request(5005, "g2", 0, 50000, 10, 10, hour=10)
        for odd in (said(4000, isMeta=True), said(4000, isCompactSummary=True)):
            found = self.main_gaps(first, odd, said(5000, "human"), later)
            self.assertEqual(found[0], "gap | 2026-01-01T09:00:05Z | 4995 | 50100 | 50000 | 10 "
                                       "| 0 | warm | no compaction | human")
        # alone, neither starts the request: no gap at all, only the summary lines
        found = self.main_gaps(first, said(4000, isMeta=True), later)
        self.assertFalse([x for x in found if x.startswith("gap |")])

    def test_each_ender_and_a_compaction_gap(self):
        first = other(0) + request(5, "g1", 0, 0, 50000, 100, hour=50000)
        for started, ender in ((said(4000, "human"), "human"),
                               (said(4000, "peer", isMeta=True), "peer"),
                               (said(4000, "task-notification", isMeta=True),
                                "task-notification"),
                               (result(4000), "tool-result"), (said(4000), "other"),
                               (said(4000, "coordinator", isMeta=True), "other")):
            found = self.main_gaps(first, started, request(4005, "g2", 0, 0, 50010, 10))
            self.assertTrue(found[0].endswith(" | cold | no compaction | " + ender), found)
            self.assertEqual(found[1], "gaps over 3600 | under 40000 0 | 40000-100000 1 | "
                                       "100000-200000 0 | 200000 and over 0")
        cut = other(3000, kind="system", subtype="compact_boundary",
                    compactMetadata={"trigger": "idle"})
        found = self.main_gaps(first, cut, said(4000, "human"),
                               request(4005, "g2", 0, 0, 9000, 10))
        self.assertEqual(found, [
            "gap | 2026-01-01T09:00:05Z | 3995 | 50100 | 0 | 0 | 9000 | cold | compaction idle "
            "| human",
            "gaps over 3600 | under 40000 0 | 40000-100000 0 | 100000-200000 0 | "
            "200000 and over 0",
            "compactions over 3600 | auto 0 | manual 0 | idle 1 | other 0"])
        self.assertEqual([usage.trigger({"compactMetadata": {"trigger": t}}) for t in (
            "auto", "manual", "idle", "x", None)], ["auto", "manual", "idle", "other", "other"])

    def test_buckets(self):
        self.assertEqual([usage.length(s) for s in (60, 3600, 3601, 7200, 7201, 14401, 28800,
                                                    28801)],
                         ["under 1h", "under 1h", "1-2h", "1-2h", "2-4h", "4-8h", "4-8h",
                          "over 8h"])
        self.assertEqual([usage.release(v) for v in ("2.1.331", "2.1.332", "2.2.0", "3.0.0",
                                                     "1.9.999", None, "x", "2.1")],
                         ["before 2.1.332", "2.1.332 and later", "2.1.332 and later",
                          "2.1.332 and later", "before 2.1.332", "unknown", "unknown",
                          "unknown"])

    def everything(self, *args, **files):
        """`--all` over a config folder of its own holding `files`: {name: groups}, a main
        transcript in one project, or `sub_<type>_<id>` a subagent of the first session."""
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.folder(files)}):
            return lines("--all", *args)

    def folder(self, files, name="all-0958"):
        """A config folder of its own holding `files`, as `everything` takes them."""
        config = os.path.join(self.tmp, name)
        project = os.path.join(config, "projects", "-home-someone-private")
        for name, groups in sorted(files.items()):
            if name.startswith("sub_"):
                _, kind, agent = name.split("_")
                folder = os.path.join(project, "s1", "subagents")
                self.write(folder, "agent-%s.jsonl" % agent, groups)
                with open(os.path.join(folder, "agent-%s.meta.json" % agent), "w") as fh:
                    json.dump({"agentType": "manager-plugin:" + kind}, fh)
            else:
                self.write(project, name + ".jsonl", main_side(*groups))
        return config

    def test_gap_breakdowns(self):
        first = other(0) + request(5, "a1", 0, 0, 250000, 0, hour=250000)
        found = self.everything("--gaps", "3600", s1=(
            first, ask(6, "k1", 250000, 1, ("sk", "Skill", {"skill": "manager-plugin:manager"}),
                       cached=250000),
            said(4000, "task-notification", "2.1.331", isMeta=True),
            request(4005, "a2", 0, 0, 250010, 0),  # 1-2h, cold
            said(12000, "task-notification", "2.1.335", isMeta=True),
            request(12005, "a3", 0, 250010, 10, 0)),  # 2-4h, warm
            s2=(other(0) + request(5, "b1", 0, 0, 50000, 0),
                said(40000, "human", "2.1.340"), request(40005, "b2", 0, 0, 50000, 0),
                other(40100, kind="system", subtype="compact_boundary",
                      compactMetadata={"trigger": "auto"}),
                said(50000, "human"), request(50005, "b3", 0, 0, 9000, 0)))
        self.assertIn("compactions over 3600 | auto 1 | manual 0 | idle 0 | other 0", found)
        self.assertIn("gap cell | 1-2h | task-notification | manager yes | gaps 1 | warm 0 | "
                      "cold 1 | rewrite 250010", found)
        self.assertIn("gap cell | 2-4h | task-notification | manager yes | gaps 1 | warm 1 | "
                      "cold 0 | rewrite 10", found)
        self.assertIn("gap cell | over 8h | human | manager no | gaps 1 | warm 0 | cold 1 | "
                      "rewrite 50000", found)
        self.assertEqual(len([x for x in found if x.startswith("gap cell")]), 3)  # no empty
        self.assertIn("gap band | task-notification | under 40000 0 | 40000-100000 0 | "
                      "100000-200000 0 | 200000 and over 2", found)
        self.assertIn("gap version | task-notification | before 2.1.332 1 | "
                      "2.1.332 and later 1 | unknown 0", found)
        self.assertIn("gap version | human | before 2.1.332 0 | 2.1.332 and later 1 | "
                      "unknown 0", found)
        self.assertIn("idle never resumed | sessions 2", found)
        self.assertIn("warm over 3600 check | warm 1 | read under 40000 0 | "
                      "another session active 0 | wrote over a tenth 0 | none of these 1", found)
        self.assertIn("tokens | main | input 0 | output 1 | cache read 500010 | "
                      "cache write 5m 359020 | cache write 1h 250000", found)

    def test_warm_check_and_idle(self):
        found = self.everything("--gaps", "3600", s1=(
            other(0) + request(5, "a1", 0, 0, 30000, 0),
            said(4000, "human"), request(4005, "a2", 0, 30000, 10, 0)),  # warm, read under 40k
            s2=(other(0) + request(5, "b1", 0, 0, 90000, 0),
                said(5000, "human"), request(5005, "b2", 0, 90000, 10, 0),  # warm, s3 between
                said(5100, "human")),  # sent after its last request: resumed, not idle
            s3=(other(2000) + request(2005, "c1", 0, 0, 10, 0),),
            s4=(other(0) + request(5, "d1", 0, 0, 120000, 0, hour=120000),
                said(9000, "human"),
                request(9005, "d2", 0, 62000, 58000, 0, hour=58000)))  # a partial hit
        self.assertIn("warm over 3600 check | warm 3 | read under 40000 1 | "
                      "another session active 3 | wrote over a tenth 1 | none of these 0", found)
        self.assertIn("idle never resumed | sessions 3", found)

    def test_subagent_gaps(self):
        found = self.everything("--gaps", "3600", sub_implementer_i1=(
            other(0), request(5, "m1", 0, 0, 10000, 0),
            result(100), request(105, "m2", 0, 10000, 10, 0),  # 95 s: under 5 min, none
            result(600), request(605, "m3", 0, 0, 10010, 0),  # 5-60m tool result, cold
            said(1000, "coordinator", isMeta=True), request(1005, "m4", 0, 10010, 0, 0),
            said(9000), request(9005, "m5", 0, 0, 10010, 0)),  # over 1h message, cold
            sub_reviewer_r1=(other(0), request(5, "v1", 0, 0, 100, 0),
                             other(4000, kind="system", subtype="compact_boundary"),
                             said(5000), request(5005, "v2", 0, 0, 100, 0)))  # compaction
        self.assertEqual([x for x in found if x.startswith("subagent gaps")], [
            "subagent gaps | implementer | 5-60m | message | gaps 1 | warm 1 | cold 0 | "
            "rewrite 0",
            "subagent gaps | implementer | 5-60m | tool-result | gaps 1 | warm 0 | cold 1 | "
            "rewrite 10010",
            "subagent gaps | implementer | over 1h | message | gaps 1 | warm 0 | cold 1 | "
            "rewrite 10010"])
        self.assertIn("tokens | subagents | input 0 | output 0 | cache read 20010 | "
                      "cache write 5m 30230 | cache write 1h 0", found)

    def test_command_kinds(self):
        for command, kind in (("git diff HEAD~1", "git-diff"), ("git -C sub log -p", "git-log"),
                              ("cd x && git --no-pager show HEAD", "git-show"),
                              ("git push origin main", "other"), ("python3 -m pytest -q", "test"),
                              ("cd a && npm test", "test"), ("pytest", "test"),
                              ("cat a.py | head", "cat"), ("timeout 60 rg foo", "rg"),
                              ("./acme-secret-deploy.sh --prod", "other"),
                              ("acme-tool status", "other"), ("ls -la", "ls"), ("", "other"),
                              (None, "other")):
            self.assertEqual(usage.command_kind(command), kind, command)
        found = self.everything(s1=(
            other(0), request(0, "q1", 0, 0, 10, 0),
            bash(1, "b1", "./acme-secret-deploy.sh --prod", "x" * 13000),
            bash(3, "b2", "git diff", "x" * 9000), bash(5, "b3", "git diff", "x" * 100),
            bash(7, "b4", "acme-tool", "x" * 40000)))
        self.assertIn("large bash | main | other:2:53000:1,git-diff:1:9000:0", found)
        self.assertNotIn("acme", " ".join(found))

    def test_reads(self):
        a, b = {"file_path": "/src/private/a.py"}, {"file_path": "/src/b.py"}
        found = self.everything(sub_worker_w1=(
            other(0), used(1, "r1", "Read", a, "x" * 9000),  # whole, over 8000
            used(3, "r2", "Read", a, "x" * 100),  # re-read, unchanged
            used(5, "e1", "Edit", a, "ok"), used(7, "r3", "Read", a, "x" * 200),  # after edit
            used(9, "r4", "Read", a, "x" * 300),  # unchanged again
            used(11, "r5", "Read", dict(b, offset=5), "x" * 9000),  # a range: not whole
            used(13, "r6", "Read", b, "missing", error=True),  # failed: not counted
            used(15, "e2", "Write", b, "ok"), used(17, "r7", "Read", b, "x" * 50)))
        self.assertIn("large read | worker | whole over 8000 1:9000 | re-read unchanged 2:400 | "
                      "re-read after edit 2:250 | ranged parts 0:0", found)
        self.assertNotIn("private", " ".join(found))

    def test_ranged_reads(self):
        c = {"file_path": "/src/c.py"}
        found = self.everything(sub_worker_w1=(
            other(0), used(1, "r1", "Read", dict(c, offset=1, limit=100), "x" * 10),
            used(3, "r2", "Read", dict(c, offset=101, limit=100), "x" * 20),
            used(5, "r3", "Read", dict(c, offset=201), "x" * 40),  # three parts: no re-read
            used(7, "r4", "Read", dict(c, offset=50, limit=10), "x" * 3),  # within r1
            used(9, "e1", "Edit", c, "ok"),
            used(11, "r5", "Read", dict(c, offset=150, limit=5), "x" * 5),  # within r2, edited
            used(13, "r6", "Read", dict(c, offset=500), "x" * 7)))  # within r3 (to the end)
        self.assertIn("large read | worker | whole over 8000 0:0 | re-read unchanged 1:3 | "
                      "re-read after edit 2:12 | ranged parts 2:60", found)
        self.assertEqual([usage.span(g) for g in ({}, {"offset": 5}, {"limit": 3},
                                                  {"offset": 5, "limit": 3},
                                                  {"offset": "x", "limit": True})],
                         [None, (5, 2004), (1, 3), (5, 7), (1, 2000)])
        self.assertEqual([usage.overlap(a, b) for a, b in (
            (None, (1, 2)), ((1, 2), None), ((1, 2), (3, 4)), ((1, 3), (3, 4)),
            ((5, 9), (1, 4)), ((5, 9), (1, 5)))], [True, True, False, True, False, True])

    def test_idle_needs_over_an_hour(self):
        config = self.folder({"s1": (other(0) + request(5, "a1", 0, 0, 10, 0),)}, "idle-0958")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config}):
            self.assertEqual([usage.every_session(30, now=epoch(5 + usage.HOUR + extra))["idle"]
                              for extra in (0, 1)], [0, 1])

    def test_warm_check_counts_only_another_sessions_requests(self):
        gap = {"seconds": 4000, "compacted": False, "cold": False, "read": 90000,
               "start": 100, "file": 0, "write_1h": 0, "write_5m": 0, "context": 90000}
        for requests, active in (([(50, 0), (2000, 0)], 0), ([(2000, 1)], 1),
                                 ([(99, 1), (4100, 1)], 0), ([(100, 1)], 0), ([(4099, 1)], 1)):
            self.assertIn("another session active %d |" % active,
                          usage.warm_check({"gaps": [gap], "requests": requests}), requests)

    def test_subagent_gap_bounds(self):
        found = self.everything("--gaps", "3600", sub_researcher_x1=(
            other(0), request(5, "x1", 0, 0, 1000, 0),
            said(3605), request(3606, "x2", 0, 1000, 0, 0),  # exactly an hour: 5-60m
            said(3906), request(3907, "x3", 0, 1000, 0, 0),  # exactly 300 s: 5-60m
            said(4206), request(4207, "x4", 0, 1000, 0, 0),  # 299 s: none
            said(7808), request(7809, "x5", 0, 1000, 0, 0)))  # 3601 s: over 1h
        self.assertEqual([x for x in found if x.startswith("subagent gaps")], [
            "subagent gaps | researcher | 5-60m | message | gaps 2 | warm 2 | cold 0 | "
            "rewrite 0",
            "subagent gaps | researcher | over 1h | message | gaps 1 | warm 1 | cold 0 | "
            "rewrite 0"])

    def test_manager_detection(self):
        def call(skill):
            return {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t", "name": "Skill", "input": {"skill": skill}}]}}

        def user(said, meta=False):
            return {"type": "user", "isMeta": meta, "message": {"content": [
                {"type": "text", "text": said}]}}
        load = "Base directory for this skill: /x/cache/m/manager-plugin/0.9.58/skills/%s\n\n#"
        for record, started in (
                (call("manager"), True), (call("manager-plugin:manager"), True),
                (call("/manager"), True), (call("manager-retro"), False),
                (call("manager-plugin:manager-retro"), False), (call("managers"), False),
                (call("other-plugin:task-manager"), False),
                (user("<command-name>/manager-plugin:manager</command-name>"), True),
                (user("<command-name>/manager</command-name>"), True),
                (user("<command-name>/manager-retro</command-name>"), False),
                (user(load % "manager", True), True), (user(load % "manager-retro", True), False),
                (user(load.replace("/", "\\") % "manager", True), True),
                (dict(user(load % "manager"), type="assistant"), False)):
            self.assertEqual(usage.starts_manager(record), started, record)
        gap = (other(0) + request(5, "a1", 0, 0, 50000, 0),
               said(5000, "human"), request(5005, "a2", 0, 0, 50000, 0))
        found = self.everything("--gaps", "3600",
                                s1=([call("manager-plugin:manager-retro")],) + gap,
                                s2=([user(load % "manager", True)],) + gap,
                                s3=([user("<command-name>/manager</command-name>")],) + gap)
        self.assertEqual([x for x in found if x.startswith("gap cell")], [
            "gap cell | 1-2h | human | manager yes | gaps 2 | warm 0 | cold 2 | rewrite 100000",
            "gap cell | 1-2h | human | manager no | gaps 1 | warm 0 | cold 1 | rewrite 50000"])

    def test_old_layout_skipped_split_and_ignored_flags(self):
        config = os.path.join(self.tmp, "old-0958")
        project = os.path.join(config, "projects", "-p")
        self.write(project, "agent-o1.jsonl", (bash(1, "b1", "make", "x" * 9000),))
        self.write(project, "s1.jsonl", main_side(other(0), request(5, "a1", 0, 0, 10, 0)))
        self.write(project, "s2.jsonl", main_side(other(0)))  # no request: out of range
        with open(os.path.join(project, "s3.jsonl"), "wb") as fh:
            fh.write(b"\xff not json\n")  # nothing readable: unreadable
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config}), \
                contextlib.redirect_stderr(err):
            found = lines("--all", "--tools", "--streaks")
        self.assertEqual(found[0], "all sessions | days 30 | sessions 1 | subagents 1 | "
                                   "unreadable 1 | out of range 1")
        self.assertIn("large all | other | results 1 | chars 9000 | Bash:1:9000 | "
                      "bash 12000-30000 0", found)
        self.assertEqual(err.getvalue().splitlines(), ["usage.py: --all ignores --streaks",
                                                       "usage.py: --all ignores --tools"])


class Release0959Test(Fixture):
    """Plugin 0.9.59: the `compactions` column; the manager-run detection's sources; Read's
    default limit in `overlap`; the boundaries of `tally` and of a compaction between requests."""

    def test_compactions_column_counts_the_window(self):
        def boundary(at):
            return other(at, kind="system", subtype="compact_boundary")
        self.agent(self.new, "k9", "manager-plugin:implementer", (
            other(0), request(5, "p1", 0, 0, 1000, 10), boundary(100), other(101),
            request(105, "p2", 0, 0, 900, 10), boundary(200), other(201),
            request(205, "p3", 0, 0, 800, 10), boundary(300), other(301),
            request(305, "p4", 0, 0, 700, 10)))
        self.assertEqual(usage.COLUMNS[-1], "compactions")
        self.assertEqual(lines(SESSION, "k9")[0].split(" | ")[-1], "3")
        self.assertEqual(lines(SESSION, "k9")[0].split(" | ")[10], "710")
        self.assertEqual(lines(SESSION, "k9", "--since", stamp(150))[0].split(" | ")[-1], "2")
        self.assertEqual(lines(SESSION, "k9", "--since", stamp(350))[0].split(" | ")[-1], "0")
        self.assertEqual(lines("no-such-session", "k9")[0].split(" | ")[-1], "unknown")

    def test_manager_detection_needs_its_own_record(self):
        load = "Base directory for this skill: /x/skills/manager\n\n#"
        command = "<command-name>/manager</command-name>"

        def user(said, **fields):
            return dict({"type": "user", "message": {"content": [
                {"type": "text", "text": said}]}}, **fields)
        for record, started in (
                (user(load, isMeta=True), True),
                (user(load), False),  # a prompt that pastes the line
                (user(load, isMeta=True, origin={"kind": "peer"}), False),  # a hand-back
                (user(load, isMeta=True, origin={"kind": "coordinator"}), False),
                (user(command), True), (user(command, origin={"kind": "human"}), True),
                (user(command, isMeta=True, origin={"kind": "peer"}), False),
                (user(command, origin={"kind": "peer"}), False)):
            self.assertEqual(usage.starts_manager(record), started, record)

    def test_read_default_limit_in_overlap(self):
        self.assertEqual([usage.overlap(a, b) for a, b in (
            (None, (2000, 2100)), (None, (2001, 2100)), ((2001, 2100), None), (None, None))],
            [True, False, False, True])
        self.assertEqual(usage.span({"offset": 10}), (10, 2009))
        self.assertFalse(usage.overlap(usage.span({"offset": 10}), (2010, 2020)))
        self.assertTrue(usage.overlap(usage.span({"offset": 10}), (2009, 2020)))

    def test_tally_counts_only_gaps_over_an_hour(self):
        def gap(seconds):
            return {"seconds": seconds, "compacted": False, "trigger": None, "context": 1000,
                    "cold": True, "write_1h": 0, "write_5m": 7}
        over, _ = usage.tally([gap(usage.HOUR), gap(usage.HOUR + 1), gap(usage.HOUR - 1)])
        self.assertEqual(over["under 40000"], [1, 0, 1, 7])

    def test_a_compaction_at_the_request_counts_and_at_the_earlier_end_does_not(self):
        def gaps(at):
            path = self.write(self.tmp, "edge.jsonl", (
                other(0), request(5, "p1", 0, 0, 1000, 10),
                other(at, kind="system", subtype="compact_boundary"),
                other(100), request(100, "p2", 0, 0, 900, 10)))
            found = []
            usage.read([path], gaps=found)
            return [g["compacted"] for g in found]
        self.assertEqual(gaps(100), [True])  # at the request's first record: in between
        self.assertEqual(gaps(99), [True])
        self.assertEqual(gaps(5), [False])  # at the earlier request's end: not after it
        self.assertEqual(gaps(101), [False])


if __name__ == "__main__":
    unittest.main()
