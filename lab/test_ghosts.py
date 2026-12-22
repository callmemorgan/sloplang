"""Immutable proof snapshots, scope and erasure at the normal build gate."""

import json
import os
import subprocess
import sys
import unittest

from lab import test_focus_proof as focus, test_induction as induction, test_verified as builds


BALANCE = (builds.EXAMPLES/"balance.slop").read_text()


class GhostTests(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check
    verify = induction.InductionTests.verify

    def run_program(self, *flags, status=0):
        result = subprocess.run([builds.SLOP, "run", self.entry, *flags],
                                env=dict(os.environ, SLOPC=str(builds.COMPILER), PYTHON=sys.executable),
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def test_two_transfers_capture_mathematical_totals_and_intermediate_values(self):
        (self.root/"accounts.slop").write_bytes((builds.EXAMPLES/"accounts.slop").read_bytes())
        code, report = self.verify(BALANCE)
        plain = "\n".join(line for line in BALANCE.splitlines() if not line.strip().startswith(("ghost", "prove")))
        emitted, baseline = self.verify(plain)
        self.assertEqual(report["obligations"], baseline["obligations"]+2)
        self.assertEqual(report["calls"], baseline["calls"])
        self.assertEqual(code, emitted)
        self.verify(BALANCE)
        self.assertIn(b"2 ghost bindings", self.query("pay_twice", as_json=False))
        self.assertEqual(self.run_program().stdout, b"")
        failed = self.query("pay_twice", "--replace", "remaining-src == second",
                            "remaining-src == first", expect=1)
        self.assertEqual((failed["code"], failed["replay"]["status"]), ("assertion", "reproduced"))
        arg = failed["inputs"]
        self.assertEqual(failed["outcome"]["remaining"], arg["src"]-arg["first"])
        self.assertEqual(failed["outcome"]["src"], arg["src"]-arg["first"]-arg["second"])
        self.assertNotEqual(arg["first"], arg["second"])
        total = self.query("pay_twice", "--replace", "src+dst == total", "total <= u32.max", expect=1)
        self.assertGreaterEqual(total["outcome"]["total"], 1<<32)
        self.assertEqual(self.entry.read_text(), BALANCE)

    def test_a_saved_fact_is_not_an_assumption(self):
        source = """fn f(x:u8)->u8 ensures out==x = {
 ghost small=x<255
 ghost more=x+1
 prove more==x+1
 x
}"""
        self.check(source)
        issue = self.check(source.replace("more==x+1", "small"), code="assertion")
        self.assertEqual((issue["inputs"], issue["outcome"]), ({"x": 255}, {"small": False}))
        self.check(source.replace(" x\n}", " x+1\n}"), code="out_of_range")
        self.check(source.replace("ghost small=x<255", "ghost wrong=false").replace("out==x", "out==1"),
                   code="postcondition")

    def test_initializers_must_be_total_even_when_unused(self):
        source = "fn f(s:Bytes,n:usize)->usize ensures out==n = { ghost saved=EXPR\n n }"
        for expr, code in (("s[n]", "contract_bounds"), ("n/n", "zero_divisor"),
                           ("old(out)", "unknown_name"), ("saved", "unknown_name"),
                           ("byte(n)", "contract_range"), ("print_num(4)", "unsupported_proof"),
                           ("f(s,n)", "unsupported_proof")):
            with self.subTest(expr=expr):
                self.check(source.replace("EXPR", expr), code=code)
        self.check(source.replace("ghost saved=EXPR", "if n>=s.len { return n }\n ghost saved=s[n]"))
        self.check(source.replace("EXPR", "n==0 || n/n==1"))
        self.check(source.replace("EXPR", "if n<s.len then s[n] else 0"))

    def test_runtime_values_and_shadowing(self):
        source = "fn f(n:usize)->usize ensures out==n = { ghost a=n\n STMT\n n }"
        for item, code in (("ghost a=2", "ghost_shadow"), ("ghost n=3", "ghost_shadow"),
                           ("let a=n", "ghost_shadow"), ("for a in 0..1 { () }", "ghost_shadow"),
                           ("if n>0 { ghost a=n }", "ghost_shadow"), ("prove old(a)==n", "unknown_name"),
                           ("a=n", "compile"), ("let value=a", "compile")):
            with self.subTest(item=item):
                self.check(source.replace("STMT", item), code=code)
        self.check(source.replace("STMT", "if n==0 { ghost z=a }\n prove z==a"), code="unknown_name")
        self.check(source.replace("STMT", "if n==0 { ghost z=a }\n ghost z=n\n prove z==a"))
        self.check(source.replace("STMT", "if n==0 { return n }\n ghost past=a-1\n prove past>=0"))

    def test_entry_snapshot_is_distinct_from_a_later_snapshot(self):
        source = """type Pair = {left:u8,right:u8}
fn bump(mut n:u8)->Unit requires n<255 ensures n==old(n)+1 = { n=n+1 }
fn f(mut p:Pair)->Unit requires p.left<254 ensures p.left==old(p.left)+2 = {
 bump(mut p.left)
 ghost step=p
 bump(mut p.left)
 prove step.left==old(p.left)+1 && p.left==step.left+1
}"""
        self.check(source)
        self.check(source.replace("p.left==step.left+1", "p.left==step.left"), code="assertion")

    def test_iteration_scope_and_preservation(self):
        source = """fn f(mut n:usize)->Unit ensures n==0 = {
 ghost initial=n
 let mut done=0
 while n>0 invariant n+done==initial decreases n {
  ghost before=n
  n=n-1
  done=done+1
  prove n+1==before
  if n==1 { continue }
  prove initial==n+done
 }
 prove done==initial
}"""
        self.check(source)
        self.check(source.replace("n+1==before", "n==before"), code="assertion")
        self.check(source.replace("done==initial\n}", "done==before\n}"), code="unknown_name")
        self.check(source.replace("n+done==initial", "n+done==before"), code="unknown_name")
        self.check(source.replace("done=done+1", "done=done+0"), code="assertion")

    def test_vector_snapshot_outlives_the_move_and_a_write(self):
        src = """fn main()->Unit = {
 let mut xs=Vec[u16]()
 xs.push(9)
 ghost first=xs
 let mut ys=move(xs)
 ys.set(0,4)
 prove first.len==1 && first[0]==9 && ys[0]==4
}"""
        code, report = self.verify(src)
        self.assertEqual(report["storage"]["lexical_checks"], {"moves": 1, "named_views": 0})
        self.assertNotIn(b"first", code)
        self.run_program()
        self.verify(src.replace("first[0]==9", "first[0]==4"), "assertion")
        self.verify(src.replace("ys.set(0,4)", "ghost gone=xs\n ys.set(0,4)"), "use_after_move")
        self.verify(src.replace("ghost first=xs", "ghost first=move(xs)"), "unsupported_proof")

    def test_output_prefix_and_snapshot_of_binary_input(self):
        src = """fn main(in s:[u8])->Unit !{io,alloc} ensures stdout==concat(s,"!") = {
 ghost bytes=s
 print_bytes(s)
 ghost prefix=stdout
 print_bytes("!")
 prove prefix==bytes && stdout==concat(prefix,"!")
}"""
        self.verify(src)
        self.verify(src.replace("prefix==bytes", "prefix==stdout"), "assertion")
        self.verify(src.replace("ghost bytes=s", "ghost stdout=s"), "stream_shadow")

    def test_reuse_reports_the_current_name_and_span(self):
        src = "fn main()->Unit = { ghost x=8\n prove x==8 }"
        cache = self.root/"cache"
        self.verify(src, cache=cache)
        shifted = "// α\n"+src
        _, result = self.verify(shifted, cache=cache)
        self.assertIn(result["reuse"]["cache"], ("hit", "bypass"))
        binding, = result["functions"][0]["ghosts"]
        self.assertEqual(binding["name"], "x")
        self.assertEqual(shifted.encode()[binding["start"]:binding["end"]], b"ghost x=8")
        self.verify(src.replace("x=8", "x=9"), "assertion", cache=cache)
        self.verify(src.replace("ghost x", "ghost other"), "unknown_name", cache=cache)

    def test_no_effect_or_runtime_slot_on_opt_out(self):
        src = 'fn main()->Unit !{} = { ghost x=print_line("BAD") }'
        self.verify(src, "unsupported_proof")
        result = self.run_program("--no-verify")
        self.assertEqual((result.stdout, result.stderr), (b"", b""))
        self.entry.write_text("fn main()->usize = { ghost n=42\n n }")
        self.assertIn(b"unknown local", self.run_program("--no-verify", status=1).stderr)
        self.entry.write_text("fn main()->Unit = { ghost n=42 }")
        raw = subprocess.run([builds.COMPILER, "--file", self.entry], capture_output=True, timeout=5)
        self.assertNotEqual(raw.returncode, 0)
        self.assertIn(b"ghost needs verification", raw.stderr)

    def test_a_caller_cannot_capture_a_callee_parameter(self):
        source = """fn step(x:u8)->u8 requires x<255 ensures out==x+1 = x+1
fn f(y:u8)->u8 requires y<255 ensures out==y+1 = {
 ghost x=0
 let r=step(y)
 prove r==y+1 && x==0
 r
}"""
        self.check(source)
        self.check(source.replace("requires y<255 ", ""), code="precondition")
        self.check(source.replace("r==y+1", "r==x+1"), code="assertion")
        self.check(source.replace("out==y+1", "out==x+1"), code="unknown_name")

    def test_each_instance_has_its_own_type_limits(self):
        source = """fn keep[T:Copy](x:T)->T ensures out==x = {
 ghost limit=T.max
 ghost extra=limit+1
 prove x<extra
 x
}
fn small(x:u8)->u8 ensures out==x = keep(x)
fn large(x:u64)->u64 ensures out==x = keep(x)
fn main()->Unit = ()
"""
        _, result = self.verify(source)
        self.assertEqual({r["name"] for r in result["functions"] if r.get("ghosts")},
                         {"keep[u8]", "keep[u64]"})
        issue = self.verify(source.replace("prove x<extra", "prove extra<=u64.max"), "assertion")
        self.assertEqual(issue["function"], "keep[u64]")
        self.assertEqual(issue["outcome"]["extra"], 1<<64)

    def test_match_payloads_and_local_bindings_have_separate_scopes(self):
        source = """type Reply = Skip | Answer(u8)
fn f(v:Reply)->u8 ensures out==(match v { Skip=>0, Answer(z)=>z }) = {
 ghost empty=v==Skip
 let n=match v {
  Skip=>{ prove empty
          0 },
  Answer(y)=>{ ghost a=y
               prove !empty && a==y
               y }
 }
 prove n<=255
 n
}"""
        self.check(source)
        self.check(source.replace("prove n<=255", "prove a==n"), code="unknown_name")
        self.check(source.replace("ghost empty=", "ghost y=0\n ghost empty="), code="union_pattern")
        self.check(source.replace("ghost a=y", "ghost y=0"), code="ghost_shadow")
