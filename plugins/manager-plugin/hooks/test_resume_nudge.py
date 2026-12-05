"""Tests for manager-resume-nudge.sh (PreToolUse on SendMessage) and its logic,
skills/manager/scripts/resume_nudge.py, on synthetic transcripts.
python3 -m unittest discover -s <this folder>"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(HERE))  # portability.py, in the plugin folder
import portability  # noqa: E402
from test_prefer_plugin_agents import ENV, MANAGER  # noqa: E402

sys.path.insert(0, os.path.join(MANAGER, "scripts"))
import resume_nudge  # noqa: E402

HOOK = os.path.join(HERE, "manager-resume-nudge.sh")
NOW = 1767225600.0  # 2026-01-01T00:00:00Z


def stamp(seconds_ago):
    when = datetime.datetime.fromtimestamp(NOW - seconds_ago, datetime.timezone.utc)
    return when.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def request(key, tokens, seconds_ago=0, stop="end_turn", tools=()):
    """One assistant record of message `key` whose context is `tokens`."""
    content = [{"type": "text", "text": "x"}] + [
        {"type": "tool_use", "id": "t%d" % i, "name": name, "input": {}}
        for i, name in enumerate(tools)]
    return {"type": "assistant", "timestamp": stamp(seconds_ago),
            "message": {"id": key, "model": "m", "stop_reason": stop, "content": content,
                        "usage": {"input_tokens": 5, "cache_creation_input_tokens": 1000,
                                  "cache_read_input_tokens": tokens - 1005 - 100,
                                  "output_tokens": 100}}}


class Base(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.main = os.path.join(self.tmp, "sess.jsonl")
        self.marks = set()
        os.environ.pop("MANAGER_RESUME_NUDGE", None)

    def agent(self, records, agent="a281780d1ca7b3626"):
        folder = os.path.join(self.tmp, "sess", "subagents")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "agent-%s.jsonl" % agent), "w", encoding="utf-8") as fh:
            for record in records:
                fh.write(json.dumps(record) + "\n")
        return agent

    def data(self, to="a281780d1ca7b3626", **tool_input):
        tool_input.setdefault("to", to)
        return {"session_id": "s1", "transcript_path": self.main, "cwd": self.tmp,
                "hook_event_name": "PreToolUse", "tool_name": "SendMessage",
                "tool_input": dict(tool_input, message="go on")}

    def mark(self, key, keep_out=()):
        self.keep_out = keep_out
        if key in self.marks:
            return False
        self.marks.add(key)
        return True

    def line(self, data):
        return resume_nudge.line(data, now=NOW, mark=self.mark)


class ThresholdTest(Base):

    def test_full_context_blocks_even_when_warm(self):
        self.agent([request("m1", 120000, 400, stop="tool_use"), request("m2", 150000, 10)])
        text = self.line(self.data())
        self.assertIsNotNone(text)
        self.assertTrue(text.startswith("manager-plugin: agent a281780d1ca7b3626 ended its turn"))
        self.assertIn("150,000 tokens of context", text)
        self.assertIn("ended its turn 10 s ago", text)
        for needle in ("re-writes its whole prompt cache", "fresh agent given a brief file",
                       "git and the PR are the state", "Rotation",
                       "send the same message again and it will be allowed"):
            self.assertIn(needle, text)
        self.assertEqual(len(text.splitlines()), 1)

    def test_mark_keeps_out_the_repository_and_cwds(self):
        """As the search nudge: the block's record is never written at or below the input cwd's
        repository, the input cwd or the process cwd (0.9.30 review note)."""
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        os.makedirs(os.path.join(repo, "sub"))
        self.agent([request("m1", 150000, 10)])
        data = dict(self.data(), cwd=os.path.join(repo, "sub"))
        self.assertIsNotNone(self.line(data))
        self.assertEqual(self.keep_out, (repo, os.path.join(repo, "sub"), os.getcwd()))

    def test_below_full_and_warm_is_silent(self):
        self.agent([request("m1", 149999, 299)])
        self.assertIsNone(self.line(self.data()))

    def test_above_cold_and_old_blocks(self):
        self.agent([request("m1", 100001, 301)])
        text = self.line(self.data())
        self.assertIn("5 min ago", text)
        self.assertIn("100,001 tokens", text)

    def test_at_cold_threshold_is_silent(self):
        self.agent([request("m1", 100000, 3600)])
        self.assertIsNone(self.line(self.data()))

    def test_untimed_return_counts_as_old(self):
        record = request("m1", 120000)
        del record["timestamp"]
        self.agent([record])
        self.assertIn("at an unknown time", self.line(self.data()))

    def test_a_one_hour_cache_write_moves_the_cold_age_to_an_hour(self):
        """0.9.67: worker and implementer ask for the 1-hour cache; its last request's split
        shows whether it was written, so the cold age follows it."""
        record = request("m1", 120000, 301)
        record["message"]["usage"]["cache_creation"] = {
            "ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 1000}
        self.agent([record])
        self.assertIsNone(self.line(self.data()))
        record = request("m2", 120000, 3601)
        record["message"]["usage"]["cache_creation"] = {
            "ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 1000}
        self.agent([record])
        text = self.line(self.data())
        self.assertIn("60 min ago", text)
        self.assertIn("its cache lasts about 1 hour", text)

    def test_a_five_minute_write_or_no_split_keeps_five_minutes(self):
        record = request("m1", 120000, 301)
        record["message"]["usage"]["cache_creation"] = {
            "ephemeral_5m_input_tokens": 1000, "ephemeral_1h_input_tokens": 0}
        self.agent([record])
        self.assertIn("its cache lasts about 5 minutes", self.line(self.data()))
        self.agent([request("m2", 120000, 301)])  # no split at all
        self.assertIn("5 min ago", self.line(self.data()))

    def test_untimed_one_hour_return_stays_cold(self):
        record = request("m1", 120000)
        record["message"]["usage"]["cache_creation"] = {"ephemeral_1h_input_tokens": 1000}
        del record["timestamp"]
        self.agent([record])
        self.assertIn("at an unknown time", self.line(self.data()))

    def test_records_of_one_message_count_once_the_last(self):
        first, last = request("m2", 90000, 600, stop=None), request("m2", 120000, 600)
        self.agent([request("m1", 50000, 900, stop="tool_use"), first, last])
        self.assertIn("120,000 tokens", self.line(self.data()))


class TurnTest(Base):

    def test_running_target_is_silent(self):
        self.agent([request("m1", 180000, 600, stop="tool_use", tools=("Bash",))])
        self.assertIsNone(self.line(self.data()))

    def test_unknown_stop_reason_is_silent(self):
        self.agent([request("m1", 180000, 600, stop=None)])
        self.assertIsNone(self.line(self.data()))

    def test_handback_ends_the_turn(self):
        self.agent([request("m1", 180000, 600, stop="tool_use"),
                    request("m1", 180000, 600, stop="tool_use", tools=("SubagentHandback",))])
        self.assertIsNotNone(self.line(self.data()))

    def test_handback_in_an_earlier_record_of_the_message(self):
        self.agent([request("m1", 180000, 600, stop="tool_use", tools=("SubagentHandback",)),
                    request("m1", 180000, 600, stop="tool_use")])
        self.assertIsNotNone(self.line(self.data()))

    def test_after_compaction_the_next_request_counts(self):
        boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": stamp(700)}
        self.agent([request("m1", 190000, 800), boundary, request("m2", 30000, 600)])
        self.assertIsNone(self.line(self.data()))

    def test_compaction_without_a_request_after_it_is_silent(self):
        boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": stamp(700)}
        self.agent([request("m1", 190000, 800), boundary])
        self.assertIsNone(self.line(self.data()))


class TargetTest(Base):

    def test_recipient_when_no_to(self):
        self.agent([request("m1", 160000)])
        data = self.data()
        data["tool_input"] = {"recipient": "a281780d1ca7b3626", "message": "m"}
        self.assertIsNotNone(self.line(data))

    def test_non_agent_targets_are_silent(self):
        self.agent([request("m1", 160000)])
        for tool_input in ({"to": "uds:/tmp/x.sock"}, {"to": "team-lead"},
                           {"to": "a281780d1ca7b3626", "recipient_kind": "session"},
                           {"to": "../../etc/passwd"}, {"to": ""}, {}, {"to": 7}):
            data = self.data()
            data["tool_input"] = tool_input
            self.assertIsNone(self.line(data), tool_input)

    def test_unknown_agent_and_missing_fields_are_silent(self):
        self.agent([request("m1", 160000)])
        self.assertIsNone(self.line(self.data(to="aunknown")))
        for drop in ("session_id", "transcript_path", "tool_input"):
            data = self.data()
            del data[drop]
            self.assertIsNone(self.line(data), drop)
        data = self.data()
        data["transcript_path"] = self.main[:-len(".jsonl")]
        self.assertIsNone(self.line(data))
        self.assertIsNone(self.line(["not", "a", "dict"]))

    def test_repeat_is_allowed_once_per_return(self):
        self.agent([request("m1", 160000)])
        self.agent([request("m1", 160000)], agent="abbb")
        self.assertIsNotNone(self.line(self.data()))
        self.assertIsNone(self.line(self.data()))
        self.assertIsNotNone(self.line(self.data(to="abbb")))
        other = self.data()
        other["session_id"] = "s2"
        self.assertIsNotNone(self.line(other))

    def test_a_new_return_blocks_again(self):
        """0.9.38: the block is keyed on the return (its message id), not only the target: the
        resend passes, then a later return over the thresholds asks once more."""
        self.agent([request("m1", 160000, 400)])
        self.assertIsNotNone(self.line(self.data()))  # block
        self.assertIsNone(self.line(self.data()))  # the resend passes
        self.agent([request("m1", 160000, 400, stop="tool_use"), request("m2", 210000, 30)])
        text = self.line(self.data())  # a new return: blocks again
        self.assertIn("210,000 tokens", text)
        self.assertIsNone(self.line(self.data()))
        self.assertEqual(len(self.marks), 2)

    def test_untimed_returns_are_told_apart_by_message_id(self):
        first, second = request("m1", 160000), request("m2", 170000)
        del first["timestamp"], second["timestamp"]
        self.agent([first])
        self.assertIsNotNone(self.line(self.data()))
        self.agent([first, second])
        self.assertIsNotNone(self.line(self.data()))

    def test_a_return_after_compaction_blocks_again(self):
        boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": stamp(700)}
        self.agent([request("m1", 190000, 800)])
        self.assertIsNotNone(self.line(self.data()))
        self.agent([request("m1", 190000, 800), boundary, request("m2", 120000, 600)])
        self.assertIn("120,000 tokens", self.line(self.data()))
        self.agent([request("m1", 190000, 800), boundary, request("m2", 120000, 600), boundary])
        self.assertIsNone(self.line(self.data()))  # no request after the last boundary

    def test_windows_style_paths(self):
        path = resume_nudge.transcript_of(r"C:\Users\u\.claude\projects\p\sess.jsonl", "a1")
        self.assertEqual(path, r"C:\Users\u\.claude\projects\p\sess\subagents\agent-a1.jsonl")
        path = resume_nudge.transcript_of("C:/Users/u/.claude/projects/p/sess.jsonl", "a1")
        self.assertEqual(path, "C:/Users/u/.claude/projects/p/sess/subagents/agent-a1.jsonl")
        self.assertIsNone(resume_nudge.transcript_of("C:/x/sess.json", "a1"))

    def test_a_handoff_request_passes(self):
        self.agent([request("m1", 160000, 60)])
        data = self.data()
        data["tool_input"]["message"] = "Handoff: write the note to /tmp/n.md."
        self.assertIsNone(self.line(data))
        data["tool_input"] = {"to": "a281780d1ca7b3626", "content": "  Handoff: x"}
        self.assertIsNone(self.line(data))
        self.assertEqual(self.marks, set())  # it uses up no block
        data["tool_input"]["content"] = "Please write a Handoff: note"
        self.assertIsNotNone(self.line(data))

    def test_environment_variable_turns_it_off(self):
        self.agent([request("m1", 160000)])
        for value in ("off", "0", "false", "No"):
            os.environ["MANAGER_RESUME_NUDGE"] = value
            self.addCleanup(os.environ.pop, "MANAGER_RESUME_NUDGE", None)
            self.assertIsNone(self.line(self.data()), value)


@unittest.skipIf(shutil.which("sh") is None, "no sh on PATH: the hook cannot run here")
class HookTest(Base):

    def run_hook(self, data, **env):
        state, work = os.path.join(self.tmp, "state"), os.path.join(self.tmp, "work")
        os.makedirs(state, exist_ok=True)
        os.makedirs(work, exist_ok=True)  # the cwds: the state folder is kept out of them
        base = dict(ENV, TMPDIR=state, TEMP=state, TMP=state)
        base.pop("MANAGER_RESUME_NUDGE", None)
        env = dict(base, **env)
        data = dict(data, cwd=work)
        p = subprocess.run(["sh", HOOK], input=json.dumps(data).encode(), capture_output=True,
                           env=env, cwd=work, timeout=30)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def test_blocks_once_then_allows(self):
        self.agent([{**request("m1", 170000), "timestamp": "2020-01-01T00:00:00Z"}])
        code, out, err = self.run_hook(self.data())
        self.assertEqual((code, out), (2, ""), err)
        self.assertTrue(err.startswith("manager-plugin: agent a281780d1ca7b3626 "), err)
        self.assertEqual(self.run_hook(self.data()), (0, "", ""))
        self.agent([{**request("m1", 170000, stop="tool_use"), "timestamp": "2020-01-01T00:00:00Z"},
                    {**request("m2", 180000), "timestamp": "2020-01-01T00:10:00Z"}])
        code, out, err = self.run_hook(self.data())  # a new return asks again
        self.assertEqual((code, out), (2, ""), err)
        self.assertIn("180,000 tokens", err)
        self.assertEqual(self.run_hook(self.data()), (0, "", ""))

    def test_no_record_inside_the_cwd(self):
        """A temp folder inside the cwd gets no record, so nothing is blocked (fails open)."""
        self.agent([{**request("m1", 170000), "timestamp": "2020-01-01T00:00:00Z"}])
        inside = os.path.join(self.tmp, "work", "tmp")
        os.makedirs(inside)
        self.assertEqual(self.run_hook(self.data(), TMPDIR=inside, TEMP=inside, TMP=inside),
                         (0, "", ""))
        self.assertEqual(os.listdir(inside), [])

    def test_silent_without_a_transcript_or_when_off(self):
        self.assertEqual(self.run_hook(self.data()), (0, "", ""))
        self.agent([request("m1", 170000)])
        self.assertEqual(self.run_hook(self.data(), MANAGER_RESUME_NUDGE="off"), (0, "", ""))

    def test_bad_input_is_silent(self):
        p = subprocess.run(["sh", HOOK], input=b"{not json", capture_output=True, env=ENV,
                           cwd=self.tmp, timeout=30)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))

    def test_no_python_is_silent(self):
        self.agent([request("m1", 170000)])
        empty = os.path.join(self.tmp, "bin")
        os.makedirs(empty)
        for tool in ("cat", "sh"):
            found = shutil.which(tool)
            if found:
                portability.symlink(self, found, os.path.join(empty, tool))
        p = subprocess.run([shutil.which("sh"), HOOK], input=json.dumps(self.data()).encode(),
                           capture_output=True, env=dict(ENV, PATH=empty), cwd=self.tmp,
                           timeout=30)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))


if __name__ == "__main__":
    unittest.main()
