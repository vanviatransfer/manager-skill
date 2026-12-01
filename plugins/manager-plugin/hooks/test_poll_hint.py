"""Tests for poll-hint.sh (PreToolUse on Bash and PowerShell) and its logic,
skills/manager/scripts/poll_hint.py, on synthetic commands.
python3 -m unittest discover -s <this folder>"""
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
import poll_hint  # noqa: E402

HOOK = os.path.join(HERE, "poll-hint.sh")

# (tool, command, run_in_background) of commands that poll.
FLAGGED = (
    ("Bash", "timeout 590 bash -c 'until grep -q DONE out.log; do sleep 5; done'", False),
    ("Bash", "timeout 300 sh -c 'until grep -q DONE x.log; do sleep 5; done'", False),
    ("Bash", "for i in $(seq 1 40); do grep -q OK r.log && break; sleep 60; done", False),
    ("Bash", "until [ -s r.txt ]; do sleep 20; done", False),
    ("Bash", "while ! [ -f x ]; do sleep 30; done", False),
    ("Bash", "timeout 700 sh -c 'until grep -qx END t.log; do sleep 15; done'", False),
    ("Bash", "timeout 540 sh -c 'until grep -qx END t.log; do sleep 15; done' &", False),
    ("Bash", "timeout 540 sh -c 'until grep -qx END a.log; do sleep 15; done'; "
             "timeout 540 sh -c 'until grep -qx END b.log; do sleep 15; done'", False),
    ("Bash", "timeout 540 sh -c 'until curl -sf http://localhost:8000/health; do sleep 15; "
             "done'", False),
    ("Bash", "timeout 540 sh -c 'until grep -qx END t.log; do sleep $n; done'", False),
    ("Bash", "sh -c 'until grep -qx END t.log; do sleep 15; done; echo ready'", True),
    ("Bash", "timeout 540 sh -c 'until grep -qx END t.log; do sleep 15; done'", True),
    ("PowerShell", "while (-not (Test-Path x)) { Start-Sleep 5 }", False),
    ("PowerShell", "do { $t = Get-Content r.log } until ($t -match 'END'); Start-Sleep 5", False),
    ("Bash", "pwsh -c \"while (-not (Test-Path x)) { Start-Sleep -Seconds 30 }\"", False),
    ("Bash", "powershell -Command 'while (-not (Test-Path x)) { Start-Sleep 30 }'", False),
    # The script of `sh -c` is code, also in double quotes and nested.
    ("Bash", "bash -c \"until grep -q \\\"OK\\\" r.log; do sleep 30; done\"", False),
    ("Bash", "sh -c 'zsh -c \"until [ -f x ]; do sleep 30; done\"'", False),
    ("Bash", "dash -c 'while ! grep -q OK r.log; do sleep 30; done'", False),
    # A heredoc body is data, but the code after it is not.
    ("Bash", "cat > a.txt <<'EOF'\nnotes\nEOF\nuntil [ -s r.txt ]; do sleep 20; done", False),
    # `$( )` outside quotes stays code.
    ("Bash", "x=$(until [ -s r.txt ]; do sleep 20; done; cat r.txt)", False),
    # A lone `&` right after the loop's own command detaches it.
    ("Bash", "nohup sh -c 'until grep -qx END t.log; do sleep 15; done' >/dev/null 2>&1 &",
     False),
    ("Bash", "(timeout 540 sh -c 'until grep -qx END t.log; do sleep 15; done') &", False),
    ("Bash", "timeout 60 sh -c 'until curl -sf localhost:8000; do sleep 1; done' & make", False),
    # A `for` that sleeps and tests a log polls.
    ("Bash", "for i in $(seq 1 9); do tail -1 r.log | grep -q OK && break; sleep 30; done",
     False),
)
# (tool, command, run_in_background) of commands that pass.
PASSED = (
    ("Bash", "sleep 2", False),
    ("Bash", "pytest -q", False),
    ("Bash", "timeout 600 pytest", False),
    ("Bash", "sh /tmp/x/validate.sh > /tmp/x/val.log 2>&1", True),
    ("Bash", "nohup sh -c 'make test > t.log 2>&1; echo END >> t.log' >/dev/null 2>&1 &", False),
    ("Bash", "grep -qx END t.log && tail -5 t.log", False),
    ("Bash", "timeout 60 sh -c 'until curl -sf http://localhost:8000/health; do sleep 1; done'",
     False),
    ("Bash", "timeout 540 sh -c 'until grep -qx <marker> <log>; do sleep 15; done'", False),
    ("Bash", "timeout 540 sh -c 'until grep -qx <marker> <summary>; do sleep 15; done'", False),
    ("Bash", "timeout -k 5 540 bash -c \"until [ -s summary.txt ]; do sleep 15; done\"", False),
    ("Bash", "pytest -q > t.log 2>&1; until grep -q passed t.log; do sleep 5; done", True),
    ("Bash", "for f in a b c; do process $f; sleep 1; done", False),
    ("Bash", "echo 'waiting for the do loop'; sleep 1", False),
    ("PowerShell", "Start-Sleep 2", False),
    ("PowerShell", "foreach ($f in Get-ChildItem) { Write-Host $f }", False),
    # Quoted text and here-document bodies are data (0.9.39 review).
    ("Bash", "echo 'until x; do sleep 5; done' >> notes.md", False),
    ("Bash", "gh pr create --body 'The loop `while true; do sleep 5; done` was removed'", False),
    ("Bash", "git commit -m \"$(cat <<'EOF'\nFix the wait\n\nuntil grep -q x f; do sleep 30; "
             "done\nEOF\n)\"", False),
    ("Bash", "cat > wait.sh <<'EOF'\nuntil [ -f x ]; do sleep 30; done\nEOF", False),
    ("Bash", "cat <<-END > w.sh\n\tuntil [ -f x ]; do sleep 30; done\n\tEND\nls", False),
    ("Bash", "echo \"while true; do sleep 5; done\"; Write-Host 'while (1) { Start-Sleep 1 }'",
     False),
    # An `&` in quoted text or after another command does not detach the loop.
    ("Bash", "timeout 60 sh -c 'until curl -sf \"http://localhost:8000/health?a=1&b=2\"; do "
             "sleep 1; done'", False),
    ("Bash", "python -m http.server 8000 & timeout 30 sh -c 'until curl -sf localhost:8000; do "
             "sleep 1; done'", False),
    # A `for` that retries a download or a push tests no file: no poll.
    ("Bash", "for i in 1 2 3; do curl -fsSO https://example.com/a.tgz && break; sleep 5; done",
     False),
    ("Bash", "for i in 1 2 3; do git push && break; sleep 5; done", False),
)


