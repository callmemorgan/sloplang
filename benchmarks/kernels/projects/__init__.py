"""Changes that span several files, for blind trials with tools.

Every folder here holds one project: the same small program in four languages,
split into the same files, and a Python model of what it prints. Its tasks/
folder holds the changes. A change names a request, a reference solution in
every language and an independent model of the new behavior. Some plant a bug
first and describe only what a user would notice.

The hidden tests are the change's own cases, the project's cases under the new
rules, and random inputs. The solutions only prove that a change can be made
in every language. No agent sees them, and their size is not a result.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from random import Random
import re
import shutil
import subprocess
import tempfile

from bootstrap.sources import compiler_path
from ..edits import LIMIT, THREAD
from ..suite import BUILD, CC, CXX, JOBS, LANGUAGES, ROOT, RUSTC, MATH_LIB, check_layout, library, version


HERE = Path(__file__).parent
RANDOM = 60  # Random inputs per change, the same ones for every language and every trial.
LONGEST = 8000  # Cut a compiler's output after this many characters.
SUFFIXES = {"slop": ("slop",), "rs": ("rs",), "cpp": ("cpp", "hpp"), "go": ("go",)}
PART = re.compile(r"=== (\S+)\n|<<<<<<<\n((?:.*\n)*?)=======\n((?:.*\n)*?)>>>>>>>\n")
# Programs that an agent wrote run without a network and can't see or change this computer's files.
SANDBOX = ["bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
           "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"] if shutil.which("bwrap") else []


def projects():
    return sorted(path.parent.name for path in HERE.glob("*/cases.py"))


def names():
    """Return every change as project/change."""
    return sorted(f"{path.parents[1].name}/{path.stem}" for path in HERE.glob("*/tasks/*.py"))


def base(project):
    return import_module(f"{__name__}.{project}.cases")


def load(name):
    return import_module(f"{__name__}.{name.replace('/', '.tasks.')}")


@cache
def untouched(project, language):
    return {path.name: path.read_text() for path in sorted((HERE / project / language).iterdir())}


def apply(files, reply, language):
    """Apply every edit that fits. Return the new files, the number of edits and a message for each one that failed."""
    if not reply.endswith("\n"):
        reply += "\n"
    if PART.sub("", reply).strip() or not PART.search(reply):
        return files, 0, ["This isn't a list of edits. Start with a line like === main." + language + " and give each edit in the form from the task.\n"]
    files, name, done, failures = dict(files), None, 0, []
    for part in PART.finditer(reply):
        if part[1]:
            name = part[1]
            continue
        old, new = part[2], part[3]
        found = files.get(name, "").count(old) if old else 0
        first = old.split("\n")[0]
        if name is None:
            failures.append(f"Name the file first, as in === main.{language}.\n")
        elif name in files and old and found == 1:
            files[name] = files[name].replace(old, new)
            done += 1
        elif name in files:
            failures.append(f"{name}: the old text matches {found} times:\n{first}\n" if old else f"{name}: the old text is empty, but the file exists.\n")
        elif old or not (re.fullmatch(rf"(apps/)?(\w+/)?\w+\.({'|'.join(SUFFIXES[language])})", name) and ("/" in name) == ("/" in min(files))
                         or "tests.tsv" in files and re.fullmatch(r"\w+\.tsv", name)):
            failures.append(f"There is no file named {name}.\n")
        else:
            files[name] = new
            done += 1
    return files, done, failures


def edited(files, reply, language):
    """Apply edits that all have to fit."""
    files, _, failures = apply(files, reply.lstrip("\n"), language)
    if failures:
        raise ValueError("".join(failures))
    return files


@cache
def source(name, language):
    """Return the files that an agent starts from."""
    files, planted = untouched(name.split("/")[0], language), getattr(load(name), "PLANTED", None)
    return edited(files, planted[language], language) if planted else files


@cache
def tests(name, count=RANDOM, seed=1):
    """Return the hidden tests. The change's own cases come first, because a failure reports the first one."""
    task, rng = load(name), Random(f"{name} {seed}")
    inputs = [*task.CASES.values(), *base(name.split("/")[0]).CASES.values(), *(task.random_case(rng) for _ in range(count))]
    return [(data, text.encode(), status) for data in dict.fromkeys(inputs) for text, status in [task.model(data)]]


def lay_out(files, language, folder):
    folder.mkdir(exist_ok=True)
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    if language == "go":
        (folder / "go.mod").write_text("module project\n\ngo 1.27\n")


