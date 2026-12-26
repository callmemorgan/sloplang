"""Count what nine Slop tools and the programs next to them need for the same jobs.

    python -m benchmarks.apps.measure --work ~/slop-apps sawk sdiff

prints the new counts next to the saved ones. Build the tools first with `make apps` (and `make build/sts`). The first run
makes the inputs, about 500 MB, from one commit of this repository, so it needs the Git history. It measures one thing at
a time: `--study work` runs the 127 commands, `start` the smallest jobs, and `build` checks and builds each tool.

Instruction counts cover user space in every process and thread. They need Linux on x86-64 with hardware counters.
"""

import argparse
import csv
import io
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
from statistics import median
import subprocess
import sys
import tarfile
import tempfile

from benchmarks.blood.fixtures import generate
from .cases import APPS, PARTS, PROGRAMS, cases, smallest
from .report import SAVED, write


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INPUTS = "6b7f3853"  # The files that part B searches and compares. A new measurement keeps them.
SEED = 24017  # The Blood benchmark's own data.
WORKERS = {"sgrep", "sfd", "sdu", "rg", "fd"}  # Tools that use several workers unless told otherwise.
TEXT = {".py", ".slop", ".rs", ".go", ".cpp", ".h", ".c", ".md", ".toml", ".sh"}
STUDIES = ("work", "start", "build")


def git(*words):
    return subprocess.run(["git", "-C", ROOT, *words], check=True, capture_output=True).stdout


def prepare(work, typescript):
    """Make the counting tools and every input that is missing."""
    for tool, options in (("run", ["-static"]), ("calls", []), ("say", ["-static", "-nostdlib", "-fno-stack-protector"])):
        source, built = HERE / f"{tool}.c", work / tool
        if not built.exists() or built.stat().st_mtime < source.stat().st_mtime:
            # Renaming leaves the old file to a measurement that is still running.
            subprocess.run(["gcc", "-O2", *options, source, "-o", work / f"{tool}-{os.getpid()}"], check=True)
            (work / f"{tool}-{os.getpid()}").rename(built)
    (work / "home/.parallel").mkdir(parents=True, exist_ok=True)
    (work / "home/.parallel/will-cite").touch()  # Otherwise GNU parallel asks for a citation on every start.
    if not (work / "blood").exists():
        generate(work / "blood", large=True, seed=SEED)
    if not (work / "items.txt").exists():
        repository(work)
    if not (work / "made").exists():
        subprocess.run([sys.executable, HERE / "pairs.py", work, work / "made"], check=True)
    if typescript and not (work / "ts").exists():
        libraries(work, typescript)


def repository(work):
    tree = work / "repo"
    shutil.rmtree(tree, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(git("archive", INPUTS))) as files:
        files.extractall(tree, filter="tar")
    (tree / ".git").mkdir()  # So that both search tools obey the .gitignore files.
    files = sorted(path for path in tree.rglob("*") if path.is_file() and not path.is_symlink() and path.suffix in TEXT)
    (work / "all.txt").write_bytes(b"".join(path.read_bytes() for path in files))
    with open(work / "lines.csv", "w", newline="") as table, open(work / "lines.ndjson", "w") as rows, open(work / "lines.tsv", "w") as tabs:
        writer = csv.writer(table, lineterminator="\n")
        writer.writerow(["path", "line", "bytes", "text"])
        for path in files:
            name, kind = str(path.relative_to(tree)), path.suffix[1:]
            for i, line in enumerate(path.read_text(errors="replace").split("\n")[:-1], 1):
                if "\r" in line or "\0" in line:
                    continue
                size = len(line.encode())
                writer.writerow([name, i, size, line])
                rows.write(json.dumps({"path": name, "line": i, "bytes": size, "text": line, "tags": [kind, i % 2 == 0]}, ensure_ascii=False) + "\n")
                tabs.write(f"{name}\t{i}\t{size}\t{kind}\n")
    sizes = [(str(path.relative_to(tree)), path.suffix[1:], path.stat().st_size) for path in files]
    with open(work / "files.csv", "w", newline="") as table:
        writer = csv.writer(table, lineterminator="\n")
        writer.writerow(["path", "kind", "size"])
        writer.writerows(sizes)
    for side, commit in (("old", f"{INPUTS}~120"), ("new", INPUTS)):
        names = [name for name in sorted(git("ls-tree", "-r", "--name-only", commit, "compiler/").decode().split()) if name.endswith(".slop")]
        (work / f"compiler-{side}.slop").write_bytes(b"".join(git("show", f"{commit}:{name}") for name in names))
        (work / f"slopc-{side}.c").write_bytes(git("show", f"{commit}:bootstrap/snapshot/slopc.c"))
    shutil.copyfile(work / "slopc-new.c", work / "slopc-same.c")
    random = Random(3)
    lines = (work / "all.txt").read_bytes().splitlines(keepends=True)
    change = lambda line: random.choice([b"", line.rstrip(b"\n") + b" edited\n", b"new line\n" + line])
    (work / "all-edited.txt").write_bytes(b"".join(line if random.random() > .002 else change(line) for line in lines))
    (work / "empty").touch()
    (work / "nothing").mkdir(exist_ok=True)
    (work / "items.txt").write_text("".join(f"{name}\n" for name, _, _ in (sizes * 2)[:1000]))


