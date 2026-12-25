"""What does running in parallel add, what does an uneven split cost and what is left when a part stops?

Bend runs both sides of `a b = f(x) g(y)` in parallel. Slop has no such form.
parallel/pair.h is a prototype of it, put into the C that Slop emits, so both
languages can run the same tree. Slop's apps use sum_chunks and sum_files.
parallel/stop.patch makes a failed check stop those where a plain loop would,
but doesn't wait for a reader who is gone.

A clock says little on a busy computer. This counts user instructions, writes
down what every piece of work cost (pieces.h) and then places the pieces on the
threads of an idle computer. Seconds and cycles in the results are only a hint.

  python3 -m benchmarks.bend.parallel               the quick parts, ten minutes on a busy computer
  python3 -m benchmarks.bend.parallel queens ...    a benchmark at the size Bend publishes
  python3 -m benchmarks.bend.parallel gpu           needs the CUDA parts and a card that nobody waits for
"""

import argparse
from collections import Counter
from contextlib import contextmanager, suppress
from datetime import date
import fcntl
import heapq
from itertools import groupby
import json
import os
from pathlib import Path
import pty
import random
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
from time import perf_counter, sleep
from unittest.mock import patch

from benchmarks.instructions import measure

from .toolchain import (HERE, LAB, RESULTS, ROOT, VERSION, Missing, available, bend, environment, path, require, save, saved, slop,
                        slop_commit)


FOLDER = HERE / "parallel"
THREADS = (1, 2, 4, 8, 16)
PUBLISHED = ("mandelbrot", "merkle", "queens", "symreg")
# These hand memory from one thread to another.
SHARING = ("tree-bitonic", "tree-radix", "histogram", "kmeans", "hashmap")
# In queens a leaf multiplies its number by an odd constant, so that neighbours land far apart.
SHUFFLE = ("  pfx.go(U32.and(U32.mul(j, 2654435761), m), nn, full, bound)\n", "  pfx.go(U32.and(j, m), nn, full, bound)\n")
SHAPES = {8: "even", 4: "4 of 16 go left", 2: "2 of 16 go left", 1: "1 of 16 goes left", 15: "15 of 16 go left"}
LEAVES = 4096
# GRAIN and CUT of skew.bend
WAYS = {"a fork for every leaf": (1, 0), "up to 64 leaves don't fork": (64, 0), "the caller keeps those out of the fork": (64, 1)}
WAKE = 100000
KIB = 1024
UNLIKE = "patched, but unlike a loop"  # These rows contradict the page, so the command fails.
# Where pieces.h hooks into the C that Bend writes. A worker claims piece r of a row and runs it.
BEND_PIECES = ("#include <pthread.h>\n", f'#include "{FOLDER}/pieces.h"\n#include <pthread.h>\n',
               "    a32_acq(&pool_row);\n", "    a32_acq(&pool_row);\n    PieceCost piece_start = piece_now();\n",
               "    n += 1;\n  }\n}\n\nstatic void* pool_work",
               "    piece_done(c >> 23, r, piece_start);\n    n += 1;\n  }\n}\n\nstatic void* pool_work")
SLOP_PIECES = ("#include <unistd.h>\n", '#include <unistd.h>\n#include "pieces.h"\n',
               "        size_t value = pool->visit(", "        PieceCost piece_start = piece_now();\n        size_t value = pool->visit(",
               "        slop_release_snapshots();\n",
               "        slop_release_snapshots();\n        piece_done(0, (uint32_t)(start / SLOP_CHUNK_BYTES), piece_start);\n")
FAIL = "static _Noreturn void slop_fail_check(const char *reason) {\n    slop_parent_only();\n"
# The runtime asks for 2 GB of stack per thread and up to 8 TB of heap. Smaller limits show the same failures sooner.
SMALL = ("u64   len = 1ull << 31;", "u64   len = 1ull << 26;", "more < 1ull << 43", "more < 1ull << 29",
         "!gpu ? 1ull << 33", "!gpu ? 1ull << 29")


def swap(text, *pairs):
    for old, new in zip(pairs[::2], pairs[1::2], strict=True):
        if text.count(old) != 1:
            raise ValueError(f"the old text matches {text.count(old)} times:\n{old}")
        text = text.replace(old, new)
    return text


def load():
    return round(os.getloadavg()[0])


def million(number):
    return round(number / 1e6, 1)


def percent(number, base):
    return f"{100 * (number / base - 1):+.2f}%"


def spread(values):
    """Return what several runs agree on, or the smallest and the largest."""
    low, high = min(values), max(values)
    return low if low == high else [low, high]


def tell(command, *, stdin=b"", **settings):
    """Run a command to its end. Return all it printed and its status in one text, the way a shell counts it."""
    ran = subprocess.run([str(part) for part in command], input=stdin, capture_output=True, timeout=120,
                         env={**os.environ, **settings})
    status = ran.returncode if ran.returncode >= 0 else 128 - ran.returncode
    return "".join(part.decode(errors="replace") for part in (ran.stdout, ran.stderr)) + f"status {status}"


