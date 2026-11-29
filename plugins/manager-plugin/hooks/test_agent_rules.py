"""The agents' default rules from 0.9.30: the code-map line (query / explore / calls before grep,
read by range, never re-read an unchanged file), the worker's long-job and checkpoint rules, and the
brief-file clause in the worker's and researcher's descriptions.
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
                           "`explore` a file's or symbol's structure", "`calls` its callers",
                           "Before grep", "by line range",
                           "never re-read a file that has not changed since you read it"):
                self.assertIn(needle, text, name)

    def test_worker_long_job_rule(self):
        text = body("worker.md")
        for needle in ("runs in the background", "exact end-marker line",
                       "never poll it with sleep or repeated tail/cat",
                       "wait once for the harness notification",
                       "hand back with the log path and the marker",
                       "Every wait loop you write has a timeout"):
            self.assertIn(needle, text)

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
