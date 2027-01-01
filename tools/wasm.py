"""Build a WASI Preview 1 command or a WebAssembly library, verified by default."""

import argparse
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
TARGET = "wasm32-wasi"
# Unrolling a loop of unknown length hides its invariant, and a jump table
# needs a data section. Loops with a small fixed count can still disappear.
PLAIN = ("-fno-jump-tables", "-mllvm", "-unroll-runtime=false", "-mllvm", "-unroll-allow-partial=false")

if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import certificates, verified
from tools.certify import checked_source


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
        inputs, results = spec.signature(name)
        params = ", ".join(f"uint{bits}_t a{j}" for j, bits in enumerate(inputs)) or "void"
        result = f"uint{results[0]}_t" if results else "void"
        lines.extend((f'__attribute__((export_name("{name}")))', f'{result} slop_export_{i}({params}) {{'))
        args, slices = [], []
        words = iter(f"a{j}" for j in range(len(inputs)))
        for _, ty, mode in fn.params:
            word = next(words)
            writable = codeproof.output_slice(ty, mode)
            if codeproof.linked_slice(ty, mode):
                # Refuse a range that leaves memory before touching any byte.
                # Use 64 bits, since both a sum and a full memory pass 2**32.
                size = next(words)
                lines.append(f"    if ((uint64_t){word} + {size} > (uint64_t)__builtin_wasm_memory_size(0) * "
                             f"{codeproof.PAGE}u) __builtin_trap();")
                slices.append((word, size, writable))
                word = (f"((SlopSlice){{(void *)(uintptr_t){word}, {size}}})" if writable else
                        f"((Bytes){{(const uint8_t *)(uintptr_t){word}, {size}}})")
            args.append(word)
        for (a, n, writes), (b, m, also) in combinations(slices, 2):
            if writes or also:
                # The source relies on this, and nothing else tells a caller in another
                # language. Compare numbers, since LLVM may assume that a sum of pointers
                # never wraps. The hint and each & keep it one branch. With && the
                # checker would have to follow the rest of the function four times.
                lines.append(f"    if (__builtin_unpredictable(({n} != 0) & ({m} != 0) & ((uint64_t){a} + {n} > {b}) & "
                             f"((uint64_t){b} + {m} > {a}))) __builtin_trap();")
        call = f'sl_{fn.symbol}({", ".join(args)});'
        lines.extend((f"    return {call}" if results else f"    {call}", '}'))
    prefix = b"#define SLOP_WASM_STANDALONE 1\n#define main slop_hosted_entry\n"
    return prefix + code + ("\n".join(lines) + "\n").encode()


def find_zig():
    """Find a Zig installation with WASI support."""
    if os.name == "nt":
        from lab.win32 import zig
        return zig()
    if found := shutil.which("zig"):
        return found
    for folder in dict.fromkeys((ROOT, Path.cwd())):
        for path in sorted(folder.glob(".venv/lib/python3*/site-packages/ziglang/zig")):
            if os.access(path, os.X_OK):
                return path
    raise ValueError("cannot find Zig. Set ZIG to its path, put zig on PATH, or install the packages in "
                     "lab/wasm-requirements.txt into .venv")


