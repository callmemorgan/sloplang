"""Count what it takes to check, build and prove every kernel and whole project.

This is about the tools, not the programs they build. native.py counts those.
An agent checks its work many times in a session, so both can matter.

The count covers a command and every process it starts, but not what the
system does for them. A compiler that maps large files looks cheaper than it
is, so the tables show CPU time as well. On a busy computer, that is only a
rough guide. Nothing here measures how long anyone waits.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from importlib import metadata
import json
import math
import os
from pathlib import Path
import re
import resource
import shlex
import shutil
from statistics import median
import subprocess
import sys
import tempfile
from uuid import uuid4

from benchmarks import instructions
from bootstrap.sources import compiler_path
from . import projects, report
from .suite import BUILD, CXX, HERE, ROOT, RUSTC, names, run, version


SAVED = HERE / "build_cost.json"
SLOP = str(ROOT / "slop")
GCC, CLANG = shlex.split(os.environ.get("GCC", "gcc")), shlex.split(os.environ.get("CLANG", "clang"))
GXX = shlex.split(os.environ.get("GXX", "g++"))
PROJECTS = ("ledger", "sched", "sheet")
CONTRACTS = ROOT / "examples/contracts"
# A new wording for one message, in a file that no other file includes. Then a real change that touches most files.
SMALL = {"ledger": ("report", '"closed"', '"shut"'), "sched": ("report", "done at", "ended at"), "sheet": ("show", "no such cell", "unknown cell")}
TASK = {"ledger": "holds", "sched": "deadlines", "sheet": "ranges"}
STAGES = {"clean": "from scratch", "small": "one-line edit", "task": "whole change"}
SETTINGS = {"go": {"go.mod": "module project\n\ngo 1.27\n"},
            "rs": {"Cargo.toml": '[package]\nname = "program"\nversion = "0.1.0"\nedition = "2024"\n\n[[bin]]\nname = "program"\npath = "main.rs"\n'}}
# Slop can't prove any kernel or project as a whole, so only --partial can take part here.
ROWS = {
    "check": {"slop": "`slop check --no-verify`", "rs": "`rustc --emit=metadata`, `cargo check` for projects", "go": "`go vet`",
              "cpp-gcc": "`g++ -fsyntax-only`", "cpp-clang": "`clang++ -fsyntax-only`"},
    "build": {"slop-gcc": "`slop build --no-verify` with GCC", "slop-clang": "`slop build --no-verify` with Clang", "rs-debug": "Rust, debug", "rs-release": "Rust, release",
              "go": "`go build`", "cpp-gcc-O0": "`g++ -O0`", "cpp-gcc-O2": "`g++ -O2`", "cpp-clang-O0": "`clang++ -O0`", "cpp-clang-O2": "`clang++ -O2`"},
    "prove": {"slop-check": "`slop check --partial`", "slop-build": "`slop build --partial` with GCC"},
}
# These run on the programs in examples/contracts that Slop does prove as a whole.
PROOFS = {"focus": ["focus", "main", "--json", "--file"], "check-unproved": ["check", "--no-verify"], "check": ["check"], "check-no-z3": ["check", "--no-z3"],
          "build-unproved": ["build", "--no-verify"], "build": ["build"], "build-no-z3": ["build", "--no-z3"]}


def direct(tool):
    """Skip the launcher that rustup puts in front of a tool. It would add its own work to every command."""
    path = shutil.which(tool[0])
    if path and Path(path).resolve().name == "rustup":
        path = run(["rustup", "which", Path(tool[0]).name]).decode().strip()
    return [path or tool[0], *tool[1:]]


def measure(command, folder, **environment):
    """Run a command that has to succeed. Return its instructions and its CPU time in milliseconds."""
    # The counter starts a command in this process's folder and environment.
    before, saved = os.getcwd(), os.environ.copy()
    os.chdir(folder)
    os.environ.update(environment)
    try:
        start = resource.getrusage(resource.RUSAGE_CHILDREN)
        done, count, *_ = instructions.measure(list(map(str, command)))
        end = resource.getrusage(resource.RUSAGE_CHILDREN)
    finally:
        os.chdir(before)
        os.environ.clear()
        os.environ.update(saved)
    if done.returncode:
        raise RuntimeError(f"{shlex.join(map(str, command))}\n{(done.stderr or done.stdout).decode(errors='replace')}")
    return count, (end.ru_utime + end.ru_stime - start.ru_utime - start.ru_stime) * 1000


def slop(folder, *command, cc=GCC):
    return measure([SLOP, *command, *(["-o", "slop.out"] if command[0] == "build" else [])], folder,
                   SLOPC=str(Path(compiler_path()).resolve()), PYTHON=sys.executable, CC=shlex.join(cc))


def slop_steps(folder, entry):
    yield ("check", "slop"), slop(folder, "check", "--no-verify", entry)
    yield ("build", "slop-gcc"), slop(folder, "build", "--no-verify", entry)
    yield ("build", "slop-clang"), slop(folder, "build", "--no-verify", entry, cc=CLANG)
    yield ("prove", "slop-check"), slop(folder, "check", "--partial", entry)
    yield ("prove", "slop-build"), slop(folder, "build", "--partial", entry)


def go_steps(folder, *files):
    # Go keeps results by content. A new comment makes the program new, while the standard library stays in the cache.
    main = folder / (files[0] if files else "main.go")
    main.write_text(main.read_text() + f"\n// {uuid4()}\n")
    settings = {"GOCACHE": str(BUILD.resolve() / "go-cache"), "GOTOOLCHAIN": "local", "GOPROXY": "off"}
    yield ("check", "go"), measure(["go", "vet", *(files or ["."])], folder, **settings)
    yield ("build", "go"), measure(["go", "build", "-buildvcs=false", "-o", "go.out", *(files or ["."])], folder, **settings)


def kernel(name):
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        folder, rust = Path(work), [*direct(RUSTC), "--edition=2024", "kernel.rs"]
        for language in ("slop", "rs", "cpp", "go"):
            shutil.copy(HERE / name / f"kernel.{language}", folder)
        yield from slop_steps(folder, "kernel.slop")
        yield ("check", "rs"), measure([*rust, "--emit=metadata", "-o", "rust.rmeta"], folder)
        yield ("build", "rs-debug"), measure([*rust, "-o", "rust.out"], folder)
        yield ("build", "rs-release"), measure([*rust, "-O", "-o", "rust.out"], folder)
        for label, cxx in (("gcc", GXX), ("clang", CXX)):
            yield ("check", f"cpp-{label}"), measure([*cxx, "-std=c++23", "-fsyntax-only", "kernel.cpp"], folder)
            for level in ("-O0", "-O2"):
                yield ("build", f"cpp-{label}{level}"), measure([*cxx, "-std=c++23", level, "kernel.cpp", "-o", "cpp.out"], folder)
        yield from go_steps(folder, "kernel.go")


def includes(files, name):
    """Return the project's own headers that a C++ file reaches."""
    found = {line.split('"')[1] for line in files[name].splitlines() if line.startswith('#include "')}
    return found.union(*(includes(files, header) for header in found))


