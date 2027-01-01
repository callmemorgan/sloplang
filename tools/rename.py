"""Rename one declaration in a Slop program and everything that refers to it."""

import argparse
import contextlib
import errno
import gc
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading

from fmt import Failed, discard, patch, stage
import names
from names import CONTRACT_CALLS, MAIN, MESSAGES, QUOTED, Binding, Problem, Program, below, is_callback, listed, sources

ROOT = Path(__file__).resolve().parents[1]
TOP = {"function", "record", "union", "callback type", "variant"}
CALLABLE = "fn {}()->Unit = ()"
PAYLOAD = "fn probe(r:Result[usize,usize])->usize = match r {{ Ok({0}) => {0}, Err(other) => 0 }}"
PROBES = {"type parameter": "fn probe[{0}](x:{0})->Unit = ()", "field": "type Probe = {{{}:usize}}"}
STAGED = ".slop-rename-"
STALE = getattr(errno, "ESTALE", -1)
SIGNALS = {signal.SIGINT, signal.SIGTERM}
if os.name == "nt":
    from lab import win_files
    from lab.win32 import native
    SIGNALS.add(signal.SIGBREAK)
else:
    SIGNALS.add(signal.SIGHUP)


def shown(path):
    """A path as someone in this directory would type it."""
    with contextlib.suppress(OSError, ValueError):
        near = os.path.relpath(path)
        return path if near.startswith(".." + os.sep) else near
    return path


def place(module, start):
    return "%s:%d:%d" % (shown(module.path), *module.position(start))


def symbol(item):
    owner = item.owner.name + "." if item.owner else ""
    return f"{item.module.label}.{owner}{item.name}"


def describe(item):
    return f"the {item.kind} at {place(item.module, item.leaf.start)}"


def refuse(code, message, module, leaf):
    raise Problem(code, message, module, leaf.start, leaf.end)


# Which declaration

def origin(program, module, leaf):
    """What a name without a declaration refers to: a file, something built in, or None."""
    name = leaf.text
    if any(leaf in use.kids[0].kids for use, _, _ in module.uses):
        return "file"
    known = {"Ok", "Err", "Result", "Copy", "filter", "len", "out", "stdout", "stderr", *CONTRACT_CALLS}
    if name in known or program.builtin(name) or any(leaf in node.kids[node.kind == "method":] and (
            node.kind in ("method", "effects") or node.kind == "field" and name in ("min", "max")) for node in walk(module.root)):
        return "built_in"
    return None


# How the message about such a name goes on.
ADVICE = {"file": ". Rename the file and change its use lines", "built_in": ", so it cannot be renamed"}


def undeclared(program, module, leaf, advice):
    """Explain a name that no declaration in the program accounts for."""
    match origin(program, module, leaf):
        case "file":
            refuse("unknown_name", f"{leaf.text} is part of a file's name{advice['file']}", module, leaf)
        case "built_in":
            refuse("unknown_name", f"{leaf.text} is built in{advice['built_in']}", module, leaf)
    refuse("unknown_name", f"nothing in this program declares {leaf.text}", module, leaf)


def choose(program, module, name, at, advice=ADVICE):
    owner, _, last = name.rpartition(".")
    if "." in owner or not last:
        raise Problem("usage", "write NAME, or OWNER.NAME for a field, variant, parameter or local")
    if at is not None:
        try:
            line, column = map(int, at.split(":"))
        except ValueError:
            raise Problem("usage", "--at takes LINE:COLUMN") from None
        leaves = [leaf for leaf in module.names if module.position(leaf.start)[0] == line
                  and 0 <= column - module.position(leaf.start)[1] < leaf.end - leaf.start]
        if not leaves or leaves[0].text != last:
            raise Problem("unknown_name", f"there is no {last} at {shown(module.path)}:{at}")
        found = module.table[leaves[0].index]
        if owner and isinstance(found, Binding) and (not found.owner or found.owner.name != owner):
            refuse("unknown_name", f"this {last} does not belong to {owner}", module, leaves[0])
    else:
        leaves = [leaf for leaf in module.names if leaf.text == last]
    if owner and at is None:
        owners = [table[owner] for table in (module.types, module.values) if owner in table]
        found = [item for top in owners for item in top.module.table
                 if isinstance(item, Binding) and item.owner is top and item.name == last]
        # This file can use a field without importing its record.
        found += [module.table[leaf.index] for leaf in leaves if isinstance(module.table[leaf.index], Binding)
                  and module.table[leaf.index].owner and module.table[leaf.index].owner.name == owner]
    else:
        found = [module.table[leaf.index] for leaf in leaves]
    items = {item.key: item for item in found if isinstance(item, Binding)}
    if not items and not owner:
        for leaf in leaves:
            if leaf.index in module.unknown and last != "len":
                refuse("unsupported", f"cannot tell which record {last} belongs to here. Write RECORD.{last}, with a --file "
                       "that declares or imports the record", module, leaf)
        for leaf in leaves:
            undeclared(program, module, leaf, advice)
    if not items:
        raise Problem("unknown_name", f"cannot find {name} in {shown(module.path)}")
    if len(items) > 1:
        rows = []
        for item in items.values():
            # Point into this file if it uses the name, or at the declaration in another one.
            use = next((leaf for leaf, other in zip(module.names, module.table) if other is item), None)
            file, leaf = (module, use) if use else (item.module, item.leaf)
            line, column = file.position(leaf.start)
            rows.append({"symbol": symbol(item), "kind": item.kind, "file": file.path, "line": line, "column": column})
        raise Problem("ambiguous_symbol", f"{name} has {len(rows)} meanings here. Choose one", root=program.root, choices=rows)
    return next(iter(items.values()))


