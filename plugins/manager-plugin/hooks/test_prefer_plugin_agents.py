"""Tests for the plugin hooks (prefer-plugin-agents.sh, codemap-commit-check.sh,
codemap-rules-version.sh) and for the shell commands the manager skill's references give
(the briefs' plan-section read, the ignored-data guard in dispatch.md):
python3 -m unittest discover -s <this folder>"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # portability.py, in the plugin folder
import portability  # noqa: E402
HOOK = os.path.join(HERE, "prefer-plugin-agents.sh")
COMMIT_HOOK = os.path.join(HERE, "codemap-commit-check.sh")
RULES_HOOK = os.path.join(HERE, "codemap-rules-version.sh")
CODEMAP = os.path.join(HERE, "..", "skills", "code-map", "scripts", "codemap.py")
SKILLS = os.path.join(HERE, "..", "skills")
MANAGER = os.path.join(SKILLS, "manager")
ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")


needs_sh = unittest.skipUnless(shutil.which("sh"), "needs sh")


def run(payload):
    data = payload if isinstance(payload, str) else json.dumps(payload)
    p = subprocess.run(["sh", HOOK], input=data.encode(), capture_output=True)
    return p.returncode, p.stderr.decode()


def spawn(**tool_input):
    return {"tool_name": "Agent", "tool_input": tool_input}


class HookTest(unittest.TestCase):
    @needs_sh
    def test_general_purpose_is_blocked_with_guidance(self):
        code, err = run(spawn(subagent_type="general-purpose", prompt="fix the bug"))
        self.assertEqual(code, 2)
        for agent in ("worker", "researcher", "reviewer"):
            self.assertIn("manager-plugin:" + agent, err)
        self.assertNotIn("implementer", err)

    @needs_sh
    def test_missing_type_defaults_to_general_purpose(self):
        self.assertEqual(run(spawn(prompt="x", description="d"))[0], 2)

    @needs_sh
    def test_other_agents_pass(self):
        for t in ("manager-plugin:worker", "manager-plugin:implementer", "Explore", "Plan"):
            self.assertEqual(run(spawn(subagent_type=t, prompt="x"))[0], 0, t)

    @needs_sh
    def test_escape_hatch(self):
        p = spawn(subagent_type="general-purpose", prompt="[general-purpose: needs Gmail] x")
        self.assertEqual(run(p)[0], 0)

    @needs_sh
    def test_quoted_text_in_prompt_is_not_the_field(self):
        p = spawn(subagent_type="Explore", prompt='say "subagent_type": "general-purpose"')
        self.assertEqual(run(p)[0], 0)

    @needs_sh
    def test_pretty_printed_input(self):
        data = json.dumps(spawn(subagent_type="general-purpose", prompt="x"), indent=2)
        self.assertEqual(run(data)[0], 2)

    @needs_sh
    def test_null_type_and_name_variants_are_blocked(self):
        self.assertEqual(run(spawn(subagent_type=None, prompt="x"))[0], 2)
        for t in ("General-Purpose", "general_purpose", "GeneralPurpose"):
            self.assertEqual(run(spawn(subagent_type=t, prompt="x"))[0], 2, t)

    def test_hook_entry_fails_open_on_windows_without_bash(self):
        with open(os.path.join(os.path.dirname(HOOK), "hooks.json"), encoding="utf-8") as fh:
            entry = json.load(fh)["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(entry.get("onFailure"), "continue")

    @needs_sh
    def test_unexpected_input_fails_open(self):
        self.assertEqual(run("not json")[0], 0)
        self.assertEqual(run("")[0], 0)


class NamedSpawnTest(unittest.TestCase):
    """0.9.91: a plugin agent spawn with a "name" would start as a teammate under agent teams,
    so the hook blocks it whatever the variable says; prompt text and other types pass."""

    @needs_sh
    def test_named_plugin_spawn_is_blocked(self):
        for t in ("manager-plugin:worker", "Manager-Plugin:Reviewer", "researcher", "implementer"):
            code, err = run(spawn(subagent_type=t, prompt="x", name="w1"))
            self.assertEqual(code, 2, t)
            self.assertTrue(err.startswith('manager-plugin: drop "name"'), err)
            self.assertIn("teammate", err)
            self.assertEqual(len(err.strip().splitlines()), 1, err)

    @needs_sh
    def test_name_first_and_pretty_printed(self):
        data = json.dumps({"tool_name": "Agent", "tool_input": {
            "name": "w1", "subagent_type": "manager-plugin:worker", "prompt": "x"}}, indent=2)
        self.assertEqual(run(data)[0], 2)

    @needs_sh
    def test_unnamed_or_empty_name_passes(self):
        self.assertEqual(run(spawn(subagent_type="manager-plugin:worker", prompt="x")), (0, ""))
        self.assertEqual(run(spawn(subagent_type="manager-plugin:worker", prompt="x",
                                   name=""))[0], 0)

    @needs_sh
    def test_name_text_in_the_prompt_passes(self):
        for prompt in ('send {"name": "w1"} later', 'a,"name":"w1"', '"name":'):
            p = spawn(subagent_type="manager-plugin:worker", prompt=prompt, description="d")
            self.assertEqual(run(p), (0, ""), prompt)

    @needs_sh
    def test_similar_keys_pass(self):
        p = spawn(subagent_type="manager-plugin:worker", prompt="x", team_name="t")
        self.assertEqual(run(p)[0], 0)
        data = dict(spawn(subagent_type="manager-plugin:worker", prompt="x"), agent_id="a1",
                    agent_type="manager-plugin:worker")
        self.assertEqual(run(data)[0], 0)

    @needs_sh
    def test_named_non_plugin_type_is_not_blocked_by_this_branch(self):
        for t in ("Explore", "Plan", "my-agent"):
            self.assertEqual(run(spawn(subagent_type=t, prompt="x", name="e1")), (0, ""), t)
        code, err = run(spawn(subagent_type="general-purpose", prompt="x", name="g1"))
        self.assertEqual(code, 2)
        self.assertIn("general-purpose is blocked", err)
        self.assertNotIn('drop "name"', err)


class ReviewerGateTest(unittest.TestCase):
    """0.9.59: in a manager run, a reviewer-brief.md dispatch without the light-range field is
    refused; other prompts, and sessions without a run marker, pass."""
    FIELD = "Light-checked since last full review: none"

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        active = os.path.join(self.home, ".claude", "manager-runs", "active")
        os.makedirs(active)
        open(os.path.join(active, "s1"), "w").close()

    def gate(self, prompt, session="s1", agent="manager-plugin:reviewer", **extra):
        data = dict(spawn(subagent_type=agent, prompt=prompt), session_id=session, **extra)
        p = subprocess.run(["sh", HOOK], input=json.dumps(data).encode(), capture_output=True,
                           env=dict(os.environ, HOME=self.home))
        return p.returncode, p.stderr.decode()

    @needs_sh
    def test_reviewer_brief_without_the_field_is_refused(self):
        code, err = self.gate("Read references/reviewer-brief.md and review PR #3.")
        self.assertEqual(code, 2)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertTrue(err.startswith("manager-plugin: "), err)
        self.assertIn('"Light-checked since last full review:"', err)
        self.assertIn('review-round.md "Light range"', err)

    @needs_sh
    def test_passes(self):
        brief = "Read references/reviewer-brief.md and review PR #3."
        self.assertEqual(self.gate(brief + "\n" + self.FIELD), (0, ""))
        self.assertEqual(self.gate("Consult: is this design sound?"), (0, ""))
        self.assertEqual(self.gate(brief, session="s2"), (0, ""))
        self.assertEqual(self.gate(brief, agent_id="a1"), (0, ""))
        self.assertEqual(self.gate(brief, session="../s1"), (0, ""))

    @needs_sh
    def test_only_reviewer_dispatches_are_gated(self):
        """Review fix: an implementer, researcher or worker prompt naming the file passes; a
        fallback agent in the reviewer role is gated like the reviewer."""
        for agent, prompt in (
                ("manager-plugin:implementer", "Trim references/reviewer-brief.md by 20 words."),
                ("manager-plugin:researcher", "How does reviewer-brief.md word the verdict?"),
                ("manager-plugin:worker", "Review this diff; reviewer-brief.md is the model."),
                ("manager-plugin:fallback", "Read and follow reviewer-brief.md.\nRole: "
                                            "implementer")):
            self.assertEqual(self.gate(prompt, agent=agent), (0, ""), agent)
        fallback = "Read and follow references/reviewer-brief.md.\nRole: reviewer\nPR #3."
        self.assertEqual(self.gate(fallback, agent="manager-plugin:fallback")[0], 2)
        self.assertEqual(self.gate(fallback + "\n" + self.FIELD,
                                   agent="manager-plugin:fallback"), (0, ""))
        self.assertEqual(self.gate("Role: reviewer, no brief", agent="manager-plugin:fallback"),
                         (0, ""))
        # 0.9.60: `Role: reviewer` before the brief's path is gated too
        first = "Role: reviewer\nRead and follow references/reviewer-brief.md.\nPR #3."
        code, err = self.gate(first, agent="manager-plugin:fallback")
        self.assertEqual(code, 2)
        self.assertIn("Light-checked since last full review:", err)
        self.assertEqual(self.gate(first + "\n" + self.FIELD, agent="manager-plugin:fallback"),
                         (0, ""))

    @needs_sh
    def test_general_purpose_and_bare_reviewer_are_gated(self):
        """Round-2 fix: a general-purpose reviewer (`[general-purpose: <reason>]`, `Role:
        reviewer`) and a bare `reviewer` type are gated; a general-purpose implementer or worker
        naming the file passes; the general-purpose rule still holds after the gate."""
        hatch = "[general-purpose: no plugin agents]\n"
        brief = "Read and follow references/reviewer-brief.md.\nRole: reviewer\nPR #3."
        code, err = self.gate(hatch + brief, agent="general-purpose")
        self.assertEqual(code, 2)
        self.assertIn("Light-checked since last full review:", err)
        self.assertEqual(self.gate(hatch + brief + "\n" + self.FIELD, agent="general-purpose"),
                         (0, ""))
        code, err = self.gate(brief + "\n" + self.FIELD, agent="general-purpose")
        self.assertEqual(code, 2)  # no escape hatch: blocked as general-purpose
        self.assertIn("general-purpose is blocked", err)
        code, err = self.gate("Review PR #3 per reviewer-brief.md.", agent="reviewer")
        self.assertEqual(code, 2)
        self.assertIn("Light-checked since last full review:", err)
        self.assertEqual(self.gate("Review PR #3 per reviewer-brief.md.\n" + self.FIELD,
                                   agent="reviewer"), (0, ""))
        # 0.9.60: `Role: reviewer` before the brief's path is gated too
        first = hatch + "Role: reviewer\nRead and follow references/reviewer-brief.md.\nPR #3."
        code, err = self.gate(first, agent="general-purpose")
        self.assertEqual(code, 2)
        self.assertIn("Light-checked since last full review:", err)
        self.assertEqual(self.gate(first + "\n" + self.FIELD, agent="general-purpose"),
                         (0, ""))
        for role in ("implementer", "worker"):
            prompt = hatch + "Trim reviewer-brief.md by 20 words.\nRole: %s" % role
            self.assertEqual(self.gate(prompt, agent="general-purpose"), (0, ""), role)


class CodemapCommitCheckTest(unittest.TestCase):
    """codemap-commit-check.sh: blocks a `git commit` only in an opted-in repo with a stale map."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.root = os.path.join(self.tmp, "repo")
        self.env = dict(ENV, HOME=self.tmp)
        self.write("src/app.py", "def run():\n    pass\n")
        self.write("vault/index.md", "- [[map]]\n")
        self.git("init", "-q")
        self.git("add", "-A")
        self.codemap("build")
        self.git("add", "-A")
        self.git("commit", "-qm", "init")

    def write(self, rel, text):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", newline="\n", encoding="utf-8") as fh:
            fh.write(text)

    def git(self, *args):
        os.makedirs(self.root, exist_ok=True)
        subprocess.run(["git", "-C", self.root] + list(args), check=True, capture_output=True,
                       env=self.env)

    def codemap(self, *args):
        return subprocess.run([sys.executable, CODEMAP] + list(args) + ["--root", self.root],
                              capture_output=True, env=self.env).returncode

    def opt_in(self):
        self.write(".codemap.json", '{"vault": "vault", "map": "vault/map.md", '
                   '"commit_check": true}\n')
        self.codemap("build")

    def hook(self, command, cwd=None):
        data = json.dumps({"tool_name": "Bash", "cwd": cwd or self.root,
                           "tool_input": {"command": command}})
        p = subprocess.run(["sh", COMMIT_HOOK], input=data.encode(), capture_output=True,
                           env=self.env)
        return p.returncode, p.stderr.decode()

    @needs_sh
    def test_non_commit_commands_pass(self):
        self.opt_in()
        self.write("src/new.py", "def fresh():\n    pass\n")
        self.git("add", "-A")
        for cmd in ("git status", "git log --grep commit", "ls", "git commit-tree x"):
            self.assertEqual(self.hook(cmd)[0], 0, cmd)

    @needs_sh
    def test_without_opt_in_it_passes(self):
        self.write("src/new.py", "def fresh():\n    pass\n")
        self.git("add", "-A")
        self.assertEqual(self.codemap("check"), 1)
        self.assertEqual(self.hook("git commit -m x")[0], 0)

    @needs_sh
    def test_opted_in_stale_map_blocks_the_commit(self):
        self.opt_in()
        self.write("src/new.py", "def fresh():\n    pass\n")
        self.git("add", "-A")
        code, err = self.hook("git add -A && git commit -m 'add new'")
        self.assertEqual(code, 2)
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertIn("codemap.py\" build", err)
        self.assertIn("vault/map.md", err)
        for cmd in ('git -C "%s" commit -m x' % self.root, "cd %s && git commit -m x" % self.root,
                    "echo git commit"):
            self.assertEqual(self.hook(cmd, cwd=self.tmp)[0], 0, cmd)  # can't tell: fail open

    def test_a_python_it_cannot_check_is_not_printed(self):
        """A --python that is neither a known name nor an absolute path to a file: the line
        names the skill, never the raw value (unquoted, it would not run, or would expand)."""
        self.opt_in()
        self.write("src/new.py", "def fresh():\n    pass\n")
        self.git("add", "-A")
        data = json.dumps({"tool_name": "Bash", "cwd": self.root,
                           "tool_input": {"command": "git commit -m x"}})
        for bad in (os.path.join(self.tmp, "no where", "py$HOME"), "rm -rf"):
            p = subprocess.run([sys.executable, CODEMAP, "claude-hook", "--python", bad],
                               input=data.encode(), capture_output=True, env=self.env)
            err = p.stderr.decode()
            self.assertEqual(p.returncode, 2, err)
            self.assertIn("run the code-map skill's `build`, then `git add", err)
            self.assertNotIn(bad, err)

    @needs_sh
    def test_the_stale_line_names_only_what_git_add_can_take(self):
        """A one-page map has no page folder: `git add vault/map.md vault/map/` would fail on
        the folder and stage nothing. The hook runs before the command starts, so a build or a
        `git add` chained in front of the commit is blocked like the bare commit."""
        self.opt_in()
        self.write("src/new.py", "def fresh():\n    pass\n")
        self.git("add", "-A")
        code, err = self.hook("git commit -m x")
        self.assertEqual(code, 2)
        self.assertIn("then `git add -- vault/map.md`, each as a command of its own", err)
        self.assertNotIn("vault/map/", err)
        self.assertIn("one chained with the commit is not seen", err)
        chained = ('python3 "%s" build && git add vault/map.md && git commit -m x'
                   % CODEMAP.replace("\\", "/"))
        self.assertEqual(self.hook(chained), (code, err))
        self.assertEqual(self.codemap("build"), 0)  # the two commands the line names, in turn
        self.git("add", "--", "vault/map.md")
        self.assertEqual(self.hook("git commit -m x"), (0, ""))

    @needs_sh
    def test_a_rebuilt_map_left_unstaged_blocks_the_commit(self):
        """After `build` the working tree's map is current, but a commit takes the index: with
        the page not added, the stale map would be committed beside the new source file."""
        self.opt_in()
        self.git("add", "-A")
        self.git("commit", "-qm", "opt in")
        self.write("src/new.py", "def fresh():\n    pass\n")
        self.git("add", "-A")
        self.assertEqual(self.hook("git commit -m x")[0], 2)
        self.assertEqual(self.codemap("build"), 0)
        self.assertEqual(self.codemap("check"), 0)
        before = snapshot(self.root)
        for command in ("git commit -m x", "git add -A && git commit -m x"):
            code, err = self.hook(command)
            self.assertEqual(code, 2, command)
            self.assertEqual(len(err.strip().splitlines()), 1)
            self.assertTrue(err.startswith("codemap: the code map is rebuilt but not staged (1 "
                                           "page the index does not hold as built)"), err)
            self.assertIn("run `git add -- vault/map.md` as a command of its own", err)
            self.assertNotIn("vault/map/", err)
            self.assertNotIn(" build", err)
        self.assertEqual(snapshot(self.root), before)  # the index included: nothing is written
        self.git("add", "--", "vault/map.md")
        self.assertEqual(self.hook("git commit -m x"), (0, ""))
        self.git("commit", "-qm", "new")
        self.assertEqual(self.hook("git commit --amend --no-edit"), (0, ""))

    @needs_sh
    def test_a_clean_filter_on_the_map_page_does_not_block_a_staged_map(self):
        """Under a clean filter that changes content the index never holds the page's raw
        bytes: the page is staged when git would store its bytes as the blob the index has."""
        self.write(".codemap.json", '{"vault": null, "map": "docs/code-map.md", '
                   '"commit_check": true}\n')
        self.assertEqual(self.codemap("build"), 0)
        self.git("add", "-A")
        self.git("commit", "-qm", "opt in")
        self.git("config", "filter.upper.clean", "tr a-z A-Z")
        self.git("config", "filter.upper.smudge", "cat")
        self.write(".gitattributes", "*.md filter=upper\n")
        self.write("src/d.py", "def d():\n    pass\n")
        self.git("add", "--", ".gitattributes", "src/d.py")
        self.assertEqual(self.codemap("build"), 0)
        code, err = self.hook("git commit -m x")
        self.assertEqual(code, 2)
        self.assertIn("run `git add -- docs/code-map.md` as a command of its own", err)
        self.git("add", "--", "docs/code-map.md")
        before = snapshot(self.root)
        self.assertEqual(self.hook("git commit -m x"), (0, ""))
        self.assertEqual(snapshot(self.root), before)  # the filter ran: still nothing written
        self.write("src/e.py", "def e():\n    pass\n")
        self.git("add", "--", "src/e.py")
        self.assertEqual(self.codemap("build"), 0)
        self.assertEqual(self.hook("git commit -m x")[0], 2)  # a real change is still seen

    @needs_sh
    def test_a_marked_index_entry_gets_the_command_that_clears_it(self):
        """`git add` passes by a page whose index entry is marked assume-unchanged or
        skip-worktree, so the line names `git update-index` first; its commands end the block."""
        self.opt_in()
        self.git("add", "-A")
        self.git("commit", "-qm", "opt in")
        for mark in ("assume-unchanged", "skip-worktree"):
            self.git("update-index", "--" + mark, "--", "vault/map.md")
            self.write("src/%s.py" % mark.replace("-", "_"), "def fresh():\n    pass\n")
            self.git("add", "-A")
            self.assertEqual(self.codemap("build"), 0)
            subprocess.run(["git", "-C", self.root, "add", "--", "vault/map.md"],
                           capture_output=True, env=self.env)  # stages nothing
            code, err = self.hook("git commit -m x")
            self.assertEqual(code, 2, mark)
            self.assertEqual(len(err.strip().splitlines()), 1)
            self.assertIn("run `git update-index --no-%s -- vault/map.md` (`git add` passes by "
                          "an index entry with such a mark), then `git add -- vault/map.md`, "
                          "each as a command of its own" % mark, err)
            self.git("update-index", "--no-" + mark, "--", "vault/map.md")
            self.git("add", "--", "vault/map.md")
            self.assertEqual(self.hook("git commit -m x"), (0, ""), mark)
            self.git("commit", "-qm", mark)

    @needs_sh
    def test_opted_in_current_map_passes(self):
        self.opt_in()
        self.assertEqual(self.hook("git commit -m x")[0], 0)

    @needs_sh
    def test_installed_git_hook_takes_over(self):
        self.opt_in()
        self.git("add", "-A")
        self.git("commit", "-qm", "opt in")
        self.assertEqual(self.codemap("install-hook"), 0)
        self.write("src/new.py", "def fresh():\n    pass\n")
        self.git("add", "-A")
        self.assertEqual(self.hook("git commit -m x")[0], 0)

    @needs_sh
    def test_errors_fail_open(self):
        self.opt_in()
        self.write("vault/map/hand.md", "hand-written\n")
        self.assertEqual(self.hook("git commit -m x")[0], 0)
        self.assertEqual(self.hook("git commit", cwd=os.path.join(self.tmp, "nowhere"))[0], 0)
        self.assertEqual(run_commit_hook("not json"), 0)

    def test_commit_hook_entry_fails_open(self):
        with open(os.path.join(HERE, "hooks.json"), encoding="utf-8") as fh:
            entries = json.load(fh)["hooks"]["PreToolUse"]
        bash = [e for e in entries if e["matcher"] == "Bash"][0]["hooks"][0]
        self.assertEqual(bash.get("onFailure"), "continue")
        self.assertIn("codemap-commit-check.sh", bash["command"])


