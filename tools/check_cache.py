"""Compare a fresh native process with disk reuse for every entry function."""

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from .focus import DEFAULT_COMPILER, ROOT, Program
from .impact import control_body


def compare(entry, compiler, jobs):
    program = Program.load(entry, compiler=compiler, root=ROOT if entry else None)
    label = entry.name if entry else "compiler"

    def run(source, cache=None):
        flags = ["--cache-dir", cache, "--cache-stats"] if cache else []
        return subprocess.run([compiler, "--json", *program.flags, *flags],
                              input=source, capture_output=True, timeout=60, check=False)

    with TemporaryDirectory() as directory:
        path = Path(directory)
        baseline = run(program.data, path)
        clean = run(program.data)
        if (baseline.returncode or clean.returncode or clean.stderr or clean.stdout != baseline.stdout
                or not json.loads(baseline.stderr)["stored"]):
            raise ValueError(f"{label} failed to seed its cache: {baseline.stderr[:200]!r}")
        artifact, = path.iterdir()
        original = artifact.read_bytes()

    def check(name):
        end = program.function(name).end
        start = end - len(program.body(name).encode())

        def edit(body):
            return program.data[:start] + body.encode() + program.data[end:]

        # Each edit starts with its own copy of the same accepted baseline.
        with TemporaryDirectory() as directory:
            path = Path(directory)
            file = path / artifact.name
            file.touch(mode=0o600)
            file.write_bytes(original)
            data = edit(control_body(program, name))
            expected = run(data)
            result = run(data, path)
            if (expected.returncode or result.returncode or expected.stderr
                    or not expected.stdout or expected.stdout != result.stdout):
                raise ValueError(f"{label} {name}: edited C differs, {result.stderr[:200]!r}")
            meta = json.loads(result.stderr)
            if not (meta["stored"] and meta["checked"] and meta["cache"] in ("partial", "miss")):
                raise ValueError(f"{label} {name}: unexpected cache update {meta}")

            bad = edit("focus_missing_probe()")
            reject = run(bad)
            actual = run(bad, path)
            if (reject.returncode != 1 or actual.returncode != 1 or reject.stdout or actual.stdout
                    or not reject.stderr or reject.stderr != actual.stderr):
                raise ValueError(f"{label} {name}: diagnostic differs, {actual.stderr[:200]!r}")
            hit = run(data, path)
            if (hit.returncode or hit.stdout != expected.stdout
                    or json.loads(hit.stderr)["cache"] != "hit"):
                raise ValueError(f"{label} {name}: failed edit did not preserve the last build")
            return meta["reused"]

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        counts = list(pool.map(check, program.names()))
    if not program.inputs_current():
        raise ValueError(f"{label} inputs changed during comparison")
    if not any(counts):
        raise ValueError(f"{label} reused no functions")
    print(f"{label}  {sum(n > 0 for n in counts)}/{len(counts)} edits reused at least one function",
          flush=True)
    return len(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=DEFAULT_COMPILER)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        count = sum(compare(entry, args.compiler.resolve(), args.jobs)
                    for entry in [None, *sorted((ROOT / "apps").glob("*.slop"))])
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))
    print(f"{count} edits, {count} rejections and {count} repeat builds matched clean processes.")


if __name__ == "__main__":
    main()
