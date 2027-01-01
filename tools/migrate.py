"""Preview source changes and review notes between Slop releases."""

import argparse
import gc
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fmt
import names
import rename

if os.name == "nt":
    from lab import win_files
    from lab.win32 import executable

RELEASES = ROOT / "releases/migrations"
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
SYMBOL = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", re.ASCII)
CONSTRUCTS = {"@match", "@decreases", "@contract"}


def version(text):
    if not isinstance(text, str) or not VERSION.fullmatch(text):
        raise ValueError(f"expected a version like 0.3.0, got {text!r}")
    return tuple(map(int, text.split(".")))


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key in migration rules")
    return dict(pairs)


def validate(rule):
    if not isinstance(rule, dict) or rule.get("kind") not in ("note", "rename", "replace"):
        raise ValueError("expected a rename, replace or note rule")
    kind = rule["kind"]
    if kind == "note":
        if (set(rule) - {"hint"} != {"kind", "symbol", "message"}
                or not all(isinstance(s, str) and s.strip() for s in rule.values())
                or not (rule["symbol"] in CONSTRUCTS or SYMBOL.fullmatch(rule["symbol"]))):
            raise ValueError("a note needs a symbol, a message and optionally a hint")
        return
    expected = {"kind", "from", "to"}
    if kind == "replace":
        expected.add("args")
        order = rule.get("args")
        if (not isinstance(order, list) or not all(type(i) is int for i in order)
                or sorted(order) != list(range(len(order)))):
            raise ValueError("replace args must be a permutation of zero-based argument numbers")
    if (set(rule) != expected or not all(isinstance(rule[k], str) and SYMBOL.fullmatch(rule[k])
                                          for k in ("from", "to"))):
        raise ValueError(f"invalid {kind} rule")
    old_path, _, old = rule["from"].rpartition(".")
    new_path, _, new = rule["to"].rpartition(".")
    if (new_path and not old_path) or (old == new and (not new_path or new_path == old_path)):
        raise ValueError(f"expected distinct, unambiguous names in {kind} rule")


def read_spec(path):
    try:
        spec = json.loads(path.read_bytes(), object_pairs_hook=unique)
        if (not isinstance(spec, dict) or set(spec) != {"schema_version", "from", "to", "rules"}
                or type(spec["schema_version"]) is not int or spec["schema_version"] != 1
                or not isinstance(spec["rules"], list)):
            raise ValueError("expected schema_version 1, from, to and a list of rules")
        if version(spec["from"]) >= version(spec["to"]):
            raise ValueError("migration versions must increase")
        for rule in spec["rules"]:
            validate(rule)
        return spec
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None


def chain(path, start, end):
    if version(start) > version(end):
        raise ValueError("cannot migrate backwards")
    # A release has a unique predecessor. Walk backwards so newer branches
    # and unrelated releases in the same directory don't affect this chain.
    steps = []
    while end != start:
        spec = read_spec(path / f"to-{end}.json" if path.is_dir() else path)
        if spec["to"] != end or version(spec["from"]) < version(start):
            raise ValueError(f"no migration from {start} to {end}")
        steps.append(spec)
        end = spec["from"]
    return list(reversed(steps))


def parse(program, path, source):
    return names.Module(path, rename.shown(path), source, program.tree(source, path), program.root)


def resolve(program, module):
    """Use the old declaration when available. A removed export can still
    be identified by its explicit import. Never guess from an unbound word."""
    try:
        loaded = program.find(module.path)
        program.resolve()
        return loaded
    except names.Problem as error:
        if not error.elsewhere or error.code not in ("module_not_found", "does_not_compile"):
            raise

    # Keep declarations that are still available. In particular a separate
    # import may declare a callback type that shadows the removed function.
    uses = [node for node in module.root.kids if node.kind == "use"]
    for use in uses:
        parts = [n.text for n in use.kids[0].kids]
        for base in program.bases(module.path):
            spelled, target = program.target(parts, base)
            if not os.path.isfile(target):
                continue
            try:
                program.load(target, base)
            except names.Problem as error:
                if not error.elsewhere:
                    raise
                continue
            module.uses.append((use, spelled, target))
            break
    program.resolve()
    program.modules[module.path] = module
    names.declare(program, module)
    names.import_names(program, module)
    for use in uses:
        for leaf in use.kids[1:]:
            if isinstance(module.table[leaf.index], names.Binding):
                continue
            # Without the dependency's old source we have the import's
            # identity but no type information. Resolve both namespaces.
            item = names.Binding("import", module, leaf)
            module.table[leaf.index] = item
            names.add(module, leaf, item, module.values)
            names.add(module, leaf, item, module.types)
    names.signatures(program, module)
    names.bodies(program, module)
    return module


