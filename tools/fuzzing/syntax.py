"""Read the declarations and contracts of a program from its syntax tree.

The proof input of the compiler leaves out most programs, because it rejects
any file with a feature the verifier can't model. The syntax tree has no such
limit. It has no types either, so this module resolves the names that a
signature or a contract mentions. The compiler checks everything else when it
builds the harness.
"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess


WORD = 64
INTEGERS = {}
for _width in (8, 16, 32, 64):
    INTEGERS[f"u{_width}"] = (0, 2**_width - 1)
    INTEGERS[f"i{_width}"] = (-2**(_width - 1), 2**(_width - 1) - 1)
INTEGERS["usize"], INTEGERS["isize"] = INTEGERS[f"u{WORD}"], INTEGERS[f"i{WORD}"]


class Unsupported(Exception):
    """These tests can't be done. That says nothing about the program."""


class TooLong(Unsupported):
    """A clause needs too many steps for one input."""


class Rejected(Exception):
    """The compiler rejects the program. The message is its own diagnostic."""


class Node:
    __slots__ = ("kind", "start", "end", "args", "text")

    def __init__(self, kind, start, end, args, text):
        self.kind, self.start, self.end, self.args, self.text = kind, start, end, args, text

    def __repr__(self):
        return f"{self.kind}({self.text if not self.args else ', '.join(map(repr, self.args))})"


def walk(node):
    todo = [node]
    while todo:
        item = todo.pop()
        yield item
        todo.extend(reversed(item.args))


class NoCompiler(Exception):
    """The Slop compiler can't be started."""


def native(command, source=None):
    try:
        return subprocess.run(command, input=source, stdin=subprocess.DEVNULL if source is None else None,
                              capture_output=True, check=False)
    except OSError as exc:
        raise NoCompiler(f"cannot run {command[0]}: {exc.strerror}. Run make check or set SLOPC") from exc


def explain(problem, where=True):
    """Turn a diagnostic of the compiler into one line."""
    place = f"{problem.get('file')}:{problem.get('line')}:{problem.get('column')}: " if where else ""
    text = problem.get("message") or "the compiler rejected the program"
    if text == problem.get("expected"):
        return f"{place}expected {text}"
    for key in ("expected", "actual"):
        if problem.get(key):
            text += f", {key} {problem[key]}"
    return place + text


def parse(compiler, source):
    """Run the native parser. Its output lists the tree in postorder."""
    run = native([compiler, "--tree"], source)
    if run.returncode:
        raise Rejected(run.stderr.decode(errors="replace").strip() or "syntax error")
    stack = []
    for line in run.stdout.decode().splitlines():
        event, start, end, count, kind = line.split()
        start, end, count = int(start), int(end), int(count)
        args = tuple(stack[len(stack)-count:]) if event == "N" and count else ()
        if count:
            del stack[len(stack)-count:]
        # The span of a name is the name itself. A longer node keeps its text for messages.
        stack.append(Node(kind, start, end, args, source[start:end].decode(errors="replace")))
    if len(stack) != 1 or stack[0].kind != "start":
        raise Unsupported("the compiler printed an unexpected syntax tree")
    return stack[0]


@dataclass(eq=False, repr=False, slots=True)
class Declaration:
    module: object
    node: Node
    outer: Node
    public: bool

    def __repr__(self):
        return f"<{self.name} in {self.module.path.name}>"

    @property
    def name(self):
        return self.node.args[0].text

    @property
    def generics(self):
        part = self.node.args[1] if len(self.node.args) > 1 else None
        return tuple(item.args[0].text for item in part.args) if part and part.kind == "generics" else ()

    @property
    def parts(self):
        """The children after the name and any type parameters."""
        return self.node.args[2 if self.generics else 1:]


@dataclass(frozen=True, slots=True)
class Type:
    """A concrete type. Two uses of one declaration with the same arguments are equal."""

    kind: str
    name: str
    args: tuple = ()
    decl: Declaration | None = None

    def __str__(self):
        name = self.name
        if self.kind == "slice":
            return f"[{self.args[0]}]"
        return f"{name}[{','.join(map(str, self.args))}]" if self.args else name


