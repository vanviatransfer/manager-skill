#!/usr/bin/env python3
"""poll_hint: blocks once per agent a shell command that waits by polling.

Usage:
  poll_hint.py < the hook input

The logic of `hooks/poll-hint.sh`, the plugin's PreToolUse hook on the Bash and PowerShell tools.
Polling persisted after the agents' rules forbade it: foreground poll loops in most workers, and
background jobs that only wait (each wakes its agent again later). This script reads the command
(`tool_input.command`) and blocks it once (exit 2, one line on stderr) when it is:
- a foreground `until`/`while` loop that sleeps, or a `for` loop that sleeps and tests a file or
  a log (a poll loop; a `for` retrying a download or a push is none), other than the two allowed
  forms below;
- more than one poll loop in one command;
- a PowerShell loop (`while (`, `do {`, `for (`, `foreach (`) with Start-Sleep (or `sleep` in the
  PowerShell tool): no PowerShell form is allowed;
- a `run_in_background` command that is only a wait: with its poll loops, `timeout N`, `nohup`,
  `sh -c`/`bash -c` wrappers, `echo`/`printf`/`date`/`true`/`sleep`, redirections and separators
  removed, nothing remains. A background job that does real work passes; the allowed forms don't
  apply to the background.

Allowed (owner decision, 0.9.39), in the foreground only (no `run_in_background`, no lone `&`):
- a marker wait: exactly one poll loop, inside `timeout N` (`timeout [opts] N sh -c '<loop>'`)
  with N <= 600 s, every sleep >= 10 s, its test a marker or summary file (grep, test, `[ -s`,
  `[ -f`, ls, cat, tail), e.g. the manager briefs' `timeout 540 sh -c 'until grep -qx <marker>
  <log>; do sleep 15; done'`;
- a service readiness wait: exactly one poll loop inside `timeout N` with N <= 300 s, every sleep
  <= 5 s, its test probing a service (curl, wget, nc, pg_isready, `redis-cli ping`, docker
  health or `docker inspect`).
No rule for a plain foreground `sleep N`: the harness already refuses a long one.

The parse is a light tokenizer, not a shell. Quoted strings (a commit message, a PR body, an
`echo`) and here-document bodies are data, except the script of `sh -c`, `bash -c`, `zsh -c`,
`dash -c` or `pwsh`/`powershell -c`/`-Command`, which is parsed as code (the allowed forms live
there); `$( )` and backticks outside quotes stay code, and so does `${#a}` (no comment). Only a
lone `&` after the loop's own command (its `sh -c`, the rest of that script, groups and
redirections) detaches it: `timeout 540 sh -c 'until ...; done; echo hi' &` is no foreground wait.
A sleep whose duration is not a number fails both allowed forms. `classify` names what a command
is (a poll, a marker or readiness wait, a background wait); `usage.py --tools` counts with it.

State: once per (session_id, agent_id, transcript_path), so one agent's block does not use up
another agent's: an empty marker file in the search nudge's state folder under the OS temp dir
(`search_nudge.mark`, which writes nothing when that dir is inside a repository). The environment
variable MANAGER_POLL_HINT=off (also 0, false, no) turns the hook off.

Silent, exit 0: that variable, no session id, no command, nothing flagged, the second flagged
command from the same agent, a state file that can't be written, any parse error or exception.
Standard library only (Python 3.8+); nothing is sent anywhere.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OFF = ("off", "0", "false", "no")
LINE = ("manager-plugin: a wait or poll loop: run the job itself in the foreground with the Bash "
        "tool's timeout set (max 10 min); for a longer job, detach it with a log ending in an "
        "end-marker line and hand back with the log path, or, as a manager implementer or "
        "reviewer, wait with one foreground `timeout 540` marker wait per call; a held resource "
        "means hand back naming the holder. Repeat the command to run it anyway.")

MARKER_MAX, MARKER_SLEEP = 600, 10  # a marker wait: timeout <= 600 s, every sleep >= 10 s
READY_MAX, READY_SLEEP = 300, 5  # a readiness wait: timeout <= 300 s, every sleep <= 5 s
OPEN, CLOSE = "\x01", "\x02"  # around a `sh -c` script inlined as code
OPS = set(";&|(){}\n`" + OPEN + CLOSE)
TOKEN = re.compile(r"[;&|(){}\n`\x01\x02]|[^\s;&|(){}`\x01\x02]+")
CMD_AFTER = ("do", "then", "else", "!", "time")  # words after which a command starts
SLEEP = re.compile(r"(?<![\w-])sleep\s+([^\s;&|()`\x01\x02]+)")
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
MARKER_TEST = re.compile(r"(?<![\w-])(?:e?grep|fgrep|test|ls|cat|tail)(?![\w-])|"
                         r"\[\[?\s+!?\s*-[sfe]\s")
SERVICE_TEST = re.compile(r"(?<![\w-])(?:curl|wget|nc|ncat|pg_isready)(?![\w-])|"
                          r"(?<![\w-])redis-cli\b.*\bping\b|(?<![\w-])docker\b.*(?:health|inspect)",
                          re.S)
TIMEOUT = re.compile(r"(?<![\w-])timeout((?:\s+(?:-[ks]\s+\S+|--?[\w-]+(?:=\S+)?))*)\s+"
                     r"(\d+(?:\.\d+)?)([smhd]?)\s+(?:\S*/)?(?:sh|bash|dash|zsh|ksh)(?:\.exe)?"
                     r"(?:\s+-[a-z]+)*?\s+-[a-z]*c\s+\x01")
PS_LOOP = re.compile(r"(?i)(?<![\w-])(?:while|do|for|foreach|until)\s*[({]")
PS_SLEEP = re.compile(r"(?i)(?<![\w-])start-sleep(?![\w-])")
PS_ALIAS = re.compile(r"(?i)(?<![\w-])(?:start-)?sleep(?![\w-])")
WRAPPERS = ("nohup", "exec", "setsid", "env")
SHELLS = ("sh", "bash", "dash", "zsh", "ksh")
PWSH = ("pwsh", "powershell")
WAIT_WORDS = ("echo", "printf", "date", "true", ":", "sleep", "break", "exit")
REDIRECT = re.compile(r"\d*(?:&>>?|[<>]{1,2}&?)(?:\s*[^\s;&|()<>`\x01\x02]+)?")
HEREDOC = re.compile(r"<<(-?)\s*(['\"]?)([\w.-]+)\2")
DEPTH = 4  # `sh -c` scripts nested deeper are data


def script_arg(words):
    """True when the next word is the script of a shell's `-c` (or PowerShell's `-Command`)."""
    if not words:
        return False
    flag = words[-1].lower()
    for word in words[:-1]:
        name = os.path.basename(word.replace("\\", "/")).lower()
        name = name[:-4] if name.endswith(".exe") else name
        if name in SHELLS and re.fullmatch(r"-[a-z]*c", flag):
            return True
        if name in PWSH and re.fullmatch(r"-(?:c|com\w*|-command)", flag):
            return True
    return False


def unescape(text):
    return re.sub(r'\\([\\"$`])', r"\1", text)


def code(cmd, depth=0):
    """The command's code: a quoted string becomes the word `_` and a here-document's body is
    dropped (both are data), except the script of `sh -c` / `bash -c` / `pwsh -Command`, which is
    inlined, itself as code, between OPEN and CLOSE. `$( )` and backticks outside quotes stay."""
    out, words, cur, heredocs = [], [], "", []
    i, n = 0, len(cmd)

    def end_word():
        nonlocal cur
        if cur:
            words.append(cur)
            cur = ""
    while i < n:
        c = cmd[i]
        if c in "'\"":
            if c == "'":
                j = cmd.find("'", i + 1)
                j = n if j < 0 else j
                text = cmd[i + 1:j]
            else:
                j = i + 1
                while j < n and cmd[j] != '"':
                    j += 2 if cmd[j] == "\\" else 1
                text = unescape(cmd[i + 1:min(j, n)])
            if not cur and depth < DEPTH and script_arg(words):
                out.append(" %s%s%s " % (OPEN, code(text, depth + 1), CLOSE))
                words.append("_")
            else:
                out.append("_")
                cur += "_"
            i = j + 1
            continue
        if c == "\\":
            out.append(cmd[i:i + 2])
            cur += cmd[i:i + 2]
            i += 2
            continue
        if c == "#" and not cur and cmd[max(0, i - 2):i] != "${":  # `${#a}`: code
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        m = HEREDOC.match(cmd, i) if c == "<" and not cmd.startswith("<<<", i) else None
        if m:
            end_word()
            heredocs.append((m.group(3), m.group(1)))
            out.append(" <<_ ")
            i = m.end()
            continue
        if c == "\n":
            end_word()
            words = []
            out.append("\n")
            i += 1
            for delim, dash in heredocs:  # skip each body up to its end line
                while i < n:
                    j = cmd.find("\n", i)
                    j = n if j < 0 else j
                    body_line = cmd[i:j]
                    i = j + 1
                    if (body_line.lstrip("\t") if dash else body_line) == delim:
                        break
            heredocs = []
            continue
        if c.isspace():
            end_word()
        elif c in OPS:
            end_word()
            words = []
        else:
            cur += c
        out.append(c)
        i += 1
    return "".join(out)


def tokens(cmd):
    """(word, start, end, at a command position) of each token of a command's code."""
    out, prev = [], None
    for m in TOKEN.finditer(cmd):
        word = m.group()
        out.append((word, m.start(), m.end(), prev is None or prev in OPS or prev in CMD_AFTER))
        prev = word
    return out