def run_commit_hook(data):
    return subprocess.run(["sh", COMMIT_HOOK], input=data.encode(), capture_output=True,
                          env=ENV).returncode


def snapshot(folder):
    """{relative path: bytes (None for a folder)} of everything under the folder."""
    found = {}
    for base, dirs, files in os.walk(folder):
        for name in dirs:
            found[os.path.relpath(os.path.join(base, name), folder)] = None
        for name in files:
            path = os.path.join(base, name)
            with open(path, "rb") as fh:
                found[os.path.relpath(path, folder)] = fh.read()
    return found


OLD_BEGIN = "<!-- manager-plugin:code-map:begin (managed by the code-map skill) -->"
RULES_END = "<!-- manager-plugin:code-map:end -->"
VIA_IMPORT = "<!-- manager-plugin:code-map: the code-map block comes via @AGENTS.md -->"


class RulesVersionHookTest(unittest.TestCase):
    """codemap-rules-version.sh (SessionStart): one stdout line when the rules block is older than
    the plugin's template; silent, exit 0 and nothing written everywhere else."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.root = os.path.join(self.tmp, "my repo")
        os.makedirs(os.path.join(self.root, ".git"))
        os.makedirs(os.path.join(self.root, "src", "pkg"))
        self.env = dict(ENV, HOME=self.tmp)
        self.env.pop("CLAUDE_PLUGIN_ROOT", None)

    def write(self, rel, text):
        with open(os.path.join(self.root, rel), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    def read(self, rel):
        with open(os.path.join(self.root, rel), encoding="utf-8") as fh:
            return fh.read()

    def old_block(self, begin=OLD_BEGIN):
        return "# Rules\n\nKeep this.\n\n%s\n- an old line\n%s\n" % (begin, RULES_END)

    def rules_hint(self):
        p = subprocess.run([sys.executable, CODEMAP, "rules-hint", "--root", self.root],
                           capture_output=True, env=self.env)
        self.assertEqual(p.returncode, 0, p.stderr.decode())

    def hook(self, cwd=None, raw=None, source="startup", run_in=None):
        data = raw if raw is not None else json.dumps(
            {"session_id": "s1", "transcript_path": "/t/s1.jsonl", "cwd": cwd or self.root,
             "hook_event_name": "SessionStart", "source": source})
        p = subprocess.run(["sh", RULES_HOOK], input=data.encode(), capture_output=True,
                           env=self.env, cwd=run_in or self.tmp)  # used when the input has no cwd
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def assert_silent(self, **kw):
        self.assertEqual(self.hook(**kw), (0, "", ""), kw)

    @needs_sh
    def test_current_block_is_silent(self):
        self.rules_hint()  # creates both files with the current, versioned block
        for name in ("AGENTS.md", "CLAUDE.md"):
            self.assertRegex(self.read(name), r"(?m)^<!-- manager-plugin:code-map:begin v\d+ \(")
        self.assert_silent()
        self.assert_silent(cwd=os.path.join(self.root, "src", "pkg"), source="resume")

    @needs_sh
    def test_old_unversioned_block_prints_one_line_with_the_command(self):
        self.write("AGENTS.md", self.old_block())
        for cwd in (self.root, os.path.join(self.root, "src", "pkg")):
            code, out, err = self.hook(cwd=cwd)
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(len(out.splitlines()), 1, out)
            script = os.path.normpath(CODEMAP)
            self.assertEqual(out, "manager-plugin: the code-map rules block in AGENTS.md is older "
                             "than this plugin's template. Unless a manager run is starting (its "
                             "setup PR does this), ask the user once, in their language, whether "
                             "to run `%s \"%s\" rules-hint --root \"%s\"` and commit the change; "
                             "run it only on a yes.\n"
                             % (portability.hook_python(), portability.slashed(script),
                                portability.slashed(self.root)))
        command = re.search(r"`(.+)`", out).group(1)  # the printed command does the update
        p = subprocess.run(["sh", "-c", command], capture_output=True, env=self.env, cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertNotIn(OLD_BEGIN, self.read("AGENTS.md"))
        self.assertTrue(self.read("AGENTS.md").startswith("# Rules\n\nKeep this.\n\n<!-- "))
        self.assert_silent()

    @needs_sh
    def test_the_line_offers_the_update_once_and_not_in_a_manager_run(self):
        self.write("CLAUDE.md", self.old_block())
        out = self.hook()[1]
        self.assertEqual(len(out.splitlines()), 1, out)
        told = out.replace(portability.slashed(os.path.normpath(CODEMAP)), "").replace(
            portability.slashed(self.root), "")
        self.assertIn("rules block in CLAUDE.md is older", told)
        self.assertIn("ask the user once", told)  # asks once, in the user's language
        self.assertIn("in their language", told)
        self.assertIn("run it only on a yes", told)  # runs only on a yes
        self.assertIn("Unless a manager run is starting (its setup PR does this)", told)
        self.assertRegex(told, r"whether to run `[^`]+ rules-hint --root \"\"` and commit")
        self.assertNotRegex(told, r"(?i)\bmust\b|\bshould\b|\bnow\b")

    @needs_sh
    def test_unversioned_block_is_current_only_with_the_template_text(self):
        self.rules_hint()
        for name in ("AGENTS.md", "CLAUDE.md"):  # as plugin 0.8.2 wrote it: no version
            text = self.read(name)
            unversioned = re.sub(r"(code-map:begin) v\d+ \(", r"\1 (", text)
            self.assertNotEqual(unversioned, text, name)
            self.write(name, unversioned)
        self.assert_silent()
        self.assert_silent(cwd=os.path.join(self.root, "src", "pkg"), source="resume")
        changed = self.read("AGENTS.md").replace("- Before searching", "- Before you search")
        self.assertNotEqual(changed, self.read("AGENTS.md"))
        self.write("AGENTS.md", changed)  # a real text change still counts as older
        out = self.hook()[1]
        self.assertEqual(len(out.splitlines()), 1, out)
        self.assertIn("rules block in AGENTS.md is older", out)
        self.assertNotIn("CLAUDE.md", out)

    @needs_sh
    def test_lower_version_prints_and_a_newer_one_is_silent(self):
        v1 = OLD_BEGIN.replace("begin (", "begin v1 (")
        self.write("AGENTS.md", self.old_block(v1))
        self.write("CLAUDE.md", self.old_block())
        out = self.hook()[1]
        self.assertEqual(len(out.splitlines()), 1, out)
        self.assertIn("rules block in AGENTS.md and CLAUDE.md is older", out)
        self.write("AGENTS.md", self.old_block(OLD_BEGIN.replace("begin (", "begin v999 (")))
        self.write("CLAUDE.md", "@AGENTS.md\n\n" + VIA_IMPORT + "\n")
        self.assert_silent()

    @needs_sh
    def test_no_repository_and_no_block_are_silent(self):
        outside = os.path.join(self.tmp, "plain folder")
        os.makedirs(outside)
        with open(os.path.join(outside, "AGENTS.md"), "w", encoding="utf-8") as fh:
            fh.write(self.old_block())
        self.assert_silent(cwd=outside)  # no repository around it
        self.assert_silent()  # a repository without rules files
        self.write("AGENTS.md", "# Rules\n\nNothing from the plugin.\n")
        self.write("CLAUDE.md", "@AGENTS.md\n\n" + VIA_IMPORT + "\n")
        self.assert_silent()

    @needs_sh
    def test_above_the_repository_it_looks_one_level_down(self):
        self.write("AGENTS.md", self.old_block())
        one = self.hook(cwd=self.tmp)[1]  # the folder holding "my repo"
        self.assertEqual(one, self.hook()[1], "one repository below: today's line")
        other = os.path.join(self.tmp, "b repo")
        os.makedirs(os.path.join(other, ".git"))
        with open(os.path.join(other, "CLAUDE.md"), "w", encoding="utf-8") as fh:
            fh.write(self.old_block())
        two = self.hook(cwd=self.tmp)[1]
        self.assertEqual(len(two.splitlines()), 1, two)
        self.assertIn("older than this plugin's template in 2 repositories below this folder",
                      two)
        self.assertIn("rules-hint --root \"%s\"` (CLAUDE.md)" % portability.slashed(other), two)
        self.assertIn("run each only on a yes", two)
        up = os.path.join(self.tmp, "up")
        os.makedirs(up)
        os.rename(self.root, os.path.join(up, "my repo"))
        os.rename(other, os.path.join(up, "b repo"))
        self.assert_silent(cwd=self.tmp)  # two levels up: never looked at

    def test_one_unreadable_repository_below_doesnt_silence_the_others(self):
        import contextlib
        import io
        from unittest import mock
        sys.path.insert(0, os.path.dirname(os.path.abspath(CODEMAP)))
        import codemap
        self.write("AGENTS.md", self.old_block())
        other = os.path.join(self.tmp, "b repo")
        os.makedirs(os.path.join(other, ".git"))
        with open(os.path.join(other, "AGENTS.md"), "w", encoding="utf-8") as fh:
            fh.write(self.old_block())
        real = open

        def unreadable(path, *args, **kwargs):  # tests may run as root: no chmod
            if os.path.abspath(str(path)) == os.path.join(other, "AGENTS.md"):
                raise PermissionError(13, "Permission denied", path)
            return real(path, *args, **kwargs)

        out = io.StringIO()
        with mock.patch.object(codemap, "open", unreadable, create=True), \
                contextlib.redirect_stdout(out):
            self.assertEqual(codemap.session_hook("python3", json.dumps({"cwd": self.tmp})), 0)
        line = out.getvalue()
        self.assertIn("the code-map rules block in AGENTS.md is older", line)
        self.assertIn('--root "%s"' % portability.slashed(self.root), line)
        self.assertNotIn("b repo", line)

    @needs_sh
    def test_errors_fail_open(self):
        self.write("AGENTS.md", self.old_block())
        self.assertEqual(self.hook()[1].count("\n"), 1, "the block is old")
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        for raw in ("not json", "", "[]", "{", '{"cwd": 7}', '{"cwd": null}'):
            code, out, _ = self.hook(raw=raw, run_in=empty)
            self.assertEqual((code, out), (0, ""), raw)
        # no usable cwd: the hook's own folder, here the one above the repository
        self.assertIn("rules block in AGENTS.md is older", self.hook(raw='{"cwd": 7}')[1])
        self.assert_silent(cwd=os.path.join(self.tmp, "nowhere"))
        os.remove(os.path.join(self.root, "AGENTS.md"))
        os.makedirs(os.path.join(self.root, "AGENTS.md"))  # a folder, not a file
        with open(os.path.join(self.root, "CLAUDE.md"), "wb") as fh:
            fh.write(b"\xff\xfe not UTF-8 \xff\n")
        self.assert_silent()
        if hasattr(os, "symlink"):
            os.rmdir(os.path.join(self.root, "AGENTS.md"))
            target = os.path.join(self.tmp, "elsewhere.md")
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(self.old_block())
            portability.symlink(self, target, os.path.join(self.root, "AGENTS.md"))
            self.assert_silent()  # a linked rules file is never read

    def test_without_python_it_is_silent(self):
        self.write("AGENTS.md", self.old_block())
        tools = os.path.join(self.tmp, "bin")
        os.makedirs(tools)
        for name in ("sh", "cat"):
            found = shutil.which(name)
            if not found or not hasattr(os, "symlink"):
                self.skipTest("needs sh, cat and symlinks")
            portability.symlink(self, found, os.path.join(tools, name))
        self.env["PATH"] = tools
        self.assert_silent()

    @needs_sh
    def test_nothing_is_written(self):
        self.write("AGENTS.md", self.old_block())
        self.write("CLAUDE.md", "@AGENTS.md\n")
        scripts = os.path.dirname(CODEMAP)
        before = snapshot(self.tmp), sorted(os.listdir(scripts)), sorted(os.listdir(HERE))
        self.assertEqual(self.hook()[1].count("\n"), 1)
        self.hook(cwd=os.path.join(self.root, "src"), source="clear")
        self.hook(raw="not json")
        after = snapshot(self.tmp), sorted(os.listdir(scripts)), sorted(os.listdir(HERE))
        self.assertEqual(before, after)

    def test_hook_entry(self):
        with open(os.path.join(HERE, "hooks.json"), encoding="utf-8") as fh:
            entries = [e for e in json.load(fh)["hooks"]["SessionStart"]
                       if e.get("matcher") != "compact"  # that one: test_manager_compaction.py
                       and "agent-paths.sh" not in e["hooks"][0]["command"]]  # test_scan_guard
        self.assertEqual(len(entries), 1)
        self.assertEqual(set(entries[0]["matcher"].split("|")), {"startup", "resume", "clear"})
        entry = entries[0]["hooks"][0]
        self.assertEqual(entry["command"],
                         'sh "${CLAUDE_PLUGIN_ROOT}/hooks/codemap-rules-version.sh"')
        self.assertEqual(entry.get("onFailure"), "continue")
        self.assertLessEqual(entry["timeout"], 10)
        self.assertTrue(os.access(RULES_HOOK, os.X_OK))


def fenced_blocks(path):
    """The fenced code blocks of a markdown file, each as its lines without the fence's indent."""
    blocks, block, indent = [], None, 0
    with open(path, encoding="utf-8") as fh:
        for line in fh.read().split("\n"):
            if line.strip().startswith("```"):
                if block is None:
                    block, indent = [], len(line) - len(line.lstrip())
                else:
                    blocks.append(block)
                    block = None
            elif block is not None:
                block.append(line[indent:] if line[:indent].strip() == "" else line)
    return blocks


