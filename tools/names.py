"""Find the declaration that each name in a Slop program refers to.

The compiler parses the source. The rules here follow its scopes
(modules.slop, check.slop and callbacks.slop) and also cover the places that
it skips: contracts and generic functions that nobody calls.
"""

import bisect
import json
import os
from pathlib import Path
import re
import subprocess
import sys

RECORDS = {"record", "private_record", "opaque_record"}
CALLBACKS = {"callback", "static_callback"}
BINDS = {"bind", "mutable", "typed_bind", "typed_mutable", "ghost"}
CLAUSES = {"requires", "ensures", "decreases", "invariant", "prove"}
CONTRACT_CALLS = {"old", "all", "byte", "decimal", "concat", "count_byte", "trunc_div", "trunc_rem"}
NUMBERS = {"u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "usize", "isize", "f64"}
BOOL, BYTES, USIZE = ("Bool", ()), ("Bytes", ()), ("usize", ())

USE = re.compile(r"\buse\s+(\w+(?:\s*\.\s*\w+)*)\s*\.\s*\{([^{}]*)")
# These read the bytes of a file that may not even parse.
QUOTED = re.compile(rb'"(?:\\.|[^"\\\n])*"|//[^\n]*')
MAIN = re.compile(rb"\bfn\s+main\b")
STORED = re.compile(rb"\bstatic\s+fn\b")
MESSAGES = {"nesting": "this is nested too deeply", "tree depth": "this is nested too deeply", "Invalid": "unknown character",
            "UnclosedString": "unclosed string", "BadEscape": "unknown escape"}

# The tree is as deep as the longest chain of operators.
sys.setrecursionlimit(1_000_000)


class Problem(Exception):
    """A reason to leave every file alone."""

    def __init__(self, code, message, module=None, start=None, end=None, **details):
        super().__init__(message)
        self.code, self.module, self.start, self.end, self.details = code, module, start, end, details
        # How many files loaded first, and whether the import could still start at another folder.
        self.read, self.elsewhere = 0, False


class Node:
    __slots__ = ("kind", "start", "end", "kids", "text", "index")

    def __init__(self, kind, start, end, kids):
        self.kind, self.start, self.end, self.kids, self.text, self.index = kind, start, end, kids, None, None


class Binding:
    """One declaration. `leaf` is the name where it is declared."""

    __slots__ = ("kind", "module", "leaf", "owner", "node", "type", "formals", "members", "result", "public")

    def __init__(self, kind, module, leaf, owner=None, node=None, type=None):
        self.kind, self.module, self.leaf, self.owner, self.node, self.type = kind, module, leaf, owner, node, type
        self.formals, self.members, self.result, self.public = [], [], None, False

    @property
    def name(self):
        return self.leaf.text

    @property
    def key(self):
        return self.module.path, self.leaf.index


class File:
    def __init__(self, path, source):
        self.path, self.source = path, source

    def position(self, offset):
        line = self.source.count(b"\n", 0, offset) + 1
        return line, offset - (self.source.rfind(b"\n", 0, offset) + 1) + 1


class Module(File):
    """A parsed file. Its imports start at the folder `base`."""

    def __init__(self, path, label, source, tree, base):
        super().__init__(path, source)
        self.label, self.base, self.standard = label, base, base is None
        self.root, self.names, self.shape = tree
        self.uses, self.spelled = [], set()
        self.clear()

    def clear(self):
        # A name refers to a Binding, or keeps its text if nothing declares it.
        self.table = [None] * len(self.names)
        self.types, self.values, self.own, self.clashes, self.unknown = {}, {}, {}, {}, {}

    def declarations(self):
        for node in self.root.kids:
            if node.kind == "public":
                yield node.kids[0], True
            elif node.kind != "use":
                yield node, False

    def inside(self, offset):
        """The declaration that contains a byte."""
        nodes = [node for node, _ in self.declarations()]
        index = bisect.bisect_right(nodes, offset, key=lambda node: node.start) - 1
        return self.table[nodes[index].kids[0].index] if index >= 0 else None

    @property
    def has_main(self):
        return any(node.kind == "function" and node.kids[0].text == "main" for node, _ in self.declarations())


class Program:
    """Modules reached from one or more files below the folder `root`. If someone chose that folder, imports start there."""

    def __init__(self, compiler, root, std, overlay=None, trees=None, chosen=False):
        self.compiler, self.root, self.std, self.chosen = str(compiler), root, std, chosen
        self.overlay, self.trees = overlay or {}, {} if trees is None else trees
        self.modules, self.words = {}, {}

    def tree(self, source, path):
        if source in self.trees:
            return self.trees[source]
        result = subprocess.run([self.compiler, "--tree"], input=source, capture_output=True, check=False)
        if result.returncode or not result.stdout:
            text = result.stderr.decode(errors="replace").strip()
            found = re.match(r"(\w+) (\d+) (\d+) (.*)", text, re.S)
            if not found:
                raise Problem("does_not_compile", text or f"the compiler exited with {result.returncode}")
            message = MESSAGES.get(found[4], found[4])
            if found[1] == "syntax" and not message.startswith("expected"):
                message = "expected " + message
            raise Problem("does_not_compile", message, File(path, source), int(found[2]), int(found[3]))
        stack, names, shape = [], [], []
        for row in result.stdout.decode().splitlines():
            _, start, end, count, kind = row.split()
            count = int(count)
            kids = stack[len(stack) - count:]
            if count:
                del stack[len(stack) - count:]
            node = Node(kind, int(start), int(end), kids)
            if kind == "NAME":
                node.text = source[node.start:node.end].decode()
                names.append(node)
            shape.append((kind, count))
            stack.append(node)
        # A pipe lists its input before its callee, as the source does.
        names.sort(key=lambda name: name.start)
        for index, name in enumerate(names):
            name.index = index
        self.trees[source] = stack[0], names, shape
        return self.trees[source]

    def label(self, path):
        folder, prefix = (self.std, "std/") if self.standard(path) else (self.root, "")
        return prefix + os.path.relpath(path, folder)

    def standard(self, path):
        return path.startswith(str(self.std) + os.sep)

    def bases(self, path):
        """Where a file's imports can start: its own folder, then each one above it, up to the root."""
        folder, found = os.path.dirname(path), []
        while folder != self.root and folder.startswith(self.root.rstrip(os.sep) + os.sep):
            found.append(folder)
            folder = os.path.dirname(folder)
        return [self.root, *found] if self.chosen else [*found, self.root]

    def target(self, parts, base):
        """The file that an import names, as written and without links."""
        library = len(parts) > 1 and parts[0] == "std"
        spelled = (os.path.join(self.std, *parts[1:]) if library else os.path.join(base or self.std, *parts)) + ".slop"
        return spelled, os.path.realpath(spelled)

    def links(self, module, base):
        """The files that a module imports if its imports start at a folder."""
        uses = []
        for node in module.root.kids:
            if node.kind == "use":
                parts = [part.text for part in node.kids[0].kids]
                spelled, target = self.target(parts, base)
                if not os.path.isfile(target) and target not in self.overlay:
                    option = "--std-root" if parts[0] == "std" else "--root"
                    self.miss("module_not_found", f"cannot find {'.'.join(parts)}. Check {option}", module, node.kids[0])
                if base and not self.standard(target) and not target.startswith(base.rstrip(os.sep) + os.sep):
                    self.miss("module_outside_root", f"{'.'.join(parts)} is a link to a file outside {base}", module, node.kids[0])
                uses.append((node, spelled, target))
        return uses

    def miss(self, code, message, module, node):
        """The compiler refuses this import, so the file's imports have to start at another folder."""
        problem = Problem(code, message, module, node.start, node.end)
        problem.elsewhere = True
        raise problem

    def load(self, path, base):
        """Read a file and everything it imports. Keep nothing if any of it fails."""
        first, waiting, found, seen = path, [path], {}, set()
        try:
            while waiting:
                path = waiting.pop()
                known = self.modules.get(path) or found.get(path)
                if path in seen or known and (known.standard or known.base == base):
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
                    label = self.label(path)
                    if label.startswith(".." + os.sep):
                        raise Problem("module_outside_root", f"{path} is outside {self.root}. Choose a --root that contains it")
                    try:
                        source = self.overlay[path] if path in self.overlay else Path(path).read_bytes()
                    except OSError as error:
                        raise Problem("module_not_found", f"cannot read {path}: {error.strerror}") from None
                    known = Module(path, label, source, self.tree(source, path), None if self.standard(path) else base)
                    known.uses = uses = self.links(known, base)
                    found[path] = known
                known.spelled.update((spelled, target) for _, spelled, target in uses)
                waiting += [target for _, _, target in reversed(uses)]
            every = {**self.modules, **found}
            for module in found.values():
                for use, _, target in module.uses:
                    public = {node.kids[0].text: public for node, public in every[target].declarations()}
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
                if not problem.elsewhere and (problem.code != "unsupported" or self.accepts(File(path, Path(path).read_bytes()), base)):
                    raise
                problems.append(problem)
        if first:
            self.modules = first[1]
            return first[0]
        self.modules = before
        # The base that got furthest is the likeliest one.
        raise max(problems, key=lambda problem: problem.read)

    def accepts(self, file, base=None):
        """Tell whether a file compiles if its imports start at a folder."""
        source = file.source if MAIN.search(file.source) else file.source + b"\nfn main()->Unit = ()\n"
        command = [self.compiler, "--json", "--no-verify", "--file", file.path, "--root", base or file.base, "--std-root", str(self.std),
                   "--overlay-stdin"]
        return not subprocess.run(command, input=source, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode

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
            text = QUOTED.sub(b" ", Path(path).read_bytes()).decode(errors="replace")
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

    def resolve(self):
        for step in (declare, import_names, signatures, bodies):
            for module in self.modules.values():
                if step is declare:
                    module.clear()
                step(self, module)


def listed(uses):
    return [(target, {leaf.text for leaf in use.kids[1:]}) for use, _, target in uses]


def sources(root, inside=()):
    """Read each Slop file under a folder once. Skip hidden names, except the folders on the way to the files `inside`. In
    place of a file that cannot be read, give the error."""
    seen, closed, waiting = set(), [], [root]
    for top in waiting:
        for folder, inner, names in os.walk(top, onerror=lambda error: closed.append((os.path.realpath(error.filename), error))):
            for name in inner:
                path = os.path.realpath(os.path.join(folder, name))
                if os.path.islink(os.path.join(folder, name)) and path.startswith(root.rstrip(os.sep) + os.sep) \
                        and os.sep + "." in path[len(root.rstrip(os.sep)):] and path not in waiting:
                    # A visible link can lead into a hidden folder.
                    waiting.append(path)
            inner[:] = sorted(name for name in inner if not name.startswith(".")
                              or any(path.startswith(os.path.join(folder, name) + os.sep) for path in inside))
            for name in sorted(names):
                path = os.path.realpath(os.path.join(folder, name))
                if name.endswith(".slop") and not name.startswith(".") and path not in seen \
                        and (os.path.isfile(path) or not os.path.exists(path)):
                    seen.add(path)
                    try:
                        yield path, Path(path).read_bytes()
                    except OSError as error:
                        yield path, error
    yield from closed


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
    if left is None or left[0] in ("number", "plain") and right is not None:
        return right
    if right is None or left[0] != right[0] or len(left[1]) != len(right[1]):
        return left
    return left[0], tuple(map(join, left[1], right[1]))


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
                    type = "Vec", (type,)
                for leaf in group.kids[:-1]:
                    parameter = Binding("parameter", module, leaf, item, type=type)
                    module.table[leaf.index] = parameter
                    item.members.append(parameter)
            item.result = written(module, kids[first + 1], formals)
        for kid in kids:
            if kid.kind == "effects":
                for leaf in kid.kids:
                    module.table[leaf.index] = leaf.text


# Function bodies and contracts

def bodies(program, module):
    for node, _ in module.declarations():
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
        elif node.kids[-1].kind == "where":
            scope.read(node.kids[-1].kids[0], [{field.name: field for field in item.members}], True)


class Scope:
    def __init__(self, program, module, owner):
        self.program, self.module, self.owner, self.out = program, module, owner, None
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
        self.bind(frames, Binding(kind, self.module, leaf, self.owner, type=type))

    def note(self, leaf, meaning):
        self.module.table[leaf.index] = meaning

    def place(self, leaf, frames, logic, bound=False):
        """The name before a dot or bracket is a local, or the type in a claim about T.max."""
        local = self.find(frames, leaf.text, logic)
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
                and not self.program.reserved(name):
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
                for argument in arguments[1:]:
                    self.argument(argument, frames, logic, (element(first),))
                return first
            types = [self.argument(argument, frames, logic, (hint,)) for argument in arguments]
            first = types[0] if types else None
            if name == "Vec":
                return "Vec", tuple(given)
            if name in ("Ok", "Err"):
                return "Result", (first, None) if name == "Ok" else (None, first)
            if name in ("move", "old") or name in NUMBERS:
                return first if name not in NUMBERS else (name, ())
            # A built-in call can only return a function or a record that it was given.
            return ("plain", ()) if self.owner.formals and all(map(is_plain, types)) and self.program.reserved(name) else None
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
            learn(type, self.argument(argument, frames, logic, hints), known)
        if found.kind in ("variant", "record"):
            return owner, tuple(known.get(formal) for formal in owner.formals)
        return fill(result, known)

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
        payload = None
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
        inner = [*frames, {}]
        for leaf in node.kids[1:-1]:
            self.new("payload", leaf, inner, payload)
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
            type = self.place(kids[0], frames, logic, kind == "field" and kids[1].text in ("min", "max"))
            for leaf in kids[1:]:
                type = self.member(type, leaf, logic)
            return type
        if kind == "project":
            return self.member(self.read(kids[0], frames, logic), kids[1], logic)
        if kind in ("index", "slot_index", "slice"):
            named = kids[0].kind == "NAME"
            type = self.place(kids[0], frames, logic) if named else self.read(kids[0], frames, logic)
            self.sequence(kids[1:], frames, logic)
            return type if kind == "slice" else element(type)
        if kind == "method":
            type = self.read(kids[0], frames, logic)
            self.note(kids[1], kids[1].text)
            self.sequence(kids[2:], frames, logic)
            return type if kids[1].text == "view" else element(type) if kids[1].text == "pop" else None
        if kind in ("block", "scratch"):
            return self.sequence(kids, [*frames, {}], logic)
        if kind in BINDS:
            type = self.read(kids[-1], frames, logic or kind == "ghost")
            if len(kids) == 3:
                type = written(self.module, kids[1], self.formals)
            self.new("ghost" if kind == "ghost" else "local", kids[0], frames, type)
            return None
        if kind == "assign":
            self.place(kids[0], frames, logic)
            self.read(kids[1], frames, logic)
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
            type = self.read(kids[0], frames, logic)
            return type[1][0] if type and type[0] == "Result" and type[1] else None
        result, policy = None, False
        for kid in kids:
            if kid.kids or kid.kind not in ("NAME", "NUMBER", "REAL", "STRING", "OP", "CMP"):
                result = join(result, self.read(kid, frames, logic))
            elif kid.kind == "OP":
                policy = self.module.source[kid.end - 1:kid.end] == b"?"
        if kind in ("compare", "both", "either", "negate", "yes", "no"):
            return BOOL
        if policy:
            return "Result", (result, None)
        return result if kind in ("add", "sub", "minus", "binary", "complement") else None
