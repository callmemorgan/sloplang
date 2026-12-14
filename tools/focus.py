"""Show one Slop definition and its direct dependencies, or check a body in memory."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

from bootstrap.sources import BUILTINS, COMPILER, CURSOR, RECEIVERS, compiler_source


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


def native(compiler, data, *flags, span=None):
    result = subprocess.run([compiler, *flags], input=data, capture_output=True)
    if result.returncode:
        message = result.stderr.decode().strip()
        location = re.fullmatch(r"(\w+) (\d+) (\d+) (.*)", message)
        if span and location:
            kind, lo, hi, detail = location.groups()
            if span[0] <= int(lo) <= int(hi) <= span[1]:
                message = f"{kind} body {int(lo)-span[0]} {int(hi)-span[0]} {detail}"
        raise ValueError(message or f"slopc exited {result.returncode}")
    return result.stdout


def declarations(compiler, data, span=None):
    # The native parser emits children before parents, with byte offsets.
    stack = []
    for record in native(compiler, data, "--tree", span=span).splitlines():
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


def replace_once(body, pair):
    """Apply one unambiguous literal text substitution, including overlapping matches."""
    if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(s, str) for s in pair):
        raise ValueError("expected a pair of strings [old, new]")
    old, new = pair
    if not old or old not in body or body.find(old) != body.rfind(old):
        raise ValueError("expected exactly one match in the function body")
    return body.replace(old, new, 1)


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
        self.declarations = declarations(compiler, self.data)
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

    def context(self, name):
        fn = self.function(name)
        dependencies = set()
        types = set()
        for item, bound in scoped_nodes(fn, self.data, self.constructors):
            if item.kind == "call":
                dependencies.add(item.children[0].text(self.data))
            if self.sums and item.kind in ("call", "arm", "variable"):
                case = item.children[0].text(self.data)
                if case in self.constructors and (item.kind != "variable" or case not in bound):
                    types.add(self.constructors[case])
        signatures = [self.signatures.get(dep, f"? {dep}")
                      for dep in sorted(dependencies - {name} - self.constructors.keys())]
        context = "\n".join([*signatures, fn.text(self.data)]) + "\n"
        # Include every case of a referenced union, even for an incomplete match.
        if self.sums:
            for dep in dependencies | {name}:
                if dep in self.functions:
                    _, params, result, *_ = self.functions[dep].children
                    types.add(result.text(self.data))
                    types.update(g.children[-1].text(self.data) for g in params.children if g.children)
            types.intersection_update(self.sums)
            context = "".join(self.sums[t] + "\n" for t in sorted(types)) + context
        return context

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

    def check(self, name, body, against=None):
        fn = self.function(name)
        if against is not None and (
            against != self.revision(name) or self.snapshot != self.fingerprint(source(self.file))
        ):
            raise ValueError("stale context")
        start = fn.end - len(self.body(name).encode())
        candidate = self.data[:start] + body.encode() + self.data[fn.end:]
        delta = len(candidate) - len(self.data)
        span = (start, fn.end + delta)
        updated = declarations(self.compiler, candidate, span)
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
        return native(self.compiler, candidate, *flags, span=span)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--file", type=Path, help="ordinary Slop program (default: compiler sources)")
    parser.add_argument("--compiler", type=Path, default=DEFAULT_COMPILER)
    parser.add_argument("--json", action="store_true", help="include revision metadata")
    edits = parser.add_mutually_exclusive_group()
    edits.add_argument("--body", help="check this replacement or read it from stdin with -")
    edits.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"),
                       help="check one exact text replacement within the body")
    edits.add_argument("--patch", action="store_true", help="read a JSON pair [old, new] from stdin")
    parser.add_argument("--against", help="reject edits from a stale revision")
    args = parser.parse_args()
    try:
        program = Program.load(args.file, args.compiler)
        if args.body is not None or args.replace is not None or args.patch:
            if args.body is not None:
                body = sys.stdin.buffer.read().decode() if args.body == "-" else args.body
            else:
                pair = json.load(sys.stdin.buffer) if args.patch else args.replace
                body = replace_once(program.body(args.name), pair)
            program.check(args.name, body, args.against)
            result = {"checked": args.name}
        else:
            if args.against is not None:
                parser.error("--against requires --body, --replace or --patch")
            result = {"context": program.context(args.name)}
        if args.json:
            print(json.dumps({**result, "revision": program.revision(args.name)}))
        elif "context" in result:
            sys.stdout.write(result["context"])
        else:
            print(f"checked {args.name}")
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}) if args.json else str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
