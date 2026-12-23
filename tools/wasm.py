"""Build a WASI Preview 1 command or a verified WebAssembly library."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
TARGET = "wasm32-wasi"
# Unrolling a loop of unknown length hides its invariant, and a jump table
# needs a data section. Loops with a small fixed count can still disappear.
PLAIN = ("-fno-jump-tables", "-mllvm", "-unroll-runtime=false", "-mllvm", "-unroll-allow-partial=false")

if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import verified


def standalone(code, spec):
    """Expose the requested functions and add a freestanding entry for commands."""
    from lab import codeproof

    lines = ['#undef main']
    if not spec.library:
        lines.extend((
            '__attribute__((import_module("wasi_snapshot_preview1"), import_name("proc_exit"), noreturn))',
            'void slop_code_exit(uint32_t status);',
            '__attribute__((export_name("_start"))) void slop_command(void) {',
        ))
        if spec.program.functions["main"].result == "Unit":
            lines.append("    sl_main();")
        else:
            lines.extend(("    uint32_t status = sl_main() % 256u;", "    if (status) slop_code_exit(status);"))
        lines.append("}")
    for i, (name, fn) in enumerate(spec.exports.items()):
        inputs, (width,) = spec.signature(name)
        params = ", ".join(f"uint{bits}_t a{j}" for j, bits in enumerate(inputs)) or "void"
        lines.extend((f'__attribute__((export_name("{name}")))', f'uint{width}_t slop_export_{i}({params}) {{'))
        args = []
        words = iter(f"a{j}" for j in range(len(inputs)))
        for _, ty, mode in fn.params:
            word = next(words)
            if codeproof.byte_slice(ty, mode):
                # Refuse a range that leaves memory before touching any byte.
                # Use 64 bits, since both a sum and a full memory pass 2**32.
                size = next(words)
                lines.append(f"    if ((uint64_t){word} + {size} > (uint64_t)__builtin_wasm_memory_size(0) * "
                             f"{codeproof.PAGE}u) __builtin_trap();")
                word = f"((Bytes){{(const uint8_t *)(uintptr_t){word}, {size}}})"
            args.append(word)
        lines.extend((f'    return sl_{fn.symbol}({", ".join(args)});', '}'))
    prefix = b"#define SLOP_WASM_STANDALONE 1\n#define main slop_hosted_entry\n"
    return prefix + code + ("\n".join(lines) + "\n").encode()


def compile_module(zig, code, candidate, standalone_code):
    flags = [zig, "cc", "-target", TARGET]
    cc = [*flags, "-std=c11", "-O2", "-I", ROOT / "bootstrap", "-x", "c", "-"]
    if standalone_code:
        # Use the ordinary C headers at compile time. A separate link
        # discards the hosted main and all unused runtime services.
        obj = candidate.with_suffix(".o")
        subprocess.run([*cc, *PLAIN, "-c", "-o", obj], input=code, check=True)
        link = subprocess.run([*flags, "-nostdlib", "-Wl,--no-entry,-z,stack-size=65536",
                               "-s", obj, "-o", candidate], stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if missing := sorted(set(re.findall(rb"undefined symbol: (\w+)", link.stderr))):
            raise verified.Failure("code_link", f"the linked code needs {b', '.join(missing).decode()} from the C library, "
                                   "which this checker cannot follow. Compare or search the bytes in a loop")
        sys.stderr.buffer.write(link.stderr)
        link.check_returncode()
    else:
        subprocess.run([*cc, "-s", "-o", candidate], input=code, check=True)


def confirm(command, report, path, spec):
    if not path.is_file() or path.is_symlink():
        raise verified.Failure("code_format", "expected a regular WebAssembly file")
    if spec:
        from lab import wasm_binary, wasm_proof
        if path.stat().st_size > wasm_binary.MAX_SIZE:
            raise verified.Failure("code_format", "module exceeds the code proof size limit")
    raw = path.read_bytes()
    report["executable_sha256"] = sha256(raw).hexdigest()
    if spec:
        verified.confirm(command, report["revision"])
        report["executable_proof"] = wasm_proof.validate(raw, spec)
        if path.is_symlink() or path.read_bytes() != raw:
            raise verified.Failure("stale_context", "WebAssembly file changed during validation")
    elif not raw.startswith(b"\0asm\x01\0\0\0"):
        raise ValueError("the linker did not write a WebAssembly module")
    verified.confirm(command, report["revision"], storage=report.get("storage"), output=report.get("output"))
    verified.confirm_proof(report)


def build(source, output, *, root, compiler, zig, std_root=None, verify=True, as_json=False,
          exports=(), require_code=False, recheck=None, proof=None, no_z3=False, library=None):
    if not verify and (library is not None or exports or require_code or recheck is not None
                       or proof is not None or no_z3):
        raise ValueError("code proofs and exports require source verification")
    if recheck is None and (output.suffix == ".slop" or source.resolve() == output.resolve()):
        raise ValueError("refusing to replace Slop source with a WebAssembly module")

    spec = None
    if verify:
        from lab import codeproof

        if library is not None:
            codeproof.check_export_name(library)
        command = verified.command_for(compiler, ROOT, source.absolute(), root, std_root, TARGET,
                                       subject=library or "main")
        code, report, program = verified.build_unit(command, library=library is not None, proof=proof, no_z3=no_z3)
        if library is not None:
            spec = codeproof.library_profile(program, (library, *exports), wasm=True)
            report["artifact"] = "wasm_library"
        else:
            spec = codeproof.profile(program, exports, required=require_code or recheck is not None, wasm=True)
        if recheck is not None:
            # This invocation has no evidence of which C (if any) produced
            # a saved module. Report only identities we actually checked.
            del report["c_sha256"]
            confirm(command, report, recheck, spec)
            report["rechecked"] = str(recheck)
            return report
        if spec:
            code = standalone(code, spec)
            report["c_sha256"] = sha256(code).hexdigest()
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
        compile_module(zig, code, candidate, spec is not None)
        if verify:
            confirm(command, report, candidate, spec)
            verified.check_destination(report, output)
        else:
            with candidate.open("rb") as stream:
                if stream.read(8) != b"\0asm\x01\0\0\0":
                    raise ValueError("the linker did not write a WebAssembly module")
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
    dest = parser.add_mutually_exclusive_group()
    dest.add_argument("-o", "--output", type=Path, help="output path (default: NAME.wasm in cwd)")
    dest.add_argument("--recheck", type=Path, metavar="MODULE",
                      help="prove a saved module against this source without running it or invoking Zig")
    parser.add_argument("--require-code-proof", action="store_true",
                        help="fail unless Slop can prove the linked command's behavior")
    parser.add_argument("--library", action="append", metavar="NAME",
                        help="prove a library with NAME as its first export, no main needed")
    parser.add_argument("--export", action="append", default=[], metavar="NAME",
                        help="export a public function of scalars and byte slices and prove its instructions")
    parser.add_argument("--json", action="store_true", help="print a machine-readable build report")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify", dest="policy", action="append_const", const=True,
                       help="verify the source for the 32-bit target (default)")
    group.add_argument("--no-verify", dest="policy", action="append_const", const=False,
                       help="build without a source proof")
    args = verified.parse_build_args(parser)
    if args.policy and len(args.policy) > 1:
        parser.error("choose one verification option")
    verify = args.policy != [False]
    if args.library and (len(args.library) != 1 or not verify):
        parser.error("use --library once with verification enabled")
    if (args.proof or args.no_z3) and not verify:
        parser.error("a source proof cannot be combined with --no-verify")
    try:
        output = args.output or Path(args.file.name).with_suffix(".wasm")
        report = build(args.file, output, root=args.root, compiler=args.compiler, zig=args.zig,
                       std_root=args.std_root, verify=verify, as_json=args.json, exports=args.export,
                       require_code=args.require_code_proof, recheck=args.recheck,
                       proof=args.proof, no_z3=args.no_z3, library=args.library[0] if args.library else None)
        if verify:
            print(verified.describe(report, args.json))
        elif args.json:
            print(json.dumps(report))
        else:
            print("verification disabled (--no-verify)")
    except verified.Failure as exc:
        strict = args.library or args.export or args.recheck or args.require_code_proof or args.proof or args.no_z3
        return verified.diagnose(exc, args.json, allow_skip=not strict)
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode > 0 else 1
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError) as exc:
        print(f"slop wasm: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
