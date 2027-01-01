"""Preview a function signature or save the exact edits checked by Focus."""

import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

from fmt import Failed, discard, stage
from names import CLAUSES, Problem, Program
from rename import ROOT, complain, deliver, held, shown, swap

if os.name == "nt":
    from lab import win_files


def request(command, args, source=None):
    """Forward compiler diagnostics without losing spans, proof details or witnesses."""
    done = subprocess.run(command, input=source, capture_output=True)
    if done.returncode:
        if args.json:
            sys.stderr.buffer.write(done.stderr)
        else:
            try:
                row = json.loads(done.stderr)
                print(f"slop focus: {row['message']}", file=sys.stderr)
            except (ValueError, KeyError):
                sys.stderr.buffer.write(done.stderr)
        sys.exit(done.returncode if done.returncode > 0 else 1)
    if done.stderr:
        sys.stderr.buffer.write(done.stderr)
    return json.loads(done.stdout)


def function(program, source, name, path, *, proposed=False):
    """Locate the header with the compiler's parser, keeping contracts and the body intact."""
    root = program.tree(source, path)[0]
    for outer in root.kids:
        node = outer.kids[0] if outer.kind == "public" else outer
        if node.kind == "function" and node.kids[0].text == name:
            last = next(part for part in reversed(node.kids[:-1]) if part.kind not in CLAUSES)
            if proposed and (len(root.kids) != 1 or node.start or last != node.kids[-2] or last.end != len(source) - len(b" = ()")):
                break
            return node.start, last.end
    raise Problem("invalid_signature", f"expected one signature for fn {name}, without a contract or body")


def signature(args, compiler, paths, view):
    path = os.path.realpath(args.file)
    source = Path(path).read_bytes()
    program = Program(compiler, os.path.dirname(path), args.std_root)
    first, end = function(program, source, args.name, path)
    header = args.signature.strip().encode()
    # A public declaration stays public. The existing pub is outside the function node.
    if header.startswith(b"pub fn "):
        header = header[4:]
    function(program, header + b" = ()", args.name, path, proposed=True)
    after = source[:first] + header + source[end:]
    command = [compiler, "--project", str(ROOT), "--focus", args.name, *paths, "--overlay-stdin", "--checked", "--json"]
    if args.no_verify:
        command.append("--no-verify")
    # As in Program.accepts, a library needs a temporary entry point for
    # the compiler. Only the user's declaration goes into the preview.
    root = program.tree(source, path)[0]
    nodes = (item.kids[0] if item.kind == "public" else item for item in root.kids)
    has_main = any(node.kind == "function" and node.kids[0].text == "main" for node in nodes)
    checked = request(command, args, after if has_main else after + b"\nfn main()->Unit = ()\n")
    edit = {"start": first, "end": end, "text": header.decode()}
    return {"version": 1, "file": path, "checked": args.name, "revision": view["revision"], "edits": [edit],
            "instances": checked["instances"], "body_checked": bool(checked["instances"])}, after


def save(args, result, confirm, preview):
    """Only publish after every edit is staged and the compiler has confirmed the revision."""
    if result.get("body_checked") is False:
        raise Problem("not_editable", "the compiler did not check this generic body")
    root = Path(args.root or Path(args.file).parent).resolve()
    known, changed, limits = {}, {}, {}
    for edit in reversed(result["edits"]):
        path = Path(edit.get("file") or result["file"])
        if not path.is_absolute() or not path.is_relative_to(root) or path.resolve() != path or path.suffix != ".slop":
            raise Problem("not_editable", f"cannot save outside the project or through a link: {path}")
        if path not in known:
            meta = path.lstat()
            if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
                raise Problem("not_editable", f"expected a regular file with one link: {path}")
            known[path] = changed[path] = path.read_bytes()
            limits[path] = len(known[path])
        first, end = edit["start"], edit["end"]
        if not 0 <= first <= end <= limits[path]:
            raise Problem("stale_context", f"the edits no longer fit {path}")
        limits[path] = first
        changed[path] = changed[path][:first] + edit["text"].encode() + changed[path][end:]
    if not changed:
        raise Problem("usage", "--save requires an edit")
    if preview is not None and changed[Path(result["file"])] != preview:
        raise Problem("stale_context", "the source or a dependency changed during the edit")
    staged, kept = {}, {}
    try:
        for path, source in changed.items():
            staged[path] = stage(path, source, ".slop-focus-")
            kept[path] = stage(path, known[path], ".slop-focus-")
        confirm()
        with held():
            swap(staged, kept, known, changed)
    finally:
        for item in (*staged.values(), *kept.values()):
            discard(item)
    result["saved"] = [str(path) for path in sorted(changed)]