def joined(path):
    """Tell whether a file is a part of Slop's compiler. Such a file uses names from others without importing them."""
    return any(folder.name in ("compiler", "bootstrap") and (folder.parent / "std/core.slop").exists() for folder in Path(path).parents)


def permit(program, target, new):
    """Refuse names that the language or the tools give a meaning of their own."""
    old, module = target.name, target.module
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", new):
        raise Problem("invalid_name", f"{new!r} is not a Slop name")
    if new == old:
        raise Problem("invalid_name", f"it is already called {new}")
    for folder in Path(module.path).parents:
        # This can be another checkout.
        if folder.name == "std" and (folder / "core.slop").exists() or module.standard:
            raise Problem("not_editable", f"{symbol(target)} belongs to the standard library")
    if joined(module.path):
        raise Problem("not_editable", f"{module.label} is built into one unit with other files that do not import it")
    top, local = target.kind in TOP, target.kind not in TOP | set(PROBES)
    # A local that can hold a function follows the rules for functions, even where the compiler has yet to look.
    called = top or local and program.may_call(target.type, target.owner)
    fixed = {}
    if called:
        fixed.update(Ok="Ok also builds a Result", Err="Err also builds a Result", main="a program starts at main")
    if local:
        fixed["self"] = "a call can leave out an argument called self"
    if target.kind == "field":
        fixed["len"] = "the compiler treats .len differently from other fields, so the rename cannot be checked"
    for name in (old, new):
        if name in fixed:
            raise Problem("invalid_name", f"cannot rename {old} to {new}: {fixed[name]}")
    if called and new in CONTRACT_CALLS or (top or local) and new in ("stdout", "stderr"):
        raise Problem("invalid_name", f"cannot rename {old} to {new}: {new} already has a meaning in a contract")
    probe = CALLABLE if called else PAYLOAD if target.kind == "payload" \
        else PROBES.get(target.kind, "fn probe({0}:usize)->usize = {0}")
    reason = program.reserved(new, probe)
    if not reason and called and program.builtin(new):
        # The compiler would accept it, but other code in the file may use the built-in one.
        reason = f"{new} is built in"
    if reason:
        role = " that can hold a function" if local and called and not is_callback(target.type) else ""
        raise Problem("invalid_name", f"{new} cannot name a {target.kind}{role}: {reason}")
    if local and called:
        for other in module.table:
            # The prover tells stored functions apart by name, for a whole function at a time.
            if isinstance(other, Binding) and other.owner is target.owner and other.name == new and other.kind != "type parameter" \
                    and (other.type != target.type or other.type is None) and program.may_call(other.type, other.owner):
                refuse("name_conflict", f"{new} can also be a function of another type at {place(module, other.leaf.start)}, and "
                       "a proof might not tell them apart", module, target.leaf)
    if target.kind in ("union", "variant"):
        union = target if target.kind == "union" else target.owner
        if len(union.members) == 1 and not union.members[0].type and "Overflow" in (old, new) \
                and {union.name, union.members[0].name} <= {old, "Overflow"}:
            raise Problem("unsupported", "type Overflow = Overflow is special to +?, -? and *?, so a rename can neither make nor "
                          "change one")


def walk(node):
    waiting = [node]
    while waiting:
        node = waiting.pop()
        yield node
        waiting += node.kids


# Which files

def repository(path):
    """The Git repository that holds a file, or the file's own folder."""
    folder = os.path.dirname(path)
    above = folder
    while not os.path.lexists(os.path.join(above, ".git")):
        if above == os.path.dirname(above):
            return folder
        above = os.path.dirname(above)
    return above


def spelling(*names):
    """Match whole words in the bytes of a file."""
    # The regex starts with the name itself, so Python can jump to it.
    return re.compile("|".join(rf"{name}(?<![A-Za-z0-9_]{name})(?![A-Za-z0-9_])" for name in names).encode())


def mentions(program, target, inside):
    """Tell for each file under the root, and in the packages that it locks, whether it could refer to the target. Every reference spells its name, but a file
    that imports a union can clash with a variant that it never uses. Also list whole programs, and what cannot be read."""
    word = spelling(target.name, *[target.owner.name] if target.kind == "variant" else ())
    found, mains, closed = {}, set(), []
    for path, source in (*sources(program.root, inside), *program.beside().items()):
        if isinstance(source, OSError):
            closed.append({"file": path, "message": source.strerror})
            continue
        found[path] = bool(word.search(source))
        if MAIN.search(source):
            mains.add(path)
    return found, mains, closed