@contextmanager
def one_cache():
    """Stay on the cores that share a cache with the first one. Some processors have two groups with caches of different sizes."""
    everywhere = os.sched_getaffinity(0)
    file = Path("/sys/devices/system/cpu/cpu0/cache/index3/shared_cpu_list")
    parts = (part.split("-") for part in (file.read_text().strip().split(",") if file.exists() else ()))
    os.sched_setaffinity(0, everywhere & {cpu for part in parts for cpu in range(int(part[0]), int(part[-1]) + 1)} or everywhere)
    try:
        yield
    finally:
        os.sched_setaffinity(0, everywhere)


def count(command, runs=1, **settings):
    """Return the output of a command and the fewest instructions, cycles and seconds that a run took."""
    numbers = []
    for _ in range(runs):
        with patch.dict(os.environ, settings):
            ran, *row = measure([str(part) for part in command])
        if ran.returncode or ran.stderr:
            raise RuntimeError(f"{command}: {ran}")
        numbers.append(row)
    return ran.stdout.decode().strip(), *map(min, zip(*numbers))


def gain(log, workers):
    """Place the pieces of a recorded run on an idle computer. Each one goes to the worker that is free first.

    All that the main thread did outside of the pieces stays serial. The answer
    is an upper bound, because waking threads and sharing memory cost nothing here.
    """
    main, *rows = (tuple(map(int, line.split())) for line in log.read_text().splitlines())
    result = {"pieces": len(rows)}
    for column, unit in enumerate(("instructions", "cycles", "processor time"), 3):
        work = span = main[column] - sum(row[column] for row in rows if row[2] == 0)
        for _, turn in groupby(rows, key=lambda row: row[0]):
            free = [0] * workers
            for row in sorted(turn):
                heapq.heapreplace(free, free[0] + row[column])
                work += row[column]
            span += max(free)
        if column == 3:
            result["largest, %"] = round(100 * max(row[column] for row in rows) / work, 1)
        result[f"speedup by {unit}"] = round(work / span, 2)
    return result


def limits(command, workers, work, runs=1):
    """Run a program that logs its pieces and place them. Bend's scheduler looks at a clock, so runs can differ."""
    rows = []
    for _ in range(runs):
        count(command, PIECES=str(work / "log"))
        rows.append(gain(work / "log", workers))
    return {key: spread([row[key] for row in rows]) for key in rows[0]}


# Builds

def bend_code(work, name, text):
    """Return the C that Bend writes for a program. A warning would end this too."""
    file = work / f"{name}.bend"
    file.write_text(text)
    ran = bend(file, "-o", work / f"{name}.c")
    if ran.status or ran.output:
        raise RuntimeError(ran.output)
    return (work / f"{name}.c").read_text()


def clang(work, name, code, *flags):
    """Compile it as Bend does."""
    (work / f"{name}.c").write_text(code)
    subprocess.run(["clang", "-std=c11", "-O3", work / f"{name}.c", *flags, "-lpthread", "-lm", "-o", work / name], check=True)
    return work / name


def on(program, threads, *arguments):
    return [program, "+RTS", "--threads", threads, "--gpu", "off", "-RTS", *arguments]


def slop_code(name, *flags):
    file = name if "/" in name else f"benchmarks/bend/parallel/{name}.slop"
    command = [ROOT / "build/slopc", "--no-verify", *flags, "--file", file, "--root", ".", "--std-root", "std"]
    return subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True).stdout


def headers(work, name, **edits):
    """Copy the runtime and change some of its headers. They include their neighbours, so all of them move."""
    folder = work / name / "bootstrap"
    folder.mkdir(parents=True)
    for header in (ROOT / "bootstrap").glob("*.h"):
        (folder / header.name).write_text(swap(header.read_text(), *edits.get(header.stem, ())))
    return folder


def patched(work):
    """Fix the runtime as stop.patch does. Once Slop has changed these lines itself, test the runtime as it is. Say which it was."""
    folder = headers(work, "patched")
    fix = ["patch", "--quiet", "-p1", "-d", folder.parent, "-i", FOLDER / "stop.patch"]
    if subprocess.run([*fix, "--dry-run"], stdout=subprocess.DEVNULL).returncode:
        return folder, "doesn't fit any more, so \"patched\" means the runtime as it is"
    subprocess.run(fix, check=True)
    return folder, "applied"


def pair_headers(work):
    return headers(work, "pair", runtime=(FAIL, FAIL + "    pair_catch(reason);\n", "static bool slop_in_copy;\n",
                                          "static bool slop_in_copy;\nstatic void pair_catch(const char *);\n"))


def gcc(work, name, code, runtime=ROOT / "bootstrap", flags=("-O2",), compiler="gcc"):
    """Compile it as `slop build` does."""
    (work / f"{name}.c").write_text(code)
    subprocess.run([compiler, "-std=c11", *flags, "-ftree-vectorize", "-pthread", "-I", runtime, "-I", FOLDER, work / f"{name}.c", "-lm",
                    "-o", work / name], check=True)
    return work / name


def commas(text):
    """Split at the commas that no bracket encloses."""
    parts, depth, start = [], 0, 0
    for i, c in enumerate(text):
        depth += (c in "([{") - (c in ")]}")
        if c == "," and not depth:
            parts.append(text[start:i].strip())
            start = i + 1
    return [*parts, text[start:].strip()]