def loops(cmd):
    """[(keyword, start, end, test text, body text)] of the shell loops with a `do`."""
    found, stack = [], []
    for word, start, end, cmd_pos in tokens(cmd):
        if not cmd_pos:
            continue
        if word in ("until", "while", "for"):
            stack.append([word, start, end, None])
        elif word == "do" and stack and stack[-1][3] is None:
            stack[-1][3] = (start, end)
        elif word == "done" and stack:
            kw, s, kw_end, do = stack.pop()
            if do is not None:
                found.append((kw, s, end, cmd[kw_end:do[0]], cmd[do[1]:start]))
    return found


def seconds(value):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", value)
    return float(m.group(1)) * UNITS[m.group(2)] if m else None


def poll_loops(cmd):
    """The outermost poll loops: an `until`/`while` that sleeps, a `for` that sleeps and tests a
    file or log (a `for` that retries a download or a push is no poll)."""
    found = []
    for loop in loops(cmd):
        kw, _, _, test, body = loop
        if not SLEEP.search(test + body):
            continue
        if kw == "for" and not MARKER_TEST.search(body):
            continue
        found.append(loop)
    return [a for a in found if not any(b is not a and b[1] <= a[1] and a[2] <= b[2]
                                        for b in found)]


def closing(cmd, open_at):
    """The position of the CLOSE that ends the script opened just before open_at."""
    depth = 1
    for i in range(open_at, len(cmd)):
        if cmd[i] == OPEN:
            depth += 1
        elif cmd[i] == CLOSE:
            depth -= 1
            if not depth:
                return i
    return len(cmd)


