"""A build that proves what it can must keep every check that code without a proof could still need."""

from collections import defaultdict
import ctypes
import json
from pathlib import Path
import random
import shutil
import signal
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lab import certificates, module_proofs, partial_proofs as partial, prove_vector, test_module_proofs as module_tests
from lab import test_policy as policy, test_verified as builds, verified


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
        removed = {name for name, row in rows.items() if row.get("arithmetic", {}).get("overflow_checks") == "removed"}
        dropped, _ = self.unchecked(code.decode())
        self.assertEqual({name.removeprefix("0_") for name in dropped if name.startswith(("0_", "main"))}, removed)
        return rows

    def states(self, text, **options):
        """Summarize each function except main. Were its checks removed or kept, or why does it have no proof?"""
        rows = self.prove(text, **options)
        self.assertEqual(rows.pop("main")["verification"], "disabled")
        result = {}
        for name, row in rows.items():
            result[name] = (row["reason"]["code"] if "reason" in row
                            else row.get("arithmetic", {}).get("overflow_checks", "proved"))
        return result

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
        self.assertEqual(rows["count"]["arithmetic"], {"sites": 1, "overflow_checks": "removed"})
        self.assertEqual(rows["twice"]["arithmetic"], {"sites": 1, "overflow_checks": "kept"})

        # Everything else in the C stays the same.
        original = module_proofs.application(str(builds.COMPILER), self.source, None, builds.ROOT/"std")["candidate_c"]
        code, report = self.prepare()
        self.assertNotIn(original, code.decode())
        self.assertTrue(module_tests.CHANGE.sub("", code.decode()).startswith(original + "\n_Static_assert("))
        self.assertEqual(report["arithmetic"], {"sites": 3, "overflow_checks": "removed", "total": 5})
        kept, report = self.prepare(keep=True)
        self.assertTrue(kept.decode().startswith(original + "\n_Static_assert("))
        self.assertEqual(report["arithmetic"], {"sites": 5, "overflow_checks": "kept", "total": 5})

        lines = self.work / "lines.txt"
        lines.write_text("a\nb\n")
        built = self.call("build", "--partial", self.source, "--std-root", builds.ROOT/"std", "-o", self.output)
        self.assertEqual(subprocess.run([self.output, lines], capture_output=True, timeout=5).stdout, b"4\n")
        text = built.stdout.decode()
        first, files, *rest = text.splitlines()
        self.assertEqual(first, f"Partial verification (--partial) · 3 of {len(report['functions'])} functions proved · "
                                "3 of 5 overflow checks removed")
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
        self.assertIn(b"step keeps 1 overflow check because main calls it without a proof of its requires clause\n", built)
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
        self.assertEqual(rows["sum"]["reason"]["message"], "go calls it without a proof of its requires clause")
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
            proofs = {name: partial.Proof({}, some(functions, few) - {name}, some(records, few), "", False)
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
                         dict(count="removed", width="removed", half="removed", both="proved"))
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

    def test_contracts_with_bit_operations_wait(self):
        text = """fn low(n:u8)->u8 ensures out==n&15 = n&15
fn mask(n:u8)->u8 ensures out<=16 = (n&15)+1
fn mixed(n:u8)->u8 ensures out<=16 = { prove n&15<=15
  (n&15)+1 }
fn user(n:u8)->u8 ensures out<=255 = if low(n)<200 then low(n)+1 else 0
"""
        self.assertEqual(self.states(text + SHOW.format("widen(mask(low(9))+mixed(1)+user(1))")),
                         dict(low="unsupported_contract", mask="removed", mixed="unsupported_contract",
                              user="out_of_range"))
        text = """type Even = private {n:u8} where n&1==0
fn half(e:Even)->u8 ensures out<=127 = e.n/2
fn flip(n:u8)->u8 ensures out==~n = ~n
fn shift(n:u8)->u8 ensures out==n<<1 = n<<1
"""
        self.assertEqual(self.states(text + SHOW.format("widen(half(Even(4)))+widen(flip(1))+widen(shift(1))")),
                         dict.fromkeys(("half", "flip", "shift"), "unsupported_contract"))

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
        code, report = self.prepare()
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
            _, reasons = partial.prove(partial.Tree(app))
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
        self.env["PYTHONIOENCODING"] = "ascii"
        self.assertIn(b"functions proved | 1 of 1 ", self.call("check", "--partial", self.source).stdout)
        del self.env["PYTHONIOENCODING"]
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
        def edit(tree, **options):
            result = prove(tree, **options)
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
        self.assertIn("2 of 6 functions proved · 10 of 10 overflow checks removed\n", built)
        self.assertIn("differences.slop · in_block, differences\n", built)
        a, b = self.work / "a", self.work / "b"
        a.write_bytes(bytes(1000))
        b.write_bytes(bytes(500) + bytes([1]) * 517)
        ran = subprocess.run([self.output, a, b], capture_output=True, timeout=5)
        self.assertEqual((ran.returncode, ran.stdout), (1, b"517\n"))


if __name__ == "__main__":
    unittest.main()
