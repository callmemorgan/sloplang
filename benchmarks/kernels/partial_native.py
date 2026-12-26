"""Count what each kernel costs with proof-guided check elision (--partial).

This measures Clang and GCC builds compiled from the C that `slop build --partial`
produces, using the same driver, adapters, workloads and correctness checks as
`native.py`. Results live in `partial_native.json` and `assets/kernels-partial.*`
so `--partial` stays separate from the `--no-verify` counts in `results.json`.
"""

import argparse
import json
from math import log
import platform
from random import Random
import shlex
import subprocess

from bootstrap.sources import compiler_path
from . import native, report
from .suite import CC, CXX, HERE, ROOT, RUSTC, cached, cases, names, run, version


SAVED = HERE / "partial_native.json"
GRAPHIC = ROOT / "assets/kernels-partial.svg"
BUILDS = ("slop-partial", "slop-partial-gcc")
CHECK_KINDS = ("arith", "progress", "index", "slice", "set", "pop", "divrem")


def _count_sites(source):
    """Run --partial on one kernel and return (c_bytes, check_counts)."""
    from lab import module_proofs, partial_proofs, proven_arithmetic

    compiler = compiler_path()
    app = module_proofs.application(compiler, str(source), None, None, tree=True)
    raw = app["candidate_c"].encode()
    parts = app["module_map"]["parts"]
    site_map = app["module_map"].get("sites", ())
    found_bodies = list(proven_arithmetic.bodies(raw, parts))
    grouped = proven_arithmetic.group_sites(raw, found_bodies, site_map)
    totals = {kind: 0 for kind in range(1, 9)}
    for ksites in grouped.values():
        for kind, *_ in ksites:
            totals[kind] = totals.get(kind, 0) + 1
    code, proof_report = partial_proofs.prepare(compiler, str(source), None, None, keep=False)

    def markers(buf):
        return {
            "progress": sum(buf.count(prefix) for prefix in proven_arithmetic.AFTER_PREFIXES),
            "index": buf.count(b"SL_AT_PROVEN(") + buf.count(b"SL_VEC_AT_PROVEN("),
            "slice": buf.count(b"slop_slice_proven(") + buf.count(b"slop_vec_slice_proven("),
            "set": buf.count(b"SL_VEC_SET_PROVEN(") + buf.count(b"SL_VEC_SET_PLAIN_PROVEN("),
            "pop": buf.count(b"SL_VEC_POP_PROVEN("),
            "divrem": buf.count(b"sl_div_proven(") + buf.count(b"sl_rem_proven("),
        }

    before, after = markers(raw), markers(code)
    checks = {
        "arith": [proof_report["arithmetic"]["sites"], proof_report["arithmetic"]["total"]],
        "progress": [before["progress"] - after["progress"], totals[3]],
        "index": [after["index"] - before["index"], totals[4]],
        "slice": [after["slice"] - before["slice"], totals[5]],
        "set": [after["set"] - before["set"], totals[6]],
        "pop": [after["pop"] - before["pop"], totals[7]],
        "divrem": [after["divrem"] - before["divrem"], totals[8]],
        "proved_functions": sum(1 for row in proof_report["functions"] if row["verification"] == "source"),
        "total_functions": len(proof_report["functions"]),
    }
    return code, checks