def timeout_of(cmd, start):
    """The smallest `timeout N` (seconds) whose `sh -c` script holds the position, or None."""
    best = None
    for m in TIMEOUT.finditer(cmd):
        if m.end() <= start < closing(cmd, m.end()):
            n = float(m.group(2)) * UNITS[m.group(3)]
            best = n if best is None else min(best, n)
    return best


def enclosing(cmd, at):
    """The position of the CLOSE that ends the innermost `sh -c` script holding `at`, or None."""
    depth = 0
    for i in range(at, len(cmd)):
        if cmd[i] == OPEN:
            depth += 1
        elif cmd[i] == CLOSE:
            if not depth:
                return i
            depth -= 1
    return None


def detached(cmd, end):
    """True when an `&` backgrounds the loop's own command: the loop, the `sh -c` scripts and
    groups around it, then redirections, followed by a lone `&`. The rest of a `sh -c` script
    after the loop (`...; done; echo hi`) runs in the same shell: the script's own command
    decides."""
    at = end
    while True:
        stripped = cmd[at:].lstrip()
        at = len(cmd) - len(stripped)
        if stripped[:1] in (CLOSE, ")", "}"):
            at += 1
            continue
        m = REDIRECT.match(stripped)
        if m and m.group():
            at += m.end()
            continue
        if stripped.startswith("&") and not stripped.startswith("&&"):
            return True
        close = enclosing(cmd, at)
        if close is None:
            return False
        at = close


