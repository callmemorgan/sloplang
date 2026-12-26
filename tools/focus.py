"""Show one Slop definition and its direct dependencies, or check a body in memory."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from bootstrap.sources import BUILTINS, COMPILER_SERVICES, CORE, HOST, HOST_RECEIVERS, compiler_path, compiler_source
from tools.diagnostics import Diagnostic, edit_error, locate, native


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COMPILER = ROOT / "build/slopc"
INTEGER_TYPES = ("usize", "isize", "u8", "u16", "u32", "u64", "i8", "i16", "i32", "i64")
FIELD_SCALARS = (*INTEGER_TYPES, "Bool", "Bytes", "f64")
PARALLEL_FOLDS = {
    "sum_chunks": ("Bytes,u8,usize", "fn(T,Bytes,usize)->usize", "usize"),
    "try_sum_chunks": ("Bytes,u8,usize", "fn(T,Bytes,usize)->usize !{}", "Result[usize,usize]"),
    "run_copies": ("usize,Buffer,Words", "fn(T,usize)->Bytes", "Bool"),
    "probe_files": ("Bytes,usize,usize", "fn(T,Bytes,usize)->Bool,fn(T,Bytes,Bytes)->usize", "usize"),
    "sum_files": ("Bytes,usize,usize", "fn(T,Bytes,Bytes)->usize", "usize"),
    "sum_files_limited": ("Bytes,usize,usize,usize", "fn(T,Bytes,Bytes)->usize", "usize"),
    "sum_files_joined": ("Bytes,usize,usize,Bytes", "fn(T,Bytes,Bytes)->usize", "usize"),
    "scan_tree_if": ("Bytes,usize,usize", "fn(T,Bytes,usize)->Bool", "PathTree"),
    "walk_files": ("Bytes,usize,usize,usize,Bytes", "fn(T,Bytes,usize)->Bool,fn(T,Bytes,Bytes)->usize", "usize"),
}


@dataclass(frozen=True, slots=True)
class Node:
    kind: str
    start: int
    end: int
    children: tuple
    public_start: int | None = None
    opaque: bool = False

    def text(self, data):
        return data[self.start:self.end].decode()

    @property
    def declaration_start(self):
        return self.start if self.public_start is None else self.public_start

    def definition(self, data):
        return data[self.declaration_start:self.end].decode()

    @property
    def generics(self):
        if len(self.children) > 1 and self.children[1].kind == "generics":
            return self.children[1].children
        return ()

    def type_parameters(self, data):
        return {param.children[0].text(data) for param in self.generics}


def source(file):
    return compiler_source().encode() if file is None else Path(file).read_bytes()


def module_path(root, path):
    target = path.resolve(strict=True)
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("expected a regular module file inside the source root")
    return target


def declarations(compiler, data):
    # The native parser emits children before parents, with byte offsets.
    stack = []
    for record in native(compiler, data, "--tree").splitlines():
        event, lo, hi, count, kind = record.decode("ascii").split()
        opaque = kind == "opaque_record"
        if kind == "private_record" or opaque:
            # Context keeps the source declaration, including the modifier.
            kind = "record"
        elif kind == "static_callback":
            kind = "callback"
        base = len(stack) - int(count)
        if event not in ("L", "N") or not 0 <= base <= len(stack) or not 0 <= int(lo) <= int(hi) <= len(data):
            raise ValueError("malformed syntax tree")
        if kind == "pipe":
            if int(count) < 2:
                raise ValueError("missing pipe arguments")
            stack[base], stack[base + 1] = stack[base + 1], stack[base]
            kind = "call"
        if kind == "public":
            # Keep fn/type offsets for tree consumers and preserve the full
            # declaration for context and edit boundaries.
            if int(count) != 1 or stack[base].kind not in ("function", "tags", "record", "callback"):
                raise ValueError("malformed public declaration")
            item = stack[base]
            stack[base] = Node(item.kind, item.start, item.end, item.children, int(lo), item.opaque)
        else:
            stack[base:] = [Node(kind, int(lo), int(hi), tuple(stack[base:]), opaque=opaque)]
    if len(stack) != 1 or stack[0].kind != "start":
        raise ValueError("missing syntax tree")
    return stack[0].children


def declaration_spans(compiler, data):
    """Only the outer declarations and names, for edit isolation and errors."""
    rows = json.loads(native(compiler, data, "--spans"))
    if not isinstance(rows, list):
        raise ValueError("invalid declaration spans")
    previous, result = 0, []
    for row in rows:
        if (not isinstance(row, list) or len(row) != 6 or not isinstance(row[0], str)
                or any(type(offset) is not int for offset in row[1:])):
            raise ValueError("invalid declaration metadata")
        kind, outer, start, end, lo, hi = row
        if kind not in ("function", "record", "tags", "callback", "use"):
            raise ValueError("unknown declaration kind")
        if not previous <= outer <= start < lo < hi <= end <= len(data):
            raise ValueError("invalid declaration bounds")
        name = Node("NAME", lo, hi, ())
        result.append(Node(kind, start, end, (name,), None if outer == start else outer))
        previous = end
    return result


def separator(fn, data):
    # The parser erases grouping parentheses. Find the body delimiter between
    # the last signature node and the body's first node, ignoring line comments.
    header, body = fn.children[-2:]
    for match in re.finditer(rb"//[^\r\n]*|=", data[header.end:body.start]):
        if match[0] == b"=":
            return header.end + match.start()
    raise ValueError("missing function body delimiter")


def signature(node, data):
    if node.kind == "function":
        return data[node.declaration_start:separator(node, data)].decode().rstrip()
    return node.definition(data)


def type_names(node, data):
    """Read named types in the interface, including nested payloads."""
    i = 2 if node.generics else 1
    if node.kind == "function":
        params, result = node.children[i:i + 2]
        roots = [result, *(group.children[-1] for group in params.children)]
    elif node.kind == "callback":
        args, result = node.children[i:i + 2]
        roots = [*args.children, result]
    else:
        roots = [t for item in node.children[i:] if item.kind in ("field_decl", "variant")
                 for t in item.children[1:]]
    roots.extend(t for param in node.generics for t in param.children[1:] if t.text(data) != "Copy")
    yield from referenced_types(roots, data, node.type_parameters(data))


def referenced_types(roots, data, bound):
    pending = list(reversed(roots))
    while pending:
        ref = pending.pop()
        if ref.kind == "type_apply":
            # Keep the element and error types, excluding the built-in head.
            # A bare Result can still name an ordinary declaration.
            first = 1 if ref.children[0].text(data) in ("Result", "Vec") else 0
            pending.extend(reversed(ref.children[first:]))
        else:
            name = ref.text(data)
            if name not in bound:
                yield name


def variants(node, data):
    for case in node.children[1:]:
        if case.kind == "variant":
            yield case.children[0].text(data), case


def compact_sum(node, data, used):
    """Keep the original header and the payloads of all referenced cases."""
    full = node.definition(data)
    cases = list(variants(node, data))
    shown = [case.text(data) for name, case in cases if name in used]
    omitted = len(cases) - len(shown)
    if omitted < 2:
        return full
    header = data[node.declaration_start:cases[0][1].start].decode()
    summary = header + " | ".join([*shown, "..."]) + f" // {omitted} cases omitted"
    # Keep small or nearly complete sums unless this saves at least half.
    return summary if len(summary) * 2 <= len(full) else full


def has_contract(node):
    # An interface can itself contain expressions, including a match.
    return any(child.kind in ("requires", "ensures", "decreases", "where") for child in node.children)


def ambiguous_names(nodes, data):
    names = [name.text(data) for node in nodes
             for name in (node.children[1:] if node.kind == "use" else node.children[:1])]
    return len(names) != len(set(names))


@dataclass(eq=False, slots=True)
class Module:
    path: Path
    data: bytes
    public: dict[str, Node]
    imports: dict[str, Path]
    uses: tuple[Node, ...]
    standard: bool = False

    def use_lines(self, needed):
        for use in self.uses:
            names = [item.text(self.data) for item in use.children[1:]]
            selected = [name for name in names if name in needed]
            if selected == names:
                yield use.text(self.data)
            elif selected:
                yield f"use {use.children[0].text(self.data)}.{{{','.join(selected)}}}"


PROOF_CLAUSES = {"requires", "ensures", "decreases", "invariant", "prove", "ghost"}
PROOF_OPERATORS = {"old", "all", "byte", "decimal", "concat", "count_byte", "trunc_div", "trunc_rem"}


def proof_helpers(fn, data, *, body=False):
    """Read helpers from visible contracts and only the bodies shown in full."""
    pending = [(child, False) for child in (fn.children if body else fn.children[:-1])]
    while pending:
        node, logical = pending.pop()
        logical |= node.kind in PROOF_CLAUSES
        if logical and node.kind == "call" and node.children[0].kind == "NAME":
            name = node.children[0].text(data)
            if name not in PROOF_OPERATORS:
                yield name
        pending.extend((child, logical) for child in node.children)


def is_result(node, data):
    return node.kind == "variable" and node.children[0].text(data) == "out"


def is_definition(fn, data):
    """Does a contract that names this function need its body? It calls itself, and no equation in ensures says its result."""
    clauses = {kind: [node.children[0] for node in fn.children if node.kind == kind] for kind in ("ensures", "decreases")}
    equation = any(term.kind == "compare" and len(term.children) == 3 and term.children[1].text(data) == "==" and
                   any(is_result(side, data) for side in term.children[::2]) for term in clauses["ensures"])
    name, pending = fn.children[0].text(data), [fn.children[-1]]
    while clauses["decreases"] and not equation and pending:
        node = pending.pop()
        if node.kind == "call" and node.children[0].kind == "NAME" and node.children[0].text(data) == name:
            return True
        pending.extend(node.children)
    return False


def scoped_nodes(fn, data):
    """Track local names that can shadow constructors and function values."""
    stack = [(fn, frozenset())]
    while stack:
        node, bound = stack.pop()
        if node.kind in PROOF_CLAUSES:
            # Logical operators such as old(...) are not runtime calls.
            # Loop measures are plain expression children in the parser.
            continue
        yield node, bound
        for i, child in enumerate(node.children):
            # Each child sees the bindings in effect before it runs. A name
            # becomes visible only after its initializer or both range bounds.
            stack.append((child, bound))
            if child.kind == "params":
                names = (n for group in child.children for n in group.children[:-1])
            elif child.kind in ("bind", "mutable", "typed_bind", "typed_mutable"):
                names = child.children[:1]
            elif node.kind == "range_loop" and i == 2:
                names = node.children[:1]
            elif node.kind == "lambda" and i < len(node.children) - 1:
                names = (child,)
            elif node.kind == "arm" and 0 < i < len(node.children) - 1:
                names = (child,)
            else:
                continue
            for name in names:
                bound = bound | {name.text(data)}


class AmbiguousEdit(ValueError):
    def __init__(self, body, old):
        super().__init__("expected exactly one match in the function body")
        data, needle = body.encode(), old.encode()
        self.ranges = []
        pos = data.find(needle)
        while pos != -1 and len(self.ranges) < 8:
            self.ranges.append([pos, pos + len(needle)])
            pos = data.find(needle, pos + 1)
        self.more = pos != -1


def replace_once(body, pair):
    """Apply one unambiguous literal text substitution, including overlapping matches."""
    if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(s, str) for s in pair):
        raise ValueError("expected a pair of strings [old, new]")
    old, new = pair
    if not old or old not in body:
        raise ValueError("expected exactly one match in the function body")
    if body.find(old) != body.rfind(old):
        raise AmbiguousEdit(body, old)
    return body.replace(old, new, 1)


def replace_range(body, start, end, text):
    data = body.encode()
    if not 0 <= start <= end <= len(data):
        raise ValueError("byte range outside the function body")
    try:
        return data[:start].decode() + text + data[end:].decode()
    except UnicodeDecodeError:
        raise ValueError("byte range splits a UTF-8 character") from None


class Program:
    """An immutable source snapshot. Only the native compiler validates edits."""

    @classmethod
    def load(cls, file=None, compiler=DEFAULT_COMPILER, root=None, std_root=None):
        return cls(file, compiler_path(compiler), root, std_root)

    def __init__(self, file, compiler, root=None, std_root=None):
        if root is not None and file is None:
            raise ValueError("--root requires --file")
        if std_root is not None and file is None:
            raise ValueError("--std-root requires --file")
        self.file, self.compiler = file, compiler
        self.entry_path = None
        self.std_path = Path(std_root).absolute() if std_root is not None else None
        self.std_root = None
        self.abi = BUILTINS if file is not None else BUILTINS | COMPILER_SERVICES | HOST
        self.modules = {}
        if file is None:
            self.flags = ["--compiler"]
            self.data = source(None)
        else:
            entry = self.entry_input = Path(file).absolute()
            self.root_path = entry.parent if root is None else Path(root).absolute()
            self.flags = ["--file", entry, "--root", self.root_path, "--overlay-stdin"]
            if self.std_path is not None:
                self.flags += ["--std-root", self.std_path]
            try:
                self.root = self.root_path.resolve(strict=True)
                if self.std_path is not None:
                    self.std_root = self.standard_directory()
                self.entry_path = module_path(self.root, entry)
                self.data = source(self.entry_path)
                if self.entry_path == ROOT / "std/core.slop":
                    self.flags = ["--core"]
                    self.abi = CORE
            except (OSError, RuntimeError, ValueError):
                native(compiler, b"", *self.flags)
                raise
        try:
            self.declarations = declarations(compiler, self.data)
        except Diagnostic as error:
            raise Diagnostic(locate(error.fields, file, self.data, self.data)) from None
        self.uses = tuple(node for node in self.declarations if node.kind == "use")
        self.ambiguous = ambiguous_names(self.declarations, self.data)
        # Both the native index and session counters describe emitted functions.
        # Keep private import names too, keyed once per canonical source file.
        self.unit = str(self.entry_path) if self.entry_path is not None else None
        self.function_templates = {}
        self.imported = set()
        self.constructors = {}
        self.callbacks = set()
        self.callback_slots = {}
        if file is not None and (self.uses or root is not None):
            try:
                self.modules = self.module_inputs(entry)
            except (OSError, RuntimeError, ValueError):
                # The file driver can point to the offending import or file.
                native(self.compiler, self.data, *self.flags)
                raise
            self.entry = self.modules[entry]
            for name, path in self.entry.imports.items():
                module = self.modules[path]
                node = module.public.get(name)
                if node is None:
                    continue
                self.imported.add(name)
                if node.kind == "callback":
                    self.callbacks.add(name)
                elif node.kind == "function":
                    self.collect_callbacks(node, module)
                elif node.kind == "tags":
                    for variant, _ in variants(node, module.data):
                        self.constructors[variant] = name
                        self.imported.add(variant)
        elif self.uses:
            self.imported.update(name.text(self.data) for use in self.uses for name in use.children[1:])
        self.snapshot = self.fingerprint(self.data)
        self.functions = {}
        self.types = {}
        self.type_nodes = {}
        self.contracts = set()
        self.records = {}
        self.state_fields = {}
        self.payloads = {}
        self.signatures = {
            "Vec": "Vec[T]()->Vec[T] // owned, initially empty",
            "move": "move(Vec[T])->Vec[T] // transfers ownership",
        }
        if file is not None and self.abi is not CORE:
            self.signatures["move"] += "\nmove(ByteVec)->ByteVec // also accepts an owning record"
            for name, (inputs, callback, result) in PARALLEL_FOLDS.items():
                self.signatures[name] = f"{name}({inputs},T,{callback})->{result}"
                trailing = ("accept", "visit") if name in ("walk_files", "probe_files") else ("visit",)
                self.callback_slots[name] = (None,) * (inputs.count(",") + 2) + trailing
        for n, (args, result) in self.abi.items():
            receiver = "self:" if n in HOST_RECEIVERS else ""
            self.signatures[n] = f"{n}({receiver}{','.join(args)})->{result}"
        if file is not None:
            for name in INTEGER_TYPES:
                self.signatures[name] = f"{name}(integer)->{name} // checked conversion"
            for name in ("print_num", "write_num"):
                if name in self.abi:
                    self.signatures[name] = f"{name}(integer)->Unit"
        for node in self.declarations:
            if node.kind in ("record", "tags", "callback"):
                self.type_nodes[node.children[0].text(self.data)] = node
            if has_contract(node):
                self.contracts.add(node.children[0].text(self.data))
            if node.kind == "function":
                name = node.children[0].text(self.data)
                if name in self.functions:
                    raise ValueError(f"duplicate function {name}")
                self.functions[name] = node
                self.function_templates[self.unit, name] = bool(node.generics)
                self.signatures[name] = signature(node, self.data)
            elif node.kind == "record":
                name = node.children[0].text(self.data)
                self.types[name] = self.signatures[name] = node.definition(self.data)
                self.records[name] = tuple(type_names(node, self.data))
                if file is None and name == "CompilerState":
                    self.state_fields = {field.children[0].text(self.data): field
                                         for field in node.children[1:]}
            elif node.kind == "callback":
                name = node.children[0].text(self.data)
                self.callbacks.add(name)
                self.types[name] = node.definition(self.data)
                self.payloads[name] = tuple(type_names(node, self.data))
            elif node.kind == "tags":
                result = node.children[0].text(self.data)
                # Only the compiler's private Token ABI uses constructor
                # signatures in place of a sum declaration.
                if file is not None or result != "Token":
                    self.types[result] = node.definition(self.data)
                    self.payloads[result] = tuple(type_names(node, self.data))
                return_type = result + (node.children[1].text(self.data) if node.generics else "")
                for name, variant in variants(node, self.data):
                    if result in self.types:
                        self.constructors[name] = result
                    self.signatures[name] = f"{variant.text(self.data)}->{return_type}"
        if self.callbacks:
            for fn in self.functions.values():
                self.collect_callbacks(fn)

    def collect_callbacks(self, fn, module=None):
        """Keep callback parameter names in their original argument positions."""
        data = self.data if module is None else module.data
        bound = fn.type_parameters(data)
        params = next(child for child in fn.children if child.kind == "params")
        slots = []
        for group in params.children:
            ref = group.children[-1]
            ty = (ref.children[0] if ref.kind == "type_apply" else ref).text(data)
            if ty in bound or (ref.kind == "type_apply" and ty in ("Result", "Vec")):
                callback = False
            elif module is None:
                callback = ty in self.callbacks
            else:
                # An imported function can refer to an alias that is not
                # itself imported into the entry file.
                origin = self.modules[module.imports[ty]] if ty in module.imports else module
                ref = origin.public.get(ty)
                callback = ref is not None and ref.kind == "callback"
            slots.extend(n.text(data) if callback else None for n in group.children[:-1])
        if any(slots):
            self.callback_slots[fn.children[0].text(data)] = tuple(slots)

    def names(self):
        return tuple(self.functions)

    def function(self, name):
        if name not in self.functions:
            raise ValueError(f"unknown function {name}")
        return self.functions[name]

    def references(self, name):
        """Return syntactic calls and types used in patterns or call arguments.

        Visible Ok and Err values might be shadowed by contextual Result
        construction. Keep ambiguous references so no ordinary call is lost.
        """
        calls, types, _ = self._references(name)
        return calls, types

    def _references(self, name, members=None):
        calls = set()
        types = set()
        has_match = False
        parameters = self.callback_slots.get(name, ())
        fn = self.function(name)
        type_params = fn.type_parameters(self.data)
        for item, bound in scoped_nodes(fn, self.data):
            if members is not None and item.kind in ("field", "length", "project", "borrow_mut"):
                # Keep each spelling in every candidate record, even when
                # we cannot infer the receiver type from the syntax.
                members.update(child.text(self.data) for child in item.children[1:])
            elif item.kind == "match":
                has_match = True
            elif item.kind in ("typed_bind", "typed_mutable"):
                types.update(referenced_types(item.children[1:2], self.data, type_params))
            elif item.kind == "call":
                target = item.children[0]
                if target.kind == "type_apply":
                    types.update(referenced_types(target.children[1:], self.data, type_params))
                    target = target.children[0]
                callee = target.text(self.data)
                if callee in parameters:
                    continue  # Its type and effect row come from the enclosing signature.
                if callee in bound and callee not in self.signatures and callee not in self.imported:
                    continue  # A local holds a stored function.
                if (self.file is not None and callee in ("Ok", "Err")
                        and callee not in self.signatures and callee not in self.imported):
                    continue
                calls.add(callee)
                slots = self.callback_slots.get(callee)
                if slots and (callee not in PARALLEL_FOLDS or len(item.children) == len(slots) + 1):
                    # Only a leading self can be implicit. Match from the right.
                    for arg, callback in zip(reversed(item.children[1:]), reversed(slots)):
                        if callback and arg.kind == "variable":
                            value = arg.children[0].text(self.data)
                            if value not in bound:
                                calls.add(value)
            elif self.constructors and item.kind == "arm":
                pattern = item.children[0]
                cases = pattern.children if pattern.kind == "alternatives" else (pattern,)
                for case in cases:
                    tag = case.text(self.data)
                    if tag in self.constructors:
                        types.add(self.constructors[tag])
            elif item.kind == "variable":
                # A constructor, or a function passed or stored by name.
                value = item.children[0].text(self.data)
                known = value in self.constructors or value in self.functions or value in self.imported
                if known and value not in bound:
                    calls.add(value)
        return calls, types, has_match

    def callers(self, name):
        """Find direct callers in declaration order, including recursive calls."""
        if name not in self.signatures and name not in self.imported:
            raise ValueError(f"unknown function {name}")
        return tuple(fn for fn in self.functions if name in self.references(fn)[0])

    def state_uses(self, fn):
        """Select direct compiler fields without copying the entire workspace layout."""
        if not self.state_fields:
            return set()
        params = next(node for node in fn.children if node.kind == "params")
        contexts = {name.text(self.data) for group in params.children
                    if group.kind in ("shared", "exclusive")
                    and group.children[-1].text(self.data) in ("Parser", "Compiler")
                    for name in group.children[:-1]}
        fields = set()
        for item, _ in scoped_nodes(fn, self.data):
            if item.kind in ("bind", "typed_bind"):
                name, value = item.children[0], item.children[-1]
                if value.kind == "call" and value.children[0].text(self.data) == "baseline":
                    contexts.add(name.text(self.data))
            elif item.kind == "field":
                value, field = item.children
                fields.add((value.text(self.data), field.text(self.data)))
        return {field for value, field in fields if value in contexts and field in self.state_fields}

    def context(self, name, *, compact=False):
        if name not in self.types and name not in self.imported and name not in self.constructors:
            self.function(name)
        return self.group_context((name,), compact=compact)

    def _plain_record(self, node, module):
        """Check every nested field in its declaring module, including imports."""
        pending = [(node, module, False)]
        active, checked = set(), set()
        while pending:
            item, owner, leaving = pending.pop()
            key = id(item)
            if leaving:
                active.remove(key)
                checked.add(key)
                continue
            if key in checked:
                continue
            if (item is None or item.kind != "record" or item.generics or has_contract(item)
                    or key in active):
                return False
            active.add(key)
            pending.append((item, owner, True))
            if owner is None:
                data, local = self.data, self.type_nodes
                imports = self.entry.imports if self.modules else {}
            else:
                data, local, imports = owner.data, owner.public, owner.imports
            fields = item.children[1:]
            if len({f.children[0].text(data) for f in fields}) != len(fields):
                return False
            for field in fields:
                ref = field.children[1]
                name = ref.text(data)
                if ref.kind != "NAME" or name in ("ByteVec", "ByteView"):
                    return False
                # Pattern is a shareable handle and always stays visible.
                if name in FIELD_SCALARS or name == "Pattern":
                    if name in imports or name in local:
                        return False
                elif name in imports:
                    origin = self.modules[imports[name]]
                    pending.append((origin.public.get(name), origin, False))
                else:
                    pending.append((local.get(name), owner, False))
        return True

    def _compact(self, node, module, calls, members):
        data = self.data if module is None else module.data
        if node.kind == "tags":
            return compact_sum(node, data, calls)
        full = signature(node, data)
        fields = node.children[1:]
        if (node.kind != "record" or self.ambiguous or len(fields) < 6
                or node.children[0].text(data) in calls or not self._plain_record(node, module)):
            return full
        keep = [f.text(data) for f in fields if f.children[0].text(data) in members
                or f.children[1].text(data) not in FIELD_SCALARS]
        omitted = len(fields) - len(keep)
        if omitted < 2:
            return full
        prefix = data[node.declaration_start:fields[0].start].decode()
        summary = prefix + ",".join([*keep, "..."]) + f"}} // {omitted} fields omitted"
        return summary if len(summary) * 2 <= len(full) else full

    def _proof_dependencies(self, bodies, dependencies):
        """Add the helpers of all visible contracts. Return those whose bodies say what a contract means."""
        # Keep logical references separate from callers and symbol queries.
        pending = list(dependencies | bodies.keys())
        seen, definitions = set(), set()
        while pending:
            name = pending.pop()
            if name in seen or name not in self.functions:
                continue
            seen.add(name)
            if name in definitions:
                calls = self.references(name)[0]
                dependencies.update(calls)
                pending.extend(calls)
            for helper in proof_helpers(self.functions[name], self.data, body=name in bodies or name in definitions):
                node = self.functions.get(helper)
                if node is None and self.modules and helper in self.entry.imports:
                    node = self.modules[self.entry.imports[helper]].public.get(helper)
                if node is not None and node.kind == "function" and not node.generics:
                    dependencies.add(helper)
                    pending.append(helper)
                    if helper in self.functions and helper not in definitions and is_definition(node, self.data):
                        definitions.add(helper)
                        seen.discard(helper)  # Its body counts now, too.
        return definitions

    def group_context(self, names, *, compact=False):
        """Show each requested definition once, sharing types and signatures."""
        bodies = {}
        dependencies = set()
        types = set()
        fields = set()
        members = set() if compact else None
        for name in dict.fromkeys(names):
            if name not in self.signatures and name not in self.imported and name not in self.types:
                raise ValueError(f"unknown function {name}")
            if name in self.functions:
                bodies[name] = self.functions[name].definition(self.data)
                calls, referenced, has_match = self._references(name, members)
                # A syntax-only query cannot infer the scrutinee of an
                # unfinished match. Keep every case for the entire group.
                if has_match:
                    compact = False
                dependencies.update(calls)
                types.update(referenced)
                fields.update(self.state_uses(self.functions[name]))
            else:
                compact = False  # Explicit type and constructor queries stay complete.
                dependencies.add(name)
        definitions = self._proof_dependencies(bodies, dependencies)
        for name in definitions:
            _, referenced, has_match = self._references(name, members)
            types.update(referenced)
            compact &= not has_match
        # Follow payloads and fields transitively, even in unfinished code
        # with cyclic layouts. The native checker still rejects such layouts.
        if self.types or self.imported:
            for field in fields:
                types.update(referenced_types(self.state_fields[field].children[1:], self.data, set()))
            for dep in dependencies | bodies.keys():
                if dep in self.constructors:
                    types.add(self.constructors[dep])
                elif dep in self.functions:
                    types.update(type_names(self.functions[dep], self.data))
                elif dep in self.types:
                    types.add(dep)
            pending = list(types)
            while pending:
                parent = pending.pop()
                for field in self.records.get(parent, self.payloads.get(parent, ())):
                    if field not in types:
                        types.add(field)
                        pending.append(field)
        if compact and not self.contracts.isdisjoint(types | dependencies | bodies.keys()):
            compact = False
        calls = dependencies if compact else None
        lines = (self.module_context(types | dependencies, calls=calls, members=members) if self.modules else
                 [use.text(self.data) for use in self.uses])
        for t in sorted(types.intersection(self.types)):
            if compact:
                lines.append(self._compact(self.type_nodes[t], None, calls, members))
            else:
                lines.append(self.types[t])
        if fields and "CompilerState" not in types:
            lines.append("// CompilerState fields  " + ", ".join(
                self.state_fields[field].text(self.data) for field in sorted(fields)))
        signatures = dependencies.difference(bodies, self.constructors, self.imported,
                                             self.types.keys() - self.functions.keys())
        lines.extend(self.functions[dep].definition(self.data) if dep in definitions else
                     self.signatures.get(dep, f"? {dep}") for dep in sorted(signatures))
        lines.extend(bodies.values())
        return "\n".join(lines) + "\n"

    def module_context(self, names, *, calls=None, members=()):
        """Resolve each public signature's types and proof helpers in its own module."""
        selected, used = {}, {}
        pending = [(self.entry, name, "entry") for name in names if name in self.entry.imports]
        while pending:
            owner, name, role = pending.pop()
            origin = self.modules[owner.imports[name]] if name in owner.imports else owner
            node = origin.public.get(name)
            if node is None or (role == "type" and node.kind == "function"):
                continue
            if role == "helper" and (node.kind != "function" or node.generics):
                continue
            if calls is not None and has_contract(node):
                calls = None
            if origin is not owner:
                used.setdefault(owner, set()).add(name)
            if name not in selected.setdefault(origin, set()):
                selected[origin].add(name)
                if not node.opaque:
                    pending.extend((origin, t, "type") for t in type_names(node, origin.data))
                if node.kind == "function":
                    pending.extend((origin, h, "helper") for h in proof_helpers(node, origin.data))
        if not selected:
            return []
        lines = []
        for module in [*sorted(selected, key=lambda m: self.module_label(m).split("/")), self.entry]:
            lines.append(f"// {self.module_label(module)}")
            lines.extend(module.use_lines(used.get(module, ())))
            for name, node in module.public.items():
                if name in selected.get(module, ()):
                    if node.opaque:
                        end = node.children[1 if node.generics else 0].end
                        lines.append(module.data[node.declaration_start:end].decode() + " = opaque {...}")
                    elif calls is not None:
                        lines.append(self._compact(node, module, calls, members))
                    else:
                        lines.append(signature(node, module.data))
        return lines

    def body(self, name):
        fn = self.function(name)
        return self.data[separator(fn, self.data) + 1:fn.end].lstrip().decode()

    def standard_directory(self):
        if self.std_path is not None:
            selected = self.std_path.resolve(strict=True)
            if not selected.is_dir():
                raise ValueError("invalid standard library root")
            return selected
        bundled = self.compiler.parent.parent / "std"
        if self.compiler.parent.name == "build" and bundled.is_dir():
            return bundled.resolve(strict=True)
        return None

    def module_label(self, module):
        if module.standard:
            return "std/" + str(module.path.relative_to(self.std_root))
        label = str(module.path.relative_to(self.root))
        return "./" + label if label.startswith("std/") else label

    def module_inputs(self, entry):
        """Remember every import path, including aliases, for revision checks."""
        files, indexed = {}, {}
        pending = [(entry, None, False)]
        while pending:
            path, importer, standard = pending.pop()
            target = module_path(self.std_root if standard else self.root, path)
            if target == importer:
                raise ValueError("a module cannot import itself")
            if target in indexed:
                if indexed[target].standard != standard:
                    raise ValueError("a file cannot be both a project and a standard library module")
                files[path] = indexed[target]
                continue
            if path == entry:
                if target != self.entry_path:
                    raise ValueError("stale entry path")
                data, nodes = self.data, self.declarations
            else:
                data = target.read_bytes()
                nodes = declarations(self.compiler, data)
                self.ambiguous |= ambiguous_names(nodes, data)
                for node in nodes:
                    if node.kind == "function":
                        self.function_templates[str(target), node.children[0].text(data)] = bool(node.generics)
            public = {node.children[0].text(data): node for node in nodes if node.public_start is not None}
            uses = tuple(node for node in nodes if node.kind == "use")
            module = Module(target, data, public, {}, uses, standard)
            files[path] = indexed[target] = module
            for use in uses:
                parts = [part.text(data) for part in use.children[0].children]
                use_std = len(parts) > 1 and parts[0] == "std"
                if standard and not use_std:
                    raise ValueError("standard library modules can only import std modules")
                if use_std:
                    if self.std_root is None:
                        self.std_root = self.standard_directory()
                    if self.std_root is None:
                        raise ValueError("no standard library found, pass --std-root DIR")
                    dependency = self.std_root.joinpath(*parts[1:]).with_suffix(".slop")
                else:
                    dependency = self.root.joinpath(*parts).with_suffix(".slop")
                for name in use.children[1:]:
                    module.imports[name.text(data)] = dependency
                pending.append((dependency, target, use_std))
        return files

    def fingerprint(self, data):
        digest = sha256(self.compiler.read_bytes())
        digest.update(json.dumps(self.abi, sort_keys=True).encode())
        digest.update(json.dumps(sorted(HOST_RECEIVERS.intersection(self.abi))).encode())
        digest.update(data)
        if self.file is not None:
            # Even with no imports, a revision belongs to one canonical
            # entry and root. Use the same key for an explicit default root.
            digest.update(bytes(self.root) + b"\0")
            if self.std_root is not None:
                digest.update(b"std\0" + bytes(self.std_root) + b"\0")
            digest.update(bytes(self.entry_path) + b"\0" + sha256(data).digest())
            for module in self.modules.values():
                if module.path != self.entry_path:
                    digest.update(bytes(module.path) + b"\0" + sha256(module.data).digest())
        return digest.digest()

    def revision(self, name):
        return sha256(self.snapshot + name.encode()).hexdigest()

    def inputs_current(self):
        if self.file is None:
            return self.snapshot == self.fingerprint(source(None))
        if self.root_path.resolve(strict=True) != self.root:
            return False
        if self.std_root is not None and self.standard_directory() != self.std_root:
            return False
        if not self.modules:
            if module_path(self.root, self.entry_input) != self.entry_path:
                return False
            return self.snapshot == self.fingerprint(source(self.entry_path))
        # The snapshot includes the entry and every transitive dependency.
        # Check the original paths before reading any new target.
        for path, module in self.modules.items():
            root = self.std_root if module.standard else self.root
            if module_path(root, path) != module.path or module.path.read_bytes() != module.data:
                return False
        return self.snapshot == self.fingerprint(self.data)

    def require_current(self, name, against):
        if against is None:
            return
        try:
            if against == self.revision(name) and self.inputs_current():
                return
        except (OSError, RuntimeError, ValueError):
            pass
        raise ValueError("stale context")

    def check(self, name, body, against=None):
        return self._check(name, body, against, lambda data: native(self.compiler, data, *self.flags))

    def _check(self, name, body, against, compile_unit):
        """Share edit isolation and diagnostic mapping across native checkers."""
        fn = self.function(name)
        self.require_current(name, against)
        try:
            return self._check_body(name, fn, body, compile_unit)
        finally:
            self.require_current(name, against)

    def _check_body(self, name, fn, body, compile_unit):
        start = fn.end - len(self.body(name).encode())
        candidate = self.data[:start] + body.encode() + self.data[fn.end:]
        delta = len(candidate) - len(self.data)
        span = (start, fn.end + delta)
        try:
            updated = declaration_spans(self.compiler, candidate)
        except Diagnostic as error:
            raise edit_error(error, self, candidate, name, fn, span, None) from None
        # An extra declaration, or a trailing comment hiding a sibling, is
        # not a body replacement. Check the shape before rechecking the unit.
        if len(updated) != len(self.declarations):
            raise ValueError("declarations changed")
        for old, new in zip(self.declarations, updated):
            shift = delta if old.start >= fn.end else 0
            prior, current = old.children[0], new.children[0]
            if new.kind != old.kind or (current.start, current.end) != (prior.start + shift, prior.end + shift):
                raise ValueError("declarations changed")
            if old is fn:
                if (new.start != old.start or new.declaration_start != old.declaration_start
                        or new.end < start or new.end > old.end + delta):
                    raise ValueError("edit escaped function body")
            else:
                if (new.declaration_start != old.declaration_start + shift
                        or (new.start, new.end) != (old.start + shift, old.end + shift)):
                    raise ValueError("declarations changed")
        try:
            return compile_unit(candidate)
        except Diagnostic as error:
            raise edit_error(error, self, candidate, name, fn, span, updated) from None

    def check_range(self, name, start, end, text, against):
        if not against:
            raise ValueError("--range requires --against with the current revision")
        self.require_current(name, against)
        return self.check(name, replace_range(self.body(name), start, end, text), against)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--file", type=Path, help="ordinary Slop program (default: compiler sources)")
    parser.add_argument("--root", type=Path, help="module directory (default: --file's parent)")
    parser.add_argument("--std-root", type=Path, help="trusted std directory")
    parser.add_argument("--compiler")
    parser.add_argument("--json", action="store_true", help="return structured diagnostics and revision metadata")
    parser.add_argument("--compact", action="store_true",
                        help="shorten large tagged unions and records for functions without a match. "
                             "Leave off --compact to see every case and field")
    edits = parser.add_mutually_exclusive_group()
    edits.add_argument("--callers", action="store_true",
                       help="list direct callers in source order. Visible Ok and Err values may "
                            "include extra callers from built-in Result syntax")
    edits.add_argument("--with-callers", action="store_true", help="show the target and callers together")
    edits.add_argument("--body", help="check this replacement or read it from stdin with -")
    edits.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"),
                       help="check one exact text replacement within the body")
    edits.add_argument("--patch", action="store_true", help="read a JSON pair [old, new] from stdin")
    edits.add_argument("--range", nargs=3, metavar=("START", "END", "TEXT"),
                       help="check a half-open body byte range, requires --against")
    parser.add_argument("--against", help="reject edits from a stale revision")
    args = parser.parse_args()
    if args.compact and (args.callers or args.range or args.body is not None or args.replace or args.patch):
        parser.error("--compact requires a context request, optionally with --with-callers")
    try:
        program = Program.load(args.file, args.compiler, args.root, args.std_root)
        if args.range:
            start, end, text = args.range
            program.check_range(args.name, int(start), int(end), text, args.against)
            result = {"checked": args.name}
        elif args.body is not None or args.replace is not None or args.patch:
            if args.body is not None:
                body = sys.stdin.buffer.read().decode() if args.body == "-" else args.body
            else:
                # Never offer byte offsets for a stale request.
                program.require_current(args.name, args.against)
                pair = json.load(sys.stdin.buffer) if args.patch else args.replace
                body = replace_once(program.body(args.name), pair)
            program.check(args.name, body, args.against)
            result = {"checked": args.name}
        else:
            if args.against is not None:
                parser.error("--against requires --body, --replace, --range or --patch")
            if args.callers or args.with_callers:
                direct = program.callers(args.name)
                result = {"callers": direct}
                if args.with_callers:
                    result["context"] = program.group_context((args.name, *direct), compact=args.compact)
            else:
                result = {"context": program.context(args.name, compact=args.compact)}
        if args.json:
            print(json.dumps({**result, "revision": program.revision(args.name)}))
        elif "context" in result:
            sys.stdout.write(result["context"])
        elif "callers" in result:
            for caller in result["callers"]:
                print(caller)
        else:
            print(f"checked {args.name}")
    except (OSError, ValueError) as error:
        fields = {"error": str(error)}
        message = str(error)
        if isinstance(error, Diagnostic):
            fields.update(error.fields)
            message = error.explain()
        elif isinstance(error, AmbiguousEdit):
            revision = program.revision(args.name)
            fields.update(code="ambiguous_text", ranges=error.ranges, more=error.more,
                          revision=revision)
            message += f". Use --range with --against {revision}. Matching byte ranges {error.ranges}"
        print(json.dumps(fields) if args.json else message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