def constructs(module, symbol):
    if symbol == "@match":
        yield from (n for n in rename.walk(module.root) if n.kind == "match")
    else:
        clauses = {"decreases"} if symbol == "@decreases" else {"requires", "ensures"}
        for node, _ in module.declarations():
            if node.kind == "function":
                # A loop measure inside the body is not a recursion measure.
                first = next((k for k in node.kids[:-1] if k.kind in clauses), None)
                if first:
                    yield first


def dotted(node):
    """Return the name leaves of a simple dotted receiver, never an expression."""
    if node.kind == "project":
        parts = dotted(node.kids[0])
        return parts + [node.kids[1]] if parts else []
    if node.kind in ("borrow_mut", "variable", "field", "length") and all(k.kind == "NAME" for k in node.kids):
        return node.kids
    return []


def module_name(module, qualifier):
    parts = tuple(qualifier.split("."))
    return Path(module.path).with_suffix("").parts[-len(parts):] == parts


def occurrences(program, module, symbol):
    """Return (name, qualifier, import or call) for each reference."""
    prefix, _, name = symbol.rpartition(".")
    imports, bindings, calls = {}, set(), {}
    for node in module.root.kids:
        if node.kind != "use":
            continue
        path = node.kids[0].kids
        qualifier = ".".join(n.text for n in path)
        if qualifier == symbol:
            yield path[-1], path[:-1], node.kids[0]
        if prefix and prefix != qualifier:
            continue
        for leaf in node.kids[1:]:
            if leaf.text == name:
                imports[leaf] = (path, node)
                bindings.add(module.table[leaf.index])
    own = module.own.get(name)
    if own and (not prefix or own.public and module_name(module, prefix)):
        bindings.add(own)
    owner_path, _, owner_name = prefix.rpartition(".")
    owner = module.types.get(owner_name)
    if owner and owner_path and module_name(owner.module, owner_path):
        bindings.update(m for m in owner.members if m.name == name and m.kind in ("variant", "field"))
    for node in rename.walk(module.root):
        if node.kind in ("call", "pipe"):
            head = node.kids[1] if node.kind == "pipe" else node.kids[0]
            calls[head.kids[0] if head.kind == "type_apply" else head] = node
        elif prefix and node.kind in ("method", "field", "project") and node.kids[1].text == name:
            path = node.kids[:1] if node.kind == "field" else dotted(node.kids[0])
            if (path and prefix == ".".join(n.text for n in path)
                    and not isinstance(module.table[path[0].index], names.Binding)):
                yield node.kids[1], path, node
    for leaf, item in zip(module.names, module.table):
        if leaf in imports:
            yield leaf, *imports[leaf]
        elif isinstance(item, names.Binding) and item in bindings:
            yield leaf, [], calls.get(leaf)
        elif not prefix and leaf in calls and item == name and program.builtin(name):
            yield leaf, [], calls[leaf]


def moved(module, path, use, leaf, new_path, new):
    """Move one imported name, preserving every other import and comment."""
    if use.kind == "use" and len(use.kids) > 2:
        group = use.kids[1:]
        i = group.index(leaf)
        left, right = group[i-1:i+1] if i else group[:2]
        if not re.fullmatch(rb"\s*,\s*", module.source[left.end:right.start]):
            raise ValueError("review the comments between imported names")
        start, end = (left.end, leaf.end) if i else (leaf.start, right.start)
        newline = b"\r\n" if b"\r\n" in module.source else b"\n"
        return [(start, end, b""),
                (use.start, use.start, f"use {new_path}.{{{new}}}".encode() + newline)]
    if len(path) == len(new_path.split(".")):
        return [(n.start, n.end, word.encode()) for n, word in zip(path, new_path.split("."))]
    if b"//" in module.source[path[0].start:path[-1].end]:
        raise ValueError("review the comments in this module path")
    return [(path[0].start, path[-1].end, new_path.encode())]


