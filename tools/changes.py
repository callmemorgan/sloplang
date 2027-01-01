"""Show what a change means for a program: effects, contracts, proofs, types and signatures, tests and coverage."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import difflib
from functools import cached_property
import gc
import hashlib
from heapq import nlargest
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from types import SimpleNamespace

import cover
from names import CONTRACT_CALLS, NUMBERS, QUOTED, USE, Binding, Died, File, Place, Problem, Program
import pkg
from receipt import UNUSED, Receipt, allows_choice, explained, listed, number, outcome_lines
from rename import complain, deliver

# The receipt has found the verifier.
from lab.focus_proof import show_outcomes  # noqa: E402

if os.name == "nt":
    from lab import win32, win_files

JOBS = 4
ENTRY = "slop_changes_entry.slop"
# What a program that this tool writes calls the locked package that it checks.
PACKAGE = "slop_changes_package"
MISSING = "one of its imports is missing: "
UNTESTED = "Tests and coverage weren't compared. Add --suite FILE to include them."
TITLES = {"effects": "Effects", "contract": "Contracts", "proof": "Proofs", "api": "Types and signatures", "tests": "Tests", "coverage": "Coverage"}
TOKEN = re.compile(rb'"(?:\\.|[^"\\])*"|//[^\r\n]*|\w+|[^\s\w]')
CLAUSES = ("requires", "ensures", "decreases")
# Built-in names that certainly do nothing but compute.
PURE = {*NUMBERS, "Ok", "Err", "Bool", "Bytes", "Unit", "Result", "Option", "len", "min", "max", "move", "old", "out"}
# All that a law promises. What it says is in its body.
LAW_TOKENS = {b"out", b"true", b"false", b"(", b")", b"=", b"!", b"&", b"|"}
CLAUSE_WORDS = {b"true", b"false", b"if", b"then", b"else", b"match"}
NON_PROP_TYPES = {b"Unit", b"u8", b"u16", b"u32", b"u64", b"i8", b"i16", b"i32", b"i64", b"usize", b"isize", b"f32", b"f64", b"Bytes", b"[", b"Vec", b"static", b"fn"}
# From best to worst. A function without a contract can't lose a proof, but it can lose its contract.
RANKS = ("proved", "safe", "no contract", "unproved", "refuted")
STATUS = {"proved": "proved", "safe": "proved to be safe", "no contract": "without a contract", "unproved": "not proved", "refuted": "known to fail"}


def file_key(path, folder):
    """A key for comparisons only. The installed std library can be on a different drive from both snapshots."""
    try:
        return os.path.relpath(path, folder)
    except ValueError:
        return os.path.abspath(path)


def tokens(source, start, end, names=(), places=()):
    """The words of some source without comments and layout. Parameters become numbers, so that a new name for one isn't a change."""
    return tuple(names.index(match[0]) if match[0] in names and match.start() in places else match[0]
                 for match in TOKEN.finditer(source, start, end) if not match[0].startswith(b"//"))


def places(node):
    """Where a name can mean a parameter. After a dot or as the name of a built-in call, the same word means something else."""
    found, waiting = set(), [node]
    while waiting:
        node = waiting.pop()
        if node.kids and node.kids[0].kind == "NAME" and node.kind not in ("arm", "patterns", "type_apply") and (
                node.kind != "call" or node.kids[0].text not in PURE | set(CONTRACT_CALLS)):
            found.add(node.kids[0].start)
        waiting += node.kids
    return found


def shape(node):
    """A tree without its words. A long sum is nested so deeply that this can't call itself."""
    found, waiting = [], [node]
    while waiting:
        node = waiting.pop()
        found.append((node.kind, len(node.kids)))
        waiting += node.kids
    return tuple(found)


def text(source, start, end):
    return " ".join(b" ".join(word for word in re.split(rb"\s+", re.sub(rb'("(?:\\.|[^"\\])*")|//[^\r\n]*', lambda match: match[1] or b" ", source[start:end])))
                    .decode(errors="replace").split())


class Item:
    """One declaration, in a form that doesn't depend on layout, comments or the names of parameters."""

    def __init__(self, path, file, node, public):
        self.path, self.node, self.public = path, node, public
        self.source = source = file.source
        self.name, self.line, self.kind = node.kids[0].text, file.position(node.start)[0], "function" if node.kind == "function" else "type"
        self.key = path, self.name
        self.intended = self.kind == "function" and allows_choice(source, node.start)
        self.clauses, self.effects, self.parts, self.fields, self.law, self.has_ensures, self.may_be_law = [], None, {}, set(), False, False, False

        def cut(part, names=()):
            # Without the same parameters, only the names tell which one a clause means.
            return (tokens(source, part.start, part.end, names, places(part)), shape(part)), text(source, part.start, part.end), tokens(source, part.start, part.end)

        def words(part):
            return tokens(source, part.start, part.end)
        if self.kind == "type":
            for kid in node.kids[1:]:
                if kid.kind == "where":
                    self.clauses.append(("where", *cut(kid)))
                elif kid.kind in ("variant", "field_decl"):
                    self.parts[kid.kids[0].text] = words(kid), text(source, kid.start, kid.end)
                elif kid.kind == "effects":
                    self.effects = sorted(leaf.text for leaf in kid.kids)
            rest = [kid for kid in node.kids[1:] if kid.kind not in ("where", "variant", "field_decl", "effects")]
            self.fields = {name.encode() for name in self.parts}
            self.head = node.kind, tuple(map(words, rest))
            return
        generics = node.kids[1] if node.kids[1].kind == "generics" else None
        formals = [kid.kids[0].text.encode() for kid in generics.kids] if generics else []

        def words(part):
            # A new name for a type parameter isn't another type.
            return tuple(formals.index(word) if word in formals else word for word in tokens(source, part.start, part.end))
        params, result = node.kids[1 + bool(generics):][:2]
        names, types = [], []
        for group in params.kids:
            for leaf in group.kids[:-1]:
                names.append(leaf.text.encode())
                types.append((group.kind, words(group.kids[-1])))
        for kid in node.kids:
            if kid.kind in CLAUSES:
                self.clauses.append((kid.kind, *cut(kid, names)))
            elif kid.kind == "effects":
                self.effects = sorted(leaf.text for leaf in kid.kids)
        self.names = tuple(names)
        # Everything that a call can leave behind. A clause that names none of it is only about the inputs.
        immut = {name for name, (kind, _) in zip(names, types) if not kind.startswith("exclusive")}
        self.outputs = ({b"out", b"stdout", b"stderr"} - immut) | {name for name, (kind, _) in zip(names, types) if kind.startswith("exclusive")}
        promises = [clause[3][1:] for clause in self.clauses if clause[0] == "ensures"]
        self.head = generics and words(generics), tuple(types), words(result)
        self.has_ensures = bool(promises)
        self.law = self.head[2] == (b"Bool",) and bool(promises) and all(b"out" in clause and set(clause) <= LAW_TOKENS for clause in promises)
        self.may_be_law = not self.law and bool(promises) and bool(self.head[2]) and self.head[2][0] not in NON_PROP_TYPES

    # Most declarations are the same in both versions, and then nobody asks for these.

    @cached_property
    def words(self):
        return tokens(self.source, self.node.kids[0].end, self.node.end)

    @cached_property
    def shape(self):
        return shape(self.node)

    @cached_property
    def code(self):
        body = self.node.kids[-1]
        return tokens(self.source, body.start, body.end, self.names)

    @cached_property
    def body(self):
        body = self.node.kids[-1]
        return tokens(self.source, body.start, body.end, self.names, places(body))

    @cached_property
    def signature(self):
        """A function up to its result."""
        generics = self.node.kids[1].kind == "generics"
        return text(self.source, self.node.kids[0].start, self.node.kids[2 + generics].end)

    def place(self, clause):
        """Which one of the clauses with its keyword this is."""
        return [clause[0], [other for other in self.clauses if other[0] == clause[0]].index(clause)]


def unsure(reason):
    return {"answer": "unknown", "problems": [{"clause": None, "reason": reason}]}


def outside_old(words):
    """The words of a clause that aren't inside old(...)."""
    found, index, depth = set(), 0, 0
    while index < len(words):
        word = words[index]
        if depth:
            depth += (word == b"(") - (word == b")")
        elif word == b"old" and index + 1 < len(words) and words[index + 1] == b"(":
            depth, index = 1, index + 1
        else:
            found.add(word)
        index += 1
    return found


def input_names(words, outputs):
    """Identifiers in a clause outside field names (.f), keywords and outputs."""
    return {word for index, word in enumerate(words)
            if (index == 0 or words[index - 1] != b".") and (word[:1].isalpha() or word[:1] == b"_")
            and word not in outputs and word not in CLAUSE_WORDS}


def meaning(old, new, found, clause):
    """What a comparison of two contracts says for a line about one of their clauses, or about none."""
    problem = min(found["problems"], key=lambda problem: ("example" not in problem, problem["clause"] != clause), default=None)
    if not problem:
        some = f" for {listed(found['names'])}" if any("[" in name for name in found["names"]) else ""
        said = "It still allows the same values" if new.kind == "type" else "Its contract still says the same" if found["more"] is False \
            else "Its contract keeps every old promise" + " and says more" * bool(found["more"])
        return said + some, {"regression": False, "answer": "kept", "more": found["more"]}
    if "reason" in problem:
        what = "it still allows the same values" if new.kind == "type" else "its contract keeps every old promise"
        return f"Can't tell if {what}: {problem['reason']}", {"answer": "unknown", "reason": problem["reason"]}
    example = {"name": problem["name"], **problem["example"]}
    call = f"{example['name']}({show_outcomes(example.get('value', example.get('inputs')))})"
    if "value" in example:
        return f"It {'now' if example['allowed'] else 'no longer'} allows {call}", {"regression": True, "answer": "weaker", "example": example}
    if "outcome" in example:
        said = f"Its contract now allows more: {call} can give {show_outcomes(example['outcome'])}"
    else:
        said = f"Its contract now covers fewer inputs: {call} isn't allowed any more"
    if problem["clause"]:
        kind, index = problem["clause"]
        example["clause"] = [words for keyword, _, words, _ in (new if kind == "requires" else old).clauses if keyword == kind][index]
        if problem["clause"] != clause:
            said += f", because of {example['clause']}" if kind == "requires" else f", which broke {example['clause']} before"
    return said, {"regression": True, "answer": "weaker", "example": example}


