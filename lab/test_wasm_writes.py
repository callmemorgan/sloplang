"""Linked code may write only inside a mut slice, and a refused call touches nothing.

Most of these rules show up in a function without a loop, so each verdict takes
a moment. Loops have a file of their own in test_linked_memory.
"""

from itertools import islice
import random
import unittest

from lab import bundle, test_byte_contracts as binary, test_linked_memory as linked, test_verified as builds
from lab import verified, wasm_proof
from lab.test_bundle import claims, produce
from lab.test_linked_memory import FITS, TAKE, TWO
from lab.test_wasm_memory import OPS, Checks, EngineChecks, mutants
from lab.test_wasm_proof import section
from tools import verify, wasm


OPS.update({"i64.or": 0x84, "i32.le_s": 0x4c})
# This one trusts its caller about the index.
PUT = """pub fn put(mut dst:[u8],i:usize)->Unit !{state}
  requires i<dst.len
  ensures all(0,dst.len,|j| dst[j]==(if j==i then 0 else old(dst[j])))
= dst.set(i,0)
"""
CLEAR = """pub fn clear(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==0)
= {
  for i in 0..dst.len
    invariant all(0,i,|j| dst[j]==0) { dst.set(i,0) }
}
"""
# Any test that agrees with the rule will do. This one asks whether the slices are apart.
APART = ("get 1; i32.eqz; get 3; i32.eqz; i32.or; get 0; extend; get 1; extend; i64.add; get 2; extend; i64.le_u; i32.or; "
         "get 2; extend; get 3; extend; i64.add; get 0; extend; i64.le_u; i32.or; i32.eqz; br_if 0;")
CHECKS = FITS.format(0, 1)+FITS.format(2, 3)+APART
EMPTY = "get 1; i32.eqz; get 3; i32.eqz; i32.or; if; return; end;"
MOVE = "get 2; get 0; i32.load8_u 0 0; i32.store8 0 0;"
BODY = EMPTY+MOVE+"return;"


def module(code, name="take", inputs=(32,)*4, results=(), **options):
    return linked.module(code, name, inputs, results, locals_=1, **options)


def guarded(body, checks=CHECKS):
    return f"block; {checks} {body} end; unreachable"


