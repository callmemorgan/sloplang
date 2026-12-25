"""Measure how big the finished programs are, what it takes to start one and how much memory it uses.

Every program is built the usual way in each language. Those files hold
different things, though. Rust and Go put their own library into the file, and
C++ loads a shared one. So there are also builds that bring C++'s library
along, and builds that bring everything, including the C library.

The cost of a start covers everything a program does with the smallest input
that works. It is not the cost of a kernel, which native.py measures. The count
leaves out what the operating system does to load a program.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
from random import Random
import re
import shlex
from statistics import median
import subprocess
import sys
import tempfile

from bootstrap.sources import compiler_path
from . import build_cost, projects, report
from .build_cost import CLANG, GCC, GXX, PROJECTS, SLOP, direct
from .suite import BUILD, CXX, HERE, LANGUAGES, RUSTC, cases, names, run


SAVED = HERE / "footprint.json"
FIELDS = ("file", "stripped", "start", "memory", "private", "peak")
# How much a program reads from its environment changes the count, so everyone gets the same small one.
ENVIRONMENT = {"LC_ALL": "C.UTF-8", "PATH": "/usr/bin"}
EMPTY = {"slop": "fn main()->Unit = ()\n", "rs": "fn main() {}\n", "cpp": "int main() {}\n", "go": "package main\n\nfunc main() {}\n"}
ROWS = {
    "Usual builds": {"slop": "Slop with GCC", "slop-clang": "Slop with Clang", "rust": "Rust", "rust-small": "Rust, made for size", "cpp": "C++ with GCC", "cpp-clang": "C++ with Clang", "go": "Go"},
    "With the language's own library in the file": {"cpp-own": "C++ with GCC"},
    # Rust only comes with -static-pie. GCC's plain -static makes each start read the program's exception tables.
    "With everything in the file, even the C library": {
        "slop-static-pie": "Slop with GCC, `-static-pie`", "rust-static-pie": "Rust, `-static-pie`", "cpp-static-pie": "C++ with GCC, `-static-pie`",
        "slop-static": "Slop with GCC, `-static`", "cpp-static": "C++ with GCC, `-static`"},
}


def commands(folder, main):
    """Return each build as its folder's language, its command and its C compiler. All of them write a file named program."""
    units = sorted(path.name for path in (folder / "cpp").glob("*.cpp"))
    rust = [*direct(RUSTC), "--edition=2024", f"{main}.rs", "-o", "program"]
    cpp = ["-std=c++23", "-O2", *units, "-o", "program"]
    slop = [SLOP, "build", "--no-verify", f"{main}.slop", "-o", "program"]
    # `slop build` takes the name of a compiler without options, so these need scripts.
    scripts = {"slop-static": "-static", "slop-static-pie": "-static-pie -fPIE"}
    for name, options in scripts.items():
        (folder / name).write_text(f'#!/bin/sh\nexec {shlex.join(GCC)} {options} "$@"\n')
        (folder / name).chmod(0o755)
    return {
        "slop": ("slop", slop, shlex.join(GCC)), "slop-clang": ("slop", slop, shlex.join(CLANG)), **{name: ("slop", slop, str(folder / name)) for name in scripts},
        # On Linux, this option makes rustc link with -static-pie.
        "rust": ("rs", [*rust, "-O"], None), "rust-static-pie": ("rs", [*rust, "-O", "-C", "target-feature=+crt-static"], None),
        "rust-small": ("rs", [*rust, "-C", "opt-level=z", "-C", "lto=fat", "-C", "codegen-units=1", "-C", "panic=abort"], None),
        "cpp": ("cpp", [*GXX, *cpp], None), "cpp-clang": ("cpp", [*CXX, *cpp], None),
        "cpp-own": ("cpp", [*GXX, *cpp, "-static-libstdc++", "-static-libgcc"], None), "cpp-static": ("cpp", [*GXX, *cpp, "-static"], None), "cpp-static-pie": ("cpp", [*GXX, *cpp, "-static-pie", "-fPIE"], None),
        "go": ("go", ["go", "build", "-buildvcs=false", "-o", "program", "." if main == "main" else f"{main}.go"], None),
    }


def answer(spec, data):
    text, status = spec.model(data)
    return text if isinstance(text, bytes) else text.encode(), status


def smallest(spec):
    """Return the shortest of a program's own cases that it accepts."""
    return min((data for data in spec.CASES.values() if answer(spec, data)[1] == 0), key=len)


def prepare(group, name, folder):
    """Write the sources, one folder per language. Return the main file's name and the inputs with their answers."""
    files = {language: projects.untouched(name, language) if group == "projects" else
             {f"kernel.{language}": EMPTY[language] if group == "empty" else (HERE / name / f"kernel.{language}").read_text()} for language in LANGUAGES}
    for language, sources in files.items():
        projects.lay_out(sources, language, folder / language)
    if group == "empty":
        return "kernel", {"smallest": (b"", (b"", 0))}
    spec = projects.base(name) if group == "projects" else cases(name)
    inputs = {"smallest": smallest(spec)}
    if group == "kernels":
        inputs["workload"] = spec.workload(Random(f"{name} workload"))
    return "main" if group == "projects" else "kernel", {label: (data, answer(spec, data)) for label, data in inputs.items()}


