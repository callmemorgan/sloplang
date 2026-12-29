"""Build or recheck a verified Slop shared library on Linux x86-64 or macOS arm64."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import verified
from tools.certify import checked_source


def wrappers(code, spec):
    from lab import elf_library, native_proof, x86_proof

    if native_proof.apple_arm64():
        # Use Clang's overflow builtins for arm64. The portable signed
        # multiply checks can leave out-of-line calls to division helpers.
        # Keep the trap-only runtime and the same checked Slop definitions.
        code = code.replace(b'#include "integers.h"\n', b'#undef SLOP_VERIFIED_LIBRARY\n'
                            b'#include "integers.h"\n#define SLOP_VERIFIED_LIBRARY 1\n')
        from lab import arm64_proof
        return arm64_proof.wrappers(native_proof.inline_functions(code), spec)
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


def validate(command, report, spec, path, *, destination=None):
    from lab import native_proof

    verified.confirm(command, report["revision"])
    if not path.is_file() or path.is_symlink() or path.stat().st_size > native_proof.MAX_SIZE:
        raise verified.Failure("code_format", "expected a regular library file of at most 1 MiB")
    raw = path.read_bytes()
    if native_proof.apple_arm64():
        from lab import arm64_proof
        report["executable_proof"] = arm64_proof.validate(raw, spec, filename=os.fsencode((destination or path).name))
    else:
        from lab import x86_proof
        report["executable_proof"] = x86_proof.validate(raw, spec)
    verified.confirm(command, report["revision"], report)
    if path.is_symlink() or path.read_bytes() != raw:
        raise verified.Failure("stale_context", "library changed during validation")
    verified.confirm_proof(report)
    report["executable_sha256"] = sha256(raw).hexdigest()


def build(source, names, *, compiler, root=None, std_root=None, output=None, recheck=None, cc=None,
          proof=None, no_z3=False):
    if (output is None) == (recheck is None):
        raise ValueError("choose exactly one output or library to recheck")
    if not names or any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", n) or n == "main" for n in names):
        raise verified.Failure("code_export", "expected at least one public Slop function name")
    command = verified.command_for(compiler, ROOT, source.absolute(), root, std_root, subject=names[0])
    code, report, program = checked_source(command, library=True, proof=proof, no_z3=no_z3)
    from lab import codeproof, native_proof

    if not native_proof.supported(report["usize_bits"]):
        raise verified.Failure("code_profile", "native libraries require Linux x86-64 or macOS arm64")
    if native_proof.apple_arm64():
        from lab import arm64_proof
        spec = arm64_proof.library_profile(program, names)
    else:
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
        apple = native_proof.apple_arm64()
        candidate = Path(tmp) / ("library.dylib" if apple else "library.so")
        unit = Path(tmp) / "library.c"
        # For standard input a compiler prefers a system.h in the current directory over the trusted one.
        unit.write_bytes(code)
        if apple:
            # Prefer integer divide instructions and keep each function self-contained.
            flags = ["-Oz", "-mno-outline", "-dynamiclib", "-fno-stack-protector",
                     "-Wl,-dead_strip,-no_compact_unwind",
                     "-Xlinker", "-install_name", "-Xlinker", "@loader_path/" + output.name]
        else:
            # The checked ELF profile has no relocations to bind. Zig otherwise
            # adds BIND_NOW tags and saves a frame pointer even for leaf functions.
            flags = ["-O3", "-fPIC", "-shared", "-ffunction-sections", "-fdata-sections", "-fomit-frame-pointer",
                     "-nostdlib", "-s", "-Wl,--hash-style=sysv,--gc-sections,--build-id=none,-z,defs,-z,lazy,-e,0",
                     "-Xlinker", "-T", "-Xlinker", ROOT / "tools/library.ld"]
        cc = cc or os.environ.get("CC") or "cc"
        # An explicit path may itself contain spaces. Never run CC through a shell.
        driver = [cc] if shutil.which(cc) else shlex.split(os.fspath(cc))
        if not driver:
            raise ValueError("expected a compiler in CC")
        env = {"ZIG_LOCAL_CACHE_DIR": str(Path(tmp).absolute() / "cache"), **os.environ}
        subprocess.run([*driver, "-std=c11", *flags,
                        "-fno-asynchronous-unwind-tables", "-I", ROOT / "bootstrap",
                        unit, "-o", candidate], stdin=subprocess.DEVNULL, check=True, env=env)
        validate(command, report, spec, candidate, destination=output)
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
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("-o", "--output", type=Path, help="destination for the checked shared library")
    dest.add_argument("--recheck", type=Path, metavar="LIBRARY",
                      help="check a saved library against the source without loading it")
    args = verified.parse_build_args(parser)
    try:
        report = build(args.file, args.export, root=args.root, std_root=args.std_root,
                       compiler=os.environ.get("SLOPC") or ROOT / "build/slopc",
                       output=args.output, recheck=args.recheck, proof=args.proof, no_z3=args.no_z3)
        verified.human(verified.describe(report, args.json), sys.stdout)
    except verified.Failure as exc:
        return verified.diagnose(exc, args.json)
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode > 0 else 1
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError) as exc:
        return verified.diagnose(verified.Failure("code_input", f"cannot check this library. {exc}", 2),
                                 args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
