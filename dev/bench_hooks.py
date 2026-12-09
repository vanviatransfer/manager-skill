"""Time the plugin's hooks the way Claude Code starts them. A dev tool: not shipped in the
plugin, not run by unittest.

    python3 dev/bench_hooks.py [--root <plugin folder>] [-n 30] [--bash <bash>]

It reads <root>/hooks/hooks.json and runs each matching hook's command as `bash -c "<command>"`
with CLAUDE_PLUGIN_ROOT=<root>, the hook input on stdin, on fixed inputs (Bash `ls -la`,
`find .`, `git commit -m x`, a sleep-until loop, a SendMessage, SessionStart startup, resume,
clear and compact, SubagentStart). Per hook: median and p95 wall time over N runs, one at a
time. Per input: the wall time with all its matching hooks started together (Claude Code runs
them in parallel). The hooks run in a throwaway git repository, with HOME, TMPDIR, TEMP and TMP in a
throwaway folder, so they read and write nothing of the user's; the folder is removed at the
end. Point --root at another checkout's plugins/manager-plugin to measure it (e.g. a
`git worktree add` of the base commit)."""
import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.normpath(os.path.join(HERE, "..", "plugins", "manager-plugin"))


def find_bash():
    """Git Bash on Windows (as Claude Code uses it; not WSL's System32 bash), else bash."""
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            for rel in (("..", "bin", "bash.exe"), ("..", "..", "bin", "bash.exe")):
                cand = os.path.normpath(os.path.join(os.path.dirname(git), *rel))
                if os.path.isfile(cand):
                    return cand
    return shutil.which("bash")


def cases():
    """(label, event, matcher target, input) for each fixed input."""
    def tool(name, **tool_input):
        return {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": tool_input}
    loop = "until [ -f done.txt ]; do sleep 5; done"
    return [
        ("Bash ls -la", "PreToolUse", "Bash", tool("Bash", command="ls -la")),
        ("Bash find .", "PreToolUse", "Bash", tool("Bash", command="find . -name '*.py'")),
        ("Bash git commit", "PreToolUse", "Bash", tool("Bash", command="git commit -m x")),
        ("Bash sleep loop", "PreToolUse", "Bash", tool("Bash", command=loop)),
        ("SendMessage", "PreToolUse", "SendMessage",
         tool("SendMessage", to="a1", message="continue")),
        ("SessionStart startup", "SessionStart", "startup",
         {"hook_event_name": "SessionStart", "source": "startup"}),
        ("SessionStart resume", "SessionStart", "resume",
         {"hook_event_name": "SessionStart", "source": "resume"}),
        ("SessionStart clear", "SessionStart", "clear",
         {"hook_event_name": "SessionStart", "source": "clear"}),
        ("SessionStart compact", "SessionStart", "compact",
         {"hook_event_name": "SessionStart", "source": "compact"}),
        ("SubagentStart", "SubagentStart", "worker",
         {"hook_event_name": "SubagentStart", "agent_id": "a1",
          "agent_type": "manager-plugin:worker"}),
    ]


def matching(config, event, target):
    """The commands of hooks.json's entries for `event` whose matcher takes `target`."""
    out = []
    for entry in config.get("hooks", {}).get(event, []):
        matcher = entry.get("matcher", "")
        if matcher in ("", "*") or re.fullmatch(matcher, target):
            out += [h["command"] for h in entry.get("hooks", []) if h.get("type") == "command"]
    return out


def short(command):
    """`<script>.sh [arg]` from a hook command."""
    m = re.search(r'hooks/([\w.-]+\.sh)"?\s*(.*)$', command)
    return (m.group(1) + (" " + m.group(2) if m.group(2) else "")) if m else command


def run_once(bash, commands, data, env, cwd):
    """Wall seconds to run `commands` together, each fed `data`."""
    payload = json.dumps(data).encode()
    start = time.perf_counter()
    procs = [subprocess.Popen([bash, "-c", c], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env, cwd=cwd) for c in commands]
    for p in procs:
        try:
            p.stdin.write(payload)
            p.stdin.close()
        except OSError:
            pass
    for p in procs:
        p.wait()
    return time.perf_counter() - start


def writable(func, path, _exc):
    """rmtree's onexc (onerror before 3.12): git's read-only object files on Windows."""
    os.chmod(path, 0o700)
    func(path)


def stats(times):
    ordered = sorted(times)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
    return statistics.median(ordered) * 1000, p95 * 1000


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=DEFAULT_ROOT, help="plugin folder (has hooks/hooks.json)")
    ap.add_argument("-n", type=int, default=30, help="runs per hook and per input (30)")
    ap.add_argument("--bash", default=None, help="bash to start the commands with")
    args = ap.parse_args(argv)
    if args.n < 1:
        ap.error("-n must be 1 or more")
    root = os.path.abspath(args.root).replace("\\", "/")
    bash = args.bash or find_bash()
    if not bash:
        ap.error("no bash found; pass --bash")
    with open(os.path.join(root, "hooks", "hooks.json"), encoding="utf-8") as fh:
        config = json.load(fh)
    scratch = tempfile.mkdtemp(prefix="bench-hooks-")
    try:
        repo = os.path.join(scratch, "repo")
        home = os.path.join(scratch, "home")
        tmp = os.path.join(scratch, "tmp")
        for d in (repo, home, tmp):
            os.makedirs(d)
        subprocess.run(["git", "init", "-q", repo], check=False)
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT=root, HOME=home, USERPROFILE=home,
                   TMPDIR=tmp, TEMP=tmp, TMP=tmp, PYTHONDONTWRITEBYTECODE="1")
        print("root: %s | bash: %s | runs: %d" % (root, bash, args.n))
        print()
        print("| input | hook | median ms | p95 ms |")
        print("|---|---|---:|---:|")
        events = []
        for label, event, target, data in cases():
            commands = matching(config, event, target)
            if not commands:
                continue
            base = dict(data, cwd=repo, transcript_path=os.path.join(home, "t", "s.jsonl"))
            for c in commands:
                times = [run_once(bash, [c], dict(base, session_id="s%d" % i), env, repo)
                         for i in range(args.n)]
                print("| %s | %s | %.0f | %.0f |" % ((label, short(c)) + stats(times)))
            times = [run_once(bash, commands, dict(base, session_id="p%d" % i), env, repo)
                     for i in range(args.n)]
            events.append((label, len(commands)) + stats(times))
        print()
        print("| input (all matching hooks in parallel) | hooks | median ms | p95 ms |")
        print("|---|---:|---:|---:|")
        for row in events:
            print("| %s | %d | %.0f | %.0f |" % row)
    finally:
        if sys.version_info >= (3, 12):
            shutil.rmtree(scratch, onexc=writable)
        else:
            shutil.rmtree(scratch, onerror=writable)
    return 0


if __name__ == "__main__":
    sys.exit(main())