def cpp_steps(folder, files, changed):
    """Check and compile only the files that a change reaches, as Make would. Then link."""
    units = sorted(name for name in files if name.endswith(".cpp"))
    stale = [unit for unit in units if ({unit} | includes(files, unit)) & {*changed}]
    for label, cxx in (("gcc", GXX), ("clang", CXX)):
        yield ("check", f"cpp-{label}"), measure([*cxx, "-std=c++23", "-fsyntax-only", *stale], folder)
        for level in ("-O0", "-O2"):
            objects = {unit: f"{Path(unit).stem}-{label}{level}.o" for unit in units}
            steps = [[*cxx, "-std=c++23", level, "-c", unit, "-o", objects[unit]] for unit in stale] + [[*cxx, *objects.values(), "-o", "cpp.out"]]
            yield ("build", f"cpp-{label}{level}"), measure(["sh", "-c", " && ".join(map(shlex.join, steps))], folder)


def cargo_steps(folder):
    for key, command in ((("check", "rs"), ["check"]), (("build", "rs-debug"), ["build"]), (("build", "rs-release"), ["build", "--release"])):
        # Each command has its own folder, so that a build can't profit from the check before it.
        yield key, measure([*direct(["cargo"]), *command, "-q", "--offline"], folder, CARGO_TARGET_DIR=str(folder / "-".join(key)), RUSTC=direct(RUSTC)[0])


