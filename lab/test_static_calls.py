"""Store a function, select a provider and check only the path that calls it."""

from copy import deepcopy
import json
import os
import shlex
import subprocess
import sys
import unittest

from lab import (contracts, induction, integer_kernel, replay_terms, test_focus_proof as focus,
                 test_induction as loops, test_policy as policy, test_verified as builds, verified)
from tools import certify


STEPS = builds.EXAMPLES / "steps.slop"
DIRECTIONS = STEPS.read_text()
MAIN = "fn main()->Unit = ()\n"
RECORDS = """type Step = static fn(u8)->u8 !{}
type Job = Run(Step) | Stop
type Request = {next:Step,n:u8}
fn up(n:u8)->u8 requires n<255 ensures out==n+1 = n+1
fn down(n:u8)->u8 requires n>0 ensures out==n-1 = n-1
fn pick(b:Bool)->Job ensures out==(if b then Run(up) else Stop) = if b then Run(up) else Stop
fn advance(s:Request)->u8 requires s.n>0 && s.n<255
 ensures out==(if s.next==up then s.n+1 else s.n-1)
= { let f=s.next
 f(s.n) }
fn main()->usize ensures out==0 = {
 let mut f:Step=down
 let v=match pick(true) {Run(g)=>g(10), Stop=>f(10)}
 if v==11 && advance(Request(f,10))==9 then 0 else 1
}
"""
RECURSION = """type Node = {f:Walk}
type Walk = static fn(Node,usize)->usize !{}
fn down(n:Node,left:usize)->usize !{}
 ensures out==left
 decreases left
= {
 let f=n.f
 if left==0 then 0 else f(n,left-1)+1
}
fn main()->usize ensures out==0 = if down(Node(down),127)==127 then 0 else 1
"""
MAPPERS = """type Mapper[T] = static fn(T)->T !{}
fn apply[T:Copy](f:Mapper[T],x:T)->T !{} ensures out==f(x) = f(x)
fn main()->usize !{} ensures out==0 = {
 let f:Mapper[u8]=|n| n+%1
 let g:Mapper[u8]=|n| n*%2
 if apply(f,255)==0 && apply(g,255)==254 && f(10)==11 then 0 else 1
}
"""
OUTPUT = """type Say = static fn(u8)->Unit !{io}
fn hi(c:u8)->Unit ensures stdout==byte(c) = write_byte(c)
fn silent(c:u8)->Unit = ()
fn send(t:Say,c:u8)->Unit !{io}
 ensures (t==hi && stdout==byte(c)) || (t==silent && stdout=="")
= t(c)
fn main()->Unit !{io} ensures stdout=="A" = {
 send(hi,65)
 send(silent,66)
}
"""


