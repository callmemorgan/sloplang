"""The libraries that write into their caller's buffers, from the source to a real engine.

byte_search.slop holds first_line. buffers.slop holds the other functions. A
reader never sees more than the finished file, so most of these tests start there.
"""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from lab import bundle, certificates, test_byte_contracts as binary, test_linked_memory as linked
from lab import native_proof, test_verified as builds, verified
from lab.test_bundle import BundleCase
from tools import verify, wasm


SEARCH, BUFFERS = (builds.EXAMPLES / name for name in ("byte_search.slop", "buffers.slop"))
NAMES = ("copy", "fill", "to_upper", "reverse", "replace_byte", "exchange")
SCRIPT = Path(__file__).with_name("buffers.js")
LINE = SEARCH.read_text()
LINE = LINE[LINE.index("// Copy the bytes before the first CR"):]
# What a reader might ask of these libraries. Each row has a name, the expected
# code (None for a pass), words from the message and the reader's file.
HEAD = "pub fn first_line(in text:[u8],mut line:[u8])->usize"
STOPS = "out<=text.len && (out==text.len || text[out]==13 || text[out]==10) && all(0,out,|i| text[i]!=13 && text[i]!=10)"
WANTED = (
    # The same promise in other words. Names, spelling of the slice and effects can differ.
    ("own_words", None, "", f"""{HEAD} !{{state}}
  ensures ({STOPS}
           && all(0,line.len,|i| i<out ==> line[i]==text[i])
           && all(0,line.len,|i| i>=out ==> line[i]==old(line[i])))
= 0
"""),
    ("bytes_spelling", None, "", """pub fn first_line(text:Bytes,mut line:[u8])->usize
  ensures out<=text.len && all(0,line.len,|i| line[i]==(if i<out then text[i] else old(line[i])))
= 0
"""),
    # A reader who always has room can say so and then read the line back without a case for the rest.
    ("enough_room", None, "", f"""{HEAD}
  requires text.len<=line.len
  ensures out<=text.len && text.len<=line.len && all(0,out,|i| line[i]==text[i])
= 0
"""),
    # Only the bytes after the line matter to this reader.
    ("rest_is_kept", None, "", f"""{HEAD}
  ensures out<=text.len && all(0,line.len,|i| i>=out ==> line[i]==old(line[i]))
= 0
"""),
    ("nothing_to_change", None, "", """pub fn to_upper(mut t:[u8])->Unit
  requires all(0,t.len,|i| t[i]<97)
  ensures all(0,t.len,|i| t[i]==old(t[i]))
= {}
"""),
    ("whole_library", None, "", """pub fn copy(in from:[u8],mut to:[u8])->Unit
  requires from.len==to.len
  ensures from.len==to.len && all(0,to.len,|i| to[i]==from[i])
= {}
pub fn fill(mut xs:[u8],b:u8)->Unit ensures all(0,xs.len,|i| xs[i]==b) = {}
pub fn reverse(mut xs:[u8])->Unit
  ensures all(0,xs.len,|i| old(xs[i])==xs[xs.len-1-i])
= {}
pub fn exchange(mut a b:[u8])->Unit
  requires a.len==b.len
  ensures a.len==b.len && all(0,a.len,|i| a[i]==old(b[i]) && b[i]==old(a[i]))
= {}
"""),
    # The library writes to a slice that this reader calls read-only.
    ("reader_says_in", "changed_signature", "parameter 1 of fill is mut [u8] here and in [u8] in your contract. "
     "The library can change those bytes", """pub fn fill(in xs:[u8],b:u8)->usize ensures out==xs.len = 0
"""),
    ("reader_says_bytes", "changed_signature", "parameter 1 of to_upper is mut [u8] here and Bytes in your contract",
     """pub fn to_upper(text:Bytes)->usize ensures out==text.len = 0
"""),
    # Lending more than the library asks for is refused too. The trap for an overlap depends on it.
    ("reader_says_mut", "changed_signature", "parameter 1 of first_line is in [u8] here and mut [u8] in your contract. "
     "The library never changes those bytes", f"""{HEAD.replace("in text", "mut text")}
  ensures out<=text.len && all(0,text.len,|i| text[i]==old(text[i])) && all(0,line.len,|i| i>=out ==> line[i]==old(line[i]))
= 0
"""),
    ("other_order", "changed_signature", "parameter 1 of copy", """pub fn copy(mut to:[u8],in from:[u8])->Unit
  requires from.len==to.len
  ensures from.len==to.len && all(0,to.len,|i| to[i]==from[i])
= {}
"""),
    ("other_result", "changed_signature", "the result type of fill is Unit here and usize in your contract",
     """pub fn fill(mut xs:[u8],b:u8)->usize ensures out==xs.len && all(0,xs.len,|i| xs[i]==b) = 0
"""),
    # A wrong idea about the bytes after the line, the line itself or its end.
    ("rest_is_zero", "weaker_postcondition", "first_line allows a result that your contract rules out", f"""{HEAD}
  ensures out<=text.len && all(0,line.len,|i| line[i]==(if i<out then text[i] else 0))
= 0
"""),
    ("keeps_the_newline", "weaker_postcondition", "allows a result that your contract rules out", f"""{HEAD}
  ensures out<=text.len && (out==text.len || (out>0 && text[out-1]==10)) && all(0,line.len,|i| i<out ==> line[i]==text[i])
= 0
"""),
    ("reports_a_short_buffer", "weaker_postcondition", "allows a result that your contract rules out", f"""{HEAD}
  ensures out<=text.len && out<=line.len && all(0,out,|i| line[i]==text[i])
= 0
"""),
    # Without old, dst means the final bytes, so this asks for two equal buffers.
    ("forgot_old", "weaker_postcondition", "allows a result that your contract rules out", """pub fn exchange(mut a b:[u8])->Unit
  requires a.len==b.len
  ensures a.len==b.len && all(0,a.len,|i| a[i]==b[i])
= {}
"""),
    ("only_the_first_half", "weaker_postcondition", "allows a result that your contract rules out",
     """pub fn reverse(mut xs:[u8])->Unit
  ensures all(0,xs.len,|i| xs[i]==(if i<xs.len/2 then old(xs[xs.len-1-i]) else old(xs[i])))
= {}
"""),
    ("copy_without_a_promise", "stronger_precondition", "copy refuses an input that your contract allows",
     """pub fn copy(in from:[u8],mut to:[u8])->Unit
  ensures all(0,to.len,|i| to[i]==(if i<from.len then from[i] else old(to[i])))
= {}
"""),
    # Each output has to matter, or the library could leave anything there.
    ("silent_about_the_line", "vacuous_postcondition", "says nothing about what line holds after the call", f"""{HEAD}
  ensures {STOPS}
= 0
"""),
    ("silent_about_the_result", "vacuous_postcondition", "says nothing about its result", f"""{HEAD}
  ensures all(0,line.len,|i| line[i]==old(line[i]) || (i<text.len && line[i]==text[i]))
= 0
"""),
    ("silent_about_one_of_two", "vacuous_postcondition", "says nothing about what b holds after the call",
     """pub fn exchange(mut a b:[u8])->Unit
  requires a.len==b.len
  ensures a.len==b.len && all(0,a.len,|i| a[i]==old(b[i]))
= {}
"""),
    ("no_clause", "vacuous_postcondition", "allows every result", """pub fn fill(mut xs:[u8],b:u8)->Unit = {}
"""),
    ("any_byte", "vacuous_postcondition", "allows every result",
     """pub fn fill(mut xs:[u8],b:u8)->Unit ensures all(0,xs.len,|i| xs[i]<=255) = {}
"""),
    # A slice never changes its length, so this asks for nothing. (A vector could shrink.)
    ("only_the_length", "vacuous_postcondition", "allows every result",
     """pub fn fill(mut xs:[u8],b:u8)->Unit ensures xs.len==old(xs.len) = {}
"""),
    # An empty slice holds nothing, so there is nothing to ask of it either.
    ("only_empty_slices", "vacuous_postcondition", "says nothing about what a holds after the call",
     """pub fn exchange(mut a b:[u8])->Unit
  requires a.len==0 && b.len==0
  ensures all(0,a.len,|i| a[i]==old(a[i])) && all(0,b.len,|i| b[i]==old(b[i]))
= {}
"""),
    ("no_state", "missing_effect", "missing effect", """pub fn fill(mut xs:[u8],b:u8)->Unit !{} ensures all(0,xs.len,|i| xs[i]==b) = {}
"""),
    ("undefined", "contract_bounds", "contract is undefined", f"""{HEAD}
  ensures out<=text.len && all(0,out,|i| line[i]==text[i])
= 0
"""),
)

