"""Find loops that may build up temporary arena storage across iterations.

This opt-in check follows direct calls, including imported and generic functions,
and reports possible growth. It cannot tell whether a branch actually runs,
follow callbacks, or measure retained memory.
"""

import argparse
import bisect
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from bootstrap.sources import compiler_files
from tools.check_unused import default_compiler
from tools.names import Binding, CLAUSES, File, Module, Problem, Program

# Calls that may add storage to the current arena. The alloc effect also
# covers owners and writes to existing collections, which have other lifetimes.
# In particular, map_key borrows a key, but text_get makes a fresh snapshot.
FRESH = frozenset({
    "buffer", "words", "strings", "word_map",
    "buf_bytes", "buf_take_bytes", "text_get", "vec_bytes", "view_bytes",
    "join_bytes", "number_text", "real_text", "real_format", "error_text",
    "env_value", "working_dir", "real_path", "state_changes", "state_hash",
    "read_file", "map_file", "try_mapping", "read_prefix", "stdin_chunk", "open_input", "input_chunk",
})


@dataclass(frozen=True, order=True)
class Site:
    file: str
    line: int
    column: int
    name: str


@dataclass(frozen=True, order=True)
class Finding:
    loop: Site
    calls: tuple[Site, ...]
    sites: int

    def format(self):
        at = self.loop
        path = " -> ".join(f"{call.name} ({call.file}:{call.line}:{call.column})" for call in self.calls)
        return f"{at.file}:{at.line}:{at.column}: loop in {at.name} may grow the arena via {path}"


def contains(nodes, kinds):
    stack = list(nodes)
    while stack:
        node = stack.pop()
        if node.kind in kinds:
            return True
        if node.kind != "lambda":
            stack.extend(node.kids)
    return False


def callee(module, node):
    head = node.kids[1 if node.kind == "pipe" else 0]
    if head.kind == "type_apply":
        head = head.kids[0]
    return head, module.table[head.index]


def literal_count(module, bounds):
    """Recognize simple empty and one-pass ranges without evaluating Slop."""
    if all(bound.kind == "number" for bound in bounds):
        values = [module.source[b.start:b.end] for b in bounds]
        if all(len(v) <= 20 and v.isdigit() for v in values):
            return max(0, int(values[1]) - int(values[0]))
    return None


def nonreturning(functions):
    """Follow unconditional tail calls to the two _Noreturn compiler services.

    An error message built on a path that ends the request cannot accumulate
    in that loop. A helper that can return early is not such a boundary.
    """
    tails = defaultdict(list)
    for fn in functions:
        body = fn.node.kids[-1]
        last = body.kids[-1] if body.kind == "block" and body.kids else body
        if last.kind in ("call", "pipe") and not contains([body], {"return", "try"}):
            tails[callee(fn.module, last)[1]].append(fn)
    stops = {"reject", "stop_usage"}
    todo = list(stops)
    while todo:
        for fn in tails[todo.pop()]:
            if fn not in stops:
                stops.add(fn)
                todo.append(fn)
    return stops


def edges(fn, stops):
    """Attribute a call to the nearest repeating loop, or to its caller.

    A destination is a loop node, the current function (the call can grow
    its caller's arena), or None (scratch or callback boundary).
    """
    module = fn.module
    pending = [(fn.node.kids[-1], fn, fn, fn)]
    while pending:
        node, dest, on_break, on_return = pending.pop()
        kind, kids = node.kind, node.kids
        if kind in CLAUSES or kind == "ghost":
            continue
        if kind in ("scratch", "lambda"):
            # Neither a scratch allocation nor the body of a callback is a
            # direct effect of the surrounding loop. Look for inner loops.
            dest = on_break = on_return = None
        elif kind in ("range_loop", "loop"):
            # Range bounds run once. A while condition and measure repeat.
            count = None
            if kind == "range_loop":
                pending.extend((child, dest, on_break, on_return) for child in kids[1:3])
                count = literal_count(module, kids[1:3])
                kids = kids[3:]
            if count == 0 or (kind == "loop" and kids[0].kind == "no"):
                continue
            on_break, dest = dest, dest if count == 1 else node
        elif kind == "return":
            dest = on_return
        elif kind in ("call", "pipe") and dest is not None:
            head, target = callee(module, node)
            if target in stops:
                dest = None
            elif target in FRESH or (isinstance(target, Binding) and target.kind == "function"):
                yield dest, head, target
        if kind in ("block", "range_loop", "loop") and kids and dest is not None:
            # A straight-line exit still allocates once. It may repeat in
            # an enclosing loop or in a loop that calls this function.
            last = kids[-1]
            if last.kind in ("break", "return") and not contains(kids[:-1], {"break", "continue"}):
                dest = on_break if kids[-1].kind == "break" else on_return
            elif (last.kind in ("call", "pipe") and callee(module, last)[1] in stops
                  and not contains(kids[:-1], {"break", "return", "continue", "try"})):
                dest = None
        pending.extend((kid, dest, on_break, on_return) for kid in reversed(kids))


