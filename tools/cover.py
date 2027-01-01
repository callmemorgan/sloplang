"""Show which branches of your programs the tests in a suite run, and which ones no test reaches."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import contextlib
import gc
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace

from names import CLAUSES, MESSAGES, QUOTED, Binding, File, Node, Problem, Program, below
from rename import ROOT, compiler, complain, deliver, shown

BUILDERS = 4
# Start another tool without code from the project. See find_python in the launcher. No tool here needs a package.
if os.name == "nt":
    from lab import win32, win_files
    from tools import win_job

    PYTHON = [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "tools/windows_cli.py"), "--script"]
    LAUNCHER = os.environ.get("SLOP_LAUNCHER") or win32.native("slop")
    INTERRUPTS = signal.SIGTERM, signal.SIGINT, signal.SIGBREAK
else:
    PYTHON = [sys.executable, "-E", "-s", *(["-B"] if sys.dont_write_bytecode else [])]
    LAUNCHER = str(ROOT / "slop")
    INTERRUPTS = signal.SIGTERM, signal.SIGHUP, signal.SIGINT
STATUS = {"PASS": "passed", "FAIL": "failed", "CRASH": "crashed", "TIMEOUT": "timed out"}
ESCAPE = re.compile(rb"\\(x[0-9a-fA-F]{2}|.)")
VERDICT = re.compile(r"(PASS|FAIL|CRASH|TIMEOUT|OUTPUT LIMIT|ERROR) ([\w.-]+)(?:  .*)?", re.ASCII)
FUNCTION = re.compile(rb"^SL_LOCAL [^\n;]*\) \{\n.*?(?=^SL_LOCAL |^int main\()", re.M | re.S)
# Nothing in these runs.
UNUSED = CLAUSES | {"ghost"}
OPENING = re.compile(rb"(?://[^\n]*|[^{/]|/(?!/))*\{")
ASKED = re.compile(rb"if \((try_t_\d+\.tag == 2)\) \{")
# Every test has its own file with one byte for each branch. The program maps that file, so the bytes
# are there no matter how it ends. Writing a byte is all that differs from a normal build.
RECORD = b"""
#include <stdbool.h>
#include <stddef.h>
#ifdef _WIN32
#include <windows.h>
extern const wchar_t slop_cover_file[];
#else
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
extern const char slop_cover_file[];
#endif
static unsigned char *slop_cover_bytes;
__attribute__((constructor)) static void slop_cover_open(void) {
    const size_t size = %d;
#ifdef _WIN32
    HANDLE file = CreateFileW(slop_cover_file, GENERIC_READ | GENERIC_WRITE, 0, NULL,
                              OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    HANDLE map = file == INVALID_HANDLE_VALUE ? NULL : CreateFileMappingW(file, NULL, PAGE_READWRITE, 0, 0, NULL);
    void *bytes = map ? MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, size) : NULL;
    if (map) CloseHandle(map);
    if (file != INVALID_HANDLE_VALUE) CloseHandle(file);
    if (!bytes) {
        fputs("slop cover: cannot record this test\\n", stderr);
        _Exit(125);
    }
#else
    int file = open(slop_cover_file, O_RDWR | O_CLOEXEC);
    void *bytes = file < 0 ? MAP_FAILED : mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, file, 0);
    if (bytes == MAP_FAILED) {
        static const char text[] = "slop cover: cannot record this test\\n";
        if (write(2, text, sizeof(text) - 1)) {}
        _exit(125);
    }
    close(file);
#endif
    slop_cover_bytes = bytes;
    __atomic_store_n(slop_cover_bytes, 1, __ATOMIC_RELAXED);
}
static inline void slop_cover_hit(size_t n) {
    if (!__atomic_load_n(slop_cover_bytes + n, __ATOMIC_RELAXED)) __atomic_store_n(slop_cover_bytes + n, 1, __ATOMIC_RELAXED);
}
static inline bool slop_cover_test(size_t n, bool yes) { slop_cover_hit(n + !yes); return yes; }
"""


def git_program():
    return win32.executable("git") if os.name == "nt" else "git"


def verdicts(result, names):
    """Read one verdict per requested test. Only LF starts another record."""
    output = result.stdout.decode(errors="replace").removesuffix("\n")
    *lines, summary = (line.removesuffix("\r") for line in output.split("\n"))
    status = {}
    for line in lines:
        match = VERDICT.fullmatch(line)
        if not match or match[2] in status:
            raise Problem("run", "the test runner returned inconsistent results")
        status[match[2]] = STATUS.get(match[1], match[1].lower()), line
    passed = sum(state == "passed" for state, _ in status.values())
    unchanged = sum(line == f"PASS {name}  unchanged" for name, (_, line) in status.items())
    expected = f"{passed}/{len(names)} passed" + (f", {unchanged} unchanged" if unchanged else "")
    code = 2 if any(state == "error" for state, _ in status.values()) else int(passed < len(names))
    if status.keys() != set(names) or summary != expected or result.returncode != code:
        raise Problem("run", result.stderr.decode(errors="replace").strip() or "the test runner returned inconsistent results")
    return status


def declared(root):
    for node in root.kids:
        yield node.kids[0] if node.kind == "public" else node


def worded(error):
    """What the compiler says is wrong. For a syntax error, that's only what it expected."""
    text = MESSAGES.get(error["message"], error["message"])
    return "expected " + text if error.get("category") == "syntax" and not text.startswith("expected") else text


