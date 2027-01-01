"""Show functions and types by name, wherever they are in a project, with what they use and what's nearby."""

import argparse
import contextlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

if os.name == "nt":
    import msvcrt
    from lab import win_files
else:
    import fcntl

import cover
from mcp_server import Project, Tools
from names import Problem, below
from rename import repository

# What a file for --seen starts with. Nothing else is ever overwritten.
MARK = "slop focus has shown these"
START = '{"about": ' + json.dumps(MARK)
HINTS = (("Pass file to choose one", "Pass --file to choose one"), (", which slop_outline shows", ""), ("Pass --root to choose where imports start", "Choose where imports start with --root"))
# One project hardly ever has more folders than this.
MANY = 20_000


class Memory:
    """What earlier commands have shown, in a file that only this tool writes."""

    def __init__(self, name):
        self.name = name
        if os.name == "nt":
            file = win_files.regular(name, update=True)
        else:
            file = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NONBLOCK, 0o666)
        if not stat.S_ISREG(os.fstat(file).st_mode):
            os.close(file)
            raise self.problem()
        self.file = os.fdopen(file, "r+b")
        with self.locked():
            self.kept = self.read()

    @contextlib.contextmanager
    def locked(self):
        """Two commands at once would otherwise read half a file, or forget what the other one has shown."""
        if os.name == "nt":
            # All writers lock the same byte, including when the file is empty.
            self.file.seek(0)
            msvcrt.locking(self.file.fileno(), msvcrt.LK_LOCK, 1)
        else:
            fcntl.flock(self.file, fcntl.LOCK_EX)
        try:
            yield
        finally:
            self.file.flush()
            if os.name == "nt":
                self.file.seek(0)
                msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self.file, fcntl.LOCK_UN)

    def read(self):
        """The version of each signature or import, by project, file and name."""
        self.file.seek(0)
        text = self.file.read()
        try:
            kept = json.loads(text or b'{"about": "", "seen": []}')
            if (kept["about"] == MARK or not text) and all(len(row) == 4 and all(isinstance(part, str) for part in row) for row in kept["seen"]):
                return {tuple(row[:3]): row[3] for row in kept["seen"]}
        except (ValueError, KeyError, TypeError):
            if START.encode()[:len(text)] == text[:len(START)]:
                # A full disk cut it short. Showing everything again is always right.
                return {}
        raise self.problem()

    def problem(self):
        return Problem("usage", f"{self.name} isn't a file that slop focus made. Choose another one for --seen")

    def add(self, shown):
        """Remember more, also what another command has added in the meantime."""
        with self.locked():
            rows = [[*key, value] for key, value in {**self.read(), **shown}.items()]
            text = START + ', "seen": [\n' + ",\n".join(map(json.dumps, rows)) + "\n]}\n"
            self.file.seek(0)
            self.file.truncate()
            self.file.write(text.encode())


