"""Build or recheck a verified Slop shared library for Linux x86-64."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import verified


def wrappers(code, spec):
    from lab import elf_library, native_proof, x86_proof

    lines = []
    for name, fn in spec.exports.items():
        inputs, (width,) = spec.signature(name)
        if len(inputs) > len(x86_proof.ARGUMENTS):
            raise verified.Failure("code_export", f"{name} has more than six arguments")
        params = ", ".join(f"uint{bits}_t a{i}" for i, bits in enumerate(inputs)) or "void"
        args = ", ".join(f"a{i}" for i in range(len(inputs)))
        lines.extend((f"uint{width}_t {elf_library.PREFIX}{name}({params}) {{",
                      f"    return sl_{fn.symbol}({args});", "}"))
    return (b"#define SLOP_VERIFIED_LIBRARY 1\n" + native_proof.inline_functions(code)
            + ("\n".join(lines) + "\n").encode())


def validate(command, report, spec, path):
    from lab import native_proof, x86_proof

    verified.confirm(command, report["revision"])
    if not path.is_file() or path.is_symlink() or path.stat().st_size > native_proof.MAX_SIZE:
        raise verified.Failure("code_format", "expected a regular library file of at most 1 MiB")
    raw = path.read_bytes()
    report["executable_proof"] = x86_proof.validate(raw, spec)
    verified.confirm(command, report["revision"], storage=report.get("storage"),
                     output=report.get("output"), parallel=report.get("parallel"))
    if path.is_symlink() or path.read_bytes() != raw:
        raise verified.Failure("stale_context", "library changed during validation")
    verified.confirm_proof(report)
    report["executable_sha256"] = sha256(raw).hexdigest()


def build(source, names, *, compiler, root=None, std_root=None, output=None, recheck=None, cc=None, proof=None):
    if (output is None) == (recheck is None):
        raise ValueError("choose exactly one output or library to recheck")
    if not names or any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", n) or n == "main" for n in names):
        raise verified.Failure("code_export", "expected at least one public Slop function name")
    command = verified.command_for(compiler, ROOT, source.absolute(), root, std_root, subject=names[0])
    if proof is not None:
        code, report, program = verified.replay_unit(command, proof, library=True)
    else:
        code, report, program = verified.prove_unit(command, library=True)
    from lab import codeproof, native_proof

    if not native_proof.supported(report["usize_bits"]):
        raise verified.Failure("code_profile", "native libraries require 64-bit Linux on x86-64")
    spec = codeproof.library_profile(program, names)
    report["artifact"] = "shared_library"
    if recheck is not None:
        del report["c_sha256"]
        validate(command, report, spec, recheck)
        report["rechecked"] = str(recheck)
        return report

    verified.check_destination(report, output)
    if output.suffix == ".slop":
        raise ValueError("refusing to replace Slop source with a library")
    code = wrappers(code, spec)
    report["c_sha256"] = sha256(code).hexdigest()
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".slop-lib-") as tmp:
        candidate = Path(tmp) / "library.so"
        subprocess.run([cc or os.environ.get("CC", "cc"), "-std=c11", "-O3", "-fPIC", "-shared",
                        "-ffunction-sections", "-fdata-sections", "-fno-asynchronous-unwind-tables",
                        "-nostdlib", "-s", "-Wl,--hash-style=sysv,--gc-sections,--build-id=none,-z,defs,-e,0",
                        "-Xlinker", "-T", "-Xlinker", ROOT / "tools/library.ld", "-I", ROOT / "bootstrap",
                        "-x", "c", "-", "-o", candidate], input=code, check=True)
        validate(command, report, spec, candidate)
        verified.check_destination(report, output)
        os.replace(candidate, output)
    return report


def main():
    parser = argparse.ArgumentParser(prog="slop lib", description=__doc__, allow_abbrev=False)
    parser.add_argument("file", type=Path, help="entry module, no main required")
    parser.add_argument("--root", type=Path, help="module root")
    parser.add_argument("--std-root", type=Path, help="trusted std directory")
    parser.add_argument("--export", action="append", required=True, metavar="NAME",
                        help="prove and expose a public scalar function in this module")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--proof", type=Path, metavar="FILE", action="append",
                        help="replay the certificate issued for the first exported name")
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("-o", "--output", type=Path, help="destination for the checked shared library")
    dest.add_argument("--recheck", type=Path, metavar="LIBRARY",
                      help="check a saved library against the source without loading it")
    args = parser.parse_args()
    if args.proof and len(args.proof) != 1:
        parser.error("choose one proof file")
    try:
        report = build(args.file, args.export, root=args.root, std_root=args.std_root,
                       compiler=os.environ.get("SLOPC", ROOT / "build/slopc"),
                       output=args.output, recheck=args.recheck, proof=args.proof[0] if args.proof else None)
        print(verified.describe(report, args.json))
    except verified.Failure as exc:
        return verified.diagnose(exc, args.json, allow_skip=False)
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode > 0 else 1
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError) as exc:
        return verified.diagnose(verified.Failure("code_input", f"cannot check this library. {exc}", 2),
                                 args.json, allow_skip=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
