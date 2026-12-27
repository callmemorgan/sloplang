"""Compare public Slop signatures and command-line options."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT / "tools"))
    import names
else:
    from . import names


def checkout(root):
    yield "slop", (root / "slop").read_bytes()
    for path in sorted((root / "std").rglob("*.slop")):
        yield path.relative_to(root).as_posix(), path.read_bytes()


def revision(root, ref):
    """Read just the blobs we need. Never run an old launcher or write an old tree."""
    def git(*args):
        result = subprocess.run(["git", "-C", root, *args], capture_output=True)
        if result.returncode:
            raise ValueError(result.stderr.decode(errors="replace").strip() or f"cannot read {ref}")
        return result.stdout

    tree = git("rev-parse", "--verify", "--end-of-options", ref + "^{tree}").decode().strip()
    for entry in git("ls-tree", "-rz", "--full-tree", tree, "--", "slop", "std").split(b"\0"):
        if not entry:
            continue
        fields, path = entry.decode().split("\t", 1)
        mode, kind, oid = fields.split()
        if path == "slop" or path.startswith("std/") and path.endswith(".slop"):
            if kind != "blob" or mode == "120000":
                raise ValueError(f"{ref} has no regular file at {path}")
            yield path, git("cat-file", "blob", oid)


# Use the parser's declaration and clause boundaries. Ignore layout inside
# them, keeping string contents (even embedded //) and adjacent words intact.
TOKEN = re.compile(rb'"(?:\\.|[^"\\])*"|//[^\r\n]*|\w+|[^\s\w]')


def canonical(data, start, end, replacements):
    words = []
    for match in TOKEN.finditer(data, start, end):
        if match.start() < start:
            continue
        token = match[0]
        if token.startswith(b"//"):
            continue
        if match.start() in replacements:
            start, token = replacements[match.start()]
        if words and (token in (b"requires", b"ensures", b"decreases", b"where")
                      or re.match(rb'\w|"', token) and re.search(rb'\w$|"$', words[-1])):
            words.append(b" ")
        words.append(token)
    return b"".join(words).decode()


def normalized(program, module):
    """A public type is identified by its module as well as its spelling.
    Resolve only signatures, without loading any dependencies from disk."""
    replacements, imports = {}, {}
    names.declare(program, module)
    for node in module.root.kids:
        if node.kind == "use":
            path = ".".join(n.text for n in node.kids[0].kids)
            for leaf in node.kids[1:]:
                item = names.Binding("import", module, leaf)
                module.types[leaf.text] = item
                imports[item] = f"{path}.{leaf.text}".encode()
    names.signatures(program, module)
    for leaf, item in zip(module.names, module.table):
        if item in imports:
            replacements[leaf.start] = leaf.end, imports[item]
    for node, public in module.declarations():
        if public and node.kind in names.CALLBACKS | {"function"}:
            for kid in node.kids:
                if kid.kind == "effects":
                    effects = ",".join(sorted(leaf.text for leaf in kid.kids))
                    replacements[kid.start] = kid.end, ("!{" + effects + "}").encode()
    return replacements


def library(program, path, data):
    name = path[:-5].replace("/", ".")
    yield "module " + name, ""
    module = names.Module(path, path, data, program.tree(data, path), None)
    replacements = normalized(program, module)

    def signature(first, last):
        return canonical(data, first.start, last.end, replacements)

    for outer in module.root.kids:
        if outer.kind != "public":
            continue
        node, = outer.kids
        qualified = name + "." + node.kids[0].text
        if node.kind == "function":
            # A grouped body may start after its opening parenthesis.
            yield "fn " + qualified, signature(outer, node.kids[-2])
        elif node.kind in names.CALLBACKS:
            yield "type " + qualified, signature(outer, node)
        else:
            # Read-only fields of a private record are public. An opaque
            # record can change its entire representation without an API change.
            head = node.kids[1] if node.kids[1].kind == "generics" else node.kids[0]
            declaration = signature(outer, head) + " = " + {
                "record": "record", "private_record": "private record",
                "opaque_record": "opaque", "tags": "union",
            }[node.kind]
            if node.kids[-1].kind == "where":
                declaration += " " + signature(node.kids[-1], node)
            yield "type " + qualified, declaration
            if node.kind != "opaque_record":
                members = (n for n in node.kids if n.kind in ("field_decl", "variant"))
                for index, member in enumerate(members, 1):
                    kind = "field" if member.kind == "field_decl" else "variant"
                    yield f"{kind} {qualified}.{member.kids[0].text}", f"{index} " + signature(member, member)


def commands(script):
    """Parse the launcher's quoted usage lines, including continuations and aliases."""
    help_text = script.decode().partition("print_help() {")[2].partition("\n}")[0]
    uses, current = {}, None
    for line in shlex.split(help_text.replace("\\\n", " ")):
        if line.startswith(("usage: slop ", "       slop ")):
            names, _, rest = line.split("slop ", 1)[1].partition(" ")
            current = names.split("|")
            for name in current:
                uses.setdefault(name, []).append(rest)
        elif current and line.startswith(" "):
            for name in current:
                uses[name][-1] += " " + line.strip()
        else:
            current = None
    if not uses:
        raise ValueError("cannot find slop command usage")
    flag = r"(?<![\w-])--?[a-z][a-z0-9-]*"
    advertised = set()
    for name, forms in uses.items():
        signature = " | ".join(sorted({" ".join(form.split()) for form in forms}))
        yield "command " + name, signature
        for option in sorted(set(re.findall(flag, signature))):
            advertised.add(option)
            yield f"flag {name} {option}", ""
    # Some shared options, such as --cache-dir, only appear in the prose.
    for option in sorted(set(re.findall(flag, help_text)) - advertised - set(uses)):
        yield "flag " + option, ""