def unescape(match):
    return bytes.fromhex(match[1][1:].decode()) if len(match[1]) > 1 else {b"n": b"\n", b"r": b"\r", b"t": b"\t"}.get(match[1], match[1])


class Branch:
    """One way that a program can go, and the tests that take it."""

    def __init__(self, file, function, kind, way, node, *parts):
        self.file, self.function, self.kind, self.way, self.node = file, function, kind, way, node
        # A change in one of these parts of the source can change the branch.
        self.parts = [(part.start, part.end) for part in parts]
        self.measured, self.tests = False, []

    @property
    def key(self):
        return self.file.path, self.node.start, self.node.end, self.kind, self.way


class Mark:
    """A place where the program records something. Its branches have consecutive numbers from `id` on.

    The form says how: "test" passes a condition through a function, "inside" puts a call at the start
    of a block, and "around" and "wrapped" make a block. It is None if the compiler refuses the mark.
    """

    def __init__(self, id, node, form, branches):
        self.id, self.node, self.form, self.branches = id, node, form, branches


class Build:
    """One program of the suite, with marks in a copy of its source."""

    def __init__(self, suite, source):
        self.suite, self.source, self.marks, self.asks, self.count = suite, source, {}, {}, 1
        root = os.path.realpath(suite.root)
        self.program = Program(suite.compiler, root, suite.std)
        self.files = [File(row["path"], Path(row["path"]).read_bytes()) for row in self.modules()]
        trees = {file.path: self.program.tree(file.source, file.path)[0] for file in self.files}
        # A mark in a locked package would break its lock, so it stays as it is. It can also be next to the root.
        locks = self.program.locks(root)
        self.locked, self.place = locks.files() if locks else {}, os.path.join("root", os.path.basename(root) or "root")
        self.labels, self.specified = {path: self.copy(path) for path in self.locked}, self.contracts()
        for file in self.files:
            if file.path in self.locked:
                suite.locked[file.path] = locks.holding(file.path).name
                continue
            standard = self.program.standard(file.path)
            label = below(file.path, suite.std if standard else root)
            if label is None:
                raise Problem("unsupported", f"{shown(file.path)} is outside {shown(root)}. Pass --root with a folder that contains it")
            self.labels[file.path] = os.path.join("std", label) if standard else self.copy(file.path)
            if not standard or suite.library:
                self.marks[file.path] = []
                self.read(file, trees[file.path])
        self.any = "zq"
        while any(self.any.encode() in file.source for file in self.files):
            self.any += "q"

    def copy(self, path):
        """Where the copy of a file goes, next to the copies of the others."""
        return os.path.normpath(os.path.join(self.place, os.path.relpath(path, self.program.root)))

    def compile(self, file, root, std, *options):
        command = [self.suite.compiler, "--json", "--no-verify", "--file", file, "--root", root, *options]
        if self.suite.found:
            command += ["--std-root", std]
        result = self.suite.commands.run(command)
        if not result.returncode:
            return result.stdout, None
        try:
            error = json.loads(result.stderr)
        except ValueError:
            raise Problem("unsupported", result.stderr.decode(errors="replace").strip()
                          or f"the compiler exited with {result.returncode}") from None
        return None, error

    def modules(self):
        """The files of a program that compiles."""
        for options in ((), ("--module-map",)):
            output, error = self.compile(self.source, self.suite.root, self.suite.std, *options)
            if error:
                path = error.get("file", self.source)
                file = File(os.path.realpath(path), Path(path).read_bytes())
                raise Problem("does_not_compile", worded(error), file, error["start"], error["end"])
        rows = json.loads(output)["modules"]
        for row in rows:
            if os.name == "nt":
                row["path"] = os.path.realpath(row["path"])
            if "\ufffd" in row["path"] and not os.path.exists(row["path"]):
                raise Problem("unsupported", f"the name of {row['path']} is not UTF-8")
        return rows

    def imports(self):
        """The paths of all imported files under the root, as the imports spell them."""
        for file in self.files:
            for node in self.program.tree(file.source, file.path)[0].kids if file.path not in self.locked else ():
                if node.kind == "use" and node.kids[0].kids[0].text != "std":
                    yield os.path.join(self.program.root, *(part.text for part in node.kids[0].kids)) + ".slop"

    # Finding branches

    def mark(self, file, node, form, *branches):
        self.marks[file.path].append(Mark(self.count, node, form, branches))
        self.count += 2

    def body(self, file, node, *branches):
        # An expression can go on after a line break if it's in parentheses, but not if it's in a block.
        lines = b"\n" in file.source[node.start:node.end]
        self.mark(file, node, "inside" if node.kind == "block" else "wrapped" if lines else "around", *branches)

    def contracts(self):
        """Where the functions are that only contracts use. They never run."""
        program = Program(self.suite.compiler, self.program.root, self.suite.std, trees=self.program.trees, chosen=True)
        try:
            program.find(self.source)
            program.resolve()
        except Problem:
            # Renaming is stricter than the compiler. Then these functions count as never called.
            return set()
        uses = []
        for module in program.modules.values():
            for item, _ in module.declarations():
                owner, waiting = (module.path, item.kids[0].start), [(kid, False) for kid in item.kids[1:]]
                while waiting:
                    node, contract = waiting.pop()
                    contract = contract or node.kind in UNUSED or node.kind == "where"
                    found = module.table[node.index] if node.kind == "NAME" else None
                    if isinstance(found, Binding) and found.kind == "function":
                        uses.append((owner, (found.module.path, found.leaf.start), contract))
                    waiting += [(kid, contract) for kid in node.kids]
        found = {used for _, used, contract in uses if contract}
        while more := {used for owner, used, _ in uses if owner in found} - found:
            found |= more
        while run := {used for owner, used, contract in uses if used in found and not contract and owner not in found}:
            found -= run
        return found

    def read(self, file, root):
        for function in declared(root):
            name = function.kids[0].text if function.kind == "function" else None
            if not name:
                continue
            if (file.path, function.kids[0].start) in self.specified:
                self.suite.specified.add(name)
                continue
            self.body(file, function.kids[-1], Branch(file, name, "function", "call", function, function))
            bodies = [(function.kids[-1], self.marks[file.path][-1])]
            while bodies:
                body, entry = bodies.pop()
                # Every node comes after its parts, like in the C. Contracts don't run.
                waiting, nodes = [body], []
                while waiting:
                    node = waiting.pop()
                    nodes.append(node)
                    if node.kind != "lambda":
                        waiting += [kid for kid in node.kids if kid.kind not in UNUSED]
                asked, known = [], {}
                for node in reversed(nodes):
                    if id(node) not in known:
                        known[id(node)] = self.branch(file, name, node)
                        if node.kind == "lambda":
                            # The C has a function of its own for a lambda, so its question marks need a mark there.
                            self.body(file, node.kids[-1])
                            bodies.append((node.kids[-1], self.marks[file.path][-1]))
                    asked += known[id(node)]
                if asked:
                    self.asks[entry.id] = entry, asked
                elif not entry.branches:
                    self.marks[file.path].remove(entry)

    def branch(self, file, name, node):
        """Mark the branches of a node. Those of a question mark are only marked in the C, so return them."""
        kids = node.kids
        if node.kind == "branch":
            yes, no = Branch(file, name, "if", "then", node, *kids[:2]), Branch(file, name, "if", "else", node, kids[0], *kids[2:])
            self.mark(file, kids[0], "test", yes, no)
        elif node.kind == "loop":
            self.mark(file, kids[0], "test", Branch(file, name, "while", "body", node, node))
        elif node.kind == "range_loop":
            # The tree lists the statements of a loop, but not the block around them.
            head = max(kid.end for kid in kids if kid in kids[:3] or kid.kind == "invariant")
            block = Node("block", OPENING.match(file.source, head).end() - 1, node.end, [])
            self.body(file, block, Branch(file, name, "for", "body", node, node))
        elif node.kind == "match":
            for arm in kids[1:]:
                self.body(file, arm.kids[-1], Branch(file, name, "match", "arm", arm, arm))
        elif node.kind == "try":
            self.count += 2
            return [(self.count - 2, [Branch(file, name, "try", way, node, node) for way in ("ok", "error")])]
        return []

    # Writing the marks

    def write(self, file):
        """The source with every mark, and how to get from a byte in it to the original."""
        rows = []
        for mark in self.marks.get(file.path, ()):
            node, hit = mark.node, f" {self.any}m({mark.id})\n".encode()
            if mark.form == "inside":
                rows.append((node.start + 1, 1, 0, hit))
            elif mark.form:
                before, after = {"test": (f"{self.any}b({mark.id},".encode(), b")"), "around": (b"{" + hit, b" }"),
                                 "wrapped": (b"{" + hit + b"(", b") }")}[mark.form]
                # Of two marks at one place, the longer part of the source is around the shorter one.
                rows += [(node.start, 1, -node.end, before), (node.end, 0, -node.start, after)]
        pieces, places, last, size = [], [], 0, 0
        for offset, _, _, text in sorted(rows, key=lambda row: row[:3]):
            pieces += [file.source[last:offset], text]
            size += offset - last + len(text)
            places.append((size, offset))
            last = offset
        helpers = (f"\nfn {self.any}m(n:usize)->Unit !{{}} = ()\nfn {self.any}b(n:usize,yes:Bool)->Bool !{{}} = yes\n").encode()
        return b"".join([*pieces, file.source[last:], helpers if rows else b""]), places

    def original(self, file, places, offset):
        """A byte of the original source. Every mark counts as the place where it was put."""
        end, start = 0, 0
        for size, place in places:
            if size > offset:
                return min(start + offset - end, place)
            end, start = size, place
        return min(start + offset - end, len(file.source))

    def instrument(self, folder):
        """Generate C for the marked copy. Leave out the marks that the compiler refuses."""
        copies, root = {}, os.path.join(folder, self.place)
        for part in (root, os.path.join(folder, "std")):
            os.makedirs(part)
        for path, label in self.labels.items():
            copies[path] = os.path.join(folder, label)
            os.makedirs(os.path.dirname(copies[path]), exist_ok=True)
        for path, source in self.locked.items():
            Path(copies[path]).write_bytes(source)
        for spelled in self.imports():
            # An import can lead to a file through a link.
            copy = os.path.join(root, os.path.relpath(spelled, self.program.root))
            if spelled not in copies and os.path.realpath(spelled) in copies and not os.path.lexists(copy):
                real = copies[os.path.realpath(spelled)]
                if os.name == "nt":
                    if os.path.normcase(real) == os.path.normcase(copy):
                        continue
                    raise Problem("unsupported", f"cannot measure a linked import on Windows: {shown(spelled)}")
                os.makedirs(os.path.dirname(copy), exist_ok=True)
                os.symlink(real, copy)
        files = {file.path: file for file in self.files}
        paths, places, changed = {copy: path for path, copy in copies.items()}, {}, files
        std = os.path.join(folder, "std") if self.suite.library else self.suite.std
        while True:
            for path in changed:
                text, places[path] = self.write(files[path])
                Path(copies[path]).write_bytes(text)
            code, error = self.compile(copies[os.path.realpath(self.source)], root, std)
            if code:
                return code
            name = error.get("file")
            path = paths.get(os.path.realpath(name) if os.name == "nt" and name else name, "")
            start, end = (self.original(files[path], places[path], error[side]) for side in ("start", "end")) if path else (0, 0)
            refused = self.refused(path, start, end)
            if not refused:
                raise Problem("unsupported", f"cannot measure {shown(self.source)}: {worded(error)}", files.get(path), start, end)
            for mark in refused:
                mark.form = None
            changed = [path]

    def refused(self, path, start, end):
        """The marks that an error is about: the smallest one around it, or else all those in the same function."""
        marks = [mark for mark in self.marks.get(path, ()) if mark.form]
        around = [mark for mark in marks if mark.node.start <= start and end <= mark.node.end]
        if around:
            return [min(around, key=lambda mark: mark.node.end - mark.node.start)]
        functions = [mark.branches[0].node for mark in self.marks.get(path, ()) if mark.branches and mark.branches[0].kind == "function"]
        near = next((node for node in functions if node.start <= start <= node.end), None)
        return [mark for mark in marks if near and near.start <= mark.node.start <= near.end]

    def generate(self, folder):
        """C that records every branch, and the numbers of the branches it can record."""
        code = self.instrument(folder)
        found = {}
        for marks in self.marks.values():
            for mark in marks:
                if mark.form:
                    found.update({mark.id + index: branch for index, branch in enumerate(mark.branches)})
        # The first mark in a C function is the one at its start.
        entered = re.compile(self.any.encode() + rb"m\(\(\(size_t\)(\d+)\)\);")

        # The compiler leaves out functions that a program can't reach.
        written = {int(id) for id in entered.findall(code)}
        for id, (entry, asked) in self.asks.items():
            if entry.form and id not in written:
                found.update({id + index: branch for id, pair in asked for index, branch in enumerate(pair)})

        def function(match):
            text = match[0]
            entry = entered.search(text)
            asked = self.asks.get(int(entry[1]), (None, ()))[1] if entry else ()
            # The C asks for the tag of each result in the order in which the source has its question marks.
            if not asked or len(ASKED.findall(text)) != len(asked):
                return text
            ids = iter(asked)

            def ask(match):
                id, branches = next(ids)
                found.update({id: branches[0], id + 1: branches[1]})
                return b"if (!slop_cover_test(%d, !(%s))) {" % (id, match[1])
            return ASKED.sub(ask, text)
        code = FUNCTION.sub(function, code)
        for type, name, inputs, call in ((b"void", b"m", b"size_t v_n", b"hit(v_n)"),
                                         (b"bool", b"b", b"size_t v_n, bool v_yes", b"test(v_n, v_yes)")):
            head = rb"SL_LOCAL %s slop_body_\d+_%s\(%s\) \{\n" % (type, self.any.encode() + name, re.escape(inputs))
            code = re.sub(head, lambda match, call=call: match[0] + b"slop_cover_" + call + b";\n", code)
        head = code.index(b"SL_LOCAL ") if b"SL_LOCAL " in code else code.index(b"int main(")
        head = code.rindex(b"\n", 0, head) + 1
        return code[:head] + RECORD % self.count + code[head:], found

    def branches(self):
        for marks in self.marks.values():
            for mark in marks:
                yield from mark.branches
        for _, asked in self.asks.values():
            for _, pair in asked:
                yield from pair