def compile_module(zig, code, candidate, standalone_code):
    flags = [zig, "cc", "-target", TARGET]
    # Next to a build.zig, Zig would link objects from a .zig-cache that a downloaded project can bring along.
    env = {"ZIG_LOCAL_CACHE_DIR": str(candidate.with_suffix(".cache")), **os.environ}
    # Give Windows Zig a byte-for-byte file beside the candidate. Then a
    # quoted include cannot start its search among project headers.
    cwd, source = None, "-"
    if os.name == "nt":
        cwd, source = candidate.parent, candidate.with_suffix(".c")
        source.write_bytes(code)
        code = b""
    cc = [*flags, "-std=c11", "-O2", "-I", ROOT / "bootstrap", "-x", "c", source]
    if standalone_code:
        # Use the ordinary C headers at compile time. A separate link
        # discards the hosted main and all unused runtime services.
        obj = candidate.with_suffix(".o")
        subprocess.run([*cc, *PLAIN, "-c", "-o", obj], input=code, check=True, env=env, cwd=cwd)
        link = subprocess.run([*flags, "-nostdlib", "-Wl,--no-entry,-z,stack-size=65536",
                               "-s", obj, "-o", candidate], stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env, cwd=cwd)
        if missing := sorted(set(re.findall(rb"undefined symbol: (\w+)", link.stderr))):
            raise verified.Failure("code_link", f"the linked code needs {b', '.join(missing).decode()} from the C library, "
                                   "which this checker cannot follow. Compare or search the bytes in a loop")
        sys.stderr.buffer.write(link.stderr)
        link.check_returncode()
    else:
        subprocess.run([*cc, "-s", "-o", candidate], input=code, check=True, env=env, cwd=cwd)


def confirm(command, report, path, spec, *, saved=False, recorder=None):
    # Only a finished library can carry evidence. A linker never adds any.
    bundled = saved and spec.library
    with certificates.open_regular(path, kind="code_format", name="WebAssembly file", status=1) as stream:
        if spec:
            from lab import bundle, wasm_binary, wasm_proof
            limit = bundle.MAX_FILE if bundled else wasm_binary.MAX_SIZE
            raw = stream.read(limit + 1)
            if len(raw) > limit:
                raise verified.Failure("code_format", "module exceeds the code proof size limit")
        else:
            raw = stream.read()
    report["executable_sha256"] = sha256(raw).hexdigest()
    if spec:
        code, evidence = bundle.split(raw) if bundled else (raw, None)
        if evidence is not None:
            report["evidence"] = {"bytes": len(evidence), "checked": False}
        verified.confirm(command, report["revision"])
        report["executable_proof"] = wasm_proof.validate(code, spec, **({} if recorder is None else {"recorder": recorder}))
        with certificates.open_regular(path, kind="code_format", name="WebAssembly file", status=1) as stream:
            if stream.read(len(raw) + 1) != raw:
                raise verified.Failure("stale_context", "WebAssembly file changed during validation")
    elif not raw.startswith(b"\0asm\x01\0\0\0"):
        raise ValueError("the linker did not write a WebAssembly module")
    verified.confirm(command, report["revision"], report)
    verified.confirm_proof(report)


def recorded(command):
    """Prove a library with Z3 and keep every answer as a certificate that replays without it.

    The last result is the same program after that replay.
    """
    evidence = certificates.Evidence()
    code, report, program = verified.prove_unit(command, library=True, evidence=evidence)
    data, (_, _, replayed) = verified.replay_generated(command, report, evidence, library=True)
    report["certificate"].update(sha256=sha256(data).hexdigest(), bytes=len(data))
    return code, report, program, data, replayed


def unproved(command):
    """Translate a library that nobody has proved. Its C keeps every runtime check."""
    from lab.contracts import Program, Rejected

    data = verified.native([*command, "--proof-library"])
    try:
        # The exports need their types from the compiler. Nothing here asks for a proof, so leave Z3 out.
        return data.pop("candidate_c").encode(), Program(data, evidence=certificates.Evidence(no_z3=True))
    except Rejected as exc:
        raise verified.Failure(exc.diagnostic["code"], str(exc), fields=exc.diagnostic) from exc


def code_certificate(code, spec, seen):
    """Write down why the linked code keeps its contracts, so that checking it takes no search.

    seen holds what the check of this very code recorded. That has to be a replay, since Z3 only answers yes or no.
    """
    from lab import wasm_code_cert, wasm_proof

    if not seen:
        wasm_proof.validate(code, spec, seen)
    return wasm_code_cert.produce(code, spec, seen)


def evidence_for(code, spec, seen, *parts, **options):
    """The evidence with proofs about the code, or without them and the reason. A reader then has to search instead."""
    from lab import bundle, wasm_code_cert

    try:
        return bundle.encode(*parts, code_certificate=code_certificate(code, spec, seen), **options), None
    except wasm_code_cert.Invalid as exc:
        reason = str(exc)
    except verified.Failure as exc:
        if exc.fields["code"] != "bundle_limit":
            raise
        reason = str(exc)
    return bundle.encode(*parts, **options), reason