def data(command, tool="Bash", background=False, **fields):
    ti = {"command": command}
    if background:
        ti["run_in_background"] = True
    return dict({"session_id": "s1", "transcript_path": "/t/s1.jsonl", "hook_event_name":
                 "PreToolUse", "tool_name": tool, "tool_input": ti}, **fields)


class FlagTest(unittest.TestCase):

    def test_poll_loops_are_flagged(self):
        for tool, command, background in FLAGGED:
            self.assertTrue(poll_hint.flagged(tool, command, background), command)

    def test_jobs_and_allowed_waits_pass(self):
        for tool, command, background in PASSED:
            self.assertFalse(poll_hint.flagged(tool, command, background), command)


class CodeTest(unittest.TestCase):

    def test_data_and_scripts(self):
        self.assertEqual(poll_hint.code("echo 'a; b' \"c\" x"), "echo _ _ x")
        self.assertEqual(poll_hint.code("cat <<'E'\nuntil x\nE\nls"), "cat  <<_ \nls")
        got = poll_hint.code("timeout 5 bash -c 'until a; do sleep 1; done'")
        self.assertEqual(got, "timeout 5 bash -c  \x01until a; do sleep 1; done\x02 ")


class ReviewNotesTest(unittest.TestCase):
    """Plugin 0.9.41: the 0.9.39 review notes, and `classify` (what usage.py counts)."""

    def test_rest_of_a_detached_script_is_no_foreground_wait(self):
        wait = "timeout 540 sh -c 'until grep -q x f; do sleep 15; done; echo hi'"
        self.assertTrue(poll_hint.flagged("Bash", wait + " &", False))
        self.assertFalse(poll_hint.flagged("Bash", wait, False))
        self.assertFalse(poll_hint.flagged("Bash", wait + " && echo ok", False))

    def test_length_expansion_is_code_not_a_comment(self):
        self.assertTrue(poll_hint.flagged(
            "Bash", "n=${#a}; until grep -q x f; do sleep 5; done", False))
        self.assertFalse(poll_hint.flagged("Bash", "ls # until x; do sleep 5; done", False))

    def test_classify(self):
        marker = "timeout 540 sh -c 'until grep -qx END r.log; do sleep 15; done'"
        ready = "timeout 30 sh -c 'until curl -sf localhost:1; do sleep 1; done'"
        for command, background, kind in (
                (marker, False, "marker"), (ready, False, "ready"),
                ("until [ -s r.txt ]; do sleep 20; done", False, "poll"),
                (marker + "; " + marker, False, "poll"),
                ("until grep -q x f; do sleep 30; done", True, "background"),
                ("make all > b.log 2>&1", True, None), ("pytest -q", False, None)):
            self.assertEqual(poll_hint.classify("Bash", command, background), kind, command)