# Three tests on each byte, and a contract that adds up three answers. The loop
# facts need more steps than the source proof does.
SUM = """(old(dst[k])+(if k>0 && k-1<row.len && row[k-1]!=0 then 1 else 0)+
    (if k<row.len && row[k]!=0 then 1 else 0)+(if k+1<dst.len && k+1<row.len && row[k+1]!=0 then 1 else 0))%256"""
NEIGHBOURS = f"""pub fn add_row(in row:[u8],mut dst:[u8])->Unit !{{state}}
  ensures all(0,dst.len,|k| dst[k]=={SUM})
= {{
  let w=dst.len
  for j in 0..w
    invariant all(0,dst.len,|k| dst[k]==(if k<j then {SUM} else old(dst[k]))) {{
    let mut n:usize=0
    if j>0 && j-1<row.len && row[j-1]!=0 {{ n=n+1 }}
    if j<row.len && row[j]!=0 {{ n=n+1 }}
    if j+1<w && j+1<row.len && row[j+1]!=0 {{ n=n+1 }}
    let b=dst[j]
    dst.set(j,b+%u8(n))
  }}
}}
"""
COUNT = """const assert=require("node:assert/strict"),fs=require("node:fs")
const lib=new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1]))).exports
const mem=new Uint8Array(lib.memory.buffer)
let seed=7; const random=n=>(seed=(Math.imul(seed,1103515245)+12345)>>>0)%65521%n
for (let round=0;round<2000;round++) {
  for (let i=1024;i<1100;i++) mem[i]=random(3) ? random(256) : 0
  const before=mem.slice(), m=random(20), w=random(20), row=1030, dst=1060
  const live=j=>+(j>=0 && j<m && before[row+j]!==0)
  lib.add_row(row,m,dst,w)
  const wanted=before.slice()
  for (let j=0;j<w;j++) wanted[dst+j]=before[dst+j]+live(j-1)+live(j)+(j+1<w ? live(j+1) : 0)
  assert.deepEqual(Buffer.compare(Buffer.from(mem),Buffer.from(wanted)),0)
}
"""


