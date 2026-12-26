"""Read-only slice proofs, failed edits and their native counterparts."""

from itertools import product
import json
import subprocess
import unittest
from unittest.mock import patch

import z3

from bootstrap.test_file_input import build_c
from lab import contracts, focus_proof, test_focus_proof as focus
from lab.test_invariants import executable


EXAMPLES = focus.EXAMPLES / "contracts"
FIRST = EXAMPLES / "first.slop"
LOOKUP = EXAMPLES / "lookup.slop"
LAST = "if xs.len == 0 then Err(0) else get(xs,xs.len-1)"
HELPERS = """fn head(in xs:[u32])->u32 !{}
 requires xs.len>0
 ensures out==xs[0]
= xs[0]
fn shifted(in xs:[u32])->u32 !{}
 requires xs.len>1
 ensures out==xs[1]
= head(xs[1..xs.len])
fn first(in xs:[u32])->u32 !{}
 requires xs.len>1
 ensures out==xs[0]
= shifted(xs)
"""


def unpack(view, most=8):
    size = view["len"]
    if not 0 <= size <= most:
        raise ValueError("expected a small example")
    values = [view["default"]] * size
    for index, value in view["items"]:
        values[index] = value
    return values


class SliceContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def export(self, source):
        self.entry.write_text(source)
        return focus_proof.native([focus.SLOPC, "--focus", "f", "--file", self.entry,
                                   "--json", "--proof-input"])

    def test_first_last_and_empty_input_against_native_programs(self):
        correct = self.query("first", entry=FIRST)
        self.assertEqual((correct["obligations"], correct["calls"]), (5, 1))
        self.assertEqual(correct["solver"]["logic"], "QF_AUFLIA")
        self.assertTrue(all(f["guarantee"] == "contract" for f in correct["functions"]))
        args = ("first", "--against", correct["revision"], "--body")
        unsafe = self.query(*args, "Ok(xs[0])", entry=FIRST, expect=1)
        self.assertEqual((unsafe["code"], unsafe["body"]), ("out_of_bounds", [3, 8]))
        self.assertEqual(unpack(unsafe["inputs"]["xs"]), [])
        self.assertEqual(unsafe["outcome"], {"index": 0, "length": 0})

        wrong = self.query(*args, LAST, entry=FIRST, expect=1)
        self.assertEqual(wrong["code"], "postcondition")
        self.assertEqual((wrong["contract_calls"], wrong["replay"]["status"]), (["get"], "reproduced"))
        a, b = unpack(wrong["inputs"]["xs"])
        self.assertNotEqual(a, b)
        self.assertEqual(wrong["outcome"]["out"], {"Ok": b})
        text = self.query(*args, LAST, entry=FIRST, expect=1, as_json=False)
        self.assertIn(f"first(xs=[{a}, {b}])".encode(), text)

        (self.root / LOOKUP.name).write_text("\n".join(executable(LOOKUP.read_text())))
        base = "\n".join(executable(FIRST.read_text()))
        main = f"""
fn show(in xs:[u32])->Unit = match first(xs) {{
  Ok(n)=>print_num(n),Err(i)=>print_line("empty")
}}
fn main()->Unit = {{
  let mut xs=Vec[u32]()
  show(xs)
  xs.push({a})
  show(xs)
  xs.push({b})
  show(xs)
  show(xs[1..2])
}}
"""
        for proposal, last in (("get(xs,0)", a), (LAST, b)):
            self.entry.write_text(base.replace("get(xs,0)", proposal) + main)
            code = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=10)
            exe = self.root / "query"
            build_c(exe, code)
            self.assertEqual(subprocess.check_output([exe], timeout=10), f"empty\n{a}\n{last}\n{b}\n".encode())

    def test_lengths_and_elements_at_both_target_widths(self):
        for ty in ("u16", "u32", "u64", "usize", "i8", "i16", "i32", "i64", "isize"):
            for bits in (32, 64):
                with self.subTest(ty=ty, bits=bits):
                    width = (bits if ty in ("usize", "isize") else int(ty[1:])) // 8
                    length = (2**(bits - 1) - 1) // width
                    data = self.export(f"""fn f(in xs:[{ty}],i:usize)->{ty}
 requires i<xs.len
 ensures out==xs[i]
= {{
 prove xs.len<={length} && {ty}.min<=xs[i]<={ty}.max
 xs[i..xs.len][0]
}}
""")
                    program = contracts.Program(dict(data, usize_bits=bits))
                    self.assertEqual(program.verify()["functions"][0]["guarantee"], "contract")
                    empty = self.export(f"""fn f(in xs:[{ty}])->usize
 requires xs.len>{length}
 ensures out>0
= xs.len
""")
                    with self.assertRaises(contracts.Rejected) as problem:
                        contracts.Program(dict(empty, usize_bits=bits)).verify()
                    self.assertEqual(problem.exception.diagnostic["code"], "empty_domain")

    def test_contract_indices_need_guards_at_their_own_use(self):
        for clause in ("requires xs[0]>0", "ensures out==xs[0]",
                       "ensures out==xs[0] && xs.len>0", "ensures out==xs[0-1]",
                       "ensures xs[1..0].len==0"):
            with self.subTest(clause=clause):
                error = self.check(f"fn f(in xs:[u16])->u16 {clause} ensures out==0 = 0",
                                   code="contract_bounds")
                self.assertNotIn("body", error)
        self.check("""fn f(in xs:[u16])->u16
 requires xs.len>0
 requires xs[0]>0
 ensures out==xs[0]
= xs[0]
""")
        self.check("""fn f(in xs:[u16])->u16
 ensures out == (if xs.len==0 then 0 else xs[0])
 ensures xs.len==0 || xs[0]==out
 ensures xs.len>0 ==> out==xs[0]
= if xs.len==0 then 0 else xs[0]
""")

    def test_subranges_share_cells_and_adjust_coordinates(self):
        source = """fn f(in xs:[u32],i j:usize)->u32
 requires i<j && j<=xs.len
 ensures out==xs[i] && out+xs[i..j].len==xs[i]+j-i
= {
 let sub=xs[i..j]
 sub[0..sub.len][0]
}
"""
        self.check(source)
        wrong = self.check(source.replace("sub[0..sub.len][0]", "sub[sub.len]"), code="out_of_bounds")
        self.assertEqual(wrong["outcome"]["index"], wrong["outcome"]["length"])
        bad = self.check(source.replace("let sub=xs[i..j]", "let sub=xs[j..i]"), code="out_of_bounds")
        self.assertGreater(bad["outcome"]["lower"], bad["outcome"]["upper"])
        self.check(source.replace("xs[i..j].len", "xs[j..i].len"), code="contract_bounds")

    def test_call_replay_and_rebinding_to_a_different_offset(self):
        self.check(HELPERS.replace("out==xs[0]\n= shifted", "out==xs[1]\n= shifted"), name="first")
        error = self.check(HELPERS, name="first", code="postcondition")
        self.assertEqual(error["replay"]["status"], "reproduced")
        values = unpack(error["inputs"]["xs"])
        self.assertEqual(error["outcome"], {"out": values[1]})
        self.assertNotEqual(values[0], values[1])
        weak = HELPERS.replace("out==xs[1]", "true").replace("out==xs[0]\n= shifted", "out==xs[1]\n= shifted")
        info = self.check(weak, name="first", code="postcondition")
        self.assertEqual(info["replay"]["status"], "not_reproduced")
        diff = info["replay"]["difference"]
        self.assertEqual(diff["computed"]["out"], unpack(info["inputs"]["xs"])[1])
        self.assertNotEqual(diff["computed"], diff["allowed"])
        pre = HELPERS.replace("requires xs.len>1", "requires xs.len>0", 1).replace("out==xs[1]", "true")
        info = self.check(pre, name="first", code="precondition")
        self.assertEqual(len(unpack(info["inputs"]["xs"])), 1)
        self.assertEqual(unpack(info["arguments"]["xs"]), [])

    def test_data_dependent_reads_and_independent_arrays(self):
        source = """fn f(in xs ys:[usize])->usize
 requires xs.len>0 && xs[0]<ys.len
 ensures out==ys[xs[0]]
= ys[xs[0]]
"""
        self.check(source)
        wrong = self.check(source.replace("= ys[xs[0]]", "= xs[0]"), code="postcondition")
        xs, ys = (unpack(wrong["inputs"][s]) for s in ("xs", "ys"))
        self.assertLess(xs[0], len(ys))
        self.assertNotEqual(xs[0], ys[xs[0]])
        self.check(source.replace(" && xs[0]<ys.len", "").replace("out==ys[xs[0]]", "true"),
                   code="out_of_bounds")

    def test_propagation_exits_before_indexing_and_mutation_keeps_the_slice(self):
        self.check("""fn pos(n:usize)->Result[usize,usize]
 ensures match out { Ok(i)=>n>0 && i==0,Err(e)=>n==0 }
= if n==0 then Err(0) else Ok(0)
fn f(in xs:[u32])->Result[u32,usize]
 ensures match out { Ok(v)=>xs.len>0 && v==xs[0],Err(e)=>xs.len==0 }
= Ok(xs[pos(xs.len)?])
""")
        self.check("""fn f(in xs:[usize],mut n:usize)->Unit
 ensures n==(if xs.len==0 then old(n) else xs[0])
= { if xs.len>0 { n=xs[0] } }
""")

    def test_guard_and_index_edits_against_every_small_input(self):
        # A finite oracle for *all* inputs in this test's domain. The
        # checked query spells its domain out as ordinary preconditions.
        inputs = [(xs, i) for n in range(5) for xs in product((0, 1), repeat=n) for i in range(5)]
        header = """fn f(in xs:[u16],i:usize)->u16
 requires xs.len<=4 && i<=4
 requires xs.len==0 || xs[0]<=1
 requires xs.len<=1 || xs[1]<=1
 requires xs.len<=2 || xs[2]<=1
 requires xs.len<=3 || xs[3]<=1
 ensures out==(if i<xs.len then xs[i] else 0)
"""
        guards = {
            "i<xs.len": lambda n, i: i < n,
            "i<=xs.len": lambda n, i: i <= n,
            "xs.len>0": lambda n, i: n > 0,
            "i==0 && xs.len>0": lambda n, i: i == 0 and n > 0,
            "xs.len>=i+1": lambda n, i: n >= i + 1,
            "xs.len>1": lambda n, i: n > 1,
            "i==xs.len": lambda n, i: i == n,
            "i!=0 && i<xs.len": lambda n, i: 0 < i < n,
            "xs.len==0 || i<xs.len": lambda n, i: not n or i < n,
        }
        indices = {
            "i": lambda n, i: i, "0": lambda n, i: 0, "xs.len-1": lambda n, i: n-1,
            "i+1": lambda n, i: i+1, "(i+1)%3": lambda n, i: (i+1)%3,
            "xs.len-i": lambda n, i: n-i, "i%4": lambda n, i: i%4,
            "xs.len-(xs.len-i)": lambda n, i: i if n >= i else -1,
        }

        def fails(xs, i):
            j = index(len(xs), i) if guard(len(xs), i) else None
            if j is not None and not 0 <= j < len(xs):
                return True
            return (xs[j] if j is not None else 0) != (xs[i] if i < len(xs) else 0)

        for test, guard in guards.items():
            for subscript, index in indices.items():
                with self.subTest(guard=test, index=subscript):
                    source = header + f"= if {test} then xs[{subscript}] else 0"
                    program = contracts.Program(self.export(source))
                    failures = {(xs, i) for xs, i in inputs if fails(xs, i)}
                    if not failures:
                        self.assertEqual(program.verify()["proved"], "f")
                        continue
                    with self.assertRaises(contracts.Rejected) as rejected:
                        program.verify()
                    problem = rejected.exception.diagnostic
                    self.assertIn(problem["code"], {"out_of_bounds", "out_of_range", "postcondition"})
                    values = problem["inputs"]
                    self.assertIn((tuple(unpack(values["xs"])), values["i"]), failures)

    def test_large_inputs_stay_sparse(self):
        error = self.check("""fn f(in xs:[u16])->u16
 requires xs.len>=100000000 && xs[99999999]>0
 ensures out==0
= xs[99999999]
""", code="postcondition")
        view = error["inputs"]["xs"]
        self.assertGreaterEqual(view["len"], 100000000)
        self.assertEqual(view["items"], [[99999999, error["outcome"]["out"]]])
        self.assertLess(len(json.dumps(view)), 120)
        self.assertEqual(json.loads(focus_proof.show_argument(view)), view)

    def test_a_huge_slice_witness_gets_one_fresh_try_before_replay(self):
        source = """fn f(in xs:[u8],at:usize)->u8
 requires at<xs.len && xs.len>=MINIMUM
 ensures out==0
= xs[at]
"""
        shrink = contracts.Check.slice_witness

        def oversized(check, model, violation, node):
            xs = check.initial["xs"]
            big = check.model(violation, None, xs.length == 100000000, diagnostic=True)
            self.assertIsNotNone(big)
            # All incremental attempts at finding a smaller model fail.
            with patch.object(check, "model", return_value=None):
                return shrink(check, big, violation, node)

        with patch.object(contracts.Check, "slice_witness", oversized):
            for minimum in (1, 100000000):
                data = self.export(source.replace("MINIMUM", str(minimum)))
                with self.assertRaises(contracts.Rejected) as caught:
                    contracts.Program(data).verify()
                error = caught.exception.diagnostic
                self.assertEqual(error["code"], "postcondition")
                args = error["inputs"]
                if minimum == 1:
                    self.assertNotEqual(unpack(args["xs"])[args["at"]], 0)
                else:
                    self.assertEqual(args["xs"]["len"], minimum)

    def test_an_inconclusive_solver_never_turns_failure_into_success(self):
        source = """fn f(in xs:[u32])->u32
 requires xs.len>=3
 ensures out==xs[0]
= xs[1]
"""
        data = self.export(source)
        check = z3.Solver.check

        def skip_refinement(solver, *assumptions):
            if len(assumptions) > 1:
                return z3.unknown
            return check(solver, *assumptions)

        with patch.object(z3.Solver, "check", skip_refinement), self.assertRaises(contracts.Rejected) as failed:
            contracts.Program(data).verify()
        issue = failed.exception.diagnostic
        self.assertEqual(issue["code"], "postcondition")
        view = issue["inputs"]["xs"]
        self.assertGreaterEqual(view["len"], 3)
        cells = dict(view["items"])
        self.assertNotEqual(cells.get(0, 0), cells.get(1, 0))
        with patch.object(z3.Solver, "check", return_value=z3.unknown), self.assertRaises(contracts.Rejected) as failed:
            contracts.Program(data).verify()
        self.assertEqual(failed.exception.diagnostic["code"], "unknown")

    def test_the_scalar_profile_and_unsupported_elements(self):
        scalar = self.check("fn f(n:usize)->usize ensures out==n = n")
        self.assertEqual(scalar["solver"]["logic"], "QF_LIA")
        self.check("fn f(in xs:[u8])->usize ensures out==xs.len = xs.len")
        for ty in ("f64", "Bool", "Row"):
            with self.subTest(ty=ty):
                self.check(f"type Row = {{id:f64}}\nfn f(in xs:[{ty}])->usize ensures out==xs.len = xs.len",
                           code="unsupported_proof")
