"""Show one Slop definition and its direct dependencies, or check a body in memory."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from bootstrap.sources import BUILTINS, COMPILER, CURSOR, RECEIVERS, compiler_source
from tools.diagnostics import Diagnostic, edit_error, locate, native


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COMPILER = ROOT / "build/slopc"


@dataclass(frozen=True, slots=True)
class Node:
    kind: str
    start: int
    end: int
    children: tuple

    def text(self, data):
        return data[self.start:self.end].decode()


def source(file):
    return compiler_source().encode() if file is None else Path(file).read_bytes()


def declarations(compiler, data):
    # The native parser emits children before parents, with byte offsets.
    stack = []
    for record in native(compiler, data, "--tree").splitlines():
        event, lo, hi, count, kind = record.decode("ascii").split()
        base = len(stack) - int(count)
        if event not in ("L", "N") or not 0 <= base <= len(stack) or not 0 <= int(lo) <= int(hi) <= len(data):
            raise ValueError("malformed syntax tree")
        stack[base:] = [Node(kind, int(lo), int(hi), tuple(stack[base:]))]
    if len(stack) != 1 or stack[0].kind != "start":
        raise ValueError("missing syntax tree")
    return stack[0].children


def separator(fn, data):
    # The parser erases grouping parentheses. Find the body delimiter between
    # the last signature node and the body's first node, ignoring line comments.
    header, body = fn.children[-2:]
    for match in re.finditer(rb"//[^\r\n]*|=", data[header.end:body.start]):
        if match[0] == b"=":
            return header.end + match.start()
    raise ValueError("missing function body delimiter")


def scoped_nodes(fn, data, constructors):
    """Track names that can shadow a bare constructor, only within their scope."""
    stack = [(fn, frozenset())]
    while stack:
        node, bound = stack.pop()
        yield node, bound
        for i, child in enumerate(node.children):
            # Each child sees the bindings in effect before it runs. A name
            # becomes visible only after its initializer or both range bounds.
            stack.append((child, bound))
            if child.kind == "params":
                names = (n for group in child.children for n in group.children[:-1])
            elif child.kind in ("bind", "mutable"):
                names = child.children[:1]
            elif node.kind == "range_loop" and i == 2:
                names = node.children[:1]
            elif node.kind == "arm" and 0 < i < len(node.children) - 1:
                names = (child,)
            else:
                continue
            for name in names:
                spelling = name.text(data)
                if spelling in constructors:
                    bound = bound | {spelling}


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
    def load(cls, file=None, compiler=DEFAULT_COMPILER):
        return cls(file, Path(compiler).resolve())

    def __init__(self, file, compiler):
        self.file, self.compiler = file, compiler
        self.abi = BUILTINS if file is not None else BUILTINS | CURSOR | COMPILER
        self.data = source(file)
        self.snapshot = self.fingerprint(self.data)
        try:
            self.declarations = declarations(compiler, self.data)
        except Diagnostic as error:
            raise Diagnostic(locate(error.fields, file, self.data, self.data)) from None
        self.functions = {}
        self.sums = {}
        self.constructors = {}
        self.signatures = {}
        for n, (args, result) in self.abi.items():
            receiver = "self:" if n in RECEIVERS else ""
            self.signatures[n] = f"{n}({receiver}{','.join(args)})->{result}"
        for node in self.declarations:
            if node.kind == "function":
                name = node.children[0].text(self.data)
                if name in self.functions:
                    raise ValueError(f"duplicate function {name}")
                self.functions[name] = node
                self.signatures[name] = self.data[node.start:separator(node, self.data)].decode().rstrip()
            elif node.kind == "tags":
                result = node.children[0].text(self.data)
                # Only the compiler's private Token ABI uses compact constructor
                # signatures. A regular sum needs all of its cases for coverage.
                if file is not None or result != "Token":
                    self.sums[result] = node.text(self.data)
                for variant in node.children[1:]:
                    if variant.kind == "variant":
                        name = variant.children[0].text(self.data)
                        if result in self.sums:
                            self.constructors[name] = result
                        self.signatures[name] = f"{variant.text(self.data)}->{result}"

    def names(self):
        return tuple(self.functions)

    def function(self, name):
        if name not in self.functions:
            raise ValueError(f"unknown function {name}")
        return self.functions[name]

    def references(self, name):
        """Return direct calls and the sum types inspected by match arms."""
        calls = set()
        patterns = set()
        for item, bound in scoped_nodes(self.function(name), self.data, self.constructors):
            if item.kind == "call":
                calls.add(item.children[0].text(self.data))
            elif self.constructors and item.kind in ("arm", "variable"):
                case = item.children[0].text(self.data)
                if case in self.constructors:
                    if item.kind == "arm":
                        patterns.add(self.constructors[case])
                    elif case not in bound:
                        calls.add(case)
        return calls, patterns

    def callers(self, name):
        """Find direct callers in declaration order, including recursive calls."""
        if name not in self.signatures:
            raise ValueError(f"unknown function {name}")
        return tuple(fn for fn in self.functions if name in self.references(fn)[0])

    def context(self, name):
        self.function(name)
        return self.group_context((name,))

    def group_context(self, names):
        """Show each requested definition once, sharing types and signatures."""
        bodies = {}
        dependencies = set()
        types = set()
        for name in dict.fromkeys(names):
            if name not in self.signatures:
                raise ValueError(f"unknown function {name}")
            if name in self.functions:
                bodies[name] = self.functions[name].text(self.data)
                calls, patterns = self.references(name)
                dependencies.update(calls)
                types.update(patterns)
            else:
                dependencies.add(name)
        # Include every case of a referenced union, even for an incomplete match.
        if self.sums:
            for dep in dependencies | bodies.keys():
                if dep in self.constructors:
                    types.add(self.constructors[dep])
                elif dep in self.functions:
                    _, params, result, *_ = self.functions[dep].children
                    types.add(result.text(self.data))
                    types.update(g.children[-1].text(self.data) for g in params.children if g.children)
            types.intersection_update(self.sums)
        lines = [self.sums[t] for t in sorted(types)]
        lines.extend(self.signatures.get(dep, f"? {dep}")
                     for dep in sorted(dependencies - bodies.keys() - self.constructors.keys()))
        lines.extend(bodies.values())
        return "\n".join(lines) + "\n"

    def body(self, name):
        fn = self.function(name)
        return self.data[separator(fn, self.data) + 1:fn.end].lstrip().decode()

    def fingerprint(self, data):
        digest = sha256(self.compiler.read_bytes())
        digest.update(json.dumps(self.abi, sort_keys=True).encode())
        digest.update(json.dumps(sorted(RECEIVERS.intersection(self.abi))).encode())
        digest.update(data)
        return digest.digest()

    def revision(self, name):
        return sha256(self.snapshot + name.encode()).hexdigest()

    def require_current(self, name, against):
        if against is not None and (
            against != self.revision(name) or self.snapshot != self.fingerprint(source(self.file))
        ):
            raise ValueError("stale context")

    def check(self, name, body, against=None):
        fn = self.function(name)
        self.require_current(name, against)
        start = fn.end - len(self.body(name).encode())
        candidate = self.data[:start] + body.encode() + self.data[fn.end:]
        delta = len(candidate) - len(self.data)
        span = (start, fn.end + delta)
        try:
            updated = declarations(self.compiler, candidate)
        except Diagnostic as error:
            raise edit_error(error, self, candidate, name, fn, span, None) from None
        # An extra declaration, or a trailing comment hiding a sibling, is
        # not a body replacement. Check the shape before rechecking the unit.
        if len(updated) != len(self.declarations):
            raise ValueError("declarations changed")
        for old, new in zip(self.declarations, updated):
            if old is fn:
                if new.start != old.start or new.end > old.end + delta:
                    raise ValueError("edit escaped function body")
            else:
                shift = delta if old.start >= fn.end else 0
                if (new.start, new.end) != (old.start + shift, old.end + shift):
                    raise ValueError("declarations changed")
        flags = ["--compiler"] if self.file is None else []
        try:
            return native(self.compiler, candidate, *flags)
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
    parser.add_argument("--compiler", type=Path, default=DEFAULT_COMPILER)
    parser.add_argument("--json", action="store_true", help="return structured diagnostics and revision metadata")
    edits = parser.add_mutually_exclusive_group()
    edits.add_argument("--callers", action="store_true", help="list direct callers in source order")
    edits.add_argument("--with-callers", action="store_true", help="show the target and callers together")
    edits.add_argument("--body", help="check this replacement or read it from stdin with -")
    edits.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"),
                       help="check one exact text replacement within the body")
    edits.add_argument("--patch", action="store_true", help="read a JSON pair [old, new] from stdin")
    edits.add_argument("--range", nargs=3, metavar=("START", "END", "TEXT"),
                       help="check a half-open body byte range, requires --against")
    parser.add_argument("--against", help="reject edits from a stale revision")
    args = parser.parse_args()
    try:
        program = Program.load(args.file, args.compiler)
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
                    result["context"] = program.group_context((args.name, *direct))
            else:
                result = {"context": program.context(args.name)}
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
            fields.update(code="ambiguous_text", ranges=error.ranges, more=error.more,
                          revision=program.revision(args.name))
            message += f". Use --range with --against. Matching byte ranges {error.ranges}"
        print(json.dumps(fields) if args.json else message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