# The rules as anyone would write them, with a row and a column for each cell.
LIFE = """const assert=require("node:assert/strict"),fs=require("node:fs")
const lib=new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1]))).exports
const mem=new Uint8Array(lib.memory.buffer)
let seed=9; const random=n=>(seed=(Math.imul(seed,1103515245)+12345)>>>0)%65521%n
for (let round=0;round<2000;round++) {
  const w=1+random(9), h=1+random(9), size=w*h, cur=1030+random(4), next=cur+size+random(4)
  for (let i=1024;i<1300;i++) mem[i]=random(3) ? 0 : 1+random(255)
  const wanted=mem.slice()
  for (let y=0;y<h;y++) for (let x=0;x<w;x++) {
    let n=0
    for (const dy of [-1,0,1]) for (const dx of [-1,0,1])
      if (dx || dy) n+=+(mem[cur+(y+dy+h)%h*w+(x+dx+w)%w]!==0)
    wanted[next+y*w+x]=+(n===3 || n===2 && mem[cur+y*w+x]!==0)
  }
  assert.equal(lib.life_step(cur,size,next,size,w,h),size)
  assert.equal(Buffer.compare(Buffer.from(mem),Buffer.from(wanted)),0)
}
"""


def engine(file, *seeds):
    """Thousands of calls, compared with JavaScript in all of memory."""
    return [subprocess.run([binary.NODE, SCRIPT, file, str(seed)], capture_output=True, text=True, timeout=120) for seed in seeds]


