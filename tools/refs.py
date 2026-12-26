"""Find where a Slop name is declared and everything that refers to it."""

import argparse
import gc
import json
import os
import re
import sys

from names import Binding, Problem
from rename import choose, complain, load, refuse, say, shown, spread, symbol

CLAIMS = {"requires", "ensures", "decreases", "invariant", "where", "prove", "ghost"}
TYPES = {"record", "union", "callback type", "type parameter"}
VERBS = {"call": "calls it", "contract": "names it in a contract", "match": "matches it", "write": "writes it", "type": "names the type", "value": "uses it"}


def roles(module, name):
    """How each name in a file is used, by its index: imported, called, matched, written, a type, part of a contract or a value."""
    word = name.encode()
    found, waiting = {}, [(node, module.root, index, None) for index, node in enumerate(module.root.kids)
                          if module.source.find(word, node.start, node.end) >= 0]
    while waiting:
        node, parent, index, role = waiting.pop()
        kind = parent.kind if parent else ""
        called = kind == "call" and index == 0 or kind == "pipe" and index
        if node.kind == "NAME":
            found[node.index] = role or ("call" if called else "match" if kind == "arm" and index == 0 or kind == "patterns" else "value")
            continue
        role = role or ("import" if node.kind == "use" else "contract" if node.kind in CLAIMS else None)
        for at, kid in enumerate(node.kids):
            # In `p.n=4`, only the last name is written. The rest says where it is.
            wrote = node.kind in ("store", "assign") and at == 0 or node.kind == "borrow_mut" and at == len(node.kids) - 1 or parent and kind == "store" and index == 0 and node.kind == "field" and at == 1
            # In `f[T](x)`, the call holds f and its types.
            plain = "write" if wrote and kid.kind == "NAME" else "call" if called and node.kind == "type_apply" and at == 0 else None
            waiting.append((kid, node, at, role or plain))
    return found


def place(args):
    """The file, and the position in it if there is one."""
    found = None if os.path.exists(args.place) else re.fullmatch(r"(.+?):(\d+)(?::(\d+))?:?", args.place, re.S)
    return (found[1], int(found[2]), found[3] and int(found[3])) if found else (args.place, None, None)


def pick(program, module, name, line, column):
    """The declaration that a position or a name means."""
    if line is None or column is not None:
        if line is not None:
            here = [leaf for leaf in module.names if module.position(leaf.start)[0] == line and 0 <= column - module.position(leaf.start)[1] < leaf.end - leaf.start]
            if not here:
                raise Problem("unknown_name", f"there is no name at {shown(module.path)}:{line}:{column}")
            if name and name.rpartition(".")[2] != here[0].text:
                refuse("unknown_name", f"this is {here[0].text}, not {name}", module, here[0])
            name = name or here[0].text
        return choose(program, module, name, None if line is None else f"{line}:{column}")
    owner, _, last = name.rpartition(".")
    here = [leaf for leaf in module.names if module.position(leaf.start)[0] == line and leaf.text == last]
    meanings = {leaf.index: module.table[leaf.index] for leaf in here}
    if owner:
        here = [leaf for leaf in here if isinstance(meanings[leaf.index], Binding) and meanings[leaf.index].owner and meanings[leaf.index].owner.name == owner]
    if not here:
        raise Problem("unknown_name", f"there is no {name} on line {line} of {shown(module.path)}")
    items = {}
    for leaf in here:
        meaning = meanings[leaf.index]
        items.setdefault(meaning.key if isinstance(meaning, Binding) else last, leaf)
    if len(items) > 1:
        columns = " or ".join(str(module.position(leaf.start)[1]) for leaf in items.values())
        raise Problem("ambiguous_symbol", f"{name} has {len(items)} meanings on this line. Add column {columns}", module, here[0].start, here[0].end)
    return choose(program, module, name, "%d:%d" % module.position(here[0].start))