def recursive(code, name):
    """Find a function that calls itself in emitted C. Return its text, its name there and the function that calls it from outside."""
    parts = [part for part in re.split(r"(?m)^(?=SL_LOCAL |#define slop_body_|int main)", code) if "{\n" in part]
    own = [part for part in parts if re.match(rf"SL_LOCAL \w+ (sl|slop_body)_\d+_{name}\(.*\) {{\n", part)]
    call = re.search(rf"sl_\d+_{name}\(", own[0])[0]
    user, = (part for part in parts if part not in own and call in part)
    return "".join(own), call, user


def forked(code, name):
    """Add a copy of a function that offers the second of two calls of itself to other threads.

    The calls are `let a=NAME(...)` and `let b=NAME(...)`, or two statements in a
    row. The call from outside picks the copy only when there are other threads,
    so a run on one thread keeps the plain code.
    """
    own, call, user = recursive(code, name)
    body, copy, any_call = call.replace("sl_", "slop_body_"), f"pair_{name}(", f".*{re.escape(call)}.*"
    result, rest = re.search(rf"SL_LOCAL (\w+) {re.escape(call)}(.*)\) {{\n", own).groups()
    first, keep, second = re.search(rf"({any_call};\n(?:\(void\)v_a;\n)?)(\w+ v_b = |)({any_call});\n", own).groups()
    *steps, last = commas(second[1:-1]) if second.startswith("(") else [second]
    values = commas(last.removeprefix(call)[:-1])
    offer = "".join(f"{step};\n" for step in steps) + "PairCall right = {.job = {.run = pair_run}, " + \
        ", ".join(f".a{i} = {value}" for i, value in enumerate(values)) + "};\npair_offer(&right.job);\n"
    take = f"{keep}pair_take(&right.job) ? {last} : right.out;\n" if keep else f"if (pair_take(&right.job)) {last};\n"
    twin = swap(own, f"{first}{keep}{second};\n", offer + first + take).replace(body, f"pair_body_{name}(").replace(call, copy)
    fields = "".join(f"{part.rsplit(' ', 1)[0]} a{i}; " for i, part in enumerate(commas(rest)))
    helper = (f"typedef struct {{ PairJob job; {fields}{f'{result} out; ' if keep else ''}}} PairCall;\n"
              f"SL_LOCAL {result} {copy}{rest});\nSL_LOCAL {result} pair_body_{name}({rest});\n"
              f"static void pair_run(PairJob *job) {{ PairCall *p = (PairCall *)job; {'p->out = ' if keep else ''}"
              f"{copy}{', '.join(f'p->a{i}' for i in range(len(values)))}); }}\n")
    return swap(code, '#include "recursion.h"\n', '#include "recursion.h"\n#include "pair.h"\n',
                user, helper + twin + swap(user, call, f"(pair_solo() ? {call[:-1]} : {copy[:-1]})("))


# Parts

def published(name, work):
    """Run one of Bend's benchmarks as it is. Its output has to match the pinned one for every number of threads."""
    require("bend", "source")
    folder = path("source") / "bench/runtime"
    pin = re.search(rf"(?m)^\| {name} .*\| (\d+) *\|$", (folder / "_pin_/apple_m4.txt").read_text())[1]
    text = (folder / name / "main.bend").read_text()
    code = bend_code(work, name, text)
    program, pieces = clang(work, name, code), clang(work, f"{name}-pieces", swap(code, *BEND_PIECES))
    # With a ! anywhere in the program, even one thread runs the task machine.
    plain = clang(work, f"{name}-plain", bend_code(work, name, re.sub(r"(\w)!\(", r"\1(", text)))

    def row(program, threads):
        out, instructions, cycles, seconds = count(on(program, threads))
        if out != pin:
            raise RuntimeError(f"{name} printed {out} with {threads} threads, not {pin}")
        return {"million instructions": million(instructions), "million cycles": million(cycles),
                "seconds": round(seconds, 2), "load": load()}
    result = {"output": pin, "one thread without the task machine": row(plain, 1),
              "threads": {threads: row(program, threads) for threads in (THREADS if name in PUBLISHED else (1, 16))},
              "on idle threads": {threads: limits(on(pieces, threads), threads, work) for threads in (8, 16)}}
    if name == "queens":
        flat = clang(work, "flat", swap(bend_code(work, name, swap(text, *SHUFFLE)), *BEND_PIECES))
        result["on idle threads, without its shuffle"] = {threads: limits(on(flat, threads), threads, work) for threads in (8, 16)}
    return result


