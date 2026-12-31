"""Differential parity, adversarial fuzzing, and sanitizer tests for the native Slop proof kernel."""

import atexit
from copy import deepcopy
import errno
import json
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from bootstrap.program_test import CC
from bootstrap.test_packages import digest
from lab import (
    certificates,
    division_kernel,
    effect_logic,
    integer_kernel as kernel,
    integer_search,
    local_ranges,
    native_kernel,
    product_kernel,
    range_kernel,
    replay_terms as rt,
    slice_terms,
    verified,
)
from tools import check_kernel_proof, replay_proofs


SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc"))
NATIVE_ENTRY = ROOT / "tools/native_kernel/main.slop"
CASES_JSON = ROOT / "proofs/kernel/cases.json"


def build_native_verifier(dest_dir: Path, *, sanitize: bool = False) -> Path:
    """Compile tools/native_kernel/main.slop offline via build/slopc into a standalone C11 binary."""
    c_path = dest_dir / ("slop-verify-san.c" if sanitize else "slop-verify.c")
    bin_path = dest_dir / ("slop-verify-san" if sanitize else "slop-verify")
    gen = subprocess.run(
        [str(SLOPC), "--root", str(ROOT), "--file", str(NATIVE_ENTRY)],
        capture_output=True,
        check=False,
        timeout=60,
    )
    if gen.returncode != 0:
        raise RuntimeError(f"slopc failed:\n{gen.stderr.decode(errors='replace')}")
    c_path.write_bytes(gen.stdout)
    flags = [
        *CC, "-std=c11",
        "-DSLOP_RECURSION_LIMIT=16384",
        f"-I{ROOT / 'bootstrap'}",
        "-pthread",
    ]
    if sanitize:
        flags += ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined"]
    else:
        flags += ["-O2"]
    math_lib = ["-Wl,--as-needed", "-lm"] if sys.platform == "linux" else ["-lm"]
    flags += ["-x", "c", "-", *math_lib, "-o", str(bin_path)]
    comp = subprocess.run(flags, input=gen.stdout, capture_output=True, check=False, timeout=600)
    if comp.returncode != 0:
        raise RuntimeError(f"cc failed:\n{comp.stderr.decode(errors='replace')}")
    return bin_path


def python_decide(case: dict, budget_limit: int = kernel.MAX_WORK) -> str:
    """Reference Python proof-kernel verdict ('accept' or 'reject') for one question dict."""
    checker = case.get("checker")
    if checker not in ("scalar", "slices", "ranges", "model", "operand", "linked"):
        return "reject"
    raw_nodes = case.get("nodes")
    if type(raw_nodes) is not list:
        return "reject"
    has_w = "witness" in case
    has_r = "refutation" in case
    if has_w == has_r:
        return "reject"
    kind = "witness" if has_w else "refutation"
    evidence = case[kind]
    bval = case.get("budget", budget_limit)
    if type(bval) is not int or bval < 0:
        return "reject"
    budget = kernel.Budget(bval)
    try:
        nodes = [tuple(n) for n in raw_nodes]
    except TypeError:
        return "reject"
    problems = {
        "scalar": division_kernel.Problem,
        "slices": division_kernel.Problem,
        "model": product_kernel.ModelProblem,
        "operand": lambda ns, _: kernel.Problem(ns),
        "linked": division_kernel.InstructionProblem,
    }
    try:
        if checker == "ranges":
            range_kernel.check(nodes, evidence, budget, witness=(kind == "witness"))
        elif kind == "witness":
            if checker in ("operand", "linked"):
                return "reject"
            lowered = slice_terms.lower(nodes) if checker == "slices" else kernel.well_formed(nodes)
            kernel.evaluate(lowered, evidence)
        else:
            lowered = slice_terms.lower(nodes) if checker in ("slices", "operand", "linked") else kernel.well_formed(nodes)
            problems[checker](lowered, budget).refute(evidence, budget)
        return "accept"
    except kernel.Invalid:
        return "reject"


