"""Seeded differential tests from parsed Slop to proof questions and checked native code."""

from pathlib import Path
from random import Random
import subprocess
import tempfile
import unittest

import z3

from bootstrap.program_test import build_c
from bootstrap.sources import compiler_path
from lab import certificates, contracts, focus_proof, integer_kernel, integer_terms, replay_terms, verified
from lab.test_invariants import executable
from tools.replay_proofs import word_size


COMPILER = compiler_path()
ROOT = Path(__file__).resolve().parents[1]
SEED = 472019


class Observe(contracts.Check):
    """Keep every safety question, including ones that can fail on purpose."""

    def prove(self, condition, node, code, message, **extra):
        self.questions.append((*self.facts, self.ops.Not(condition)))

    def expressions(self):
        self.questions = []
        self.enter()
        result = self.body(self.fn.body, self.initial.copy(), self.ops.BoolVal(True), True)
        claim = self.claim(self.fn.post[0], dict(self.initial, out=result), self.initial)
        return [*self.questions, (*self.facts, self.ops.Not(claim))]


def scalar_cases(ty, bits, rng):
    """Return expressions and inputs, including traps and operations masked by a guard."""
    signed = ty.startswith("i")
    low = -(1 << (bits-1)) if signed else 0
    high = low+(1 << bits)-1
    samples = [(low, 1), (high, 1), (high, high), (low, high), (1, 0), (0, 0)]
    if signed:
        samples += [(low, -1), (-7, 3), (7, -3), (-7, -3)]
    samples += [(rng.randint(low, high), rng.randint(low, high)) for _ in range(5)]
    for op in "+-*":
        for policy in ("", "%", "|", "?"):
            expr = f"x {op}{policy} y"
            if policy == "?":
                expr = f"match {expr} {{ Ok(n)=>n, Err(e)=>y }}"

            def traps(x, y):
                return not policy and not low <= {"+": x+y, "-": x-y, "*": x*y}[op] <= high

            yield expr, [(x, y, traps(x, y)) for x, y in samples]
    for op in ("/", "%"):
        yield f"x {op} y", [(x, y, y == 0 or (signed and x == low and y == -1)) for x, y in samples]
    for op in ("&", "|", "^", "<<", ">>"):
        right = str(rng.randrange(1, bits)) if op in ("<<", ">>") else "y"
        yield f"x {op} {right}", [(x, y, False) for x, y in samples]
    yield "~x", [(x, y, False) for x, y in samples]
    for op in ("<<", ">>"):
        yield f"x {op} y", [(high, k, not 0 <= k < bits) for k in (0, bits-1, bits, low)]
    for _ in range(3):
        expr = "x"
        for _ in range(rng.randrange(2, 5)):
            op = rng.choice(("+%", "-|", "*%", "+|", "-%"))
            expr = f"({expr} {op} {rng.choice(('y', '1', '2'))})"
        yield f"if y==0 || x<=y then {expr} else x / y", [
            (x, y, False) for x, y in samples]