class StoredFunctions(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    verify = loops.InductionTests.verify
    native = loops.InductionTests.native

    def test_dynamic_domain_and_each_possible_equation(self):
        _, report = self.verify(DIRECTIONS)
        step, = report["static_functions"]
        self.assertEqual(step["name"], "Step")
        self.assertEqual({t["name"] for t in step["targets"]}, {"up", "down"})
        caller = next(f for f in report["functions"] if f["name"] == "apply")
        self.assertEqual(caller["calls"], 1)
        self.assertEqual({t["callee"] for t in caller["proof_calls"]}, {"up", "down"})
        bad = self.query("bounce", "--replace", "choose(n<255)", "choose(true)", expect=1)
        self.assertEqual((bad["code"], bad["inputs"]), ("precondition", {"n": 255}))
        self.assertEqual(bad["arguments"]["step"]["function"], "up")
        self.assertEqual(bad["replay"]["status"], "reproduced")
        relaxed = DIRECTIONS.replace("if step==up then n<255 else n>0", "n<255")
        issue = self.verify(relaxed, "precondition")
        self.assertEqual((issue["callee"], issue["arguments"]), ("down", {"n": 0}))
        # The implementation check must still run without a proof application.
        actual = relaxed.replace("ensures out==step(n)", "ensures out!=n")
        self.assertEqual(self.verify(actual, "precondition")["callee"], "down")

    def test_reading_a_function_from_a_record_and_a_match(self):
        self.native(RECORDS)
        self.verify(RECORDS.replace("if b then Run(up) else Stop\nfn", "if b then Run(down) else Stop\nfn"),
                    "postcondition")
        self.verify(RECORDS.replace("s.next==up", "s.next==down"), "postcondition")
        self.verify(RECORDS.replace("Run(g)=>g(10)", "Run(g)=>g(255)"), "precondition")

    def test_returns_and_writable_function_slots(self):
        source = """type Step = static fn(u8)->u8 !{}
fn up(n:u8)->u8 !{} requires n<255 ensures out==n+1 = n+1
fn down(n:u8)->u8 !{} requires n>0 ensures out==n-1 = n-1
fn apply(f:Step,n:u8)->u8 !{}
 requires (if f==up then n<255 else n>0)
 ensures out==f(n)
= f(n)
fn select(mut f:Step,flag:Bool)->Step !{state}
 ensures out==old(f) && f==(if flag then up else down)
= {
 let before=f
 f=if flag then up else down
 before
}
fn main()->usize !{state} ensures out==0 = {
 let mut f:Step=down
 let mut prev=select(mut f,true)
 if apply(prev,255)==254 && apply(f,0)==1 then 0 else 1
}
"""
        self.native(source)
        self.verify(source.replace("out==old(f)", "out==f"), "postcondition")
        self.verify(source.replace("n<255 else n>0", "n<255 else n>=0"), "precondition")

    def test_argument_mutations_happen_once_left_to_right(self):
        source = """type Fold = static fn(usize,usize)->usize !{}
fn take(mut n:usize)->usize requires n<100 ensures n==old(n)+1 && out==old(n) =
 { let saved=n
   n=n+1
   saved }
fn first(a b:usize)->usize ensures out==a = a
fn last(a b:usize)->usize ensures out==b = b
fn main()->usize ensures out==0 = {
 let mut at=0
 let mut f:Fold=first
 let a=f(take(mut at),take(mut at))
 f=last
 let b=f(take(mut at),take(mut at))
 if at==4 && a==0 && b==3 then 0 else 1
}
"""
        self.native(source)
        self.verify(source.replace("at==4", "at==8"), "postcondition")
        self.verify(source.replace("a==0", "a==1"), "postcondition")
        self.verify(source.replace("b==3", "b==2"), "postcondition")

    def test_a_guarded_call_in_an_output_loop(self):
        source = """type Say = static fn(u8)->Unit !{io}
fn put(c:u8)->Unit ensures stdout==byte(c) = write_byte(c)
fn main()->Unit !{io} ensures stdout=="AAA" = {
 let say:Say=put
 for i in 0..3 invariant stdout.len==i && all(0,i,|j| stdout[j]==65) {
  say(65)
 }
}
"""
        self.verify(source)
        self.verify(source.replace("say(65)", "say(66)"), "invariant_step")

    def test_effects_follow_calls_and_only_one_provider_emits(self):
        _, report = self.verify(OUTPUT)
        rows = {f["name"]: f for f in report["functions"]}
        self.assertEqual(rows["main"]["writes"], ["stdout"])
        self.assertNotIn("writes", rows["silent"])
        self.verify(OUTPUT.replace('stdout=="A"', 'stdout=="AB"'), "postcondition")
        self.verify(OUTPUT.replace('ensures stdout=="A"', ''), "missing_output_contract")
        held = OUTPUT.split("fn send")[0]+"""fn main()->usize !{} ensures out==0 = {
 let f:Say=hi
 0
}
"""
        _, result = self.verify(held)
        self.assertNotIn("writes", next(f for f in result["functions"] if f["name"]=="main"))
        self.verify(OUTPUT.replace('fn send(t:Say,c:u8)->Unit !{io}', 'fn send(t:Say,c:u8)->Unit !{}'),
                    "missing_effect")

    def test_indirect_recursion_uses_the_real_guard_budget(self):
        self.native(RECURSION)
        _, r = self.verify(RECURSION, target="wasm32-wasi")
        self.assertEqual(r["frames_per_group"], 128)
        self.verify(RECURSION.replace("left-1", "left"), "recursive_decrease")
        self.verify(RECURSION.replace("127", "128"), "recursion_limit", target="wasm32-wasi")
        # The verifier also budgets a frame for the acyclic caller.
        changed = RECURSION.replace("= if down(Node(down),127)==127 then 0 else 1",
                                    "= { let f:Walk=down\n if f(Node(down),127)==127 then 0 else 1 }")
        r = self.verify(changed, "recursion_limit", target="wasm32-wasi")
        self.assertEqual((r["frames"], r["outcome"]["rank"]), (127, 127))
        _, safe = self.verify(changed.replace("127", "126"), target="wasm32-wasi")
        self.assertEqual(safe["frames_per_group"], 127)

    def test_an_acyclic_executable_and_an_open_library(self):
        code, report = self.verify(MAPPERS)
        self.assertNotIn(b"slop_stack_enter(", code)
        self.assertIn(b"SLOP_RECURSION_LIMIT >= 512", code)
        self.assertEqual(report["recursion_limit"], 512)
        self.entry.write_text("""pub type Step = static fn(u8)->u8 !{}
pub fn apply(f:Step,n:u8)->u8 !{} ensures out==f(n) = f(n)
""")
        command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry, subject="apply")
        library = verified.native([*command, "--proof-library"])["candidate_c"]
        self.assertIn("recursion limit exceeded in apply", library)

    def test_anonymous_function_safety_and_parallel_substitution(self):
        self.native(MAPPERS)
        self.verify(MAPPERS.replace("n+%1", "n+1"), "out_of_range")
        self.verify(MAPPERS.replace("n+%1", "n+%2"), "postcondition")
        # Formal and actual names overlap in reverse order.
        source = """type Sub = static fn(u8,u8)->u8 !{}
pub fn sub(x y:u8)->u8 ensures out==(y-x)%256 = {
 let f:Sub=|a b| a-%b
 f(y,x)
}
"""+MAIN
        self.verify(source)
        self.verify(source.replace("f(y,x)", "f(x,y)"), "postcondition")

    def test_closed_target_set_is_part_of_the_cache_and_no_empty_domain(self):
        cache = self.root/"proofs"
        source = """type Step = static fn(u8)->u8 !{}
fn identity(n:u8)->u8 ensures out==n = n
fn extra(n:u8)->u8 requires n>0 ensures out==n = n
fn tick(f:Step,n:u8)->u8 ensures out==n = f(n)
fn main()->usize ensures out==0 = {
 let step:Step=identity
 if tick(step,1)==1 then 0 else 1
}
"""
        self.verify(source, cache=cache)
        _, result = self.verify(source, cache=cache)
        if result["reuse"]["cache"] != "bypass":
            self.assertEqual(result["reuse"]["reused"], 4)
        # An unchanged tick now has to handle a second possible target.
        extra = source.replace(" let step:", " let other:Step=extra\n let step:")
        issue = self.verify(extra, "precondition", cache=cache)
        self.assertEqual((issue["callee"], issue["arguments"]), ("extra", {"n": 0}))
        self.assertEqual(self.verify(extra, "precondition"), issue)
        relaxed = extra.replace("requires n>0", "requires n>=0")
        self.verify(relaxed, cache=cache)
        self.verify(extra, "precondition", cache=cache)
        empty = source.split("fn main")[0]+MAIN
        issue = self.verify(empty, "unsupported_proof", cache=cache)
        self.assertIn("no stored function", issue["message"])
        self.query("tick", expect=1)

    def test_an_equation_change_through_an_unchanged_higher_order_function(self):
        # The provider, its client and a transitive client have to agree.
        source = """type Step = static fn(u8)->u8 !{}
fn apply(f:Step,x:u8)->u8 ensures out==f(x) = f(x)
fn run(n:u8)->u8 ensures out==n = apply(|k| k,n)
fn main()->usize ensures out==0 = usize(run(0))
"""
        cache = self.root/"proofs"
        self.verify(source, cache=cache)
        _, r = self.verify(source, cache=cache)
        if r["reuse"]["cache"] != "bypass":
            self.assertEqual(r["reuse"]["reused"], 3)
        issue = self.verify(source.replace("|k| k", "|k| k^1"), "postcondition", cache=cache)
        self.assertEqual(issue["function"], "run")
        self.verify(source.replace("|k| k", "|k| k+1"), "out_of_range", cache=cache)
        named = source.replace("fn run", "fn id(n:u8)->u8 ensures out==n = n\nfn run").replace("|k| k", "id")
        self.verify(named, cache=cache)
        changed = named.replace("ensures out==n = n", "ensures out==n^1 = n^1")
        self.assertEqual(self.verify(changed, "postcondition", cache=cache)["function"], "run")

    def test_a_proof_cannot_assume_its_own_result_through_a_callback(self):
        source = """type F = static fn(u8)->u8 !{}
fn apply(f:F,x:u8)->u8 ensures out==f(x) decreases x*2+1 = f(x)
fn id(n:u8)->u8 ensures out==n decreases n*2 =
 if n==0 then 0 else apply(id,n-1)+1
fn main()->usize ensures out==0 = usize(id(0))
"""
        r = self.verify(source, "unsupported_proof")
        self.assertCountEqual(r["cycle"], ["apply", "id"])
        # A noncircular contract permits the very same recursion.
        self.verify(source.replace("out==f(x)", "out==x"))

    def test_private_providers_with_the_same_name_in_two_modules(self):
        (self.root/"types.slop").write_text("pub type Step = static fn(u8)->u8 !{}\n")
        for name, n in (("low", 7), ("high", 8)):
            (self.root/(name+".slop")).write_text(f"""use types.{{Step}}
fn same(n:u8)->u8 ensures out=={n} = {n}
pub fn {name}()->Step ensures out==same = same
""")
        source = """use types.{Step}
use low.{low}
use high.{high}
fn apply(f:Step,n:u8)->u8 ensures out==f(n) = f(n)
fn main()->usize ensures out==0 =
 if apply(low(),1)==7 && apply(high(),1)==8 then 0 else 1
"""
        self.native(source)
        report = self.query("apply")
        targets = report["static_functions"][0]["targets"]
        self.assertEqual([t["name"] for t in targets], ["same", "same"])
        self.assertEqual(len({t["file"] for t in targets}), 2)
        self.verify(source.replace("low(),1)==7", "low(),1)==8"), "postcondition")

    def test_effectful_or_underspecified_proof_calls_stop_at_the_boundary(self):
        for before, after, code in (("ensures out==n+1", "ensures out>n", "missing_equation"),
                                    ("static fn(u8)->u8 !{}", "static fn(u8)->u8 !{state}", "unsupported_proof")):
            with self.subTest(after=after):
                src = DIRECTIONS.replace(before, after)
                if "{state}" in after:
                    src = src.replace(" !{}", "")
                self.verify(src, code)
        self.verify(DIRECTIONS.replace("step(n)\n= step(n)", "step(n,n)\n= step(n)"), "contract_type")
        self.verify(DIRECTIONS.replace("step(n)\n= step(n)", "step(n+256)\n= step(n)"), "contract_range")
        self.verify(DIRECTIONS.replace("then up else down)", "then up else choose)"), "contract_type")

    def test_a_library_says_whose_functions_its_proof_covers(self):
        # Another file can pass apply a function that doubles x. This proof has never seen it.
        source = """pub type Step = static fn(u8)->u8 !{}
pub type Job = Stop | Run(Step)
pub type Todo = {job:Job,n:u8}
fn same(x:u8)->u8 ensures out==x = x
pub fn apply(f:Step,x:u8)->u8 ensures out==x = f(x)
pub fn start(t:Todo)->u8 ensures out==t.n = match t.job { Run(f) => f(t.n), Stop => t.n }
pub fn plain(x:u8)->u8 ensures out==x = apply(same,x)
fn main()->Unit = ()
"""
        self.entry.write_text(source)
        for name, no_z3 in (("apply", False), ("plain", True), ("main", False)):
            command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry, subject=name)
            _, report, _ = verified.build_unit(command, library=name != "main", no_z3=no_z3)
            with self.subTest(name=name):
                note = "The proof of apply, start covers only the functions stored in these files."
                self.assertEqual(report.get("open_to_functions"), ["apply", "start"] if name != "main" else None)
                self.assertEqual(note in verified.describe(report, False), name != "main")

    def test_a_name_that_holds_a_function_hides_functions_and_operators(self):
        # Slop once read plus(x,y) as the declared function, whatever op held. A body refuses the name.
        payload = """type F = static fn(usize,usize)->usize !{}
type Option[T] = None | Some(T)
fn plus(x y:usize)->usize requires x<100 && y<100 ensures out==x+y = x+y
fn minus(x y:usize)->usize requires y<=x && x<100 ensures out==x-y = x-y
fn apply(op:Option[F],x y:usize)->usize requires 0<y<=x && x<100
 ensures match op { Some(NAME) => out==CALL, None => out==0 }
= match op { Some(f) => BODY, None => 0 }
fn main()->Unit = {
 let m:F=minus
 let n=apply(Some(m),6,3)
}
"""
        for name, call, body in (("plus", "plus(x,y)", "x+y"), ("trunc_div", "trunc_div(x,y)", "x/y"),
                                 ("u8", "u8(x)", "x"), ("widen", "widen(x)", "x"), ("held", "held(x,y)", "x-y")):
            source = payload.replace("CALL", call).replace("BODY", body)
            with self.subTest(name=name):
                # Without a call, Some(plus) looks like a test for that one function.
                for claim in (source, source.replace(f"out=={call}", "out==0")):
                    self.verify(claim.replace("NAME", name), "payload_name" if name == "plus" else
                                "unsupported_proof" if claim is source else "postcondition")
                if name != "held":
                    self.verify(source.replace("NAME", "held"))
        # A payload that holds no function cannot be called. Its name still reads like a test for one value.
        number = payload.replace("Option[F],x", "Option[usize],x").replace("Some(m)", "Some(1)").replace("CALL", "plus(x,y)").replace("BODY", "x+y")
        self.verify(number.replace("NAME", "plus"), "payload_name")
        self.verify(number.replace("NAME", "n").replace("Some(f)", "Some(plus)"))
        ghost = """type F = static fn(usize)->usize !{}
type G = static fn(usize)->Unit !{}
fn next(x:usize)->usize requires x<100 ensures out==x+1 = x+1
fn same(x:usize)->usize ensures out==x = x
fn grows(x:usize)->Unit requires x<100 ensures x<x+1 = ()
fn skip(x:usize)->Unit ensures x==x = ()
fn main()->Unit = {
 let f:F=same
 let g:G=skip
 ghost NAME=HELD
 prove CLAIM
}
"""
        for name, held, claim in (("next", "f", "next(3)==4"), ("grows", "g", "grows(3)")):
            source = ghost.replace("HELD", held).replace("CLAIM", claim)
            with self.subTest(name=name):
                self.verify(source.replace("NAME", "saved"))
                self.verify(source.replace("NAME", name), "unsupported_proof")
        self.verify("""type F = static fn(usize,usize)->usize !{}
type G = static fn(usize,usize)->usize !{}
fn minus(x y:usize)->usize requires y<=x && x<100 ensures out==x-y = x-y
fn main()->Unit = {
 if 1==2 { let trunc_div:G=minus }
 let trunc_div:F=minus
 prove trunc_div(7,2)==3
}
""", "unsupported_proof")

    def test_reject_altered_signature_or_target_identity(self):
        self.entry.write_text(DIRECTIONS)
        data = verified.native([*verified.command_for(focus.SLOPC, focus.ROOT, self.entry), "--proof-unit"])
        for change in ("reference", "signature", "call", "effects"):
            damaged = deepcopy(data)
            decls = {item["node"][5][4]: item for item in damaged["definitions"]}
            if change == "reference":
                decls["0_choose"]["node"][-1][-1][4] = "9_other"
            elif change == "signature":
                decls["0_Step"]["node"][7][4] = "u16"
            elif change == "call":
                decls["0_apply"]["node"][-1][4] = "9_other"
            else:
                decls["0_up"]["effects"].append("io")
            with self.subTest(change=change), self.assertRaises(ValueError):
                contracts.Program(damaged)

    def test_ordinary_callbacks_still_cannot_escape_and_captures_are_rejected(self):
        src = """type Step = static fn(u8)->u8 !{}
fn main()->usize ensures out==1 = {
 let b=u8(1)
 let step:Step=|n| n^b
 usize(step(0))
}
"""
        self.assertIn("capture", self.verify(src, "compile")["message"])
        self.assertIn("static", self.verify(src.replace("static ", ""), "compile")["message"])
        # Pointer comparisons are not introduced into executable Slop.
        self.verify(DIRECTIONS.replace("if bounce(0)==1", "if choose(true)==choose(false)"), "compile")

    def test_independent_frame_budgets_for_all_small_call_graphs(self):
        # Enumerate simple component paths and try all possible allowances.
        # The verifier computes the same bound by dynamic programming.
        names = ("a", "b", "c")
        for mask in range(512):
            g = {a: [b for j, b in enumerate(names) if mask & (1 << (3*i+j))]
                 for i, a in enumerate(names)}
            _, recursive, _ = induction.proof_order(g)
            owner = {a: recursive.get(a, (a,)) for a in names}
            paths = []

            def visit(path):
                paths.append(path)
                for a in path[-1]:
                    for b in g[a]:
                        if owner[b] not in path:
                            visit((*path, owner[b]))

            for group in set(owner.values()):
                visit((group,))
            for bits in range(8):
                sites = {a for i, a in enumerate(names) if bits & (1 << i)}
                costs = [(sum(g[0] in recursive for g in path),
                          sum(g[0] not in recursive and g[0] in sites for g in path)) for path in paths]
                for limit in (2, 5):
                    allowed = max((n for n in range(1,limit+1)
                                   if all(n*rec+fixed <= limit for rec, fixed in costs)), default=0)
                    self.assertEqual(induction.frame_allowance(g, recursive, sites, limit), allowed,
                                     (mask, sites, limit))

    def test_the_proof_still_budgets_one_frame_per_acyclic_invoker(self):
        def chain(n):
            source = "".join(f"""type F{i} = static fn(u8)->u8 !{{}}
fn relay{i}(n:u8)->u8 ensures out==n = {{
 let step:F{i}=relay{i+1}
 step(n)
}}
""" for i in range(n))
            return source + f"fn relay{n}(n:u8)->u8 ensures out==n = n\n" + (
                "fn main()->usize ensures out==0 = usize(relay0(0))\n")
        _, r = self.verify(chain(128), target="wasm32-wasi")
        self.assertEqual(r["recursion_limit"], 128)
        self.assertNotIn("frames_per_group", r)
        issue = self.verify(chain(129), "recursion_limit", target="wasm32-wasi")
        self.assertEqual(issue["frames"], 128)
        self.verify(chain(129))