def project(name):
    """Build a project from scratch, then each changed version from what the first build left behind."""
    word, old, new = SMALL[name]
    for language in ("slop", "rs", "cpp", "go"):
        clean = projects.untouched(name, language)
        file = f"{word}.{language}"
        if old not in clean[file]:
            raise ValueError(f"{name}/{file} no longer has {old}")
        versions = {"clean": clean, "small": {**clean, file: clean[file].replace(old, new)},
                    "task": projects.edited(clean, projects.load(f"{name}/{TASK[name]}").SOLUTION[language], language)}
        with tempfile.TemporaryDirectory(dir=BUILD) as work:
            folder, kept = Path(work).resolve() / "project", Path(work) / "kept"
            for stage, files in versions.items():
                if stage == "clean":
                    folder.mkdir()
                    changed = {**files, **SETTINGS.get(language, {})}
                else:
                    # Go back to the first build's results, in the same place and with the same times, because cargo looks at both.
                    shutil.rmtree(folder)
                    shutil.copytree(kept, folder)
                    changed = {path: text for path, text in files.items() if text != clean.get(path)}
                for path, text in changed.items():
                    (folder / path).write_text(text)
                steps = {"slop": lambda: slop_steps(folder, "main.slop"), "rs": lambda: cargo_steps(folder),
                         "cpp": lambda: cpp_steps(folder, files, changed), "go": lambda: go_steps(folder)}[language]
                for key, counts in steps():
                    yield (stage, *key), counts
                if stage == "clean":
                    shutil.copytree(folder, kept)


def proved():
    """Name the programs that `make check-no-z3` proves as a whole."""
    rows = (row.split("\t") for row in (CONTRACTS / "tests.tsv").read_text().splitlines() if row and not row.startswith("#"))
    return sorted({Path(row[1]).stem for row in rows})


def proof(name):
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        for label, command in PROOFS.items():
            yield ("prove", label), slop(folder, *command, CONTRACTS / f"{name}.slop", "--root", CONTRACTS)


KINDS = {"projects": (project, lambda: PROJECTS), "kernels": (kernel, names), "proofs": (proof, proved)}


def job(kind, name):
    return kind, name, list(KINDS[kind][0](name))


def tools():
    """Say what was measured. GCC takes its linker from PATH, so that belongs here too."""
    linker = run([*GCC, "-print-prog-name=ld"]).decode().strip()
    commands = {"gcc": GCC, "clang": CLANG, "linker": [linker], "rustc": direct(RUSTC), "cargo": direct(["cargo"]), "go": ["go"]}
    return {"slopc": sha256(Path(compiler_path()).read_bytes()).hexdigest()[:16], "python": sys.version.split()[0],
            "z3": metadata.version("z3-solver"),
            **{name: version(tool, "version" if name == "go" else "--version") for name, tool in commands.items()}}