OUTSIDE = "write outside its writable arguments"
RIGHT = {
    "as_compiled": guarded(BODY),
    # The order of the checks makes no difference.
    "overlap_first": guarded(BODY, APART+FITS.format(2, 3)+FITS.format(0, 1)),
    # Nobody can see a byte that changes twice during one call.
    "writes_twice": guarded(EMPTY+"get 2; i32.const 7; i32.store8 0 0;"+MOVE+"return;"),
    # An empty slice overlaps nothing, so this test may leave the empty cases out.
    "one_comparison": guarded(BODY, FITS.format(0, 1)+FITS.format(2, 3)+(
        "get 0; extend; get 2; extend; get 0; get 2; i32.gt_u; select;"
        "get 0; extend; get 1; extend; i64.add; get 2; extend; get 3; extend; i64.add;"
        "get 0; extend; get 1; extend; i64.add; get 2; extend; get 3; extend; i64.add; i64.lt_u; select;"
        "i64.lt_u; br_if 0;")),
    # A wide write is fine if every byte of it belongs to dst and the contract agrees.
    "keeps_a_neighbour": guarded(EMPTY+MOVE+"get 3; i32.const 1; i32.gt_u; if; get 2; get 2; i32.load8_u 0 1; "
                                 "i32.store8 0 1; end; return;"),
}
WRONG = (
    # The write itself.
    ("one_past_dst", guarded(BODY.replace("i32.store8 0 0", "i32.store8 0 1")), OUTSIDE),
    ("one_before_dst", guarded(BODY.replace("get 2; get 0;", "get 2; i32.const 1; i32.sub; get 0;", 1)), OUTSIDE),
    ("too_wide", guarded(BODY.replace("i32.store8 0 0", "i32.store16 0 0")), OUTSIDE),
    ("into_src", guarded(BODY.replace("return;", "get 0; i32.const 0; i32.store8 0 0; return;", 2)), OUTSIDE),
    # This leaves every byte as it was. The rule covers each write, whatever it stores.
    ("same_byte_into_src", guarded(EMPTY+MOVE+"get 0; get 0; i32.load8_u 0 0; i32.store8 0 0; return;"), OUTSIDE),
    ("fixed_address", guarded(EMPTY+MOVE+"i32.const 1024; i32.const 0; i32.store8 0 0; return;"), OUTSIDE),
    ("into_an_empty_dst", guarded(MOVE+"return;"), "outside its"),
    # The final bytes.
    ("wrong_byte", guarded(BODY.replace("i32.store8 0 0", "i32.const 1; i32.add; i32.store8 0 0")), "violate its Slop postcondition"),
    ("nothing", guarded("return;"), "violate its Slop postcondition"),
    ("clears_the_next_byte", guarded(EMPTY+MOVE+"get 3; i32.const 1; i32.gt_u; if; get 2; i32.const 0; i32.store8 0 1; end; "
                                     "return;"), "violate its Slop postcondition"),
    # The checks that come first.
    ("no_overlap_check", guarded(BODY, FITS.format(0, 1)+FITS.format(2, 3)), "outside its"),
    ("no_range_check_for_dst", guarded(BODY, FITS.format(0, 1)+APART), "outside"),
    # A sum in 32 bits is zero for a slice that ends at 2^32.
    ("overlap_in_32_bits", guarded(BODY, FITS.format(0, 1)+FITS.format(2, 3)+(
        "get 1; i32.eqz; get 3; i32.eqz; i32.or; get 0; get 1; i32.add; get 2; i32.le_u; i32.or; "
        "get 2; get 3; i32.add; get 0; i32.le_u; i32.or; i32.eqz; br_if 0;")), "outside"),
    ("signed_overlap", guarded(BODY, FITS.format(0, 1)+FITS.format(2, 3)+APART.replace(
        "get 0; extend; get 1; extend; i64.add; get 2; extend; i64.le_u;", "get 0; get 1; i32.add; get 2; i32.le_s;")),
     "outside"),
    ("neighbours_refused", guarded(BODY, FITS.format(0, 1)+FITS.format(2, 3)+APART.replace("i64.le_u", "i64.lt_u")),
     "can stop on valid input"),
    ("empty_slice_refused", guarded(BODY, FITS.format(0, 1)+FITS.format(2, 3)+APART.replace(
        "get 3; i32.eqz; i32.or;", "", 1)), "can stop on valid input"),
    ("returns_for_an_overlap", guarded(BODY, CHECKS.replace("i32.eqz; br_if 0;", "i32.eqz; if; return; end;")),
     "can return for a slice outside memory or an overlap"),
    # A trap has to come before the first write, and a valid call may not trap at all.
    ("writes_before_the_checks", "get 3; i32.const 0; i32.gt_u; if; get 2; i32.const 0; i32.store8 0 0; end;"+guarded(BODY), OUTSIDE),
    ("traps_after_the_write", guarded(EMPTY+MOVE+"unreachable;"), "stop"),
    ("traps_on_one_byte", guarded(EMPTY+MOVE+"get 0; i32.load8_u 0 0; i32.const 7; i32.eq; br_if 0; return;"),
     "can stop on valid input"),
)


