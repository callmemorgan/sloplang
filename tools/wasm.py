"""Compile one Slop program and its imports to a WASI Preview 1 command."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
TARGET = "wasm32-wasi"


def build(source, output, *, root, compiler, zig, std_root=None):
    if output.suffix == ".slop" or source.resolve() == output.resolve():
        raise ValueError("refusing to replace Slop source with a WebAssembly module")

    # slopc resolves imports and validates types, effects and host services
    # for this target before Zig sees any C. Let both tools own stderr.
    command = [compiler, "--target", TARGET, "--file", source.absolute()]
    if root is not None:
        command.extend(["--root", root.absolute()])
    if std_root is not None:
        command.extend(["--std-root", std_root.absolute()])
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True)

    # Keep the last good module on a failed build, including linker failures.
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".slop-wasm-") as tmp:
        candidate = Path(tmp) / "program.wasm"
        subprocess.run([zig, "cc", "-target", TARGET, "-std=c11", "-O2", "-s",
                        "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", candidate],
                       input=result.stdout, check=True)
        with candidate.open("rb") as stream:
            if stream.read(8) != b"\0asm\x01\0\0\0":
                raise ValueError("the linker did not write a WebAssembly module")
        os.replace(candidate, output)


def main():
    parser = argparse.ArgumentParser(prog="slop wasm", description=__doc__)
    parser.add_argument("file", type=Path, help="entry .slop file")
    parser.add_argument("--root", type=Path, help="module root (default: entry file's directory)")
    parser.add_argument("--std-root", type=Path, help="trusted std directory")
    parser.add_argument("--compiler", default=os.environ.get("SLOPC", ROOT / "build/slopc"),
                        help="path to slopc (default: SLOPC or build/slopc)")
    parser.add_argument("--zig", default=os.environ.get("ZIG", "zig"),
                        help="path to Zig with WASI support (default: ZIG or zig on PATH)")
    parser.add_argument("-o", "--output", type=Path, help="output path (default: NAME.wasm in cwd)")
    args = parser.parse_args()
    try:
        output = args.output or Path(args.file.name).with_suffix(".wasm")
        build(args.file, output, root=args.root, compiler=args.compiler, zig=args.zig, std_root=args.std_root)
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode > 0 else 1
    except (OSError, ValueError) as exc:
        print(f"slop wasm: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
