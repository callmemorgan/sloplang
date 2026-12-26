"""Loops inside loops need facts about each other, and every one of them still needs a proof."""

from base64 import b64encode
from itertools import islice
import random
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lab import (codeproof, exact_result, loop_nests, test_caller_promises as promises, test_verified as builds,
                 test_wasm_loops as searches, wasm_loops)
from lab.test_wasm_memory import Checks, EngineChecks, guarded, mutants, reader
from tools import wasm


DISTINCT = """pub fn distinct(in src:[u8])->Bool !{}
  ensures out==all(0,src.len,|i| all(0,i,|j| src[i]!=src[j]))
= {
  for i in 0..src.len
    invariant all(0,i,|k| all(0,k,|j| src[k]!=src[j])) {
    for j in 0..i
      invariant all(0,j,|k| src[i]!=src[k]) { if src[i]==src[j] { return false } }
  }
  true
}
"""
# The helper comes last, so its loop runs inside the other one only once it is inlined.
SEARCHES = """pub fn find(in text needle:[u8])->usize !{}
  ensures out<=text.len &&
          (out==text.len || (needle.len<=text.len-out && all(0,needle.len,|j| text[out+j]==needle[j]))) &&
          all(0,out,|i| needle.len>text.len-i || !all(0,needle.len,|j| text[i+j]==needle[j]))
= {
  for i in 0..text.len
    invariant all(0,i,|k| needle.len>text.len-k || !all(0,needle.len,|j| text[k+j]==needle[j])) {
    if at(text,needle,i) { return i }
  }
  text.len
}
fn at(in text needle:[u8],from:usize)->Bool !{}
  requires from<=text.len
  ensures out==(needle.len<=text.len-from && all(0,needle.len,|j| text[from+j]==needle[j]))
= {
  if needle.len>text.len-from { return false }
  for j in 0..needle.len
    invariant all(0,j,|k| text[from+k]==needle[k]) { if text[from+j]!=needle[j] { return false } }
  true
}
pub fn first_of(in src set:[u8])->usize !{}
  ensures out<=src.len && (out==src.len || !all(0,set.len,|j| set[j]!=src[out])) &&
          all(0,out,|i| all(0,set.len,|j| set[j]!=src[i]))
= {
  for i in 0..src.len
    invariant all(0,i,|k| all(0,set.len,|j| set[j]!=src[k])) {
    for j in 0..set.len
      invariant all(0,j,|k| set[k]!=src[i]) { if set[j]==src[i] { return i } }
  }
  src.len
}
pub fn covered(in a b:[u8])->Bool !{}
  ensures out==all(0,a.len,|i| !all(0,b.len,|j| a[i]!=b[j]))
= {
  let mut ok=true
  for i in 0..a.len
    invariant ok==all(0,i,|k| !all(0,b.len,|j| a[k]!=b[j])) {
    let mut found=false
    for j in 0..b.len
      invariant found==!all(0,j,|k| a[i]!=b[k]) { if a[i]==b[j] { found=true } }
    if !found { ok=false }
  }
  ok
}
"""
# The compiler writes out the inner loop, so the linked code has just one.
ROWS = """pub fn blank_row(in src:[u8])->usize !{}
  ensures out<=src.len/4 && (out==src.len/4 || all(0,4,|c| src[4*out+c]==32)) &&
          all(0,out,|r| !all(0,4,|c| src[4*r+c]==32))
= {
  let rows=src.len/4
  for r in 0..rows
    invariant all(0,r,|k| !all(0,4,|c| src[4*k+c]==32)) {
    let mut blank=true
    for c in 0..4
      invariant blank==all(0,c,|k| src[4*r+k]==32) { if src[4*r+c]!=32 { blank=false } }
    if blank { return r }
  }
  rows
}
"""
# The compiler joins both loops into one that takes up to eight steps in each round.
BLOCKS = """pub fn skip_blocks(in src:[u8])->usize !{}
  ensures out<=src.len && all(0,out,|k| src[k]==32) && (out==src.len || src[out]!=32)
= {
  let mut lo=0
  while lo<src.len && src[lo]==32
    invariant lo<=src.len && all(0,lo,|k| src[k]==32)
    decreases src.len-lo {
    let start=lo
    lo=lo+1
    while lo<src.len && lo-start<8 && src[lo]==32
      invariant start<lo && lo<=src.len && lo-start<=8 && all(0,lo,|k| src[k]==32)
      decreases src.len-lo { lo=lo+1 }
  }
  lo
}
"""
# The compiler needs neither inner loop. It drops the first one and turns the second into two tests.
GONE = """pub fn same(in a b:[u8])->Bool !{}
  ensures out==(a.len==b.len && all(0,a.len,|k| a[k]==b[k]))
= {
  if a.len!=b.len { return false }
  for i in 0..a.len
    invariant all(0,i,|k| a[k]==b[k]) {
    let mut n=0
    for j in 0..i
      invariant n==j { n=n+1 }
    if a[i]!=b[i] { return false }
  }
  true
}
fn gap(c:u8)->Bool !{}
  ensures out==(c==32 || c==10)
= {
  let set=" \\n"
  for j in 0..2
    invariant (j<1 || c!=32) && (j<2 || c!=10) { if set[j]==c { return true } }
  false
}
pub fn has_gap(in src:[u8],from to:usize)->Bool !{}
  requires from<=to && to<=src.len
  ensures out==!all(from,to,|k| src[k]!=32 && src[k]!=10)
= {
  for i in from..to
    invariant all(from,i,|k| src[k]!=32 && src[k]!=10) { if gap(src[i]) { return true } }
  false
}
"""
# Argument 0 is an address and 1 a length. Local 2 counts the outer loop and 3 the inner one.
SAME = """get 0; get 2; i32.add; i32.load8_u 0 0; get 0; get 3; i32.add; i32.load8_u 0 0; i32.eq;
    if; i32.const 0; return; end;"""
