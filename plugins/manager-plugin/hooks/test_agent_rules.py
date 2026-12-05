"""The agents' default rules from 0.9.30: the code-map line (query / explore / calls before grep,
read by range, never re-read an unchanged file), the worker's long-job and checkpoint rules, and the
brief-file clause in the worker's and researcher's descriptions; 0.9.35's researcher brief parts
and self-check; 0.9.36's pushback line for owner-asked dispatches.
python3 -m unittest discover -s <this folder>"""
import os
import re
import unittest

from test_trigger_clauses import AGENTS, frontmatter

MAP_AGENTS = ("worker.md", "researcher.md", "reviewer.md", "fallback.md")


def body(name):
    with open(os.path.join(AGENTS, name), encoding="utf-8") as fh:
        text = fh.read()
    return " ".join(text.split("\n---\n", 1)[1].split())


class AgentRulesTest(unittest.TestCase):

    def test_code_map_line(self):
        for name in MAP_AGENTS:
            text = body(name)
            for needle in ("`codemap.py query <name>` finds a definition",
                           "or a file, `explore <name>` a symbol's source", "`calls` its callers",
                           "Before grep", "by line range",
                           "never re-read a file that has not changed since you read it (again "
                           "after a compaction)"):
                self.assertIn(needle, text, name)
            self.assertNotIn("`explore` a file's", text, name)  # explore takes a name

    def test_request_economy(self):
        """0.9.31: one wording in every agent, the implementer brief and the rules block (the
        code-map tests check the block); the edit clause wherever the role edits files."""
        brief = os.path.join(os.path.dirname(AGENTS), "skills", "manager", "references",
                             "implementer-brief.md")
        with open(brief, encoding="utf-8") as fh:
            texts = {"implementer-brief.md": " ".join(fh.read().split())}
        texts.update((name, body(name)) for name in MAP_AGENTS)
        reads = ("Plan reads first; batch independent reads and searches into one command or one "
                 "turn of parallel tool calls; cap output (`head`, `cut`, line ranges).")
        edits = "Edit with Edit or small patches, not whole-file rewrites through inline scripts."
        for name, text in texts.items():
            self.assertEqual(text.count(reads), 1, name)
            self.assertEqual(text.count(edits),
                             0 if name in ("researcher.md", "reviewer.md") else 1, name)
        self.assertIn("Develop with targeted tests only; on your final commit (and once after an "
                      "integration) run every required validation command once",
                      texts["implementer-brief.md"])

    def test_worker_long_job_rule(self):
        """0.9.38: a short job runs in the foreground with an explicit Bash timeout; a long one
        is detached and handed back (a background job dies at a synchronous hand-back, or wakes
        the worker at a cold cache after an asynchronous one: both measured)."""
        text = body("worker.md")
        for needle in ("never poll with sleep or repeated tail/cat",
                       "never make a background job that is only a wait or poll loop",
                       "never split a wait into timed chunks",
                       "Every wait loop you write has a timeout",
                       "about 5 minutes or less (the shortest cache life) runs in the foreground "
                       "with the Bash tool's `timeout` parameter set explicitly above it "
                       "(default 2 min, max 10 min)", "exact end-marker line",
                       "start it detached, outside the harness's background tracking",
                       "`Start-Process` on Windows",
                       "hand back at once with the log path, the marker, one command that "
                       "checks it and the remaining steps",
                       "`run_in_background` only for a helper you stop before handing back",
                       "If a wake brings no result, hand back; never end a turn with only "
                       "\"waiting\"", "never with a re-armed loop",
                       "resume this worker only if its context is under 100k, else send a fresh "
                       "worker with the remaining steps",
                       "held by another agent: hand back at once, naming the holder"):
            self.assertIn(needle, text)
        self.assertNotIn("wait once for the harness notification", text)

    def test_researcher_long_job_rule(self):
        text = body("researcher.md")
        for needle in ("runs in the foreground with the Bash tool's `timeout` parameter set",
                       "a longer one is started detached",
                       "then hand back with the log path and the marker",
                       "Never `run_in_background`, never a poll loop, and never end a turn with "
                       "only \"waiting\""):
            self.assertIn(needle, text)
        self.assertNotIn("run_in_background", frontmatter(os.path.join(AGENTS, "researcher.md"))
                         ["description"])

    def test_worker_review_line(self):
        """0.9.38 (D1 outside plans): the worker's hand-back says whether a review is needed,
        from the same mechanical gate the light review tier uses."""
        text = body("worker.md")
        self.assertIn("risks or open questions, `Assumed:` items if any, and one review line. "
                      "Nothing else. The review "
                      "line is `Review: not needed (<n> lines, light files, validation green)` "
                      "only when the change is small (added + deleted lines in `git diff "
                      "--numstat <base>..<head>` <= 20, no `-` row), every changed file is a "
                      "light file (`.md .txt .html .htm .css .scss .po .pot`, or `.json .yml "
                      ".yaml` under a path segment named `locale`, `locales`, `i18n`, `lang` or "
                      "`translations`; never code, config, migrations, tests or lockfiles), no "
                      "test was deleted and validation is green; anything else, or any doubt: "
                      "`Review: recommended (<reason>)`.", text)

    def test_worker_checkpoints(self):
        text = body("worker.md")
        for needle in ("names a brief file: read it first", "natural milestones",
                       "commit (WIP) on your own branch", "naming the next step",
                       "never the default branch", "push only if the dispatch allows pushing"):
            self.assertIn(needle, text)

    def test_brief_file_clause(self):
        for name, who in (("worker.md", "worker"), ("researcher.md", "researcher")):
            description = frontmatter(os.path.join(AGENTS, name))["description"]
            self.assertRegex(description, r"brief (?:to|as) a file", name)
            self.assertIn("a stopped %s can be relaunched with it verbatim" % who, description)

    def test_researcher_brief_and_self_check(self):
        """0.9.35: the description names the brief's parts and the measure-first check; the
        body says up front when research can't answer the task or it won't fit one report."""
        description = frontmatter(os.path.join(AGENTS, "researcher.md"))["description"]
        for needle in ("Give it one main question, the decision it feeds, what is known or ruled "
                       "out, and a scope one report can hold",
                       "what only code execution or a computation beyond read-only commands can "
                       "answer needs a worker, not research"):
            self.assertIn(needle, description)
        self.assertIn("If research can't answer its main question (it needs code execution or a "
                      "computation beyond read-only commands) or its questions won't fit one "
                      "report, say so in the report's first line with what would "
                      "answer it, then answer what research can, the main question first.",
                      body("researcher.md"))

    def test_owner_asked_dispatch_pushback(self):
        """0.9.36: outside a manager run too, a dispatch the user asked for and the session
        judges unnecessary gets one line first; the worker also takes measurements."""
        line = ("If the user asked for this dispatch and you judge it unnecessary or see a cheaper "
                "path, say so in one line before sending (reason and alternative, worded so yes "
                "takes the alternative) and hold that dispatch until answered.")
        for name in ("worker.md", "researcher.md"):
            description = frontmatter(os.path.join(AGENTS, name))["description"]
            self.assertEqual(description.count(line), 1, name)
        self.assertIn("open a PR) or runs code to measure something, in any session",
                      frontmatter(os.path.join(AGENTS, "worker.md"))["description"])
        with open(os.path.join(os.path.dirname(AGENTS), "hooks", "prefer-plugin-agents.sh"),
                  encoding="utf-8") as fh:
            self.assertIn("a PR),\n  or one that runs code to measure something;", fh.read())

    def test_descriptions_are_plain_yaml_scalars(self):
        """0.9.35: an unquoted frontmatter value holding `: ` or ` #` is not valid YAML (a
        strict loader fails or cuts it); every agent and skill description stays free of both."""
        paths = [os.path.join(AGENTS, n) for n in os.listdir(AGENTS) if n.endswith(".md")]
        skills = os.path.join(os.path.dirname(AGENTS), "skills")
        paths += [os.path.join(skills, n, "SKILL.md") for n in os.listdir(skills)
                  if os.path.isfile(os.path.join(skills, n, "SKILL.md"))]
        self.assertGreaterEqual(len(paths), 10)
        for path in paths:
            value = frontmatter(path)["description"]
            if value.startswith(("'", '"')):
                continue
            self.assertNotIn(": ", value, path)
            self.assertNotIn(" #", value, path)

    def test_fallback_denies_no_role_tool(self):
        """0.9.48: the fallback drops built-in tools no brief role uses, never one a role
        agent lists (it stands in for them), nor the hand-back tool."""
        denied = {t.strip() for t in
                  frontmatter(os.path.join(AGENTS, "fallback.md"))["disallowedTools"].split(",")}
        for name in ("Monitor", "TaskStop", "SendMessage", "EnterWorktree", "ListSkills"):
            self.assertIn(name, denied)
        self.assertNotIn("SubagentHandback", denied)
        for name in ("implementer.md", "reviewer.md", "worker.md"):
            tools = frontmatter(os.path.join(AGENTS, name))["tools"].split(",")
            for tool in tools:
                self.assertNotIn(tool.strip(), denied, name)

    def test_lines_fit(self):
        for name in os.listdir(AGENTS):
            if not name.endswith(".md"):
                continue
            with open(os.path.join(AGENTS, name), encoding="utf-8") as fh:
                for number, line in enumerate(fh, 1):
                    if re.match(r"(?:description|disallowedTools|tools):", line):
                        continue  # frontmatter values stay on one line
                    self.assertLessEqual(len(line.rstrip("\n")), 100, "%s:%d" % (name, number))


if __name__ == "__main__":
    unittest.main()
