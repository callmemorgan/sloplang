"""Proof helpers must see the right contents, range and element type."""

import os
import subprocess
import sys
import unittest

from bootstrap.test_file_input import build_c
from lab import certificates, test_focus_proof as focus, test_induction as loops, verified
from lab.test_slice_contracts import unpack
from tools import certify


EXAMPLE = focus.EXAMPLES / "contracts/peek.slop"
PEEK = EXAMPLE.read_text()
AT = PEEK.split("fn head")[0]
HEAD = """fn head(in xs:[i16])->i16
 requires xs.len>0
 ensures out==xs[0]
= xs[0]
"""
INDEX = HEAD+"""fn same(in data:[i16],i:usize)->Unit
 requires i<data.len
 ensures head(data[i..data.len])==data[i]
= ()
pub fn f(in data:[i16],i:usize)->i16
 requires i<data.len
 ensures out==head(data[i..data.len])
= { prove same(data,i)
    data[i] }
"""
WIDTH = """fn width(s:Bytes)->usize ensures out==s.len = s.len
"""


class SliceCalls(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check
    verify = loops.InductionTests.verify
    native = loops.InductionTests.native

    def test_read_a_suffix_and_check_the_lemma_before_instantiation(self):
        code, report = self.verify(PEEK)
        self.native(PEEK)
        self.assertEqual(report["calls"], 4)
        self.assertEqual(next(f["guarantee"] for f in report["functions"] if f["name"]=="suffix"), "lemma")
        self.assertEqual(code, self.verify(PEEK.replace("  prove suffix(src,i)\n", ""))[0])
        bad = self.verify(PEEK.replace("i>=src.len", "i>src.len"), "precondition")
        self.assertEqual(bad["callee"], "suffix")
        self.assertEqual(bad["arguments"]["i"], bad["arguments"]["src"]["len"])
        self.verify(PEEK.replace("ensures head(src[i..src.len])", "ensures head(src[0..src.len])"),
                    "postcondition")
        self.verify(PEEK.replace("prove suffix(src,i)", "prove suffix(src,i+1)"), "precondition")
        self.verify(PEEK.replace("prove suffix(src,i)", "prove suffix(src[0..i-1],i)"), "contract_bounds")

    def test_compiled_peek_on_every_two_byte_input(self):
        code, _ = self.verify(PEEK)
        binary = self.root/"peek"
        build_c(binary, b"#define main slop_entry\n"+code+b"""
#undef main
int main(void) {
    uint8_t bytes[2];
    for (unsigned pair=0; pair<65536; ++pair) {
        bytes[0]=(uint8_t)(pair>>8);
        bytes[1]=(uint8_t)pair;
        for (size_t len=0; len<=2; ++len) {
            Bytes src={bytes,len};
            for (size_t i=0; i<=2; ++i)
                if (sl_0_peek(src,i)!=(i<len ? bytes[i] : 0)) return 1;
            if (sl_0_peek(src,SIZE_MAX)!=0) return 2;
        }
    }
    return 0;
}
""")
        subprocess.run([binary], check=True, timeout=30)

    def test_same_elements_and_offsets_on_both_targets(self):
        self.entry.write_text(INDEX)
        for target in ("native", "wasm32-wasi"):
            proof = self.root/(target+".proof")
            opts = dict(library="f", compiler=focus.SLOPC, target=target)
            made = certify.certify(self.entry, output=proof, **opts)
            replay = certify.certify(self.entry, recheck=proof, **opts)
            self.assertEqual(replay["functions"], made["functions"])
            self.assertEqual(replay["certificate"]["format"], certificates.SLICE_FORMAT)
            self.assertEqual(replay["certificate"]["solver_queries"], 0)
        bad = self.check(INDEX.replace("    data[i] }", "    data[0] }"), code="postcondition")
        data = unpack(bad["inputs"]["data"])
        self.assertNotEqual(data[0], data[bad["inputs"]["i"]])
        self.check(INDEX.replace("data:[i16]", "data:[u16]").replace("i:usize)->i16", "i:usize)->u16"),
                   code="contract_type")
        self.check(INDEX.replace("out==head(data[i..data.len])", 'out==head("a")'), code="contract_type")

    def test_nested_ranges_and_proof_only_access(self):
        src = AT+"""fn f(s:Bytes)->Bool
 ensures out==all(0,s.len,|i| all(i,s.len,|j| at(s[i..s.len],j-i)==s[j]))
= true
"""
        self.check(src)
        self.check(src.replace("j-i", "j"), code="postcondition")
        self.check(src.replace("j-i", "i-j"), code="contract_range")
        self.check(src.replace("s[i..s.len]", "s[i+2..s.len]"), code="contract_bounds")
        self.check(src.replace("at(s[i..s.len]", "at(true"), code="contract_type")
        self.check(src.replace("j-i", "true"), code="expected_integer")

    def test_all_preconditions_are_guarded_at_each_level(self):
        prefix = HEAD+"""fn second(in xs:[i16])->i16
 requires xs.len>=2
 ensures out==head(xs[1..xs.len])
= xs[1]
"""
        src = prefix+"""fn f(in xs:[i16])->i16
 ensures out==(if xs.len>2 then second(xs[1..xs.len]) else 0)
= if xs.len>2 then xs[2] else 0
"""
        self.check(src)
        bad = self.check(src.replace("xs.len>2 then second", "xs.len>=2 then second"), code="precondition")
        self.assertEqual((bad["callee"], bad["arguments"]["xs"]["len"]), ("second", 1))
        self.check(src.replace("requires xs.len>=2", "requires xs.len>=1"), code="precondition")
        self.check(src.replace("second(xs[1..xs.len])", "second(xs[0..xs.len])"), code="postcondition")

    def test_logical_strings_must_fit_in_the_runtime_input_domain(self):
        src = WIDTH+"""fn f(s:Bytes)->usize
 ensures width(concat(s,"."))==out+1
= s.len
fn main()->Unit = ()
"""
        for target in ("native", "wasm32-wasi"):
            issue = self.verify(src, "contract_range", target=target)
            self.assertEqual(issue["callee"], "width")
            self.assertEqual(issue["outcome"]["length"], issue["outcome"]["limit"]+1)
            self.assertEqual(issue["inputs"]["s"]["len"], issue["outcome"]["limit"])
            self.verify(src.replace("ensures width", "requires s.len<usize.max ensures width"), target=target)
            self.verify(src.replace("ensures width", "ensures s.len==usize.max || width"), target=target)

    def test_count_abstraction_cannot_escape_into_an_input_domain(self):
        src = """fn count(s:Bytes)->usize
 requires s.len==1
 ensures out==count_byte(s,97)
= if s[0]==97 then 1 else 0
fn possible(s:Bytes)->Bool requires s.len==1 ensures out==(count(s)>0) = s[0]==97
fn f(src:Bytes)->usize requires src.len==1 requires possible(src) ensures out==1 = 1
"""
        issue = self.check(src, code="unsupported_proof")
        self.assertEqual(issue["function"], "f")
        self.assertIn("count_byte in a precondition", issue["message"])
        self.check(src.replace("requires possible(src) ensures out==1", "ensures out==1 && (possible(src) || src[0]!=97)"))

    def test_stored_provider_uses_bytes_and_keeps_its_precondition(self):
        src = """type Reader = static fn(Bytes)->usize !{}
fn get(in src:[u8])->usize requires src.len>0 ensures out==src[0] = widen(src[0])
fn size(src:Bytes)->usize ensures out==src.len = src.len
fn apply(src:Bytes,read:Reader)->usize
 requires read==size || src.len>0
 ensures out==read(src)
= read(src)
fn main()->usize ensures out==0 = if apply("a",get)==97 && apply("",size)==0 then 0 else 1
"""
        self.native(src)
        bad = self.verify(src.replace("read==size || src.len>0", "true"), "precondition")
        self.assertEqual((bad["callee"], bad["arguments"]["src"]["len"]), ("get", 0))
        self.verify(src.replace("out==read(src)", 'out==read("a")'), "postcondition")

    def test_old_contents_are_distinct_from_updated_storage(self):
        src = HEAD+"""fn f(mut v:Vec[i16])->i16 !{state}
 requires v.len>0
 ensures v.len>0 && out==head(old(v)) && head(v)==42
= { let n=v[0]
    v.set(0,42)
    n }
fn main()->Unit = ()
"""
        self.verify(src)
        self.verify(src.replace("v.len>0 && ", ""), "precondition")
        self.verify(src.replace("head(old(v))", "head(v)"), "postcondition")
        self.verify(src.replace("v.set(0,42)", "v.set(0,41)"), "postcondition")
        self.verify(src.replace("head(v)==42", "head(v[1..v.len])==42"), "precondition")

    def test_logical_argument_can_be_a_choice_or_a_mutable_subrange(self):
        src = AT+"""fn f(s:Bytes,b:Bool)->usize
 ensures out==at((if b then s else "z"),0)
= if b then at(s,0) else 122
"""
        self.check(src)
        self.check(src.replace("else 122", "else 121"), code="postcondition")
        src = AT+"""fn f(mut s:Vec[u8])->Unit !{state}
 requires s.len>1
 ensures s.len==old(s.len) && at(s[1..s.len],0)==97
= s.set(1,97)
fn main()->Unit = ()
"""
        self.verify(src)
        self.verify(src.replace("s.set(1,97)", "s.set(0,97)"), "postcondition")

    def test_changed_definition_invalidates_cached_callers(self):
        cache = self.root/"cache"
        self.verify(PEEK, cache=cache)
        self.verify(PEEK, cache=cache)
        other = PEEK.replace("widen(s[i]) else 0", "widen(s[i]) else 1")
        self.verify(other, "postcondition", cache=cache)
        self.verify(PEEK, cache=cache)

    def test_saved_peek_proof_is_checked_without_a_solver(self):
        proof = EXAMPLE.with_name("peek-wasm.proof")
        result = subprocess.run([sys.executable, "-I", "-S", focus.ROOT/"tools/certify.py", EXAMPLE,
                                 "--target", "wasm32-wasi", "--recheck", proof],
                                env=dict(os.environ, SLOPC=str(focus.SLOPC)), capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr[:500])
        self.assertIn(b"0 solver queries", result.stdout)
        self.entry.write_text(PEEK.replace("i>=src.len", "i>src.len"))
        with self.assertRaises(verified.Failure) as exc:
            certify.certify(self.entry, recheck=proof, compiler=focus.SLOPC, target="wasm32-wasi")
        self.assertIn("certificate", exc.exception.fields["code"])
