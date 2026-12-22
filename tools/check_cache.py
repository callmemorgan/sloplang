"""Compare clean and cached processes for entry functions and their imports."""

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from bootstrap.sources import compiler_path, source_paths
from .focus import ROOT, Program, declarations, separator
from .impact import control_body, control_definition, control_flags


def candidate(label, run, valid, broken, directory):
    expected = run(valid)
    result = run(valid, directory)
    if (expected.returncode or result.returncode or expected.stderr
            or not expected.stdout or expected.stdout != result.stdout):
        raise ValueError(f"{label}: edited C differs, {result.stderr[:200]!r}")
    meta = json.loads(result.stderr)
    if not (meta["stored"] and meta["checked"] and meta["cache"] in ("partial", "miss")):
        raise ValueError(f"{label}: unexpected cache update {meta}")

    reject = run(broken)
    actual = run(broken, directory)
    if (reject.returncode != 1 or actual.returncode != 1 or reject.stdout or actual.stdout
            or not reject.stderr or reject.stderr != actual.stderr):
        raise ValueError(f"{label}: diagnostic differs, {actual.stderr[:200]!r}")
    hit = run(valid, directory)
    if (hit.returncode or hit.stdout != expected.stdout or json.loads(hit.stderr)["cache"] != "hit"):
        raise ValueError(f"{label}: failed edit did not preserve the last build")
    return meta["reused"]


def compare(entry, compiler, jobs):
    program = Program.load(entry, compiler=compiler, root=ROOT if entry else None)
    label = entry.name if entry else "compiler"
    erase = control_flags(program)

    def run(source, cache=None):
        flags = ["--cache-dir", cache, "--cache-stats"] if cache else []
        return subprocess.run([compiler, "--json", *program.flags, *erase, *flags],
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
            return candidate(f"{label} {name}", run, edit(control_body(program, name)),
                             edit("focus_missing_probe()"), path)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        counts = list(pool.map(check, program.names()))
    if not program.inputs_current():
        raise ValueError(f"{label} inputs changed during comparison")
    if not any(counts):
        raise ValueError(f"{label} reused no functions")
    print(f"{label}  {sum(n > 0 for n in counts)}/{len(counts)} edits reused at least one function",
          flush=True)
    return len(counts)


def compare_imports(entry, compiler):
    """Edit an isolated copy of every dependency, including transitive std modules."""
    program = Program.load(entry, compiler=compiler, root=ROOT, std_root=ROOT / "std")
    erase = control_flags(program)
    counts = []
    with TemporaryDirectory() as directory:
        root = Path(directory)
        cache = root / "cache"
        modules = {root / path.relative_to(ROOT): m.data for path, m in program.modules.items()}
        entry_copy = root / entry.relative_to(ROOT)
        (root / "std").mkdir()
        for path, source in modules.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source)

        def run(edit, directory=None):
            if edit:
                edit[0].write_bytes(edit[1])
            flags = ["--cache-dir", directory, "--cache-stats"] if directory else []
            return subprocess.run([compiler, "--json", "--file", entry_copy, "--root", root,
                                   "--std-root", root / "std", *erase, *flags],
                                  input=b"", capture_output=True, timeout=60, check=False)

        initial = run(None, cache)
        if initial.returncode or not json.loads(initial.stderr)["stored"]:
            raise ValueError(f"cannot seed {entry.name}: {initial.stderr[:200]!r}")
        artifact, = cache.iterdir()
        baseline = artifact.read_bytes()
        del modules[entry_copy]
        for path, source in modules.items():
            for fn in declarations(compiler, source):
                if fn.kind != "function":
                    continue
                name = fn.children[0].text(source)
                prefix, suffix = source[:separator(fn, source) + 1], source[fn.end:]
                valid = prefix + control_definition(fn, source).encode() + suffix
                # For regular functions, reach the body pass after reuse
                # decisions. Unused templates only undergo name resolution.
                mistake = b"focus_missing_probe()" if fn.generics else b"if 0 then () else ()"
                broken = prefix + mistake + suffix
                label = f"{entry.name} {path.relative_to(root)} {name}"
                artifact.write_bytes(baseline)
                reused = candidate(label, run, (path, valid), (path, broken), cache)
                if not reused:
                    raise ValueError(f"{label}: no reuse after a body-only change")
                counts.append(reused)
            path.write_bytes(source)
    if not counts or not program.inputs_current():
        raise ValueError(f"{entry.name}: missing or changed dependency inputs")
    print(f"{entry.name} imports  {sum(n > 0 for n in counts)}/{len(counts)} edits reused at least one function",
          flush=True)
    return len(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        compiler = compiler_path(args.compiler)
        apps = source_paths(ROOT / "apps", "*.slop")
        count = sum(compare(entry, compiler, args.jobs) for entry in [None, *apps])
        entries = [ROOT / "tools/outline.slop", ROOT / "tools/test.slop", *apps]
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            imported = sum(pool.map(lambda entry: compare_imports(entry, compiler), entries))
        print(f"Checked {count} entry edits and {imported} edits in imported files.")
        count += imported
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))
    print(f"{count} edits, {count} rejections and {count} repeat builds matched clean processes.")


if __name__ == "__main__":
    main()