class Commands:
    """Long commands that clean up when they're told to stop. A signal or an error in one thread has to stop those of all threads.

    They put their temporary files in the folder, if there is one.
    """

    def __init__(self, folder=None):
        self.lock, self.stopped, self.running, self.folder = threading.Lock(), False, set(), folder

    def run(self, command, folder=None, input=None, group=False, *, env=None):
        """Run a command. With `group`, stop its own commands with it, because it doesn't do that itself."""
        process = None
        try:
            with held(), self.lock:
                if self.stopped:
                    raise Problem("stopped", "stopped")
                overrides = dict(env or {})
                if self.folder:
                    overrides["TMPDIR"] = self.folder
                    if os.name == "nt":
                        overrides.update(TEMP=self.folder, TMP=self.folder)
                start = win_job.Popen if os.name == "nt" else subprocess.Popen
                options = {"process_group": 0} if group and os.name != "nt" else {}
                process = start(command, cwd=folder, stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=dict(os.environ, **overrides) if overrides else None, **options)
                process.group = group
                self.running.add(process)
            output, errors = process.communicate(input)
        except BaseException:
            # After Ctrl-C, Python itself wouldn't wait for the command to clean up.
            if process:
                self.end(process)
                process.wait()
                process.stdout.close()
                process.stderr.close()
            raise
        finally:
            with held(), self.lock:
                self.running.discard(process)
                if process and os.name == "nt":
                    process.close_job()
        return subprocess.CompletedProcess(command, process.returncode, output, errors)

    def stop(self):
        with self.lock:
            self.stopped = True
            for process in self.running.copy():
                self.end(process)

    def end(self, process):
        if os.name != "nt" and process.group and process.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()


