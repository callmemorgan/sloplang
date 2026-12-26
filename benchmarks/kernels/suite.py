"""Build each kernel in four languages and check that the programs agree.

Every directory here holds one kernel: a complete program per language, a
Python model that says what each input should print, and small adapters that let
native.py call the kernel directly.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib import import_module
import os
from pathlib import Path
from random import Random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from bootstrap.sources import compiler_path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = Path(os.environ.get("KERNEL_BUILD") or ROOT / "build/kernels")
LANGUAGES = {"slop": "Slop", "rs": "Rust", "cpp": "C++", "go": "Go"}
MARKER = "\n// Program\n"
JOBS = int(os.environ.get("KERNEL_JOBS", 2))
CC = shlex.split(os.environ.get("CC", "clang"))
CXX = shlex.split(os.environ.get("CXX", "clang++"))
RUSTC = shlex.split(os.environ.get("RUSTC", "rustc"))
# Match slop build when linking a whole Slop program directly.
MATH_LIB = ["-Wl,--as-needed", "-lm"] if sys.platform == "linux" else ["-lm"]
# Slop stops when ordinary arithmetic overflows. These flags give Rust and C++
# the same policy without changing their source. C++ also checks its indices.
RUST_CHECKS = ["-C", "overflow-checks=on"]
CXX_CHECKS = ["-D_GLIBCXX_ASSERTIONS", "-fsanitize=signed-integer-overflow,unsigned-integer-overflow,shift,integer-divide-by-zero",
              "-fsanitize-trap=all"]
PROGRAMS = ("slop", "rust", "rust-checked", "cpp", "cpp-checked", "go")


def names():
    return sorted(path.parent.name for path in HERE.glob("*/kernel.slop"))


def cases(name):
    return import_module(f"benchmarks.kernels.{name}.cases")


def split(source):
    """Separate the kernel from the program that reads input and prints the answer."""
    kernel, program = source.split(MARKER)
    return kernel + "\n", MARKER[1:] + program


def run(command, **options):
    done = subprocess.run(list(map(os.fspath, command)), capture_output=True, timeout=300, **options)
    if done.returncode:
        raise RuntimeError(f"{shlex.join(map(os.fspath, command))}\n{(done.stderr or done.stdout).decode(errors='replace')}")
    return done.stdout


def version(tool, flag="--version"):
    return run([*tool, flag]).decode().splitlines()[0]


def cached(label, inputs, make):
    """Reuse a file in build/kernels while its sources, tools and commands stay the same."""
    key = sha256()
    for item in inputs:
        data = item.read_bytes() if isinstance(item, Path) else str(item).encode()
        key.update(b"%d:" % len(data) + data)
    path = BUILD / f"{label}-{key.hexdigest()[:20]}"
    if not path.exists():
        BUILD.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BUILD) as work:
            made = Path(work) / "made"
            make(made)
            os.replace(made, path)
    return path


def library():
    """Return the files of Slop's standard library. A program that imports one changes with it."""
    return sorted((ROOT / "std").glob("*.slop"))


def translate(source):
    """Return the C that Slop generates for one source file. As in `slop build --no-verify`, contracts are ignored."""
    command = [compiler_path(), "--no-verify", "--file", source]
    return cached(f"{source.parent.name}-c", [source, command[0], *command[1:2], *library()], lambda made: made.write_bytes(run(command)))


def program(name, kind, folder=None):
    """Build a complete program. Return the path of its executable."""
    folder = folder or HERE / name
    if kind == "slop":
        source = translate(folder / "kernel.slop")
        flags = ["-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap", "-x", "c", source, *MATH_LIB]
        command, tool = [*CC, *flags], CC
        # The runtime headers belong to the key as well.
        extra = sorted((ROOT / "bootstrap").glob("*.h"))
    elif kind.startswith("rust"):
        source = folder / "kernel.rs"
        command, tool = [*RUSTC, "--edition=2024", "-O", *(RUST_CHECKS if "checked" in kind else []), source], RUSTC
        extra = []
    elif kind.startswith("cpp"):
        source = folder / "kernel.cpp"
        command, tool = [*CXX, "-std=c++23", "-O2", "-Wall", "-Wextra", "-Werror",
                         *(CXX_CHECKS if "checked" in kind else []), source], CXX
        extra = []
    else:
        source = folder / "kernel.go"
        command, tool, extra = ["go", "build"], ["go"], []
        return cached(f"{name}-{kind}", [source, version(tool, "version")],
                      lambda made: run([*command, "-o", made, source]))
    return cached(f"{name}-{kind}", [source, version(tool), shlex.join(map(str, command)), *extra],
                  lambda made: run([*command, "-o", made]))