def command_in(path, marker):
    found = ["\n".join(b) for b in fenced_blocks(path) if any(marker in line for line in b)]
    assert len(found) == 1, (path, marker, len(found))
    return found[0]


@unittest.skipUnless(all(shutil.which(t) for t in ("awk", "git", "sh")), "needs awk, git and sh")
class PlanSectionCommandTest(unittest.TestCase):
    """The briefs' section-only plan read: `git show <base-sha>:<plan-path> | awk ...`
    (the constraints, the binding decisions, the `## Phases` preamble and one phase's section),
    the fallback of `git show <base-sha>:<plan-path> | python3 "<plan.py>" phase <id>`."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.env = dict(ENV, HOME=self.tmp)
        refs = os.path.join(MANAGER, "references")
        # 0.9.53: the no-Python fallback lives in brief-plan-read.md, which both briefs name.
        self.command = command_in(os.path.join(refs, "brief-plan-read.md"), "awk -v id=<id>")
        self.assertTrue(self.command.startswith("git show <base-sha>:<plan-path> | awk "))
        self.script = command_in(os.path.join(refs, "implementer-brief.md"), "plan.py")
        # 0.9.76: both briefs name `python3`; brief-plan-read.md has the others.
        self.assertEqual(self.script,
                         command_in(os.path.join(refs, "reviewer-brief.md"), "plan.py"),
                         "both briefs give the same command")

    def git(self, *args):
        p = subprocess.run(["git", "-C", self.tmp] + list(args), check=True,
                           capture_output=True, env=self.env)
        return p.stdout.decode().strip()

    def extract(self, plan_text, phase, command=None):
        """Run the briefs' command (the `awk` one unless another is given), placeholders filled,
        on the plan as committed."""
        if not os.path.isdir(os.path.join(self.tmp, ".git")):
            self.git("init", "-q")
        os.makedirs(os.path.join(self.tmp, "docs"), exist_ok=True)
        with open(os.path.join(self.tmp, "docs", "LIVING PLAN.md"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(plan_text)
        self.git("add", "docs/LIVING PLAN.md")
        self.git("commit", "-qm", "plan", "--allow-empty")
        sha = self.git("rev-parse", "HEAD")
        command = ((command or self.command)
                   .replace("<base-sha>:<plan-path>", '%s:"docs/LIVING PLAN.md"' % sha)
                   .replace("<id>", phase))
        p = subprocess.run(["sh", "-c", command], capture_output=True, env=self.env, cwd=self.tmp)
        self.assertEqual((p.returncode, p.stderr.decode()), (0, ""))
        return p.stdout.decode()

    def test_template_shape(self):
        template = command_in(os.path.join(SKILLS, "living-plan", "references",
                                           "plan-template.md"), "## Binding decisions")
        self.assertIn("### P2. <title>\n...\n", template)
        plan = template.replace(
            "### P2. <title>\n...\n",
            "### P2. Second\nStatus: todo\nObjective: the second thing\n\n"
            "### P10. Tenth\nStatus: todo\nObjective: the tenth thing\n")
        out = self.extract(plan, "P1")
        for kept in ("## Constraints and project rules\n", "- Validation: ", "- Merge: ",
                     "## Binding decisions\n", "- B1. <decision>", "### P1. <title>\n",
                     "Status: todo\n", "Depends on: ", "Risk: ", "Acceptance: ", "Validation: ",
                     "Notes: ", "## Phases\n\nStatus values: `todo` ",
                     "Fix-round limit per phase: 5\n\n### P1. "):
            self.assertIn(kept, out)
        for dropped in ("# <Project>", "## Goal", "## Done means", "## Scope", "## Model strategy",
                        "### P2.", "### P10.", "tenth thing",
                        "## Open owner decisions", "### D1.", "## Decided", "## Notes carried",
                        "## Change log", "## How to keep"):
            self.assertNotIn(dropped, out)
        self.assertEqual(out.count("\n### "), 1)
        self.assertEqual(out.count("Fix-round limit"), 1)
        ten = self.extract(plan, "P10")
        self.assertIn("### P10. Tenth\nStatus: todo\nObjective: the tenth thing\n", ten)
        self.assertNotIn("### P1. ", ten)
        self.assertNotIn("second thing", ten)
        self.assertIn("## Binding decisions\n", ten)
        self.assertIn("Fix-round limit per phase: 5\n\n### P10. ", ten)
        none = self.extract(plan, "plan")  # a plan-only PR's phase id: no phase section
        self.assertNotIn("### ", none)
        self.assertIn("## Constraints and project rules\n", none)
        self.assertIn("- B1. <decision>", none)
        self.assertTrue(none.endswith("Fix-round limit per phase: 5\n\n"), none[-80:])
        self.assertLess(len(out.split()), len(plan.split()) * 0.6)

    def test_sections_under_other_names_are_missing_and_the_briefs_say_what_to_do(self):
        # Only `## Constraints…`, `## Binding decisions` and `## Phases` are known by name; a
        # `###` heading inside a printed section doesn't end it.
        plan = ("# Plan\n\n## Project constraints\n- Validation: `make test`\n\n"
                "## Rules we decided\n- B1. Keep it small.\n\n"
                "## Constraints and project rules\n- Merge: squash\n### Details\n- more\n\n"
                "## Phases\n\nFix-round limit per phase: 3\n\n"
                "### P1. First\nStatus: todo\n\n## Change log\n- created\n")
        out = self.extract(plan, "P1")
        self.assertEqual(out, "## Constraints and project rules\n- Merge: squash\n### Details\n"
                         "- more\n\n## Phases\n\nFix-round limit per phase: 3\n\n"
                         "### P1. First\nStatus: todo\n\n")
        renamed = plan.replace("## Constraints and project rules\n", "## Working agreements\n")
        out = self.extract(renamed, "P1")
        self.assertEqual(out, "## Phases\n\nFix-round limit per phase: 3\n\n"
                         "### P1. First\nStatus: todo\n\n")
        # The fallback, in prose: in brief-plan-read.md, which both briefs name (0.9.53).
        with open(os.path.join(MANAGER, "references", "brief-plan-read.md"),
                  encoding="utf-8") as fh:
            text = " ".join(fh.read().split())
        self.assertRegex(text, r"(?i)no `## Constraints…` or `## Binding decisions` section "
                         r"printed → `grep -n '\^## '` and read them")
        for brief in ("implementer-brief.md", "reviewer-brief.md"):
            with open(os.path.join(MANAGER, "references", brief), encoding="utf-8") as fh:
                text = " ".join(fh.read().split())
            self.assertIn("No Python, or a section missing from the output → "
                          "`brief-plan-read.md`.", text, brief)

    def test_the_plan_script_reads_first_and_the_awk_is_its_fallback(self):
        """`plan.py phase` takes the plan from standard input and no path, so it is still the
        plan as on the base SHA; it prints what the `awk` prints, and the open owner decisions
        and the model-strategy record too. The `awk` stays for a machine without Python."""
        self.assertEqual(self.script,
                         'git show <base-sha>:<plan-path> | python3 "<plan.py>" phase <id>')
        refs = os.path.join(MANAGER, "references")
        script = os.path.join(refs, "..", "..", "living-plan", "scripts", "plan.py")
        self.assertTrue(os.path.isfile(script))
        with open(os.path.join(refs, "implementer-brief.md"), encoding="utf-8") as fh:
            text = " ".join(fh.read().split())
        self.assertIn("``` %s ``` `<plan.py>`: `../../living-plan/scripts/plan.py` from this "
                      "file's folder. Also printed: open decisions and the model-strategy "
                      "record. No Python, or a section missing from the output → "
                      "`brief-plan-read.md`."
                      % self.script, text)
        with open(os.path.join(refs, "reviewer-brief.md"), encoding="utf-8") as fh:
            text = " ".join(fh.read().split())
        self.assertIn("``` %s ``` `<plan.py>`: `../../living-plan/scripts/plan.py` from this "
                      "file's folder. No Python, or a section missing from the output → "
                      "`brief-plan-read.md`." % self.script, text)
        self.assertNotIn("<python>", text)
        with open(os.path.join(refs, "brief-plan-read.md"), encoding="utf-8") as fh:
            text = " ".join(fh.read().split())
        self.assertIn("No `python3` → try `python`, then `py -3`, before the awk read.", text)
        self.assertIn("the open owner decisions and the model-strategy record", text)
        self.assertIn("the same read without the open owner decisions and the model-strategy "
                      "record: ``` git show <base-sha>:<plan-path> | awk -v id=<id> '", text)
        filled = (self.script.replace("| python3 ", '| "%s" ' % sys.executable)
                  .replace("<plan.py>", script))
        template = command_in(os.path.join(SKILLS, "living-plan", "references",
                                           "plan-template.md"), "## Binding decisions")
        plan = template.replace("### P2. <title>\n...\n",
                                "### P2. Second\nStatus: todo\nObjective: the second thing\n")
        other = (plan.replace("## Model strategy\n", "## The model strategy\n")
                 .replace("## Open owner decisions\n", "## The open owner decisions\n"))
        for phase in ("P1", "P2"):
            awk, more = self.extract(plan, phase), self.extract(plan, phase, filled)
            for added in ("## Model strategy\n<Written by the manager: ",
                          "## Open owner decisions\n\n### D1. <question>\nBlocks: P<n>\n"):
                self.assertNotIn(added, awk)
                self.assertIn(added, more)
            self.assertIn("### %s. " % phase, more)
            self.assertEqual(more.count("\n### P"), 1)
            self.assertNotIn("## Decided", more)
            # a plan without those two sections: both reads print the same
            self.assertEqual(self.extract(other, phase, filled), self.extract(other, phase))
            self.assertEqual(self.extract(other, phase), awk)

    def test_this_repository_plan(self):
        path = os.path.join(HERE, "..", "..", "..", "docs", "LIVING_PLAN.md")
        if not os.path.isfile(path):
            self.skipTest("no docs/LIVING_PLAN.md beside this plugin copy")
        with open(path, encoding="utf-8") as fh:
            plan = fh.read()
        phases = re.findall(r"(?m)^### (P\d+)\. (.+)$", plan)
        self.assertGreaterEqual(len(phases), 2)
        for phase, title in phases:
            out = self.extract(plan, phase)
            self.assertEqual(re.findall(r"(?m)^### .+$", out), ["### %s. %s" % (phase, title)])
            self.assertEqual(re.findall(r"(?m)^## .+$", out),
                             re.findall(r"(?m)^## (?:Constraints|Binding decisions|Phases).*$",
                                        plan))
            self.assertEqual(len(re.findall(r"(?m)^## .+$", out)), 3)
            body = plan.split("### %s. %s\n" % (phase, title))[1]
            body = re.split(r"(?m)^##", body)[0]
            self.assertIn(body.strip(), out)
            preamble = re.split(r"(?m)^### ", plan.split("\n## Phases\n")[1])[0]
            self.assertIn("Fix-round limit per phase:", preamble)
            self.assertIn("## Phases\n" + preamble, out)
            self.assertLess(len(out.split()), len(plan.split()) * 0.5, phase)


@unittest.skipUnless(all(shutil.which(t) for t in ("awk", "git", "ls", "wc", "sort", "comm",
                                                  "sh")),
                     "needs awk, git, ls, wc, sort, comm and sh")
class IgnoredDataGuardTest(unittest.TestCase):
    """The manager skill's ignored-data guard command (`references/dispatch.md`, 0.9.46): `<entries>
    <file KiB> <non-empty dirs>` for the shared checkout, the per-entry list in a file outside it;
    it never walks a directory."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)
        self.root = os.path.join(self.tmp, "check out")
        os.makedirs(self.root)
        self.env = dict(ENV, HOME=self.tmp)
        self.command = command_in(os.path.join(MANAGER, "references", "dispatch.md"),
                                  "--ignored")
        self.assertNotIn("sed -z", self.command)  # GNU-only
        self.assertNotIn("xargs", self.command)
        self.assertNotIn("du ", self.command)  # 0.9.46: no recursive measurement
        self.assertNotIn("find ", self.command)
        self.assertTrue(self.command.startswith("f=<list> && git rev-parse --show-toplevel"))
        self.assertIn("ls -A -- \"$q\" | head -n 1", self.command)
        self.assertIn("wc -c < \"$q\"", self.command)
        self.assertIn("LC_ALL=C sort > \"$f\"", self.command)

    def write(self, rel, size):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"x" * size)

    def guard(self, name="before", cwd=None):
        listing = os.path.join(self.tmp, "runs", "notes", "s-ignored-%s.tsv" % name)
        listing = listing.replace(os.sep, "/")  # the guard's ${f%/*} needs / (Windows: C:\)
        p = subprocess.run(["sh", "-c", self.command.replace("<list>", "'%s'" % listing)],
                           capture_output=True, env=self.env, cwd=cwd or self.root)
        return p.returncode, p.stdout.decode(), listing

    def lines(self, listing):
        with open(listing, encoding="utf-8") as fh:
            return fh.read().splitlines()

    def gone(self, before, after):
        p = subprocess.run(["comm", "-23", before, after], capture_output=True,
                           env=dict(self.env, LC_ALL="C"), check=True)
        return p.stdout.decode().splitlines()

    def init(self, ignore):
        subprocess.run(["git", "-C", self.root, "init", "-q"], check=True, capture_output=True,
                       env=self.env)
        with open(os.path.join(self.root, ".gitignore"), "w", encoding="utf-8") as fh:
            fh.write(ignore)

    def test_counts_ignored_entries_with_spaces_in_their_paths(self):
        subprocess.run(["git", "-C", self.root, "init", "-q"], check=True, capture_output=True,
                       env=self.env)
        self.assertEqual(self.guard()[:2], (0, "0 0 0\n"))
        self.init("data dir/\n*.bin\n-dash/\nd\u00fcnya/\n .lead\n")
        self.write("src/kept file.py", 10)
        self.write("data dir/sub dir/a file.txt", 300000)
        self.write("data dir/b.txt", 5000)
        self.write("big file.bin", 70000)
        self.write("-dash/x", 9000)
        self.write(" .lead", 100)
        want = [" .lead\tf\t100", "-dash\td\t1", "big file.bin\tf\t70000",
                "data dir\td\t1"]
        try:
            self.write("d\u00fcnya/y", 20000)
            want.append("d\u00fcnya\td\t1")
        except (OSError, UnicodeError):
            pass
        code, out, listing = self.guard()
        self.assertEqual((code, out), (0, "%d 69 %d\n" % (len(want), len(want) - 2)))
        self.assertEqual(sorted(self.lines(listing), key=lambda l: l.encode()),
                         sorted(want, key=lambda l: l.encode()))

    def test_after_deleting_each_kind_the_lists_name_it(self):
        self.init("keep.log\nfile.bin\nfull/\nempty/\n")
        self.write("keep.log", 10)
        self.write("file.bin", 4096)
        for i in range(50):
            self.write("full/sub/f%d" % i, 1)
        os.makedirs(os.path.join(self.root, "empty"))
        code, out, before = self.guard()
        self.assertEqual((code, out), (0, "4 5 1\n"))
        self.assertEqual(self.lines(before), ["empty\td\t0", "file.bin\tf\t4096",
                                              "full\td\t1", "keep.log\tf\t10"])
        # a deletion inside a non-empty directory is not seen (stated in dispatch.md)
        os.remove(os.path.join(self.root, "full", "sub", "f0"))
        self.assertEqual(self.gone(before, self.guard("after")[2]), [])
        with open(os.path.join(self.root, "file.bin"), "wb") as fh:
            fh.write(b"x" * 10)  # shrunk
        self.assertEqual(self.gone(before, self.guard("after")[2]), ["file.bin\tf\t4096"])
        shutil.rmtree(os.path.join(self.root, "full", "sub"))  # emptied
        self.assertEqual(self.gone(before, self.guard("after")[2]),
                         ["file.bin\tf\t4096", "full\td\t1"])
        os.remove(os.path.join(self.root, "keep.log"))  # vanished
        os.rmdir(os.path.join(self.root, "empty"))
        code, out, after = self.guard("after")
        self.assertEqual((code, out), (0, "2 1 0\n"))
        self.assertEqual(self.gone(before, after), ["empty\td\t0", "file.bin\tf\t4096",
                                                    "full\td\t1", "keep.log\tf\t10"])

    def test_parallel_dispatches_keep_their_own_baselines(self):
        """Fix round 1: one list pair per dispatch. A before, a loss, B before, A after: A's
        pair still names the loss."""
        self.init("a.bin\nb.bin\n")
        self.write("a.bin", 3000)
        self.write("b.bin", 2000)
        a_before = self.guard("A-before")[2]
        os.remove(os.path.join(self.root, "a.bin"))  # lost during A
        b_before = self.guard("B-before")[2]
        a_after = self.guard("A-after")[2]
        self.assertEqual(self.gone(a_before, a_after), ["a.bin\tf\t3000"])
        self.assertEqual(self.gone(b_before, self.guard("B-after")[2]), [])

    def test_a_quoted_name_is_counted_but_not_measured(self):
        self.init("*.bin\n")
        try:
            self.write('q"d.bin/x', 10)
        except OSError:
            self.skipTest("this filesystem refuses '\"' in names")
        code, out, listing = self.guard()
        self.assertEqual((code, out), (0, "1 0 0\n"))
        # a quoted directory: `f ?`, never seen emptied, only its vanishing
        self.assertEqual(self.lines(listing), ['"q\\"d.bin/"\tf\t?'])
        shutil.rmtree(os.path.join(self.root, 'q"d.bin'))
        self.assertEqual(self.guard("after")[1], "0 0 0\n")

    def test_outside_a_repository_it_fails_instead_of_printing_zero(self):
        code, out, listing = self.guard(cwd=self.tmp)
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        self.assertFalse(os.path.exists(listing))


if __name__ == "__main__":
    unittest.main()