def explain(problem):
    where = "" if problem.module is None else place(problem.module, problem.start) + ": "
    return where + str(problem)


def search(program, module, target, strict=True):
    """Load every other file that can refer to the target. Return the target again, the modules that decide what its
    name means, the files left out and the files that contain the name. If a file that refers to it doesn't work, stop,
    or else leave it out."""
    key, name, field, failed = target.key, target.name, target.kind == "field", {}
    files, mains, skipped = mentions(program, target, (module.path, key[0]))
    names, hubs, readers = {target.owner.name if target.kind == "variant" else name}, {key[0]}, set()

    def add(paths):
        # Start with whole programs. They decide where the imports of a library start.
        for path in sorted(paths, key=lambda path: path not in mains):
            if path not in program.modules and path not in failed:
                try:
                    program.find(path)
                except Problem as problem:
                    failed[path] = problem

    def rivals():
        """What each file that has the name would import if its imports started elsewhere."""
        return {path: list(program.others(program.modules[path])) for path in files if files[path] and path in program.modules}

    def asks(imports, seen=()):
        """The first of these imports that leads to the target. A field can arrive through any number of files."""
        for file, listed in imports:
            if file == key[0] and (field or names & listed):
                return file
            if field and file in program.modules:
                if hubs & set(program.reach(program.modules[file])):
                    return file
            elif field and file not in seen and asks(program.imports(file), (*seen, file)):
                return file
        return None

    add(path for path in files if files[path])
    others = rivals()
    if any(found and path not in mains for path, found in others.items()):
        # A program that never spells the name can give this library other imports. Load every program before any library.
        program.modules = {}
        failed.clear()
        add(files)
        if module.path in failed:
            raise failed[module.path]
        others = rivals()
    if field:
        program.resolve()
        generic = False
        for path, item in program.modules.items():
            owners = [owner for index, (_, owner) in item.unknown.items() if item.names[index].text == name]
            if owners:
                readers.add(path)
                generic = generic or any(owner.formals for owner in owners)
        if generic:
            # A generic function can read this field for a program that never spells its name.
            add(files)
    for item in program.modules.values():
        reach = set(program.reach(item))
        if key[0] in reach:
            hubs |= readers & reach
    wanted = {path: asks(program.imports(path)) for path in failed}
    contested = any(path not in mains and any(map(asks, [listed(program.modules[path].uses), *(row for _, row in found)]))
                    for path, found in others.items() if found)
    for path, problem in failed.items():
        if not strict:
            files[path] = files[path] or bool(wanted[path])
        elif problem.code == "unsupported":
            if wanted[path] or contested:
                raise problem
        elif wanted[path] and below(path, program.root):
            raise Problem(problem.code, f"fix this first: {problem}", problem.module, problem.start, problem.end)
        if files[path]:
            skipped.append({"file": path, "message": explain(problem)})
    if not strict:
        # A file can use the name before anyone has written the import.
        program.resolve()
        for path, item in program.modules.items():
            leaf = next((leaf for leaf in item.names if files.get(path) and leaf.text == name and item.table[leaf.index] == name), None)
            if leaf and not item.standard and leaf.index not in item.unknown and origin(program, item, leaf) is None:
                skipped.append({"file": path, "message": f"line {item.position(leaf.start)[0]} uses {name}, but nothing there declares or imports it"})
    keep = program.reach(module)
    for item in program.modules.values():
        reach = program.reach(item)
        if hubs & set(reach):
            keep.update(reach)
    for path, found in others.items():
        file = next(filter(None, (asks(row) for _, row in found)), None) if path not in keep else None
        if file:
            base = shown(program.modules[path].base)
            skipped.append({"file": path, "message": f"its imports start at {'this folder' if base == '.' else base}, "
                            f"where they find another {Path(file).name}"})
    program.modules = keep
    program.resolve()
    return program.modules[key[0]].table[key[1]], hubs, skipped, {path for path, found in files.items() if found}


# What changes

def edit(source, leaves, text):
    parts, last = [], 0
    for leaf in sorted(leaves, key=lambda leaf: leaf.start):
        parts += [source[last:leaf.start], text.encode()]
        last = leaf.end
    return b"".join(parts) + source[last:]


def original(leaves, text, offset):
    """Where a byte of the edited text was before."""
    for leaf in sorted(leaves, key=lambda leaf: leaf.start):
        if offset <= leaf.start:
            break
        offset = max(leaf.start, offset + leaf.end - leaf.start - len(text))
    return offset


def rewrite(program, edits, text):
    return {path: edit(program.modules[path].source, leaves, text) for path, leaves in edits.items()}


