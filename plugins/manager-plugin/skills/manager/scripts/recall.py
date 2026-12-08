#!/usr/bin/env python3
"""Recover one exact detail lost in a compaction from the session's transcript.

    recall.py TRANSCRIPT TEXT [--max N]

A literal, case-insensitive search (no regex) of a Claude Code session transcript (JSONL), read
line by line, read-only. Prints the newest matches first, one line each:

    L<n> <role>/<block> [before|after compaction] <time>: ...snippet...

with 150 characters either side of the match, whitespace and control characters collapsed; at
most 8 matches (--max up to 20) and 4,000 characters in all. The last line gives the counts and
the mode: `recall | matches <n> | shown <k> | records <r> | mode fields` (`records`: the user and
assistant records read), or `... | lines <r> | mode raw` (every line read). `matches` counts
snippets: occurrences within one snippet's reach (the next is searched 150 characters past the
last; in raw mode, one per line) count once. With no match, the last line adds a hint: try
another exact phrase or ask the user; never grep, Read or open the transcript (raw mode already
read every line).

Fields mode reads only `user` and `assistant` records, and in them only message.content: text
blocks, tool_use input and tool_result content. It skips every other record type
(api-request-blob, attachment, system, ...), the toolUseResult copy, sidechain, compact-summary
and meta records, and thinking blocks; and its own earlier calls (a Bash or PowerShell tool_use
whose command runs recall.py; a Read, an Edit or a `git diff` of it is no call) with their
results, matched by tool_use id.

Only when fields mode finds nothing, raw mode scans each line's text as stored, every record
type included, skipping only the lines of those earlier calls and of their tool_results (by
tool_use id, and any line whose text holds one of those ids, such as a nested copy); repeats
of one record (same uuid or message id) or one snippet count once, and each hit is tagged with
its record type. The transcript format is undocumented, and in the raw text a quote, a backslash
or a newline is escaped, so a term holding one may miss there: for such a term the last line says
so.

Exit 0 (also with no match or no transcript); 2 for bad arguments. Standard library only.
"""

import argparse
import collections
import json
import os
import re
import sys

SIDE = 150
LIMIT = 4000
DEFAULT_MAX = 8
MOST = 20
SHELLS = ("Bash", "PowerShell")
# A shell command that runs recall.py: a Python launcher (python, python3, py, with options such as
# -3 or -I, and -X / -W with one separate value) followed by a path whose last part is
# recall.py, or recall.py run as a command itself;
# `git diff ... recall.py`, `cat recall.py` or `-p test_recall.py` don't count.
RUNS = re.compile(
    r"""(?:^|[\s;&|(`])["']?(?:[^\s"';&|]*[/\\])?(?:python[\d.]*|py)(?:\.exe)?["']?"""
    r"""(?:\s+-[XW]\s+[^\s"';&|-][^\s"';&|]*|\s+-[\w.-]+)*"""
    r"""\s+(?:"(?:[^"]*[/\\])?recall\.py"|'(?:[^']*[/\\])?recall\.py'"""
    r"""|(?:[^\s"';&|]*[/\\])?recall\.py(?=$|[\s;&|)]))"""
    r"""|(?:^|[;&|(\n])\s*["']?(?:[^\s"';&|]*[/\\])?recall\.py["']?(?=$|\s)""",
    re.IGNORECASE)
SKIP_BLOCKS = ("thinking", "redacted_thinking", "image", "document", "tool_reference")
NO_MATCH = (" (no match: try another exact phrase from the detail or ask the user; never grep, "
            "Read or open the transcript: raw mode already read every line)")
SPACE = re.compile(r"[\s\x00-\x1f\x7f]+")


def snippet(text, start, end):
    """`...` + 150 characters either side of text[start:end] + `...`, collapsed to one line."""
    lo, hi = max(0, start - SIDE), min(len(text), end + SIDE)
    body = SPACE.sub(" ", text[lo:hi]).strip()
    return "%s%s%s" % ("..." if lo else "", body, "..." if hi < len(text) else "")


def finds(pattern, text):
    """(start, end) of each match, the next one searched after the previous snippet."""
    pos = 0
    while True:
        m = pattern.search(text, pos)
        if not m:
            return
        yield m.start(), m.end()
        pos = m.end() + SIDE


def result_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [b.get("text") for b in content
                 if isinstance(b, dict) and b.get("type") == "text"]
        return "\n".join(p for p in parts if isinstance(p, str))
    return ""


def fields(message, echoes):
    """(block, text) pairs to search in one user or assistant message."""
    if not isinstance(message, dict):
        return [("record", json.dumps(message, ensure_ascii=False))]
    content = message.get("content")
    if isinstance(content, str):
        return [("text", content)]
    if not isinstance(content, list):
        return [("message", json.dumps(message, ensure_ascii=False))]
    out = []
    for block in content:
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind == "text":
            out.append(("text", block.get("text") or ""))
        elif kind == "tool_use":
            if is_echo(block):
                echoes.add(block.get("id"))
                continue
            out.append(("tool_use", json.dumps(block.get("input"), ensure_ascii=False)))
        elif kind == "tool_result":
            if block.get("tool_use_id") in echoes:
                continue
            out.append(("tool_result", result_text(block.get("content"))))
        elif kind not in SKIP_BLOCKS:
            out.append((str(kind), json.dumps(block, ensure_ascii=False)))
    return out


