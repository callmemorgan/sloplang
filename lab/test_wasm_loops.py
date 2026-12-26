"""A linked loop must keep its facts, make progress and return the promised answer."""

from base64 import b64encode
from itertools import islice
import json
import random
import subprocess
import unittest
from unittest.mock import patch

import z3

from lab import codeproof, focus_proof, test_byte_contracts as binary, test_policy as policy, test_verified as builds, verified
from lab import loop_samples, proof_calls, replay_terms, wasm_binary, wasm_loops, wasm_proof
from lab.test_wasm_memory import Checks, EngineChecks, assemble, guarded, mutants, reader, specs
from tools import wasm


NEWLINE = builds.EXAMPLES / "newline.slop"
# Argument 0 is an address, 1 a length and 2 a byte with junk above it.
HIT = "i32.load8_u 0 0; get 2; i32.const 255; i32.and; i32.eq;"
AT = "get 0; get 3; i32.add; " + HIT
NEXT = "get 3; i32.const 1; i32.add; set 3;"
MORE = "get 3; get 1; i32.ge_u; br_if 1;"
FIRST = f"block; loop; {MORE} {AT} br_if 1; {NEXT} br 0; end; end; get 3; return;"
NONE = "get 1; i32.eqz; if; i32.const 0; return; end;"
SEARCHES = """pub fn locate(in src:[u8],needle:u8)->usize !{}
  ensures (out<=src.len && (out==src.len || src[out]==needle) && all(0,out,|j| src[j]!=needle))
= {
  for i in 0..src.len
    invariant all(0,i,|j| src[j]!=needle) { if src[i]==needle { return i } }
  src.len
}
pub fn last(in src:[u8],needle:u8)->usize !{}
  ensures (out<=src.len && (out==src.len || src[out]==needle)
           && all((if out==src.len then 0 else out+1),src.len,|j| src[j]!=needle))
= {
  let mut i=src.len
  while i>0
    invariant i<=src.len && all(i,src.len,|j| src[j]!=needle)
    decreases i {
    i=i-1
    if src[i]==needle { return i }
  }
  src.len
}
pub fn skip(in src:[u8],start:usize)->usize !{}
  ensures (if start>src.len then out==src.len else
           start<=out<=src.len && all(start,out,|j| src[j]==32) && (out==src.len || src[out]!=32))
= {
  if start>src.len { return src.len }
  let mut i=start
  while i<src.len && src[i]==32
    invariant start<=i && i<=src.len && all(start,i,|j| src[j]==32)
    decreases src.len-i { i=i+1 }
  i
}
pub fn ascii(in src:[u8])->Bool !{}
  ensures out==all(0,src.len,|j| src[j]<128)
= {
  for i in 0..src.len
    invariant all(0,i,|j| src[j]<128) { if src[i]>=128 { return false } }
  true
}
pub fn starts(in text prefix:[u8])->Bool !{}
  ensures out==(prefix.len<=text.len && all(0,prefix.len,|j| text[j]==prefix[j]))
= {
  if prefix.len>text.len { return false }
  for i in 0..prefix.len
    invariant all(0,i,|j| text[j]==prefix[j]) { if text[i]!=prefix[i] { return false } }
  true
}
pub fn highest(in src:[u8])->u8 !{}
  ensures all(0,src.len,|j| src[j]<=out) && (out==0 || !all(0,src.len,|j| src[j]!=out))
= {
  let mut best:u8=0
  for i in 0..src.len
    invariant all(0,i,|j| src[j]<=best) && (best==0 || !all(0,i,|j| src[j]!=best)) {
    if src[i]>best { best=src[i] }
  }
  best
}
"""
# The machine code of these loops says less about their variables. It keeps one
# flag in the lowest bit of a word and drops the other. It steps through records
# four bytes at a time, and it counts down from zero with a wrap on the first step.
OTHERS = """pub fn has(in src:[u8],needle:u8)->Bool !{}
  ensures out==!all(0,src.len,|j| src[j]!=needle)
= {
  let mut found=false
  for i in 0..src.len
    invariant found==!all(0,i,|j| src[j]!=needle) { if src[i]==needle { found=true } }
  found
}
pub fn without_a(in src:[u8])->Bool !{}
  ensures out==all(0,src.len,|j| src[j]!=97)
= {
  let mut i=0
  let mut ok=true
  while i<src.len && ok
    invariant i<=src.len && ok==all(0,i,|j| src[j]!=97)
    decreases src.len-i {
    if src[i]==97 { ok=false }
    i=i+1
  }
  ok
}
pub fn record(in src:[u8],tag:u8)->usize !{}
  ensures (out<=src.len/4 && (out==src.len/4 || src[4*out]==tag) && all(0,out,|j| src[4*j]!=tag))
= {
  let n=src.len/4
  for k in 0..n
    invariant all(0,k,|j| src[4*j]!=tag) { if src[4*k]==tag { return k } }
  n
}
pub fn limited(in src:[u8],n:u8,needle:u8)->u8 !{}
  ensures (out<=n && (out==n || (out<src.len && src[out]==needle)) && all(0,out,|j| j>=src.len || src[j]!=needle))
= {
  let mut i:u8=0
  while i<n
    invariant i<=n && all(0,i,|j| j>=src.len || src[j]!=needle)
    decreases usize(n-i) {
    if usize(i)<src.len && src[usize(i)]==needle { return i }
    i=i+1
  }
  n
}
pub fn match_at(in text pattern:[u8],at:usize)->Bool !{}
  ensures out==(at<=text.len && pattern.len<=text.len-at && all(0,pattern.len,|j| text[at+j]==pattern[j]))
= {
  if at>text.len || pattern.len>text.len-at { return false }
  for i in 0..pattern.len
    invariant all(0,i,|j| text[at+j]==pattern[j]) { if text[at+i]!=pattern[i] { return false } }
  true
}
"""
# The compiler tests each of these sets of characters with one shift and a mask.
SETS = r"""pub fn blanks(in src:[u8])->usize !{}
  ensures out<=src.len && all(0,out,|j| contains(" \t\r\n",src[j])) && (out==src.len || !contains(" \t\r\n",src[out]))
= {
  let mut i=0
  while i<src.len && (src[i]==32 || src[i]==9 || src[i]==10 || src[i]==13)
    invariant i<=src.len && all(0,i,|j| contains(" \t\r\n",src[j]))
    decreases src.len-i { i=i+1 }
  i
}
pub fn field(in src:[u8])->usize !{}
  ensures out<=src.len && all(0,out,|j| !contains(" ,;|",src[j])) && (out==src.len || contains(" ,;|",src[out]))
= {
  for i in 0..src.len
    invariant all(0,i,|j| !contains(" ,;|",src[j])) {
    if src[i]==32 || src[i]==44 || src[i]==59 || src[i]==124 { return i }
  }
  src.len
}
"""
# The compiler copies each helper into its caller, loop and all.
HELPERS = SEARCHES.split("pub fn last")[0].replace("pub ", "") + """pub fn has(in src:[u8],needle:u8)->Bool !{}
  ensures out==!all(0,src.len,|j| src[j]!=needle)
= locate(src,needle)<src.len
pub fn after(in src:[u8],from:usize,needle:u8)->usize !{}
  ensures (if from>src.len then out==0 else
           out<=src.len-from && (out==src.len-from || src[from+out]==needle) && all(0,out,|j| src[from+j]!=needle))
= {
  if from>src.len { return 0 }
  let rest=src[from..src.len]
  locate(rest,needle)
}
pub fn spaces(in src:[u8])->usize !{}
  ensures out<=src.len && all(0,out,|j| src[j]==32) && (out==src.len || src[out]!=32)
= {
  let size=src.len
  let mut left=size
  while left>0 && src[size-left]==32
    invariant left<=size && all(0,size-left,|j| src[j]==32)
    decreases left { left=left-1 }
  size-left
}
"""