def build(files, language, entry=""):
    """Build one version. Return the compiler's messages and the program. Reuse earlier results.

    A Slop program can name an entry file. Its imports then start at the folder that holds everything.
    """
    options = ["--no-verify", *(["--file", entry, "--root", "."] if entry else ["--file", "main.slop"])]
    units = sorted(name for name in files if name.endswith(".cpp"))
    command = {"slop": [*CC, "-std=c11", "-O1", "-w", "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-", *MATH_LIB, "-o", "program"],
               "rs": [*RUSTC, "--edition=2024", "-o", "program", "main.rs"],
               "cpp": [*CXX, "-std=c++23", "-O0", "-Wall", "-Wextra", "-Werror", "-o", "program", *units],
               "go": ["go", "build", "-o", "program", "."]}[language]
    key = sha256(repr((sorted(files.items()), command + ([entry] if entry else []), version(command[:1], "version" if language == "go" else "--version"))).encode())
    if language == "slop":
        key.update(compiler_path().read_bytes())
        for path in [*sorted((ROOT / "bootstrap").glob("*.h")), *library()]:
            key.update(path.read_bytes())
    path = BUILD / f"project-{language}-{key.hexdigest()[:20]}"
    if not path.is_dir():
        BUILD.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BUILD) as work:
            folder = Path(work) / "made"
            lay_out(files, language, folder)
            translated, message = None, b""
            if language == "slop":
                done = subprocess.run([compiler_path(), *options], cwd=folder, capture_output=True, timeout=60)
                translated, message = done.stdout, done.stderr if done.returncode else b""
            if not message:
                done = subprocess.run(list(map(str, command)), input=translated, cwd=folder, capture_output=True, timeout=300)
                message = (done.stderr or b"unknown error\n") if done.returncode else b""
                if message and language == "slop":
                    raise RuntimeError(f"the C compiler rejected Slop's translation: {message.decode()}")
            text = message.decode(errors="replace").replace(f"{folder}/", "")
            (folder / "message").write_text(text if len(text) <= LONGEST else text[:LONGEST] + "\n(the rest is cut)\n")
            try:
                folder.rename(path)
            except OSError:
                pass  # Another run finished the same build first.
    return (path / "message").read_text(), path / "program"


def attempt(files, language, checks, entry=""):
    """Return the message that a submission produces, or an empty string. Keep the verdict next to the build."""
    message, path = build(files, language, entry)
    if message:
        return message
    saved = path.with_name(f"verdict-{sha256(repr(checks).encode()).hexdigest()[:16]}")
    if not saved.exists():
        saved.write_text(judge(path, checks))
    return saved.read_text()


def unescaped(field):
    """Read one field of a test."""
    return re.sub(rb"\\(x[0-9a-fA-F]{2}|.)", lambda found: bytes([int(found[1][1:], 16)]) if len(found[1]) == 3 else
                  {b"n": b"\n", b"r": b"\r", b"t": b"\t"}.get(found[1], found[1]), field.encode())


def launch(path, args, data):
    """Run a program without a network or any files. Return None if it takes too long."""
    sandbox = [*SANDBOX, "--ro-bind", path, "/tmp/program", "/tmp/program"] if SANDBOX else [path]
    try:
        return subprocess.run([*LIMIT, *sandbox, *args], input=data, capture_output=True, timeout=20)
    except subprocess.TimeoutExpired:
        return None


def judge(path, checks):
    """Run a program on each input, with arguments if a test has any. Describe the first wrong answer."""
    for data, output, status, *args in checks:
        wanted = (f"arguments {args!r}\n" if args else "") + f"input {data.decode('latin-1')!r}\nexpected {output.decode('latin-1')!r} and exit status {status}\n"
        done = launch(path, args, data)
        if done is None:
            return f"{wanted}received no answer within 20 seconds\n"
        # The sandbox reports a crash as 128 plus the signal. No program here exits with such a status by itself.
        if (done.stdout, done.returncode) != (output, status):
            received = THREAD.sub(r"\1", (done.stdout + done.stderr).decode("latin-1"))
            return f"{wanted}received {received!r} and exit status {done.returncode}\n"
    return ""


def check_project(project, language, count, seed):
    """Compare the untouched project with its model."""
    spec, rng, files = base(project), Random(f"{project} {seed}"), untouched(project, language)
    inputs = [*spec.CASES.values(), *(spec.random_case(rng) for _ in range(count))]
    failure = attempt(files, language, [(data, text.encode(), status) for data in inputs for text, status in [spec.model(data)]])
    if failure:
        raise AssertionError(f"{project}, {language}: {failure}")
    neat(files, language, project)
    return len(inputs)


def neat(files, language, label):
    for name, text in files.items():
        check_layout(language, text, f"{label}, {name}")


def check(name, language, count, seed):
    """Prove that the reference solution works, and that the starting files do not."""
    before, checks = source(name, language), tests(name, count, seed)
    message, _ = build(before, language)
    if message:
        raise AssertionError(f"{name}, {language}: the starting files don't compile:\n{message}")
    if not attempt(before, language, checks):
        raise AssertionError(f"{name}, {language}: the starting files already pass")
    after = edited(before, load(name).SOLUTION[language], language)
    failure = attempt(after, language, checks)
    if failure:
        raise AssertionError(f"{name}, {language}: the solution fails:\n{failure}")
    neat(before, language, f"{name}, starting files")
    neat(after, language, f"{name}, solution")
    return len(checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="projects or changes to check (default: all)")
    parser.add_argument("--language", choices=LANGUAGES, help="check one language only")
    parser.add_argument("--random", type=int, default=RANDOM, help=f"random inputs (default: {RANDOM})")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    pairs = [(name, language) for name in args.names or [*projects(), *names()] for language in ([args.language] if args.language else LANGUAGES)]
    with ThreadPoolExecutor(JOBS) as pool:
        for (name, language), count in zip(pairs, pool.map(lambda pair: (check if "/" in pair[0] else check_project)(*pair, args.random, args.seed), pairs)):
            print(f"{name}, {LANGUAGES[language]}: " + (f"the solution passes {count} tests, and the starting files don't" if "/" in name else
                                                       f"the project agrees with its model on {count} inputs"), flush=True)
