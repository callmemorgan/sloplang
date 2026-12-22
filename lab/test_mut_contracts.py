"""A call with writable arguments returns one correlated outcome."""

from itertools import product
import json
import shlex
import sys
import unittest

from lab import test_focus_proof as focus, test_induction as induction, test_policy as policy
from lab import test_verified as builds, verified
from tools import certify


CURSOR = builds.EXAMPLES / "cursor.slop"
ACCEPT = builds.EXAMPLES / "accept.slop"
MAIN = "fn main()->usize ensures out==0 = 0\n"
POLL = """fn poll(mut at:usize)->Bool
 requires at<=4
 ensures out==(old(at)<4) && at==old(at)+1
= {
 at=at+1
 at<=4
}
fn main()->usize ensures out==5 = {
 let mut at=0
 let mut left=4
 while poll(mut at) invariant at+left==4 decreases left {
  left=left-1
 }
 at
}
"""
RESET = """fn restart(mut fuel:usize)->Bool ensures out && fuel==1 = {
 fuel=1
 true
}
fn main()->usize ensures out==0 = {
 let mut fuel=0
 while restart(mut fuel) decreases fuel { fuel=fuel-1 }
 fuel
}
"""


class MutableResults(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    verify = induction.InductionTests.verify
    native = induction.InductionTests.native

    def test_left_to_right_and_an_overwritten_write(self):
        source = CURSOR.read_text()
        self.verify(source)
        wrong = self.query("digits", "--body", "reserve(mut at,1)*100+at*10+reserve(mut at,1)", expect=1)
        self.assertEqual(wrong["code"], "postcondition")
        self.assertEqual(wrong["outcome"]["at"], wrong["inputs"]["at"] + 2)
        self.assertEqual(wrong["outcome"]["out"], 111*wrong["inputs"]["at"]+11)
        self.assertEqual(self.entry.read_text(), source)
        self.verify(source.replace("prove at==start+2", "prove at==start+1"), "assertion")
        # The assignment happens after all writes in the right operand.
        self.verify(source.split("// Read")[0]+"""pub fn f(mut n:usize)->usize
 requires n<usize.max ensures n==old(n) && out==old(n)
= {
 n=reserve(mut n,1)
 n
}
"""+MAIN)

    def test_whole_record_snapshot_and_disjoint_fields(self):
        source = """type Pair = {x:usize,y:usize}
fn turn(mut a b:usize)->usize ensures a==old(b) && b==old(a) && out==old(a) =
 { let saved=a
   a=b
   b=saved
   saved }
fn compare(before:Pair,value:usize,after:Pair)->Bool
 ensures out==(value==before.x && before.x==after.y && before.y==after.x)
= value==before.x && before.x==after.y && before.y==after.x
fn main()->usize ensures out==0 = {
 let mut p=Pair(2,3)
 if compare(p,turn(mut p.x,mut p.y),p) then 0 else 1
}
"""
        self.native(source)
        self.verify(source.replace("b=saved", "b=a"), "postcondition")
        self.verify(source.replace("mut p.y", "mut p.x"), "loan_conflict")

    def test_preconditions_see_changes_even_in_one_expression(self):
        source = """fn take(mut x:usize)->usize requires x>0 ensures x==old(x)-1 && out==old(x) =
 { let n=x
   x=x-1
   n }
pub fn f(mut x:usize)->Bool requires x>=2 ensures x==old(x)-2 && out =
 take(mut x)>take(mut x)
"""+MAIN
        self.verify(source)
        error = self.verify(source.replace("x>=2", "x>=1"), "precondition")
        self.assertEqual(error["inputs"], {"x": 1})
        self.assertEqual(error["arguments"], {"x": 0})

    def test_short_circuits_and_selected_branch(self):
        source = """fn tick(mut x:usize)->Bool requires x<10 ensures x==old(x)+1 && out =
 { x=x+1
   true }
pub fn f(mut x:usize,left:Bool)->Bool requires x<10
 ensures x==old(x)+1 && out
= {
 let a=left && tick(mut x)
 let b=left || tick(mut x)
 if a then b else !left && b
}
"""+MAIN
        self.verify(source)
        issue = self.verify(source.replace("let b=left ||", "let b=left &&"), "precondition")
        self.assertEqual(issue["inputs"], {"left": True, "x": 9})

    def test_error_retains_previous_writes_and_skips_later_operands(self):
        source = """fn step(mut n:usize,fail:Bool)->Result[usize,usize]
 requires n<=8
 ensures n==old(n)+1
 ensures match out { Ok(k)=>!fail && k==n, Err(k)=>fail && k==n }
= {
 n=n+1
 if fail { return Err(n) }
 Ok(n)
}
pub fn f(mut n:usize,fail:Bool)->Result[usize,usize]
 requires n<=6
 ensures n==old(n)+(if fail then 2 else 3)
 ensures match out { Ok(k)=>!fail && k==3*old(n)+6, Err(k)=>fail && k==n }
= Ok(step(mut n,false)?+step(mut n,fail)?+step(mut n,false)?)
fn main()->usize ensures out==0 = {
 let mut n=0
 match f(mut n,true) { Ok(k)=>2, Err(k)=>if n==2 && k==2 then 0 else 1 }
}
"""
        self.native(source)
        issue = self.verify(source.replace("then 2 else 3", "then 3 else 3"), "postcondition")
        self.assertTrue(issue["inputs"]["fail"])
        self.assertEqual(issue["outcome"]["n"], issue["inputs"]["n"]+2)

    def test_generic_and_recursive_results(self):
        source = """fn swap[T:Copy](mut slot:T,fresh:T)->T
 ensures slot==fresh && out==old(slot)
= { let before=slot
    slot=fresh
    before }
fn drain(mut left:usize)->usize
 ensures left==0 && out==old(left)
 decreases left*2+1
= if left==0 then 0 else 1+drain_after(mut left)
fn drain_after(mut left:usize)->usize
 requires left>0
 ensures left==0 && out==old(left)-1
 decreases left*2
= {
 left=left-1
 drain(mut left)
}
fn main()->usize ensures out==0 = {
 let mut n=3
 let mut b=false
 let before=swap(mut n,5)
 let flag=swap(mut b,true)
 if drain(mut n)==5 && n==0 && before==3 && !flag && b then 0 else 1
}
"""
        self.native(source)
        self.verify(source.replace("decreases left*2+1", "decreases left*2"), "recursive_decrease")

    def test_preserved_vector_prefix_and_returned_index(self):
        source = """fn append(mut xs:Vec[u16],item:u16)->usize !{alloc,state}
 requires xs.len<isize.max/2
 ensures out==old(xs.len) && xs.len==out+1 && xs[out]==item &&
         all(0,old(xs.len),|j| xs[j]==old(xs[j]))
= {
 let at=xs.len
 xs.push(item)
 at
}
fn main()->usize !{alloc,state} ensures out==0 = {
 let mut xs=Vec[u16]()
 let i=append(mut xs,4)
 let j=append(mut xs,8)
 if i==0 && j==1 && xs[i]==4 && xs[j]==8 then 0 else 1
}
"""
        self.native(source)
        self.verify(source.replace(" xs.push(item)\n at", " xs.push(item)\n xs.len"), "postcondition")

    def test_mutating_test_exit_and_frame(self):
        self.native(POLL, 5)
        self.native(POLL.replace("left=left-1", "left=left-1\n  continue"), 5)
        self.verify(POLL.replace("out==5", "out==4"), "postcondition")
        self.verify(POLL.replace("invariant at+left==4 ", ""), "precondition")
        for early in ("if at==3 { break }", "if at==3 { return at }"):
            self.native(POLL.replace("left=left-1", early+"\n  left=left-1")
                        .replace("at+left==4", "at+left==4 && at<3").replace("out==5", "out==3"), 3)

    def test_a_true_guard_cannot_reset_the_measure(self):
        issue = self.verify(RESET, "loop_decrease")
        self.assertEqual(issue["outcome"], {"before": 1, "after": 1})
        self.assertEqual(issue["contract_calls"], ["restart", "restart"])
        self.verify(RESET.replace("fuel=fuel-1", "fuel=fuel-1\n continue"), "loop_decrease")
        self.verify(RESET.replace("fuel=fuel-1", "break").replace("out==0", "out==1"))
        self.verify(RESET.replace("fuel=fuel-1", "fuel=fuel"), "loop_decrease")

    def test_every_two_state_loop_with_a_mutating_guard(self):
        # A guard maps each input to a new state and a continue flag.
        # Check every combination of the guard and body on {0,1}.
        maps = tuple(product((0, 1), repeat=2))
        for guard, take, body in product(maps, repeat=3):
            with self.subTest(guard=guard, take=take, body=body):
                source = f"""fn step(mut i:usize)->Bool requires i<=1
 ensures i==(if old(i)==0 then {guard[0]} else {guard[1]})
 ensures out==((if old(i)==0 then {take[0]} else {take[1]})==1)
= {{
 let before=i
 i=if before==0 then {guard[0]} else {guard[1]}
 (if before==0 then {take[0]} else {take[1]})==1
}}
pub fn run(mut i:usize)->Unit requires i<=1 ensures i<=1 = {{
 while step(mut i) invariant i<=1 decreases i {{
   i=if i==0 then {body[0]} else {body[1]}
 }}
}}
"""+MAIN
                valid = True
                for i in (0, 1):
                    if take[i]:
                        before = guard[i]
                        after = body[before]
                        valid &= after < before and (not take[after] or guard[after] < before)
                self.verify(source, None if valid else "loop_decrease")

    def test_mixed_words_are_proved_against_full_call_equations(self):
        source = """fn bump(mut n:u32,by:u32)->u32
 ensures n==(old(n)*3+by)%4294967296 && out==n^by
= { n=n*%3+%by
    n^by }
fn main()->Unit = {
 let mut a=u32(2454155475)
 let mut b=u32(1842064464)
 let value=bump(mut a,533) ^ (bump(mut a,255) | bump(mut b,963))
 prove value==VALUE && a==FIRST && b==SECOND
}
"""
        a, b = 2454155475, 1842064464
        first = (a*3+533) % 2**32
        a, b = (first*3+255) % 2**32, (b*3+963) % 2**32
        expected = (first ^ 533) ^ ((a ^ 255) | (b ^ 963))
        source = source.replace("FIRST", str(a)).replace("SECOND", str(b))
        self.verify(source.replace("VALUE", str(expected)))
        self.verify(source.replace("VALUE", str(expected ^ 1)), "assertion")

    def test_mutable_test_stops_at_first_mismatch(self):
        source = ACCEPT.read_text()
        self.verify(source)
        bad = self.query("accept", "--replace", "if found", "if at<src.len", expect=1)
        self.assertEqual(bad["code"], "postcondition")
        issue = self.verify(source.replace("at+remaining==src.len", "at<=src.len"), "out_of_range")
        self.assertEqual(issue["function"], "prefix")
        self.verify(source.replace("at=at+1", "at=at+2"), "out_of_range")
        self.verify(source.replace("remaining=remaining-1", "remaining=remaining"), "loop_decrease")

    def test_a_call_can_write_a_stream_and_an_argument_and_return_a_value(self):
        source = r"""pub fn echo(mut count:usize,c:u8)->Bool !{state,io}
 requires count<usize.max
 ensures count==old(count)+1 && out==(c==10)
 ensures stdout==byte(c)
= {
 write_byte(c)
 count=count+1
 c==10
}
fn main()->usize !{state,io} ensures out==0 && stdout=="A\n" = {
 let mut count=0
 let stop=echo(mut count,65) || echo(mut count,10) || echo(mut count,33)
 if stop && count==2 then 0 else 1
}
"""
        self.verify(source)
        self.verify(source.replace('stdout=="A\\n"', 'stdout=="A\\n!"'), "postcondition")
        issue = self.verify(source.replace(" && out==(c==10)", ""), "vacuous_postcondition")
        self.assertEqual(issue["output"], "out")
        self.verify(source.replace("ensures stdout==byte(c)", ""), "missing_output_contract")

    def test_a_loop_test_can_change_one_field_and_leave_its_sibling_alone(self):
        source = """pub type Reader = {at:usize,end:usize}
fn step(mut i:usize,n:usize)->Bool
 requires i<=n ensures out==(old(i)<n) && i==old(i)+(if out then 1 else 0)
= {
 if i==n { return false }
 i=i+1
 true
}
pub fn read(mut self:Reader)->usize
 requires self.at<=self.end
 ensures self.end==old(self.end) && self.at==self.end && out==self.end-old(self.at)
= {
 let mut left=self.end-self.at
 while step(mut self.at,self.end)
  invariant self.at+left==self.end
  decreases left {
  left=left-1
 }
 self.end
}
"""+MAIN
        issue = self.verify(source, "postcondition")
        self.assertGreater(issue["inputs"]["self"]["at"], 0)
        self.verify(source.replace("let mut left", "let start=self.at\n let mut left")
                    .replace("\n self.end\n", "\n self.end-start\n"))

    def test_frozen_range_endpoints_and_a_nested_write(self):
        source = """fn next(mut at:usize)->usize
 requires at<usize.max ensures at==old(at)+1 && out==old(at)
= { at=at+1
    at-1 }
fn main()->usize ensures out==3 = {
 let mut n=0
 for i in next(mut n)..next(mut n) invariant n==2+i { n=n+1 }
 n
}
"""
        self.native(source, 3)
        self.verify(source.replace("out==3", "out==2"), "postcondition")
        self.verify(source.replace("n=n+1", "n=n+2"), "invariant_step")


class Replay(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("bare", "exec "+shlex.quote(sys.executable)+' -I -S "$@"')
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, CURSOR)
        self.bits = verified.native([*cmd, "--proof-input"])["usize_bits"]

    def test_saved_proofs_and_rejected_changes(self):
        for source, questions in ((CURSOR, 25), (ACCEPT, 27)):
            for target in ("native", "wasm32-wasi"):
                library = "label" if target == "native" and source == CURSOR else None
                base = "native" if target == "native" else "wasm"
                saved = source.with_name(f"{source.stem}-{base}.proof")
                args = ("--library", library) if library else ()
                fresh = certify.certify(source, compiler=builds.COMPILER, output=self.output,
                                        library=library, target=target)
                self.assertEqual(fresh["certificate"]["questions"], questions)
                for proof in (saved, self.output):
                    if proof == saved and base == "native" and self.bits != 64:
                        continue
                    result = self.call("certify", source, "--target", target, *args,
                                       "--json", "--recheck", proof)
                    report = json.loads(result.stdout)
                    self.assertEqual(report["functions"], fresh["functions"])
                    self.assertEqual(report["certificate"]["solver_queries"], 0)
                body = source.read_text().replace("at=at+size", "at=size").replace("at=at+1", "at=at")
                self.source.write_text(body)
                issue = self.call("certify", self.source, "--target", target, *args, "--json",
                                  "--recheck", self.output, status=1)
                self.assertEqual(json.loads(issue.stderr)["code"], "certificate_context")

    def test_linked_code_keeps_the_scalar_boundary(self):
        for tool in ("lib", "wasm"):
            if tool == "lib":
                if not builds.native_proof.supported(self.bits):
                    continue
                saved, args = "cursor-native.proof", ()
            else:
                if not policy.ZIG:
                    continue
                saved, args = "cursor-wasm.proof", ("--zig", policy.ZIG)
            flags = (tool, CURSOR, "--export", "label", "--proof", CURSOR.with_name(saved), "--json")
            for action in (("-o", self.output, *args), ("--recheck", self.output)):
                result = self.call(*flags, *action, timeout=120)
                report = json.loads(result.stdout)
                self.assertEqual(report["certificate"]["solver_queries"], 0)
                self.assertEqual(report["executable_proof"]["checker"], "integer_kernel")
                self.assertIn("label", [row["name"] for row in report["executable_proof"]["functions"]])
            bad = self.call(*flags, "--export", "digits", "-o", self.output, status=1)
            self.assertEqual(json.loads(bad.stderr)["code"], "code_export")