def skew(work):
    """The same leaves and the same sum in trees of different shapes."""
    require("bend")
    code = bend_code(work, "skew", (FOLDER / "skew.bend").read_text())
    program, pieces = clang(work, "skew", code), clang(work, "skew-pieces", swap(code, *BEND_PIECES))
    clock = gcc(work, "tree-clock", forked(slop_code("tree"), "sum"), pair_headers(work), ("-O2", "-DPAIR_CLOCK"))
    rows, sums = {}, set()
    for part, shape in SHAPES.items():
        rows[shape] = {}
        for way, how in WAYS.items():
            # Bend prints a warning to stderr, and count() doesn't accept one.
            runs = [count(on(program, threads, part, LEAVES, *how)) for threads in (1, 8)]
            sums |= {run[0] for run in runs}
            rows[shape][way] = {"million instructions": spread([million(run[1]) for run in runs]),
                                **limits(on(pieces, 8, part, LEAVES, *how), 8, work, 5)}
        found = {wake: ticks(clock, 8, (part, LEAVES), work, wake) for wake in (0, WAKE)}
        sums |= {out for out, _ in found.values()}
        rows[shape]["Slop prototype"] = {f"speedup, {wake} instructions to wake a thread": speed for wake, (_, speed) in found.items()}
    if len(sums) != 1:
        raise RuntimeError(f"the sums differ: {sums}")
    return {"sum": sums.pop(), **rows}


def ticks(program, threads, arguments, work, wake=0, runs=3):
    """Run a program under clock.h. Return its output and how many times sooner it ended than its own run on one thread."""
    # One thread takes the plain code and never opens the clock, so its instructions are the time.
    want, alone, *_ = count([program, *arguments], PAIR_JOBS="1")
    speeds = []
    for _ in range(runs):
        out, *_ = count([program, *arguments], PAIR_JOBS=str(threads), PAIR_WAKE=str(wake), PAIR_CLOCK=str(work / "clock"))
        if out != want:
            raise RuntimeError(f"{program} printed {out} with {threads} jobs, not {want}")
        speeds.append(round(alone / int((work / "clock").read_text().split()[0]), 2))
    return want, spread(speeds)


def costs(work, name, code, function, arguments, runtime, runs=3):
    """What does the prototype add to a program with 1, 2 and 8 jobs, and how much sooner could it end?"""
    plain, fork = gcc(work, name, code), gcc(work, f"{name}-pair", forked(code, function), runtime)
    with one_cache():
        want, base, cycles, _ = count([plain, *arguments], runs)
        row = {"million instructions": million(base), "million cycles": million(cycles), "added": {}, "added cycles": {}}
        for jobs in (1, 2, 8):
            out, instructions, busy, _ = count([fork, *arguments], runs, PAIR_JOBS=str(jobs))
            if out != want:
                raise RuntimeError(f"{name} prints something else with {jobs} jobs")
            row["added"][jobs], row["added cycles"][jobs] = percent(instructions, base), percent(busy, cycles)
    clock = gcc(work, f"{name}-clock", forked(code, function), runtime, ("-O2", "-DPAIR_CLOCK"))
    return {**row, **{f"speedup on 8 idle threads, {wake} instructions to wake one": ticks(clock, 8, arguments, work, wake)[1]
                      for wake in (0, WAKE)}}


def pair(work):
    """What would a parallel let cost in Slop, what would it gain and what does Bend's cost?

    In fib almost all of the work is splitting, unless small calls go to a plain
    function. The other two do more than ten thousand instructions between two splits.
    """
    runtime = pair_headers(work)
    rows = {" ".join((name, *arguments)): costs(work, "-".join((name, *arguments)), slop_code(name), function, arguments, runtime)
            for name, function, arguments in (("tree", "sum", ("8", str(LEAVES))), ("queens", "batch", ("13",)),
                                              ("fib", "every", ("28",)), ("fib", "large", ("32", "14")))}
    if not available():
        return rows
    code = bend_code(work, "bend-fib", (FOLDER / "fib.bend").read_text())
    program, pieces = clang(work, "bend-fib", code), clang(work, "bend-fib-pieces", swap(code, *BEND_PIECES))
    for n in (28, 32):
        rows[f"Bend's fib {n}"] = {
            "million instructions by threads": {threads: million(count(on(program, threads, n), 3)[1]) for threads in (1, 8)},
            "8 idle threads": limits(on(pieces, 8, n), 8, work, 3)}
    return rows


def stops(work):
    """Two halves of the prototype fail. The first failure in the order of the program has to win, however the threads run."""
    code, runtime, bad = slop_code("tree"), pair_headers(work), ("8", "16", "5")
    want = tell([gcc(work, "tree", code), *bad])
    fork = gcc(work, "tree-pair", forked(code, "sum"), runtime)
    same = Counter(tell([fork, *bad], PAIR_JOBS=str(jobs)) == want for jobs in THREADS for _ in range(100))
    race = gcc(work, "tree-race", forked(code, "sum"), runtime, ("-O1", "-g", "-fsanitize=thread"))
    clean = Counter(tell([race, *bad], PAIR_JOBS=str(jobs)) == want for jobs in (2, 8, 16) for _ in range(10))
    return {"one thread": want, "same with any number": f"{same[True]} of {same.total()}",
            "without a data race": f"{clean[True]} of {clean.total()}"}


