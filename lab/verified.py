"""Verify the complete native unit before releasing its C to the build driver."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import sys
import tempfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Load the proof cache before anything else that a proof uses.
from lab.focus_proof import (Failure, ProofCache, assumptions, count, explain, human, native, permitted,
                             proof_counts, question_count)
from lab.proof_cache import cache_directory
from lab.solver import bundled, ignored

PE_UNSUPPORTED = ("Slop can't verify Windows PE/COFF machine code yet. Use slop check to verify the source, "
                  "slop wasm to build for WebAssembly, or --no-verify to build without verification.")


def default_compiler():
    if os.name == "nt":
        from lab.win32 import native
        return os.environ.get("SLOPC") or native("slopc")
    return os.environ.get("SLOPC") or Path(__file__).resolve().parents[1] / "build/slopc"


@contextmanager
def output_workspace(path, prefix):
    """Stage beside the destination. Hold its Windows ancestors until publication."""
    if os.name == "nt":
        from lab.win32 import workspace
        from lab.win_files import local, reparse
        path = local(path)
        with workspace(path.parent) as folder:
            if reparse(path) or path.suffix.lower() == ".slop":
                raise Failure("source_output", f"expected a regular output file outside Slop source: {path}", 2)
            yield Path(folder)
    else:
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=prefix) as folder:
            yield Path(folder)


def confirm(command, revision, report=None, *, mapped=False):
    """A post-check can reject a stale snapshot, never supply replacement code."""
    try:
        if mapped or report and "effect_proof" in report:
            from lab import effect_logic
            view = effect_logic.snapshot(command)
        else:
            view = native(command)
    except Failure as exc:
        if exc.status != 1:
            raise
        raise Failure("stale_context", "could not confirm the source revision") from exc
    if not revision or view["revision"] != revision:
        raise Failure("stale_context", "source, dependencies or compiler changed during the build")
    confirm_helpers(report or {})


def confirm_helpers(report):
    """The runtime helpers must still be the ones that this report relies on."""
    if "effect_proof" in report:
        from lab import effect_logic
        effect_logic.confirm(report["effect_proof"])
    if storage := report.get("storage"):
        from lab import prove_vector
        if prove_vector.source_digest() != storage["runtime_helpers_sha256"]:
            raise Failure("stale_context", "the vector helpers differ from the ones the proof relies on")
    if output := report.get("output"):
        from lab import output_logic
        if output_logic.source_digest() != output["runtime_helpers_sha256"]:
            raise Failure("stale_context", "output helpers changed during the build")
    if parallel := report.get("parallel"):
        from lab import prove_chunks
        if prove_chunks.source_digest() != parallel["runtime_helpers_sha256"]:
            raise Failure("stale_context", "chunk helpers changed during the build")
        if "supervision" in parallel:
            from lab import prove_receipts
            if prove_receipts.digest(*prove_receipts.sources()) != parallel["supervision"]["runtime_helpers_sha256"]:
                raise Failure("stale_context", "worker supervision changed during the build")


def check_destination(report, output):
    if output and os.path.exists(output):
        proof = report.get("certificate", {}).get("path")
        if proof and os.path.samefile(proof, output):
            raise Failure("certificate_output", "refusing to replace the source certificate", 2)
        if "manifest" in report and os.path.samefile(report["manifest"]["path"], output):
            raise Failure("certificate_output", "refusing to replace the module proof list", 2)
        if "package_manifest" in report and os.path.samefile(report["package_manifest"], output):
            raise Failure("source_output", "refusing to replace the local package manifest", 2)
        for library in report.get("libraries", ()):
            if os.path.samefile(library["certificate"]["path"], output):
                raise Failure("certificate_output", "refusing to replace a module certificate", 2)
        for module in report["modules"]:
            # A binary-only component build can name a staged source that
            # has no file in the caller's checkout. It cannot be the output.
            if os.path.exists(module["path"]) and os.path.samefile(module["path"], output):
                raise Failure("source_output", "refusing to replace a source file with an executable", 2)


def command_for(compiler, project, source, root=None, std_root=None, target=None, *, subject="main"):
    command = [compiler, "--project", project, "--focus", subject, "--json", "--file", source]
    if root:
        command.extend(["--root", root])
    if std_root:
        command.extend(["--std-root", std_root])
    if target:
        command.extend(["--target", target])
    return command


def prove(command, cache=None):
    code, report, _ = prove_unit(command, cache)
    return code, report


def solver_errors(no_z3=False):
    """What Z3 can raise during a proof. A proof without Z3 must not load it."""
    if no_z3:
        return ()
    try:
        import z3
    except ImportError as exc:
        raise Failure("proof_dependencies", "this proof needs Z3. See GUIDE.md for setup, "
                      "or try --no-z3 without a cache" + ignored(), 2) from exc
    # Otherwise Ctrl+C only ends the current question, which then looks like a failed proof.
    z3.set_param("ctrl_c", False)
    return (z3.Z3Exception,)


def target_checks(program, report):
    """C assertions about the target. The verifier took these facts from the Slop compiler."""
    # Reject a C target that uses a different width even when all the
    # literals happen to fit.
    bits = program.data["usize_bits"]
    check = f'_Static_assert(sizeof(size_t) * CHAR_BIT == {bits}, "proof target width mismatch");\n'
    if "output" in report:
        check += ("_Static_assert(CHAR_BIT == 8 && '\\n' == 10 && '0' == 48 && '-' == 45, "
                  '"proof output encoding mismatch");\n')
    if program.typed_slices or program.storage or "parallel" in report or "effect_proof" in report:
        check += ('_Static_assert(PTRDIFF_MAX == SIZE_MAX/2 && sizeof(ptrdiff_t) == sizeof(size_t) '
                  '&& CHAR_BIT == 8, "proof storage width mismatch");\n')
        storage = program.storage or {}
        for ty in storage.get("function_elements", ()):
            if not re.fullmatch(r"(?:[0-9]+_[A-Za-z0-9_]+|0G[0-9]+)", ty):
                raise ValueError("invalid function type key in vector layout")
            check += (f'_Static_assert(sizeof(ty_{ty}) == sizeof(size_t) && '
                      f'_Alignof(ty_{ty}) <= _Alignof(size_t), "proof function slot layout mismatch");\n')
        for ty, width in storage.get("record_widths", {}).items():
            if not re.fullmatch(r"(?:[0-9]+_[A-Za-z0-9_]+|0G[0-9]+)", ty):
                raise ValueError("invalid record type key in vector layout")
            check += f'_Static_assert(sizeof(ty_{ty}) == {width}, "proof record slot layout mismatch");\n'
        if "snapshot_limit" in storage:
            check += '_Static_assert(sizeof(SlByteBlock) <= 3*sizeof(size_t), "proof snapshot header mismatch");\n'
    if "parallel" in report:
        block = report["parallel"]["chunk_bytes"]
        check += f'_Static_assert(SLOP_CHUNK_BYTES == {block}, "proof chunk size mismatch");\n'
    if "supervision" in report.get("parallel", {}) or "workers" in report.get("effect_proof", {}):
        check += ('_Static_assert(SLOP_JOB_LIMIT == 32 && sizeof(SlopCrewRow) <= 2*sizeof(size_t), '
                  '"proof worker layout mismatch");\n')
    if report.get("requires_sufficient_stack"):
        # A native proof checked descent without a ceiling on the initial
        # rank. Don't let a counted runtime impose an unproved ceiling.
        check += '#include "recursion.h"\n#ifdef SLOP_RECURSION_LIMIT\n#error "proof recursion limit mismatch"\n#endif\n'
    if "recursion_limit" in report:
        # The proof reserves space for every indirect call. In a closed
        # program the compiler may have ruled out every cycle and omitted
        # the header that defines the limit.
        check += '#include "recursion.h"\n'
        limit = report["recursion_limit"]
        check += f'_Static_assert(SLOP_RECURSION_LIMIT >= {limit}, "proof recursion limit mismatch");\n'
    return check


def prove_unit(command, cache=None, *, library=False, evidence=None, reuse=False, on_reject=None, lazy=False):
    # Programmatic callers can need every checked equation immediately.
    # Opt in only when the caller can reconstruct equations on demand.
    if reuse and cache is None and evidence is None:
        with ProofCache(cache_directory(), command[0]) as shared:
            return prove_unit(command, shared, library=library, on_reject=on_reject)
    from lab.contracts import MEMORY, Program, Rejected, solver_problem
    lazy = lazy and (evidence is None or evidence.transient)
    deferred = bundled(MEMORY, solver_errors) if lazy and cache is not None else None
    unknown = () if deferred else solver_errors(evidence is not None and evidence.uses_kernel)

    def terms():
        if deferred:
            deferred.bindings()
        from lab.solver_terms import Terms
        return Terms()

    # One compiler process, one checked tree. Its candidate never reaches
    # cc unless the entire import graph verifies and still matches disk.
    try:
        data = native([*command, "--proof-library" if library else "--proof-unit"])
    except Failure as error:
        if library:
            raise
        from lab import effect_logic
        data = effect_logic.checked_tree(command, error)
    program = Program(data, evidence=evidence, operations=deferred, terms=terms if lazy else None)
    if data["edits"] or program.paths[0] != os.path.realpath(command[command.index("--file")+1]):
        raise Failure("stale_context", "expected the unmodified entry source")
    candidate = data.pop("candidate_c")
    if not isinstance(candidate, str) or not candidate or "\0" in candidate:
        raise ValueError("invalid native translation")
    revision = data["revision"]
    target = command[command.index("--target")+1] if "--target" in command else "native"
    if cache is not None:
        cache.target = target
    try:
        report = program.verify(cache, executable=not library, library=library, target=target)
    except Rejected as exc:
        confirm(command, revision, mapped=bool(program.effect_modules))
        if on_reject is not None:
            on_reject(program, exc.diagnostic)
        raise Failure(exc.diagnostic["code"], str(exc), fields=exc.diagnostic) from exc
    except (deferred.errors if deferred else unknown) as exc:
        raise Failure("unknown", f"solver error: {solver_problem(exc)}") from exc

    if target == "wasm32-wasi" and report["usize_bits"] != 32:
        raise ValueError("expected a 32-bit proof for WebAssembly")
    code = f"{candidate}\n{target_checks(program, report)}".encode()
    report.update(version=1, verification="source", target=target, revision=revision, file=program.paths[0],
                  c_sha256=sha256(code).hexdigest(),
                  modules=[{"path": path, "sha256": sha256(source).hexdigest()}
                           for path, source in zip(program.paths, program.sources, strict=True)])
    if "packages" in data:
        report.update(packages=data["packages"], package_manifest=data["package_manifest"])
    if any(fn.stdin for fn in program.functions.values()):
        report["input"] = {"source": "stdin", "element": "u8", "requires_successful_read": True}
    if evidence is not None and not evidence.transient:
        report["certificate"] = evidence.finish()
        if not evidence.replaying:
            # Later questions about linked code are separate from the
            # sealed source proof and must never append to it.
            program.evidence = None
    # A source edit during native replay must invalidate the result too.
    confirm(command, revision, report)
    if cache is not None:
        cache.publish(report["functions"])
    return code, report, program


def arithmetic(report):
    row = report["arithmetic"]
    return count(row["sites"], "overflow check") + " " + row["overflow_checks"]


def describe(report, as_json):
    if as_json:
        return json.dumps(report)
    if report.get("verification") == "partial":
        from lab import module_proofs, partial_proofs
        return (module_proofs if "libraries" in report else partial_proofs).describe(report)
    rows = report["functions"]
    safety = [item["name"] for item in rows if item["guarantee"] == "safety_only"]
    summary = " · ".join(["verified source", count(len(rows), "function"),
                          count(report["obligations"], "obligation")])
    for detail in proof_counts(rows):
        summary += " · " + detail
    loops = sum(len(row.get("loops", [])) for row in rows)
    recursive = sum(row.get("recursive", False) for row in rows)
    if loops:
        summary += " · " + count(loops, "loop")
    if recursive:
        summary += " · " + count(recursive, "recursive function")
    if report.get("arithmetic", {}).get("sites"):
        summary += " · " + arithmetic(report)
    if "parallel" in report:
        summary += " · " + count(len(report["parallel"]["calls"]), "parallel fold")
    if "data_types" in report:
        summary += " · " + count(len(report["data_types"]), "data specialization")
    if "storage" in report:
        summary += f' · {"slice" if report["storage"].get("slices_only") else "vector"} contents and bounds'
    proof = report.get("certificate", {})
    if "path" in proof:
        summary += "\nReplayed " + question_count(proof)
    elif proof.get("replayed") and "generator" in proof:
        summary += "\nGenerated and replayed " + question_count(proof) + " without Z3"
    if "executable_proof" in report:
        proof = report["executable_proof"]
        summary += f'\nVerified {proof["format"]}'
        if "exit_status" in proof:
            summary += f' exit status {proof["exit_status"]}'
        exports = [f["name"] for f in proof["functions"] if f["name"] != "_start"]
        promised = [f["name"] for f in proof["functions"] if "precondition" in f]
        readers = [f["name"] for f in proof["functions"] if "reads" in f]
        if exports:
            summary += ((" and" if "exit_status" in proof else "") + " exact results for all " +
                        ("allowed " if promised else "") + "inputs to " + ", ".join(exports))
        if readers:
            summary += f'\nReads stay inside the slices passed to {", ".join(readers)}.'
            if "memory_limit_pages" in proof:
                summary += " A slice that leaves memory stops the call"
                if (pages := proof["memory_limit_pages"]) < 1 << 16:
                    summary += f"\nThe memory of this module never holds more than {pages*64} KiB"
            elif writers := [f["name"] for f in proof["functions"] if "writes" in f]:
                summary += (f'\nWrites stay inside the writable slices passed to {", ".join(writers)}. '
                            "A writable slice that overlaps another slice stops the call.")
        if promised:
            spoiled = any("writes" in f for f in proof["functions"] if "precondition" in f)
            returns = any(f["results"] for f in proof["functions"] if "precondition" in f)
            wrong = ((", return a wrong result" if returns else "") + " or leave wrong bytes in its mut slices" if spoiled else
                     " or return a wrong result")
            summary += (f'\nA call that breaks a requires clause of {", ".join(promised)} can stop{wrong}. '
                        "It still finishes" + (" and reads only its slices" if {*promised} & {*readers} else ""))
    # The functions in a linked library have no outside effects. Others in the file may.
    library = "executable_proof" in report and "exit_status" not in report["executable_proof"]
    for assumption in assumptions(report):
        if library:
            assumption = "Outside the library: " + assumption[0].lower() + assumption[1:]
        summary += "\n" + assumption
    if safety:
        summary += "\nSafety only for " + ", ".join(safety)
    if (takers := report.get("open_to_functions")) and "executable_proof" not in report:
        summary += (f'\nThe proof of {", ".join(takers)} covers only the functions stored in these files. '
                    "Check it together with any file that passes another one")
    if expected := report.get("expected"):
        summary += f'\nKeeps your promises for {count(len(expected["functions"]), "function")} in {expected["folder"]}'
        if expected["laws"]:
            summary += "\nProved your laws: " + ", ".join(expected["laws"])
        if expected["unused"]:
            summary += "\nChecked separately because the program does not import: " + ", ".join(expected["unused"])
    if baseline := report.get("baseline"):
        kept = baseline["functions"]
        summary += f'\nKeeps every promise of {count(len(kept), "function")} in {baseline["baseline_file"]}'
        if silent := [row["name"] for row in kept if row.get("warning") == "no_postcondition"]:
            summary += "\nThe baseline promised nothing about the results of " + ", ".join(silent)
        for row in kept:
            if "streams" in row:
                summary += f'\nThe baseline promised nothing about what {row["name"]} writes to {" and ".join(row["streams"])}'
        if baseline["added"]:
            summary += "\nNot in the baseline: " + ", ".join(baseline["added"])
    for line in permitted(report.get("outcomes", ())):
        summary += "\n" + line
    return summary


def read_executable(executable, size_limit=None):
    if not executable.is_file() or executable.is_symlink():
        raise Failure("code_format", "expected a regular executable file")
    if size_limit is not None and executable.stat().st_size > size_limit:
        raise Failure("code_format", "native image exceeds the code proof limit")
    return executable.read_bytes()


def check_linked(command, report, executable, entry):
    confirm(command, report["revision"], report)
    if entry is not None:
        from lab import native_proof
        status, method = entry
        raw = read_executable(executable, native_proof.MAX_SIZE)
        report["executable_proof"] = native_proof.validate(raw, status)
        report["executable_proof"]["exit_check"] = method
        confirm(command, report["revision"])
        if executable.is_symlink() or executable.read_bytes() != raw:
            raise Failure("stale_context", "executable changed during validation")
    else:
        raw = read_executable(executable)
    report["executable_sha256"] = sha256(raw).hexdigest()


def replay_generated(command, report, evidence, *, library=False):
    """Regenerate every question from the sources before publishing proof or code."""
    from lab import native_kernel
    data = evidence.serialize()
    confirm(command, report["revision"], report)
    result = prove_unit(command, library=library, evidence=native_kernel.Evidence(data))
    _, checked, _ = result
    for field in ("revision", "modules", "c_sha256", "functions", "target", "usize_bits", "obligations"):
        if checked[field] != report[field]:
            raise Failure("stale_context", "program changed during certificate generation")
    return data, result


def build_unit(command, *, library=False, proof=None, no_z3=False, reuse=False):
    """Select one source verification route. Only the replayed tree supplies C for a certificate."""
    if proof is not None:
        if no_z3:
            raise ValueError("choose either a fresh proof or a proof file")
        return replay_unit(command, proof, library=library)
    if not no_z3:
        return prove_unit(command, library=library, reuse=reuse)
    from lab import certificates
    evidence = certificates.Evidence(no_z3=True)
    _, initial, _ = prove_unit(command, library=library, evidence=evidence)
    data, (code, report, program) = replay_generated(command, initial, evidence, library=library)
    report["certificate"].update(generator=initial["certificate"]["generator"],
                                 sha256=sha256(data).hexdigest(), bytes=len(data))
    return code, report, program


def replay_unit(command, proof, *, library=False):
    from lab import certificates, native_kernel
    data = certificates.read(proof)
    code, report, program = prove_unit(command, library=library, evidence=native_kernel.Evidence(data))
    report["certificate"].update(path=str(proof), sha256=sha256(data).hexdigest(), bytes=len(data))
    confirm_proof(report)
    return code, report, program


def confirm_proof(report):
    """Recheck file identity after verifying the source and after linking."""
    proof = report.get("certificate")
    if not proof or "path" not in proof:
        return
    from lab import certificates
    try:
        data = certificates.read(Path(proof["path"]))
    except (OSError, Failure) as exc:
        raise Failure("stale_context", "source certificate disappeared during verification") from exc
    if sha256(data).hexdigest() != proof["sha256"]:
        raise Failure("stale_context", "source certificate changed during verification")


def checked_unit(command, cache, *, library, reader, lazy):
    """Check Z3's proposed answers, or try a complete local proof if search runs out."""
    from lab import native_kernel
    batch = native_kernel.Fresh()
    try:
        return prove_unit(command, cache, library=library, on_reject=reader.explain if reader else None,
                          lazy=lazy, evidence=batch)
    except Failure as error:
        # A local proof can take a different path through an induction
        # or a split claim. Never retry a rejected certificate, a source
        # error or a request for laws that require solver expressions.
        if reader or not batch.bound or error.fields["code"] not in ("certificate_open", "certificate_limit"):
            raise
        revision = batch.program.data["revision"]
        confirm(command, revision, mapped=bool(batch.program.effect_modules))
        try:
            result = build_unit(command, library=library, no_z3=True)
        except Failure as retry:
            if retry.fields["code"] in ("certificate_open", "certificate_limit"):
                raise error from None
            raise
        if result[1]["revision"] != revision:
            raise Failure("stale_context", "program changed during certificate generation")
        return result


