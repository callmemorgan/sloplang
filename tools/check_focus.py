"""Compare native Focus to the independent Python views and clean compiles."""

import argparse
import json
import os
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bootstrap.sources import compiler_path, source_paths
from .focus import DEFAULT_COMPILER, ROOT, Program
from .impact import control_body, control_flags


def run(compiler, flags, data, status):
    result = subprocess.run([compiler, *flags], input=data, capture_output=True,
                            env=dict(os.environ, SLOP_FOCUS_EXE=str(compiler)),
                            timeout=30, check=False)
    if result.returncode != status or (result.stdout if status else result.stderr):
        raise ValueError(f"{flags[:3]} exited {result.returncode}, expected {status}: {result.stderr[:300]!r}")
    return result


def check_facts(program, name, view, expected):
    """Check the readable spans against disk and the metadata against an independent --index run."""
    source = Path(view["file"]).read_bytes()
    start, end = view["declaration"]
    lo, hi = view["body"]
    instances = view["instances"]
    if (not view["checked"] or view["name"] != name or view["version"] != 1
            or view["context"] != program.context(name)
            or source[start:end].decode() != program.function(name).definition(program.data)
            or source[lo:hi].decode() != program.body(name) or hi != end
            or len(instances) != len(expected)):
        raise ValueError(f"{name} has a different definition, context or specialization count")
    for instance, row in zip(instances, expected):
        if (instance["effects"] != row["effects"] or not instance["result"]
                or "specialization" in row and instance["name"] != row["specialization"]):
            raise ValueError(f"{name} differs from --index for {instance['name']}")
        for item in instance["bindings_and_calls"]:
            left, right = item["span"]
            if not (0 <= left < right <= hi-lo and item["type"]):
                raise ValueError(f"{name} has an invalid typed span: {item}")


def compare(entry, compiler=DEFAULT_COMPILER, workers=1, *, views_only=False):
    """Check each function against the same immutable unit, without running edited code."""
    root = entry.parent if views_only else ROOT
    program = Program.load(entry, compiler=compiler, root=root if entry else None,
                           std_root=ROOT / "std" if views_only else None)
    calls = defaultdict(list)
    for name in program.names():
        for callee in program.references(name)[0]:
            calls[callee].append(name)
    args = ["--project", ROOT]
    if entry:
        args.extend(["--file", entry, "--root", root])
    erase = control_flags(program)
    expected = defaultdict(list)
    if views_only:
        # Contracts use --prove for validation. A regular --checked
        # request would try to compile them without checking a proof.
        args.extend(["--std-root", ROOT / "std"])
    else:
        index = run(compiler, [*program.flags, *erase, "--index"], program.data, 0)
        for row in json.loads(index.stdout):
            if row["file"] is None or Path(row["file"]) == program.entry_path:
                expected[row["name"]].append(row)

    def check(name):
        def query(flags, status=0):
            return run(compiler, ["--focus", name, *args, *flags], b"", status)

        direct = calls[name]
        for flags, context in (
            ([], program.context(name)),
            (["--compact"], program.context(name, compact=True)),
            (["--callers"], "".join(f"{caller}\n" for caller in direct)),
            (["--with-callers"], program.group_context([name, *direct])),
            (["--compact", "--with-callers"], program.group_context([name, *direct], compact=True)),
        ):
            if query(flags).stdout != context.encode():
                raise ValueError(f"{entry or 'compiler'} {name} differs from Python Focus for {flags}")
        if views_only:
            return
        view = json.loads(query(["--checked", "--json", *erase]).stdout)
        check_facts(program, name, view, expected[name])
        end = program.function(name).end
        start = end - len(program.body(name).encode())
        for status, body in ((0, control_body(program, name)), (1, "focus_missing_probe()")):
            candidate = program.data[:start] + body.encode() + program.data[end:]
            clean = run(compiler, [*program.flags, *erase, "--json"], candidate, status)
            flags = ["--against", view["revision"], "--body", body, "--emit-c", *erase]
            if status:
                flags.append("--json")
            edit = query(flags, status)
            if not status and edit.stdout != clean.stdout:
                raise ValueError(f"{entry or 'compiler'} {name} changed output compared with a clean build")
            if status:
                issue = json.loads(edit.stderr)
                if ("body" not in issue or issue.get("function") != name
                        or any(issue.get(k) != v for k, v in json.loads(clean.stderr).items())):
                    raise ValueError(f"{entry or 'compiler'} {name} changed the compiler diagnostic: {issue}")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(check, program.names()))
    if not program.inputs_current():
        raise ValueError("inputs changed during comparison")
    return len(program.names())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    parser.add_argument("--jobs", type=int, default=1, help="concurrent checks (default 1)")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    count = 0
    try:
        compiler = compiler_path(args.compiler)
        for entry in [None, *source_paths(ROOT / "apps", "*.slop")]:
            n = compare(entry, compiler, args.jobs)
            count += n
            print(f"{entry.name if entry else 'compiler'}  {n} functions checked", flush=True)
        proofs = sum(compare(entry, compiler, args.jobs, views_only=True)
                     for entry in source_paths(ROOT / "examples/contracts", "*.slop"))
        print(f"{5*proofs} views of {proofs} functions in the contract examples matched Python Focus.")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))
    print(f"{5*count} views matched Python Focus. {count} checked views agreed with the compiler index.")
    print(f"{count} changed builds and {count} rejections matched clean runs.")


if __name__ == "__main__":
    main()
