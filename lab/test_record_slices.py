"""Record vector contents, layout, construction and proof replay."""

import subprocess

from bootstrap.test_file_input import build_c
from lab import certificates, evaluate, outcomes, test_definitions, verified
from lab.test_slice_contracts import unpack


# Merge closed ranges sorted by start. Every time belongs to the same
# union before and after, and no two output ranges touch or overlap.
MERGE_RANGES = """pub type Span = {start:u32,end:u32}
pub fn merge(in xs:[Span])->Vec[Span]
  requires all(0,xs.len,|j| xs[j].start<=xs[j].end)
  requires all(1,xs.len,|j| xs[j-1].start<=xs[j].start)
  ensures out.len<=xs.len && all(0,out.len,|j| out[j].start<=out[j].end)
  ensures all(1,out.len,|j| out[j-1].end<out[j].start)
  ensures all(0,u32.max+1,|t|
    all(0,out.len,|j| !(out[j].start<=t<=out[j].end)) ==
    all(0,xs.len,|j| !(xs[j].start<=t<=xs[j].end)))
= {
  let mut v=Vec[Span]()
  for i in 0..xs.len
    invariant v.len<=i && all(0,v.len,|j| v[j].start<=v[j].end)
    invariant all(1,v.len,|j| v[j-1].end<v[j].start)
    invariant v.len>0 ==> i>0 && v[v.len-1].start<=xs[i-1].start
    invariant all(0,u32.max+1,|t|
      all(0,v.len,|j| !(v[j].start<=t<=v[j].end)) ==
      all(0,i,|j| !(xs[j].start<=t<=xs[j].end))) {
    let next=xs[i]
    prove all(0,u32.max+1,|t|
      all(0,i+1,|j| !(xs[j].start<=t<=xs[j].end)) ==
      (all(0,i,|j| !(xs[j].start<=t<=xs[j].end)) && !(next.start<=t<=next.end)))
    ghost prev=v
    if v.len==0 || v[v.len-1].end<next.start then {
      v.push(next)
    } else {
      let p=v.len-1
      let last=v[p]
      if last.end<next.end { v.set(p,Span(last.start,next.end)) }
    }
    prove all(0,u32.max+1,|t|
      all(0,v.len,|j| !(v[j].start<=t<=v[j].end)) ==
      (all(0,prev.len,|j| !(prev[j].start<=t<=prev[j].end)) && !(next.start<=t<=next.end)))
  }
  move(v)
}
"""
LOAN = """pub type Span = {start:u32,end:u32}
fn replace(mut xs:[Span],item:Span)->Span
  requires xs.len==1
  ensures xs[0]==item && out==old(xs[0])
= {
  let saved=xs[0]
  xs.set(0,item)
  saved
}
pub fn change(mut xs:[Span],item:Span)->Span
  requires xs.len==3
  ensures xs[0]==old(xs[0]) && xs[1]==item && xs[2]==old(xs[2]) && out==old(xs[1])
= replace(mut xs[1..2],item)
"""
PUSH = """pub type Slot = {key:u32,count:usize}
pub fn add(mut xs:Vec[Slot],value:Slot)->Unit
  requires xs.len<isize.max/16
  ensures xs.len==old(xs.len)+1 && xs[old(xs.len)]==value &&
    all(0,old(xs.len),|i| xs[i]==old(xs[i]))
= xs.push(value)
"""
NESTED = """pub type Span = private {start:u32,end:u32} where start<=end
pub type Entry = {flag:Bool,span:Span,num:i8}
pub fn get(in xs:[Entry])->Entry
  requires xs.len>0
  ensures out==xs[0]
= {
  prove xs[0].span.start<=xs[0].span.end
  let mut v=Vec[Entry]()
  v.push(xs[0])
  v.pop()
}
"""
PRIVATE = """pub type Span = private {start:u32,end:u32} where start<=end
pub fn copy(in xs:[Span])->Vec[Span]
  requires xs.len>0
  ensures out.len==1 && out[0]==xs[0]
= {
  let mut v=Vec[Span]()
  v.push(Span(xs[0].start,xs[0].end))
  prove v[0].start<=v[0].end
  move(v)
}
"""
SUFFIX = """pub type Span = {start:u32,end:u32}
fn first(in xs:[Span])->u32
  requires xs.len>0
  ensures out==xs[0].start
= xs[0].start
pub fn second(in xs:[Span])->u32
  requires xs.len>1
  ensures out==first(xs[1..xs.len])
= xs[1].start
"""
NODE = """pub type Node = {key:u32,value:u32,left:u32,right:u32}
fn inc(n:u32)->usize decreases n = if n==0 then 0 else inc(n-1)+1
pub fn get(in xs:[Node])->u32
 requires xs.len>0 && xs[0].value<=1
 ensures out==inc(xs[0].value)
= xs[0].value
"""


