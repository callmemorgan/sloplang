"""Contracts that use a function that calls itself.

The programs are in definition_programs.txt. Both routes have to prove or refuse each of them.
"""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab import baseline, certificates, proof_cache, test_verified as builds, verified
from lab.focus_proof import Failure


PROGRAMS = {name: (expected, text) for name, expected, text in re.findall(
    r"(?ms)^=== (\w+) (proves|fails)\n(.*?)(?=^===|\Z)", Path(__file__).with_name("definition_programs.txt").read_text())}
YES = """fn yes(in votes:[u8])->usize
  decreases votes.len
= if votes.len==0 then 0 else yes(votes[0..votes.len-1])+(if votes[votes.len-1]==1 then 1 else 0)
"""
QUORUM = """pub fn quorum(in votes:[u8],need:u32)->Bool
  ensures out==(yes(votes)>=need)
= {
  let mut n=0
  for i in 0..votes.len
    invariant n==yes(votes[0..i]) {
    if votes[i]==1 { n=n+1 }
  }
  n>=usize(need)
}
"""
MAIN = """fn main()->usize
  ensures out==7
= {
  let mut v=Vec[u16]()
  v.push(1)
  v.push(0)
  v.push(1)
  if quorum(v,2) then 7 else 0
}
"""
# What a refusal has to say. The other programs only have to fail.
MESSAGES = {
    "a_loop": ("recursive_decrease", "a recursive call must decrease the measure"),
    "a_self": ("unsupported_proof", "f cannot use itself in its own contract. Its body already says what it means, so "
               "remove this clause. To promise more, write a lemma"),
    "a_801": ("empty_domain", "no input meets the precondition"),
    "empty_all": ("unknown", "found no short input that meets the precondition"),
    "empty_all_index": ("unknown", "found no short input that meets the precondition"),
    "vacuous1": ("vacuous_postcondition", "this contract permits every well-typed output"),
    "forgot": ("unsupported_proof", "yes calls itself and a contract uses it. Add decreases with the number that gets "
               "smaller, such as decreases n"),
    "nolimit": ("out_of_range", "operation can leave the u64 range. total fits u64 while n<=4294967297. Add requires "
                "n<=4294967297 or a smaller limit. If the result may stop at 18446744073709551615, write +| here and in "
                "the code that computes it"),
    "double_up": ("out_of_range", "operation can leave the u64 range. If the result has a limit, promise it, as in ensures "
                  "out<=100*n. If it may stop at 18446744073709551615, write *| here and in the code that computes it"),
    "limit32": ("out_of_range", "operation can leave the u32 range. Give total a wider result type such as u64"),
    "k_mutual": ("unsupported_proof", "even and odd define each other. Write one function that calls only itself"),
    "k_front": ("unsupported_proof", "yes takes the first element off votes. Take the last one off, as in "
                "yes(votes[0..votes.len-1]). Then a loop from the front can prove it"),
    "shape": ("contract_type", "expected all(lo,hi,|i| condition)"),
    "runs": ("recursion_limit", "yes needs an initial rank below 512 for this target. Compute it with a loop in a second "
             "function that promises out==yes(..)"),
    "trap_measure": ("unsupported_proof", "f cannot use itself in its own contract. Make its body say what it means, as in "
                     "if n==0 then 0 else f(n-1)+1. Then move this code to a second function that promises out==f(..)"),
    "startbind": ("unsupported_proof", "cannot prove total of a slice that starts at an index of all(..) in this profile"),
    "hidden": ("postcondition", "cannot prove this, but found no real case against it. Every one that Slop tried breaks a "
               "requires clause. A fact about a function in that clause is missing"),
    "wide1": ("contract_range", "argument n to up may be outside usize"),
}

# Their certificates need more steps than the search has.
ONLY_Z3 = {"steady1", "depths"}


