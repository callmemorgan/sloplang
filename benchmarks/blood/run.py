"""Check fixed Slop CLI tasks against pinned Blood releases on the same host."""

import argparse
from contextlib import suppress
from dataclasses import asdict, replace
from datetime import datetime, timezone
import hashlib
from importlib import import_module
import json
import math
import os
from pathlib import Path
import platform
import random
import selectors
import shutil
import signal
from statistics import geometric_mean, median
import subprocess
import sys
import tempfile
from time import perf_counter_ns

from .cases import CASES, generate


HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1] / "build"
TOOLS = tuple(dict.fromkeys(case.tool for case in CASES))
TARGET = .70
TRIALS = 7
WARMUPS = 2
TIMEOUT = 30
MAX_OUTPUT = 256 << 20
DRAIN = "pipe/splice-memfd-sha256-v1"
ENV = {"LC_ALL": "C", "PATH": "/bin", "HOME": "/tmp"}
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
PYTHON = Path("/usr/bin/python3")
# Timed diagnostic CLI name -> commands per tool. Its module and raw-report
# flag omit the "-speed" suffix to preserve the original extra/field formats.
DIAGNOSTICS = {"extra-speed": 10, "field-speed": 10, "variants": 6,
               "independent": 7, "validation": 8, "confirmation": 6}
SEPARATE_DATA = ("independent", "validation", "confirmation")


def add_speed_options(group):
    for suite, count in DIAGNOSTICS.items():
        group.add_argument("--" + suite, action="store_true",
                           help=f"select all {len(TOOLS) * count} timed {suite} diagnostics")


def selected_suite(args):
    return next((s for s in DIAGNOSTICS if getattr(args, s.replace("-", "_"), False)), "primary")


def suite_flags(suite):
    if suite == "primary":
        return {}
    if suite not in DIAGNOSTICS:
        raise ValueError(f"unknown comparison suite {suite}")
    return {suite.removesuffix("-speed"): True}


def diagnostic(config):
    names = [s.removesuffix("-speed") for s in DIAGNOSTICS]
    selected = [name for name in names if config.get(name)]
    if len(selected) > 1:
        raise ValueError("select one diagnostic suite")
    return selected[0] if selected else None


def commands(config):
    name = diagnostic(config)
    if not name:
        return CASES
    # Only import the selected fixed module, also inside the minimal sandbox.
    module = import_module("." + name, __package__)
    cases = getattr(module, name.upper())
    if name == "confirmation":
        # The external author used the five executable names. Map those
        # labels to harness keys, leaving every argument and input intact.
        labels = {"b" + tool: tool for tool in TOOLS}
        cases = tuple(replace(c, tool=labels[c.tool]) for c in cases)
    return tuple(replace(c, timed=not config["coverage_only"]) for c in cases)


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def fixture_digest(root):
    """Hash the logical corpus including empty directories, links and aliases."""
    result = hashlib.sha256()
    seen = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            item = ("link", os.readlink(path))
        elif path.is_dir():
            item = ("directory",)
        else:
            st = path.stat()
            first = seen.setdefault((st.st_dev, st.st_ino), name)
            item = ("file", digest(path)) if first == name else ("alias", first)
        result.update(json.dumps([name, *item]).encode() + b"\n")
    return result.hexdigest()


def normalized(raw, mode, *, tool=None):
    if mode == "exact":
        return raw
    separator = {"nul": b"\0", "lines": b"\n"}[mode]
    # Preserve duplicates, empty records, CR, and any unterminated tail.
    *records, tail = raw.split(separator)
    if tool == "grep" and mode == "lines":
        # Directory walks may interleave files. Stable sorting preserves
        # match order within each file. Fixture paths contain no colons.
        records.sort(key=lambda line: line.partition(b":")[0])
    else:
        records.sort()
    records.append(tail)
    return separator.join(records)