def measure(helper, group, name, runs):
    """Build one program in every way. Return its sizes in bytes, instructions and memory in KiB."""
    rows = {}
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        folder = Path(work).resolve()
        main, inputs = prepare(group, name, folder)
        for label, (data, _) in inputs.items():
            (folder / label).write_bytes(data)
        settings = {**os.environ, "SLOPC": str(Path(compiler_path()).resolve()), "GOCACHE": str(BUILD.resolve() / "go-cache"), "GOTOOLCHAIN": "local", "GOPROXY": "off"}
        for way, (language, command, cc) in commands(folder, main).items():
            place = folder / language
            run(command, cwd=place, env={**settings, **({"CC": cc} if cc else {})})
            run(["strip", "-o", "stripped", "program"], cwd=place)
            row = {"file": (place / "program").stat().st_size, "stripped": (place / "stripped").stat().st_size}
            for label, (data, wanted) in inputs.items():
                for program in ("program", "stripped"):
                    done = subprocess.run([f"./{program}"], cwd=place, input=data, capture_output=True, env=ENVIRONMENT, timeout=60)
                    if (done.stdout, done.returncode) != wanted:
                        raise AssertionError(f"{name} {way}: the {program} file gives a wrong answer to the {label} input")
                counts = [json.loads(run([helper, folder / label, "./stripped"], cwd=place, env=ENVIRONMENT)) for _ in range(runs)]
                for field in ("start", "memory", "private") if label == "smallest" else ("peak",):
                    row[field] = round(median(count[field] for count in counts))
            rows[way] = row
            (place / "program").unlink()
            (place / "stripped").unlink()
    print(f"{name} done", file=sys.stderr, flush=True)
    return rows


def libraries():
    """Return the size of each shared library that these programs may load. The files don't include them."""
    found = {name: Path(run([*GXX, f"-print-file-name={name}"]).decode().strip()) for name in ("libstdc++.so.6", "libgcc_s.so.1", "libm.so.6", "libc.so.6")}
    return {name: path.resolve().stat().st_size for name, path in found.items()}


def collect(work, runs, jobs):
    """Return every measurement as group -> build -> program."""
    BUILD.mkdir(parents=True, exist_ok=True)
    results = {}
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        helper = Path(folder).resolve() / "footprint"
        run([*GCC, "-std=gnu11", "-O2", "-static", "-Wall", "-Wextra", HERE / "footprint.c", "-o", helper])
        with ThreadPoolExecutor(jobs) as pool:
            for (group, name), rows in zip(work, pool.map(lambda item: measure(helper, *item, runs), work)):
                for way, row in rows.items():
                    results.setdefault(group, {}).setdefault(way, {})[name] = row
    return results


def mean(programs, field):
    """Average ratios, not differences, so that no single large program decides the result."""
    return math.exp(sum(math.log(row[field]) for row in programs.values()) / len(programs))


def table(rows, fields):
    """Show one line per build. Sizes and memory are in KiB, instructions in thousands."""
    titles = {"stripped": "Stripped file", "file": "File as built", "start": "Start, thousands of instructions", "memory": "Memory at exit", "private": "Not shared", "peak": "Peak with a large input"}
    scale = {"file": 1024, "stripped": 1024, "start": 1000}
    lines = [f"| {len(rows['slop'])} programs, KiB | " + " | ".join(titles[field] for field in fields) + " |", "| --- |" + " ---: |" * len(fields)]
    for title, ways in ROWS.items():
        lines.append(f"| **{title}** |" + " |" * len(fields))
        lines += [f"| {label} | " + " | ".join(f"{mean(rows[way], field) / scale.get(field, 1):,.0f}" for field in fields) + " |" for way, label in ways.items()]
    return "\n".join(lines) + "\n"


TABLES = {"footprint": lambda results: table(results["kernels"], ("stripped", "file", "start", "memory", "private", "peak")),
          "project footprint": lambda results: table(results["projects"], ("stripped", "file", "start", "memory", "private"))}


def main():
    parser = argparse.ArgumentParser(prog="python3 -m benchmarks.kernels.footprint", description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", metavar="NAME", help="kernels or projects, or empty for a program that does nothing (default: all of them)")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--jobs", type=int, default=2, help="programs to build and measure at the same time")
    parser.add_argument("--save", action="store_true", help=f"write {SAVED.name} and update the tables in the README")
    args = parser.parse_args()
    every = [("empty", "empty"), *(("projects", name) for name in PROJECTS), *(("kernels", name) for name in names())]
    if unknown := {*args.names} - {name for _, name in every}:
        parser.error(f"unknown program {sorted(unknown)[0]}")
    if args.save and args.names or min(args.runs, args.jobs) < 1:
        parser.error("--save needs every program" if args.save and args.names else "--runs and --jobs have to be at least 1")
    results = collect([item for item in every if not args.names or item[1] in args.names], args.runs, args.jobs)
    if args.save:
        saved = json.dumps({"runs": args.runs, "tools": build_cost.tools(), "libraries": libraries(), "results": results}, indent=1)
        # Keep the numbers of a program on one line.
        SAVED.write_text(re.sub(r'\{\s+("file"[^}]*?)\s+\}', lambda row: "{" + re.sub(r"\s+", " ", row[1]) + "}", saved) + "\n")
        report.PAGE.write_text(report.update_page(report.PAGE.read_text(), results, TABLES))
    for group, fields in (("empty", FIELDS[:-1]), ("projects", FIELDS[:-1]), ("kernels", FIELDS)):
        if group in results:
            print(f"{group}\n{table(results[group], fields)}")


if __name__ == "__main__":
    main()