class Libraries(BundleCase):
    def agrees(self, file, *seeds):
        for run in engine(file, *seeds):
            self.assertEqual((run.returncode, run.stderr), (0, ""))
            self.assertRegex(run.stdout, r"^\d{4} calls agree, \d{3,} of them stopped")

    def test_the_first_line_ends_up_in_the_callers_buffer(self):
        made = self.certified(SEARCH, "locate", "first_line")
        row = made["executable_proof"]["functions"][1]
        # The test for overlapping slices has to stay one branch. With four, the
        # rest of the function is proved up to four times.
        self.assertLess(row["obligations"], 60)
        text = self.verify(self.output).stdout.decode()
        for part in ("  WebAssembly (i32, i32, i32, i32) -> i32\n  Pass src as its address and its length in bytes.\n"
                     "  Pass dst as its address and its length in bytes. The call can change those bytes.\n",
                     "  The contract settles the result and every byte of dst.\n",
                     "In an ensures clause a mut slice means its bytes after the call, and old(x) means x before the call.",
                     "leaves in its mut slices what its contract says, for every input. It traps if a slice reaches past the end of "
                     "memory or a mut slice overlaps another slice, and for no other reason.",
                     "It writes only inside its mut slices, and every other byte of memory stays the same.",
                     "A trap over a bad slice comes before any read or write.", "If you or your engine stops a call early, a mut slice can be half written."):
            self.assertIn(part, text)
        self.assertNotIn("Nothing in the module writes", text)
        report = self.report()
        self.assertEqual(report["version"], 2)
        self.assertEqual([(r["name"], r["slices"], r["writable"], r["writes"] > 0) for r in report["exports"]],
                         [("locate", ["src"], [], False), ("first_line", ["src", "dst"], ["dst"], True)])
        self.assertEqual(report["exports"][1]["parameter_types"], ["[u8]", "mut [u8]"])
        self.agrees(self.output, 1, 2)
        # Store each byte one place further on. The sources and their proof stay honest.
        code, document = bundle.split(self.output.read_bytes())
        store = b"\x3a\x00\x00"
        self.assertEqual(code.count(store), 1)
        fields = self.refused(bundle.attach(code.replace(store, b"\x3a\x00\x01"), document), "code_mismatch")
        self.assertIn("write outside its writable arguments", fields["message"])
        wanted = self.work / "wanted.slop"
        for name, status in (("own_words", 0), ("rest_is_zero", 1)):
            wanted.write_text(next(row[3] for row in WANTED if row[0] == name))
            failed = self.verify(self.output, "--expect", wanted, status=status).stderr.decode()
        self.assertRegex(failed, r"\n  first_line\(text=\[.*\], line=\[.+\]\)\n|\nfirst_line\(text=\[.*\], line=\[.+\]\)\n")
        self.assertRegex(failed, r"→ line=\[.+\], out=\d")

    def test_every_buffer_function_on_both_routes(self):
        self.certified(BUFFERS, *NAMES)
        text = self.verify(self.output).stdout.decode()
        for part in ("  WebAssembly (i32, i32, i32) -> ()\n", "  The contract settles every byte of left and right.\n",
                     # copy returns nothing, so no result can be wrong.
                     "A call that breaks a requires clause of copy can trap or leave any bytes in its mut slices. It still finishes",
                     "\nfn upper(c:u8)->u8 !{}\n"):
            self.assertIn(part, text)
        rows = self.report()["exports"]
        self.assertEqual([row["writable"] for row in rows],
                         [["dst"], ["dst"], ["text"], ["dst"], ["dst"], ["left", "right"]])
        self.assertEqual([row["result_type"] for row in rows], ["Unit"]*6)
        self.agrees(self.output, 3, 4)
        # Z3 agrees about the same instructions.
        plain = self.work / "plain.wasm"
        more = [flag for name in NAMES[1:] for flag in ("--export", name)]
        words = self.slop("wasm", BUFFERS, "--library", NAMES[0], *more, "-o", plain).stdout.decode()
        self.assertEqual(plain.read_bytes(), bundle.split(self.output.read_bytes())[0])
        for part in ("Writes stay inside the mut slices passed to copy, fill,", "A mut slice that overlaps another slice stops the call",
                     "of copy can stop or leave wrong bytes in its mut slices.", " · slice contents and bounds\n"):
            self.assertIn(part, words)

    def test_counts_of_neighbours_carry_their_proof(self):
        source = self.work / "life.slop"
        source.write_text(NEIGHBOURS)
        self.certified(source, "add_row")
        row, = self.report()["exports"]
        self.assertEqual((row["slices"], row["writable"]), (["row", "dst"], ["dst"]))
        subprocess.run([binary.NODE, "-e", COUNT, self.output], check=True, timeout=60)
        # Count one neighbour twice, in the finished file.
        code, document = bundle.split(self.output.read_bytes())
        load = b"\x2d\x00\x00"
        self.assertGreater(code.count(load), 0)
        self.refused(bundle.attach(code.replace(load, b"\x2d\x00\x01", 1), document), "code_mismatch")

    def test_a_step_of_life_on_a_grid_that_wraps_around(self):
        self.certified(builds.EXAMPLES / "life_step.slop", "life_step")
        row, = self.report()["exports"]
        self.assertEqual((row["slices"], row["writable"], row["result_check"]), (["cur", "next"], ["next"], "unique_contract"))
        subprocess.run([binary.NODE, "-e", LIFE, self.output], check=True, timeout=60)
        # Store each cell one place further on, in the finished file.
        code, document = bundle.split(self.output.read_bytes())
        store = b"\x3a\x00\x00"
        self.assertEqual(code.count(store), 1)
        self.refused(bundle.attach(code.replace(store, b"\x3a\x00\x01"), document), "code_mismatch")

    def test_a_wrong_step_of_life_is_refused_in_the_source(self):
        text = (builds.EXAMPLES / "life_step.slop").read_text()
        source = self.work / "life.slop"
        for old, new in (("row(cur,down,w)))\n  }", "row(cur,up,w)))\n  }"), ("let up=if i<w then i+(n-w)", "let up=if i<w then i+(n-1)"),
                         ("w*h==cur.len && ", "")):
            self.assertEqual(text.count(old), 1, old)
            source.write_text(text.replace(old, new))
            run = self.slop("wasm", source, "--library", "life_step", "--no-z3", "-o", self.output, status=1)
            self.assertFalse(self.output.exists())
            self.assertIn(b"life", run.stderr)

    def test_a_broken_promise_can_spoil_a_result_too(self):
        source = self.work / "put.slop"
        source.write_text("pub fn put(mut dst:[u8],i:usize,x:u8)->u8 !{state}\n  requires i<dst.len\n"
                          "  ensures out==old(dst[i]) && all(0,dst.len,|j| dst[j]==(if j==i then x else old(dst[j])))\n"
                          "= {\n  let b=dst[i]\n  dst.set(i,x)\n  b\n}\n")
        self.certified(source, "put")
        self.assertIn("A call that breaks a requires clause of put can trap, return a wrong result or leave any bytes in its mut "
                      "slices. It still finishes", self.verify(self.output).stdout.decode())
        words = self.slop("wasm", source, "--library", "put", "--no-z3", "-o", self.output).stdout.decode()
        self.assertIn("of put can stop, return a wrong result or leave wrong bytes in its mut slices.", words)

    def test_the_report_says_which_bytes_a_contract_means_even_without_old(self):
        self.certified(BUFFERS, "fill")
        text = self.verify(self.output).stdout.decode()
        self.assertNotIn("old(", text.split("How to read the contracts")[0])
        self.assertIn("  In an ensures clause a mut slice means its bytes after the call, and old(x) means x before", text)

    def test_a_library_that_only_reads_says_so(self):
        self.certified(SEARCH, "locate")
        text = self.verify(self.output).stdout.decode()
        self.assertIn("whatever the rest of memory holds. Nothing in the module writes to memory.", text)
        self.assertNotRegex(text.split("Checked on this computer")[1], r"\bmut\b|half written|overlap")
        row, = self.report()["exports"]
        self.assertEqual((row["slices"], row["writable"], row["writes"]), (["src"], [], 0))

    def test_the_script_notices_a_wrapper_that_adds_in_32_bits(self):
        # This goes wrong only for a slice at the end of a full 4 GiB memory.
        for label, found in (("sums that wrap", True), ("bytes in order", False)):
            name, code, *_ = linked.WRONG.get(label) or linked.RIGHT[label]
            self.output.write_bytes(linked.assembled(name, code))
            run, = engine(self.output, 1)
            if "4 GiB" not in run.stdout + run.stderr and "should trap" not in run.stderr and not run.returncode:
                self.skipTest("this computer cannot grow a memory to 4 GiB")
            self.assertEqual(bool(run.returncode), found, run.stderr)

    def test_native_library_rejects_unsupported_slice_types(self):
        source = BUFFERS
        if native_proof.apple_arm64():
            # Apple Silicon accepts byte slices, but no wider elements.
            source = self.source
            source.write_text(BUFFERS.read_text().replace("fill(mut dst:[u8],byte:u8)", "fill(mut dst:[u16],byte:u16)"))
        for route in ((), ("--no-z3",)):
            error = self.slop("lib", source, "--export", "fill", *route, "-o", self.work / "fill.so", status=1).stderr
            self.assertIn(b"fill needs scalar values" if native_proof.supported(64) else b"native libraries require", error)

    def test_each_contract_allows_one_outcome(self):
        for file, name in ((SEARCH, "first_line"), (BUFFERS, "copy")):
            for route in ((), ("--no-z3",)):
                rows = json.loads(self.slop("check", file, "--library", name, "--outcomes", "--json", *route).stdout)["outcomes"]
                self.assertEqual({row["status"] for row in rows}, {"unique"}, rows)
                self.assertGreater(len(rows), 4)


