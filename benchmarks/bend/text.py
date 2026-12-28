"""What does it cost to read text in Bend, and is there a way around its linked lists?

  programs    Five kernels from benchmarks/kernels in both languages, and other ways to write them.
  control     The merge of range_merge without any text. The program itself mostly reads and prints numbers.
  stdin       What happens with a lot of input, a socket or a closed standard input?
  law         Where one chunk of the input ends can't change the CSV sum. Both languages prove it.
  cliffs      Two small edits that change what Bend's CSV sum costs, but not its answers.
  assertions  What do the kernels gain by keeping assertion failures out of line?

A program in text/ reads the same input, prints the same answer and has the same
exit status as Slop's kernel.slop. The Python models in benchmarks/kernels check
all of them. "slop" is the suite's program and "own" our own Slop version of it.
Rust gives the scale. Bend's programs are written for speed, except the short ones.

A cost is the user instructions of the whole process minus those for an empty
input, so starting and loading don't count. Cycles are only a hint. Whole files,
types with functions and proofs are separate token counts. Never add them up.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
from functools import cache
import os
from pathlib import Path
from random import Random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from time import sleep

from benchmarks.encodings import counters
from benchmarks.instructions import CYCLES, INSTRUCTIONS, Unavailable, counter, total
from benchmarks.kernels.suite import HERE as KERNELS, cases, names, split
from benchmarks.kernels.tokens import without_imports
from benchmarks.parallel import MONITOR
from bootstrap.sources import compiler_path
from .toolchain import HERE, RESULTS, ROOT, VERSION, Missing, available, bend, require, run, save, saved, slop, slop_commit


FOLDER = HERE / "text"
JOBS = int(os.environ.get("BEND_JOBS", 3))
# Slop's launcher uses GCC here unless CC says otherwise. Bend always uses Clang.
COMPILERS = {"slop": "cc", "slop-clang": "clang", "own": "cc", "own-clang": "clang"}
# The five kernels, and what our own Slop versions do differently.
OWN = {
    "utf8_scan": "the built-in find_non_ascii skips ASCII",
    "csv_total": "64 KiB at a time, with a proof that chunks don't matter",
    "decimal_parse": "one pass",
    "byte_search": "the built-in find_bytes",
    "range_merge": "one pass over the text, a merge in place",
}
PROGRAMS = tuple(OWN)
# More Bend versions: the kernel, whether it is one of our shortest, and how it differs.
WAYS = {
    "utf8_short": ("utf8_scan", True, "one list for all of the input"),
    "csv_short": ("csv_total", True, "one list for all of the input"),
    "search_short": ("byte_search", True, "Slop's algorithm on a list with two readers"),
    "range_short": ("range_merge", True, "String.lines and String.split from Base"),
    "utf8_words": ("utf8_scan", False, "an array that C fills, four bytes in each number"),
    "csv_words": ("csv_total", False, "an array that C fills, four bytes in each number"),
    "csv_whole": ("csv_total", False, "one list for all of the input"),
    "csv_string": ("csv_total", False, "a String for each chunk"),
    "csv_array": ("csv_total", False, "an array filled from one list"),
}
# Edits of csv_total.bend. The first is in code that runs once per row, the second in code that runs once.
CLIFFS = {
    "add as a do block": ("""\
  match n:
    case None{}:
      None{}
    case Some{n}:
      plus(sum, n)
""", """\
  do Maybe<&2, U64>:
    m : U64 <- n
    plus(sum, m)