def check_imports(modules):
    """Reading the old files again can't tell whether a link now leads to a different one."""
    for spelled, target in sorted({link for module in modules for link in module.spelled}):
        if os.path.realpath(spelled) != target:
            raise Problem("stale_context", f"{shown(spelled)} changed during the rename. Preview the rename again")


def compare(program, target, new, edits):
    """Resolve the edited modules and all their callers again. Every name has to keep its meaning."""
    after = Program(program.compiler, program.root, program.std, rewrite(program, edits, new), program.trees)
    after.words, after.projects = program.words, program.projects
    # A module outside the edit's import graph has exactly the same dependencies and bindings.
    # Reuse it as a whole, so that imports in the two versions can point to the same declaration.
    affected = program.dependents(edits)
    after.modules = {path: module for path, module in program.modules.items() if path not in affected}
    check_imports(after.modules.values())
    for path, module in program.modules.items():
        if after.modules.get(path) is module:
            if Path(path).read_bytes() != module.source:
                raise Problem("stale_context", f"{shown(path)} changed during the rename. Preview the rename again")
            continue
        try:
            after.load(path, module.base)
        except Problem as problem:
            if problem.code != "does_not_compile" or problem.module is None:
                raise
            module = program.modules[problem.module.path]
            start = original(edits.get(module.path, ()), new, problem.start)
            leaf = max((leaf for leaf in edits.get(module.path, ()) if leaf.start <= start), key=lambda leaf: leaf.start,
                       default=target.leaf)
            refuse("invalid_name", f"{new} would not be read as a name here", module, leaf)
    after.resolve()
    for path, module in program.modules.items():
        other, chosen = after.modules[path], {leaf.index for leaf in edits.get(path, ())}
        if module is other:
            continue
        if module.shape != other.shape:
            raise Problem("invalid_name", f"{module.label} would be read differently with {new}")
        for index, (reason, known) in other.clashes.items():
            if index in module.clashes and module.clashes[index][1].key == known.key:
                continue
            leaf, known, file = module.names[index], program.modules[known.module.path].table[known.leaf.index], module
            if known is target and isinstance(module.table[index], Binding) and leaf.text == new:
                file, leaf, known = target.module, target.leaf, module.table[index]
            refuse("name_conflict", f"{other.names[index].text} {reason} {describe(known)}", file, leaf)
        for leaf, before, now in zip(module.names, module.table, other.table):
            if isinstance(before, Binding):
                same = isinstance(now, Binding) and before.key == now.key
            else:
                # Only a field whose record is unknown can change without a declaration.
                same = now == (new if leaf.index in chosen else before)
            if not same:
                meaning = describe(program.modules[now.module.path].table[now.leaf.index]) if isinstance(now, Binding) \
                    else "something else"
                refuse("name_conflict", f"{new} would mean {meaning} here" if leaf.index in chosen
                       else f"this {new} would mean the renamed {target.kind}", module, leaf)


# What the compiler says

