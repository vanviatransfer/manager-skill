"""The hook wrappers find their Python script from `$0` with either separator: Git Bash on
Windows may start them as `sh C:\\...\\hooks\\scan-guard.sh`, where `${0%/*}` strips nothing.
python3 -m unittest discover -s <this folder>"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.normpath(os.path.join(HERE, ".."))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(HERE))  # portability.py, in the plugin folder
import portability  # noqa: E402

WRAPPERS = sorted(glob.glob(os.path.join(HERE, "*.sh")))
FINDS_ITS_FOLDER = ("agent-paths.sh", "codemap-commit-check.sh", "codemap-rules-version.sh",
                    "codemap-search-nudge.sh", "manager-context-watch.sh",
                    "manager-resume-nudge.sh", "poll-hint.sh", "scan-guard.sh")
TAKES_ITS_ROOT = ("agent-paths.sh", "codemap-search-nudge.sh", "scan-guard.sh")


needs_sh = unittest.skipUnless(shutil.which("sh"), "needs sh")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def snippet(path):
    """The wrapper's own lines that derive its folder (`here=`) and, where it has one, the plugin
    root (the `case "$root:$0" in` block), as they stand in the file."""
    lines = read(path).splitlines()
    out = [line for line in lines if line.startswith("here=")]
    if 'case "$root:$0" in' in lines:
        start = lines.index('case "$root:$0" in')
        out += ["root=${CLAUDE_PLUGIN_ROOT:-}"] + lines[start:lines.index("esac", start) + 1]
    return "\n".join(out)


def run_sh_file(code, zero, env=None):
    """Stdout of the sh code `code` with the value `zero` in place of `$0`. The code goes in a
    script file with `$0` read as `$1`, and `zero` as that argument: through `sh -c <code>` on
    Windows, the command line's parsing changes the backslashes in `[/\\]` (the snippet then
    split nothing), and a file run with sh can't be given another `$0`."""
    assert "$1" not in code and "${1" not in code
    fd, script = tempfile.mkstemp(suffix=".sh")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(code.replace("${0", "${1").replace("$0", "$1") + "\n")
        p = subprocess.run(["sh", script, zero], capture_output=True, env=env)
    finally:
        os.remove(script)
    if p.returncode:
        raise AssertionError(p.stderr.decode())
    return p.stdout.decode()


def run_snippet(path, zero, plugin_root=None):
    """(here, root) after the wrapper's snippet ran with `$0` = zero."""
    env = dict(os.environ)
    env.pop("CLAUDE_PLUGIN_ROOT", None)
    if plugin_root is not None:
        env["CLAUDE_PLUGIN_ROOT"] = plugin_root
    out = run_sh_file(snippet(path) + '\nprintf "%s\\n%s" "$here" "${root-}"', zero, env)
    here, root = out.split("\n")
    return here, root