# How many parts of the program can't be interrupted now, and the signal that came in the meantime.
HOLD = SimpleNamespace(depth=0, number=None)


@contextlib.contextmanager
def held():
    """Let a signal wait until this is done. Otherwise it could come right after something is made, when nobody knows yet that it has to go."""
    if threading.current_thread() is not threading.main_thread():
        # Python handles every signal in the main thread.
        yield
        return
    HOLD.depth += 1
    try:
        yield
    finally:
        HOLD.depth -= 1
        if not HOLD.depth and HOLD.number:
            number, HOLD.number = HOLD.number, None
            leave(number, None)


@contextlib.contextmanager
def temporary(prefix, **options):
    """A temporary folder that goes away again, whenever a signal comes."""
    cleanup = contextlib.ExitStack()
    try:
        with held():
            made = win32.workspace(options.get("dir")) if os.name == "nt" else tempfile.TemporaryDirectory(prefix=prefix, **options)
            folder = cleanup.enter_context(made)
        yield folder
    finally:
        with held():
            cleanup.close()


def leave(number, frame):
    if HOLD.depth:
        HOLD.number = number
        return
    # Another signal mustn't interrupt the cleanup. A command that starts now would inherit SIG_IGN, but not this.
    for each in INTERRUPTS:
        signal.signal(each, lambda number, frame: None)
    sys.exit(128 + number)