def seal(report, candidate, document, compiler, spec, missing=None):
    """Add the evidence, then check the exact file to publish the way a stranger will."""
    from lab import bundle, wasm_code_cert
    from tools import limits, verify

    code = candidate.read_bytes()
    data = bundle.attach(code, document)
    candidate.write_bytes(data)
    proofs = bundle.library(data)[1].code_certificate
    if proofs is not None:
        try:
            wasm_code_cert.verify_code_cert(code, spec, proofs)
        except wasm_code_cert.Invalid as exc:
            raise verified.Failure("code_certificate", f"the finished library carries a bad code certificate. {exc}") from exc
    # The author's own check has no limits. Measure it to say what a reader needs.
    meter = limits.Meter()
    try:
        _, _, checked = verify.check(verify.read(candidate), compiler)
    except verified.Failure as exc:
        message = f"the finished library does not verify on its own. {exc}"
        raise verified.Failure(exc.fields["code"], message, exc.status,
                               fields=dict(exc.fields, message=message)) from exc
    if (sha256(code).hexdigest() != report["executable_sha256"] or candidate.read_bytes() != data
            or checked["executable_sha256"] != sha256(data).hexdigest()):
        raise verified.Failure("stale_context", "WebAssembly file changed during validation")
    report["executable_sha256"] = checked["executable_sha256"]
    report["bundle"] = {"format": checked["format"], "bytes": len(document), "modules": checked["modules"],
                        "warnings": [*checked["warnings"], *meter.warnings()],
                        "code_certificate": proofs is not None}
    if proofs is None:
        report["bundle"]["warnings"].append("The file carries no proofs about its linked code, so every check has to "
                                            f"search for them. {missing}")
    if "components" in checked:
        report["bundle"]["components"] = checked["components"]


def read_component(path, output):
    from tools.verify import read

    if path.is_symlink() or not path.is_file():
        raise verified.Failure("component_input", "expected a regular certified component file", 2)
    if output.exists() and path.samefile(output):
        raise verified.Failure("component_output", "refusing to replace the certified component", 2)
    return read(path)


def dependencies(paths, output, compiler):
    """Check the union once. Only the explicitly supplied roots are direct imports."""
    from lab import bundle
    from tools.verify import check_nodes

    inputs, nodes = {}, {}
    for path in paths:
        data = read_component(path, output)
        graph = bundle.graph(data)
        inputs[path] = next(reversed(graph))
        nodes.update(graph)
        if len(nodes) >= bundle.MAX_MODULES:
            raise verified.Failure("bundle_limit", "too many certified components")
    checked = check_nodes(nodes, compiler)
    direct = {key: checked[key] for key in sorted(set(inputs.values()))}
    if len(nodes) == 1:
        # A single standalone import keeps the original two-library encoding.
        return inputs, direct, {"component": data}
    return inputs, direct, {"components": {key: node.record() for key, node in nodes.items()}}