LINE = """pub fn f(in src:[u8],mut dst:[u8])->usize !{{state}}
  ensures (out<=src.len && (out==src.len || src[out]==10) && all(0,out,|i| src[i]!=10)
           && {tail})
= {{
  for i in 0..src.len
    invariant all(0,i,|j| src[j]!=10)
    invariant all(0,dst.len,|j| dst[j]==(if j<i then src[j] else old(dst[j]))) {{
    let c=src[i]
    if c==10 {{ {done}return i }}
    if i<dst.len {{ dst.set(i,c) }}
  }}
  src.len
}}
"""
REST = "all(0,dst.len,|i| dst[i]==(if i<out then src[i] else old(dst[i])))"
COPY = """fn copy(in src:[u8],mut dst:[u8])->Unit !{state} requires src.len<=dst.len
  ensures all(0,dst.len,|i| dst[i]==(if i<src.len then src[i] else old(dst[i])))
= {
  for i in 0..src.len
    invariant all(0,dst.len,|j| dst[j]==(if j<i then src[j] else old(dst[j]))) { dst.set(i,src[i]) }
}
"""
PROGRAMS = (
    ("copies_a_line", None, "", LINE.format(tail=REST, done="")),
    # Loop free, so it is quick to check. The result and the bytes are both fixed.
    ("sets_one_byte", None, "", """pub fn f(mut dst:[u8],i:usize,byte:u8)->Bool !{state}
  ensures out==(i<dst.len) && all(0,dst.len,|j| dst[j]==(if j==i then byte else old(dst[j])))
= {
  if i<dst.len {
    dst.set(i,byte)
    return true
  }
  false
}
"""),
    # A helper gets the caller's slice and nothing more.
    ("lends_to_a_helper", None, "", """fn clear(mut xs:[u8],i:usize)->Unit !{state}
  requires i<xs.len
  ensures all(0,xs.len,|j| xs[j]==(if j==i then 0 else old(xs[j])))
= xs.set(i,0)
pub fn f(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==(if j==0 then 0 else old(dst[j])))
= if dst.len>0 { clear(mut dst,0) }
"""),
    # The address of a range is a sum. An empty range can sit anywhere, even at address zero.
    ("lends_a_range", None, "", """fn zero(mut xs:[u8])->Unit !{state}
  ensures all(0,xs.len,|i| xs[i]==0)
= {
  for i in 0..xs.len
    invariant all(0,i,|j| xs[j]==0) { xs.set(i,0) }
}
pub fn f(mut dst:[u8],a b:usize)->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==(if a<=i && i<b && b<=dst.len then 0 else old(dst[i])))
= if a<=b && b<=dst.len { zero(mut dst[a..b]) }
"""),
    # A helper that can't keep the bytes may read them as in src:[u8].
    ("reads_through_a_helper", None, "", """fn first_or(in src:[u8],other:u8)->u8 !{}
  ensures out==(if src.len>0 then src[0] else other)
= if src.len>0 then src[0] else other
pub fn f(mut dst:[u8])->u8 !{state}
  ensures out==(if dst.len>0 then dst[0] else 7) && all(0,dst.len,|j| dst[j]==old(dst[j]))
= first_or(dst,7)
"""),
    # Lent bytes keep the address of their slice, even if it is empty. An empty literal is stored data.
    ("reads_one_slice_and_writes_another", None, "", COPY+"""pub fn f(mut a b:[u8])->Unit !{state} requires a.len==b.len
  ensures all(0,b.len,|i| b[i]==old(a[i])) && all(0,a.len,|i| a[i]==old(a[i]))
= copy(a,mut b)
"""),
    ("lends_and_then_writes", None, "", COPY+"""pub fn f(mut a b:[u8],at:usize)->u8 !{state} requires at<a.len && a.len==b.len
  ensures all(0,b.len,|i| b[i]==old(a[i]))
  ensures out==old(a[at]) && all(0,a.len,|i| a[i]==(if i==at then 1 else old(a[i])))
= {
  copy(a,mut b)
  let v=a[at..a.len]
  let x=v[0]
  a.set(at,1)
  let u=b[0..b.len]
  let y=u[at]
  let w=a[at..a.len]
  if w[0]==1 then y else x
}
"""),
    # The wrapper has to compare all three pairs.
    ("two_of_three_change", None, "", """pub fn f(in src:[u8],mut a b:[u8])->Unit !{state}
  ensures all(0,a.len,|j| a[j]==(if j==0 && src.len>0 then src[0] else old(a[j])))
  ensures all(0,b.len,|j| b[j]==(if j==0 && src.len>0 then src[0] else old(b[j])))
= {
  if src.len>0 {
    let c=src[0]
    if a.len>0 { a.set(0,c) }
    if b.len>0 { b.set(0,c) }
  }
}
"""),
    # A slice can be as long as memory. A model with a limit of 2^31-1 would prove this.
    ("no_hidden_length_limit", "postcondition", "violate the postcondition", """pub fn f(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==old(dst[i]))
  ensures dst.len<=2147483647
= {}
"""),
    # set reads the length of its own slice, and old(dst[out]) reads the entry byte at the result.
    ("last_byte", None, "", """pub fn f(mut dst:[u8])->usize !{state}
  requires dst.len>0
  ensures out==dst.len-1 && all(0,dst.len,|j| dst[j]==(if j==out then old(dst[out])%2 else old(dst[j])))
= {
  let last=dst[dst.len-1]
  dst.set(dst.len-1,last%2)
  dst.len-1
}
"""),
    ("old_at_the_index", None, "", """pub fn f(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==(if old(dst[j])==7 then 0 else old(dst[j])))
= {
  for i in 0..dst.len
    invariant all(0,i,|j| dst[j]==(if old(dst[j])==7 then 0 else old(dst[j])))
    invariant all(i,dst.len,|j| dst[j]==old(dst[j]))
    invariant i<dst.len ==> dst[i]==old(dst[i]) {
    if dst[i]==7 { dst.set(i,0) }
  }
}
"""),

    # The contract has to settle every byte.
    ("rest_left_open", "code_result", "settles the result and every byte of dst",
     LINE.format(tail="all(0,dst.len,|i| i<out ==> dst[i]==src[i])", done="")),
    ("only_the_result", "vacuous_postcondition", "does not constrain dst", LINE.format(tail="0==0", done="")),
    ("two_final_contents", "code_result", "settles every byte of dst", """pub fn f(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==0 || dst[i]==1)
= {
  for i in 0..dst.len
    invariant all(0,i,|j| dst[j]==0) { dst.set(i,0) }
}
"""),
    # And the body has to do what it says.
    ("adds_a_zero", "postcondition", "violate the postcondition",
     LINE.format(tail=REST, done="if i<dst.len { dst.set(i,0) }\n      ")),
    ("clobbers_before_reading", "postcondition", "", """pub fn f(mut a b:[u8])->Unit !{state}
  ensures all(0,a.len,|j| a[j]==(if j==0 && b.len>0 then old(b[0]) else old(a[j])))
  ensures all(0,b.len,|j| b[j]==(if j==0 && a.len>0 then old(a[0]) else old(b[j])))
= {
  if a.len>0 && b.len>0 {
    let x=b[0]
    a.set(0,x)
    let y=a[0]
    b.set(0,y)
  }
}
"""),
    ("may_leave_the_slice", "out_of_bounds", "", """pub fn f(mut dst:[u8],i:usize)->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==(if j==i then 0 else old(dst[j])))
= dst.set(i,0)
"""),

    # What a writable slice can't do.
    ("writes_to_in", "compile", "the bytes of dst are read-only", """pub fn f(in dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==0)
= dst.set(0,0)
"""),
    ("grows", "compile", "a writable slice has a fixed length", """pub fn f(mut dst:[u8])->Unit !{alloc,state}
  ensures all(0,dst.len,|j| dst[j]==old(dst[j]))
= dst.push(0)
"""),
    ("is_returned", "syntax", "", "pub fn f(mut dst:[u8])->[u8] !{state} = dst\n"),
    ("is_kept", "compile", "", """pub fn f(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==old(dst[j]))
= {
  let mut other=dst
  other.set(0,1)
}
"""),
    # The helper hands the bytes back, so they could be read after a write.
    ("becomes_bytes", "byte_loan", "could keep bytes that change after the call", """fn same(src:Bytes)->Bytes = src
pub fn f(mut dst:[u8])->usize !{state} ensures out==dst.len && all(0,dst.len,|j| dst[j]==old(dst[j])) = {
  let text=same(dst)
  text.len
}
"""),
    ("lent_twice", "loan_conflict", "", """fn g(mut a b:[u8])->Unit !{state} = {}
pub fn f(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==old(dst[j]))
= g(mut dst,mut dst)
"""),
    ("lent_and_read", "loan_conflict", "", """fn g(mut a:[u8],in b:[u8])->Unit !{state} = {}
pub fn f(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==old(dst[j]))
= g(mut dst,dst)
"""),
    ("hides_its_effect", "missing_effect", "effect", """pub fn f(mut dst:[u8],b:u8)->Unit !{}
  ensures all(0,dst.len,|j| dst[j]==(if j==0 then b else old(dst[j])))
= if dst.len>0 { dst.set(0,b) }
"""),

    # What an export can't take or say yet.
    ("wider_elements", "code_export", "byte slices", """pub fn f(mut dst:[u32])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==0)
= {
  for i in 0..dst.len
    invariant all(0,i,|j| dst[j]==0) { dst.set(i,0) }
}
"""),
    ("takes_a_vector", "code_export", "", """pub fn f(mut dst:Vec[u8])->Unit !{state}
  ensures dst.len==old(dst.len) && all(0,dst.len,|j| dst[j]==old(dst[j]))
= {}
"""),
    ("unit_without_a_buffer", "missing_contract", "", "pub fn f(in src:[u8])->Unit !{} = {}\n"),
)


