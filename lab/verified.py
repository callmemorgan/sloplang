"""Verify the complete native unit before releasing its C to the build driver."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __package__:
    from .focus_proof import Failure, ProofCache, count, explain, human, native
else:
    from focus_proof import Failure, ProofCache, count, explain, human, native


def confirm(command, revision):
    """A post-check can reject a stale snapshot, never supply replacement code."""
    try:
        view = native(command)
    except Failure as exc:
        if exc.status != 1:
            raise
        raise Failure("stale_context", "could not confirm the source revision") from exc
    if not revision or view["revision"] != revision:
        raise Failure("stale_context", "source, dependencies or compiler changed during the build")


def prove(command, cache=None):
    try:
        import z3
        if __package__:
            from .contracts import Program, Rejected
        else:
            from contracts import Program, Rejected
    except ImportError as exc:
        raise Failure("proof_dependencies", "verification needs Z3. See GUIDE.md for setup", 2) from exc

    # One compiler process, one checked tree. Its candidate never reaches
    # cc unless the entire import graph verifies and still matches disk.
    data = native([*command, "--proof-unit"])
    program = Program(data)
    if data["edits"] or program.paths[0] != os.path.realpath(command[command.index("--file")+1]):
        raise Failure("stale_context", "expected the unmodified entry source")
    candidate = data.pop("candidate_c")
    if not isinstance(candidate, str) or not candidate or "\0" in candidate:
        raise ValueError("invalid native translation")
    revision = data["revision"]
    try:
        report = program.verify(cache, executable=True)
    except Rejected as exc:
        confirm(command, revision)
        raise Failure(exc.diagnostic["code"], str(exc), fields=exc.diagnostic) from exc
    except z3.Z3Exception as exc:
        raise Failure("unknown", f"solver error: {exc}") from exc

    confirm(command, revision)
    # The verifier uses the Slop compiler's usize width. Reject a C target
    # that uses a different width even when all the literals happen to fit.
    bits = report["usize_bits"]
    check = f'\n_Static_assert(sizeof(size_t) * CHAR_BIT == {bits}, "proof target width mismatch");\n'
    code = (candidate + check).encode()
    report.update(version=1, verification="source", revision=revision, file=program.paths[0],
                  c_sha256=sha256(code).hexdigest(),
                  modules=[{"path": path, "sha256": sha256(source).hexdigest()}
                           for path, source in zip(program.paths, program.sources, strict=True)])
    if cache is not None:
        cache.publish(report["functions"])
    return code, report


def describe(report, as_json):
    if as_json:
        return json.dumps(report)
    rows = report["functions"]
    safety = [item["name"] for item in rows if item["guarantee"] == "safety_only"]
    summary = " · ".join(["verified source", count(len(rows), "function"),
                          count(report["obligations"], "obligation")])
    if safety:
        summary += "\nSafety only for " + ", ".join(safety)
    return summary


def run(args):
    command = [args.compiler, "--project", args.project, "--focus", "main", "--json", "--file", args.file]
    if args.root:
        command.extend(["--root", args.root])
    if args.std_root:
        command.extend(["--std-root", args.std_root])
    if args.mode != "check":
        work = Path(args.work)
        candidate = work / "program.c"
        record = work / "verification.json"

    def check_destination(report):
        if args.output and os.path.exists(args.output):
            for module in report["modules"]:
                if os.path.samefile(module["path"], args.output):
                    raise Failure("source_output", "refusing to replace a source file with an executable", 2)

    if args.mode == "confirm":
        report = json.loads(record.read_text(encoding="utf-8"))
        if sha256(candidate.read_bytes()).hexdigest() != report["c_sha256"]:
            raise Failure("stale_context", "the checked translation changed during the build")
        with (work / "program").open("rb") as stream:
            report["executable_sha256"] = sha256(stream.read()).hexdigest()
        confirm(command, report["revision"])
        check_destination(report)
        print(describe(report, args.json))
        return

    with ProofCache(args.cache_dir, args.compiler) as cache:
        code, report = prove(command, cache)
        if args.cache_stats:
            print(json.dumps(cache.stats(report["functions"])), file=sys.stderr)
    if args.mode == "check":
        print(describe(report, args.json))
    else:
        check_destination(report)
        candidate.write_bytes(code)
        record.write_text(json.dumps(report), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler")
    parser.add_argument("project")
    parser.add_argument("mode", choices=("check", "prepare", "confirm"))
    parser.add_argument("--work")
    parser.add_argument("--file", required=True)
    parser.add_argument("--output")
    parser.add_argument("--root")
    parser.add_argument("--std-root")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--cache-dir")
    parser.add_argument("--cache-stats", action="store_true")
    args = parser.parse_args()
    try:
        run(args)
        return 0
    except Failure as exc:
        error = exc
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError) as exc:
        error = Failure("proof_input", f"could not verify the native proof input: {exc}", 2)
    if args.json:
        print(json.dumps(error.fields), file=sys.stderr)
    else:
        human(explain(error.fields), sys.stderr)
    return error.status


if __name__ == "__main__":
    sys.exit(main())
