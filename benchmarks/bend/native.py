"""Compare native code from Bend, from C and from Slop on one thread.

Bend's repository has 17 benchmarks. Its authors also translated each program to
C, function by function. We build both sides the way they do, with Clang at -O3.
Six of the programs are here in Slop too. Four of these are also here in a second
Bend version, because the authors' version is slow on purpose, keeps more state
than x86-64 has registers for or stops Clang from using vector code. All versions
have to print the same number. At the published size it has to be the number that
Bend's authors give.

`slop build` proves that no sum, index or division in Slop's programs goes wrong
and then drops the overflow checks. The proofs say nothing about the answer. With
--no-verify it proves nothing and keeps every check.

Instruction counts hardly change on a busy computer. Cycles do. So all programs
stay on the cores that share one cache, run several times in turns and keep their
smallest count. Take the cycles as a hint.

  python3 -m benchmarks.bend.native              small sizes, about a minute
  python3 -m benchmarks.bend.native --builds     small sizes, also with other compilers, unsafe Bend and -march=native
  python3 -m benchmarks.bend.native --causes     take away one suspected cost at a time
  python3 -m benchmarks.bend.native --published  the published sizes, up to two minutes for one benchmark
  python3 -m benchmarks.bend.native --full       all of these
"""

import argparse
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import fcntl
import json
from math import exp, log
from operator import truediv
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from ..instructions import Unavailable, counter, measure, total
from .toolchain import HERE, RESULTS, ROOT, Missing, bend, environment, path, require, run, save, slop_commit


# The size as written in the Bend program and in its C twin, then the published
# size and a small one. Sizes are exponents, except for the rounds of histogram
# and the chain length of tree-matmul.
SIZES = {
    "bfs": ("size() -> Nat:\n  {}n", "DEPTH {}\n", 19, 14),
    "editdist": ("size.big() -> Nat:\n  {}n", "DEPTH {}\n", 15, 11),
    "gameoflife": ("size() -> Nat:\n  {}n", "size = {}u;", 18, 12),
    "hashmap": ("tables() -> Nat:\n  {}n", "TABLES {}\n", 11, 7),
    "histogram": ("rounds() -> Nat:\n  {}n", "R {}u\n", 128, 8),
    "kmeans": ("size() -> Nat:\n  {}n", "return {};", 19, 13),
    "lexer": ("size.big() -> Nat:\n  {}n", "DEPTH {}\n", 23, 19),
    "mandelbrot": ("U32.show(rend!({}n", 'n", rend({},', 18, 13),
    "merkle": ("!({}n", "SIZE {}\n", 22, 17),
    "nbody": ("sy() -> Nat:\n  {}n", "SY {}\n", 17, 11),
    "queens": ("run!({}n", "DEPTH {}u\n", 17, 10),
    "raytrace": ("rows() -> Nat:\n  {}n", "ROWS {}u\n", 12, 7),
    "symreg": ("size() -> Nat:\n  {}n", "SIZE {}u\n", 18, 13),
    "terrain": ("size() -> Nat:\n  {}n", "size = {}u;", 16, 12),
    "tree-bitonic": ("bsort!({}n", "SIZE {}\n", 23, 17),
    "tree-matmul": ("nchain() -> U32:\n  {}\n", "nchain = {}u;", 384, 12),
    "tree-radix": ("gen!({}n", "DEPTH {}\n", 22, 18),
}
PORTS = HERE / "native"
PORTED = [name for name in SIZES if (PORTS / f"{name}.slop").exists()]
ONE_THREAD = ["+RTS", "--threads", "1", "--gpu", "off", "-RTS"]
# The headers of nbody and raytrace ask for this, and Bend's own C has a pragma that says the same.
TWIN = ["-ffp-contract=off"]
# The flags of `slop build`.
BUILD_FLAGS = ["-std=c11", "-O2", "-ftree-vectorize", "-pthread", "-I", ROOT / "bootstrap"]
BRANCH_MISSES = 5  # From <linux/perf_event.h>.
Built = namedtuple("Built", "command bytes instructions")

