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

    def test_a_read_edit_or_diff_of_recall_is_no_call(self):
        """Only a shell tool_use whose command runs recall.py is an earlier call; reading,
        editing or diffing the script is ordinary work and its results are searched."""
        uses = [
            {"type": "tool_use", "id": "t1", "name": "Read",
             "input": {"file_path": "/w/skills/manager/scripts/recall.py"}},
            {"type": "tool_use", "id": "t2", "name": "Edit",
             "input": {"file_path": "/w/recall.py", "old_string": "a", "new_string": "b"}},
            {"type": "tool_use", "id": "t3", "name": "Bash",
             "input": {"command": "git diff -- skills/manager/scripts/recall.py"}},
            {"type": "tool_use", "id": "t4", "name": "Bash",
             "input": {"command": "py -3 -m unittest discover -p test_recall.py"}},
            {"type": "tool_use", "id": "r1", "name": "PowerShell",
             "input": {"command": r'py -3 "C:\w\recall.py" "C:\t.jsonl" "E77"'}},
        ]
        results = [{"type": "tool_result", "tool_use_id": u["id"],
                    "content": "Error E77 in step %s" % u["id"]} for u in uses]
        path = self.write(assistant(uses, 1), user(results, 2))
        rows = self.recall(path, "e77")[1]
        self.assertEqual(rows[-1], "recall | matches 4 | shown 4 | records 2 | mode fields")
        found = "\n".join(rows)
        for tid in ("t1", "t2", "t3", "t4"):
            self.assertIn("Error E77 in step %s" % tid, found)
        self.assertNotIn("step r1", found)
        self.assertNotIn("C:\\\\t.jsonl", found, "the real recall call itself is skipped")
        for cmd in ('py -3 "x/recall.py" t x', "python3 /p/recall.py t x",
                    '"C:/Py/python.exe" -I "C:/a b/recall.py" t x', "./recall.py t x",
                    "cd /x && python recall.py t x", r"py -3 C:\a\recall.py t x",
                    'py -3 -X utf8 "C:/p/recall.py" t', "python3 -W ignore /p/recall.py t x",
                    'py -X utf8 -W ignore::DeprecationWarning -I "C:/p/recall.py" t'):
            self.assertTrue(recall.is_echo({"type": "tool_use", "name": "Bash",
                                            "input": {"command": cmd}}), cmd)
        for cmd in ("cat recall.py", "sed -n 1,40p recall.py", "py -3 x/test_recall.py",
                    "python3 -m py_compile recall.py", "grep -n x recall.py",
                    "py -3 -X utf8 x/test_recall.py", "python3 -W ignore -m py_compile recall.py",
                    "py -X utf8 recall.py.bak t"):
            self.assertFalse(recall.is_echo({"type": "tool_use", "name": "Bash",
                                             "input": {"command": cmd}}), cmd)
        self.assertFalse(recall.is_echo({"type": "tool_use", "name": "Task",
                                         "input": {"command": "py -3 x/recall.py t x"}}))

    def test_raw_mode_skips_only_real_calls(self):
        uses = [{"type": "tool_use", "id": "t1", "name": "Read",
                 "input": {"file_path": "/w/recall.py"}},
                {"type": "tool_use", "id": "r1", "name": "Bash",
                 "input": {"command": 'py -3 "/w/recall.py" "t.jsonl" "Q-91"'}}]
        path = self.write(
            assistant(uses, 1, isSidechain=True),
            {"type": "attachment", "uuid": "at1", "note": "recall.py fails with Q-91"},
            assistant(uses, 2),
            user([{"type": "tool_result", "tool_use_id": "r1", "content": "L2 raw: Q-91"}], 3),
            user([{"type": "tool_result", "tool_use_id": "t1", "content": "no hit"}], 4))
        rows = self.recall(path, "q-91")[1]
        self.assertEqual(rows[-1], "recall | matches 1 | shown 1 | lines 5 | mode raw")
        self.assertTrue(rows[0].startswith("L2 raw/attachment "), rows)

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
        self.assertEqual(rows[-1], "recall | matches 4 | shown 4 | lines 6 | mode raw",
                         "no warning for a term without a quote, backslash or newline")
        self.assertTrue(rows[0].startswith("L6 raw/unparsed "), rows[0])
        self.assertTrue(rows[1].startswith("L5 raw/x "), "a line naming recall.py is no call")
        self.assertTrue(rows[2].startswith("L4 raw/other "), rows[2])
        self.assertTrue(rows[3].startswith("L2 raw/new-kind "), "L3 repeats its uuid")
        warning = (" (raw JSON text: a term with a quote, a backslash or a newline may miss; "
                   "fields mode found none)")
        for term, found in (('"odd-shape-term', True), ("odd-shape-term\\", False),
                            ("odd\nshape", False)):
            tail = self.recall(path, term)[1][-1]
            end = "| mode raw" + warning + ("" if found else recall.NO_MATCH)
            self.assertTrue(tail.endswith(end), (term, tail))

    def test_raw_fallback_skips_an_earlier_calls_output(self):
        call = {"type": "tool_use", "id": "r1", "name": "Bash",
                "input": {"command": 'py -3 "x/recall.py" "t.jsonl" "lost-term"'}}
        path = self.write(
            user("nothing here", 1),
            {"type": "attachment", "uuid": "at1", "attachment": {"content": "the lost-term"}},
            assistant([call], 2),
            user([{"type": "tool_result", "tool_use_id": "r1",
                   "content": "L2 raw/attachment -: the lost-term\nrecall | matches 1 | "
                              "shown 1 | lines 2 | mode raw"}], 3))
        rows = self.recall(path, "lost-term")[1]
        self.assertTrue(rows[-1].startswith(
            "recall | matches 1 | shown 1 | lines 4 | mode raw"), rows)
        self.assertTrue(rows[0].startswith("L2 raw/attachment "), rows[0])

    def test_raw_fallback_skips_a_nested_copy_of_an_earlier_call(self):
        """0.9.87: a record of another shape that carries an earlier call or its output (a
        request blob with a copy of the messages, nested or as an escaped string) is skipped by
        the call's tool_use id; an id that only starts the same is no match."""
        call = {"type": "tool_use", "id": "toolu_r1", "name": "Bash",
                "input": {"command": 'py -3 -X utf8 "x/recall.py" "t.jsonl" "lost-term"'}}
        result = {"type": "tool_result", "tool_use_id": "toolu_r1",
                  "content": "L2 raw/attachment -: the lost-term"}
        blob = {"type": "api-request-blob", "uuid": "b1",
                "request": {"messages": [{"role": "assistant", "content": [call]},
                                         {"role": "user", "content": [result]}]}}
        flat = {"type": "api-request-blob", "uuid": "b2",
                "body": json.dumps({"messages": [{"role": "user", "content": [result]}]})}
        twice = {"type": "api-request-blob", "uuid": "b3",
                 "body": json.dumps(json.dumps({"messages": [{"role": "user",
                                                              "content": [result]}]}))}
        self.assertIn('\\\\\\"toolu_r1\\\\\\"', json.dumps(twice), "serialized twice")
        path = self.write(
            user("nothing here", 1),
            {"type": "attachment", "uuid": "at1", "attachment": {"content": "the lost-term"}},
            assistant([call], 2), user([result], 3), blob, flat, twice,
            {"type": "other", "uuid": "o1", "note": "lost-term", "id": "toolu_r12"})
        rows = self.recall(path, "lost-term")[1]
        self.assertEqual(rows[-1], "recall | matches 2 | shown 2 | lines 8 | mode raw", rows)
        self.assertTrue(rows[0].startswith("L8 raw/other "), rows[0])
        self.assertTrue(rows[1].startswith("L2 raw/attachment "), rows[1])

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
        self.assertEqual(rows[-1], "recall | matches 0 | shown 0 | lines 2 | mode raw (no match: "
                         "try another exact phrase from the detail or ask the user; never grep, "
                         "Read or open the transcript: raw mode already read every line)")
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
