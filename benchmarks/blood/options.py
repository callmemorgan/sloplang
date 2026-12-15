"""Compare the observable behavior of options listed by the pinned Blood tools.

Use separate control invocations and keep unobserved options in the denominator.
This audit has no timings and does not participate in the primary speed verdict.
"""

import argparse
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from . import campaign, releases, run


@dataclass(frozen=True)
class Probe:
    args: tuple[str, ...]
    control: tuple[str, ...]
    stdin: bytes = b""
    order: str = "exact"


EXPECTED = {"grep": 98, "fd": 38, "du": 30, "jq": 18, "awk": 5}
EXCLUDED = {"--help", "--version", "--self-update", "--check", "--allow-downgrade"}
OPTION = re.compile(r"^\s+(-[a-zA-Z.0-9]+|--[\w-]+)(?:,\s*(--[\w-]+))?")


def roster(help_text):
    """Give each output-affecting help entry a slot, counting short aliases once."""
    result = {}
    for line in help_text.decode().splitlines():
        if match := OPTION.match(line):
            canonical = match[2] or match[1]
            if canonical not in EXCLUDED:
                if canonical in result:
                    raise ValueError("duplicate help entry " + canonical)
                result[canonical] = match[1]
    return result


def sort_archive(items):
    """Only directory children are unordered in an ncdu archive."""
    if isinstance(items, dict):
        return items["name"]
    head, *children = items
    entries = sorted(children, key=sort_archive)
    items[1:] = entries
    return head["name"]


def normalize(raw, order, tool):
    if order in ("lines", "nul", "exact"):
        return run.normalized(raw, order, tool=tool)
    if order in ("du-summary", "du-json", "ncdu"):
        if raw.startswith((b"bdu: ", b"sdu: ")):
            head, newline, rest = raw.partition(b"\n")
            return re.sub(rb" scan=\d+ms$", b" scan=TIME", head[5:]) + newline + rest
        if order == "du-summary":
            return raw
        doc = json.loads(raw, object_pairs_hook=campaign.unique_object)
        if order == "du-json":
            if type(doc["scan_ms"]) is not int:
                raise ValueError("invalid time")
            doc["scan_ms"] = None
        else:
            metadata = doc[2]
            if metadata["progname"] not in ("bdu", "sdu") or type(metadata["timestamp"]) is not int:
                raise ValueError("invalid archive header")
            metadata["progname"] = metadata["timestamp"] = None
            sort_archive(doc[3])
        return json.dumps(doc, sort_keys=True, allow_nan=False).encode()
    if order == "grep-stats":
        return re.sub(rb"(?m)^\d+\.\d+ seconds spent searching\n\d+\.\d+ seconds total\n\Z",
                      b"TIME seconds spent searching\nTIME seconds total\n", raw)
    if order == "grep-json":
        if not raw.startswith(b"{"):  # Ordinary text from the control.
            return raw
        records = []
        for line in raw.splitlines():
            doc = json.loads(line, object_pairs_hook=campaign.unique_object)
            if doc["type"] in ("end", "summary"):
                if not isinstance(doc["data"]["stats"]["elapsed"], dict):
                    raise ValueError("invalid elapsed time")
                doc["data"]["stats"]["elapsed"] = None
            if doc["type"] == "summary":
                if not isinstance(doc["data"]["elapsed_total"], dict):
                    raise ValueError("invalid total time")
                doc["data"]["elapsed_total"] = None
            records.append(doc)
        return json.dumps(records, sort_keys=True, allow_nan=False).encode()
    raise ValueError("unknown normalization " + order)


def allowed(tool, args):
    for index, arg in enumerate(args):
        option = arg.partition("=")[0]
        if option in EXCLUDED or (tool == "fd" and option in {"-x", "-X", "--exec", "--exec-batch"}):
            raise ValueError("unsafe or non-workload option " + option)
        if tool == "du" and option in ("-o", "--export-json") and (
                arg != option or args[index + 1:index + 2] != ("-",)):
            raise ValueError("only stdout export is allowed")


def invoke(binaries, root, name, args, data):
    command = run.sandbox() + ["--ro-bind", binaries, "/bin", "--ro-bind", root, "/work",
                               "--chdir", "/work", "/bin/" + name, *args]
    return subprocess.run(command, input=data, capture_output=True, timeout=10)


def observe(process, order, tool):
    if process.stderr or process.returncode not in ((0, 1) if tool in ("grep", "jq", "fd") else (0,)):
        raise ValueError("unexpected stderr or exit status " + str(process.returncode))
    try:
        output = normalize(process.stdout, order, tool)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ValueError("invalid " + order + " output") from exc
    return {"status": process.returncode, "stdout_sha256": sha256(output).hexdigest()}