def form(cmd, loop):
    """`marker` for a foreground marker wait, `ready` for a service readiness wait, else None."""
    kw, start, end, test, body = loop
    if detached(cmd, end):
        return None  # not a foreground wait
    limit = timeout_of(cmd, start)
    sleeps = [seconds(v) for v in SLEEP.findall(test + body)]
    if limit is None or not sleeps or None in sleeps:
        return None
    probe = body if kw == "for" else test
    if limit <= MARKER_MAX and min(sleeps) >= MARKER_SLEEP and MARKER_TEST.search(probe):
        return "marker"
    if limit <= READY_MAX and max(sleeps) <= READY_SLEEP and SERVICE_TEST.search(probe):
        return "ready"
    return None


def allowed(cmd, loop):
    """True for a foreground marker wait or a service readiness wait."""
    return form(cmd, loop) is not None


def only_waits(cmd, found):
    """True when, without its poll loops, the command does nothing but wait or print."""
    rest = cmd
    for _, start, end, _, _ in sorted(found, key=lambda x: -x[1]):
        rest = rest[:start] + " ; " + rest[end:]
    rest = REDIRECT.sub(" ", rest)
    words = []
    for word, _, _, _ in tokens(rest) + [(";", 0, 0, True)]:
        if word not in OPS:
            words.append(word)
            continue
        while words:
            if re.fullmatch(r"\w+=.*", words[0]) or words[0] in WRAPPERS:
                words = words[1:]
            elif words[0] == "timeout":
                words = words[1:]
                while words and words[0].startswith("-"):
                    words = words[2:] if words[0] in ("-k", "-s") else words[1:]
                words = words[1:]  # its duration
            elif os.path.basename(words[0]) in SHELLS:
                words = [w for w in words[1:] if not w.startswith("-")]
            else:
                break
        if words and words[0] not in WAIT_WORDS:
            return False
        words = []
    return True


def classify(tool, cmd, background):
    """What a command is: `poll` (a foreground poll loop the hook blocks), `marker` or `ready`
    (the allowed foreground forms), `background` (a `run_in_background` command that only
    waits), else None. `usage.py --tools` counts with it, so the hook and the measurement
    agree."""
    cmd = code(cmd)
    if tool == "PowerShell":
        if PS_LOOP.search(cmd) and PS_ALIAS.search(cmd):
            return "background" if background else "poll"
    elif PS_SLEEP.search(cmd) and PS_LOOP.search(cmd):
        return "background" if background else "poll"  # a PowerShell loop started from Bash
    found = poll_loops(cmd)
    if not found:
        return None
    if background:
        return "background" if only_waits(cmd, found) else None
    return "poll" if len(found) > 1 else (form(cmd, found[0]) or "poll")


def flagged(tool, cmd, background):
    return classify(tool, cmd, background) in ("poll", "background")


def line(data, mark=None):
    """The blocking line for a hook input, or None. `mark(key, keep_out)` records the block (True:
    first time); by default `search_nudge.mark`."""
    if not isinstance(data, dict):
        return None
    if os.environ.get("MANAGER_POLL_HINT", "").strip().lower() in OFF:
        return None
    ti = data.get("tool_input")
    session = data.get("session_id")
    if not isinstance(ti, dict) or not isinstance(session, str) or not session:
        return None
    cmd = ti.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    if not flagged(data.get("tool_name"), cmd, ti.get("run_in_background") is True):
        return None
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "code-map",
                                    "scripts"))
    import search_nudge
    mark = search_nudge.mark if mark is None else mark
    cwd = data.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        cwd = os.getcwd()
    # As the search nudge: no record at or below the repository, the input cwd or this cwd.
    keep_out = tuple(d for d in (search_nudge.find_top(cwd), cwd, os.getcwd()) if d)
    if not mark("poll-hint\0" + search_nudge.state_key(data, ""), keep_out):
        return None
    return LINE


def main():
    try:
        text = line(json.loads(sys.stdin.buffer.read().decode("utf-8", "replace")))
    except Exception:  # an advisory hook: it fails open
        return 0
    if not text:
        return 0
    print(text, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
