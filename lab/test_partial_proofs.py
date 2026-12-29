"""A build that proves what it can must keep every check that code without a proof could still need."""

from collections import defaultdict
import ctypes
import json
from pathlib import Path
import random
import re
import shutil
import signal
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lab import certificates, contract_coverage, module_proofs, partial_proofs as partial, prove_vector
from lab import test_module_proofs as module_tests
from lab import test_policy as policy, test_verified as builds, verified
from lab.test_versions import one_version


# Printing has an effect, so nothing here can prove main.
SHOW = "fn main()->Unit = print_num({})\n"


class PartialProofs(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script
    unchecked = module_tests.DroppedChecks.unchecked

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.source = self.work / "app.slop"

    def prepare(self, text=None, *, std=builds.ROOT / "std", **options):
        if text is not None:
            self.source.write_text(text)
        return partial.prepare(str(builds.COMPILER), self.source, None, std, **options)

    def prove(self, text, **options):
        """Return a row for each function in the entry file. Also check which ones really lost their checks."""
        code, report = self.prepare(text, **options)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        names = [re.fullmatch(r"(slop_proved_)?(?:0_)?([A-Za-z]\w*)", name) for name in self.unchecked(code.decode())[0]]
        dropped, second = ({name[2] for name in names if name and bool(name[1]) == version} for version in (False, True))
        found = {state: {name for name, row in rows.items() if row.get("arithmetic", {}).get("overflow_checks") == state}
                 for state in ("removed", "tested", "kept")}
        self.assertEqual(dropped, found["removed"])
        # A function that keeps its checks can have a second version for callers with a proof.
        self.assertTrue(found["tested"] <= second <= found["tested"] | found["kept"])
        return rows

    def states(self, text, **options):
        """Summarize each function except main. Were its checks removed or kept, or why does it have no proof?"""
        rows = self.prove(text, **options)
        self.assertEqual(rows.pop("main")["verification"], "disabled")
        result = {}
        for name, row in rows.items():
            checks = row.get("arithmetic", {}).get("overflow_checks", "proved")
            result[name] = row["reason"]["code"] if "reason" in row and checks != "tested" else checks
        return result

    def test_a_function_with_a_writable_slice_keeps_its_checks(self):
        # Writable slices are modeled as fixed-length views. A proved or
        # safety-checked fill can drop the in-range set; a requires clause
        # still keeps the existing caller-proof rules.
        rows = self.prove("""fn size(mut xs:[u8],k:usize)->usize requires k<=9 ensures out==k*9 = k*9
fn fill(mut xs:[u8],x:u8)->Unit ensures all(0,xs.len,|i| xs[i]==x)
= { for i in 0..xs.len invariant all(0,i,|j| xs[j]==x) { xs.set(i,x) } }
fn main()->Unit = {
 let mut v=Vec[u8]()
 v.push(3)
 fill(mut v,4)
 print_num(size(mut v,7))
}
""")
        self.assertNotEqual(rows["fill"]["verification"], "disabled")
        self.assertEqual(rows["size"]["reason"]["code"], "unproved_call")
        self.assertEqual(self.compare("""fn fill(mut xs:[u8],x:u8)->Unit = {
  for i in 0..xs.len { xs.set(i,x) }
}
fn main()->Unit = {
  let mut v=Vec[u8]()
  v.push(3)
  fill(mut v,4)
  print_num(usize(v[0]))
}
"""), (0, b"4\n", b""))

    def report(self, text):
        self.source.write_text(text)
        return self.call("check", "--partial", self.source).stdout.decode().replace(f"{self.source}:", "")

    def stops(self, message):
        """Build the last program and run it. A check has to stop it."""
        self.call("build", "--partial", self.source, "-o", self.output)
        ran = subprocess.run([self.output], capture_output=True, timeout=5)
        self.assertEqual((ran.returncode, ran.stderr), (2, b"Slop runtime error: %s\n" % message))

    def test_a_program_with_files_and_output(self):
        # std.io can't be proved. Neither can `twice`, which overflows.
        text = """use std.io.{read}
pub fn middle(lo hi:usize)->usize requires lo<=hi ensures lo<=out && out<=hi = lo+(hi-lo)/2
fn half(n:usize)->usize ensures out*2<=n = middle(0,n/2)
fn count(src:Bytes)->usize ensures out<=src.len = {
  let mut n=0
  for i in 0..src.len invariant n<=i { if src[i]==10 { n=n+1 } }
  n
}
fn twice(n:usize)->usize ensures out==n+n = n+n
fn main()->Unit = match read(arg(0)) {
  Ok(data) => print_num(count(data)+twice(half(7))),
  Err(error) => print_num(error.code)
}
"""
        rows = self.prove(text)
        self.assertEqual({name: row["verification"] for name, row in rows.items()},
                         dict(middle="source", half="source", count="source", twice="disabled", main="disabled"))
        self.assertEqual([rows[name]["guarantee"] for name in ("middle", "half", "count")], ["contract"] * 3)
        failure = rows["twice"]["reason"]
        self.assertEqual((failure["code"], failure["line"]), ("out_of_range", 9))
        self.assertEqual(rows["main"]["reason"]["code"], "unsupported_effect")
        self.assertEqual(rows["middle"]["arithmetic"], {"sites": 2, "overflow_checks": "removed"})
        self.assertEqual(rows["twice"]["arithmetic"], {"sites": 1, "overflow_checks": "kept"})
        self.assertNotIn("arithmetic", rows["count"])  # The counter of a loop never has a check.

        # Everything else in the C stays the same.
        original = module_proofs.application(str(builds.COMPILER), self.source, None, builds.ROOT/"std")["candidate_c"]
        code, report = self.prepare()
        self.assertNotIn(original, code.decode())
        self.assertTrue(module_tests.CHANGE.sub("", one_version(code).decode()).startswith(original + "\n_Static_assert("))
        self.assertEqual(report["arithmetic"], {"sites": 2, "overflow_checks": "removed", "total": 4})
        kept, report = self.prepare(keep=True)
        self.assertTrue(kept.decode().startswith(original + "\n_Static_assert("))
        self.assertEqual(report["arithmetic"], {"sites": 4, "overflow_checks": "kept", "total": 4})

        lines = self.work / "lines.txt"
        lines.write_text("a\nb\n")
        built = self.call("build", "--partial", self.source, "--std-root", builds.ROOT/"std", "-o", self.output)
        self.assertEqual(subprocess.run([self.output, lines], capture_output=True, timeout=5).stdout, b"4\n")
        text = built.stdout.decode()
        first, files, *rest = text.splitlines()
        self.assertEqual(first, f"Partial verification (--partial) · 3 of {len(report['functions'])} functions proved · "
                                "2 of 4 overflow checks removed")
        self.assertEqual(files, f"{self.source} · middle, half, count")
        self.assertEqual(rest[:2], ["No proof for 1 function that needs one",
                                    f"{self.source}:9:45 twice — operation can leave the usize range"])
        self.assertEqual(rest[-1], "1 more function has no proof. Use --json to see why")
        self.assertEqual(self.call("check", "--partial", self.source, "--std-root", builds.ROOT/"std").stdout.decode(), text)

    def test_an_edit_that_breaks_a_proof_brings_the_check_back(self):
        good = "fn next(n:u8)->u8 ensures out>=n = if n<255 then n+1 else n\n" + SHOW.format("widen(next(255))")
        self.source.write_text(good)
        self.assertIn(b"1 of 2 functions proved", self.call("build", "--partial", self.source, "-o", self.output).stdout)
        self.assertEqual(subprocess.run([self.output], capture_output=True, timeout=5).stdout, b"255\n")
        self.source.write_text(good.replace("n<255", "n<=255"))
        built = self.call("build", "--partial", self.source, "-o", self.output).stdout.decode()
        self.assertIn("0 of 2 functions proved · 0 of 1 overflow check removed", built)
        self.assertIn("next(n=255)", built)
        ran = subprocess.run([self.output], capture_output=True, timeout=5)
        self.assertEqual((ran.returncode, ran.stdout), (2, b""))
        self.assertIn(b"addition overflow", ran.stderr)
        # The program still has to compile.
        self.source.write_text(good.replace("n+1", "n+true"))
        failed = self.call("build", "--partial", self.source, "-o", self.output, "--json", status=1)
        self.assertEqual(json.loads(failed.stderr)["category"], "compile")

    def test_a_caller_without_a_proof_may_break_a_promise(self):
        step = "fn step(n:u8)->u8 requires n<200 ensures out==n+1 = n+1\n"
        safe = "fn safe(n:u8)->u8 ensures out<=200 = if n<200 then step(n) else 0\n"
        self.assertEqual(self.states(step + safe + SHOW.format("widen(safe(9))")),
                         dict(step="removed", safe="proved"))
        # Even one other caller is enough to keep the check.
        text = step + safe + SHOW.format("widen(safe(9))+widen(step(255))")
        self.assertEqual(self.states(text), dict(step="unproved_call", safe="proved"))
        built = self.call("build", "--partial", self.source, "-o", self.output).stdout
        self.assertIn(b"2 of 3 functions proved \xc2\xb7 0 of 2 overflow checks removed\n", built)
        self.assertIn(b"step keeps 1 overflow check because main calls it without a proof of its requires clause. "
                      b"Calls with a proof skip the check\n", built)
        # That other caller goes to a second version without the check.
        self.assertIn(b"#define sl_0_step(...) slop_proved_0_step(__VA_ARGS__)\n", self.prepare(text)[0])
        self.assertNotIn(b"slop_proved_", self.prepare(step + SHOW.format("widen(step(255))"))[0])
        self.assertIn(b"addition overflow", subprocess.run([self.output], capture_output=True, timeout=5).stderr)
        # A caller with a proof of its own may be the one whose condition nobody checks.
        text = (step + "fn both(n:u8)->u8 requires n<100 ensures out==n+2 = step(step(n))\n"
                "fn fine(n:u8)->u8 ensures out<=200 = if n<200 then n+1 else 0\n"
                + SHOW.format("widen(both(255))+widen(fine(1))"))
        self.assertEqual(self.states(text), dict(step="unproved_call", both="unproved_call", fine="removed"))
        # Blame main. `both` keeps the clause of `step` as long as its own clause holds.
        self.assertIn("""
step keeps 1 overflow check because both calls it and can start with input that breaks its own requires clause
The proof of both may not cover every call because main calls it without a proof of its requires clause
""", self.report(text))
        # This caller has no contract and no arithmetic, but it still has a condition to prove.
        self.assertEqual(self.states(step + "fn plain(n:u8)->u8 = step(n/2)\n" + SHOW.format("widen(plain(9))")),
                         dict(step="removed", plain="proved"))
        self.assertIn(b"Safety only for plain\n", self.call("check", "--partial", self.source).stdout)
        text = step + "fn plain(n:u8)->u8 = step(n)\n" + SHOW.format("widen(plain(9))")
        self.assertEqual(self.states(text), dict(step="unproved_call", plain="precondition"))
        self.assertIn("No proof for 1 function that needs one\n2:22 plain — call may violate step's precondition\n",
                      self.report(text))

    def compare(self, text):
        """Run a program with and without its checks. Nobody may see a difference."""
        self.source.write_text(text)
        results = []
        for options in ((), ("--keep-checks",)):
            self.call("build", "--partial", *options, self.source, "-o", self.output)
            ran = subprocess.run([self.output], capture_output=True, timeout=5)
            results.append((ran.returncode, ran.stdout, ran.stderr))
        self.assertEqual(*results)
        return results[0]

    def calls(self, *calls):
        return "fn main()->Unit = {\n" + "".join(f"  print_num(widen({call}))\n" for call in calls) + "}\n"

    def test_a_loop_tests_its_promise_first(self):
        total = """fn total(in a b:[u8])->usize requires a.len==b.len ensures out<=a.len = {
  let mut n=0
  for i in 0..a.len invariant n<=i { n=if a[i]!=b[i] then n+1 else n }
  n
}
"""
        twice = "fn twice(in a:[u8])->usize ensures out<=a.len = total(a,a)\n"
        text = total + twice + SHOW.format('total("abc","axc")+twice("abc")+total("ab","axcd")')
        self.assertEqual(self.states(text), dict(total="tested", twice="proved"))
        code, report = self.prepare()
        self.assertEqual(report["arithmetic"], {"sites": 0, "overflow_checks": "removed", "tested": 1, "total": 3})
        code = one_version(code)
        test = b"((uint64_t)v_a.len==(uint64_t)v_b.len)"
        # Without the hint, GCC may take the second version for unlikely and leave out SIMD.
        self.assertEqual(code.count(b"if (__builtin_expect((" + test + b"), 1)) return slop_proved_0_total(v_a, v_b);\n"), 1)
        # The second version has the same body and tests the promise again. The proved caller goes straight there.
        self.assertEqual(code.count(b"require((" + test + b'), "requires clause");\n'), 1)
        self.assertEqual(code.count(b"#define sl_0_total(...) slop_proved_0_total(__VA_ARGS__)\n"), 1)
        self.assertEqual(self.compare(text), (0, b"2\n", b""))
        # A shorter second input stops at the same place as before.
        status, out, error = self.compare(total + SHOW.format('total("abc","ab")'))
        self.assertEqual((status, out), (2, b""))
        self.assertIn(b"index out of range", error)
        shown = self.call("check", "--partial", self.source).stdout
        self.assertIn(b"1 of 2 functions proved \xc2\xb7 0 of 1 overflow check removed, 1 skipped after a test\n", shown)
        self.assertIn(b"total runs 1 overflow check only if a call breaks a requires clause\n", shown)
        kept, report = self.prepare(keep=True)
        self.assertNotIn(b"slop_proved_", kept)
        self.assertEqual(report["arithmetic"], {"sites": 1, "overflow_checks": "kept", "total": 1})
        self.assertNotIn("total keeps", partial.describe(report))

    def test_a_promise_about_a_parameter_called_out(self):
        text = """fn total(in out:[u8],b:usize)->usize requires out.len<=b && b<99 ensures b<99 = {
  let mut n=b
  for i in 0..out.len invariant n==b+i { n=n+1 }
  n
}
""" + SHOW.format('total("abc",9)')
        self.assertEqual(self.states(text), dict(total="tested"))
        self.assertIn(b"(uint64_t)v_out.len<=(uint64_t)v_b", self.prepare()[0])
        self.assertEqual(self.compare(text), (0, b"12\n", b""))

    def test_a_loop_without_overflow_checks_also_tests_its_promise(self):
        # The clause lets the C compiler drop an index check from the loop, even if the loop reads
        # a field through a local or calls a small function that reads the slices.
        loop = """  let mut n=0
  for i in 0..a.len invariant n<=i { if a[i]!=b[i] { n=n+1 } }
  n
}
"""
        slices = "fn total(in a b:[u8])->usize requires a.len==b.len ensures out<=a.len = {\n" + loop
        fields = """type Pair = {left:Bytes,right:Bytes}
fn total(p:Pair)->usize requires p.left.len==p.right.len ensures out<=p.left.len = {
  let a=p.left
  let b=p.right
""" + loop
        calls = "fn same(in a b:[u8],i:usize)->Bool requires i<a.len && i<b.len = a[i]==b[i]\n" + slices.replace(
            "a[i]!=b[i]", "!same(a,b,i)")
        for text, call in ((slices, 'total("abc","axc")'), (fields, 'total(Pair("abc","axc"))'), (calls, 'total("abc","axc")')):
            with self.subTest(text=text):
                text += SHOW.format(call)
                self.assertEqual(self.states(text)["total"], "unproved_call")
                code, report = self.prepare()
                self.assertEqual(report["arithmetic"], {"sites": 0, "overflow_checks": "removed", "total": 0})
                self.assertEqual(re.findall(rb"slop_proved_0_\w+(?=\(v_)", one_version(code)), [b"slop_proved_0_total"])
                self.assertEqual({row["name"] for row in report["functions"] if "index_checks" in row}, {"total"})
                self.assertIn("\ntotal can skip index checks unless a call breaks a requires clause", partial.describe(report))
                self.assertEqual(self.compare(text), (0, b"1\n", b""))
                status, out, error = self.compare(text.replace('"axc"', '"ax"'))
                self.assertEqual((status, out), (2, b""))
                self.assertIn(b"index out of range", error)
                kept = self.prepare(keep=True)[1]
                self.assertFalse([row for row in kept["functions"] if "index_checks" in row])
                self.assertIn("\nThe proof of total may not cover every call because main calls it", partial.describe(kept))

    def test_a_promise_that_saves_nothing_is_not_tested(self):
        # The first one has a single index, the second one a loop without an index.
        text = """fn pick(in a:[u8],i:usize)->u8 requires i<a.len = a[i]
fn count(in a:[u8],i:usize)->usize requires i<a.len ensures out==i = {
  let mut n=0
  for j in 0..i invariant n==j { n=n+1 }
  n
}
"""
        text += SHOW.format('usize(pick("abc",1))+count("abc",0)')
        self.assertEqual(self.states(text), dict(pick="unproved_call", count="unproved_call"))
        code, report = self.prepare()
        self.assertNotIn(b"slop_proved_", code)
        self.assertIn("\nThe proof of count may not cover every call because main calls it", partial.describe(report))
        self.assertEqual(self.compare(text), (0, b"98\n", b""))

    def test_a_simple_counter_needs_no_proof(self):
        # The compiler never checks n+1 or i+1 here, so a proof has nothing to gain.
        self.assertEqual(self.states("""fn count(in s:[u8],c:u8)->usize = {
  let mut n=0
  for i in 0..s.len { if s[i]==c { n=n+1 } }
  n
}
fn last(in s:[u8],c:u8)->usize = {
  let mut n=0
  for i in 0..s.len { if s[i]==c { n=i+1 } }
  n
}
fn twice(in s:[u8],c:u8)->usize = {
  let mut n=0
  for i in 0..s.len { if s[i]==c { n=n+2 } }
  n
}
""" + SHOW.format('count("abcb",98)+last("abcb",98)+twice("abcb",98)')),
                         dict(count="nothing_to_prove", last="nothing_to_prove", twice="out_of_range"))

    def test_a_broken_promise_still_overflows(self):
        grow = """fn grow(n by:u8)->u8 requires n<=100 && by<=100 ensures out==n+by = {
  let mut m=n
  for i in 0..usize(by) invariant m==n+i { m=m+1 }
  m
}
"""
        text = grow + self.calls("grow(100,100)", "grow(100,99)", "grow(101,100)", "grow(200,100)", "grow(1,1)")
        self.assertEqual(self.states(text), dict(grow="tested"))
        status, out, error = self.compare(text)
        self.assertEqual((status, out), (2, b"200\n199\n201\n"))
        self.assertIn(b"addition overflow", error)
        # A stored function has no caller with a proof, but it can test too.
        text = "type Grow = static fn(u8,u8)->u8 !{}\n" + grow + """fn main()->Unit = {
  let f:Grow=grow
  print_num(widen(f(100,100)))
  print_num(widen(f(250,9)))
}
"""
        self.assertEqual(self.states(text), dict(grow="tested"))
        self.assertEqual(self.compare(text)[:2], (2, b"200\n"))

    def test_calls_between_loops_that_test(self):
        # Without its promise, outer runs its own checks. Then inner tests its own promise again.
        text = """fn inner(n:u8)->u8 requires n<=100 ensures out==n+n = {
  let mut m=n
  for i in 0..usize(n) invariant m==n+i { m=m+1 }
  m
}
fn outer(n:u8)->u8 requires n<=9 ensures out==10*n = {
  let mut m:u8=0
  for i in 0..5 invariant m==2*n*i { m=m+inner(n) }
  m
}
"""
        text += self.calls("outer(9)", "outer(20)", "outer(30)", "outer(9)")
        self.assertEqual(self.states(text), dict(inner="tested", outer="tested"))
        self.assertEqual(self.compare(text)[:2], (2, b"90\n200\n"))
        # climb has no check of its own, but its loop can skip the one in next.
        text = """fn next(n:u8)->u8 requires n<200 ensures out==n+1 = n+1
fn climb(times:usize)->u8 requires times<=200 ensures out==times = {
  let mut n:u8=0
  for i in 0..times invariant n==i { n=next(n) }
  n
}
"""
        text += self.calls("climb(200)", "climb(255)", "climb(256)", "climb(1)")
        # The check in next can only run after a call breaks the promise of climb.
        self.assertEqual(self.states(text), dict(next="tested", climb="unproved_call"))
        code = one_version(self.prepare()[0])
        self.assertEqual(code.count(b"return slop_proved_0_climb(v_times);\n"), 1)
        self.assertEqual(code.count(b"#define sl_0_next(...) slop_proved_0_next(__VA_ARGS__)\n"), 1)
        self.assertEqual(self.compare(text)[:2], (2, b"200\n255\n"))

    def test_every_clause_counts(self):
        text = """fn grow(n by:u8)->u8 requires n<=100 requires by<=100 ensures out==n+by = {
  let mut m=n
  for i in 0..usize(by) invariant m==n+i { m=m+1 }
  m
}
""" + self.calls("grow(100,100)", "grow(100,155)", "grow(100,156)")
        self.assertEqual(self.states(text), dict(grow="tested"))
        self.assertEqual(self.compare(text)[:2], (2, b"200\n255\n"))
        # One clause without a quick test takes the test away from the other.
        for name in ("n", "by"):
            slow = text.replace(f"requires {name}<=100", f"requires all(0,1,|i| {name}+i<=100)")
            self.assertEqual(self.states(slow), dict(grow="unproved_call"))
            self.assertEqual(self.compare(slow)[:2], (2, b"200\n255\n"))
        # A while loop is a loop too, and three parameters are more than two.
        text = """fn grow(n by:u8,most:usize)->u8 requires n<=100 && by<=most && most<=100 ensures out==n+by = {
  let mut m=n
  let mut left=usize(by)
  while left>0 invariant m+left==n+by decreases left {
    m=m+1
    left=left-1
  }
  m
}
""" + self.calls("grow(100,99,100)", "grow(200,55,3)", "grow(200,56,100)")
        self.assertEqual(self.states(text), dict(grow="tested"))
        self.assertEqual(self.compare(text)[:2], (2, b"199\n255\n"))

    def test_a_proved_caller_reaches_every_second_version(self):
        text = """fn step(n:u8)->u8 requires n<200 ensures out==n+1 = n+1
fn leap(n:u8)->u8 requires n<100 ensures out==n+9 = n+9
fn both(n:u8)->u8 ensures out<=60 = if n<50 then step(leap(n)) else 0
""" + self.calls("both(9)", "step(9)", "leap(9)")
        self.assertEqual(self.states(text), dict(step="unproved_call", leap="unproved_call", both="proved"))
        code = self.prepare()[0]
        for name in (b"step", b"leap"):
            self.assertEqual(code.count(b"#define sl_0_%s(...) slop_proved_0_%s(__VA_ARGS__)\n" % (name, name)), 1)
            self.assertEqual(code.count(b"#undef sl_0_%s\n" % name), 1)
        self.assertEqual(self.compare(text), (0, b"19\n10\n18\n", b""))
        # `twice` has no check and no loop of its own. A proved caller still gets through it to `step`.
        text = """fn step(n:u8)->u8 requires n<200 ensures out==n+1 = n+1
fn twice(n:u8)->u8 requires n<100 ensures out==n+2 = step(step(n))
fn safe(n:u8)->u8 ensures out<=60 = if n<50 then twice(n) else 0
""" + self.calls("safe(9)", "twice(253)", "twice(254)")
        self.assertEqual(self.states(text), dict(step="unproved_call", twice="unproved_call", safe="proved"))
        code = self.prepare()[0]
        for name in (b"step", b"twice"):
            self.assertEqual(code.count(b"#define sl_0_%s(...) slop_proved_0_%s(__VA_ARGS__)\n" % (name, name)), 1)
        self.assertEqual(self.compare(text)[:2], (2, b"11\n255\n"))

    def test_a_second_version_needs_the_same_target_and_helpers(self):
        # Every check can still run here. Only the second version of `total` has none.
        text = """fn total(in v:[usize],n:usize)->usize requires v.len+v.len==n ensures out==n = {
  let mut m=v.len
  for i in 0..v.len invariant m==v.len+i { m=m+1 }
  m
}
fn main()->Unit = {
  let mut v=Vec[usize]()
  v.push(1)
  print_num(total(v,2))
}
"""
        self.assertEqual(self.states(text), dict(total="tested"))
        code, report = self.prepare()
        self.assertEqual(code.count(b"\n_Static_assert(sizeof(size_t) * CHAR_BIT == 64,"), 1)
        self.assertEqual(report["storage"], {"runtime_helpers_sha256": prove_vector.HELPERS})
        rows = self.prove(text, keep=True)
        self.assertEqual(rows["total"]["arithmetic"]["overflow_checks"], "kept")

    def test_a_promise_without_a_result(self):
        text = """fn tick(times:usize)->Unit requires times<=200 ensures times<=200 = {
  let mut n:u8=0
  for i in 0..times invariant n==i { n=n+1 }
}
fn main()->Unit = {
  tick(200)
  print_num(1)
  tick(256)
}
"""
        self.assertEqual(self.states(text), dict(tick="tested"))
        self.assertIn(b") { slop_proved_0_tick(v_times); return; }\n", self.prepare()[0])
        self.assertEqual(self.compare(text)[:2], (2, b"1\n"))

    def test_a_proved_loop_relies_on_its_promise(self):
        # Every caller has a proof, so there is only one version. GCC needs the clause to drop the index check.
        total = """fn total(in a b:[u8])->usize requires a.len==b.len ensures out<=a.len = {
  let mut n=0
  for i in 0..a.len invariant n<=i { if a[i]!=b[i] { n=n+1 } }
  n
}
"""
        # The two slices in this one get the same length from the same bounds, whatever the clause says.
        cut = """fn total(in a b:[u8])->usize requires a.len==b.len ensures out<=a.len = {
  let half=a.len/2
  let x=a[half..a.len]
  let y=b[half..a.len]
  let mut n=0
  for i in 0..x.len invariant n<=i { if x[i]!=y[i] { n=n+1 } }
  n
}
"""
        twice = "fn twice(in a:[u8])->usize ensures out<=a.len = total(a,a)\n" + SHOW.format('twice("abc")')
        for text, tested in ((total, 1), (total.replace("a[i]!=b[i]", "i%3==1"), 0), (cut, 0),
                             (cut.replace("b[half..a.len]", "b"), 1)):
            with self.subTest(text=text):
                self.assertEqual(self.states(text + twice), dict(total="proved", twice="proved"))
                code = one_version(self.prepare()[0])
                self.assertEqual(code.count(b'require((((uint64_t)v_a.len==(uint64_t)v_b.len)), "requires clause");\n'), tested)
                self.assertEqual(code.count(b'"requires clause"'), tested)
                self.assertNotIn(b"slop_proved_", code)

    def test_a_proved_loop_drops_its_progress_check(self):
        text = """fn skip(in a:[u8],from:usize)->usize requires from<=a.len ensures from<=out && out<=a.len = {
  let mut i=from
  while i<a.len && a[i]==32 invariant from<=i && i<=a.len decreases a.len-i { i=i+1 }
  i
}
fn meet(n goal:usize)->usize ensures out<=n = {
  let mut lo=0
  let mut hi=n
  while lo<hi invariant lo<=hi && hi<=n decreases hi-lo { if lo<goal then { lo=lo+1 } else { hi=hi-1 } }
  lo
}
fn exact(n:usize)->usize ensures out==n = {
  let mut k=0
  while k!=n invariant k<=n decreases n-k { k=k+1 }
  k
}
fn stuck(n:usize)->usize = {
  let mut k=0
  while k<n decreases n-k { if k==2 { k=k } else { k=k+1 } }
  k
}
"""
        text += SHOW.format('skip("  x",0)+10*skip("  ",1)+100*meet(9,4)+1000*meet(3,8)+10000*exact(5)+stuck(2)')
        self.assertEqual(self.compare(text), (0, b"53424\n", b""))
        self.assertEqual(self.states(text), dict(skip="tested", meet="removed", exact="removed", stuck="loop_decrease"))
        code = one_version(self.prepare()[0])
        # Proved versions of skip, meet, and exact drop their progress checks;
        # the checked fallback of skip (for callers breaking from<=a.len) and unproved `stuck` keep theirs.
        self.assertEqual(code.count(b"progress(v_a.len, previous, v_i);\n"), 1)
        self.assertEqual(code.count(b"progress(v_n, previous, v_k);\n"), 1)  # only `stuck`, not `exact`
        self.assertEqual(code.count(b"size_t before = sub(v_hi, v_lo);\n"), 0)
        # --keep-checks keeps every progress check.
        kept = one_version(self.prepare(keep=True)[0])
        self.assertEqual(kept.count(b"progress(v_a.len, previous, v_i);\n"), 1)
        self.assertEqual(kept.count(b"progress(v_n, previous, v_k);\n"), 2)
        self.assertEqual(kept.count(b"size_t before = sub(v_hi, v_lo);\n"), 1)
        # An unproved loop that fails to decrease still traps at runtime!
        status, out, error = self.compare(text.replace("stuck(2)", "stuck(4)"))
        self.assertEqual((status, out), (2, b""))
        self.assertIn(b"loop measure did not decrease", error)

    def test_a_type_named_like_a_function(self):
        text = """type slop_body_0_grow = {n:u8}
fn grow(n:u8)->slop_body_0_grow requires n<9 ensures out.n==n+1 = {
  let mut m=n
  for i in 0..1 invariant m==n+i { m=m+1 }
  slop_body_0_grow(m)
}
"""
        self.assertEqual(self.compare(text + SHOW.format("widen(grow(3).n)")), (0, b"4\n", b""))
        self.assertEqual(self.states(text + SHOW.format("widen(grow(3).n)")), dict(grow="tested"))

    def test_a_promise_without_a_quick_test(self):
        text = """fn small(in s:[u8])->usize requires all(0,s.len,|i| s[i]<10) ensures out<=s.len = {
  let mut n=0
  for i in 0..s.len invariant n<=i { n=if s[i]==9 then n+1 else n }
  n
}
"""
        self.assertEqual(self.states(text + SHOW.format('small("abc")')), dict(small="unproved_call"))
        self.assertIn(b"small keeps 1 overflow check because main calls it without a proof of its requires clause. "
                      b"The clause has no quick test\n", self.call("check", "--partial", self.source).stdout)
        # Without a test, a second version of a loop without overflow checks would be the same code again.
        text = """fn same(in a b:[u8])->usize requires a.len==b.len && all(0,a.len,|i| a[i]<10) ensures out<=a.len = {
  let mut n=0
  for i in 0..a.len invariant n<=i { if a[i]==b[i] { n=n+1 } }
  n
}
fn none()->usize ensures out==0 = same("","")
"""
        self.assertEqual(self.states(text + SHOW.format('same("a","b")+none()')), dict(same="unproved_call", none="proved"))
        self.assertNotIn(b"slop_proved_", self.prepare()[0])

    def test_a_stored_function_or_main_can_break_a_promise(self):
        text = """type Step = static fn(u8)->u8 !{}
fn step(n:u8)->u8 requires n<200 ensures out==n+1 = n+1
fn free(n:u8)->u8 ensures out<=200 = if n<200 then n+1 else 0
fn pick(first:Bool)->Step = if first then step else free
fn main()->Unit = { let f=pick(true)
  print_num(widen(f(255))) }
"""
        self.assertEqual(self.states(text), dict(step="unproved_call", free="removed", pick="nothing_to_prove"))
        main = self.prove("fn main()->usize requires 1<2 ensures out==7 = 3+4\n")["main"]
        self.assertEqual((main["verification"], main["reason"]["code"]), ("source", "unproved_call"))

    def test_other_ways_to_call_a_function(self):
        # `map` calls the function that it gets.
        text = """use std.option.{Option,map,unwrap_or}
fn step(n:u8)->u8 requires n<200 ensures out==n+1 = n+1
"""
        self.assertEqual(self.states(text + SHOW.format("widen(unwrap_or(map(Some(u8(255)),step),0))")),
                         dict(step="unproved_call"))
        # Inside a method, `next()` means `next(self)`.
        text = """type Count = {n:u8}
fn next(self:Count)->u8 requires self.n<200 ensures out==self.n+1 = self.n+1
fn show(self:Count)->Unit = print_num(widen(next()))
fn main()->Unit = show(Count(255))
"""
        self.assertEqual(self.states(text), dict(next="unproved_call", show="unsupported_effect"))
        text = """type Pair = {a:u8,b:u8}
fn sum(self:Pair)->u8 requires self.a<100 && self.b<100 ensures out==self.a+self.b = self.a+self.b
fn go(self:Pair)->u8 = sum()
fn small(self:Pair)->u8 ensures out<200 = if self.a<100 && self.b<100 then sum() else 0
"""
        rows = self.prove(text + SHOW.format("widen(go(Pair(200,200)))+widen(small(Pair(1,2)))"))
        self.assertEqual({name: row["verification"] for name, row in rows.items()},
                         dict(sum="source", go="disabled", small="source", main="disabled"))
        self.assertEqual(rows["sum"]["reason"]["message"],
                         "go calls it without a proof of its requires clause. Calls with a proof skip the check")
        self.stops(b"addition overflow")

    def test_a_record_rule_needs_every_builder(self):
        text = """type Digit = private {n:u8} where n<10
fn digit(n:u8)->Digit = if n<10 then Digit(n) else Digit(0)
fn digits(a b:Digit)->u8 ensures out<100 = a.n*10+b.n
"""
        self.assertEqual(self.states(text + SHOW.format("widen(digits(digit(4),digit(2)))")),
                         dict(digit="proved", digits="removed"))
        # main could build one that breaks the rule. In this call it does.
        text += SHOW.format("widen(digits(Digit(200),digit(2)))")
        rows = self.prove(text)
        self.assertEqual([rows[name]["reason"]["code"] for name in ("digit", "digits")], ["unproved_rule"] * 2)
        self.assertEqual(rows["digits"]["reason"]["message"], "main builds a Digit without a proof of its rule")
        self.call("build", "--partial", self.source, "-o", self.output)
        self.assertIn(b"multiplication overflow", subprocess.run([self.output], capture_output=True, timeout=5).stderr)
        # A builder can be proved and still build a bad one for a caller that breaks its condition.
        text = """type Digit = private {n:u8} where n<10
fn digit(n:u8)->Digit requires n<10 = Digit(n)
fn double(d:Digit)->u8 ensures out<20 = d.n*2
"""
        text += SHOW.format("widen(double(digit(200)))")
        self.assertEqual(self.states(text), dict(digit="unproved_rule", double="unproved_rule"))
        self.assertIn("double — digit builds a Digit without a proof of its rule\n", self.report(text))
        # The clause of `times` holds here, but its proof also needs the rule.
        text = """type Digit = private {n:u8} where n<10
fn times(d:Digit,count:u8)->u8 requires count<=20 ensures out==d.n*count = {
  let mut m:u8=0
  for i in 0..usize(count) invariant m==d.n*i { m=m+d.n }
  m
}
"""
        self.assertEqual(self.states(text + SHOW.format("widen(times(Digit(200),2))")), dict(times="unproved_rule"))
        self.assertIn(b"addition overflow", self.compare(text + SHOW.format("widen(times(Digit(200),2))"))[2])
        # A test at the start does not help, because the function still runs after a broken promise.
        text = """type Digit = private {n:u8} where n<10
fn digit(n:u8)->Digit requires n<10 = {
  let mut m:u8=0
  for i in 0..usize(n) invariant m==i { m=m+1 }
  Digit(m)
}
fn double(d:Digit)->u8 ensures out<20 = d.n*2
"""
        self.assertEqual(self.states(text + SHOW.format("widen(double(digit(200)))")),
                         dict(digit="unproved_rule", double="unproved_rule"))
        self.assertIn(b"multiplication overflow", self.compare(text + SHOW.format("widen(double(digit(200)))"))[2])
        # No value meets this rule, so a proof about one would mean nothing.
        text = """type Odd = private {n:u8} where n<10 && n>20
fn odd(n:u8)->Odd = Odd(n)
fn next(o:Odd,n:u8)->u8 ensures out==n+1 = n+1
"""
        text += SHOW.format("widen(next(odd(3),255))")
        self.assertEqual(self.states(text), dict(odd="empty_invariant", next="empty_invariant"))
        self.assertEqual(self.report(text).count("no value meets the record invariant"), 1)
        # The same goes if nothing builds one, so that no function breaks the rule.
        text = """type Never = private {n:u8} where n<n
fn parse(n:u8)->Result[u8,Never] = Ok(n)
fn next(n:u8)->u8 ensures out<10 = match parse(n) { Ok(k) => k+1, Err(e) => 0 }
"""
        self.assertEqual(self.states(text + SHOW.format("widen(next(255))"))["next"], "empty_invariant")
        self.stops(b"addition overflow")

    def test_an_opaque_record_can_change_without_its_rule(self):
        # The compiler lets this module change a field of an opaque record. Nothing checks the rule then.
        text = """type Box = opaque {n:u8} where n<10
fn make()->Box = Box(1)
fn put(mut n:u8,v:u8)->Unit = { n=v }
fn twice(b:Box)->u8 ensures out<20 = b.n*2
fn main()->Unit = {
  let mut b=make()
  put(mut b.n,200)
  print_num(widen(twice(b)))
}
"""
        self.assertEqual(self.states(text)["twice"], "unsupported_type")
        self.stops(b"multiplication overflow")

    def test_a_proof_falls_with_a_contract_that_it_uses(self):
        # `low` relies on the rule of a Digit and `next` on the contract of `low`.
        text = """type Digit = private {n:u8} where n<10
fn digit(n:u8)->Digit = Digit(n)
fn low(n:u8)->u8 ensures out<10 = digit(n).n
fn next(n:u8)->u8 ensures out<=10 = low(n)+1
"""
        text += SHOW.format("widen(next(255))")
        self.assertEqual(self.states(text), dict(digit="record_invariant", low="unproved_rule", next="unproved_contract"))
        self.assertIn("next — it relies on the contract of low, which has no proof in this program\n", self.report(text))
        self.call("build", "--partial", self.source, "-o", self.output)
        self.assertIn(b"addition overflow", subprocess.run([self.output], capture_output=True, timeout=5).stderr)
        # A caller relies on nothing here. It only shows the requires clause.
        text = """type Digit = private {n:u8} where n<10
fn digit(n:u8)->Digit = Digit(n)
fn low(n:u8)->u8 requires n<200 = digit(n).n
fn next(n:u8)->u8 ensures out<=200 = if low(n/2)<200 then n/2+1 else 0
"""
        self.assertEqual(self.states(text + SHOW.format("widen(next(255))")),
                         dict(digit="record_invariant", low="unproved_rule", next="removed"))

    def test_conditions_are_followed_all_the_way(self):
        # `raw` breaks the rule. The proofs of `c`, `b` and `a` rest on it one after the other.
        digit = "type Digit = private {n:u8} where n<10\n"
        text = digit + """fn raw(n:u8)->Digit = Digit(n)
fn c(n:u8)->u8 ensures out<10 = raw(n).n
fn b(n:u8)->u8 ensures out<10 = c(n)
fn a(n:u8)->u8 ensures out<=10 = b(n)+1
"""
        self.assertEqual(self.states(text + SHOW.format("widen(a(255))")),
                         dict(raw="record_invariant", c="unproved_rule", b="unproved_contract", a="unproved_contract"))
        self.stops(b"addition overflow")
        # Only main breaks a condition, and it calls `outer`.
        text = """fn inner(n:u8)->u8 requires n<100 ensures out==n+1 = n+1
fn outer(n:u8)->u8 requires n<100 ensures out==n+1 = inner(n)
"""
        self.assertEqual(self.states(text + SHOW.format("widen(outer(255))")), dict.fromkeys(("inner", "outer"), "unproved_call"))
        self.stops(b"addition overflow")
        # Here a proof fails after the last function got its checks back.
        text = digit + """fn digit(n:u8)->Digit requires n<10 = Digit(n)
fn b(n:u8)->u8 requires n<5 ensures out<10 = digit(n).n
fn a(n:u8)->u8 ensures out<=10 = if n<5 then b(n)+1 else 0
"""
        self.assertEqual(self.states(text + SHOW.format("widen(b(9))+widen(digit(200).n)+widen(a(3))")),
                         dict(digit="unproved_rule", b="unproved_rule", a="unproved_contract"))

    def test_the_conditions_hold_in_any_program(self):
        # Random calls between functions with random proofs. The conditions are those of settle.
        rng = random.Random(1)

        def some(names, chance):
            return {name for name in names if rng.random() < chance}

        for _ in range(5000):
            functions, records = rng.sample(["main", *"abcdefg"], rng.randint(1, 8)), ["R", "S"][:rng.randint(0, 2)]
            few = rng.choice([.05, .15, .3])
            callers = defaultdict(set, {name: some(functions, few) for name in functions + records})
            tree = SimpleNamespace(callers=callers, passed=some(functions, few/2), strict=some(functions, .4), name=str)
            proofs = {name: partial.Proof({}, some(functions, few) - {name}, some(records, few), "", False, None)
                      for name in some(functions, .85)}
            holding, released, failing, kept = partial.settle(tree, proofs)
            self.assertTrue(released <= holding <= proofs.keys())
            for name in released & tree.strict:
                self.assertNotIn(name, tree.passed | {"main"})
                self.assertLessEqual(callers[name], released)
            for name in holding:
                self.assertLessEqual(proofs[name].contracts, holding)
                for record in proofs[name].rules:
                    self.assertLessEqual(callers[record], released)
            self.assertEqual((set(failing), set(kept) & holding), (proofs.keys() - holding, holding - released))

    def test_the_order_of_the_functions_does_not_matter(self):
        # The contract of `first` and the body of `plain` need the contract of a function further down.
        text = """fn first(n:u8)->usize ensures out==double(n) = widen(n)+widen(n)
fn plain(n:u8)->u8 = step(n/2)
fn double(n:u8)->usize ensures out==widen(n)*2 = widen(n)*2
fn step(n:u8)->u8 requires n<200 ensures out==n+1 = n+1
"""
        self.assertEqual(self.states(text + SHOW.format("first(4)+widen(plain(9))")),
                         dict(first="removed", plain="proved", double="removed", step="removed"))

    def test_a_contract_without_a_proof_is_never_used(self):
        # The promise of `wrong` is false. `user` would be safe if it were true.
        text = """fn wrong(n:u8)->u8 ensures out<10 = n
fn user(n:u8)->u8 ensures out<=19 = wrong(n)+10
fn other(n:u8)->u8 ensures out<=100 = { let m=wrong(n)
  if m<100 then m+1 else 0 }
"""
        self.assertEqual(self.states(text + SHOW.format("widen(user(250))+widen(other(3))")),
                         dict(wrong="postcondition", user="out_of_range", other="removed"))
        built = self.call("build", "--partial", self.source, "-o", self.output).stdout
        self.assertIn(b"The proof could not use the contract of wrong, which has no proof\n", built)
        self.assertNotIn(b"user(n=", built)
        self.assertIn(b"addition overflow", subprocess.run([self.output], capture_output=True, timeout=5).stderr)

    def test_an_example_needs_known_results(self):
        # Each result is fine in the program. The proofs can't know that, so an example would be made up.
        text = """fn half(n:u8)->u8 = n/2
fn third(n:u8)->u8 ensures out<100 = n/3
fn user(n:u8)->u8 ensures out<=n = half(n)
fn other(n:u8)->u8 ensures out<=n = third(n)
fn wrong(n:u8)->u8 ensures out<n = n
""" + SHOW.format("widen(user(9))+widen(other(9))+widen(wrong(9))")
        rows = self.prove(text)
        self.assertEqual({name: [(callee["name"], callee["contract"]) for callee in rows[name]["reason"]["callees"]]
                          for name in ("user", "other")}, dict(user=[("half", "missing")], other=[("third", "proved")]))
        self.assertIn("""3:19 user — the result can violate the postcondition
ensures out<=n
The proof knows nothing about the result of half because it has no ensures clause
4:20 other — the result can violate the postcondition
ensures out<=n
The contract of third does not rule this out
5:20 wrong — the result can violate the postcondition
ensures out<n
wrong(n=0)
""", self.report(text))

    def test_a_prove_statement_needs_a_proof_too(self):
        text = """fn half(n:u8)->u8 = { prove n<10
  n/2 }
fn quarter(n:u8)->u8 = { prove n/2<128
  n/4 }
fn loud(n:u8)->u8 = { prove n<10
  print_num(widen(n))
  n }
""" + SHOW.format("widen(half(4))+widen(quarter(5))+widen(loud(6))")
        self.assertEqual(self.states(text), dict(half="assertion", quarter="proved", loud="unsupported_effect"))
        self.assertIn("No proof for 2 functions that need one\n", self.report(text))

    def test_no_proof_rests_on_itself(self):
        # Each lemma would follow from the other. Both are false.
        text = """fn small(n:u8)->Unit ensures n<100 = { prove also(n) }
fn also(n:u8)->Unit ensures n<100 = { prove small(n) }
fn next(n:u8)->u8 ensures out==n+1 = { prove small(n)
  n+1 }
fn down(n:u8)->u8 ensures out<=n decreases n = if n==0 then 0 else down(n-1)
"""
        states = self.states(text + SHOW.format("widen(next(255))+widen(down(2))"))
        self.assertEqual(states, dict(small="recursive_call", also="recursive_call", next="missing_contract",
                                      down="recursive_call"))
        main = self.prove("fn main()->usize ensures out<=8 = if 1<2 then 3+4 else main()\n")["main"]
        self.assertEqual(main["reason"]["code"], "recursive_call")
        # A measure alone does not make a function recursive.
        self.assertEqual(self.states("fn half(n:usize)->usize ensures out<=n decreases n = n/2\n"
                                     + SHOW.format("half(7)")), dict(half="proved"))
        # A contract can use one that comes later in the file.
        text = """fn sum(n:u8)->u8 requires n<100 ensures out==twice(n) = n+n
fn twice(n:u8)->u8 requires n<100 ensures out==n+n = n+n
"""
        self.assertEqual(self.states(text + SHOW.format("widen(sum(7))")), dict(sum="unproved_call", twice="removed"))
        # A lemma with a proof of its own can be used.
        text = """fn small(n:u8)->Unit requires n<50 ensures n+n<100 = {}
fn double(n:u8)->u8 ensures out<=100 = {
  if n>=50 { return 0 }
  prove small(n)
  n+n
}
"""
        rows = self.prove(text + SHOW.format("widen(double(7))"))
        self.assertEqual((rows["small"]["guarantee"], rows["double"]["guarantee"]), ("lemma", "contract"))

    def test_effects_that_nobody_declared(self):
        # No function here declares its effects. The compiler has to find them.
        text = """fn loud(n:u8)->u8 = { print_num(widen(n))
  n }
fn quiet(n:u8)->u8 ensures stdout=="" && out==n = loud(n)
fn next(n:u8)->u8 ensures out<=200 = if n<200 then n+1 else 0
"""
        self.assertEqual(self.states(text + SHOW.format("widen(quiet(next(4)))")),
                         dict(loud="nothing_to_prove", quiet="unsupported_effect", next="removed"))

    def test_what_a_single_proof_does_not_cover(self):
        text = """use std.option.{Option,map,unwrap_or}
type Step = static fn(u8)->u8 !{}
type Hidden = opaque {n:u8}
fn one(n:u8)->u8 ensures out==1 = 1
fn same(n:u8)->u8 ensures out==n = n
fn pick(first:Bool)->Step = if first then one else same
fn call(n:u8)->u8 ensures out==2 = { let f:Step=one
  let g=pick(false)
  g(n)+1 }
fn hold(f:Step,n:u8)->u8 ensures out==n = n
fn read(h:Hidden)->u8 ensures out<=255 = h.n
fn scoped(n:u8)->u8 ensures out<=255 = unwrap_or(map(Some(n),|x| x/2),0)
fn main()->Unit = print_num(widen(call(1))+widen(hold(|x| x,2))+widen(read(Hidden(3)))+widen(scoped(4)))
"""
        # The body of `call` only shows one of the functions that a Step can hold.
        rows = self.prove(text)
        self.assertEqual({name: rows[name]["reason"]["code"] for name in ("call", "hold", "read", "scoped", "main")},
                         dict(call="unsupported_proof", hold="unsupported_proof", read="unsupported_type",
                              scoped="unsupported_proof", main="unsupported_effect"))

    def test_unions_options_and_results(self):
        text = """use std.option.{Option}
type Shape = dot | line(u8)
fn size(s:Shape)->usize ensures out<=256 && (s==dot ==> out==1) = match s { dot => 1, line(n) => widen(n)+1 }
fn next(n:u8)->Option[u8] ensures match out { Some(m) => m==n+1, None => n>=200 } = if n<200 then Some(n+1) else None
fn twice(n:u8)->Result[u8,u8] ensures match out { Ok(m) => m<200, Err(e) => e>=100 } = if n<100 then Ok(n*2) else Err(n)
fn main()->Unit = {
  print_num(size(line(3))+(match next(4) { Some(m) => widen(m), None => 0 }))
  match twice(9) { Ok(m) => print_num(widen(m)), Err(e) => print_num(widen(e)) }
}
"""
        self.assertEqual(self.states(text), dict.fromkeys(("size", "next", "twice"), "removed"))

    def test_generic_functions_and_lambdas(self):
        text = """type Pair[T] = {a:T,b:T}
type Step = static fn(u8)->u8 !{}
fn first[T:Copy](p:Pair[T],n:usize)->T requires n+1<10 = if n+1==1 then p.a else p.b
fn run(p:Pair[u8])->u8 ensures out==p.a = first(p,0)
fn main()->Unit = {
  let f:Step=|n| n/2+1
  print_num(widen(run(Pair(3,4)))+widen(f(6)))
}
"""
        code, report = self.prepare(text)
        rows = {row["name"].split("@")[0]: row for row in report["functions"]}
        self.assertEqual({name: row["verification"] for name, row in rows.items()},
                         {"first[u8]": "source", "run": "disabled", "lambda": "source", "main": "disabled"})
        dropped, _ = self.unchecked(code.decode())
        self.assertEqual(len(dropped), 1)
        self.assertEqual(rows["first[u8]"]["reason"]["code"], "unproved_call")

    def test_a_field_or_a_local_can_have_the_name_of_a_function(self):
        text = """fn count(s:Bytes,c:u8)->usize ensures out<=s.len = {
  let mut count:usize=0
  for i in 0..s.len invariant count<=i { if s[i]==c { count=count+1 } }
  count
}
fn width(n:usize)->usize requires n<100 ensures out==n+1 = n+1
fn half(width:usize)->usize ensures out<=width = {
  let mut n=0
  while n<width/2 invariant n<=width/2 decreases width-n { n=n+1 }
  n
}
fn both(n:usize)->usize = if n<9 then half(width(n)) else 0
"""
        self.assertEqual(self.states(text + SHOW.format('count("banana",97)+both(5)')),
                         dict(count="proved", width="removed", half="removed", both="proved"))
        # Main is the only function without the number of its module in its resolved name.
        text = """type Page = {main:u8,side:u8}
fn width(p:Page)->u8 ensures out<=200 = if p.main<100 && p.side<=100 then p.main+p.side else 0
fn next(main:u8)->u8 ensures out>=main = if main<255 then main+1 else main
"""
        self.assertEqual(self.states(text + SHOW.format("widen(width(Page(1,2)))+widen(next(3))")),
                         dict(width="removed", next="removed"))

    def test_reasons_use_the_names_in_the_source(self):
        text = """type Digit = private {n:u8} where n<10
type Left = opaque {n:u8}
type Right = opaque {n:u8}
fn step(n:u8)->u8 requires n<200 ensures out==n+1 = n+1
fn again[T:Copy](tag:T,n:u8)->u8 = step(step(n))
fn digit[T:Copy](tag:T,n:u8)->Digit = Digit(n)
fn tens(d:Digit)->u8 ensures out<100 = d.n*10
fn sum(a:Left,b:Right)->u8 ensures out<=9 = 4+5
""" + SHOW.format("widen(again(true,3))+widen(tens(digit(true,4)))+widen(sum(Left(1),Right(2)))")
        rows = self.prove(text)
        self.assertEqual(rows["step"]["reason"]["message"],
                         "again[Bool] calls it without a proof of its requires clause")
        self.assertEqual(rows["tens"]["reason"]["message"], "digit[Bool] builds a Digit without a proof of its rule")
        # Python starts with a different seed each time. The report stays the same anyway.
        reports = set()
        self.env["PYTHON"] = builds.open_python(self.work)
        for seed in range(4):
            self.env["PYTHONHASHSEED"] = str(seed)
            reports.add(self.call("check", "--partial", "--json", self.source).stdout)
        self.assertEqual(len(reports), 1)

    def test_a_contract_means_the_same_in_every_proof(self):
        # In a contract, byte and decimal make text, unless a union has cases with these names.
        # Then this clause is wrong. Not every proof here needs that union for something else.
        token = "type Token = byte(u8) | decimal(u8) | End\n"
        rule = "n<10 ==> byte(n+48)==decimal(n)"
        f = f"fn f(n:u8)->u8 ensures {rule} = n\n"
        g = "fn g(n:u8)->u8 ensures out==77 = {\n  if n<10 {\n    let k=f(n)\n    return n+250\n  }\n  77\n}\n"
        uses = "{\n  let t=byte(n)\n  "
        (self.work / "tokens.slop").write_text(f"pub {token}")
        for text in (token + f + g.replace("{\n  ", uses, 1),
                     "use tokens.{Token}\n" + f + g.replace("{\n  ", uses, 1),
                     token + f.replace("==d", "!=d").replace("n\n", uses + "n\n}\n") + g,
                     f"{token}type Digit = private {{n:u8}} where {rule}\nfn f(n:u8)->Digit ensures out.n==n = Digit(n)\n"
                     + g.replace("{\n  ", uses, 1)):
            with self.subTest(text=text):
                self.assertEqual(self.states(text + SHOW.format("g(8)"))["g"], "out_of_range")
        # Here the clauses do mean the cases.
        text = token + "fn f(n:u8)->Token ensures out==byte(n) = byte(n)\nfn g(n:u8)->Bool ensures out==(byte(n)==decimal(n)) = false\n"
        self.assertEqual(self.states(text + SHOW.format("if g(1) then 1 else 0")), {"f": "proved", "g": "proved"})

    def test_contracts_with_bit_operations(self):
        text = """fn low(n:u8)->u8 ensures out==n&15 = n&15
fn mask(n:u8)->u8 ensures out<=16 = (n&15)+1
fn mixed(n:u8)->u8 ensures out<=16 = { prove n&15<=15
  (n&15)+1 }
fn user(n:u8)->u8 ensures out<=16 = low(n)+1
"""
        self.assertEqual(self.states(text + SHOW.format("widen(mask(low(9))+mixed(1)+user(1))")),
                         dict(low="proved", mask="removed", mixed="removed", user="removed"))
        text = """type Even = private {n:u8} where n&1==0
fn even(n:u8)->Even = Even(n&254)
fn next(e:Even)->u8 ensures out==e.n|1 = e.n+1
fn flip(n:u8)->u8 ensures out==~n = ~n
fn shift(n:u8)->u8 ensures out==n<<1 = n<<1
"""
        self.assertEqual(self.states(text + SHOW.format("widen(next(even(9)))+widen(flip(1))+widen(shift(1))")),
                         dict(even="proved", next="removed", flip="proved", shift="proved"))
        # Each proof has to read ~n as the same number, whoever calls the function.
        text = """type Part = Some(u8) | None
fn flip(p:Part)->u8 ensures out==(match p { Some(n) => ~n, None => 0 }) = match p { Some(n) => ~n, None => 0 }
fn user(p:Part)->u8 ensures out>0 = if p==Some(255) then 1 else match p { Some(n) => flip(p)+0, None => 1 }
"""
        self.assertEqual(self.states(text + SHOW.format("widen(user(Some(3)))")), dict(flip="proved", user="removed"))
        # No one could mix these two types in code. The clause only costs this function its proof.
        text = """fn odd(n:u32)->u64 ensures out==(3<<31)+n = u64(n)+6442450944
fn user(n:u32)->u64 ensures out>=n = odd(n)+0
fn other(n:u8)->u8 ensures out<=127 = (n>>1)+0
"""
        self.assertEqual(self.states(text + SHOW.format("if user(3)==odd(3) then widen(other(4)) else 1")),
                         dict(odd="contract_type", user="postcondition", other="removed"))

    def test_a_clause_with_a_bit_operation_has_no_quick_test(self):
        text = """fn count(in v:[u8],n:u8)->u8 requires n&15==0 && v.len<16 ensures out==n+v.len = {
  let mut m=n
  for i in 0..v.len invariant m==n+i { m=m+1 }
  m
}
"""
        self.assertEqual(self.states(text + SHOW.format('widen(count("abcdefg",250))')), dict(count="unproved_call"))
        self.stops(b"addition overflow")

    def test_the_length_of_a_vector(self):
        text = """fn doubled(in v:[usize])->usize ensures out==v.len+v.len = v.len+v.len
fn pushed(in v:Vec[usize])->usize ensures out==v.len+1 = v.len+1
fn main()->Unit = {
  let mut v=Vec[usize]()
  v.push(1)
  print_num(doubled(v)+pushed(v))
}
"""
        for no_z3, times in ((False, 1), (True, 2)):
            # One check of the vector model covers every proof, but each certificate has its own.
            with patch.object(partial.storage, "verify_model", wraps=partial.storage.verify_model) as model:
                self.assertEqual(self.states(text, no_z3=no_z3), dict(doubled="removed", pushed="removed"))
            self.assertEqual(model.call_count, times)
        # A slice alone needs both facts too.
        for program in (re.sub(r"fn pushed.*\n|\+pushed\(v\)", "", text), text):
            code, report = self.prepare(program)
            for fact in (b"sizeof(size_t) * CHAR_BIT == 64", b"PTRDIFF_MAX == SIZE_MAX/2"):
                self.assertIn(b"_Static_assert(%s" % fact, code)
        inputs = str(builds.COMPILER), self.source, None, builds.ROOT/"std"
        partial.confirm(*inputs, report)
        with patch.object(prove_vector, "source_digest", return_value="changed"):
            # The runtime limits this length. A changed limit takes the proof away.
            self.assertEqual(self.states(text)["doubled"], "storage_model")
            with self.assertRaises(verified.Failure) as failure:
                partial.confirm(*inputs, report)
            self.assertEqual(failure.exception.fields["code"], "stale_context")

    def test_without_z3(self):
        text = Path(builds.ROOT/"examples/contracts/differences.slop").read_text()
        text += "fn main()->Unit = print_num(differences(\"abc\",\"axcd\"))\n"
        with_z3 = self.states(text)
        self.assertEqual(with_z3, dict(in_block="removed", differences="removed"))
        with patch.dict("sys.modules", {"z3": None}):
            self.assertEqual(self.states(text, no_z3=True), with_z3)
            with self.assertRaises(verified.Failure) as failure:
                self.prepare()
            self.assertEqual(failure.exception.fields["code"], "proof_dependencies")
        serialize = certificates.Evidence.serialize

        def shorten(evidence):
            document = json.loads(serialize(evidence))
            document["questions"].pop()
            return certificates.packed(document)

        # Nothing counts as proved until its certificate passes a replay.
        with patch.object(certificates.Evidence, "serialize", shorten):
            self.assertEqual(set(self.states(text, no_z3=True).values()) & {"removed", "proved"}, set())

    def test_a_failed_search_does_not_stop_the_build(self):
        text = "fn next(n:u8)->u8 ensures out>=n = if n<255 then n+1 else n\n" + SHOW.format("widen(next(4))")
        unknown, = verified.solver_errors(no_z3=False)
        # ctypes has an error of its own for a call to Z3 that runs out of stack.
        for error, code in ((unknown("canceled"), "unknown"), (RecursionError("too deep"), "proof_input"),
                            (ctypes.ArgumentError("argument 1: too deep"), "proof_input"),
                            (verified.Failure("certificate_open", "too many cases"), "certificate_open")):
            with self.subTest(error=error), patch.object(partial.Program, "verify_function", side_effect=error):
                self.assertEqual(self.states(text), dict(next=code))
        with patch.object(partial, "LONGEST", 25):
            self.assertEqual(self.states("fn short(n:u8)->u8 = n/2+1\n" + text), dict(short="removed", next="proof_limit"))

    def test_ctrl_c_stops_the_command(self):
        # A failed proof does not, and Z3 used to turn Ctrl+C into one.
        self.source.write_text("fn next(n:u8)->u8 ensures out>=n = n+1\n" + SHOW.format("widen(next(4))"))
        child = """
import os, signal, sys
import z3
from lab import partial_proofs, verified
def verify(program, symbol, model):
    print("ctrl_c", z3.get_param("ctrl_c"), flush=True)
    os.kill(os.getpid(), signal.SIGINT)
partial_proofs.Program.verify_function = verify
sys.exit(verified.main())
"""
        ran = subprocess.run([self.env["PYTHON"], "-c", child, builds.COMPILER, builds.ROOT, "check", "--partial",
                              "--file", self.source], cwd=builds.ROOT, env=self.env, capture_output=True, timeout=30)
        self.assertEqual((ran.returncode, ran.stdout, ran.stderr), (-signal.SIGINT, b"ctrl_c false\n", b""))

    def test_the_verifier_can_read_the_examples(self):
        # Such a function would only keep its checks. Look for it here.
        for name in ("dispatch", "generics", "history", "inventory", "text", "verify_pair", "workers"):
            source = builds.ROOT / f"examples/{name}.slop"
            app = module_proofs.application(str(builds.COMPILER), source, None, builds.ROOT/"std", tree=True)
            tree = partial.Tree(app)
            _, reasons = partial.prove(tree, tree.functions)
            unread = [reason["message"] for reason in reasons.values() if reason["code"] == "proof_input"]
            self.assertFalse(unread, name)

    def test_options(self):
        self.source.write_text("fn next(n:u8)->u8 ensures out>=n = if n<255 then n+1 else n\n"
                               + SHOW.format("widen(next(4))"))
        report = json.loads(self.call("check", "--partial", self.source, "--json").stdout)
        built = json.loads(self.call("build", "--partial", self.source, "--json", "-o", self.output).stdout)
        self.assertIn("executable_sha256", built)
        self.assertEqual(report, {key: value for key, value in built.items() if key != "executable_sha256"})
        self.assertEqual((report["verification"], report["arithmetic"]),
                         ("partial", {"sites": 1, "overflow_checks": "removed", "total": 1}))
        self.assertIn("z3", report["solver"])
        self.assertEqual(self.call("run", "--partial", self.source).stdout, b"5\n")
        self.assertIn(b"1 overflow check kept\n", self.call("check", "--partial", "--keep-checks", self.source).stdout)
        self.assertIn(b"1 of 1 overflow check removed\n", self.call("check", "--partial", "--no-z3", self.source).stdout)
        self.assertNotIn("solver", json.loads(self.call("check", "--partial", "--no-z3", "--json", self.source).stdout))
        with patch.dict(self.env, PYTHON=builds.open_python(self.work), PYTHONIOENCODING="ascii"):
            self.assertIn(b"functions proved | 1 of 1 ", self.call("check", "--partial", self.source).stdout)
        listing = self.work / "list.json"
        listing.write_text("[]")
        for mode, *options in (
                ("check", "--verify"), ("check", "--no-verify"), ("check", "--partial"),
                ("check", "--no-verify", "--module-proofs", listing), ("check", "--module-proofs", listing),
                ("check", "--proof", listing), ("check", "--recheck", self.output), ("check", "--library", "next"),
                ("check", "--outcomes"), ("check", "--baseline", self.source), ("check", "--cache-dir", self.work),
                ("build", "--hosted", "-o", self.output), ("build", "--require-code-proof", "-o", self.output)):
            with self.subTest(options=options):
                self.call(mode, "--partial", *options, self.source, status=2)
        direct = subprocess.run([self.env["PYTHON"], builds.ROOT/"lab/verified.py", builds.COMPILER, builds.ROOT, "check",
                                 "--partial", "--cache-dir", self.work, "--file", self.source], capture_output=True)
        self.assertEqual(direct.returncode, 2)

    def test_the_program_cannot_change_during_the_build(self):
        self.source.write_text("fn next(n:u8)->u8 ensures out>=n = if n<255 then n+1 else n\n"
                               + SHOW.format("widen(next(4))"))
        self.output.write_bytes(b"previous")
        self.env["CC"] = self.script("edit", "echo '// new' >> app.slop\nexec cc \"$@\"")
        failed = self.call("build", "--partial", self.source, "-o", self.output, "--json", status=1)
        self.assertEqual(json.loads(failed.stderr)["code"], "stale_context")
        self.assertEqual(self.output.read_bytes(), b"previous")
        # The C has to match the report too.
        self.env["CC"] = self.script("swap", 'for file do case $file in *.c) echo >> "$file" ;; esac; done\nexec cc "$@"')
        failed = self.call("build", "--partial", self.source, "-o", self.output, "--json", status=1)
        self.assertEqual(json.loads(failed.stderr)["code"], "stale_context")

        # A check without a build also looks at the sources again, once the proofs are done.
        def edit(*args, **options):
            result = prove(*args, **options)
            self.source.write_text(self.source.read_text() + "// new\n")
            return result

        prove = partial.prove
        with patch.object(partial, "prove", edit), self.assertRaises(verified.Failure) as failure:
            self.prepare()
        self.assertEqual(failure.exception.fields["code"], "stale_context")
        _, report = self.prepare()
        inputs = str(builds.COMPILER), self.source, None, builds.ROOT / "std"
        partial.confirm(*inputs, report)
        application = module_proofs.application
        for change in ({"candidate_c": "int main(void) { return 0; }"}, {"module_map": {}}, {"revision": "0"}):
            with (self.subTest(change=change), self.assertRaises(verified.Failure) as failure,
                  patch.object(module_proofs, "application", lambda *args, **options: application(*args, **options) | change)):
                partial.confirm(*inputs, report)
            self.assertEqual(failure.exception.fields["code"], "stale_context")

    def test_the_c_and_the_tree_need_the_same_functions(self):
        read = partial.Tree.__init__

        def forget(tree, data):
            read(tree, data)
            del tree.functions["0_next"]

        with patch.object(partial.Tree, "__init__", forget), self.assertRaises(verified.Failure) as failure:
            self.prepare("fn next(n:u8)->u8 = n/2+1\n" + SHOW.format("widen(next(4))"))
        self.assertEqual(failure.exception.fields["code"], "module_map")

    def test_the_example_counts_every_difference(self):
        shutil.copytree(builds.ROOT/"examples", self.work/"examples")
        source = self.work / "examples/compare_files.slop"
        built = self.call("build", "--partial", source, "--root", self.work, "--std-root", builds.ROOT/"std",
                          "-o", self.output).stdout.decode()
        self.assertIn("2 of 6 functions proved · 9 of 9 overflow checks removed\n", built)
        self.assertIn("differences.slop · in_block, differences\n", built)
        a, b = self.work / "a", self.work / "b"
        a.write_bytes(bytes(1000))
        b.write_bytes(bytes(500) + bytes([1]) * 517)
        ran = subprocess.run([self.output, a, b], capture_output=True, timeout=5)
        self.assertEqual((ran.returncode, ran.stdout), (1, b"517\n"))

    def test_coverage_sums_each_program_and_keeps_partial_sites_separate(self):
        paths = [builds.ROOT / folder / (name + ".slop")
                 for folder, names in contract_coverage.PROGRAMS.items() for name in names.split()]
        self.assertEqual(len(set(paths)), 48)
        self.assertTrue(all(path.is_file() for path in paths))
        kernels = [builds.ROOT / f"benchmarks/kernels/{name}/kernel.slop" for name in contract_coverage.KERNELS.split()]
        projects = [builds.ROOT / path for path in contract_coverage.PROJECTS.values()]
        self.assertEqual(len(kernels), 20)
        self.assertTrue(all(path.is_file() for path in kernels + projects))
        one = {"functions": 2, "proved": 1, "safety_only": 1, "checks": {"index": {"total": 3, "removed": 2}}}
        two = {"functions": 1, "proved": 0, "safety_only": 0, "checks": {"index": {"total": 4, "removed": 1}}}
        self.assertEqual(contract_coverage.summarize({"a": one, "b": two}),
                         {"programs": 2, "functions": 3, "proved": 1, "safety_only": 1,
                          "removed": 3, "total": 7, "checks": {"index": {"total": 7, "removed": 3}}})

    def test_index_only_helpers_and_site_counts_on_both_proof_routes(self):
        source = """fn head(s:Bytes)->u8 = if s.len==0 then 0 else s[0]
fn raw(s:Bytes,k:usize)->u8 = s[k]
fn main()->Unit = print_num(widen(head("abc")))
"""
        for local in (True, False):
            code, checked = self.prepare(source, no_z3=local)
            rows = {row["name"]: row for row in checked["functions"]}
            self.assertEqual(rows["head"]["guarantee"], "safety_only")
            self.assertEqual(rows["raw"]["verification"], "disabled")
            self.assertEqual(checked["checks"]["index"], {"total": 2, "removed": 1})
            self.assertIn(b"SL_AT_PROVEN(v_s,", code)
            self.assertIn(b"at(v_s, v_k)", code)
            _, kept = self.prepare(keep=True, no_z3=local)
            self.assertEqual(kept["checks"]["index"], {"total": 2, "removed": 0})
            self.assertFalse(any(counts["removed"] for counts in kept["checks"].values()))

    def test_handle_reads_are_fresh_and_keep_their_own_checks(self):
        text = """fn bump(xs:Words,n:usize)->usize = {
  let x=word_get(xs,0)
  let safe=n/2+1
  x+safe
}
fn main()->Unit = {
  let xs=words(1)
  print_num(bump(xs,10))
  word_set(xs,0,usize_max())
  print_num(bump(xs,10))
}
"""
        code, report = self.prepare(text)
        self.assertEqual(report["checks"]["overflow"], {"total": 2, "removed": 1})
        self.assertEqual(report["functions"][0]["verification"], "disabled")
        self.assertIn(b"sl_word_get(", code)
        status, output, err = self.compare(text)
        self.assertEqual((status, output), (2, b"6\n"))
        self.assertIn(b"addition overflow", err)
        # A mutable alias can invalidate the first observation.
        alias = """fn read(a b:Buffer)->usize = {
  if buf_size(a)==0 { return 0 }
  buf_clear(b)
  buf_size(a)-1
}
fn main()->Unit = {
  let buf=buffer()
  buf_push(buf,1)
  print_num(read(buf,buf))
}
"""
        _, report = self.prepare(alias)
        self.assertEqual(report["checks"]["overflow"], {"total": 1, "removed": 0})
        status, _, err = self.compare(alias)
        self.assertEqual(status, 2)
        self.assertIn(b"subtraction", err)

    def test_record_write_keeps_the_slot_check_and_proves_the_later_read(self):
        text = """type Row = {x:u8,y:u8}
fn put(mut rows:Vec[Row],i:usize)->usize = {
  rows[i].x=1
  widen(rows[i].x)+1
}
fn main()->Unit = {
  let mut rows=Vec[Row]()
  rows.push(Row(2,3))
  print_num(put(mut rows,0))
  print_num(put(mut rows,1))
}
"""
        code, report = self.prepare(text)
        self.assertIn(b"SL_VEC_SLOT(", code)
        self.assertIn(b"SL_VEC_AT_PROVEN(", code)
        self.assertEqual(report["checks"]["index"], {"total": 1, "removed": 1})
        status, output, err = self.compare(text)
        self.assertEqual((status, output), (2, b"2\n"))
        self.assertIn(b"vector index out of range", err)

    def test_per_check_partial_elision_and_sequence_point_soundness(self):
        # One safe check (a/2 + 1) is elided while an overflowing check (b + 1) is kept and still traps.
        text = """fn mixed(a b:u8)->u8 = {
  let safe=a/2+1
  let risky=b+1
  if safe<100 then safe+1 else risky
}
""" + self.calls("mixed(10,20)", "mixed(250,255)")
        code, report = self.prepare(text)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        self.assertEqual(rows["mixed"]["arithmetic"], {"sites": 2, "kept": 1, "overflow_checks": "partial"})
        self.assertEqual(self.compare(text)[:2], (2, b"7\n"))
        self.assertIn(b"addition overflow", self.compare(text)[2])

        # Surviving statement-level check guards subsequent code.
        seq = """fn chained(x:u8)->u8 = {
  let y=x+2
  let z=x+1
  if y>z then z else 0
}
""" + self.calls("chained(10)", "chained(254)")
        _, report = self.prepare(seq)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        # x+2 is kept (traps on 254/255); x+1 is proved from the surviving statement check on x+2.
        self.assertEqual(rows["chained"]["arithmetic"], {"sites": 1, "kept": 1, "overflow_checks": "partial"})
        self.assertEqual(self.compare(seq)[:2], (2, b"11\n"))
        self.assertIn(b"addition overflow", self.compare(seq)[2])

        # CRITICAL C11 soundness: unsequenced sibling operands in one expression must NOT assume each other's checks!
        # In (x+2) + (10 / (x+1)), C may evaluate the right operand first; eliding x+1 would turn overflow into div-by-zero!
        unseq = """fn pair_sum(x:u8)->u8 = (x+2)+(10/(x+1))
fn inc(x:u8)->u8 = x+1
fn call_unseq(x:u8)->u8 = inc(x)+(x+1)
""" + self.calls("pair_sum(255)", "call_unseq(255)")
        code, report = self.prepare(unseq)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        # Both inner x+2 and x+1 in pair_sum MUST remain checked (only the outer sum is provably <= 255 after both finish).
        self.assertIn(b"slop_int_u8_add(v_x, ((uint8_t){2}))", code)
        self.assertEqual(code.count(b"slop_int_u8_add(v_x, ((uint8_t){1}))"), 3)
        self.assertEqual(rows["call_unseq"]["arithmetic"]["overflow_checks"], "kept")
        self.assertEqual(self.compare(unseq)[0], 2)

    def test_houdini_mut_alloc_summaries_and_soundness_guards(self):
        # Houdini + mut state + Union-tag callee summary + Vec[Record] + Result[Unit, E]
        text = """type Tok = Word | End
type Pair = {k:u32,v:u32}
type Bad = Oops
fn step(src:Bytes,mut at:usize)->Result[Tok,Bad] = {
  if at<src.len {
    at=at+1
    return Ok(Word)
  }
  Ok(End)
}
fn scan(src:Bytes)->Result[usize,Bad] = {
  let mut at=0
  let mut n=0
  while true decreases src.len-at {
    match step(src,mut at)? {
      Word => { n=n+1 },
      End => { break }
    }
  }
  Ok(n)
}
fn fill(n:usize)->Vec[Pair] = {
  let mut out=Vec[Pair]()
  for i in 0..n { out.push(Pair(u32(i),u32(i))) }
  move(out)
}
fn check_ok(in ps:[Pair])->Result[Unit,Bad] = {
  if ps.len==0 { return Err(Oops) }
  let last=ps[ps.len-1]
  if last.k==0 then Ok() else Ok()
}
""" + """fn main()->Unit = {
  let ps=fill(3)
  let r=match scan("abc") { Ok(n) => n, Err(e) => 99 }
  let u=match check_ok(ps) { Ok => 1, Err(e) => 0 }
  print_num(r+u)
}
"""
        code, report = self.prepare(text)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        self.assertEqual(rows["step"]["verification"], "source")
        self.assertEqual(rows["scan"]["verification"], "source")
        self.assertEqual(rows["scan"]["arithmetic"]["overflow_checks"], "removed")
        self.assertEqual(rows["check_ok"]["arithmetic"]["overflow_checks"], "removed")
        # Both `while` progress check in `scan` and `ps.len-1` in `check_ok` dropped.
        self.assertNotIn(b"progress(", code)
        self.assertEqual(self.compare(text), (0, b"4\n", b""))

        # A guard can undo the body's progress. Keep the comparison on
        # re-entry and the arithmetic check on the false-test path.
        undo = """fn reset(mut k:usize)->Bool = {
  k=0
  true
}
fn spin(n:usize,x:u8)->u8 = {
  let mut k=0
  while reset(mut k) && k<n decreases n-k { k=k+1 }
  x+1
}
""" + SHOW.format("widen(spin(0,255))")
        code, report = self.prepare(undo)
        self.assertIn(b"progress(", code)
        self.assertIn(b"slop_int_u8_add(v_x, ((uint8_t){1}))", code)
        status, out, error = self.compare(undo)
        self.assertEqual((status, out), (2, b""))
        self.assertIn(b"addition overflow", error)

        status, out, error = self.compare(undo.replace("spin(0,255)", "spin(3,255)"))
        self.assertEqual((status, out), (2, b""))
        self.assertIn(b"loop measure did not decrease", error)

        # CRITICAL: A failed `prove` statement must NEVER be assumed by SafetyCheck!
        bad_prove = """fn lie(x:u8)->u8 = {
  prove x<10
  x+1
}
""" + SHOW.format("widen(lie(255))")
        code, report = self.prepare(bad_prove)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        self.assertEqual(rows["lie"]["arithmetic"]["overflow_checks"], "kept")
        self.assertEqual(self.compare(bad_prove)[0], 2)
        self.assertIn(b"addition overflow", self.compare(bad_prove)[2])

        # CRITICAL: Callee summary relying on a private `where` record rule is invalidated by settle when a builder is unproved!
        bad_rule = """type Digit = private {n:u8} where n<10
fn make_bad(n:u8)->Digit = Digit(n)
fn read_digit(d:Digit)->u8 = d.n
fn use_digit(n:u8)->u8 = read_digit(make_bad(n))+200
""" + SHOW.format("widen(use_digit(200))")
        code, report = self.prepare(bad_rule)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        self.assertEqual(rows["use_digit"]["arithmetic"]["overflow_checks"], "kept")
        self.assertEqual(self.compare(bad_rule)[0], 2)
        self.assertIn(b"addition overflow", self.compare(bad_rule)[2])

        # CRITICAL: Determinism across PYTHONHASHSEED=0..3 with Houdini + summaries + partial elision.
        self.source.write_text(text)
        reports = set()
        self.env["PYTHON"] = builds.open_python(self.work)
        for seed in range(4):
            self.env["PYTHONHASHSEED"] = str(seed)
            reports.add(self.call("check", "--partial", "--json", self.source).stdout)
        self.assertEqual(len(reports), 1)

        # CRITICAL (review Finding #1): Ill-formed handwritten loop invariant (div-by-0 / OOB / byte out-of-range)
        # must NOT be accepted by Houdini or promoted to `verification: "source"`.
        for bad_inv in (
            """fn bad_div(x y k:usize)->usize = {
  let mut i=0
  while i<k invariant x/y==x/y && i<=k decreases k-i { i=i+1 }
  i
}
""" + SHOW.format("bad_div(4,2,3)"),
            """fn bad_oob(in a:[u8],k:usize)->usize = {
  let mut i=0
  while i<k invariant (a.len==0 ==> a[0]<256) && i<=k decreases k-i { i=i+1 }
  i
}
""" + SHOW.format('bad_oob("",0)'),
            """fn bad_byte(x k:usize)->usize = {
  let mut i=0
  while i<k invariant byte(x).len==1 && i<=k decreases k-i { i=i+1 }
  i
}
""" + SHOW.format("bad_byte(65,2)"),
        ):
            with self.subTest(bad_inv=bad_inv.splitlines()[0]):
                _, rep = self.prepare(bad_inv)
                fn_row = next(r for r in rep["functions"] if r["file"] == str(self.source) and r["name"] != "main")
                self.assertEqual(fn_row["verification"], "disabled")

        # CRITICAL (review Finding #2): Transitive Vec-using callee summary propagates storage metadata & _Static_assert.
        trans_vec = """fn bump(mut a:usize)->Unit = {
  let mut v=Vec[u8]()
  v.push(1)
  if a<v.len { a=a+1 }
}
fn caller(a:usize)->usize = {
  let mut x=a
  bump(mut x)
  x-a
}
""" + SHOW.format("caller(0)")
        code, rep = self.prepare(trans_vec)
        self.assertEqual(rep["storage"], {"runtime_helpers_sha256": prove_vector.HELPERS})
        self.assertIn(b"PTRDIFF_MAX == SIZE_MAX/2", code)
        self.assertEqual(self.compare(trans_vec), (0, b"1\n", b""))

    def test_proven_bounds_slice_set_pop_divrem_and_bitwise_and(self):
        # Proved index, slice, set, pop, variable div/rem, symbolic unsigned &, and Bytes.len <= PTRDIFF_MAX.
        text = """fn scan_and_slice(s:Bytes,w:usize)->usize = {
  if w==0 || s.len==0 || s.len%w!=0 { return 0 }
  let mut i=0
  let mut total=0
  while i<s.len decreases s.len-i {
    let b=s[i]
    let sub=s[0..i+1]
    total=total+usize(b)+sub.len+(i%w)+(i/w)
    i=i+1
  }
  total
}
fn first_item(in xs:[u32])->u32 = if xs.len>0 then xs[0] else 0
fn vec_ops(mut v:Vec[u32],k:usize)->u32 = {
  if v.len<2 { return 0 }
  let mask=v.len-1
  let idx=k&mask
  let x=v[idx]
  v.set(idx,x +% 1)
  let first=first_item(v[0..v.len-1])
  let last=v.pop()
  first +% last
}
fn main()->Unit = {
  let mut v=Vec[u32]()
  v.push(10)
  v.push(20)
  let a=scan_and_slice("abcd",2)
  let b=usize(vec_ops(mut v,7))
  print_num(a+b)
}
"""
        code, report = self.prepare(text)
        self.assertIn(b"SL_AT_PROVEN(v_s, v_i)", code)
        self.assertIn(b"slop_slice_proven(v_s,", code)
        self.assertIn(b"sl_rem_proven(", code)
        self.assertIn(b"sl_div_proven(", code)
        self.assertIn(b"SL_VEC_AT_PROVEN(uint32_t,", code)
        self.assertIn(b"SL_VEC_SET_PLAIN_PROVEN(uint32_t,", code)
        self.assertIn(b"slop_vec_slice_proven(", code)
        self.assertIn(b"SL_VEC_POP_PROVEN(uint32_t,", code)
        self.assertIn(b"PTRDIFF_MAX == SIZE_MAX/2", code)
        # --keep-checks keeps all original checked helpers untouched.
        kept, _ = self.prepare(text, keep=True)
        for token in (b"SL_VEC_AT_PROVEN", b"SL_VEC_SET_PLAIN_PROVEN", b"SL_VEC_POP_PROVEN",
                      b"slop_slice_proven", b"slop_vec_slice_proven", b"sl_div_proven", b"sl_rem_proven"):
            self.assertNotIn(token, kept)
        self.assertEqual(self.compare(text), (0, b"439\n", b""))

        # Bytes-only function (no Vec) relying on Bytes.len <= PTRDIFF_MAX still emits PTRDIFF_MAX _Static_assert.
        bytes_only = "fn plus_one(s:Bytes)->usize = s.len+1\n" + SHOW.format('plus_one("hi")')
        code, _ = self.prepare(bytes_only)
        self.assertIn(b"PTRDIFF_MAX == SIZE_MAX/2", code)
        self.assertEqual(self.compare(bytes_only), (0, b"3\n", b""))

        # Unproved OOB / empty-pop / div-by-zero checks MUST stay and trap identically.
        for prog, msg in (
            ("fn bad_idx(s:Bytes,i:usize)->u8 = s[i]\n" + SHOW.format('widen(bad_idx("a",5))'), b"index out of range"),
            ("fn bad_pop(mut v:Vec[u32])->u32 = v.pop()\nfn main()->Unit = { let mut v=Vec[u32]()\n print_num(usize(bad_pop(mut v))) }\n",
             b"pop from empty vector"),
            ("fn bad_div(a b:usize)->usize = a/b\n" + SHOW.format("bad_div(5,0)"), b"division by zero"),
        ):
            with self.subTest(msg=msg):
                status, _, err = self.compare(prog)
                self.assertEqual(status, 2)
                self.assertIn(msg, err)

    def test_pass2_private_callee_entry_facts_and_soundness_guards(self):
        # Positive: closed helper called only with proven bounds elides its arithmetic and index checks.
        good = """fn matches(text needle:Bytes,at:usize)->Bool = {
  for i in 0..needle.len {
    if text[at+i]!=needle[i] { return false }
  }
  true
}
fn find_first(text needle:Bytes)->usize = {
  if needle.len==0 { return 0 }
  let mut at=0
  while at+needle.len<=text.len decreases text.len-at {
    if matches(text,needle,at) { return at+1 }
    at=at+1
  }
  0
}
""" + SHOW.format('find_first("hello world","world")')
        code, _ = self.prepare(good)
        m_start = code.index(b"slop_body_0_matches(")
        m_end = code.index(b"\n}\n", m_start)
        m_body = code[m_start:m_end]
        self.assertIn(b"SL_AT_PROVEN(v_text,", m_body)
        self.assertNotIn(b"at(v_text,", m_body)
        self.assertEqual(self.compare(good), (0, b"7\n", b""))

        # Negative #1: an extra unproved caller in main (has io) drops Pass-2 entry facts; OOB call still traps!
        extra_caller = good.replace(
            'find_first("hello world","world")',
            'find_first("hello world","world") + (if matches("a","abc",10) then 1 else 0)')
        code, _ = self.prepare(extra_caller)
        m_start = code.index(b"slop_body_0_matches(")
        m_end = code.index(b"\n}\n", m_start)
        self.assertIn(b"at(v_text,", code[m_start:m_end])
        status, _, err = self.compare(extra_caller)
        self.assertEqual(status, 2)
        self.assertIn(b"index out of range", err)

        # Negative #2: a stored function reference blocks Pass-2 entry facts.
        stored = """type Matcher = static fn(Bytes,Bytes,usize)->Bool !{}
fn matches(text needle:Bytes,at:usize)->Bool = {
  for i in 0..needle.len {
    if text[at+i]!=needle[i] { return false }
  }
  true
}
fn find_first(text needle:Bytes)->usize = {
  if needle.len==0 { return 0 }
  if needle.len<=text.len && matches(text,needle,0) then 1 else 0
}
fn main()->Unit = {
  let f:Matcher=matches
  print_num(find_first("ab","a") + (if f("a","abc",9) then 1 else 0))
}
"""
        code, _ = self.prepare(stored)
        m_start = code.index(b"slop_body_0_matches(")
        m_end = code.index(b"\n}\n", m_start)
        self.assertIn(b"at(v_text,", code[m_start:m_end])
        status, _, err = self.compare(stored)
        self.assertEqual(status, 2)
        self.assertIn(b"index out of range", err)

        # Negative #3: a broken private `where` rule invalidates caller and transitively invalidates callee's Pass-2!
        bad_where = """type Small = private {n:usize} where n<2
fn make_bad(n:usize)->Small = Small(n)
fn pick(s:Bytes,i:usize)->u8 = s[i]
fn call_pick(s:Bytes,n:usize)->u8 = {
  if s.len<2 { return 0 }
  let sm=make_bad(n)
  pick(s,sm.n)
}
""" + SHOW.format('widen(call_pick("ab",99))')
        code, _ = self.prepare(bad_where)
        p_start = code.index(b"slop_body_0_pick(")
        p_end = code.index(b"\n}\n", p_start)
        self.assertIn(b"at(v_s,", code[p_start:p_end])
        status, _, err = self.compare(bad_where)
        self.assertEqual(status, 2)
        self.assertIn(b"index out of range", err)

        # Positive #4: caller with Vec proving entry fact for Vec-free callee propagates report["storage"].
        vec_witness = """fn read_at(s:Bytes,i:usize)->u8 = s[i]
fn drive(s:Bytes)->u8 = {
  let mut v=Vec[u8]()
  v.push(1)
  if s.len>0 then read_at(s,0) else v[0]
}
""" + SHOW.format('widen(drive("Z"))')
        code, rep = self.prepare(vec_witness)
        self.assertEqual(rep["storage"], {"runtime_helpers_sha256": prove_vector.HELPERS})
        self.assertIn(b"PTRDIFF_MAX == SIZE_MAX/2", code)
        self.assertEqual(self.compare(vec_witness), (0, b"90\n", b""))

    def test_plain_vs_owning_vector_set_and_clear(self):
        # Plain Vec[u32] uses SL_VEC_SET_PLAIN / slop_vec_reset_plain; owning vectors MUST keep drop_item helpers.
        plain = """fn main()->Unit = {
  let mut v=Vec[u32]()
  v.push(1)
  v.set(0,2)
  let x=v[0]
  v.clear()
  print_num(usize(x)+v.len)
}
"""
        code, _ = self.prepare(plain)
        self.assertIn(b"SL_VEC_SET_PLAIN(", code)
        self.assertIn(b"slop_vec_reset_plain(", code)
        self.assertEqual(self.compare(plain), (0, b"2\n", b""))

        owning = """type Box = {items:Vec[u8]}
type Wrap[T] = {inner:T}
fn main()->Unit = {
  let mut a=Vec[Vec[u8]]()
  let mut x=Vec[u8]()
  x.push(1)
  a.push(move(x))
  let mut y=Vec[u8]()
  y.push(7)
  a.set(0,move(y))
  let mut b=Vec[Box]()
  let mut z=Vec[u8]()
  z.push(3)
  b.push(Box(move(z)))
  let mut w=Vec[u8]()
  w.push(8)
  b.set(0,Box(move(w)))
  let mut c=Vec[Wrap[Vec[u8]]]()
  let mut p=Vec[u8]()
  p.push(4)
  c.push(Wrap(move(p)))
  let mut q=Vec[u8]()
  q.push(9)
  c.set(0,Wrap(move(q)))
  let s=usize(a[0][0])+usize(b[0].items[0])+usize(c[0].inner[0])
  a.clear()
  b.clear()
  c.clear()
  print_num(s)
}
"""
        code, _ = self.prepare(owning)
        self.assertNotIn(b"SL_VEC_SET_PLAIN", code)
        self.assertNotIn(b"slop_vec_reset_plain", code)
        self.assertEqual(self.compare(owning), (0, b"24\n", b""))

    def test_handle_reads_stay_fresh_and_keep_helper_checks(self):
        text = """fn bump(xs:Words)->usize = {
  let n=word_len(xs)
  if n<10 then n+1 else 0
}
fn clash(xs:Words)->usize = {
  let a=word_get(xs,0)
  let b=word_get(xs,0)
  a+b
}
fn main()->Unit = {
  let xs=words(1)
  word_set(xs,0,usize_max())
  print_num(bump(xs))
  print_num(clash(xs))
}
"""
        code, report = self.prepare(text)
        self.assertIn(b"sl_word_get(", code)
        self.assertIn(b"word_len", code)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        self.assertEqual(rows["bump"]["arithmetic"]["overflow_checks"], "removed")
        self.assertEqual(rows["clash"]["arithmetic"]["overflow_checks"], "kept")
        status, out, err = self.compare(text)
        self.assertEqual((status, out), (2, b"2\n"))
        self.assertIn(b"addition overflow", err)

    def test_writable_slice_bounds_and_disjoint_loans(self):
        good = """fn fill(mut xs:[u8],x:u8)->Unit = {
  for i in 0..xs.len { xs.set(i,x) }
}
fn paint(mut v:Vec[u8])->Unit = {
  let mid=v.len/2
  fill(mut v[0..mid],1)
  fill(mut v[mid..v.len],2)
}
fn main()->Unit = {
  let mut v=Vec[u8]()
  v.push(0)
  v.push(0)
  v.push(0)
  v.push(0)
  paint(mut v)
  print_num(usize(v[0])+usize(v[3]))
}
"""
        code, report = self.prepare(good)
        self.assertIn(b"SL_SLICE_SET_PROVEN(", code)
        self.assertEqual(self.compare(good), (0, b"3\n", b""))
        kept, _ = self.prepare(good, keep=True)
        self.assertNotIn(b"SL_SLICE_SET_PROVEN(", kept)

        bad = """fn put(mut xs:[u8],i:usize)->Unit = { xs.set(i,1) }
fn main()->Unit = {
  let mut v=Vec[u8]()
  v.push(0)
  put(mut v,1)
}
"""
        status, _, err = self.compare(bad)
        self.assertEqual(status, 2)
        self.assertIn(b"index out of range", err)

        requires = """fn grow(mut xs:[u8],n:u8)->u8 requires n<200 ensures out==n+1 = n+1
fn main()->Unit = {
  let mut v=Vec[u8]()
  v.push(1)
  print_num(widen(grow(mut v,255)))
}
"""
        self.assertEqual(self.states(requires)["grow"], "unproved_call")
        status, _, err = self.compare(requires)
        self.assertEqual(status, 2)
        self.assertIn(b"addition overflow", err)

    def test_closed_recursive_scc_keeps_unproved_checks(self):
        good = """fn down(n:usize)->usize = if n==0 then 0 else down(n-1)
""" + SHOW.format("down(3)")
        code, report = self.prepare(good)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        self.assertEqual(rows["down"]["arithmetic"]["overflow_checks"], "removed")
        self.assertEqual(self.compare(good), (0, b"0\n", b""))
        kept, kept_report = self.prepare(good, keep=True)
        self.assertFalse(any(counts["removed"] for counts in kept_report["checks"].values()))

        boom = """fn boom(n:u8)->u8 = boom(n+1)
""" + SHOW.format("widen(boom(255))")
        code, report = self.prepare(boom)
        rows = {row["name"]: row for row in report["functions"] if row["file"] == str(self.source)}
        self.assertEqual(rows["boom"]["arithmetic"]["overflow_checks"], "kept")
        self.assertEqual(self.compare(boom)[0], 2)
        self.assertIn(b"addition overflow", self.compare(boom)[2])

        # Recursion stack guards stay. --keep-checks restores every dropped check.
        self.assertNotIn(b"SL_AT_PROVEN", self.prepare(boom, keep=True)[0])


if __name__ == "__main__":
    unittest.main()