BOOL, REAL, BYTES, UNIT = Type("bool", "Bool"), Type("real", "f64"), Type("bytes", "Bytes"), Type("unit", "Unit")
BYTE_VEC = Type("byte_vec", "ByteVec")
SIMPLE = {ty.name: ty for ty in (BOOL, REAL, BYTES, UNIT, BYTE_VEC)} | {name: Type("int", name) for name in INTEGERS}
RECORDS = {"record", "private_record", "opaque_record"}
TYPES = RECORDS | {"tags", "callback", "static_callback"}


@dataclass(eq=False, repr=False, slots=True)
class Module:
    path: Path
    source: bytes
    tree: Node
    types: dict = field(default_factory=dict)
    functions: dict = field(default_factory=dict)
    # A constructor's label can belong to several types that this file sees.
    labels: dict = field(default_factory=dict)

    def __repr__(self):
        return f"<{self.path}>"

    def position(self, node):
        before = self.source[:node.start]
        return 1 + before.count(b"\n"), node.start - before.rfind(b"\n")


class Function:
    """One function, with a concrete type for each type parameter."""

    def __init__(self, program, decl, arguments=()):
        self.program, self.decl, self.module = program, decl, decl.module
        if len(arguments) != len(decl.generics):
            raise Unsupported(f"{decl.name} takes {len(decl.generics)} type arguments, not {len(arguments)}")
        self.types = dict(zip(decl.generics, arguments))
        groups, result, *rest, self.body = decl.parts
        self.effects = tuple(part.text for part in rest[0].args) if rest and rest[0].kind == "effects" else None
        self.pre = tuple(part for part in rest if part.kind == "requires")
        self.post = tuple(part for part in rest if part.kind == "ensures")
        self.params = {}
        self.modes = {}
        for group in groups.args:
            *names, ty = group.args
            view = group.kind in ("borrowed", "exclusive_slice")
            for name in names:
                found = program.resolve(ty, self.module, self.types)
                if view:
                    # The literal spelling in xs:[u8] means bytes. A type parameter that becomes u8 does not,
                    # and neither does a slice that the function can write to.
                    plain = group.kind == "borrowed" and ty.text == "u8" and "u8" not in self.types
                    found = BYTES if plain else Type("slice", "", (found,))
                self.params[name.text] = found
                self.modes[name.text] = "mut" if group.kind.startswith("exclusive") else "in" if (
                    group.kind != "values") else ""
        self.result = program.resolve(result, self.module, self.types)

    @property
    def name(self):
        args = ",".join(map(str, self.types.values()))
        return self.decl.name + (f"[{args}]" if args else "")

    @property
    def writable(self):
        return [name for name, mode in self.modes.items() if mode == "mut"]