class Prover(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop definitions "))).resolve()

    def command(self, source, name="main.slop", target=None):
        path = self.work/name
        path.write_text(source)
        subject = re.search(r"(?m)^pub fn (\w+)", source)[1]
        return verified.command_for(builds.COMPILER, builds.ROOT, path, self.work, builds.ROOT/"std", target, subject=subject)

    def prove(self, source, *, no_z3=False, target=None, **options):
        evidence = certificates.Evidence(no_z3=True) if no_z3 else None
        return verified.prove_unit(self.command(source, target=target), library=True, evidence=evidence, **options)

    def refuse(self, source, code=None, **options):
        with self.assertRaises(Failure) as caught:
            self.prove(source, **options)
        if code:
            self.assertEqual(caught.exception.fields["code"], code, caught.exception)
        return caught.exception

    def slop(self, *arguments, status=0):
        result = subprocess.run([builds.SLOP, *arguments], capture_output=True, timeout=120, cwd=self.work, text=True,
                                env=dict(builds.os.environ, SLOPC=str(builds.COMPILER), PYTHON=sys.executable,
                                         TMPDIR=str(self.work)))
        self.assertEqual(result.returncode, status, (arguments, result.stdout[-800:], result.stderr[-800:]))
        return result.stdout if status == 0 else result.stderr


class Definitions(Prover):
    def programs(self, expected):
        for name, (kind, source) in PROGRAMS.items():
            if kind == expected:
                yield name, source

    def test_z3_proves_the_programs_and_the_kernel_replays_them(self):
        for name, source in self.programs("proves"):
            with self.subTest(program=name):
                if name in ONLY_Z3:
                    self.prove(source)
                    continue
                evidence = certificates.Evidence()
                command = self.command(source)
                report = verified.prove_unit(command, library=True, evidence=evidence)[1]
                again = verified.prove_unit(command, library=True, evidence=certificates.Evidence(evidence.serialize()))[1]
                self.assertEqual(again["functions"], report["functions"])

    def test_the_search_without_z3_proves_the_programs(self):
        for name, source in self.programs("proves"):
            if name not in ONLY_Z3:
                with self.subTest(program=name):
                    evidence = certificates.Evidence(no_z3=True)
                    command = self.command(source)
                    verified.prove_unit(command, library=True, evidence=evidence)
                    verified.prove_unit(command, library=True, evidence=certificates.Evidence(evidence.serialize()))

    def test_both_routes_refuse_what_is_wrong_or_left_out(self):
        for name, source in self.programs("fails"):
            for no_z3 in (False, True):
                with self.subTest(program=name, no_z3=no_z3):
                    code, message = MESSAGES.get(name, (None, None))
                    failure = self.refuse(source, code, no_z3=no_z3)
                    if message:
                        self.assertEqual(str(failure), message)
                    # A crash or a full disk is no refusal.
                    self.assertIn("function", failure.fields)

    def test_nested_quantifiers_keep_the_order_of_their_indices(self):
        source = """fn size(n:usize)->usize
  decreases n
= if n==0 then 0 else size(n-1)
pub fn check()->Bool
  ensures out && size(0)==0 && !all(0,2,|i| !all(0,2,|j| i==j))
= true
"""
        # There is no i equal to every j in [0,2).
        for no_z3 in (False, True):
            self.refuse(source, "postcondition", no_z3=no_z3)

    def test_equal_prefixes_need_compatible_lengths(self):
        source = """fn first(in xs:[u8],n:usize)->u8
  requires xs.len>0 && xs[0]==xs.len
  decreases n
= if n==0 then xs[0] else first(xs,n-1)
pub fn same(in a b:[u8])->Bool
  requires a.len==1 && b.len==2 && a[0]==1 && b[0]==2
  ensures out==(first(a,0)==first(b,0))
= true
"""
        for no_z3 in (False, True):
            self.refuse(source, "postcondition", no_z3=no_z3)

    def test_definition_with_a_return_has_no_callers_streams(self):
        source = """fn keep(n:usize)->usize
  decreases n
= {
 if n==0 { return 1 }
 keep(n-1)
}
pub fn show()->usize !{io}
  ensures stdout=="x" && out==keep(1)
= {
 print_bytes("x")
 1
}
"""
        for no_z3 in (False, True):
            self.prove(source, no_z3=no_z3)

    def test_negation_in_a_definition_has_an_overflow_diagnostic(self):
        source = """fn neg(n:usize,x:i32)->i32
  decreases n
= if n==0 then -x else neg(n-1,x)
pub fn value(x:i32)->i32 ensures out==neg(0,x) = 0
"""
        for no_z3 in (False, True):
            self.refuse(source, "out_of_range", no_z3=no_z3)

    def test_too_long_to_compute_is_not_a_confirmed_example(self):
        for no_z3 in (False, True):
            failure = self.refuse(PROGRAMS["runs"][1], "recursion_limit", no_z3=no_z3)
            self.assertNotIn("inputs", failure.fields)
            self.assertIn("evaluating a recursive call", failure.fields["detail"])

    def test_a_private_copy_cannot_stand_in_for_a_public_definition(self):
        source = """pub fn count(n:usize)->usize
  requires n<10
  decreases n
= if n==0 then 0 else count(n-1)+1
"""
        old = source+"pub fn use_count()->usize ensures out==count(2) = 2\n"
        new = (source.replace("+1", "+2")+source.replace("pub fn count", "fn copy").replace("count(n-1)", "copy(n-1)")+
               "pub fn use_count()->usize ensures out==copy(2) && out>count(0) = 2\n")
        for no_z3 in (False, True):
            row = self.compare(old, old, no_z3)["functions"][0]
            self.assertNotIn("warning", row)
            with self.assertRaises(Failure) as caught:
                self.compare(old, new, no_z3)
            self.assertEqual(caught.exception.fields["code"], "changed_definition")

    def test_a_definition_can_use_an_equation_in_its_precondition(self):
        source = """fn small(n:usize)->Bool ensures out==(n<10) = n<10
fn count(n:usize)->usize
  requires small(n)
  decreases n
= if n==0 then 0 else count(n-1)+1
pub fn two()->usize ensures out==count(2) = 2
"""
        for no_z3 in (False, True):
            self.compare(source, source, no_z3)

    def test_a_baseline_probe_keeps_the_new_record_invariant(self):
        source = """pub type Size = private {n:u8} where n<20
fn zero(n:usize)->usize
  decreases n
= if n==0 then 0 else zero(n-1)
pub fn size(s:Size)->u8 requires s.n>9 && zero(0)==0 ensures out==s.n = s.n
"""
        new = source.replace("n<20", "n<10").replace("s.n>9 && ", "")
        for no_z3 in (False, True):
            with self.assertRaises(Failure) as caught:
                self.compare(source, new, no_z3)
            self.assertEqual(caught.exception.fields["code"], "empty_domain")

    def test_growth_uses_the_full_counter_on_wasm32(self):
        # A usize probe on this target cannot meet the precondition.
        source = """fn step(n:u64)->u64
  requires 4294967296<=n && n<=4294967298
  decreases n
= if n==4294967296 then 0 else if n==4294967297 then 10 else step(n-1)+1
pub fn check()->Bool
  ensures out==(step(4294967297)<=step(4294967296)+1)
= true
"""
        for no_z3 in (False, True):
            self.refuse(source, "postcondition", target="wasm32-wasi", no_z3=no_z3)
            self.prove(source.replace("= true", "= false"), target="wasm32-wasi", no_z3=no_z3)

    def test_rechecking_the_same_program_rebuilds_every_fact(self):
        program = self.prove(YES+QUORUM)[2]
        proofs = []
        for _ in range(2):
            program.evidence = certificates.Evidence()
            program.verify(library=True)
            proofs.append(program.evidence.serialize())
        self.assertEqual(*proofs)
        verified.prove_unit(self.command(YES+QUORUM), library=True, evidence=certificates.Evidence(proofs[0]))

    def test_an_unencodable_optional_question_uses_no_row(self):
        proof = certificates.Evidence()
        command = self.command(YES+QUORUM)
        verified.prove_unit(command, library=True, evidence=proof)
        replay = certificates.Evidence(proof.serialize())
        with patch.object(replay, "question", side_effect=certificates.kernel.Unsupported("too large")):
            self.assertFalse(replay.optional(None, None, (), "witness", self.fail))
        self.assertEqual(replay.count, 0)
        verified.prove_unit(command, library=True, evidence=replay)

    def test_a_recursive_unit_helper_cannot_supply_a_value(self):
        source = """fn walk(n:usize)->Unit decreases n = if n>0 then walk(n-1) else ()
fn count(n:usize)->usize decreases n = {
 walk(n)
 if n==0 then 0 else count(n-1)
}
pub fn two()->usize ensures out==count(2) = 0
"""
        for no_z3 in (False, True):
            error = self.refuse(source, "unsupported_proof", no_z3=no_z3)
            self.assertIn("walk, which returns no value", str(error))

    def test_quantified_counterexamples_need_real_calls(self):
        source = """fn always(n:usize)->Bool decreases n = if n==0 then true else always(n-1)
pub fn check()->Bool
  ensures out==all(0,2,|i| always(i))
= true
"""
        for no_z3 in (False, True):
            error = self.refuse(source, "postcondition", no_z3=no_z3)
            self.assertNotIn("inputs", error.fields)
            self.assertIn("satisfies this postcondition", error.fields["detail"])

    def test_a_definition_works_on_32_bits(self):
        for name in ("quorum1s", "capped1s", "best1", "reverse", "fitsp"):
            for no_z3 in (False, True):
                with self.subTest(program=name, no_z3=no_z3):
                    self.prove(PROGRAMS[name][1], no_z3=no_z3, target="wasm32-wasi")
        # A list there is never long enough to leave u64.
        self.prove(PROGRAMS["nolimit"][1], target="wasm32-wasi")

    def test_the_report_names_the_definition(self):
        source = YES+QUORUM
        report = self.prove(source)[1]
        rows = {row["name"]: row for row in report["functions"]}
        self.assertEqual((rows["yes"]["guarantee"], rows["quorum"]["guarantee"]), ("definition", "contract"))
        self.assertEqual({call["kind"] for call in rows["quorum"]["proof_calls"]}, {"definition"})
        text = verified.describe(report, False)
        self.assertIn(" · 1 definition", text)
        self.assertNotIn("Safety only", text)
        # Its body says what a public one returns, so it needs no ensures clause either.
        public = """pub fn sum(n:usize)->usize
  requires n<=100
  decreases n
= if n==0 then 0 else sum(n-1)+n
pub fn fast(n:usize)->usize
  requires n<=100
  ensures out==%s
= n*(n+1)/2
"""
        self.prove((public % "sum(n)").replace("= n*(n+1)/2", "= sum(n)"))
        self.refuse(public % "n*(n+1)/2", "missing_contract")

    def test_a_body_that_is_no_value(self):
        def message(body, extra=""):
            return str(self.refuse(YES[:YES.index("= if")]+"= "+body+"\n"+extra+QUORUM, "unsupported_proof"))

        text = message("{\n  let mut n=0\n  while n<votes.len decreases votes.len-n { n=n+1 }\n  yes(votes[0..n-1])\n}")
        self.assertEqual(text, "a contract uses yes, which calls itself, so its body has to be one value. This body has a "
                         "variable that changes. Move it to a second function that promises out==yes(..)")
        text = message("if votes.len==0 then 0 else yes(votes[0..votes.len-1])+more(votes[votes.len-1])",
                       "fn more(x:u8)->usize ensures out<=1 = if x==1 then 1 else 0\n")
        self.assertEqual(text, "a contract uses yes, so more needs an ensures clause that says out==.. for the call in the "
                         "body of yes")

    def test_a_failure_shows_real_values_or_says_that_it_has_none(self):
        # A real case has the value that the function gives for these votes.
        wrong = YES+QUORUM.replace("n>=usize(need)", "n>usize(need)")
        for no_z3 in (False, True):
            fields = self.refuse(wrong, "postcondition", no_z3=no_z3).fields
            votes, need = fields["inputs"]["votes"], fields["inputs"]["need"]
            cells = [dict(votes["items"]).get(i, votes["default"]) for i in range(votes["len"])]
            self.assertEqual((cells.count(1) >= need, fields["outcome"]["out"]), (True, False))
        # This claim is right. The proof only lacks the reason, so no example can be real.
        right = """fn last(in xs:[u8],n:usize)->usize
  requires n<=xs.len
  decreases n
= if n==0 then 0 else if xs[n-1]!=0 then n else last(xs,n-1)
pub fn found(in xs:[u8])->Bool
  requires xs.len>=9 && xs[0]!=0
  ensures out==(last(xs,xs.len)>0)
= true
"""
        for no_z3 in (False, True):
            failure = self.refuse(right, "postcondition", no_z3=no_z3)
            self.assertRegex(str(failure), r"^cannot prove this, but found no real case against it\. Slop took last\(.*\) as "
                             r"0 here, but it is \d+\. A fact about last is missing\. Add it as an invariant, a prove "
                             r"statement or a lemma$")
            self.assertNotIn("inputs", failure.fields)
        lemma = """fn reaches(in xs:[u8],n:usize)->Unit
  requires 1<=n && n<=xs.len && xs[0]!=0
  ensures last(xs,n)>0
  decreases n
= if n>1 then reaches(xs,n-1) else ()
"""
        self.prove(right.replace("pub fn", lemma+"pub fn").replace("= true", "= {\n  prove reaches(xs,xs.len)\n  true\n}"))

    def test_outcomes_are_real(self):
        source = YES+QUORUM+"""pub fn enough(in votes:[u8])->usize
  requires yes(votes)>=3
  ensures yes(votes)>=5 ==> out==7
= 7
"""
        (self.work/"main.slop").write_text(source)
        for route in ((), ("--no-z3",)):
            report = json.loads(self.slop("check", *route, "--library", "quorum", "--outcomes", "--json", "main.slop"))
            rows = {row["name"]: row for row in report["outcomes"]}
            self.assertEqual(rows.keys(), {"quorum", "enough"})
            self.assertEqual((rows["quorum"]["status"], rows["enough"]["status"]), ("unique", "open"))
            votes = rows["enough"]["inputs"]["votes"]
            cells = [dict(votes["items"]).get(i, votes["default"]) for i in range(votes["len"])]
            self.assertIn(cells.count(1), (3, 4))
            self.assertTrue(rows["enough"]["confirmed"])

    def compare(self, old, new, no_z3=False):
        program = self.prove(new, no_z3=no_z3)[2]
        path = self.work/"old.slop"
        path.write_text(old)
        return baseline.review(program, builds.COMPILER, builds.ROOT, path, std_root=builds.ROOT/"std")

    def test_a_baseline_with_the_same_definition(self):
        source, strict = YES+QUORUM, YES+QUORUM.replace("  ensures", "  requires yes(votes)>0\n  ensures")
        renamed = source.replace("yes", "ayes").replace("in votes:[u8])->usize", "in cast:[u8])->usize").replace(
            "decreases votes", "decreases cast").replace("= if votes.len==0 then 0 else ayes(votes[0..votes.len-1])+(if "
                                                         "votes[votes.len-1]", "= if cast.len==0 then 0 else "
                                                         "ayes(cast[0..cast.len-1])+(if cast[cast.len-1]")
        self.assertNotIn("votes[votes", renamed)
        for no_z3 in (False, True):
            for old in (source, renamed, strict):
                self.assertEqual([row["name"] for row in self.compare(old, source, no_z3)["functions"]], ["quorum"])
            with self.assertRaises(Failure) as caught:
                self.compare(source, strict, no_z3)
            self.assertEqual(caught.exception.fields["code"], "stronger_precondition")
            self.assertIn("votes", caught.exception.fields["inputs"])

    def test_a_baseline_with_another_definition(self):
        source = YES+QUORUM

        def message(old):
            with self.assertRaises(Failure) as caught:
                self.compare(old, source)
            self.assertEqual(caught.exception.fields["code"], "changed_definition")
            return str(caught.exception)

        self.assertEqual(message(source.replace("==1 then 1", "==2 then 1")),
                         "yes means something else in the new version. For votes=[1] it gives 0 there and 1 here")
        # Both agree on every list. Slop only accepts the same text.
        self.assertEqual(message(source.replace("(if votes[votes.len-1]==1 then 1 else 0)",
                                                "(if votes[votes.len-1]!=1 then 0 else 1)")),
                         "yes changed, so contracts that use it can't be compared")
        self.assertEqual(message(source.replace("yes", "ayes").replace("==1 then 1", "==2 then 1")),
                         "a contract uses ayes, and nothing in the contracts of the new version means the same, so they "
                         "can't be compared")
        helper = "fn one(x:u8)->Bool ensures out==(x==%s) = x==%s\n"
        calls = source.replace("votes[votes.len-1]==1", "one(votes[votes.len-1])")
        self.assertIn("yes means something else", str(self.assertChanged(helper % (2, 2)+calls, helper % (1, 1)+calls)))
        self.compare(helper % (1, 1)+calls, helper % (1, 1)+calls)

    def assertChanged(self, old, new):
        with self.assertRaises(Failure) as caught:
            self.compare(old, new)
        self.assertEqual(caught.exception.fields["code"], "changed_definition")
        return caught.exception

    def test_names_that_change_places_are_no_renaming(self):
        # The second binding hides the first in one version. Only the values may agree.
        body = """fn f(n:usize)->usize
  requires n<=9
  decreases n
= {
  if n==0 { return 0 }
  let a=f(n-1)
  let b=n-1
  %s
}
pub fn g()->usize ensures out==f(3) = %d
"""
        self.compare(body % ("a+1", 3), (body % ("a+1", 3)).replace("let a", "let c").replace("  a+1", "  c+1"))
        self.assertChanged(body % ("b+1", 3), body % ("a+1", 3))

    def test_the_proof_cache_knows_the_body(self):
        source = YES+QUORUM
        for text, code in ((source, None), (source.replace("==1 then 1 else 0", "==2 then 1 else 0"), "invariant_step"),
                           (source, None)):
            with proof_cache.ProofCache(self.work/"cache", builds.COMPILER) as cache:
                if code:
                    self.refuse(text, code, cache=cache)
                else:
                    self.prove(text, cache=cache)

    def test_a_program_builds_and_runs(self):
        source = self.work/"main.slop"
        source.write_text((YES+QUORUM).replace("[u8]", "[u16]")+MAIN)
        self.slop("build", "main.slop", "-o", "app")
        self.assertEqual(subprocess.run([self.work/"app"], check=False).returncode, 7)
        # Nothing runs the definition, so its depth has no limit and the build stays silent.
        self.assertIn(" · 1 definition", self.slop("check", "main.slop"))
        text = self.slop("check", "--partial", "main.slop")
        self.assertIn("its contract or a proof step uses yes, which calls itself. That needs a proof of the whole program",
                      text)

    def test_linked_code_refuses_a_definition(self):
        (self.work/"main.slop").write_text(YES+QUORUM)
        text = self.slop("wasm", "main.slop", "--library", "quorum", "--certified", "-o", "lib.wasm", status=1)
        self.assertIn("a contract or an invariant behind quorum uses yes, which calls itself. The instruction checker cannot "
                      "follow that yet", text)

    def test_a_saved_file_cannot_add_a_fact(self):
        evidence = certificates.Evidence(no_z3=True)
        command = self.command(PROGRAMS["fitsp"][1])
        verified.prove_unit(command, library=True, evidence=evidence)
        document = json.loads(evidence.serialize())
        questions = document["questions"]
        spare = 0
        for i in range(len(questions)):
            for rows in (questions[:i]+questions[i+1:], questions[:i+1]+questions[i:]):
                data = json.dumps(dict(document, questions=rows), separators=(",", ":"), sort_keys=True).encode()+b"\n"
                try:
                    verified.prove_unit(command, library=True, evidence=certificates.Evidence(data))
                    spare += 1
                except Failure:
                    pass
        # No proof here needs equal cells. That helper can stay open, and nothing else can go missing or come twice.
        self.assertEqual(spare, 1)


if __name__ == "__main__":
    unittest.main()