def build(source, output, *, root, compiler, zig, std_root=None, verify=True, as_json=False,
          exports=(), require_code=False, recheck=None, proof=None, no_z3=False, library=None, certified=False,
          component=None):
    if not verify and (exports and library is None or require_code or recheck is not None or proof is not None or no_z3):
        raise ValueError("code proofs and exports from a command require source verification")
    if certified and (not verify or library is None or recheck is not None):
        raise ValueError("a certified build needs a new library and source verification")
    paths = (component,) if isinstance(component, Path) else component or ()
    if paths and (not certified or proof is not None):
        raise ValueError("--component needs a fresh --certified build without --proof")
    if os.name == "nt":
        from lab.win32 import executable
        compiler = executable(os.fspath(compiler))
        if zig and recheck is None:
            zig = executable(os.fspath(zig))
    if recheck is None and (output.suffix == ".slop" or source.resolve() == output.resolve()):
        raise ValueError("refusing to replace Slop source with a WebAssembly module")

    spec = replayed = None
    inputs, options = {}, {}

    if verify:
        from lab import codeproof

        if library is not None:
            codeproof.check_export_name(library)
        if certified and std_root is None:
            # Name the root so that each module's role is certain.
            std_root = ROOT / "std"
        command = verified.command_for(compiler, ROOT, source.absolute(), root, std_root, TARGET,
                                       subject=library or "main")
        if paths:
            from lab import contract_components

            inputs, direct, options = dependencies(paths, output, compiler)
            code, report, program, certificate = contract_components.prove(
                command, direct, root or source.absolute().parent, std_root, no_z3=no_z3)
        elif certified and proof is None and not no_z3:
            code, report, program, certificate, replayed = recorded(command)
        else:
            code, report, program = checked_source(command, library=library is not None, proof=proof, no_z3=no_z3)
            certificate = certificates.packed(program.evidence.document) if certified else None
        if library is not None:
            spec = codeproof.library_profile(program, (library, *exports), wasm=True)
            report["artifact"] = "wasm_library"
        else:
            spec = codeproof.profile(program, exports, required=require_code or recheck is not None, wasm=True)
        if recheck is not None:
            # This invocation has no evidence of which C (if any) produced
            # a saved module. Report only identities we actually checked.
            del report["c_sha256"]
            confirm(command, report, recheck, spec, saved=True)
            report["rechecked"] = str(recheck)
            return report
        if spec:
            code = standalone(code, spec)
            report["c_sha256"] = sha256(code).hexdigest()
        if certified:
            from lab import bundle
            modules = bundle.collect(program, root or source.absolute().parent, std_root)
            bundle.check_names(modules)
            # Z3 has no proofs to write down. The replayed program asks the same questions and does.
            plain = codeproof.library_profile(replayed, (library, *exports), wasm=True) if replayed else spec
        verified.check_destination(report, output)
    elif library is not None:
        from lab import codeproof

        codeproof.check_export_name(library)
        command = verified.command_for(compiler, ROOT, source.absolute(), root, std_root, TARGET, subject=library)
        code, program = unproved(command)
        spec = codeproof.library_profile(program, (library, *exports), wasm=True)
        code = standalone(code, spec)
        report = {"verification": "disabled", "target": TARGET, "artifact": "wasm_library", "exports": [library, *exports]}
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
    with verified.output_workspace(output, ".slop-wasm-") as tmp:
        candidate = tmp / "program.wasm"
        compile_module(zig or find_zig(), code, candidate, spec is not None)
        if verify:
            seen = {}
            confirm(command, report, candidate, spec, **({"recorder": seen} if certified and plain is spec else {}))
            if certified:
                document, missing = evidence_for(candidate.read_bytes(), plain, seen, (library, *exports), modules, certificate,
                                                 code_sha256=report["executable_sha256"], **options)
                seal(report, candidate, document, compiler, plain, missing)
                verified.confirm(command, report["revision"])
                for path, digest in inputs.items():
                    if sha256(read_component(path, output)).hexdigest() != digest:
                        raise verified.Failure("stale_context", "a certified component changed during the build")
            verified.check_destination(report, output)
        else:
            raw = candidate.read_bytes()
            if not raw.startswith(b"\0asm\x01\0\0\0"):
                raise ValueError("the linker did not write a WebAssembly module")
            if library is not None:
                from lab import bundle
                if bundle.split(raw)[1] is not None:
                    raise ValueError("an unverified library cannot carry evidence")
        os.replace(candidate, output)
    return report


