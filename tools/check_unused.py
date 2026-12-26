"""Flag unused `use` imports and dead private functions in Slop modules.

Uses the native compiler's parser (`--tree --json`) and `tools.names` scope
resolution so union variant imports, local shadowing, contracts, callbacks,
fallible arithmetic (`Overflow`), and string-named host entries are handled
without false positives.
"""

import argparse
import bisect
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from tools.names import Binding, Module, Node, Problem, Program, bodies, declare, import_names, signatures
from tools.tree_reader import TreeError, read_tree

COMPILER_FRONT = ("compiler/tokenizer.slop", "compiler/parser.slop")
DEFAULT_DIRS = ("apps", "std", "tools", "examples")
FALLIBLE_OPS = (b"+?", b"-?", b"*?")
CONTRACT_CLAUSES = {"requires", "ensures"}

# Three example imports kept intentionally: one is SHA-256 pinned by a saved
# proof, one must stay identical to it in `lab.test_invariants`, and one is
# spliced into a test driver. Entries are (repo-relative POSIX path, kind, name)
# and never fail if later removed.
REPO_ALLOWLIST = frozenset({
    ("examples/contracts/validated.slop", "unused_import", "Status"),  # pinned by examples/contracts/validated.proof
    ("examples/status.slop", "unused_import", "Status"),  # matched to validated.slop by lab.test_invariants
    ("examples/workers.slop", "unused_import", "Batch"),  # spliced by bootstrap/test_workers.py
})


@dataclass(frozen=True, order=True)
class Issue:
    file: str
    line: int
    column: int
    kind: str
    name: str

    def format(self):
        label = "unused import" if self.kind == "unused_import" else "unused private function"
        return f"{self.file}:{self.line}:{self.column}: {label} `{self.name}`"

    def to_dict(self):
        return {
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "kind": self.kind,
            "name": self.name,
        }


def default_compiler(root=ROOT):
    configured = os.environ.get("SLOPC")
    if configured:
        found = shutil.which(configured) or configured
        return Path(found)
    return Path(root) / "build/slopc"


def _parse_tree(compiler, source, label):
    """Parse one Slop source buffer with `slopc --tree --json`."""
    result = subprocess.run([str(compiler), "--tree", "--json"], input=source, capture_output=True, check=False)
    if result.returncode or not result.stdout:
        detail = result.stderr.decode(errors="replace").strip() or f"exit {result.returncode}"
        raise RuntimeError(f"cannot parse {label}: {detail}")
    names, shape = [], []

    def make_node(kind, start, end, kids):
        shape.append((kind, len(kids)))
        node = Node(kind, start, end, kids)
        if not kids and kind == "NAME":
            node.text = source[start:end].decode()
            names.append(node)
        return node

    try:
        root = read_tree(result.stdout, len(source), make_node)
    except TreeError as exc:
        raise RuntimeError(f"cannot parse {label}: {exc}") from None
    names.sort(key=lambda leaf: leaf.start)
    for index, leaf in enumerate(names):
        leaf.index = index
    return root, names, shape


def _ast_exact_strings(root, source):
    """Exact identifier strings appearing in AST string literals (never comments)."""
    found, stack = set(), [root]
    while stack:
        node = stack.pop()
        if node.kind == "STRING" and node.end - node.start >= 2:
            raw = source[node.start + 1 : node.end - 1].decode(errors="replace")
            if raw.isidentifier():
                found.add(raw)
        elif node.kids:
            stack.extend(node.kids)
    return found


def _has_fallible_arithmetic(root, source):
    """Whether the AST uses `+?, -?, *?`, which implicitly requires `Overflow`."""
    stack = [root]
    while stack:
        node = stack.pop()
        if node.kind == "binary" and len(node.kids) >= 2:
            op = node.kids[1]
            if op.kind == "OP" and source[op.start : op.end] in FALLIBLE_OPS:
                return True
        if node.kids:
            stack.extend(node.kids)
    return False


def _is_overflow_marker(binding):
    """Match `compiler/host_arithmetic.slop`'s `overflow_marker` check."""
    return (
        binding.kind == "union"
        and binding.name == "Overflow"
        and not binding.formals
        and len(binding.members) == 1
        and binding.members[0].name == "Overflow"
    )


def _has_contract(node):
    return any(kid.kind in CONTRACT_CLAUSES for kid in node.kids[:-1])


