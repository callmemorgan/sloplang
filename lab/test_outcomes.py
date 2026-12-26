"""Show two permitted results for one input, or prove that there is only one."""

import json
import subprocess
import unittest
from unittest.mock import patch

from lab import certificates, contracts, evaluate, focus_proof, outcomes, test_verified as builds, verified
from tools import certify


# The contract bounds the result without saying which byte it should be.
LOOSE = """pub fn pick(in xs:[u8])->usize !{}
  ensures out<=255
= if xs.len==0 then 0 else widen(xs[0])
"""
EXACT = LOOSE.replace("out<=255", "out==(if xs.len==0 then 0 else xs[0])")
# Every kind of argument takes part in the one case that has no result.
IMPOSSIBLE = """pub type Option[T] = None | Some(T)
pub type Kind = Empty | Text(u8)
pub type Pair = {lo:u8,hi:u8}
pub fn pick(in xs:[u8],k:Kind,p:Pair,o:Option[i8],b:Bool)->usize !{}
  requires xs.len>0 && p.lo<p.hi
  ensures match k { Empty => true, Text(c) => b && o==Some(-3) && p.lo==3 && xs[0]==c ==> out<0 }
= 0
"""


class Outcomes(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    invoke = builds.VerifiedBuild.invoke

    def programs(self, source, *names):
        """The same checked source with Z3 and with the local kernel."""
        self.source.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject=names[0])
        for local in (False, True):
            yield verified.build_unit(command, library=names[0] != "main", no_z3=local)[2]

    def drafts(self, source, name, body):
        """Ask by both routes about a body that fails its proof. Return each error."""
        self.source.write_text(source)
        for local in (False, True):
            with self.subTest(body=body, local=local), self.assertRaises(focus_proof.Failure) as caught:
                focus_proof.verify(builds.COMPILER, builds.ROOT, name, ["--file", str(self.source)], ["--body", body],
                                   stdin=False, no_z3=local, outcomes=True)
            yield caught.exception.fields

    def answers(self, source, **expected):
        """Check the status of each function by both routes and return the open ones."""
        found = []
        for program in self.programs(source, *expected):
            with self.subTest(local=program.replaying):
                rows = {row["name"]: row for row in outcomes.review(program)}
                self.assertEqual({name: row["status"] for name, row in rows.items()}, expected, rows)
                for row in rows.values():
                    if row["status"] == "open":
                        self.meaningful(program, row)
                        found.append(row)
        return found

    def meaningful(self, program, row):
        """Both results are allowed, and they differ where the report says."""
        fn = next(fn for fn in program.functions.values() if fn.name == row["name"])
        left, right = row["allowed"]
        self.assertTrue(row["confirmed"], row)
        self.assertNotEqual(left, right)
        self.assertEqual(sorted(name for name in left if left[name] != right[name]), sorted(row["differs"]))
        self.assertEqual(evaluate.call(program, fn, row["inputs"]), row["computed"])
        self.assertTrue(row["accepted"])
        self.assertIn(row["computed"], row["allowed"])

    def test_loose_and_exact_contracts(self):
        for row in self.answers(LOOSE, pick="open"):
            self.assertEqual(row["differs"], ["out"])
            self.assertLessEqual(row["inputs"]["xs"]["len"], 1)
        self.answers(EXACT, pick="unique")
        # One clause says too little. Together they leave nothing open.
        self.answers(EXACT.replace("  ensures", "  ensures out<=255\n  ensures"), pick="unique")

    def test_an_example_meets_the_preconditions(self):
        source = """pub fn near(n:usize)->usize !{} requires n>=limit ensures n<=out && out<=7 = n
"""
        for row in self.answers(source.replace("limit", "5").replace("requires", "requires n<=7 requires"), near="open"):
            self.assertIn(row["inputs"]["n"], (5, 6))
        # The same promise fixes the result once only seven can arrive.
        self.answers(source.replace("limit", "7").replace("requires", "requires n<=7 requires"), near="unique")

    def test_a_choice_can_hide_in_an_error_a_mutable_argument_or_the_output(self):
        source = """pub type Option[T] = None | Some(T)
pub fn small(n:usize)->Result[usize,usize] !{}
  ensures match out { Ok(x)=>n<10 && x==n, Err(e)=>n>=10 }
= if n<10 then Ok(n) else Err(1)
pub fn tidy(n:usize)->Option[usize] !{}
  ensures out==(if n<10 then Some(n) else None)
= if n<10 then Some(n) else None
pub fn bump(mut n:usize)->Unit !{state}
  requires n<10
  ensures n>old(n)
= { n=n+1 }
pub fn step(mut n:usize)->Unit !{state}
  requires n<10
  ensures n==old(n)+1
= { n=n+1 }
pub fn say(n:usize)->usize !{io}
  ensures out==n && stdout.len==1
= {
  write_byte(33)
  n
}
pub fn tell(n:usize)->usize !{io}
  ensures out==n && stdout=="!"
= {
  write_byte(33)
  n
}
"""
        rows = self.answers(source, small="open", tidy="unique", bump="open", step="unique", say="open", tell="unique")
        self.assertEqual([row["differs"] for row in rows], [["out"], ["n"], ["stdout"]]*2)
        for row in rows:
            if row["name"] == "small":
                self.assertGreaterEqual(row["inputs"]["n"], 10)

    def test_strings_functions_and_generic_results(self):
        source = """pub fn copy(src:Bytes)->Bytes !{} ensures out==src = src
pub fn head(src:Bytes)->Bytes !{} ensures out.len<=src.len = if src.len==0 then src else src[0..1]
fn choose[T](a b:T,yes:Bool)->T !{} ensures out==(if yes then a else b) = if yes then a else b
fn main()->usize !{} ensures out<2 = choose(1,0,true)
"""
        for row in self.answers(source, main="open", copy="unique", head="open"):
            self.assertEqual(row["differs"], ["out"])

    def test_contracts_about_the_bits_of_a_word(self):
        rows = self.answers("""pub fn quotes(s:Bytes)->u64 !{}
  ensures all(0,64,|k| (out>>k & 1 != 0) == (k<s.len && s[k]==34))
= mark_byte(s,0,34)

pub fn most(s:Bytes)->u64 !{}
  ensures all(0,63,|k| (out>>k & 1 != 0) == (k<s.len && s[k]==34))
= mark_byte(s,0,34)

pub fn right(x:u64,n:usize)->u64 !{}
  requires n<64
  ensures out<=x
= x>>n
""", quotes="unique", most="open", right="open")
        for row in rows:
            if row["name"] == "most":  # The highest bit is large in any case. That is no reason to show a long text.
                self.assertLess(row["inputs"]["s"]["len"], 64)

    def test_vectors_differ_in_their_length_and_in_their_contents(self):
        source = """pub fn blur(mut xs:Vec[u8])->Unit !{state} ensures xs.len==old(xs.len) = ()
pub fn trim(mut xs:Vec[u8])->Unit !{state}
  ensures xs.len<=old(xs.len) && all(0,xs.len,|i| xs[i]==old(xs[i]))
= ()
pub fn same(mut xs:Vec[u8])->Unit !{state}
  ensures xs.len==old(xs.len) && all(0,xs.len,|i| xs[i]==old(xs[i]))
= ()
"""
        for row in self.answers(source, blur="open", trim="open", same="unique"):
            self.assertEqual(row["differs"], ["xs"])

    def test_the_choice_can_be_inside_a_record_of_vectors(self):
        source = """pub type Bag = {items:Vec[u8]}
pub fn sort(mut bag:Bag)->Unit !{state}
  ensures bag.items.len==old(bag.items.len)
= ()
"""
        for program in self.programs(source, "sort"):
            fn, = program.targets
            for report in (outcomes.examine(program, fn), outcomes.summary(program, fn)):
                self.assertEqual(report["status"], "open", report)
                self.assertEqual(report["differs"], ["bag"])
                left, right = report["allowed"]
                self.assertFalse(evaluate.same(program, fn.output_slots["bag"], left["bag"], right["bag"]))
                for allowed in report["allowed"]:
                    self.assertTrue(evaluate.permits(program, fn, report["inputs"], allowed))

    def test_another_body_could_store_another_function(self):
        source = (builds.EXAMPLES / "routes.slop").read_text()+"""pub type Option[T] = None | Some(T)
pub fn hold(mut table:Vec[Action])->Unit !{state}
  ensures table.len==old(table.len) && all(0,table.len,|j| table[j]==old(table[j]))
= ()
pub fn cut(mut table:Vec[Action])->Unit !{state}
  ensures table.len<=old(table.len) && all(0,table.len,|j| table[j]==old(table[j]))
= ()
pub fn maybe(b:Bool,next:Action)->Option[Action] !{}
  ensures out==(if b then Some(next) else None)
= if b then Some(next) else None
"""
        for program in self.programs(source, "main"):
            rows = {row["name"]: row for row in outcomes.review(program)}
            self.assertEqual((rows.pop("main")["status"], rows["cut"]["status"], rows.pop("cut")["differs"]),
                             ("unique", "open", ["table"]))
            self.assertEqual(rows.keys(), {"replace", "hold", "maybe"})
            for row in rows.values():
                # Two raw cells can name one function. That is no difference,
                # but the proof has seen only the functions stored here.
                self.assertEqual(row["status"], "unknown")
                self.assertIn("nothing stores yet", row["detail"])
        steps = """pub type Step = static fn(u8)->u8 !{}
fn up(n:u8)->u8 !{} ensures out==(if n==255 then 0 else n+1) = n+%1
fn down(n:u8)->u8 !{} ensures out==(if n==0 then 255 else n-1) = n-%1
"""
        choose = steps+"pub fn choose(b:Bool)->Step !{} ensures out==(if b then up else down) = if b then up else down\n"
        self.answers(choose, choose="unknown")
        # The first draft stores only up and the second only down. Each
        # contract has a body, so neither draft may say that it has none.
        climb = steps+"pub fn climb()->Step !{} ensures out(3)==4 = up\n"
        for source, name, body in ((choose, "choose", "up"), (climb, "climb", "down")):
            for error in self.drafts(source, name, body):
                self.assertEqual([row["status"] for row in error["outcomes"]], ["unknown"])
                self.assertIn("nothing stores yet", error["outcomes"][0]["detail"])

    def test_a_caller_elsewhere_could_pass_another_function(self):
        source = """pub type Step = static fn(u8)->u8 !{}
pub type Job = {step:Step,n:u8}
fn up(n:u8)->u8 !{} ensures out==(if n==255 then 0 else n+1) = n+%1
fn down(n:u8)->u8 !{} ensures out==(if n==0 then 255 else n-1) = n-%1
pub fn pick(step:Step,n:u8)->u8 !{} RULE = n
fn main()->usize !{} ensures out==0 = { let a=pick(up,0)
 0 }
"""
        second = source.replace("pick(up,0)", "pick(up,0)\n let b=pick(down,0)")
        # Only up is stored. The contract says nothing about any other step.
        rule = "ensures step==up ==> out==n"
        self.answers(source.replace("RULE", rule), main="unique", pick="unknown")
        self.answers(second.replace("RULE", rule), main="unique", pick="open")
        for program in self.programs(source.replace("RULE", rule), "main"):
            row = next(row for row in outcomes.review(program) if row["name"] == "pick")
            self.assertIn("an argument can hold a function that nothing stores yet", row["detail"])
        for rule, status in (("requires step==up ensures step==up ==> out==n", "unique"), ("ensures out==n", "unique"),
                             ("ensures (if step==up then out==n else out==n)", "unique"),
                             ("ensures step!=down ==> out==n", "unknown"),
                             ("ensures step(0)==1 ==> out==n", "unknown")):
            with self.subTest(rule=rule):
                self.answers(source.replace("RULE", rule), main="unique", pick=status)
        nested = source.replace("step:Step,n:u8)->u8 !{} RULE = n",
                                "job:Job)->u8 !{} ensures job.step==up ==> out==job.n = job.n")
        nested = nested.replace("pick(up,0)", "pick(Job(up,0))")
        self.answers(nested, main="unique", pick="unknown")
        # Two arguments can hold two functions that this program doesn't know.
        two = source.replace("pick(step:Step", "pick(step also:Step").replace("pick(up,0)", "pick(up,up,0)")
        for rule, status in (("ensures step==also || step==up || also==up ==> out==n", "unknown"),
                             ("ensures step!=also || step==also ==> out==n", "unique")):
            with self.subTest(rule=rule):
                self.answers(two.replace("RULE", rule), main="unique", pick=status)

    def test_a_draft_that_prints_nothing_says_nothing_about_the_output(self):
        source = """pub fn tell(n:usize)->usize !{io}
  ensures out==n && (stdout=="" || stdout=="!")
= n
"""
        for row in self.answers(source, tell="open"):
            self.assertEqual(row["differs"], ["stdout"])
        # Without a row the compiler infers one from the body.
        self.answers(source.replace(" !{io}", ""), tell="open")
        self.answers(source.replace("!{io}", "!{}"), tell="unique")
        for error in self.drafts(source.replace('(stdout=="" || stdout=="!")', 'stdout=="!"'), "tell", "n"):
            self.assertEqual([row["status"] for row in error["outcomes"]], ["unique"])
        hello = (builds.EXAMPLES / "hello.slop").read_text()
        for error in self.drafts(hello, "main", "()"):
            self.assertEqual([row["status"] for row in error["outcomes"]], ["unique"])

    def test_a_stream_that_the_contract_leaves_out_stays_empty(self):
        source = """pub fn tell(n:usize)->usize !{io} ensures out==n && stdout.len<=1 = n
pub fn hush(n:usize)->usize !{} ensures out==n && stdout.len<=1 = n
pub fn hide(stdout:usize)->usize ensures out==stdout = stdout
"""
        one = {"len": 1, "default": 33, "items": []}
        for program in self.programs(source, "tell"):
            tell, hush, hide = program.functions.values()
            self.assertEqual([evaluate.writable(fn) for fn in (tell, hush, hide)], [("stdout",), (), ()])
            for fn in (tell, hush):
                self.assertIs(evaluate.permits(program, fn, {"n": 3}, {"out": 3, "stdout": one}), fn is tell)
        # An unproved body can still write where its contract says nothing.
        stray = "fn stray(n:usize)->usize ensures out==n && stdout.len<=1 = {\n  err_line(\"no\")\n  n\n}\n"
        self.source.write_text(stray)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="stray")
        program = contracts.Program(focus_proof.native([*command, "--proof-input"]))
        fn, = program.targets
        self.assertEqual(evaluate.call(program, fn, {"n": 3})["stderr"]["len"], 3)
        for text, allowed in ((one, False), ({**one, "len": 0}, True)):
            self.assertIs(evaluate.permits(program, fn, {"n": 3}, {"out": 3, "stdout": one, "stderr": text}), allowed)

    def test_only_an_example_that_passes_both_ways_is_shown(self):
        for program in self.programs(LOOSE, "pick"):
            for verdicts in ([False, False], [True, False], [False, True]):
                with patch.object(evaluate, "permits", side_effect=[*verdicts, True]):
                    row, = outcomes.review(program)
                self.assertEqual(row["status"], "unknown")
                self.assertIn("could not confirm", row["detail"])
                self.assertNotIn("allowed", row)
            text = "\n".join(focus_proof.permitted([row]))
            self.assertEqual(text, "Could not tell if pick allows more than one result: "+row["detail"])
            with patch.object(evaluate, "same", return_value=True):
                row, = outcomes.review(program)
            self.assertEqual(row["status"], "unknown")
        # The input has to meet the preconditions too.
        for program in self.programs(LOOSE.replace("  ensures", "  requires xs.len>0\n  ensures"), "pick"):
            fn, = program.targets
            empty = {"xs": {"len": 0, "default": 0, "items": []}}
            with self.assertRaisesRegex(focus_proof.Failure, "could not confirm"):
                outcomes.describe(program, fn, empty, [{"out": 1}, {"out": 2}])

    def test_trouble_with_the_question_never_replaces_the_proof(self):
        import z3

        for program in self.programs(LOOSE, "pick"):
            evidence, model = program.evidence, outcomes.example
            problems = [focus_proof.Failure("unknown", "stopped"), evaluate.Unsupported("stopped"), KeyError("stopped"),
                        RecursionError("stopped"), *(() if program.replaying else (z3.Z3Exception("stopped"),))]
            for problem in problems:
                with patch.object(outcomes, "example", side_effect=problem):
                    row, = outcomes.review(program)
                self.assertEqual(row["status"], "unknown")
                self.assertIn("stopped", row["detail"])
                self.assertIs(program.evidence, evidence)
            # A search for a smaller example can stop. The first one still counts.
            answers = iter([model])
            with patch.object(outcomes, "example", side_effect=lambda *args: next(answers, self.stop)(*args)):
                row, = outcomes.review(program)
            self.assertEqual(row["status"], "open")

    @staticmethod
    def stop(*args):
        raise focus_proof.Failure("unknown", "stopped")

    def test_each_function_has_its_own_budget(self):
        source = LOOSE+EXACT.replace("pick", "take")
        for program in self.programs(source, "pick"):
            with patch.object(certificates, "Evidence", wraps=certificates.Evidence) as made:
                self.assertEqual(len(outcomes.review(program)), 2)
            self.assertEqual(made.call_count, 2 if program.replaying else 0)

    def test_the_answers_cover_the_entry_file_and_the_selected_function(self):
        (self.work / "other.slop").write_text(LOOSE.replace("pick", "other"))
        source = """use other.{other}
fn inner(n:usize)->usize !{} ensures out==n = n
pub fn idle(n:usize)->Unit !{} = ()
pub fn small(n:usize)->Unit !{} requires n<5 ensures n<9 = ()
pub fn pick(in xs:[u8])->usize !{} ensures out<=255 = other(xs)
"""
        self.answers(source, pick="open")
        self.source.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="inner")
        rows = outcomes.review(verified.build_unit(command, library=True)[2])
        self.assertEqual({row["name"]: row["status"] for row in rows}, {"inner": "unique", "pick": "open"})

    def test_a_contract_needs_a_meaning_and_proved_helpers(self):
        half = "fn half(n:usize)->usize !{} requires n>0 ensures out==n/2 = n/2\n"
        for contract, why in (("ensures out==n/m", "divisor"), ("ensures out==half(n)", "precondition"),
                              ("ensures out==xs[n]", "outside the slice"), ("requires xs[n]>0 ensures out==1", "outside the slice"),
                              ("ensures out==(n<<m)", "shift")):
            source = f"{half}pub fn pick(in xs:[u8],n m:usize)->usize !{{}} {contract} = 0\n"
            # The error already says why there is no answer.
            for error in self.drafts(source, "pick", "0"):
                self.assertEqual(error["function"], "pick")
                self.assertIn(why, error["message"])
                self.assertNotIn("outcomes", error)
            # An error in another function comes first, before the proof reaches this contract.
            source += "fn wrong()->usize !{} ensures out==1 = 2\n"
            for error in self.drafts(source, "pick", "wrong()"):
                self.assertEqual((error["function"], [row["status"] for row in error["outcomes"]]), ("wrong", ["unknown"]))
                self.assertIn(why, error["outcomes"][0]["detail"])
        source = half.replace("= n/2", "= n")+"pub fn pick(n:usize)->usize !{} requires n>0 ensures out==half(n) = 0\n"
        for error in self.drafts(source, "pick", "1"):
            self.assertIn("its contract uses half, which is not proved yet", error["outcomes"][0]["detail"])

    def test_the_failing_input_keeps_every_value(self):
        # Exactly one result meets each contract, and only for these inputs.
        # An answer about any other input would say that there is none.
        cells = "in xs:[u8]", "xs.len==3 && xs[0]==7 && xs[1]==9 && xs[2]==7"
        cases = (cells, ("in xs:[u8]", "xs.len==1 && xs[0]==200"), ("in xs:[u8]", "xs.len==100"), ("b:Bool", "!b"),
                 ("b:Bool", "b"), ("n:i8", "n==-3"), ("o:Option[u8]", "o==None"), ("o:Option[u8]", "o==Some(4)"),
                 ("k:Kind", "k==Text(5)"), ("k:Kind", "k==Empty"), ("p:Pair", "p.lo==3 && p.hi==4"),
                 ("mut xs:Vec[u16]", "xs.len==2 && xs[0]==1 && xs[1]==300"),
                 ("r:Result[u8,u8]", "match r { Ok(v) => v==4, Err(e) => false }"),
                 ("r:Result[u8,u8]", "match r { Ok(v) => false, Err(e) => e==6 }"), ("s:Step", "s==down"))
        types = """pub type Option[T] = None | Some(T)
pub type Kind = Empty | Text(u8)
pub type Pair = {lo:u8,hi:u8}
pub type Step = static fn(u8)->u8 !{}
fn up(n:u8)->u8 !{} ensures out==(if n==255 then 0 else n+1) = n+%1
fn down(n:u8)->u8 !{} ensures out==(if n==0 then 255 else n-1) = n-%1
fn stored(b:Bool)->Step !{} ensures out==(if b then up else down) = if b then up else down
"""
        for argument, value in cases:
            state = "state" if argument.startswith("mut") else ""
            kept = "&& xs.len==old(xs.len) && all(0,xs.len,|i| xs[i]==old(xs[i]))" if state else ""
            given = "old(xs.len)==2 && old(xs[0])==1 && old(xs[1])==300" if state else value
            source = f"{types}pub fn pick({argument})->usize !{{{state}}} {{0}} = 5\n"
            with self.subTest(argument=argument, value=value):
                for error in self.drafts(source.replace("{0}", f"requires {value} ensures out==5 {kept}"), "pick", "3"):
                    self.assertEqual([row["status"] for row in error["outcomes"]], ["unique"], error)
                if "100" in value:
                    continue  # Too long to fix cell by cell.
                # The same input has no result at all, although every other one does.
                rule = f"ensures (if {given} then out<0 else out==5) {kept}"
                for error in self.drafts(source.replace("{0}", rule), "pick", "5"):
                    self.assertEqual([row["status"] for row in error["outcomes"]], ["none"], error)

    def test_another_functions_failure_is_no_answer_for_this_one(self):
        source = "pub fn good(n:usize)->usize !{} ensures n==0 ==> out==0 = 0\npub fn pick(n:usize)->usize !{} ensures out<0 = 0\n"
        self.source.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="good")
        with self.assertRaises(focus_proof.Failure) as caught:
            verified.build_unit(command, library=True)
        self.assertEqual((caught.exception.fields["function"], caught.exception.fields["inputs"]), ("pick", {"n": 0}))
        for program in self.programs(source.replace("out<0", "out==0"), "good"):
            with patch.object(outcomes, "impossible", return_value=True):
                rows = outcomes.review(program, failure=caught.exception.fields)
            self.assertEqual([(row["name"], row["status"]) for row in rows], [("good", "open"), ("pick", "none")])

    def test_a_result_that_cannot_be_computed_is_left_out(self):
        for program in self.programs(LOOSE, "pick"):
            with patch.object(evaluate, "call", side_effect=evaluate.Stopped("the program loops forever")):
                row, = outcomes.review(program)
            self.assertEqual((row["status"], row["confirmed"], row["not_evaluated"]),
                             ("open", True, "the program loops forever"))
            self.assertNotIn("computed", row)

    def test_an_example_too_large_to_evaluate_says_so(self):
        source = LOOSE.replace("  ensures", "  requires xs.len>5000000\n  ensures")
        for program in self.programs(source, "pick"):
            row, = outcomes.review(program)
            self.assertEqual((row["status"], row["confirmed"]), ("open", False))
            text = "\n".join(focus_proof.permitted([row]))
            self.assertIn("Could not confirm this example by working out the contract: " + row["detail"], text)
            self.assertIn("Could not run pick on this input: " + row["not_evaluated"], text)
        # The body runs, but its result is too much work to check. The proof has just accepted it.
        source = """pub fn three(n:usize)->usize !{}
  requires n>=2000000
  ensures all(0,n,|i| i+out<n+8) && out<=7
= 3
"""
        for program in self.programs(source, "three"):
            row, = outcomes.review(program)
            self.assertEqual((row["status"], row["confirmed"], row["computed"]), ("open", False, {"out": 3}))
            self.assertNotIn("accepted", row)
            text = "\n".join(focus_proof.permitted([row]))
            self.assertIn("  Your code gives out=3\n  Could not check that result against the contract: "+row["not_checked"], text)
            self.assertNotIn("rejects", text)
            self.assertNotIn("Could not run", text)

    def test_an_input_the_contract_excludes_shows_nothing(self):
        source = LOOSE.replace("  ensures", "  requires xs.len>0\n  ensures")
        empty = {"xs": {"len": 0, "default": 0, "items": []}}
        for program in self.programs(source, "pick"):
            row, = outcomes.review(program, failure={"function": "pick", "inputs": empty})
            self.assertEqual(row["status"], "open")
            # The proof about these exact values needs the precondition as well.
            with patch.object(evaluate, "admits", return_value=True):
                row, = outcomes.review(program, failure={"function": "pick", "inputs": empty})
            self.assertEqual(row["status"], "none")

    def test_byte_counts_need_a_confirmed_example(self):
        source = """pub fn keep(src:Bytes)->Bytes !{} ensures count_byte(out,10)==count_byte(src,10) = src
"""
        for program in self.programs(source, "keep"):
            row, = outcomes.review(program)
            self.assertEqual(row["status"], "open")
            self.meaningful(program, row)
            # Z3 treats a count as an unknown number. Without a check it proves nothing.
            with patch.object(evaluate, "permits", side_effect=evaluate.Unsupported("no")):
                row, = outcomes.review(program)
            self.assertEqual(row["status"], "open" if program.replaying else "unknown")

    def test_questions_stay_out_of_the_certificate(self):
        self.source.write_text(LOOSE)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="pick")
        program = verified.build_unit(command, library=True, no_z3=True)[2]
        evidence, before = program.evidence, len(program.evidence.questions)
        self.assertEqual([row["status"] for row in outcomes.review(program)], ["open"])
        self.assertIs(program.evidence, evidence)
        self.assertEqual(len(evidence.questions), before)
        proof = self.work / "pick.proof"
        certify.certify(self.source, compiler=builds.COMPILER, output=proof, library="pick")
        saved = proof.read_bytes()
        plain = json.loads(self.invoke("check", "--library", "pick", "--proof", proof).stdout)
        asked = json.loads(self.invoke("check", "--library", "pick", "--proof", proof, "--outcomes").stdout)
        self.assertEqual(asked.pop("outcomes")[0]["status"], "open")
        self.assertEqual(asked, plain)
        self.assertEqual(proof.read_bytes(), saved)