def handle_signals():
    """Leave like after an error, so that commands stop and temporary files go away. A signal that's ignored stays ignored."""
    for number in INTERRUPTS:
        if signal.getsignal(number) in (signal.SIG_DFL, signal.default_int_handler):
            signal.signal(number, leave)


def library(chosen=None):
    """The standard library. Without a choice, the compiler uses the one in its own checkout."""
    return os.path.realpath(chosen or Path(compiler()).parents[1] / "std")


class Suite:
    def __init__(self, args, commands=None):
        self.compiler, self.commands = compiler(), commands or Commands()
        for option, path in (("--root", args.root), ("--std-root", args.std_root)):
            if path is not None and not os.path.isdir(path):
                raise Problem("usage", f"{option} needs a folder, and {path or 'an empty path'} is not one")
        self.args, self.root, self.library = args, args.root or ".", args.std
        self.std = library(args.std_root)
        self.found = os.path.isdir(self.std)
        self.options = ["--jobs", str(args.jobs)] + (["--timeout", str(args.timeout)] if args.timeout is not None else [])
        listed = self.run("--list", *self.options, *args.tests)
        if listed.returncode:
            raise Problem("usage", (listed.stderr or listed.stdout).decode(errors="replace").strip().partition("\n")[0])
        names = listed.stdout.decode().split()
        if os.name == "nt" and (len(set(map(os.path.normcase, names))) != len(names) or not all(map(win_files.component, names))):
            raise Problem("usage", "choose distinct test names that are valid Windows file names")
        rows = (line.split(b"\t") for line in Path(args.suite).read_bytes().split(b"\n"))
        sources = {row[0].decode(errors="replace"): os.fsdecode(ESCAPE.sub(unescape, row[1]))
                   for row in rows if len(row) > 1 and not row[0].startswith(b"#")}
        self.tests = {name: sources[name] for name in names}
        # The names of functions that only contracts use.
        self.specified = set()
        # The files of locked packages, with the names of the packages.
        self.locked = {}

    def run(self, *options):
        return self.commands.run([LAUNCHER, "test", "--no-verify", "--suite", self.args.suite, *options])

    def cc(self, folder, *options, input=None):
        """Run the C compiler in a folder of ours. It would prefer a header in the current folder, such as one called runtime.h, to Slop's own."""
        if os.name == "nt":
            flags = [*win32.cc(), "-O2"]
            if "-c" not in options:
                flags += win32.LIBRARIES
        else:
            command = os.environ.get("CC") or "cc"
            flags = [os.path.abspath(command) if os.sep in command else command, "-std=c11", "-O2", "-ftree-vectorize",
                     "-fstack-clash-protection", "-Wno-unused-command-line-argument", "-fno-optimize-sibling-calls",
                     "-Wframe-larger-than=262144", "-DSLOP_CHECK_FRAMES", "-pthread", "-I", str(ROOT / "bootstrap")]
        result = self.commands.run([*flags, *options], folder, input, group=True)
        if result.returncode:
            text = result.stderr.decode(errors="replace").strip()
            raise Problem("build", f"the C compiler failed: {text[:4000]}")

    def build(self, folder, source, tests):
        """Build a program once, and link it for each test with the name of its own file."""
        work = tempfile.mkdtemp(dir=folder)
        build = Build(self, source)
        code, found = build.generate(work)
        self.cc(work, "-w", "-x", "c", "-c", "-", "-o", os.path.join(work, "program.o"), input=code)
        for name in tests:
            data = os.path.join(folder, "data", name)
            Path(data).write_bytes(bytes(build.count))
            file = os.path.join(work, "file.c")
            if os.name == "nt":
                units = memoryview(("\\\\?\\" + data).encode("utf-16-le")).cast("H")
                Path(file).write_bytes(f'const unsigned short slop_cover_file[] = {{{",".join(map(str, units))},0}};\n'.encode())
            else:
                text = "".join(f"\\{byte:03o}" for byte in os.fsencode(data))
                Path(file).write_text(f'const char slop_cover_file[] = "{text}";\n')
            # Give Zig an .exe output, but publish the exact name the runner asks for.
            destination = os.path.join(folder, "built", name)
            output = os.path.join(work, "program.exe") if os.name == "nt" else destination
            self.cc(work, file, os.path.join(work, "program.o"), "-lm", "-o", output)
            if output != destination:
                os.rename(output, destination)
        shutil.rmtree(work)
        return build, found

    def measure(self):
        """Run every test. Return the branches of all programs and how each test ended."""
        programs = {}
        for name, source in self.tests.items():
            programs.setdefault(os.path.realpath(source), []).append(name)
        with temporary(".slop-cover.", dir=self.commands.folder) as folder:
            # The compiler reports paths without links.
            folder = os.path.realpath(folder)
            for part in ("built", "data"):
                os.mkdir(os.path.join(folder, part))
            with ThreadPoolExecutor(max(BUILDERS, self.args.jobs)) as pool:
                try:
                    builds = list(pool.map(lambda row: self.build(folder, *row), programs.items()))
                except BaseException as error:
                    if not isinstance(error, Problem):
                        # The other threads can be waiting for a C compiler.
                        self.commands.stop()
                    pool.shutdown(cancel_futures=True)
                    raise
            result = self.run("--built", os.path.join(folder, "built"), *self.options, *self.tests)
            status = verdicts(result, self.tests)
            branches, unknown = {}, set()
            for (build, found), names in zip(builds, programs.values()):
                known = {branch.key for branch in found.values()}
                for branch in build.branches():
                    branches.setdefault(branch.key, branch)
                    if branch.key not in known:
                        unknown.add(branch.key)
                for name in names:
                    data = Path(folder, "data", name).read_bytes()
                    for id, branch in found.items():
                        if data[id]:
                            branches[branch.key].tests.append(name)
        order = {name: index for index, name in enumerate(self.tests)}
        for key, branch in branches.items():
            branch.tests = sorted({*branch.tests}, key=order.get)
            # A test of a program that can't record this branch may have run it.
            branch.measured = bool(branch.tests) or key not in unknown
        return sorted(branches.values(), key=lambda branch: (shown(branch.file.path), branch.node.start, -branch.node.end)), status