def refs(args):
    args.file, line, column = place(args)
    if args.symbol is None and column is None:
        raise Problem("usage", "write FILE --symbol NAME, or FILE:LINE:COLUMN")

    def reference(module):
        if args.symbol:
            return os.fsencode(args.symbol.rpartition(".")[2])
        return next((leaf.text.encode() for leaf in module.names if module.position(leaf.start)[0] == line
                     and 0 <= column - module.position(leaf.start)[1] < leaf.end - leaf.start), None)
    program, module = load(args, reference)
    try:
        target = pick(program, module, args.symbol, line, column)
    except Problem as problem:
        if problem.code == "unknown_name" and str(problem).endswith(", so it cannot be renamed"):
            raise Problem(problem.code, str(problem).partition(",")[0] + ", so no file declares it", problem.module, problem.start, problem.end) from None
        if problem.code == "unknown_name" and ". Rename the file" in str(problem):
            raise Problem(problem.code, str(problem).partition(". Rename")[0], problem.module, problem.start, problem.end) from None
        raise
    target, hubs, skipped, _ = spread(program, module, target, False)
    rows = []
    for path, item in program.modules.items():
        used = None
        for leaf, meaning in zip(item.names, item.table):
            # The checker, not the names, decides which record a generic value has.
            unsure = target.kind == "field" and path in hubs and leaf.text == target.name and leaf.index in item.unknown
            if meaning is not target and not unsure or leaf is target.leaf and item is target.module:
                continue
            used = used or roles(item, target.name)
            role, owner = used[leaf.index], item.inside(leaf.start)
            role = "type" if role == "value" and target.kind in TYPES else role
            # The compiler decides whether Ok builds a Result or the program's own type.
            unsure = unsure or target.kind == "variant" and target.name in ("Ok", "Err") and role in ("call", "match")
            line, column = item.position(leaf.start)
            rows.append({"file": path, "line": line, "column": column, "start": leaf.start, "end": leaf.end, "use": role, "certain": not unsure,
                         "in": owner and owner.name, "text": text(item, leaf.start), "owner": owner})
    rows.sort(key=lambda row: (row["file"] != target.module.path, row["file"], row["start"]))
    line, column = target.module.position(target.leaf.start)
    result = {"version": 1, "symbol": symbol(target), "name": (f"{target.owner.name}." if target.owner else "") + target.name, "kind": target.kind, "file": target.module.path, "line": line, "column": column,
              "text": text(target.module, target.leaf.start)}
    if args.callers:
        found = {}
        for row in rows:
            owner = row.pop("owner")
            if owner:
                line, column = owner.module.position(owner.leaf.start)
                entry = found.setdefault(owner.key, {"symbol": symbol(owner), "name": owner.name, "kind": owner.kind, "file": owner.module.path, "line": line, "column": column,
                                                     "text": text(owner.module, owner.leaf.start), "uses": []})
                entry["uses"].append({key: row[key] for key in ("line", "column", "use", "certain", "text")})
        result["callers"] = list(found.values())
    else:
        result["references"] = [{key: row[key] for key in row if key != "owner"} for row in rows]
    return {**result, "root": program.root, "skipped": skipped}


def text(module, start):
    """The line that holds a byte."""
    first = module.source.rfind(b"\n", 0, start) + 1
    last = module.source.find(b"\n", start)
    return module.source[first:last if last >= 0 else None].decode(errors="replace").strip()


def clean(line):
    return "".join(c if c.isprintable() else c.encode("unicode_escape", "surrogateescape").decode() if c == "\t" or not "\udc80" <= c <= "\udcff" else c for c in line)


def lines(args, result):
    """The report for people."""
    out = [f"{shown(result['file'])}:{result['line']}:{result['column']}: {result['kind']} {result['name']}: {result['text']}"]
    if args.callers:
        for row in result["callers"]:
            uses = {}
            for use in row["uses"]:
                uses.setdefault(VERBS[use["use"]] if use["certain"] else "may use it", []).append(f"{use['line']}:{use['column']}")
            told = "; ".join(f"{verb} at {', '.join(places)}" for verb, places in uses.items())
            out.append(f"{shown(row['file'])}:{row['line']}:{row['column']}: {row['name']} {told}")
        functions = sum(row["kind"] == "function" for row in result["callers"])
        types = len(result["callers"]) - functions
        told = " and ".join(f"{count} {name}{'s' * (count > 1)}" for count, name in ((functions, "function"), (types, "type")) if count)
        out.append(f"{told} {'uses' if functions + types == 1 else 'use'} it" if told else f"No function under {shown(result['root'])} uses it")
    else:
        for row in result["references"]:
            where = f" in {row['in']}" if row["in"] else ""
            out.append(f"{shown(row['file'])}:{row['line']}:{row['column']}: {row['use'] if row['certain'] else 'maybe'}{where}: {row['text']}")
        count, files = len(result["references"]), len({row["file"] for row in result["references"]})
        out.append(f"{count} {'reference' if count == 1 else 'references'} in {files} {'file' if files == 1 else 'files'}" if count
                   else f"No references under {shown(result['root'])}")
    return list(map(clean, out))


def report(args, result):
    sys.stdout.buffer.write(b"".join(os.fsencode(line) + b"\n" for line in lines(args, result)))
    for row in result["skipped"]:
        say(f"{shown(row['file'])}: not searched. {row['message']}")


def main():
    parser = argparse.ArgumentParser(prog="slop refs", description=__doc__)
    parser.add_argument("place", metavar="FILE[:LINE[:COLUMN]]", help="a file that declares or uses the name, or a place where it appears")
    parser.add_argument("--symbol", metavar="NAME", help="the name, or OWNER.NAME for a field, variant, parameter or local")
    parser.add_argument("--callers", action="store_true", help="list the functions that use it, and where they do")
    parser.add_argument("--root", metavar="DIR", help="the folder to search (default: the file's Git repository)")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to look in")
    parser.add_argument("--json", action="store_true", help="print the result, or the error, as JSON")
    args = parser.parse_args()
    gc.disable()
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        if sys.stdout is None:
            raise Problem("usage", "standard output must be open")
        result = refs(args)
    except Problem as problem:
        choices = problem.details.get("choices", ())
        if args.json or not choices:
            complain(args, problem, "refs")
        else:
            say(f"slop refs: {problem}")
            for row in choices:
                say(f"  {shown(row['file'])}:{row['line']}:{row['column']}\t{row['kind']} {row['symbol']}")
        return 2 if problem.code == "usage" else 1
    except OSError as error:
        complain(args, Problem("not_readable", f"{error.filename}: {error.strerror}" if error.filename else str(error)), "refs")
        return 1
    try:
        if args.json:
            print(json.dumps(result, separators=(",", ":")))
        else:
            report(args, result)
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        return 141
    except OSError as error:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        say(f"slop refs: the report could not be written: {error.strerror}")
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