class Side:
    """All Slop files of one version, in a folder of their own."""

    def __init__(self, tool, label, folder, files, links, manifests=()):
        self.tool, self.label, self.folder, self.files, self.links = tool, label, folder, files, links
        self.items, self.uses, self.listed, self.mains, self.broken = {}, {}, {}, set(), {}
        # The programs whose imports are missing with what they would need, and the files whose imports can mean several things.
        self.partial, self.missing, self.lost, self.unclear, self.bases = {}, {}, {}, set(), {}
        self.program = Program(tool.compiler, folder, tool.std, trees=tool.trees)
        # The packages of each project, by its folder. A lock that doesn't hold is a matter for the compiler, so here it only says where the files are.
        self.projects, self.unlocked = {}, {}
        for path in manifests:
            self.unlocked[path] = []
            self.projects[os.path.dirname(path)] = pkg.Locks(os.path.join(folder, os.path.dirname(path)), report=self.unlocked[path].append)
        for path in sorted(files):
            file = File(path, files[path])
            try:
                root = self.program.tree(file.source, path)[0]
            except Problem as problem:
                self.broken[path] = problem
                continue
            self.uses[path] = [tuple(part.text for part in node.kids[0].kids) for node in root.kids if node.kind == "use"]
            self.listed[path] = [[leaf.text for leaf in node.kids[1:]] for node in root.kids if node.kind == "use"]
            # Most files are the same in both versions.
            if (path, file.source) not in tool.items:
                tool.items[path, file.source] = [Item(path, file, node.kids[0] if node.kind == "public" else node, node.kind == "public")
                                                 for node in root.kids if node.kind != "use"]
            self.items.update((item.key, item) for item in tool.items[path, file.source])
            if (path, "main") in self.items:
                self.mains.add(path)

    def closure(self, path, base):
        """The files that a program is made of if its imports start at a folder. None if one is missing."""
        found, waiting, start, first, lost = set(), [(path, base)], path, base, []
        if base in self.projects:
            # The compiler checks every lock, whatever the program imports.
            found |= {os.path.relpath(file, self.folder) for file in self.projects[base].files() if os.path.basename(file) == pkg.MANIFEST}
        while waiting:
            path, base = waiting.pop()
            if path in found:
                continue
            found.add(path)
            for parts in self.uses.get(path, ()):
                if parts[0] == "std" and self.tool.library is None:
                    continue
                target, real = self.target(parts, base)
                if real in self.files:
                    package = self.package(parts, base)
                    waiting.append((real, Place(self.locks(base), package) if package else base))
                else:
                    # The other imports still say whether an edit matters to it.
                    lost += (".".join(parts), target, real)
        if not lost:
            return found
        # A manifest that's gone can be the reason too.
        self.partial.setdefault(start, set()).update(found, lost[1::3], lost[2::3], [os.path.join(first, pkg.MANIFEST)])
        # The folder where the most imports work is the likeliest one.
        if len(lost) <= self.lost.get(start, len(lost)):
            self.missing[start], self.lost[start] = lost[0], len(lost)
        return None

    def locks(self, base):
        return base.locks if isinstance(base, Place) else self.projects.get(base)

    def package(self, parts, base):
        """The locked package that an import leads to, or None."""
        locks = self.locks(base) if len(parts) > 1 and parts[0] != "std" else None
        return locks.packages.get(parts[0]) if locks else None

    def holder(self, path):
        """The package that a file belongs to, if a project here locks it. Nothing may be written into its folder, because that would break the lock."""
        full = os.path.normpath(os.path.join(self.folder, path))
        return next((package for locks in self.projects.values() if (package := locks.holding(full))), None)

    def refused(self, path):
        """The first problem with the locks of a project that a file is in, as the manifest and a message. None if they all hold."""
        for folder in Path(path).parents:
            for problem in self.unlocked.get(os.path.normpath(os.path.join(folder, pkg.MANIFEST)), ()):
                return os.path.relpath(problem.file, self.folder), f"line {problem.data.count(b'\n', 0, problem.start) + 1}: {problem}"
        return None

    def target(self, parts, base):
        """The file that an import means, as written and without links."""
        if package := self.package(parts, base):
            target = os.path.relpath(os.path.join(package.folder, *parts[1:]) + ".slop", self.folder)
            return target, target
        if isinstance(base, Place):
            base = os.path.relpath(base, self.folder)
        inside = parts[0] == "std" and self.tool.library is not None
        target = os.path.normpath(os.path.join(self.tool.library, *parts[1:]) if inside else os.path.join(base, *parts)) + ".slop"
        return target, target if target in self.files else os.path.relpath(os.path.realpath(os.path.join(self.folder, target)), self.folder)

    def imports(self, path):
        """The declarations of other files that a file names in its use lines."""
        base = self.base(path)[0]
        return set() if base is None else {(self.target(parts, base)[1], name) for parts, names in zip(self.uses[path], self.listed[path]) for name in names}

    def imported(self, path):
        """How a file is spelled in a use line, or None if it can't be."""
        if not path.endswith(".slop"):
            return None
        # Many paths share few names. The compiler remembers each of those.
        parts = path[:-5].split(os.sep)
        return ".".join(parts) if all(map(self.importable, parts)) else None

    def spelled(self, path, base):
        """How a file is spelled in a use line of a program whose imports start at a folder. A package can only be reached by its name."""
        package, locks = self.holder(path), self.projects.get("" if base == "." else base)
        if not package or package.folder == os.path.normpath(os.path.join(self.folder, base)):
            return self.imported(os.path.relpath(path, base or "."))
        if not locks or locks.packages.get(package.name) is None or package.name not in locks.visible():
            return None
        rest = self.imported(os.path.relpath(os.path.join(self.folder, path), package.folder))
        return rest and f"{package.name}.{rest}"

    def importable(self, part):
        try:
            self.program.tree(f"use {part}.{{x}}\n".encode(errors="surrogateescape"), part)
        except Died:
            raise
        except Problem:
            return False
        return True

    def accepted(self, path):
        """The first folder that the compiler accepts for the imports of a file, and whether that's the only one."""
        program = Program(self.tool.compiler, self.folder, self.tool.std, trees=self.tool.trees)
        try:
            module = program.find(os.path.join(self.folder, path))
            base = os.path.relpath(module.base or self.folder, self.folder)
            return "" if base == "." else base, next(program.others(module), None) is None
        except Died:
            raise
        except Problem:
            return None, False

    def base(self, path):
        """The folder where the imports of a file start, and the files that it uses. Without --root, a program tries its own folder first."""
        if path not in self.bases:
            folder, folders, main = os.path.dirname(path), [], path in self.mains
            while folder and folder != "..":
                folders.append(folder)
                folder = os.path.dirname(folder)
            if package := None if main else self.holder(path):
                # Its imports start in the package, or they need the project that locks it.
                found = self.closure(path, start := os.path.relpath(package.folder, self.folder))
                self.bases[path] = (None, None) if found is None else (start, found)
                return self.bases[path]
            works = [(base, found) for base in (*folders, "") if (main or self.imported(os.path.relpath(path, base or ".")))
                     and (found := self.closure(path, base)) is not None]
            if not works:
                self.bases[path] = None, None
            elif works[-1][0] == "" and (getattr(self.tool.args, "chosen", self.tool.args.root is not None) or all(found == works[0][1] for _, found in works)):
                self.bases[path] = works[-1]
            elif main or len(works) == 1:
                self.bases[path] = works[0] if len(works) == 1 else next((work for work in works if work[0] == self.accepted(path)[0]), works[0])
            else:
                # The programs that import this file decide.
                known = {base for base, found in map(self.base, self.mains) if found and path in found}
                accepted, clear = self.accepted(path)
                self.bases[path] = next((work for work in works if work[0] in known), next((work for work in works if work[0] == accepted), works[0]))
                if not clear and not known & {base for base, _ in works}:
                    self.unclear.add(path)
        return self.bases[path]


