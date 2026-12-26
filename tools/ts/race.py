"""Time several TypeScript compilers on the same projects.

    race.py [--runs N] [--memory] [--option=X]... --tool NAME=COMMAND... PROJECT...

Each round runs every tool once, so a slow moment on the machine touches all of
them. The table shows the middle time of all rounds, the fastest and slowest,
and the processor time of all threads and child processes. Every tool must exit
the same way and report the same errors. Otherwise the script says which one
differs, finishes the table and fails.

COMMAND is split like a shell command and can start with settings:

    --tool "slop=TS_LIBS=/path/to/libs build/tsc" --tool "one=./tsgo --singleThreaded"

On Linux, --memory adds one more run of each tool that samples its memory. Pages shared
between processes count once.
"""
import argparse
import os
import pathlib
import re
import resource
import shlex
import statistics
import subprocess
import sys
import tempfile
import time

ERROR = re.compile(rb"^(.*?)\((\d+),(\d+)\): error (TS\d+)|^error (TS\d+)", re.M)


def deep_stack():
    hard = resource.getrlimit(resource.RLIMIT_STACK)[1]
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))


def parse(text):
    name, _, command = text.partition("=")
    words, env = shlex.split(command), {}
    while words and re.match(r"\w+=", words[0]):
        key, _, env[key] = words.pop(0).partition("=")
    if not name or not words:
        raise argparse.ArgumentTypeError(f"expected NAME=COMMAND, not {text!r}")
    if "/" in words[0]:
        words[0] = str(pathlib.Path(words[0]).resolve())
    return name, words, env


def family(pid):
    """The process and everything it started."""
    found, queue = [], [pid]
    while queue:
        pid = queue.pop()
        found.append(pid)
        try:
            for task in os.listdir(f"/proc/{pid}/task"):
                queue += map(int, pathlib.Path(f"/proc/{pid}/task/{task}/children").read_text().split())
        except (FileNotFoundError, ProcessLookupError):
            pass
    return found


def memory(pid):
    total = 0
    for one in family(pid):
        try:
            total += int(re.search(r"^Pss:\s+(\d+)", pathlib.Path(f"/proc/{one}/smaps_rollup").read_text(), re.M)[1])
        except (OSError, TypeError):
            pass
    return total * 1024


def busy():
    """The share of the processor that other programs use, from 0 to 1."""
    def read():
        numbers = [int(n) for n in pathlib.Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
        return sum(numbers), numbers[3] + numbers[4]
    total, idle = read()
    time.sleep(1)
    after = read()
    return 1 - (after[1] - idle) / max(after[0] - total, 1)


def run(tool, project, options, sample=False):
    _, words, env = tool
    with tempfile.TemporaryFile() as out:
        before, start = os.times(), time.monotonic()
        child = subprocess.Popen([*words, *options], cwd=project, stdout=out, stderr=subprocess.STDOUT,
                                 env={**os.environ, **env}, preexec_fn=deep_stack)
        peak = 0
        while sample and child.poll() is None:
            peak = max(peak, memory(child.pid))
            time.sleep(0.05)
        code = child.wait()
        seconds, after = time.monotonic() - start, os.times()
        out.seek(0)
        text = out.read()
    used = after.children_user + after.children_system - before.children_user - before.children_system
    return seconds, used, peak, (code, sorted(m.groups() for m in ERROR.finditer(text))), text


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tool", action="append", type=parse, required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--memory", action="store_true")
    parser.add_argument("--option", action="append", default=[])
    parser.add_argument("project", nargs="+", type=pathlib.Path)
    args = parser.parse_args()
    failed = False
    if sys.platform == "linux":
        share = busy()
        print(f"{os.cpu_count()} hardware threads, {share:.0%} busy before the first run")
        if share > 0.05:
            print("other work is running, so these times can be too high")
    elif args.memory:
        parser.error("--memory needs Linux procfs to count shared pages once")
    else:
        print(f"{os.cpu_count()} hardware threads")
    for project in args.project:
        runs = {tool[0]: [] for tool in args.tool}
        first, odd = None, set()
        for turn in range(args.runs):
            # Rotate the order so that no tool always follows the same one.
            for tool in args.tool[turn % len(args.tool):] + args.tool[:turn % len(args.tool)]:
                seconds, used, _, answer, text = run(tool, project, args.option)
                runs[tool[0]].append((seconds, used))
                first = first or (tool[0], answer)
                if answer != first[1] and tool[0] not in odd:
                    failed = True
                    odd.add(tool[0])
                    print(f"{tool[0]} disagrees with {first[0]} on {project}: exit {answer[0]} with {len(answer[1])} errors, "
                          f"not exit {first[1][0]} with {len(first[1][1])}\n{text[:500].decode(errors='replace')}")
        print(f"\n{project}, exit {first[1][0]}, {len(first[1][1])} errors, {args.runs} runs")
        print(f"{'':16}{'middle':>9}{'fastest':>9}{'slowest':>9}{'processor':>11}" + ("   memory" if args.memory else ""))
        for tool in args.tool:
            times = sorted(s for s, _ in runs[tool[0]])
            line = f"{tool[0]:16}{statistics.median(times):8.2f}s{times[0]:8.2f}s{times[-1]:8.2f}s"
            line += f"{statistics.median(u for _, u in runs[tool[0]]):10.2f}s"
            if args.memory:
                line += f"{run(tool, project, args.option, True)[2] / 1e9:6.2f} GB"
            print(line, flush=True)
    raise SystemExit(failed)


if __name__ == "__main__":
    main()