STEP = "get 3; i32.const 1; i32.add; set 3;"
INNER = f"i32.const 0; set 3; block; loop; get 3; get 2; i32.ge_u; br_if 1; {SAME} {STEP} br 0; end; end;"
NEXT = "get 2; i32.const 1; i32.add; set 2;"
MORE = "get 2; get 1; i32.ge_u; br_if 1;"
PAIRS = f"block; loop; {MORE} {INNER} {NEXT} br 0; end; end; i32.const 1; return;"
WRONG = {
    "an inner loop that starts late": PAIRS.replace("i32.const 0; set 3", "i32.const 1; set 3"),
    "an inner loop that stops early": PAIRS.replace("get 3; get 2; i32.ge_u", "get 3; get 2; i32.const 1; i32.sub; i32.ge_u"),
    "every other row": PAIRS.replace("get 2; i32.const 1; i32.add; set 2", "get 2; i32.const 2; i32.add; set 2"),
    "an outer loop that stops early": PAIRS.replace(MORE, MORE.replace("get 2;", "get 2; i32.const 1; i32.add;")),
    "the wrong answer in the inner loop": PAIRS.replace("if; i32.const 0; return", "if; i32.const 1; return"),
}


def pairs(code, locals_=2):
    return reader(guarded(code), name="distinct", inputs=(32, 32), locals_=bytes((1, locals_))+b"\x7f")


def distinct(data):
    return len({*data}) == len(data)