def whole_program(args, command):
    stats = None
    library = args.library is not None
    reader = None
    if args.expect:
        from lab.expectations import Reader
        reader = Reader(args)
    if args.proof is not None or args.no_z3:
        code, report, program = build_unit(command, library=library, proof=args.proof, no_z3=args.no_z3)
    else:
        with ProofCache(cache_directory(args.cache_dir), args.compiler) as cache:
            lazy = args.mode == "check" and not (args.recheck or args.outcomes or args.expect or args.baseline)
            code, report, program = checked_unit(command, cache, library=library, reader=reader, lazy=lazy)
            if args.cache_stats:
                stats = cache.stats(report["functions"], local=program.replaying)
    if args.outcomes:
        from lab import outcomes
        if args.outcomes == "all":
            report["outcomes"] = [outcomes.summary(program, fn) for fn in program.functions.values()
                                  if fn.post or fn.symbol in program.definitions]
        else:
            report["outcomes"] = outcomes.review(program)
    if reader:
        report["expected"] = reader.review(program)
    if args.baseline:
        from lab import baseline
        report["baseline"] = baseline.review(program, args.compiler, args.project, args.baseline,
                                             root=args.baseline_root, std_root=args.std_root)
    if library:
        # There is no program to link. The report covers the source alone.
        if stats is not None:
            print(json.dumps(stats), file=sys.stderr)
        confirm_proof(report)
        return code, report, None
    from lab import native_proof
    entry = None
    source_only = args.mode == "check" and not args.recheck
    if not args.hosted and not source_only:
        required = args.require_code_proof or args.recheck is not None
        entry = native_proof.select(program, required=required)
    if stats is not None:
        # Cached verdicts do not contain the expressions needed to
        # compute a result. Report that extra work separately.
        rebuilt = len(program.cached.intersection(program.bodies))
        if rebuilt:
            stats["exit_rechecked"] = rebuilt
        print(json.dumps(stats), file=sys.stderr)
    if args.recheck:
        del report["c_sha256"]
        check_linked(command, report, Path(args.recheck), entry)
        report["rechecked"] = args.recheck
    elif entry is not None or (source_only and native_proof.standalone(program)):
        # Plain check reports the same C digest as the corresponding
        # build. The instruction proof belongs to builds and rechecks.
        code = native_proof.command(code, program.functions["main"])
        report["c_sha256"] = sha256(code).hexdigest()
    else:
        from lab import proven_arithmetic
        keep = args.keep_checks or bool(program.effect_modules)
        code, report["arithmetic"] = proven_arithmetic.release(code, program, keep=keep)
        report["c_sha256"] = sha256(code).hexdigest()
    confirm_proof(report)
    return code, report, entry