def split(work):
    """What Slop has today: threads over chunks of lines and copies of the program."""
    code, logged = slop_code("split"), headers(work, "logged", chunks=SLOP_PIECES)
    plain, pieces = gcc(work, "split", code), gcc(work, "split-pieces", code, logged)
    size, rows = 16 << 20, {}
    for shape, text in (("lines of 128 bytes", (b"x" * 127 + b"\n") * (size // 128)), ("one long line", b"x" * (size - 1) + b"\n")):
        (work / "text").write_bytes(text)
        runs = {jobs: count(["sh", "-c", f"{plain} {jobs} < {work}/text"], 2) for jobs in (1, 8)}
        if runs[1][0] != runs[8][0]:
            raise RuntimeError(f"{shape}: {runs}")
        rows[shape] = {"million instructions by jobs": {jobs: million(run[1]) for jobs, run in runs.items()},
                       "8 idle threads": limits(["sh", "-c", f"{pieces} 8 < {work}/text"], 8, work)}
    text = b"".join(b"%d GET /page/%d took %d ms %s\n" % (i, i * 7919 % 10007, i % 97, b"x" * (i * 31 % 53)) for i in range(600000))
    (work / "text").write_bytes(text)
    sgrep = gcc(work, "sgrep", slop_code("apps/sgrep.slop"), logged)
    # One thread maps the file and looks for a zero byte in it before the others start. A quick search takes no longer than that.
    for name, pattern in (("a quick pattern", "took 9[0-4] ms"), ("a slow one", r"(page).*(\d)\2 ms .*x{40}")):
        rows[f"sgrep -j8 -P with {name} on {len(text) >> 20} MiB"] = limits([sgrep, "-j8", "-P", pattern, work / "text"], 8, work, 3)
    queens = gcc(work, "queens", slop_code("queens"))
    want, base, *_ = count([queens, 13], 3)
    out, instructions, *_ = count([queens, 13, 8], 3)
    if out != want:
        raise RuntimeError(f"8 copies print {out}, not {want}")
    # Each share runs alone here. An empty share shows what starting the program costs.
    start = count([queens, 13, 1000000, 999999], 3)[1]
    shares = [count([queens, 13, 8, i], 3)[1] - start for i in range(8)]
    rows["queens 13 in 8 copies"] = {
        "million instructions": million(base), "added": percent(instructions, base),
        "largest, %": round(100 * max(shares) / sum(shares), 1), "speedup": round(sum(shares) / max(shares), 2)}
    return rows


def lines(shape):
    """One line per letter. Each one fills a chunk of sum_chunks."""
    return b"".join(c.encode() + b"x" * (256 * KIB - 2) + b"\n" for c in shape)


def ignored(program, jobs, text):
    """Start a program with a pipe of 4 KiB that nobody reads. Does it end within three seconds, and how?"""
    reader, writer = os.pipe()
    fcntl.fcntl(writer, fcntl.F_SETPIPE_SZ, 4 * KIB)
    with open(reader, "rb") as output:
        with open(writer, "wb") as full:
            p = subprocess.Popen([program, jobs], stdin=subprocess.PIPE, stdout=full, stderr=subprocess.PIPE)
        try:
            said = f"{p.communicate(text, timeout=3)[1].decode()}status {p.returncode}"
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            said = "still running after 3 seconds"
        return f"{said}, {len(output.read())} bytes in the pipe"


def order(work):
    """Does a failed check stop a parallel fold where a plain loop would?"""
    code, (runtime, note), unlike = slop_code("chunks"), patched(work), []
    today, fixed = gcc(work, "chunks", code), gcc(work, "chunks-fixed", code, runtime)
    (work / "good").write_bytes((b"x" * 99 + b"\n") * 160000)
    result = {"stop.patch": note, UNLIKE: unlike, "million instructions for 160,000 good lines, today and patched": [
        million(count(["sh", "-c", f"{program} 1 < {work}/good"], 3)[1]) for program in (today, fixed)]}
    for shape in ("....", "...f", "s.f.", "..sf", ".f.s", ".a.s", "..hh"):
        text = lines(shape)
        want = tell([today, "loop"], stdin=text)
        result[shape] = {"a loop": want}
        for name, program in (("today", today), ("patched", fixed)):
            seen = Counter(tell([program, jobs], stdin=text) for jobs in ("1", "2", "8") for _ in range(20))
            result[shape][name] = {"the same": f"{seen.pop(want, 0)} of 60", **dict(seen.most_common())}
        unlike += [shape] * (len(result[shape]["patched"]) > 1)
    # One full chunk, and then a line that fails at once. The second chunk of two megabytes keeps its worker waiting while it prints.
    for name, line in (("nobody reads", b"x" * 511 + b"\n"), ("nobody reads two megabytes", b"x\n")):
        text = line * (256 * KIB // len(line)) + b"fail\n"
        result[name] = {kind: ignored(program, jobs, text)
                        for kind, program, jobs in (("a loop", today, "loop"), ("today", today, "2"), ("patched", fixed, "2"))}
        unlike += [name] * ("still running" in result[name]["patched"])
    race, dice, clean = gcc(work, "race", code, runtime, ("-O1", "-g", "-fsanitize=thread")), random.Random(1), Counter()
    for _ in range(12):
        text = lines(dice.choices("....sfah", k=dice.randrange(2, 13)))
        want = tell([today, "loop"], stdin=text)
        clean.update(tell([race, jobs], stdin=text) == want for jobs in ("1", "3", "8", "32"))
    result["random lines, patched, under the race detector"] = f"{clean[True]} of {clean.total()} the same"
    unlike += ["random lines"] * bool(clean[False])
    crew = slop_code("crew")
    # A worker process holds a copy of what its parent has not printed yet. It must not print that too.
    texts = {tell([gcc(work, f"crew-{folder.parent.name}", crew, folder), "1"]) for folder in (ROOT / "bootstrap", runtime)}
    result["std.workers, patched"] = "the same" if len(texts) == 1 else sorted(texts)
    zig = os.environ.get("ZIG") or shutil.which("zig")
    if zig:
        (work / "fib.c").write_text(slop_code("fib", "--target", "wasm32-wasi"))
        caches = {name: str(work / "zig") for name in ("ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR")}
        subprocess.run([zig, "cc", "-target", "wasm32-wasi", "-std=c11", "-O2", "-I", runtime, work / "fib.c", "-o", work / "fib.wasm"],
                       check=True, env={**os.environ, **caches})
    result["WebAssembly, patched"] = "links" if zig else "not tried without zig"
    return result


def shown(command, reader):
    """Run a command and count the whole lines that a reader gets. A slow one takes a break after every 64 KiB."""
    parent, child = pty.openpty() if reader == "a terminal" else os.pipe()
    with subprocess.Popen([str(part) for part in command], stdin=subprocess.DEVNULL, stdout=child, stderr=subprocess.DEVNULL) as p:
        os.close(child)
        text = b""
        # A terminal reports its end as an error.
        with suppress(OSError):
            while part := os.read(parent, 64 * KIB):
                text += part
                sleep(0.002 if reader == "a slow pipe" else 0)
        os.close(parent)
    return text.count(b"\n")


def search(work):
    """The same in one of Slop's apps. The pattern gives up on one line after a very long search."""
    good, bad = b"GET /index.html ok request took 12 ms on host seven and returned a page of forty kilobytes\n", b"x" * 40 + b"!\n"
    (work / "dense").write_bytes(good * 60000 + bad + good * 1000)
    (work / "sparse").write_bytes((b"ok request\n" + b"-" * 1012 + b"\n") * 5000 + bad)
    folder = work / "folder"
    folder.mkdir()
    for i in range(300):
        (folder / f"{i:03}").write_bytes(bad if i == 150 else good * 20)
    code, ask = slop_code("apps/sgrep.slop"), ("-P", "-e", r"ok request|(x+x+)+\1y")
    (runtime, note), unlike = patched(work), []
    programs = {"today": gcc(work, "sgrep", code), "patched": gcc(work, "sgrep-fixed", code, runtime)}
    result = {"stop.patch": note, UNLIKE: unlike,
              "a line that ends early": tell([programs["today"], "-j8", *ask, work / "dense"]).splitlines()[-2]}
    for name, matches in (("dense", 60000), ("sparse", 5000), ("folder", 5980)):
        tries = [("-j1", "a pipe"), ("-j2", "a pipe"), ("-j8", "a pipe")]
        tries += [("-j8", "a slow pipe"), ("-j8", "a terminal")] if name == "dense" else []
        result[f"{name}, {matches} matches"] = rows = {"grep": shown(["grep", "-r", *ask, work / name], "a pipe")}
        for build, program in programs.items():
            for jobs, reader in tries:
                rows[f"{build}, {jobs}, {reader}"] = spread([shown([program, jobs, *ask, work / name], reader) for _ in range(6)])
        # A search in a folder has no order, so there a failure may cut off more or less.
        unlike += [f"{name}, {row}" for row, seen in rows.items() if name != "folder" and row.startswith("patched") and seen != matches]
    return result


def failure(work):
    """Stop one part of a program and see what the rest of it still does."""
    require("bend")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    code = bend_code(work, "lost", (FOLDER / "lost.bend").read_text())
    lost, small = clang(work, "lost", code), clang(work, "lost-small", swap(code, *SMALL))
    found = {}
    for number, name, program in ((1, "one of two parallel calls overflows", lost), (4, "both fail, the first one later", lost),
                                  (5, "too deep, with 64 MB of stack", small), (6, "too much memory, with 512 MB", small),
                                  (2, "one of two IO.forks overflows", lost), (3, "one of two IO.forks calls IO.die", lost)):
        seen = {}
        for threads in (1, 2, 8):
            for text in sorted({tell(on(program, threads, number)) for _ in range(3)}):
                seen.setdefault(text, []).append(str(threads))
        found[name] = {"with threads " + ", ".join(threads): text for text, threads in seen.items()}
    crew = clang(work, "bend-crew", bend_code(work, "bend-crew", (FOLDER / "crew.bend").read_text()))
    team, queens = gcc(work, "crew", slop_code("crew")), gcc(work, "queens", slop_code("queens"))
    return {"Bend, threads": found, "Bend, processes": {f"batch {bad} fails": tell(on(crew, 8, bad)) for bad in (1, 4)},
            "std.workers": {f"batch {bad} fails": tell([team, bad]) for bad in (1, 4)},
            # A board of 33 columns doesn't fit in the 32 bits that every copy uses.
            "run_copies": tell([queens, 33, 4]), "try_sum_chunks": killed(work)}


def strike(program, text, which):
    """Kill one worker of a running program. Return what the program says then, or nothing if it was done already."""
    with subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        # It reads everything before it starts the workers, so they show up after the last byte.
        p.stdin.write(text)
        p.stdin.close()
        children, workers = Path(f"/proc/{p.pid}/task/{p.pid}/children"), []
        while p.poll() is None and len(workers) <= which:
            workers = children.read_text().split() if children.exists() else []
        if len(workers) > which:
            os.kill(int(workers[which]), signal.SIGKILL)
        said = (p.stdout.read() + p.stderr.read()).decode()
        return f"{said}status {p.wait()}" if len(workers) > which else None


def killed(work):
    """Kill each worker of a proven program in turn. A kill after the last receipt changes nothing."""
    built = slop("build", "examples/contracts/supervised_count.slop", "-o", work / "supervised", timeout=300)
    if built.status:
        raise RuntimeError(built.output)
    text, seen = (b"x" * 99 + b"\n") * 160000, Counter()
    for which in (0, 1, 2) * 10:
        # The program can end before the kill. Then try again.
        seen[next(filter(None, (strike(work / "supervised", text, which) for _ in range(100))), "never hit a running worker")] += 1
    return {"undisturbed": tell([work / "supervised"], stdin=text), "one worker of three killed": dict(seen)}


THREADED = """fn main(in src:[u8])->usize !{io,alloc,parallel}
  ensures out==0 && stdout==concat(decimal(count_byte(src,10)),"\\n") && stderr==""
= {
  print_num(sum_chunks(src,10,3,10,count))
  0
}
"""


# A parallel let would need the first of these for pure calls and the other two for the merge sorts that demand() finds.
RULES = {"two pure calls": """fn half(n:u32)->u32 !{} ensures out==n/2 = n/2

fn both(n:u32)->u32 !{}
  requires n<1000
  ensures out==n/2+n/3/2
= {
  let a=half(n)
  let b=half(n/3)
  a+b
}
""", "a writable part of a vector": "fn fill(mut part:[u32])->Unit = ()\n",
         "words that two calls share": "fn size(shared:Words)->usize ensures out==0 = 0\n"}


def proofs(work):
    """What can a proof say about a part that stops, and what would it say about a parallel let?"""
    require("bend", "kernel")
    example = ROOT / "examples/contracts/supervised_count.slop"
    text = example.read_text()
    (work / "never.slop").write_text(swap(text, "    Err(at) => at<src.len && (at==0 || src[at-1]==10)\n", "    Err(at) => false\n"))
    (work / "threaded.slop").write_text(text[:text.index("fn checked(")] + THREADED)
    files = {"processes, a lost one gives Err": example, "processes, never lost": work / "never.slop",
             "threads, always the right count": work / "threaded.slop", "std.workers": FOLDER / "crew.slop"}
    for i, (name, rule) in enumerate(RULES.items()):
        files[name] = work / f"rule{i}.slop"
        files[name].write_text(f"{rule}\nfn main()->usize ensures out==0 = 0\n")
    said = {}
    for name, file in files.items():
        ran = slop("check", "--root", work if file.parent == work else ROOT, file)
        said[name] = f"{ran.output.replace(f'{work}/', '').replace(f'{ROOT}/', '')}status {ran.status}"
    crew = (FOLDER / "crew.bend").read_text()
    skips = swap(crew, "    case Con{None{}, rest}:\n      None{}\n", "    case Con{None{}, rest}:\n      total(rest, acc)\n")
    laws = {}
    for name, source in (("processes, a lost one leaves no sum", crew), ("the same law, but the program skips the lost one", skips)):
        (work / "crew.bend").write_text(source)
        laws[name] = bend("crew.bend", "--verdict", cwd=work).output.splitlines()[0]
    return {"Slop": said, "Bend": laws}


def demand(work):
    """Where do Slop's own programs run two halves one after the other, and what would two threads give them?"""
    sites = []
    for folder in ("apps", "std", "tools", "examples", "compiler"):
        for file in sorted((ROOT / folder).rglob("*.slop")):
            for part in re.split(r"(?m)^(?=(?:pub )?fn )", re.sub(r"//.*", "", file.read_text()))[1:]:
                name = re.match(r"(?:pub )?fn (\w+)", part)[1]
                if re.search(rf"\n *(?:let \w+ *= *)?{name}\(.*\)\n *(?:let \w+ *= *)?{name}\(.*\)\n", part):
                    sites.append(f"{file.relative_to(ROOT)} {name}")
    names = [f"{i * 2654435761 % 2 ** 32:08x}" for i in range(400000)]
    (work / "t.csv").write_text("id,name\n" + "".join(f"{i},{name}\n" for i, name in enumerate(names)))
    (work / "t.json").write_text(json.dumps([{"id": i, "name": name} for i, name in enumerate(names[:100000])]))
    shares, codes = {}, {}
    for app, name, command in (("scsv", "sort", ("frequency", "-s", "name", work / "t.csv")),
                               ("sjq", "sort_pairs", ("-c", "sort_by(.name)", work / "t.json"))):
        codes[app] = code = slop_code(f"apps/{app}.slop")
        _, call, user = recursive(code, name)
        timed = re.sub(rf"({re.escape(call)}.*)\);\n", r"({ PieceCost start = piece_now(); \1; piece_done(0, 0, start); }));\n", user)
        logged = swap(code, user, timed, '#include "runtime.h"\n', '#include "pieces.h"\n#include "runtime.h"\n')
        program = gcc(work, f"{app}-share", logged)
        shares[f"{app} {' '.join(map(str, command)).replace(f'{work}/', '')}"] = limits([program, *command], 1, work)["largest, %"]
    split = costs(work, "scsv", codes["scsv"], "sort", ("frequency", "-s", "name", work / "t.csv"), pair_headers(work), 12)
    return {"functions that call themselves twice in a row": sites, "share of the merge sort, %": shares,
            "scsv's sort in the prototype": split}


def gpu(work):
    """Bend's CUDA lane, which its paper leaves unmeasured. One run at a time, at most 30 seconds each."""
    require("bend", "source", "cuda")
    os.environ.update(environment())
    lock = LAB / "slots/gpu"
    lock.parent.mkdir(exist_ok=True)
    timed = ("      cube_run(H, true);\n", "      u64 gpu_from = io_tick();\n      cube_run(H, true);\n"
             '      fprintf(stderr, "gpu %llu\\n", (unsigned long long)(io_tick() - gpu_from));\n')
    cuda = ("-DBEND_CUDA=1", f"-I{path('cuda')}/include", f"-L{path('cuda')}/lib", "-lcuda", "-lnvrtc")
    texts = {name: ((path("source") / "bench/runtime" / name / "main.bend").read_text(), {"": ()}) for name in PUBLISHED}
    marked = swap((FOLDER / "skew.bend").read_text(), "      sum(U32.to_nat(n)", "      sum!(U32.to_nat(n)",
                  "      cut(U32.to_nat(n)", "      cut!(U32.to_nat(n)")
    texts["skew"] = (marked, {f", {SHAPES[part]}, {way}": (part, LEAVES, *how) for part in (8, 1, 15)
                              for way, how in WAYS.items() if how != (64, 0)})
    asked = ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"]
    rows = {"card": subprocess.run(asked, capture_output=True, text=True, check=True).stdout.strip()}
    for name, (text, runs) in texts.items():
        program = clang(work, name, swap(bend_code(work, name, text), *timed), *cuda)
        guard = ["flock", lock, "timeout", "30", program]
        subprocess.run([*guard, "+RTS", "--gpu-build"], check=True, capture_output=True)
        for shape, arguments in runs.items():
            card, whole, outs = [], [], set()
            for _ in range(5):
                start = perf_counter()
                ran = subprocess.run([*guard, "+RTS", "--gpu", "4GB", "-RTS", *map(str, arguments)],
                                     check=True, capture_output=True, text=True)
                whole.append(round(perf_counter() - start, 2))
                card.append(round(sum(int(line.split()[1]) for line in ran.stderr.splitlines() if line.startswith("gpu ")) / 1e6, 1))
                outs.add(ran.stdout.strip())
            out, = outs
            rows[name + shape] = {"output": out, "milliseconds on the card": sorted(card), "seconds for the whole program": sorted(whole)}
    return rows


QUICK = {part.__name__: part for part in (skew, pair, stops, split, order, search, failure, proofs, demand)}
PARTS = {**{name: lambda work, name=name: published(name, work) for name in (*PUBLISHED, *SHARING)}, **QUICK, "gpu": gpu}


def setup():
    """Name the computer and the tools behind the numbers."""
    model = next(line.split(":")[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    tools = {name: tell([name, "--version"]).splitlines()[0] for name in ("gcc", "clang")}
    return {"processor": model, "threads": os.cpu_count(), **tools, "bend": VERSION}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", choices=[[], *PARTS], metavar="PART", help=", ".join(PARTS))
    chosen, skipped, failed = parser.parse_args().parts, 0, False
    for name in chosen or QUICK:
        before = load()
        try:
            with tempfile.TemporaryDirectory(prefix="parallel-") as work:
                result = {"date": str(date.today()), "slop": slop_commit()[:8], **PARTS[name](Path(work)), "load": [before, load()]}
        except Missing as error:
            print(f"{name}: {error}", file=sys.stderr)
            skipped += 1
            continue
        print(json.dumps({name: result}, indent=1, ensure_ascii=False))
        # Parts can run side by side, and all of them share one file.
        with open(__file__) as mine:
            fcntl.flock(mine, fcntl.LOCK_EX)
            rows = saved("parallel") if (RESULTS / "parallel.json").exists() else {}
            rows[name] = result
            save("parallel", {"setup": setup(), **{part: rows[part] for part in PARTS if part in rows}})
        failed |= bool(result.get(UNLIKE))
    # Many parts need Bend. Without it, only a part that somebody asked for counts as a failure.
    return 1 if failed or skipped and chosen else 0


if __name__ == "__main__":
    sys.exit(main())
