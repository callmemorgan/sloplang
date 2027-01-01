"""Find the declaration that each name in a Slop program refers to.

The compiler parses the source. The rules here follow its scopes
(modules.slop, check.slop and callbacks.slop) and also cover the places that
it skips: contracts and generic functions that nobody calls.
"""

import bisect
import contextlib
import errno
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if os.name == "nt":
    from lab import win_files

if __package__:
    from .pkg import MANIFEST, Locks, Refused
    from .tree_reader import read_tree
else:
    from pkg import MANIFEST, Locks, Refused
    from tree_reader import read_tree

RECORDS = {"record", "private_record", "opaque_record"}
CALLBACKS = {"callback", "static_callback"}
BINDS = {"bind", "mutable", "typed_bind", "typed_mutable", "ghost"}
SHIFTS = {"<<", ">>"}
BITWISE = SHIFTS | {"&", "|", "^", "%"}
CLAUSES = {"requires", "ensures", "decreases", "invariant", "prove"}
CONTRACT_CALLS = {"old", "all", "byte", "decimal", "concat", "count_byte", "trunc_div", "trunc_rem"}
NUMBERS = {"u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "usize", "isize", "f64"}
BOOL, BYTES, USIZE, INTEGER, NUMBER = ("Bool", ()), ("Bytes", ()), ("usize", ()), ("integer", ()), ("number", ())

# What _ means in a pattern. The arm doesn't need that value, and nothing can be put there.
SKIPPED = "_ in a pattern"

USE = re.compile(r"\buse\s+(\w+(?:\s*\.\s*\w+)*)\s*\.\s*\{([^{}]*)")
# These read the bytes of a file that may not even parse.
QUOTED = re.compile(rb'"(?:\\.|[^"\\\n])*"|//[^\r\n]*')
MAIN = re.compile(rb"fn(?<!\wfn)\s+main\b")
STORED = re.compile(rb"\bstatic\s+fn\b")
# The folder that slop mcp works in. It never reads a project's file outside it, even to see whether that uses a name.
CONFINED = os.environ.get("SLOP_CONFINED")
# It also leaves out files over this size in bytes, because it reads every file again for each question.
LARGEST = 4 << 20
MESSAGES = {"nesting": "this is nested too deeply", "tree depth": "this is nested too deeply"}

# The tree is as deep as the longest chain of operators.
sys.setrecursionlimit(1_000_000)


class Problem(Exception):
    """A reason to leave every file alone."""

    def __init__(self, code, message, module=None, start=None, end=None, **details):
        super().__init__(message)
        self.code, self.module, self.start, self.end, self.details = code, module, start, end, details
        # How many files loaded first, and whether the import could still start at another folder.
        self.read, self.elsewhere = 0, False


class Died(Problem):
    """The compiler itself failed, for example because something killed it. So nobody knows anything about the file, and it may work next time."""


class Node:
    __slots__ = ("kind", "start", "end", "kids", "text", "index")

    def __init__(self, kind, start, end, kids):
        self.kind, self.start, self.end, self.kids, self.text, self.index = kind, start, end, kids, None, None


class Binding:
    """One declaration. `leaf` is the name where it is declared."""

    __slots__ = ("kind", "module", "leaf", "owner", "node", "type", "formals", "members", "result", "public", "mutable", "hole")

    def __init__(self, kind, module, leaf, owner=None, node=None, type=None):
        self.kind, self.module, self.leaf, self.owner, self.node, self.type = kind, module, leaf, owner, node, type
        self.formals, self.members, self.result, self.public = [], [], None, False
        # Whether it can change, and the hole that it starts as.
        self.mutable, self.hole = False, None

    @property
    def name(self):
        return self.leaf.text

    @property
    def key(self):
        return self.module.path, self.leaf.index


class Hole:
    """An expression that is still written as `_`, with the names and effects that it can use. No list of effects means that
    any are allowed."""

    def __init__(self, leaf, owner, names, logic, kind, effects):
        self.leaf, self.owner, self.names, self.logic, self.kind, self.effects = leaf, owner, names, logic, kind, effects
        # What the code around it says about its type, the fields that it reads from it, and what later lines say about a
        # local that starts as it.
        self.type, self.fields, self.hints = None, set(), []


class File:
    def __init__(self, path, source):
        self.path, self.source, self.starts = path, source, None

    def position(self, offset):
        if self.starts is None:
            # Whoever asks once hardly ever asks again.
            self.starts = []
            return self.source.count(b"\n", 0, offset) + 1, offset - self.source.rfind(b"\n", 0, offset)
        if not self.starts:
            self.starts = [0, *(end.end() for end in re.finditer(rb"\n", self.source))]
        line = bisect.bisect_right(self.starts, offset)
        return line, offset - self.starts[line - 1] + 1


class Place(str):
    """The folder of a locked package, where its own imports start. The project that locks it decides which other packages they can reach."""

    def __new__(cls, locks, package):
        place = super().__new__(cls, package.folder)
        place.locks, place.package = locks, package
        return place


class Module(File):
    """A parsed file. Its imports start at the folder `base`."""

    def __init__(self, path, label, source, tree, base):
        super().__init__(path, source)
        self.label, self.base, self.standard = label, base, base is None
        # The name of the package that holds it, if a project locks that. Then nobody can change the file without breaking the lock.
        self.locked = base.package.name if isinstance(base, Place) else None
        self.root, self.names, self.shape = tree
        self.declared = tuple((node.kids[0], True) if node.kind == "public" else (node, False)
                              for node in self.root.kids if node.kind != "use")
        self.visibility = {node.kids[0].text: public for node, public in self.declared}
        self.has_main = any(node.kind == "function" and node.kids[0].text == "main" for node, _ in self.declared)
        self.uses, self.spelled = [], set()
        self.clear()

    def clear(self):
        # A name refers to a Binding, or keeps its text if nothing declares it.
        self.table = [None] * len(self.names)
        self.types, self.values, self.own, self.clashes, self.unknown, self.holes = {}, {}, {}, {}, {}, {}
        # The modules that this one imports, as they were when its names were resolved.
        self.after = None

    def declarations(self):
        return iter(self.declared)

    def inside(self, offset):
        """The declaration that contains a byte."""
        index = bisect.bisect_right(self.declared, offset, key=lambda entry: entry[0].start) - 1
        return self.table[self.declared[index][0].kids[0].index] if index >= 0 else None


def annotated(output, source):
    """The tree that the compiler printed for a source, its names in order, and its shape."""
    names, shape = [], []

    def make_node(kind, start, end, kids):
        shape.append((kind, len(kids)))
        node = Node(kind, start, end, kids)
        if not kids and kind == "NAME":
            node.text = source[start:end].decode()
            names.append(node)
        return node

    root = read_tree(output, len(source), make_node)
    names.sort(key=lambda name: name.start)
    for index, name in enumerate(names):
        name.index = index
    return root, names, shape


def below(path, folder):
    """The part of a path that comes after a folder, or None if it's somewhere else."""
    if os.name == "nt":
        path, folder = os.path.normpath(path), os.path.normpath(folder)
        prefix = folder.rstrip(os.sep) + os.sep
        return path[len(prefix):] if os.path.normcase(path).startswith(os.path.normcase(prefix)) else None
    folder = folder.rstrip(os.sep) + os.sep
    return path[len(folder):] if path.startswith(folder) else None


def hidden(rest):
    """Whether a part of a path starts with a dot."""
    return any(part.startswith(".") for part in rest.split(os.sep))


def read(path):
    return win_files.read(path) if os.name == "nt" else Path(path).read_bytes()


class Program:
    """Modules reached from one or more files below the folder `root`. If someone chose that folder, imports start there."""

    def __init__(self, compiler, root, std, overlay=None, trees=None, chosen=False, loose=False):
        self.compiler, self.root, self.std, self.chosen = str(compiler), root, std, chosen
        # An editor still wants to know what a name means while somebody changes the package that declares it.
        self.loose = loose
        self.overlay, self.trees = overlay or {}, {} if trees is None else trees
        self.modules, self.words, self.projects, self.folders = {}, {}, {}, None
        # A lookup can skip bodies that don't mention the name. Declarations and signatures still apply everywhere.
        self.reference = None

    def tree(self, source, path):
        if source in self.trees:
            return self.trees[source]
        result = subprocess.run([self.compiler, "--tree", "--json"], input=source, capture_output=True, check=False)
        if result.returncode or not result.stdout:
            text = result.stderr.decode(errors="replace").strip()
            try:
                issue = json.loads(text)
                message, start, end = issue["message"], issue["start"], issue["end"]
            except (ValueError, KeyError, TypeError):
                raise Died("does_not_compile", text or f"the compiler exited with {result.returncode}") from None
            raise Problem("does_not_compile", MESSAGES.get(message, message), File(path, source), start, end)

        self.trees[source] = annotated(result.stdout, source)
        return self.trees[source]

    def label(self, path):
        folder, prefix = (self.std, "std/") if self.standard(path) else (self.root, "")
        try:
            return prefix + os.path.relpath(path, folder)
        except ValueError:
            raise Problem("module_outside_root", f"{path} is on another drive. Choose a --root that contains it") from None

    def standard(self, path):
        return below(path, str(self.std)) is not None

    def bases(self, path):
        """Where a file's imports can start: its own folder, then each one above it, up to the root."""
        folder, found = os.path.dirname(path), []
        if below(path, self.root) is None and not self.standard(path):
            return self.places(path) or [self.root]
        while below(folder, self.root):
            found.append(folder)
            folder = os.path.dirname(folder)
        return [self.root, *found] if self.chosen else [*found, self.root]

    def locks(self, base):
        """The locked packages of a program whose imports start at a folder, or None."""
        if isinstance(base, Place):
            return base.locks
        if base not in self.projects:
            self.projects[base] = None
            if base and os.path.lexists(os.path.join(base, MANIFEST)):
                try:
                    self.projects[base] = Locks(base, self.std, self.drift if self.loose else None)
                except Refused as problem:
                    self.projects[base] = problem
        found = self.projects[base]
        if isinstance(found, Refused):
            raise Problem(found.code, str(found), File(found.file, found.data), found.start, found.end)
        return found if found and found.packages else None

    def places(self, path):
        """Where the imports of a file in a locked package start, for each project below the root that locks it."""
        locks, broken = self.every()
        found = [Place(one, package) for one in locks if (package := one.holding(path))]
        if broken and not found and below(path, self.root) is None:
            raise broken
        return found

    def every(self):
        """The locks of each project below the root, and the first problem with one."""
        found, broken = [], None
        if self.folders is None:
            self.folders = manifests(self.root)
        for base in self.folders:
            try:
                found.append(self.locks(base))
            except Problem as problem:
                broken = broken or problem
        return list(filter(None, found)), broken

    def beside(self):
        """The sources of locked packages that aren't below the root, by path."""
        return {path: source for locks in self.every()[0] for path, source in locks.files().items()
                if os.path.basename(path) != MANIFEST and below(path, self.root) is None}

    def drift(self, problem):
        """Accept packages that differ from their locks, and nothing else."""
        if problem.code != "package_digest":
            raise problem

    def package(self, parts, base):
        """The locked package that an import leads to, or None."""
        locks = self.locks(base) if len(parts) > 1 and parts[0] != "std" else None
        return locks.packages.get(parts[0]) if locks else None

    def onward(self, parts, base):
        """Where the imports of an imported file start."""
        package = self.package(parts, base)
        return Place(self.locks(base), package) if package else base

    def locked(self):
        """The manifests and the sources of all locked packages that the loaded files can reach, by path."""
        return {path: data for base in {module.base for module in self.modules.values()} if (locks := self.locks(base)) for path, data in locks.files().items()}

    def holder(self, path):
        """The package that a file belongs to and the manifest that locks it, or None. This looks in every project below the root. A broken
        lock still counts."""
        for base in manifests(self.root):
            locks = Locks(base, report=lambda problem: None)
            if package := locks.holding(path):
                return package, locks.file
        return None

    def target(self, parts, base):
        """The file that an import names, as written and without links."""
        library, package = len(parts) > 1 and parts[0] == "std", self.package(parts, base)
        folder = self.std if library else package.folder if package else base or self.std
        spelled = os.path.join(folder, *parts[1 if library or package else 0:]) + ".slop"
        if os.name == "nt":
            try:
                win_files.unlinked(spelled)
            except OSError as error:
                problem = Problem("module_not_found", f"cannot read {spelled}: {error.strerror}")
                problem.elsewhere = True
                raise problem from None
        return spelled, os.path.realpath(spelled)

    def links(self, module, base):
        """The files that a module imports if its imports start at a folder."""
        uses = []
        for node in module.root.kids:
            if node.kind == "use":
                parts = [part.text for part in node.kids[0].kids]
                package, owner = self.package(parts, base), base.package if isinstance(base, Place) else None
                if package and parts[0] not in self.locks(base).visible(owner):
                    folder = owner.folder if owner and owner.rows else self.locks(base).root
                    self.miss("package_undeclared", f"{parts[0]} is not declared in {os.path.join(folder, MANIFEST)}", module, node.kids[0])
                spelled, target = self.target(parts, base)
                if not os.path.isfile(target) and target not in self.overlay:
                    advice = f"It isn't in {package.folder}" if package else f"Check {'--std-root' if parts[0] == 'std' else '--root'}"
                    self.miss("module_not_found", f"cannot find {'.'.join(parts)}. {advice}", module, node.kids[0])
                folder = package.folder if package else base
                if base and not self.standard(target) and below(target, folder) is None:
                    self.miss("module_outside_root", f"{'.'.join(parts)} is a link to a file outside {folder}", module, node.kids[0])
                if base and not package and not owner and (locks := self.locks(base)) and (package := locks.holding(target)):
                    self.miss("package_alias", f"{'.'.join(parts)} is in the package {package.name}. Import it by that name", module, node.kids[0])
                uses.append((node, spelled, target))
        return uses

    def miss(self, code, message, module, node):
        """The compiler refuses this import, so the file's imports have to start at another folder."""
        problem = Problem(code, message, module, node.start, node.end)
        problem.elsewhere = True
        raise problem

    def load(self, path, base):
        """Read a file and everything it imports. Keep nothing if any of it fails."""
        first, waiting, found, seen = path, [(path, base)], {}, set()
        try:
            while waiting:
                path, base = waiting.pop()
                known = self.modules.get(path) or found.get(path)
                if path in seen or known and (known.standard or known.base == base and getattr(known.base, "locks", None) is getattr(base, "locks", None)):
                    continue
                seen.add(path)
                if known:
                    # Another program imports this file too. It has to mean the same thing in both.
                    uses = self.links(known, base)
                    for (node, _, target), (_, _, other) in zip(known.uses, uses):
                        if target != other:
                            advice = "" if self.chosen else ". Pass --root to choose where imports start"
                            raise Problem("unsupported", f"this means {self.label(target)} in one program and "
                                          f"{self.label(other)} in another{advice}", known, node.kids[0].start, node.kids[0].end)
                else:
                    label = self.label(path) if not isinstance(base, Place) or self.standard(path) else f"{base.package.name}/{os.path.relpath(path, base)}"
                    if label.startswith(".." + os.sep):
                        raise Problem("module_outside_root", f"{path} is outside {self.root}. Choose a --root that contains it")
                    try:
                        source = self.overlay[path] if path in self.overlay else read(path)
                    except OSError as error:
                        raise Problem("module_not_found", f"cannot read {path}: {error.strerror}") from None
                    known = Module(path, label, source, self.tree(source, path), None if self.standard(path) else base)
                    known.uses = uses = self.links(known, base)
                    found[path] = known
                known.spelled.update((spelled, target) for _, spelled, target in uses)
                waiting += [(target, self.onward([part.text for part in node.kids[0].kids], base)) for node, _, target in reversed(uses)]
            every = {**self.modules, **found}
            for module in found.values():
                for use, _, target in module.uses:
                    public = every[target].visibility
                    if every[target].has_main:
                        self.miss("does_not_compile", f"{every[target].label} has a main, so nothing can import it", module,
                                  use.kids[0])
                    for leaf in use.kids[1:]:
                        if not public.get(leaf.text):
                            reason = "is private in" if leaf.text in public else "is not declared in"
                            self.miss("does_not_compile", f"{leaf.text} {reason} {every[target].label}", module, leaf)
        except Problem as problem:
            problem.read = len(found)
            raise
        self.modules.update(found)
        return self.modules[first]

    def find(self, path):
        """Load a file with the first base that the compiler could accept."""
        path = os.path.realpath(path)
        problems, first, before = [], None, self.modules
        for base in self.bases(path):
            self.modules = dict(before)
            try:
                module = self.load(path, base)
                loaded = dict(self.modules)
                # If its imports could also start elsewhere, the types can show that they do.
                works = next(self.others(module), None) is None or self.accepts(module)
                self.modules = loaded
                if works:
                    return module
                first = first or (module, loaded)
            except Problem as problem:
                self.modules = before
                if not problem.elsewhere and (problem.code != "unsupported" or self.accepts(File(path, read(path)), base)):
                    raise
                problems.append(problem)
        if first:
            self.modules = first[1]
            return first[0]
        self.modules = before
        if below(path, self.root) is not None:
            for base in self.places(path):
                # Only the project declares the packages that this one imports.
                with contextlib.suppress(Problem):
                    return self.load(path, base)
        # The base that got furthest is the likeliest one.
        raise max(problems, key=lambda problem: problem.read)

    def accepts(self, file, base=None):
        """Tell whether a file compiles if its imports start at a folder."""
        source = file.source if MAIN.search(file.source) else file.source + b"\nfn main()->Unit = ()\n"
        command = [self.compiler, "--json", "--no-verify", "--file", file.path, "--root", base or file.base, "--std-root", str(self.std),
                   "--overlay-stdin"]
        code = subprocess.run(command, input=source, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode
        if code < 0:
            raise Died("does_not_compile", f"the compiler exited with {code}")
        return not code

    def others(self, module):
        """Other folders where a file's imports could start and lead to different files, with what it then imports."""
        for base in self.bases(module.path) if not module.standard else ():
            if base != module.base:
                try:
                    uses = self.links(module, base)
                    if [target for _, _, target in uses] == [target for _, _, target in module.uses]:
                        continue
                    for use, _, target in uses:
                        public = {node.kids[0].text for node, public in self.load(target, base).declarations() if public}
                        if self.modules[target].has_main or not public.issuperset(leaf.text for leaf in use.kids[1:]):
                            break
                    else:
                        yield base, listed(uses)
                except Problem as problem:
                    if not problem.elsewhere:
                        yield base, listed(uses)

    def imports(self, path):
        """What a file that may not even parse seems to import: pairs of a file and the names it lists."""
        try:
            text = QUOTED.sub(b" ", read(path)).decode(errors="replace")
        except OSError:
            return []
        rows, seen = [(re.findall(r"\w+", parts), set(re.findall(r"\w+", names))) for parts, names in USE.findall(text)], []
        for base in self.bases(path):
            found, works = [], True
            for parts, names in rows:
                target = self.target(parts, base)[1]
                try:
                    public = {node.kids[0].text for node, public in self.load(target, base).declarations() if public}
                    works = works and names <= public
                except Problem as problem:
                    works = works and not problem.elsewhere and problem.code != "module_not_found"
                found.append((target, names))
            if works:
                return found
            seen += found
        return seen

    def reach(self, module):
        """The module and everything it imports."""
        seen, waiting = {}, [module.path]
        while waiting:
            path = waiting.pop()
            if path not in seen:
                seen[path] = self.modules[path]
                waiting += [target for _, _, target in self.modules[path].uses]
        return seen

    def reserved(self, name, probe="fn {}()->Unit = ()"):
        """Why the compiler refuses a name, or an empty string. Asking keeps the list in one place."""
        if (name, probe) not in self.words:
            # The probe stands in for the text of a file that exists.
            command = [self.compiler, "--json", "--no-verify", "--file", next(iter(self.modules)), "--overlay-stdin"]
            source = (probe.format(name) + "\nfn main()->Unit = ()\n").encode()
            result = subprocess.run(command, input=source, capture_output=True, check=False)
            self.words[name, probe] = json.loads(result.stderr)["message"] if result.returncode else ""
        return self.words[name, probe]

    def builtin(self, name):
        """Whether a name means something in a file that never declares it. A program may still declare its own."""
        calls = self.reserved(name, "fn probe_{0}()->Unit = {{ {0}() }}")
        named = self.reserved(name, "fn probe_{0}(x:{0})->Unit = ()")
        return not calls.startswith(("unknown function", "private operation", "filter must")) or not named.startswith("unknown type")

    @property
    def stores(self):
        """Tell whether a file under the root declares a stored function type. If so, a generic function can receive one as a T."""
        if "static fn" not in self.words:
            self.words["static fn"] = any(STORED.search(source) and STORED.search(QUOTED.sub(b" ", source))
                                          for _, source in sources(self.root, tuple(self.modules)) if isinstance(source, bytes))
        return self.words["static fn"]

    def may_call(self, type, owner):
        """Tell whether a value can be a function. The compiler finds out what a T is only once something calls the owner."""
        return is_callback(type) or (is_formal(type) or type is None and bool(owner.formals)) and self.stores

    def matched(self, module, node):
        """The type that the arms of a match belong to."""
        for arm in node.kids[1:]:
            for label in arm.kids[0].kids or arm.kids[:1]:
                found = module.table[label.index]
                if isinstance(found, Binding) and found.kind == "variant":
                    return found.owner, (None,) * len(found.owner.formals)
                if isinstance(found, Binding) and found.kind == "record":
                    return found, (None,) * len(found.formals)
                if found in ("Ok", "Err"):
                    # Without a name for its value, an arm stands for an empty one.
                    empty = {other.kids[0].text for other in node.kids[1:] if len(other.kids) == 2}
                    return "Result", tuple(("Unit", ()) if name in empty else None for name in ("Ok", "Err"))
        return None

    def dependents(self, changed):
        """The changed modules and all modules that import them, directly or through another module."""
        users, waiting, seen = {}, list(changed), set()
        for path, module in self.modules.items():
            for _, _, target in module.uses:
                users.setdefault(target, []).append(path)
        while waiting:
            path = waiting.pop()
            if path not in seen:
                seen.add(path)
                waiting += users.get(path, ())
        return seen

    def resolve(self):
        """Find out what each name means. A module that was resolved before stays as it is, unless something that it imports is new."""
        after = {path: [self.modules[target] for _, _, target in module.uses] for path, module in self.modules.items()}
        stale = self.dependents(path for path, module in self.modules.items() if module.after != after[path])
        fresh = [module for path, module in self.modules.items() if path in stale]
        for step in (declare, import_names, signatures, bodies):
            for module in fresh:
                if step is declare:
                    module.clear()
                step(self, module)
        for module in fresh:
            module.after = after[module.path]


def listed(uses):
    return [(target, {leaf.text for leaf in use.kids[1:]}) for use, _, target in uses]


def sources(root, inside=(), links=None):
    """Read each Slop file under a folder once. Skip hidden names, except the folders on the way to the files `inside`. In
    place of a file that cannot be read, give the error. Add every visible link and where it leads to `links`."""
    seen, closed, tops = set(), [], [root]
    for top in tops:
        waiting = [(top, os.path.realpath(top))]
        while waiting:
            folder, real = waiting.pop()
            if CONFINED:
                # The folder can have become a link in the meantime.
                real = os.path.realpath(folder)
            try:
                with os.scandir(folder) as found:
                    entries = sorted(found, key=lambda entry: entry.name)
            except OSError as error:
                closed.append((os.path.realpath(error.filename), error))
                continue
            inner, files = [], []
            for entry in entries:
                # What a folder holds is known without asking about each path. Only links need more.
                if os.name == "nt" and win_files.reparse(entry.path):
                    # A junction isn't a symlink as far as scandir is concerned.
                    continue
                linked, holds = entry.is_symlink(), is_folder(entry)
                if linked and holds:
                    path = os.path.realpath(entry.path)
                    rest = below(path, root)
                    if rest is not None and hidden(rest) and path not in tops:
                        # A visible link can lead into a hidden folder.
                        tops.append(path)
                if linked and links is not None and not entry.name.startswith("."):
                    # It can go away in the meantime.
                    with contextlib.suppress(OSError):
                        links.append((entry.path, os.readlink(entry.path)))
                if holds:
                    if not linked and (not entry.name.startswith(".") or any(below(path, entry.path) is not None for path in inside)):
                        inner.append((entry.path, os.path.join(real, entry.name)))
                elif entry.name.endswith(".slop") and not entry.name.startswith("."):
                    files.append(os.path.realpath(entry.path) if linked else os.path.join(real, entry.name))
            for path in files:
                if CONFINED and below(path, root) is None:
                    continue
                if path not in seen and (os.path.isfile(path) or not os.path.exists(path)):
                    seen.add(path)
                    try:
                        if CONFINED and os.path.getsize(path) > LARGEST:
                            raise OSError(errno.EFBIG, f"files over {LARGEST >> 20} MiB are left out", path)
                        if os.name == "nt" and CONFINED:
                            source = win_files.read(path, LARGEST + 1)
                            if len(source) > LARGEST:
                                raise OSError(errno.EFBIG, f"files over {LARGEST >> 20} MiB are left out", path)
                            yield path, source
                        else:
                            yield path, read(path)
                    except OSError as error:
                        yield path, error
            waiting += reversed(inner)
    yield from closed


def manifests(root):
    """The folders with a slop.packages below a root, in order. Skip hidden folders and links to others."""
    found, waiting = [], [root]
    while waiting:
        folder = waiting.pop()
        with contextlib.suppress(OSError), os.scandir(folder) as entries:
            for entry in entries:
                if entry.name == MANIFEST:
                    found.append(folder)
                elif (not entry.name.startswith(".") and entry.is_dir(follow_symlinks=False)
                      and not (os.name == "nt" and win_files.reparse(entry.path))):
                    waiting.append(entry.path)
    return sorted(found)


def is_folder(entry):
    try:
        return entry.is_dir()
    except OSError:
        return False


# Declarations and imports

def clash(module, leaf, other, reason="already means"):
    """Two declarations that cannot share a name. Keep the first report for a leaf."""
    module.clashes.setdefault(leaf.index, (reason, other))


def add(module, leaf, binding, table):
    """Types and values share one set of names, except that a union may share its name with one of its variants."""
    name = leaf.text
    for known in (module.types.get(name), module.values.get(name)):
        if known and known is not binding and not ({known, known.owner} & {binding, binding.owner}
                                                  and {known.kind, binding.kind} == {"union", "variant"}):
            clash(module, leaf, known)
            return
    table[name] = binding


def declare(program, module):
    for node, public in module.declarations():
        kind = ("record" if node.kind in RECORDS else "callback" if node.kind in CALLBACKS
                else "union" if node.kind == "tags" else "function")
        kids = node.kids
        item = Binding("callback type" if kind == "callback" else kind, module, kids[0], node=node)
        item.public = public
        module.table[kids[0].index] = item
        module.own.setdefault(item.name, item)
        if kind != "function":
            add(module, kids[0], item, module.types)
        if kind in ("function", "record"):
            add(module, kids[0], item, module.values)
        seen = {}
        for formal in kids[1].kids if len(kids) > 1 and kids[1].kind == "generics" else ():
            leaf = formal.kids[0]
            parameter = Binding("type parameter", module, leaf, item)
            for bound in formal.kids[1:]:
                # Only Copy compiles, but a draft can have anything here.
                for word in module.names:
                    if bound.start <= word.start < bound.end:
                        module.table[word.index] = word.text
            module.table[leaf.index] = parameter
            if seen.setdefault(leaf.text, parameter) is not parameter:
                clash(module, leaf, seen[leaf.text])
            item.formals.append(parameter)
        seen = {}
        for kid in kids:
            if kid.kind in ("field_decl", "variant"):
                leaf = kid.kids[0]
                member = Binding("variant" if kid.kind == "variant" else "field", module, leaf, item, kid)
                member.public = public
                module.table[leaf.index] = member
                item.members.append(member)
                if kid.kind == "variant":
                    add(module, leaf, member, module.values)
                if seen.setdefault(leaf.text, member) is not member:
                    clash(module, leaf, seen[leaf.text])


def import_names(program, module):
    for use, _, target in module.uses:
        for part in use.kids[0].kids:
            module.table[part.index] = part.text
        listed = set()
        for leaf in use.kids[1:]:
            item = program.modules[target].own.get(leaf.text)
            module.table[leaf.index] = item or leaf.text
            if not item:
                continue
            if leaf.text in listed:
                clash(module, leaf, item)
            listed.add(leaf.text)
            if item.kind != "function":
                add(module, leaf, item, module.types)
            if item.kind in ("function", "record"):
                add(module, leaf, item, module.values)
            for member in item.members if item.kind == "union" else ():
                known = module.values.get(member.name) or module.types.get(member.name)
                if known and known is not member and known is not item:
                    clash(module, leaf, known, f"brings in {member.name}, which already means")
                else:
                    module.values[member.name] = member


# Types. A type is a pair of its name, or Binding, and its arguments. None means unknown.

def written(module, node, formals):
    """The type that a type expression names."""
    head = node.kids[0] if node.kind == "type_apply" else node
    name = head.text
    if node.kind == "type_apply" and name == "Result":
        found = name
    else:
        found = formals.get(name) or module.types.get(name) or name
    module.table[head.index] = found
    return found, tuple(written(module, kid, formals) for kid in node.kids[1:]) if node.kind == "type_apply" else ()


def is_formal(type):
    return type is not None and isinstance(type[0], Binding) and type[0].kind == "type parameter"


def is_plain(type):
    """Tell whether a value of this type can neither be nor hold a function or a record."""
    return type is not None and isinstance(type[0], str) and type[0] != "fn" and all(map(is_plain, type[1]))


def is_callback(type):
    return type is not None and (type[0] == "fn" or isinstance(type[0], Binding) and type[0].kind == "callback type")


def join(left, right):
    """Combine what two expressions with one type say about it."""
    if left is None or right is not None and (left[0] in ("number", "plain") or left == INTEGER and right[0] in NUMBERS - {"f64"}):
        return right
    if right is None or left[0] != right[0] or len(left[1]) != len(right[1]):
        return left
    return left[0], tuple(map(join, left[1], right[1]))


def could(have, want):
    """Tell whether a type can be another one, as far as both are known."""
    if have is None or want is None or is_formal(have) or have[0] == "plain":
        return True
    if have[0] in ("number", "integer") and want[0] in NUMBERS:
        return want[0] != "f64" or have == NUMBER
    if want[0] in ("number", "plain"):
        return want[0] == "plain" or have[0] in NUMBERS or have[0] == "integer"
    if want == INTEGER:
        return have[0] in NUMBERS - {"f64"} or have[0] == "number"
    return have[0] == want[0] and len(have[1]) == len(want[1]) and all(map(could, have[1], want[1]))


def fill(type, known):
    if type is None:
        return None
    if is_formal(type):
        return known.get(type[0])
    return type[0], tuple(fill(part, known) for part in type[1])


def learn(pattern, actual, known):
    """Work out type parameters from an argument."""
    if pattern is None or actual is None:
        return
    if is_formal(pattern):
        known[pattern[0]] = join(known.get(pattern[0]), actual)
    elif is_callback(pattern) and pattern[0] != "fn" and actual[0] == "fn":
        inner = {}
        for part, given in zip((*pattern[0].type, pattern[0].result), actual[1]):
            learn(part, given, inner)
        for part, formal in zip(pattern[1], pattern[0].formals):
            learn(part, inner.get(formal), known)
    elif pattern[0] == "Vec" and pattern[1] and actual[0] == "Bytes":
        learn(pattern[1][0], ("u8", ()), known)
    elif pattern[0] == actual[0]:
        for part, given in zip(pattern[1], actual[1]):
            learn(part, given, known)


def element(type):
    if type is None:
        return None
    return type[1][0] if type[0] == "Vec" and type[1] else ("u8", ()) if type[0] in ("Bytes", "ByteVec", "ByteView") else None


def signatures(program, module):
    for node, _ in module.declarations():
        item = module.table[node.kids[0].index]
        kids, formals = item.node.kids, {formal.name: formal for formal in item.formals}
        for member in item.members:
            if len(member.node.kids) > 1:
                member.type = written(module, member.node.kids[1], formals)
        first = 2 if item.formals else 1
        if item.kind == "callback type":
            item.type = tuple(written(module, kid, formals) for kid in kids[first].kids)
            item.result = written(module, kids[first + 1], formals)
        elif item.kind == "function":
            for group in kids[first].kids:
                type = written(module, group.kids[-1], formals)
                if group.kind in ("borrowed", "exclusive_slice"):
                    type = BYTES if type == ("u8", ()) and group.kind == "borrowed" else ("Vec", (type,))
                for leaf in group.kids[:-1]:
                    parameter = Binding("parameter", module, leaf, item, type=type)
                    parameter.mutable = group.kind in ("exclusive", "exclusive_slice")
                    module.table[leaf.index] = parameter
                    item.members.append(parameter)
            item.result = written(module, kids[first + 1], formals)
        for kid in kids:
            if kid.kind == "effects":
                for leaf in kid.kids:
                    module.table[leaf.index] = leaf.text


# Function bodies and contracts

def bodies(program, module):
    # Finding a hole changes type inference in the rest of the file.
    word = program.reference
    if word and any(leaf.text == "_" for leaf in module.names):
        word = None
    for node, _ in module.declarations():
        if word and module.source.find(word, node.start, node.end) < 0:
            continue
        item = module.table[node.kids[0].index]
        scope = Scope(program, module, item)
        if node.kind == "function":
            frames = [{}]
            for parameter in item.members:
                scope.bind(frames, parameter)
            for kid in node.kids[:-1]:
                if kid.kind in CLAUSES:
                    scope.out = item.result if kid.kind == "ensures" else None
                    scope.read(kid.kids[0], frames, True)
            scope.out = None
            scope.read(node.kids[-1], frames, False)
            scope.expect(node.kids[-1], item.result)
        elif node.kids[-1].kind == "where":
            scope.read(node.kids[-1].kids[0], [{field.name: field for field in item.members}], True)


def limited(outer, effects):
    """The effects that both lists allow. No list allows any effect."""
    return outer if effects is None else effects if outer is None else [effect for effect in effects if effect in outer]


def declared_effects(item):
    return next(([leaf.text for leaf in kid.kids] for kid in item.node.kids if kid.kind == "effects"), None)


class Scope:
    def __init__(self, program, module, owner):
        self.program, self.module, self.owner, self.out = program, module, owner, None
        self.effects = declared_effects(owner)
        self.formals = {formal.name: formal for formal in owner.formals}

    def find(self, frames, name, logic):
        for frame in reversed(frames):
            # Only later claims can read a ghost.
            if name in frame and (logic or frame[name].kind != "ghost"):
                return frame[name]
        return None

    def bind(self, frames, binding):
        """Slop has no shadowing. Lambdas hide more than the compiler reports, so be strict there too."""
        module, leaf = binding.module, binding.leaf
        module.table[leaf.index] = binding
        known = self.find(frames, leaf.text, True)
        if known:
            clash(module, leaf, known)
        elif leaf.text in module.values and self.program.may_call(binding.type, self.owner):
            clash(module, leaf, module.values[leaf.text])
        frames[-1][leaf.text] = binding

    def new(self, kind, leaf, frames, type=None):
        binding = Binding(kind, self.module, leaf, self.owner, type=type)
        self.bind(frames, binding)
        return binding

    def note(self, leaf, meaning):
        self.module.table[leaf.index] = meaning

    def hole(self, leaf, frames, logic, kind):
        names = {name: binding for frame in frames for name, binding in frame.items() if logic or binding.kind != "ghost"}
        self.module.holes[leaf.index] = Hole(leaf, self.owner, names, logic, kind, self.effects)

    def place(self, leaf, frames, logic, bound=False, kind="place"):
        """The name before a dot or bracket is a local, or the type in a claim about T.max."""
        local = self.find(frames, leaf.text, logic)
        if not local and leaf.text == "_":
            self.hole(leaf, frames, logic, kind)
        if not local and bound and leaf.text != "out":
            self.note(leaf, logic and (self.formals.get(leaf.text) or self.module.types.get(leaf.text)) or leaf.text)
            return leaf.text, ()
        self.note(leaf, local or leaf.text)
        if not local and leaf.text == "out" and logic:
            return self.out
        return local.type if local else None

    def member(self, type, leaf, logic):
        name = leaf.text
        if type is not None and isinstance(type[0], Binding) and type[0].kind == "record":
            for field in type[0].members:
                if field.name == name:
                    self.note(leaf, field)
                    return fill(field.type, dict(zip(type[0].formals, type[1])))
        self.note(leaf, name)
        if type is None or is_formal(type):
            self.module.unknown[leaf.index] = logic, self.owner
            return None
        return USIZE if name == "len" else None

    def value(self, leaf, frames, logic):
        local = self.find(frames, leaf.text, logic)
        found = local or self.module.values.get(leaf.text)
        if logic and not local and leaf.text in ("stdout", "stderr"):
            # In a claim these are what the function writes.
            found = None
        self.note(leaf, found or leaf.text)
        if not found and leaf.text == "_":
            self.hole(leaf, frames, logic, "value")
        if local:
            return local.type
        if not found:
            return self.out if leaf.text == "out" else None
        if found.kind == "variant":
            return found.owner, (None,) * len(found.owner.formals)
        if found.kind == "function":
            return "fn", (*(parameter.type for parameter in found.members), found.result)
        return None

    def callee(self, leaf, frames, logic):
        """A call looks past ordinary locals."""
        name = leaf.text
        local, found = self.find(frames, name, logic), self.module.values.get(name)
        if local and is_callback(local.type):
            return local
        if logic and name in CONTRACT_CALLS and not (name in {"all", "byte", "decimal", "concat"} and not local and found
                                                     and found.kind in ("record", "variant")):
            # A constructor comes before the operators that have these names.
            return name
        if found:
            return local if local and logic and found.kind != "function" else found
        if local and (local.type is None or is_formal(local.type)) and name not in ("Ok", "Err", "filter") \
                and not self.program.builtin(name):
            return local
        return name

    def call(self, node, frames, logic):
        callee, arguments = node.kids[0], node.kids[1:]
        if node.kind == "pipe":
            callee, arguments = node.kids[1], [node.kids[0], *node.kids[2:]]
        head = callee.kids[0] if callee.kind == "type_apply" else callee
        given = [written(self.module, kid, self.formals) for kid in callee.kids[1:]] if callee.kids else []
        found = self.callee(head, frames, logic)
        self.note(head, found)
        name, known = head.text, {}
        if not isinstance(found, Binding):
            hint = USIZE if name == "all" else None
            if name == "filter" and arguments:
                first = self.read(arguments[0], frames, logic)
                self.expect(arguments[0], ("Vec", (None,)))
                outer, self.effects = self.effects, limited(self.effects, ["io", "alloc", "state"])
                for argument in arguments[1:]:
                    self.argument(argument, frames, logic, (element(first),))
                self.effects = outer
                return first
            types = [self.argument(argument, frames, logic, (hint,)) for argument in arguments]
            first = types[0] if types else None
            if name == "move" and arguments and arguments[0].kind == "variable" and arguments[0].kids[0].index in self.module.holes:
                # Only a name can move.
                self.module.holes[arguments[0].kids[0].index].kind = "move"
            if name in ("Vec", "byte_vec"):
                return ("Vec", tuple(given)) if name == "Vec" else ("ByteVec", ())
            if name in ("Ok", "Err"):
                return "Result", (first, None) if name == "Ok" else (None, first)
            if name in ("move", "old") or name in NUMBERS:
                return first if name not in NUMBERS else (name, ())
            # A built-in call can only return a function or a record that it was given.
            return ("plain", ()) if self.owner.formals and all(map(is_plain, types)) and self.program.builtin(name) else None
        if found.kind == "variant":
            owner, wanted, result = found.owner, [found.type], None
        elif found.kind in ("record", "function"):
            owner, wanted, result = found, [member.type for member in found.members], found.result
        elif is_callback(found.type) and found.type[0] != "fn":
            owner, wanted, result = found.type[0], list(found.type[0].type), found.type[0].result
            given = found.type[1]
        else:
            owner, wanted, result = None, [], None
        known.update(zip(owner.formals if owner else (), given))
        if found.kind == "function" and len(arguments) == len(wanted) - 1 and found.members[0].name == "self":
            # The compiler passes the caller's self.
            receiver = self.find(frames, "self", logic)
            learn(wanted[0], receiver.type if receiver else None, known)
            wanted = wanted[1:]
        elif found.module.label == "std/stream.slop" and len(arguments) == len(wanted) - 1:
            # A filter before the call supplies the second argument.
            wanted = [wanted[0], *wanted[2:]]
        wanted += [None] * (len(arguments) - len(wanted))
        # The other arguments can decide the types that a lambda receives.
        for argument, type in sorted(zip(arguments, wanted), key=lambda pair: pair[0].kind == "lambda"):
            hints = ()
            if argument.kind == "lambda" and is_callback(type):
                inner = dict(zip(type[0].formals, (fill(part, known) for part in type[1])))
                hints = tuple(fill(part, inner) for part in type[0].type)
            outer = self.effects
            if argument.kind == "lambda" and is_callback(type) and type[0] != "fn":
                # Only a stored function has effects of its own. Any other callback runs as part of the function around it.
                stored = type[0].node.kind == "static_callback"
                self.effects = limited(None if stored else outer, declared_effects(type[0]))
            learn(type, self.argument(argument, frames, logic, hints), known)
            self.effects = outer
        for argument, type in zip(arguments, wanted):
            self.expect(argument, fill(type, known))
        if found.kind in ("variant", "record"):
            return owner, tuple(known.get(formal) for formal in owner.formals)
        return fill(result, known)

    def operator(self, node):
        return next((self.module.source[kid.start:kid.end].decode() for kid in node.kids if kid.kind in ("OP", "CMP")), "")

    def expect(self, node, type):
        """Record what the holes that give this node its value have to be."""
        if type is None:
            return
        if node.kind in ("variable", "borrow_mut"):
            hole, local = self.module.holes.get(node.kids[0].index), self.module.table[node.kids[0].index]
            if hole:
                hole.type = type if hole.type in (None, INTEGER, NUMBER) else join(hole.type, type)
            elif isinstance(local, Binding) and local.hole:
                local.hole.hints.append((type, node.start))
        elif node.kind in ("add", "sub", "minus", "binary", "complement") and type[0] in NUMBERS:
            # What a shift counts by has a type of its own.
            for kid in node.kids[:1] if self.operator(node) in SHIFTS else node.kids:
                self.expect(kid, type)
        elif node.kind in ("call", "pipe"):
            callee, arguments = node.kids[0], node.kids[1:]
            if node.kind == "pipe":
                callee, arguments = node.kids[1], [node.kids[0], *node.kids[2:]]
            head = callee.kids[0] if callee.kids else callee
            found = self.module.table[head.index] if head.kind == "NAME" else None
            if found == "move":
                wanted = [type]
            elif type[0] == "Result" and found in ("Ok", "Err"):
                wanted = type[1][found == "Err":][:1]
            elif isinstance(found, Binding) and found.kind in ("record", "variant") and type[0] is (found.owner or found):
                parts = [found.type] if found.kind == "variant" else [member.type for member in found.members]
                wanted = [fill(part, dict(zip(type[0].formals, type[1]))) for part in parts]
            elif isinstance(found, Binding) and found.kind == "function" and found.formals:
                known = {}
                learn(found.result, type, known)
                wanted = [fill(member.type, known) for member in found.members]
                if found.module.label == "std/stream.slop" and len(arguments) == len(wanted) - 1:
                    wanted = [wanted[0], *wanted[2:]]
            else:
                return
            for kid, part in zip(arguments, wanted):
                self.expect(kid, part)
        elif node.kind in ("block", "scratch", "arm"):
            # A block can be empty.
            if node.kids:
                self.expect(node.kids[-1], type)
        elif node.kind in ("branch", "match"):
            for kid in node.kids[1:]:
                self.expect(kid, type)

    def argument(self, node, frames, logic, hints):
        if node.kind != "lambda":
            return self.read(node, frames, logic)
        inner, types = [*frames, {}], []
        for index, leaf in enumerate(kid for kid in node.kids[:-1] if kid.kind == "NAME"):
            types.append(hints[index] if index < len(hints) else None)
            self.new("quantified name" if logic else "lambda parameter", leaf, inner, types[-1])
        return "fn", (*types, self.read(node.kids[-1], inner, logic))

    def arm(self, node, subject, frames, logic):
        labels = node.kids[0].kids if node.kids[0].kind == "alternatives" else node.kids[:1]
        payload, fields = None, ()
        for leaf in labels:
            found = self.module.values.get(leaf.text)
            if subject and subject[0] == "Result" and leaf.text in ("Ok", "Err"):
                self.note(leaf, leaf.text)
                payload = subject[1][leaf.text == "Err"] if len(subject[1]) == 2 else None
                continue
            self.note(leaf, found or leaf.text)
            if found and found.kind == "variant" and (leaf.text not in ("Ok", "Err") or subject and not is_formal(subject)):
                known = subject[1] if subject and subject[0] is found.owner else ()
                payload = fill(found.type, dict(zip(found.owner.formals, known)))
            elif found and found.kind == "record":
                # The names stand for the fields, in order.
                known = subject[1] if subject and subject[0] is found else ()
                fields = [fill(field.type, dict(zip(found.formals, known))) for field in found.members]
        inner = [*frames, {}]
        for index, leaf in enumerate(node.kids[1:-1]):
            if leaf.text == "_":
                self.note(leaf, SKIPPED)
                continue
            self.new("payload", leaf, inner, fields[index] if index < len(fields) else payload)
            case = self.module.values.get(leaf.text)
            if case and case.kind == "variant":
                clash(self.module, leaf, case)
        return self.read(node.kids[-1], inner, logic)

    def sequence(self, nodes, frames, logic):
        last = None
        for node in nodes:
            last = self.read(node, frames, logic)
        return last

    def read(self, node, frames, logic):
        """Resolve one expression or statement and return its type if it is easy to tell."""
        kind, kids = node.kind, node.kids
        if kind == "variable":
            return self.value(kids[0], frames, logic)
        if kind in ("call", "pipe"):
            return self.call(node, frames, logic)
        if kind in ("field", "length", "borrow_mut"):
            type = self.place(kids[0], frames, logic, kind == "field" and kids[1].text in ("min", "max"),
                              "mut" if kind == "borrow_mut" and len(kids) == 1 else "place")
            for leaf in kids[1:]:
                type = self.member(type, leaf, logic)
            return type
        if kind == "project":
            type = self.read(kids[0], frames, logic)
            if kids[0].kind == "variable" and kids[0].kids[0].index in self.module.holes:
                self.module.holes[kids[0].kids[0].index].fields.add(kids[1].text)
            return self.member(type, kids[1], logic)
        if kind in ("index", "slot_index", "slice"):
            named = kids[0].kind == "NAME"
            type = self.place(kids[0], frames, logic) if named else self.read(kids[0], frames, logic)
            self.sequence(kids[1:], frames, logic)
            return type if kind == "slice" else element(type)
        if kind == "method":
            type = self.read(kids[0], frames, logic)
            self.note(kids[1], kids[1].text)
            self.sequence(kids[2:], frames, logic)
            if kids[0].kind == "borrow_mut" and kids[0].kids[0].index in self.module.holes:
                self.module.holes[kids[0].kids[0].index].kind = "place"
            if kids[1].text in ("push", "set"):
                self.expect(kids[-1], element(type))
            return type if kids[1].text == "view" else element(type) if kids[1].text == "pop" else None
        if kind in ("block", "scratch"):
            return self.sequence(kids, [*frames, {}], logic)
        if kind in BINDS:
            type = self.read(kids[-1], frames, logic or kind == "ghost")
            if len(kids) == 3:
                type = written(self.module, kids[1], self.formals)
                self.expect(kids[-1], type)
            local = self.new("ghost" if kind == "ghost" else "local", kids[0], frames, type)
            local.mutable = kind in ("mutable", "typed_mutable")
            if kids[-1].kind == "variable":
                local.hole = self.module.holes.get(kids[-1].kids[0].index)
            return None
        if kind == "assign":
            type = self.place(kids[0], frames, logic)
            self.read(kids[1], frames, logic)
            self.expect(kids[1], type)
            return None
        if kind in ("return", "store"):
            type = self.read(kids[0], frames, logic) if kind == "store" else self.owner.result
            self.sequence(kids[kind == "store":], frames, logic)
            for kid in kids[-1:]:
                self.expect(kid, type)
            return None
        if kind in CLAUSES:
            self.read(kids[0], frames, True)
            return None
        if kind == "range_loop":
            self.sequence(kids[1:3], frames, logic)
            inner = [*frames, {}]
            self.new("loop variable", kids[0], inner, USIZE)
            self.sequence(kids[3:], inner, logic)
            return None
        if kind == "loop":
            # The condition, any invariants and the measure come before the body.
            count = next(index for index, kid in enumerate(kids) if index and kid.kind != "invariant") + 1
            self.sequence(kids[:count], frames, logic)
            self.sequence(kids[count:], [*frames, {}], logic)
            return None
        if kind == "match":
            subject, result = self.read(kids[0], frames, logic), None
            for arm in kids[1:]:
                result = join(result, self.arm(arm, subject, frames, logic))
            self.expect(kids[0], self.program.matched(self.module, node))
            return result
        if kind == "branch":
            self.read(kids[0], frames, logic)
            result = None
            for kid in kids[1:]:
                result = join(result, self.read(kid, frames, logic))
            return result
        if kind == "lambda":
            return self.argument(node, frames, logic, ())
        if kind == "string":
            return BYTES
        if kind in ("number", "real"):
            return "number", ()
        if kind == "try":
            type, result = self.read(kids[0], frames, logic), self.owner.result
            if result and result[0] == "Result" and len(result[1]) == 2:
                self.expect(kids[0], ("Result", (None, result[1][1])))
            return type[1][0] if type and type[0] == "Result" and type[1] else None
        result, policy, types = None, False, []
        for kid in kids:
            if kid.kids or kid.kind not in ("NAME", "NUMBER", "REAL", "STRING", "OP", "CMP"):
                types.append((kid, self.read(kid, frames, logic)))
                result = join(result, types[-1][1])
            elif kid.kind == "OP":
                policy = self.module.source[kid.end - 1:kid.end] == b"?"
        if self.module.holes and kind in ("add", "sub", "minus", "binary", "complement", "compare"):
            # Both sides have one type. Any kind of value can be equal to another, and only integers have bits.
            operator = self.operator(node)
            rest = None if operator in ("==", "!=") else INTEGER if kind == "complement" or operator in BITWISE else NUMBER
            if operator in SHIFTS:
                # The two numbers of a shift can have different types.
                result = None
            for kid, _ in types:
                self.expect(kid, rest if result is None or result[0] in ("number", "plain") else result)
            result = types[0][1] if operator in SHIFTS else result
        if kind in ("compare", "both", "either", "negate", "yes", "no"):
            return BOOL
        if policy:
            return "Result", (result, None)
        return result if kind in ("add", "sub", "minus", "binary", "complement") else None