class LineTest(unittest.TestCase):

    def setUp(self):
        self.marks = set()
        self.saved = os.environ.pop("MANAGER_POLL_HINT", None)
        self.addCleanup(self.restore)

    def restore(self):
        os.environ.pop("MANAGER_POLL_HINT", None)
        if self.saved is not None:
            os.environ["MANAGER_POLL_HINT"] = self.saved

    def mark(self, key, keep_out=()):
        if key in self.marks:
            return False
        self.marks.add(key)
        return True

    def test_once_per_agent(self):
        poll = "until [ -s r.txt ]; do sleep 20; done"
        first = poll_hint.line(data(poll, agent_id="a1"), self.mark)
        self.assertTrue(first.startswith("manager-plugin: a wait or poll loop: "), first)
        self.assertEqual(len(first.splitlines()), 1)
        self.assertIn("Repeat the command to run it anyway.", first)
        self.assertIsNone(poll_hint.line(data(poll, agent_id="a1"), self.mark))
        other = "for i in $(seq 1 9); do tail -1 r.log | grep -q OK && break; sleep 30; done"
        self.assertIsNone(poll_hint.line(data(other, agent_id="a1"), self.mark))
        self.assertEqual(poll_hint.line(data(poll, agent_id="a2"), self.mark), first)
        self.assertEqual(poll_hint.line(data(poll), self.mark), first)  # the main agent

    def test_silent_cases(self):
        poll = "until [ -s r.txt ]; do sleep 20; done"
        self.assertIsNone(poll_hint.line(dict(data(poll), session_id=""), self.mark))
        self.assertIsNone(poll_hint.line(data("pytest -q"), self.mark))
        self.assertIsNone(poll_hint.line({"session_id": "s1", "tool_input": "x"}, self.mark))
        self.assertIsNone(poll_hint.line([], self.mark))
        for value in ("off", "0", "false", "No"):
            os.environ["MANAGER_POLL_HINT"] = value
            self.assertIsNone(poll_hint.line(data(poll), self.mark), value)
        self.assertEqual(self.marks, set())


@unittest.skipIf(shutil.which("sh") is None, "no sh on PATH: the hook cannot run here")
class HookTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)

    def run_hook(self, payload, **env):
        state, work = os.path.join(self.tmp, "state"), os.path.join(self.tmp, "work")
        os.makedirs(state, exist_ok=True)
        os.makedirs(work, exist_ok=True)  # the cwds: the state folder is kept out of them
        base = dict(ENV, TMPDIR=state, TEMP=state, TMP=state)
        base.pop("MANAGER_POLL_HINT", None)
        payload = dict(payload, cwd=work)
        p = subprocess.run(["sh", HOOK], input=json.dumps(payload).encode(),
                           capture_output=True, env=dict(base, **env), cwd=work, timeout=30)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def test_blocks_once_per_agent_then_allows(self):
        poll = data("timeout 590 bash -c 'until grep -q DONE out.log; do sleep 5; done'",
                    agent_id="a1")
        code, out, err = self.run_hook(poll)
        self.assertEqual((code, out), (2, ""), err)
        self.assertTrue(err.startswith("manager-plugin: a wait or poll loop: "), err)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertEqual(self.run_hook(poll), (0, "", ""))
        code, _, err = self.run_hook(dict(poll, agent_id="a2"))
        self.assertEqual(code, 2, err)

    def test_background_wait_and_powershell(self):
        code, _, err = self.run_hook(data("sh -c 'until [ -f done.txt ]; do sleep 30; done'",
                                          background=True, agent_id="b1"))
        self.assertEqual(code, 2, err)
        code, _, err = self.run_hook(data("while (-not (Test-Path x)) { Start-Sleep 5 }",
                                          tool="PowerShell", agent_id="b2"))
        self.assertEqual(code, 2, err)

    def test_allowed_and_plain_commands_are_silent(self):
        for tool, command, background in PASSED:
            self.assertEqual(self.run_hook(data(command, tool, background)), (0, "", ""),
                             command)

    def test_off_switch_and_bad_input(self):
        poll = data("until [ -s r.txt ]; do sleep 20; done")
        for value in ("off", "0", "false", "no"):
            self.assertEqual(self.run_hook(poll, MANAGER_POLL_HINT=value), (0, "", ""), value)
        p = subprocess.run(["sh", HOOK], input=b"{not json sleep until", capture_output=True,
                           env=ENV, cwd=self.tmp, timeout=30)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))

    def test_no_record_inside_the_cwd(self):
        """A temp folder inside the cwd gets no record, so nothing is blocked (fails open)."""
        inside = os.path.join(self.tmp, "work", "tmp")
        os.makedirs(inside)
        poll = data("until [ -s r.txt ]; do sleep 20; done")
        self.assertEqual(self.run_hook(poll, TMPDIR=inside, TEMP=inside, TMP=inside),
                         (0, "", ""))
        self.assertEqual(os.listdir(inside), [])


if __name__ == "__main__":
    unittest.main()