class Changes:
    def __init__(self, args, trees=None, items=None):
        self.items = {} if items is None else items
        self.args, self.trees, self.rows, self.unchecked, self.receipts, self.failed = args, {} if trees is None else trees, [], [], [], []
        # The lines about each changed contract, until somebody knows what it means.
        self.asked, self.law_checks, self.outcomes = {}, [], []
        self.compiler, self.lines = cover.compiler(), {}
        self.root = os.path.realpath(args.root or ".")
        if not os.path.isdir(self.root) or args.root == "":
            raise Problem("usage", f"--root needs a folder, and {args.root or 'an empty path'} is not one")
        self.std = os.path.realpath(cover.library(args.std_root))
        # A library inside the project has its own old and new version.
        self.library = os.path.relpath(self.std, self.root) if Path(self.std).is_relative_to(self.root) else None
        self.mapping = getattr(args, "affected", False)
        if self.mapping:
            if args.suite and not Path(os.path.abspath(args.suite)).is_relative_to(self.root):
                raise Problem("usage", "--suite must be inside the project")
            self.suites = [os.path.relpath(os.path.abspath(args.suite), self.root)] if args.suite else ["tests.tsv", os.path.join("examples", "tests.tsv")]

    def repository(self):
        top = subprocess.run([cover.git_program(), "rev-parse", "--show-toplevel"], capture_output=True, check=False)
        if top.returncode:
            raise Problem("usage", "this needs a Git repository with files. " + top.stderr.decode(errors="replace").strip().partition("\n")[0])
        self.top = os.path.realpath(os.fsdecode(top.stdout.rstrip(b"\r\n" if os.name == "nt" else b"\n")))
        if not Path(self.root).is_relative_to(self.top):
            raise Problem("usage", f"the root {self.root} is outside the repository {self.top}")
        self.prefix = os.path.relpath(self.root, self.top)
        self.prefix = "" if self.prefix == "." else self.prefix + os.sep

    def git(self, *command, problem=None, input=None):
        # The settings of a repository can name a program that Git would run here.
        done = subprocess.run([cover.git_program(), "--no-replace-objects", "-c", "core.fsmonitor=false", *command],
                              input=input or b"", capture_output=True, check=False)
        if done.returncode:
            raise Problem("usage", problem or done.stderr.decode(errors="replace").strip() or f"git {command[0]} failed")
        return done.stdout

    def commit(self, name):
        found = self.git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}", problem=f"{name or 'an empty name'} is not a Git revision")
        return found.decode().strip()

    # Reading both versions

    def contents(self, names):
        """What Git stores under some object names."""
        output, found, at = self.git("cat-file", "--batch", input=b"".join(name + b"\n" for name in names)), [], 0
        for _ in names:
            end = output.index(b"\n", at)
            if output[at:end].endswith(b" missing"):
                raise Problem("usage", "this clone leaves out some files of that version. Check it out once, so that Git fetches them")
            size = int(output[at:end].split()[2])
            found.append(output[end + 1:end + 1 + size])
            at = end + size + 2
        return found

    def tree(self, commit):
        """The files of a commit below the root, by path. Git's own settings and attributes can't hide one."""
        rows = [row.split(b"\t", 1) for row in self.git("ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0") if row]
        every = [(head.split(), os.fsdecode(path).replace("/", os.sep)) for head, path in rows if self.possible(path)]
        rows = [(head, path[len(self.prefix):]) for head, path in every if path.startswith(self.prefix)]
        found = {path: ("module", head[2]) for head, path in rows if head[1] == b"commit"}
        rows = [(head, path) for head, path in rows if head[1] == b"blob" and self.wanted(path, head[0] == b"120000")]
        for (head, path), data in zip(rows, self.contents([head[2] for head, _ in rows])):
            found[path] = "link" if head[0] == b"120000" else "file", data

        def package(folder):
            """The files of a package in this commit."""
            start = os.path.relpath(folder, self.top) + os.sep
            if start.startswith(".." + os.sep):
                return self.disk(folder)
            rows = [(head, path[len(start):]) for head, path in every if path.startswith(start)]
            rows = [(head, path) for head, path in rows if head[0].startswith(b"100") and (path.endswith(".slop") or path == pkg.MANIFEST)]
            return dict(zip([path for _, path in rows], self.contents([head[2] for head, _ in rows])))
        return self.beside(found, package)

    def disk(self, folder):
        """The files of a package as they are now."""
        try:
            found, manifest = pkg.scan(folder), pkg.read(folder)
        except pkg.Refused:
            return {}
        return found if manifest is None else {**found, pkg.MANIFEST: manifest}

    def beside(self, files, read):
        """Add the packages next to the project that its manifests lock, and those that they lock in turn. Both versions of a package count, so that a change in one shows."""
        waiting, seen = [path for path in files if os.path.basename(path) == pkg.MANIFEST], set()
        while waiting:
            path = waiting.pop()
            kind, data = files[path]
            try:
                rows = pkg.parse(data, path) if kind == "file" else ()
            except pkg.Refused:
                # The compiler says what's wrong with it.
                continue
            for row in rows:
                folder = pkg.directory(os.path.normpath(os.path.join(self.root, os.path.dirname(path))), row.path)
                short = folder and os.path.relpath(folder, self.root)
                if not short or not short.startswith(".." + os.sep) or short in seen or pkg.below(self.root, folder):
                    continue
                seen.add(short)
                for name, source in read(folder).items():
                    files[os.path.join(short, name.replace("/", os.sep))] = "file", source
                    if name == pkg.MANIFEST:
                        waiting.append(os.path.join(short, name))
        return files

    def possible(self, path):
        """Tell whether a file can have this name. Git stores any name, but one with `..` in it would lead out of the folder."""
        # Git always separates components with '/'. Validate before Windows
        # can interpret a drive, backslash, device or alternate data stream.
        parts = os.fsdecode(path).split("/")
        if not any(part in ("", ".", "..") or part.lower() == ".git" or
                   os.name == "nt" and not win_files.component(part) for part in parts):
            return True
        self.skip(SimpleNamespace(label="after"), os.fsdecode(path), "no file can have this name")
        return False

    def wanted(self, path, link=False):
        return path.endswith(".slop") or os.path.basename(path) == pkg.MANIFEST or link or (path in self.suites if self.mapping else bool(self.args.suite))

    def working(self):
        """The files in the folder, also new ones, but not those that Git ignores."""
        found, sparse, plain = {}, {}, {}
        rows = [(row[:1], *row[2:].split(b"\t", 1)) for row in self.git("-C", self.top, "ls-files", "-z", "-t", "-s").split(b"\0") if row]
        rows += [(b"?", b"", path) for path in self.git("-C", self.top, "ls-files", "-z", "-o", "--exclude-standard").split(b"\0") if path]
        for tag, head, path in rows:
            if not self.possible(path):
                continue
            path = os.fsdecode(path).replace("/", os.sep)
            file, short = os.path.join(self.top, path), path[len(self.prefix):]
            # Another run can keep its copies in this repository.
            if not path.startswith(self.prefix) or any(part.startswith(".slop-changes.") for part in path.split(os.sep)):
                continue
            above = os.path.dirname(file)
            if above not in plain:
                plain[above] = os.path.realpath(above) == above
            if not plain[above]:
                # A link took the place of a folder. To Git, the files that were in it are gone.
                continue
            if os.name == "nt" and win_files.reparse(file):
                self.skip(SimpleNamespace(label="after"), short, "this file is a Windows reparse point")
            elif head.startswith(b"160000") and not os.path.islink(file):
                found[short] = "module", self.module(file, head.split()[1])
            elif os.path.islink(file):
                found[short] = "link", os.fsencode(os.readlink(file))
            elif os.path.isfile(file):
                if self.wanted(short):
                    if os.name == "nt":
                        with os.fdopen(win_files.regular(file), "rb") as stream:
                            found[short] = "file", stream.read()
                    else:
                        found[short] = "file", Path(file).read_bytes()
            elif tag == b"S" and self.wanted(short, head.startswith(b"120000")):
                # A sparse checkout leaves out files that nobody deleted.
                sparse[short] = "link" if head.startswith(b"120000") else "file", head.split()[1]
        for (path, (kind, _)), data in zip(sparse.items(), self.contents([name for _, name in sparse.values()])):
            found[path] = kind, data
        return self.beside(found, self.disk)

    def module(self, folder, name):
        """The commit of a submodule, or something else if its files differ from that."""
        if not os.path.lexists(os.path.join(folder, ".git")):
            return name
        head = self.git("-C", folder, "rev-parse", "HEAD").strip()
        return head + b" and edits" * self.edited(folder, head.decode())

    def edited(self, top, commit, *paths):
        """Tell whether files on disk differ from a commit. Git's own commands for that can run programs that the repository names."""
        for row in self.git("-C", top, "ls-tree", "-r", "-z", "--full-tree", commit, "--", *paths).split(b"\0"):
            head, _, path = row.partition(b"\t")
            mode, kind, name = head.split() if head else (b"", b"", b"")
            file, link = os.path.join(top, os.fsdecode(path)), mode == b"120000"
            if kind != b"blob" or not self.possible(path) or not self.wanted(os.fsdecode(path), link):
                continue
            if os.name == "nt" and (link or win_files.reparse(file) or os.path.realpath(file) != os.path.normpath(file)):
                return True
            try:
                data = os.fsencode(os.readlink(file)) if link else Path(file).read_bytes()
            except OSError:
                return True
            if os.path.islink(file) != link or hashlib.new("sha1" if len(name) == 40 else "sha256", b"blob %d\0" % len(data) + data).hexdigest().encode() != name:
                return True
        return any(self.wanted(os.fsdecode(path)) for path in self.git("-C", top, "ls-files", "-z", "-o", "--exclude-standard", "--", *paths).split(b"\0"))

    def side(self, label, folder, files):
        sources, links, manifests = {}, {}, []
        # What a link calls a Slop file is one.
        aimed = {os.path.normpath(os.path.join(os.path.dirname(path), os.fsdecode(data))) for path, (kind, data) in files.items() if kind == "link" and path.endswith(".slop")}
        # Without any links yet, no file can end up outside the folder.
        for path, (kind, data) in sorted(files.items(), key=lambda row: row[1][0] == "link"):
            if kind == "module":
                links[path] = kind, data
                continue
            target = Path(os.path.normpath(os.path.join(folder, path)))
            target.parent.mkdir(parents=True, exist_ok=True)
            if kind == "link":
                links[path] = kind, data
                if os.name == "nt":
                    self.skip(SimpleNamespace(label=label), path, "this link can't be copied safely on Windows")
                    continue
                try:
                    target.symlink_to(os.fsdecode(data))
                except OSError as error:
                    self.skip(SimpleNamespace(label=label), path, f"this link can't be copied: {error.strerror}")
                continue
            # Refuse aliases such as Lib.slop and lib.slop in a single tree.
            with target.open("xb") as stream:
                stream.write(data)
            if os.path.basename(path) == pkg.MANIFEST:
                manifests.append(path)
            if path.endswith(".slop") or path in aimed:
                try:
                    path.encode()
                except UnicodeEncodeError:
                    self.skip(SimpleNamespace(label=label), path, "its name isn't UTF-8")
                    continue
                sources[path] = data
        return Side(self, label, folder, sources, links, manifests)

    # What to check

    def match(self):
        """Pairs of the old and the new version of each declaration. A new name or place doesn't make it a new one."""
        old, new = dict(self.old.items), dict(self.new.items)
        self.pairs = {key: key for key in old if key in new and old[key].kind == new[key].kind}
        for key in self.pairs:
            del old[key], new[key]

        def closest(a, count=5):
            """The new functions that share the most words with an old one, whatever their order."""
            matcher = difflib.SequenceMatcher(None, (), old[a].code, False)

            def shared(b):
                matcher.set_seq1(new[b].code)
                return matcher.quick_ratio()
            return nlargest(count, (b for b in new if new[b].kind == "function"), key=shared)
        # Comparing the order takes long, so after a big change only do that for the best choices.
        chosen = {(a, b) for a in old if old[a].kind == "function" for b in closest(a)} if len(old) * len(new) > 1000 else None

        def alike(a, b, least):
            """How much of the code is the same, from 0 to 1. Added code doesn't matter within one file, because it can hide what was there."""
            if chosen is not None and (a.key, b.key) not in chosen:
                return 0
            matcher = difflib.SequenceMatcher(None, b.code, a.code, False)
            near = a.path == b.path and len(a.code) > 2
            most = matcher.quick_ratio()
            if most < least and not near or len(a.code) * len(b.code) > 1_000_000:
                return most
            ratio = matcher.ratio()
            kept = sum(block.size for block in matcher.get_matching_blocks()) / len(a.code) if near else 0
            return max(ratio, kept if kept >= .8 else 0)

        def pair(score, least):
            choices = sorted(((value, a, b) for a in old for b in new if old[a].kind == new[b].kind and (value := score(old[a], new[b])) >= least),
                             key=lambda row: (-row[0], row[1:]))
            for _, a, b in choices:
                if a in old and b in new:
                    self.pairs[a] = b
                    del old[a], new[b]

        def same(a, b):
            return (a.words, a.shape) == (b.words, b.shape)
        # The same name in another file, then the same text, then something similar. Every program has a main, so that name alone says nothing.
        pair(lambda a, b: a.name == b.name and (3 if same(a, b) else 1 if a.kind == "type" else (1 + alike(a, b, 0)) * (a.name != "main" or alike(a, b, .5) >= .5)), 1)
        pair(same, 1)
        pair(lambda a, b: a.kind == "function" and "main" not in (a.name, b.name) and alike(a, b, .6) + (a.path == b.path and a.head == b.head), .6)
        self.removed, self.added = old, new
        self.back = {b: a for a, b in self.pairs.items()}
        # Everything that names a renamed declaration changes with it.
        self.renames, kept = {}, {name for _, name in self.new.items}
        for a, b in self.pairs.items():
            old, new = a[1].encode(), b[1].encode()
            if old != new and a[1] not in kept and not {a[1], b[1]} & (PURE | set(CONTRACT_CALLS)):
                for path in self.old.uses:
                    if path == a[0] or a in self.old.imports(path):
                        self.renames.setdefault(path, {})[old] = new

    def same(self, item, old, new):
        """Tell whether two versions of some code are the same, apart from other declarations that were renamed. A name after a dot is a field."""
        names = self.renames.get(item.path, {})

        def renamed(at, word):
            return names.get(word, word) == new[at] and (old[at - 1:at] != (b".",) or old[at - 2:at] == (b".", b".")) and word not in item.fields
        if old is None or new is None or len(old) != len(new):
            return old == new
        return all(word == new[at] or (self.same(item, word, new[at]) if isinstance(word, tuple) else renamed(at, word)) for at, word in enumerate(old))

    def moved(self):
        """Links and submodules that lead to other files now. Those files don't have to change themselves."""
        found = set()
        for path in sorted({*self.old.links, *self.new.links}):
            old, new = self.old.links.get(path), self.new.links.get(path)
            if old == new:
                continue
            if "module" in (old or [""])[0] + (new or [""])[0]:
                self.skip(self.new, path, "this Git submodule changed, and its files aren't compared")
                continue
            if old and new and not path.endswith(".slop"):
                self.skip(self.new, path, "this link leads to another folder now")
            for side in (self.old, self.new):
                real = os.path.relpath(os.path.realpath(os.path.join(side.folder, path)), side.folder)
                found |= {file for file in side.files if file == real or file.startswith(real + os.sep)}
        return found

    def relocked(self):
        """The manifests whose text changed, and those that lock something else now, even if nobody has updated them."""
        found, locked = set(), set()
        for folder in self.old.projects.keys() | self.new.projects.keys():
            old, new = ({os.path.relpath(path, side.folder): data for path, data in side.projects[folder].files().items()} if folder in side.projects else {} for side in (self.old, self.new))
            path = os.path.join(folder, pkg.MANIFEST)
            # Git doesn't have the old version of a package outside of the repository. If its lock is broken now, somebody has changed it.
            if old != new or any(self.foreign(problem) for problem in self.new.unlocked.get(path, ())):
                locked.add(path)
            if old.get(path) != new.get(path):
                found.add(path)
        return found, locked

    def foreign(self, problem):
        """Whether a lock is broken because of a package that isn't in the repository."""
        if problem.code != "package_digest" or not hasattr(self, "top"):
            return False
        row = next(row for row in pkg.parse(problem.data, problem.file) if row.start == problem.start)
        folder = os.path.relpath(pkg.directory(os.path.dirname(problem.file), row.path), self.new.folder)
        return not pkg.below(os.path.normpath(os.path.join(self.root, folder)), self.top)

    def entries(self):
        """The programs that a changed file is part of. Files without a main get one that imports them."""
        changed = {path for path in {*self.old.files, *self.new.files} if self.old.files.get(path) != self.new.files.get(path)}
        manifests, locked = self.relocked()
        moved = changed | self.moved() | locked
        changed |= manifests
        chosen = None
        if self.args.entry:
            chosen = {file_key(os.path.realpath(path), self.root) for path in self.args.entry}
            for path in sorted(chosen - self.new.mains):
                raise Problem("usage", f"{path} is not a program in this version")
            chosen |= {self.back[path, "main"][0] for path in chosen if (path, "main") in self.back}
        plans, covered, libraries, left = {self.old: {}, self.new: {}}, {self.old: set(), self.new: set()}, {}, set()
        for side in (self.old, self.new):
            libraries[side] = []
            for path in sorted(set(side.files) - set(side.broken)):
                files = side.base(path)[1]
                if self.library is not None and path == os.path.normpath(os.path.join(self.library, "core.slop")):
                    # The compiler has a copy of this file and refuses to import another one.
                    if path in changed and any(not self.new.items.get(key) or item.words != self.new.items[key].words for key, item in self.old.items.items() if key[0] == path) \
                            or any(key[0] == path for key in self.added):
                        self.skip(side, path, "the compiler has its own copy of this file, so nothing checked the change")
                    covered[side].add(path)
                elif files is None and side.holder(path) and any(path in (side.base(main)[1] or ()) for main in side.mains):
                    # The programs that lock this package check it, with what the project adds.
                    continue
                elif files is None:
                    parts = side.partial.get(path, set())
                    # Its imports may start above the root.
                    if path in changed or parts & moved or any(one.endswith(os.sep + other) for one in parts - set(side.files) for other in moved):
                        self.skip(side, path, f"{MISSING}{side.missing[path]}" if path in side.missing else "no program can import a file with this name")
                        covered[side].add(path)
                elif files & moved and path in side.unclear:
                    self.skip(side, path, "its imports can start in more than one folder. Use --root to choose one")
                    covered[side].add(path)
                elif files & moved and path not in side.mains:
                    libraries[side].append(path)
                elif files & moved and (chosen is None or path in chosen):
                    plans[side][path] = side.base(path)[0], os.path.join(side.folder, path)
                elif files & moved and side is self.new:
                    left.add(path)
        # Look at the same programs in both versions, even if one of them doesn't use a changed file.
        for side, other, pairs in ((self.old, self.new, self.back), (self.new, self.old, self.pairs)):
            for path in [path for path in plans[other] if isinstance(path, str) and pairs.get((path, "main"), ("", ""))[1] == "main"]:
                path = pairs[path, "main"][0]
                if path not in plans[side] and side.base(path)[1] is not None:
                    plans[side][path] = side.base(path)[0], os.path.join(side.folder, path)
        for side in (self.old, self.new):
            for path in plans[side]:
                covered[side] |= side.base(path)[1]
            if chosen is None:
                covered[side] |= self.bundle(side, libraries[side], plans[side])
        for side, other in ((self.old, self.new), (self.new, self.old)):
            more = covered[other] - covered[side] - side.mains - set(side.broken)
            covered[side] |= self.bundle(side, sorted(more & set(side.files)), plans[side])
        for side in (self.old, self.new):
            missed = sorted(changed & set(side.files) - covered[side] - set(side.broken))
            for path in missed if chosen is None else missed[:1]:
                own = "std" in path.split(os.sep)[:-1] and self.library is None
                more = f", and {len(missed) - 1} more" if len(missed) > 1 else ""
                self.skip(side, path, f"--entry leaves it out{more}" if chosen else f"programs use the library in {self.std}, not this file. Choose one with --std-root"
                          if own else "no program and no other file can use it")
            for path in sorted(changed & set(side.broken)):
                problem = side.broken[path]
                self.skip(side, path, f"line {problem.module.position(problem.start)[0]}: {problem}" if problem.module else str(problem))
        # A file that can't be read may use one that changed.
        using = moved | {path for path in self.new.files if path not in self.new.broken and (self.new.base(path)[1] or set()) & moved} if self.new.broken else set()
        for path in sorted(set(self.new.broken) - changed):
            folders = ["", *(path[:index] for index, letter in enumerate(path) if letter == os.sep)]
            if any(self.new.target(re.findall(r"\w+", parts), base)[1] in using for parts, _ in USE.findall(QUOTED.sub(b" ", self.new.files[path]).decode(errors="replace")) for base in folders):
                problem = self.new.broken[path]
                self.skip(self.new, path, f"{f'line {problem.module.position(problem.start)[0]}: ' if problem.module else ''}{problem}. It may use a changed file", False)
        if left:
            self.skip(self.new, min(left), f"--entry leaves out this program, which uses a changed file{f', and {len(left) - 1} more' if len(left) > 1 else ''}", False)
        return changed, moved, plans

    def bundle(self, side, paths, plans):
        """Plan programs that import these files. One program can import many files, but only one thing with each name."""
        groups, seen = {}, set()
        for path in paths:
            base, files = side.base(path)
            names = sorted((item for item in side.items.values() if item.path == path and item.public), key=lambda item: item.kind != "function")
            # Without a library in the project, `use std` never means one of its files.
            if files is None or self.library is None and os.path.relpath(path, base or ".").startswith("std" + os.sep):
                continue
            seen |= files
            if not names and any(path in (side.base(other)[1] or ()) for other in side.files if other != path):
                # Another file imports something that isn't public any more. That's its mistake.
                continue
            if not names and side.holder(path):
                if path in side.files and path not in side.mains:
                    self.skip(side, path, "no other file can use it, and it's in a locked package", False)
                continue
            if not names:
                # Nothing can import this file, so it's all right to make a program of it.
                file = os.path.join(side.folder, path)
                with open(file, "ab") as end:
                    end.write(b"\nfn main()->Unit = ()\n")
                plans["", base, len(plans)] = base, file
                continue
            here = groups.setdefault(base, [])
            group = next(((group, item) for group in here for item in names if item.name not in group), None)
            if not group:
                here.append({})
                group = here[-1], names[0]
            group[0][group[1].name] = path
        for base, here in groups.items():
            for group in here:
                plans["", base, len(plans)] = base, group
        return seen

    def skip(self, side, path, message, strict=True):
        row = {"version": side.label, "file": path, "message": message, "blocks": strict}
        if row not in self.unchecked:
            self.unchecked.append(row)

    def explain(self):
        """An import can be missing because its lock doesn't hold. That needs only one line for all the files that it stops."""
        rows, self.unchecked = self.unchecked, []
        for row in rows:
            side = self.new if row["version"] == "after" else self.old
            file, message = row["message"].startswith(MISSING) and side.refused(row["file"]) or (row["file"], row["message"])
            self.skip(side, file, message, row["blocks"])

    def miss(self, side, path, message):
        """Something wasn't checked. If part of this version doesn't compile, that's already known, and it's the likely reason."""
        if not any(row["blocks"] and row["version"] == side.label for row in self.failed):
            self.skip(side, path, message)

    def program(self, side, name, base, group):
        """Write a program that only imports files. Return its path and the folder where its imports start."""
        folder, lines, prefix = os.path.join(side.folder, base), [], ""
        if package := side.holder(next(iter(group.values()))):
            # A new file would break the lock. So lock the package once more, as it is now, from a folder beside it.
            folder, prefix = os.path.join(os.path.dirname(package.folder), f"{name}_{PACKAGE}"), PACKAGE + "."
            os.makedirs(folder, exist_ok=True)
            Path(folder, pkg.MANIFEST).write_text(f"{PACKAGE} ../{os.path.basename(package.folder)} {pkg.digest(package.sources, package.rows)}\n", newline="\n")
        path = os.path.join(folder, f"{name}_{ENTRY}")
        for item, file in group.items():
            standard = self.library is not None and file.startswith(self.library + os.sep)
            spelled = side.imported(os.path.relpath(file, self.library if standard else base or "."))
            lines.append(f"use {'std.' * standard}{prefix}{spelled}.{{{item}}}\n")
        Path(path).write_text("".join(lines) + "fn main()->Unit = ()\n", newline="\n")
        return path, folder

    def check(self, side, key, base, file):
        """The receipt of one program, or of several if its files can't be imported together."""
        files = [(file, os.path.join(side.folder, base))]
        if isinstance(file, dict):
            files = [self.program(side, f"g{key[2]}", base, file)]
        found = []
        while files:
            path, root = files.pop()
            std = os.path.join(side.folder, self.library) if self.library is not None else self.args.std_root
            args = SimpleNamespace(file=path, root=root, std_root=std, suite=None, jobs=1, timeout=None,
                                   skip=["tests", "inputs"], library=self.library is not None, review=False)
            receipt = Receipt(args)
            self.receipts.append(receipt)
            try:
                found.append((receipt, receipt.result()))
            except Problem as problem:
                if problem.code == "stopped":
                    raise
                if isinstance(file, dict) and len(file) > 1:
                    files = [self.program(side, f"s{key[2]}_{index}", base, {name: path}) for index, (name, path) in enumerate(file.items())]
                    file = None
                    continue
                where = file_key(problem.module.path, side.folder) if problem.module else path
                line = f"line {problem.module.position(problem.start)[0]}: " if problem.module else ""
                where = next(iter(file.values())) if where.endswith(ENTRY) and isinstance(file, dict) else file_key(os.path.join(side.folder, where), side.folder)
                self.skip(side, where, line + str(problem))
        return found

    def facts(self, side, results):
        """What the receipts say about each function: its effects, its proof in each program and what its contract refers to."""
        facts = SimpleNamespace(effects={}, lambdas={}, proofs={}, whole={}, assumed={}, claims={}, calls={}, types={}, words={}, terms={}, laws={}, doubts={}, broken={},
                                receipts={entry: [receipt for receipt, _ in found] for entry, found in results.items()})

        def key(file, name):
            return file_key(file, side.folder), name
        for entry, found in results.items():
            for receipt, result in found:
                facts.whole[entry] = next(row for row in result["checks"] if row["check"] == "proof")
                for module in receipt.source.modules.values():
                    if key(module.path, "")[0] in side.files:
                        for item, _ in module.declarations():
                            self.names(facts, module, item, key)
                            if (at := key(module.path, item.kids[0].text)) in side.items and side.items[at].has_ensures:
                                facts.laws[at] = self.law(module, item, key)
                proved = set()
                for row in result["functions"]:
                    at = key(row["file"], row["function"])
                    if "effects" in row:
                        facts.effects.setdefault(at, set()).update(row["effects"])
                    if row["proof"]:
                        facts.proofs[entry, at] = row["proof"]
                        if row["proof"]["status"] in RANKS[:2]:
                            proved.add(at)
                for (file, name), message in receipt.doubts.items():
                    facts.doubts.setdefault(key(file, name), message)
                for file, offset, effects, message in receipt.lambdas:
                    module = receipt.source.modules.get(file)
                    if owner := module and module.inside(offset):
                        facts.lambdas.setdefault(key(file, owner.name), {}).setdefault(offset, set()).update(effects)
                        if message:
                            facts.broken.setdefault(key(file, owner.name), set()).add(message)
                # A caller can add an assumption that another one already made.
                for row in result["assumed"]:
                    if row["code"] == "requires":
                        at = key(row["file"], row["function"])
                        callers = {caller for caller, called in facts.calls.items() if at in called and caller not in proved} or {at}
                        for caller in callers:
                            facts.assumed[entry, "requires", at, caller] = f"{caller[1]} calls {at[1]}, but doesn't prove its requires clause"
                    for called in row.get("calls", ()):
                        at = key(called["file"], called["function"])
                        for caller in (key(name["file"], name["function"]) for name in row["functions"]):
                            if at in facts.calls.get(caller, ()):
                                facts.assumed[entry, "returns", at, caller] = f"the proof of {caller[1]} only covers calls of {at[1]} that return"
                    if row["code"] == "recursion":
                        for name in row["functions"]:
                            at = key(name["file"], name["function"])
                            facts.assumed[entry, row["limit"], at, at] = f"the proof of {at[1]} only covers {row['limit']} nested calls"
        return facts

    def names(self, facts, module, item, key):
        """Which other declarations one refers to: in its contract, in its signature and anywhere."""
        at, claims, types, calls, words, terms = key(module.path, item.kids[0].text), set(), set(), set(), set(), set()
        waiting = [(kid, "claim" if kid.kind in (*CLAUSES, "where") else "code" if item.kind == "function" and kid is item.kids[-1] else "type") for kid in item.kids[1:]]
        while waiting:
            node, part = waiting.pop()
            waiting += [(kid, part) for kid in node.kids]
            name = module.table[node.index] if node.kind == "NAME" else None
            if part == "claim" and (isinstance(name, str) or isinstance(name, Binding) and name.kind in ("variant", "field")):
                terms.add(name if isinstance(name, str) else name.name)
            if isinstance(name, Binding) and name.kind == "variant":
                name = name.owner
            if isinstance(name, Binding) and name.kind in ("function", "record", "union", "callback type"):
                (claims if part == "claim" else types if part == "type" else calls).add(key(name.module.path, name.name))
            elif isinstance(name, str) and part == "code":
                words.add(name)
        for found, more in ((facts.claims, claims), (facts.types, types), (facts.calls, calls | claims | types), (facts.words, words), (facts.terms, terms)):
            found.setdefault(at, set()).update(more)

    def law(self, module, item, key):
        """What a law says. Parameters and locals become numbers, and other names become what they lead to."""
        numbers, meant = {}, {}
        parts = [kid for kid in item.kids[1:-1] if kid.kind in ("generics", "params")] + [item.kids[-1]]
        waiting = parts[::-1]
        while waiting:
            node = waiting.pop()
            waiting += node.kids[::-1]
            name = module.table[node.index] if node.kind == "NAME" else None
            if isinstance(name, Binding) and name.kind in ("function", "record", "union", "callback type"):
                meant[node.start] = key(name.module.path, name.name)
            elif isinstance(name, Binding) and name.kind not in ("variant", "field"):
                meant[node.start] = numbers.setdefault(id(name), len(numbers))
        return [(shape(part), [meant.get(match.start(), match[0]) for match in TOKEN.finditer(module.source, part.start, part.end) if not match[0].startswith(b"//")]) for part in parts]

    def reach(self, links, keys):
        found, waiting = set(), list(keys)
        while waiting:
            key = waiting.pop()
            if key not in found:
                found.add(key)
                waiting += links.get(key, ())
        return found

    def later(self, keys):
        """The same declarations in the new version. None stands for one that's gone. One of a library outside the project stays the same."""
        return {self.pairs.get(key, None if key in self.old.items else key) for key in keys}

    # Comparing them

    def tell(self, kind, item, message, worse=False, **details):
        row = {"kind": kind, "regression": bool(worse), "file": item.path, "line": item.line, "name": item.name, "message": message, **details}
        if row not in self.rows:
            self.rows.append(row)
        return self.rows[self.rows.index(row)]

    def altered(self, old, new):
        if old is new and old.path not in self.renames:
            # Both versions have the same file.
            return False
        return not self.same(old, old.words, new.words) or old.shape != new.shape

    def compare(self, before, after):
        altered = {b for a, b in self.pairs.items() if self.altered(self.old.items[a], self.new.items[b])}
        for a, b in sorted(self.pairs.items(), key=lambda pair: pair[1]):
            old, new = self.old.items[a], self.new.items[b]
            if a != b:
                verb = "takes the place of" if b in altered and old.name != new.name else "moved from" if old.name == new.name else "was renamed from"
                self.tell("api", new, f"{verb} {old.path + ':' if old.path != new.path else ''}{old.name}", before=old.name)
            if b in altered or old.public != new.public:
                self.signature(old, new)
                self.clauses(old, new)
                if (old.kind == "function" and old.clauses and new.clauses
                        and not self.same(old, old.head[0], new.head[0]) and (old.key, new.key) not in self.asked):
                    self.ask(old, new, f"has other type parameters: {new.signature}. It was {old.signature}")
            if old.law:
                self.promise(old, new, before, after, altered)
            elif old.may_be_law and self.body_diff(old, new, before, after, altered)[0]:
                self.law_checks.append((old.key, new.key))
            self.effects(a, b, old, new, before, after, altered)
            self.meaning(a, b, old, new, before, after, altered)
        # Nobody knows what's in a file that can't be read.
        for item in self.removed.values():
            if item.clauses and item.path not in self.new.broken:
                self.tell("contract", item, f"was removed, with its contract: {'; '.join(clause[2] for clause in item.clauses)}", True)
            elif item.path not in self.new.broken:
                self.tell("api", item, "was removed")
        for item in self.added.values():
            # An old copy elsewhere doesn't hide that another version took its place.
            old = next((self.old.items[a] for a in self.pairs if a[1] == item.name != "main" and self.old.items[a].kind == item.kind and a not in self.new.items), None)
            if old and item.path not in self.old.broken:
                self.clauses(old, item)
                if old.law:
                    self.promise(old, item, before, after, altered)
                elif old.may_be_law and self.body_diff(old, item, before, after, altered)[0]:
                    self.law_checks.append((old.key, item.key))
                if set(after.effects.get(item.key, ())) - set(before.effects.get(old.key, after.effects.get(item.key, ()))):
                    self.gained(item, before.effects[old.key], after.effects[item.key], ("can now use", "can no longer use"))
            if item.path not in self.old.broken:
                effects = sorted(after.effects[item.key]) if item.key in after.effects else None
                self.tell("api", item, "is new" + (f" and can use {', '.join(effects)}" if effects else ""), effects=effects)
                if item.kind == "function" and effects is None:
                    self.miss(self.new, item.path, f"no program uses {item.name}, so nothing checked its effects and its proof")
        self.proofs(before, after, altered)
        self.unused(before, after)
        # Markers never weaken proof obligations or suppress a witness.
        choices = {b for _, b in self.asked} | set(self.added)
        for key, item in self.new.items.items():
            previous = self.old.items.get(self.back.get(key))
            if item.intended and not (previous and previous.intended):
                self.tell("contract", item, "now marks a choice as intentional", True)
                choices.add(key)
            elif previous and previous.intended and not item.intended:
                self.tell("contract", item, "no longer marks a choice as intentional")
                choices.add(key)
        wanted = sorted(k for k in choices if self.new.items[k].has_ensures)
        self.judge(before, after, altered, wanted)

    def signature(self, old, new):
        if old.public != new.public:
            self.tell("api", new, "is public now" if new.public else "is no longer public")
        if old.kind == "function":
            if not self.same(old, old.head, new.head):
                self.tell("api", new, f"has a new signature: {new.signature}. It was {old.signature}", before=old.signature, after=new.signature)
            if old.effects is not None and new.effects is None:
                self.tell("api", new, f"no longer limits its effects to !{{{','.join(old.effects)}}}")
            return
        what = {"variant": "variant", "field_decl": "field"}.get(next((kid.kind for kid in (*new.node.kids[1:], *old.node.kids[1:]) if kid.kind in ("variant", "field_decl")), ""), "part")
        for name in [*old.parts, *(name for name in new.parts if name not in old.parts)]:
            was, now = old.parts.get(name, (None, None)), new.parts.get(name, (None, None))
            if not self.same(old, was[0], now[0]):
                message = f"has a new {what} {now[1]}" if name not in old.parts else f"no longer has the {what} {was[1]}" if name not in new.parts \
                    else f"has another {what}: {now[1]}. It was {was[1]}"
                self.tell("api", new, message, before=was[1], after=now[1])
        if not self.same(old, old.head, new.head):
            self.tell("api", new, "has another declaration")
        elif list(old.parts) != list(new.parts) and set(old.parts) == set(new.parts):
            self.tell("api", new, f"has its {what}s in another order")

    def clauses(self, old, new):
        """A clause that's gone or different is a regression, unless the new contract turns out to say as much."""
        numbered = old.kind == "type" or self.same(old, old.head[1], new.head[1])
        # With other parameters, only their names tell which one a clause means. A name that moved tells nothing.
        both = [] if numbered else [name for name in old.names if name in new.names]
        moved = [] if numbered else [name for name in both if old.names.index(name) != new.names.index(name)] if len(old.names) == len(new.names) \
            else both if both != [name for name in new.names if name in both] else []

        def equal(one, other):
            words = (one[1][0], other[1][0]) if numbered else (one[3], other[3])
            return one[0] == other[0] and one[1][1] == other[1][1] and self.same(old, *words) and not set(one[3]) & set(moved)
        left = list(new.clauses)
        gone = []
        for clause in old.clauses:
            match = next((other for other in left if equal(clause, other)), None)
            if match:
                left.remove(match)
            else:
                gone.append(clause)
        for clause in gone:
            words, other = clause[2], next((other for other in left if other[0] == clause[0]), None)
            if other:
                left.remove(other)
                message = f"has another clause: {other[2]}. It was {words}" + (", but a parameter had another place" if other[2] == words else "")
            else:
                message = f"no longer has {words}"
            self.ask(old, new, message, clause, other)
        for clause in left:
            # A new requires or where clause can make every other promise cover fewer inputs or values.
            self.ask(old, new, f"has a new clause: {clause[2]}", None, clause, clause[0] in ("requires", "where"))

    def ask(self, old, new, message, was=None, now=None, worse=True):
        """Tell that a contract is different. What that means comes later, for all of them at once."""
        details = {"before": was and was[2], "after": now and now[2]} if was or now else {}
        self.asked.setdefault((old.key, new.key), []).append((self.tell("contract", new, message, worse, **details), was, now))

    def body_diff(self, old, new, before, after, altered):
        """Whether a function's body or a declaration it calls changed."""
        def meant(words):
            return [self.pairs.get(word, None if word in self.old.items else word) if isinstance(word, tuple) else word for word in words]
        was, now = before.laws.get(old.key), after.laws.get(new.key)
        same_body = [(form, meant(words)) for form, words in was] == now if was and now else (
            self.same(old, (old.head, old.body), (new.head, new.body)) and shape(old.node.kids[-1]) == shape(new.node.kids[-1]))
        if not same_body:
            return "body", ()
        if old.key in before.calls and new.key in after.calls:
            was_callees = self.later(self.reach(before.calls, before.calls[old.key]))
            now_callees = self.reach(after.calls, after.calls[new.key])
            other = sorted({key[1] for key in now_callees if key in altered or key not in was_callees})
            if other or was_callees - now_callees:
                return "callees", other
        return None, ()

    def promise(self, old, new, before, after, altered):
        """The body of a law is its promise, so nobody has to ask what another one means."""
        kind, other = self.body_diff(old, new, before, after, altered)
        if kind == "body":
            was_text, now_text = (f"{item.signature} = {text(side.files[item.path], item.node.kids[-1].start, item.node.kids[-1].end)}" for side, item in ((self.old, old), (self.new, new)))
            told = f". It says {now_text} now. It was {was_text}" if was_text != now_text else ", and a name in it means something else now"
            self.tell("contract", new, f"is a law, so its body is its promise{told}", True, before=was_text, after=now_text)
        elif kind == "callees":
            self.tell("contract", new, f"is a law, and its body depends on {listed(other) if other else 'something that is gone'}, which changed", True)

    def allowed(self, side, keys):
        """What the function types among some declarations can do."""
        return {effect for key in keys if key in side.items and side.items[key].kind == "type" for effect in side.items[key].effects or ()}

    def gained(self, new, was, now, told, why=""):
        more, both = sorted(set(now) - set(was)), sorted(set(was) & set(now))
        if more:
            self.tell("effects", new, f"{told[0]} {', '.join(more)}" + (f", besides {', '.join(both)}" if both else "") + why, True, before=sorted(was), after=sorted(now))
        if lost := sorted(set(was) - set(now)):
            self.tell("effects", new, f"{told[1]} {', '.join(lost)}", before=sorted(was), after=sorted(now))

    def effects(self, a, b, old, new, before, after, altered):
        types = before.types.get(a, set()), after.types.get(b, set())
        if old.kind == "type":
            if old.effects != new.effects:
                self.gained(new, old.effects or (), new.effects or (), ("allows functions that use", "no longer allows functions that use"))
        given = self.allowed(self.old, self.kinds(self.old, before, types[0])), self.allowed(self.new, self.kinds(self.new, after, types[1]))
        if self.later(types[0]) != types[1]:
            self.gained(new, *given, ("can now hold functions that use" if new.kind == "type" else "can now be given or return functions that use",
                                      "can no longer hold functions that use" if new.kind == "type" else "can no longer be given or return functions that use"))
        if old.kind == "type":
            return
        was, now = before.effects.get(a, old.effects), after.effects.get(b, new.effects)
        if a not in before.effects or b not in after.effects:
            reach = self.reach(before.calls, [a]), self.reach(after.calls, [b])
            touched = reach[1] | self.later(reach[0])
            # The compiler doesn't look at a generic function that nothing calls, so what it declares isn't known to be true.
            if b in altered or touched & (altered | set(self.added)) or None in touched or a in before.calls and b in after.calls and self.later(reach[0]) != reach[1]:
                self.miss(self.new if b not in after.effects else self.old, new.path, f"no program uses {new.name}, so nothing checked its effects and its proof")
        if was is not None and now is not None:
            self.gained(new, was, now, ("can now use", "can no longer use"), "" if b in altered else ", because of what it calls")
        # Each lambda counts, because a function can have one that did this before.
        was, now = (Counter(effect for effects in facts.lambdas.get(key, {}).values() for effect in effects) for facts, key in ((before, a), (after, b)))
        if more := sorted(effect for effect in now if now[effect] > was[effect]):
            self.tell("effects", new, f"has a lambda that can now use {', '.join(more)}", True)
        # The compiler adds the effects of a function type to those of a function that uses it, so more of its own wouldn't show.
        near = after.calls.get(b, set())
        hidden = self.allowed(self.new, self.kinds(self.new, after, near.union(*(after.types.get(key, ()) for key in near)))) & after.effects.get(b, set())
        if b in altered and hidden:
            more = {key[1] for key in near - self.later(before.calls.get(a, set())) if after.effects.get(key, set()) & hidden}
            more |= {word for word in after.words.get(b, set()) - before.words.get(a, set()) if word not in PURE}
            if more:
                self.miss(self.new, new.path, f"{new.name} uses a function type that allows {', '.join(sorted(hidden))}, so it isn't known if it uses more itself now that it "
                          f"mentions {listed(sorted(more))}")

    def kinds(self, side, facts, keys):
        """Some types, and the types inside them."""
        found, waiting = set(), list(keys)
        while waiting:
            key = waiting.pop()
            if key not in found and key in side.items and side.items[key].kind == "type":
                found.add(key)
                waiting += facts.types.get(key, ())
        return found

    def meaning(self, a, b, old, new, before, after, altered):
        """A declaration can stay the same while the ones that it names change."""
        was, now = self.later(before.types.get(a, ())), after.types.get(b, set())
        if was != now and self.same(old, old.head, new.head) and b not in altered and a in before.types and b in after.types:
            message = f"means another {listed(sorted(key[1] for key in now - was)) or 'type'} now"
            if new.clauses:
                self.ask(old, new, message)
            else:
                self.tell("api", new, message)
        if new.clauses and a in before.claims and b in after.claims:
            was, now = self.later(self.reach(before.calls, before.claims[a])), self.reach(after.calls, after.claims[b])
            # Another file can declare the same name, so a contract with the same words can call something else.
            other = sorted({key[1] for key in now if key in altered or key not in was})
            # Words can look the same and mean another field, variant or built-in function.
            terms = before.terms[a] ^ after.terms[b]
            if terms and len(old.clauses) == len(new.clauses) and not any(row["kind"] == "contract" and (row["file"], row["line"]) == (new.path, new.line) for row in self.rows):
                self.ask(old, new, f"has a contract that means something else, because of {listed(sorted(terms))}")
            if other or was - now:
                self.ask(old, new, f"has a contract that depends on {listed(other) if other else 'something that is gone'}, which changed")

    def proofs(self, before, after, altered):
        entries = {}
        for entry, now in after.whole.items():
            entries[entry] = self.back.get((entry, "main"), (None,))[0] if isinstance(entry, str) else entry
            was = before.whole.get(entries[entry])
            if was and was["whole_program"] and not now["whole_program"] and isinstance(entry, str):
                self.tell("proof", self.new.items[entry, "main"], "isn't proved as a whole program any more: " + explained(now["reason"]), True)
        best = [{}, {}]
        for found, facts in zip(best, (before, after)):
            for (_, key), proof in facts.proofs.items():
                if key not in found or RANKS.index(proof["status"]) < RANKS.index(found[key]["status"]):
                    found[key] = proof
        for key, proof in best[0].items():
            if key in self.pairs and self.pairs[key] not in best[1] and proof["status"] in RANKS[:2]:
                self.miss(self.new, self.pairs[key][0], f"no proof looked at {self.pairs[key][1]} any more")
        # Compare what's known about a function overall, and then program by program. Both can get worse alone.
        pairs = [(key, best[0].get(self.back.get(key)), now, None) for key, now in best[1].items()]
        for (entry, key), now in after.proofs.items():
            old = self.back.get(key)
            if was := before.proofs.get((entries[entry], old)):
                pairs.append((key, was, now, entry))
            elif now["status"] == "refuted" and old in best[0]:
                # A new program can use a generic function with another type.
                pairs.append((key, best[0][old], now, entry))
        for key, was, now, entry in pairs:
            if key not in self.new.items or was and was["status"] == now["status"]:
                old, new = self.old.items.get(self.back.get(key)), self.new.items.get(key)
                parts = [[item.body, *(clause[1][0] for clause in item.clauses)] for item in (old, new) if item]
                if entry is None and key in altered and now["status"] == "unproved" and old and (
                        len(parts[0]) != len(parts[1]) or not all(self.same(old, one, other) for one, other in zip(*parts))):
                    # It isn't worse, but nobody should take silence for a proof.
                    self.skip(self.new, key[0], f"the contract of {key[1]} wasn't proved before and still isn't: {explained(now)}", False)
                continue
            new = self.new.items[key]
            reason = f": {explained(now)}" if "message" in now else f": {after.doubts[key]}" if now["status"] == "no contract" and key in after.doubts else ""
            if was is None:
                if now["status"] in ("unproved", "refuted"):
                    self.tell("proof", new, f"is {STATUS[now['status']]}{reason}", now["status"] == "refuted", before=None, after=now["status"])
            elif (now.get("message") == UNUSED or now.get("message", "").endswith("needs a proof of the whole program")) and not self.reach(after.calls, [key]) & (altered | set(self.added)):
                # Nothing in it changed. It's only checked as a part of something else now.
                continue
            elif {was["status"], now["status"]} == {"safe", "no contract"}:
                # Without a contract, a function is only proved along with a whole program.
                if now["status"] == "safe":
                    if key in altered:
                        self.tell("proof", new, "is proved to be safe now", before="no contract", after="safe")
                elif reason:
                    self.tell("proof", new, f"was proved to be safe and isn't any more{reason}", True, before="safe", after="no contract")
            else:
                worse = RANKS.index(now["status"]) > RANKS.index(was["status"])
                self.tell("proof", new, f"was {STATUS[was['status']]} and is now {STATUS[now['status']]}{reason if now['status'] != 'no contract' else ''}", worse,
                          before=was["status"], after=now["status"])
        for a, b in self.pairs.items():
            for message in sorted(after.broken.get(b, set()) - before.broken.get(a, set())):
                self.tell("proof", self.new.items[b], f"has a lambda that isn't safe: {message}", True)
        known = {(code, self.pairs.get(key), self.pairs.get(caller)) for _, code, key, caller in before.assumed}
        limits = {}
        for _, code, key, _ in before.assumed:
            if isinstance(code, int):
                limits[self.pairs.get(key)] = min(code, limits.get(self.pairs.get(key), code))
        for (entry, code, key, caller), message in sorted(after.assumed.items(), key=repr):
            place = self.new.items.get(caller) or self.new.items.get(key)
            if not place or (code, key, caller) in known or isinstance(code, int) and code >= limits.get(key, code + (key in self.back)):
                continue
            # A new function that assumes something is only a new function. Of the old ones, only the first that doesn't prove a clause makes a proof worse.
            first = code != "requires" or key in self.back and not any(row[:2] == (code, key) for row in known)
            self.tell("proof", place, f"adds an assumption: {message}", caller in self.back and first)

    def unused(self, before, after):
        """Name each proved function that a program no longer calls. Its contract says nothing about other code."""
        for path, name in self.back:
            entry, old = path, self.back[path, name][0]
            both = before.receipts.get(old), after.receipts.get(path)
            if name != "main" or not all(both) or None in (both[0][0].calls, both[1][0].calls):
                continue
            was, now = ({(file_key(file, side.folder), name) for file, name in self.reach(one.calls, [(one.file, "main")])}
                        for side, (one, *_) in zip((self.old, self.new), both))
            for key in was & self.pairs.keys():
                if self.pairs[key] not in now and before.proofs.get((old, key), {}).get("status") == "proved":
                    self.tell("contract", self.new.items[self.pairs[key]], f"isn't called by the program {entry} any more, and its contract only covers calls", program=entry)

    def answers(self, before, after, law_checks, wanted):
        """Ask the verifier what each changed contract means. It reads the same copies of both versions."""
        def places(side, keys):
            return [[os.path.normpath(os.path.join(side.folder, path)), name] for path, name in keys]
        questions = [places(self.old, [a]) + places(self.new, [b]) for a, b in self.asked]
        laws = [places(self.old, [a])[0] for a, _ in law_checks]
        types = [places(self.old, [a]) + places(self.new, [b]) for a, b in self.pairs.items() if self.old.items[a].kind == "type"]
        choices = places(self.new, wanted)
        request = {"compiler": self.compiler, "questions": questions, "types": types, "laws": laws, "choices": choices}
        for index, label, facts in ((0, "old", before), (1, "new", after)):
            extra = laws if index == 0 else choices
            request[label] = [{"file": receipt.file, "root": receipt.root, "std_root": receipt.args.std_root, "proved": sorted(receipt.proved), "asked": asked}
                              for receipts in facts.receipts.values() for receipt in receipts
                              if (asked := [question[index] for question in questions if question[index][0] in receipt.source.modules]
                                  + [place for place in extra if place[0] in receipt.source.modules])]
        commands = cover.Commands()
        self.receipts.append(SimpleNamespace(commands=commands))
        done = commands.run([*cover.PYTHON, str(cover.ROOT / "lab/changed_contracts.py")], str(cover.ROOT), input=json.dumps(request).encode())
        try:
            data = json.loads(done.stdout)
            return data["answers"], data["laws"], data["outcomes"]
        except (ValueError, KeyError, TypeError):
            problem = done.stderr.decode(errors="replace").strip().rpartition("\n")[2] or f"the comparison ended with {done.returncode}"
            missing = [[{"status": "unknown", "name": name, "detail": problem}] for _, name in wanted]
            return [unsure(problem)] * len(questions), [False] * len(laws), missing

    def judge(self, before, after, altered, wanted):
        """Finish the lines about changed contracts. One that keeps every old promise isn't a regression."""
        law_checks = [pair for pair in self.law_checks if pair not in self.asked]
        if not self.asked and not law_checks and not wanted:
            return
        found_answers, law_results, choices = self.answers(before, after, law_checks, wanted)
        for key, reports in zip(wanted, choices, strict=True):
            item = self.new.items[key]
            self.outcomes += [{**row, "file": item.path, "line": item.line, "intended": item.intended} for row in reports]
        for (a, b), found in zip(self.asked, found_answers):
            old, new, rows = self.old.items[a], self.new.items[b], self.asked[a, b]
            if found.get("law") and not old.law:
                self.promise(old, new, before, after, altered)
            vacuous = set(found.get("vacuous", ()))
            if found["answer"] == "kept" and any(
                    was and was[0] == "ensures" and (
                        not old.outputs & outside_old(was[3][1:])
                        or old.place(was)[1] in vacuous and input_names(was[3][1:], old.outputs))
                    for _, was, _ in rows):
                # It would follow from any contract, because no result can break it.
                found = unsure("the old clause only speaks about the inputs, like a law")
            elif old.law and not new.law and found["answer"] == "kept" and found["more"] is False:
                found = unsure("it is still a law, even though its ensures clause looks different")
            if found["answer"] != "kept":
                # A new ensures clause isn't to blame, unless it's the only line about a weaker contract.
                rows = [row for row in rows if row[0]["regression"]] or rows * (found["answer"] == "weaker")
            seen = set()
            for row, was, now in rows:
                if id(row) in seen:
                    continue
                seen.add(id(row))
                clause = new.place(now) if now and now[0] == "requires" else old.place(was) if was and was[0] == "ensures" else None
                message, details = meaning(old, new, found, clause)
                row.update(details, message=f"{row['message']}. {message}")
        for (a, b), is_law in zip(law_checks, law_results):
            if is_law:
                self.promise(self.old.items[a], self.new.items[b], before, after, altered)

    # Tests

    def test_rows(self, side, files):
        """Validate suite data with the runner's list mode. Never start a test program."""
        path = next((name for name in self.suites if name in files), None)
        if path is None:
            return None, {}
        kind, data = files[path]
        if kind != "file":
            raise Problem("usage", f"{path} must be a regular suite file")
        runner = win32.executable(win32.native("slop-test")) if os.name == "nt" else cover.ROOT / "build/slop-test"
        listed = subprocess.run([runner, "--list", "--suite", "./" + path],
                                cwd=side.folder, stdin=subprocess.DEVNULL, capture_output=True)
        if listed.returncode:
            raise Problem("usage", listed.stderr.decode(errors="replace").strip())
        rows = [line.removesuffix(b"\r") for line in data.split(b"\n") if line not in (b"", b"\r") and not line.startswith(b"#")]
        return path, {name.decode(): row for name, row in zip(listed.stdout.splitlines(), rows, strict=True)}

    def affected(self, before, now, changed, moved):
        """A check depends on its entry and transitive imports, including the old paths of moved files."""
        old_path, old = self.test_rows(self.old, before)
        new_path, new = self.test_rows(self.new, now)
        if self.args.suite and not (old_path or new_path):
            raise Problem("usage", f"cannot find suite {self.args.suite}")
        self.explain()
        checks, tests = [], []
        selected = None
        if self.args.entry:
            selected = {file_key(os.path.realpath(path), self.root) for path in self.args.entry}
            selected |= {self.back[path, "main"][0] for path in selected if (path, "main") in self.back}
        for path in sorted(selected if selected is not None else self.new.mains | self.old.mains):
            causes = set()
            for side in (self.old, self.new):
                if path in side.mains:
                    causes |= (side.base(path)[1] or side.partial.get(path, {path})) & moved
            if causes:
                checks.append({"file": path, "changed": sorted(causes), "removed": path not in self.new.files})
        for name in sorted(old.keys() | new.keys()):
            causes = set()
            included = selected is None
            if old.get(name) != new.get(name):
                causes.add(new_path if name in new else old_path)
            for rows, side in ((old, self.old), (new, self.new)):
                if name not in rows:
                    continue
                source = os.fsdecode(cover.ESCAPE.sub(cover.unescape, rows[name].split(b"\t")[1]))
                target = os.path.join(side.folder, source)
                if os.name == "nt":
                    target = win_files.local(target)
                path = file_key(os.path.realpath(target), side.folder)
                if selected and path in selected:
                    included = True
                # Suite imports start at --root. If the target or an import is
                # missing, a previous pass is no evidence about this test.
                files = side.closure(path, "") if path in side.mains else None
                if files is None:
                    causes.add(source)
                else:
                    causes |= files & moved
            if causes and included:
                tests.append({"name": name, "file": source, "changed": sorted(causes), "removed": name not in new})
        return {"files": sorted(changed), "stale_checks": checks, "affected_tests": tests, "suite": new_path or old_path,
                "tested": False, "unchecked": sorted(self.unchecked, key=lambda row: (row["file"], row["version"], row["message"]))}

    def suite(self, side, *options):
        suite = os.path.realpath(self.args.suite)
        if not Path(suite).is_relative_to(self.root):
            raise Problem("usage", "--suite must be inside the project")
        path = os.path.relpath(suite, self.root)
        if not os.path.isfile(os.path.join(side.folder, path)):
            return None
        if not os.path.realpath(os.path.join(side.folder, path)).startswith(side.folder + os.sep):
            self.skip(side, path, "this link leads out of the project")
            return None
        std = os.path.join(side.folder, self.library) if self.library is not None else self.args.std_root
        command = [str(cover.ROOT / "tools/cover.py"), "--suite", path, "--root", ".", "--json", "--jobs", str(self.args.jobs), *options,
                   *(["--std-root", std] if std else []), *(["--timeout", str(self.args.timeout)] if self.args.timeout is not None else [])]
        commands = cover.Commands(side.folder + ".tmp")
        os.makedirs(side.folder + ".tmp", exist_ok=True)
        self.receipts.append(SimpleNamespace(commands=commands))
        done = commands.run([*cover.PYTHON, *command], side.folder)
        try:
            return json.loads(done.stdout)
        except ValueError:
            problem = json.loads(done.stderr)["message"] if done.stderr.startswith(b"{") else done.stderr.decode(errors="replace").strip()
            self.skip(side, path, problem)
            return None

    def tests(self):
        before, after = self.suite(self.old), self.suite(self.new)
        if after is None:
            return self.skip(self.new, self.args.suite, "this version has no such suite") if not self.unchecked else None
        was = {row["name"]: row["status"] for row in before["tests"]} if before else {}
        now = {row["name"]: row for row in after["tests"]}
        here = SimpleNamespace(path=os.path.relpath(os.path.realpath(self.args.suite), self.root), line=1)
        for name, row in now.items():
            here.name = name
            if row["status"] != "passed":
                self.tell("tests", here, f"{row['status']}" + (", like before" if was.get(name) not in (None, "passed") else ", and passed before" if name in was else " and is new"),
                          was.get(name) in (None, "passed"))
        for name in sorted(was.keys() - now.keys()):
            here.name = name
            self.tell("tests", here, "was removed", was[name] == "passed")
        old, new = ({row[0]: row[1:] for row in (line.split(b"\t") for line in Path(side.folder, here.path).read_bytes().splitlines()) if len(row) > 1}
                    if before else {} for side in (self.old, self.new))
        for name in sorted(old.keys() & new.keys()):
            here.name = name.decode(errors="replace")
            if old[name] != new[name]:
                self.tell("tests", here, "isn't the same test any more. Its program, input or expected result is different")
        seen = {os.path.relpath(row["file"], self.new.folder) for row in after["branches"]}
        held = {path for row in after["tests"] for path in self.new.closure(os.path.relpath(row["program"], self.new.folder), "") or () if self.new.holder(path)}
        for path in sorted({item.path for item in self.new.items.values() if item.kind == "function"} - seen):
            if self.old.files.get(path) != self.new.files[path]:
                self.tell("coverage", SimpleNamespace(path=path, line=1, name=""), "changed, and nothing measures the coverage of a locked package" if path in held
                          else "changed, and no test in the suite runs a program that uses it")
        for row in after["branches"]:
            path = os.path.relpath(row["file"], self.new.folder)
            old, new = self.old.files.get(path, b"").splitlines(), self.new.files.get(path, b"").splitlines()
            if row["covered"] or old == new:
                continue
            last = File(path, self.new.files[path]).position(max(row["start"], row["end"] - 1))[0]
            lines = self.lines.setdefault(path, [block for block in difflib.SequenceMatcher(None, old, new, False).get_opcodes() if block[0] != "equal"])
            if any(start < last and row["line"] <= max(end, start + 1) for _, _, _, start, end in lines):
                place = SimpleNamespace(path=path, line=row["line"], name=row["function"])
                told = "can't be measured" if row["covered"] is None else f"never {cover.RAN[row['branch']]} in a test"
                self.tell("coverage", place, f"{row['text']}: {told}", branch=row["branch"])

    def outside(self, base, head):
        """The library can be in the same repository, but outside the root. Then both versions are checked with the new one."""
        if self.library is not None or not Path(self.std).is_relative_to(self.top):
            return
        path = os.path.relpath(self.std, self.top).replace(os.sep, "/")
        rows = [self.git("-C", self.top, "ls-tree", "-r", "-z", "--full-tree", commit, "--", path) for commit in (base, head) if commit]
        if rows[0] != rows[1] if head else self.edited(self.top, base, path):
            self.skip(SimpleNamespace(label="after"), os.path.relpath(self.std, self.root), "the standard library changed too. Use a --root that contains it")

    def result(self):
        first, dots, second = ("HEAD" if self.args.base is None else self.args.base).partition("..")
        if self.args.strict and (self.args.base is None or dots and not first):
            raise Problem("usage", "--strict needs the version to compare with, because the last commit can already have the change in it. "
                          "Write BASE, as in slop changes origin/main --strict")
        self.repository()
        if dots and self.args.head is not None:
            raise Problem("usage", "write BASE..HEAD or BASE HEAD, not both")
        if second.startswith("."):
            second = second[1:] or "HEAD"
            first = self.git("merge-base", self.commit(first or "HEAD"), self.commit(second), problem=f"{first or 'HEAD'} and {second} have no commit in common. "
                             "If this is a shallow clone, fetch more of its history").decode().strip()
        head = (second or "HEAD" if dots else None) if self.args.head is None else self.args.head
        base, head = self.commit(first or ("HEAD" if dots else "")), None if head is None else self.commit(head)
        self.outside(base, head)
        # The temporary folder can be inside the project.
        before, now = self.tree(base), self.working() if head is None else self.tree(head)
        result = self.compared(before, now)
        if head is None and self.working() != now:
            raise Problem("changed", "a file changed during the checks. Run slop changes again")
        return {"base": base, "head": head, **result}

    @contextmanager
    def versions(self, before, now):
        """Write two versions into a temporary folder and plan what to check in each."""
        with cover.temporary(".slop-changes.", ignore_cleanup_errors=True) as folder:
            # A package can be next to the project, so each copy needs a folder around it.
            folder, inner = os.path.realpath(folder), os.path.basename(self.root) or "root"
            for name in ("old", "new"):
                os.makedirs(os.path.join(folder, name, inner))
            self.old = self.side("before", os.path.join(folder, "old", inner), before)
            self.new = self.side("after", os.path.join(folder, "new", inner), now)
            self.match()
            yield self.entries()

    def compared(self, before, now):
        with self.versions(before, now) as (changed, moved, plans):
            if self.mapping:
                return self.affected(before, now, changed, moved)
            results = {self.old: {}, self.new: {}}
            with ThreadPoolExecutor(JOBS) as pool:
                try:
                    running = [(side, key, pool.submit(self.check, side, key, *plan)) for side, plan_of in plans.items() for key, plan in plan_of.items()]
                    for side, key, done in running:
                        results[side][key] = done.result()
                    self.failed = list(self.unchecked)
                    if moved:
                        self.compare(self.facts(self.old, results[self.old]), self.facts(self.new, results[self.new]))
                    if self.args.suite:
                        self.tests()
                except BaseException:
                    pool.shutdown(wait=False, cancel_futures=True)
                    self.stop()
                    raise
        self.explain()
        # What couldn't be checked in either version only needs one line.
        self.unchecked = [row for row in self.unchecked if row["version"] == "after" or {**row, "version": "after"} not in self.unchecked]
        self.unchecked.sort(key=lambda row: (row["file"], row["version"], row["message"], row["blocks"]))
        order = list(TITLES)
        self.rows.sort(key=lambda row: (order.index(row["kind"]), not row["regression"], row["file"], row["line"], row["name"], row["message"]))
        worse = sum(row["regression"] for row in self.rows)
        return {"files": sorted(changed), "regressions": worse,
                "passed": not worse and not any(row["blocks"] for row in self.unchecked), "tested": bool(self.args.suite), "changes": self.rows, "unchecked": self.unchecked,
                "outcomes": self.outcomes}

    def stop(self):
        for receipt in self.receipts:
            if receipt.commands:
                receipt.commands.stop()