def large(folder):
    """Whether a folder is too large to be a project, such as a home folder. A repository never is."""
    if any(os.path.lexists(above / ".git") for above in (Path(folder), *Path(folder).parents)):
        return False
    for count, (parent, inner, _) in enumerate(os.walk(folder)):
        inner[:] = [name for name in inner if not name.startswith(".")
                    and not (os.name == "nt" and win_files.reparse(os.path.join(parent, name)))]
        if count > MANY:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(prog="slop focus", description=__doc__)
    parser.add_argument("names", metavar="NAME", nargs="+", help="a function or type, or Owner.name for a variant or field. The end of a file's path can come first, such as eval.slop.split")
    parser.add_argument("--file", metavar="FILE", help="only look in this file")
    parser.add_argument("--root", metavar="DIR", help="the project (default: the current folder, or the repository of a --file that's somewhere else)")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to use")
    parser.add_argument("--callers", action="store_true", help="also list what uses each one")
    parser.add_argument("--suite", metavar="FILE", help="also run these tests and list the branches that none of them reach")
    parser.add_argument("--no-context", action="store_true", help="leave out what they use and what's nearby")
    parser.add_argument("--seen", metavar="FILE",
                        help="don't repeat signatures, types and imports that earlier commands with this file have shown, unless they changed. Use a new file for each session (default: $SLOP_FOCUS_SEEN)")
    parser.add_argument("--include-seen", action="store_true", help="repeat them this time")
    parser.add_argument("--compact", action="store_true", help="changes nothing here, because this view is always compact")
    parser.add_argument("--json", action="store_true", help="print one JSON object, which always has everything")
    args = parser.parse_args()
    cover.handle_signals()
    tools = None
    try:
        if sys.stdout is None:
            raise Problem("usage", "standard output must be open")
        # The compiler can be somewhere without a library. Then take the one of this tool.
        std = args.std_root or (None if os.path.exists(os.path.join(cover.library(None), "core.slop")) else str(cover.ROOT / "std"))
        # With one name alone, there may be no project here. Then it's one of the compiler's.
        root, alone, far = args.root, os.environ.pop("SLOP_FOCUS_ELSE", None), False
        if root is None:
            here = os.path.realpath(".")
            path, root, far = args.file and os.path.realpath(args.file), here, large(here)
            if path and os.path.isfile(path) and (far or below(path, here) is None):
                root, far = repository(path), False
            elif far and not alone:
                raise Problem("usage", "this folder is too large to be one project. Choose one with --root")
        project = Project(root, std)
        # Paths in the arguments start where the command runs, and names of files that are unique can stay short.
        try:
            file, suite = (path and os.path.relpath(os.path.realpath(path), project.root) if path and os.path.exists(path) else path for path in (args.file, args.suite))
        except ValueError:
            raise Problem("outside_root", "the file and suite must be on the project's drive") from None
        memory, given = None, args.seen or os.environ.get("SLOP_FOCUS_SEEN")
        if given and not args.json:
            try:
                memory = Memory(given)
            except (Problem, OSError) as error:
                if args.seen:
                    raise
                print(f"slop focus: SLOP_FOCUS_SEEN doesn't work, so this shows everything. {error if isinstance(error, Problem) else f'{given}: {error.strerror}'}", file=sys.stderr)
        tools = Tools(project)
        tools.hints = HINTS
        tools.begin()
        os.chdir(project.root)
        if far:
            print("slop focus: this folder is too large to be one project, so this looks in Slop's own compiler. Add --root . to search here anyway", file=sys.stderr, flush=True)
        else:
            project.look()
        if alone and (far or not project.now[False]):
            command = [project.compiler, "--project", str(cover.ROOT), "--focus", *sys.argv[1:]]
            if os.name == "nt":
                return subprocess.run(command).returncode
            os.execv(project.compiler, command)
        tools.seen = {key[1:]: value for key, value in memory.kept.items() if key[0] == project.root} if memory else {}
        parts, data = tools.focus(args.names, file, not args.no_context, args.callers, suite)
        text = json.dumps(project.short(data), ensure_ascii=False, separators=(",", ":")) if args.json else tools.focused(parts, args.include_seen)
        sys.stdout.buffer.write(text.encode(errors="surrogateescape") + b"\n")
        sys.stdout.flush()
        if memory:
            # Only now is it certain that somebody got the answer.
            memory.add({(project.root, *key): value for key, value in tools.shown.items()})
    except Problem as problem:
        message = tools.said(problem) if tools else str(problem)
        if args.json:
            print(json.dumps({"error": problem.code, "message": message}), file=sys.stderr)
        else:
            print(f"slop focus: {message}", file=sys.stderr)
        return 2 if problem.code == "usage" else 1
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        return 141
    except OSError as error:
        # If the answer couldn't be written, Python mustn't try again at the end.
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        print(f"slop focus: {error.filename + ': ' if error.filename else ''}{error.strerror}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