def arguments(module, call, order):
    if not call or call.kind not in ("call", "method"):
        raise ValueError("review this use of the function outside a direct call")
    args = call.kids[2 if call.kind == "method" else 1:]
    if len(args) != len(order) or any(k.kind not in ("variable", "number", "real", "yes", "no", "string") for k in args):
        raise ValueError("review the arguments and their evaluation order")
    return [(k.start, k.end, module.source[args[i].start:args[i].end]) for k, i in zip(args, order)]


def propose(module, rule, sites):
    """All uses of an import change together, or all keep the old name."""
    old_path, _, old = rule["from"].rpartition(".")
    new_path, _, new = rule["to"].rpartition(".")
    if any(module.names[i].text == old and getattr(module.table[i], "owner", None) is None
           for i in module.clashes):
        raise ValueError("the old name has more than one binding")
    if new != old and any(n.text == new for n in module.names):
        raise ValueError(f"{new} is already in use")
    changes = []
    for leaf, path, node in sites:
        if new_path and new_path != old_path and not path and node is None and leaf is module.table[leaf.index].leaf:
            raise ValueError("move the declaration to its new module first")
        if rule["kind"] == "replace" and not (node and node.kind == "use"):
            changes.extend(arguments(module, node, rule["args"]))
        if new_path and new_path != old_path and path:
            changes.extend(moved(module, path, node, leaf, new_path, new))
            if node.kind == "use" and len(node.kids) > 2:
                continue
        changes.append((leaf.start, leaf.end, new.encode()))
    return [(start, end, text) for start, end, text in sorted(changes, reverse=True)
            if module.source[start:end] != text]


def migrate(before, sources, steps):
    """Plan one rule across the whole project before changing any file.
    Each rule resolves imports against the resulting in-memory sources.
    All files and both passes share the syntax trees cached by before."""
    after, resolved = sources.copy(), {}
    edits, notes = [], []

    def note(module, site, message, hint=None):
        line, column = module.position(site.start)
        row = dict(path=rename.shown(module.path), start=site.start, end=site.end, line=line, column=column,
                   symbol=symbol, message=message)
        if hint:
            row["hint"] = hint
        notes.append(row)

    for step in steps:
        for rule in step["rules"]:
            symbol = rule.get("symbol") or rule["from"]
            affected, planned, conflicts = {}, {}, {}
            for path, source in after.items():
                if symbol in CONSTRUCTS:
                    module = parse(before, path, source)
                    for site in constructs(module, symbol):
                        note(module, site, rule["message"], rule.get("hint"))
                    continue
                if path not in resolved:
                    program = names.Program(before.compiler, rename.repository(path), before.std, overlay=after, trees=before.trees)
                    resolved[path] = program, resolve(program, parse(program, path, source))
                program, module = resolved[path]
                sites = sorted(occurrences(program, module, symbol), key=lambda site: site[0].start)
                if not sites:
                    continue
                if rule["kind"] == "note":
                    for site, _, _ in sites:
                        note(module, site, rule["message"], rule.get("hint"))
                    continue
                affected[path] = sites
                try:
                    planned[path] = propose(module, rule, sites)
                except ValueError as error:
                    conflicts[path] = str(error)

            if conflicts:
                blocker = next(iter(conflicts))
                for path, sites in affected.items():
                    reason = conflicts.get(path) or f"{rename.shown(blocker)}: {conflicts[blocker]}"
                    message = f"Cannot change {symbol} to {rule['to']} automatically ({reason})."
                    # A local refusal already covers the whole import. For a
                    # cross-file rule show every site that must move together.
                    for site, _, _ in sites if len(affected) > 1 else sites[:1]:
                        note(resolved[path][1], site, message)
                continue

            for path, changes in planned.items():
                source = after[path]
                for start, end, text in changes:
                    edits.append(dict(path=rename.shown(path), start=start, end=end,
                                      before=source[start:end].decode(), after=text.decode()))
                    source = source[:start] + text + source[end:]
                before.tree(source, path)
                after[path] = source
            if planned:
                resolved.clear()
    notes.sort(key=lambda n: (n["path"], n["start"], n["symbol"]))
    return after, edits, notes