def run_native_batch(binary: Path, cases: list, work: Path, *, extra_args=(), env=None):
    """Run the native verifier on a batch of question dicts and return list of 'accept'/'reject'."""
    batch_path = work / "batch.json"
    batch_path.write_text(json.dumps({"questions": cases}, separators=(",", ":")), encoding="utf-8")
    ran = subprocess.run(
        [str(binary), *extra_args, str(batch_path)],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    if ran.returncode not in (0, 1):
        raise AssertionError(
            f"native verifier failed with exit {ran.returncode}:\nSTDOUT:\n{ran.stdout}\nSTDERR:\n{ran.stderr}"
        )
    lines = ran.stdout.splitlines()
    if len(lines) != len(cases) + 1:
        raise AssertionError(f"expected {len(cases)+1} lines, got {len(lines)}:\n{ran.stdout}\n{ran.stderr}")
    verdicts = []
    for i, line in enumerate(lines[:-1], 1):
        prefix = f"{batch_path} {i} "
        if not line.startswith(prefix):
            raise AssertionError(f"malformed output line {i}: {line!r}")
        v = line[len(prefix):]
        if v not in ("accept", "reject"):
            raise AssertionError(f"invalid verdict {v!r}")
        verdicts.append(v)
    accepted = verdicts.count("accept")
    rejected = verdicts.count("reject")
    expected_summary = f"{accepted} accepted, {rejected} rejected"
    if lines[-1] != expected_summary:
        raise AssertionError(f"summary mismatch: {lines[-1]!r} != {expected_summary!r}")
    expected_rc = 0 if rejected == 0 and accepted > 0 else 1
    if ran.returncode != expected_rc:
        raise AssertionError(f"exit status {ran.returncode} != {expected_rc}")
    return verdicts


_SHARED_BUILD_DIR = None
_SHARED_BINARY = None
_SHARED_SLOPC32 = None
_SHARED_SLOPC32_CHECKED = False


def shared_native_binary() -> Path:
    global _SHARED_BUILD_DIR, _SHARED_BINARY
    if _SHARED_BINARY is None:
        _SHARED_BUILD_DIR = tempfile.TemporaryDirectory(prefix="slop-native-kernel-")
        atexit.register(_SHARED_BUILD_DIR.cleanup)
        _SHARED_BINARY = build_native_verifier(Path(_SHARED_BUILD_DIR.name).resolve(), sanitize=False)
    return _SHARED_BINARY


def shared_slopc32() -> Path | None:
    """Return a runnable 32-bit slopc if build/slopc32 exists or cc -m32 / zig can build one."""
    global _SHARED_SLOPC32, _SHARED_SLOPC32_CHECKED
    if _SHARED_SLOPC32_CHECKED:
        return _SHARED_SLOPC32
    _SHARED_SLOPC32_CHECKED = True
    existing = ROOT / "build/slopc32"
    if existing.is_file():
        _SHARED_SLOPC32 = existing
        return _SHARED_SLOPC32
    if sys.platform != "linux" or platform.machine() != "x86_64":
        return None
    shared_native_binary()
    dest = Path(_SHARED_BUILD_DIR.name) / "slopc32"
    # Probe cc -m32 first (fast when gcc-multilib is installed, e.g. CI).
    probe = subprocess.run(
        [*CC, "-m32", "-x", "c", "-", "-o", str(dest)],
        input=b"int main(void){return 0;}\n",
        capture_output=True,
        check=False,
        timeout=15,
    )
    use_m32 = probe.returncode == 0
    if use_m32:
        try:
            run_p = subprocess.run([str(dest)], capture_output=True, timeout=5)
            use_m32 = run_p.returncode == 0
        except OSError:
            use_m32 = False
    zig = shutil.which(os.environ.get("ZIG", "zig"))
    if not use_m32 and not zig:
        return None
    from bootstrap.sources import compiler_source
    gen = subprocess.run(
        [str(SLOPC), "--compiler"],
        input=compiler_source().encode(),
        capture_output=True,
        check=False,
        timeout=60,
    )
    if gen.returncode != 0:
        return None
    if use_m32:
        cmd = [*CC, "-std=c11", "-m32", "-O1", f"-I{ROOT / 'bootstrap'}", "-pthread", "-x", "c", "-", "-Wl,--as-needed", "-lm", "-o", str(dest)]
    else:
        cmd = [zig, "cc", "-target", "x86-linux-musl", "-std=c11", "-O1", f"-I{ROOT / 'bootstrap'}", "-pthread", "-x", "c", "-", "-lm", "-o", str(dest)]
    comp = subprocess.run(cmd, input=gen.stdout, capture_output=True, check=False, timeout=300)
    if comp.returncode != 0:
        return None
    try:
        subprocess.run([str(dest)], input=b"", capture_output=True, timeout=10)
    except OSError as exc:
        if exc.errno == errno.ENOEXEC:
            return None
        raise
    _SHARED_SLOPC32 = dest
    return _SHARED_SLOPC32


class NativeKernelBase(unittest.TestCase):
    """Reuse one compiled native verifier binary across test classes."""

    _binary = None

    @classmethod
    def setUpClass(cls):
        cls._binary = shared_native_binary()

    def assert_parity(self, cases: list, *, label: str = ""):
        with tempfile.TemporaryDirectory(prefix="slop-parity-") as tmp:
            native = run_native_batch(self._binary, cases, Path(tmp).resolve())
        for i, (case, got) in enumerate(zip(cases, native, strict=True)):
            want = python_decide(case)
            self.assertEqual(
                got, want,
                f"parity mismatch [{label}] case #{i} ({case.get('why', case.get('checker'))}): "
                f"native={got} python={want}\ncase={json.dumps(case)[:400]}",
            )


class FixedCasesParityTests(NativeKernelBase):
    def test_zero_cut_elimination_budget(self):
        # x <= 0, y >= 1, y <= x. The left branch eliminates x using
        # the cut row, whose explicit zero constant still costs one unit.
        nodes = [["Int", "x"], ["Int", "y"], ["int", 0], ["int", 1],
                 ["<=", 0, 2], [">=", 1, 3], ["<=", 1, 0], ["and", 4, 5, 6]]
        refutation = ["cut", 1, 0, [[2, 1, 2], [3, 4, 1]], [[0, 3, 1]]]
        cases = []
        for checker in ("scalar", "slices", "model", "operand", "linked"):
            for budget, expected in ((71, "reject"), (72, "accept")):
                case = {"checker": checker, "nodes": nodes, "refutation": refutation, "budget": budget}
                self.assertEqual(python_decide(case), expected, case)
                cases.append(case)
        self.assert_parity(cases, label="zero cut")

    def test_all_lean_reference_cases_match_100_percent(self):
        cases = json.loads(CASES_JSON.read_bytes())["questions"]
        with tempfile.TemporaryDirectory(prefix="slop-cases-") as tmp:
            native = run_native_batch(self._binary, cases, Path(tmp).resolve())
        self.assertEqual(len(native), len(cases))
        for i, (case, got) in enumerate(zip(cases, native, strict=True), 1):
            py = python_decide(case)
            self.assertEqual(got, case["expected"], f"case #{i} ({case['why']}): native={got} expected={case['expected']}")
            self.assertEqual(got, py, f"case #{i} ({case['why']}): native={got} python={py}")

    def test_stdin_input_mode_matches_file_mode(self):
        data = CASES_JSON.read_bytes()
        ran = subprocess.run([str(self._binary), "-"], input=data, capture_output=True, timeout=60)
        self.assertEqual(ran.returncode, 1)
        lines = ran.stdout.decode().splitlines()
        self.assertEqual(lines[-1], "16 accepted, 104 rejected")
        self.assertTrue(lines[0].startswith("- 1 accept"))


class BigIntArithmeticParityTests(NativeKernelBase):
    def test_exact_2048_bit_boundaries_and_overflow_rejection(self):
        max2048 = (1 << 2048) - 1
        over2048 = 1 << 2048
        cases = []
        # Exact boundary literals accepted, 2^2048 and -2^2048 rejected.
        for val, ok in (
            (0, True), (1, True), (-1, True),
            ((1 << 63) - 1, True), (-(1 << 63), True), (1 << 63, True),
            ((1 << 64) - 1, True), (-(1 << 64), True), (1 << 64, True),
            ((1 << 128) - 1, True), (-(1 << 128), True),
            (max2048, True), (-max2048, True),
            (over2048, False), (-over2048, False), (1 << 3000, False), (-(1 << 3000), False),
        ):
            cases.append({
                "why": f"literal {val.bit_length()}b neg={val < 0}",
                "checker": "scalar",
                "nodes": [["Int", "x"], ["int", val], ["=", 0, 1]],
                "witness": [val],
            })
            # Check overflow on arithmetic ops (+, -, *)
            if ok and val == max2048:
                cases.append({
                    "why": "max2048 + 1 overflows",
                    "checker": "scalar",
                    "nodes": [["Int", "x"], ["int", 1], ["+", 0, 1], ["int", 0], [">", 2, 3]],
                    "witness": [max2048],
                })
                cases.append({
                    "why": "-max2048 - 1 overflows",
                    "checker": "scalar",
                    "nodes": [["Int", "x"], ["int", 1], ["-", 0, 1], ["int", 0], ["<", 2, 3]],
                    "witness": [-max2048],
                })
                cases.append({
                    "why": "max2048 - max2048 = 0 stays in bounds",
                    "checker": "scalar",
                    "nodes": [["Int", "x"], ["-", 0, 0], ["int", 0], ["=", 1, 2]],
                    "witness": [max2048],
                })
                cases.append({
                    "why": "2^1024 * 2^1024 overflows 2048 bits",
                    "checker": "scalar",
                    "nodes": [["Int", "x"], ["*", 0, 0], ["int", 0], [">", 1, 2]],
                    "witness": [1 << 1024],
                })
                cases.append({
                    "why": "(2^1024 - 1) * (2^1024 - 1) fits in 2048 bits",
                    "checker": "scalar",
                    "nodes": [["Int", "x"], ["*", 0, 0], ["int", ((1 << 1024) - 1) ** 2], ["=", 1, 2]],
                    "witness": [(1 << 1024) - 1],
                })
        # Cut bound at 2^2048-1 vs 2^2048.
        cases.append({
            "why": "cut at 2^2048 rejected",
            "checker": "scalar",
            "nodes": [["Int", "x"], ["int", 2], [">=", 0, 1], ["int", 0], ["<=", 0, 3], ["and", 2, 4]],
            "refutation": ["cut", 1, over2048, [[0, 2, 1]], [[1, 2, 1]]],
        })
        cases.append({
            "why": "cut at 2^2048-1 accepted",
            "checker": "scalar",
            "nodes": [["Int", "x"], ["int", 2], [">=", 0, 1], ["int", 0], ["<=", 0, 3], ["and", 2, 4]],
            "refutation": ["cut", 1, max2048, [[1, 0, 1]], [[1, 2, 1]]],
        })
        self.assert_parity(cases, label="bigint-boundaries")

    def test_random_multi_limb_arithmetic_divmod_quot_gcd_and_normalize(self):
        rng = random.Random(20260420)
        cases = []
        interesting = [
            0, 1, -1, 2, -2, 3, -3, 7, -7,
            (1 << 31) - 1, -(1 << 31), (1 << 32) - 1, 1 << 32, -(1 << 32),
            (1 << 63) - 1, -(1 << 63), (1 << 63) + 1, (1 << 64) - 1, 1 << 64, -(1 << 64),
            (1 << 96) - 1, (1 << 128) + 123456789, -(1 << 128) - 987654321,
            (1 << 512) - 1, -(1 << 512) + 7,
            (1 << 1020) + (1 << 500) + 1,
            (1 << 2047) - 1, -(1 << 2047) + 1,
        ]
        for _ in range(30):
            bits = rng.choice([16, 32, 63, 64, 65, 96, 128, 256, 512, 1000, 1800, 2040])
            v = rng.getrandbits(bits)
            interesting.append(v if rng.random() < 0.5 else -v)

        # Test +, -, *, div, mod, quot, comparisons on multi-limb pairs.
        for _ in range(120):
            a = rng.choice(interesting)
            b = rng.choice(interesting)
            for op in ("+", "-", "*", "div", "mod", "quot"):
                if op == "+":
                    res = a + b
                elif op == "-":
                    res = a - b
                elif op == "*":
                    res = a * b
                elif op == "div":
                    res = a // b if b > 0 else None
                elif op == "mod":
                    res = a % b if b > 0 else None
                else:
                    res = kernel.trunc_div(a, b) if b != 0 else None
                if res is not None and res.bit_length() <= 2048:
                    cases.append({
                        "why": f"bigint {op}",
                        "checker": "scalar",
                        "nodes": [["Int", "a"], ["Int", "b"], [op, 0, 1], ["int", res], ["=", 2, 3]],
                        "witness": [a, b],
                    })
                    # Also test off-by-1 rejection.
                    wrong = res + 1 if (res + 1).bit_length() <= 2048 else res - 1
                    cases.append({
                        "why": f"bigint {op} off-by-1",
                        "checker": "scalar",
                        "nodes": [["Int", "a"], ["Int", "b"], [op, 0, 1], ["int", wrong], ["=", 2, 3]],
                        "witness": [a, b],
                    })
                elif res is None:
                    # Undefined division must reject witness.
                    cases.append({
                        "why": f"bigint {op} undef",
                        "checker": "scalar",
                        "nodes": [["Int", "a"], ["Int", "b"], [op, 0, 1], ["int", 0], ["=", 2, 3]],
                        "witness": [a, b],
                    })

        # Test multi-limb GCD & normalize (ceil rounding) + eliminate in refutations!
        for bits in (65, 130, 500, 1000):
            g = (1 << bits) + 17
            # g*x <= 2*g - 1  --> normalizes to x <= 1  (wait: g*x - (2*g-1) <= 0 => x + ceil(-(2g-1)/g) = x - 1 <= 0)
            # g*x >= 2*g      --> -g*x + 2*g <= 0 => -x + 2 <= 0 => x >= 2
            # Contradiction via boolean propagation (opposite normalized rows)!
            cases.append({
                "why": f"multilimb normalize {bits}b unsat",
                "checker": "scalar",
                "nodes": [
                    ["Int", "x"], ["int", g], ["*", 0, 1],
                    ["int", 2 * g - 1], ["<=", 2, 3],
                    ["int", 2 * g], [">=", 2, 5],
                    ["and", 4, 6],
                ],
                "refutation": [],
            })
            # Negative constant rounding: g*x <= -2*g - 1 -> x <= -3, and g*x >= -2*g -> x >= -2
            cases.append({
                "why": f"multilimb normalize neg {bits}b unsat",
                "checker": "scalar",
                "nodes": [
                    ["Int", "x"], ["int", g], ["*", 0, 1],
                    ["int", -2 * g - 1], ["<=", 2, 3],
                    ["int", -2 * g], [">=", 2, 5],
                    ["and", 4, 6],
                ],
                "refutation": [],
            })
            # Multi-limb eliminate with non-trivial gcd (3*g and 5*g):
            # 3*g*x <= 3*g*10 - 1  and  5*g*x >= 5*g*10  -> contradiction after normalization/elimination
            a_coef = 3 * g
            b_coef = 5 * g
            nodes = [
                ["Int", "x"], ["Int", "y"],
                ["int", a_coef], ["*", 2, 0], ["int", b_coef], ["*", 4, 1], ["+", 3, 5],
                ["int", g - 1], ["<=", 6, 7],
                ["int", 2 * a_coef], ["*", 9, 0], ["int", 2 * b_coef], ["*", 11, 1], ["+", 10, 12],
                ["int", 2 * g], [">=", 13, 14],
                ["and", 8, 15],
            ]
            steps = integer_search.refutation(kernel.Problem([tuple(n) for n in nodes]), kernel.Budget())
            cases.append({
                "why": f"multilimb eliminate {bits}b",
                "checker": "scalar",
                "nodes": nodes,
                "refutation": steps,
            })
        self.assert_parity(cases, label="bigint-random")


class KernelRulesMutationParityTests(NativeKernelBase):
    def test_integer_product_division_slice_range_count_mutations(self):
        cases = []

        # 1. Resolution positive + negative mutations (from lab/test_integer_kernel.py).
        nodes_res = [
            ["Bool", "a"], ["Bool", "b"],
            ["or", 0, 1],
            ["not", 0], ["or", 3, 1],
            ["not", 1],
            ["and", 2, 4, 5],
        ]
        prob_res = kernel.Problem([tuple(n) for n in nodes_res])
        good_res = integer_search.resolution(prob_res, kernel.Budget())
        cases.append({"why": "res good", "checker": "scalar", "nodes": nodes_res, "refutation": good_res})
        for bad in (
            ["resolve"],
            good_res[:-1],
            good_res + [good_res[-1]],
            ["resolve", [0, 0, 1]],
            ["resolve", [-1, 1, 2]],
            ["resolve", [1, 2, 0]],
            ["resolve", [1, 2, True]],
            ["resolve", [True, 2, 2]],
            ["resolve", [1, 2, 1 << 2000]],
            ["resolve", [1, 2, -(1 << 63)]],
            ["resolve", [1, 99, 2]],
        ):
            cases.append({"why": f"res bad {bad!r}", "checker": "scalar", "nodes": nodes_res, "refutation": bad})
        # Also test i64.min (-2^63) in conflict literal and lambda endpoint (must reject cleanly, never trap!).
        cases.append({
            "why": "conflict i64.min literal rejected",
            "checker": "ranges",
            "nodes": [["Int", "x"], ["int", 0], ["<", 0, 1], ["and", 2]],
            "refutation": {"instances": [], "clauses": [0, 1], "conflicts": [[[-(1 << 63)], []]], "steps": []},
        })
        cases.append({
            "why": "lambda i64.min endpoint rejected",
            "checker": "ranges",
            "nodes": [["bound", 0], ["lambda", 0], ["int", 0], ["int", -(1 << 63)], ["prefix", 1, 2, 3], ["=", 4, 2]],
            "witness": {"instances": [], "steps": [], "values": []},
        })
        # Budget exhaustion on resolution.
        cases.append({"why": "res budget 1", "checker": "scalar", "nodes": nodes_res, "refutation": good_res, "budget": 1})

        # 2. Undefined division short-circuiting vs rejection.
        d = rt.Int("d")
        for term in (rt.IntVal(7) / d, rt.IntVal(7) % d, rt.trunc_div(7, d)):
            claim = term == 0
            for expr in (claim, rt.Not(claim), rt.If(d == 0, claim, True),
                         rt.Or(d == 0, claim), rt.Implies(d != 0, claim),
                         rt.If(d == 0, True, claim), rt.Not(rt.And(claim, d != 0))):
                cases.append({
                    "why": f"undef div {expr}",
                    "checker": "scalar",
                    "nodes": [list(n) for n in rt.encode([expr])],
                    "witness": [0],
                })

        # 3. Ordered products (positive & negative factor, gap chaining, bad forms).
        a, b, c, w, low = rt.Ints("a b c w low")
        for constraints in (
            [a <= b, b <= c, w >= 0, a * w > c * w],
            [a <= b, b <= c, w <= 0, a * w < c * w],
            [a <= b, b < c, low >= 0, low <= w, a * w > c * w],
            [a <= b, b <= c, a >= 0, a * a > c * a],
            [a + 1 <= b, b < c, w >= 0, a * w + 2 * w > c * w],
            [a + 1 <= b, b < c, w <= 0, a * w + 2 * w < c * w],
        ):
            raw = rt.encode(constraints)
            ns = [list(n) for n in raw]
            proof = integer_search.refutation(product_kernel.Problem(raw, kernel.Budget()), kernel.Budget())
            cases.append({"why": "ordered good", "checker": "scalar", "nodes": ns, "refutation": proof})
            cases.append({"why": "ordered rejected at model", "checker": "model", "nodes": ns, "refutation": proof})
            for bad in (proof[1], ["ordered"], ["ordered", []], ["ordered", proof[1], 1], ["ordered", proof]):
                cases.append({"why": f"ordered bad {bad!r}", "checker": "scalar", "nodes": ns, "refutation": bad})

        # 4. Signed division limits in linked vs scalar.
        x, y, z = rt.Ints("x y z")
        q = rt.trunc_div(x, y)
        for num, den, comp, bound in (
            (x >= 0, y > 0, z <= q, z * y <= x),
            (x >= 0, y < 0, z >= q, z * y <= x),
            (x < 0, y > 0, z >= q, z * y >= x),
            (x < 0, y < 0, z <= q, z * y >= x),
        ):
            raw = rt.encode([num, den, comp != bound])
            ns = [list(n) for n in raw]
            proof = integer_search.refutation(division_kernel.InstructionProblem(raw, kernel.Budget()), kernel.Budget())
            cases.append({"why": "linked signed div good", "checker": "linked", "nodes": ns, "refutation": proof})
            cases.append({"why": "linked signed div on scalar", "checker": "scalar", "nodes": ns, "refutation": proof})
            cases.append({"why": "linked witness rejected", "checker": "linked", "nodes": ns, "witness": [0, 1, 0]})

        # 5. Slice alias consistency and offset grouping.
        xs = rt.Array("xs", "Int", "Int")
        ys = rt.Array("ys", "Int", "Int")
        i_v, j_v = rt.Ints("i j")
        for lhs_i, rhs_i in ((i_v, i_v + 0), (i_v - 1, i_v + (-1)), (1 + i_v, i_v + 1)):
            raw = rt.encode([xs[lhs_i] != xs[rhs_i]])
            ns = [list(n) for n in raw]
            proof = integer_search.refutation(kernel.Problem(slice_terms.lower(raw)), kernel.Budget())
            cases.append({"why": "slice alias refutation", "checker": "slices", "nodes": ns, "refutation": proof})
        raw_cross = rt.encode([i_v == j_v + 1, xs[i_v] != ys[j_v + 1]])
        cases.append({"why": "slice cross-array witness", "checker": "slices", "nodes": [list(n) for n in raw_cross], "witness": [1, 0, 3, 7]})

        # 6. Range rules: nested quantifiers, pairs, breakpoints, negative counts, lambdas.
        arr = rt.Array("a", "Int", "Int")
        bi, bj = rt.Ints("i j")
        # Pairs mutations.
        raw_p = rt.encode([i_v == j_v, arr[i_v] != arr[j_v], ys[i_v] == 0])
        g = range_kernel.Ground(raw_p, kernel.Budget())
        ri, rj, ro = [idx for idx, n in enumerate(g.nodes) if n[0] == "read"]
        good_pairs = [[ri, rj]]
        steps_p = integer_search.refutation(g.problem(good_pairs), kernel.Budget())
        doc_p = {"instances": [], "pairs": good_pairs, "steps": steps_p}
        ns_p = [list(n) for n in raw_p]
        cases.append({"why": "range pairs good", "checker": "ranges", "nodes": ns_p, "refutation": doc_p})
        for bad_p in (None, [], [[rj, ri]], [[ri, ri]], [[ri, ro]], [[False, rj]],
                      [[ri, len(g.nodes)]], [[0, rj]], [[-1, rj]], [ri, rj], [[ri, rj], [ri, rj]], [[ri, rj, ro]]):
            cases.append({"why": f"range pairs bad {bad_p!r}", "checker": "ranges", "nodes": ns_p, "refutation": {**doc_p, "pairs": bad_p}})

        # Breakpoint witnesses + negative positions + count_kernel (array, store, fill, array_if, lambda).
        source = rt.Array("source", "Int", "Int")
        changed = rt.Store(rt.Store(source, -1, 7), 3, 0)
        computed = rt.Lambda(bi, rt.If(bi < -1, 0, 7))
        filled = rt.K("Int", 7)
        chosen = rt.If(rt.Bool("take"), changed, source)
        for label, data_arr, has_arr, has_take in (
            ("array", source, True, False),
            ("store", changed, True, False),
            ("lambda", computed, False, False),
            ("fill", filled, False, False),
            ("array_if", chosen, True, True),
        ):
            for end_val in (-5, -1, 0, 1, 5):
                cnt = rt.prefix(data_arr, 7, rt.IntVal(end_val) - 1 + 1)
                raw_c = rt.encode([cnt >= -10, cnt <= 10])
                vals = []
                for knd, _ in range_kernel.inputs(raw_c):
                    if knd == "Array":
                        vals.append([0, [[-4, 1], [-2, 0], [0, 7], [5, 1]]])
                    elif knd == "Bool":
                        vals.append(True)
                    else:
                        vals.append(0)
                ev = local_ranges.search(raw_c, kernel.Budget(), values=vals)[0]
                cases.append({"why": f"count {label} end={end_val}", "checker": "ranges", "nodes": [list(n) for n in raw_c], "witness": ev})
                # Corrupt values with unsorted/duplicate/bad cells
                if has_arr:
                    bad_ev = deepcopy(ev)
                    bad_ev["values"] = [[0, [[5, 1], [0, 7]]] if isinstance(v, list) else v for v in vals]
                    cases.append({"why": f"count {label} unsorted cells", "checker": "ranges", "nodes": [list(n) for n in raw_c], "witness": bad_ev})

        # Lambda count > 128 rejected.
        raw_big_lam = rt.encode([rt.prefix(computed, 0, 129) == 0])
        cases.append({
            "why": "lambda count > 128 rejected",
            "checker": "ranges",
            "nodes": [list(n) for n in raw_big_lam],
            "witness": {"instances": [], "steps": [], "values": []},
        })
        # Count span refutation (1..8 + invalid).
        raw_cs = rt.encode([rt.prefix(arr, 97, 3) > 3])
        ev_cs = local_ranges.evidence(raw_cs, kernel.Budget())["refutation"]
        cases.append({"why": "count_span refutation good", "checker": "ranges", "nodes": [list(n) for n in raw_cs], "refutation": ev_cs})
        for bad_span in (None, True, 0, -1, 9, []):
            cases.append({
                "why": f"count_span bad {bad_span!r}",
                "checker": "ranges",
                "nodes": [list(n) for n in raw_cs],
                "refutation": {**ev_cs, "count_span": bad_span},
            })

        # Nested universals + bad instance mutations.
        sorted_pair = rt.ForAll(bi, rt.ForAll(bj, rt.Implies(bi <= bj, arr[bi] <= arr[bj])))
        raw_nested = rt.encode([sorted_pair, i_v <= j_v, arr[i_v] > arr[j_v]])
        gn = range_kernel.Ground(raw_nested, kernel.Budget())
        (q0,) = gn.claims
        gn.instance([q0, gn.ids["Int", "i"]])
        _, q1 = gn.claims
        gn.instance([q1, gn.ids["Int", "j"]])
        cert_n = {"instances": gn.actions, "steps": integer_search.refutation(gn.problem(), kernel.Budget())}
        ns_n = [list(n) for n in raw_nested]
        cases.append({"why": "nested forall good", "checker": "ranges", "nodes": ns_n, "refutation": cert_n})
        for bad_inst in (
            [],
            cert_n["instances"][:1],
            cert_n["instances"][::-1],
            [[q0, gn.ids["Int", "j"]], [q1, gn.ids["Int", "i"]]],
            [[q0, "int", True]],
            [[True]],
            [[q0, q0]],
            [[q0, -1]],
            [[q0, "int", 1 << 2048]],
        ):
            cases.append({"why": f"nested forall bad {bad_inst!r}", "checker": "ranges", "nodes": ns_n, "refutation": {**cert_n, "instances": bad_inst}})

        # Exceed > 512 instances rejected.
        raw_simple_fa = rt.encode([rt.ForAll(bi, bi != 42)])
        gf = range_kernel.Ground(raw_simple_fa, kernel.Budget())
        (qf,) = gf.claims
        cases.append({
            "why": ">512 instances rejected",
            "checker": "ranges",
            "nodes": [list(n) for n in raw_simple_fa],
            "refutation": {"instances": [[qf, "int", k] for k in range(513)], "steps": []},
        })

        self.assert_parity(cases, label="kernel-mutations")


SCALAR_LOOP = """type Pair = {at:usize,left:usize}
pub fn run(n:usize)->usize !{} requires n<100 ensures out==n = {
  let mut p=Pair(0,n)
  for i in 0..n invariant p.at==i {
    p.at=p.at+1
    if i==2 { continue }
    if i==7 { return n }
  }
  while p.left>0 invariant p.left<=n decreases p.left {
    p.left=p.left-1
    if p.left==3 { break }
  }
  p.at
}
pub fn count(n:usize)->usize !{} requires n<100 ensures out==n = {
  let mut i=n
  let mut done=0
  while i>0 invariant i+done==n decreases i {
    i=i-1
    done=done+1
    if i==8 { continue }
    if done==n { break }
  }
  done
}
fn main()->usize !{} ensures out==0 = 0
"""


def locked_program(work):
    project, package = work / "project", work / "math"
    project.mkdir()
    package.mkdir()
    (package / "calc.slop").write_text("pub fn answer()->usize !{} ensures out==42 = 42\n")
    (package / "other.slop").write_text("// unimported\n")
    (project / "slop.packages").write_text(f"math ../math {digest(package)}\n")
    source = project / "main.slop"
    source.write_text("use math.calc.{answer}\nfn main()->usize !{} ensures out==42 = answer()\n")
    return source


class ScalarEncoderTests(NativeKernelBase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.work / "main.slop"
        self.cert = self.work / "unit.proof"
        self.questions = self.work / "questions.json"

    def native(self, *args, data=b"", code=0):
        run = subprocess.run([self._binary, *args], input=data, capture_output=True, timeout=30,
                             env=dict(os.environ, PATH=""))
        self.assertEqual(run.returncode, code, (args, run.stderr[:512], run.stdout[:128]))
        if code:
            self.assertEqual(run.stdout, b"")
        return run

    def export(self, source, target="native"):
        self.source.write_text(source)
        cmd = verified.command_for(SLOPC, ROOT, self.source, target=target)
        return cmd, subprocess.check_output([*cmd, "--proof-unit"], timeout=30)

    def compare(self, command, tree, evidence, target, *, library=False):
        verified.prove_unit(command, library=library, evidence=evidence)
        self.cert.write_bytes(evidence.original or evidence.serialize())
        args = ["--target", target]
        got = json.loads(self.native(*args, "--encode-unit", "-", data=tree).stdout)
        self.assertEqual(certificates.packed(got["unit"]), certificates.packed(evidence.document["unit"]))
        self.assertEqual(certificates.packed(got["questions"]), certificates.packed(evidence.asked))
        result = self.native(*args, "--verify-unit", "-", self.cert, data=tree)
        self.assertEqual(result.stdout, f"{len(evidence.asked)} accepted, 0 rejected\n".encode())
        return [{**question, **answer} for question, answer in
                zip(got["questions"], evidence.questions, strict=True)]

    def check_lean(self, rows):
        # The standalone checker is built by check-kernel-proof, optional on developer machines.
        if check_kernel_proof.CHECKER.is_file():
            self.questions.write_bytes(certificates.packed({"questions": rows}))
            self.assertEqual(check_kernel_proof.ask([self.questions]), [["accept"] * len(rows)])

    def test_saved_units(self):
        proofs, sources = replay_proofs.find(ROOT)
        bits = replay_proofs.word_size(SLOPC)
        # Every saved proof must go through the full parity check.
        expected = {
            "increment.proof", "positions.proof", "bounds-64.proof", "offsets-64.proof",
            "byte_window-wasm.proof", "split-wasm.proof", "service.proof", "validated.proof",
            "row_byte-wasm.proof", "window-wasm.proof", "max_index-wasm.proof",
            "differences-native.proof", "newline-native.proof", "peek-wasm.proof",
            "utf8-32.proof", "utf8-64.proof",
            "countdown-wasm.proof", "first_line-wasm.proof", "trees-wasm.proof",
            "parallel_count-native.proof", "parallel_echo-native.proof", "supervised_count-native.proof",
        }
        expected.update(f"{name}-{target}.proof" for target in ("native", "wasm")
                        for name in ("after_transfer", "area", "cursor", "divide_or", "flags", "midpoint",
                                     "reserve", "retries", "scale", "steps", "wait_seconds", "weeks",
                                     "accept", "lower_bound", "pairs"))
        self.assertEqual({p.name for p in proofs}, expected)
        checked = 0
        rows = []
        for proof in proofs:
            source, target, width, library = replay_proofs.locate(proof, sources)
            compiler = SLOPC
            if target == "native" and width != bits:
                compiler = shared_slopc32() if width == 32 else None
            if compiler is None:
                continue
            with self.subTest(proof=proof.name):
                cmd = verified.command_for(compiler, ROOT, source.absolute(), target=target,
                                           subject=library or "main")
                tree = subprocess.check_output([*cmd, "--proof-library" if library else "--proof-unit"], timeout=30)
                evidence = native_kernel.Questions(proof.read_bytes())
                rows += self.compare(cmd, tree, evidence, target, library=library is not None)
                checked += 1
        if checked == len(proofs):
            self.assertEqual((checked, len(rows)), (52, 2079))
        self.check_lean(rows)

    def test_package_locks_and_module_ids(self):
        source = locked_program(self.work)
        cmd = verified.command_for(SLOPC, ROOT, source)
        tree = subprocess.check_output([*cmd, "--proof-unit"], timeout=30)
        rows = self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.check_lean(rows)
        proof = json.loads(self.cert.read_bytes())
        self.assertEqual(proof["unit"]["module_ids"], ["main.slop", "math/calc.slop"])
        self.assertEqual(proof["unit"]["packages"], {"math": digest(self.work / "math")})
        for key, replacement in (("packages", {"math": "0"*64}), ("module_ids", ["main.slop", "calc.slop"])):
            with self.subTest(key=key):
                forged = deepcopy(proof)
                forged["unit"][key] = replacement
                self.cert.write_bytes(certificates.packed(forged))
                self.native("--verify-unit", "-", self.cert, data=tree, code=1)
        for key in ("packages", "id", "digest"):
            with self.subTest(missing=key):
                unit = json.loads(tree)
                if key == "packages":
                    del unit["packages"]
                elif key == "id":
                    del unit["modules"][1]["id"]
                else:
                    unit["packages"]["math"] = "x"*64
                self.unsupported(certificates.packed(unit))

    def test_generated_counts_and_sequential_output(self):
        programs = [
            (ROOT / "examples/contracts/echo.slop").read_text(),
            """fn main(in s:[u8])->usize !{io,alloc}
  ensures out==0 && all(0,s.len,|i| count_byte(s[i..i+1],s[i])==1)
  ensures count_byte("abcaa",97)==3
= 0
""",
            r"""fn pair(x:i64,y:u64)->Unit !{io}
  ensures stdout==concat(decimal(x)," ",decimal(y),"\n")
= {
  write_num(x)
  write_byte(32)
  print_num(y)
}
fn main()->Unit !{io}
  ensures stdout=="-9223372036854775808 18446744073709551615\n"
  ensures stderr=="bad at byte 9\n"
= {
  pair(-9223372036854775808,18446744073709551615)
  report_error("bad",9)
}
""",
        ]
        rows = []
        for program in programs:
            with self.subTest(program=program[:40]):
                cmd, tree = self.export(program)
                rows += self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.check_lean(rows)

    def test_runtime_models_at_the_other_word_width(self):
        rows = []
        for name, compiler in (("countdown", SLOPC), ("supervised_count", shared_slopc32())):
            if compiler is None:
                continue
            with self.subTest(name=name):
                source = ROOT / f"examples/contracts/{name}.slop"
                cmd = verified.command_for(compiler, ROOT, source)
                tree = subprocess.check_output([*cmd, "--proof-unit"], timeout=30)
                rows += self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.check_lean(rows)

    def test_changed_counts_streams_vectors_and_workers(self):
        examples = ROOT / "examples/contracts"
        for name, old, new in (
            ("trees", "count_byte(src,120)", "count_byte(src,121)"),
            ("first_line", "print_line(first(src))", "print_bytes(first(src))"),
            ("countdown", "xs.push(n)", "xs.push(0)"),
            ("parallel_count", "jobs,10,count", "jobs,11,count"),
            ("parallel_echo", "print_bytes(part)", "print_line(part)"),
            ("supervised_count", 'err_line("incomplete")', 'err_line("unexpected")'),
        ):
            with self.subTest(name=name):
                if name == "trees":
                    for module in ("tree_reader", "pair_reader"):
                        shutil.copy(examples / f"{module}.slop", self.work)
                text = (examples / f"{name}.slop").read_text()
                self.assertIn(old, text)
                proof = next(examples.glob(f"{name}-*.proof"))
                target = json.loads(proof.read_bytes())["unit"]["target"]
                _, changed = self.export(text.replace(old, new, 1), target)
                self.cert.write_bytes(proof.read_bytes())
                self.reject_forgery(changed, target)

    def test_model_and_fold_evidence_directions(self):
        examples = ROOT / "examples/contracts"
        for name in ("countdown", "parallel_echo", "supervised_count"):
            proof = json.loads(next(examples.glob(f"{name}-*.proof")).read_bytes())
            target = proof["unit"]["target"]
            if target == "native" and replay_proofs.word_size(SLOPC) != proof["unit"]["usize_bits"]:
                continue
            _, tree = self.export((examples / f"{name}.slop").read_text(), target)
            # Check the direction of model premises and violations, the
            # worker summary probes and the final source obligation.
            probes = {"countdown": (), "parallel_echo": (48, 50),
                      "supervised_count": (38, 39, 72, 73, 112, 113, 114)}
            for index in (0, 1, *probes[name], -1):
                with self.subTest(name=name, index=index):
                    forged = deepcopy(proof)
                    row = forged["questions"][index]
                    old = "witness" if "witness" in row else "refutation"
                    row["refutation" if old == "witness" else "witness"] = row.pop(old)
                    self.cert.write_bytes(certificates.packed(forged))
                    result = self.native("--target", target, "--verify-unit", "-", self.cert, data=tree, code=1)
                    self.assertEqual(result.stderr, b"invalid evidence for question\n")

    def unsupported(self, tree):
        for mode in (("--encode-unit", "-"), ("--verify-unit", "-", self.cert)):
            result = self.native(*mode, data=tree, code=2)
            self.assertEqual(result.stderr, b"unsupported_native_encode\n")

    def test_effect_contracts_stay_on_python_path(self):
        for name in ("staged", "workers"):
            with self.subTest(name=name):
                source = ROOT / f"examples/contracts/effects/{name}.slop"
                cmd = verified.command_for(SLOPC, ROOT, source)
                with self.assertRaises(verified.Failure) as rejected:
                    verified.native([*cmd, "--proof-unit"])
                tree = effect_logic.checked_tree(cmd, rejected.exception)
                self.assertTrue(tree["effect_modules"])
                self.unsupported(certificates.packed(tree))

    def test_seeded_slices_and_nested_ranges(self):
        rng = random.Random(51003)
        rows = []
        for ty in ("i8", "u16", "i32", "u64", "usize", "isize", "u8"):
            target = rng.choice(("native", "wasm32-wasi"))
            source = f"""pub fn read(in xs:[{ty}],lo hi i:usize)->{ty} !{{}}
  requires lo<=hi && hi<=xs.len && i<hi-lo
  ensures out==xs[lo+i]
= {{
  let part=xs[lo..hi]
  part[i]
}}
fn main()->usize !{{}} ensures out==0 = 0
"""
            with self.subTest(ty=ty, target=target):
                cmd, tree = self.export(source, target)
                rows += self.compare(cmd, tree, native_kernel.Questions(no_z3=True), target)
        for target in ("native", "wasm32-wasi"):
            cmd, tree = self.export(f"""pub fn end(n:usize)->usize !{{}}
  ensures out==n && all({rng.randrange(8)},n,|i| all(i,n,|j| i<=j && j<out))
= n
fn main()->usize !{{}} ensures out==0 = 0
""", target)
            batch = self.compare(cmd, tree, native_kernel.Questions(no_z3=True), target)
            self.assertTrue(any(["bound", 1] in q["nodes"] for q in batch))
            rows += batch
        self.check_lean(rows)

    def test_computed_arrays_and_byte_predicates(self):
        cmd, tree = self.export(r'''pub fn choose(flag:Bool,a b:Bytes)->u8 !{}
  requires a.len>0 && b.len>0
  ensures out==(if flag then a[0] else b[0])
= {
  let s=if flag then a else b
  s[0]
}
pub fn pick(s:Bytes)->Bool !{}
  requires s.len>0
  ensures out==starts_with(concat(s,"!"),0,"x")
= starts_with(s,0,"x")
pub fn same(a b:Bytes)->Bool !{} ensures out==(a==b) = a==b
pub fn framed(a b:Bytes)->Bool !{}
  ensures out==(concat("<",a,">")==concat("<",b,">"))
= a==b
pub fn empty(a b:Bytes)->Bool !{} ensures out==(concat(a,b)==a) = b.len==0
pub fn ascii(s:Bytes)->Bool !{} ensures out==is_ascii(s) = is_ascii(s)
pub fn folded(a b:Bytes)->Bool !{} ensures out==ascii_eq(a,b) = ascii_eq(a,b)
pub fn eol(x:u8)->Bool !{} ensures out==contains("\r\n\r",x) = x==10 || x==13
pub fn read(s:Bytes)->u8 !{} requires s.len>0 ensures out==s[0] = s[0]
fn example()->u8 !{} ensures out==195 = read("é\n\t\r\"\\")
fn main()->usize !{} ensures out==0 = 0
''')
        rows = self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        ops = {node[0] for row in rows for node in row["nodes"]}
        self.assertLessEqual({"read", "array", "fill", "store", "select", "lambda", "array_if"}, ops)
        self.check_lean(rows)

    def test_tampered_slice_quantifier_and_utf8(self):
        for name, before, after in (
            ("peek", "head(src[i..src.len])", "head(src[0..src.len])"),
            ("pairs", "2*i+1<n", "2*i+1>n"),
            ("utf8", "if b<194", "if b<193"),
        ):
            with self.subTest(name=name):
                if name == "utf8":
                    target, subject = "native", "char_at"
                    proof = ROOT / f"apps/ts/utf8-{replay_proofs.word_size(SLOPC)}.proof"
                else:
                    target, subject = "wasm32-wasi", "main"
                    proof = ROOT / f"examples/contracts/{name}-wasm.proof"
                source = proof.with_name(name + ".slop").read_text()
                self.assertIn(before, source)
                self.source.write_text(source.replace(before, after, 1))
                cmd = verified.command_for(SLOPC, ROOT, self.source, target=target, subject=subject)
                tree = subprocess.check_output([*cmd, "--proof-library" if name == "utf8" else "--proof-unit"])
                self.cert.write_bytes(proof.read_bytes())
                self.reject_forgery(tree, target)

    def test_forged_array_witness_and_utf8_width(self):
        proof = ROOT / "examples/contracts/max_index-wasm.proof"
        cmd = verified.command_for(SLOPC, ROOT, proof.with_name("max_index.slop"),
                                   target="wasm32-wasi", subject="max_index")
        tree = subprocess.check_output([*cmd, "--proof-library"], timeout=30)
        self.native("--target", "wasm32-wasi", "--verify-unit", "-", proof, data=tree)
        forged = json.loads(proof.read_bytes())
        forged["questions"][0]["witness"]["values"][2] = [2**31, []]  # Outside i32.
        self.cert.write_bytes(certificates.packed(forged))
        self.native("--target", "wasm32-wasi", "--verify-unit", "-", self.cert, data=tree, code=1)

        cmd = verified.command_for(SLOPC, ROOT, ROOT / "apps/ts/utf8.slop", subject="char_at")
        tree = subprocess.check_output([*cmd, "--proof-library"], timeout=30)
        other = 32 if replay_proofs.word_size(SLOPC) == 64 else 64
        self.cert.write_bytes((ROOT / f"apps/ts/utf8-{other}.proof").read_bytes())
        self.native("--verify-unit", "-", self.cert, data=tree, code=1)
        self.reject_forgery(tree)

    def test_seeded_words(self):
        rng = random.Random(51001)
        rows = []
        for ty in ("u8", "i8", "u16", "i32", "u64", "i64", "usize", "isize"):
            for op in ("&", "|", "^", "~", "<<", ">>"):
                other = rng.randrange(1, 8) if op in ("<<", ">>") else rng.randrange(1, 128)
                expr = "~x" if op == "~" else f"x {op} {other}"
                target = rng.choice(("native", "wasm32-wasi"))
                with self.subTest(ty=ty, expr=expr, target=target):
                    cmd, tree = self.export(f"""pub fn f(x:{ty})->{ty} !{{}} ensures out=={expr} = {expr}
fn main()->usize !{{}} ensures out==0 = 0
""", target)
                    rows += self.compare(cmd, tree, native_kernel.Questions(no_z3=True), target)
        self.check_lean(rows)

    def test_typed_constructors_and_bit_expressions(self):
        source = """type Pair = {x:u8,y:u8}
type Box[T] = {value:T}
type Option[T] = None | Some(T)
fn pair(n:u8)->Pair !{} ensures Pair(n,n)==out = Pair(n,n)
fn make[T:Copy](n:T)->Box[T] !{} ensures out==Box(n) = Box(n)
fn option(b:Bool)->Option[u8] !{}
  ensures out==(if b then Some(255<<1) else None)
= if b then Some(254) else None
fn shift(x:i8,bit:u8)->i8 !{} requires bit<8 ensures out==x>>bit = x>>bit
fn flip(x y:u8)->u8 !{} ensures out==(x^y)^y = x
fn main()->usize !{} ensures out==0 = if make(u8(3)).value==3 then 0 else 1
"""
        cmd, tree = self.export(source)
        rows = self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.check_lean(rows)
        # A record-shaped comparison alone cannot select an unrelated constructor.
        _, invalid = self.export(source.replace("Pair(n,n)==out", "Other(n,n)==out"))
        rejected = self.native("--verify-unit", "-", self.cert, data=invalid, code=2)
        self.assertEqual(rejected.stderr, b"unsupported_native_encode\n")

    def test_seeded_data_and_loops(self):
        rng = random.Random(51002)
        rows = []
        for index in range(6):
            ty = rng.choice(("u8", "u16", "usize"))
            target = rng.choice(("native", "wasm32-wasi"))
            code = SCALAR_LOOP.replace("i==2", f"i=={rng.randrange(6)}").replace(
                "i==7", f"i=={rng.randrange(6, 18)}").replace("left==3", f"left=={rng.randrange(8)}")
            source = f"""pub type Cell = {{a:{ty},b:{ty}}}
fn swap(mut a b:{ty})->Unit !{{state}} ensures a==old(b) && b==old(a) = {{
  let saved=a
  a=b
  b=saved
}}
pub fn exchange(mut p:Cell)->{ty} !{{state}}
  ensures p.a==old(p.b) && p.b==old(p.a) && out==old(p.a)
= {{
  swap(mut p.a,mut p.b)
  p.b
}}
{code}"""
            with self.subTest(index=index, ty=ty, target=target):
                cmd, tree = self.export(source, target)
                rows += self.compare(cmd, tree, native_kernel.Questions(no_z3=True), target)
        # Distinct specializations of a union and its generic function,
        # shared arms, a type parameter bound and a wrapping increment.
        source = (ROOT / "examples/contracts/readings.slop").read_text()
        cmd, tree = self.export(source)
        rows += self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.check_lean(rows)

    def test_mutated_data_words_and_control_flow(self):
        main = "fn main()->usize !{} ensures out==0 = 0\n"
        for source, before, after in (
            ("""type Small = private {code:u8} where code<10
fn wrap(n:u8)->Small !{} requires n<10 ensures out.code==n = Small(n)
""" + main, "code<10", "code<9"),
            ("pub fn mask(n:u8)->u8 !{} ensures out==n & 7 = n & 7\n" + main, "= n & 7", "= n & 3"),
            ("""pub type Color = Red | Tan
pub fn color(b:Bool)->Color !{} ensures out==(if b then Red else Tan) = if b then Red else Tan
""" + main, "= if b then Red", "= if b then Tan"),
            (SCALAR_LOOP, "invariant p.at==i", "invariant p.at!=i"),
        ):
            with self.subTest(before=before):
                cmd, tree = self.export(source)
                rows = self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
                self.check_lean(rows)
                _, changed = self.export(source.replace(before, after))
                self.reject_forgery(changed)

    def test_forged_record_witness_and_width(self):
        source = """type Span = private {n:usize} where n>=1
fn span(x:usize)->Span !{} requires x>0 ensures out.n==x = Span(x)
fn main()->usize !{} ensures out==0 = 0
"""
        cmd, tree = self.export(source, "wasm32-wasi")
        rows = self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "wasm32-wasi")
        self.check_lean(rows)
        original = self.cert.read_bytes()
        forged = json.loads(original)
        self.assertGreaterEqual(forged["questions"][0]["witness"][0], 1)
        forged["questions"][0]["witness"][0] = 0
        self.cert.write_bytes(certificates.packed(forged))
        self.native("--target", "wasm32-wasi", "--verify-unit", "-", self.cert, data=tree, code=1)
        self.cert.write_bytes(original)
        wide = certificates.packed(dict(json.loads(tree), usize_bits=64))
        mismatch = self.native("--target", "wasm32-wasi", "--verify-unit", "-", self.cert, data=wide, code=2)
        self.assertEqual(mismatch.stderr, b"unsupported_native_encode\n")
        self.reject_forgery(wide)

    def test_seeded_programs(self):
        rng = random.Random(102742)
        rows = []
        for width in ("8", "16", "32", "64", "size"):
            for sign in ("i", "u"):
                ty = sign + width
                for op in ("/", "%"):
                    a, b = rng.sample(range(1, 10), 2)
                    guard = rng.choice([f"flag && x<{a}", f"flag || x>{b}", "!flag", "x%2==0"])
                    limit = rng.randrange(10, 50)
                    trunc = "trunc_div" if op == "/" else "trunc_rem"
                    quotient = f"{trunc}(x,d)" if sign == "i" else f"x{op}d"
                    source = f"""fn main()->usize !{{}} ensures out==0 =
  if divide(0,1)==0 then 0 else 1
pub fn increase(x:{ty},flag:Bool)->{ty} !{{}}
  requires 0<=x<={limit}
  ensures out==x+(if {guard} then {a} else {b})
= {{
  let mut delta:{ty}={b}
  if {guard} {{ delta={a} }}
  prove delta<10
  x+delta
}}
fn divide(x d:{ty})->{ty} !{{}}
  requires d>0
  ensures out=={quotient}
= x{op}d
"""
                    target = rng.choice(["native", "wasm32-wasi"])
                    with self.subTest(ty=ty, op=op, target=target):
                        cmd, tree = self.export(source, target)
                        rows += self.compare(cmd, tree, native_kernel.Questions(no_z3=True), target)
        self.check_lean(rows)

    def test_assertions_with_nonlinear_arithmetic(self):
        cmd, tree = self.export("""fn product(x y:u8)->u16 !{}
  ensures out==x*y
= {
  assert(x>=0,"ok")
  u16(x)*u16(y)
}
fn main()->usize !{} ensures out==0 = 0
""")
        rows = self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.assertEqual({row["checker"] for row in rows}, {"ranges"})
        self.check_lean(rows)

    def test_native_word_width_comes_from_the_tree(self):
        compiler = shared_slopc32()
        if compiler is None:
            self.skipTest("needs a 32-bit compiler")
        self.source.write_text("""pub fn next(x:usize)->usize !{}
  requires x<usize.max
  ensures out==x+1
= x+1
fn main()->usize !{} ensures out==0 = 0
""")
        cmd = verified.command_for(compiler, ROOT, self.source)
        tree = subprocess.check_output([*cmd, "--proof-unit"], timeout=30)
        rows = self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.assertIn(["int", 2**32-1], rows[0]["nodes"])
        self.native("--target", "wasm32-wasi", "--verify-unit", "-", self.cert, data=tree, code=1)
        self.check_lean(rows)

    def test_seeded_overflow_policies(self):
        rng = random.Random(121471)
        rows = []
        for ty in ("u8", "i8", "i32", "u32", "usize", "isize", "u64", "i64"):
            for policy in ("|", "%", "?"):
                op = rng.choice("+-*")
                raw = f"(x{op}y)"
                body = f"x {op}{policy} y"
                if policy == "?":
                    body = f"match {body} {{ Err(e)=>y, Ok(v)=>v }}"
                    goal = f"(if {ty}.min<={raw}<={ty}.max then {raw} else y)"
                elif policy == "|":
                    goal = f"(if {raw}<{ty}.min then {ty}.min else if {raw}>{ty}.max then {ty}.max else {raw})"
                else:
                    goal = f"({ty}.min+({raw}-{ty}.min)%({ty}.max-{ty}.min+1))"
                source = f"""use std.arithmetic.{{Overflow}}
pub fn f(x y:{ty})->{ty} !{{}} ensures out=={goal} = {body}
fn main()->usize !{{}} ensures out==0 = 0
"""
                with self.subTest(ty=ty, op=op, policy=policy):
                    cmd, tree = self.export(source)
                    rows += self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.check_lean(rows)

    def test_mutual_recursion_and_wasi_frame_checks(self):
        source = (ROOT / "examples/contracts/parity.slop").read_text()
        batches = []
        for target in ("native", "wasm32-wasi"):
            cmd, tree = self.export(source, target)
            batches.append(self.compare(cmd, tree, native_kernel.Questions(no_z3=True), target))
        self.assertEqual(len(batches[1]), len(batches[0]) + 2)
        self.check_lean(batches[0] + batches[1])
        changed = source.replace("odd(n-1)", "odd(n)")
        _, tree = self.export(changed, "wasm32-wasi")
        self.reject_forgery(tree, "wasm32-wasi")

    def reject_forgery(self, tree, target="native"):
        # The adversary changes the source binding while reusing the old
        # questions and valid proofs. Only re-encoding can expose the lie.
        bad = json.loads(self.native("--target", target, "--encode-unit", "-", data=tree).stdout)
        proof = json.loads(self.cert.read_bytes())
        proof["unit"] = bad["unit"]
        self.cert.write_bytes(certificates.packed(proof))
        self.native("--target", target, "--verify-unit", "-", self.cert, data=tree, code=1)

    def test_forged_python_questions(self):
        source = """pub fn increment(n:u8)->u8 !{}
  requires n<255
  ensures out==n+1
= n+1
fn main()->usize !{} ensures out==0 =
  if increment(41)==42 then 0 else 1
"""
        cmd, tree = self.export(source)
        evidence = native_kernel.Questions(no_z3=True)
        self.compare(cmd, tree, evidence, "native")
        for before, after in (("n<255", "n<256"), ("out==n+1", "out==n+2"),
                              ("= n+1", "= n+2"), ("==42", "!=42")):
            with self.subTest(change=after):
                _, changed = self.export(source.replace(before, after))
                self.reject_forgery(changed)
                forged = {"unit": json.loads(self.cert.read_bytes())["unit"], "questions": evidence.asked}
                self.questions.write_bytes(certificates.packed(forged))
                self.native("--cert", self.cert, "--questions", self.questions)

    def test_valid_counterexample_is_not_a_proof(self):
        _, tree = self.export("fn main()->usize !{} ensures out==1 = 0\n")
        encoded = json.loads(self.native("--encode-unit", "-", data=tree).stdout)
        self.assertEqual(len(encoded["questions"]), 3)
        rows = [dict(question=row["question"], witness=[] if i == 0 else [0])
                for i, row in enumerate(encoded["questions"])]
        self.cert.write_bytes(certificates.packed(dict(unit=encoded["unit"], questions=rows)))
        self.questions.write_bytes(certificates.packed(encoded))
        self.native("--cert", self.cert, "--questions", self.questions)
        rejected = self.native("--verify-unit", "-", self.cert, data=tree, code=1)
        self.assertIn(b"invalid evidence", rejected.stderr)

    def test_vacuous_domain_and_postcondition(self):
        for clauses in ("requires x!=x ensures out==x", "ensures out==out"):
            with self.subTest(clauses=clauses):
                _, tree = self.export(f"pub fn f(x:u8)->u8 !{{}} {clauses} = x\n"
                                      "fn main()->usize !{} ensures out==0 = 0\n")
                encoded = json.loads(self.native("--encode-unit", "-", data=tree).stdout)
                rows = []
                for q in encoded["questions"]:
                    evidence = integer_search.evidence(tuple(map(tuple, q["nodes"])), kernel.Budget())
                    rows.append(dict(question=q["question"], **evidence))
                self.cert.write_bytes(certificates.packed(dict(unit=encoded["unit"], questions=rows)))
                self.questions.write_bytes(certificates.packed(encoded))
                self.native("--cert", self.cert, "--questions", self.questions)
                self.native("--verify-unit", "-", self.cert, data=tree, code=1)

    def test_writable_slice(self):
        cmd, tree = self.export("fn main()->usize !{} ensures out==0 = 0\n"
                                "fn f(mut xs:[u8])->Unit !{state} requires xs.len>0 ensures xs[0]==0 = xs.set(0,0)\n")
        self.check_lean(self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native"))

    def test_fail_closed(self):
        cmd, tree = self.export("fn main()->usize !{} ensures out==0 = 0\n")
        self.compare(cmd, tree, native_kernel.Questions(no_z3=True), "native")
        self.native("--shared-budget", "0", "--verify-unit", "-", self.cert, data=tree, code=1)
        self.native("--max-size", str(len(tree) - 1), "--encode-unit", "-", data=tree, code=2)
        self.native("--verify-unit", "-", self.cert, "--questions", self.questions, data=tree, code=2)
        self.native("--verify-unit", "-", "-", data=tree, code=2)
        self.native("--target", "other", "--encode-unit", "-", data=tree, code=2)
        for field, replacement in (("proof_ir", 2), ("usize_bits", 16), ("definitions", []),
                                   ("edits", [1]), ("modules", []), ("packages", []), ("effect_modules", [])):
            unit = dict(json.loads(tree), **{field: replacement})
            self.native("--encode-unit", "-", data=certificates.packed(unit), code=2)
        for body in ("fn f(s:Bytes)->usize requires count_byte(s,0)==0 ensures out==0 = 0",
                     "fn f(n:usize)->usize ensures all(1,0,|i| i<n) = n",
                     "fn f(n:usize)->usize ensures all(n,n,|i| i<n) = n",
                     "fn f(n:usize)->usize ensures all(0,n,|n| n<out) = n",
                     "fn f(s:Bytes)->usize ensures all(s.len,0,|i| s[i]==0) = s.len",
                     "fn f()->Unit = print_line(\"unknown\")",
                     "fn f()->Unit = { let mut xs=Vec[u8]()\n xs.clear() }",
                     "fn f()->Unit = { let data=buffer()\n buf_push(data,1) }"):
            with self.subTest(body=body):
                _, unsupported = self.export(f"fn main()->usize !{{}} ensures out==0 = 0\n{body}\n")
                self.unsupported(unsupported)


class SavedProofsParityTests(NativeKernelBase):
    def _collect_saved_proofs(self):
        proofs, sources = replay_proofs.find(ROOT)
        self.assertTrue(proofs)
        compilers = [(SLOPC, replay_proofs.word_size(SLOPC))]
        slopc32 = shared_slopc32()
        if slopc32 is not None:
            compilers.append((slopc32, replay_proofs.word_size(slopc32)))
        extracted = []
        skipped = []
        for proof in proofs:
            left_out, problem, rows = check_kernel_proof.questions(proof, sources, compilers)
            self.assertEqual(problem, "", f"{proof}: {problem}")
            if left_out:
                skipped.append((proof, left_out))
            else:
                self.assertTrue(rows, f"{proof}: no questions extracted")
                extracted.append((proof, rows))
        return extracted, skipped

    def test_all_saved_proofs_100_percent_accepted_and_corruptions_rejected(self):
        extracted, skipped = self._collect_saved_proofs()
        if shared_slopc32() is not None:
            self.assertEqual(skipped, [], f"proofs unexpectedly left out: {skipped}")
        self.assertGreaterEqual(len(extracted), 50)

        with tempfile.TemporaryDirectory(prefix="slop-saved-") as tmp:
            work = Path(tmp).resolve()
            # 1. Verify ALL questions of ALL saved proofs in batch mode!
            batch_files = []
            total_questions = 0
            for idx, (proof, rows) in enumerate(extracted):
                p = work / f"saved_{idx}.json"
                p.write_text(json.dumps({"questions": rows}, separators=(",", ":")), encoding="ascii")
                batch_files.append(str(p))
                total_questions += len(rows)
            ran = subprocess.run(
                [str(self._binary), "--shared-budget", str(certificates.MAX_WORK), *batch_files],
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(ran.returncode, 0, ran.stdout[-1000:] + "\n" + ran.stderr)
            lines = ran.stdout.splitlines()
            self.assertEqual(lines[-1], f"{total_questions} accepted, 0 rejected")

            # 2. Verify raw .proof files directly with --cert + --questions (exact schema, unit, hashes, budget).
            for idx, (proof, rows) in enumerate(extracted):
                saved_doc = json.loads(proof.read_bytes())
                q_file = work / f"q_{idx}.json"
                q_file.write_text(
                    json.dumps({"unit": saved_doc["unit"], "questions": rows}, separators=(",", ":")),
                    encoding="ascii",
                )
                r = subprocess.run(
                    [str(self._binary), "--cert", str(proof), "--questions", str(q_file)],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                self.assertEqual(r.returncode, 0, f"{proof}: {r.stdout} {r.stderr}")
                self.assertEqual(r.stdout.strip(), f"{len(rows)} accepted, 0 rejected")

            # 3. Corrupted saved-certificate checks on representative profiles.
            targets = [
                "examples/contracts/increment.proof",
                "examples/contracts/area-wasm.proof",
                "examples/contracts/split-wasm.proof",
                "examples/contracts/window-wasm.proof",
                "examples/contracts/max_index-wasm.proof",
                "examples/contracts/trees-wasm.proof",
                "apps/ts/utf8-64.proof",
            ]
            by_rel = {proof.relative_to(ROOT).as_posix(): (proof, rows) for proof, rows in extracted}
            for rel in targets:
                proof, rows = by_rel[rel]
                saved_doc = json.loads(proof.read_bytes())
                q_file = work / "q_mut.json"
                q_file.write_text(
                    json.dumps({"unit": saved_doc["unit"], "questions": rows}, separators=(",", ":")),
                    encoding="ascii",
                )
                muts = []
                # Unit mismatch
                m = deepcopy(saved_doc)
                m["unit"]["usize_bits"] = 16
                muts.append(("unit_bits", m))
                # Wrong library type (bool vs int!)
                m = deepcopy(saved_doc)
                m["unit"]["library"] = 1 if saved_doc["unit"]["library"] else 0
                muts.append(("unit_lib_type", m))
                # Missing question
                if len(saved_doc["questions"]) > 1:
                    m = deepcopy(saved_doc)
                    m["questions"].pop()
                    muts.append(("missing_row", m))
                # Extra question
                m = deepcopy(saved_doc)
                m["questions"].append(deepcopy(saved_doc["questions"][0]))
                muts.append(("extra_row", m))
                # Bad question digest
                m = deepcopy(saved_doc)
                m["questions"][0]["question"] = "0" * 64
                muts.append(("bad_hash", m))
                # Forged empty refutation on a non-trivial refutation
                for ri, row in enumerate(saved_doc["questions"]):
                    ev = row.get("refutation")
                    if (isinstance(ev, list) and ev) or (isinstance(ev, dict) and (ev.get("steps") or ev.get("instances"))):
                        m = deepcopy(saved_doc)
                        m["questions"][ri]["refutation"] = {"instances": [], "steps": []} if isinstance(ev, dict) else []
                        muts.append((f"empty_ref_{ri}", m))
                        break
                # Corrupt witness
                for wi, row in enumerate(saved_doc["questions"]):
                    if "witness" in row:
                        m = deepcopy(saved_doc)
                        w = m["questions"][wi]["witness"]
                        if isinstance(w, list):
                            m["questions"][wi]["witness"] = [True if not w or not isinstance(w[0], bool) else 999]
                        else:
                            m["questions"][wi]["witness"]["values"] = []
                        muts.append((f"bad_wit_{wi}", m))
                        break
                for tag, doc in muts:
                    bad_cert = work / "bad.proof"
                    bad_cert.write_bytes(certificates.packed(doc))
                    r = subprocess.run(
                        [str(self._binary), "--cert", str(bad_cert), "--questions", str(q_file)],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    self.assertEqual(r.returncode, 1, f"{rel} mutation {tag} unexpectedly accepted")

    def test_replay_proofs_cli_native_kernel_replays_all_saved_proofs(self):
        env64 = {**os.environ, "SLOPC": str(SLOPC)}
        ran64 = subprocess.run(
            [
                sys.executable, "-I", "-S", str(ROOT / "tools/replay_proofs.py"),
                "--native-kernel", "--verifier", str(self._binary), str(ROOT),
            ],
            env=env64,
            capture_output=True,
            text=True,
            timeout=180,
        )
        self.assertEqual(ran64.returncode, 0, ran64.stdout + ran64.stderr)
        self.assertIn("with the native kernel. 0 failed.", ran64.stdout)

        slopc32 = shared_slopc32()
        if slopc32 is not None:
            env32 = {**os.environ, "SLOPC": str(slopc32)}
            ran32 = subprocess.run(
                [
                    sys.executable, "-I", "-S", str(ROOT / "tools/replay_proofs.py"),
                    "--native-kernel", "--verifier", str(self._binary), str(ROOT / "apps/ts"),
                ],
                env=env32,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(ran32.returncode, 0, ran32.stdout + ran32.stderr)
            self.assertIn("Replayed 1 saved proofs with the native kernel. 0 failed.", ran32.stdout)


class CertificateSchemaAndFuzzTests(NativeKernelBase):
    def test_parse_cert_integer_digit_limit_excludes_sign(self):
        for sign in (b"", b"-"):
            for digits, status in ((4300, 0), (4301, 1)):
                with self.subTest(sign=sign, digits=digits):
                    blob = (b'{"unit":{"n":' + sign + b"9" * digits +
                            b'},"questions":[{"question":"a","witness":[]}]}')
                    ran = subprocess.run([self._binary, "--parse-cert", "-"], input=blob, capture_output=True)
                    self.assertEqual(ran.returncode, status, ran.stderr)

    def test_parse_cert_matches_python_certificates_parse(self):
        with tempfile.TemporaryDirectory(prefix="slop-cert-parse-") as tmp:
            work = Path(tmp).resolve()
            valid_cert = ROOT / "examples/contracts/increment.proof"
            r_ok = subprocess.run([str(self._binary), "--parse-cert", str(valid_cert)], capture_output=True, text=True)
            self.assertEqual(r_ok.returncode, 0, r_ok.stderr)
            self.assertEqual(r_ok.stdout.strip(), "valid")

            # Also verify 32-bit saved proof parses cleanly as a valid certificate.
            cert32 = ROOT / "apps/ts/utf8-32.proof"
            r32 = subprocess.run([str(self._binary), "--parse-cert", str(cert32)], capture_output=True, text=True)
            self.assertEqual(r32.returncode, 0, r32.stderr)

            # All malformed inputs from lab/test_certificates.py + adversarial JSON edge cases!
            bad_blobs = [
                b"",
                b"   \n\t ",
                b"\xff",
                b"{}",
                b'{"unit":{}}',
                b'{"unit":{}, "questions":[]}',
                b'{"unit":{}, "questions":{}, "questions":[]}',
                b'{"unit":{}, "questions":[{"question":"aa","witness":[]}], "verified":true}',
                b'{"unit":{}, "questions":[1.1]}',
                b'{"unit":NaN, "questions":[]}',
                b'{"unit":Infinity, "questions":[]}',
                b'{"unit":-Infinity, "questions":[]}',
                b'{"unit":{}, "questions":[{"question":"a","witness":[1e2]}]}',
                b'{"unit":{}, "questions":[{"question":"a","witness":[01]}]}',
                b'{"unit":{}, "questions":[{"question":"a","witness":[-01]}]}',
                b'{"unit":{}, "questions":[{"question":"a","witness":[+1]}]}',
                b'{"unit":{}, "questions":[{"question":"a","witness":[1,]}]}',
                b'{"unit":{}, "questions":[{"question":"a","witness":[],"refutation":[]}]}',
                b'{"unit":{}, "questions":[{"question":123,"witness":[]}]}',
                b'{"unit":{}, "questions":[{"question":"a","witness":[],"extra":1}]}',
                b'{"unit":{}, "questions":[{"question":"a","witness":[],"question":"b"}]}',
                b'{"unit":{}, "questions":' + b"[" * 5000 + b"]" * 5000 + b"}",
                b'{"unit":{}, "questions":[{"question":"a","witness":[]}]} trailing',
                b'{"unit":{}, "questions":[{"question":"\x01","witness":[]}]}',
                b'{"unit":{}, "questions":[' + b",".join([b'{"question":"a","witness":[]}'] * 8193) + b']}',
            ]
            for idx, blob in enumerate(bad_blobs):
                p = work / f"bad_{idx}.proof"
                p.write_bytes(blob)
                with self.assertRaises(verified.Failure, msg=f"Python accepted bad blob #{idx}"):
                    certificates.parse(blob)
                ran = subprocess.run([str(self._binary), "--parse-cert", str(p)], capture_output=True, text=True)
                self.assertEqual(ran.returncode, 1, f"Native accepted bad blob #{idx}: {blob[:60]!r}")

            # Native JSON parser (matching proofs/kernel/Kernel/Json.lean) also rejects unpaired UTF-16
            # surrogates while accepting valid surrogate pairs.
            for idx, blob in enumerate([
                b'{"unit":{}, "questions":[{"question":"\\uD800","witness":[]}]}',
                b'{"unit":{}, "questions":[{"question":"\\uDC00","witness":[]}]}',
            ]):
                p = work / f"surr_{idx}.proof"
                p.write_bytes(blob)
                ran = subprocess.run([str(self._binary), "--parse-cert", str(p)], capture_output=True, text=True)
                self.assertEqual(ran.returncode, 1, f"Native accepted lone surrogate #{idx}")
            valid_surr = work / "valid_surr.proof"
            valid_surr.write_bytes(b'{"unit":{}, "questions":[{"question":"\\uD83D\\uDE00","witness":[]}]}')
            self.assertEqual(
                subprocess.run([str(self._binary), "--parse-cert", str(valid_surr)], capture_output=True).returncode, 0
            )

            # Large JSON objects (>32 keys) exercise the hash-map duplicate-key path.
            fields40 = ",".join(f'"k{i}":{i}' for i in range(40)).encode()
            large_ok = work / "large_ok.proof"
            large_ok.write_bytes(b'{"unit":{' + fields40 + b'},"questions":[{"question":"a","witness":[]}]}')
            self.assertEqual(
                subprocess.run([str(self._binary), "--parse-cert", str(large_ok)], capture_output=True).returncode, 0
            )
            large_dup = work / "large_dup.proof"
            large_dup.write_bytes(b'{"unit":{' + fields40 + b',"k5":99},"questions":[{"question":"a","witness":[]}]}')
            self.assertEqual(
                subprocess.run([str(self._binary), "--parse-cert", str(large_dup)], capture_output=True).returncode, 1
            )
            large_dup_late = work / "large_dup_late.proof"
            large_dup_late.write_bytes(b'{"unit":{' + fields40 + b',"k35":99},"questions":[{"question":"a","witness":[]}]}')
            self.assertEqual(
                subprocess.run([str(self._binary), "--parse-cert", str(large_dup_late)], capture_output=True).returncode, 1
            )

            # 8 MiB + 1 byte file rejected; symlink rejected; directory rejected.
            big_path = work / "big.proof"
            big_path.write_bytes(b" " * (certificates.MAX_SIZE + 1))
            self.assertEqual(subprocess.run([str(self._binary), "--parse-cert", str(big_path)], capture_output=True).returncode, 1)

            link_path = work / "link.proof"
            link_path.symlink_to(valid_cert)
            self.assertEqual(subprocess.run([str(self._binary), "--parse-cert", str(link_path)], capture_output=True).returncode, 1)

            self.assertEqual(subprocess.run([str(self._binary), "--parse-cert", str(work)], capture_output=True).returncode, 1)

            # Parent directory symlinks (such as macOS /var -> /private/var or /tmp -> /private/tmp)
            # are accepted for regular files, while symlinked/oversized/directory leaves remain rejected.
            real_copy = work / "valid.proof"
            real_copy.write_bytes(valid_cert.read_bytes())
            with tempfile.TemporaryDirectory(prefix="slop-cert-link-") as link_tmp:
                dir_link = Path(link_tmp).resolve() / "via_link"
                dir_link.symlink_to(work)
                r_parent_ok = subprocess.run(
                    [str(self._binary), "--parse-cert", str(dir_link / "valid.proof")],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r_parent_ok.returncode, 0, r_parent_ok.stderr)
                self.assertEqual(r_parent_ok.stdout.strip(), "valid")
                self.assertEqual(
                    subprocess.run([str(self._binary), "--parse-cert", str(dir_link / "link.proof")], capture_output=True).returncode,
                    1,
                )
                r_parent_big = subprocess.run(
                    [str(self._binary), "--parse-cert", str(dir_link / "big.proof")],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r_parent_big.returncode, 1)
                self.assertIn("size limit", r_parent_big.stderr)
                self.assertEqual(
                    subprocess.run([str(self._binary), "--parse-cert", str(dir_link)], capture_output=True).returncode,
                    1,
                )

    def test_adversarial_seeded_fuzzing_100_percent_parity(self):
        rng = random.Random(424242)
        base_cases = json.loads(CASES_JSON.read_bytes())["questions"]
        fuzzed = []

        def mutate_value(val, depth=0):
            if depth > 4:
                return val
            roll = rng.randrange(12)
            if roll == 0:
                return rng.choice([None, True, False, 0, -1, 1, 2, 999999, 1 << 2048, -(1 << 2048), "", "int", "cut", "ordered", "resolve", [], {}])
            if isinstance(val, bool):
                return not val if roll < 6 else rng.choice([0, 1, "true"])
            if isinstance(val, int):
                return rng.choice([val + 1, val - 1, -val, 0, -1, val + 100, 1 << 2048, True, "0"])
            if isinstance(val, str):
                return rng.choice(["", "x", "int", "Int", "cut", "ordered", "resolve", "forall", "bound", 0])
            if isinstance(val, list):
                out = list(val)
                if not out:
                    return [rng.choice([0, 1, -1, True, [], "cut"])]
                act = rng.randrange(5)
                if act == 0:
                    out.pop(rng.randrange(len(out)))
                elif act == 1:
                    idx = rng.randrange(len(out))
                    out[idx] = mutate_value(out[idx], depth + 1)
                elif act == 2:
                    out.append(deepcopy(out[rng.randrange(len(out))]))
                elif act == 3 and len(out) >= 2:
                    i, j = rng.sample(range(len(out)), 2)
                    out[i], out[j] = out[j], out[i]
                else:
                    out.insert(0, rng.choice(["ordered", "resolve", "cut", 0, -1, True]))
                return out
            if isinstance(val, dict):
                out = dict(val)
                act = rng.randrange(4)
                if act == 0 and out:
                    out.pop(rng.choice(list(out)))
                elif act == 1 and out:
                    k = rng.choice(list(out))
                    out[k] = mutate_value(out[k], depth + 1)
                elif act == 2:
                    out[rng.choice(["pairs", "count_span", "clauses", "conflicts", "values", "extra"])] = rng.choice([[], {}, 0, 1, 9, True, None])
                else:
                    return []
                return out
            return val

        # Generate 350 adversarial mutated questions + budget-exhaustion edge cases.
        for i in range(350):
            src = deepcopy(rng.choice(base_cases))
            src.pop("expected", None)
            src["why"] = f"fuzz_{i}"
            target = rng.randrange(4)
            if target == 0:
                src["nodes"] = mutate_value(src["nodes"])
            elif target == 1:
                kind = "witness" if "witness" in src else "refutation"
                src[kind] = mutate_value(src[kind])
            elif target == 2:
                src["checker"] = rng.choice(["scalar", "slices", "ranges", "model", "operand", "linked", "bogus"])
            else:
                src["budget"] = rng.choice([0, 1, 2, 5, 10, 50, 200, 1000])
            fuzzed.append(src)

        # Also test exact work-budget boundary (accept at exact needed work, reject at needed-1)
        # on several accepted cases from cases.json!
        for c in base_cases:
            if c["expected"] == "accept" and "refutation" in c:
                # Measure exact Python work spent on this case.
                probe = kernel.Budget(kernel.MAX_WORK)
                nodes = [tuple(n) for n in c["nodes"]]
                chk = c["checker"]
                if chk == "ranges":
                    range_kernel.check(nodes, c["refutation"], probe, witness=False)
                else:
                    lowered = slice_terms.lower(nodes) if chk in ("slices", "operand", "linked") else kernel.well_formed(nodes)
                    cls_map = {
                        "scalar": division_kernel.Problem,
                        "slices": division_kernel.Problem,
                        "model": product_kernel.ModelProblem,
                        "operand": lambda ns, _: kernel.Problem(ns),
                        "linked": division_kernel.InstructionProblem,
                    }
                    cls_map[chk](lowered, probe).refute(c["refutation"], probe)
                used = kernel.MAX_WORK - probe.remaining
                if used > 0:
                    c_exact = {k: v for k, v in c.items() if k != "expected"}
                    c_exact["budget"] = used
                    c_exact["why"] = f"budget exact ({used}) {c['why']}"
                    fuzzed.append(c_exact)

                    c_short = {k: v for k, v in c.items() if k != "expected"}
                    c_short["budget"] = used - 1
                    c_short["why"] = f"budget short ({used - 1}) {c['why']}"
                    fuzzed.append(c_short)

        self.assert_parity(fuzzed, label="adversarial-fuzz")


class SanitizerCleanTests(unittest.TestCase):
    def test_asan_ubsan_lsan_clean_across_cases_saved_proofs_and_fuzz(self):
        with tempfile.TemporaryDirectory(prefix="slop-san-") as tmp:
            work = Path(tmp).resolve()
            san_bin = build_native_verifier(work, sanitize=True)
            asan_opts = "detect_leaks=1:halt_on_error=1:abort_on_error=1" if sys.platform == "linux" else "halt_on_error=1:abort_on_error=1"
            san_env = {
                **os.environ,
                "ASAN_OPTIONS": asan_opts,
                "UBSAN_OPTIONS": "print_stacktrace=1:halt_on_error=1",
            }
            # 1. All 120 cases.json cases under ASan+UBSan+LSan.
            cases = json.loads(CASES_JSON.read_bytes())["questions"]
            verdicts = run_native_batch(san_bin, cases, work, env=san_env)
            self.assertEqual(verdicts, [c["expected"] for c in cases])

            # 2. Representative real saved proofs (scalar, slices, products, division, ranges, counts) under ASan+UBSan+LSan.
            proofs, sources = replay_proofs.find(ROOT)
            compilers = [(SLOPC, replay_proofs.word_size(SLOPC))]
            by_rel = {p.relative_to(ROOT).as_posix(): p for p in proofs}
            sample = [
                "examples/contracts/increment.proof",
                "examples/contracts/area-wasm.proof",
                "examples/contracts/split-wasm.proof",
                "examples/contracts/window-wasm.proof",
                "examples/contracts/max_index-wasm.proof",
                "examples/contracts/trees-wasm.proof",
            ]
            all_rows = []
            for rel in sample:
                left_out, problem, rows = check_kernel_proof.questions(by_rel[rel], sources, compilers)
                self.assertEqual(left_out, "")
                self.assertEqual(problem, "")
                all_rows.extend(rows)
            v_saved = run_native_batch(san_bin, all_rows, work, env=san_env)
            self.assertEqual(v_saved, ["accept"] * len(all_rows))

            units = ["scale-wasm", "divide_or-wasm", "byte_window-wasm", "split-wasm", "flags-wasm",
                     "steps-wasm", "cursor-wasm", "wait_seconds-wasm", "window-wasm", "pairs-wasm",
                     "max_index-wasm", "row_byte-wasm", "accept-wasm", "lower_bound-wasm", "peek-wasm",
                     "trees-wasm", "first_line-wasm", "countdown-wasm"]
            bits = compilers[0][1]
            if bits == 64:
                units.extend(("differences-native", "newline-native", "parallel_count-native",
                              "parallel_echo-native", "supervised_count-native"))
            direct = [(SLOPC, by_rel[f"examples/contracts/{name}.proof"]) for name in units]
            direct.append((SLOPC, by_rel[f"apps/ts/utf8-{bits}.proof"]))
            if bits == 64 and (ROOT / "build/slopc32").is_file():
                direct.append((ROOT / "build/slopc32", by_rel["apps/ts/utf8-32.proof"]))
            for compiler, proof in direct:
                source, target, _, library = replay_proofs.locate(proof, sources)
                cmd = verified.command_for(compiler, ROOT, source, target=target, subject=library or "main")
                tree = subprocess.check_output([*cmd, "--proof-library" if library else "--proof-unit"], timeout=30)
                result = subprocess.run([san_bin, "--target", target, "--verify-unit", "-", proof],
                                        input=tree, env=san_env, capture_output=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr[:1024])

            command = verified.command_for(SLOPC, ROOT, locked_program(work))
            evidence = native_kernel.Questions(no_z3=True)
            verified.prove_unit(command, evidence=evidence)
            locked_cert = work / "locked.proof"
            locked_cert.write_bytes(evidence.serialize())
            tree = subprocess.check_output([*command, "--proof-unit"], timeout=30)
            result = subprocess.run([san_bin, "--verify-unit", "-", locked_cert], input=tree,
                                    env=san_env, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr[:1024])

            loop = work / "loop.slop"
            loop.write_text(SCALAR_LOOP)
            cmd = verified.command_for(SLOPC, ROOT, loop)
            tree = subprocess.check_output([*cmd, "--proof-unit"], timeout=30)
            result = subprocess.run([san_bin, "--encode-unit", "-"], input=tree, env=san_env,
                                    capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr[:1024])

            # 3. Oversized 2000-digit integer witness rejected cleanly (and --parse-cert handles it without leak/UB).
            huge_num = int("9" * 2000)
            v_huge = run_native_batch(
                san_bin,
                [{"checker": "scalar", "nodes": [["Int", "x"], ["int", 0], [">", 0, 1]], "witness": [huge_num]}],
                work,
                env=san_env,
            )
            self.assertEqual(v_huge, ["reject"])
            huge_cert = work / "huge_int.proof"
            huge_cert.write_bytes(b'{"unit":{}, "questions":[{"question":"a","witness":[' + b"9" * 2000 + b']}]}')
            r_huge = subprocess.run([str(san_bin), "--parse-cert", str(huge_cert)], capture_output=True, text=True, env=san_env, timeout=30)
            self.assertEqual(r_huge.returncode, 0, r_huge.stderr)

            # 4. Malformed JSON & oversized-nesting inputs under ASan+UBSan+LSan.
            for idx, blob in enumerate([b"", b"\xff", b'{"a":1,"a":2}', b"[" * 400 + b"]" * 400, b'{"unit":{}, "questions":[1.5]}']):
                p = work / f"mal_{idx}.proof"
                p.write_bytes(blob)
                r = subprocess.run([str(san_bin), "--parse-cert", str(p)], capture_output=True, text=True, env=san_env, timeout=30)
                self.assertEqual(r.returncode, 1, r.stderr)


if __name__ == "__main__":
    unittest.main()
