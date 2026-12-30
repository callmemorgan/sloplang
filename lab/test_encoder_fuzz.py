"""Seeded differential tests from parsed Slop to proof questions and checked native code."""

from functools import wraps
from pathlib import Path
from random import Random
import subprocess
import tempfile
import unittest

import z3

from bootstrap.sources import compiler_path
from bootstrap.test_writable_slices import build_variants, run_variant, seed_values
from lab import certificates, contracts, focus_proof, integer_kernel, integer_terms, replay_terms, verified
from lab.test_invariants import executable
from tools.replay_proofs import word_size


COMPILER = compiler_path()
ROOT = Path(__file__).resolve().parents[1]


def each_seed(test):
    @wraps(test)
    def run(self):
        for seed in seed_values():
            with self.subTest(seed=seed):
                test(self, seed)
    return run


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

    def build(self, text):
        self.source.write_text(text)
        code = subprocess.check_output([COMPILER, "--file", self.source], timeout=30)
        self.builds = build_variants(self.work, code)

    def execute(self, data, status=0, *, trap=False):
        reference = None
        for exe in self.builds:
            ran = run_variant(exe, data)
            self.assertEqual(ran.returncode, status, (exe.name, data, ran.stderr[:1000]))
            if trap:
                self.assertRegex(ran.stderr, rb"\ASlop runtime error: [^\n]+\n\Z", exe.name)
            else:
                self.assertEqual(ran.stderr, b"", exe.name)
            if reference is None:
                reference = ran.stdout, ran.stderr
            self.assertEqual((ran.stdout, ran.stderr), reference, (exe.name, data))
        return reference[0]

    @each_seed
    def test_scalar_questions_match_z3_and_native_execution(self, seed):
        for width in ("8", "16", "32", "64", "size"):
            with self.subTest(width=width):
                self.scalars(seed, width)

    def scalars(self, seed, width):
        rng = Random(f"{seed}/{width}")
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
        observed = iter(map(int, self.execute(b"").splitlines()))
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
                        self.assertEqual(self.execute(bytes(count), 2, trap=True), b"")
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

    def compare_unit(self, source, *, scalar=False):
        """Ask both front ends for the entire question list and replay both certificates."""
        self.source.write_text(source)
        command = verified.command_for(COMPILER, ROOT, self.source)
        if scalar:
            tree = subprocess.check_output([*command, "--proof-unit"], timeout=30)
        checks = []
        for local in (False, True):
            evidence = certificates.Evidence(no_z3=local)
            _, report, _ = verified.prove_unit(command, evidence=evidence)
            proof, (code, replay, _) = verified.replay_generated(command, report, evidence)
            checks.append([(row["question"], "witness" in row) for row in evidence.questions])
            self.assertEqual(len(checks[-1]), replay["certificate"]["questions"])
            if scalar:
                cert = self.work / "unit.proof"
                cert.write_bytes(proof)
                ran = subprocess.run([ROOT / "build/slop-verify", "--verify-unit", "-", cert],
                                     input=tree, capture_output=True, timeout=30)
                self.assertEqual((ran.returncode, ran.stderr), (0, b""), local)
                self.assertEqual(ran.stdout, f"{len(evidence.questions)} accepted, 0 rejected\n".encode())
        self.assertEqual(checks[0], checks[1])
        self.builds = build_variants(self.work, code)

    def reject(self, source, code):
        self.source.write_text(source)
        command = verified.command_for(COMPILER, ROOT, self.source)
        for local in (False, True):
            with self.assertRaises(verified.Failure) as bad:
                verified.build_unit(command, no_z3=local)
            self.assertEqual(bad.exception.fields["code"], code, bad.exception.fields)

    @each_seed
    def test_scalar_unit_with_native_reencoding(self, seed):
        # The expression tests above deliberately violate safety conditions.
        # Give the independent scalar encoder a whole, provable unit as well.
        rng = Random(seed)
        x, y = rng.randrange(256), rng.randrange(1, 256)
        delta = rng.randrange(1, 128)
        expected = min(x + delta, 255) % y
        source = f"""fn bump(x:u8)->u8 !{{}}
  ensures out==(if x+{delta}>255 then 255 else x+{delta})
= x+|{delta}
fn residue(x d:u8)->u8 !{{}}
  requires d>0
  ensures out==x%d
= x%d
fn main()->usize !{{}} ensures out=={expected} = usize(residue(bump({x}),{y}))
"""
        self.compare_unit(source, scalar=True)
        self.assertEqual(self.execute(b"", expected), b"")
        self.reject(source.replace("= x+|", "= x+%"), "postcondition")

    @each_seed
    def test_unit_success_after_cancelling_a_file(self, seed):
        status = Random(seed).randrange(1, 255)
        source = f"""use std.fs.{{create_new,cancel_new}}
fn main()->usize
  ensures unpublished("discard") && (out==0 || out=={status})
= match create_new("discard") {{
  Err(e)=>0,
  Ok(file)=>match cancel_new(file) {{ Ok(_)=>{status}, Err(_)=>0 }}
}}
"""
        self.compare_unit(source)
        self.assertEqual(self.execute(b"", status), b"")
        self.assertFalse((self.work / "discard").exists())
        self.reject(source.replace(f"Ok(_)=>{status}", "Ok(_)=>255"), "postcondition")

    @each_seed
    def test_copyable_and_consuming_record_patterns(self, seed):
        rng = Random(seed)
        pivot = rng.randrange(1, 256)
        source = f"""type Pair = {{left:usize,right:usize}}
type Owned = {{xs:Vec[usize],fallback:usize}}
fn choose(p:Pair)->usize !{{alloc,state}}
  ensures out==(if p.left<{pivot} then p.left else p.right)
= match p {{ Pair(x,y)=>{{
  let mut v=Vec[usize]()
  v.push(x)
  let item=Owned(move(v),y)
  match move(item) {{ Owned(xs,b)=>if xs[0]<{pivot} then xs[0] else b }}
}} }}
fn main(in data:[u8])->usize !{{io,alloc,state}}
  ensures out==(if data.len<2 then 0 else if data[0]<{pivot} then data[0] else data[1])
= if data.len<2 then 0 else choose(Pair(widen(data[0]),widen(data[1])))
"""
        self.compare_unit(source)
        self.assertEqual(self.execute(b""), b"")
        for x in (0, pivot-1, pivot, 255, *rng.randbytes(12)):
            y = rng.randrange(256)
            self.assertEqual(self.execute(bytes((x, y)), x if x < pivot else y), b"")
        self.reject(source.replace("then xs[0]", "then b"), "postcondition")
        self.reject(source.replace("Pair(x,y)", "Pair(y,x)"), "postcondition")

    @each_seed
    def test_mixed_row_loans_copy_the_selected_cell(self, seed):
        rng = Random(seed)
        width = rng.randrange(2, 6)
        i, j = rng.sample(range(3), 2)
        n = 3*width
        pushes = "\n".join(f"  v.push(widen(data[{k}]))" for k in range(n))
        source = f"""fn copy(in a:[usize],mut b:[usize])->Unit !{{state}}
  requires a.len>0 && b.len>0
  ensures b[0]==old(a[0])
= b.set(0,a[0])
fn row(mut x:[usize],i j:usize)->Unit !{{state}}
  requires x.len=={n} && i<3 && j<3
  ensures i!=j ==> x[j*{width}]==old(x[i*{width}])
= {{
  let w={width}
  if i<j || j<i {{ copy(x[i*w..(i+1)*w],mut x[j*w..(j+1)*w]) }}
}}
fn main(in data:[u8])->usize !{{io,alloc,state}}
  ensures out==(if data.len<{n} then 0 else data[{i*width}])
= {{
  if data.len<{n} {{ return 0 }}
  let mut v=Vec[usize]()
{pushes}
  row(mut v,{i},{j})
  v[{j*width}]
}}
"""
        self.compare_unit(source)
        for size in (0, n-1, n, n+1):
            data = rng.randbytes(size)
            self.assertEqual(self.execute(data, data[i*width] if size >= n else 0), b"")
        self.reject(source.replace("b.set(0,a[0])", "b.set(0,b[0])"), "postcondition")

    @each_seed
    def test_sort_by_preserves_the_order_of_equal_records(self, seed):
        # sort_by takes a callback outside the proof profile. Compare the
        # original indices with Python's stable sort, including both margins.
        self.build("""use std.sort.{sort_by}
use std.map.{Order,by_usize}
type Row = {key:usize,index:usize}
fn order(a b:Row)->Order !{} = by_usize(a.key,b.key)
fn main(in data:[u8])->Unit = {
  let mut rows=Vec[Row]()
  for i in 2..data.len { rows.push(Row(widen(data[i]),i-2)) }
  sort_by(mut rows[widen(data[0])..widen(data[1])],order)
  for i in 0..rows.len { match rows[i] { Row(_,k)=>write_byte(u8(k)) } }
}
""")
        rng = Random(seed)
        for size in (0, 1, 7, 8, 9, 17, 63, 128, 255):
            keys = rng.choices(range(5), k=size)
            for lo, hi in ((0, size), sorted(rng.choices(range(size+1), k=2))):
                indices = list(range(size))
                indices[lo:hi] = sorted(indices[lo:hi], key=keys.__getitem__)
                self.assertEqual(self.execute(bytes([lo, hi, *keys])), bytes(indices))

    @each_seed
    def test_slice_offsets_loop_invariants_and_ranges(self, seed):
        rng = Random(seed)
        for start, needle in [(0, 0), (1, 255), (rng.randrange(2, 8), rng.randrange(256))]:
            with self.subTest(start=start, needle=needle):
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
                        self.assertEqual(self.execute(sample, int(needle not in sample[start:])), b"", sample)
                self.reject(source.replace("if s[i]==", "if s[i]!="), "invariant_step")

    @each_seed
    def test_recursive_contract_calls_and_descent(self, seed):
        rng = Random(seed)
        for base in (0, 1, rng.randrange(2, 16)):
            with self.subTest(base=base):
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
                    self.assertEqual(self.execute(bytes([n]), min(n, base)), b"")
                self.reject(source.replace("reduce(n-1)", "reduce(n)"), "recursive_decrease")

    @each_seed
    def test_splitting_a_question_never_loses_a_failing_input(self, seed):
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

        rng = Random(seed)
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