def clean(path):
    folder = Path(path).parent
    if not any((parent / ".git").exists() for parent in (folder, *folder.parents)):
        return
    git = executable("git") if os.name == "nt" else "git"
    result = subprocess.run([git, "--literal-pathspecs", "-C", folder, "status", "--porcelain",
                             "--untracked-files=no", "--", Path(path).name], capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip())
    if result.stdout:
        raise ValueError(f"{rename.shown(path)} has uncommitted changes. Commit, stash or pass --allow-dirty")


def run(args):
    steps = chain(args.rules, args.start, args.to)
    compiler = rename.compiler() if os.name == "nt" else os.getenv("SLOPC") or ROOT / "build/slopc"
    before = names.Program(compiler, os.getcwd(), str(ROOT / "std"))
    sources = {}

    # Let the compiler reject keywords even when no file uses the rule.
    words = {part for step in steps for rule in step["rules"] for key in ("from", "to", "symbol")
             if key in rule and not rule[key].startswith("@") for part in rule[key].split(".")}
    if words:
        probe = "use probe.{" + ",".join(sorted(words)) + "}\nfn main()->Unit = ()\n"
        before.tree(probe.encode(), str(args.rules))

    def fail(path, error):
        raise error

    for file in sorted(fmt.files(args.paths or ["."], fail)):
        if os.path.islink(file) or os.name == "nt" and win_files.reparse(file) or not os.path.isfile(file):
            raise ValueError(f"{file} is not a regular file")
        path = os.path.realpath(file)
        source = Path(path).read_bytes()
        if not names.QUOTED.sub(lambda m: b"" if m[0].startswith(b"//") else m[0], source).strip():
            continue
        before.modules[path] = parse(before, path, source)
        sources[path] = source

    after, edits, notes = migrate(before, sources, steps)
    changed = {path: text for path, text in after.items() if text != sources[path]}
    if changed:
        again, _, _ = migrate(before, after, steps)
        for path, text in again.items():
            if text != after[path]:
                raise ValueError(f"rules would change {rename.shown(path)} again on a second run")

    if args.apply and changed:
        if not args.allow_dirty:
            for path in changed:
                clean(path)
        rename.write(before, None, changed, None, ())
    if args.json:
        print(json.dumps({"schema_version": 1, "from": args.start, "to": args.to,
                          "applied": args.apply and bool(changed), "edits": edits, "notes": notes}, sort_keys=True))
    else:
        for path, after in changed.items():
            sys.stdout.buffer.writelines(fmt.patch(before.modules[path].source, after, rename.shown(path)))
        last = None
        for row in notes:
            if row["path"] != last:
                last = row["path"]
                print(f"{last}:")
            print(f"  {row['line']}:{row['column']} {row['symbol']}  {row['message']}")
            if "hint" in row:
                print(f"    {row['hint']}")
    return int(args.check and bool(changed or notes))


def main():
    parser = argparse.ArgumentParser(prog="slop migrate", description=__doc__, allow_abbrev=False)
    parser.add_argument("--from", dest="start", required=True, metavar="X", help="version you are upgrading from")
    parser.add_argument("--to", required=True, metavar="Y", help="version to upgrade to")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="write the changes")
    mode.add_argument("--check", action="store_true", help="exit with status 1 if there are changes or notes")
    parser.add_argument("--allow-dirty", action="store_true", help="allow edits to files with uncommitted changes")
    parser.add_argument("--rules", type=Path, default=RELEASES, metavar="PATH",
                        help="read a rules file or a directory of release rules")
    parser.add_argument("--json", action="store_true", help="print edits and notes as JSON")
    parser.add_argument("paths", nargs="*", metavar="PATH",
                        help="file or directory to search for .slop files (defaults to the current directory)")
    # Trees point at their names until the end, so looking for garbage finds none.
    gc.disable()
    try:
        return run(parser.parse_args())
    except (OSError, ValueError, fmt.Failed, names.Problem) as error:
        place = rename.place(error.module, error.start) + ": " if isinstance(error, names.Problem) and error.module and error.start is not None else ""
        parser.error(place + str(error))


if __name__ == "__main__":
    sys.exit(main())