class Commands(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    invoke = builds.VerifiedBuild.invoke

    def focus(self, *options, data=None):
        return subprocess.run([builds.SLOP, "focus", "pick", "--file", self.source, "--prove", *options], input=data,
                              capture_output=True, cwd=self.work, env=self.env, timeout=30, check=False)

    def test_check_lists_each_public_contract(self):
        self.source.write_text(LOOSE+"fn main()->usize !{} ensures out==0 = 0\n")
        for route in ((), ("--no-z3",)):
            report = json.loads(self.invoke("check", "--outcomes", *route).stdout)
            self.assertEqual({row["name"]: row["status"] for row in report["outcomes"]}, {"main": "unique", "pick": "open"})
            text = self.invoke("check", "--outcomes", *route, as_json=False).stdout.decode()
            self.assertIn("main allows one result for each input\n", text)
            self.assertIn("pick allows more than one result for the same input\n  pick(xs=", text)
            self.assertEqual(text.count("(what your code does)"), 1)
        self.assertNotIn("outcomes", json.loads(self.invoke("check").stdout))

    def test_a_module_without_main(self):
        self.source.write_text(EXACT)
        self.invoke("check", status=1)
        report = json.loads(self.invoke("check", "--library", "pick", "--outcomes").stdout)
        self.assertEqual((report["proved"], report["outcomes"][0]["status"]), ("pick", "unique"))
        self.assertNotIn("executable_proof", report)
        broken = EXACT.replace("widen(xs[0])", "1")
        self.source.write_text(broken)
        error = json.loads(self.invoke("check", "--library", "pick", status=1).stderr)
        self.assertEqual(error["code"], "postcondition")

    def test_focus_and_its_sessions(self):
        self.source.write_text(LOOSE)
        for route in ((), ("--no-z3",)):
            result = self.focus("--outcomes", "--json", *route)
            report = json.loads(result.stdout)
            row, = report["outcomes"]
            self.assertEqual((row["name"], row["status"]), ("pick", "open"))
            text = self.focus("--outcomes", *route).stdout.decode()
            self.assertIn("pick allows more than one result for the same input\n", text)
        self.assertNotIn("outcomes", json.loads(self.focus("--json").stdout))
        edits = b'{"replace":["widen(xs[0])","255"]}\n{"replace":["widen(xs[0])","256"]}\n'
        _, good, bad = map(json.loads, self.focus("--session", "--outcomes", data=edits).stdout.splitlines())
        # The body changed only for a slice with a byte in it.
        self.assertEqual(good["outcomes"][0]["status"], "open")
        self.assertEqual(bad["error"]["code"], "postcondition")

    def test_a_contract_can_be_questioned_before_the_body_is_right(self):
        body = "if xs.len==0 then 0 else widen(xs[0])"
        for route in ((), ("--no-z3",)):
            self.source.write_text(LOOSE.replace(body, "300"))
            failed = self.focus("--outcomes", "--json", *route)
            self.assertEqual((failed.returncode, failed.stdout), (1, b""))
            error = json.loads(failed.stderr)
            self.assertEqual(error["code"], "postcondition")
            row, = error["outcomes"]
            self.assertEqual((row["status"], row["confirmed"], row["computed"]), ("open", True, {"out": 300}))
            # A wrong result is reported but never listed as allowed.
            self.assertTrue(all(item["out"] <= 255 for item in row["allowed"]))
            text = self.focus("--outcomes", *route).stderr.decode()
            self.assertIn("pick allows more than one result for the same input\n", text)
            self.assertIn("Your code gives out=300, which the contract rejects", text)
            self.assertNotIn("what your code does", text)
            self.assertNotIn("outcomes", json.loads(self.focus("--json", *route).stderr))
            _, bad = map(json.loads, self.focus("--session", "--outcomes", *route, data=b'{"body":"256"}\n').stdout.splitlines())
            self.assertEqual(bad["error"]["outcomes"][0]["status"], "open")
            # An undefined contract has no results to compare.
            self.source.write_text(LOOSE.replace("out<=255", "xs[0]<=out").replace(body, "300"))
            error = json.loads(self.focus("--outcomes", "--json", *route).stderr)
            self.assertEqual(error["code"], "contract_bounds")
            self.assertNotIn("outcomes", error)

    def test_a_contract_that_no_result_can_meet(self):
        said = "pick allows no result for this input, so no body can meet its contract\n"
        for route in ((), ("--no-z3",)):
            self.source.write_text(IMPOSSIBLE)
            error = json.loads(self.focus("--outcomes", "--json", *route).stderr)
            row, = error["outcomes"]
            self.assertEqual((error["code"], row["status"], row["inputs"]), ("postcondition", "none", error["inputs"]))
            self.assertEqual((row["inputs"]["b"], row["inputs"]["o"], row["inputs"]["p"]["lo"]), (True, {"Some": -3}, 3))
            self.assertIn(said, self.focus("--outcomes", *route).stderr.decode())
            # One more allowed result, and the body is to blame again.
            self.source.write_text(IMPOSSIBLE.replace("out<0", "out<2").replace("= 0\n", "= 7\n"))
            error = json.loads(self.focus("--outcomes", "--json", *route).stderr)
            self.assertEqual((error["code"], error["outcomes"][0]["status"]), ("postcondition", "open"))
            # Without a proved body, some inputs might have no result at all.
            self.source.write_text(EXACT.replace("widen(xs[0])", "1"))
            text = self.focus("--outcomes", *route).stderr.decode()
            self.assertIn("pick allows at most one result for each input\n", text)
            self.assertNotIn(said, text)

    def test_a_cache_changes_no_answer(self):
        self.source.write_text(LOOSE)
        cache = self.work / "cache"
        plain = json.loads(self.invoke("check", "--library", "pick", "--outcomes").stdout)
        for reused in (0, 1):
            run = self.invoke("check", "--library", "pick", "--outcomes", "--cache-dir", cache, "--cache-stats")
            self.assertEqual(json.loads(run.stderr)["reused"], reused)
            self.assertEqual(json.loads(run.stdout)["outcomes"], plain["outcomes"])
            report = json.loads(self.focus("--outcomes", "--json", "--cache-dir", cache).stdout)
            self.assertEqual(report["outcomes"], plain["outcomes"])

    def test_an_example_that_cannot_be_listed(self):
        # Z3 may describe a long result by a rule and never list its bytes.
        self.source.write_text("""pub fn pick(src:Bytes)->Bytes !{}
  requires src.len==4096
  ensures out.len==4096 && all(0,4096,|i| out[i]<=src[i])
= src
""")
        for route in ((), ("--no-z3",)):
            report = json.loads(self.invoke("check", "--library", "pick", "--outcomes", *route).stdout)
            self.assertIn(report["outcomes"][0]["status"], ("open", "unknown"))
            failed = self.focus("--outcomes", "--json", "--body", '""', *route)
            error = json.loads(failed.stderr)
            self.assertEqual((failed.returncode, error["code"]), (1, "postcondition"))
            self.assertIn(error["outcomes"][0]["status"], ("open", "unknown"))
            edits = b'{"body":"\\"\\""}\n{"body":"src[0..4096]"}\n'
            _, bad, good = map(json.loads, self.focus("--session", "--outcomes", *route, data=edits).stdout.splitlines())
            self.assertEqual((bad["error"]["code"], good["proved"]), ("postcondition", "pick"))

    def test_short_results_are_listed(self):
        self.source.write_text("pub fn pick(src:Bytes)->Bytes !{} requires src.len>1 ensures out.len==1 = src[0..1]\n")
        for route in ((), ("--no-z3",)):
            text = self.invoke("check", "--library", "pick", "--outcomes", *route, as_json=False).stdout.decode()
            self.assertRegex(text, r"  pick\(src=\[\d+, \d+\]\)\n  → out=\[\d+\]\n  → out=\[\d+\] \(what your code does\)\n")

    def test_a_preview_prints_only_the_source(self):
        self.source.write_text(LOOSE)
        edit = "--body", "0", "--preview", "--outcomes"
        self.assertEqual((self.focus(*edit).returncode, self.focus(*edit).stdout), (2, b""))
        report = json.loads(self.focus(*edit, "--json").stdout)
        self.assertEqual((report["outcomes"][0]["status"], report["edits"][0]["text"]), ("open", "0"))

    def test_options_apply_only_where_they_make_sense(self):
        self.source.write_text(LOOSE)
        for command in (["build", "--outcomes", self.source, "-o", self.output], ["run", "--outcomes", self.source],
                        ["check", "--no-verify", "--outcomes", self.source],
                        ["check", "--outcomes", "--outcomes", self.source],
                        ["check", "--library", "main", self.source], ["check", "--library", self.source],
                        ["check", "--library", "pick", "--keep-checks", self.source],
                        ["build", "--library", "pick", self.source, "-o", self.output],
                        ["focus", "pick", "--file", self.source, "--outcomes"]):
            with self.subTest(command=command):
                result = subprocess.run([builds.SLOP, *command], capture_output=True, cwd=self.work, env=self.env,
                                        timeout=30, check=False)
                self.assertEqual(result.returncode, 2, result.stderr[-300:])
                self.assertFalse(result.stdout)


if __name__ == "__main__":
    unittest.main()