class Program:
    def __init__(self, compiler, project, source, root=None, std_root=None):
        self.compiler, self.project = compiler, Path(project)
        self.path = Path(source).absolute()
        self.root = Path(root).absolute() if root else self.path.parent
        self.std_root = Path(std_root).absolute() if std_root else self.project / "std"
        self.modules, self.known = {}, {}
        try:
            self.entry = self.load(self.path)
        except OSError as exc:
            raise Rejected(f"cannot read {source}: {exc.strerror}") from exc

    def load(self, path):
        key = os.path.realpath(path)
        if key in self.modules:
            return self.modules[key]
        source = Path(path).read_bytes()
        try:
            tree = parse(self.compiler, source)
        except Rejected as exc:
            # The parser alone gives only an offset. A normal run explains it.
            raise Rejected(self.diagnostic(path) or f"{path}: {exc}") from exc
        module = self.modules[key] = Module(Path(path), source, tree)
        uses = []
        for outer in module.tree.args:
            node = outer.args[0] if outer.kind == "public" else outer
            if node.kind == "use":
                uses.append(node)
                continue
            self.declare(module, Declaration(module, node, outer, outer.kind == "public"))
        # Modules can import each other, so finish this one's own names first.
        for node in uses:
            parts, names = [part.text for part in node.args[0].args], node.args[1:]
            base = self.std_root if parts[0] == "std" else self.root
            target = base.joinpath(*parts[1 if parts[0] == "std" else 0:]).with_suffix(".slop")
            try:
                other = self.load(target)
            except OSError as exc:
                raise Rejected(f"{module.path}: cannot read the import {target}: {exc.strerror}") from exc
            for name in names:
                for decl in (other.types.get(name.text), other.functions.get(name.text)):
                    if decl is not None and decl.module is other:
                        self.declare(module, decl)
        return module

    def diagnostic(self, path):
        run = native([self.compiler, "--json", "--no-verify", "--file", path])
        try:
            return explain(json.loads(run.stderr))
        except ValueError:
            return ""

    @staticmethod
    def declare(module, decl):
        if decl.node.kind == "function":
            module.functions.setdefault(decl.name, decl)
        elif decl.node.kind in TYPES:
            module.types.setdefault(decl.name, decl)
            labels = ([part.args[0].text for part in decl.parts] if decl.node.kind == "tags"
                      else [decl.name] if decl.node.kind in RECORDS else ())
            for label in labels:
                found = module.labels.setdefault(label, [])
                if decl not in found:
                    found.append(decl)

    def resolve(self, node, module, substitution=None):
        """Turn the spelling of a type into the type it names in this module."""
        head, args = (node.args[0].text, node.args[1:]) if node.kind == "type_apply" else (node.text, ())
        if substitution and head in substitution:
            return substitution[head]
        arguments = tuple(self.resolve(arg, module, substitution) for arg in args)
        decl = module.types.get(head)
        needed = len(decl.generics) if decl else {"Vec": 1, "Result": 2}.get(head, 0 if head in SIMPLE else len(args))
        if len(args) != needed:
            raise Unsupported(f"{head} needs {needed} type argument{'s' * (needed != 1)}")
        if decl is None:
            if head in SIMPLE:
                return SIMPLE[head]
            return Type({"Vec": "vec", "Result": "result"}.get(head, "handle"), head, arguments)
        kind = "record" if decl.node.kind in RECORDS else "union" if decl.node.kind == "tags" else "function"
        return Type(kind, head if decl.module is module else decl.name, arguments, decl)

    def remember(self, what, ty, find):
        if (what, ty) not in self.known:
            self.known[what, ty] = find(ty)
        return self.known[what, ty]

    def fields(self, ty):
        """The name and type of each field of a record."""
        return self.remember("fields", ty, self._fields)

    def _fields(self, ty):
        names = dict(zip(ty.decl.generics, ty.args))
        return {part.args[0].text: self.resolve(part.args[1], ty.decl.module, names)
                for part in ty.decl.parts if part.kind == "field_decl"}

    def invariant(self, ty):
        """The where clause of a record, if it has one."""
        return self.remember("where", ty, lambda ty: next((p for p in ty.decl.parts if p.kind == "where"), None))

    def variants(self, ty):
        """Each label of a union or Result with the type of its payload, or None without one."""
        return self.remember("cases", ty, self._variants)

    def _variants(self, ty):
        if ty.kind == "result":
            return dict(zip(("Ok", "Err"), ty.args))
        names = dict(zip(ty.decl.generics, ty.args))
        return {part.args[0].text: self.resolve(part.args[1], ty.decl.module, names) if len(part.args) > 1 else None
                for part in ty.decl.parts if part.kind == "variant"}

    def instance(self, decl, arguments=()):
        """A function that a contract calls, with its type arguments."""
        return self.remember("function", (decl, arguments), lambda key: Function(self, *key))

    def function(self, text):
        """Find a function by name. Type arguments are optional, as in first[u8]."""
        name, bracket, _ = text.partition("[")
        decl = self.entry.functions.get(name)
        if decl is None or decl.module is not self.entry:
            raise Unsupported(f"{self.path.name} doesn't define a function named {name}")
        if not decl.generics:
            if bracket:
                raise Unsupported(f"{name} has no type parameters")
            return Function(self, decl)
        if not bracket:
            return Function(self, decl, (SIMPLE["usize"],) * len(decl.generics))
        try:
            tree = parse(self.compiler, f"fn x(a:X[{text[len(name)+1:-1]}])->Unit=()".encode())
        except Rejected as exc:
            raise Unsupported(f"cannot read the type arguments in {text}") from exc
        written = tree.args[0].args[1].args[0].args[-1].args[1:]
        arguments = tuple(self.resolve(node, self.entry) for node in written)
        return Function(self, decl, arguments)