def findings(program, locate, selected, all_calls):
    """Find a shortest witness, even through recursive groups of functions."""
    callers = defaultdict(list)
    loops = defaultdict(list)
    functions = [module.table[node.kids[0].index] for module in program.modules.values()
                 for node, _ in module.declarations() if node.kind == "function"]
    stops = nonreturning(functions)
    for fn in functions:
        for dest, head, target in edges(fn, stops):
            if dest is fn:
                callers[target].append((fn, head))
            else:
                loops[fn, dest].append((head, target))

    # Walk from allocations back to callers. Stop at a loop so a single
    # allocation in a nested loop isn't reported again at each outer loop.
    # Keep one next hop per function, even for a long chain of helpers.
    distance = dict.fromkeys(sorted(FRESH), 0)
    via = {}
    todo = deque(distance)
    while todo:
        target = todo.popleft()
        for fn, head in callers[target]:
            if fn not in distance:
                distance[fn] = distance[target] + 1
                via[fn] = head, target
                todo.append(fn)

    for (fn, loop), calls in loops.items():
        at = locate(fn.module, loop, fn.name)
        if at.file not in selected:
            continue
        reached = [(head, target) for head, target in calls if target in distance]
        if not reached:
            continue
        first = min(reached, key=lambda pair: (distance[pair[1]], pair[0].start))
        for head, target in (reached if all_calls else [first]):
            path = [locate(fn.module, head, head.text)]
            while target in via:
                module = target.module
                head, target = via[target]
                path.append(locate(module, head, head.text))
            yield Finding(at, tuple(path), len(reached))


def audit(paths, *, root=ROOT, compiler=None, std=None, all_calls=False):
    """Resolve direct calls using slopc --tree --json and the shared tree reader."""
    root = Path(root).resolve()
    compiler = compiler or default_compiler()
    std = Path(std).resolve() if std else root / "std"
    program = Program(compiler, str(root), str(std), chosen=True)
    inputs = set()
    for path in paths:
        path = Path(path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"no such file or directory: {path}")
        inputs.update(path.rglob("*.slop") if path.is_dir() else [path])
    parts = compiler_files(root)
    selected = {path.relative_to(root).as_posix() for path in inputs}
    for path in sorted(inputs.difference(parts)):
        program.load(str(path), str(root))

    # The compiler builds as one concatenated module. Preserve each original
    # file's offsets, including calls that cross file boundaries.
    def original(offset):
        index = bisect.bisect_right(starts, offset) - 1
        return files[index], offset - starts[index]

    unit = None
    if inputs.intersection(parts):
        files, starts, size = [], [], 0
        for part in parts:
            file = File(part.relative_to(root).as_posix(), part.read_bytes())
            starts.append(size)
            files.append(file)
            size += len(file.source)
        source = b"".join(file.source for file in files)
        try:
            tree = program.tree(source, str(parts[0]))
        except Problem as error:
            if error.start is not None:
                error.module, error.start = original(error.start)
            raise
        unit = Module(str(parts[0]), "compiler", source, tree, str(root))
        program.modules[unit.path] = unit
    program.resolve()

    def locate(module, node, name):
        if module is unit:
            file, start = original(node.start)
            return Site(file.path, *file.position(start), name)
        return Site(module.label, *module.position(node.start), name)

    return sorted(findings(program, locate, selected, all_calls))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path, help="files or folders to audit (default: apps and compiler)")
    parser.add_argument("--root", type=Path, default=ROOT, help="project root for imports")
    parser.add_argument("--std-root", type=Path, help="standard library root")
    parser.add_argument("--compiler", type=Path, help="path to slopc (default: SLOPC or build/slopc)")
    parser.add_argument("--all", action="store_true", help="show each call site instead of the ten loops with the most sites")
    parser.add_argument("--json", action="store_true", help="write every loop as JSON, or every call site with --all")
    args = parser.parse_args(argv)
    paths = args.paths or [p for p in (args.root / "apps", args.root / "compiler") if p.is_dir()]
    if not paths:
        parser.error("choose a Slop source file or folder to audit")
    try:
        issues = audit(paths, root=args.root, compiler=args.compiler, std=args.std_root, all_calls=args.all)
    except (Problem, OSError, ValueError) as error:
        site = ""
        if isinstance(error, Problem) and error.module and error.start is not None:
            line, column = error.module.position(error.start)
            site = f"{error.module.path}:{line}:{column}: "
        print(f"check_arena: {site}{error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([asdict(issue) for issue in issues]))
    else:
        # Start with loops that have the most unguarded sites. A full JSON
        # report always includes every affected loop, in source order.
        shown = issues if args.all else sorted(issues, key=lambda x: (-x.sites, len(x.calls), x.loop))[:10]
        for issue in shown:
            print(issue.format())
        if len(shown) < len(issues):
            print(f"Showing {len(shown)} of {len(issues)} loops. Use --json for every loop or --all for every call site.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
