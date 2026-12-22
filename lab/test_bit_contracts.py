"""Check fixed-width logical expressions, formulas and the native bit rules together."""

from itertools import product
import json
import operator
import random
import shlex
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (bit_logic, integer_kernel, integer_terms, replay_terms as rt,
                 test_focus_proof as focus, test_policy as policy, test_verified as builds, verified)
from tools import certify


FLAGS = builds.EXAMPLES/"flags.slop"
WASM = "wasm32-wasi"
OPS = {"&": operator.and_, "|": operator.or_, "^": operator.xor,
       "<<": operator.lshift, ">>": operator.rshift}


def evaluate(nodes, **env):
    args = [env[name] for op, name, *_ in nodes if op == "Int"]
    return integer_kernel.value_of(nodes, args)


class BitRules(unittest.TestCase):
    def test_all_operands_at_small_widths_and_representative_real_words(self):
        # Use widths small enough to enumerate every signed and unsigned
        # operand. At machine widths exercise both ends and the sign bit.
        for width, signed in product((3,4,8,16,32,64), (False, True)):
            size = 1 << width
            lo = -size//2 if signed else 0
            hi = lo + size-1

            def wrap(x):
                return lo+(x-lo)%size

            numbers = (list(range(lo,hi+1)) if width < 8 else
                       sorted({lo, lo+1, hi-1, hi, 0, 1, 2, wrap(0x5555555555555555), wrap(-2)}))
            x, y = rt.Int("x"), rt.Int("y")
            words = bit_logic.Words(rt)
            flip = rt.encode_value(words.combine("~", x, None, lo, hi))
            for a in numbers:
                self.assertEqual(evaluate(flip, x=a), wrap(~a))
            for op, apply in OPS.items():
                symbolic = rt.encode_value(words.combine(op, x, y, lo, hi))
                for b in range(width) if op in bit_logic.SHIFTS else numbers:
                    fixed = rt.encode_value(words.combine(op, x, rt.IntVal(b), lo, hi))
                    for a in numbers:
                        want = wrap(apply(a,b))
                        self.assertEqual(evaluate(symbolic, x=a, y=b), want, (width, signed, a, op, b))
                        self.assertEqual(evaluate(fixed, x=a), want, (width, signed, a, op, b))

    def test_bitwise_identities_with_distinct_sources_and_repeated_inputs(self):
        rng = random.Random(731)
        for lo, hi in ((0,255), (-128,127)):
            names = "abcdefgh"
            words = bit_logic.Words(rt)
            inputs = {name: rt.Int(name) for name in names}
            term = inputs["a"]
            steps = []
            # More than six words also exercises the exact expansion when
            # the truth table would be too large.
            for key in names+"ebacab":
                op = rng.choice(("&", "|", "^", "~"))
                term = words.combine(op, term, None if op == "~" else inputs[key], lo, hi)
                steps.append((op,key))
                nodes = rt.encode_value(term)
                for _ in range(16):
                    vals = {k:rng.randint(lo,hi) for k in names}
                    n = vals["a"]
                    for sign, part in steps:
                        n = lo+((~n if sign == "~" else OPS[sign](n,vals[part]))-lo)%256
                    self.assertEqual(evaluate(nodes, **vals), n, (vals,steps))

    def test_both_expression_builders_agree(self):
        def values(ops, lo, hi):
            a, b, n = map(ops.Int, ("a","b","n"))
            w = bit_logic.Words(ops)
            x = w.combine("~", b, None, lo, hi)
            y = w.combine("&", a, x, lo, hi)
            joined = w.combine("|", y, w.combine("&", a,b,lo,hi), lo, hi)
            mask = w.combine("<<",ops.IntVal(1), n, lo, hi)
            return [joined==a, w.combine("&",y,b,lo,hi)==0, w.combine("&",a,mask,lo,hi)!=0,
                    w.combine("^",a,b,lo,hi) == w.combine(">>",x,n,lo,hi)]
        for bounds in ((-128,127),(0,2**32-1),(-2**63,2**63-1)):
            with self.subTest(bounds=bounds):
                actual, _ = integer_terms.encode(values(z3,*bounds))
                self.assertEqual(actual,rt.encode(values(rt,*bounds)))

    def test_small_witness_must_satisfy_every_assumption(self):
        x, y = z3.Ints("x y")
        solver = z3.SolverFor("QF_LIA")
        solver.add(y == 1, x>=0, x<=3)
        found = bit_logic.small_witness(z3,solver,[x==2])
        self.assertTrue(z3.is_true(found.eval(z3.And(y==1,x==2))))
        self.assertIsNone(bit_logic.small_witness(z3,solver,[y==2]))
        self.assertIsNone(bit_logic.small_witness(z3,solver,[x==2,x==1]))
        self.assertIsNone(bit_logic.small_witness(z3,solver,[x==3]))


class BitContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def test_checked_shifts_with_signed_counts_and_guards(self):
        for kind in ("u8","u16","i32","i64"):
            width = int(kind[1:])
            for op in ("<<", ">>"):
                with self.subTest(kind=kind, operation=op):
                    code = f"""fn f(x:{kind},k:i16)->{kind}
 requires 0<=k<{width}
 ensures out==x{op}k
= x{op}k"""
                    self.check(code)
                    for guard, invalid in ((f"k=={width}",width), ("k== -1",-1)):
                        bad = self.check(code.replace(f"0<=k<{width}",guard), code="shift_count")
                        self.assertEqual(bad["outcome"], {"count":invalid,"width":width})
        self.check("""fn f(x:u8,k:i32)->u8
 ensures out==(if k<0 || k>=8 then 0 else x<<k)
= if k<0 || k>=8 then 0 else x<<k""")
        self.check("""fn f(x:u8,k:u32)->Bool
 ensures out==(k<8 && x>>k!=0)
= k<8 && x>>k!=0""")

    def test_runtime_and_logical_counts_are_independent_obligations(self):
        for code in ("fn f(x:u8)->u8 ensures out==x = x>>8",
                     "fn f(x:u8)->u8 ensures out==x<<8 = x",
                     "fn f(x:i8)->i8 ensures out==x = x<<i64(-1)",
                     "fn f(x:u64)->u64 ensures out==x = x>>u64(18446744073709551615)"):
            self.check(code,code="shift_count")
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            with self.assertRaises(verified.Failure) as fault:
                cmd = verified.command_for(builds.COMPILER,builds.ROOT,FLAGS)
                verified.prove_unit(cmd)
            self.assertEqual(fault.exception.fields["code"],"unknown")

    def test_width_signedness_and_casts_in_logical_expressions(self):
        for src in (
            "fn f()->u8 ensures out==~0 = ~0",
            "fn f()->u8 ensures ~0==out = ~0",
            "fn f(x:i8)->i8 ensures out== -1-x = ~x",
            "fn f(x:i8)->i8 ensures out==x/2 = x>>1",
            "fn f(x:i8)->Bool ensures out==(x<0) = (x & -128)!=0",
            "fn f(x:u8)->u8 ensures out==(2*x)%256 = x<<1",
            "fn f(x:u16)->u16 ensures out==x%256 = x&255",
            "fn f(x:u32)->Bool ensures out==((x/8)%2==1) = x&1<<3!=0",
            "fn f(x:u32)->u8 requires x<=255 ensures out==~u8(x) = ~u8(x)",
            "fn f(x:u16)->u16 ensures out==inv(x) = ~x\nfn inv(x:u16)->u16 ensures out==~x = ~x",
            "fn f(mut flags:u8)->Unit !{state} ensures flags==old(flags)&~16 = {flags=flags&~16}",
            "fn f(in data:[u16])->u16 requires data.len>0 ensures out==~data[0] = ~data[0]",
            "type Perm = {flags:u8}\nfn f(p:Perm)->u8 ensures out==~p.flags = ~p.flags",
            "type P = private {x:u8} where x & 3 != 0\nfn f(p:P)->u8 ensures out&3!=0 = p.x",
            "fn f(x:u8)->u8 ensures out==x^127 = {let m=x^127\n prove ~m<=255\n m}",
        ):
            with self.subTest(source=src):
                self.check(src)
        self.check("fn f(x:u8,y:u16)->u8 ensures out==x&y = x", code="contract_type")
        self.check("fn f(x:u8)->u8 ensures out==x&256 = 0", code="contract_range")
        self.check("fn f(x:u8)->u8 ensures out==u8(x+1) = x", code="contract_range")
        self.check("fn f(x:u8)->u8 ensures out==x+1 = x<<1", code="postcondition")

    def test_edit_changes_the_operation_and_keeps_the_original_file(self):
        for name, before, after in (("clear","flags & ~mask","flags ^ mask"),
                                    ("has","1<<bit","1>>bit"),
                                    ("main","has(changed,7)","has(changed,32)")):
            issue = self.query(name,"--replace",before,after,entry=FLAGS,expect=1)
            self.assertEqual(issue["code"],"precondition" if name=="main" else "postcondition")
            if name=="clear":
                x, m = (issue["inputs"][k] for k in ("flags","mask"))
                self.assertNotEqual(x & ~m, x ^ m)
            elif name=="has":
                x, n = (issue["inputs"][k] for k in ("flags","bit"))
                self.assertNotEqual(bool(x & (1<<n)),bool(x & (1>>n)))
        self.assertIn("flags & ~mask", FLAGS.read_text())