# The report

def sentence(row):
    return " ".join(filter(None, (f"{row['file']}:{row['line']}", row["name"], row["message"])))


def folded(rows):
    """What wasn't checked, with files that share a reason on one line."""
    groups = {}
    for row in rows:
        groups.setdefault((row["blocks"], row["version"], row["message"]), []).append(row["file"])
    for (blocks, version, message), files in groups.items():
        yield blocks, f"{', '.join(files[:3])}{f' and {len(files) - 3} more' if len(files) > 3 else ''} {version} the change: {message}"


def heading(result):
    to = result["head"][:12] if result["head"] else "the working tree"
    worse = f"{number(result['regressions'], 'regression')}" if result["regressions"] else "no regressions"
    return f"{result['base'][:12]} to {to}: {number(len(result['files']), 'Slop file')} changed, {worse}" + ("" if result["passed"] or result["regressions"] else " found, but not everything was checked")


def clean(line):
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in line)


def lines(result, first=None, untested=UNTESTED):
    """The report for people."""
    out = [clean(first or heading(result))]
    for kind, title in TITLES.items():
        rows = [row for row in result["changes"] if row["kind"] == kind]
        if rows:
            out += ["", title, *(("! " if row["regression"] else "  ") + clean(sentence(row)) for row in rows)]
    if result.get("outcomes"):
        out += ["", "Allowed results"]
        for row in result["outcomes"]:
            first, *rest = outcome_lines(row)
            out.append(clean(f"  {row['file']}:{row['line']} {first}"))
            out.extend("  " + clean(line) for line in rest)
    if result["unchecked"]:
        out += ["", "Not checked", *(("! " if blocks else "  ") + clean(line) for blocks, line in folded(result["unchecked"]))]
    if result["files"] and not result["tested"]:
        out += ["", untested]
    return out