class Expectations(unittest.TestCase):
    """The comparison behind slop verify --expect, without the linked code."""

    @classmethod
    def setUpClass(cls):
        folder = cls.enterClassContext(tempfile.TemporaryDirectory())
        source = Path(folder) / "both.slop"
        source.write_text(BUFFERS.read_text() + LINE)
        command = verified.command_for(builds.COMPILER, builds.ROOT, source, target=wasm.TARGET, subject="first_line")
        cls.program = verified.prove_unit(command, library=True, evidence=certificates.Evidence(no_z3=True))[2]
        cls.exports = [fn.name for fn in cls.program.functions.values() if fn.public]

    def verdict(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wanted.slop"
            path.write_text(text)
            try:
                return None, verify.expect(self.program, self.exports, path, builds.COMPILER)
            except verified.Failure as error:
                return error.fields["code"], error.fields

    def test_each_expectation_gets_the_verdict_it_deserves(self):
        self.assertEqual(sorted(self.exports), sorted(("first_line", *NAMES)))
        for name, code, words, text in WANTED:
            with self.subTest(name=name):
                found, fields = self.verdict(text)
                self.assertEqual(found, code, fields)
                if code:
                    self.assertIn(words, fields["message"])

    def test_a_failure_shows_what_the_buffer_holds(self):
        _, fields = self.verdict(next(text for name, _, _, text in WANTED if name == "rest_is_zero"))
        after, before = fields["outcome"]["line"], fields["inputs"]["line"]
        self.assertEqual(after["len"], before["len"])
        self.assertEqual(fields["replay"]["status"], "reproduced")
        self.assertEqual(set(fields["replay"]["computed"]), {"line", "out"})


if __name__ == "__main__":
    unittest.main()