class BitBuilds(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("bare", "exec "+shlex.quote(sys.executable)+' -I -S "$@"')
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, FLAGS)
        self.bits = verified.native([*cmd, "--proof-input"])["usize_bits"]

    def test_certificates_and_bad_edits_in_both_word_sizes(self):
        for target in ("native", WASM):
            report = certify.certify(FLAGS, compiler=builds.COMPILER, target=target, output=self.output)
            self.assertEqual(len(report["functions"]),3)
            self.assertEqual(report["certificate"]["questions"],28)
            saved = FLAGS.with_name("flags-native.proof" if target=="native" else "flags-wasm.proof")
            if target == "native" and self.bits != 64:
                bad = self.call("certify", FLAGS, "--recheck", saved, "--json", status=1)
                self.assertEqual(json.loads(bad.stderr)["code"], "certificate_context")
                saved = self.output
            for proof in dict.fromkeys((saved, self.output)):
                replay = self.call("certify", FLAGS, "--target",target,"--recheck",proof,"--json")
                row = json.loads(replay.stdout)
                self.assertEqual(row["functions"],report["functions"])
                self.assertEqual(row["certificate"]["solver_queries"],0)
            original = self.output.read_bytes()
            self.source.write_text(FLAGS.read_text().replace("= flags & ~mask\n","= flags ^ mask\n"))
            with self.assertRaises(verified.Failure) as failure:
                certify.certify(self.source,compiler=builds.COMPILER,target=target,output=self.output)
            self.assertEqual(failure.exception.fields["code"],"postcondition")
            self.assertEqual(self.output.read_bytes(),original)

    def test_machine_width_matters_in_the_proof(self):
        self.source.write_text("fn f(x:usize)->usize ensures out==x>>32 = x>>32\n")
        with self.assertRaises(verified.Failure) as failure:
            certify.certify(self.source,compiler=builds.COMPILER,library="f",target=WASM,output=self.output)
        self.assertEqual(failure.exception.fields["code"],"shift_count")
        self.assertEqual(failure.exception.fields["outcome"],{"count":32,"width":32})
        if self.bits == 64:
            report = certify.certify(self.source,compiler=builds.COMPILER,library="f",output=self.output)
            self.assertEqual(report["usize_bits"],64)

    @unittest.skipUnless(builds.native_proof.supported(64), "Linux x86-64 required")
    def test_checked_native_exit_with_no_solver(self):
        if self.bits != 64:
            self.skipTest("native proof needs a 64-bit compiler")
        proof = FLAGS.with_name("flags-native.proof")
        result = self.call("build",FLAGS,"--proof",proof,"--require-code-proof","-o",self.output,"--json")
        checked = json.loads(result.stdout)
        self.assertEqual(checked["executable_proof"]["exit_status"],0)
        self.assertEqual(checked["certificate"]["solver_queries"],0)
        self.call("check",FLAGS,"--proof",proof,"--recheck",self.output)
        self.call("run",FLAGS,"--proof",proof,"--require-code-proof")

    @unittest.skipUnless(policy.ZIG, "Zig required for WebAssembly")
    def test_checked_wasi_exit_with_no_solver(self):
        proof = FLAGS.with_name("flags-wasm.proof")
        args = ("wasm",FLAGS,"--proof",proof,"--require-code-proof","--json")
        build = self.call(*args,"-o",self.output,"--zig",policy.ZIG,timeout=120)
        self.assertEqual(json.loads(build.stdout)["executable_proof"]["exit_status"],0)
        checked = self.call(*args,"--recheck",self.output,"--zig","/no-linker")
        self.assertEqual(json.loads(checked.stdout)["certificate"]["solver_queries"],0)