class Writes(EngineChecks):
    """Both proof routes have to give the same verdict."""

    run_calls, calls, job = linked.Writes.run_calls, linked.Writes.calls, linked.Writes.job
    checked = {}

    def of(self, source, name):
        if source not in self.checked:
            self.checked[source] = self.source_specs(source, name)
        return self.checked[source]

    def test_equivalent_instructions_are_accepted(self):
        for name, code in RIGHT.items():
            with self.subTest(name=name):
                report = self.accepts(module(code), self.of(TAKE, "take"))
                self.assertEqual(report["parameter_types"], ["[u8]", "mut [u8]"])
                self.assertEqual((report["results"], report["result_type"]), ([], "Unit"))
                self.assertGreaterEqual(report["writes"], 1)

    def test_each_wrong_module_is_refused(self):
        for name, code, message in WRONG:
            with self.subTest(name=name):
                for error in self.denies(module(code), "code_mismatch", message, self.of(TAKE, "take")):
                    if name == "overlap_in_32_bits":
                        self.assertEqual(error["memory_pages"], 65536)

    def test_small_edits_pass_only_if_an_engine_sees_no_difference(self):
        # An engine compares the result and all of memory. The model of the call is a few lines of Python.
        rng, jobs, tried = random.Random(35), [], 0
        for text in islice(mutants(TWO+BODY[:-1], rng, 4), 200):
            raw = module(f"block; {text}; end; unreachable")
            tried += 1
            try:
                wasm_proof.validate(raw, self.of(TAKE, "take")[tried % 2])
            except verified.Failure as error:
                self.assertIn(error.fields["code"], ("code_format", "code_mismatch"))
            else:
                jobs.append(self.job(raw, "take", rng))
        self.assertGreater(len(jobs), 2)
        self.assertEqual(self.run_calls(jobs), [None]*len(jobs))

    def test_other_ways_to_change_memory_are_refused(self):
        for name, raw in (("grows", module(guarded(EMPTY+MOVE+"i32.const 1; memory.grow 0; drop; return;"))),
                          ("result", module(guarded(BODY), results=(32,))),
                          ("shared", module(guarded(BODY), memory=b"\x03\x01\x01")),
                          ("data", module(guarded(BODY)) + section(11, b"\x01\x00\x41\x00\x0b\x01x"))):
            with self.subTest(name=name):
                self.denies(raw, "code_format", "", self.of(TAKE, "take"))

    def test_a_readable_slice_cannot_be_written_by_code_from_another_source(self):
        # The same instructions, checked against a source that only reads both slices. A
        # function without a mut slice has no use for a store, so the checker knows none there.
        read = TAKE.replace("mut dst", "in dst").replace("!{state}", "!{}").replace("->Unit", "->Bool").split("  ensures")[0]
        specs = self.source_specs(read+"  ensures out==(src.len>0 && dst.len>0)\n= src.len>0 && dst.len>0\n", "take")
        self.denies(module(guarded(EMPTY.replace("return", "i32.const 0; return")+MOVE+"i32.const 1; return;"), results=(32,)),
                    "code_format", "unsupported opcode 0x3a", specs)

    def test_a_broken_promise_gives_up_the_bytes_of_the_slice_and_nothing_else(self):
        write, first = "get 0; get 2; i32.add; i32.const 0; i32.store8 0 0; return;", FITS.format(0, 1)

        def put(body):
            return linked.module(guarded(body, first), "put", (32,)*3)
        check = "get 2; get 1; i32.ge_u; br_if 0;"
        clear = "get 1; i32.const 0; i32.gt_u; if; get 0; i32.const 0; i32.store8 0 0; end;"
        # Trap, return without a word or spoil the slice first. All three are fine for such a caller.
        for body in (check+write, check.replace("br_if 0", "if; return; end")+write,
                     check.replace("br_if 0", f"if; {clear} unreachable; end")+write):
            self.assertIs(self.accepts(put(body), self.of(PUT, "put"))["precondition"], True)
        # Writing to another place is not.
        for error in self.denies(put(write), "code_mismatch", OUTSIDE, self.of(PUT, "put")):
            self.assertIs(error["breaks_precondition"], True)
        # A loop has to end for this caller too. The second one starts only at an index that no short run tries.
        spin = "loop; {} br 0; end;"
        late = f"get 2; i32.const 1000; i32.eq; if; {spin.format('get 3; i32.const 1; i32.add; set 3;')} end;"
        for loop, code, message in ((spin.format(""), "code_mismatch", "can repeat a loop forever"),
                                    (late, "code_loop", "cannot show that a loop in put stops")):
            self.denies(put(f"get 2; get 1; i32.ge_u; if; {loop} end; {check} {write}"), code, message, self.of(PUT, "put"))

    def test_what_one_path_knows_about_a_shift_stays_there_in_a_loop(self):
        # As in test_byte_sets, a word is shifted in 64 bits for a byte of 32 or more, and in 32 bits otherwise. Each
        # round stores one bit of it, so both paths meet again inside the loop.
        word, mask, top = 0x7fbfec3a, 0x40268840, 1 << 30
        code = f"""get 1; i32.eqz; if; return; end; i32.const 0; set 2; loop; i32.const 0; set 4;
            get 0; get 2; i32.add; i32.load8_u 0 0; tee 3; i32.const 63; i32.le_u; if;
            get 3; i32.const 32; i32.ge_u; if; i64.const {word}; get 3; extend; i64.shl; i64.const {mask}; i64.and; wrap; set 4;
            else; i32.const {word}; get 3; i32.shl; i32.const {mask}; i32.and; set 4; end;
            get 4; i32.const {top}; i32.and; i32.const 30; i32.shr_u; set 4; end;
            get 0; get 2; i32.add; get 4; i32.store8 0 0;
            get 2; i32.const 1; i32.add; tee 2; get 1; i32.lt_u; br_if 0; end; return;"""
        raw = linked.module(guarded(code, FITS.format(0, 1)), "mark", (32, 32), locals_=3)
        test = " && ".join(["c<32", *(f"c!={k}" for k in range(32) if not word << k & top)])
        for more in ("", " || c>=32 && c<64"):
            both = self.source_specs(f"""fn odd(c:u8)->u8 !{{}}
  ensures out==(if {test}{more} then 1 else 0)
= if {test}{more} then 1 else 0
pub fn mark(mut dst:[u8])->Unit !{{state}}
  ensures all(0,dst.len,|j| dst[j]==odd(old(dst[j])))
= {{
  for i in 0..dst.len
    invariant all(0,dst.len,|j| dst[j]==(if j<i then odd(old(dst[j])) else old(dst[j]))) {{
    let c=dst[i]
    dst.set(i,odd(c))
  }}
}}
""", "mark")
            if more:
                self.denies(raw, "code_mismatch", "violate its Slop postcondition", both)
            else:
                self.accepts(raw, both)

    def test_a_block_fill_has_to_fit_the_slice(self):
        def clear(length, value=0):
            return module(guarded(f"get 0; i32.const {value}; {length}; bulk 11 0; return;", FITS.format(0, 1)),
                          "clear", (32,)*2)
        specs = self.of(CLEAR, "clear")
        self.assertEqual(self.accepts(clear("get 1"), specs)["writes"], 1)
        self.denies(clear("get 1; i32.const 1; i32.add"), "code_mismatch", OUTSIDE, specs)
        self.denies(clear("get 1; i32.const 1; i32.shr_u"), "code_mismatch", "violate its Slop postcondition", specs)
        self.denies(clear("get 1", 1), "code_mismatch", "violate its Slop postcondition", specs)


