"""Tests for recall.py, on synthetic transcripts written into a temporary folder:
python3 -m unittest discover -s <this folder>"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))  # portability.py, in the plugin folder
import portability  # noqa: E402
import recall  # noqa: E402

SCRIPT = os.path.join(HERE, "recall.py")


def user(content, n=0, **extra):
    rec = {"type": "user", "uuid": "u%d" % n, "timestamp": "2026-01-01T10:00:%02dZ" % (n % 60),
           "message": {"role": "user", "content": content}}
    rec.update(extra)
    return rec


def assistant(content, n=0, **extra):
    rec = {"type": "assistant", "uuid": "a%d" % n,
           "timestamp": "2026-01-01T11:00:%02dZ" % (n % 60),
           "message": {"id": "msg%d" % n, "role": "assistant", "content": content}}
    rec.update(extra)
    return rec


def text(t):
    return {"type": "text", "text": t}


class RecallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(portability.rmtree, self.tmp)

    def write(self, *records, name="t.jsonl"):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            for rec in records:
                fh.write((rec if isinstance(rec, str) else json.dumps(rec, ensure_ascii=False))
                         + "\n")
        return path

    def recall(self, *args):
        out = io.StringIO()
        buf = io.BytesIO()

        class Out:
            buffer = buf

            def write(self, s):
                out.write(s)

            def flush(self):
                pass

        with contextlib.redirect_stdout(Out()):
            code = recall.main(list(args))
        return code, buf.getvalue().decode("utf-8").splitlines()

    def tail(self, rows):
        return rows[-1]

    def test_every_block_shape_matches(self):
        path = self.write(
            user("plain string needle-1", 1),
            assistant([text("text block needle-2"),
                       {"type": "tool_use", "id": "t1", "name": "Bash",
                        "input": {"command": "run needle-3"}}], 2),
            user([{"type": "tool_result", "tool_use_id": "t1", "content": "out needle-4"}], 3),
            user([{"type": "tool_result", "tool_use_id": "t2",
                   "content": [text("listed needle-5"),
                               {"type": "image", "source": {"data": "needle-x"}}]}], 4))
        code, rows = self.recall(path, "NEEDLE-")
        self.assertEqual(code, 0)
        self.assertEqual(self.tail(rows),
                         "recall | matches 5 | shown 5 | records 4 | mode fields")
        self.assertTrue(rows[0].startswith("L4 user/tool_result 2026-01-01T10:00:04: "), rows[0])
        self.assertIn("listed needle-5", rows[0])
        self.assertTrue(rows[1].startswith("L3 user/tool_result "), rows[1])
        self.assertTrue(rows[2].startswith("L2 assistant/tool_use "), rows[2])
        self.assertTrue(rows[3].startswith("L2 assistant/text "), rows[3])
        self.assertTrue(rows[4].startswith("L1 user/text "), rows[4])
        self.assertNotIn("needle-x", "\n".join(rows))

    def test_skipped_records_and_blocks(self):
        hidden = "hidden-term"
        path = self.write(
            {"type": "api-request-blob", "message": {"content": [text(hidden)]}},
            {"type": "attachment", "attachment": {"content": hidden}},
            {"type": "system", "content": hidden},
            user("x " + hidden, 1, isSidechain=True),
            user("y " + hidden, 2, isCompactSummary=True),
            user("z " + hidden, 3, isMeta=True),
            assistant([{"type": "thinking", "thinking": hidden}], 4),
            user([{"type": "tool_result", "tool_use_id": "t9", "content": "ok"}], 5,
                 toolUseResult={"stdout": hidden}),
            user("seen once " + hidden, 6))
        code, rows = self.recall(path, hidden)
        self.assertEqual(code, 0)
        self.assertEqual(rows[-1], "recall | matches 1 | shown 1 | records 3 | mode fields")
        self.assertTrue(rows[0].startswith("L9 user/text "), rows[0])

    def test_own_earlier_calls_are_skipped(self):
        call = {"type": "tool_use", "id": "r1", "name": "Bash",
                "input": {"command": 'py -3 "x/recall.py" "t.jsonl" "lost-sha"'}}
        path = self.write(
            user("the lost-sha line", 1),
            assistant([call], 2),
            user([{"type": "tool_result", "tool_use_id": "r1",
                   "content": "L1 user/text: the lost-sha line"}], 3))
        code, rows = self.recall(path, "lost-sha")
        self.assertEqual(rows[-1], "recall | matches 1 | shown 1 | records 3 | mode fields")
        self.assertTrue(rows[0].startswith("L1 user/text "), rows[0])

    def test_caps(self):
        many = [user("match %d here" % i, i) for i in range(30)]
        path = self.write(*many)
        rows = self.recall(path, "match")[1]
        self.assertEqual(rows[-1], "recall | matches 30 | shown 8 | records 30 | mode fields")
        self.assertTrue(rows[0].startswith("L30 "), "newest first")
        rows = self.recall(path, "match", "--max", "20")[1]
        self.assertEqual(len(rows), 21)
        long = [user("p" * 400 + " match %d " % i + "q" * 400, i) for i in range(20)]
        path = self.write(*long, name="long.jsonl")
        rows = self.recall(path, "match", "--max", "20")[1]
        self.assertLessEqual(sum(len(r) + 1 for r in rows[:-1]), 4000)
        self.assertLess(len(rows) - 1, 20, "the 4,000-character cap cuts the list")
        self.assertIn("| shown %d |" % (len(rows) - 1), rows[-1])
        snip = rows[0].split(": ", 1)[1]
        self.assertEqual(snip, "..." + "p" * 149 + " match 19 " + "q" * 146 + "...")

    def test_one_megabyte_line_gives_one_short_snippet(self):
        path = self.write(user("a" * 500000 + " big-needle " + "b" * 500000, 1))
        rows = self.recall(path, "big-needle")[1]
        self.assertEqual(len(rows), 2)
        self.assertLess(len(rows[0]), 400)

    def test_snippet_collapses_whitespace_and_controls(self):
        path = self.write(user("line one\n\n\tstep\x01  failed: E42\r\nnext", 1))
        rows = self.recall(path, "e42")[1]
        self.assertTrue(rows[0].endswith(": line one step failed: E42 next"), rows[0])

    def test_literal_and_non_ascii(self):
        path = self.write(user("pattern a.b*c[1] (x)", 1), user("axbbbc1 x", 2),
                          user("Müşteri İŞLEMİ şirket ĞÜÇ", 3))
        rows = self.recall(path, "a.b*c[1] (x)")[1]
        self.assertEqual(rows[-1], "recall | matches 1 | shown 1 | records 3 | mode fields")
        rows = self.recall(path, "ŞİRKET ğüç")[1]
        self.assertEqual(rows[-1], "recall | matches 1 | shown 1 | records 3 | mode fields")
        self.assertIn("Müşteri", rows[0])
        rows = self.recall(path, "müşteri")[1]
        self.assertTrue(rows[0].startswith("L3 "), rows)

    def test_raw_fallback_with_its_label(self):
        path = self.write(
            user("nothing here", 1),
            {"type": "new-kind", "uuid": "n1", "payload": {"note": "odd-shape-term"}},
            {"type": "new-kind", "uuid": "n1", "payload": {"note": "odd-shape-term"}},
            {"type": "other", "uuid": "n2", "payload": "odd-shape-term"},
            '{"type": "x", "cmd": "recall.py odd-shape-term"}',
            "not json odd-shape-term")
        code, rows = self.recall(path, "odd-shape-term")
        self.assertEqual(code, 0)
        self.assertTrue(rows[-1].startswith(
            "recall | matches 3 | shown 3 | records 6 | mode raw"), rows[-1])
        self.assertIn("quote, a backslash or a newline may miss", rows[-1])
        self.assertTrue(rows[0].startswith("L6 raw/unparsed "), rows[0])
        self.assertTrue(rows[1].startswith("L4 raw/other "), rows[1])
        self.assertTrue(rows[2].startswith("L2 raw/new-kind "), rows[2])

    def test_raw_fallback_skips_an_earlier_calls_output(self):
        call = {"type": "tool_use", "id": "r1", "name": "Bash",
                "input": {"command": 'py -3 "x/recall.py" "t.jsonl" "lost-term"'}}
        path = self.write(
            user("nothing here", 1),
            {"type": "attachment", "uuid": "at1", "attachment": {"content": "the lost-term"}},
            assistant([call], 2),
            user([{"type": "tool_result", "tool_use_id": "r1",
                   "content": "L2 raw/attachment -: the lost-term\nrecall | matches 1 | "
                              "shown 1 | records 2 | mode raw"}], 3))
        rows = self.recall(path, "lost-term")[1]
        self.assertTrue(rows[-1].startswith(
            "recall | matches 1 | shown 1 | records 4 | mode raw"), rows)
        self.assertTrue(rows[0].startswith("L2 raw/attachment "), rows[0])

    def test_compaction_label(self):
        path = self.write(user("early marker-term", 1),
                          {"type": "system", "subtype": "compact_boundary"},
                          user("late marker-term", 2))
        rows = self.recall(path, "marker-term")[1]
        self.assertTrue(rows[0].startswith("L3 user/text after compaction "), rows[0])
        self.assertTrue(rows[1].startswith("L1 user/text before compaction "), rows[1])

    def test_bad_json_skipped_no_match_and_missing_file(self):
        path = self.write("{not json", user("fine", 1))
        self.assertEqual(self.recall(path, "fine")[1][-1],
                         "recall | matches 1 | shown 1 | records 1 | mode fields")
        code, rows = self.recall(path, "absent-term")
        self.assertEqual(code, 0)
        self.assertTrue(rows[-1].startswith("recall | matches 0 | shown 0 | records 2 | mode raw"),
                        rows)
        self.assertEqual(len(rows), 1)
        self.assertEqual(self.recall(os.path.join(self.tmp, "none.jsonl"), "x"),
                         (0, ["recall | no transcript"]))

    def test_bad_arguments_and_nothing_written(self):
        path = self.write(user("Müşteri needle", 1))
        before = sorted(os.listdir(self.tmp))
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="ascii")
        for args in ([path], [path, ""], [path, "x", "--max", "0"], [path, "x", "--max", "21"]):
            p = subprocess.run([sys.executable, SCRIPT] + args, capture_output=True, env=env)
            self.assertEqual(p.returncode, 2, args)
        p = subprocess.run([sys.executable, SCRIPT, path, "MÜŞTERİ needle"[:7]],
                           capture_output=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = p.stdout.decode("utf-8").splitlines()
        self.assertIn("Müşteri needle", lines[0])
        self.assertEqual(lines[-1], "recall | matches 1 | shown 1 | records 1 | mode fields")
        self.assertEqual(sorted(os.listdir(self.tmp)), before)


if __name__ == "__main__":
    unittest.main()