def evaluate(tool, probe, execute):
    # The option and control must differ on the reference tool first.
    for args in (probe.args, probe.control):
        allowed(tool, args)
    expected = [observe(execute("b" + tool, argv, probe.stdin), probe.order, tool)
                for argv in (probe.args, probe.control)]
    if expected[0] == expected[1]:
        raise ValueError("reference and control are indistinguishable")
    outcome = {"matched": True, "expected": expected, "order": probe.order}
    for phase, argv, want in zip(("option", "control"), (probe.args, probe.control), expected):
        try:
            actual = observe(execute("s" + tool, argv, probe.stdin), probe.order, tool)
            outcome[phase] = actual
            if actual != want:
                raise ValueError("different output or exit status")
        except (ValueError, subprocess.TimeoutExpired) as exc:
            reason = "timeout" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
            outcome.update(matched=False, reason=phase + " " + reason)
            break
    return outcome


def check_tool(tool, binaries, root):
    module = import_module(".options_" + tool, __package__)
    root.mkdir()
    module.populate(root)

    def execute(name, args, data):
        return invoke(binaries, root, name, args, data)

    help_page = execute("b" + tool, ("--help",), b"")
    if help_page.returncode or help_page.stderr:
        raise ValueError("could not read " + tool + " help")
    options = roster(help_page.stdout)
    diff = set(options) ^ set(module.OPTIONS)
    if diff or len(options) != EXPECTED[tool]:
        raise ValueError(f"{tool} option coverage list differs from the reference {sorted(diff)}")
    observations = {}
    for key, short in options.items():
        probe = module.OPTIONS[key]
        if isinstance(probe, str):
            if not probe.strip():
                raise ValueError("missing explanation for " + key)
            observations[key] = {"matched": False, "unobserved": probe}
        else:
            if not any(arg == key or arg.startswith(key + "=") or
                       (short.startswith("-") and not short.startswith("--") and
                        arg.startswith(short)) for arg in probe.args):
                raise ValueError(f"{tool} probe omits {key}")
            try:
                observations[key] = evaluate(tool, probe, execute)
            except (ValueError, subprocess.TimeoutExpired) as exc:
                raise ValueError(f"{tool} {key} invalid reference pair. {exc}") from exc
    return {"help_sha256": sha256(help_page.stdout).hexdigest(),
            "fixture_sha256": run.fixture_digest(root), "probes_sha256": run.digest(Path(module.__file__)),
            "listed": len(options), "observed": sum("unobserved" not in r for r in observations.values()),
            "matched": sum(r["matched"] for r in observations.values()), "options": observations}


def audit(app_dir, reference_dir, tools):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        binaries = root / "bin"
        binaries.mkdir()
        for p, directory in (("b", reference_dir), ("s", app_dir)):
            for tool in (run.TOOLS if p == "b" else tools):
                dest = binaries / (p + tool)
                shutil.copyfile(directory / dest.name, dest)
                dest.chmod(0o500)
        versions = releases.verify(binaries)
        results = {name: check_tool(name, binaries, root / name) for name in tools}
        return {"versions": versions, "runner_sha256": run.digest(Path(__file__)),
                "shared_runner_sha256": run.digest(run.HERE / "run.py"),
                "binary_sha256": {p.name: run.digest(p) for p in sorted(binaries.iterdir())},
                "tools": results,
                **{key: sum(item[key] for item in results.values()) for key in ("listed", "observed", "matched")}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-dir", type=Path, default=run.BUILD)
    parser.add_argument("--reference-dir", type=Path, default=releases.DEFAULT_DIR)
    parser.add_argument("--tools", type=run.tools, default=list(run.TOOLS))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    try:
        comparison = audit(args.app_dir, args.reference_dir, args.tools)
        if args.json:
            args.json.write_text(json.dumps(comparison, indent=2) + "\n")
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, f"Option audit failed. {exc}\n")
    print("Tool    Matched  Observable  Listed")
    for name, item in [*comparison["tools"].items(), ("all", comparison)]:
        print(f"{name:<7} {item['matched']:>7}  {item['observed']:>10}  {item['listed']:>6}")
    for name, item in comparison["tools"].items():
        for key, outcome in item["options"].items():
            if not outcome["matched"]:
                print(f"{name} {key}  {outcome.get('reason', outcome.get('unobserved'))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
