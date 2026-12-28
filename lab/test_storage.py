"""Proofs and runtime comparisons for owned storage, loans and growth."""

from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from bootstrap.program_test import build_c
from lab import (contracts, focus_proof, instances, prove_vector, second_tries, storage,
                 test_focus_proof as focus, test_induction as induction, verified)
from lab.test_slice_contracts import unpack


COUNTDOWN = (focus.EXAMPLES / "contracts/countdown.slop").read_text()
TABLE = """type Table = {vals:Vec[usize],cols:Vec[usize]}
fn load(n:usize)->Table
 ensures out.vals.len==1 && out.vals[0]==n && out.cols.len==0
= {
 let mut table=Table(Vec[usize](),Vec[usize]())
 table.vals.push(n)
 move(table)
}
fn read(in t:Table)->usize requires t.vals.len>0 ensures out==t.vals[0] = t.vals[0]
fn main()->usize ensures out == 0
= {
 let mut table=load(42)
 let value=read(table)
 table.vals.set(0,10)
 let view=table.vals.view()
 table.cols.push(6)
 if value==42 && view[0]==10 && table.cols[0]==6 then 0 else 1
}
"""
SUFFIX = """fn suffix(in src:[u8])->ByteVec
 requires src.len>0 && src.len<=isize.max-24
 ensures out.len==src.len && out[0]==35 && all(1,out.len,|i| out[i]==src[i])
= {
 let mut dst=byte_vec()
 vec_push(mut dst,35)
 vec_extend(mut dst,src[1..src.len])
 move(dst)
}
fn main()->usize ensures out==0 = {
 let mut bytes=suffix("abc")
 let copy=vec_bytes(bytes)
 vec_clear(mut bytes)
 vec_push(mut bytes,42)
 let snapshot=view_bytes(vec_view(bytes))
 if copy=="#bc" && snapshot=="*" && vec_len(bytes)==1 then 0 else 1
}
"""
OWNED_RESULT = """fn get(ok:Bool)->Result[Vec[u16],u8]
 ensures match out { Ok(xs)=>ok && xs.len==1 && xs[0]==42, Err(e)=>!ok && e==3 }
= {
 let mut xs=Vec[u16]()
 xs.push(42)
 if !ok { return Err(3) }
 Ok(move(xs))
}
fn load(ok:Bool)->Result[Vec[u16],u8]
 ensures match out { Ok(xs)=>ok && xs.len==2 && xs[0]==42 && xs[1]==9, Err(e)=>!ok && e==3 }
= {
 let mut temp=Vec[u8]()
 temp.push(1)
 let mut data=get(ok)?
 data.push(9)
 Ok(move(data))
}
fn read(ok:Bool)->usize ensures out==(if ok then 9 else 3)
= match load(ok) { Ok(xs)=>usize(xs[1]), Err(e)=>widen(e) }
fn main()->usize ensures out==0 = if read(true)==9 && read(false)==3 then 0 else 1
"""


def tree_nodes(node):
    yield node
    for child in node[5:]:
        if isinstance(child, list):
            yield from tree_nodes(child)


MIXED = """type P = {x:u32,y:u32}
type Inner = {rows:Vec[P],seen:WordMap,tag:ByteVec}
type Packet = {count:usize,t:Inner,log:ByteVec}
fn main()->usize ensures out==0 = {
  let mut p=Packet(0,Inner(Vec[P](),word_map(),byte_vec()),byte_vec())
  p.t.rows.push(P(2,3))
  p.t.tag.push(65)
  p.log.push(42)
  let saved=p.t.rows[0]
  let snapshot=vec_bytes(p.t.tag)
  p.t.rows[0].x=5
  p.t.tag.clear()
  p.count=usize(p.t.rows[0].x)
  p.t.seen=word_map()
  let q=move(p)
  if q.count==5 && q.t.rows[0].y==3 && saved.x==2 &&
     snapshot=="A" && q.t.tag.len==0 && q.log[0]==42 then 0 else 1
}
"""


