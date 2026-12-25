"""Count what each kernel costs as native code: instructions, code size and memory.

An instruction count barely changes between runs, even on a busy computer.
Time and cycles do, so they only appear with --time. Every kernel must first
return the same answer from all builds.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from math import exp, log
from pathlib import Path
from random import Random
import shlex

from .suite import CXX, CXX_CHECKS, HERE, JOBS, ROOT, RUST_CHECKS, RUSTC, cached, cases, names, run, translate, version


# Slop checks arithmetic, indices and conversions while it runs. The first three
# builds share a compiler backend and those checks. The others show what the
# checks cost, and what a second C and C++ compiler makes of the same source.
MATCHED = ("slop", "rust-checked", "cpp-checked")
BUILDS = (*MATCHED, "rust", "cpp", "slop-gcc", "cpp-gcc")
WORKLOADS = ("workload", "failing_workload")
# Some systems make C compilers add stack canaries and similar guards. Rust adds none, so turn them off.
OPTIMIZE = ["-O3", "-ffunction-sections", "-fdata-sections", "-fno-stack-protector", "-fno-stack-clash-protection",
            "-fcf-protection=none", "-U_FORTIFY_SOURCE"]
C_UNIT = """#define main program_main
#include "{source}"
#undef main
void bench_use(const void *data, size_t bytes);
#include "{adapter}"
"""
CXX_UNIT = """#define main program_main
#include "{source}"
#undef main
extern "C" void bench_use(const void *data, std::size_t bytes);
#include "{adapter}"
extern "C" void bench_prepare(const std::uint8_t *data, std::size_t len) {{ prepare({{data, len}}); }}
extern "C" int bench_run(std::int64_t *out) {{ return run(out) ? 0 : 1; }}
"""
RUST_UNIT = """#![allow(dead_code)]
include!("{source}");
unsafe extern "C" {{ safe fn bench_use(data: *const core::ffi::c_void, bytes: usize); }}
include!("{adapter}");
#[unsafe(no_mangle)]
pub unsafe extern "C" fn bench_prepare(data: *const u8, len: usize) {{
    unsafe {{ prepare(core::slice::from_raw_parts(data, len)) }}
}}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn bench_run(out: &mut [i64; 4]) -> i32 {{
    i32::from(!unsafe {{ run(out) }})
}}
"""


def unit(name, build):
    """Return a build's combined source and the command that compiles it."""
    folder = HERE / name
    if build.startswith("slop"):
        source, adapter, text = translate(folder / "kernel.slop"), folder / "native.c", C_UNIT
        tool = ["gcc"] if build.endswith("gcc") else ["clang"]
        command = [*tool, "-std=gnu11", *OPTIMIZE, "-w", "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-c"]
    elif build.startswith("cpp"):
        source, adapter, text = folder / "kernel.cpp", folder / "native.cpp", CXX_UNIT
        tool = ["g++"] if build.endswith("gcc") else CXX
        # G++ has no check for unsigned overflow, so its build only checks indices.
        checks = {"cpp-checked": CXX_CHECKS, "cpp-gcc": CXX_CHECKS[:1]}.get(build, [])
        command = [*tool, "-std=c++23", *OPTIMIZE, *checks, "-x", "c++", "-c"]
    else:
        source, adapter, text = folder / "kernel.rs", folder / "native.rs", RUST_UNIT
        tool = RUSTC
        command = [*tool, "--edition=2024", "--crate-type=staticlib", "--crate-name=kernel", "-C", "opt-level=3", "-C", "panic=abort",
                   "-C", "codegen-units=1", *(RUST_CHECKS if "checked" in build else [])]
    return tool, command, text.format(source=source, adapter=adapter), (source, adapter)