def ordered(paths):
    """Sort as `ls` does in an English locale. The saved counts are for every second file in this order."""
    names = "".join(f"{path}\n" for path in paths)
    done = subprocess.run(["sort"], input=names, env={**os.environ, "LC_ALL": "en_US.UTF-8"}, capture_output=True, text=True, check=True)
    return [Path(name) for name in done.stdout.splitlines()]


def libraries(work, typescript):
    """Copy TypeScript's own library files and 3,000 of its small tests, and build the two Go programs in its module."""
    tests = typescript / "testdata/tests/cases/compiler"
    small = ordered(path for path in tests.iterdir() if path.suffix in (".ts", ".tsx"))[::2][:3000]
    groups = {"libs": ordered((typescript / "internal/bundled/libs").glob("*.d.ts")), "compiler": small}
    if len(small) != 3000 or not groups["libs"]:
        raise SystemExit(f"{typescript} doesn't hold TypeScript's tests and libraries")
    # An overlay adds the programs to the build and leaves the checkout alone.
    sources = {"parsebind": HERE / "parsebind.go", "graph": ROOT / "tools/ts/graph.go"}
    overlay = {"Replace": {str(typescript / f"cmd/slop-{name}/main.go"): str(path) for name, path in sources.items()}}
    (work / "overlay.json").write_text(json.dumps(overlay))
    for name in sources:
        subprocess.run(["go", "build", "-overlay", work / "overlay.json", "-o", work / name, f"./cmd/slop-{name}"], cwd=typescript, check=True)
    for group, files in groups.items():
        (work / "ts" / group).mkdir(parents=True)
        copies = [shutil.copyfile(path, work / "ts" / group / path.name) for path in files]
        (work / f"ts-{group}").write_text("".join(f"{path}\n" for path in copies))
    (work / "ts-dom").write_text(f"{work / 'ts/libs/lib.dom.d.ts'}\n")
    (work / "empty.ts").touch()
    (work / "empty-list").write_text(f"{work / 'empty.ts'}\n")


def patched(old, patch):
    """Apply a unified diff strictly. Each line it keeps or removes has to be at its stated place."""
    result, at, lines, i, bare = [], 0, patch.split(b"\n"), 2, set()
    while i < len(lines) - 1:
        start, _, count = lines[i].split()[1][1:].partition(b",")
        start = int(start) - (count != b"0")
        result += old[at:start]
        at, i = start, i + 1
        while i < len(lines) - 1 and not lines[i].startswith(b"@@"):
            kind, line = lines[i][:1], lines[i][1:]
            if kind in b" -":
                if old[at] != line:
                    raise ValueError("a line of the patch isn't in the old file")
                at += 1
            if kind in b" +":
                result.append(line)
            if kind == b"\\":  # The line before it ends its file without a newline.
                bare |= {b" ": {"old", "new"}, b"-": {"old"}, b"+": {"new"}}[lines[i - 1][:1]]
            i += 1
    result += old[at:]
    # Splitting leaves an empty piece after a final newline.
    return result[:-1] if bare == {"new"} else [*result, b""] if bare == {"old"} else result


def sources(app, root=ROOT):
    """Return every file that a tool is made of, from the lines that import modules."""
    found, todo = set(), [root / f"apps/{app}.slop"]
    while todo:
        path = todo.pop()
        if path not in found:
            found.add(path)
            todo += [root / f"{name.replace('.', '/')}.slop" for name in re.findall(r"(?m)^(?:pub )?use ([\w.]+)\.\{", path.read_text())]
    return found