def collect(work, rounds, jobs):
    """Return the median instructions and CPU time of every command, as group -> phase -> command -> program."""
    BUILD.mkdir(parents=True, exist_ok=True)
    # Fill Go's cache and Python's first. Neither belongs in a count.
    for _ in (*kernel("lexer"), *proof("hello")):
        pass
    todo = [(kind, name) for _ in range(rounds) for kind, programs in work.items() for name in programs]
    results = {}
    with ProcessPoolExecutor(jobs) as pool:
        for kind, name, rows in pool.map(job, *zip(*todo)):
            for key, counts in rows:
                group, phase, label = key if kind == "projects" else (kind, *key)
                results.setdefault(group, {}).setdefault(phase, {}).setdefault(label, {}).setdefault(name, []).append(counts)
            print(f"{name} done", file=sys.stderr, flush=True)
    for phases in results.values():
        for labels in phases.values():
            for label, programs in labels.items():
                labels[label] = {name: [round(median(counts), digits) for counts, digits in zip(zip(*runs), (None, 1))] for name, runs in programs.items()}
    return results


def cell(programs):
    """Average ratios, not differences, so that no single large program decides the result."""
    count, time = (math.exp(sum(math.log(max(row[i], 0.1)) for row in programs.values()) / len(programs)) for i in (0, 1))
    return f"{count / 1e6:,.0f} ({time:,.0f} ms)"


def table(results):
    groups = {"kernels": "kernels", **{stage: f"projects, {text}" for stage, text in STAGES.items()}}
    groups = {group: f"{len(next(iter(results[group]['check'].values())))} {title}" for group, title in groups.items() if group in results}
    lines = ["| Millions of instructions (CPU time) | " + " | ".join(groups.values()) + " |", "| --- |" + " ---: |" * len(groups)]
    for phase, labels in ROWS.items():
        lines.append(f"| **{phase.capitalize()}** |" + " |" * len(groups))
        lines += [f"| {title} | " + " | ".join(cell(results[group][phase][label]) for group in groups) + " |" for label, title in labels.items()]
    return "\n".join(lines) + "\n"


def proof_table(results):
    rows = results["proofs"]["prove"]
    lines = [f"| Millions of instructions (CPU time) | {len(rows['check'])} proved programs |", "| --- | ---: |"]
    title = lambda command: "slop " + " ".join(word for word in command if word != "--file")
    return "\n".join([*lines, *(f"| `{title(command)}` | {cell(rows[label])} |" for label, command in PROOFS.items())]) + "\n"


TABLES = {"build cost": table, "proof cost": proof_table}


def main():
    parser = argparse.ArgumentParser(prog="python3 -m benchmarks.kernels.build_cost", description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", metavar="NAME", help="kernels, projects or proved programs (default: all of them)")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=2, help="programs to measure at the same time")
    parser.add_argument("--save", action="store_true", help=f"write {SAVED.name} and update the tables in the README")
    args = parser.parse_args()
    work = {kind: [name for name in every() if not args.names or f"{kind}/{name}" in args.names or name in args.names] for kind, (_, every) in KINDS.items()}
    known = {word for kind, chosen in work.items() for name in chosen for word in (name, f"{kind}/{name}")}
    if unknown := {*args.names} - known:
        parser.error(f"unknown program {sorted(unknown)[0]}")
    if args.save and args.names or min(args.rounds, args.jobs) < 1:
        parser.error("--save needs every program" if args.save and args.names else "--rounds and --jobs have to be at least 1")
    try:
        results = collect(work, args.rounds, args.jobs)
    except instructions.Unavailable as error:
        sys.exit(str(error))
    if args.save:
        saved = json.dumps({"rounds": args.rounds, "tools": tools(), "results": results}, indent=1, sort_keys=True)
        # Keep the two numbers of a program on one line.
        SAVED.write_text(re.sub(r"\[\s+([\d.]+),\s+([\d.]+)\s+\]", r"[\1, \2]", saved) + "\n")
        report.PAGE.write_text(report.update_page(report.PAGE.read_text(), results, TABLES))
    if any(group in results for group in ("kernels", *STAGES)):
        print(table(results))
    if "proofs" in results:
        print(proof_table(results))


if __name__ == "__main__":
    main()