def observation(case, executable, cwd, *, capture, timeout=TIMEOUT, limit=MAX_OUTPUT):
    """Check all output. Only the pre/post checks (capture=True) omit timings."""
    if not hasattr(os, "memfd_create") or not hasattr(os, "splice"):
        raise RuntimeError("output verification requires Linux memfd_create and splice")
    data = (cwd / case.stdin).read_bytes() if case.stdin else b""
    pending = memoryview(data)
    errors = bytearray()
    size = 0
    # The child sees ordinary pipes. The parent owns an anonymous file for
    # this invocation only, with no writable mount or inherited descriptor.
    with selectors.DefaultSelector() as streams, os.fdopen(
            os.memfd_create("blood-stdout", os.MFD_CLOEXEC), "w+b", buffering=0) as sink:
        start = perf_counter_ns()
        deadline = start + int(timeout * 1e9)
        with subprocess.Popen([executable, *case.args], cwd=cwd, env=ENV,
                              start_new_session=True, stdin=subprocess.PIPE, bufsize=0,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                if pending:
                    os.set_blocking(proc.stdin.fileno(), False)
                    streams.register(proc.stdin, selectors.EVENT_WRITE)
                else:
                    proc.stdin.close()
                for stream in (proc.stdout, proc.stderr):
                    streams.register(stream, selectors.EVENT_READ)
                while streams.get_map():
                    wait = (deadline - perf_counter_ns()) / 1e9
                    if wait <= 0:
                        raise TimeoutError
                    for key, _ in streams.select(wait):
                        if key.fileobj is proc.stdin:
                            # Some commands produce a full pipe of output
                            # before consuming all their input.
                            try:
                                pending = pending[os.write(key.fd, pending):]
                            except BlockingIOError:
                                continue
                            except BrokenPipeError:
                                pending = pending[:0]
                            if not pending:
                                streams.unregister(proc.stdin)
                                proc.stdin.close()
                            continue
                        if key.fileobj is proc.stderr:
                            chunk = os.read(key.fd, 65536)
                            n = len(chunk)
                            errors.extend(chunk)
                        else:
                            n = os.splice(key.fd, sink.fileno(), min(1 << 20, limit - size + 1))
                            size += n
                        if not n:
                            streams.unregister(key.fileobj)
                        if size > limit or len(errors) > 1 << 20:
                            return {"error": "output limit"}
                status = proc.wait(timeout=max(0, (deadline - perf_counter_ns()) / 1e9))
                end = perf_counter_ns()
                if end > deadline:
                    raise TimeoutError
            except (TimeoutError, subprocess.TimeoutExpired):
                return {"error": "timeout"}
            finally:
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
        # The clock has stopped after process exit and EOF on both pipes.
        # Hash exact output in chunks. Only unordered cases need sorting.
        if os.fstat(sink.fileno()).st_size != size:
            raise RuntimeError("incomplete stdout capture")
        sink.seek(0)
        if case.normalization == "exact":
            stdout = hashlib.file_digest(sink, "sha256").hexdigest()
        else:
            contents = normalized(sink.read(), case.normalization, tool=case.tool)
            stdout = hashlib.sha256(contents).hexdigest()
    # Ignore only the emitting program's own leading name.
    prefix = os.fsencode(os.path.basename(executable)) + b": "
    result = {"status": status, "stdout_bytes": size, "stderr_bytes": len(errors),
              "stdout_sha256": stdout, "stderr_sha256": hashlib.sha256(errors.removeprefix(prefix)).hexdigest()}
    if not capture:
        result["ns"] = end - start
    return result


def validate(case, item):
    """Agreement on two failures, even with matching stdout, never earns a win."""
    if "error" in item:
        return item["error"]
    status = {("grep", "no-match"): 1, ("jq", "malformed"): 5}.get((case.tool, case.name), 0)
    if item["status"] != status:
        return f"expected exit {status}, got {item['status']}"
    if bool(item["stdout_bytes"]) != (status == 0):
        return "unexpected stdout"
    if bool(item["stderr_bytes"]) != (status == 5):
        return "unexpected stderr"
    # An executable name by itself is not a diagnostic.
    if item["stderr_bytes"] and item.get("stderr_sha256") == EMPTY_SHA256:
        return "unexpected stderr"


def compare_checks(case, label, checks):
    """Validate both captured outputs, including the reason for a rejection."""
    for name in ("blood", "slop"):
        if reason := validate(case, checks[name]):
            return f"{label} {name} {reason}"
    for stream in ("stdout", "stderr"):
        key = stream + "_sha256"
        if checks["blood"][key] != checks["slop"][key]:
            return f"{label} {stream} mismatch"


def check_repeat(case, item, expected):
    """Compare with this executable's precheck, preserving raw prefix lengths."""
    if reason := validate(case, item):
        return reason
    for stream in ("stdout", "stderr"):
        if item[stream + "_bytes"] != expected[stream + "_bytes"]:
            return f"{stream} byte count changed"
        if item[stream + "_sha256"] != expected[stream + "_sha256"]:
            return f"{stream} mismatch"


def benchmark(case, binaries, data, first, trials, warmups, coverage_only):
    paths = {"blood": binaries / ("b" + case.tool), "slop": binaries / ("s" + case.tool)}
    trace = {**asdict(case), "checks": {}, "observations": [], "samples": [], "correct": False, "speed": None}

    def fail(reason):
        trace["failure"] = reason
        if case.timed and not coverage_only:
            trace["speed"] = 0
        return trace

    def compare(label, directory):
        checks = trace["checks"][label] = {}
        for name, exe in paths.items():
            checks[name] = observation(case, exe, directory, capture=True)
        return compare_checks(case, label, checks)

    for label in ("small", "holdout"):
        if reason := compare(label, data / label):
            return fail(reason)
    if not case.timed or coverage_only:
        trace["correct"] = True
        return trace

    large = data / "large"
    if reason := compare("before", large):
        return fail(reason)
    before = trace["checks"]["before"]
    for i in range(-warmups, trials):
        order = ("blood", "slop") if (i + first) % 2 == 0 else ("slop", "blood")
        sample = {"first": order[0]}
        for name in order:
            result = observation(case, paths[name], large, capture=False)
            # Include warmups, partial pairs and the first failed observation.
            trace["observations"].append({"index": i, "side": name, "result": result})
            if reason := check_repeat(case, result, before[name]):
                return fail(f"run {i} {name} {reason}")
            sample[name + "_ns"] = result["ns"]
        if i >= 0:
            trace["samples"].append(sample)
    if reason := compare("after", large):
        return fail(reason)
    for name in paths:
        if check_repeat(case, trace["checks"]["after"][name], before[name]):
            return fail("unstable reference output" if name == "blood" else "unstable candidate output")
    trace["correct"] = True
    for name in paths:
        key = name + "_ns"
        samples = [row[key] for row in trace["samples"]]
        mid = median(samples)
        trace[key] = mid
        trace[name + "_mad_ns"] = median(abs(x - mid) for x in samples)
    trace["speed"] = trace["blood_ns"] / trace["slop_ns"]
    return trace


def measure(binaries, data, config):
    rng = random.Random(config["seed"])
    return [benchmark(case, binaries, data, rng.randrange(2), config["trials"], config["warmups"],
                      config["coverage_only"]) for case in commands(config) if case.tool in config["tools"]]


def sandbox():
    """Common networkless bubblewrap prefix, before suite-specific mounts."""
    if not PYTHON.is_file() or not shutil.which("bwrap"):
        raise RuntimeError("sandbox requires /usr/bin/python3 and bwrap")
    cmd = ["bwrap", "--unshare-all", "--new-session", "--die-with-parent",
           "--clearenv", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for key, value in ENV.items():
        cmd += ["--setenv", key, value]
    for lib in ("lib", "lib64"):
        if Path("/usr", lib).is_dir():
            cmd += ["--ro-bind", "/usr/" + lib, "/usr/" + lib, "--symlink", "usr/" + lib, "/" + lib]
    for source in (PYTHON, Path("/etc/ld.so.cache")):
        if source.is_file():
            cmd += ["--ro-bind", source, source]
    return cmd


def isolated(binaries, data, config):
    """One networkless bubblewrap sandbox around the entire measurement run."""
    cmd = sandbox()
    for file in suite_files(config):
        cmd += ["--ro-bind", HERE / file, "/suite/benchmarks/blood/" + file]
    cmd += ["--ro-bind", binaries, "/bin", "--ro-bind", data, "/data", "--chdir", "/suite",
            PYTHON, "-I", "-S", "-B", "-c",
            "import json, sys; from pathlib import Path; sys.path.insert(0, '/suite'); "
            "from benchmarks.blood.run import measure; "
            "print(json.dumps(measure(Path('/bin'), Path('/data'), json.load(sys.stdin))))"]
    result = subprocess.run(cmd, input=json.dumps(config).encode(), stdout=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(f"sandbox exited {result.returncode}, no unsandboxed retry")
    return json.loads(result.stdout)


def score(rows):
    hits = sum(item["correct"] for item in rows)
    ratios = [item["speed"] for item in rows if item["speed"] is not None]
    passed = sum(x >= TARGET for x in ratios)
    matched = [x for x in ratios if x > 0]
    return {"passed": hits, "tasks": len(rows), "coverage": hits / len(rows),
            "fast": passed, "timed": len(ratios), "matched": len(matched),
            "speed_coverage": passed / len(ratios) if ratios else None,
            "matched_geomean": geometric_mean(matched) if matched else None}


def verdict(overall, config):
    if (config["coverage_only"] or diagnostic(config) or not config.get("sandbox", True)
            or config.get("drain") != DRAIN
            or set(config["tools"]) != set(TOOLS) or config["scale"] != 1
            or config["trials"] < TRIALS or config["warmups"] < WARMUPS):
        return None
    return (overall["coverage"] >= TARGET and overall["speed_coverage"] >= TARGET
            and (overall["matched_geomean"] or 0) >= TARGET)


def suite_files(config):
    base = ("cases.py", "fixtures.py", "run.py")
    name = diagnostic(config)
    if name in SEPARATE_DATA:
        return (*base, name + ".py", name + "_fixtures.py")
    return (*base, name + ".py") if name else base


def generator(config):
    name = diagnostic(config)
    if name in SEPARATE_DATA:
        return import_module("." + name + "_fixtures", __package__).generate
    return generate


def configuration(args):
    config = {k: getattr(args, k) for k in ("tools", "coverage_only", "trials", "warmups", "seed", "scale")}
    config.update(suite_flags(selected_suite(args)))
    # The independent generator draws unique vessel names from a finite set.
    if config.get("independent") and not 0 < args.scale <= 1:
        raise ValueError("--independent requires 0 < --scale <= 1")
    if diagnostic(config) in ("validation", "confirmation") and args.scale != 1:
        raise ValueError(f"--{diagnostic(config)} uses the fixed scale 1")
    for name in ("extra", "field"):
        if getattr(args, name, False):
            config.update({name: True, "coverage_only": True})
    config.update(sandbox=not args.no_sandbox, target=TARGET, drain=DRAIN,
                  seeds={"small": args.seed, "holdout": args.seed + 1})
    if not config["coverage_only"]:
        config["seeds"]["large"] = args.seed + 2
    return config


def run(args):
    from .releases import verify

    config = configuration(args)
    machine = {"system": platform.system(), "kernel": platform.release(), "arch": platform.machine(),
               "logical_cpus": len(os.sched_getaffinity(0)), "generator_python": platform.python_version()}
    cpuinfo = Path("/proc/cpuinfo").read_text()
    machine["cpu"] = next((s.split(":", 1)[1].strip() for s in cpuinfo.splitlines()
                           if s.startswith("model name")), "unknown")
    report = {"configuration": config, "machine": machine, "fixture_sha256": {},
              "started_utc": datetime.now(timezone.utc).isoformat(),
              "source_sha256": {s: digest(HERE / s) for s in suite_files(config)}}
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD, prefix="blood-") as tmp:
        binaries = Path(tmp) / "bin"
        binaries.mkdir()
        for directory, prefix, names in ((args.reference_dir, "b", TOOLS), (args.app_dir, "s", args.tools)):
            for tool in names:
                copied = binaries / (prefix + tool)
                shutil.copyfile(directory / copied.name, copied)
                copied.chmod(0o500)
        report["versions"] = verify(binaries)
        report["binary_sha256"] = {p.name: digest(p) for p in sorted(binaries.iterdir())}
        data = Path(tmp) / "inputs"
        populate = generator(config)
        for key, seed in config["seeds"].items():
            populate(data / key, large=key == "large", seed=seed, scale=args.scale)
            report["fixture_sha256"][key] = fixture_digest(data / key)
        traces = (measure if args.no_sandbox else isolated)(binaries, data, config)
    report["traces"] = traces
    report["overall"] = score(traces)
    report["families"] = {tool: score([r for r in traces if r["tool"] == tool]) for tool in args.tools}
    report["meets_target"] = verdict(report["overall"], config)
    return report


def summarize(report):
    print("tool    coverage    >=70% speed    matched geometric mean")
    for name, row in [*report["families"].items(), ("all", report["overall"])]:
        coverage = f"{row['passed']}/{row['tasks']}"
        fast = f"{row['fast']}/{row['timed']}" if row["timed"] else "-"
        mean = row["matched_geomean"]
        print(f"{name:7} {coverage:10}  {fast:12}   " + (f"{mean:.2f}x" if mean else "-"))
    for row in report["traces"]:
        if not row["correct"] or row["speed"] is not None and row["speed"] < TARGET:
            print(f"  {row['tool']}/{row['name']}  " +
                  (row["failure"] if not row["correct"] else f"{row['speed']:.3f}x"))
    print({None: "Diagnostic run only", True: "CLI target met", False: "CLI target missed"}[report["meets_target"]])


def tools(text):
    selected = list(dict.fromkeys(text.split(",")))
    if not set(selected) <= set(TOOLS):
        raise argparse.ArgumentTypeError("choose from " + ",".join(TOOLS))
    return selected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-dir", type=Path, default=BUILD / "blood/bin")
    parser.add_argument("--app-dir", type=Path, default=BUILD)
    parser.add_argument("--tools", type=tools, default=list(TOOLS), help="comma-separated subset")
    parser.add_argument("--coverage-only", action="store_true")
    extras = parser.add_mutually_exclusive_group()
    extras.add_argument("--extra", action="store_true", help="check 50 extra diagnostics without timings")
    extras.add_argument("--field", action="store_true", help="check the separate command audit without timings")
    add_speed_options(extras)
    parser.add_argument("--trials", type=int, default=TRIALS)
    parser.add_argument("--warmups", type=int, default=WARMUPS)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--scale", type=float, default=1.0, help="size multiplier for timed fixtures")
    parser.add_argument("--json", type=Path, metavar="FILE")
    parser.add_argument("--no-sandbox", action="store_true", help="run trusted binaries directly on this host")
    args = parser.parse_args(argv)
    if args.coverage_only and selected_suite(args) != "primary":
        parser.error("timed diagnostics cannot use --coverage-only. Use --extra or --field for coverage")
    if args.trials < 1 or args.warmups < 0 or not math.isfinite(args.scale) or args.scale <= 0:
        parser.error("use positive trials and scale, and nonnegative warmups")
    try:
        report = run(args)
        if args.json:
            args.json.write_text(json.dumps(report, indent=2) + "\n")
        summarize(report)
        if report["meets_target"] is None:
            return int(report["configuration"]["coverage_only"] and
                       report["overall"]["passed"] != report["overall"]["tasks"])
        return int(not report["meets_target"])
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(2, f"Blood comparison failed: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
