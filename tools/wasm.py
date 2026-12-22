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


def standalone(code, spec):
    """Supply a freestanding entry. Only bytes accepted by the decoder can be installed."""
    lines = [
        '#undef main',
        '__attribute__((import_module("wasi_snapshot_preview1"), import_name("proc_exit"), noreturn))',
        'void slop_code_exit(uint32_t status);',
        '__attribute__((export_name("_start"))) void slop_command(void) {',
    ]
    if spec.program.functions["main"].result == "Unit":
        lines.append("    sl_main();")
    else:
        lines.extend(("    uint32_t status = sl_main() % 256u;", "    if (status) slop_code_exit(status);"))
    lines.append("}")
    for i, (name, fn) in enumerate(spec.exports.items()):
        inputs, (width,) = spec.signature(name)
        params = ", ".join(f"uint{bits}_t a{j}" for j, bits in enumerate(inputs)) or "void"
        args = ", ".join(f"a{j}" for j in range(len(inputs)))
        lines.extend((f'__attribute__((export_name("{name}")))',
                      f'uint{width}_t slop_export_{i}({params}) {{',
                      f'    return sl_{fn.symbol}({args});', '}'))
    prefix = b"#define SLOP_WASM_STANDALONE 1\n#define main slop_hosted_entry\n"
    return prefix + code + ("\n".join(lines) + "\n").encode()


def compile_module(zig, code, candidate, standalone_code):
    flags = [zig, "cc", "-target", TARGET]
    cc = [*flags, "-std=c11", "-O2", "-I", ROOT / "bootstrap", "-x", "c", "-"]
    if standalone_code:
        # Use the ordinary C headers at compile time. A separate link
        # discards the hosted main and all unused runtime services.
        obj = candidate.with_suffix(".o")
        subprocess.run([*cc, "-c", "-o", obj], input=code, check=True)
        subprocess.run([*flags, "-nostdlib", "-Wl,--no-entry,-z,stack-size=65536",
                        "-s", obj, "-o", candidate], stdin=subprocess.DEVNULL, check=True)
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
          exports=(), require_code=False, recheck=None, proof=None):
    if not verify and (exports or require_code or recheck is not None or proof is not None):
        raise ValueError("code proofs and exports require source verification")
    if recheck is None and (output.suffix == ".slop" or source.resolve() == output.resolve()):
        raise ValueError("refusing to replace Slop source with a WebAssembly module")

    spec = None
    if verify:
        command = verified.command_for(compiler, ROOT, source.absolute(), root, std_root, TARGET)
        if proof is not None:
            code, report, program = verified.replay_unit(command, proof)
        else:
            code, report, program = verified.prove_unit(command)
        from lab import codeproof
        spec = codeproof.profile(program, exports, required=require_code or recheck is not None)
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
    parser.add_argument("--proof", type=Path, action="append", metavar="FILE",
                        help="replay a source certificate for wasm32-wasi")
    parser.add_argument("--require-code-proof", action="store_true",
                        help="fail unless Slop can prove the linked command's behavior")
    parser.add_argument("--export", action="append", default=[], metavar="NAME",
                        help="export a public scalar function and prove its machine instructions")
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
    if args.proof and (len(args.proof) != 1 or not verify):
        parser.error("choose one proof file and do not combine it with --no-verify")
    try:
        output = args.output or Path(args.file.name).with_suffix(".wasm")
        report = build(args.file, output, root=args.root, compiler=args.compiler, zig=args.zig,
                       std_root=args.std_root, verify=verify, as_json=args.json, exports=args.export,
                       require_code=args.require_code_proof, recheck=args.recheck,
                       proof=args.proof[0] if args.proof else None)
        if verify:
            print(verified.describe(report, args.json))
        elif args.json:
            print(json.dumps(report))
        else:
            print("verification disabled (--no-verify)")
    except verified.Failure as exc:
        strict = args.export or args.recheck or args.require_code_proof or args.proof
        return verified.diagnose(exc, args.json, allow_skip=not strict)
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode > 0 else 1
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError) as exc:
        print(f"slop wasm: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