def snapshot(files):
    program = names.Program(os.getenv("SLOPC") or ROOT / "build/slopc", str(ROOT), str(ROOT / "std"))
    entries = {}
    for path, data in files:
        for key, signature in commands(data) if path == "slop" else library(program, path, data):
            if key in entries:
                raise ValueError(f"duplicate API entry {key}")
            entries[key] = signature
    if not any(k.startswith("command ") for k in entries) or not any(k.startswith("module ") for k in entries):
        raise ValueError("expected slop and std/**/*.slop")
    return {"schema_version": 1, "signatures": dict(sorted(entries.items()))}


HEADER = "Slop API v1"


def read_snapshot(path):
    text = path.read_text(encoding="utf-8")
    if text.startswith(HEADER + "\n"):
        entries = {}
        for line in text.splitlines()[1:]:
            key, _, signature = line.partition("\t")
            if not key or key in entries:
                raise ValueError(f"invalid entry in {path}")
            entries[key] = signature
        return entries
    data = json.loads(text)
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or not isinstance(data.get("signatures"), dict)
            or not all(isinstance(s, str) for s in data["signatures"].values())):
        raise ValueError(f"invalid API snapshot {path}")
    return data["signatures"]


def diff(old, new):
    return {
        "schema_version": 1,
        "added": {k: new[k] for k in sorted(new.keys() - old.keys())},
        "removed": {k: old[k] for k in sorted(old.keys() - new.keys())},
        "changed": {k: {"before": old[k], "after": new[k]} for k in sorted(old.keys() & new.keys())
                    if old[k] != new[k]},
    }


def render(data):
    def entry(key, signature):
        return key + ("\t" + signature if signature else "")

    if "signatures" in data:
        yield HEADER
        for key, value in data["signatures"].items():
            yield entry(key, value)
        return
    yield "Slop API diff" + (f" {data['from']}..{data['to']}" if "from" in data else "")
    for name, sign in (("added", "+"), ("removed", "-"), ("changed", "~")):
        yield f"\n{name.title()} ({len(data[name])})"
        for key, value in data[name].items():
            if name == "changed":
                yield f"~ {key}"
                yield "  - " + value["before"]
                yield "  + " + value["after"]
            else:
                yield sign + " " + entry(key, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    current = modes.add_parser("snapshot", help="list the public API in a checkout")
    saved = modes.add_parser("diff", help="compare two saved snapshots")
    history = modes.add_parser("git-diff", help="compare two Git revisions without checking them out")
    saved.add_argument("OLD", type=Path)
    saved.add_argument("NEW", type=Path)
    history.add_argument("--from", dest="start", required=True)
    history.add_argument("--to", required=True)
    for sub in (current, history):
        sub.add_argument("--root", type=Path, default=ROOT, metavar="DIR", help="checkout to read")
    for sub in (current, saved, history):
        sub.add_argument("--json", action="store_true", help="print JSON instead of text")
        sub.add_argument("-o", type=Path, metavar="FILE", help="write the result to a file")
    args = parser.parse_args()
    try:
        if args.mode == "snapshot":
            data = snapshot(checkout(args.root))
        elif args.mode == "diff":
            data = diff(read_snapshot(args.OLD), read_snapshot(args.NEW))
        else:
            data = diff(*(snapshot(revision(args.root, ref))["signatures"] for ref in (args.start, args.to)))
            data.update({"from": args.start, "to": args.to})
        result = (json.dumps(data, indent=2, sort_keys=True) if args.json else "\n".join(render(data))) + "\n"
        if args.o:
            args.o.write_text(result, encoding="utf-8")
        else:
            sys.stdout.write(result)
    except (OSError, ValueError, names.Problem) as error:
        path = error.module.path + ": " if isinstance(error, names.Problem) and error.module else ""
        parser.error(path + str(error))


if __name__ == "__main__":
    main()