def edit(args):
    compiler = os.environ["SLOP_FOCUS_EXE"]
    if args.save and os.name == "nt":
        win_files.unlinked(args.file)
    if args.save and Path(args.file).is_symlink():
        raise Problem("not_editable", f"cannot save through a link: {args.file}")
    paths = ["--file", args.file]
    if args.root:
        paths += ["--root", args.root]
    if args.std_root:
        paths += ["--std-root", args.std_root]
    base = [*paths, "--json"]
    if args.use:
        base += ["--import", args.use]
    native = [compiler, "--project", str(ROOT), "--focus", args.name]
    view_command = [*native, *base, *(["--matches"] if args.add_case else [])]
    view = request(view_command, args)
    revision = view["revision"]
    if args.against is not None and args.against != revision:
        raise Problem("stale_context", "the source or a dependency changed after this revision")

    def confirm():
        if request(view_command, args)["revision"] != revision:
            raise Problem("stale_context", "the source or a dependency changed during the edit")

    after = None
    if args.signature is not None:
        result, after = signature(args, compiler, paths, view)
    else:
        launcher = os.environ["SLOP_LAUNCHER"] if os.name == "nt" else ROOT / "slop"
        command = [launcher, "focus", args.name] if args.prove else native
        command += [*base, "--against", revision, "--preview"]
        for option in ("body", "add_case", "bind", "arm", "append_main", "cache_dir"):
            if (value := getattr(args, option)) is not None:
                command += ["--" + option.replace("_", "-"), value]
        for option in ("replace", "range"):
            if values := getattr(args, option):
                command += ["--" + option, *values]
        for pair in args.arm_at:
            command += ["--arm-at", *pair]
        for option in ("patch", "prove", "no_z3", "no_verify", "outcomes", "cache_stats"):
            if getattr(args, option):
                command += ["--" + option.replace("_", "-")]
        result = request(command, args)
        if result["revision"] != revision:
            raise Problem("stale_context", "the source or a dependency changed during the edit")
    if args.save:
        save(args, result, confirm, after)
    else:
        confirm()
    if args.json:
        return deliver("focus", args, result, None)
    if args.save:
        for path in result["saved"]:
            print(f"Saved {shown(path)}")
    else:
        sys.stdout.buffer.write(after)


def main():
    parser = argparse.ArgumentParser(prog="slop focus", description=__doc__, allow_abbrev=False)
    parser.add_argument("name")
    parser.add_argument("--file", required=True)
    for key in ("root", "std-root", "against", "bind", "arm", "append-main", "cache-dir"):
        parser.add_argument("--" + key)
    parser.add_argument("--import", dest="use")
    parser.add_argument("--arm-at", nargs=2, action="append", default=[])
    method = parser.add_mutually_exclusive_group(required=True)
    for key, count in (("signature", None), ("body", None), ("replace", 2), ("range", 3), ("add-case", None)):
        method.add_argument("--" + key, nargs=count)
    method.add_argument("--patch", action="store_true")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--preview", action="store_true")
    output.add_argument("--save", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prove", action="store_true")
    mode.add_argument("--no-verify", action="store_true")
    parser.add_argument("--no-z3", action="store_true")
    parser.add_argument("--cache-stats", action="store_true")
    parser.add_argument("--outcomes", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.signature is not None and (args.prove or args.use):
        parser.error("--signature cannot be combined with --prove or --import")
    if args.add_case is not None and args.prove:
        parser.error("--add-case cannot be combined with --prove")
    if not args.add_case and (args.arm or args.arm_at or args.append_main or args.bind):
        parser.error("--arm, --arm-at, --append-main and --bind require --add-case")
    if (args.range or args.arm_at) and not args.against:
        parser.error("--range and --arm-at require --against")
    if args.no_z3 and not args.prove:
        parser.error("--no-z3 requires --prove")
    if (args.cache_dir is not None or args.cache_stats) and not args.prove:
        parser.error("--cache-dir and --cache-stats require --prove")
    if args.outcomes and not args.prove:
        parser.error("--outcomes requires --prove")
    if args.outcomes and not args.json:
        parser.error("--outcomes requires --json with --save")
    if not args.save and args.signature is None:
        parser.error("expected --save or --signature")
    try:
        return edit(args)
    except Problem as error:
        complain(args, error, "focus")
        return 2 if error.code == "usage" else 1
    except (Failed, OSError, ValueError) as error:
        complain(args, Problem("not_editable", str(error)), "focus")
        return 1


if __name__ == "__main__":
    sys.exit(main())