class Checker:
    """Compile copies of the program. Only names differ between them, so the C has to match too."""

    def __init__(self, program, folder):
        self.program, self.folder, self.count = program, folder, 0
        self.modules = {path: module for path, module in program.modules.items() if not module.standard and not module.locked}
        self.locked = program.locked()
        self.labels = {os.fsencode(module.label).decode(errors="replace"): module for module in self.modules.values()}

    def version(self, edits, text):
        """Write a copy of the program, and remember how to translate its positions."""
        self.count += 1
        # A package can be next to the root, so the copy needs a folder around it.
        folder, changed = os.path.join(self.folder, str(self.count), os.path.basename(self.program.root) or "root"), rewrite(self.program, edits, text)
        for path, source in self.locked.items():
            copy = os.path.normpath(os.path.join(folder, os.path.relpath(path, self.program.root)))
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            Path(copy).write_bytes(source)
        for path, module in self.modules.items():
            copy = os.path.join(folder, module.label)
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            Path(copy).write_bytes(changed.get(path, module.source))
        for module in self.modules.values():
            for spelled, target in module.spelled:
                copy = os.path.join(folder, os.path.relpath(spelled, self.program.root))
                if spelled != target and target in self.modules and not os.path.lexists(copy):
                    os.makedirs(os.path.dirname(copy), exist_ok=True)
                    os.symlink(os.path.join(folder, self.modules[target].label), copy)
        return folder, {path: list(leaves) for path, leaves in edits.items()}, text

    def run(self, version, entry, *options):
        folder, edits, text = version
        copy = os.path.join(folder, entry.label)
        source = Path(copy).read_bytes()
        if not entry.has_main:
            source += b"\nfn main()->Unit = ()\n"
        result = subprocess.run([self.program.compiler, "--json", "--no-verify", "--file", copy, "--root",
                                 os.path.join(folder, os.path.relpath(entry.base, self.program.root)),
                                 "--std-root", str(self.program.std), "--overlay-stdin", *options],
                                input=source, capture_output=True, check=False)
        if not result.returncode:
            return result.stdout, None
        try:
            error = json.loads(result.stderr)
        except ValueError:
            raise Problem("unsupported", result.stderr.decode(errors="replace").strip()
                          or f"the compiler exited with {result.returncode}") from None
        message, path = MESSAGES.get(error["message"], error["message"]), error.get("file", copy)
        module = self.module(folder, path) or self.program.modules.get(os.path.realpath(path))
        if not module:
            return None, Problem("does_not_compile", message)
        start, end = (min(original(edits.get(module.path, ()), text, error[side]), len(module.source)) for side in ("start", "end"))
        return None, Problem("does_not_compile", message, module, start, max(start, end))

    def module(self, folder, path):
        """The module whose copy the compiler names. It prints a path that is not UTF-8 with replacement characters."""
        folder = os.fsencode(os.path.realpath(folder)).decode(errors="replace")
        try:
            return self.labels.get(os.path.relpath(path, folder))
        except ValueError:  # The standard library can be on another drive.
            return None

    def entries(self, wanted):
        """Programs that together contain the wanted modules. Add a main to a library that has none."""
        base, covered, found = self.version({}, ""), set(), []
        reach = {path: set(self.program.reach(module)) for path, module in self.modules.items()}
        for path, entry in sorted(self.modules.items(), key=lambda pair: (not pair[1].has_main, -len(reach[pair[0]]))):
            if not (entry.has_main or path in wanted) or not (wanted - covered) & reach[path]:
                continue
            code, error = self.run(base, entry)
            if not error:
                covered |= reach[path]
                found.append((entry, code))
            elif path in wanted:
                raise Problem("does_not_compile", f"fix this first: {error}", error.module, error.start, error.end)
        return base, found

    def called(self, base, entries):
        """The functions that the compiler checked. It skips a generic function until something calls it."""
        found = set()
        for entry, _ in entries:
            for row in json.loads(self.run(base, entry, "--index")[0]):
                module = self.module(base[0], row["file"])
                # Leave out the main that run adds after the end of a library.
                if module and row["end"] <= len(module.source):
                    found.add(module.inside(row["end"] - 1).key)
        return found


def settle(checker, entries, edits, doubtful, name):
    """Ask the compiler which record the remaining fields belong to. Return the C with a stand-in name."""
    while True:
        version, results = checker.version(edits, name), []
        for entry, _ in entries:
            code, error = checker.run(version, entry)
            if not error:
                results.append(code)
                continue
            leaf = doubtful.get((error.module.path, error.start)) if error.module else None
            if not leaf:
                raise Problem("unsupported", f"cannot check this rename: {error}", error.module, error.start, error.end)
            if leaf in edits.setdefault(error.module.path, []):
                refuse("unsupported", f"this generic function also reads {leaf.text} from another type", error.module, leaf)
            edits[error.module.path].append(leaf)
            break
        else:
            return results


def callers(program):
    """The functions that mention each function."""
    found = {}
    for module in program.modules.values():
        for leaf, item in zip(module.names, module.table):
            if isinstance(item, Binding) and item.kind == "function":
                caller = module.inside(leaf.start)
                if caller:
                    found.setdefault(item.key, {})[caller.key] = caller
    return found


def verify(program, module, target, new, edits, hubs, folder):
    """Compare the generated C in both versions using a name that appears nowhere else."""
    doubtful = {}
    for path in hubs if target.kind == "field" else ():
        item = program.modules[path]
        for index, (logic, _) in item.unknown.items():
            leaf = item.names[index]
            if leaf.text == target.name:
                if logic:
                    refuse("unsupported", f"cannot tell which record {leaf.text} belongs to in this contract, because its type "
                           "is not known here", item, leaf)
                doubtful[path, leaf.start] = leaf
    readers = {path for path, _ in doubtful}
    wanted = {*edits, module.path}
    if readers:
        wanted |= {path for path, item in program.modules.items() if not item.standard and readers & set(program.reach(item))}
    checker = Checker(program, folder)
    base, entries = checker.entries(wanted)
    if doubtful:
        called, above = checker.called(base, entries), callers(program)
        for (path, _), leaf in doubtful.items():
            # A type that arrives through a function nobody calls has not been checked.
            waiting, seen = [program.modules[path].unknown[leaf.index][1]], set()
            while waiting:
                item = waiting.pop()
                if item.key in seen or not item.formals:
                    continue
                seen.add(item.key)
                if item.key not in called:
                    refuse("unsupported", f"cannot tell which record {leaf.text} belongs to here, because nothing calls "
                           + item.name, program.modules[path], leaf)
                waiting += above.get(item.key, {}).values()
    # A new spelling that's absent from both the sources and the original C can itself be the stand-in.
    # If the compiler omits the name, or it overlaps another word in the output, use a separate probe as usual.
    name, old = new.encode(), target.name.encode()
    final, checked = None, {}
    if not doubtful and all(name not in item.source for item in program.modules.values()) and all(old in code and name not in code for _, code in entries):
        final = checker.version(edits, new)
        for entry, before in entries:
            checked[entry] = after, error = checker.run(final, entry)
            if error or after.replace(name, old) != before or before.replace(old, name) != after:
                break
        else:
            return
    fresh = "zq"
    while any(fresh.encode() in item.source for item in program.modules.values()):
        fresh += "q"
    neutral = settle(checker, entries, edits, doubtful, fresh)
    if doubtful:
        # That can have added more places.
        compare(program, target, new, edits)
    final = final or checker.version(edits, new)
    for (entry, before), middle in zip(entries, neutral):
        after, error = checked.get(entry) or checker.run(final, entry)
        if error:
            raise Problem("name_conflict", f"the renamed program does not compile: {error}", error.module, error.start, error.end)
        for code, name in ((before, target.name), (after, new)):
            if middle.replace(fresh.encode(), name.encode()) != code:
                raise Problem("unsupported", f"the compiler would read {entry.label} differently after this rename")