class RecordSlices(test_definitions.Prover):
    def replay(self, source, **options):
        command = self.command(source, **options)
        for local in (False, True):
            with self.subTest(local=local):
                evidence = certificates.Evidence(no_z3=local)
                code, report, _ = verified.prove_unit(command, library=True, evidence=evidence)
                saved = certificates.Evidence(evidence.serialize())
                again, replay, _ = verified.prove_unit(command, library=True, evidence=saved)
                self.assertEqual((again, replay["functions"]), (code, report["functions"]))
                self.assertEqual(replay["certificate"]["solver_queries"], 0)

    def test_indexed_store_preserves_other_slots_fields_and_copies(self):
        source = """pub type P = {x:u32,y:u32}
pub type Row = {p:P,ready:Bool}
pub fn put(mut xs:Vec[Row],i:usize,v:u32)->Unit
  requires i<xs.len
  ensures xs.len==old(xs.len) &&
    all(0,xs.len,|j| xs[j].p.x==(if i==j then v else old(xs[j].p.x)) &&
                           xs[j].p.y==old(xs[j]).p.y && xs[j].ready==old(xs[j].ready))
= { xs[i].p.x=v }
"""
        self.replay(source)
        self.replay(source, target="wasm32-wasi")
        single = """pub type P = {x:u32,y:u32}
pub fn put(mut xs:Vec[P],v:u32)->Unit
  requires xs.len==1
  ensures xs.len==1 && xs[0].x==v && xs[0].y==old(xs[0].y)
= { xs[0].x=v }
"""
        for local in (False, True):
            self.refuse(single.replace("xs[0].x=v", "xs[1].x=v"), "out_of_bounds", no_z3=local)
            wrong = self.refuse(single.replace("xs[0].x=v", "xs[0].y=v"), "postcondition", no_z3=local)
            self.assertEqual(wrong.fields["execution"]["status"], "violated")
        program = self.prove(source)[2]
        row = {"p": {"x": 7, "y": 11}, "ready": True}
        inputs = {"xs": {"len": 3, "default": row, "items": []}, "i": 1, "v": 99}
        result = evaluate.call(program, program.targets[0], inputs)
        self.assertEqual(unpack(result["xs"]), [row, {"p": {"x": 99, "y": 11}, "ready": True}, row])
        self.assertTrue(evaluate.permits(program, program.targets[0], inputs, result))

    def test_indexed_store_loop_has_a_fixed_length_and_an_inductive_frame(self):
        source = """pub type P = {x:u32,y:u32}
pub fn put(mut xs:Vec[P],v:u32)->Unit
  ensures xs.len==old(xs.len) &&
    all(0,xs.len,|j| xs[j].x==v && xs[j].y==old(xs[j].y))
= {
  for i in 0..xs.len
    invariant all(0,i,|j| xs[j].x==v)
    invariant all(0,xs.len,|j| xs[j].y==old(xs[j].y)) {
    xs[i].x=v
  }
}
"""
        self.replay(source)
        self.refuse(source.replace("xs[i].x=v", "xs[i].y=v"), "invariant_step")
        # A push invalidates the fixed-length frame even alongside a field store.
        changed = source.replace("xs[i].x=v", "xs[i].x=v\n    xs.push(P(v,v))")
        self.refuse(changed)

    def test_fallible_value_leaves_the_slot_untouched_on_error(self):
        source = """pub type P = {x:u32,y:u32}
fn get(ok:Bool)->Result[u32,u8]
  ensures match out { Ok(x) => ok && x==5, Err(e) => !ok && e==2 }
= if ok then Ok(5) else Err(2)

pub fn put(mut xs:Vec[P],ok:Bool)->Result[u32,u8]
  requires xs.len==1
  ensures xs.len==1 && xs[0].y==old(xs[0].y) && xs[0].x==(if ok then 5 else old(xs[0].x))
  ensures match out { Ok(x) => ok && x==5, Err(e) => !ok && e==2 }
= {
  xs[0].x=get(ok)?
  Ok(xs[0].x)
}
"""
        self.replay(source)
        program = self.prove(source)[2]
        for ok in (False, True):
            inputs = {"xs": {"len": 1, "default": {"x": 4, "y": 9}, "items": []}, "ok": ok}
            result = evaluate.call(program, program.targets[0], inputs)
            self.assertEqual(unpack(result["xs"]), [{"x": 5 if ok else 4, "y": 9}])
            self.assertTrue(evaluate.permits(program, program.targets[0], inputs, result))

    def test_merge_ranges(self):
        code, report, _ = self.prove(MERGE_RANGES)
        self.assertEqual(report["storage"]["record_widths"], {"0_Span": 8})
        exe = self.work/"merge"
        build_c(exe, code+b"""
int main(void) {
    ty_0_Span a[] = {{0,0}, {0,4}, {1,2}, {4,8}, {9,10}, {20,UINT32_MAX}};
    SlopVec v = sl_0_merge((SlopView){a,0});
    if (v.len) return 1;
    slop_vec_drop(&v);
    v = sl_0_merge((SlopView){a,6});
    if (v.len != 3) return 2;
    ty_0_Span *p = v.data;
    if (p[0].f_start || p[0].f_end != 8 || p[1].f_start != 9 || p[1].f_end != 10 ||
        p[2].f_start != 20 || p[2].f_end != UINT32_MAX) return 3;
    slop_vec_drop(&v);
    return 0;
}
""")
        subprocess.run([exe], check=True, timeout=10)
        self.refuse(MERGE_RANGES.replace("  for i", "  v.push(Span(1,1))\n  for i"), "invariant_entry")

    def test_writable_subrange_preserves_both_sides_and_replays_a_bad_call(self):
        self.replay(LOAN)
        for local in (False, True):
            error = self.refuse(LOAN.replace("out==old(xs[1])", "out==old(xs[2])"),
                                "postcondition", no_z3=local).fields
            a, b, c = unpack(error["inputs"]["xs"])
            self.assertNotEqual(b, c)
            self.assertEqual(error["outcome"]["out"], b)
            self.assertEqual(unpack(error["outcome"]["xs"]), [a, error["inputs"]["item"], c])
            self.assertEqual(error["replay"]["status"], "reproduced")
            self.refuse(LOAN.replace("xs.set(0,item)", "xs.set(1,item)"), "out_of_bounds", no_z3=local)

    def test_slot_padding_and_exact_growth_limit_on_each_target(self):
        for target, width in (("native", 16), ("wasm32-wasi", 8)):
            source = PUSH.replace("max/16", f"max/{width}")
            self.replay(source, target=target)
            code, report, _ = self.prove(source, target=target)
            limit = (2**(report["usize_bits"]-1)-1)//width
            self.assertEqual(report["storage"]["element_limits"], {"0_Slot": limit})
            self.assertIn(f"sizeof(ty_0_Slot) == {width}".encode(), code)
            for local in (False, True):
                bad = self.refuse(source.replace("xs.len<", "xs.len<="), "storage_limit", target=target, no_z3=local)
                self.assertEqual(bad.fields["outcome"], {"length": limit, "additional": 1, "limit": limit})

    def test_nested_private_fields_bool_and_signed_slots(self):
        self.replay(NESTED)
        for local in (False, True):
            self.prove(PRIVATE, no_z3=local)
            bad = PRIVATE.replace("Span(xs[0].start,xs[0].end)", "Span(xs[0].end,xs[0].start)")
            error = self.refuse(bad, "record_invariant", no_z3=local).fields
            self.assertGreater(error["outcome"]["start"], error["outcome"]["end"])
            self.refuse(PRIVATE.replace("where start<=end", "where start<start"), "empty_invariant", no_z3=local)
            self.refuse(NESTED.replace("v.push(xs[0])", "v.push(Entry(!xs[0].flag,xs[0].span,xs[0].num))"),
                        "postcondition", no_z3=local)
            self.refuse(NESTED.replace("v.push(xs[0])", "v.clear()"), "empty_pop", no_z3=local)

    def test_proof_helper_sees_offset_and_nominal_type(self):
        self.replay(SUFFIX)
        self.replay(NODE)
        other = "pub type Other = {start:u32,end:u32}\n"
        for local in (False, True):
            self.refuse(SUFFIX.replace("= xs[1].start", "= xs[0].start"), "postcondition", no_z3=local)
            wrong = other + SUFFIX.replace("second(in xs:[Span]", "second(in xs:[Other]")
            self.refuse(wrong, "contract_type", no_z3=local)

    def test_result_uniqueness_and_concrete_execution_compare_every_field(self):
        _, _, program = self.prove(PRIVATE)
        self.assertEqual(outcomes.review(program)[0]["status"], "unique")
        item = {"start": 4, "end": 9}
        result = evaluate.call(program, program.targets[0], {"xs": {"len": 1, "items": [], "default": item}})
        self.assertEqual(unpack(result["out"]), [item])

    def test_write_loop_on_a_specialized_record_replaces_every_field(self):
        source = """pub type Pair[T] = {a:T,b:T}
pub fn fill(mut xs:[Pair[u32]],item:Pair[u32])->Unit
  ensures all(0,xs.len,|j| xs[j]==item)
= {
  for i in 0..xs.len
    invariant all(0,i,|k| xs[k]==item) {
    xs.set(i,item)
  }
}
"""
        self.replay(source)
        for local in (False, True):
            self.refuse(source.replace("xs.set(i,item)", "xs.set(i,Pair(item.b,item.a))"),
                        "invariant_step", no_z3=local)

    def test_an_owner_inside_a_record_is_not_a_plain_slot(self):
        source = """pub type Row = {data:Vec[u32]}
pub fn make()->Vec[Row]
  ensures out.len==1
= {
  let mut v=Vec[Row]()
  v.push(Row(Vec[u32]()))
  move(v)
}
"""
        for local in (False, True):
            self.refuse(source, "unsupported_proof", no_z3=local)