class SnippetTest(unittest.TestCase):
    """The path-splitting lines themselves, run in sh with Windows- and POSIX-style `$0`."""

    def test_every_wrapper_that_needs_its_folder_has_the_snippet(self):
        names = [os.path.basename(p) for p in WRAPPERS]
        for name in names:
            text = read(os.path.join(HERE, name))
            self.assertNotIn("${0%/*}", text, name)  # `/` only: Windows paths break it
            self.assertEqual(name in FINDS_ITS_FOLDER, "here=${0%[/\\\\]*}" in text, name)
            self.assertEqual(name in TAKES_ITS_ROOT,
                             ":/* | :[A-Za-z]:[/\\\\]* | :\\\\\\\\*) root=\"$here/..\" ;;" in text,
                             name)
            if "$here" in text:
                self.assertIn('script="$here/../skills/', text, name)

    @needs_sh
    def test_backslash_and_drive_paths(self):
        cases = (
            ("C:\\Users\\o\\plugin\\hooks\\x.sh", "C:\\Users\\o\\plugin\\hooks", True),
            ("c:/Users/o/plugin/hooks/x.sh", "c:/Users/o/plugin/hooks", True),
            ("C:/Users/o/plugin\\hooks\\x.sh", "C:/Users/o/plugin\\hooks", True),
            ("C:\\a b\\plugin\\hooks/x.sh", "C:\\a b\\plugin\\hooks", True),
            ("\\\\server\\share\\plugin\\hooks\\x.sh", "\\\\server\\share\\plugin\\hooks", True),
            ("plugin\\hooks\\x.sh", "plugin\\hooks", False),
            ("C:plugin\\hooks\\x.sh", "C:plugin\\hooks", False),  # drive-relative: no root
        )
        for path in [os.path.join(HERE, n) for n in FINDS_ITS_FOLDER]:
            name = os.path.basename(path)
            for zero, here, absolute in cases:
                got = run_snippet(path, zero.replace("x.sh", name))
                self.assertEqual(got[0], here, (name, zero))
                if name in TAKES_ITS_ROOT:
                    self.assertEqual(got[1], here + "/.." if absolute else "", (name, zero))
                    self.assertEqual(run_snippet(path, zero, "/r")[1], "/r", (name, zero))

    @needs_sh
    def test_posix_paths_as_before(self):
        """`/` paths give what `${0%/*}` gave, and the root only for an absolute `$0`."""
        for path in [os.path.join(HERE, n) for n in FINDS_ITS_FOLDER]:
            name = os.path.basename(path)
            for zero in ("/home/u/.claude/plugins/m/hooks/" + name, "hooks/" + name,
                         "./" + name, name, "/" + name, "/a b/c'd/hooks/" + name):
                old = run_sh_file('printf %s "${0%/*}"', zero)
                here, root = run_snippet(path, zero)
                self.assertEqual(here, old, (name, zero))
                if name in TAKES_ITS_ROOT:
                    self.assertEqual(root, old + "/.." if zero.startswith("/") else "",
                                     (name, zero))


@needs_sh
class RealPathTest(unittest.TestCase):
    """The three wrappers that run scan_guard.py and search_nudge.py, started from where they
    stand as `sh <os.path.join(HERE, name)>` with CLAUDE_PLUGIN_ROOT unset, as the tests and Git
    Bash on Windows start them (there `$0` is `C:\\...\\hooks\\<name>.sh`, which `${0%/*}` leaves
    whole). Each must run its Python check and name the plugin's own scripts. Not skipped
    anywhere: on Windows it covers the backslash `$0`, elsewhere the POSIX one."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.root = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.root, ".git"))
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, ".codemap.json"), "w", encoding="utf-8") as fh:
            fh.write('{"map": "map.md"}\n')
        with open(os.path.join(self.root, "src", "a.py"), "w", encoding="utf-8") as fh:
            fh.write("x = 1\n")
        state = os.path.join(self.tmp, "state")
        os.mkdir(state)
        self.env = dict(os.environ, TMPDIR=state, TEMP=state, TMP=state,
                        PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("CLAUDE_PLUGIN_ROOT", None)

    def run_hook(self, name, data, *args):
        p = subprocess.run(["sh", os.path.join(HERE, name)] + list(args),
                           input=json.dumps(data).encode(), capture_output=True, env=self.env)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def tool(self, name, **tool_input):
        return {"session_id": "s1", "transcript_path": "/t/s1.jsonl", "cwd": self.root,
                "hook_event_name": "PreToolUse", "tool_name": name, "tool_input": tool_input}

    def script(self, skill, name):
        """The plugin script's path as the hooks print it (`/` on Windows)."""
        return portability.slashed(os.path.join(PLUGIN, "skills", skill, "scripts", name))

    def test_scan_guard_runs_its_python_check(self):
        code, _, err = self.run_hook("scan-guard.sh", self.tool("Bash", command="find / -name x"))
        self.assertEqual(code, 2, err)
        self.assertIn("manager-plugin: scan refused (`find` over `/`)", err)  # scan_guard.py's
        self.assertNotIn("a find over a filesystem root", err)  # not the no-Python fallback
        self.assertIn('"%s"' % self.script("code-map", "codemap.py"), err)
        code, _, err = self.run_hook("scan-guard.sh", self.tool("Grep", pattern="x", path="/"))
        self.assertEqual(code, 2, "Glob and Grep: only scan_guard.py refuses them")

    def test_search_nudge_runs_its_python_check(self):
        code, _, err = self.run_hook("codemap-search-nudge.sh", self.tool("Grep", pattern="foo"))
        self.assertEqual(code, 2, err)
        self.assertIn("manager-plugin: map first:", err)
        self.assertIn('"%s"' % self.script("code-map", "codemap.py"), err)

    def test_agent_paths_prints_the_start_line(self):
        data = {"session_id": "s", "cwd": self.root, "hook_event_name": "SubagentStart",
                "agent_id": "a1", "agent_type": "manager-plugin:worker"}
        code, out, err = self.run_hook("agent-paths.sh", data, "SubagentStart")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.strip(), "agent-paths.sh printed nothing")
        context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn('"%s"' % self.script("code-map", "codemap.py"), context)
        self.assertIn('"%s"' % self.script("self-training-skills", "skilltrain.py"), context)