class Nests(Checks):
    def setUp(self):
        super().setUp()
        self.distinct = self.source_specs(DISTINCT, "distinct")

    def test_the_same_nest_in_other_shapes(self):
        # Count down what is left of the inner loop while its address moves up.
        left = f"""get 0; set 3; get 2; set 4; block; loop; get 4; i32.eqz; br_if 1;
            get 0; get 2; i32.add; i32.load8_u 0 0; get 3; i32.load8_u 0 0; i32.eq; if; i32.const 0; return; end;
            {STEP} get 4; i32.const 1; i32.sub; set 4; br 0; end; end;"""
        moving = f"""get 1; i32.eqz; if; i32.const 1; return; end; get 0; set 2; get 0; get 1; i32.add; set 4;
            loop; get 0; set 3; block; loop; get 3; get 2; i32.eq; br_if 1;
            get 2; i32.load8_u 0 0; get 3; i32.load8_u 0 0; i32.eq; if; i32.const 0; return; end;
            {STEP} br 0; end; end; {NEXT} get 2; get 4; i32.ne; br_if 0; end; i32.const 1; return;"""
        shapes = {"two indexes": PAIRS, "an address and a countdown": PAIRS.replace(INNER, left), "two addresses": moving}
        for name, code in shapes.items():
            with self.subTest(name=name):
                report = self.accepts(pairs(code, 3), self.distinct)
                self.assertEqual((report["loops"], report["result_check"]), (2, "definition"))

    def test_an_incomplete_second_pass_returns_to_the_start_of_the_body(self):
        # The optional pass can end early when the two paths disagree on
        # the number of sums. The real pass still checks every instruction.
        with patch.object(loop_nests.Hoped, "unwrapped", side_effect=IndexError) as stopped:
            self.assertEqual(self.accepts(pairs(PAIRS), self.distinct)["loops"], 2)
            stopped.assert_called()

    def test_each_wrong_nest_has_a_failing_input(self):
        for name, code in WRONG.items():
            with self.subTest(name=name):
                for error in self.denies(pairs(code), "code_mismatch", "violate its Slop postcondition", self.distinct):
                    self.assertNotEqual(error["outcome"]["out"], distinct(searches.contents(error)), error)
        for code in (PAIRS.replace(MORE, MORE.replace("ge_u", "gt_u")),
                     PAIRS.replace(STEP, STEP+NEXT)):
            self.denies(pairs(code), "code_mismatch", "can read outside its arguments", self.distinct)

    def test_every_loop_of_a_nest_has_to_stop(self):
        for name, code in {
                "the inner one": PAIRS.replace(STEP, ""),
                "the outer one": PAIRS.replace(NEXT, ""),
                # Each round of the inner loop makes progress, but the outer loop takes it back.
                "neither": PAIRS.replace("i32.ge_u; br_if 1; get 0", "i32.ge_u; br_if 1; get 0", 1).replace(
                    NEXT, "i32.const 0; set 2;")}.items():
            with self.subTest(name=name):
                for error in self.denies(pairs(code), "code_mismatch", "can repeat a loop forever", self.distinct):
                    self.assertEqual(error["witness"], "executable")

    def test_a_mistaken_search_proves_nothing(self):
        def hasty(above, below):
            """Trust that every counter stays between two numbers, and nothing else."""
            return lambda proof, guesses, loop, states: [
                (lambda state, i=i: proof.ops.And(above <= state[i][1], state[i][1] <= below),) for i in loop.carried]

        def patched(name, new):
            return patch.object(loop_nests, name, new)

        always = patch.multiple(loop_nests.Search, follows=lambda *args, **options: True, trim=lambda *args: None)
        with always:
            # The first guess is wrong at the start, and the second one from the fifth byte on.
            for limits, message in (((1, 2**32-1), "enter a loop in an unexpected state"), ((0, 4), "break a loop invariant")):
                with patched("plausible", hasty(*limits)):
                    for error in self.denies(pairs(PAIRS), "code_loop", message, self.distinct):
                        self.assertEqual(error["witness"], "induction")
            # Now the search trusts any measure, so an endless loop looks finished to it.
            with patched("shrinks", lambda *_: True):
                for code in (PAIRS.replace(STEP, ""), PAIRS.replace(NEXT, "")):
                    self.denies(pairs(code), "code_mismatch", "can repeat a loop forever", self.distinct)
                climbing = f"loop; block; loop; {STEP} get 3; br_if 1; br 0; end; end; {NEXT} br 0; end; unreachable;"
                with patched("plausible", hasty(0, 2**32-1)):
                    self.denies(pairs(climbing), "code_loop", "It might repeat a loop without progress", self.distinct)

        def promised(proof, *args):
            """Add the claim that no byte repeats, which no iteration can change."""
            found = search(proof, *args)
            claim = proof.contract(fn).predicate(fn.post[0], {**proof.inputs, "out": proof.ops.BoolVal(True)})
            for loop in (found, *found.inside()):
                loop.facts = [*loop.facts, wasm_loops.Fact(lambda state: claim, claim, True)]
            return found

        search, fn = loop_nests.search, self.distinct[0].exports["distinct"]
        late = PAIRS.replace(MORE, f"{MORE} get 2; i32.const 9; i32.ge_u; if; i32.const 1; return; end;")
        with patched("search", promised):
            self.denies(pairs(late), "code_loop", "It might enter a loop in an unexpected state", self.distinct)

    def test_a_fact_cannot_name_an_iteration(self):
        search = loop_nests.search

        def suggest(facts):
            def suggested(proof, *args):
                found = search(proof, *args)
                for loop, claim in facts(proof.ops, found, *found.inside()):
                    loop.facts = [*loop.facts, wasm_loops.noted(proof.ops, claim, loop.start, loop.head)]
                return found
            return suggested

        def own(ops, *loops):
            """Every step moves on to another number, so this would seem to last. Then nothing gets past the fourth round."""
            for loop in loops:
                i = loop.order[0]
                yield loop, lambda state, i=i, now=loop.head[i][1]: ops.Or(state[i][1] != now, now < 4)

        def inside(ops, outer, inner):
            """The inner index is below four in the first round. This would seem to carry that over to all others."""
            yield outer, lambda state: ops.Or(state[2][1] == 0, inner.head[3][1] < 4)

        def text(ops, outer, inner):
            """The same claim about the first byte of a text that repeats this index."""
            yield outer, lambda state: ops.Or(state[2][1] == 0, ops.K(ops.IntSort(), inner.head[3][1])[0] < 4)

        def symbolic(ops, outer, inner):
            # Folding an empty interval at entry can erase the inner name.
            yield outer, lambda state: ops.BoolVal(True) if ops.is_int_value(state[2][1]) else inner.head[3][1] < 4

        # This one gives up after nine bytes.
        late = PAIRS.replace("get 3; get 2; i32.ge_u; br_if 1;", """get 3; get 2; i32.ge_u; br_if 1;
            get 3; i32.const 9; i32.ge_u; if; i32.const 1; return; end;""")
        for facts in (own, inside, text, symbolic):
            with self.subTest(facts=facts.__name__), patch.object(loop_nests, "search", suggest(facts)):
                self.denies(pairs(late), "code_format", "a fact about a loop depends on one of its iterations", self.distinct)

    def test_the_search_stops_at_its_limit(self):
        with patch.object(loop_nests, "MAX_QUESTIONS", 5):
            self.denies(pairs(PAIRS), "code_loop",
                        "finding out what the loops in distinct preserve takes too much work", self.distinct)

    def test_no_small_run_is_needed_for_a_proof(self):
        # Without any runs there is no evidence against a guess, and nothing to line the loops up with.
        with patch.object(loop_nests, "trips", return_value=[]):
            self.denies(pairs(PAIRS), "code_loop", "cannot", self.distinct)

    def test_a_search_has_one_result_only_if_its_contract_says_so(self):
        source = "pub fn first_of"+SEARCHES.split("pub fn first_of")[1].split("pub fn covered")[0]
        before = "all(0,out,|i| all(0,set.len,|j| set[j]!=src[i]))"
        for clause, one in ((before, True), ("out<=src.len", False), (before.replace("0,out", "1,out"), False),
                            (before.replace("0,out", "0,out-1"), False)):
            for spec in self.source_specs(source.replace(before, clause), "first_of"):
                proof = codeproof.Obligation(spec, "first_of")
                self.assertEqual(exact_result.unique(proof, spec.exports["first_of"]), one, clause)

    def test_how_deep_the_loops_of_a_function_go(self):
        def loop(name, body=""):
            return f"for {name} in 0..src.len {{\n{body}\n}}\n"

        bodies = {"one": loop("i")+loop("j", "let x=plain(j)"), "beside": loop("i")+"let x=inner(src)\n",
                  "two": loop("i", "let x=inner(src)"), "three": loop("i", loop("j", "let x=inner(src)"))}
        source = f"fn plain(n:usize)->usize !{{}} = n\nfn inner(in src:[u8])->usize !{{}} = {{\n{loop('i')}src.len\n}}\n"
        source += "".join(f"pub fn {name}(in src:[u8])->usize !{{}}\nensures out==1\n= {{\n{body}1\n}}\n"
                          for name, body in bodies.items())
        spec = self.source_specs(source, *bodies)[0]
        self.assertEqual([loop_nests.depth(spec.program, spec.exports[name].symbol) for name in bodies], [1, 1, 2, 3])

        def node(kind, *args, text=""):
            return SimpleNamespace(kind=kind, args=args, text=text)

        # Each helper calls the next one twice in a loop, so no one could follow every chain of calls.
        # The last one calls the first again.
        for size in (1, 40, 3000):
            step = [node("call", node("NAME", text=(k+1) % size)) for k in range(size)]
            functions = {k: SimpleNamespace(body=node("block", call, node("loop", call))) for k, call in enumerate(step)}
            self.assertEqual(loop_nests.depth(SimpleNamespace(functions=functions), 0), size)