def _relpath(path, root):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _analyze_module(module, locate, *, is_unit=False, entries=()):
    """Return all unused-import and unused-private-function Issues for one resolved Module."""
    issues = []

    use_leaves = set()
    for use_node, _, _ in module.uses:
        for part in use_node.kids[0].kids:
            use_leaves.add(part.index)
        for leaf in use_node.kids[1:]:
            use_leaves.add(leaf.index)

    decls = []
    decl_leaves = set()
    for node, public in module.declarations():
        head = node.kids[0]
        decl_leaves.add(head.index)
        for kid in node.kids:
            if kid.kind in ("field_decl", "variant"):
                decl_leaves.add(kid.kids[0].index)
        binding = module.table[head.index]
        if isinstance(binding, Binding):
            decls.append((node.start, node.end, binding.key, node, public, binding))

    # 1. Unused `use` imports.
    if module.uses:
        used_in_module = set()
        for leaf, meaning in zip(module.names, module.table):
            if leaf.index in use_leaves or leaf.index in decl_leaves:
                continue
            if isinstance(meaning, Binding):
                used_in_module.add(meaning.key)
                if meaning.kind == "variant" and meaning.owner is not None:
                    used_in_module.add(meaning.owner.key)

        fallible = _has_fallible_arithmetic(module.root, module.source)
        for use_node, _, _ in module.uses:
            for leaf in use_node.kids[1:]:
                meaning = module.table[leaf.index]
                if not isinstance(meaning, Binding) or meaning.key in used_in_module:
                    continue
                if fallible and _is_overflow_marker(meaning):
                    continue
                file, line, col = locate(leaf.start)
                issues.append(Issue(file, line, col, "unused_import", leaf.text))

    # 2. Unused private functions via intra-module reachability from roots.
    if not decls:
        return issues

    has_entry_or_pub = any(public or (node.kind == "function" and binding.name == "main")
                           for _, _, _, node, public, binding in decls)
    if not is_unit and not has_entry_or_pub and not entries:
        # Standalone contract snippets (e.g. examples/mid.slop) and concatenated
        # runtime templates (e.g. tools/ts/translate/runtime.slop) have no main or pub.
        return issues

    decls.sort(key=lambda item: item[0])
    decl_keys = {item[2] for item in decls}
    edges = {key: set() for key in decl_keys}

    # Single O(N) sweep matching sorted leaves to their enclosing declarations.
    di = 0
    total_decls = len(decls)
    for leaf, meaning in zip(module.names, module.table):
        while di < total_decls and decls[di][1] <= leaf.start:
            di += 1
        if di >= total_decls:
            break
        start, end, cur_key, node, _, _ = decls[di]
        if leaf.start < start or leaf.index == node.kids[0].index:
            continue
        if isinstance(meaning, Binding):
            target = meaning.owner.key if (meaning.kind == "variant" and meaning.owner is not None) else meaning.key
            if target in decl_keys and target != cur_key:
                edges[cur_key].add(target)

    has_main = any(node.kind == "function" and binding.name == "main" for _, _, _, node, _, binding in decls)
    string_names = _ast_exact_strings(module.root, module.source)
    entry_set = set(entries)

    roots = set()
    for _, _, key, node, public, binding in decls:
        if (
            public
            or (node.kind == "function" and binding.name == "main")
            or binding.name in string_names
            or binding.name in entry_set
            or (not is_unit and not has_main and node.kind == "function" and _has_contract(node))
        ):
            roots.add(key)

    reachable = set(roots)
    stack = list(roots)
    while stack:
        cur = stack.pop()
        for nxt in edges[cur]:
            if nxt not in reachable:
                reachable.add(nxt)
                stack.append(nxt)

    for _, _, key, node, public, binding in decls:
        if not public and node.kind == "function" and key not in reachable:
            file, line, col = locate(node.kids[0].start)
            issues.append(Issue(file, line, col, "unused_function", binding.name))

    return issues


def _filter_allowlist(issues, allowlist):
    if not allowlist:
        return sorted(issues)
    return sorted(issue for issue in issues if (issue.file, issue.kind, issue.name) not in allowlist)


def check_modules(paths, *, compiler=None, root=ROOT, std=None, entries=(), allowlist=(), jobs=None):
    """Check a collection of standalone `.slop` modules."""
    compiler = Path(compiler) if compiler else default_compiler(root)
    root = Path(root).resolve()
    std = Path(std).resolve() if std else (root / "std")
    resolved_paths = [Path(p).resolve() for p in paths]
    if not resolved_paths:
        return []

    raw_by_path = {path: path.read_bytes() for path in resolved_paths}
    unique_sources = {}
    for path, data in raw_by_path.items():
        unique_sources.setdefault(data, _relpath(path, root))

    program = Program(compiler, str(root), str(std))
    workers = jobs or min(8, os.cpu_count() or 4)
    if len(unique_sources) > 1 and workers > 1:
        items = list(unique_sources.items())
        with ThreadPoolExecutor(max_workers=workers) as pool:
            trees = list(pool.map(lambda pair: _parse_tree(compiler, pair[0], pair[1]), items))
        for (data, _), tree in zip(items, trees):
            program.trees[data] = tree
    else:
        for data, label in unique_sources.items():
            program.trees[data] = _parse_tree(compiler, data, label)

    requested = set()
    for path in resolved_paths:
        module = program.find(str(path))
        requested.add(module.path)
    program.resolve()

    issues = []
    for path_str in sorted(requested):
        module = program.modules[path_str]
        rel = _relpath(path_str, root)

        def locate(offset, _mod=module, _rel=rel):
            line, col = _mod.position(offset)
            return _rel, line, col

        issues.extend(_analyze_module(module, locate, is_unit=False, entries=entries))
    return _filter_allowlist(issues, allowlist)