def report(result):
    print("\n".join(lines(result)))


def report_affected(result, markdown):
    for title, key in (("Stale checks", "stale_checks"), ("Affected tests", "affected_tests")):
        print(f"### {title}\n" if markdown else title)
        for row in result[key]:
            label = row.get("name", row["file"]) + (" (removed)" if row["removed"] else "")
            line = f"{label}  ←  {', '.join(row['changed'])}"
            print("- " + code(line) if markdown else "  " + clean(line))
        if not result[key]:
            print("  No suite found." if key == "affected_tests" and not result["suite"] else "  None")
    if result["unchecked"]:
        print("### Not checked\n" if markdown else "Not checked")
        for _, line in folded(result["unchecked"]):
            print("- " + code(line) if markdown else "  " + clean(line))


def code(words):
    """Text from the source can't leave its code span."""
    words = clean(words)
    ticks = "`" * (max(map(len, re.findall("`+", words)), default=0) + 1)
    space = " " if words.startswith("`") or words.endswith("`") else ""
    return f"{ticks}{space}{words}{space}{ticks}"


def markdown(result):
    print(f"### Slop changes\n\n{heading(result)}")
    for kind, title in TITLES.items():
        rows = [row for row in result["changes"] if row["kind"] == kind]
        if rows:
            print(f"\n**{title}**\n")
            for row in rows:
                print(f"- {'❌ ' if row['regression'] else ''}{code(sentence(row))}")
    if result.get("outcomes"):
        print("\n**Allowed results**\n")
        for row in result["outcomes"]:
            print("- " + code(f"{row['file']}:{row['line']} " + " ".join(outcome_lines(row))))
    if result["unchecked"]:
        print("\n**Not checked**\n")
        for blocks, line in folded(result["unchecked"]):
            print(f"- {'❌ ' if blocks else ''}{code(line)}")
    if result["files"] and not result["tested"]:
        print(f"\n{UNTESTED}")