class Programs(unittest.TestCase):
    """What a source may do with a mut slice, up to a library that slop wasm publishes."""

    setUp = builds.VerifiedBuild.setUp

    def verdict(self, text, local):
        self.source.write_text(text)
        try:
            wasm.build(self.source, self.output, root=None, compiler=builds.COMPILER, zig=binary.ZIG, library="f", no_z3=local)
        except verified.Failure as error:
            return error.fields["code"], error.fields["message"]
        return None, ""

    def test_each_program_gets_the_verdict_it_deserves(self):
        self.assertTrue(binary.ZIG, "set ZIG")
        for name, code, words, text in PROGRAMS:
            for local in (True, False):
                with self.subTest(name=name, local=local):
                    found, message = self.verdict(text, local)
                    self.assertEqual(found, code, message)
                    self.assertIn(words, message)


class Bundles(EngineChecks):
    run_calls, calls, job = linked.Writes.run_calls, linked.Writes.calls, linked.Writes.job

    def test_a_changed_byte_fails_or_changes_no_claim(self):
        raw = produce({"take.slop": TAKE}, module(guarded(BODY)), ("take",))
        code, _ = bundle.split(raw)
        original = verify.check(raw, builds.COMPILER)[2]
        self.assertEqual([(row["slices"], row["writable"], row["writes"]) for row in original["exports"]],
                         [(["src", "dst"], ["dst"], 1)])
        pages, rng, jobs = code.index(section(5, b"\x01\x00\x01"))+4, random.Random(36), []
        for at in range(len(code)):
            changed = bytearray(raw)
            changed[at] ^= 1
            with self.subTest(at=at):
                try:
                    report = verify.check(bytes(changed), builds.COMPILER)[2]
                except verified.Failure:
                    continue
                self.assertEqual(claims(report), claims(original))
                if at != pages:
                    jobs.append(self.job(bytes(changed), "take", rng))
        # Such as a signed read of a byte that a store cuts off again. An engine agrees.
        self.assertGreater(len(jobs), 2)
        self.assertEqual(self.run_calls(jobs), [None]*len(jobs))


if __name__ == "__main__":
    unittest.main()