def run(args):
    if os.name == "nt" and (args.require_code_proof or args.recheck is not None or args.mode != "check"):
        raise Failure("code_profile", PE_UNSUPPORTED, 2)
    sources = (args.file, args.root, args.std_root)
    partly = None
    if args.partial:
        # No failed proof stops this command, but Ctrl+C has to.
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        from lab import partial_proofs as partly
        inputs, options = (args.compiler, *sources), {"no_z3": args.no_z3}
    elif args.module_proofs:
        from lab import module_proofs as partly
        inputs, options = (args.compiler, args.project, *sources, args.module_proofs), {}
    else:
        command = command_for(args.compiler, args.project, *sources, subject=args.library or "main")
    if args.mode != "check":
        work = Path(args.work)
        candidate = work / "program.c"
        record = work / "verification.json"

    if args.mode == "confirm":
        payload = record.read_bytes()
        if not args.receipt or sha256(payload).hexdigest() != args.receipt:
            raise Failure("stale_context", "the verification record changed during the build")
        report, entry = json.loads(payload)
        if sha256(candidate.read_bytes()).hexdigest() != report["c_sha256"]:
            raise Failure("stale_context", "the checked translation changed during the build")
        if partly:
            partly.confirm(*inputs, report)
            report["executable_sha256"] = sha256(read_executable(work / "program")).hexdigest()
        else:
            check_linked(command, report, work / "program", entry)
            confirm_proof(report)
        check_destination(report, args.output)
        human(describe(report, args.json), sys.stdout)
        return

    if partly:
        code, report = partly.prepare(*inputs, keep=args.keep_checks, **options)
        entry = None
    else:
        code, report, entry = whole_program(args, command)
    if args.mode == "check":
        human(describe(report, args.json), sys.stdout)
    else:
        check_destination(report, args.output)
        candidate.write_bytes(code)
        payload = json.dumps([report, entry]).encode()
        record.write_bytes(payload)
        print("standalone" if entry is not None else "hosted", sha256(payload).hexdigest())