def search(code, locals_=2):
    """A hand-written locate with some 32-bit locals after its arguments."""
    return reader(guarded(code), name="locate", locals_=bytes((1, locals_, 0x7f)))


def first(data, byte):
    return data.index(byte) if byte in data else len(data)


# Each of these is close to right. The bytes and the search differ on the
# input that the checker reports.
WRONG = {
    "the last match": f"get 1; set 4; block; loop; {MORE} {AT} if; get 3; set 4; end; {NEXT} br 0; end; end; get 4; return;",
    "a skipped first byte": "i32.const 1; set 3; " + FIRST,
    "zero for a missing byte": FIRST.replace("get 3; return;", "get 3; get 1; i32.eq; if; i32.const 0; return; end; get 3; return;"),
    "a position without any bytes": NONE.replace("const 0", "const 7")
        + f"loop; {AT} if; get 3; return; end; {NEXT} get 3; get 1; i32.ne; br_if 0; end; get 1; return;",
    "the next position": FIRST.replace("get 3; return;", "get 3; i32.const 1; i32.add; return;"),
    "only three bytes": FIRST.replace(MORE, MORE+"get 3; i32.const 3; i32.ge_u; if; get 1; return; end;"),
    "every other byte": FIRST.replace("i32.const 1; i32.add; set 3", "i32.const 2; i32.add; set 3"),
    "junk in a narrow argument": FIRST.replace("get 2; i32.const 255; i32.and; i32.eq", "get 2; i32.eq"),
}
ENDLESS = {
    # Nothing changes the flag, and each way around the empty block meets the loop again.
    "a flag that stays set": f"""{NONE} get 0; i32.load8_u 0 0; i32.const 7; i32.eq; set 4;
        loop; block; get 4; br_if 0; i32.const 0; drop; end; get 4; br_if 0; end; {FIRST}""",
    "no step": FIRST.replace("i32.const 1; i32.add; set 3", "i32.const 0; i32.add; set 3"),
    "stuck on one byte": FIRST.replace(NEXT, "get 0; get 3; i32.add; i32.load8_u 0 0; i32.const 255; i32.ne; get 3; i32.add; set 3;"),
}