def note(report):
    """Say what the linked code can change and what the evidence section contributes to this result."""
    if writers := [row["name"] for row in report.get("executable_proof", {}).get("functions", ()) if "writes" in row]:
        print(f"Writes stay inside the mut slices passed to {', '.join(writers)}. "
              "A mut slice that overlaps another slice stops the call")
    if "bundle" in report:
        for warning in report["bundle"]["warnings"]:
            print(f"WARNING {warning}")
        size, modules = report["bundle"]["bytes"], len(report["bundle"]["modules"])
        print(f'Carries {size} bytes of evidence, including the full source of {verified.count(modules, "module")}. '
              "The finished file passes ./slop verify")
    if "evidence" in report:
        print("This check used the sources you named, not the evidence in the file")


def main():
    parser = argparse.ArgumentParser(prog="slop wasm", description=__doc__, allow_abbrev=False)
    parser.add_argument("file", type=Path, help="entry .slop file")
    parser.add_argument("--root", type=Path, help="module root (default: entry file's directory)")
    parser.add_argument("--std-root", type=Path, help="trusted std directory")
    parser.add_argument("--compiler", default=verified.default_compiler(),
                        help="path to slopc (default: SLOPC or build/slopc)")
    parser.add_argument("--zig", default=os.environ.get("ZIG") or None,
                        help="path to Zig with WASI support (default: ZIG, zig on PATH, or the one in .venv)")
    dest = parser.add_mutually_exclusive_group()
    dest.add_argument("-o", "--output", type=Path, help="output path (default: NAME.wasm in cwd)")
    dest.add_argument("--recheck", type=Path, metavar="MODULE",
                      help="prove a saved module against this source without running it or invoking Zig")
    parser.add_argument("--require-code-proof", action="store_true",
                        help="fail unless Slop can prove the linked command's behavior")
    parser.add_argument("--library", action="append", metavar="NAME",
                        help="prove a library with NAME as its first export, no main needed")
    parser.add_argument("--certified", action="store_true",
                        help="carry the sources and their proof in the library for ./slop verify")
    parser.add_argument("--component", action="append", type=Path, metavar="LIBRARY.wasm",
                        help="reuse a certified import's proof in a new --certified library (repeatable)")
    parser.add_argument("--export", action="append", default=[], metavar="NAME",
                        help="export a public function of scalars and byte slices and prove its instructions")
    parser.add_argument("--json", action="store_true", help="print a machine-readable build report")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify", dest="policy", action="append_const", const=True,
                       help="verify the source for the 32-bit target (default)")
    group.add_argument("--no-verify", dest="policy", action="append_const", const=False,
                       help="build without any proof. The module keeps its runtime checks")
    args = verified.parse_build_args(parser)
    if args.policy and len(args.policy) > 1:
        parser.error("choose one verification option")
    verify = args.policy != [False]
    if args.library and len(args.library) != 1:
        parser.error("use --library once")
    if args.component and len(set(args.component)) != len(args.component):
        parser.error("supply each --component path once")
    if args.certified and (not args.library or args.recheck or not verify):
        parser.error("use --certified to build a --library. Check the finished file with ./slop verify")
    if args.component is not None and (not args.certified or args.proof is not None):
        parser.error("--component needs a fresh --certified build without --proof")
    if (args.proof or args.no_z3) and not verify:
        parser.error("a source proof cannot be combined with --no-verify")
    if not verify and (args.recheck or args.require_code_proof or args.export and not args.library):
        parser.error("--no-verify proves nothing, so it cannot check a module or export functions from a command")
    try:
        output = args.output or Path(args.file.name).with_suffix(".wasm")
        report = build(args.file, output, root=args.root, compiler=args.compiler, zig=args.zig,
                       std_root=args.std_root, verify=verify, as_json=args.json, exports=args.export,
                       require_code=args.require_code_proof, recheck=args.recheck,
                       proof=args.proof, no_z3=args.no_z3, library=args.library[0] if args.library else None,
                       certified=args.certified, component=args.component)
        if verify:
            verified.human(verified.describe(report, args.json), sys.stdout)
            if not args.json:
                note(report)
        elif args.json:
            print(json.dumps(report))
        else:
            print("verification disabled (--no-verify)")
            if args.library:
                # The checker refuses proved code that does this.
                print("The code may use the first 64 KiB of the module's memory as its stack. Put your bytes after that")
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