def diagnose(error, as_json):
    if as_json:
        print(json.dumps(error.fields), file=sys.stderr)
    else:
        human(explain(error.fields), sys.stderr)
    return error.status


def parse_build_args(parser):
    """Share the certificate choices across native commands, libraries and Wasm."""
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--proof", type=Path, metavar="FILE", action="append",
                        help="replay a saved source certificate for this target and entry point")
    source.add_argument("--no-z3", action="count", default=0,
                        help="construct and replay a fresh source proof without Z3")
    args = parser.parse_args()
    if args.no_z3 > 1 or args.proof and len(args.proof) > 1:
        parser.error("choose one source proof option")
    args.no_z3 = bool(args.no_z3)
    if args.proof:
        args.proof, = args.proof
    return args


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("compiler")
    parser.add_argument("project")
    parser.add_argument("mode", choices=("check", "prepare", "confirm"))
    parser.add_argument("--work")
    parser.add_argument("--receipt")
    route = parser.add_mutually_exclusive_group()
    route.add_argument("--hosted", action="store_true")
    route.add_argument("--require-code-proof", action="store_true")
    route.add_argument("--recheck")
    parser.add_argument("--keep-checks", action="store_true")
    parser.add_argument("--file", required=True)
    parser.add_argument("--output")
    parser.add_argument("--root")
    parser.add_argument("--std-root")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--module-proofs", type=Path)
    parser.add_argument("--no-verify", action="store_true")
    parser.add_argument("--library", metavar="NAME")
    parser.add_argument("--outcomes", nargs="?", const="public", choices=("all", "public"))
    parser.add_argument("--expect", type=Path, metavar="DIR")
    parser.add_argument("--baseline", metavar="FILE")
    parser.add_argument("--baseline-root", metavar="DIR")
    parser.add_argument("--cache-dir")
    parser.add_argument("--cache-stats", action="store_true")
    args = parse_build_args(parser)
    if bool(args.module_proofs) != args.no_verify:
        parser.error("partial verification requires both --module-proofs and --no-verify")
    if args.partial and args.module_proofs:
        parser.error("choose either --partial or --module-proofs")
    if (args.partial or args.module_proofs) and (
            args.proof or args.no_z3 and not args.partial or args.cache_dir or args.cache_stats or args.hosted
            or args.require_code_proof or args.recheck):
        parser.error("partial verification cannot be combined with a cache or whole-program proof options")
    if (args.proof or args.no_z3) and (args.cache_dir or args.cache_stats):
        parser.error("certificate verification cannot use a cache directory")
    if args.keep_checks and args.recheck:
        parser.error("--keep-checks cannot be combined with --recheck")
    if args.recheck and args.mode != "check":
        parser.error("rechecking a saved executable uses check mode")
    if (args.library or args.outcomes or args.baseline) and (args.mode != "check" or args.partial or args.module_proofs):
        parser.error("--library, --outcomes and --baseline apply to check")
    if args.expect and (args.mode != "check" or args.baseline or args.partial or args.module_proofs or args.no_z3 or args.proof):
        parser.error("--expect needs a full source check with Z3 and no --baseline")
    if args.baseline_root and not args.baseline:
        parser.error("--baseline-root needs --baseline")
    if args.library and (args.library == "main" or args.recheck or args.keep_checks):
        parser.error("--library checks a module without an executable")
    try:
        run(args)
        return 0
    except Failure as exc:
        error = exc
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError) as exc:
        error = Failure("proof_input", f"could not verify the native proof input: {exc}", 2)
    return diagnose(error, args.json)


if __name__ == "__main__":
    sys.exit(main())
