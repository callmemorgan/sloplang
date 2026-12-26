"""Require a live, correctly typed slot before using a stored function."""

import os
import shlex
import subprocess
import unittest

from bootstrap.test_file_input import build_c
from lab import focus_proof, test_focus_proof as focus, test_induction as loops, test_storage as storage
from lab.test_slice_contracts import unpack
from tools import certify


ROUTES = focus.EXAMPLES / "contracts/routes.slop"
SOURCE = ROUTES.read_text()
PREFIX = SOURCE.split("// Return")[0]
LOOKUP = PREFIX+"""fn lookup(in table:[Action],i:usize)->Action
 requires i<table.len
 ensures out==table[i]
= table[i]
fn main()->usize !{state,alloc}
 ensures out==0
= {
 let mut table=Vec[Action]()
 table.push(down)
 table.push(up)
 let choices=table.view()
 let part=choices[1..2]
 let f=lookup(part,0)
 if f(0)==1 then 0 else 1
}
"""
GROW = PREFIX+"""pub fn add(mut table:Vec[Action],next:Action)->usize !{alloc,state}
 requires table.len<isize.max/8
 ensures out==old(table.len) && table.len==out+1 && table[out]==next &&
         all(0,out,|i| table[i]==old(table[i]))
= {
 let index=table.len
 table.push(next)
 index
}
fn main()->usize !{alloc,state} ensures out==0 = {
 let mut t=Vec[Action]()
 let i=add(mut t,up)
 let j=add(mut t,down)
 let f=t[i]
 let g=t[j]
 if f(0)==1 && g(255)==254 then 0 else 1
}
"""
ALTERNATE = PREFIX+"""fn make(n:u8)->Vec[Action] !{state,alloc}
 ensures out.len==n && all(0,n,|j| out[j]==(if j%2==0 then up else down))
= {
 let mut a=Vec[Action]()
 for i in 0..usize(n) invariant a.len==i && all(0,i,|j| a[j]==(if j%2==0 then up else down)) {
  a.push(if i%2==0 then up else down)
 }
 move(a)
}
fn main()->usize !{alloc,state} ensures out==0 = {
 let ops=make(42)
 let f=ops[40]
 let g=ops[41]
 if f(5)==6 && g(5)==4 then 0 else 1
}
"""


