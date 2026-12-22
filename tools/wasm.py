"""Compile one Slop program and its imports to a WASI Preview 1 command."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
TARGET = "wasm32-wasi"

if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import verified


def build(source, output, *, root, compiler, zig, std_root=None, verify=True, as_json=False):
    if output.suffix == ".slop" or source.resolve() == output.resolve():
        raise ValueError("refusing to replace Slop source with a WebAssembly module")

    if verify:
        command = verified.command_for(compiler, ROOT, source.absolute(), root, std_root, TARGET)
        code, report = verified.prove(command)
        verified.check_destination(report, output)
    else:
        command = [compiler, "--target", TARGET, "--file", source.absolute(), "--no-verify"]
        if as_json:
            command.append("--json")
        if root is not None:
            command.extend(["--root", root.absolute()])
        if std_root is not None:
            command.extend(["--std-root", std_root.absolute()])
        code = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True).stdout
        report = {"verification": "disabled", "target": TARGET}

    # Keep the last good module on proof, compiler or linker failure.
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".slop-wasm-") as tmp:
        candidate = Path(tmp) / "program.wasm"
        subprocess.run([zig, "cc", "-target", TARGET, "-std=c11", "-O2", "-s",
                        "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", candidate],
                       input=code, check=True)
        with candidate.open("rb") as stream:
            if stream.read(8) != b"\0asm\x01\0\0\0":
                raise ValueError("the linker did not write a WebAssembly module")
        if verify:
            report["executable_sha256"] = sha256(candidate.read_bytes()).hexdigest()
            verified.confirm(command, report["revision"], storage=report.get("storage"), output=report.get("output"))
            verified.check_destination(report, output)
        os.replace(candidate, output)
    return report


def main():
    parser = argparse.ArgumentParser(prog="slop wasm", description=__doc__, allow_abbrev=False)
    parser.add_argument("file", type=Path, help="entry .slop file")
    parser.add_argument("--root", type=Path, help="module root (default: entry file's directory)")
    parser.add_argument("--std-root", type=Path, help="trusted std directory")
    parser.add_argument("--compiler", default=os.environ.get("SLOPC", ROOT / "build/slopc"),
                        help="path to slopc (default: SLOPC or build/slopc)")
    parser.add_argument("--zig", default=os.environ.get("ZIG", "zig"),
                        help="path to Zig with WASI support (default: ZIG or zig on PATH)")
    parser.add_argument("-o", "--output", type=Path, help="output path (default: NAME.wasm in cwd)")
    parser.add_argument("--json", action="store_true", help="print a machine-readable build report")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify", dest="policy", action="append_const", const=True,
                       help="verify the source for the 32-bit target (default)")
    group.add_argument("--no-verify", dest="policy", action="append_const", const=False,
                       help="build without a source proof")
    args = parser.parse_args()
    if args.policy and len(args.policy) > 1:
        parser.error("choose one verification option")
    verify = args.policy != [False]
    try:
        output = args.output or Path(args.file.name).with_suffix(".wasm")
        report = build(args.file, output, root=args.root, compiler=args.compiler, zig=args.zig,
                       std_root=args.std_root, verify=verify, as_json=args.json)
        if verify:
            print(verified.describe(report, args.json))
        elif args.json:
            print(json.dumps(report))
        else:
            print("verification disabled (--no-verify)")
    except verified.Failure as exc:
        return verified.diagnose(exc, args.json)
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode > 0 else 1
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError) as exc:
        print(f"slop wasm: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