def inputs(name, count, seed=1):
    """Yield the named cases, then random ones. Each comes with its expected output and status."""
    spec = cases(name)
    for label, data in spec.CASES.items():
        yield label, data, spec.model(data)
    rng = Random(f"{name} {seed}")
    for i in range(count):
        data = spec.random_case(rng)
        yield f"random {i}", data, spec.model(data)
    for label in ("workload", "failing_workload"):
        data = getattr(spec, label)(Random(f"{name} {label}"))
        yield label, data, spec.model(data)


def check(name, count=40, seed=1, kinds=PROGRAMS):
    """Compare every program with the model. Return the number of inputs."""
    built = {kind: program(name, kind) for kind in kinds}
    total, statuses = 0, set()
    for label, data, (text, status) in inputs(name, count, seed):
        expected = text.encode(), status
        statuses.add(status)
        for kind, path in built.items():
            done = subprocess.run([path], input=data, capture_output=True, timeout=60)
            if (done.stdout, done.returncode) != expected or done.stderr:
                shown = data if len(data) < 200 else data[:200] + b"..."
                raise AssertionError(f"{name}, {kind}, {label}: expected {expected!r}, got "
                                     f"{(done.stdout[:200], done.returncode)!r} {done.stderr[:200]!r} for {shown!r}")
        total += 1
    if statuses != {0, 1}:
        raise AssertionError(f"{name}: the cases must include successes and failures")
    return total


FORMATTERS = {
    "slop": [str(ROOT / "build/slop-fmt")],
    "rs": ["rustfmt", "--edition=2024", "--emit=stdout", "--quiet"],
    "cpp": ["clang-format", "--style={BasedOnStyle: LLVM, IndentWidth: 4, ColumnLimit: 100}"],
    "go": ["gofmt"],
}
WORDS = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# A function that starts in the first column without `static` would be visible to other files.
PUBLIC = re.compile(r"^(?!static |struct |enum |class |template|using |constexpr |namespace |#|//)[A-Za-z_].*\(.*$", re.M)


def comments(text):
    return [line.strip() for line in text.splitlines() if line.strip().startswith("//")]


def check_layout(language, source, label):
    """Compare a source with what its language's formatter prints. Skip a formatter that is not installed."""
    command = FORMATTERS[language]
    if shutil.which(command[0]) and run(command, input=source.encode()) != source.encode():
        raise AssertionError(f"{label}: the layout differs from {Path(command[0]).name}")


def style(name):
    """Check that the four sources follow one layout and say the same things."""
    folder, spec = HERE / name, cases(name)
    parts = {language: split((folder / f"kernel.{language}").read_text()) for language in LANGUAGES}
    for language, (kernel, shell) in parts.items():
        path = folder / f"kernel.{language}"
        if comments(kernel) != comments(parts["slop"][0]):
            raise AssertionError(f"{path}: the comments differ from kernel.slop")
        if any("//" in line and not line.strip().startswith("//") for line in kernel.splitlines()):
            raise AssertionError(f"{path}: put each comment on its own line")
        public = PUBLIC.search(kernel) if language == "cpp" else None
        if public:
            raise AssertionError(f"{path}: mark this function static, since functions are private in the other three "
                                 f"languages and Clang inlines private ones better: {public[0]}")
        missing = set(spec.NAMES) - set(WORDS.findall(kernel))
        if missing:
            raise AssertionError(f"{path}: missing the shared names {sorted(missing)}")
        check_layout(language, path.read_text(), path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kernels", nargs="*", help="kernels to check (default: all)")
    parser.add_argument("--random", type=int, default=40, help="random inputs per kernel")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=JOBS, help="builds to run at once (default: KERNEL_JOBS or 2)")
    args = parser.parse_args()
    unknown = set(args.kernels) - set(names())
    if unknown:
        parser.error(f"unknown kernels: {', '.join(sorted(unknown))}")

    chosen = args.kernels or names()
    with ThreadPoolExecutor(args.jobs) as pool:
        # Finish the quick checks and the builds first, so a mistake shows up early.
        list(pool.map(style, chosen))
        list(pool.map(lambda name: translate(HERE / name / "kernel.slop"), chosen))
        for job in [pool.submit(program, name, kind) for name in chosen for kind in PROGRAMS]:
            job.result()
        for name, count in zip(chosen, pool.map(lambda name: check(name, args.random, args.seed), chosen)):
            print(f"{name}: {len(PROGRAMS)} programs agree with the model on {count} inputs", flush=True)


if __name__ == "__main__":
    main()