# Choosing branches

def changed(revision, files):
    """The lines of each file that differ from a revision. A file that Git doesn't have there, or doesn't track now, is new."""
    lines = {}
    for path in files:
        folder, name = os.path.split(path)

        def git(*command):
            return subprocess.run([git_program(), "-C", folder, *command], capture_output=True, check=False)
        commit = git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{revision}^{{commit}}").stdout.decode().strip()
        if not re.fullmatch(r"[0-9a-f]+", commit):
            outside = git("rev-parse", "--git-dir").returncode
            raise Problem("usage", f"--since needs a Git repository, and {shown(path)} is not in one" if outside
                          else f"--since needs a Git revision, and {revision or 'an empty name'} is not one")
        if git("cat-file", "-e", f"{commit}:./{name}").returncode or git("ls-files", "--error-unmatch", "--", name).returncode:
            lines[path] = [(1, sys.maxsize)]
            continue
        # The answer must not depend on settings or attributes.
        text = git("diff", "--no-ext-diff", "--no-textconv", "--text", "--no-color", "--inter-hunk-context=0", "-U0", commit, "--", name)
        if text.returncode:
            raise Problem("usage", text.stderr.decode(errors="replace").strip())
        lines[path] = []
        for first, count in re.findall(rb"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", text.stdout, re.M):
            first, count = int(first), int(count or 1)
            # Deleted lines leave a place between two others.
            lines[path].append((first, first + count - 1) if count else (first + .5, first + .5))
    return lines


