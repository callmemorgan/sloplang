"""Write or replay a proof certificate for a Slop source unit."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import certificates, verified


def protect(report, output):
    if output.suffix == ".slop" or output.is_symlink() or output.exists() and not output.is_file():
        raise verified.Failure("certificate_output", "expected a regular output file outside Slop source", 2)
    verified.check_destination(report, output)


def certify(source, *, compiler, output=None, recheck=None, root=None, std_root=None,
            target="native", library=None, no_z3=False):
    if (output is None) == (recheck is None):
        raise ValueError("choose exactly one output or certificate to recheck")
    if library is not None and (not library or library == "main"):
        raise ValueError("use --library with a named function other than main")
    command = verified.command_for(compiler, ROOT, source.absolute(), root, std_root, target, subject=library or "main")
    data = certificates.read(recheck) if recheck is not None else None
    evidence = certificates.Evidence(data, no_z3=no_z3)
    _, report, _ = verified.prove_unit(command, library=library is not None, evidence=evidence)
    if recheck is not None:
        if certificates.read(recheck) != data:
            raise verified.Failure("stale_context", "certificate changed during replay")
        report["rechecked"] = str(recheck)
    else:
        protect(report, output)
        data = evidence.serialize()
        # Search and replay use different expression builders. Before publishing
        # even a checked derivation, regenerate all questions via the reader.
        verified.confirm(command, report["revision"])
        _, replay, _ = verified.prove_unit(command, library=library is not None,
                                           evidence=certificates.Evidence(data))
        for field in ("revision", "modules", "c_sha256", "functions", "target"):
            if replay[field] != report[field]:
                raise verified.Failure("stale_context", "program changed during certificate generation")
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".slop-cert-") as work:
            candidate = Path(work)/"proof"
            candidate.write_bytes(data)
            verified.confirm(command, report["revision"])
            protect(report, output)
            if certificates.read(candidate) != data:
                raise verified.Failure("stale_context", "certificate changed before installation")
            os.replace(candidate, output)
        report["written"] = str(output)
    report["certificate"].update(sha256=sha256(data).hexdigest(), bytes=len(data))
    return report


def main():
    parser = argparse.ArgumentParser(prog="slop certify", description=__doc__, allow_abbrev=False)
    parser.add_argument("file", type=Path)
    parser.add_argument("--library", metavar="NAME", help="check a source module using a contracted function other than main")
    parser.add_argument("--root", type=Path, help="module root")
    parser.add_argument("--std-root", type=Path, help="trusted standard library")
    parser.add_argument("--target", choices=("native", "wasm32-wasi"), default="native")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-z3", action="store_true", help="construct and check evidence locally without Z3")
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("-o", "--output", type=Path, help="write the checked proof to this file")
    dest.add_argument("--recheck", type=Path, help="regenerate every question and check the proof without solver queries")
    args = parser.parse_args()
    try:
        report = certify(args.file, compiler=os.environ.get("SLOPC", ROOT / "build/slopc"),
                         output=args.output, recheck=args.recheck, root=args.root, std_root=args.std_root,
                         target=args.target, library=args.library, no_z3=args.no_z3)
        if args.json:
            print(json.dumps(report))
        else:
            print(verified.describe(report, False))
            cert = report["certificate"]
            label = "Replayed" if cert["replayed"] else "Wrote"
            print(f"{label} {cert['format']} · {cert['witnesses']} witnesses · "
                  f"{cert['refutations']} refutations · {cert['solver_queries']} solver queries")
    except verified.Failure as exc:
        return verified.diagnose(exc, args.json, allow_skip=False)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError) as exc:
        return verified.diagnose(verified.Failure("certificate_input", f"cannot check this certificate. {exc}", 2),
                                 args.json, allow_skip=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