def revision(program, target, new, skipped, known):
    """Changes with the compiler, either name, and any file that the rename reads or leaves out."""
    digest = hashlib.blake2s()
    parts = [b"slop-rename-v1", Path(program.compiler).read_bytes(), symbol(target), str(target.leaf.index), new,
             program.root, str(program.std), json.dumps([row["file"] for row in skipped])]
    for path in sorted({*program.modules, *known}):
        item = program.modules.get(path)
        parts += [path, item.base or "" if item else "", item.source if item else Path(path).read_bytes()]
    for path, source in sorted(program.locked().items()):
        parts += [path, source]
    for part in parts:
        part = part if isinstance(part, bytes) else os.fsencode(part)
        digest.update(b"%d:" % len(part) + part)
    return digest.hexdigest()


# Writing

@contextlib.contextmanager
def held():
    """Make a request to stop wait until this is done. One that is ignored, as HUP is under nohup, stays ignored."""
    if os.name == "nt":
        # Only Python's main thread receives signals. Defer delivery through
        # the publication and rollback steps where interruption would split a rename.
        pending, saved = [], {}
        try:
            if threading.current_thread() is threading.main_thread():
                for number in SIGNALS:
                    if callable(handler := signal.getsignal(number)):
                        saved[number] = handler
                        signal.signal(number, lambda number, frame: pending.append((number, frame)))
            yield pending
        finally:
            for number, handler in saved.items():
                signal.signal(number, handler)
            if pending:
                number, frame = pending[0]
                saved[number](number, frame)
        return
    before = signal.pthread_sigmask(signal.SIG_BLOCK, {number for number in SIGNALS if signal.getsignal(number) != signal.SIG_IGN})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


@contextlib.contextmanager
def workspace():
    """A folder for copies of the program. The search skips hidden names, so it never finds them."""
    folder = None
    try:
        with held():
            folder = tempfile.mkdtemp(prefix=STAGED)
        yield folder
    finally:
        with held():
            if folder:
                shutil.rmtree(folder, ignore_errors=True)


def swap(staged, kept, known, changed):
    """Put every new file in place, or none. Right before that, each one still has to say what's `known`."""
    done = []
    replace = win_files.replace if os.name == "nt" else os.replace
    for path in staged:
        try:
            if names.read(path) != known[path]:
                raise OSError(STALE, "it has just changed")
            replace(staged[path], path)
            done.append(path)
        except OSError as error:
            stuck = []
            for other in done:
                try:
                    if names.read(other) != changed[other]:
                        stuck.append(shown(other))
                        continue
                    replace(kept[other], other)
                except OSError:
                    stuck.append(shown(other))
            raise Problem("stale_context" if error.errno == STALE else "not_editable", f"cannot replace {shown(path)}: {error.strerror}" + (
                f". Could not put back the old text of {', '.join(stuck)}" if stuck else ""), unrestored=stuck) from None


def write(program, target, changed, known, inside):
    """Stage every file, check that nothing moved, then swap them in."""
    staged, kept = {}, {}
    with held() as pending:
        try:
            for path, after in changed.items():
                try:
                    staged[path] = stage(shown(path), after, STAGED)
                    kept[path] = stage(shown(path), program.modules[path].source, STAGED)
                except OSError as error:
                    raise Problem("not_editable", f"cannot write a file beside {shown(path)}: {error.strerror}") from None
            # This reads every file of the project, so it comes first.
            if known is not None and {path for path, found in mentions(program, target, inside)[0].items() if found} != known:
                raise Problem("stale_context", f"another file under {shown(program.root)} started or stopped using {target.name}")
            check_imports(program.modules.values())
            for path, module in program.modules.items():
                if Path(path).read_bytes() != module.source:
                    raise Problem("stale_context", f"{shown(path)} changed during the rename")
            if any(Path(path).read_bytes() != source for path, source in program.locked().items()):
                raise Problem("stale_context", "a locked package changed during the rename")
            # If someone has asked to stop by now, do. The signal arrives when held() ends.
            stopped = bool(pending) if os.name == "nt" else any(signal.getsignal(number) != signal.SIG_IGN for number in SIGNALS & signal.sigpending())
            if not stopped:
                swap(staged, kept, {path: program.modules[path].source for path in staged}, changed)
        finally:
            for path in (*staged.values(), *kept.values()):
                with contextlib.suppress(OSError):
                    discard(path)
    if stopped:
        raise Problem("not_editable", "stopped before any file changed")