def executable(name, build, source_c):
    """Compile one --partial kernel C file with Clang or GCC and link with driver.c."""
    folder = HERE / name
    adapter = folder / "native.c"
    tool = ["gcc"] if build.endswith("gcc") else ["clang"]
    command = [*tool, "-std=gnu11", *native.OPTIMIZE, "-w", "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-c"]
    text = native.C_UNIT.format(source=source_c, adapter=adapter)
    headers = sorted((ROOT / "bootstrap").glob("*.h"))
    library = cached(f"{name}-{build}-unit", [text, source_c, adapter, version(tool), shlex.join(map(str, command)), *headers],
                     lambda made: run([*command, "-", "-o", made], input=text.encode()))
    driver = cached("driver", [HERE / "driver.c", version(["clang"])],
                    lambda made: run(["clang", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-c", HERE / "driver.c", "-o", made]))
    program = cached(f"{name}-{build}-native", [library, driver, version(["clang"])],
                     lambda made: run(["clang", "-pthread", driver, library, "-lm", "-ldl", "-o", made]))
    return library, program


def measure(name, runs=5, counted=True):
    """Measure one kernel under --partial and confirm exact agreement with --no-verify."""
    folder = HERE / name
    code, checks = _count_sites(folder / "kernel.slop")
    source_c = cached(f"{name}-partial-c", [code], lambda made: made.write_bytes(code))
    built = {build: executable(name, build, source_c) for build in BUILDS}
    _, ref_program = native.executable(name, "slop")
    result = {
        "checks": checks,
        "code_bytes": {build: native.code_bytes(name, build, library) for build, (library, _) in built.items()},
    }
    for label in native.WORKLOADS:
        data = getattr(cases(name), label)(Random(f"{name} {label}"))
        path = cached(f"{name}-{label}", [data.hex()], lambda made: made.write_bytes(data))
        ref = json.loads(run([ref_program, path, "1", "uncounted"]))
        rows = {
            build: json.loads(run([program, path, str(runs), *([] if counted else ["uncounted"])]))
            for build, (_, program) in built.items()
        }
        answers = {(ref["status"], *ref["out"], ref["digest"]),
                   *((row["status"], *row["out"], row["digest"]) for row in rows.values())}
        if len(answers) != 1:
            raise AssertionError(f"{name}, {label}: --partial disagrees with --no-verify")
        if (label == "failing_workload") != bool(ref["status"]):
            raise AssertionError(f"{name}, {label}: unexpected status {ref['status']}")
        compact = {}
        for build, row in rows.items():
            calls = row["allocations"] + row["resizes"]
            if bool(calls) != getattr(cases(name), "ALLOCATES", False):
                raise AssertionError(f"{name}, {label}, {build}: {calls} allocator calls")
            if row["leaked_bytes"]:
                raise AssertionError(f"{name}, {label}, {build}: {row['leaked_bytes']} leaked bytes")
            compact[build] = {
                "instructions": row["instructions"][1] if counted else None,
                "branches": row["branches"][1] if counted else None,
                "allocator_calls": calls,
                "releases": row["releases"],
                "peak_heap_bytes": row["peak_heap_bytes"],
                "peak_rss_kib": row["peak_rss_kib"],
            }
        result[label] = {"input_bytes": len(data), "builds": compact}
    return result


def collect(chosen, runs=5):
    """Collect --partial measurements for every chosen kernel."""
    kernels = {name: measure(name, runs=runs) for name in chosen}
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    return {
        "base_revision": revision,
        "machine": f"{platform.system()} {platform.machine()}",
        "tools": {
            "clang": version(CC), "clang++": version(CXX),
            "gcc": version(["gcc"]), "g++": version(["g++"]),
            "rustc": version(RUSTC), "go": version(["go"], "version"),
        },
        "kernels": kernels,
    }


def _check_totals(checks):
    dropped = sum(checks[kind][0] for kind in CHECK_KINDS)
    total = sum(checks[kind][1] for kind in CHECK_KINDS)
    return dropped, total


def ratios(saved, base_results, build, against, label="workload"):
    """Divide one --partial build's instructions by a baseline build from results.json."""
    return {
        name: row[label]["builds"][build]["instructions"]
        / base_results["native"][name][label]["builds"][against]["instructions"]
        for name, row in saved["kernels"].items()
    }


def partial_table(saved, base_results=None):
    """Show --partial instructions per input byte, dropped checks and ratios to Rust and C++."""
    base_results = base_results or json.loads(report.RESULTS.read_text())
    compared = [
        ratios(saved, base_results, "slop-partial", "rust-checked"),
        ratios(saved, base_results, "slop-partial", "cpp-checked"),
        ratios(saved, base_results, "slop-partial", "rust"),
        ratios(saved, base_results, "slop-partial", "cpp"),
        ratios(saved, base_results, "slop-partial-gcc", "cpp-gcc"),
    ]
    rows = []
    all_dropped = all_total = 0
    for name, costs in sorted(saved["kernels"].items()):
        load = costs["workload"]
        per_byte = [f"{load['builds'][b]['instructions'] / load['input_bytes']:.1f}" for b in BUILDS]
        dropped, total = _check_totals(costs["checks"])
        all_dropped += dropped
        all_total += total
        rows.append([
            f"[{name}]({name}/kernel.slop)", *per_byte, f"{dropped}/{total}",
            *(f"{pair[name]:.2f}" for pair in compared),
        ])
    rows.append([
        "**Geometric mean**", "", "", f"**{all_dropped}/{all_total}**",
        *(f"**{native.geometric_mean(pair.values()):.2f}**" for pair in compared),
    ])
    return report.table([
        "Instructions per input byte", "Slop (`--partial`)", "Slop (`--partial`, GCC)",
        "Checks dropped", "÷ Rust, checked", "÷ C++, checked", "÷ Rust", "÷ C++", "GCC ÷ C++, GCC",
    ], rows)


TABLES = {"native partial": partial_table}


def _dot_panel(x, y, width, height, title, subtitle, pairs, order, labels):
    """Draw one log-scale ratio dot-plot matching report.py's visual style."""
    shapes = [
        report.text(x, y, title, 25, weight=600),
        report.text(x, y + 28, subtitle, 18, report.SOFT),
    ]
    for i, (language, label) in enumerate(labels):
        shapes += [
            f'<circle cx="{x + 7 + 290 * i}" cy="{y + 58}" r="7" fill="{report.COLORS[language]}"/>',
            report.text(x + 21 + 290 * i, y + 64, label, 18),
        ]
    left, right, top = x + 158, x + width - 20, y + 104
    everything = [value for row in pairs.values() for value in row.values()]
    ticks = [t for t in (.25, .5, 1, 2, 4) if t >= min(everything) / 2 and t <= max(everything) * 2]
    low, high = min(ticks[0], min(everything) * .95), max(ticks[-1], max(everything) * 1.05)

    def place(value):
        return left + (right - left) * log(value / low) / log(high / low)

    step = (height - 150) / len(order)
    bottom = top + step * len(order)
    for tick in ticks:
        label = "same" if tick == 1 else f"{tick:g}x"
        shapes.append(report.text(place(tick), top - 10, label, 17, report.SOFT, "middle"))
        style = (f'stroke="{report.SOFT}" stroke-width="1.5" stroke-dasharray="6 4"'
                 if tick == 1 else f'stroke="{report.GRID}"')
        shapes.append(f'<path d="M{place(tick):.1f} {top}V{bottom:.1f}" {style}/>')
    for i, name in enumerate(order):
        middle = top + step * (i + .5)
        ends = [place(pairs[language][name]) for language in pairs]
        shapes.append(report.text(left - 14, middle + 6, name.replace("_", " "), 18, anchor="end"))
        for end, side in zip(ends, (-5, 5)):
            shapes.append(f'<path d="M{place(1):.1f} {middle + side:.1f}H{end:.1f}" stroke="{report.GRID}" stroke-width="2"/>')
        for language, end, side in zip(pairs, ends, (-5, 5)):
            shapes.append(f'<circle cx="{end:.1f}" cy="{middle + side:.1f}" r="7" '
                          f'fill="{report.COLORS[language]}" stroke="{report.SURFACE}" stroke-width="2"/>')
    means = [native.geometric_mean(pairs[language].values()) for language in pairs]
    shapes.append(report.text(
        x, bottom + 34,
        f"Geometric mean: {means[0]:.3f}x {labels[0][1].removeprefix('compared with ')} and "
        f"{means[1]:.3f}x {labels[1][1].removeprefix('compared with ')}.",
        18, report.SOFT,
    ))
    return shapes


def draw(saved, base_results=None):
    """Draw a separate two-panel graphic for --partial native instruction ratios."""
    base_results = base_results or json.loads(report.RESULTS.read_text())
    width, height = 1600, 1060
    checked_pairs = {
        "rs": ratios(saved, base_results, "slop-partial", "rust-checked"),
        "cpp": ratios(saved, base_results, "slop-partial", "cpp-checked"),
    }
    release_pairs = {
        "rs": ratios(saved, base_results, "slop-partial", "rust"),
        "cpp": ratios(saved, base_results, "slop-partial", "cpp"),
    }
    order = sorted(checked_pairs["rs"], key=lambda name: checked_pairs["rs"][name] * checked_pairs["cpp"][name])
    dropped = sum(_check_totals(row["checks"])[0] for row in saved["kernels"].values())
    total = sum(_check_totals(row["checks"])[1] for row in saved["kernels"].values())
    nv_ratio = native.geometric_mean(ratios(saved, base_results, "slop-partial", "slop").values())
    gcc_ratio = native.geometric_mean(ratios(saved, base_results, "slop-partial-gcc", "cpp-gcc").values())
    shapes = [
        report.text(60, 72, "Native code with proof-guided check elision (--partial)", 36, weight=700),
        report.text(
            60, 106,
            f"20 kernels on {saved['base_revision'][:8]}: {dropped} of {total} checked sites dropped by proofs "
            f"({nv_ratio:.3f}x --no-verify Clang; {gcc_ratio:.3f}x checked G++ with GCC).",
            20, report.SOFT,
        ),
        *_dot_panel(
            60, 160, 720, 810,
            "Compared with checked Rust and C++",
            "Clang --partial vs Rust and C++ builds that check overflow and indices",
            checked_pairs, order, (("rs", "compared with checked Rust"), ("cpp", "compared with checked C++")),
        ),
        *_dot_panel(
            820, 160, 720, 810,
            "Compared with release Rust and C++",
            "Clang --partial vs usual release builds without overflow or C++ index checks",
            release_pairs, order, (("rs", "compared with release Rust"), ("cpp", "compared with release C++")),
        ),
        report.text(
            60, height - 46,
            "Left of the dashed line, Slop runs fewer instructions. Counts cover the kernel only, at -O3 with Clang and Rust. "
            "Kept separate from --no-verify counts, tokens and trials. Not run times.",
            17, report.SOFT,
        ),
    ]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'font-family="{report.FONT}" role="img" aria-label="Instruction counts for 20 kernels built with --partial">\n'
        f'<rect width="{width}" height="{height}" fill="{report.SURFACE}"/>\n'
        + "\n".join(shapes) + "\n</svg>\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kernels", nargs="*", help="kernels to measure (default: all)")
    parser.add_argument("--runs", type=int, default=5, help="measured runs per workload, after one warm-up")
    parser.add_argument("--save", action="store_true", help=f"write {SAVED.name}, redraw the graphic and update README")
    parser.add_argument("--chart-only", action="store_true", help="redraw the graphic and README table from saved JSON")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.save and args.kernels:
        parser.error("--save needs every kernel")
    if args.chart_only:
        saved = json.loads(SAVED.read_text())
    else:
        saved = collect(args.kernels or names(), runs=args.runs)
        if args.save:
            SAVED.write_text(json.dumps(saved, indent=1, sort_keys=True) + "\n")
    if args.save or args.chart_only:
        base = json.loads(report.RESULTS.read_text())
        GRAPHIC.write_text(draw(saved, base))
        subprocess.run(["rsvg-convert", "--zoom=2", "-o", GRAPHIC.with_suffix(".png"), GRAPHIC], check=True)
        report.PAGE.write_text(report.update_page(report.PAGE.read_text(), saved, TABLES))
        print(f"wrote {SAVED.relative_to(ROOT)}, {GRAPHIC.relative_to(ROOT)} and {GRAPHIC.with_suffix('.png').relative_to(ROOT)}")
        return
    if args.json:
        print(json.dumps(saved, indent=2, sort_keys=True))
        return
    print(partial_table(saved))


if __name__ == "__main__":
    main()