class StaticReplay(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        # When exercising a 32-bit host, link with its matching C compiler.
        self.env["CC"] = os.environ.get("CC", "cc")
        self.proof = self.work/"saved.proof"
        self.env["PYTHON"] = self.script("bare", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')

    def test_certified_source_without_a_solver_and_no_unchecked_link_claim(self):
        original = certify.certify(STEPS, compiler=builds.COMPILER, output=self.proof)
        if original["usize_bits"] == 64:
            self.proof = STEPS.with_name("steps-native.proof")
        flags = (STEPS, "--proof", self.proof)
        report = json.loads(self.call("build", *flags, "--json", "-o", self.output).stdout)
        self.assertEqual(original["static_functions"], report["static_functions"])
        self.assertEqual(report["certificate"]["solver_queries"], 0)
        self.assertNotIn("executable_proof", report)
        self.assertEqual(subprocess.check_output([self.output], timeout=5), b"")
        self.call("run", *flags)
        original = self.output.read_bytes()
        failure = self.call("build", *flags, "--require-code-proof", "-o", self.output, "--json", status=1)
        self.assertEqual(json.loads(failure.stderr)["code"], "code_profile")
        self.assertEqual(self.output.read_bytes(), original)

    @unittest.skipUnless(policy.ZIG, "Zig required for WebAssembly")
    def test_wasm_replays_its_own_source_proof(self):
        report = self.call("wasm", STEPS, "--proof", STEPS.with_name("steps-wasm.proof"), "--zig", policy.ZIG,
                           "--json", "-o", self.output, timeout=120)
        self.assertEqual(json.loads(report.stdout)["certificate"]["solver_queries"], 0)
        if policy.NODE:
            subprocess.run([policy.NODE, "--no-warnings", "-e", """
const wasi = new (require("node:wasi").WASI)({version:"preview1"})
const m = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
wasi.start(new WebAssembly.Instance(m, {wasi_snapshot_preview1: wasi.wasiImport}))
""", self.output], check=True, timeout=15)

    def test_runtime_and_logical_lambda_applications_replay_together(self):
        for source in (MAPPERS, RECORDS, RECURSION, """type Read = static fn(Bytes)->usize !{}
fn length(in data:[u8])->usize ensures out==data.len = data.len
fn main()->usize ensures out==0 = { let f:Read=length
 f("") }
"""):
            self.source.write_text(source)
            report = certify.certify(self.source, compiler=builds.COMPILER, output=self.proof)
            cmd = self.call("check", self.source, "--json", "--proof", self.proof)
            self.assertEqual(json.loads(cmd.stdout)["functions"], report["functions"])
            self.call("run", self.source, "--proof", self.proof)
        self.source.write_text(MAPPERS)
        certify.certify(self.source, compiler=builds.COMPILER, output=self.proof)
        self.source.write_text(MAPPERS.replace("n+%1", "n+%2"))
        result = self.call("check", self.source, "--json", "--proof", self.proof, status=1)
        self.assertEqual(json.loads(result.stderr)["code"], "certificate_context")

    def test_replay_keeps_identical_projections_and_evaluates_closed_words(self):
        # Separate lambdas can return the very same input. Identity-based
        # sharing must not change the question that the reader reconstructs.
        cases = [
            ("p", "p", "if p<q then q else (247+%p)^p", "c", 182, 161, 27),
            ("(p & (248 ^ q)) ^ ((if p<q then 71 else q) | 48)",
             "158+%q", "((p & q) | (104 & 244)) | (p +% (p & p))", "a", 252, 170, 234),
        ]
        for a, b, c, chosen, x, y, expected in cases:
            source = f"""type Map = static fn(u8,u8)->u8 !{{}}
fn apply(f:Map,x y:u8)->u8 ensures out==f(x,y) = f(x,y)
fn main()->usize ensures out==0 = {{
 let a:Map=|p q| {a}
 let b:Map=|p q| {b}
 let c:Map=|p q| {c}
 let choice:Map=if true then {chosen} else b
 let value=apply(choice,{x},{y})
 if value=={expected} then 0 else 1
}}
"""
            self.source.write_text(source)
            certify.certify(self.source, compiler=builds.COMPILER, output=self.proof)
            self.call("run", self.source, "--proof", self.proof)
            self.source.write_text(source.replace(f"value=={expected}", f"value=={expected+1}"))
            with self.assertRaises(verified.Failure) as caught:
                certify.certify(self.source, compiler=builds.COMPILER, output=self.proof)
            self.assertEqual(caught.exception.fields["code"], "postcondition")

    def test_substitution_is_simultaneous_and_sort_checked(self):
        x, y = replay_terms.Int("x"), replay_terms.Int("y")
        diff = replay_terms.substitute(x-y, (x,y), (y,x))
        self.assertTrue(diff.eq(y-x))
        with self.assertRaises(integer_kernel.Unsupported):
            replay_terms.substitute(x-y, (x,y))
        with self.assertRaises(TypeError):
            replay_terms.substitute(x-y, (x,replay_terms.Bool("b")), (y,x))