def arms(suite, name):
    """Where each match on a union handles one of its variants."""
    owner, _, variant = name.rpartition(".")
    places, choices = set(), set()
    for source in dict.fromkeys(map(os.path.realpath, suite.tests.values())):
        program = Program(suite.compiler, os.path.realpath(suite.root), suite.std, chosen=True)
        program.find(source)
        program.resolve()
        for module in program.modules.values():
            waiting = [module.root]
            while waiting:
                node = waiting.pop()
                waiting += node.kids
                if node.kind == "arm":
                    for label in node.kids[0].kids or node.kids[:1]:
                        found = module.table[label.index]
                        type = found.owner.name if isinstance(found, Binding) and found.kind == "variant" else "Result"
                        choices.add(f"{type}.{label.text}")
                        if label.text == variant and owner in ("", type):
                            places.add((module.path, node.start))
    if not places:
        near = sorted(choice for choice in choices if choice.split(".")[0] == owner or choice.split(".")[1].lower() == variant.lower())
        raise Problem("usage", f"no match in these programs handles {name}" + (f". Did you mean {', '.join(near[:5])}?" if near else ""))
    return places


def choose(args, suite, branches):
    files = [os.path.realpath(path) for path in args.file or ()]
    for path, file in zip(args.file or (), files):
        if not any(branch.file.path == file for branch in branches):
            if name := suite.locked.get(file):
                raise Problem("usage", f"{path} is in the locked package {name}, which slop cover doesn't measure")
            raise Problem("usage", f"no program in this suite uses {path}")
    for name in args.function or ():
        if not any(branch.function == name and (not files or branch.file.path in files) for branch in branches):
            raise Problem("usage", f"only contracts use {name}, so it never runs" if name in suite.specified
                          else f"no program in this suite has a function {name}" + (" in the chosen files" if files else ""))
    found = [branch for branch in branches if (not files or branch.file.path in files)
             and (not args.function or branch.function in args.function)]
    if args.variant is not None:
        places = arms(suite, args.variant)
        found = [branch for branch in found if branch.kind == "match" and (branch.file.path, branch.node.start) in places]
        if not found:
            raise Problem("usage", f"every match that handles {args.variant} is outside the code that you chose, in the standard "
                          "library, in a locked package or in a function that only contracts use")
    if args.since is not None:
        lines = changed(args.since, dict.fromkeys(branch.file.path for branch in found))
        found = [branch for branch in found if any(
            branch.file.position(start)[0] <= last and first <= branch.file.position(max(start, end - 1))[0]
            for start, end in branch.parts for first, last in lines[branch.file.path])]
    return found


# The report

def label(branch):
    """What a branch belongs to, without its body."""
    node, source = branch.node, branch.file.source
    if branch.kind == "function":
        return "fn " + branch.function
    if branch.kind == "try":
        text = source[node.start:node.end]
    else:
        body = {"if": 1, "while": 1, "for": 3, "match": -1}[branch.kind]
        text = source[node.start:node.kids[body].start] if len(node.kids) > body else source[node.start:node.end - 1]
        text = QUOTED.sub(lambda match: b"" if match[0].startswith(b"//") else match[0], text)
        text = re.sub(rb"[\s({]*(\b(then|decreases|invariant)\b|=>|\{|$)[\s({]*$", b"", text)
    text = " ".join(text.decode(errors="replace").split())
    return text if len(text) <= 60 else text[:57] + "..."


RAN = {"call": "called", "then": "true", "else": "false", "arm": "matched", "body": "ran", "ok": "succeeded", "error": "failed"}


def describe(branch):
    line, column = branch.file.position(branch.node.start)
    return {"file": branch.file.path, "line": line, "column": column, "start": branch.node.start, "end": branch.node.end,
            "function": branch.function, "kind": branch.kind, "branch": branch.way, "text": label(branch),
            "covered": bool(branch.tests) if branch.measured else None, "tests": branch.tests}


def cover(args, commands=None):
    suite = Suite(args, commands)
    branches, status = suite.measure()
    rows = [describe(branch) for branch in choose(args, suite, branches)]
    count = Counter(("functions" if row["kind"] == "function" else "branches", row["covered"]) for row in rows)
    summary = {kind: {"covered": count[kind, True], "total": count[kind, True] + count[kind, False], "unmeasured": count[kind, None]}
               for kind in ("branches", "functions")}
    tests = [{"name": name, "program": os.path.realpath(source), "status": status[name][0], "message": status[name][1]}
             for name, source in suite.tests.items()]
    return {"summary": summary, "tests": tests, "branches": rows}