@needs_sh
@unittest.skipIf(portability.WINDOWS, "a file name with \\ in it: POSIX only")
class BackslashZeroTest(unittest.TestCase):
    """The three wrappers that run scan_guard.py and search_nudge.py, started as
    `sh '<tmp>/plugin\\hooks\\<name>.sh'`: a file whose name has backslashes, beside a folder
    literally named `plugin\\hooks`, so the script resolves (through `<tmp>/plugin\\hooks/..`,
    i.e. `<tmp>`, whose `skills` is the plugin's) only when `$0` is split at a backslash."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        os.mkdir(os.path.join(self.tmp, "plugin\\hooks"))
        portability.symlink(self, os.path.join(PLUGIN, "skills"), os.path.join(self.tmp, "skills"))
        self.root = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.root, ".git"))
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, ".codemap.json"), "w", encoding="utf-8") as fh:
            fh.write('{"map": "map.md"}\n')
        with open(os.path.join(self.root, "src", "a.py"), "w", encoding="utf-8") as fh:
            fh.write("x = 1\n")
        state = os.path.join(self.tmp, "state")
        os.mkdir(state)
        self.env = dict(os.environ, TMPDIR=state, TEMP=state, TMP=state, HOME="/home/tester",
                        PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("CLAUDE_PLUGIN_ROOT", None)

    def wrapper(self, name):
        path = os.path.join(self.tmp, "plugin\\hooks\\" + name)
        shutil.copyfile(os.path.join(HERE, name), path)
        return path

    def run_hook(self, path, data, *args):
        p = subprocess.run(["sh", path] + list(args), input=json.dumps(data).encode(),
                           capture_output=True, env=self.env)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def tool(self, name, **tool_input):
        return {"session_id": "s1", "transcript_path": "/t/s1.jsonl", "cwd": self.root,
                "hook_event_name": "PreToolUse", "tool_name": name, "tool_input": tool_input}

    def test_scan_guard_runs_its_python_check(self):
        code, _, err = self.run_hook(self.wrapper("scan-guard.sh"),
                                     self.tool("Bash", command="find / -name x"))
        self.assertEqual(code, 2)
        self.assertIn("manager-plugin: scan refused (`find` over `/`)", err)  # scan_guard.py's
        self.assertNotIn("a find over a filesystem root", err)  # not the no-Python fallback
        code, _, err = self.run_hook(self.wrapper("scan-guard.sh"),
                                     self.tool("Grep", pattern="x", path="/"))
        self.assertEqual(code, 2, "Glob and Grep: only scan_guard.py refuses them")

    def test_search_nudge_runs_its_python_check(self):
        code, _, err = self.run_hook(self.wrapper("codemap-search-nudge.sh"),
                                     self.tool("Grep", pattern="foo"))
        self.assertEqual(code, 2)
        self.assertIn("manager-plugin: map first:", err)

    def test_agent_paths_prints_the_start_line(self):
        data = {"session_id": "s", "cwd": self.root, "hook_event_name": "SubagentStart",
                "agent_id": "a1", "agent_type": "manager-plugin:worker"}
        code, out, err = self.run_hook(self.wrapper("agent-paths.sh"), data, "SubagentStart")
        self.assertEqual((code, err), (0, ""))
        context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("codemap.py", context)
        self.assertIn("skilltrain.py", context)
        self.env["CLAUDE_PLUGIN_ROOT"] = PLUGIN
        code, out, _ = self.run_hook(self.wrapper("agent-paths.sh"), data, "SubagentStart")
        self.assertIn(os.path.join(PLUGIN, "skills", "code-map", "scripts", "codemap.py"),
                      json.loads(out)["hookSpecificOutput"]["additionalContext"])


@unittest.skipIf(portability.WINDOWS, "sh-script stand-ins for python3, python and py: POSIX only "
                                      "[not verified on Windows]")
class WindowsAppsStubTest(unittest.TestCase):
    """On Windows, `python3` and `python` are often Microsoft Store stubs under
    `...\\Microsoft\\WindowsApps\\` that only fail (exit 9009), slowly. Every wrapper with the Python
    lookup tries such a candidate only after `py -3`, and still tries it last (a Store Python is a
    real one there). Stand-ins on PATH: a stub folder first, a `py` that runs this Python."""

    WRAPPERS = ("agent-paths.sh", "codemap-commit-check.sh", "codemap-rules-version.sh",
                "codemap-search-nudge.sh", "manager-context-watch.sh",
                "manager-resume-nudge.sh", "poll-hint.sh", "scan-guard.sh")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.root = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.root, ".git"))
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, ".codemap.json"), "w", encoding="utf-8") as fh:
            fh.write('{"map": "map.md"}\n')
        with open(os.path.join(self.root, "src", "a.py"), "w", encoding="utf-8") as fh:
            fh.write("x = 1\n")
        home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(home, ".claude", "manager-runs", "active"))
        with open(os.path.join(home, ".claude", "manager-runs", "active", "s1"), "w",
                  encoding="utf-8") as fh:
            fh.write("R2026-01-01-0900\n")
        state = os.path.join(self.tmp, "state")
        os.mkdir(state)
        self.log = os.path.join(self.tmp, "ran.log")
        self.env = dict(os.environ, TMPDIR=state, TEMP=state, TMP=state, HOME=home,
                        PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("CLAUDE_PLUGIN_ROOT", None)

    def command(self, folder, name, body):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("#!/bin/sh\necho %s >> '%s'\n%s\n" % (name, self.log, body))
        os.chmod(path, 0o755)

    def path(self, *folders):
        self.env["PATH"] = os.pathsep.join(folders + (os.environ.get("PATH", ""),))

    def ran(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return fh.read().split()

    def inputs(self):
        tool = {"session_id": "s1", "transcript_path": "/t/s1.jsonl", "cwd": self.root,
                "hook_event_name": "PreToolUse"}
        return (
            ("agent-paths.sh", {"session_id": "s1", "cwd": self.root,
                                "hook_event_name": "SubagentStart", "agent_id": "a1",
                                "agent_type": "manager-plugin:worker"}, ["SubagentStart"]),
            ("codemap-commit-check.sh", dict(tool, tool_name="Bash",
                                             tool_input={"command": "git commit -m x"}), []),
            ("codemap-rules-version.sh", {"session_id": "s1", "cwd": self.root,
                                          "hook_event_name": "SessionStart"}, []),
            ("codemap-search-nudge.sh", dict(tool, tool_name="Grep",
                                             tool_input={"pattern": "foo"}), []),
            ("manager-context-watch.sh", dict(tool, hook_event_name="PostToolUse",
                                              tool_name="Bash", tool_input={"command": "ls"}),
             []),
            ("manager-resume-nudge.sh", dict(tool, tool_name="SendMessage",
                                             tool_input={"to": "a1", "message": "m"}), []),
            ("poll-hint.sh", dict(tool, tool_name="Bash", tool_input={"command": (
                "timeout 540 sh -c 'until grep -qx END t.log; do sleep 15; done'")}), []),
            ("scan-guard.sh", dict(tool, tool_name="Bash", tool_input={"command": "ls -la"}), []))

    def run_all(self):
        """{wrapper: (exit code, stdout, stderr, the stand-ins it ran)}, each from a clean log."""
        found = {}
        for name, data, args in self.inputs():
            if os.path.exists(self.log):
                os.remove(self.log)
            p = subprocess.run(["sh", os.path.join(HERE, name)] + args,
                               input=json.dumps(data).encode(), capture_output=True,
                               env=self.env, timeout=60)
            found[name] = (p.returncode, p.stdout.decode(), p.stderr.decode(), self.ran())
        self.assertEqual(sorted(found), sorted(self.WRAPPERS))
        return found

    def test_every_wrapper_with_the_lookup_is_covered(self):
        for path in WRAPPERS:
            name = os.path.basename(path)
            text = read(path)
            self.assertEqual('. "$here/find-python.sh"' in text, name in self.WRAPPERS, name)
            self.assertNotIn("for c in python3", text, name)  # one shared lookup, no copies
            self.assertNotIn("command -v python", text, name)

    @needs_sh
    def test_a_windowsapps_stub_is_never_run_when_py_works(self):
        stubs = os.path.join(self.tmp, "Users", "o", "AppData", "Local", "Microsoft", "WindowsApps")
        for name in ("python3", "python"):
            self.command(stubs, name, "sleep 2\nexit 49")  # 9009, as an exit status
        self.command(os.path.join(self.tmp, "launcher"), "py",
                     '[ "$1" = -3 ] || exit 3\nshift\nexec "%s" "$@"' % sys.executable)
        self.path(stubs, os.path.join(self.tmp, "launcher"))
        found = self.run_all()
        for name, (code, out, err, ran) in found.items():
            self.assertEqual(ran, ["py"], (name, code, out, err))
        self.assertEqual(found["codemap-search-nudge.sh"][0], 2)
        self.assertIn("manager-plugin: map first:", found["codemap-search-nudge.sh"][2])
        self.assertIn("hookSpecificOutput", found["agent-paths.sh"][1])
        self.assertEqual(found["scan-guard.sh"][:3], (0, "", ""))

    @needs_sh
    def test_a_store_python_under_windowsapps_still_runs_last(self):
        if shutil.which("py", path=os.environ.get("PATH", "")):
            self.skipTest("a real `py` on PATH")
        stubs = os.path.join(self.tmp, "AppData", "Local", "Microsoft", "WINDOWSAPPS")
        self.command(stubs, "python3", 'exec "%s" "$@"' % sys.executable)
        self.command(stubs, "python", "exit 49")
        self.path(stubs)
        found = self.run_all()
        for name, (code, out, err, ran) in found.items():
            self.assertEqual(ran, ["python3"], (name, code, out, err))
        self.assertEqual(found["codemap-search-nudge.sh"][0], 2)
        self.assertIn("hookSpecificOutput", found["agent-paths.sh"][1])
        self.assertEqual(found["scan-guard.sh"][:3], (0, "", ""))

    @needs_sh
    def test_a_python_elsewhere_runs_first_as_before(self):
        folder = os.path.join(self.tmp, "usr", "bin")
        self.command(folder, "python3", 'exec "%s" "$@"' % sys.executable)
        self.command(os.path.join(self.tmp, "launcher"), "py", "exit 3")
        self.path(folder, os.path.join(self.tmp, "launcher"))
        for name, (code, out, err, ran) in self.run_all().items():
            self.assertEqual(ran, ["python3"], (name, code, out, err))


@needs_sh
class FindPythonTest(unittest.TestCase):
    """find-python.sh, the wrappers' shared lookup, sourced by a small script whose function
    prints the candidate it is given (`try:<name>:<arg>:<path>`) and runs it; `left` once
    mp_python returns 0 with no candidate left (`left 1`: it returned 1, the fallback case).
    PATH holds only the test's folders. Stand-ins print their own name and exit with a set
    status. Paths are compared from the test folder on, with `/` and without `.exe` (Git Bash
    prints `/tmp/...` and finds `x.exe` as `x`)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.env = dict(os.environ, PATH="")
        self.env.pop("MANAGER_PYTHON", None)

    def command(self, folder, name, status):
        folder = os.path.join(self.tmp, folder)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("#!/bin/sh\necho ran:%s\nexit %d\n" % (name, status))
        os.chmod(path, 0o755)
        return self.short(path)

    def short(self, path):
        """`path` from the test folder's name on, with `/`, without `.exe`."""
        path = path.replace("\\", "/").split(os.path.basename(self.tmp), 1)[-1]
        return path[:-4] if path.endswith(".exe") else path

    def path(self, *folders):
        self.env["PATH"] = os.pathsep.join(os.path.join(self.tmp, f) for f in folders)

    def lookup(self, cwd=None, fallback="", raw=False):
        """The lines the script printed and its exit code (`raw`: the `try|` lines as printed,
        `try|<name>|<arg>|<path>`)."""
        script = os.path.join(self.tmp, "t.sh")
        with open(script, "w", encoding="utf-8", newline="\n") as fh:
            fh.write('. "%s"\n'
                     'run_py() {\n'
                     '  echo "try|$mp_name|$mp_arg|$mp_exe"\n'
                     '  "$mp_exe" $mp_arg\n'
                     '}\n'
                     'mp_python run_py %s\n'
                     'echo "left $?"\n' % (os.path.join(HERE, "find-python.sh"), fallback))
        p = subprocess.run([shutil.which("sh"), script], capture_output=True, env=self.env,
                           timeout=60, cwd=cwd)
        lines = p.stdout.decode().split("\n")[:-1]
        if not raw:
            lines = [self.tried(x) if x.startswith("try|") else x for x in lines]
        return [x[:4] if x == "left 0" else x for x in lines], p.returncode

    def tried(self, line):
        """`try:<name>:<arg>:<path>`, a path name (MANAGER_PYTHON) shortened as the path."""
        head, name, arg, path = line.split("|", 3)
        if "/" in name or "\\" in name:
            name = self.short(name)
        return ":".join(("try", name, arg, self.short(path)))

    def test_a_windowsapps_folder_first_runs_py_before_its_stubs(self):
        self.command("AppData/Local/Microsoft/WindowsApps", "python3", 49)
        self.command("AppData/Local/Microsoft/WindowsApps", "python", 49)
        py = self.command("launcher", "py", 0)
        self.path("AppData/Local/Microsoft/WindowsApps", "launcher")
        self.assertEqual(self.lookup(), (["try:py -3:-3:" + py, "ran:py"], 0))

    def test_a_py_only_under_windowsapps_still_runs(self):
        """The py there is the real launcher (an app execution alias), not the Store stub: it
        keeps its third place, before the python3 and python stubs."""
        stubs = "AppData/Local/Microsoft/WindowsApps"
        py = self.command(stubs, "py", 0)
        self.path(stubs)
        self.assertEqual(self.lookup(), (["try:py -3:-3:" + py, "ran:py"], 0))
        p3 = self.command(stubs, "python3", 49)
        py = self.command(stubs, "py", 127)
        self.assertEqual(self.lookup(), (["try:py -3:-3:" + py, "ran:py",
                                          "try:python3::" + p3, "ran:python3", "left"], 0))

    def test_the_stubs_still_run_last_and_49_falls_through(self):
        stubs = "AppData/Local/Microsoft/WINDOWSAPPS"
        p3 = self.command(stubs, "python3", 49)
        p = self.command(stubs, "python", 49)
        py = self.command("launcher", "py", 127)
        self.path(stubs, "launcher")
        self.assertEqual(self.lookup(), (["try:py -3:-3:" + py, "ran:py",
                                          "try:python3::" + p3, "ran:python3",
                                          "try:python::" + p, "ran:python", "left"], 0))

    def test_manager_python_is_tried_first(self):
        mine = self.command("my python", "interp", 0)
        self.command("bin", "python", 0)
        self.path("bin")
        self.env["MANAGER_PYTHON"] = os.path.join(self.tmp, "my python", "interp")
        # Its name is its own path (the scripts print it quoted), never another candidate's.
        self.assertEqual(self.lookup(), (["try:%s::%s" % (mine, mine), "ran:interp"], 0))

    def test_manager_python_names_the_file_that_runs(self):
        """With or without `.exe`, mp_exe and mp_name are the same file. On Windows Git Bash
        runs `x` as `x.exe`, which Python's file check would not find: both name `x.exe`."""
        self.command("opt", "interp.exe", 0)
        self.path("opt")
        exe = os.path.join(self.tmp, "opt", "interp.exe")
        forms = (exe, exe[:-4]) if portability.WINDOWS else (exe,)
        for value in forms:
            self.env["MANAGER_PYTHON"] = value
            lines, code = self.lookup(raw=True)
            self.assertEqual(code, 0, value)
            self.assertEqual(lines[1:], ["ran:interp.exe"], value)
            self.assertEqual(lines[0], "try|%s||%s" % (exe, exe), value)

    def test_manager_python_with_no_other_candidate(self):
        mine = self.command("opt", "python.exe", 0)
        os.makedirs(os.path.join(self.tmp, "empty"))
        self.path("empty")
        self.env["MANAGER_PYTHON"] = os.path.join(self.tmp, "opt", "python.exe")
        self.assertEqual(self.lookup(), (["try:%s::%s" % (mine, mine), "ran:python.exe"], 0))

    def test_manager_python_with_windowsapps_stubs_only(self):
        stubs = "AppData/Local/Microsoft/WindowsApps"
        self.command(stubs, "python3", 49)
        self.command(stubs, "python", 49)
        mine = self.command("opt", "interp", 0)
        self.path(stubs)
        self.env["MANAGER_PYTHON"] = os.path.join(self.tmp, "opt", "interp")
        self.assertEqual(self.lookup(), (["try:%s::%s" % (mine, mine), "ran:interp"], 0))

    def test_a_missing_or_relative_manager_python_is_ignored(self):
        p3 = self.command("bin", "python3", 0)
        self.path("bin")
        for value in (os.path.join(self.tmp, "nowhere", "python3"), "bin/python3",
                      os.path.join(self.tmp, "bin")):
            self.env["MANAGER_PYTHON"] = value
            self.assertEqual(self.lookup(), (["try:python3::" + p3, "ran:python3"], 0), value)

    def test_a_candidate_exiting_1_goes_on_to_py(self):
        """A Python that ran and failed (e.g. a shim with no version set): the next candidate
        outside WindowsApps still runs."""
        stubs = "AppData/Local/Microsoft/WindowsApps"
        p3 = self.command("bin", "python3", 1)
        py = self.command("launcher", "py", 0)
        self.command(stubs, "python", 0)
        self.path(stubs, "bin", "launcher")
        self.assertEqual(self.lookup(), (["try:python3::" + p3, "ran:python3",
                                          "try:py -3:-3:" + py, "ran:py"], 0))

    def test_a_candidate_exiting_1_never_runs_a_stub(self):
        """After a failure only WindowsApps stubs are left: fail open, no stub runs."""
        stubs = "AppData/Local/Microsoft/WindowsApps"
        p3 = self.command("bin", "python3", 1)  # a shim that runs and fails
        self.command(stubs, "python3", 0)
        self.command(stubs, "python", 0)
        self.path("bin", stubs)
        self.assertEqual(self.lookup(), (["try:python3::" + p3, "ran:python3"], 0))

    def test_127_and_126_fall_through_as_does_2(self):
        p3 = self.command("bin", "python3", 127)
        p = self.command("bin", "python", 126)
        py = self.command("bin", "py", 2)
        self.path("bin")
        self.assertEqual(self.lookup(), (["try:python3::" + p3, "ran:python3",
                                          "try:python::" + p, "ran:python",
                                          "try:py -3:-3:" + py, "ran:py", "left"], 0))

    def test_a_path_entry_with_spaces_and_an_exe_name(self):
        p = self.command("Program Files/Python", "python.exe", 0)
        if not portability.WINDOWS:  # Git Bash: a `#!` file is always executable
            self.command("other", "python3", 0)
            os.chmod(os.path.join(self.tmp, "other", "python3"), 0o644)  # not executable
        self.path("empty", "other", "Program Files/Python")
        self.assertEqual(self.lookup(), (["try:python::" + p, "ran:python.exe"], 0))

    def test_the_first_match_on_path_wins(self):
        first = self.command("a", "python3", 0)
        self.command("b", "python3", 0)
        self.path("a", "b")
        self.assertEqual(self.lookup(), (["try:python3::" + first, "ran:python3"], 0))

    def test_no_python_at_all(self):
        os.makedirs(os.path.join(self.tmp, "empty"))
        self.path("empty")
        self.assertEqual(self.lookup(), (["left"], 0))

    @unittest.skipIf(portability.WINDOWS, "Git Bash rewrites PATH from the Windows form")
    def test_a_trailing_empty_path_entry_is_the_current_folder(self):
        os.makedirs(os.path.join(self.tmp, "empty"))
        self.command("here", "python3", 0)
        self.env["PATH"] = os.path.join(self.tmp, "empty") + ":"
        self.assertEqual(self.lookup(cwd=os.path.join(self.tmp, "here")),
                         (["try:python3::./python3", "ran:python3"], 0))

    def test_a_failure_with_a_fallback_returns_1(self):
        stubs = "AppData/Local/Microsoft/WindowsApps"
        p3 = self.command("bin", "python3", 1)
        p = self.command("bin", "python", 3)
        self.command(stubs, "python3", 0)
        self.path("bin", stubs)
        self.assertEqual(self.lookup(fallback="fallback"),
                         (["try:python3::" + p3, "ran:python3", "try:python::" + p, "ran:python",
                           "left 1"], 0))

    def tools(self):
        """A `tools` folder with cat and grep (the wrappers' own needs) running the real ones."""
        tools = os.path.join(self.tmp, "tools")
        os.makedirs(tools)
        for name in ("cat", "grep"):
            real = shutil.which(name)
            if not real:
                self.skipTest("needs %s" % name)
            with open(os.path.join(tools, name), "w", encoding="utf-8", newline="\n") as fh:
                fh.write('#!/bin/sh\nexec "%s" "$@"\n' % real)
            os.chmod(os.path.join(tools, name), 0o755)

    def hook(self, name, data, *args):
        p = subprocess.run([shutil.which("sh"), os.path.join(HERE, name)] + list(args),
                           input=json.dumps(data).encode(), capture_output=True, env=self.env,
                           timeout=60)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def test_a_wrapper_without_python_fails_open(self):
        self.tools()
        self.path("tools")
        data = {"session_id": "s1", "cwd": self.tmp, "hook_event_name": "PreToolUse",
                "tool_name": "Grep", "tool_input": {"pattern": "foo"}}
        for name in ("codemap-search-nudge.sh", "poll-hint.sh", "agent-paths.sh"):
            self.assertEqual(self.hook(name, data), (0, "", ""), name)

    def test_scan_guard_falls_back_when_its_python_fails(self):
        self.tools()
        self.command("bin", "python3", 1)  # e.g. a shim that runs but fails
        self.command("AppData/Local/Microsoft/WindowsApps", "python", 0)  # a stub: never run
        self.path("tools", "bin", "AppData/Local/Microsoft/WindowsApps")
        tool = {"session_id": "s1", "cwd": self.tmp, "hook_event_name": "PreToolUse",
                "tool_name": "Bash"}
        code, out, err = self.hook("scan-guard.sh", dict(tool, tool_input={"command": "find /"}))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("manager-plugin: scan refused: a find over a filesystem root", err)
        self.assertEqual(self.hook("scan-guard.sh", dict(tool, tool_input={"command": "ls -la"})),
                         (0, "", ""))

    def test_messages_name_manager_python_by_its_path(self):
        """MANAGER_PYTHON with only WindowsApps stubs on PATH: the start line and the search
        nudge name it, quoted, never `python3` (a stub there)."""
        self.tools()
        stubs = "AppData/Local/Microsoft/WindowsApps"
        self.command(stubs, "python3", 49)
        self.command(stubs, "python", 49)
        self.path("tools", stubs)
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        with open(os.path.join(repo, ".codemap.json"), "w", encoding="utf-8") as fh:
            fh.write('{"map": "map.md"}\n')
        state = os.path.join(self.tmp, "state")
        os.mkdir(state)
        self.env.update(CLAUDE_PLUGIN_ROOT=PLUGIN, TMPDIR=state,
                        TEMP=state, TMP=state, HOME=os.path.join(self.tmp, "home"),
                        PYTHONDONTWRITEBYTECODE="1")
        sys.path.insert(0, os.path.join(PLUGIN, "skills", "code-map", "scripts"))
        try:
            import search_nudge
        finally:
            sys.path.pop(0)
        mine = search_nudge.python_command(sys.executable)  # bare or quoted
        forms = [sys.executable]
        if portability.WINDOWS and sys.executable.lower().endswith(".exe"):
            forms.append(sys.executable[:-4])  # Git Bash runs it; it names the .exe file
        for value in forms:
            self.env["MANAGER_PYTHON"] = value
            self.check_messages(repo, mine, "s%d" % len(value))  # a session each: shown once

    def check_messages(self, repo, mine, session):
        code, _, err = self.hook("codemap-search-nudge.sh", {
            "session_id": session, "cwd": repo, "hook_event_name": "PreToolUse",
            "tool_name": "Grep", "tool_input": {"pattern": "foo"}})
        self.assertEqual(code, 2, err)
        self.assertIn("manager-plugin: map first: run %s " % mine, err)
        code, out, err = self.hook("agent-paths.sh", {
            "session_id": session, "cwd": repo, "hook_event_name": "SubagentStart",
            "agent_id": "a1", "agent_type": "manager-plugin:worker"}, "SubagentStart")
        self.assertEqual((code, err), (0, ""))
        context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn(mine + " ", context)
        self.assertNotIn("python3 ", context)


if __name__ == "__main__":
    unittest.main()