def leftovers(program, target, changed):
    """Comments and strings that still say the old name. For a local, look only in and just above its function."""
    rows, word = [], spelling(target.name)
    first, last = 0, sys.maxsize
    if target.kind not in TOP and target.kind != "field":
        last = target.owner.node.end
        first = max((node.end for node in target.module.root.kids if node.end <= target.owner.node.start), default=0)
    for path in changed:
        module = program.modules[path]
        # In a string, the n of \n is not a name.
        source = QUOTED.sub(lambda text: re.sub(rb"\\.", b"  ", text[0]) if text[0][:1] == b'"' else text[0], module.source)
        for text in QUOTED.finditer(module.source):
            for hit in word.finditer(source, *text.span()):
                if first <= hit.start() < last:
                    line, column = module.position(hit.start())
                    rows.append({"file": path, "line": line, "column": column, "start": hit.start(), "end": hit.end()})
    return rows


def compiler():
    if os.name == "nt":
        return os.environ.get("SLOPC") or native("slopc")
    chosen = os.environ.get("SLOPC") or str(ROOT / "build/slopc")
    if not shutil.which(chosen):
        raise Problem("usage", f"cannot find {chosen}. Run make check or set SLOPC")
    return os.path.realpath(shutil.which(chosen))


def start(args):
    """Check the options that every tool here shares."""
    chosen = compiler()
    if os.name == "nt":
        win_files.unlinked(args.file)
    if not os.path.isfile(args.file):
        raise Problem("usage", f"{args.file} is not a file" if os.path.exists(args.file) else f"cannot find {args.file}")
    for option, path in (("--root", args.root), ("--std-root", args.std_root)):
        if path is not None and not os.path.isdir(path):
            raise Problem("usage", f"{option} needs a folder, and {path or 'an empty path'} is not one")
    file = os.path.realpath(args.file)
    root = os.path.realpath(args.root) if args.root is not None else names.CONFINED or repository(file)
    std = os.path.realpath(args.std_root or Path(chosen).parents[1] / "std")
    return Program(chosen, root, std, trees=getattr(args, "trees", None), chosen=args.root is not None, loose=getattr(args, "loose", False)), file


def load(args, reference=None):
    """The program, and the module of the file in it."""
    program, file = start(args)
    module = program.find(file)
    if not module.has_main and next(program.others(module), None):
        # Only a program can tell where the imports of a library start.
        program.modules = {}
        for path, source in sources(program.root, (file,)):
            if isinstance(source, bytes) and MAIN.search(source):
                with contextlib.suppress(Problem):
                    program.find(path)
        module = program.modules.get(file) or program.find(file)
    if reference:
        program.reference = reference(module)
    program.resolve()
    return program, module


def spread(program, module, target, strict=True):
    """Load everything that can refer to the target, like search."""
    if target.kind == "field" or target.kind in TOP and target.public:
        return search(program, module, target, strict)
    # Nothing outside this file can see it.
    program.modules = {**program.reach(target.module), **program.reach(module)}
    return target, set(), [], None


def rename(args, folder):
    program, module = load(args)
    target, hubs, skipped, known = spread(program, module, choose(program, module, args.name, args.at))
    module = program.modules[module.path]
    key = revision(program, target, args.new, skipped, known or ())
    if args.against is not None and args.against != key:
        raise Problem("stale_context", "the sources or the request changed after that revision. Preview the rename again")
    permit(program, target, args.new)
    edits = {}
    for path, item in program.modules.items():
        for leaf, meaning in zip(item.names, item.table):
            if meaning is None:
                refuse("unsupported", "tools/names.py does not know this syntax yet", item, leaf)
            if meaning is target:
                edits.setdefault(path, []).append(leaf)
    for path in edits:
        if found := program.holder(path):
            package, manifest = found
            raise Problem("not_editable", f"{shown(path)} is in the package {package.name}, and a rename would break its lock in {shown(manifest)}. "
                          "Change the package yourself, then run slop pkg lock")
    compare(program, target, args.new, edits)
    verify(program, module, target, args.new, edits, hubs, folder)
    order = sorted(edits, key=lambda path: (path != module.path, path))
    changed = {path: edit(program.modules[path].source, edits[path], args.new) for path in order}
    rows = []
    for path in order:
        for leaf in sorted(edits[path], key=lambda leaf: leaf.start):
            line, column = program.modules[path].position(leaf.start)
            rows.append({"file": path, "line": line, "column": column, "start": leaf.start, "end": leaf.end, "text": args.new})
    result = {"version": 1, "symbol": symbol(target), "kind": target.kind, "to": args.new, "revision": key,
              "applied": not args.preview, "edits": rows, "mentions": leftovers(program, target, changed), "skipped": skipped}
    if not args.preview:
        write(program, target, changed, known, (module.path, target.module.path))
    return program, changed, result