class StorageTests(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    check = focus.FocusProofTests.check
    query = focus.FocusProofTests.query
    verify = induction.InductionTests.verify
    native = induction.InductionTests.native

    def trace(self, code, allocations):
        exe = self.root / "trace"
        build_c(exe, b"#define SLOP_VEC_TRACE 1\n#define SLOP_KEEP_CHECKS 1\n" + code)
        run = subprocess.run([exe], capture_output=True, check=True, timeout=20)
        self.assertEqual(run.stdout, b"")
        balance = 0
        for line in run.stderr.splitlines():
            self.assertIn(line, (b"vec alloc", b"vec free"))
            balance += 1 if line == b"vec alloc" else -1
            self.assertGreaterEqual(balance, 0)
        self.assertEqual((balance, run.stderr.count(b"vec alloc")), (0, allocations))

    def test_owned_rows_example_with_both_provers(self):
        # The contract suite manifest also selects the measured build-cost cohort.
        source = focus.EXAMPLES / "contracts/owned_rows.slop"
        env = dict(os.environ, SLOPC=str(focus.SLOPC), PYTHON=sys.executable)
        for flags in ((), ("--no-z3",)):
            with self.subTest(flags=flags):
                run = subprocess.run([focus.LAUNCHER, "run", source, *flags], env=env,
                                     capture_output=True, timeout=30)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))

    def test_quantified_append_transfer_and_lexical_view(self):
        code, report = self.verify(COUNTDOWN)
        info = report["storage"]
        self.assertEqual(info["element_limits"], {"u16": 2**(report["usize_bits"]-2)-1})
        self.assertEqual(info["lexical_checks"], {"moves": 1, "named_views": 1})
        self.assertEqual(info["arithmetic_checks"], 25)
        self.assertEqual(info["runtime_helpers_sha256"], prove_vector.HELPERS)
        self.assertTrue(info["requires_successful_allocation"])
        self.assertIn("Assumes allocation succeeds", verified.describe(report, False))
        self.assertIn(b"Assumes allocation succeeds", self.query("append", as_json=False))
        self.trace(code, 1)
        self.native(COUNTDOWN)

    def test_compiled_elements_across_capacity_boundaries_and_at_maximum(self):
        code, _ = self.verify(COUNTDOWN)
        harness = b"#define main compiled_entry\n" + code + b"""
#undef main
static int check(unsigned n) {
    SlopVec xs = sl_0_countdown(n);
    if (xs.len != n || xs.cap < xs.len) return 1;
    for (unsigned i = 0; i < n; ++i) {
        if (SL_VEC_AT(uint16_t,xs,i) != n-i) return 2;
    }
    slop_vec_drop(&xs);
    return 0;
}
int main(void) {
    for (unsigned i = 0; i <= 1024; ++i) if (check(i)) return 1;
    for (unsigned cap = 2048; cap <= 32768; cap *= 2)
        if (check(cap-1) || check(cap) || check(cap+1)) return 2;
    return check(65535);
}
"""
        exe = self.root / "oracle"
        build_c(exe, harness)
        subprocess.run([exe], check=True, timeout=20)

    def test_length_alone_cannot_justify_a_claim_about_the_prefix(self):
        bad = COUNTDOWN.replace("= xs.push(n)", "= { xs.push(n)\n xs.set(0,n) }")
        problem = self.verify(bad, "postcondition")
        self.assertEqual(problem["function"], "append")
        old = unpack(problem["inputs"]["xs"])
        after = unpack(problem["outcome"]["xs"])
        self.assertEqual(len(after), len(old)+1)
        self.assertNotEqual(after[:-1], old)
        self.assertEqual(after[-1], problem["inputs"]["n"])
        self.verify(COUNTDOWN.replace("append(mut xs,left)", "append(mut xs,left-1)"), "invariant_step")
        # The implementation is unchanged. Without the prefix guarantee the
        # caller must consider an append that also changes an earlier slot.
        weak = COUNTDOWN.replace(" &&\n          all(0,old(xs.len),|j| xs[j]==old(xs[j]))", "")
        self.verify(weak, "invariant_step")

    def test_bounded_induction_search_can_only_supply_a_counterexample(self):
        # Force the first unrestricted induction query to be inconclusive.
        # A restricted SAT result explains a failure. Restricted UNSAT
        # cannot turn the original unknown into a proof.
        original = contracts.Check.prove

        def uncertain(check, condition, site, code, message, **details):
            if code != "invariant_step" or check.fn.name != "countdown":
                return original(check, condition, site, code, message, **details)
            solver_check = check.solver.check
            first = True

            def once(*args):
                nonlocal first
                if first:
                    first = False
                    return z3.unknown
                return solver_check(*args)

            with patch.object(check.solver, "check", once), patch.object(instances, "impossible", return_value=False):
                return original(check, condition, site, code, message, **details)

        with patch.object(contracts.Check, "prove", uncertain), patch.object(second_tries, "WAYS", ()):
            self.verify(COUNTDOWN, "unknown")
            failure = self.verify(COUNTDOWN.replace("append(mut xs,left)", "append(mut xs,left-1)"),
                                  "invariant_step")
            self.assertLessEqual(failure["inputs"]["n"], 4)

    def test_live_view_overlap_and_read_after_move_stop_the_build(self):
        invalid = COUNTDOWN.replace("first=view[0]", "first=xs.pop()+view[0]")
        problem = self.verify(invalid, "live_view")
        self.assertEqual((problem["owner"], problem["view"]), ("xs", "view"))
        invalid = COUNTDOWN.replace("let last=xs.pop()", "let ys=move(xs)\n  let last=xs.pop()")
        self.verify(invalid, "use_after_move")
        self.verify(TABLE.replace("table.cols.push(6)", "table.vals.push(6)"), "live_view")

    def test_independent_lexical_check_rejects_damaged_proof_trees(self):
        self.entry.write_text(COUNTDOWN)
        data = focus_proof.native([focus.SLOPC, "--focus", "main", "--file", self.entry,
                                   "--json", "--proof-input"])
        main = next(f["node"][-1] for f in data["definitions"] if f["node"][5][4] == "main")
        # Put the pop between the view and its read after compilation.
        scope = next(n for n in main[5:] if n[0] == "block")
        pop = next(n for n in main[5:] if n[0] == "bind")
        scope.insert(-1, deepcopy(pop))
        with self.assertRaises(contracts.Rejected) as caught:
            contracts.Program(data).verify()
        self.assertEqual(caught.exception.diagnostic["code"], "live_view")
        scope.pop(-2)
        # Put it in the index, which the program evaluates before it reads the view.
        index = next(n for n in tree_nodes(scope[-1]) if n[0] == "index")
        index[-1], number = deepcopy(pop[-1]), index[-1]
        with self.assertRaises(contracts.Rejected) as caught:
            contracts.Program(data).verify()
        self.assertEqual(caught.exception.diagnostic["code"], "live_view")
        index[-1] = number
        producer = next(f["node"][-1] for f in data["definitions"] if f["node"][5][4] == "0_countdown")
        producer.append(deepcopy(producer[-1]))
        with self.assertRaises(contracts.Rejected) as caught:
            contracts.Program(data).verify()
        self.assertEqual(caught.exception.diagnostic["code"], "use_after_move")

    def test_read_only_loan_disjoint_fields_and_move_of_record(self):
        code, result = self.verify(TABLE)
        self.trace(code, 2)
        self.assertEqual(result["storage"]["lexical_checks"]["moves"], 1)
        self.verify(TABLE.replace("table.vals.set(0,10)", "table.vals.set(1,10)"), "out_of_bounds")
        self.verify(TABLE.replace("view[0]==10", "view[0]==42"), "postcondition")

    def test_mixed_owners_drop_in_reverse_without_freeing_handles(self):
        code, report = self.verify(MIXED)
        self.trace(code, 3)
        self.native(MIXED)
        info = report["storage"]
        self.assertEqual(info["opaque_handles"], ["WordMap"])
        self.assertEqual(info["cleanup_fields"], {"0_Inner": ["tag", "rows"], "0_Packet": ["log", "t"]})
        self.assertGreater(info["transfer_checks"], 0)
        self.verify(MIXED.replace("saved.x==2", "saved.x==5"), "postcondition")
        self.verify(MIXED.replace("q.count==5", "q.count==4"), "postcondition")
        # Changing a generated helper must fail even with an unchanged tree.
        command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry)
        data = focus_proof.native([*command, "--proof-unit"])
        for old, new in (("slop_drop_vec(&v->f_tag);", "slop_drop_vec(&v->f_seen);"),
                         ("drop_0_Inner(&v->f_t);", ""), ("*v = (ty_0_Packet){0};", "")):
            changed = data["candidate_c"].replace(old, new)
            self.assertNotEqual(changed, data["candidate_c"])
            with self.assertRaises(verified.Failure) as error:
                contracts.Program(dict(data, candidate_c=changed))
            self.assertEqual(error.exception.fields["code"], "storage_model")

    def test_handles_give_no_numeric_or_alias_facts(self):
        source = """type Item = {data:Vec[u8],cache:WordMap}
fn f(in t:Item)->usize ensures out<10 = t.data.len
"""
        problem = self.check(source, code="postcondition")
        self.assertEqual(problem["inputs"]["t"]["cache"], {"opaque": "WordMap"})
        self.check(source.replace("out<10", "out==t.cache"), code="contract_type")
        self.check(source.replace("out<10", "t.cache==t.cache"), code="contract_type")
        self.check(source.replace("t.data.len", "map_get(t.cache,\"q\")"), code="unsupported_proof")

    def test_first_allocation_must_fit_sixteen_elements(self):
        # Model a slot so wide that the target cannot allocate the first block.
        zero = z3.IntVal(0)
        view = contracts.Slice("u8", z3.K(z3.IntSort(), zero), zero, zero, [])
        for limit in (15, 16):
            failed = []

            def check(claim, node, code, message, **kwargs):
                if not z3.is_true(z3.simplify(claim)):
                    failed.append(code)

            storage.change(z3, view, "push", [zero], True, check, None, {"u8": limit})
            self.assertEqual(failed, ["initial_capacity"] if limit < 16 else [])
            failed.clear()
            storage.change(z3, view, "extend", [view], True, check, None, {"u8": limit})
            self.assertFalse(failed)

    def test_words_allocation_limit_uses_the_target_width(self):
        source = """fn f(n:usize)->usize requires n<=isize.max/WIDTH ensures out==n = {
  let a=words(n)
  n
}
fn main()->Unit = ()
"""
        for target, width in (("native", 8), ("wasm32-wasi", 4)):
            self.verify(source.replace("WIDTH", str(width)), target=target)
            self.verify(source.replace("WIDTH", str(width // 2)), "storage_limit", target=target)

    def test_swap_remove_returns_old_cell_and_moves_last(self):
        source = """fn f(mut xs:Vec[u16],i:usize)->u16
 requires i<xs.len
 ensures out==old(xs[i]) && xs.len+1==old(xs.len)
 ensures i<xs.len ==> xs[i]==old(xs[xs.len-1])
= xs.swap_remove(i)
"""
        self.check(source)
        self.check(source.replace("out==old(xs[i])", "out==old(xs[0])"), code="postcondition")
        self.check(source.replace("xs.swap_remove(i)", "xs.swap_remove(xs.len)"), code="out_of_bounds")

    def test_clear_replace_pop_and_branch_updates(self):
        source = """fn f(mut xs:Vec[i16],n:i16,keep:Bool)->Unit
 requires xs.len>0
 ensures xs.len==(if keep then old(xs.len) else 0) && (!keep || xs[0]==n)
= { if keep { xs.set(0,n) } else { xs.clear() } }
"""
        self.check(source)
        self.check(source.replace("xs.set(0,n)", "xs.clear()"), code="postcondition")
        self.check(source.replace("xs.len>0", "xs.len>=0"), code="contract_bounds")
        self.check(source.replace("xs.set(0,n)", "xs.set(1,n)"), code="out_of_bounds")
        self.check(source.replace("xs[0]==n", "xs[1]==n"), code="contract_bounds")
        problem = self.check("fn f(mut xs:Vec[i8])->Unit ensures xs.len==0 = { let x=xs.pop() }",
                             code="empty_pop")
        self.assertEqual(problem["inputs"]["xs"]["len"], 0)

    def test_old_reads_are_checked_even_with_a_quantifier(self):
        self.verify(COUNTDOWN.replace("old(xs[j])", "old(xs[j+1])"), "contract_bounds")
        self.verify(COUNTDOWN.replace("old(xs[j])", "old(xs[j])+1"), "postcondition")
        self.verify(COUNTDOWN.replace("old(xs[j])", "old(xs[no_such_index])"), "unknown_name")

    def test_symbolic_growth_bound_at_32_and_64_bits(self):
        for target in ("native", "wasm32-wasi"):
            with self.subTest(target=target):
                _, report = self.verify(COUNTDOWN, target=target)
                limit = 2**(report["usize_bits"]-2)-1
                bad = COUNTDOWN.replace("xs.len < isize.max/2", "xs.len <= isize.max/2")
                problem = self.verify(bad, "storage_limit", target=target)
                self.assertEqual(problem["outcome"], {"length": limit, "limit": limit, "additional": 1})
                self.assertEqual(problem["inputs"]["xs"]["len"], limit)
                self.assertEqual(report["storage"]["element_limits"]["u16"], limit)

    def test_byte_extension_copies_a_subrange_and_snapshots_survive_clear(self):
        code, report = self.verify(SUFFIX)
        self.trace(code, 1)
        self.native(SUFFIX)
        self.assertIn("snapshot", report["storage"]["operations"])
        self.verify(SUFFIX.replace("src[1..src.len]", "src[0..src.len-1]"), "postcondition")
        self.verify(SUFFIX.replace(" && src.len<=isize.max-24", ""), "storage_limit")

    def test_lent_bytes_and_explicit_snapshots_for_both_owners(self):
        source = """fn label[T:Copy](in s:[T])->Bytes ensures out=="fixed" = "fixed"
fn size(in s:[u8])->usize ensures out==s.len = s.len
fn count(s:Bytes)->usize ensures out==s.len = s.len
fn main()->usize ensures out==0 = {
 let mut src=Vec[u8]()
 let mut dst=byte_vec()
 vec_extend(mut src,"ABC")
 vec_extend(mut dst,src)
 let n=size(src)+size(dst)+count(src)+count(dst)
 let snapshot=vec_bytes(src[1..3])
 vec_clear(mut src)
 vec_push(mut src,42)
 if label(src)=="fixed" && n==12 && snapshot=="BC" && vec_len(src)==1 then 0 else 1
}
"""
        code, _ = self.verify(source)
        self.trace(code, 2)
        self.verify(source, target="wasm32-wasi")
        self.verify(source.replace('snapshot=="BC"', 'snapshot=="AB"'), "postcondition")

    def test_snapshot_requires_space_for_the_arena_header(self):
        source = """fn copy(in src:ByteVec)->Bytes
 requires src.len<=isize.max-24
 ensures out.len==src.len && all(0,out.len,|i| out[i]==src[i])
= vec_bytes(src)
fn main()->Unit = ()
"""
        for target in ("native", "wasm32-wasi"):
            with self.subTest(target=target):
                _, report = self.verify(source, target=target)
                bits = report["usize_bits"]
                limit = 2**(bits-1)-1-3*(bits//8)
                self.assertEqual(report["storage"]["snapshot_limit"], limit)
                error = self.verify(source.replace("-24", ""), "storage_limit", target=target)
                self.assertGreater(error["inputs"]["src"]["len"], limit)

    def test_error_propagation_preserves_the_active_result_and_releases_owners(self):
        code, _ = self.verify(OWNED_RESULT)
        self.trace(code, 4)
        self.native(OWNED_RESULT)
        self.verify(OWNED_RESULT.replace("data.push(9)", "data.push(8)"), "postcondition")

    def test_target_limits_cover_every_signed_and_unsigned_integer_width(self):
        for signed in ("i", "u"):
            for width in ("8", "16", "32", "64", "size"):
                ty = signed+width
                with self.subTest(ty=ty):
                    source = f"""fn f(mut xs:Vec[{ty}],n:{ty})->Unit
 requires xs.len<isize.max/8
 ensures xs.len==old(xs.len)+1 && xs[old(xs.len)]==n
= xs.push(n)
"""
                    proof = self.check(source)
                    bits = proof["usize_bits"] if width == "size" else int(width)
                    self.assertEqual(proof["storage"]["element_limits"][ty],
                                     (2**(proof["usize_bits"]-1)-1)//(bits//8))

    def test_empty_owner_in_short_circuit_can_be_safe_on_every_path(self):
        source = """fn f(b:Bool)->Bool ensures out==b = {
 let mut xs=Vec[u8]()
 if b { xs.push(9) }
 b && xs.pop()==9
}
"""
        self.check(source)
        self.check(source.replace("b &&", "b ||"), code="empty_pop")
        self.check(source.replace("xs.push(9)", "xs.push(8)"), code="postcondition")

    def test_loop_induction_forgets_the_initial_vector_contents(self):
        source = """fn f(n:usize)->usize
 requires n<100
 ensures out==n
= {
 let mut xs=Vec[u16]()
 for i in 0..n invariant xs.len==i { xs.push(9) }
 xs.len
}
"""
        self.check(source)
        self.check(source.replace("invariant xs.len==i", "invariant xs.len==0"), code="invariant_step")
        self.check(source.replace("invariant xs.len==i", ""), code="storage_limit")
        self.check(source.replace("xs.push(9)", "xs.set(0,9)"), code="out_of_bounds")

    def test_nested_owners_are_outside_this_profile(self):
        self.check("fn f()->usize ensures out==0 = { let xs=Vec[Vec[u16]]()\n xs.len }",
                   code="unsupported_proof")

    @unittest.skipUnless(sys.platform.startswith("linux") and Path("/proc/self/maps").is_file(),
                         "private proof cache requires procfs")
    def test_warm_proofs_do_not_skip_model_or_source_checks(self):
        cache = self.root / "cache"
        _, report = self.verify(COUNTDOWN, cache=cache)
        _, reused = self.verify(COUNTDOWN, cache=cache)
        self.assertEqual(reused["reuse"]["reused"], 3)
        with patch.object(prove_vector, "source_digest", return_value="stale"):
            self.verify(COUNTDOWN, "storage_model", cache=cache)
            command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry)
            with self.assertRaises(verified.Failure) as raised:
                verified.confirm(command, report["revision"], report)
            self.assertEqual(raised.exception.fields["code"], "stale_context")
        with patch.object(prove_vector, "growth", side_effect=lambda ops, cap, need, slots: cap):
            self.verify(COUNTDOWN, "storage_model", cache=cache)
        edited = COUNTDOWN.replace("xs.push(n)", "xs.push(n +% 1)")
        bad = self.verify(edited, "postcondition", cache=cache)
        self.assertEqual(bad, self.verify(edited, "postcondition"))
        self.assertEqual(self.verify(COUNTDOWN, cache=cache)[1]["reuse"]["reused"], 3)