def main():
    parser = argparse.ArgumentParser(prog="slop changes", description=__doc__)
    parser.add_argument("base", metavar="BASE", nargs="?", help="the old version (default: HEAD). BASE..HEAD also works")
    parser.add_argument("head", metavar="HEAD", nargs="?", help="the new version (default: the files in the folder)")
    parser.add_argument("--entry", metavar="FILE", action="append", help="only check this program")
    parser.add_argument("--root", metavar="DIR", help="the folder where imports start (default: the current folder)")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to check with")
    parser.add_argument("--suite", metavar="FILE", help="also run the tests in this suite, for both versions")
    parser.add_argument("--jobs", metavar="N", type=int, default=1, help="run up to N tests at once")
    parser.add_argument("--timeout", metavar="MS", type=int, help="stop a test after this many milliseconds")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--strict", action="store_true", help="exit with 1 after a regression, or if part of the change couldn't be checked. Needs BASE")
    mode.add_argument("--affected", action="store_true", help="List affected tests and stale checks without running tests.")
    form = parser.add_mutually_exclusive_group()
    form.add_argument("--json", action="store_true", help="print one JSON object, or the error as JSON")
    form.add_argument("--markdown", action="store_true", help="print a comment for a pull request")
    args = parser.parse_args()
    # Trees and bindings point at each other until the end, so looking for garbage finds none.
    gc.disable()
    cover.handle_signals()
    # Trees can be deep, and the checks run in threads.
    threading.stack_size((128 if os.name == "nt" else 256) << 20)
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        if sys.stdout is None:
            raise Problem("usage", "standard output must be open")
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        result = Changes(args).result()
    except Problem as problem:
        complain(args, problem, "changes")
        return 2
    except OSError as error:
        complain(args, Problem("usage", f"{error.filename}: {error.strerror}" if error.filename else str(error)), "changes")
        return 2
    show = markdown if args.markdown else report
    if args.affected:
        show = lambda result: report_affected(result, args.markdown)
    if (status := deliver("changes", args, result, show)) is not None:
        return status
    return int(args.strict and not result["passed"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