class Bench:
    def __init__(self, work, tools, runs, scratch):
        self.work, self.tools, self.runs, self.scratch = work, tools, runs, scratch
        self.environment = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "HOME": str(work / "home"), "SHELL": "/bin/sh",
                            # With more threads, the work of Go's garbage collector depends on how busy the computer is. sts has one thread too.
                            "GOMAXPROCS": "1"}
        self.output = scratch / "output"

    def program(self, name, arguments):
        """Return a whole command. Only its first word is looked up, so `env LC_ALL=C gawk` finds gawk through PATH."""
        words = [*PROGRAMS[name], *arguments]
        path = shutil.which(words[0])
        if not path:
            raise SystemExit(f"{words[0]} isn't installed. Name the tools to measure, or install it.")
        return [path, *words[1:]]

    def once(self, command, folder, stdin="/dev/null", environment=None):
        done = subprocess.run([self.work / "run", folder / stdin, self.output, self.scratch / "errors", *command], cwd=folder,
                              env=environment or self.environment, capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(done.stderr.strip() or "cannot count instructions")
        row = json.loads(done.stdout)
        if row["counted"] != 1:
            raise SystemExit("the processor was counting something else at the same time")
        return row

    def answer(self, case, folder):
        data = self.output.read_bytes()
        if case.compare == "patch":
            old, new = ((folder / name).read_bytes().split(b"\n") for name in case.arguments[-2:])
            return patched(old, data) == new
        return {"lines": lambda: sorted(data.splitlines()), "first": lambda: data.split(b" ")[0], "exact": lambda: data}[case.compare]()

    def measure(self, case, command, wanted=None):
        """Run a command several times and return its costs and its answer."""
        folder, rows, same = self.work / case.folder, [], True
        for _ in range(self.runs):
            row = self.once(command, folder, case.stdin)
            answer = self.answer(case, folder), row["status"]
            wanted = answer if wanted is None else wanted
            same = same and answer == wanted
            rows.append(row)
        with open(folder / case.stdin) as stdin:
            calls = subprocess.run([self.work / "calls", *command], cwd=folder, env=self.environment, stdin=stdin, capture_output=True, check=True)
        user, system = (sum(row[kind] for row in rows) for kind in ("user", "system"))
        return {"instructions": [row["instructions"] for row in rows], "kernel": round(system / (user + system or 1), 2),
                "calls": json.loads(calls.stdout)["total"], "peak": median(row["peak"] for row in rows), "same": same}, wanted

    def job(self, case):
        app = str(self.tools / case.app)
        rows = {}
        rows[case.app], wanted = self.measure(case, [app, *case.arguments])
        if case.app in WORKERS:
            rows[f"{case.app} -j1"], _ = self.measure(case, [app, "-j1", *case.arguments], wanted)
        for name, arguments in case.others.items():
            command = self.program(name, arguments)
            rows[name], _ = self.measure(case, command, wanted)
            if name in WORKERS:
                rows[f"{name} -j1"], _ = self.measure(case, [command[0], "-j1", *command[1:]], wanted)
        return rows

    def start(self, case):
        rows = {}
        for name, command in {case.app: [str(self.tools / case.app), *case.arguments],
                              **{name: self.program(name, words) for name, words in case.others.items()}}.items():
            path = Path(command[0]).resolve()
            script = path.read_bytes()[:4] != b"\x7fELF"
            if script:
                size, loaded = path.stat().st_size, []
            else:
                subprocess.run(["strip", "-o", self.scratch / "stripped", path], check=True)
                size = (self.scratch / "stripped").stat().st_size
                listed = subprocess.run(["ldd", path], capture_output=True, text=True).stdout.splitlines()
                loaded = [Path(line.split("=>")[1].split()[0]) for line in listed if "=>" in line]
            own = [path.resolve().stat().st_size for path in loaded if path.name not in ("libc.so.6", "libm.so.6") and not path.name.startswith("ld-")]
            if name == case.app:
                shutil.copy(self.scratch / "stripped", self.scratch / "app")
                command[0] = str(self.scratch / "app")
            runs = sorted((self.once(command, self.work) for _ in range(5)), key=lambda row: row["instructions"])
            rows[name] = {"file": size, "libraries": sum(own), **{key: runs[2][key] for key in ("instructions", "exit", "private")}}
        return rows

    def build(self, app):
        """Count what a check and a build need. The Python that runs ./slop needs Z3 for the proofs."""
        source = f"apps/{app}.slop"
        environment = {**self.environment, "SLOPC": str(ROOT / "build/slopc"), "PYTHON": sys.executable, "PYTHONHASHSEED": "0", "CC": "/usr/bin/gcc"}
        check, make = ["./slop", "check", "--root", "."], ["./slop", "build", "--no-verify", "--root", ".", source, "-o", str(self.scratch / "built")]
        commands = {"check": (3, [*check, "--no-verify", source]), "build": (2, make), "clang": (2, make), "partial": (1, [*check, "--partial", "--json", source])}
        files = sources(app)
        row = {"lines": sum(len(path.read_text().splitlines()) for path in files), "files": len(files)}
        for name, (runs, command) in commands.items():
            costs = [self.once(command, ROOT, environment={**environment, "CC": "/usr/bin/clang"} if name == "clang" else environment) for _ in range(runs)]
            if any(cost["status"] for cost in costs):
                raise SystemExit(f"{' '.join(command)} failed: {(self.scratch / 'errors').read_text()[-300:]}")
            row[name] = median(cost["instructions"] for cost in costs)
        return row


def study(bench, kind, app, before, parts):
    """Measure one tool. Return its rows and, for each count, its name, the program, the count and the saved count."""
    if kind == "build":
        rows = bench.build(app)
        print(f"{app}: {rows['lines']:,} lines in {rows['files']} files")
        return rows, [(app, name, count, before.get(name)) for name, count in rows.items() if name not in ("lines", "files")]
    if kind == "start":
        rows = bench.start(next(case for case in smallest(bench.work) if case.app == app))
        return rows, [("start", who, row["instructions"], before.get(who, {}).get("instructions")) for who, row in rows.items()]
    rows, show = {}, []
    for case in cases(bench.work):
        if case.app == app and case.part in parts:
            name = f"{case.part} {case.name}"
            rows[name] = bench.job(case)
            for who, row in rows[name].items():
                old = before.get(name, {}).get(who)
                show.append((name, who + ("" if row["same"] else " (another answer)"), median(row["instructions"]), old and median(old["instructions"])))
    return rows, show


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("app", nargs="*", help="the tools to measure (default: all nine, or eight without --typescript)")
    parser.add_argument("--work", type=Path, required=True, help="a folder for the inputs, about 500 MB")
    parser.add_argument("--tools", type=Path, default=ROOT / "build", help="where the built Slop tools are (default: build)")
    parser.add_argument("--typescript", type=Path, help="the tsc folder of a TypeScript checkout, for sts. Needs Go 1.27")
    parser.add_argument("--study", choices=STUDIES, default="work")
    parser.add_argument("--parts", default=PARTS, help=f"which sets of commands to run, such as D (default: {PARTS})")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--save", action="store_true", help="replace the saved rows of these tools. Run benchmarks.apps.report next")
    options = parser.parse_args()
    if unknown := set(options.app) - set(APPS):
        parser.error(f"unknown tool: {', '.join(sorted(unknown))}")
    work = options.work.expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    prepare(work, options.typescript and options.typescript.expanduser().resolve())
    ready = (work / "ts-dom").exists()
    apps = options.app or [app for app in APPS if app != "sts" or ready]
    if "sts" in apps and not ready and options.study != "build":
        parser.error("sts needs --typescript")
    before, fresh = json.loads(SAVED.read_text())[options.study], {}
    with tempfile.TemporaryDirectory(dir=work) as scratch:
        bench = Bench(work, options.tools.resolve(), options.runs, Path(scratch))
        for app in apps:
            rows, show = study(bench, options.study, app, before[app], options.parts)
            fresh[app] = rows
            for name, who, new, old in show:
                print(f"{name:34} {who:36} {new / 1e6:12,.2f} M" + (f"  {new / old:7.3f} of the saved count" if old else ""), flush=True)
    if options.save:
        saved = json.loads(SAVED.read_text())  # Another run may have saved other tools in the meantime.
        for app, rows in fresh.items():
            saved[options.study][app] = {**saved["work"][app], **rows} if options.study == "work" else rows
        write(saved)


if __name__ == "__main__":
    main()