# A program that Python starts inherits Python's peak memory. This starts it from a small process instead.
# Linux may back a few used bytes with a huge page of 2 MiB. SMALL_PAGES=1 turns that off for the program.
LAUNCHER = """#define _GNU_SOURCE
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/wait.h>
int main(int count, char **command) {
    pid_t child;
    int status;
    struct rusage used;
    if (getenv("SMALL_PAGES") && prctl(PR_SET_THP_DISABLE, 1, 0, 0, 0)) return 99;
    if (count < 2 || posix_spawn(&child, command[1], 0, 0, command + 1, environ)) return 99;
    if (wait4(child, &status, 0, &used) < 0) return 99;
    fprintf(stderr, "\\n%ld", used.ru_maxrss);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 98;
}
"""
# `slop build` removes the C that it compiles. This keeps a copy.
KEEPER = """#!/bin/sh
for file; do case $file in *.c) cp "$file" "$KEEP" ;; esac; done
exec cc "$@"
"""


def share_a_cache():
    """Stay on the cores that share the largest cache, and return them with its size.

    Some computers have groups of cores with different caches. A program that
    waits for memory then depends on where it lands. `taskset` picks another group.
    """
    def cache(cpu):
        place = Path(f"/sys/devices/system/cpu/cpu{cpu}/cache/index3")
        if not place.exists():
            return 0, ""
        return int((place / "size").read_text().strip("K\n")), (place / "shared_cpu_list").read_text().strip()

    allowed = os.sched_getaffinity(0)
    best = max(map(cache, allowed))
    os.sched_setaffinity(0, [cpu for cpu in allowed if cache(cpu) == best])
    return {"cores": best[1], "shared cache in MiB": best[0] // 1024}


def computer():
    """Return what the numbers depend on."""
    def first(*command):
        return run(command).output.partition("\n")[0]

    model = re.search(r"model name\s*: (.*)", Path("/proc/cpuinfo").read_text())
    return {"processor": model[1] if model else platform.machine(),
            "system": f"{platform.system()} {'.'.join(platform.release().split('.')[:2])}",
            "clang": first("clang", "--version"), "gcc": first("gcc", "--version"), "bend": bend("version").output.strip(),
            "slop": slop_commit()[:8],
            "date": date.today().isoformat(), "load": round(os.getloadavg()[0])}


def replaced(text, *pairs):
    for old, new in zip(pairs[::2], pairs[1::2]):
        if old not in text:
            raise ValueError(f"nothing matches {old!r}")
        text = text.replace(old, new)
    return text


def without_fuel(text):
    """Drop the fuel from the loops of a Bend program. A question mark after the name turns the termination check off."""
    for name in re.findall(r"^def (\w+)\(\+?fuel: Nat, ", text, flags=re.M):
        text = re.sub(rf"\b{name}\((?:\w+|\w+\(\)), ", f"{name}(", text)
        text, found = re.subn(rf"^def {name}\(\+?fuel: Nat, (.*\n  match )fuel (.*\n    case )1n\+f ((?:.*\n)+?    case )_ ",
                              rf"def {name}?(\1\2\3", text, flags=re.M)
        if found != 1:
            raise ValueError(f"{name} does not count its fuel as expected")
    return text


def unchecked(text):
    """Let the reads of a Bend program trust their index. Bend writes x[i] for Array.get(U32, x, i)."""
    text = re.sub(r"\b([a-z]\w*)\[([^\[\]\n]+)\](?! <-)", r"Array.get(U32, \1, \2)", text)
    return text.replace("Array.get(", "Array.get_unchecked(")


def sources(name, small):
    """Return the text of each version of a benchmark. Ours say `= count` in Slop and `n` after an exponent in Bend."""
    pattern, twin, published, size = SIZES[name]
    size = size if small else published
    folder = path("source") / "bench/runtime" / name
    texts = {"c.c": replaced((folder / "main.c").read_text(), twin.format(published), twin.format(size)),
             "bend.bend": replaced((folder / "main.bend").read_text(), pattern.format(published), pattern.format(size))}
    if (PORTS / f"{name}.bend").exists():
        ours = " -> Nat:\n  {}n\n"
        texts["bend-ours.bend"] = replaced((PORTS / f"{name}.bend").read_text(), ours.format(published), ours.format(size))
        texts["bend-unsafe.bend"] = unchecked(without_fuel(texts["bend-ours.bend"]))
    elif name == "editdist":
        texts["bend-unsafe.bend"] = unchecked(texts["bend.bend"])
    if name in PORTED:
        old, new = (f"={n if name == 'histogram' else 1 << n}\n" for n in (published, size))
        texts["slop.slop"] = replaced((PORTS / f"{name}.slop").read_text(), old, new)
    return texts


def answer(name):
    """Return the number to print at the published size, and the seconds of Bend and C on an Apple M4 Max."""
    def row(file):
        for line in (path("source") / "bench/runtime/_pin_" / file).read_text().splitlines():
            cells = [cell.strip() for cell in line.split("|")]
            if name in cells:
                return cells
    fast = row("apple_m4_max.txt")
    return row("apple_m4.txt")[-2], [float(fast[at].split("s")[0]) for at in (2, 5)] if fast else None


def clang(source, program, *flags):
    return ["clang", "-std=c11", "-O3", *flags, source, "-o", program, "-lpthread", "-lm"]


def gcc(*arguments):
    return ["gcc", *clang(*arguments)[1:]]


def bend_to_c(source, out):
    # Without a CUDA folder, Bend builds only for the processor. Its own check compiles the emitted C the same way.
    settings = [f"{key}={value}" for key, value in environment(CUDA_HOME="", CUDA_PATH="").items()]
    return ["env", "-i", *settings, path("bend"), source, "-o", out]


def with_slop(source, program, *flags):
    keep = [f"KEEP={program}.c", f"CC={source.parents[1] / 'keeper'}"]
    return ["env", *keep, ROOT / "slop", "build", *flags, source, "-o", program]


def with_cc(source, program, *flags):
    return ["cc", *BUILD_FLAGS, *flags, source, "-o", program, "-lm"]


def runtime(folder=ROOT / "bootstrap"):
    return ["-pthread", "-I", folder]


def build(*steps, arguments=()):
    """Run these steps. The last one writes a program. Return how to start it, its size and what the steps cost."""
    instructions = 0
    for step in steps:
        ran, used, *_ = measure([str(part) for part in step])
        if ran.returncode:
            raise RuntimeError(f"{' '.join(map(str, step))}\n{(ran.stdout + ran.stderr).decode()[:2000]}")
        instructions += used
    program = Path(step[step.index("-o") + 1])
    return Built([str(program), *arguments], program.stat().st_size, instructions)


def prepare(name, small, folder, others=True, march=False):
    """Build every version of one benchmark. `others` adds more compilers and unsafe Bend, `march` this computer's own processor."""
    folder.mkdir()
    texts = sources(name, small)
    for file, text in texts.items():
        (folder / file).write_text(text)
    twin = folder / "c.c"
    built = {"c": build(clang(twin, folder / "c", *TWIN))}
    for label in ("bend", "bend-ours", *["bend-unsafe"] * others):
        if f"{label}.bend" in texts:
            c = folder / f"{label}.c"
            built[label] = build(bend_to_c(folder / f"{label}.bend", c), clang(c, folder / label), arguments=ONE_THREAD)
    if name in PORTED:
        for label, flags in (("slop-build", ["--no-verify"]), ("slop-proved", [])):
            built[label] = build(with_slop(folder / "slop.slop", folder / label, *flags))
            if others:
                built[f"{label}-clang"] = build(clang(folder / f"{label}.c", folder / f"{label}-clang", *runtime()))
    if others:
        built["c-gcc"] = build(gcc(twin, folder / "c-gcc", *TWIN))
        built["bend-gcc"] = build(gcc(folder / "bend.c", folder / "bend-gcc"), arguments=ONE_THREAD)
    if march:
        native = "-march=native"
        built["c-native"] = build(clang(twin, folder / "c-native", *TWIN, native))
        built["bend-native"] = build(clang(folder / "bend.c", folder / "bend-native", native), arguments=ONE_THREAD)
        if name in PORTED:
            built["slop-proved-native"] = build(with_cc(folder / "slop-proved.c", folder / "slop-proved-native", native))
    return built


def count(launcher, built, runs):
    """Run the programs in turns. Return the least that each one needed and the number they all printed."""
    rows, answers = {}, {}
    for _ in range(runs):
        for label, program in built.items():
            misses = counter(BRANCH_MISSES)
            try:
                ran, instructions, cycles, _ = measure([str(launcher), *program.command])
                now = {"instructions": instructions, "cycles": cycles, "branch_misses": total(misses),
                       "peak_kib": int(ran.stderr.split()[-1])}
            finally:
                os.close(misses)
            answers.setdefault((ran.returncode, ran.stdout), []).append(label)
            rows[label] = {key: min(value, rows.get(label, now)[key]) for key, value in now.items()}
    if len(answers) != 1 or next(iter(answers))[0]:
        raise AssertionError(f"the programs disagree: {answers}")
    return rows, next(iter(answers))[1].decode().strip()


def small_pages(launcher, program):
    """Return a program's peak memory in KiB without huge pages."""
    ran = subprocess.run([launcher, *program.command], env={**os.environ, "SMALL_PAGES": "1"}, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    return int(ran.stderr.split()[-1])


# The statements in Slop's C that do one kind of check at run time, by file.
RECURSION = {"recursion.h": [r"require\(slop_stack_depth < SLOP_RECURSION_LIMIT && slop_stack_space\(\), message\);",
                             r"\+\+slop_stack_depth;", r"--slop_stack_depth;"]}
CHECKS = {
    "index": {"vector.h": [r'require\(index < len, "vector index out of range"\);'],
              "runtime.h": [r'require\(i < s\.len, "index out of range"\);']},
    "overflow": {"integers.h": [r"require\(slop_int_##name##_can_##kind\(a, b\), message\);"],
                 "runtime.h": [r'require\(a <= SIZE_MAX - b, "addition overflow"\);', r'require\(a >= b, "subtraction underflow"\);',
                               r'require\(!b \|\| a <= SIZE_MAX / b, "multiplication overflow"\);']},
    "conversion": {"integers.h": [r'require\(n .*<= hi, "integer conversion out of range"\);']},
    "loop": {"slop.c": [r"^size_t before = .*;$", r'^require\(.* < before, "loop measure did not decrease"\);$']},
    "recursion": RECURSION,
    "of any kind": {"runtime.h": [r"if \(!ok\) slop_fail_check\(reason\);"], **RECURSION},
}


def edited_runtime(folder, program, edits):
    """Copy Slop's runtime and a program in C. Replace these patterns in them, by file."""
    folder.mkdir()
    for file in (ROOT / "bootstrap").glob("*.h"):
        shutil.copy(file, folder)
    shutil.copy(program, folder / "slop.c")
    for file, pairs in edits.items():
        text = (folder / file).read_text()
        for old, new in pairs:
            text, found = re.subn(old, new, text, flags=re.M)
            # A program may have no loop to check. The runtime always has its checks, unless they changed.
            if not found and file != "slop.c":
                raise ValueError(f"bootstrap/{file} no longer has {old}")
        (folder / file).write_text(text)
    return folder / "slop.c", folder / "slop", *runtime(folder)


def idle_words(text, idle):
    """Let the search in our queens pass some more words along that nothing reads."""
    names = [f"idle{at}" for at in range(idle)]
    first = [("i", "columns", "left", "right")[at % 4] for at in range(idle)]
    listed = "".join(f"{name}, " for name in names)
    return replaced(
        text, "+right: U32, before: Tally", f"+right: U32, {''.join(f'+{name}: U32, ' for name in names)}before: Tally",
        "columns, left, right,\n", f"columns, left, right, {listed[:-1]}\n", "c, l, r, visited(", f"c, l, r, {listed}visited(",
        "columns, left, right, Tally{0, 0})", f"columns, left, right, {', '.join(first)}, Tally{{0, 0}})")


def ordinary_calls(text):
    """Call functions the usual way. Bend's C uses Clang's preserve_none, which passes more arguments in registers."""
    return replaced(text, "#define PRESERVE(A) __attribute__((A))", "#define PRESERVE(A)")


def plain_counts(text):
    """Count references without atomic instructions. That's safe with one thread."""
    for name, sign in (("a32_add", "+"), ("a32_sub", "-"), ("a32_sub_rel", "-")):
        plain = f"#define {name}(p, v) ({{ u32a* at = (u32a*)(p); u32 old = *at; *at = old {sign} (u32)(v); old; }})"
        text, found = re.subn(rf"^#define {name}\(p, v\).*$", lambda _: plain, text, flags=re.M)
        if found != 1:
            raise ValueError(f"Bend's runtime no longer defines {name}")
    return text


def floats_in_words(text):
    """Return raytrace's C twin as C++ that keeps the bits of every float in an integer, as Bend's C does."""
    text = re.sub(r"\(float\)(\w+|\([^)]*\))", r"Real((float)\1)", text.replace("(Hit){ bt, bi }", "Hit{ bt, bi }"))
    text = re.sub(r"(?<!\()\bfloat\b", "Real", text)
    return """#include <stdint.h>
struct Real {
  uint32_t bits;
  Real() = default;
  constexpr Real(float x) : bits(__builtin_bit_cast(uint32_t, x)) {}
  constexpr operator float() const { return __builtin_bit_cast(float, bits); }
};
""" + text


def numbers_in_pointers(text):
    """Return tree-matmul's C twin with each number in the pointer to it, as in Bend. The twin allocates 32 bytes for one."""
    text = replaced(
        text, "#define LV(p) (PTR(p)->v)", "#define LV(p) ((uint32_t)((uintptr_t)(p) >> 1))",
        "  Node *node = node_alloc();\n  node->v = v;\n  return (Node *)((uintptr_t)node | 1u);",
        "  return (Node *)((uintptr_t)v << 1 | 1u);",
        "  Node *node = PTR(t);\n", "  Node *node = PTR(t);\n  if (IS_LEAF(t)) return;\n")
    text = re.sub(r"LV\((\w)\) \+= LV\((\w)\);\s*node_free\(PTR\(\2\)\);\s*return \1;", r"return node_leaf(LV(\1) + LV(\2));", text)
    return re.sub(r"LV\((\w)\) = 0u;\s*(tree_free\(\w\);)\s*return \1;", r"\2\n    return node_leaf(0u);", text)


def experiments(name, folder):
    """Build versions of one benchmark that each take one suspected cost away, or add it to the C twin."""
    made = {}
    scalar = ["-fno-vectorize", "-fno-slp-vectorize"]

    def twin(label, *flags, edit=str):
        file = folder / f"twin{len(made)}"
        file.with_suffix(".c").write_text(edit((folder / "c.c").read_text()))
        made[f"c, {label}"] = build(clang(file.with_suffix(".c"), file, *TWIN, *flags))

    def emitted(label, *flags, version="bend", edit=str, program=None):
        """Change the C that Bend emits, or its flags. With a program, Bend translates that first."""
        file = folder / f"bend{len(made)}"
        steps = []
        if program:
            file.with_suffix(".bend").write_text(program)
            steps = [bend_to_c(file.with_suffix(".bend"), file.with_suffix(".c"))]
        else:
            file.with_suffix(".c").write_text(edit((folder / f"{version}.c").read_text()))
        made[f"{version}, {label}"] = build(*steps, clang(file.with_suffix(".c"), file, *flags), arguments=ONE_THREAD)

    if name == "queens":
        narrow = (folder / "bend-unsafe.bend").read_text()
        for idle in (3, 6, 10):
            emitted(f"{6 + idle} words of state", version="bend-unsafe", program=idle_words(narrow, idle))
    elif name == "hashmap":
        emitted("plain counts", edit=plain_counts)
    elif name == "editdist":
        # Clang may turn a choice between two numbers into a branch when it knows the processor. The second flag prevents that on x86.
        for label, extra in (("native", []), ("native without branches", ["-mllvm", "-x86-cmov-converter=false"])):
            if not extra or platform.machine() == "x86_64":
                twin(label, "-march=native", *extra)
                emitted(label, "-march=native", *extra)
    elif name == "histogram":
        twin("no vector code", *scalar)
        # Bend wraps every index. The mask is read at run time, so Clang can't drop it.
        twin("wrapped index", edit=lambda c: replaced(
            c, "ks[j] = key(7u + n, j);", "ks[j & mask] = key(7u + n, j);", "  uint32_t cs[K];\n",
            "  uint32_t cs[K];\n  volatile uint32_t all = (1u << D) - 1u;\n  uint32_t mask = all;\n"))
        emitted("no vector code", *scalar, version="bend-ours")
    elif name in ("nbody", "gameoflife"):
        twin("no vector code", *scalar)
        emitted("no vector code", *scalar)
    elif name == "raytrace":
        (folder / "words.cc").write_text(floats_in_words((folder / "c.c").read_text()))
        made["c, floats in integers"] = build(["clang++", "-std=c++20", "-O3", *TWIN, folder / "words.cc", "-o", folder / "words", "-lm"])
    elif name == "tree-matmul":
        twin("numbers in pointers", edit=numbers_in_pointers)
    elif name == "merkle":
        twin("not unrolled", edit=lambda c: replaced(c, "#pragma clang loop unroll_count(6)", ""))
    if name in ("queens", "lexer"):
        for which in ("bend", "bend-unsafe"):
            emitted("ordinary calls", version=which, edit=ordinary_calls)
    if name in PORTED:
        # Only a loop with a measure and a recursive function have their own checks.
        marks = {"loop": "loop measure did not decrease", "recursion": "slop_stack_enter("}
        for label, kinds in (("slop-build", CHECKS), ("slop-proved", ("index", "of any kind"))):
            program = folder / f"{label}.c"
            for kind in (kind for kind in kinds if marks.get(kind, "") in program.read_text()):
                edits = {file: [(statement, "") for statement in statements] for file, statements in CHECKS[kind].items()}
                title = f"no checks {kind}" if " " in kind else f"no {kind} checks"
                made[f"{label}, {title}"] = build(with_cc(*edited_runtime(folder / f"slop{len(made)}", program, edits)))
            if marks["recursion"] in program.read_text():
                # Compilers turn an endless call at the end of a function into a loop. This guard only sees calls.
                flags = "-DSLOP_RECURSION_BY_STACK", "-fno-optimize-sibling-calls"
                made[f"{label}, recursion by stack"] = build(with_cc(program, folder / f"stack-{label}", *flags))
        # Compare the local capacity with the old call that exposed the owner's address.
        field = {"vector.h": [(r"size_t cap = owner->cap;\n +(owner->data = slop_grow_array\(owner->data, )"
                               r"&cap(, add\(owner->len, 1\), width\);)\n +owner->cap = cap;", r"\1&owner->cap\2")]}
        changed = edited_runtime(folder / f"slop{len(made)}", folder / "slop-proved.c", field)
        made["slop-proved-clang, capacity by address"] = build(clang(*changed))
    return made


# The same mistakes in both languages. C twins check none of this.
MISTAKES = ("index 1000000 of 8 numbers", "4294967295 + 2", "0 - 1", "7 / 0", "7 % 0", "1,000,000 calls deep")
BEND_MISTAKES = """import Base

def second(r: Array<U32> & U32) -> U32:
  (a, x) = r
  x

def deep(n: Nat) -> U32:
  match n:
    case 0n:
      0
    case 1n+p:
      U32.inc(deep(p))

def show(x: U32) -> IO(Unit):
  IO.print(U32.show(x))

def main() -> IO(Unit):
  do IO<Unit>:
    show(second([7 : U32*8n][1000000]))
    show((4294967295 + 2 : U32))
    show((0 - 1 : U32))
    show((7 / 0 : U32))
    show((7 % 0 : U32))
    show(deep(1000000n))
"""
SLOP_MISTAKES = """fn deep(n:u32)->u32 = if n==0 then 0 else deep(n-1)+1

fn main()->Unit = {
  let which=parse_num(arg(0))
  let zero=u32(argc())-1
  let mut numbers=Vec[u32]()
  for i in 0..8 { numbers.push(7) }
  if which==0 { print_num(numbers[1000000]) }
  if which==1 { print_num(4294967295+(zero+2)) }
  if which==2 { print_num(zero-1) }
  if which==3 { print_num(7/zero) }
  if which==4 { print_num(7%zero) }
  if which==5 { print_num(deep(1000000)) }
}
"""


def mistakes(folder):
    """Make each mistake once in both languages. Return what the programs print, or how they stop."""
    folder.mkdir()
    for file, text in (("bend.bend", BEND_MISTAKES), ("slop.slop", SLOP_MISTAKES)):
        (folder / file).write_text(text)
    theirs = build(bend_to_c(folder / "bend.bend", folder / "bend.c"), clang(folder / "bend.c", folder / "bend"), arguments=ONE_THREAD)
    ours = build(with_slop(folder / "slop.slop", folder / "slop", "--no-verify"))
    printed = run(theirs.command)
    stopped = [run([*ours.command, which]) for which in range(len(MISTAKES))]
    if printed.status or len(printed.output.split()) != len(MISTAKES) or not all(one.status == 2 for one in stopped):
        raise AssertionError(f"unexpected results: {printed} {stopped}")
    print(f"\n{'At run time':28} {'Bend':12} Slop")
    rows = {}
    for mistake, shown, stop in zip(MISTAKES, printed.output.split(), stopped):
        rows[mistake] = {"bend": shown, "slop": stop.output.strip()}
        print(f"  {mistake:26} {shown:12} {stop.output.strip()}")
    return rows


CAUSES = (*PORTED, "nbody", "gameoflife", "merkle", "raytrace", "tree-matmul")
# Where we have no version of our own, the next one stands in for it.
INSTEAD = {"bend-unsafe": "bend-ours", "bend-ours": "bend"}
LABELS = ("c", "c-gcc", "c-native", "bend", "bend-gcc", "bend-native", "bend-ours", "bend-unsafe", "slop-build", "slop-build-clang",
          "slop-proved", "slop-proved-clang", "slop-proved-native")
# We count only the last step of these builds, from C to the program.
LAST_STEP = ("bend-gcc", "bend-native", "slop-build-clang", "slop-proved-clang", "slop-proved-native")


def version(builds, label):
    while label not in builds:
        label = INSTEAD[label]
    return builds[label]


def mean(values):
    values = list(values)
    return exp(sum(map(log, values)) / len(values))


def ratios(builds, label):
    return [version(builds, label)[key] / builds["c"][key] for key in ("instructions", "cycles")]


def show(name, rows):
    c = rows["c"]
    print(f"{name:12} C {c['instructions'] / 1e9:.3f} G instructions, {c['cycles'] / 1e9:.3f} G cycles")
    for label in rows:
        if label != "c":
            print("    {:42} {:5.2f} {:5.2f}".format(label, *ratios(rows, label)))
    sys.stdout.flush()


def summary(results):
    """Print how each kind of build compares with C on average, its largest file and the mean cost of a build."""
    ported = [name for name in results if name in PORTED]
    for names in (ported, list(results)) if ported != list(results) else (ported,):
        builds = [results[name]["builds"] for name in names]
        if builds:
            over = f"{len(names)} programs" if len(names) > 3 else ", ".join(names)
            print(f"\nInstructions, cycles, largest file and mean cost of a build for {over}")
        for label in LABELS if names == ported else LABELS[:6]:
            if any(label in each for each in builds):
                rows = [version(each, label) for each in builds]
                instructions, cycles = (mean(pair) for pair in zip(*(ratios(each, label) for each in builds)))
                cost = "" if label in LAST_STEP else f" {mean(row['build_instructions'] for row in rows) / 1e9:6.2f} G instructions"
                print(f"  {label:20} {instructions:5.2f} {cycles:5.2f} {max(row['bytes'] for row in rows) / 1e3:7.1f} KB{cost}")
    if all("bend-gcc" in each for each in builds):
        bend, c = ([min(each[label]["cycles"] for label in (side, f"{side}-gcc")) for each in builds] for side in ("bend", "c"))
        print(f"  With the faster of Clang and GCC for each program, Bend takes {mean(map(truediv, bend, c)):.2f} times C's cycles")


def keep(section, results):
    RESULTS.mkdir(exist_ok=True)
    # Several runs may save their benchmarks at once.
    with open(RESULTS / "native.json", "a+") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        file.seek(0)
        kept = json.loads(file.read() or "{}")
        kept[section] = dict(sorted({**kept.get(section, {}), **results}.items()))
        save("native", kept)


def study(options, names, work, pool):
    (work / "launcher.c").write_text(LAUNCHER)
    launcher = build(clang(work / "launcher.c", work / "launcher")).command[0]
    (work / "keeper").write_text(KEEPER)
    (work / "keeper").chmod(0o755)
    default = not (options.published or options.causes)
    wanted = {"small": default, "published": options.published, "causes": options.causes}
    # The default stays quick. Saved results always hold every build.
    everything = options.builds or options.full or options.save
    place = {**computer(), **share_a_cache()}
    for section in (section for section in wanted if options.full or wanted[section]):
        small = section != "published"
        chosen = [name for name in names if section != "causes" or name in CAUSES]

        def ready(name):
            folder = work / f"{section}-{name}"
            if section == "small":
                return prepare(name, small, folder, others=everything, march=everything)
            built = prepare(name, small, folder)
            return {**built, **experiments(name, folder)} if section == "causes" else built

        print(f"\n{section}: instructions and cycles as a multiple of the C twin's")
        results = {}
        # Finish every build first, because builds disturb the cycles.
        for name, built in list(zip(chosen, pool.map(ready, chosen))):
            rows, printed = count(launcher, built, options.runs or (3 if small else 2))
            right, m4_max = answer(name)
            if not small and printed != right:
                raise AssertionError(f"{name} printed {printed} instead of {right}")
            for label, row in rows.items():
                row.update(bytes=built[label].bytes, build_instructions=built[label].instructions)
                if section == "small" and name in PORTED:
                    row["small_pages_peak_kib"] = small_pages(launcher, built[label])
            results[name] = {"size": SIZES[name][3 if small else 2], "answer": printed, "m4_max_seconds": m4_max, "builds": rows}
            show(name, rows)
            if options.save:
                keep(section, {name: results[name]})
                keep("computer", {section: place})
        if section != "causes":
            summary(results)
    if options.full or default and not options.names:
        rows = mistakes(work / "mistakes")
        if options.save:
            keep("mistakes", rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", metavar="BENCHMARK", help=f"any of {', '.join(SIZES)} (default: all)")
    parser.add_argument("--builds", action="store_true", help="also use other compilers, unsafe Bend and -march=native")
    parser.add_argument("--published", action="store_true", help="use the published sizes")
    parser.add_argument("--causes", action="store_true", help="run the experiments behind the large differences")
    parser.add_argument("--full", action="store_true", help="do all of these")
    parser.add_argument("--runs", type=int, help="runs of each program (default: 3, or 2 at the published size)")
    parser.add_argument("--save", action="store_true", help="keep the results")
    options = parser.parse_args()
    unknown = set(options.names) - set(SIZES)
    if unknown:
        parser.error(f"unknown benchmark: {', '.join(sorted(unknown))}")
    try:
        require("bend", "source")
        with tempfile.TemporaryDirectory(prefix="bend-native-") as work, ThreadPoolExecutor(int(os.environ.get("BEND_JOBS", 2))) as pool:
            study(options, options.names or list(SIZES), Path(work), pool)
    except (Missing, Unavailable, RuntimeError) as error:
        return str(error)


if __name__ == "__main__":
    sys.exit(main())