class FunctionVectors(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    verify = loops.InductionTests.verify
    native = loops.InductionTests.native
    trace = storage.StorageTests.trace

    def test_replace_preserves_the_rest_and_returns_the_old_function(self):
        code, r = self.verify(SOURCE)
        self.trace(code, 1)
        self.assertEqual(r["storage"]["function_elements"], ["0_Action"])
        self.assertIn(b"sizeof(ty_0_Action) == sizeof(size_t)", code)
        self.assertIn(b"_Alignof(ty_0_Action)", code)
        self.native(SOURCE)
        for value in ("table.set(0,next)", "table.set(i,previous)"):
            issue = self.query("replace", "--replace", "table.set(i,next)", value, expect=1)
            self.assertEqual(issue["code"], "postcondition")
            before, i, next_fn = (issue["inputs"][k] for k in ("table", "i", "next"))
            rendered = focus_proof.explain(issue)
            self.assertEqual(rendered.count(str(self.entry)), 1)
            self.assertIn('table=["', rendered)
            self.assertEqual(next_fn["file"], str(self.entry))
            self.assertIn("/other/one.slop", focus_proof.show_argument(
                {"function": "up", "file": "/other/one.slop"}, str(self.entry)))
            want = unpack(before)
            want[i] = next_fn
            self.assertNotEqual(unpack(issue["outcome"]["table"]), want)
            self.assertEqual({s["function"] for s in [*want, *unpack(before)]}, {"up","down"})
        self.verify(SOURCE.replace("previous(0)", "current(0)"), "precondition")
        bad = self.verify(SOURCE.replace("let first=table[0]", "let first=table[2]"), "out_of_bounds")
        self.assertEqual(bad["outcome"], {"index": 2, "length": 2})
        self.verify(SOURCE.replace("let current=table.pop()", "table.clear()\n let current=table.pop()"),
                    "empty_pop")

    def test_wrong_index_and_live_loans(self):
        self.native(LOOKUP)
        self.verify(LOOKUP.replace("lookup(part,0)", "lookup(part,1)"), "precondition")
        self.verify(LOOKUP.replace("f(0)", "f(255)"), "precondition")
        self.verify(LOOKUP.replace("let f=lookup", "table.set(1,up)\n let f=lookup"), "live_view")
        self.verify(LOOKUP.replace("let choices=", "let moved=move(table)\n let choices="), "use_after_move")
        self.verify(LOOKUP.replace("requires i<table.len", "requires i<=table.len"), "contract_bounds")
        self.verify(LOOKUP.replace("choices[1..2]", "choices[0..1]"), "precondition")

    def test_symbolic_growth_uses_target_function_pointer_width(self):
        for target in ("native", "wasm32-wasi"):
            with self.subTest(target=target):
                _, report = self.verify(GROW, target=target)
                bits = report["usize_bits"]
                width = bits//8
                limit = ((1 << (bits-1))-1)//width
                self.assertEqual(report["storage"]["element_limits"], {"0_Action": limit})
                precise = GROW.replace("isize.max/8", f"isize.max/{width}")
                self.verify(precise, target=target)
                error = self.verify(precise.replace("table.len<", "table.len<="), "storage_limit", target=target)
                self.assertEqual(error["outcome"], {"length": limit, "additional": 1, "limit": limit})
                self.assertEqual(error["inputs"]["table"]["len"], limit)

    def test_loop_invariants_and_moves(self):
        self.native(ALTERNATE)
        wrong = ALTERNATE.replace("a.push(if i%2==0", "a.push(if i%2==1")
        self.verify(wrong, "invariant_step")
        issue = self.verify(ALTERNATE.replace("ops[40]", "ops[42]"), "out_of_bounds")
        self.assertEqual(issue["outcome"], {"index": 42, "length": 42})
        self.verify(ALTERNATE.replace("g(5)==4", "g(5)==6"), "postcondition")
        self.native(PREFIX+"""fn make()->Vec[Action] !{alloc,state}
 ensures out.len==2 && out[0]==up && out[1]==down
= { let mut a=Vec[Action]()
    a.push(up)
    a.push(down)
    move(a) }
fn main()->usize !{state,alloc}
 ensures out==0
= {
 let mut table=make()
 let answer=table[0]
 table.clear()
 table.push(down)
 let other=table.pop()
 if answer(0)==1 && other(255)==254 then 0 else 1
}
""")

    def test_specialized_function_type_and_copied_lambda(self):
        source = """type Map[T] = static fn(T)->T !{}
fn main()->usize !{state,alloc} ensures out==0 = {
 let mut a=Vec[Map[u8]]()
 a.push(|n| n+%1)
 let f=a[0]
 a.set(0,|n| n+%2)
 let g=a[0]
 if f(255)==0 && g(255)==1 then 0 else 1
}
"""
        code, r = self.verify(source)
        self.native(source)
        ty, = r["storage"]["function_elements"]
        self.assertTrue(ty.startswith("0G"))
        self.assertIn(f"sizeof(ty_{ty})".encode(), code)
        self.verify(source.replace("f(255)==0", "f(255)==1"), "postcondition")
        self.entry.write_text(source)
        proof = self.root/"map.proof"
        certify.certify(self.entry, compiler=focus.SLOPC, output=proof, no_z3=True)
        replay = certify.certify(self.entry, compiler=focus.SLOPC, recheck=proof)
        self.assertEqual(replay["storage"], r["storage"])
        self.assertEqual(replay["certificate"]["solver_queries"], 0)

    def test_a_shared_table_obeys_the_selected_functions_precondition(self):
        source = PREFIX+"""fn read(in table:Vec[Action],i:usize,n:u8)->u8
 requires i<table.len && (if table[i]==up then n<255 else n>0)
 ensures out==(if table[i]==up then n+1 else n-1)
= {
 let f=table[i]
 f(n)
}
fn main()->usize !{alloc,state} ensures out==0 = {
 let mut t=Vec[Action]()
 t.push(up)
 t.push(down)
 if read(t,0,0)==1 && read(t,1,255)==254 then 0 else 1
}
"""
        self.native(source)
        self.verify(source.replace("read(t,1,255)", "read(t,1,0)"), "precondition")
        self.verify(source.replace("n<255 else n>0", "n<255 else n>=0"), "precondition")
        self.verify(source.replace("n+1 else n-1", "n+1 else n+1"), "postcondition")

    def test_update_each_slot_at_each_growth_boundary(self):
        code, _ = self.verify(SOURCE)
        # Replace updates the borrowed vector directly. The alias must end
        # before the harness calls the verified function from C.
        self.assertIn(b"#define v_table (*slot_table)\n", code)
        self.assertIn(b"#undef v_table\n", code)
        program = b"#define main slop_entry\n" + code + b"""
#undef main
int main(void) {
    SlopVec table = {0};
    for (size_t len=1; len<=257; ++len) {
        SL_VEC_PUSH(ty_0_Action, &table, (len%2 ? sl_0_up : sl_0_down));
        for (size_t i=0; i<len; ++i) {
            ty_0_Action expected = i%2 ? sl_0_down : sl_0_up;
            ty_0_Action next = i%2 ? sl_0_up : sl_0_down;
            ty_0_Action old = sl_0_replace(&table, i, next);
            if (old != expected || table.len != len) return 1;
            for (size_t j=0; j<len; ++j) {
                ty_0_Action read = SL_VEC_AT(ty_0_Action,table,j);
                if (read != (i==j ? next : (j%2 ? sl_0_down : sl_0_up))) return 2;
            }
            if (sl_0_replace(&table, i, old) != next) return 3;
        }
    }
    slop_vec_drop(&table);
    return 0;
}
"""
        path = self.root/"replace"
        build_c(path, program)
        subprocess.run([path], timeout=30, check=True)

    def test_the_linker_cannot_silently_choose_a_wider_function_element(self):
        code, _ = self.verify(SOURCE)
        # Model a mismatch at the target compiler's layout check.
        wrong = code.replace(b"sizeof(ty_0_Action) == sizeof(size_t)",
                             b"sizeof(ty_0_Action) == 2*sizeof(size_t)")
        cc = shlex.split(os.environ.get("CC", "cc"))
        result = subprocess.run([*cc, "-std=c11", "-I", focus.ROOT/"bootstrap", "-x", "c",
                                 "-fsyntax-only", "-"], input=wrong, capture_output=True, timeout=45)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"proof function slot layout mismatch", result.stderr)

    def test_new_provider_rechecks_a_read_under_a_warm_cache(self):
        cache = self.root/"proofs"
        source = PREFIX+"""fn use_slot(in ops:Vec[Action],n:u8)->u8
 requires ops.len>0 && n>0 && n<255
 ensures out!=n
= { let first=ops[0]
    first(n) }
fn main()->Unit = {
 let mut table=Vec[Action]()
 table.push(up)
 table.push(down)
 let v=use_slot(table,1)
}
"""
        self.verify(source, cache=cache)
        self.verify(source, cache=cache)
        added = source.replace("fn main", "fn same(n:u8)->u8 ensures out==n = n\nfn main")
        added = added.replace(" table.push(down)", " table.push(down)\n table.push(same)")
        issue = self.verify(added, "postcondition", cache=cache)
        self.assertEqual(issue["function"], "use_slot")
        self.assertEqual(unpack(issue["inputs"]["ops"])[0]["function"], "same")
        self.assertEqual(issue["outcome"]["out"], issue["inputs"]["n"])
