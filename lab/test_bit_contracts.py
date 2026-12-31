"""Check fixed-width logical expressions, formulas and the native bit rules together."""

from itertools import product
import json
import operator
import random
import re
import shlex
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (bit_logic, contracts, evaluate as evaluator, focus_proof, integer_kernel, integer_terms,
                 replay_terms as rt,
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
    def test_typed_constructors_match_z3_without_changing_its_wrappers(self):
        from lab.solver_terms import Terms

        original = z3.And, z3.IntVal, z3.ArithRef.__add__, z3.ArithRef.is_int
        ops = Terms()

        x, y = ops.Int("x"), ops.Int("y")
        cells = ops.Array("cells", ops.IntSort(), ops.IntSort())
        flags = ops.Array("flags", ops.IntSort(), ops.BoolSort())
        for value in (y, ops.IntVal(-3), ops.IntVal(0), ops.IntVal(2**64), ops.IntVal("33")):
            for op in "+-*":
                for a, b in ((x, value), (value, x)):
                    fast = ops.arithmetic(op, a, b)
                    ordinary = contracts.ARITHMETIC[op](a, b)
                    self.assertIs(type(fast), type(ordinary))
                    self.assertTrue(fast.eq(ordinary))
                    self.assertTrue((cells[x] == fast).eq(cells[x] == ordinary))

        def expressions(make):
            p, q = x == 0, y < 0
            yield from (make.Not(p), make.Implies(p, q), make.If(q, x, cells[y]),
                        make.If(p, p, q), make.And(), make.Or(), make.And(p, q), make.Or([p, q, p]),
                        make.And(p, True), make.If(p, x, 2), make.If(p, x, z3.Real("r")),
                        make.If(p, make.Lambda(x, x+1), make.Lambda(x, x-1)),
                        make.If(p, make.ForAll(x, p), q))

        for fast, ordinary in zip(expressions(ops), expressions(z3), strict=True):
            self.assertIs(type(fast), type(ordinary))
            self.assertTrue(fast.eq(ordinary), (fast.sexpr(), ordinary.sexpr()))
        for array in (cells, flags, ops.K(ops.IntSort(), ops.IntVal(0))):
            result = ops.read_cell(array, x)
            self.assertIs(type(result), type(array[x]))
            self.assertTrue(result.eq(array[x]))
        # merge() can elide a choice only for two references to the same
        # binding. A repeated expression must still get a fresh wrapper.
        for make in (lambda: ops.IntVal(0), lambda: ops.arithmetic("+", x, y),
                     lambda: ops.read_cell(cells, x), lambda: ops.And(x == 0, y == 0)):
            a, b = make(), make()
            self.assertIsNot(a, b)
            self.assertTrue(a.eq(b))
            self.assertTrue(contracts.merge(ops, x < y, a, b).eq(z3.If(x < y, a, b)))
        words = bit_logic.Words(ops)
        for test in contracts.COMPARE.values():
            for a, b in ((x, ops.IntVal(1)), (ops.IntVal(1), x), (cells[x], y)):
                self.assertTrue(words.compare(test, a, b).eq(test(a, b)))
        for value in (x, ops.IntVal(2**64), z3.Real("r"), flags[y], True, 0):
            self.assertEqual(ops.is_int(value), z3.is_int(value))
        self.assertEqual(original, (z3.And, z3.IntVal, z3.ArithRef.__add__, z3.ArithRef.is_int))
        with self.assertRaises(z3.Z3Exception):
            ops.arithmetic("+", x, ops.Int("y", z3.Context()))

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

    def test_equal_tables_share_only_the_same_inputs_and_word_type(self):
        for ops in (rt, z3):
            a, b, c = map(ops.Int, "abc")
            words = bit_logic.Words(ops)

            def combine(op, x, y=None, bounds=(0, 255)):
                return words.combine(op, x, y, *bounds)

            for op in "&|^":
                term = combine(op, a, b)
                self.assertIs(combine(op, b, a), term)
                self.assertIsNot(combine(op, b, c), term)
                self.assertIsNot(combine(op, b, a, (-128, 127)), term)
                self.assertIsNot(combine(op, b, a, (0, 65535)), term)
                self.assertIs(combine(op, term, c), combine(op, combine(op, c, b), a))
            cleared = combine("&", a, combine("~", b))
            self.assertIs(cleared, combine("&", combine("~", b), a))
            self.assertIsNot(cleared, combine("&", combine("~", a), b))
            self.assertIsNot(combine("&", a, ops.IntVal(7)), combine("&", a, ops.IntVal(3)))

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

    def verdict(self, source, target, no_z3):
        self.entry.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.entry, subject="f", target=target)
        try:
            verified.build_unit(command, library=True, no_z3=no_z3)
        except verified.Failure as failure:
            return failure.fields["code"]
        return None

    def test_swapping_words_needs_no_search_for_counterexamples(self):
        for no_z3 in (False, True):
            for op, right in product("&|^", ("b", "~b")):
                source = f"fn f(a b:u64)->u64 !{{}} ensures out==a {op} {right} = {right} {op} a"
                with self.subTest(no_z3=no_z3, op=op, right=right):
                    self.assertIsNone(self.verdict(source, "native", no_z3))

    def test_swapping_which_word_is_complemented_has_a_concrete_counterexample(self):
        for no_z3, kind in product((False, True), ("u8", "u64")):
            with self.subTest(no_z3=no_z3, kind=kind):
                self.entry.write_text(f"fn f(a b:{kind})->{kind} !{{}} ensures out==a & ~b = ~a & b")
                issue = self.query("f", *(["--no-z3"] if no_z3 else []), expect=1)
                self.assertEqual((issue["code"], issue["witness"]), ("postcondition", "input"))
                a, b = issue["inputs"]["a"], issue["inputs"]["b"]
                self.assertEqual(issue["outcome"]["out"], ~a & b)
                self.assertNotEqual(a & ~b, ~a & b)

    def test_a_word_keeps_its_type_through_every_binding_and_read(self):
        # $n$ stands for ~n and then for n<<4. A contract that reads a u8 as a usize gives 272 for
        # 17<<4, where the body gives 16.
        types = """type Option[T] = None | Some(T)
type Kind = Small(u8) | Large(u16)
type Text = {src:Bytes}
type Byte = {n:u8}
type Step = static fn(u8)->u8 !{}
fn same(x:u8)->u8 ensures out==x = x
fn main()->Unit = { let g:Step=same }
"""
        for source in (
                "fn f(n:u8)->u8 ensures out==$n$ = $n$",
                "fn f(in s:[u8])->u8 requires s.len>1 ensures out==$s[1..2][0]$ = $s[1]$",
                "fn f(s:Bytes)->u8 requires s.len>2 ensures out==$s[1..3][1..2][0]$ = $s[2]$",
                "fn f(t:Text)->u8 requires t.src.len>0 ensures out==$t.src[0]$ = { let s=t.src\n $s[0]$ }",
                "fn f(g:Step)->u8 ensures out==$g(17)$ = { let x=g(17)\n $x$ }",
                "fn f(n:u8)->u8 ensures out==$same(n)$ = $n$",
                "fn f(o:Option[u8])->u8 ensures match o { Some(n) => out==$n$, None => out==0 }\n"
                "= match o { Some(m) => $m$, None => 0 }",
                "fn f(o:Option[Byte])->u8 ensures out==(match o { Some(b) => $b.n$, None => 0 })\n"
                "= match o { Some(b) => $b.n$, None => 0 }",
                "fn f(o:Option[u8])->u8 ensures out==$(match o { Some(n) => n, None => 1 })$\n"
                "= { let n=match o { Some(m) => m, None => 1 }\n $n$ }",
                "fn f(n:u8)->u8 ensures out==(match Small(n) { Small(b) => $b$, Large(b) => 0 }) = $n$",
                "fn f(n:u8)->Result[u8,u16] ensures match out { Ok(a) => a==$n$, Err(b) => $b$==$u16(n)$ }\n"
                "= if n<9 then Ok($n$) else Err(u16(n))",
                "fn f(k:Kind)->u16 ensures match k { Small(n) => out==$n$, Large(n) => out==$n$ }\n"
                "= match k { Small(a) => u16($a$), Large(b) => $b$ }",
                "fn f(o:Option[u8])->u8 ensures out==0 = match o { Some(a) => { let x=$a$\n ghost c=a\n"
                " prove x==$a$ && x==$c$\n 0 }, None => 0 }"):
            for operation in r"(~\1)", r"(\1<<4)":
                text = re.sub(r"\$(.+?)\$", operation, source)
                with self.subTest(source=text):
                    self.check(types+text)
        # A view of a vector holds bytes too.
        self.check("""fn f(n:u8)->u8 !{alloc,state} ensures out==0 = {
 let mut v=byte_vec()
 vec_push(mut v,n)
 let w=vec_view(v)
 prove w[0]<<4==n<<4 && w[0..1][0]<<4==n<<4
 0
}""")
        # The index of a range is a usize, in a contract as in a loop.
        self.check("""fn f(n:u8)->usize requires n<20 ensures out==0 && all(0,n,|i| i<<4==16*i+out) = {
 for i in 0..usize(n) invariant i<<4==16*i { prove i<<4==16*i }
 0
}""")

    def test_a_literal_takes_the_type_that_it_has_in_a_body(self):
        byte = "type Option[T] = None | Some(T)\ntype Byte = Missing | Value(u8)\n"
        payload = byte+"fn f(n:u8)->u32 ensures out==(match Value(n) { Value(b) => b<<4, Missing => 0 }) = "
        choice = "fn f(c:Bool)->u64 ensures out==(if c then ~0 else 0) = if c then "
        part = "fn f(in s:[u8])->u32 requires s.len>0 ensures out==(s[0..1][0]<<4) = "
        # h and f promise one number, so their bodies have to return the same one.
        twins = "fn h(c:Bool)->u8 ensures out==(if c then (255<<4)>>4 else 0) = if c then %s else 0\n" \
                "fn f(c:Bool)->u8 ensures out==h(c) = if c then 15 else 0"
        same = "fn same(x:u8)->u8 ensures out==x = x\n"
        cases = (
            (payload+"u32(n)<<4", "postcondition"), (payload+"u32(n<<4)", None),
            (part+"u32(s[0])<<4", "postcondition"), (part+"u32(s[0]<<4)", None),
            (choice+"4294967295 else 0", "postcondition"), (choice+"~0 else 0", None),
            (choice.replace("out==(if c then ~0 else 0)", "(if c then ~0 else 0)==out")+"~0 else 0", None),
            (twins % 255, "postcondition"), (twins % 15, None),
            ("fn f(n:u8)->u8 requires n<16 ensures out==n+(255<<4) = n+(255<<4)", None),
            ("fn f(n:u8)->Bool ensures out==(0<=255<<4<n) = 255<<4<n", None),
            (same+"fn f()->u8 ensures out==same(255<<4) = same(255<<4)", None),
            ("fn f()->usize ensures out==widen(255<<4) = widen(255<<4)", None),
            ("fn f()->Bool ensures out==(~-1==0) = ~-1==0", None),
            (byte+"fn f(n:u8)->Option[u8] ensures out==(if n<9 then Some(255<<4) else None) "
                  "= if n<9 then Some(240) else None", None),
            # A number called widen or u8 does not hide the function that a call names.
            (byte+"fn f(o:Option[u8],n:u8)->usize ensures out==(match o { Some(widen) => widen(n)<<4, None => 0 }) "
                  "= match o { Some(w) => widen(n)<<4, None => 0 }", None),
            (byte+"fn f(o:Option[u16],n:u8)->u8 ensures out==(match o { Some(u8) => u8(n)<<4, None => 0 }) "
                  "= if o==None then 0 else n<<4", None),
            # The argument of a conversion comes first. A literal there is a usize.
            ("fn f()->u64 ensures out==u64(~0) = u64(~0)", None),
            ("fn f()->u8 ensures out==u8(255<<4) = 240", "contract_range"),
            ("fn f(n:u8)->u8 requires 0&1==0 && all(0,n,|i| i&1<2 && ~i<=usize.max) ensures out==n = n", None),
            # No body could mix these types, so the clause needs a conversion.
            ("fn f(n:u32)->u64 ensures out==(3<<31)+n = u64(n)+2147483648", "contract_type"),
            ("fn f(n:u32)->u64 ensures out==(u64(3)<<31)+n = (3<<31)+u64(n)", None),
            ("fn f(a:u8,b:u16)->u16 ensures out==(a+b)<<1 = 0", "contract_type"),
            ("use std.arithmetic.{Overflow}\nfn f(n:u8)->Result[u8,Overflow] "
             "ensures (match out { Ok(b) => b<<4==(n+1)*16%256, Err(e) => n==255 }) = n+?1", None),
            (byte+"fn f(n:u8)->u8 ensures out==n = match Value(n) { "
                  "Value(b) => { prove b<<1==2*n%256\n b }, Missing => 0 }", None),
            ("fn f(n:u8)->u8 ensures out==n = { let mut k:u8=0\n"
             " for i in 0..usize(n) invariant k==i && i&1==i%2 { k=k+1 }\n k }", None),
        )
        for source, code in cases:
            for target, local in product(("native", WASM), (False, True)):
                with self.subTest(source=source, target=target, local=local):
                    self.assertEqual(self.verdict(source, target, local), code)
        error = self.check("fn f(n:u32)->u64 ensures out==(3<<31)+n = 0", code="contract_type")
        self.assertIn("the integer type of 3 is unclear here", error["message"])

    def test_a_mistake_in_an_operand_keeps_its_own_message(self):
        # Advice to write u8(flgas) would not help.
        for clause, message in (("out==(flgas&1==1)", "unknown name flgas"), ("out==(1|flgas==1)", "unknown name flgas"),
                                ("out==(b.m<<4==0)", "unknown name m"), ("out==(hlp(n)<<4==0)", "calls inside a contract"),
                                ("out==((n==1)&(n==2))", "expected an integer"), ("out==(~(n==1)==0)", "expected an integer"),
                                ("out==(kept<<1==0)", "unknown name kept")):
            source = f"type B = {{n:u8}}\nfn f(b:B,n:u8)->Bool ensures {clause} = {{ let kept=n\n kept==0 }}"
            with self.subTest(clause=clause):
                self.entry.write_text(source)
                self.assertIn(message, self.query("f", expect=1)["message"])

    def test_the_evaluator_reads_the_same_words(self):
        for clause, allowed, refused in (
                ("out==(match Value(n) { Value(b) => b<<4, Missing => 0 })", 240, 4080),
                ("out==(if n>0 then ~0 else 0)", 2**32-1, 255)):
            self.entry.write_text("type Byte = Missing | Value(u8)\n"
                                  f"pub fn f(n:u8)->u32 ensures {clause} = 0\nfn main()->Unit = ()\n")
            program = contracts.Program(focus_proof.native(
                [*verified.command_for(builds.COMPILER, builds.ROOT, self.entry), "--proof-input"]))
            fn = next(f for f in program.functions.values() if f.name == "f")
            for value in (allowed, refused):
                self.assertEqual(evaluator.permits(program, fn, {"n": 255}, {"out": value}), value == allowed)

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

    @unittest.skipUnless(builds.native_proof.supported(64), "native code proof required")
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
    def test_linked_loops_know_the_types_of_their_locals(self):
        self.source.write_text("""pub fn odd(in s:[u8])->usize !{}
  ensures out<=s.len && all(0,out,|j| s[j]%2==0) && (out==s.len || s[out]%2==1)
= {
  let mut i=0
  let mut seen:u8=0
  while i<s.len && seen&1==0
    invariant (i<=s.len && (if seen&1==1 then i>0 && s[i-1]%2==1 && all(0,i-1,|j| s[j]%2==0)
                            else all(0,i,|j| s[j]%2==0)))
    decreases s.len-i {
    seen=s[i]
    i=i+1
  }
  if seen&1==1 then i-1 else i
}
""")
        self.call("wasm", self.source, "--library", "odd", "--no-z3", "-o", self.output, "--zig", policy.ZIG,
                  timeout=120)

    @unittest.skipUnless(policy.ZIG, "Zig required for WebAssembly")
    def test_checked_wasi_exit_with_no_solver(self):
        proof = FLAGS.with_name("flags-wasm.proof")
        args = ("wasm",FLAGS,"--proof",proof,"--require-code-proof","--json")
        build = self.call(*args,"-o",self.output,"--zig",policy.ZIG,timeout=120)
        self.assertEqual(json.loads(build.stdout)["executable_proof"]["exit_status"],0)
        checked = self.call(*args,"--recheck",self.output,"--zig","/no-linker")
        self.assertEqual(json.loads(checked.stdout)["certificate"]["solver_queries"],0)