def report(args, program, changed, result):
    out = sys.stdout.buffer
    if args.json:
        out.write(json.dumps(result, separators=(",", ":")).encode() + b"\n")
        out.flush()
        return
    verb = "Rename" if args.preview else "Renamed"
    out.write(os.fsencode(f"{verb} {result['kind']} {result['symbol']} to {args.new}\n"))
    for path, after in changed.items():
        name = shown(path)
        if args.preview:
            out.writelines(patch(program.modules[path].source, after, name))
        else:
            count = sum(row["file"] == path for row in result["edits"])
            out.write(os.fsencode(f"{name}: {count} {'place' if count == 1 else 'places'}\n"))
    out.flush()
    for row in result["mentions"]:
        print(f"{shown(row['file'])}:{row['line']}:{row['column']}: left {result['symbol'].rsplit('.', 1)[1]} "
              "in a comment or string", file=sys.stderr)
    for row in result["skipped"]:
        print(f"{shown(row['file'])}: skipped. {row['message']}", file=sys.stderr)


def say(text):
    try:
        print(text, file=sys.stderr)
    except OSError:
        # Nobody can read it, but the exit status still tells.
        sys.stderr = open(os.devnull, "w")


def deliver(tool, args, result, show):
    """Print a result as JSON, or let `show` do it. If nobody can read it, return the exit status."""
    try:
        if args.json:
            print(json.dumps(result, separators=(",", ":")))
        else:
            show(result)
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        return 141
    except OSError as error:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        say(f"slop {tool}: the report could not be written: {error.strerror}")
        return 2
    return None


def complain(args, problem, tool="rename"):
    details = dict(problem.details)
    if problem.module is not None:
        line, column = problem.module.position(problem.start)
        details = {"file": problem.module.path, "line": line, "column": column, "start": problem.start, "end": problem.end, **details}
    if args.json:
        row = {"category": tool, "code": problem.code, "message": str(problem), **details}
        say(json.dumps(row, separators=(",", ":")))
        return
    say((f"slop {tool}: " if problem.module is None else "") + explain(problem))
    for row in details.get("choices", ()):
        file = ""
        if row["file"] != os.path.realpath(args.file):
            file = f" --file {shlex.quote(shown(row['file']))}"
            if args.root is None and repository(row["file"]) != details["root"]:
                file += f" --root {shlex.quote(shown(details['root']))}"
        say(f"  --at {row['line']}:{row['column']}{file}\t{row['kind']} {row['symbol']}")


def main():
    parser = argparse.ArgumentParser(prog="slop rename", description=__doc__)
    parser.add_argument("name", metavar="NAME", help="the current name, or OWNER.NAME for a field, variant, parameter or local")
    parser.add_argument("new", metavar="NEW", help="the new name")
    parser.add_argument("--file", required=True, help="a file that declares or uses the name")
    parser.add_argument("--at", metavar="LINE:COLUMN", help="a place in the file where the name appears")
    parser.add_argument("--root", metavar="DIR", help="the folder to search for uses (default: the file's Git repository)")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to check against")
    parser.add_argument("--preview", action="store_true", help="show the changes and leave the files alone")
    parser.add_argument("--json", action="store_true", help="print the edits, or the error, as JSON")
    parser.add_argument("--against", metavar="REVISION", help="stop if the sources changed after this revision")
    args = parser.parse_args()
    # Trees and bindings point at each other until the end, so looking for garbage takes half the time and finds none.
    gc.disable()
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        if sys.stdout is None:
            raise Problem("usage", "standard output must be open")
        with workspace() as folder:
            result = rename(args, folder)
    except Problem as problem:
        complain(args, problem)
        return 2 if problem.code == "usage" else 1
    except Failed as error:
        complain(args, Problem("not_editable", str(error)))
        return 1
    except OSError as error:
        reason = error.strerror or str(error)
        complain(args, Problem("not_editable", f"{shown(error.filename)}: {reason}" if error.filename else reason))
        return 1
    try:
        report(args, *result)
    except BrokenPipeError:
        # Nothing reads the output any more, as in "slop rename ... --preview | head".
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        sys.stderr = open(os.devnull, "w")
        return 141
    except OSError as error:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        done = "" if args.preview else "the files were renamed, but "
        say(f"slop rename: {done}the report could not be written: {error.strerror}")
        return 2
    return 0


if __name__ == "__main__":
    # An ordinary request to stop also removes staged files. Under nohup, HUP stays ignored.
    for number in SIGNALS - {signal.SIGINT}:
        if signal.getsignal(number) != signal.SIG_IGN:
            signal.signal(number, lambda number, frame: sys.exit(128 + number))
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