def executable(name, build):
    tool, command, text, files = unit(name, build)
    headers = sorted((ROOT / "bootstrap").glob("*.h")) if build.startswith("slop") else []
    library = cached(f"{name}-{build}-unit", [text, *files, version(tool), shlex.join(map(str, command)), *headers],
                     lambda made: run([*command, "-", "-o", made], input=text.encode()))
    driver = cached("driver", [HERE / "driver.c", version(["clang"])],
                    lambda made: run(["clang", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-c", HERE / "driver.c", "-o", made]))
    linker = [*CXX] if build.startswith("cpp") else ["clang"]
    program = cached(f"{name}-{build}-native", [library, driver, version(linker)],
                     lambda made: run([*linker, "-pthread", driver, library, "-lm", "-ldl", "-o", made]))
    return library, program


def code_bytes(name, build, library):
    """Measure the code that bench_run can reach, without the shared libraries."""
    def link(made):
        # A Rust archive also holds the standard library. Keep only this crate.
        objects = [library]
        if build.startswith("rust"):
            crate = [member for member in run(["ar", "t", library]).decode().split() if member.startswith("made.")]
            objects = [Path(f"{made}-{i}.o") for i in range(len(crate))]
            for path, member in zip(objects, crate):
                path.write_bytes(run(["ar", "p", library, member]))
        run(["ld", "-r", "--gc-sections", "-u", "bench_run", *objects, "-o", made])
    reached = cached(f"{name}-{build}-reached", [library, version(["ld"])], link)
    sizes = [line.split() for line in run(["size", "-A", reached]).decode().splitlines() if line.startswith(".")]
    return sum(int(size) for section, size, *_ in sizes if section.startswith(".text"))


def measure(name, builds=BUILDS, runs=5, counted=True):
    """Return each build's costs. Raise an error if any two builds disagree.

    With counted=False, a computer that doesn't allow counting only leaves out the instruction, branch and cycle counts.
    """
    built = {build: executable(name, build) for build in builds}
    result = {"code_bytes": {build: code_bytes(name, build, library) for build, (library, _) in built.items()}}
    for label in WORKLOADS:
        data = getattr(cases(name), label)(Random(f"{name} {label}"))
        path = cached(f"{name}-{label}", [data.hex()], lambda made: made.write_bytes(data))
        rows = {build: json.loads(run([program, path, str(runs), *([] if counted else ["uncounted"])])) for build, (_, program) in built.items()}
        answers = {(row["status"], *row["out"], row["digest"]) for row in rows.values()}
        if len(answers) != 1:
            raise AssertionError(f"{name}, {label}: the builds disagree: {[(b, r['status'], r['out'], r['digest']) for b, r in rows.items()]}")
        if (label == "failing_workload") != bool(rows["slop"]["status"]):
            raise AssertionError(f"{name}, {label}: unexpected status {rows['slop']['status']}")
        for build, row in rows.items():
            calls = row["allocations"] + row["resizes"]
            if bool(calls) != getattr(cases(name), "ALLOCATES", False):
                raise AssertionError(f"{name}, {label}, {build}: {calls} allocator calls. Only a kernel with ALLOCATES may make any")
            if row["leaked_bytes"]:
                raise AssertionError(f"{name}, {label}, {build}: {row['leaked_bytes']} bytes still allocated after the run")
        result[label] = {"input_bytes": len(data), "builds": rows}
    return result


def geometric_mean(values):
    values = list(values)
    return exp(sum(map(log, values)) / len(values))


def prepare(chosen, jobs, builds=BUILDS):
    """Build everything first, so that slow compilers can share the allowed jobs."""
    with ThreadPoolExecutor(jobs) as pool:
        for job in [pool.submit(executable, name, build) for name in chosen for build in builds]:
            job.result()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kernels", nargs="*", help="kernels to measure (default: all)")
    parser.add_argument("--runs", type=int, default=5, help="measured runs per workload, after one warm-up")
    parser.add_argument("--jobs", type=int, default=JOBS, help="builds to run at once (default: KERNEL_JOBS or 2)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    chosen = args.kernels or names()
    prepare(chosen, args.jobs)
    results = {name: measure(name, runs=args.runs) for name in chosen}
    if args.json:
        print(json.dumps(results, indent=2))
        return
    for label in WORKLOADS:
        print(f"\n{label.replace('_', ' ')}: instructions per input byte, allocator calls")
        print(f"{'':18}" + "".join(f"{build:>18}" for build in BUILDS))
        for name, result in results.items():
            rows = result[label]["builds"]
            print(f"{name:18}" + "".join(
                f"{rows[b]['instructions'][1] / result[label]['input_bytes']:12.2f}{rows[b]['allocations'] + rows[b]['resizes']:6}"
                for b in BUILDS))
    print("\nbytes of code")
    for name, result in results.items():
        print(f"{name:18}" + "".join(f"{result['code_bytes'][b]:18,}" for b in BUILDS))


if __name__ == "__main__":
    main()