class EncoderFuzz(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.work/"main.slop"
        self.exe = self.work/"run"

    def build(self, text):
        self.source.write_text(text)
        code = subprocess.check_output([COMPILER, "--file", self.source], timeout=30)
        build_c(self.exe, code, "-O0")

    def test_scalar_questions_match_z3_and_native_execution(self):
        for width in ("8", "16", "32", "64", "size"):
            with self.subTest(seed=SEED, width=width):
                self.scalars(width)

    def scalars(self, width):
        rng = Random(f"{SEED}/{width}")
        bits = word_size(COMPILER) if width == "size" else int(width)
        source = ["use std.arithmetic.{Overflow}"]
        normal, traps, cases = [], [], []
        for ty in ("i"+width, "u"+width):
            for expr, samples in scalar_cases(ty, bits, rng):
                name = f"op{len(cases)}"
                source.append(f"fn {name}(x y want:{ty})->{ty} ensures out==want = {expr}")
                cases.append((name, expr, samples))
                for x, y, trap in samples:
                    call = f"print_num({name}({x},{y},0))"
                    if trap:
                        traps.append(f"if data.len=={len(traps)+1} {{ {call} }}")
                    else:
                        normal.append(call)
        text = "\n".join(source)
        self.source.write_text(text)
        data = focus_proof.native([COMPILER, "--focus", "op0", "--file", self.source, "--json", "--proof-input"])
        native = [*executable(text), "fn main(in data:[u8])->Unit = {", "if data.len==0 {", *normal, "}", *traps, "}"]
        self.build("\n".join(native))
        observed = iter(map(int, subprocess.check_output([self.exe], input=b"", timeout=10).splitlines()))
        solver = contracts.Program(data)
        local = contracts.Program(data, evidence=certificates.Evidence(no_z3=True))
        count = 0
        for name, expr, samples in cases:
            symbol = data["target"].removesuffix("op0")+name
            z = Observe(solver, solver.functions[symbol])
            r = Observe(local, local.functions[symbol])
            pairs = []
            for query, replay in zip(z.expressions(), r.expressions(), strict=True):
                nodes = replay_terms.encode(replay)
                self.assertEqual(integer_terms.encode(query)[0], nodes, expr)
                pairs.append((z3.And(*query), integer_kernel.well_formed(nodes)))
            for x, y, trap in samples:
                with self.subTest(name=name, expr=expr, x=x, y=y):
                    if trap:
                        count += 1
                        ran = subprocess.run([self.exe], input=bytes(count), capture_output=True, timeout=10)
                        self.assertEqual((ran.returncode, ran.stdout), (2, b""), ran.stderr)
                        result = 0
                    else:
                        result = next(observed)
                    for want in (result,) if trap else (result, int(result == 0)):
                        values = {"x": x, "y": y, "want": want}
                        args = [(z.initial[key], z3.IntVal(n)) for key, n in values.items()]
                        by_name = {r.initial[key].args[0]: n for key, n in values.items()}
                        for j, (formula, nodes) in enumerate(pairs):
                            witness = [by_name[n[1]] for n in nodes if n[0] == "Int"]
                            violation = integer_kernel.value_of(nodes, witness)
                            self.assertEqual(z3.simplify(z3.substitute(formula, *args)), z3.BoolVal(violation))
                            if violation:
                                break
                        if trap:
                            self.assertTrue(violation and j < len(pairs)-1)
                        else:
                            self.assertEqual((j, violation), (len(pairs)-1, want != result))
        self.assertIsNone(next(observed, None))

    def compare_unit(self, source):
        """Ask both front ends for the entire question list and replay both certificates."""
        self.source.write_text(source)
        command = verified.command_for(COMPILER, ROOT, self.source)
        checks = []
        for local in (False, True):
            evidence = certificates.Evidence(no_z3=local)
            _, report, _ = verified.prove_unit(command, evidence=evidence)
            _, (code, replay, _) = verified.replay_generated(command, report, evidence)
            checks.append([(row["question"], "witness" in row) for row in evidence.questions])
            self.assertEqual(len(checks[-1]), replay["certificate"]["questions"])
        self.assertEqual(checks[0], checks[1])
        build_c(self.exe, code, "-O0")

    def reject(self, source, code):
        self.source.write_text(source)
        command = verified.command_for(COMPILER, ROOT, self.source)
        for local in (False, True):
            with self.assertRaises(verified.Failure) as bad:
                verified.build_unit(command, no_z3=local)
            self.assertEqual(bad.exception.fields["code"], code, bad.exception.fields)

    def test_slice_offsets_loop_invariants_and_ranges(self):
        rng = Random(SEED)
        for start, needle in [(0, 0), (1, 255), (rng.randrange(2, 8), rng.randrange(256))]:
            with self.subTest(seed=SEED, start=start, needle=needle):
                source = f"""fn missing(in s:[u8])->Bool
  ensures out==all(0,s.len,|j| s[j]!={needle})
= {{
  for i in 0..s.len
    invariant all(0,i,|j| s[j]!={needle}) {{
    if s[i]=={needle} {{ return false }}
  }}
  true
}}
fn main(in data:[u8])->usize !{{io,alloc}}
  ensures out==(if data.len<{start} || all(0,data.len-{start},|p| data[{start}+p]!={needle}) then 1 else 0)
= if data.len<{start} || missing(data[{start}..data.len]) then 1 else 0
"""
                self.compare_unit(source)
                for size in (0, start, start+1, start+2, 33):
                    data = bytearray(rng.randbytes(size))
                    for i in (None, 0, start, size-1):
                        sample = data.copy()
                        if i is not None and 0 <= i < size:
                            sample[i] = needle
                        ran = subprocess.run([self.exe], input=sample, capture_output=True, timeout=10)
                        self.assertEqual((ran.returncode, ran.stderr), (int(needle not in sample[start:]), b""), sample)
                self.reject(source.replace("if s[i]==", "if s[i]!="), "invariant_step")

    def test_recursive_contract_calls_and_descent(self):
        rng = Random(SEED)
        for base in (0, 1, rng.randrange(2, 16)):
            with self.subTest(seed=SEED, base=base):
                source = f"""fn reduce(n:u8)->u8
  decreases n
= if n<={base} then n else reduce(n-1)
fn call(n:u8)->u8
  ensures out==reduce(n)
= reduce(n)
fn main(in data:[u8])->usize !{{io,alloc}}
  ensures out==(if data.len==0 then 0 else reduce(data[0]))
= if data.len==0 then 0 else usize(call(data[0]))
"""
                self.compare_unit(source)
                for n in (0, base, base+1, 255, *rng.randbytes(10)):
                    ran = subprocess.run([self.exe], input=bytes([n]), capture_output=True, timeout=10)
                    self.assertEqual((ran.returncode, ran.stderr), (min(n, base), b""))
                self.reject(source.replace("reduce(n-1)", "reduce(n)"), "recursive_decrease")

    def test_splitting_a_question_never_loses_a_failing_input(self):
        from lab import range_split, replay_terms as rt
        from lab.test_smaller_claims import translated

        # Check implication in the direction needed for soundness. A weaker
        # part can fail even if the original claim holds for this input.
        def covered(split, facts, goal):
            parts = split(rt, facts, goal)
            self.assertTrue(parts)
            via_z3 = split(z3, list(map(translated, facts)), translated(goal))
            self.assertEqual([replay_terms.encode(p) for p in parts],
                             [integer_terms.encode(p, ranges=True)[0] for p in via_z3])
            original = rt.And(*facts, rt.Not(goal))
            any_open = rt.Or(*(rt.And(*part) for part in parts))
            solver = z3.Solver()
            solver.add(translated(original), z3.Not(translated(any_open)))
            self.assertEqual(solver.check(), z3.unsat)

        rng = Random(SEED)
        i, j, n, x, y = rt.Ints("i j n x y")
        guard, flag = rt.Bools("guard flag")
        a, b = (rt.Array(name, "Int", "Int") for name in ("a", "b"))
        for _ in range(24):
            k = rng.randrange(-2, 3)
            left = rt.ForAll(i, rt.Implies(i < n, a[i+k] == x))
            right = rt.ForAll(i, rt.Implies(i < n, rt.ForAll(j, rt.Implies(j < i, b[j] == y))))
            condition = rt.Implies(guard, rt.And(left, rt.And(flag, right)))
            covered(range_split.together, [n >= rt.IntVal(0)], condition)
            promise = rt.Implies(guard, rt.Implies(rt.And(left, right), rt.ForAll(i, a[i] >= rt.IntVal(k))))
            covered(range_split.together, [n >= rt.IntVal(0), b[x] < y, promise, flag == (a[x] >= rt.IntVal(k))], flag)
            factor = n if not k else n+k
            covered(range_split.product_cases, [y == factor*a[k]], y == factor*x)
