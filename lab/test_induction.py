"""Induction, loop exits, recursive calls and their native and WASI limits."""

from itertools import product
import json
import os
import subprocess
import sys
import unittest

from lab import contracts, induction, test_focus_proof as focus, verified


EXAMPLES = focus.EXAMPLES / "contracts"
BATCHES = (EXAMPLES / "batches.slop").read_text()
PARITY = (EXAMPLES / "parity.slop").read_text()
DOWN = """fn down(n:usize)->usize
  ensures out == n
  decreases n
= if n==0 then 0 else 1+down(n-1)
"""


class InductionTests(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    check = focus.FocusProofTests.check
    query = focus.FocusProofTests.query

    def verify(self, source, code=None, *, target="native", cache=None):
        self.entry.write_text(source)
        command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry, target=target)
        with verified.ProofCache(cache, focus.SLOPC) as saved:
            if code is None:
                c, report = verified.prove(command, saved)
                if saved is not None:
                    report["reuse"] = saved.stats(report["functions"])
                return c, report
            with self.assertRaises(verified.Failure) as caught:
                verified.prove(command, saved)
            issue = caught.exception.fields
            self.assertEqual(issue["code"], code, issue)
            return issue

    def native(self, source, status=0):
        self.entry.write_text(source)
        result = subprocess.run([focus.LAUNCHER, "run", self.entry], capture_output=True, timeout=30,
                                env=dict(os.environ, SLOPC=str(focus.SLOPC), PYTHON=sys.executable))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (status, b"", b""))

    def test_all_supported_loop_forms_are_in_the_report(self):
        c, result = self.verify(BATCHES)
        loops = {row["name"]: row["loops"] for row in result["functions"] if "loops" in row}
        self.assertEqual(set(loops), {"split", "packed"})
        for fn, kind in (("split", "while"), ("packed", "for")):
            rule, = loops[fn]
            self.assertEqual((rule["kind"], rule["invariants"]), (kind, 1))
            self.assertTrue(BATCHES[rule["start"]:rule["end"]].startswith(kind))
        self.assertNotIn(b"invariant", c)
        self.assertIn(b"loop measure did not decrease", c)
        self.native(BATCHES)

    def test_induction_base_step_and_progress_fail_separately(self):
        self.verify(BATCHES.replace("let mut left = n", "let mut left = 0"), "invariant_entry")
        for before, after in (("left-3", "left-2"), ("count+3", "count+2")):
            issue = self.verify(BATCHES.replace(before, after), "invariant_step")
            self.assertEqual(issue["witness"], "induction")
            self.assertTrue(issue["loop_heads"][0]["values"])
        issue = self.verify(BATCHES.replace("decreases left", "decreases n"), "loop_decrease")
        self.assertEqual(issue["outcome"]["before"], issue["outcome"]["after"])
        self.verify(BATCHES.replace("full = full+1", "full = full-1"), "out_of_range")
        self.verify(BATCHES.replace("full <= usize.max/3", "true"), "out_of_range")

    def test_multiple_invariants_and_modified_fields(self):
        source = """type Pair = {v:u8,other:u8}
fn advance(mut v:u8)->Unit requires v < 255 ensures v == old(v)+1 = { v=v+1 }
fn f(n:usize)->Pair requires n<=255 ensures out.v==n && out.other==7 = {
 let mut p=Pair(0,7)
 let mut i=0
 while i<n invariant i<=n invariant p.v == i decreases n-i {
  advance(mut p.v)
  i=i+1
 }
 p
}"""
        self.check(source)
        whole = source.replace("advance(mut p.v)", "p=Pair(p.v+1,7)")
        self.check(whole.replace("decreases", "invariant p.other==7 decreases"))
        self.check(whole.replace("p.v+1", "p.v+2"), code="out_of_range")
        self.check(source.replace("advance(mut p.v)", "advance(mut p.v)\n  p=Pair(p.v,3)"), code="postcondition")
        self.check(source.replace("invariant p.v == i ", ""), code="precondition")
        self.check(source.replace("invariant i<=n ", ""), code="postcondition")

    def test_a_loop_cannot_assume_its_own_conclusion(self):
        source = """fn f(n:usize)->usize ensures out==n = {
 let mut i=0
 while i<n invariant i<=n decreases n-i { i=i+1 }
 i
}"""
        self.check(source)
        self.check(source.replace("i<=n", "false"), code="invariant_entry")
        self.check(source.replace("i<=n", "i<n"), code="invariant_entry")
        self.check(source.replace("i<=n", "i==0"), code="invariant_step")
        self.check(source.replace("i<=n", "i"), code="expected_bool")
        self.check(source.replace("i<=n", "missing==0"), code="unknown_name")
        weak = self.check(source.replace("invariant i<=n ", ""), code="postcondition")
        self.assertEqual(weak["witness"], "induction")
        self.assertGreater(weak["loop_heads"][0]["values"]["i"], weak["inputs"]["n"])

    def test_while_measure_is_only_checked_on_entry(self):
        source = """fn f()->usize ensures out==2 = {
 let mut n=0
 while n<1 invariant n<=2 && n!=1 decreases 1-n { n=n+2 }
 n
}"""
        self.check(source)
        self.check(source.replace("while n<1", "while n<=2"), code="out_of_range")
        self.check("fn f()->Unit ensures true = { while true decreases 0 { () } }", code="loop_decrease")
        self.check("fn f()->Unit ensures true = { while false decreases 0 { () } }")
        self.check("fn f()->Unit ensures true = { while true decreases 0 { break } }")

    def test_continue_checks_progress_and_every_invariant(self):
        source = """fn f(n:usize)->usize ensures out==n = {
 let mut i=0
 while i<n invariant i<=n decreases n-i {
  if i==0 {
   i=i+1
   continue
  }
  i=i+1
 }
 i
}"""
        self.check(source)
        self.check(source.replace("i=i+1\n   continue", "continue"), code="loop_decrease")
        self.check(source.replace("i=i+1\n   continue", "i=2\n   continue"), code="invariant_step")
        bad = """fn f(n:usize)->usize ensures out==n = {
 let mut sum=0
 for i in 0..n invariant sum==i { if i==0 { continue }
  sum=sum+1 }
 sum
}"""
        self.check(bad, code="invariant_step")
        self.check(bad.replace("continue", "sum=sum+1\n   continue"))

    def test_break_bypasses_only_the_next_iteration(self):
        source = """fn f(n:usize)->usize ensures out == (if n>5 then 5 else n) = {
 let mut i=0
 while i<n invariant i<=n invariant i<=5 decreases n-i {
  if i==5 { break }
  i=i+1
 }
 i
}"""
        self.check(source)
        self.check(source.replace("if i==5", "if i>=4"), code="postcondition")
        self.check(source.replace("break", "i=0\n   break"), code="postcondition")
        entry = """fn f()->usize ensures out==7 = {
 let mut i=0
 while true invariant i==0 decreases 0 { i=7
  break }
 i
}"""
        self.check(entry)
        self.native(entry + "\nfn main()->usize ensures out==7 = f()", 7)

    def test_early_returns_freeze_outputs_before_later_updates(self):
        scalar = """fn f(n:usize)->usize ensures out==n = {
 if n==0 { return 0 }
 return n
}"""
        self.check(scalar)
        self.check(scalar.replace("return 0", "return 1"), code="postcondition")
        state = """fn f(mut n:u8)->Unit ensures n==0 = {
 if n==3 { n=0
  return () }
 n=0
}"""
        self.check(state)
        self.check(state.replace("n=0\n  return", "n=1\n  return"), code="postcondition")
        self.check("fn f(n:u8)->u8 ensures out==n = { return n\n n+1 }")

    def test_return_inside_a_loop_cannot_hide_a_bad_outcome(self):
        source = """fn f(n:usize)->usize ensures out==n = {
 let mut left=n
 while left>0 invariant left<=n decreases left {
  if left==1 { return n }
  left=left-1
 }
 n
}"""
        self.check(source)
        self.check(source.replace("return n", "return 0"), code="postcondition")
        self.check(source.replace("return n", "return n+1"), code="out_of_range")
        self.check("fn f()->usize ensures out==1 = { while true decreases 0 { return 1 }\n 2 }")
        self.check("fn f()->usize ensures out==1 = { while true decreases 0 { return 2 }\n 1 }",
                   code="postcondition")

    def test_snapshot_empty_and_reversed_ranges(self):
        source = """fn f(lo hi:usize)->usize ensures out==(if lo<hi then hi-lo else 0) = {
 let mut last=hi
 let mut done=0
 for i in lo..last invariant done+lo==i {
  last=0
  done=done+1
 }
 done
}"""
        self.check(source)
        self.native(source + """
fn main()->usize ensures out==0 =
 if f(4,1)==0 && f(5,5)==0 && f(1,61)==60 then 0 else 1""")
        self.check("fn f()->usize ensures out==1 = { let mut x=1\n for i in 4..0 { x=2 }\n x }")
        self.check("fn f()->usize ensures out==1 = { let mut x=1\n for i in 0..4 { x=2 }\n x }",
                   code="postcondition")

    def test_running_a_loop_witness_never_reverses_the_proof(self):
        source = """fn f(n:usize)->usize requires n<100 ensures out==n = {
 let mut x=0
 for i in 0..n { x=x+1 }
 x
}"""
        issue = self.check(source, code="out_of_range")
        self.assertEqual((issue["witness"], issue["execution"]["status"]), ("induction", "satisfied"))
        message = self.query("f", expect=1, as_json=False)
        self.assertIn(b"keeps its promise on this input", message)
        self.assertIn(b"Check the loop invariant", message)
        stopped = self.check(source.replace("x=x+1", "x=x-1"), code="out_of_range")
        self.assertEqual(stopped["execution"]["status"], "stopped")
        large = self.check(source.replace("n<100", "n==1000000"), code="out_of_range")
        self.assertEqual(large["execution"]["status"], "unknown")
        self.assertIn("too long", large["execution"]["detail"])

    def test_a_skipped_loop_says_nothing_about_its_path(self):
        # With n==0 the endpoints are -1, which no counter can equal.
        skipped = """fn f(n:usize)->usize ensures out==42 = {
  if n>0 {
    for i in n-1..n-1 { let x=i }
    return 42
  }
  0
}
fn main()->usize ensures out==42 = f(0)
"""
        in_other_branch = skipped.replace("    return 42\n  }\n  0", "  } else { return 0 }\n  42")
        overflow = """fn f(a b:usize)->usize ensures out==a+b = {
  if a<=usize_max()-b { for i in a+b..9 { let x=i } }
  a+b
}
fn main()->usize ensures out==3 = f(1,2)
"""
        nested = """fn f(n:usize)->usize ensures out<=n = {
  let mut t:usize=0
  for i in 0..n invariant t==0 {
    if i>0 { for j in i-1..i-1 { let x=j } } else { t=1 }
  }
  t
}
fn main()->usize ensures out<=3 = f(3)
"""
        for source, code in ((skipped, "postcondition"), (in_other_branch, "postcondition"),
                             (overflow, "out_of_range"), (nested, "invariant_step")):
            with self.subTest(source=source):
                self.verify(source, code)
                command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry)
                with self.assertRaises(verified.Failure) as caught:
                    verified.build_unit(command, no_z3=True)
                self.assertEqual(caught.exception.fields["code"], code)
        self.verify(skipped.replace("  0\n}", "  42\n}"))

    def test_slice_bounds_in_guards_bodies_and_invariants(self):
        source = """fn f(in xs:[u16])->usize ensures out<=xs.len && (out==xs.len || xs[out]!=0) = {
 for i in 0..xs.len {
  if xs[i]==0 { continue }
  return i
 }
 xs.len
}"""
        self.check(source)
        self.check(source.replace("xs[i]", "xs[i+1]"), code="out_of_bounds")
        self.check(source.replace("return i", "return i+1"), code="postcondition")
        self.check(source.replace("0..xs.len {", "0..xs.len invariant xs[i] >= 0 {"), code="contract_bounds")
        self.check(source.replace("0..xs.len {", "0..xs.len invariant i==xs.len || xs[i]>=0 {"))

    def test_preconditions_apply_from_arbitrary_iteration_states(self):
        body = """fn inc(x:usize)->usize requires x<10 ensures out==x+1 = x+1
fn f(n:usize)->usize requires n<=10 ensures out==n = {
 let mut x=0
 for i in 0..n invariant x==i { x=inc(x) }
 x
}"""
        self.check(body)
        self.check(body.replace("n<=10", "n<=11"), code="precondition")
        self.check(body.replace("invariant x==i", "invariant x<=i"), code="postcondition")

    def test_guarded_branch_and_nested_loop_exits(self):
        source = """fn f(n:usize,skip:Bool)->usize ensures out==(if skip then 0 else n) = {
 let mut total=0
 if !skip {
  for i in 0..n invariant total==i {
   let mut j=0
   while j<2 invariant j<=2 decreases 2-j {
    j=j+1
    if j==1 { continue }
    break
   }
   total=total+1
  }
 }
 total
}"""
        self.check(source)
        self.check(source.replace("j=j+1", "j=j+0"), code="loop_decrease")
        self.check(source.replace("total=total+1", "continue"), code="invariant_step")

    def test_recursive_calls_use_the_entry_rank_and_no_earlier_assumption(self):
        result = self.check(DOWN, "down")
        self.assertTrue(result["functions"][0]["recursive"])
        for before, after, code in [
            ("down(n-1)", "down(n)", "recursive_decrease"),
            ("down(n-1)", "down(n+1)", "out_of_range"),
            ("1+down", "2+down", "out_of_range"),
            ("then 0", "then 1", "postcondition"),
            ("decreases n", "decreases 0", "recursive_decrease"),
            ("decreases n", "decreases n-1", "negative_measure"),
            ("decreases n", "decreases true", "expected_integer"),
            ("decreases n", "decreases out", "unknown_name"),
            ("decreases n", "", "recursive_call"),
            ("decreases n", "decreases n decreases n", "duplicate_measure"),
        ]:
            with self.subTest(after=after):
                self.check(DOWN.replace(before, after), "down", code)
        self.check("fn f(x:usize)->usize ensures out==1 decreases x = f(x)", code="recursive_decrease")
        pre = DOWN.replace("ensures", "requires n>=1 ensures")
        self.check(pre, "down", "precondition")

    def test_a_recursive_contract_never_takes_a_type_from_a_local(self):
        # Each contract binds n, and so does the body, as a u8. Its type must not reach the contract
        # at the recursive call. A local with another name shows what every clause really says.
        option = "type Option[T] = None | Some(T)\n"
        for source, code in ((option+"""fn f(o:Option[u8],k:usize)->usize requires k<100
 ensures match o { Some(n) => out==n<<4, None => out==0 }
 decreases k
= {
 let LOCAL:u8=17
 if k>0 { if f(Some(LOCAL),k-1)!=16 { return 5 } }
 match o { Some(m) => widen(m)<<4, None => 0 }
}
""", "postcondition"), ("""fn f(k:usize)->usize requires k<100
 ensures out==(if all(17,18,|n| n<<4==272) then 1 else 0)
 decreases k
= {
 let LOCAL:u8=17
 if k>0 { return if f(k-1)==0 then 1 else 7 }
 1
}
""", "postcondition"), ("""fn f(x k:usize)->usize requires k<100 && x<100 && all(x,x+1,|n| n<<4<20)
 ensures out==0
 decreases k
= {
 let LOCAL:u8=17
 if k>0 { return f(17,k-1) }
 1/(17-x)
}
""", "precondition"), (option+"""fn f(o:Option[u8])->usize ensures out==0
 decreases match o { Some(n) => n<<4, None => 0 }
= {
 let LOCAL:u8=17
 match o { Some(m) => if m==LOCAL then f(Some(LOCAL)) else 0, None => 0 }
}
""", "recursive_decrease")):
            for name in ("c", "n"):
                with self.subTest(source=source, local=name):
                    self.check(source.replace("LOCAL", name), code=code)

    def test_mutual_recursion_and_early_exit(self):
        _, report = self.verify(PARITY)
        self.assertEqual({r["name"] for r in report["functions"] if r.get("recursive")}, {"even", "odd"})
        self.verify(PARITY.replace("even(n-1)", "even(n)"), "recursive_decrease")
        self.verify(PARITY.replace("return false", "return true"), "postcondition")
        self.verify(PARITY.replace("decreases n", "", 1), "recursive_call")
        self.native(PARITY)

    def test_native_recursion_checks_descent_and_assumes_available_stack(self):
        source = DOWN.replace("down", "deep") + "fn main()->usize ensures out==0 = deep(100000)-100000"
        code, report = self.verify(source)
        self.assertTrue(report["requires_sufficient_stack"])
        self.assertNotIn("frames_per_group", report)
        self.assertNotIn("recursion_limit", report)
        self.assertIn("Assumes enough stack space for recursive calls", verified.describe(report, False))
        self.assertIn(b"slop_stack_enter(", code)
        self.native(source)
        self.verify("pub " + source)
        self.verify(source.replace("deep(n-1)", "deep(n)"), "recursive_decrease")
        self.verify(source.replace("decreases n", ""), "recursive_call")

    def test_wasi_frame_limits_are_for_executable_entries_only(self):
        def source(value):
            return DOWN + f"fn main()->usize ensures out=={value} = down({value})"
        code, report = self.verify(source(127), target="wasm32-wasi")
        self.assertEqual(report["frames_per_group"], 128)
        self.assertNotIn("requires_sufficient_stack", report)
        self.assertIn(b"SLOP_RECURSION_LIMIT >= 128", code)
        issue = self.verify(source(128), "recursion_limit", target="wasm32-wasi")
        self.assertEqual(issue["outcome"]["rank"], 128)
        exposed = "pub " + source(1)
        self.verify(exposed, "recursion_limit", target="wasm32-wasi")
        self.verify(exposed.replace("ensures out == n", "requires n<128 ensures out == n"), target="wasm32-wasi")
        self.check(source(9999), "main")

    def test_nested_groups_share_the_available_wasi_frames(self):
        both = DOWN + """
fn outer(n:usize)->usize ensures out==n decreases n =
 if n==0 then down(0) else 1+outer(n-1)
fn main()->usize ensures out==63 = outer(63)"""
        _, result = self.verify(both, target="wasm32-wasi")
        self.assertEqual(result["frames_per_group"], 64)
        self.verify(both.replace("63", "64"), "recursion_limit", target="wasm32-wasi")
        self.verify(both.replace("63", "100000"))

    def test_a_new_cycle_invalidates_an_unchanged_caller(self):
        cache = self.root / "cache"
        source = """fn f(n:u8)->u8 ensures out==0 decreases n = g(n)
fn g(n:u8)->u8 ensures out==0 decreases n = 0
fn main()->usize ensures out==0 = if f(42)==0 then 0 else 1
"""
        self.verify(source, cache=cache)
        cycle = source.replace("decreases n = 0", "decreases n = if n==0 then 0 else f(n-1)")
        self.verify(cycle, "recursive_decrease", cache=cache)
        self.verify(cycle.replace("g(n)", "if n==0 then 0 else g(n-1)"), cache=cache)
        self.verify(cycle, "recursive_decrease", cache=cache)

    def test_cache_and_focus_use_current_rules_and_current_loop_spans(self):
        cache = self.root / "cache"
        self.verify(BATCHES, cache=cache)
        _, report = self.verify("\n" + BATCHES, cache=cache)
        self.assertIn(report["reuse"]["cache"], ("hit", "bypass"))
        split = next(r for r in report["functions"] if r["name"] == "split")
        self.assertEqual(split["loops"][0]["start"], BATCHES.index("while")+1)
        changed = BATCHES.replace("left == n", "left == n+1")
        self.verify(changed, "invariant_entry", cache=cache)
        self.entry.write_text(BATCHES)
        bad = self.query("split", "--replace", "left-3", "left-2", expect=1)
        self.assertEqual((bad["code"], self.entry.read_text()), ("invariant_step", BATCHES))

    def test_native_answers_against_independent_arithmetic(self):
        # Invoke the very same emitted functions over many more inputs
        # than the two example mains cover. No contract stripping.
        for source, checks in [
            (BATCHES, """
    for (unsigned i = 0; i <= 4096; i++) {
        ty_0_Batches b = sl_0_split(i);
        if (b.f_full != i/3 || b.f_spare != i%3 || sl_0_packed(i) != i*3) return 1;
    }"""),
            (PARITY, """
    for (unsigned i = 0; i <= 255; i++) {
        if (sl_0_even(i) != (i%2 == 0) || sl_0_odd(i) != (i%2 == 1)) return 1;
    }"""),
        ]:
            code, _ = self.verify(source)
            harness = (b"#define main compiled_main\n" + code +
                       b"\n#undef main\nint main(void) {\n" + checks.encode() + b"\nreturn 0;\n}\n")
            exe = self.root / "example"
            subprocess.run(["cc", "-O2", "-std=c11", "-pthread", "-I", focus.ROOT / "bootstrap",
                            "-x", "c", "-", "-lm", "-o", exe], input=harness, check=True, timeout=30)
            subprocess.run([exe], check=True, timeout=10)

    def test_reduced_backend_limit_cannot_invalidate_the_frame_proof(self):
        code, _ = self.verify(PARITY)
        run = subprocess.run(["cc", "-std=c11", "-DSLOP_RECURSION_LIMIT=12", "-pthread",
                              "-I", focus.ROOT / "bootstrap", "-x", "c", "-fsyntax-only", "-"],
                             input=code, capture_output=True, timeout=15)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(b"proof recursion limit mismatch", run.stderr)

    def test_checked_loop_families_against_all_permitted_inputs(self):
        # Compare 384 small loop proofs with an independent byte machine.
        # A nondecreasing measure is a runtime error even at the final step.
        params = list(product(("for", "while", "stuck"), (0, 1, 250, 254), (1, 4, 64, 255),
                              (0, 1, 2, 3), (0, 1)))
        self.assertEqual(len(params), 384)

        def function(idx, form, start, limit, step, error):
            claim = f"{start}+n*{step+error}"
            rule = f"invariant value=={start}+i*{step}"
            head = f"for i in 0..n {rule}"
            advance = ""
            if form != "for":
                measure = "n-i" if form == "while" else "n"
                head = f"let mut i=0\n while i<n invariant i<=n {rule} decreases {measure}"
                advance = "\n i=i+1"
            return f"""fn p{idx}(n:usize)->u8 requires n<={limit} ensures out=={claim} = {{
 let mut value:u8={start}
 {head} {{
  value=value+{step}{advance}
 }}
 value
}}
"""

        def concrete(form, start, n, step, error):
            value = start
            for _ in range(n):
                value += step
                if value > 255 or (form == "stuck" and n > 1):
                    return False
            return value == start + n*(step+error)

        success = set()
        for first in range(0, len(params), 64):
            batch = params[first:first+64]
            self.entry.write_text("".join(function(idx, *case) for idx, case in enumerate(batch)))
            data = verified.native([focus.SLOPC, "--focus", "p0", "--file", self.entry,
                                    "--proof-input", "--json"])
            program = contracts.Program(data)
            self.assertEqual(len(program.functions), len(batch))
            for fn, case in zip(program.functions.values(), batch, strict=True):
                form, start, limit, step, error = case
                table = [concrete(form, start, n, step, error) for n in range(limit+1)]
                expected = all(table)
                try:
                    contracts.Check(program, fn).verify()
                    success.add(form)
                    passed = True
                except contracts.Rejected as exc:
                    self.assertIn(exc.diagnostic["code"], ("postcondition", "out_of_range", "loop_decrease"))
                    passed = False
                self.assertEqual(passed, expected, case)
        self.assertEqual(success, {"while", "for", "stuck"})

    def test_match_jumps_and_early_errors(self):
        program = """type Kind = Quit | Skip | Take
fn f(k:Kind,n:usize)->usize ensures out==(match k { Take=>n, Quit=>0, Skip=>0 }) = {
 let mut total=0
 for i in 0..n invariant total==(match k { Take=>i, Quit=>0, Skip=>0 }) {
  let change=match k { Quit=>{ break }, Skip=>{ continue }, Take=>1 }
  total=total+change
 }
 total
}"""
        self.check(program)
        self.check(program.replace("Take=>1", "Take=>0"), code="invariant_step")
        self.native(program + """
fn main()->usize ensures out==0 =
 if f(Take,7)==7 && f(Skip,7)==0 && f(Quit,7)==0 then 0 else 1""")
        prop = """fn check(x:u8)->Result[u8,u8]
 ensures match out { Ok(y)=>x<3 && y==x, Err(e)=>x>=3 && e==x }
= if x<3 then Ok(x) else Err(x)
fn f(x:u8)->Result[u8,u8]
 ensures match out { Ok(y)=>x<3 && y==x, Err(e)=>x>=3 && e==x }
= {
 for i in 0..1 {
  let y=check(x)?
  return Ok(y)
 }
 Err(x)
}"""
        # The invariant rules out a hypothetical second iteration.
        self.check(prop.replace("0..1 {", "0..1 invariant i==0 {"))
        prop = prop.replace("for i in 0..1", "while true decreases 0")
        self.check(prop)
        self.check(prop.replace("return Ok(y)", "return Ok(0)"), code="postcondition")

    def test_entry_values_in_invariants_and_recursive_writes(self):
        program = """fn f(mut n:usize)->Unit ensures n==0 = {
 let mut done=0
 while n>0 invariant n+done==old(n) decreases n {
  n=n-1
  done=done+1
 }
}"""
        self.check(program)
        self.check(program.replace("done=done+1", "done=done+0"), code="invariant_step")
        self.check(program.replace("old(n)", "old(done)"), code="unknown_name")
        recursion = """fn f(mut n:usize)->Unit ensures n==0 decreases n = {
 if n>0 { n=n-1
  f(mut n) }
}"""
        self.check(recursion)
        self.check(recursion.replace("n=n-1", "n=n"), code="recursive_decrease")
        self.native(recursion + """
fn main()->usize ensures out==0 = {
 let mut n=32
 f(mut n)
 n
}""")

    def test_entry_and_step_are_well_defined_before_assuming_a_rule(self):
        code = """fn f(in xs:[u32])->usize requires xs.len>0 ensures out==xs.len = {
 let mut i=0
 while i<xs.len invariant i<=xs.len invariant xs[i] >= 0 decreases xs.len-i {
  i=i+1
 }
 i
}"""
        self.check(code, code="contract_bounds")
        self.check(code.replace("invariant xs[i]", "invariant i==xs.len || xs[i]"))
        self.check(code.replace("invariant xs[i]", "invariant xs[i+1]"), code="contract_bounds")

    def test_a_proof_clause_cannot_inject_an_effect(self):
        code = 'fn main()->Unit !{} = { while false invariant print_line("BAD") decreases 0 { () } }'
        self.verify(code, "unsupported_proof")
        run = subprocess.run([focus.LAUNCHER, "run", "--no-verify", self.entry], capture_output=True,
                             timeout=20, env=dict(os.environ, SLOPC=str(focus.SLOPC)))
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))
        self.verify(code.replace("{ () }", '{ print_line("real") }'), "missing_effect")

    def test_unreachable_induction_bodies_cannot_enable_unsupported_code(self):
        # Refuse a stateful header even in dead code. In particular an
        # expression in the header cannot sneak in a write to the frame.
        source = """type T = Start | Stop
fn f(t:T)->usize ensures out==0 = {
 let mut i=0
 if false {
  while match t { Start=>{ i=1
          true }, Stop=>false } decreases i { i=i-1 }
 }
 i
}"""
        self.check(source, code="unsupported_proof")
        self.check("fn g(n:usize)->usize ensures out==n = n\n"
                   "fn f(n:usize)->usize ensures out==n = { while false decreases g(n) { () }\n n }",
                   code="unsupported_proof")

    def test_every_small_directed_graph_has_the_right_induction_groups(self):
        # Check the order and SCCs against exhaustive transitive closure.
        names = "abc"
        pairs = list(product(names, repeat=2))
        for flags in range(1 << len(pairs)):
            calls = {name: [] for name in names}
            for i, (caller, callee) in enumerate(pairs):
                if flags & (1 << i):
                    calls[caller].append(callee)
            order, groups, layers = induction.proof_order(calls)
            closure = {node: set(edges) for node, edges in calls.items()}
            for via, src in product(names, repeat=2):
                if via in closure[src]:
                    closure[src].update(closure[via])
            self.assertEqual(set(order), set(names))
            self.assertEqual(bool(groups), bool(layers))
            for node in names:
                group = {other for other in closure[node] if node in closure[other]}
                self.assertEqual(set(groups.get(node, [])), group)
                for other in closure[node]-group:
                    self.assertLess(order.index(other), order.index(node))
        long = {str(i): [str((i+1) % 2000)] for i in range(2000)}
        order, groups, layers = induction.proof_order(long)
        self.assertEqual((len(order), len(groups), layers), (2000, 2000, 1))


if __name__ == "__main__":
    unittest.main()