class Engine(EngineChecks):
    compare = searches.Engine.compare
    survive = promises.Engine.survive

    def test_accepted_edits_to_a_nest_agree_with_the_engine(self):
        specs = tuple(self.source_specs(DISTINCT, "distinct"))
        accepted = self.survivors(specs, islice(mutants(guarded(PAIRS), random.Random(41), 4), 16),
                                  lambda code: reader(code, name="distinct", inputs=(32, 32), locals_=b"\x01\x02\x7f"),
                                  lambda view, _: int(distinct(view)), self.edges)
        self.assertTrue(accepted)

    def test_compiled_nests_agree_with_plain_ones(self):
        self.compare(SEARCHES, {
            "find": (lambda text, needle: text.find(needle) if needle in text and text else len(text), 2),
            "first_of": (lambda src, of: next((i for i, byte in enumerate(src) if byte in of), len(src)), 2),
            "covered": (lambda a, b: {*a} <= {*b}, 2)}, loops=2)

    def test_rows_that_the_compiler_writes_out_agree_with_plain_ones(self):
        self.compare(ROWS, {"blank_row": (lambda data: next(
            (r for r in range(len(data)//4) if data[4*r:4*r+4] == b"    "), len(data)//4), 1)})

    def test_loops_that_the_compiler_removes_agree_with_plain_ones(self):
        same, gap = GONE.split("fn gap")
        self.compare(same, {"same": (lambda a, b: a == b, 2)})
        self.source.write_text("fn gap"+gap)
        output, report = self.build(self.source, "has_gap")
        again = wasm.build(self.source, output, root=None, compiler=builds.COMPILER, zig="/no-zig",
                           library="has_gap", recheck=output, no_z3=True)
        for proof in (report, again):
            self.assertEqual(proof["executable_proof"]["functions"][0]["loops"], 1)
        rng, memory, careful, careless = random.Random(38), b"ab \n"*4+b"a"*65512+b"b  \nabcd", [], []
        for _ in range(3000):
            start = rng.choice((0, rng.randrange(20), 65536-rng.randrange(12), 65537, 2**32-1))
            length = rng.choice((0, 1, 2, rng.randrange(20), 65537-min(start, 65536)))
            low, high = sorted(rng.choice((0, 1, rng.randrange(20), length, length+1, 2**32-1)) for _ in range(2))
            args = [start, length, low, high] if rng.random() < .8 else [start, length, high, low]
            if start+length > 65536:
                careful.append([args, None])
            elif args[2] <= args[3] <= length:
                view = memory[start:start+length][args[2]:args[3]]
                careful.append([args, str(int(b" " in view or b"\n" in view))])
            else:
                careless.append(args)
        self.assertEqual({value for _, value in careful}, {None, "0", "1"})
        self.assertGreater(len(careless), 300)
        self.run_node([[str(output), "has_gap", b64encode(memory).decode(), careful]])
        self.survive([[str(output), "has_gap", b64encode(memory).decode(), careless]])

    def test_blocks_that_the_compiler_joins_agree_with_plain_ones(self):
        self.compare(BLOCKS, {"skip_blocks": (lambda data: len(data)-len(data.lstrip(b" ")), 1)})


if __name__ == "__main__":
    unittest.main()