def check_unit(paths, *, compiler=None, root=ROOT, std=None, entries=(), allowlist=()):
    """Check files concatenated into a single compilation unit (such as `compiler/*.slop`)."""
    compiler = Path(compiler) if compiler else default_compiler(root)
    root = Path(root).resolve()
    std = Path(std).resolve() if std else (root / "std")
    resolved_paths = [Path(p).resolve() for p in paths]
    if not resolved_paths:
        return []

    starts, chunks, segments = [], [], []
    pos = 0
    for path in resolved_paths:
        data = path.read_bytes()
        rel = _relpath(path, root)
        starts.append(pos)
        chunks.append(data)
        segments.append((pos, rel, data))
        pos += len(data)
    combined = b"".join(chunks)

    program = Program(compiler, str(root), str(std))
    tree = _parse_tree(compiler, combined, _relpath(resolved_paths[0], root))
    module = Module(str(resolved_paths[0]), "unit", combined, tree, str(root))
    program.modules[module.path] = module
    for step in (declare, import_names, signatures, bodies):
        step(program, module)

    def locate(offset):
        idx = bisect.bisect_right(starts, offset) - 1
        base, rel, data = segments[max(0, idx)]
        local = offset - base
        line = data.count(b"\n", 0, local) + 1
        col = local - data.rfind(b"\n", 0, local)
        return rel, line, col

    issues = _analyze_module(module, locate, is_unit=True, entries=entries)
    return _filter_allowlist(issues, allowlist)


def compiler_sources(root=ROOT):
    root = Path(root).resolve()
    front = [root / rel for rel in COMPILER_FRONT if (root / rel).is_file()]
    front_set = set(front)
    rest = sorted(p for p in (root / "compiler").glob("*.slop") if p not in front_set)
    return front + rest


def check_repo(*, compiler=None, root=ROOT, std=None, include_allowlisted=False, jobs=None):
    """Check all repository Slop modules (`apps/`, `std/`, `tools/`, `examples/`) and `compiler/`."""
    root = Path(root).resolve()
    compiler = Path(compiler) if compiler else default_compiler(root)
    std = Path(std).resolve() if std else (root / "std")
    allowlist = () if include_allowlisted else REPO_ALLOWLIST

    module_files = [
        path
        for folder in DEFAULT_DIRS
        if (root / folder).is_dir()
        for path in sorted((root / folder).rglob("*.slop"))
    ]
    issues = check_modules(module_files, compiler=compiler, root=root, std=std, allowlist=allowlist, jobs=jobs)
    comp = compiler_sources(root)
    if comp:
        issues.extend(check_unit(comp, compiler=compiler, root=root, std=std, allowlist=allowlist))
    return sorted(issues)


def _expand_paths(raw_paths):
    found = []
    for raw in raw_paths:
        path = Path(raw)
        if path.is_dir():
            found.extend(sorted(path.rglob("*.slop")))
        elif path.is_file():
            found.append(path)
        else:
            raise FileNotFoundError(f"path not found: {raw}")
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", help="files or folders to check (default: whole repo)")
    parser.add_argument("--compiler", type=Path, help="path to slopc (default: SLOPC or build/slopc)")
    parser.add_argument("--root", type=Path, default=ROOT, help="project root for imports")
    parser.add_argument("--std-root", type=Path, help="standard library root (default: ROOT/std)")
    parser.add_argument("--unit", action="store_true", help="concatenate paths as a single compilation unit")
    parser.add_argument("--entry", action="append", default=[], metavar="NAME", help="extra root function name")
    parser.add_argument("--all", action="store_true", help="include repo-allowlisted items")
    parser.add_argument("--json", action="store_true", help="emit findings as JSON")
    args = parser.parse_args(argv)

    compiler = args.compiler or default_compiler(args.root)
    if not compiler.is_file():
        print(f"check_unused: cannot find compiler {compiler}. Run make check or set SLOPC.", file=sys.stderr)
        return 2

    try:
        if not args.paths:
            issues = check_repo(
                compiler=compiler,
                root=args.root,
                std=args.std_root,
                include_allowlisted=args.all,
            )
        else:
            files = _expand_paths(args.paths)
            if args.unit:
                issues = check_unit(files, compiler=compiler, root=args.root, std=args.std_root,
                                    entries=args.entry)
            else:
                issues = check_modules(files, compiler=compiler, root=args.root, std=args.std_root,
                                       entries=args.entry)
    except (OSError, Problem, RuntimeError) as exc:
        print(f"check_unused: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps([issue.to_dict() for issue in issues], indent=2))
    else:
        for issue in issues:
            print(issue.format())
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
