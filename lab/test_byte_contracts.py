"""Prove byte-level specifications and execute them with real binary stdin."""

from hashlib import sha256
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from bootstrap.test_file_input import build_c
from lab import byte_logic, test_focus_proof as focus, verified


EXAMPLES = focus.EXAMPLES / "contracts"
SEARCH = (EXAMPLES / "newline.slop").read_text()
STRIP = (EXAMPLES / "header.slop").read_text()
ZIG = shutil.which(os.environ.get("ZIG", "zig"))
NODE = shutil.which("node")


def materialize(view):
    if "symbolic" in view or view["len"] > 128:
        raise ValueError("expected a small concrete witness")
    data = bytearray([view["default"]] * view["len"])
    for i, x in view["items"]:
        data[i] = x
    return bytes(data)


class ByteContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def cli(self, *args, data=b"", status=0):
        run = subprocess.run([focus.LAUNCHER, *args], input=data, cwd=self.root, capture_output=True,
                             env=dict(os.environ, PYTHON=sys.executable, SLOPC=str(focus.SLOPC)), timeout=120)
        self.assertEqual(run.returncode, status, (args, run.stderr[:600]))
        return run

    def build(self, source):
        self.entry.write_text(source)
        exe = self.root / "test"
        run = self.cli("build", self.entry, "--json", "-o", exe)
        report = json.loads(run.stdout)
        self.assertEqual(report["executable_sha256"], sha256(exe.read_bytes()).hexdigest())
        return exe, report

    def test_binary_stdin_and_real_exit_status(self):
        exe, report = self.build(SEARCH)
        self.assertEqual(report["input"], {"source": "stdin", "element": "u8", "requires_successful_read": True})
        self.assertEqual(report["solver"]["logic"], "AUFLIA")
        self.assertIn(b"stdin", self.cli("check", self.entry).stdout)
        for source in [b"", b"\x00", b"abc", b"\n", b"\n\n", b"a\n", b"\xff\0\n\x80",
                       bytes(range(256)), b"z"*65536+b"\n", b"\0"*65536]:
            run = subprocess.run([exe], input=source, capture_output=True, timeout=10)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (int(b"\n" not in source), b"", b""))
        self.assertFalse(self.cli("run", self.entry, data=b"", status=1).stdout)
        self.assertFalse(self.cli("run", self.entry, data=b"\xff\x00\n").stdout)

    def test_first_match_for_every_byte_pair_and_needle(self):
        self.entry.write_text(SEARCH)
        code, _ = verified.prove(verified.command_for(focus.SLOPC, focus.ROOT, self.entry))
        harness = b"#define main compiled_entry\n" + code + b"""
#undef main
int main(void) {
    uint8_t bytes[2];
    for (unsigned a = 0; a < 256; ++a) {
        for (unsigned b = 0; b < 256; ++b) {
            bytes[0] = a;
            bytes[1] = b;
            Bytes src = {bytes, 2};
            for (unsigned c = 0; c < 256; ++c) {
                if (sl_0_locate(src, c) != (a == c ? 0 : b == c ? 1 : 2)) return 1;
            }
        }
    }
    return 0;
}
"""
        exe = self.root / "oracle"
        build_c(exe, harness)
        subprocess.run([exe], check=True, timeout=30)

    def test_an_earlier_match_is_a_real_counterexample(self):
        source = """fn f(s:Bytes)->usize
 requires s.len==2 && s[0]==10 && s[1]==10
 ensures out<=s.len && (out==s.len || s[out]==10) && all(0,out,|i| s[i]!=10)
= 1"""
        issue = self.check(source, code="postcondition")
        self.assertEqual(materialize(issue["inputs"]["s"]), b"\n\n")
        self.assertEqual(issue["outcome"], {"out": 1})
        self.check(source.replace("= 1", "= 0"))
        wrong = self.check(SEARCH.replace("src[i]==needle", "src[i]!=needle"), "locate", "invariant_step")
        self.assertEqual(wrong["witness"], "induction")
        data = materialize(wrong["inputs"]["src"])
        idx = wrong["loop_heads"][-1]["values"]["i"]
        self.assertEqual(data.index(wrong["inputs"]["needle"]), idx)

    def test_byte_and_typed_slice_quantifiers(self):
        for ty in ("u8", "u16", "i32"):
            source = f"""fn f(in xs:[{ty}])->Bool
 ensures out==all(0,xs.len,|j| xs[j]==0)
= {{
 for i in 0..xs.len invariant all(0,i,|j| xs[j]==0) {{
  if xs[i]!=0 {{ return false }}
 }}
 true
}}"""
            with self.subTest(ty=ty):
                self.check(source)
                self.check(source.replace("xs[i]!=0", "xs[i]==0"), code="invariant_step")
                self.check(source.replace("xs[j]==0", "xs[j+1]==0", 1), code="contract_bounds")
        self.check("fn f(x:usize)->usize ensures all(0,x,|i| all(i,x,|j| i<=j && j<out)) && out==x = x")

    def test_quantifiers_are_total_and_cannot_capture_an_existing_name(self):
        def test(goal, code=None):
            return self.check(f"fn f(s:Bytes)->Bool ensures out==({goal}) = true", code=code)
        test("all(0,s.len,|i| s[i]<=255)")
        test("all(s.len+1,s.len,|j| s[j]==0)")
        test("all(s.len,0,|j| s[j]==0)", "empty_range")
        # A record field named len can be negative.
        self.check("type Range = {len:i32}\nfn f(r:Range)->Bool ensures out==all(r.len,0,|i| i<0) = true")
        test("all(0,s.len+1,|j| s[j]==0)", "contract_bounds")
        test("all(0,s.len,|j| s[j-1]==0)", "contract_bounds")
        test("all(0,s.len,|s| s>0)", "duplicate_binder")
        test("all(0,s.len,|out| out>0)", "unclear_name")
        test("all(0,s.len,|j| j)", "expected_bool")
        test("all(0,s.len,|i j| true)", "contract_type")
        test("all(0,s.len,|| true)", "contract_type")
        test("all(0,s.len,true)", "contract_type")
        test("all(false,s.len,|j| true)", "expected_integer")
        test("all(0,s.len,|i| all(0,s.len,|i| true))", "duplicate_binder")

    def test_totality_and_overflow_in_a_guarded_slice(self):
        source = """fn f(s:Bytes)->u8
 requires s.len>0 && s[0]<255
 ensures out==s[0]+1
= s[0]+1"""
        self.check(source)
        self.check(source.replace("s.len>0 && ", ""), code="contract_bounds")
        overflow = self.check(source.replace(" && s[0]<255", ""), code="out_of_range")
        self.assertEqual(materialize(overflow["inputs"]["s"])[0], 255)
        self.check("fn f(s:Bytes)->u8 ensures out==0 = s[s.len]", code="out_of_bounds")
        self.check("fn f(s:Bytes)->Bytes ensures out==s = s[1..s.len]", code="out_of_bounds")
        self.check("fn f(s:Bytes)->usize ensures out==s.len = s.len+1", code="out_of_range")
        self.check("fn f(s:Bytes)->Bool requires all(0,s.len,|i| s[i]>255) && s.len>0 "
                   "ensures out = true", code="empty_domain")

    def test_arbitrary_byte_contents_and_subrange_offsets(self):
        self.check("fn f(x:Bytes)->Bytes ensures out==x = x[0..x.len]")
        self.check("""fn f(x:Bytes,lo hi:usize)->Bytes
 requires lo<=hi && hi<=x.len
 ensures out.len==hi-lo && all(0,out.len,|i| out[i]==x[lo+i])
= x[lo..hi]""")
        self.check("""fn f(s:Bytes,p:Bytes,i:usize)->Bool
 ensures out==(i<=s.len && p.len<=s.len-i && p==s[i..i+p.len])
= starts_with(s,i,p)""")
        self.check("""fn f(s:Bytes,p:Bytes,i:usize)->Bool
 ensures out==starts_with(s,i,p)
= i<=s.len && p.len<=s.len-i && p==s[i..i+p.len]""")
        self.check("fn f(in self:[u8],i:usize)->Bool ensures out==(i<=self.len) = starts_with(i,\"\")")
        self.check("fn f(s:Bytes)->Bool ensures out==contains(s,255) = !contains(s,255)",
                   code="postcondition")

    def test_byte_results_returning_from_helpers(self):
        exe, _ = self.build(STRIP)
        for data in [b"hi", b"S:hi", b"S:S:hi", b"hi\0", b"hi\n", b"\xff", b""]:
            run = subprocess.run([exe], input=data, capture_output=True, timeout=10)
            self.assertEqual((run.returncode, run.stderr), (int(data not in (b"hi", b"S:hi")), b""))
        self.check(STRIP.replace("= if starts_with(s,0,\"S:\") then s[2", "= if starts_with(s,0,\"S:\") then s[1"),
                   "strip", "postcondition")
        self.check("type Option[T] = None | Some(T)\n"
                   "fn f(s:Bytes)->Option[Bytes] ensures out==Some(s) = Some(s)")
        self.check("type Line = Empty | Full(Bytes)\n"
                   "fn f(s:Bytes)->Line ensures out==Full(s) = Full(s)")
        self.check("type Line = Empty | Full(Bytes)\n"
                   "fn f(s:Bytes)->Line ensures out==Full(3) = Full(s)", code="contract_type")

    def test_machine_and_contract_literals_agree_byte_for_byte(self):
        for text in ('', 'a', '???', 'a"b', '\\', '\n\r\t', 'é🐈', '漢字', '?\\??', '"\\\t'):
            encoded = json.dumps(text, ensure_ascii=False)
            data = text.encode()
            self.assertEqual(byte_logic.decode_literal(encoded), data)
            source = f"""fn f(s:Bytes)->usize requires s.len>0 ensures out==s[0] = widen(s[0])
fn main()->usize ensures out==0 = {{
 let s={encoded}
 if s.len=={len(data)} && (s.len==0 || f(s)=={data[0] if data else 0}) then 0 else 1
}}"""
            exe, _ = self.build(source)
            subprocess.run([exe], check=True, timeout=10)
        for bad in ("", "abc", '"\\q"', '"abc\\"', '"a"b"'):
            with self.assertRaises(ValueError):
                byte_logic.decode_literal(bad)

    def test_cache_includes_the_literal_contents_not_just_its_type(self):
        cache = self.root / "cache"
        source = 'fn f()->Bytes ensures out=="ab" = "ab"'
        self.check(source)
        self.query("f", "--cache-dir", cache)
        self.entry.write_text(source.replace('= "ab"', '= "ba"'))
        self.assertEqual(self.query("f", "--cache-dir", cache, expect=1)["code"], "postcondition")
        self.entry.write_text(SEARCH)
        self.query("locate", "--cache-dir", cache)
        self.entry.write_text(SEARCH.replace("src[j]!=needle", "src[j]==needle", 1))
        self.assertEqual(self.query("locate", "--cache-dir", cache, expect=1)["code"], "postcondition")

    def test_failed_input_and_other_effects_are_distinct_from_a_read_only_program(self):
        for source in ('fn main(in s:[u8])->Unit = print_line(s)',
                       'fn main(in s:[u8])->Unit = print_num(s.len)'):
            self.entry.write_text(source)
            issue = json.loads(self.cli("check", self.entry, "--json", status=1).stderr)
            self.assertEqual(issue["code"], "missing_output_contract")
            self.assertEqual(issue["stream"], "stdout")
        self.entry.write_text(SEARCH.replace("!{io,alloc}", "!{}"))
        self.assertEqual(json.loads(self.cli("check", self.entry, "--json", status=1).stderr)["code"],
                         "missing_effect")

    @staticmethod
    def search_functions():
        # Compare the returned index with a declarative first-hit rule.
        cases = [
            ("find_byte", ",c", "s[{i}]==c"),
            ("find_bytes", ',"ab"', 'starts_with(s,{i},"ab")'),
            ("find_any", ',"ax"', 'contains("ax",s[{i}])'),
            ("skip_any", ',"ax"', '!contains("ax",s[{i}])'),
            ("skip_range", ",48,57", "s[{i}]<48 || s[{i}]>57"),
            ("find_control", ",92,34", 's[{i}]<32 || s[{i}]==92 || s[{i}]==34'),
            ("find_non_ascii", "", "s[{i}]>=128"),
        ]
        functions = []
        for label, extra, hit in cases:
            source = f"""fn test_{label}(s:Bytes,p:usize,c:u8)->usize
 requires p<=s.len
 ensures (p<=out && out<=s.len && (out==s.len || ({hit.format(i="out")}))
          && all(p,out,|j| !({hit.format(i="j")})))
= {label}(s,p{extra})
"""
            functions.append(source)
        functions.append("""fn test_rfind_byte(s:Bytes,p:usize,c:u8)->usize
 requires p<=s.len
 ensures ((out==s.len || (out<p && s[out]==c))
       && all(0,p,|j| (out==s.len || j>out) ==> s[j]!=c))
= rfind_byte(s,p,c)
""")
        return functions

    def test_forward_and_reverse_search_models(self):
        functions = self.search_functions()
        program = "".join(functions) + "\nfn main()->Unit = ()"
        self.entry.write_text(program)
        code, report = verified.prove(verified.command_for(focus.SLOPC, focus.ROOT, self.entry))
        self.assertEqual(set(report["runtime_functions"]), byte_logic.SEARCHES)
        harness = b"#define main compiled_entry\n" + code + br"""
#undef main
int main(void) {
    uint8_t bytes[2];
    for (unsigned a = 0; a < 256; ++a) {
        for (unsigned b = 0; b < 256; ++b) {
            bytes[0] = a;
            bytes[1] = b;
            Bytes s = {bytes, 2};
            for (unsigned p = 0; p <= 2; ++p) {
                unsigned byte = 2, sub = 2, any = 2, skip = 2, range = 2, ctl = 2, upper = 2, rev = 2;
                for (unsigned j = 0; j < p; ++j) if (bytes[j] == a) rev = j;
                for (unsigned j = p; j < 2; ++j) {
                    unsigned x = bytes[j];
                    if (byte == 2 && x == a) byte = j;
                    if (sub == 2 && j == 0 && x == 'a' && b == 'b') sub = j;
                    if (any == 2 && (x == 'a' || x == 'x')) any = j;
                    if (skip == 2 && x != 'a' && x != 'x') skip = j;
                    if (range == 2 && (x < 48 || x > 57)) range = j;
                    if (ctl == 2 && (x < 32 || x == 92 || x == 34)) ctl = j;
                    if (upper == 2 && x >= 128) upper = j;
                }
                if (sl_0_test_find_byte(s,p,a) != byte || sl_0_test_rfind_byte(s,p,a) != rev ||
                    sl_0_test_find_bytes(s,p,a) != sub || sl_0_test_find_any(s,p,a) != any ||
                    sl_0_test_skip_any(s,p,a) != skip || sl_0_test_skip_range(s,p,a) != range ||
                    sl_0_test_find_control(s,p,a) != ctl || sl_0_test_find_non_ascii(s,p,a) != upper) return 1;
            }
        }
    }
    return 0;
}
"""
        exe = self.root / "search-oracle"
        build_c(exe, harness)
        subprocess.run([exe], timeout=20, check=True)
        for source in functions:
            name = source.split("(")[0].split()[1]
            with self.subTest(function=name):
                failure = "contract_bounds" if name == "test_rfind_byte" else "out_of_bounds"
                self.check(source.replace("requires p<=s.len", "requires p<=10"), name, failure)
        self.check("fn f(s:Bytes,p:usize)->usize ensures out<=s.len = rfind_byte(s,p,10)",
                   code="out_of_bounds")
        self.check('fn f(s:Bytes)->usize ensures out==0 = find_bytes(s,0,"")')
        self.check('fn f(s:Bytes)->usize ensures out==0 = skip_range(s,0,55,48)')
        self.check('fn f(s:Bytes)->usize ensures out==s.len = find_any(s,0,"")')
        self.check('fn f(s:Bytes)->usize ensures out==0 = skip_any(s,0,"")')

    def test_ascii_and_byte_conversion(self):
        self.check("""fn f(s:Bytes)->Bool
 ensures out==all(0,s.len,|i| s[i]<128) = is_ascii(s)""")
        self.check("""fn f(x:Bytes)->Bool
 ensures out==(x=="Ab" || x=="AB" || x=="aB" || x=="ab") = ascii_eq(x,"ab")""")
        self.check('fn f()->Bool ensures !out = ascii_eq("É","é")')
        # Header names and types are often longer than a machine word or two.
        for word, limit in (("content-security-policy-report-only", 35), ("application/x-www-form-urlencoded"*4, 128)):
            word = word[:limit]
            for test in (f's=="{word}"', f'starts_with(s,0,"{word}")', *([f'ascii_eq(s,"{word}")'] if limit < 128 else [])):
                with self.subTest(test=test):
                    self.check(f'fn f(s:Bytes)->Bool ensures out==({test}) = {test}')
                    self.check(f'fn f(s:Bytes)->Bool ensures out==({test}) = !({test})', code="postcondition")
        self.check('fn f(n:usize)->u8 requires n<=255 ensures out==n = narrow(n)')
        self.check('fn f(n:usize)->u8 ensures out==n = narrow(n)', code="out_of_range")
        self.check('fn f(c:u8)->usize ensures out==c = widen(c)')

    def test_input_and_literal_witnesses_stay_concrete(self):
        wrong = self.check('fn f(s:Bytes)->Bool requires s=="a" ensures !out = contains(s,97)',
                           code="postcondition")
        self.assertIs(wrong["outcome"]["out"], True)
        self.assertEqual(materialize(wrong["inputs"]["s"]), b"a")
        wrong = self.check('fn f(s:Bytes)->usize ensures out==1 = if s=="" then 0 else 1',
                           code="postcondition")
        self.assertEqual(materialize(wrong["inputs"]["s"]), b"")
        self.assertEqual(wrong["outcome"], {"out": 0})
        self.check('fn f(s:Bytes)->Bool ensures out = contains(s, "x")', code="argument_type")
        self.check('fn f(s:Bytes)->Bool ensures contains("x","y") = true', code="expected_integer")

    def test_a_long_text_in_a_failing_case_lists_its_exceptions(self):
        i, data = z3.Int("i"), z3.Array("data", z3.IntSort(), z3.IntSort())
        few = z3.Lambda([i], z3.If(z3.And(i != 150, i == 12), 1, z3.If(z3.Or(i == 150, 151 == i, i == 9999), 2, 7)))
        every = z3.Lambda([i], z3.Sum([z3.If(i == k, k, 0) for k in range(500)]))
        for array, items in ((few, {12: 1, 150: 2, 151: 2}), (z3.Store(z3.Store(few, 12, 9), 700, 5), {12: 9, 150: 2, 151: 2, 700: 5}),
                             (z3.Store(few, 12, 7), {150: 2, 151: 2}), (z3.Store(z3.K(z3.IntSort(), 7), 300, 3), {300: 3}),
                             (every, {k: k for k in range(500)}), (z3.Lambda([i], z3.If(i < 300, 1, 7)), None),
                             (z3.Lambda([i], i), None), (z3.Lambda([i], z3.If(i == z3.Int("n"), 1, 7)), None)):
            class Model:
                def eval(self, term, model_completion=False, array=array):
                    return z3.simplify(z3.substitute(term, (data, array)))
            for start, size in ((0, 800), (100, 129), (150, 600)):
                with self.subTest(array=array, start=start, size=size):
                    view = byte_logic.describe(Model(), data, start, size)
                    if items is None:
                        self.assertEqual(view, {"len": size, "symbolic": True})
                        continue
                    cells = [view["default"]]*size
                    for k, value in view["items"]:
                        cells[k] = value
                    other = 0 if array is every else 7
                    self.assertEqual(cells, [items.get(start+k, other) for k in range(size)])
                    self.assertLess(len(view["items"]), 5 if array is not every else 501)

    def test_quantified_unknown_is_never_a_success(self):
        self.entry.write_text(SEARCH)
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            with self.assertRaises(verified.Failure) as failed:
                verified.prove(verified.command_for(focus.SLOPC, focus.ROOT, self.entry))
        self.assertEqual(failed.exception.fields["code"], "unknown")

    @unittest.skipUnless(ZIG and NODE, "Zig and Node required for WASI execution")
    def test_webassembly_reads_the_same_untrusted_bytes(self):
        self.entry.write_text(SEARCH)
        wasm = self.root / "search.wasm"
        report = json.loads(self.cli("wasm", self.entry, "--json", "--zig", ZIG, "-o", wasm).stdout)
        self.assertEqual((report["input"]["source"], report["usize_bits"]), ("stdin", 32))
        for data in [b"", b"\0", b"\0\n", b"\xff\n", bytes(range(256))]:
            result = subprocess.run([NODE, "--no-warnings", "-e", """
const wasi = new (require("node:wasi").WASI)({version:"preview1"})
const m = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
process.exitCode = wasi.start(new WebAssembly.Instance(m, {wasi_snapshot_preview1:wasi.wasiImport}))
""", wasm], input=data, capture_output=True, timeout=20)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (int(b"\n" not in data), b"", b""))


if __name__ == "__main__":
    unittest.main()