class Loops(Checks):
    call = policy.ProofPolicy.call

    @classmethod
    def setUpClass(cls):
        cls.locate = tuple(specs(NEWLINE, "locate"))

    def test_the_same_search_in_other_shapes(self):
        shapes = {
            "index": FIRST,
            "test at the end": f"{NONE} loop; {AT} if; get 3; return; end; {NEXT} get 3; get 1; i32.ne; br_if 0; end; get 1; return;",
            "moving address": f"""{NONE} get 0; set 3; get 0; get 1; i32.add; set 4;
                loop; get 3; {HIT} if; get 3; get 0; i32.sub; return; end; {NEXT} get 3; get 4; i32.ne; br_if 0; end; get 1; return;""",
            "countdown": f"""get 1; set 4; get 0; set 3; block; loop; get 4; i32.eqz; br_if 1; get 3; {HIT} br_if 1; {NEXT}
                get 4; i32.const 1; i32.sub; set 4; br 0; end; end; get 1; get 4; i32.sub; return;""",
        }
        for name, code in shapes.items():
            with self.subTest(name=name):
                report = self.accepts(search(code), self.locate)
                self.assertEqual((report["reads"], report["loops"], report["result_check"]), (1, 1, "unique_contract"))

    def test_two_bytes_at_a_time(self):
        code = f"""block; loop; get 1; get 3; i32.sub; i32.const 2; i32.lt_u; br_if 1; {AT} if; get 3; return; end;
            {AT.replace("8_u 0 0", "8_u 0 1")} if; get 3; i32.const 1; i32.add; return; end;
            {NEXT} {NEXT} br 0; end; end; get 3; get 1; i32.ne; if; {AT} if; get 3; return; end; end; get 1; return;"""
        self.assertEqual(self.accepts(search(code), self.locate)["reads"], 3)
        # The pair needs room for both bytes, even though the second one rarely matters.
        self.denies(search(code.replace("i32.const 2; i32.lt_u", "i32.const 1; i32.lt_u")),
                    "code_mismatch", "read outside its arguments", self.locate)

    def test_each_wrong_search_has_a_failing_input(self):
        for name, code in list(WRONG.items())[:5]:
            with self.subTest(name=name):
                self.fails(code)

    def test_more_wrong_searches_have_a_failing_input(self):
        for name, code in list(WRONG.items())[5:]:
            with self.subTest(name=name):
                self.fails(code)
        # A signed comparison stops at once on a slice of 2 GiB or more.
        for error in self.denies(search(FIRST.replace("ge_u", "ge_s")), "code_mismatch", "postcondition", self.locate):
            self.assertGreaterEqual(error["abi_inputs"][1], 2**31)
        for error in self.denies(search(FIRST.replace("ge_u", "gt_u")), "code_mismatch", "read outside", self.locate):
            start, length, _ = error["abi_inputs"]
            self.assertGreaterEqual(error["outcome"]["address"], start+length)

    def test_a_loop_proves_its_own_first_state(self):
        # The answer is right even for an empty slice, but only after reading the byte there.
        early = f"loop; {AT} if; get 3; return; end; {NEXT} get 3; get 1; i32.lt_u; br_if 0; end; get 1; return;"
        for error in self.denies(search(early), "code_mismatch", "read outside", self.locate):
            self.assertEqual((error["inputs"]["src"]["len"], error["witness"]), (0, "executable"))
        # A fact about the loop says nothing about an input that never reaches it.
        for error in self.denies(search("get 1; i32.eqz; if; i32.const 5; return; end; "+FIRST), "code_mismatch",
                                 "postcondition", self.locate):
            self.assertEqual((error["abi_inputs"][1], error["outcome"]["out"]), (0, 5))

    def fails(self, code):
        for error in self.denies(search(code), "code_mismatch", "violate its Slop postcondition", self.locate):
            data = contents(error)
            self.assertNotEqual(error["outcome"]["out"], first(data, error["inputs"]["needle"]), error)

    def test_an_endless_loop_is_found_or_at_least_refused(self):
        for name, code in ENDLESS.items():
            with self.subTest(name=name):
                for error in self.denies(search(code), "code_mismatch", "can repeat a loop forever", self.locate):
                    self.assertEqual(error["witness"], "executable")
                    self.assertGreater(error["inputs"]["src"]["len"], 0)
        # Its state changes every time, so a few rounds cannot show that it never ends.
        forever = f"loop; {NEXT} br 0; end; unreachable;"
        for error in self.denies(search(forever), "code_loop", "cannot show that a loop in locate stops", self.locate):
            self.assertNotIn("witness", error)

    def test_a_failed_induction_step_is_not_called_a_failing_input(self):
        # Four rounds are too few to reach the ninth byte, or the first one past 2 GiB.
        for test in ("i32.const 8; i32.ge_u;", "i32.const 0; i32.ge_s; i32.eqz;"):
            code = FIRST.replace(MORE, f"{MORE} get 3; {test} if; get 1; return; end;")
            for error in self.denies(search(code), "code_loop", "cannot prove every iteration of locate", self.locate):
                self.assertEqual(error["witness"], "induction")
                self.assertNotIn("abi_inputs", error)
                self.assertIn("Slop could not rule out this state", focus_proof.explain(error))

    def test_printed_results_say_what_is_known(self):
        def printed(code, status=1):
            self.output.write_bytes(search(code))
            run = self.call("wasm", NEWLINE, "--library", "locate", "--recheck", self.output, status=status)
            return (run.stderr if status else run.stdout).decode()

        works = printed(FIRST, 0)
        self.assertIn("exact results for all inputs to locate\nReads stay inside the slices passed to locate.", works)
        self.assertIn("\nOutside the library: assumes stdin was read successfully\n", works)
        # Only an input that really fails comes with a call to try.
        call = r"\nThe WebAssembly call is locate\(\d+,\d+,\d+\) with \d+ pages? of memory\.\n"
        wrong = printed(WRONG["the next position"])
        self.assertRegex(wrong, call)
        self.assertNotIn("could not rule out", wrong)
        gave_up = "\nThe source proof passed. Only the check of the compiled code gave up.\n"
        self.assertNotIn(gave_up, wrong)
        late = printed(FIRST.replace(MORE, f"{MORE} get 3; i32.const 8; i32.ge_u; if; get 1; return; end;"))
        self.assertIn("\nSlop could not rule out this state at the start of an iteration. "
                      "An actual run might never reach it.\n", late)
        self.assertIn(gave_up, late)
        self.assertNotRegex(late, call)

    def test_a_mistaken_search_proves_nothing(self):
        inductive, follows = wasm_loops.inductive, wasm_loops.follows
        gullible = []
        # Runs on small inputs would drop most of the wrong guesses first.
        self.enterContext(patch.object(loop_samples, "runs", return_value=[]))

        def facts(proof, start, head, guesses):
            return [wasm_loops.noted(proof.ops, guess, start, head) for guess in guesses]

        def anything(proof, entry, start, head, edges, guesses, *known):
            return facts(proof, start, head, guesses)

        def anything_true_at_first(proof, entry, start, head, edges, guesses, *known):
            return facts(proof, start, head, [g for g in guesses if proof.implied(entry, g(start))])

        def then_any_measure(*args):
            gullible.clear()
            found = inductive(*args)
            gullible.append(True)
            return found

        for wrong, message in ((anything, "might enter a loop in an unexpected state"),
                               (anything_true_at_first, "might break a loop invariant")):
            with self.subTest(message=message), patch.object(wasm_loops, "inductive", wrong):
                for error in self.denies(search(FIRST), "code_loop", message, self.locate):
                    self.assertEqual(error["witness"], "induction")
        # Here the search takes the first measure it sees for a loop that never ends.
        with (patch.object(wasm_loops, "inductive", then_any_measure),
              patch.object(wasm_loops, "follows", lambda *args, **options: bool(gullible) or follows(*args, **options))):
            self.denies(search(ENDLESS["no step"]), "code_mismatch", "can repeat a loop forever", self.locate)
            # This counter only ever grows, so nothing about it can keep shrinking.
            forever = search(f"loop; {NEXT} br 0; end; unreachable;")
            self.denies(forever, "code_loop", "It might repeat a loop without progress", self.locate)

        def missing(proof, *args):
            """Add a claim that no iteration can change and that most inputs break."""
            ops, (start, length), j = proof.ops, proof.regions[0], proof.ops.Int("cell")
            claim = ops.ForAll(j, ops.Or(j < 0, j >= length, proof.memory[start+j] != proof.inputs["needle"]))
            return [*inductive(proof, *args), wasm_loops.Fact(lambda state: claim, claim, True)]

        with patch.object(wasm_loops, "inductive", missing):
            late = FIRST.replace(MORE, f"{MORE} get 3; i32.const 8; i32.ge_u; if; get 1; return; end;")
            self.denies(search(late), "code_loop", "It might enter a loop in an unexpected state", self.locate)
        # A write that the scan misses would leave an old value in place for every iteration.
        with patch.object(wasm_proof, "written", return_value=((), 0, 0)):
            self.denies(search(FIRST), "code_format", "unexpected write inside a loop", self.locate)

    def test_a_fact_about_a_loop_stays_on_its_path(self):
        for spec in self.locate:
            proof = codeproof.Obligation(spec, "locate")
            ops, (start, length), needle = proof.ops, proof.regions[0], proof.inputs["needle"]
            first, second, third, fact = length > 3, needle == 7, start < 9, length < 5
            proof.learn(ops.And(first, ops.And(second)), fact)
            learned = proof.domain[-1]
            before = len(proof.domain)-1
            for guard, there in ((ops.And(first, second), True), (ops.And(third, ops.And(second, first)), True),
                                 (first, False), (ops.And(first, third), False), (ops.BoolVal(True), False),
                                 (ops.Or(first, second), False), (ops.Not(ops.And(first, second)), False)):
                self.assertIs([*proof.given(proof.domain, guard)][-1], fact if there else learned)
                self.assertEqual(len([*proof.given(proof.domain, guard, all_=False)]), before+there)
                self.assertEqual(proof.implied(guard, fact), there)
                self.assertIs(proof.assumed(ops.Implies(guard, fact))[0][-1], fact if there else learned)
            proof.require(ops.Implies(ops.And(first, second), fact), "holds")
            for guard in (first, ops.Or(first, second)):
                with self.assertRaises(verified.Failure) as caught:
                    proof.require(ops.Implies(guard, fact), "is wrong")
                self.assertEqual(caught.exception.fields["code"], "code_mismatch")

    def test_two_paths_that_meet_keep_every_state_of_both(self):
        for spec in self.locate:
            proof = codeproof.Obligation(spec, "locate")
            ops, (start, length), rng = proof.ops, proof.regions[0], random.Random(5)
            tests = [length > 3, start == 2, start < length, length < 9, proof.valid]
            tests += [ops.Not(test) for test in tests]
            proof.imagine()
            states = proof.pool.states

            def guard():
                found = ops.BoolVal(True)
                for test in rng.choices(tests, k=rng.randrange(5)):
                    found = ops.And(found, test)
                return found if rng.random() < .8 else ops.Or(found, rng.choice(tests))

            for _ in range(200):
                left, right = guard(), guard()
                joined = [loop_samples.Question(ops, claim) for claim in (proof.either(left, right), ops.Or(left, right))]
                # Once the paths have met, this alone tells whether the call came from the right.
                apart, right = (loop_samples.Question(ops, claim) for claim in (proof.apart_from(right, left), right))
                for state in states:
                    self.assertEqual(*(question.value(state) for question in joined), (left, right))
                    if joined[0].value(state):
                        self.assertEqual(apart.value(state), right.value(state))
            false = ops.BoolVal(False)
            self.assertIs(proof.either(false, tests[0]), tests[0])
            self.assertIs(proof.either(tests[0], false), tests[0])

    def test_a_state_never_rules_out_what_a_proof_shows(self):
        implied, refutes, seen = codeproof.Obligation.implied, loop_samples.Pool.refutes, []

        def both(proof, *args, **options):
            asked = []
            with patch.object(loop_samples.Pool, "refutes", lambda *question: asked.append(refutes(*question))):
                shown = implied(proof, *args, **options)
            seen.append((asked[0], shown))
            return shown

        with patch.object(codeproof.Obligation, "implied", both):
            self.accepts(search(FIRST), self.locate)
        self.assertNotIn((True, True), seen)
        self.assertIn((True, False), seen)

    def test_runs_on_small_inputs_never_contradict_a_proved_fact(self):
        inductive, holds, verdicts, checked = wasm_loops.inductive, loop_samples.holds, [], []

        def written(ops, claim):
            return loop_samples.Question(ops, claim).nodes  # without the names of bound variables

        def watched(ops, claim, states):
            verdicts.append((written(ops, claim), holds(ops, claim, states), len(states)))
            return True

        def compared(proof, *args):
            kept = inductive(proof, *args)
            for fact in kept:
                rows = [row for row in verdicts if row[0] == written(proof.ops, fact.now)]
                self.assertTrue(rows and all(verdict and states > 20 for _, verdict, states in rows), str(fact.now))
            checked.append((len(kept), sum(not verdict for _, verdict, _ in verdicts)))
            return kept

        with patch.object(loop_samples, "holds", watched), patch.object(wasm_loops, "inductive", compared):
            for code in (FIRST, FIRST.replace("get 3; return;", "get 3; set 4; get 4; return;")):
                verdicts.clear()
                self.accepts(search(code), self.locate)
        self.assertEqual(len(checked), 4)
        for kept, dropped in checked:
            self.assertGreater(kept, 1)
            self.assertGreater(dropped, 10)

    def test_a_run_judges_only_ranges_that_it_can_follow(self):
        for ops in (replay_terms, z3):
            low, high, i, j = (ops.Int(name) for name in ("low", "high", "i", "j"))

            def value(term, **words):
                state = loop_samples.State(words, {40: 7}, tuple(range(-1, 17)))
                return loop_samples.Question(ops, term).value(state)

            def every(index, start, end, claim):
                return ops.ForAll(index, ops.Implies(ops.And(start <= index, index < end), claim))

            even = every(i, low, high, i % 2 == 0)
            # None of these odd numbers is close to the inputs, where runs start.
            self.assertIs(value(even, low=30, high=32), False)
            self.assertIs(value(even, low=30, high=31), True)
            self.assertIs(value(even, low=5, high=5), True)
            self.assertIs(value(every(i, low, high, i != 9), low=0, high=2**32-1), False)
            self.assertIsNone(value(every(i, low, high, i != 90), low=0, high=2**32-1))
            # An index can appear with an offset, and a range can hold another one.
            shifted = ops.ForAll(i, ops.Implies(ops.And(low <= i-high, i-high < 3), i != 42))
            self.assertIs(value(shifted, low=0, high=40), False)
            self.assertIs(value(shifted, low=0, high=39), True)
            pairs = every(i, low, high, every(j, i, high, i+j != 50))
            self.assertIs(value(pairs, low=20, high=26), False)
            self.assertIs(value(pairs, low=20, high=25), True)
            # Any other spelling could mean something else.
            self.assertIsNone(value(ops.ForAll(i, ops.Or(i < low, i >= high, i % 2 == 0)), low=30, high=32))

    def test_a_loop_that_never_repeats_is_ordinary_code(self):
        # The body runs once with the actual state. It needs no invariant.
        once = FIRST.replace("block;", "loop; i32.const 0; set 3; end; block;")
        self.assertEqual(self.accepts(search(once), self.locate)["loops"], 1)
        self.fails(once.replace("i32.const 0; set 3", "i32.const 1; set 3"))

    def test_loops_keep_the_rules_for_memory_and_structure(self):
        for name, code, message in (
                ("a store", FIRST.replace(NEXT, NEXT+"get 0; i32.const 0; i32.store8 0 0;"), "unsupported opcode 0x3a"),
                ("a jump table", FIRST.replace(NEXT, NEXT+"get 3; br_table 1 0 1;"), "unsupported opcode 0x0e"),
                ("a value left for the next round", FIRST.replace(NEXT, NEXT+"i32.const 1;"), "stack"),
                ("a value on entry", FIRST.replace("loop;", "i32.const 1; loop;"), "loop without operands"),
                ("a branch past the function", FIRST.replace("br 0;", "br 9;"), "invalid branch depth")):
            with self.subTest(name=name):
                self.denies(search(code), "code_format", message, self.locate)
        # The step only ends because it wraps around, which no counter shows.
        nested = FIRST.replace(NEXT, "loop; get 3; i32.const 3; i32.add; tee 3; i32.const 7; i32.ne; br_if 0; end;")
        self.denies(search(nested), "code_loop", "cannot show that a loop", self.locate)

        # The inner loop repeats only if the index wraps to zero, which it never does.
        nested = FIRST.replace(NEXT, "loop; get 3; i32.const 1; i32.add; tee 3; i32.eqz; br_if 0; end;")
        self.assertEqual(self.accepts(search(nested), self.locate)["loops"], 2)

    def test_a_long_chain_of_operations_is_refused(self):
        there_and_back = "i32.const 1; i32.add; i32.const 1; i32.sub;"
        for times in (20, 150):
            code = search(FIRST.replace(NEXT, NEXT.replace("set 3;", there_and_back*times+"set 3;")))
            if times == 20:
                self.accepts(code, self.locate)
            else:
                self.denies(code, "code_unknown", "It chains too many operations", self.locate)

    def test_spare_counters_do_not_multiply_the_work(self):
        source = """pub fn sized(in src:[u8])->usize !{}
  ensures out==src.len
= {
  let mut a=0
  let mut b=0
  let mut c=0
  let mut d=0
  for i in 0..src.len
    invariant a+b+c+d==i {
    let x=src[i]
    if x<16 { a=a+1 } else { if x<32 { b=b+1 } else { if x<48 { c=c+1 } else { d=d+1 } } }
  }
  a+b+c+d
}
"""
        # Nothing uses these six, but each one could be any of the four counters in the source.
        spare = " ".join(f"get {k}; i32.const 1; i32.add; set {k};" for k in range(3, 9))
        code = f"""get 1; set 2; block; loop; get 2; i32.eqz; br_if 1; get 2; i32.const 1; i32.sub; set 2;
            {spare} br 0; end; end; get 1; return;"""
        raw = reader(guarded(code), name="sized", inputs=(32, 32), locals_=b"\x01\x07\x7f")
        with patch.object(loop_samples, "holds", side_effect=loop_samples.holds) as tried:
            for spec in self.source_specs(source, "sized"):
                self.accepts(raw, (spec,))
                self.assertLess(tried.call_count, 3000)
                tried.reset_mock()

    def test_the_limit_on_proof_calls_is_for_one_guess(self):
        """Every guess about a function uses the same check, and they can mention a helper thousands of times."""
        specs = self.source_specs("""fn blank(c:u8)->Bool !{}
  ensures out==(c==32 || c==9)
= c==32 || c==9
pub fn skip(in src:[u8])->usize !{}
  ensures out<=src.len && all(0,out,|j| blank(src[j])) && (out==src.len || !blank(src[out]))
= {
  for i in 0..src.len
    invariant all(0,i,|j| blank(src[j])) { if !blank(src[i]) { return i } }
  src.len
}
""", "skip")
        byte = "get 0; get 2; i32.add; i32.load8_u 0 0; tee 3;"
        raw = reader(guarded(f"""block; loop; get 2; get 1; i32.ge_u; br_if 1; {byte} i32.const 32; i32.ne; get 3;
            i32.const 9; i32.ne; i32.and; br_if 1; get 2; i32.const 1; i32.add; set 2; br 0; end; end; get 2; return;"""),
                     name="skip", inputs=(32, 32), locals_=b"\x01\x02\x7f")
        # The contract itself mentions the helper twice.
        with patch.object(proof_calls, "MAX_EXPANSIONS", 2):
            self.assertEqual(self.accepts(raw, specs)["loops"], 1)

    def test_only_a_local_that_an_iteration_can_read_matters(self):
        n = "i32.const 1;"
        for body, all_, needed in (
                (f"get 0; {n} i32.add; tee 1; set 0; get 0; br_if 0", (0, 1), 1),
                # A branch can skip the assignment, and the code after the block reads what was there.
                (f"block; get 0; br_if 0; {n} set 1; end; get 1; set 0; br 0", (0, 1), 2),
                (f"get 0; if; {n} set 1; else; {n} set 1; end; get 1; set 0; br 0", (0, 1), 1),
                (f"get 0; if; {n} set 1; end; get 1; set 0; br 0", (0, 1), 2),
                # The loop can end before the assignment, so the code after it may see an earlier value.
                (f"get 0; i32.eqz; br_if 1; {n} set 1; get 1; set 0; br 0", (0, 1), 2),
                (f"loop; {n} set 2; get 2; br_if 0; end; get 2; br_if 0", (2,), 0),
                (f"loop; get 2; {n} set 2; br_if 0; end; get 2; br_if 0", (2,), 1)):
            with self.subTest(body=body):
                code = wasm_binary.Reader(assemble(f"{body}; end; end; get 1"))
                found, count, levels = wasm_proof.written(code)
                self.assertEqual(levels, int("loop;" in body))
                self.assertEqual((tuple(sorted(found)), count, code.pos), (all_, needed, 0))

    def test_scalar_loops_need_no_memory(self):
        source = """pub fn halve(n:usize)->usize !{}
  ensures out==n/2
= {
  let mut left=n
  let mut half=0
  while left>=2
    invariant half<=n && left==n-2*half
    decreases left {
    left=left-2
    half=half+1
  }
  half
}
"""
        halve = self.source_specs(source, "halve")
        options = dict(name="halve", inputs=(32,), locals_=b"\x01\x01\x7f")
        step = "get 0; i32.const 2; i32.sub; set 0; get 1; i32.const 1; i32.add; set 1; br 0; end; end; get 1"
        code = "block; loop; get 0; i32.const 2; i32.lt_u; br_if 1; " + step
        self.assertEqual(self.accepts(reader(code, **options), halve)["loops"], 1)
        for wrong in (code.replace("i32.const 2; i32.lt_u", "i32.const 3; i32.lt_u"), code[:-1]+"0"):
            for error in self.denies(reader(wrong, **options), "code_mismatch", "postcondition", halve):
                self.assertNotEqual(error["outcome"]["out"], error["inputs"]["n"]//2)


def contents(error):
    src = error["inputs"]["src"]
    data = bytearray([src["default"]]) * src["len"]
    for i, byte in src["items"]:
        data[i] = byte
    return bytes(data)


class Comparison(EngineChecks):
    def compare(self, source, cases, loops=1):
        """Build a library, check it again without Z3 and compare its answers with plain Python."""
        rng = random.Random(36)
        memory = bytes(rng.choice(b"  ab\n\x80") for _ in range(65536))

        def view(start, length):
            return memory[start:start+length] if start+length <= 65536 else None

        def pick():
            start = rng.choice((0, rng.randrange(65536), 65536-rng.randrange(12), 65536, 65537, 2**32-1))
            return start, rng.choice((0, 1, 2, rng.randrange(40), max(0, 65536-start), 65537-min(start, 65536), 2**32-1))

        def calls(answer, slices, *arguments):
            for _ in range(1500):
                ranges = [pick() for _ in range(slices)]
                if slices == 2 and rng.random() < .5:  # often compare a slice with its own start
                    start, length = ranges[0]
                    ranges[1] = start, rng.randrange(length+2) if length < 100 else 5
                data = [view(*place) for place in ranges]
                rest = [rng.choice(b" ab\n\x80\xff") if kind == "byte" else
                        rng.choice((0, 1, 2, ranges[0][1], 2**32-1, rng.randrange(40))) for kind in arguments]
                yield [*(n for place in ranges for n in place), *rest], None if None in data else str(int(answer(*data, *rest)))

        self.source.write_text(source)
        names = list(cases)
        output, report = self.build(self.source, *names)
        again = wasm.build(self.source, output, root=None, compiler=builds.COMPILER, zig="/no-zig",
                           library=names[0], exports=names[1:], recheck=output, no_z3=True)
        for proof in (report, again):
            rows = proof["executable_proof"]["functions"]
            self.assertEqual({row["name"]: row["loops"] for row in rows}, dict.fromkeys(names, loops))
        jobs = []
        for name, case in cases.items():
            rows = list(calls(*case))
            self.assertGreater(len({value for _, value in rows}), 2)
            jobs.append([str(output), name, b64encode(memory).decode(), rows])
        self.run_node(jobs)


class Engine(Comparison):
    def test_reported_inputs_fail_in_an_engine(self):
        jobs, endless = [], []
        both = tuple(specs(NEWLINE, "locate"))
        # The other tests use both routes for every case. Alternate here.
        for n, (name, code) in enumerate((WRONG | ENDLESS).items()):
            raw = search(code)
            with self.assertRaises(wasm_proof.Failure) as caught:
                wasm_proof.validate(raw, both[n % 2])
            error = caught.exception.fields
            start, length, needle = error["abi_inputs"]
            data = contents(error)
            self.assertEqual((len(data), needle & 255, error["memory_pages"]), (length, error["inputs"]["needle"], 1))
            memory = (bytes(start) + data).ljust(65536, b"\0")
            module = self.work / f"{n}.wasm"
            module.write_bytes(raw)
            job = [str(module), "locate", b64encode(memory).decode()]
            if name in ENDLESS:
                endless.append([*job, [start, length, needle]])
            else:
                self.assertNotEqual(error["outcome"]["out"], first(data, needle & 255))
                jobs.append([*job, [[[start, length, needle], str(error["outcome"]["out"])]]])
        self.run_node(jobs)
        script = """
const [file, name, bytes, args] = JSON.parse(process.argv[1])
const lib = new WebAssembly.Instance(new WebAssembly.Module(require("node:fs").readFileSync(file))).exports
new Uint8Array(lib.memory.buffer).set(Buffer.from(bytes, "base64"))
console.log("ready")
lib[name](...args)
"""
        for job in endless:
            with subprocess.Popen([binary.NODE, "-e", script, json.dumps(job)], stdout=subprocess.PIPE) as process:
                try:
                    self.assertEqual(process.stdout.readline(), b"ready\n")
                    with self.assertRaises(subprocess.TimeoutExpired):
                        process.wait(timeout=1)
                finally:
                    process.kill()

    def test_accepted_edits_to_a_search_agree_with_the_engine(self):
        codes = islice(mutants(guarded(FIRST), random.Random(39), 4), 24)
        accepted = self.survivors(tuple(specs(NEWLINE, "locate")), codes,
                                  lambda code: reader(code, name="locate", locals_=b"\x01\x02\x7f"),
                                  lambda view, needle: first(view, needle & 255), self.edges)
        self.assertTrue(accepted)

    def test_compiled_searches_agree_with_plain_ones(self):
        self.compare(SEARCHES, {
            "locate": (first, 1, "byte"),
            "last": (lambda data, b: data.rindex(b) if b in data else len(data), 1, "byte"),
            "skip": (lambda data, at: next((i for i in range(at, len(data)) if data[i] != 32), len(data)), 1, "position"),
            "ascii": (lambda data: max(data, default=0) < 128, 1),
            "starts": (lambda text, prefix: text.startswith(prefix), 2),
            "highest": (lambda data: max(data, default=0), 1)})

    def test_a_neighbour_does_not_change_the_answer(self):
        # Z3 stops after a fixed amount of work. A fact that needs most of it could pass or fail by chance.
        below = """pub fn below(in a b:[u8],n:usize)->Bool !{}
  ensures out==(n<=a.len && n<=b.len && all(0,n,|j| a[j]<b[j]))
= {
  if n>a.len || n>b.len { return false }
  let mut ok=true
  let mut i=n
  while i>0
    invariant 0<=i && i<=n && ok==all(i,n,|j| a[j]<b[j])
    decreases i {
    i=i-1
    if a[i]>=b[i] { ok=false }
  }
  ok
}
"""
        for other in ("", *(f"pub fn {name}" for name in SEARCHES.split("pub fn ")[1:5])):
            with self.subTest(other=other[:14]):
                self.source.write_text(other+below)
                _, report = self.build(self.source, "below")
                self.assertEqual(report["executable_proof"]["functions"][0]["loops"], 1)

    def test_flags_records_and_offsets_agree_with_plain_ones(self):
        def field(data, tag):
            tags = data[:len(data)//4*4:4]
            return tags.index(tag) if tag in tags else len(tags)

        self.compare(OTHERS, {
            "has": (lambda data, b: b in data, 1, "byte"),
            "without_a": (lambda data: 97 not in data, 1),
            "record": (field, 1, "byte"),
            "limited": (lambda data, n, b: first(data[:n], b) if b in data[:n] else n, 1, "byte", "byte"),
            "match_at": (lambda text, pattern, at: at <= len(text) and pattern == text[at:at+len(pattern)], 2, "position")})

    def test_loops_over_sets_of_characters_agree_with_plain_ones(self):
        self.compare(SETS, {
            "blanks": (lambda data: len(data)-len(data.lstrip(b" \t\r\n")), 1),
            "field": (lambda data: next((i for i, c in enumerate(data) if c in b" ,;|"), len(data)), 1)})

    def test_loops_inside_helpers_agree_with_plain_ones(self):
        self.compare(HELPERS, {
            "has": (lambda data, b: b in data, 1, "byte"),
            "after": (lambda data, at, b: first(data[at:], b), 1, "position", "byte"),
            "spaces": (lambda data: len(data)-len(data.lstrip(b" ")), 1)})


if __name__ == "__main__":
    unittest.main()