def is_echo(block):
    """True for a tool_use of a shell tool whose command runs recall.py (an earlier call)."""
    if block.get("type") != "tool_use" or block.get("name") not in SHELLS:
        return False
    cmd = block.get("input", {}).get("command") if isinstance(block.get("input"), dict) else None
    return isinstance(cmd, str) and bool(RUNS.search(cmd))


def lines(path):
    with open(path, "rb") as fh:
        for n, raw in enumerate(fh, 1):
            yield n, raw.decode("utf-8", "replace")


def stamp(rec):
    t = rec.get("timestamp") if isinstance(rec, dict) else None
    return t[:19] if isinstance(t, str) else "-"


def search_fields(path, pattern, keep):
    """(total matches, the last `keep` hits, records read, compaction boundary line, the
    tool_use ids of earlier recall calls)."""
    hits = collections.deque(maxlen=keep)
    total = records = 0
    boundary = None
    echoes = set()
    for n, text in lines(path):
        try:
            rec = json.loads(text)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        kind = rec.get("type")
        if kind == "system" and rec.get("subtype") == "compact_boundary":
            boundary = n
        if kind not in ("user", "assistant"):
            continue
        if rec.get("isSidechain") or rec.get("isCompactSummary") or rec.get("isMeta"):
            continue
        records += 1
        for block, body in fields(rec.get("message"), echoes):
            if not isinstance(body, str):
                continue
            for start, end in finds(pattern, body):
                total += 1
                hits.append((n, "%s/%s" % (kind, block), stamp(rec), snippet(body, start, end)))
    return total, hits, records, boundary, echoes


def echo_line(msg, echoes):
    """True if the message holds an earlier recall call (a tool_use) or its tool_result."""
    content = msg.get("content")
    return isinstance(content, list) and any(
        isinstance(b, dict) and (is_echo(b) or (b.get("type") == "tool_result" and
                                                b.get("tool_use_id") in echoes))
        for b in content)


def holds_echo_id(text, echoes):
    """True if the raw line names an earlier recall call's tool_use id as a whole word, however
    often escaped (a nested copy of the call or its result); a longer id that starts the same
    is no match."""
    return any(isinstance(i, str) and i and
               re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(i), text)
               for i in echoes)


def search_raw(path, pattern, keep, echoes=()):
    """Raw fallback: (total matches, the last `keep` hits, lines read). Skips the lines of
    earlier recall calls and of their tool_results, and any line naming one of their tool_use
    ids (`echoes`), whatever its shape."""
    hits = collections.deque(maxlen=keep)
    total = records = 0
    seen = set()
    for n, text in lines(path):
        records += 1
        m = pattern.search(text)
        if not m:
            continue
        try:
            rec = json.loads(text)
        except ValueError:
            rec = None
        rec = rec if isinstance(rec, dict) else {}
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        if echo_line(msg, echoes) or holds_echo_id(text, echoes):
            continue
        snip = snippet(text, m.start(), m.end())
        keys = [("u", rec.get("uuid")), ("m", msg.get("id")), ("s", snip)]
        keys = [k for k in keys if isinstance(k[1], str) and k[1]]
        if any(k in seen for k in keys):
            continue
        seen.update(keys)
        total += 1
        hits.append((n, "raw/%s" % SPACE.sub("_", str(rec.get("type") or "unparsed")),
                     stamp(rec), snip))
    return total, hits, records


def render(hits, boundary):
    out, size = [], 0
    for n, where, when, snip in reversed(hits):
        side = ""
        if boundary is not None:
            side = " before compaction" if n < boundary else " after compaction"
        row = "L%d %s%s %s: %s" % (n, where, side, when, snip)
        if size + len(row) + 1 > LIMIT:
            break
        out.append(row)
        size += len(row) + 1
    return out


def emit(rows):
    data = "".join(r + "\n" for r in rows).encode("utf-8", "replace")
    out = getattr(sys.stdout, "buffer", None)
    if out is None:
        sys.stdout.write(data.decode("utf-8"))
    else:
        out.write(data)
    sys.stdout.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="recall.py", description="Find one exact detail in a session transcript.")
    parser.add_argument("transcript")
    parser.add_argument("text")
    parser.add_argument("--max", type=int, default=DEFAULT_MAX, dest="most")
    args = parser.parse_args(argv)
    if not args.text.strip():
        parser.error("TEXT is empty")
    if not 1 <= args.most <= MOST:
        parser.error("--max takes 1 to %d" % MOST)
    if not os.path.isfile(args.transcript):
        emit(["recall | no transcript"])
        return 0
    pattern = re.compile(re.escape(args.text), re.IGNORECASE)
    try:
        total, hits, records, boundary, echoes = search_fields(args.transcript, pattern,
                                                               args.most)
        mode = "fields"
        if not total:
            total, hits, records = search_raw(args.transcript, pattern, args.most, echoes)
            mode = "raw"
    except OSError:
        emit(["recall | no transcript"])
        return 0
    rows = render(hits, boundary)
    tail = "recall | matches %d | shown %d | %s %d | mode %s" % (
        total, len(rows), "lines" if mode == "raw" else "records", records, mode)
    if mode == "raw" and any(c in args.text for c in '"\\\n'):
        tail += (" (raw JSON text: a term with a quote, a backslash or a newline may miss; "
                 "fields mode found none)")
    if not total:
        tail += NO_MATCH
    emit(rows + [tail])
    return 0


if __name__ == "__main__":
    sys.exit(main())