def listed(names, most=4):
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


# Without a filter, a longer report than this only counts the branches of each function.
LONG = 50


def report(args, result):
    rows, failed = result["branches"], [test for test in result["tests"] if test["status"] != "passed"]
    for test in failed:
        print(test["message"])
    unused, files = {(row["file"], row["start"], row["end"]) for row in rows if row["kind"] == "function" and row["covered"] is False}, {}
    for file in dict.fromkeys(row["file"] for row in rows):
        here = [row for row in rows if row["file"] == file]
        wanted = []
        for row in here:
            inside = any(path == file and start <= row["start"] and row["end"] <= end for path, start, end in unused)
            if args.all or not row["covered"] and (row["kind"] == "function" or not inside):
                wanted.append(row)
        if wanted:
            files[file] = here, wanted
    brief = sum(len(wanted) for _, wanted in files.values()) > LONG and not (args.all or args.file or args.function or args.variant or args.since is not None)
    for file, (here, wanted) in files.items():
        ran = [row["covered"] for row in here if row["kind"] != "function" and row["covered"] is not None]
        print(f"{shown(file)}: {sum(ran)} of {len(ran)} branches ran")
        if brief:
            missed = Counter(row["function"] for row in wanted if row["kind"] != "function" and row["covered"] is False)
            never = [row["function"] for row in wanted if row["kind"] == "function" and row["covered"] is False]
            if missed:
                print(f"  missed most: {listed([f'{name} {count}' for name, count in missed.most_common()], 6)}")
            if never:
                print(f"  never called: {listed(never, 6)}")
            continue
        places = [f"{row['line']}:{row['column']}" for row in wanted]
        texts = [row["text"] for row in wanted]
        for row, place, text in zip(wanted, places, texts):
            ran = RAN[row["branch"]]
            told = {None: "can't be measured", False: f"never {ran}", True: f"{ran}: {listed(row['tests'])}"}[row["covered"]]
            print(f"  {place.ljust(max(map(len, places)))}  {text.ljust(max(map(len, texts)))}  {told}")
    summary = result["summary"]
    parts = [f"{summary[kind]['covered']} of {summary[kind]['total']} {kind}" for kind in ("branches", "functions")]
    unknown = sum(summary[kind]["unmeasured"] for kind in summary)
    if brief:
        print("To list the branches, add --file, --function or --since. Add --all to list every branch.")
    print(f"{len(result['tests']) - len(failed)}/{len(result['tests'])} tests passed. They ran {' and '.join(parts)}"
          + (f", and {unknown} can't be measured." if unknown else "."))


def main():
    parser = argparse.ArgumentParser(prog="slop cover", description=__doc__)
    parser.add_argument("tests", metavar="NAME", nargs="*", help="run only these tests")
    parser.add_argument("--suite", metavar="FILE", help="test suite to run (default: tests.tsv, then examples/tests.tsv)")
    parser.add_argument("--root", metavar="DIR", help="the folder where imports start (default: the current folder)")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to build with")
    parser.add_argument("--jobs", metavar="N", type=int, default=1, help="run up to N tests at once")
    parser.add_argument("--timeout", metavar="MS", type=int, help="stop a test after this many milliseconds")
    parser.add_argument("--file", metavar="FILE", action="append", help="show only this file")
    parser.add_argument("--function", metavar="NAME", action="append", help="show only this function")
    parser.add_argument("--variant", metavar="NAME", help="show only the arms for this variant, such as Cancelled or Reply.Cancelled")
    parser.add_argument("--since", metavar="REVISION", help="show only branches with lines that changed since a Git revision")
    parser.add_argument("--std", action="store_true", help="include the standard library")
    parser.add_argument("--all", action="store_true", help="list every branch, also those that ran, with their tests")
    parser.add_argument("--check", action="store_true", help="exit with 1 if a shown branch or function never ran")
    parser.add_argument("--json", action="store_true", help="print one JSON object, or the error as JSON")
    args = parser.parse_args()
    if args.suite is None:
        args.suite = "tests.tsv" if os.path.lexists("tests.tsv") else "examples/tests.tsv"
    gc.disable()
    handle_signals()
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        if sys.stdout is None:
            raise Problem("usage", "standard output must be open")
        result = cover(args)
    except Problem as problem:
        complain(args, problem, "cover")
        return 2
    except OSError as error:
        reason = error.strerror or str(error)
        complain(args, Problem("usage", f"{shown(error.filename)}: {reason}" if error.filename else reason), "cover")
        return 2
    if (status := deliver("cover", args, result, lambda result: report(args, result))) is not None:
        return status
    missed = args.check and any(row["covered"] is not True for row in result["branches"])
    return int(missed or any(test["status"] != "passed" for test in result["tests"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