"""),
    "a second call of step": ("close(add(n, sum), n, Comma{}, 0, row)", "step(Take{Start{}, n, row, sum}, 0, 44)"),
}
RUNTIME = ["+RTS", "--threads", "1", "--gpu", "off", "-RTS"]
# The first line of these inputs is a setting.
HEADERS = ("csv_total", "byte_search")
LONG = 8 << 20
# Sorted ranges can't repeat, and this array holds 1 MiB.
SHORT = ("range_merge", "csv_array")
ROWS = 200000
MARKER = "\n# Program\n"
NO_HUGE_PAGES = 41  # PR_SET_THP_DISABLE in <linux/prctl.h>
LIBC = ctypes.CDLL(None)
# The models say nothing about these inputs or accept more than Slop does. Both languages still have to agree.
# One input is missing. The suite's csv_total accepts a carriage return after the column number, and ours don't.
ODD = {
    "csv_total": (b"", b"\n1\n", b"1 \na,5\n", b" 1\na,5\n", b"+1\na,5\n", b"x\na,5\n", b"4294967295\na\n"),
    "range_merge": (b"1 2 3", b"5 6\n4 9 7\n", b"7", b"1 x\n", b"-1 2\n", b"4294967296 1\n", b" 1\t2\r\n3 4"),
}
# A quoted field with a comma goes on past a border of Bend's chunks (8 KiB) and of Slop's (64 KiB). The column adds up to 7.
BORDER = '1\n"' + "x" * 70000 + ',",7\n'
# The scan of a chunk forgets at the end that it was inside quotes.
FORGETS = {
    "bend": ("    case Nil{} s:\n", "    case Nil{} Skip{Quoted{}, left, row, sum}:\n      Skip{Plain{}, left, row, sum}\n    case Nil{} s:\n"),
    "slop": ("  Scan(mode,field,row,n,sum)\n", "  Scan(if mode==4 || mode==5 then 1 else mode,field,row,n,sum)\n"),
}
ASSERTION = "static inline void slop_require_bytes(bool condition, Bytes message) {\n"
ANSWERS = {}
WORK = TRIES = None  # A temporary folder with copies of all programs, and the number of random inputs for each.
count = counters()["o200k_base"]


def edit(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"{old!r} isn't there exactly once, so an edit doesn't fit any more")
    return text.replace(old, new)


# Building, checking and counting

def alone(name):
    """Return a Bend version as one file, with the kernel that it imports."""
    own = (FOLDER / f"{name}.bend").read_text()
    imported = re.search(r"^import \./\w+\.bend as (\w+)$", own, re.M)
    if not imported:
        return own
    kernel = (FOLDER / f"{WAYS[name][0]}.bend").read_text().split(MARKER)[0]
    return kernel + MARKER + own.split(MARKER)[1].replace(f"{imported[1]}.", "")


@cache
def build(side, name, compiler=None):
    """Build a program and return its command."""
    made = WORK / f"{name}-{side}"
    if side == "bend":
        done, command = bend(WORK / f"{name}.bend", "-o", made, timeout=300), [made, *RUNTIME]
    elif side == "rust":
        done, command = run(["rustc", "--edition=2024", "-O", KERNELS / name / "kernel.rs", "-o", made], timeout=300), [made]
    else:
        env = {**os.environ, "CC": compiler or COMPILERS[side], "PYTHONDONTWRITEBYTECODE": "1"}
        source = WORK / f"{name}.slop" if side.startswith("own") else KERNELS / name / "kernel.slop"
        done, command = run([ROOT / "slop", "build", "--no-verify", source, "-o", made], cwd=ROOT, env=env, timeout=300), [made]
    if done.status:
        raise RuntimeError(f"{made.name} doesn't build\n{done.output}")
    return command


def builds(items):
    with ThreadPoolExecutor(JOBS) as pool:
        return dict(zip(items, pool.map(lambda item: build(*item), items)))


def answer(command, data):
    done = subprocess.run(command, input=data, capture_output=True, timeout=60)
    return done.stdout, done.returncode, done.stderr


def check(command, name):
    """Compare a program with the Python model on the fixed cases, random ones and a long input with a mistake."""
    spec, rng = cases(name), Random(f"text {name}")
    inputs = [*spec.CASES.values(), *(spec.random_case(rng) for _ in range(TRIES))]
    inputs += [spec.workload(Random(f"{name} workload")), spec.failing_workload(Random(f"{name} failing_workload"))]
    for data in inputs:
        got, (text, status) = answer(command, data), spec.model(data)
        if got != (text.encode(), status, b""):
            raise ValueError(f"{command[0].name} is wrong about {data[:80]!r}: {got} instead of {text[:200]!r} and {status}")
    return len(inputs)


def agree(commands):
    """Both languages must print the same and stop with the same status. The wording on stderr can differ."""
    for (side, name), command in commands.items():
        for data in ODD.get(name, ()):
            got, wanted = (answer(one, data)[:2] for one in (command, commands["slop", name]))
            if side != "rust" and got != wanted:
                raise ValueError(f"{command[0].name} answers {got} instead of {wanted} to {data[:80]!r}")


def cost(command, file=None):
    """Return the user instructions and cycles of one run."""
    for _ in range(60):
        fds = [counter(INSTRUCTIONS), counter(CYCLES)]
        try:
            with open(file or WORK / "empty.input", "rb") as data:
                subprocess.run(command, stdin=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            return [total(fd) for fd in fds]
        except Unavailable:  # Another tool had the counters for a moment.
            sleep(0.5)
        finally:
            for fd in fds:
                os.close(fd)
    raise Unavailable("the counters stayed busy")


def least(command, file=None):
    """Instructions barely change between runs, cycles do."""
    return list(map(min, zip(*(cost(command, file) for _ in range(3)))))


def small_pages():
    # A huge page counts as 2 MB at the first touch, and whether one is free depends on the moment.
    LIBC.prctl(NO_HUGE_PAGES, 1, 0, 0, 0)


def peak(command, file):
    """Return what a run prints and the most memory that it holds at once, in KiB."""
    with open(file, "rb") as data:
        done = subprocess.run([WORK / "monitor", *command], stdin=data, capture_output=True, preexec_fn=small_pages, timeout=60)
    if done.returncode:
        raise RuntimeError(f"{command[0].name} failed")
    return done.stdout, int(done.stderr.split()[-1])


def study(command, name):
    """Measure a program on the standard workload, and its memory also on 8 MiB."""
    file, this = WORK / f"{name}.input", command[0].name.partition("-")[0]
    size, start, busy = file.stat().st_size, least(command), least(command, file)
    printed, most = peak(command, file)
    row = {"instructions": round((busy[0] - start[0]) / size, 2), "cycles": round((busy[1] - start[1]) / size, 1),
           "start": start[0], "peak_kib": most}
    if this == "byte_sum" and int(printed) != sum(file.read_bytes()) % 2**32:
        raise ValueError(f"{command[0].name} is wrong")
    if name not in SHORT and this not in SHORT:
        printed, row["peak_kib_8_mib"] = peak(command, WORK / f"{name}.long")
        if ANSWERS.setdefault("byte_sum" if this == "byte_sum" else name, printed) != printed:
            raise ValueError(f"{command[0].name} and another version disagree about the long input")
    return row


def tokens(text, mark="#"):
    """Count a whole program, then only its types and functions. The second part has no imports and no input or output."""
    if mark == "#":
        kernel = re.sub(r"^import .*\n+", "", text.split(MARKER)[0], flags=re.M).lstrip("\n") + "\n"
    else:
        kernel = without_imports(split(text)[0], "slop")
    return {"whole": count(text), "kernel": count(kernel)}


def without_proof(text):
    """Drop the contracts of csv_total.slop, the functions that only contracts call and the list of states that they share."""
    lines, inside = [], None
    for line in re.sub(r"(?m)^(//.*\n)*fn (at|link|chunks)\((.+\n)+\n", "", text).splitlines(True):
        depth = len(line) - len(line.lstrip())
        if re.match(r" +(requires|ensures|invariant) ", line):
            inside = depth
        elif inside is None or depth < inside or line.strip() == "{":
            inside = None
            lines.append(line)
    text = "".join(lines)
    for old, new in ((",in run:[u64]", ""), ("  let run=Vec[u64]()\n", ""), (",column,s,run)", ",column,s)")):
        text = edit(text, old, new)
    return text


# Parts

def programs():
    items = [(side, name) for name in PROGRAMS for side in COMPILERS]
    items += [("rust", name) for name in PROGRAMS] if shutil.which("rustc") else []
    items += [("bend", name) for name in (*PROGRAMS, *WAYS)]
    made, looks = builds(items), builds([(side, "byte_sum") for side in ("own", "own-clang", "bend")])
    kernel = {name: name for name in PROGRAMS} | {name: way[0] for name, way in WAYS.items()}
    with ThreadPoolExecutor(JOBS) as pool:
        checks = dict(zip(made, pool.map(lambda item: check(made[item], kernel[item[1]]), made)))
    agree(made)
    # One at a time, so that the counts don't have to share the processor's counters.
    rows = {item: study(command, kernel[item[1]]) for item, command in made.items()}
    data = {name: {"bytes": (WORK / f"{name}.input").stat().st_size, "checks": checks["bend", name] + len(ODD.get(name, ())),
                   **{side: rows[side, other] for side, other in rows if other == name}} for name in PROGRAMS}
    for name, row in data.items():
        row["slop"] |= tokens((KERNELS / name / "kernel.slop").read_text(), "//")
        row["bend"] |= tokens((FOLDER / f"{name}.bend").read_text())
        text = (FOLDER / f"{name}.slop").read_text()
        row["own"] |= {"what": OWN[name], **tokens(without_proof(text) if name == "csv_total" else text, "//")}
    ways = {name: {"kernel_of": base, "what": what, "checks": checks["bend", name], **rows["bend", name],
                   **(tokens(alone(name)) if brief else {"own_file": count((FOLDER / f"{name}.bend").read_text())})}
            for name, (base, brief, what) in WAYS.items()}
    # We have no shorter version of decimal_parse.
    sets = {**{side: [row[side] for row in data.values()] for side in ("slop", "own", "bend")},
            "bend, shortest": [data["decimal_parse"]["bend"], *(ways[name] for name in WAYS if WAYS[name][1])]}
    return {"programs": data, "ways": ways, "byte_sum": {side: study(command, "csv_total") for (side, _), command in looks.items()},
            "tokens": {kind: {name: sum(row[kind] for row in some) for name, some in sets.items()} for kind in ("whole", "kernel")},
            "stdin effect": {file.name: count(file.read_text()) for file in sorted(FOLDER.glob("stdin.*"))}}


def control():
    """Merge ranges that the program computes. Making them and adding them up is the same work in every version."""
    items = {"slop": ("own", "ranges"), "slop-clang": ("own-clang", "ranges"), "bend, list": ("bend", "ranges"),
             "bend, flat array": ("bend", "ranges_flat")}
    made, rows = builds(list(items.values())), []
    for i in range(ROWS):
        mixed = i * 2654435761 % 2**32
        lo = i * 50 + (mixed >> 16) % 50
        rows.append((lo, lo + (mixed >> 8) % 80))
    merged = cases("range_merge").model("".join(f"{lo} {hi}\n" for lo, hi in rows).encode())[0].splitlines()
    answers = [sum(int(lo) + 3 * int(hi) for lo, hi in some) % 2**32 for some in (map(str.split, merged), rows)]
    data = {"rows": ROWS, "merged": len(merged)}
    for name, item in items.items():
        each = []
        for more, right in zip(([], ["without"]), answers):
            few, many = ([made[item][0], str(n), *more, *made[item][1:]] for n in (1, ROWS))
            if int(answer(many, b"")[0]) != right:
                raise ValueError(f"{name} is wrong")
            each.append((least(many)[0] - least(few)[0]) / (ROWS - 1))
        data[name] = {"all": round(each[0], 1), "without the merge": round(each[1], 1), "merge": round(each[0] - each[1], 1)}
    return {"control": data}


def through_socket(command, data):
    ours, theirs = socket.socketpair()
    with ours, theirs:
        ours.sendall(data)
        ours.shutdown(socket.SHUT_WR)
        done = subprocess.run(command, stdin=theirs, capture_output=True, timeout=60)
    return done.stdout, done.returncode, done.stderr


def closed(command):
    try:
        done = subprocess.run(["sh", "-c", 'exec "$@" <&-', "sh", *command], capture_output=True, timeout=5)
    except subprocess.TimeoutExpired:
        return b"", None, b"still running after 5 seconds"
    return done.stdout, done.returncode, done.stderr


def stdin():
    """Give the CSV programs 17 MB, a socket and a closed standard input. The suite's reads everything at once, the others read chunks."""
    raised = WORK / "cc-with-limit"
    raised.write_text('#!/bin/sh\nexec cc -DSLOP_STDIN_LIMIT=1073741824u "$@"\n')
    raised.chmod(0o755)
    data, small = (WORK / "csv_total.input").read_bytes(), b"1\na,5\nb,6\n"
    long = longer("csv_total", data, (16 << 20) + 1)
    right = b"%d\n" % (int(cases("csv_total").model(data)[0]) * ((len(long) - 2) // (len(data) - 2)))
    statuses = {("slop", "csv_total"): (2, 0, 2), ("slop-raised", "csv_total", raised): (0, 0, 2), ("own", "csv_total"): (0, 0, 2),
                ("bend", "csv_total"): (0, 6, None), ("bend", "csv_words"): (0, 0, 2)}
    rows = {}
    for item, wanted in statuses.items():
        command = build(*item)
        got = answer(command, long), through_socket(command, small), closed(command)
        wrong = [out for (out, status, _), text in zip(got, (right, b"11\n")) if status == 0 and out != text]
        if wrong or tuple(status for _, status, _ in got) != wanted:
            raise ValueError(f"{command[0].name} answers {got}")
        rows[command[0].name] = {what: f"status {status}, {(out + err).decode().strip()}"
                                 for what, (out, status, err) in zip(("17 MB", "socket", "closed"), got)}
    flagged = run([ROOT / "slop", "build", "--no-verify", FOLDER / "byte_sum.slop", "-o", WORK / "flagged"], cwd=ROOT,
                  env={**os.environ, "CC": "cc -DSLOP_STDIN_LIMIT=1073741824u"})
    # `bend FILE` runs a program without building it, but there Base's String.split runs out of stack.
    lines, runs = (WORK / "range_merge.input").read_text().splitlines(True), {}
    for size, status in ((1000, 0), (10000, 1)):
        text = "".join(lines[:size])
        ran = bend(WORK / "range_short.bend", stdin=text)
        runs[f"{len(text)} bytes"] = f"status {ran.status}, {ran.output.splitlines()[-1]}"
        if ran.status != status:
            raise ValueError(f"bend range_short.bend answers {runs}")
    return {"stdin": {"bytes": len(long), **rows, "slop build with a flag in CC": f"status {flagged.status}", "bend range_short.bend": runs}}


def law():
    """Prove it, then let both scans forget at the end of a chunk that they were inside quotes."""
    wrong = WORK / "wrong"
    wrong.mkdir()
    for name in ("LAWS.bend", "PROOF.bend"):
        shutil.copy(FOLDER / name, wrong)
    source, own = (FOLDER / "csv_total.bend").read_text(), (FOLDER / "csv_total.slop").read_text()
    (wrong / "csv_total.bend").write_text(edit(source, *FORGETS["bend"]))
    for folder, text in ((WORK, own), (wrong, edit(own, *FORGETS["slop"]))):
        # The program around the scan has no contracts, so leave it out.
        (folder / "chunks.slop").write_text(split(text)[0] + "fn main()->usize ensures out==0 = 0\n")
    (WORK / "csv_forgets.slop").write_text(edit(own, *FORGETS["slop"]))
    (WORK / "csv_bare.slop").write_text(without_proof(own))
    lean = available("kernel")
    wanted = {
        "bend": (bend(*["--verdict"][:lean], WORK / "PROOF.bend"), 0, "ALL PROOFS CHECK"),
        "slop": (slop("check", WORK / "chunks.slop"), 0, "verified source"),
        "slop --no-z3": (slop("check", "--no-z3", WORK / "chunks.slop", timeout=180), 0, "Generated and replayed"),
        "slop without its proof": (slop("check", "--no-verify", WORK / "csv_bare.slop"), 0, "verification disabled"),
        "forgetful bend": (bend(wrong / "PROOF.bend"), 1, "SOME PROOFS FAIL"),
        "forgetful slop": (slop("check", wrong / "chunks.slop"), 1, "can violate the postcondition"),
        "bend prints": (bend(WORK / "csv_total.bend", stdin=BORDER), 0, "7\n"),
        "forgetful bend prints": (bend(wrong / "csv_total.bend", stdin=BORDER), 1, "bad number at row 0\n"),
        "forgetful slop prints": (run(build("own", "csv_forgets"), stdin=BORDER), 1, "bad number at row 0\n"),
    }
    for name, (ran, status, text) in wanted.items():
        if ran.status != status or text not in ran.output:
            raise ValueError(f"{name}: status {ran.status}, {ran.output}")
    says = {name: next(line for line in ran.output.replace(f"{WORK}/", "").splitlines() if text.strip() in line)
            for name, (ran, _, text) in wanted.items()}
    laws, proof = ((FOLDER / f"{name}.bend").read_text() for name in ("LAWS", "PROOF"))
    return {"law": {"checked by the kernel proved in Lean": lean, **says, "tokens": {
        "LAWS.bend": count(laws), "PROOF.bend": count(proof), "csv_total.slop": count(own), "without its proof": count(without_proof(own))}}}


def cliffs():
    source, items = (FOLDER / "csv_total.bend").read_text(), {"no edit": ("bend", "csv_total")}
    for i, (name, change) in enumerate(CLIFFS.items()):
        (WORK / f"csv_edit{i}.bend").write_text(edit(source, *change))
        items[name] = "bend", f"csv_edit{i}"
    made = builds(list(items.values()))
    return {"cliffs": {name: {"checks": check(made[item], "csv_total"), "instructions": study(made[item], "csv_total")["instructions"]}
                       for name, item in items.items()}}


def assertions():
    """Compare today's cold failure path with the old inline version on the same kernels."""
    files = {name: KERNELS / name / "kernel.slop" for name in names()}
    files |= {f"{file.stem}, before parse_nums": file for file in sorted((KERNELS / "before").glob("*.slop"))}
    kinds = ("inline", "cold")
    for kind in kinds:
        (WORK / kind).mkdir()
        for header in (ROOT / "bootstrap").glob("*.h"):
            shutil.copy(header, WORK / kind)
    header = WORK / "inline/byte_search.h"
    cold = ("#if defined(__GNUC__) || defined(__clang__)\n__attribute__((cold, noinline))\n#endif\n"
            "static _Noreturn void slop_fail_bytes(Bytes message) {\n")
    source = edit(header.read_text(), ASSERTION + "    if (!condition) slop_fail_bytes(message);\n}\n\n", "")
    source = edit(source, cold, ASSERTION)
    header.write_text(edit(source, '    slop_fail_check("assertion failed");\n#else\n',
                           '    require(condition, "assertion failed");\n#else\n    if (condition) return;\n'))

    def compiled(name):
        code = subprocess.run([compiler_path(), "--no-verify", "--file", files[name]], check=True, capture_output=True).stdout
        for kind in kinds:
            subprocess.run(["cc", "-std=c11", "-O2", "-ftree-vectorize", "-pthread", "-I", WORK / kind, "-x", "c", "-", "-lm",
                            "-o", WORK / f"{name}-{kind}"], input=code, check=True)

    with ThreadPoolExecutor(JOBS) as pool:
        list(pool.map(compiled, files))
    instructions, cycles = {}, {}
    for name in files:
        kernel, file = name.partition(",")[0], WORK / f"{name}.input"
        spec = cases(kernel)
        file.write_bytes(spec.workload(Random(f"{kernel} workload")))
        text, status = spec.model(file.read_bytes())
        for kind in kinds:
            if answer([WORK / f"{name}-{kind}"], file.read_bytes()) != (text.encode(), status, b""):
                raise ValueError(f"{name} is wrong with {kind} assertions")
        measured = {kind: least([WORK / f"{name}-{kind}"], file) for kind in kinds}
        instructions[name] = {kind: round(counts[0] / 1e6, 2) for kind, counts in measured.items()}
        cycles[name] = {kind: round(counts[1] / 1e6, 2) for kind, counts in measured.items()}
    return {"assertions": {"unit": "million instructions of the whole process", **instructions},
            "assertion cycles": {"unit": "million cycles of the whole process", **cycles}}


PARTS = {"programs": programs, "control": control, "stdin": stdin, "law": law, "cliffs": cliffs, "assertions": assertions}


# The study

def longer(name, data, size):
    """Repeat the text of an input until it has at least this size."""
    first = data.index(b"\n") + 1 if name in HEADERS else 0
    return data[:first] + data[first:] * -(-size // len(data[first:]))


def prepare():
    """Put the programs and their inputs into one folder."""
    for source in FOLDER.iterdir():
        shutil.copy(source, WORK)
    # Its tokens get counted, so build the text that counts.
    (WORK / "range_short.bend").write_text(alone("range_short"))
    subprocess.run(["cc", "-std=c11", "-O2", "-x", "c", "-", "-o", WORK / "monitor"], input=MONITOR, check=True)
    (WORK / "empty.input").write_bytes(b"")
    for name in PROGRAMS:
        data = cases(name).workload(Random(f"{name} workload"))
        (WORK / f"{name}.input").write_bytes(data)
        (WORK / f"{name}.long").write_bytes(longer(name, data, LONG) if name not in SHORT else b"")


def versions():
    tools = {tool: run([tool, "--version"]).output.splitlines()[0] for tool in ("cc", "clang", "rustc") if shutil.which(tool)}
    processor = re.search(r"model name\s*: (.+)", Path("/proc/cpuinfo").read_text())
    return {"bend": VERSION, "slop": slop_commit(), **tools, "processor": processor[1] if processor else "unknown"}


def show(data):
    if "programs" in data:
        print(f"{'':15}{'':12}{'instr/byte':>10}{'cycles':>8}{'peak KiB':>10}{'8 MiB':>8}{'whole':>8}{'kernel':>8}")
        rows = [(name, side, row[side]) for name, row in data["programs"].items() for side in (*COMPILERS, "rust", "bend") if side in row]
        rows += [("byte_sum", side, row) for side, row in data["byte_sum"].items()] + [(name, "bend", row) for name, row in data["ways"].items()]
        for name, side, row in rows:
            print(f"{name:15}{side:12}{row['instructions']:10.2f}{row['cycles']:8.1f}{row['peak_kib']:10}{row.get('peak_kib_8_mib', '-'):>8}"
                  f"{row.get('whole', ''):>8}{row.get('kernel', ''):>8}")
    for part in ("tokens", "stdin effect", "control", "stdin", "law", "cliffs", "assertions", "assertion cycles"):
        for name, row in data.get(part, {}).items():
            print(f"{part}, {name}: {row}")


def main():
    global WORK, TRIES
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", metavar="PART", help=f"any of {', '.join(PARTS)}. The default is all but the last")
    parser.add_argument("--tries", type=int, default=100, help="random inputs for each program")
    options = parser.parse_args()
    if unknown := set(options.parts) - set(PARTS):
        parser.error(f"there is no part {unknown.pop()}")
    TRIES, data = options.tries, {}
    try:
        require("bend")
        os.close(counter(INSTRUCTIONS))
        with tempfile.TemporaryDirectory(prefix="text-") as folder:
            WORK = Path(folder)
            prepare()
            for name in dict.fromkeys(options.parts) or list(PARTS)[:-1]:
                data |= PARTS[name]()
    except (Missing, Unavailable) as error:
        sys.exit(str(error))
    # A part that didn't run keeps its last results.
    old = saved("text") if (RESULTS / "text.json").exists() else {}
    save("text", {**old, "versions": versions(), **data})
    show(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
