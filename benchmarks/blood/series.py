"""Run fixed comparisons, keeping each suite and every sample."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from bootstrap.sources import source_paths
from . import campaign, releases, run


# Each seed reserves the next two integers for its second small input and
# timed input. The release validation has its own commands, data and seeds.
SEEDS = (24017, 55787, 246881, 529919, 874381)
DEFAULT_SUITES = ("primary", "extra-speed")
EXTENDED_SUITES = (*DEFAULT_SUITES, "field-speed", "variants", "independent")
VALIDATION_SEEDS = (205641, 834551, 947321)
CONFIRMATION_SEEDS = (710063, 810433, 910921)


def roster(extended, validation, confirmation=False):
    if sum((extended, validation, confirmation)) > 1:
        raise ValueError("choose one series")
    if confirmation:
        return ("confirmation",), CONFIRMATION_SEEDS
    if validation:
        return ("validation",), VALIDATION_SEEDS
    return (EXTENDED_SUITES if extended else DEFAULT_SUITES), SEEDS


def sources(root):
    """Hash each implementation group, with relative paths and file boundaries."""
    groups = {
        "commands": ("apps/**/*.slop",),
        "compiler": ("compiler/*.slop",),
        "runtime": ("bootstrap/*.c", "bootstrap/*.h"),
        "library": ("std/**/*.slop",),
    }
    result = {}
    for group, patterns in groups.items():
        files = sorted(p for pattern in patterns for p in source_paths(root, pattern))
        if not files:
            raise ValueError(f"missing {group} sources")
        digest = sha256()
        lines = 0
        for file in files:
            data = file.read_bytes()
            lines += len(data.splitlines())
            digest.update(file.relative_to(root).as_posix().encode() + b"\0" + sha256(data).digest())
        result[group] = {"files": len(files), "lines": lines, "sha256": digest.hexdigest()}
    return result


def store(path, data):
    with path.open("x", encoding="utf-8") as output:
        json.dump(data, output, separators=(",", ":"), allow_nan=False)
        output.write("\n")


def inputs(suites, app_dir, reference_dir, seeds=SEEDS):
    files = {"series.py", "campaign.py", "releases.py"}
    for suite in suites:
        files.update(run.suite_files(run.suite_flags(suite)))
    digests = {name: run.digest(run.HERE / name) for name in sorted(files)}
    binaries = {prefix + tool: run.digest(folder / (prefix + tool))
                for prefix, folder in (("b", reference_dir), ("s", app_dir)) for tool in run.TOOLS}
    return {"seeds": seeds, "suites": suites, "source": sources(run.HERE.parents[1]),
            "runner_sha256": digests["series.py"], "suite_sha256": digests, "binary_sha256": binaries}


def measure(directory, app_dir, reference_dir, *, extended=False, validation=False, confirmation=False):
    suites, seeds = roster(extended, validation, confirmation)
    manifest = inputs(suites, app_dir, reference_dir, seeds)
    store(directory / "inputs.json", manifest)
    reports = {suite: [] for suite in suites}
    for index, seed in enumerate(seeds):
        # Rotate the starting suite across seeds. With the default pair this
        # preserves the original order. A missed gate never shortens the run.
        start = index % len(suites)
        for suite in suites[start:] + suites[:start]:
            print(f"Seed {seed} · {suite}", flush=True)
            report = run.run(argparse.Namespace(
                tools=list(run.TOOLS), coverage_only=False,
                **{s.replace("-", "_"): suite == s for s in run.DIAGNOSTICS},
                trials=run.TRIALS, warmups=run.WARMUPS, seed=seed, scale=1.0, no_sandbox=False,
                reference_dir=reference_dir, app_dir=app_dir))
            path = directory / f"{suite}-{seed}.json"
            store(path, report)
            reports[suite].append(path)
            if report["binary_sha256"] != manifest["binary_sha256"]:
                raise ValueError("an executable changed during the series")
            files = run.suite_files(run.suite_flags(suite))
            if report["source_sha256"] != {f: manifest["suite_sha256"][f] for f in files}:
                raise ValueError("suite sources changed during the series")
            if sources(run.HERE.parents[1]) != manifest["source"]:
                raise ValueError("project sources changed during the series")
            run.summarize(report)
    if inputs(suites, app_dir, reference_dir, seeds) != manifest:
        raise ValueError("binaries or sources changed during the series")
    ok = True
    for suite, paths in reports.items():
        result = campaign.combine(paths, seeds, suite=suite)
        campaign.summarize(result)
        store(directory / f"{suite}.json", result)
        ok &= result[campaign.decision_key(suite)]
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-dir", type=Path, default=run.BUILD)
    parser.add_argument("--reference-dir", type=Path, default=releases.DEFAULT_DIR)
    parser.add_argument("--directory", type=Path, help="new results directory under a trusted path")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--extended", action="store_true", help="include field speed, variants and independent runs")
    group.add_argument("--validation", action="store_true", help="separate 40-command release check on three seeds")
    group.add_argument("--confirmation", action="store_true", help="30 independent cases with captured outputs")
    args = parser.parse_args(argv)
    try:
        releases.verify(args.reference_dir)
        directory = args.directory
        if directory is None:
            parent = run.BUILD / "blood"
            parent.mkdir(parents=True, exist_ok=True)
            directory = Path(tempfile.mkdtemp(prefix="series-", dir=parent))
        else:
            directory.mkdir(parents=True)
        print("Saving all measurements in", directory, flush=True)
        return int(not measure(directory, args.app_dir, args.reference_dir, extended=args.extended,
                               validation=args.validation, confirmation=args.confirmation))
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(2, f"Cannot complete the benchmark series. {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
