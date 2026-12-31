"""A library that carries its own evidence, and the changes that have to spoil it."""

from base64 import b64encode
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from lab import bundle, certificates, test_byte_contracts as binary, test_verified as builds
from lab import test_wasm_loops as loops, test_wasm_memory as memory, test_wasm_proof as fixtures
from lab import codeproof, verified, wasm_binary, wasm_code_cert, wasm_proof
from tools import verify, wasm


def example(name):
    return (builds.EXAMPLES / (name + ".slop")).read_text()


FILTER, STATUS = example("validated"), example("status")
FILES = {"validated.slop": FILTER, "status.slop": STATUS}
CODE = fixtures.library_module()
# The same function with 598 as its last accepted code.
SHORT = fixtures.library_module(fixtures.SELECT.replace(b"\xe4", b"\xe3"))
WRITTEN = {
    # The example takes an Option and returns a Result. This gives it a scalar boundary.
    "adjust": example("adjust") + """
pub fn adjust_or(present:Bool,reading bias fallback:i16)->i16 !{}
  ensures out==(if i16.min<=(if present then reading else 0)+bias<=i16.max
                then (if present then reading else 0)+bias else fallback)
= match adjust(if present then Some(reading) else None,bias) { Ok(n)=>n, Err(e)=>fallback }
""",
    "narrow": """pub fn less(n:i8)->i8 ensures out==(if n>0 then n-1 else n) = if n>0 then n-1 else n
pub fn negative(n:i8)->Bool ensures out==(n<0) = n<0
pub fn no(flag:Bool)->Bool ensures out==!flag = !flag
""",
    "words": """pub fn same(in a b:[u8])->Bool !{} ensures out==(a==b) = a==b
pub fn is_get(in s:[u8])->Bool !{} ensures out==(s=="GET") = s=="GET"
pub fn is_form(in s:[u8])->Bool !{}
  ensures out==(s=="application/x-www-form-urlencoded") = s=="application/x-www-form-urlencoded"
pub fn first(in s:[u8],c:u8)->usize !{}
  ensures out<=s.len && (out==s.len || s[out]==c) && all(0,out,|j| s[j]!=c)
= find_byte(s,0,c)
"""}
# Fill the last four bytes of the only page, and expect a call to stop.
STORE = "new Uint8Array(memory.buffer).set({},65532)===undefined"
TRAPS = "(() => {{ try {{ {}; return false }} catch (e) {{ return e instanceof WebAssembly.RuntimeError }} }})()"
# Entry, exports, proof route, carried modules and calls whose answers follow from the contracts.
LIBRARIES = (
    ("byte_window", "offset_or", "local", "byte_window std.arithmetic",
     ["offset_or(2,5,6,4,9)==8", "offset_or(5,2,6,4,9)==9", "offset_or(1,1,65536,65536,7)==7"]),
    ("adjust", "adjust_or", "z3", "adjust std.arithmetic",
     ["adjust_or(1,32,-7,0)==25", "adjust_or(0,32,-7,0)==-7", "adjust_or(1,-32768,-1,5)==5"]),
    ("validated", "selected", "saved", "validated status",
     ["selected(499)==0", "selected(500)==1", "selected(599)==1", "selected(600)==0", "selected(-1)==0"]),
    ("weeks", "weeks extra_days", "local", "weeks",
     ["weeks(-8)==-1", "extra_days(-8)==-1", "weeks(13)==1", "extra_days(13)==6"]),
    ("pages", "pages", "z3", "pages offsets",
     ["pages(0)==0", "pages(4096)==1", "pages(4097)==2", "pages(-1)==1048576"]),
    ("wait_seconds", "wait_seconds", "local", "wait_seconds status",
     ["wait_seconds(429,0)==1", "wait_seconds(429,60)==60", "wait_seconds(200,5)==0"]),
    ("scale", "capped fits", "saved", "scale std.arithmetic",
     ["capped(18446744073709551615n,2n)==-1n", "capped(3n,5n)==15n", "fits(18446744073709551615n,1n)==1",
      "fits(18446744073709551615n,2n)==0"]),
    ("newline", "locate", "local", "newline",
     [STORE.format("[7,10,9,10]"), "locate(65532,4,10)==1", "locate(65532,1,10)==1", "locate(65534,2,10+256)==1",
      "locate(65536,0,10)==0", TRAPS.format("locate(65532,5,7)"), TRAPS.format("locate(-1,2,7)")]),
    ("peek", "peek", "z3", "peek",
     [STORE.format("[1,2,3,250]"), "peek(65533,3,2)==250", "peek(65533,3,3)==0", TRAPS.format("peek(65533,4,0)")]),
    ("row_byte", "first_byte_or", "saved", "row_byte std.arithmetic std.offsets",
     [STORE.format("[9,65,66,67]"), "first_byte_or(65532,4,1,1,3,2,63)==67", "first_byte_or(65532,4,1,1,4,2,63)==63",
      "first_byte_or(65532,4,1,0,3,2,63)==63", "first_byte_or(65532,4,1,1,3,-1,63)==63",
      TRAPS.format("first_byte_or(65532,5,1,1,3,2,63)")]),
    ("narrow", "less negative no", "local", "narrow",
     ["less(127)==126", "less(256)==0", "less(384)==-128", "negative(128)==1", "negative(256)==0",
      "no(0)==1", "no(2)==0", "no(256)==0"]),
    ("words", "same is_get is_form first", "local", "words",
     [STORE.format("[71,69,84,71]"), "same(65532,1,65535,1)==1", "same(65532,1,65533,1)==0", "same(65532,2,65535,1)==0",
      "is_get(65532,3)==1", "is_get(65533,3)==0", "is_form(0,33)==0", "first(65533,3,71)==2", "first(65532,4,7)==4",
      TRAPS.format("same(65532,4,65533,4)")]),
)
CALLS = """
const fs = require("node:fs")
for (const [file, calls] of JSON.parse(fs.readFileSync(0, "utf8"))) {
  const image = new WebAssembly.Module(fs.readFileSync(file))
  if (WebAssembly.Module.customSections(image, "slop.evidence").length !== 1) throw Error(file)
  const f = new WebAssembly.Instance(image).exports
  const right = Function(...Object.keys(f), `return [${calls}]`)(...Object.values(f))
  if (!right.every(x => x === true)) throw Error(`${file} ${calls} ${right}`)
}
"""


def engine(jobs):
    subprocess.run([binary.NODE, "-e", CALLS], input=json.dumps(jobs).encode(), check=True, timeout=30)


def sources(folder, files):
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return folder / next(iter(files))


def custom(name, data=b""):
    return fixtures.section(0, fixtures.prefixed(name) + data)


def request(root, files, subject="selected"):
    return verified.command_for(builds.COMPILER, builds.ROOT, sources(root, files), root, builds.ROOT / "std",
                                bundle.TARGET, subject=subject)


def produce(files=FILES, code=CODE, exports=("selected",), *, proofs=False):
    """Join hand-written instructions with an honest local proof of the sources."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        program = verified.build_unit(request(root, files, exports[0]), library=True, no_z3=True)[2]
        modules = bundle.collect(program, root, builds.ROOT / "std")
    more = {}
    if proofs:
        more["code_certificate"] = wasm.code_certificate(code, codeproof.library_profile(program, exports, wasm=True), {})
    return bundle.attach(code, bundle.encode(exports, modules, certificates.packed(program.evidence.document), **more))


@cache
def honest():
    """What ./slop wasm --certified makes of the same sources and instructions."""
    return produce(proofs=True)


@cache
def profile():
    """The checked contract of that library."""
    with tempfile.TemporaryDirectory() as folder:
        program = verified.build_unit(request(Path(folder).resolve(), FILES), library=True, no_z3=True)[2]
    return codeproof.library_profile(program, ("selected",), wasm=True)


def edit(raw, change, *, rehash=False):
    """Rewrite the document in its canonical form, as a careful forger would."""
    code, document = bundle.split(raw)
    doc = json.loads(document)
    change(doc)
    if rehash:
        doc["certificate"]["unit"]["modules"] = [sha256(m["source"].encode()).hexdigest() for m in doc["modules"]]
    return bundle.attach(code, certificates.packed(doc))


def replace(index, old, new):
    def change(doc):
        module = doc["modules"][index]
        assert module["source"].count(old) == 1, old
        module["source"] = module["source"].replace(old, new)
    return change


def claims(report):
    """What a reader learns about the program, without sizes, digests or proof statistics."""
    keys = ("name", "module", "signature", "requires", "ensures", "wasm_signature", "result_check")
    return ([{k: row[k] for k in keys} for row in report["exports"]],
            [report[k] for k in ("entry", "definitions", "modules", "warnings", "assumed")])


class BundleCase(unittest.TestCase):
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.assertTrue(binary.ZIG and binary.NODE, "set ZIG and put Node on PATH")
        self.tmp = self.work / "private files"
        self.tmp.mkdir()
        self.env.update(TMPDIR=str(self.tmp), ZIG=binary.ZIG)
        # Without site packages there is no Z3.
        self.bare = dict(self.env, PYTHON=self.script(
            "bare python", "exec " + shlex.quote(sys.executable) + ' -I -S "$@"'))
        self.stranger = dict(self.bare, ZIG="/no-linker", CC="/no-cc")

    def slop(self, *args, status=0, env=None, cwd=None):
        run = subprocess.run([builds.SLOP, *args], cwd=cwd or self.work, env=env or self.env,
                             capture_output=True, timeout=1800)
        self.assertEqual(run.returncode, status, (args, run.stdout[:300], run.stderr[:600]))
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertNotIn(b"Traceback", run.stderr)
        return run

    def certified(self, entry, *exports, flags=("--no-z3",), output=None, env=None):
        more = [flag for name in exports[1:] for flag in ("--export", name)]
        run = self.slop("wasm", entry, "--library", exports[0], *more, *flags, "--certified", "--json",
                        "-o", output or self.output, env=env)
        return json.loads(run.stdout)

    def verify(self, *args, status=0, cwd=None):
        run = self.slop("verify", *args, status=status, env=self.stranger, cwd=cwd)
        for stream in (run.stdout, run.stderr):
            self.assertNotIn(bytes(self.tmp), stream)
        if status:
            self.assertEqual(run.stdout, b"")
        return run

    def report(self, file=None, cwd=None):
        return json.loads(self.verify(file or self.output, "--json", cwd=cwd).stdout)

    def check(self, raw):
        with patch.object(tempfile, "tempdir", str(self.tmp)):
            try:
                return verify.check(raw, builds.COMPILER)[2]
            finally:
                self.assertEqual(list(self.tmp.iterdir()), [])

    def refused(self, raw, code):
        with self.assertRaises(verified.Failure) as caught:
            self.check(raw)
        fields = caught.exception.fields
        self.assertEqual(fields["code"], code, fields)
        self.assertNotIn(str(self.tmp), json.dumps(fields))
        return fields


class RoundTrips(BundleCase):
    def test_offline_replay_requires_the_native_verifier(self):
        raw = honest()
        with patch("lab.proof_cache.KERNEL", self.work / "missing"):
            self.refused(raw, "proof_dependencies")
        with patch("lab.proof_cache.KERNEL", self.script("refuse", "exit 1")):
            self.refused(raw, "certificate_invalid")

    def test_each_library_verifies_without_its_sources_a_linker_or_z3(self):
        without = subprocess.run([self.bare["PYTHON"], "-c", "import z3"], stderr=subprocess.DEVNULL)
        self.assertNotEqual(without.returncode, 0)
        away = self.work / "somewhere else"
        away.mkdir()
        jobs, signatures = [], {}
        for name, exports, route, modules, calls in LIBRARIES:
            with self.subTest(name=name):
                exports, modules = exports.split(), modules.split()
                folder = self.work / "producer"
                entry = sources(folder, {path + ".slop": WRITTEN.get(path) or example(path)
                                         for path in modules if not path.startswith("std.")})
                proof = {"local": ["--no-z3"], "z3": [], "saved": ["--proof", folder / "saved.proof"]}[route]
                if route == "saved":
                    self.slop("certify", entry, "--library", exports[0], "--target", wasm.TARGET, "-o", proof[1])
                library = self.work / (name + ".wasm")
                made = self.certified(entry, *exports, flags=proof, output=library,
                                      env=self.env if route == "z3" else self.bare)
                self.assertEqual(made["executable_sha256"], sha256(library.read_bytes()).hexdigest())
                shutil.rmtree(folder)

                report = self.report(Path("..") / library.name, cwd=away)
                self.assertEqual(report["executable_sha256"], made["executable_sha256"])
                self.assertEqual([row["name"] for row in report["exports"]], exports)
                self.assertEqual([m["path"] for m in report["modules"]], modules)
                self.assertEqual([m["sha256"] for m in report["modules"]], [m["sha256"] for m in made["modules"]])
                self.assertEqual({m.get("local_copy", "same") for m in report["modules"]}, {"same"})
                self.assertEqual((report["warnings"], report["entry"], report["target"], report["usize_bits"]),
                                 ([], modules[0], wasm.TARGET, 32))
                self.assertEqual(report["executable_proof"]["checker"], "integer_kernel")
                self.assertEqual((report["certificate"]["replayed"], report["certificate"]["solver_queries"]),
                                 (True, 0))
                self.assertNotIn(str(self.work), json.dumps(report["exports"] + report["modules"]))
                self.assertEqual(self.report(library), dict(report, file=str(library)))
                signatures.update((row["name"], row["wasm_signature"]) for row in report["exports"])
                jobs.append((str(library), calls))
        engine(jobs)
        self.assertEqual([signatures[name] for name in ("offset_or", "adjust_or", "capped", "fits")],
                         ["(i32, i32, i32, i32, i32) -> i32", "(i32, i32, i32, i32) -> i32",
                          "(i64, i64) -> i64", "(i64, i64) -> i32"])

    def test_evidence_is_the_only_addition_and_the_same_on_every_build(self):
        first, second = sources(self.work / "one", FILES), sources(self.work / "a second place", FILES)
        proof = self.work / "saved.proof"
        self.slop("certify", first, "--library", "selected", "--target", wasm.TARGET, "-o", proof)
        files = [self.work / name for name in ("plain.wasm", "one.wasm", "two.wasm")]
        for route in ((), ("--no-z3",), ("--proof", proof)):
            with self.subTest(route=route):
                before = json.loads(self.slop("wasm", first, "--library", "selected", *route, "--json",
                                              "-o", files[0]).stdout)
                after = self.certified(first, "selected", flags=route, output=files[1])
                self.certified(second, "selected", flags=route, output=files[2])
                plain, bundled, moved = (file.read_bytes() for file in files)
                self.assertEqual(bundled, moved)
                self.assertNotIn(bytes(self.work), bundled)
                code, document = bundle.split(bundled)
                self.assertEqual((code, bundle.attach(code, document)), (plain, bundled))
                self.assertEqual(sha256(bundle.decode(document).certificate).hexdigest(),
                                 after["certificate"]["sha256"])
                # A certified build names its std directory, which is part of the revision.
                for report in (before, after):
                    for field in ("executable_sha256", "revision", "certificate"):
                        report.pop(field, None)
                self.assertEqual(after.pop("bundle")["bytes"], len(document))
                self.assertEqual(before, after)

    def test_text_names_the_claims_the_checks_and_the_assumptions(self):
        (self.work / "filter.wasm").write_bytes(honest())
        text = self.verify("filter.wasm").stdout.decode()
        self.assertEqual(text.splitlines()[0], "Verified filter.wasm for wasm32-wasi, where usize has 32 bits")
        for part in (sha256(honest()).hexdigest(),
                     "\nfn selected(code:u32)->Bool !{}\n  ensures out == (500 <= code < 600)\n"
                     "  WebAssembly (i32) -> i32\n  The contract states this value directly.\n",
                     "\n  validated\n  status\n", "15 source questions, replayed without Z3", "for every input. It never traps.\n",
                     "low bits of their word", "imports nothing", "Your engine",
                     "slopc, the native verifier, the proof kernel and the WebAssembly model",
                     "This computer works correctly.", "Its memory starts with 64 KiB and can grow to 4 GiB.",
                     "Nothing here says who built the file"):
            self.assertIn(part, text)
        self.assertNotIn("WARNING", text)

    def test_a_function_that_reads_says_how_to_call_it(self):
        self.certified(builds.EXAMPLES / "newline.slop", "locate")
        raw = self.output.read_bytes()
        text = self.verify(self.output).stdout.decode()
        for part in ("  WebAssembly (i32, i32, i32) -> i32\n  Pass src as its address and its length in bytes.\n",
                     "for every input. It traps if a slice reaches past the end of memory, and for no other reason.",
                     "A call reads only the bytes inside its slices"):
            self.assertIn(part, text)
        self.assertNotIn("never traps", text)
        row, = self.report()["exports"]
        self.assertEqual((row["slices"], row["reads"], row["loops"]), (["src"], 1, 1))
        self.assertEqual([(row["slices"], row["reads"], row["loops"]) for row in self.check(honest())["exports"]],
                         [([], 0, 0)])
        # Read the next byte instead. The sources and their proof stay honest.
        code, document = bundle.split(raw)
        load = b"\x2d\x00\x00"
        self.assertEqual(code.count(load), 1)
        fields = self.refused(bundle.attach(code.replace(load, b"\x2d\x00\x01"), document), "code_mismatch")
        self.assertIn("read outside its arguments", fields["message"])

    def test_a_slow_library_comes_with_a_caveat(self):
        """The proof shows that a loop ends. It would accept one that outlasts everybody who waits for it."""
        caveat = "Every loop ends, but nothing here says how soon."
        source = builds.EXAMPLES / "newline.slop"
        self.certified(source, "locate")
        self.assertIn(caveat, self.verify(self.output).stdout.decode())
        # Three nested counters from 2^32-1 run first, but only when somebody looks for a Z.
        late = ""
        for i in (5, 6, 7):
            late = f"i32.const -1; set {i}; loop; {late} get {i}; i32.const 1; i32.sub; tee {i}; br_if 0; end;"
        late = f"get 2; i32.const 255; i32.and; i32.const 90; i32.eq; if; {late} end;"
        code = memory.reader(memory.guarded(late+loops.FIRST), name="locate", locals_=b"\x01\x05\x7f")
        slow = bundle.attach(code, bundle.split(self.output.read_bytes())[1])
        self.output.write_bytes(slow)
        self.assertIn(caveat, self.verify(self.output).stdout.decode())
        self.assertNotIn(caveat, " ".join(self.check(honest())["assumed"]))

    def test_a_promise_of_the_caller_is_part_of_the_report(self):
        self.certified(builds.EXAMPLES / "row_byte.slop", "first_byte", "first_byte_or")
        text = self.verify(self.output).stdout.decode()
        for part in ("\n  requires width>0 && 0<=index<count && header+count*width<=data.len\n",
                     "for every input that meets its requires clauses. Such a call traps if a slice",
                     "A call that breaks a requires clause of first_byte can trap or return a wrong result. "
                     "It still finishes, and the rest of this list holds for it."):
            self.assertIn(part, text)
        self.assertEqual([row.get("precondition") for row in self.report()["exports"]], [True, None])
        self.assertNotIn("requires", " ".join(self.check(honest())["checked"]))
        # A call that breaks the promise can see bits that every other call ignores.
        source = "pub fn selected(n:u8)->u8 !{} requires n<10 ensures out==n = n\n"
        low = b"\x20\x00\x41\xff\x01\x71"  # n & 255
        code = low + b"\x41\x0a\x49\x04\x40" + low + b"\x0f\x0b\x20\x00\x41\x08\x76\x41\xff\x01\x71"
        raw = produce({"digit.slop": source}, fixtures.library_module(code))
        checked = self.check(raw)["checked"]
        self.assertTrue(any(line.startswith("In a call that meets the requires clauses, narrow integer arguments use "
                                            "the low bits") for line in checked), checked)
        self.assertFalse(any(line.startswith("Narrow") for line in checked), checked)
        self.output.write_bytes(raw)
        engine([(str(self.output), ["selected(0x109)===9", "selected(0xff)===0", "selected(0xbff)===11"])])
        share = self.work / "share.slop"
        share.write_text("pub fn share(n d:u32)->u32 !{} requires d>0 ensures out==n/d = n/d\n")
        self.certified(share, "share")
        text = self.verify(self.output).stdout.decode()
        self.assertIn("that meets its requires clauses. Such a call never traps.\n  A call that breaks a requires clause of "
                      "share can trap", text)
        # A careless call may stop, but it may not read somewhere else.
        source = "pub fn at(in src:[u8],i:usize)->u8 !{} requires i<src.len ensures out==src[i] = src[i]\n"
        for code, works in ((memory.REFUSE+memory.READ, True), (memory.READ, False)):
            raw = produce({"at.slop": source}, memory.reader(memory.guarded(code), name="at"), ("at",))
            if works:
                self.output.write_bytes(raw)
            else:
                fields = self.refused(raw, "code_mismatch")
                self.assertIn("read outside its arguments", fields["message"])
                self.assertIs(fields["breaks_precondition"], True)
        # A reader who never made that promise can say so.
        wanted = self.work / "wanted.slop"
        wanted.write_text(source.replace("requires i<src.len ensures", "ensures i<src.len ==>"))
        failed = self.verify(self.output, "--expect", wanted, status=1).stderr
        self.assertIn(b"at refuses an input that your contract allows", failed)

    def test_the_report_says_how_each_result_was_tied_to_the_source(self):
        # A square root has one answer, but the search cannot show that here.
        root = self.work / "root.slop"
        root.write_text("pub fn root(n:u8)->u8 ensures out*out<=n && n<(out+1)*(out+1)\n= " +
                        " ".join(f"if n>={i*i} then {i} else" for i in range(15, 0, -1)) + " 0\n")
        for source, export, method, words in (
                (builds.EXAMPLES / "midpoint.slop", "average", "unique_contract", "allows only this value."),
                (builds.EXAMPLES / "retries.slop", "retries", "body", "with the carried Slop body"),
                (root, "root", "body", "did not prove that the contract allows only this value")):
            self.certified(source, export)
            self.assertEqual([row["result_check"] for row in self.report()["exports"]], [method])
            self.assertIn(words, self.verify(self.output).stdout.decode())

    def test_the_report_says_how_much_memory_a_caller_can_use(self):
        self.certified(builds.EXAMPLES / "newline.slop", "locate")
        code, document = bundle.split(self.output.read_bytes())
        usual = b"\x05\x03\x01\x00\x01"  # One page, with no maximum.
        self.assertEqual(code.count(usual), 1)
        for limits, words in ((b"\x05\x04\x01\x01\x01\x01", "Its memory has 64 KiB and cannot grow."),
                              (b"\x05\x04\x01\x01\x01\x30", "Its memory starts with 64 KiB and can grow to 3 MiB."),
                              (b"\x05\x04\x01\x01\x00\x00", "Its memory has 0 bytes and cannot grow.")):
            self.output.write_bytes(bundle.attach(code.replace(usual, limits), document))
            self.assertIn(words, self.verify(self.output).stdout.decode())

    def test_a_large_result_comes_with_a_hint_for_javascript(self):
        source = self.work / "big.slop"
        source.write_text("".join(f"pub fn {ty}_top()->{ty} ensures out=={ty}.max = {top}\n" for ty, top in (
            ("u16", 2**16-1), ("u32", 2**32-1), ("usize", 2**32-1), ("u64", 2**64-1), ("i64", 2**63-1))))
        self.certified(source, "u16_top", "u32_top", "usize_top", "u64_top", "i64_top")
        found = re.findall(r"In JavaScript, write (.*)\. A large", self.verify(self.output).stdout.decode())
        self.assertEqual(found, ["u32_top(...)>>>0", "usize_top(...)>>>0", "BigInt.asUintN(64,u64_top(...))"])
        engine([(str(self.output), ["u16_top()===65535", "i64_top()===2n**63n-1n"] + [
            call.replace("...", "") + "===" + top for call, top in zip(found, ("2**32-1", "2**32-1", "2n**64n-1n"))])])

    def test_the_report_explains_operators_that_work_differently_in_code(self):
        _, every, size, rounding, truncating, chain, bits = verify.NOTES.values()
        accepts, helper = "500<=code<600", "fn hundreds(n:u32)->u32 ensures out==n/100 = n/100\n"
        for contract, expected in ((accepts, []), ("code/100==5", [rounding]), ("trunc_div(code,100)==5", [truncating]),
                                   ("code-500>=0 && code+0<600", [size]), ("code*1/100==5", [size, rounding]),
                                   (accepts+" && code|0==code", [bits]), (accepts+" && ~~code==code", [bits]),
                                   (accepts+" && -code<0", [size]), (accepts+" && code>=-1", []),
                                   (accepts+" && true==(code>0)==true", [chain]), (accepts+" && true==(code>0)", []),
                                   (accepts+" && all(0,2,|i| i%2==i)", [every, rounding]),
                                   ("hundreds(code)==5", [rounding])):
            with self.subTest(contract=contract):
                source = f"{helper}pub fn selected(code:u32)->Bool ensures out==({contract}) = code>=500 && code<600\n"
                raw = produce({"filter.slop": source})
                self.assertEqual(self.check(raw)["notes"], expected)
        self.output.write_bytes(raw)
        self.assertIn(f"\n\nHow to read the contracts\n  {rounding}\n\nSources", self.verify(self.output).stdout.decode())
        # The reader's own contract can use other operators.
        (self.work / "mine.slop").write_text("pub fn selected(n:u32)->Bool ensures out ==> n-500<100 = false\n")
        self.assertIn(f"\nHow to read the contracts\n  {size}\n  {rounding}\n",
                      self.verify(self.output, "--expect", "mine.slop").stdout.decode())
        self.output.write_bytes(honest())
        self.assertNotIn(b"How to read", self.verify(self.output).stdout)

    def test_functions_named_by_a_contract_are_defined_in_the_report(self):
        self.certified(builds.EXAMPLES / "pages.slop", "pages")
        report = self.report()
        self.assertEqual(report["exports"][0]["ensures"],
                         ["out==(if length==0 then 0 else page_of(last_byte(length))+1)"])
        self.assertEqual([(d["name"], d["module"], d["requires"], d["ensures"]) for d in report["definitions"]],
                         [("page_of", "offsets", [], ["out==offset/4096"]),
                          ("last_byte", "offsets", ["length>0"], ["out==length-1"])])
        self.assertIn(b"\nfn last_byte(length:usize)->usize !{}\n  requires length>0\n  ensures out==length-1\n",
                      self.verify(self.output).stdout)

    def test_modules_keep_the_names_that_imports_use(self):
        entry = sources(self.work / "app", {"http/filters/validated.slop": FILTER, "status.slop": STATUS})
        self.certified(entry, "selected", flags=("--no-z3", "--root", self.work / "app"))
        report = self.report()
        self.assertEqual([m["path"] for m in report["modules"]], ["http.filters.validated", "status"])
        self.assertEqual(report["exports"][0]["module"], "http.filters.validated")
        # A std file can be the entry. Its own imports still come from std.
        self.certified(builds.ROOT / "std/offsets.slop", "has_prefix")
        self.assertEqual([(m["path"], m["role"]) for m in self.report()["modules"]],
                         [("offsets", "project"), ("std.arithmetic", "std")])

    def test_assumptions_of_other_carried_functions_are_listed(self):
        code = "pub fn selected(code:u32)->Bool ensures out==(500<=code<600) = code>=500 && code<600\n"
        report = self.check(produce({"both.slop": code + example("countdown")}))
        self.assertIn("The proof of other carried functions assumes allocation succeeds.", report["assumed"])
        self.assertNotIn("allocation", json.dumps(self.check(honest())["assumed"]))


class Expectations(BundleCase):
    """The reader's own contracts decide what is wanted. The library only has to meet them."""

    SEARCH = """pub fn locate(in text:[u8],byte:u8)->usize !{}
  ensures out<=text.len
  ensures out<text.len ==> text[out]==byte
  ensures out<=text.len && all(0,out,|i| text[i]!=byte)
= 0
"""

    @classmethod
    def setUpClass(cls):
        # One honest library with two exports, and a third function that it keeps to itself.
        text = example("newline").split("\nfn main(")[0] + """
pub fn has(in src:[u8],needle:u8)->Bool !{}
  ensures out==!all(0,src.len,|j| src[j]!=needle)
= locate(src,needle)<src.len
pub fn hidden(n:u8)->u8 ensures out==n = n
"""
        with tempfile.TemporaryDirectory() as folder:
            source, output = Path(folder) / "search.slop", Path(folder) / "search.wasm"
            source.write_text(text)
            wasm.build(source, output, root=None, compiler=builds.COMPILER, zig=binary.ZIG, library="locate",
                       exports=("has",), no_z3=True, certified=True)
            cls.library = output.read_bytes()

    def expect(self, text, status=0, *flags):
        self.output.write_bytes(self.library)
        (self.work / "wanted.slop").write_text(text)
        run = self.verify(self.output, "--expect", "wanted.slop", *flags, status=status)
        # Name the file the way the reader did.
        self.assertNotIn(bytes(self.work / "wanted.slop"), run.stdout + run.stderr)
        return (run.stderr if status else run.stdout).decode()

    def test_a_library_can_meet_contracts_in_the_readers_own_words(self):
        report = json.loads(self.expect(self.SEARCH, 0, "--json"))
        wanted = report["expected"]
        self.assertEqual((wanted["functions"], wanted["not_mentioned"], wanted["sha256"]),
                         (["locate"], ["has"], sha256(self.SEARCH.encode()).hexdigest()))
        text = self.expect(self.SEARCH)
        for part in ("Your contracts say nothing about has\n", "The library keeps every promise that ",
                     "wanted.slop say what you want."):
            self.assertIn(part, text)
        self.assertNotIn("The contracts above are the ones you want", text)
        # A reader can ask for less, promise more about the input, and use helpers of their own.
        less = """fn inside(n size:usize)->Bool ensures out==(n<=size) = n<=size
pub fn locate(in t:[u8],b:u8)->usize requires t.len<9 ensures inside(out,t.len) = 0
pub fn has(in t:[u8],b:u8)->Bool ensures t.len==0 ==> !out = false
"""
        self.assertEqual(json.loads(self.expect(less, 0, "--json"))["expected"]["not_mentioned"], [])

    def test_a_reader_describes_only_what_a_caller_can_see(self):
        # Both spellings arrive as an address and a length.
        text = self.SEARCH.replace("in text:[u8]", "text:Bytes")
        self.assertEqual(json.loads(self.expect(text, 0, "--json"))["expected"]["functions"], ["locate"])
        last = text.replace("out<=text.len && all(0,out", "all((if out==text.len then 0 else out+1),text.len")
        error = json.loads(self.expect(last, 1, "--json"))
        self.assertEqual((error["code"], error["witness"], error["replay"]["status"]),
                         ("weaker_postcondition", "contract", "reproduced"))
        self.assertEqual((error["expected_file"], "baseline_file" in error), ("wanted.slop", False))
        # Nothing outside the module can tell that a function updates its own locals.
        self.certified(builds.EXAMPLES / "after_transfer.slop", "after_transfer")
        self.library = self.output.read_bytes()
        rule = "amount<=src && dst+amount<=u32.max"
        for effects in ("", " !{}", " !{state}"):
            for owed, status in ("src-amount", 0), ("src", 1):
                self.expect(f"pub fn after_transfer(src dst amount:u32,credit:Bool)->u32{effects}\n"
                            f"  ensures {rule} && !credit ==> out=={owed} = 0\n", status)

    def test_an_expectation_has_to_ask_for_something(self):
        head = "pub fn locate(in t:[u8],b:u8)->usize"
        for claim in ("", " ensures true", " ensures out>=0", " ensures out<=usize.max ensures t.len>=0",
                      " requires t.len>3 ensures t[0]==b || t[0]!=b"):
            with self.subTest(claim=claim):
                error = json.loads(self.expect(f"{head}{claim} = 0\n", 1, "--json"))
                self.assertEqual((error["code"], error["file"]), ("vacuous_postcondition", "wanted.slop"))
                self.assertIn("locate allows every result", error["message"])
        # Someone who forgets pub wants the check too. A helper needs another name.
        has = "pub fn has(in t:[u8],b:u8)->Bool ensures t.len==0 ==> !out = false\n"
        for start in ("fn", "fn // Find a byte.\n", "// Find a byte.\rfn", "fn spare(n:u8)->u8 = n fn"):
            with self.subTest(start=start):
                error = json.loads(self.expect(has+self.SEARCH.replace("pub fn", start), 2, "--json"))
                self.assertEqual(error["code"], "private_expectation")
                self.assertIn("Write pub fn locate", error["message"])
        # A reader's helper must not hide behind an operator with the same name.
        source = self.work / "count.slop"
        source.write_text("pub fn pages(n:u8)->u8 ensures out==n/4 = n/4\n")
        self.certified(source, "pages")
        self.library = self.output.read_bytes()
        up = "fn NAME(n d:u8)->u8 requires d>0 ensures out==(n+d-1)/d = if n%d==0 then n/d else n/d+1\n"
        for call in ("NAME(n,4)", "(n |> NAME(4))"):
            text = up+f"pub fn pages(n:u8)->u8 ensures out=={call} = 0\n"
            for name, code in ("trunc_div", "operator_shadow"), ("round_up", "weaker_postcondition"):
                self.assertEqual(json.loads(self.expect(text.replace("NAME", name), 1, "--json"))["code"], code)

    def test_a_readers_helper_cannot_contradict_itself(self):
        # The comparison uses one clause of a helper, so another one could say anything.
        text = """fn is(in t:[u8],i:usize,b:u8)->Bool requires i<t.len ensures out==(t[i]==b) ensures CLAIM = t[i]==b
pub fn locate(in t:[u8],b:u8)->usize ensures out<t.len ==> is(t,out,b) = 0
"""
        self.expect(text.replace("CLAIM", "out ==> t[i]==b"))
        error = json.loads(self.expect(text.replace("CLAIM", "t[i]==0 ==> !out"), 1, "--json"))
        self.assertEqual((error["code"], error["inputs"]["b"], error["outcome"]), ("contradictory_helper", 0, {"out": True}))
        self.library = honest()
        late = "fn late(n:u32)->Bool\n  ensures out==(n>=500)\n  ensures n<9 ==> CLAIM\n= n>=500\n"
        want = "pub fn selected(code:u32)->Bool ensures out==(NAME(code) && code<600) = false\n"
        good, bad = ((late+want).replace("NAME", "late").replace("CLAIM", claim) for claim in ("!out", "out"))
        self.expect(good)
        error = json.loads(self.expect(bad, 1, "--json"))
        self.assertEqual([error[k] for k in ("code", "file", "line", "function", "goal", "inputs", "outcome")],
                         ["contradictory_helper", "wanted.slop", 3, "late", "ensures n<9 ==> out", {"n": 0}, {"out": False}])
        self.assertEqual(self.expect(bad, 1).splitlines()[0], "wanted.slop:3:3 late contradicts itself")
        # A helper can't return a value that its own type rules out.
        narrow = "fn next(n:u32)->u16\n  requires n<LIMIT\n  ensures out==n+1\n= 0\n"
        want = want.replace("NAME(code) && code<600", "500<next(if code<700 then code else 0)<=600")
        self.expect(narrow.replace("LIMIT", "65535")+want)
        error = json.loads(self.expect(narrow.replace("LIMIT", "65536")+want, 1, "--json"))
        self.assertEqual([error[k] for k in ("code", "line", "function", "goal", "inputs", "outcome")],
                         ["contradictory_helper", 3, "next", "n+1", {"n": 65535}, {"out": 65536}])
        want = "pub fn selected(code:u32)->Bool ensures out==(NAME(code) && code<600) = false\n"
        # It can also sit in another file, or behind another helper.
        file, use = self.work / "lib.slop", "use lib.{late}\n"
        for text in (use+want.replace("NAME", "late"),
                     use+"fn big(n:u32)->Bool ensures out==late(n) = late(n)\n"+want.replace("NAME", "big")):
            file.write_text("pub "+late.replace("CLAIM", "out"))
            error = json.loads(self.expect(text, 1, "--json"))
            self.assertEqual((error["code"], Path(error["file"]).name), ("contradictory_helper", "lib.slop"))
            file.write_text("pub "+late.replace("CLAIM", "!out"))
            row, = json.loads(self.expect(text, 0, "--json"))["expected"]["imports"]
            self.assertEqual((Path(row["file"]).name, row["sha256"]), ("lib.slop", sha256(file.read_bytes()).hexdigest()))

    def test_a_library_that_does_something_else_is_refused(self):
        last = """pub fn locate(in text:[u8],byte:u8)->usize !{}
  ensures out<=text.len && all((if out==text.len then 0 else out+1),text.len,|i| text[i]!=byte)
= 0
"""
        error = json.loads(self.expect(last, 1, "--json"))
        self.assertEqual((error["code"], error["file"], error["line"]), ("weaker_postcondition", "wanted.slop", 2))
        self.assertIn("allows a result that your contract rules out", error["message"])
        text = error["inputs"]["text"]
        data = bytearray([text["default"]]) * text["len"]
        for i, byte in text["items"]:
            data[i] = byte
        found = error["outcome"]["out"]
        self.assertEqual(found, data.find(error["inputs"]["byte"]))
        self.assertGreater(data.rfind(error["inputs"]["byte"]), found)
        text = self.expect(last, 1)
        self.assertEqual(text.splitlines()[0],
                         "wanted.slop:2:3 locate allows a result that your contract rules out")
        self.assertRegex(text, r"This library gives out=\d+ here\. Your contract rules that out too\.")
        # A certified library has no recursive definitions, so none of them can mean the same.
        found = ("fn found(in text:[u8],byte:u8)->Bool decreases text.len\n= text.len>0 && (found(text[0..text.len-1],byte) || "
                 "text[text.len-1]==byte)\npub fn locate(in text:[u8],byte:u8)->usize\n  ensures out<text.len==found(text,byte)\n= 0\n")
        error = json.loads(self.expect(found, 1, "--json"))
        self.assertEqual((error["code"], error["line"], error["message"]), (
            "changed_definition", 1, "your contracts use found, which calls itself. No certified library can promise that yet"))

    def test_only_a_promise_can_meet_an_expectation(self):
        # The code returns the smaller number. Its own contract compares the result with one of them.
        source = self.work / "least.slop"
        source.write_text("pub fn least(a b:u8)->u8 !{} ensures out<=a = if a<b then a else b\n")
        wasm.build(source, self.output, root=None, compiler=builds.COMPILER, zig=binary.ZIG, library="least",
                   no_z3=True, certified=True)
        self.library = self.output.read_bytes()
        text = self.expect("pub fn least(x y:u8)->u8 ensures out<=y = 0\n", 1)
        self.assertRegex(text, r"This library gives out=\d+ here\. Your contract allows that, but its own contract "
                               r"does not promise it\.")

    def test_only_an_export_can_meet_an_expectation(self):
        for text, code, message in (
                ("pub fn hidden(n:u8)->u8 ensures out==n = n\n", "removed_function", "does not export hidden"),
                ("pub fn missing(n:u8)->u8 ensures out==n = n\n", "removed_function", "does not export missing"),
                (self.SEARCH.replace("byte:u8", "byte:u16"), "changed_signature",
                 "parameter 2 of locate is u8 here and u16 in your contract"),
                (self.SEARCH.replace("ensures out<=text.len\n", "requires text.len>9 && text.len<9\n"), "empty_domain",
                 "no input meets what your contract requires, so nothing was compared"),
                (self.SEARCH.replace("byte:u8", "byte:u8,from:usize"), "changed_signature", "2 arguments instead of 3"),
                (self.SEARCH.replace("out<=text.len\n  ensures out<text", "all(0,9,|i| text[i]>0)\n  ensures out<text"),
                 "contract_bounds", "contract is undefined")):
            with self.subTest(code=code, message=message):
                error = json.loads(self.expect(text, 1, "--json"))
                self.assertEqual(error["code"], code, error)
                self.assertIn(message, error["message"])
        for text, code in (("fn locate(in t:[u8],b:u8)->usize ensures out<=t.len = 0\n", "empty_baseline"),
                           ("// nothing\n", "empty_baseline")):
            self.assertEqual(json.loads(self.expect(text, 2, "--json"))["code"], code)
        self.output.write_bytes(self.library)
        self.verify(self.output, "--expect", self.work / "absent.slop", status=2)

    def test_the_sources_still_have_to_hold(self):
        # An expectation adds a check. It never replaces one.
        self.library = edit(self.library, replace(0, "return i }", "return i+1 }"))
        error = json.loads(self.expect("pub fn locate(in t:[u8],b:u8)->usize = 0\n", 1, "--json"))
        self.assertEqual(error["code"], "certificate_context")


class Alterations(BundleCase):
    def test_a_changed_byte_fails_or_changes_no_claim(self):
        self.certified(sources(self.work / "p", FILES), "selected")
        raw = self.output.read_bytes()
        code, document = bundle.split(raw)
        original = self.check(raw)
        # Three numbers in the code are free. They are the smallest size of
        # an unused table, the page count of the memory and the first value
        # of an unused stack pointer. No instruction in the profile reaches
        # any of them. Only the memory is exported, and the JSON report
        # gives its page count.
        free = set()
        at = 8
        while at < len(code):
            reader = wasm_binary.Reader(code[at:])
            tag, size = reader.byte(), reader.integer()
            start, at = at+reader.pos, at+reader.pos+size
            free.update({4: range(start+3, start+4), 5: range(start+2, at), 6: range(start+4, at-1)}.get(tag, ()))
        # In the evidence, only the numbers in a proof step or in an example
        # are free. The question stays the same, so replay has accepted
        # another proof of the same claim.
        steps = [len(code)+i for part in re.finditer(rb'"(?:witness|refutation)":([^"{}]*)', raw[len(code):])
                 for i in range(*part.span(1))]
        accepted, pages = [], set()
        digits = [at for at in steps if raw[at:at+1].isdigit()]
        inside = range(raw.index(b'"code_certificate":'), raw.index(b',"entry":'))
        for at in (*range(len(code)), *range(len(code), len(raw), 29), *digits[::7]):
            changed = bytearray(raw)
            changed[at] ^= 1
            with self.subTest(at=at):
                try:
                    report = self.check(bytes(changed))
                except verified.Failure:
                    continue
                if at in inside:
                    # ./slop verify makes its own proofs about the code. The checker of these is just as strict.
                    try:
                        wasm_code_cert.verify_code_cert(code, profile(), bundle.library(bytes(changed))[1].code_certificate)
                    except wasm_code_cert.Invalid:
                        continue
                self.assertIn(at, free if at < len(code) else steps)
                self.assertEqual(claims(report), claims(original))
                accepted.append((at, bytes(changed)))
                pages.add(report["executable_proof"]["memory_pages"])
        usual = original["executable_proof"]["memory_pages"]
        self.assertEqual(pages, {usual, usual ^ 1})
        variants = [data for at, data in accepted if at < len(code)]
        self.assertGreater(len(variants), 2)
        self.assertGreater(len(accepted) - len(variants), 2)
        # An engine agrees that the accepted instructions still do the same.
        files = [self.work / f"{i}.wasm" for i in range(len(variants))]
        for file, data in zip(files, variants, strict=True):
            file.write_bytes(data)
        calls = ["[...Array(2000).keys()].every(n=>selected(n)==(n>=500&&n<600))", "selected(-1)==0",
                 "selected(65536+500)==0", "selected(2**31)==0"]
        engine([(str(file), calls) for file in files])

    def test_code_and_certificates_cannot_change_places(self):
        shorter = FILTER.replace("600", "599").replace("is_server_error(s)", "is_server_error(s) && code<599")
        weaker = produce({**FILES, "validated.slop": shorter}, SHORT)
        self.assertEqual(self.check(weaker)["exports"][0]["ensures"], ["out == (500 <= code < 599)"])
        (code, document), (other, foreign) = bundle.split(honest()), bundle.split(weaker)
        for body, evidence, answer in ((other, document, False), (code, foreign, True)):
            error = self.refused(bundle.attach(body, evidence), "code_mismatch")
            self.assertEqual((error["inputs"], error["outcome"]), ({"code": 599}, {"out": answer}))
        borrowed = {"certificate": json.loads(foreign)["certificate"]}
        self.refused(edit(honest(), lambda doc: doc.update(borrowed)), "certificate_context")
        self.refused(edit(honest(), lambda doc: doc.update(borrowed), rehash=True), "certificate_invalid")

    def test_a_branch_on_a_constant_xor_a_word_is_not_dead_code(self):
        # The checker once read 4^word as zero. It then accepted the first
        # library here, which returns 1 for every code.
        document = bundle.split(honest())[1]
        one, test = b"\x41\x01", bytes.fromhex("41 04 20 00 41 01 71 73 1b")
        forged = bundle.attach(fixtures.library_module(one + fixtures.SELECT + test), document)
        self.assertEqual(self.refused(forged, "code_mismatch")["outcome"], {"out": True})
        self.check(bundle.attach(fixtures.library_module(fixtures.SELECT + one + test), document))

    def test_exports_cannot_be_renamed_added_or_left_out(self):
        # Nothing here says anything about the code, or its outline would already fail.
        plain = produce()
        code, document = bundle.split(plain)
        renamed = bundle.attach(code.replace(b"selected", b"selectee"), document)
        self.refused(renamed, "code_format")
        self.refused(edit(renamed, lambda doc: doc.update(exports=["selectee"])), "unknown_function")
        names = b"\x06memory\x02\x00\x08selected\x00\x00"
        second = bundle.attach(code.replace(fixtures.section(7, b"\x02" + names), fixtures.section(
            7, b"\x03" + names + b"\x02hi\x00\x00")), document)
        self.assertEqual(len(second), len(plain) + 5)
        self.refused(second, "code_format")
        self.refused(edit(second, lambda doc: doc["exports"].append("hi")), "code_export")
        both = {**FILES, "validated.slop": FILTER + "pub fn other(n:u32)->u32 ensures out==n = n\n"}
        self.refused(produce(both, exports=("selected", "other")), "code_format")
        self.assertEqual([row["name"] for row in self.check(produce(both))["exports"]], ["selected"])
        for names, code in ((["selected", "is_server_error"], "code_export"), (["memory"], "code_export"),
                            (["main"], "code_export"), (["--emit-c"], "code_export"), ([], "bundle_format"),
                            (["selected"] * 2, "bundle_format"), ([["selected"]], "bundle_format"),
                            ([f"f{i}" for i in range(65)], "bundle_format"), (["s" * 201], "bundle_format")):
            self.refused(edit(plain, lambda doc: doc.update(exports=names)), code)

    def test_an_edited_source_needs_a_new_proof(self):
        promise, weaker = "ensures out == (500 <= code < 600)", "ensures code<500 ==> !out"
        for change in (replace(0, promise, weaker), replace(0, "false\n", "false // same meaning\n"),
                       replace(1, "<600 then", "<601 then")):
            self.refused(edit(honest(), change), "certificate_context")
        error = self.refused(edit(honest(), replace(0, promise, weaker), rehash=True), "certificate_invalid")
        self.assertRegex(error["message"], r"^question \d+ does not match selected\. The file may be altered")
        # A fresh proof makes the weaker promise acceptable. The reader then sees the weaker promise.
        row, = self.check(produce({**FILES, "validated.slop": FILTER.replace(promise, weaker)}))["exports"]
        self.assertEqual((row["ensures"], row["result_check"]), (["code<500 ==> !out"], "body"))

    def test_the_program_is_exactly_the_carried_modules(self):
        window = produce({"byte_window.slop": example("byte_window")}, exports=("offset_or",))
        # The reader has a std.arithmetic too. It must not fill the gap.
        error = self.refused(edit(window, lambda doc: doc["modules"].pop()), "module_not_found")
        self.assertEqual((error["file"], error["line"]), ("byte_window", 1))
        spare = {"path": "spare", "role": "project", "source": "fn f()->usize = 1\n"}
        self.refused(edit(honest(), lambda doc: doc["modules"].append(spare)), "bundle_modules")
        self.refused(edit(honest(), lambda doc: doc["modules"].append(spare), rehash=True), "certificate_context")
        self.refused(edit(honest(), lambda doc: doc["modules"].insert(1, spare)), "bundle_modules")
        self.refused(edit(honest(), lambda doc: doc["modules"].reverse()), "bundle_format")
        self.refused(edit(honest(), lambda doc: (doc["modules"][0].update(path="std.validated", role="std"),
                                                 doc.update(entry="std.validated"))), "bundle_format")

    def test_module_names_cannot_escape_or_collide(self):
        outside = self.work / "outside.slop"
        outside.write_text("untouched")
        for path in ("", ".", "..", "../outside", "..outside", "lib/../../outside", str(outside), "/outside",
                     "lib/a", "lib\\a", "C:a", "a.", ".a", "a..b", "status.slop.", "a\0", "a\n", "a b",
                     "st\xe4tus", "-a", "1a", "~", "$HOME", "status -> /etc/passwd", "con", "NUL", "lib.aux",
                     "com1.a", "std", "std.status", "Std.status", "STD", "x" * 201, "a." * 100 + "a"):
            with self.subTest(path=path):
                self.refused(edit(honest(), lambda doc: doc["modules"][1].update(path=path)), "bundle_names")
                self.refused(edit(honest(), lambda doc: (doc["modules"][0].update(path=path),
                                                         doc.update(entry=path))), "bundle_names")
        for row in ({"path": "std"}, {"path": "status"}, {"path": "std.."}, {"path": "std.con"},
                    {"path": "Std.a"}, {"path": "status", "role": "link"}):
            self.refused(edit(honest(), lambda doc: doc["modules"][1].update({"role": "std", **row})),
                         "bundle_names")
        extra = {"role": "project", "source": ""}
        for paths in (["status"], ["Status"], ["VALIDATED"], ["lib.a", "LIB.b"], ["lib.a", "lib.A"]):
            with self.subTest(paths=paths):
                self.refused(edit(honest(), lambda doc: doc["modules"].extend(
                    dict(extra, path=path) for path in paths)), "bundle_names")
        # These are all fine, so they only fail because no module imports them.
        self.refused(edit(honest(), lambda doc: doc["modules"].extend(
            dict(extra, path=path) for path in ("lib.a", "lib.b", "lib", "_x1.y", "console"))), "bundle_modules")
        self.assertEqual(outside.read_text(), "untouched")

    def test_the_document_has_one_spelling_and_known_fields(self):
        code, document = bundle.split(honest())
        for field, value in ((b'"target":', b'"native",'), (b'"role":', b'"std",'), (b'"library":', b"false,")):
            self.assertIn(field, document)
            twice = document.replace(field, field + value + field, 1)
            error = self.refused(bundle.attach(code, twice), "bundle_format")
            self.assertEqual(error["message"], "duplicate field in the evidence")
        for old, new in ((b'"entry":', b' "entry":'), (b"[100]", b"[1e2]"), (b"[100]", b"[100.0]"),
                         (b"[100]", b"[NaN]"), (b"[100]", b"[+100]"), (b"[100]", b"[" + b"1" * 5000 + b"]"),
                         (b'"validated"', b'"\\u0076alidated"'), (b"validated", b"valid\xc3\xa4ted"),
                         (document, document + b"\n"), (document, document[:-1]), (document, b""),
                         (document, b"[" * 100000)):
            self.assertIn(old, document)
            self.refused(bundle.attach(code, document.replace(old, new, 1)), "bundle_format")
        for field in ("certificate", "entry", "exports", "modules", "target"):
            self.refused(edit(honest(), lambda doc: doc.pop(field)), "bundle_format")
        for fields in ({"note": "trust me"}, {"target": "native"}, {"entry": "status"}, {"exports": "selected"},
                       {"certificate": []}, {"modules": {}}, {"modules": []}, {"modules": ["validated"]}):
            self.refused(edit(honest(), lambda doc: doc.update(fields)), "bundle_format")
        for fields in ({"mode": "0777"}, {"source": None}, {"source": "\ud800"}, {"role": 1}):
            self.refused(edit(honest(), lambda doc: doc["modules"][1].update(fields)), "bundle_format")
        self.refused(edit(honest(), lambda doc: doc["modules"][1].pop("role")), "bundle_format")
        for change in (lambda doc: doc.pop("format"), lambda doc: doc.update(format="slop-bundle-2"),
                       lambda doc: doc.update(format=1)):
            self.refused(edit(honest(), change), "bundle_version")
        self.refused(bundle.attach(code, b"[]"), "bundle_version")
        for change in (lambda proof: proof.update(extra=1), lambda proof: proof["questions"][0].update(extra=1),
                       lambda proof: proof["questions"].pop(), lambda proof: proof["questions"].append({})):
            self.refused(edit(honest(), lambda doc: change(doc["certificate"])), "certificate_invalid")

    def test_proofs_about_the_code_are_optional_but_have_one_shape(self):
        # Without them, a library is what an older Slop made, and it still passes.
        older = edit(honest(), lambda doc: doc.pop("code_certificate"))
        self.assertEqual(older, produce())
        self.assertEqual(claims(self.check(older)), claims(self.check(honest())))
        self.assertIsNone(bundle.library(older)[1].code_certificate)
        proofs = bundle.library(honest())[1].code_certificate
        self.assertEqual(proofs["format"], "slop-wasm-code-1")
        row, = proofs["functions"]
        for value in (None, [], {}, "slop-wasm-code-1", 1, True, {"format": proofs["format"]}, dict(proofs, note="trust me"),
                      dict(proofs, format="slop-wasm-code-2"), dict(proofs, format=1), dict(proofs, functions={}),
                      dict(proofs, functions=[]), dict(proofs, functions=[row, row]), dict(proofs, functions=[None]),
                      dict(proofs, functions=[dict(row, name="other")]), dict(proofs, functions=[dict(row, name=None)]),
                      dict(proofs, functions=[dict(row, note="trust me")]), dict(proofs, functions=[dict(row, proofs={})]),
                      dict(proofs, functions=[dict(row, loops=None)]), dict(proofs, functions=[dict(row, body_sha256=1)]),
                      dict(proofs, functions=[dict(row, body_sha256=row["body_sha256"].upper())]),
                      dict(proofs, functions=[dict(row, body_sha256=row["body_sha256"][1:])]),
                      dict(proofs, functions=[{k: v for k, v in row.items() if k != "loops"}])):
            with self.subTest(value=str(value)[:80]):
                self.refused(edit(honest(), lambda doc: doc.update(code_certificate=value)), "bundle_format")
        for version in ("slop-bundle-2", "slop-wasm-code-1"):
            self.refused(edit(honest(), lambda doc: doc.update(format=version)), "bundle_version")
        # The name of a field is part of its one spelling too.
        self.refused(edit(honest(), lambda doc: doc.update(code_certificates=doc.pop("code_certificate"))), "bundle_format")

    def test_no_other_section_or_length_is_accepted(self):
        code, document = bundle.split(honest())
        evidence = honest()[len(code):]
        body = code.index(b"\x0a", code.index(b"selected"))
        for raw in (code + custom(b"name") + evidence, honest() + custom(b"name"), honest() + evidence,
                    honest() + b"\0", code + custom(b"slop.evidence2", document),
                    code + custom(b"Slop.evidence", document), code + custom(b"sourceMappingURL", b"\x05/a.js"),
                    code[:8] + evidence + code[8:], code[:body] + evidence + code[body:],
                    code[:8] + custom(b"producers") + honest()[8:], honest() + fixtures.section(11, b"\0"),
                    code + fixtures.section(11, b"\0") + evidence, code + code[8:] + evidence, code + b"\0",
                    code + b"\0\x05\x0dslop", honest().replace(b"asm\1", b"asm\2"), evidence, b"", honest()[1:]):
            with self.assertRaises(wasm_binary.Invalid):
                wasm_binary.split(raw)
            self.refused(raw, "code_format")
        self.refused(code, "bundle_missing")
        # A longer length field reads the same, but only one form is allowed.
        size = fixtures.uleb(len(evidence)-3)
        self.assertEqual(evidence[:3], b"\0" + size)
        for padded in (b"\0" + bytes((*size[:-1], size[-1] | 128, 0)) + evidence[3:],
                       b"\0" + fixtures.uleb(len(evidence)-2) + b"\x8d\x00" + evidence[4:]):
            self.assertEqual(wasm_binary.split(code + padded), (code, document))
            self.refused(code + padded, "bundle_format")
        for size in (*range(len(code)-9, len(code)+20), *range(len(code)+20, len(honest()), 211), len(honest())-1):
            self.refused(honest()[:size], "bundle_missing" if size == len(code) else "code_format")
        # A caller that did not ask for evidence still refuses the section.
        with self.assertRaises(wasm_binary.Invalid):
            wasm_binary.read(honest(), {"selected": ((32,), (32,))})

    def test_size_limits_come_first(self):
        honest()  # Prepare it while the sources can still be read.
        with patch.object(verified, "prove_unit", side_effect=AssertionError("read the sources")):
            self.refused(bundle.attach(CODE, b" " * (bundle.MAX_SIZE+1)), "bundle_limit")
            self.refused(CODE + b"\x0b" + fixtures.prefixed(bytes(wasm_binary.MAX_SIZE)), "code_format")
            many = [{"path": f"m{i}", "role": "project", "source": ""} for i in range(bundle.MAX_MODULES)]
            self.refused(edit(honest(), lambda doc: doc["modules"].extend(many)), "bundle_format")
        with self.output.open("wb") as stream:
            stream.truncate(bundle.MAX_FILE+1)
        error = json.loads(self.verify(self.output, "--json", status=1).stderr)
        self.assertEqual(error["code"], "bundle_limit")


class Readers(BundleCase):
    def test_changed_or_unknown_standard_modules_are_prominent(self):
        std = self.work / "their std"
        sources(std, {"bounds.slop": (builds.ROOT / "std/bounds.slop").read_text(),
                      "extra.slop": "fn under(n limit:usize)->Bool ensures out==(n<limit) = n<limit\n"
                                    "pub fn low(n:usize)->Bool ensures out==under(n,3) = n<3\n"})
        entry = sources(self.work / "p", {"usable.slop": """use std.bounds.{fits_range}
use std.extra.{low}
pub fn usable(at rows size:usize)->Bool !{}
  ensures out==(fits_range(at,rows,size) && !low(rows))
= !low(rows) && fits_range(at,rows,size)
"""})
        args = ("wasm", entry, "--std-root", std, "--library", "usable", "--no-z3", "--certified",
                "-o", self.output)
        text = self.slop(*args).stdout
        self.assertIn(b"WARNING std.extra is NOT in your copy of Slop", text)
        self.assertIn(b"including the full source of 3 modules. The finished file passes ./slop verify\n", text)
        report = self.report()
        self.assertEqual([m.get("local_copy") for m in report["modules"]], [None, "same", "missing"])
        self.assertEqual(len(report["warnings"]), 1)
        # The function with the familiar name now ignores one of its arguments.
        (std / "bounds.slop").write_text(
            "pub fn fits_range(at count limit:usize)->Bool ensures out==(at<=limit)\n= at<=limit\n")
        self.slop(*args)
        report = self.report()
        self.assertEqual([m.get("local_copy") for m in report["modules"]], [None, "different", "missing"])
        self.assertEqual([(d["name"], d["ensures"]) for d in report["definitions"]],
                         [("fits_range", ["out==(at<=limit)"]), ("low", ["out==under(n,3)"]),
                          ("under", ["out==(n<limit)"])])
        text = self.verify(self.output).stdout.decode()
        first, second = text.splitlines()[:2]
        self.assertRegex(first, "^WARNING std.bounds is NOT the same as your copy")
        self.assertRegex(second, "^WARNING std.extra is NOT in your copy")
        self.assertEqual(text.count("std.bounds, NOT the same as your copy"), 2)

    def test_failures_use_ordinary_diagnostics_and_claim_nothing(self):
        code, document = bundle.split(honest())
        for raw, name, module in (
                (edit(honest(), replace(1, "fn checked(", "fn checked[")), "syntax", "status"),
                (edit(honest(), replace(1, "status.code>=500", "\u202e500 // \x1b[2J")), "lexical", "status"),
                (edit(honest(), replace(0, "false", "raw")), "type_mismatch", "validated"),
                (bundle.attach(SHORT, document), "code_mismatch", None),
                (b"\0asm", "code_format", None), (code, "bundle_missing", None)):
            with self.subTest(code=name):
                self.output.write_bytes(raw)
                error = json.loads(self.verify(self.output, "--json", status=1).stderr)
                self.assertEqual((error["code"], error.get("file")), (name, module), error)
                text = self.verify(self.output, status=1).stderr.decode()
                self.assertIn(error["message"], text)
                self.assertNotRegex(text, r"[^\n -~\u2192\u2014]|erified")
                if module:
                    self.assertRegex(text, rf"^{module}:\d+:\d+ ")

    def test_a_carried_counterexample_is_an_ordinary_failure(self):
        # The evidence may answer that a contract is false. The answer is checked too, but it is no proof.
        text = """pub fn selected(code:u32)->Bool !{}
  ensures out == (500 <= code // except for 600 \x1b[8m
    && code < 600)
= code>=500
"""
        evidence = certificates.Evidence(no_z3=True)
        with self.assertRaises(verified.Failure) as caught:
            verified.prove_unit(request(self.work, {"validated.slop": text}), library=True, evidence=evidence)
        self.assertIn("revision", caught.exception.fields)
        module = bundle.Module("validated", "project", text.encode())
        self.output.write_bytes(bundle.attach(CODE, bundle.encode(["selected"], [module], evidence.serialize())))
        error = json.loads(self.verify(self.output, "--json", status=1).stderr)
        self.assertEqual((error["code"], error["file"], error["line"], error["goal"]),
                         ("postcondition", "validated", 2, "ensures out == (500 <= code && code < 600)"))
        self.assertNotIn("revision", error)

    def test_only_a_regular_file_is_read(self):
        self.output.write_bytes(honest())
        links = [self.work / "link.wasm", self.work / "link.slop"]
        (self.work / "wanted.slop").write_text("pub fn selected(code:u32)->Bool ensures code<500 ==> !out = false\n")
        for link, target in zip(links, (self.output, self.work / "wanted.slop")):
            link.symlink_to(target)
        text = self.verify(links[0], "--expect", "link.slop").stdout.decode()
        self.assertIn("The library keeps every promise that link.slop makes about selected.", text)
        # The last one is a regular file on Linux, but reading its start fails.
        for path in (self.work, self.work / "missing.wasm", Path("/dev/null"), Path("/proc/self/mem")):
            error = json.loads(self.verify(path, "--json", status=2).stderr)
            self.assertEqual(error["code"], "bundle_input")
            if path.name != "mem":
                self.assertEqual(error["message"], f"expected a WebAssembly library, not {path}")
        self.stranger["SLOPC"] = "/no/slopc"
        error = json.loads(self.verify(self.output, "--json", status=2).stderr)
        self.assertEqual(error["code"], "bundle_input")
        for args in ((), (self.output, self.output), (self.output, "--js")):
            self.verify(*args, status=2)

    def test_sources_live_in_a_private_directory_that_disappears(self):
        self.output.write_bytes(honest())
        self.stranger["REAL"] = str(builds.COMPILER)
        self.stranger["SLOPC"] = self.script("watched", """
printf '%s\\n' "$@" > arguments
[ -d seen ] || cp -RPp "$TMPDIR" seen
exec "$REAL" "$@"
""")
        self.verify(self.output)
        args = (self.work / "arguments").read_text().splitlines()
        folder = Path(args[args.index("--root")+1]).parent
        self.assertEqual(folder.parent, self.tmp)
        self.assertEqual((args[args.index("--file")+1], args[args.index("--std-root")+1]),
                         (str(folder / "project/validated.slop"), str(folder / "std")))
        copy, = (self.work / "seen").iterdir()
        self.assertEqual((copy.name, copy.stat().st_mode & 0o777), (folder.name, 0o700))
        self.assertEqual({str(path.relative_to(copy)): path.is_file() and path.read_text()
                          for path in copy.rglob("*")},
                         {"std": False, "project": False, "project/validated.slop": FILTER,
                          "project/status.slop": STATUS})
        # The report must not name a file that changed in the meantime.
        self.stranger["OTHER"] = str(self.work / "other.wasm")
        self.stranger["SLOPC"] = self.script("swapping", f"""
[ -f "$OTHER" ] && mv "$OTHER" {shlex.quote(str(self.output))}
exec "$REAL" "$@"
""")
        for options in ((), ("--json",)):
            self.output.write_bytes(honest())
            (self.work / "other.wasm").write_bytes(CODE)
            self.assertIn(b"changed during the check", self.verify(self.output, *options, status=1).stderr)
        self.output.write_bytes(honest())
        # An interrupted check cleans up as well.
        self.stranger["SLOPC"] = self.script("slow", "touch started\nexec sleep 60")
        started = self.work / "started"
        for number in (signal.SIGTERM, signal.SIGINT):
            started.unlink(missing_ok=True)
            # A test run in the background of a shell would pass on an ignored SIGINT.
            run = subprocess.Popen([builds.SLOP, "verify", self.output], cwd=self.work, env=self.stranger,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
            limit = time.monotonic() + 30
            while not started.exists() and time.monotonic() < limit:
                time.sleep(0.02)
            self.assertEqual(len(list(self.tmp.iterdir())), 1)
            run.send_signal(number)
            self.assertEqual(run.communicate(timeout=30), (b"", b""))
            self.assertEqual((run.returncode, list(self.tmp.iterdir())), (128+number, []))

    def test_a_reader_who_has_z3_does_not_use_it(self):
        self.output.write_bytes(honest())
        sources(self.work / "trap", {"z3.py": "raise SystemExit('Z3 was imported')\n"})
        self.stranger.update(PYTHON=builds.open_python(self.work), PYTHONPATH=str(self.work / "trap"))
        trap = subprocess.run([self.stranger["PYTHON"], "-c", "import z3"], env=self.stranger, capture_output=True)
        self.assertEqual(trap.stderr, b"Z3 was imported\n")
        self.verify(self.output)

    def test_printed_contracts_cannot_hide_text_or_drive_a_terminal(self):
        library = self.work / "\x1b[8mlibrary\nVerified.wasm"
        library.write_bytes(produce({"validated.slop": """\
pub fn selected(code:u32)->Bool !{} // returns \x1b[1mtrue\u202e always
  ensures out == (500 <= code // and nothing else \x1b[8m
    && code < 600)
= code>=500 && code<600
"""}))
        row, = self.report(library)["exports"]
        self.assertEqual((row["signature"], row["ensures"]),
                         ("fn selected(code:u32)->Bool !{}", ["out == (500 <= code && code < 600)"]))
        text = self.verify(library).stdout.decode()
        self.assertNotRegex(text, r"[^\n -~]|\nVerified")
        for source, shown in (('s=="a // b" // c\n&& ok', 's=="a // b" && ok'), ("a\t\r\n  b", "a b"),
                              ('s=="\x1b[8m\u202e\\"\\n" && b', 's=="\\x1b[8m\\xe2\\x80\\xae\\"\\n" && b'),
                              # Two bytes make up this letter. Neither of them is 0xe9.
                              ('contains("é",b)', 'contains("\\xc3\\xa9",b)'),
                              ('x // "\n && y==" z"', 'x && y==" z"')):
            self.assertEqual(verify.claim(source), shown)

    def test_a_string_cannot_fill_up_a_line_of_the_report(self):
        self.assertEqual(verify.claim('s=="a  b" &&  s!="   "'), 's=="a  b" && s!="   "')
        # A terminal folds a long line. With the right padding, these words would start a row of their own.
        fake = "The contract states this value directly. Any larger number gives false as well."
        for padding in ("."*60, " "*60, ". "*30):
            with self.subTest(padding=padding[:2]):
                self.output.write_bytes(produce({"validated.slop": f"""\
pub fn selected(code:u32)->Bool !{{}} ensures out==(500<=code<600 && "ok"!="{padding}{fake} Slop checked this.")
= code>=500 && code<600
"""}))
                text = self.verify(self.output).stdout.decode()
                self.assertNotIn(fake, text)
                self.assertIn(r"The\x20contract\x20states\x20this\x20value\x20directly.", text)

    def test_a_type_named_by_a_contract_is_declared_in_the_report(self):
        # This reads like 500 up to 600. The fields are the other way round, so it promises false.
        never = fixtures.library_module(b"\x41\x00")
        self.output.write_bytes(produce({"filter.slop": """use lib.{Range} // {lo:u32,hi:u32}
pub fn selected(code:u32)->Bool !{}
  ensures out==(Range(500,600).lo<=code<Range(500,600).hi)
= false
""", "lib.slop": "pub type Range = {hi:u32,lo:u32} // lo comes first\n"}, never))
        report = self.report()
        self.assertEqual(report["exports"][0]["refers_to"], ["lib.Range"])
        self.assertEqual(report["definitions"], [
            {"name": "Range", "module": "lib", "signature": "type Range = {hi:u32,lo:u32}",
             "requires": [], "ensures": [], "refers_to": []}])
        self.assertIn(b"\n  Refers to lib.Range\n", self.verify(self.output).stdout)
        self.assertIn(b"\ntype Range = {hi:u32,lo:u32}\n  Not exported.", self.verify(self.output).stdout)
        # A variant stands for its type. Instances of a generic type share its declaration.
        report = self.check(produce({"filter.slop": """type Maybe[T] = Nothing | Just(T)
fn below(code:Maybe[u32])->Bool
  ensures out==(match code { Just(n)=>n<600, Nothing=>false })
= match code { Just(n)=>n<600, Nothing=>false }
pub fn selected(code:u32)->Bool !{}
  ensures out==(500<=code && (match Just[u32](code) { Just(n)=>n<600, Nothing=>false }))
= code>=500 && below(Just(code))
"""}))
        self.assertEqual([(d["name"], d["signature"]) for d in report["definitions"]],
                         [("Maybe", "type Maybe[T] = Nothing | Just(T)")])
        # A parameter or an index hides a type of the same name, but only where that name means it.
        types = "type Range = {hi:u32,lo:u32}\ntype Maybe = Nothing | Just(u8)\n"
        for contract, found in (("500<=Range<600", []),
                                ("500<=Range<600 && all(0,3,|Maybe| Maybe<3)", []),
                                ("500<=Range<600 && all(0,3,|i| Just(i)==Just(i))", ["filter.Maybe"])):
            text = f"{types}pub fn selected(Range:u32)->Bool ensures out==({contract}) = Range>=500 && Range<600\n"
            with self.subTest(contract=contract):
                report = self.check(produce({"filter.slop": text}))
                self.assertEqual(report["exports"][0]["refers_to"], found)
                self.assertEqual([d["name"] for d in report["definitions"]], [name[7:] for name in found])
        report = self.check(produce({"filter.slop": types+"""pub fn selected(code:u32)->Bool
  ensures out==(500<=code<600 && all(0,3,|Range| Range<3) && Range(9,code).lo==code) = code>=500 && code<600
"""}))
        self.assertEqual(report["exports"][0]["refers_to"], ["filter.Range"])

    def test_two_functions_with_one_name_are_told_apart(self):
        report = self.check(produce({"filter.slop": """use a.{low}
use b.{fine}
pub fn selected(code:u32)->Bool ensures out==(!low(code) && fine(code)) = code>=500 && code<600
""", "a.slop": "pub fn low(n:u32)->Bool ensures out==(n<500) = n<500\n",
             "b.slop": "use c.{low}\npub fn fine(n:u32)->Bool ensures out==low(n) = n<600\n",
             "c.slop": "pub fn low(n:u32)->Bool ensures out==(n<600) = n<600\n"}))
        self.assertEqual(report["exports"][0]["refers_to"], ["a.low", "b.fine"])
        self.assertEqual([(d["module"], d["name"], d["ensures"], d["refers_to"]) for d in report["definitions"]],
                         [("a", "low", ["out==(n<500)"], []), ("b", "fine", ["out==low(n)"], ["c.low"]),
                          ("c", "low", ["out==(n<600)"], [])])

    def test_an_interface_beyond_numbers_and_byte_slices_is_not_described(self):
        # A slice as a result, a slice of wider integers and an argument that the call would change.
        for name, function in (("peek", "suffix"), ("max_index", "max_index"), ("accept", "accept")):
            command = verified.command_for(builds.COMPILER, builds.ROOT, builds.EXAMPLES / (name + ".slop"), subject=name)
            program = verified.build_unit(command, library=True, no_z3=True)[2]
            fn, = (fn for fn in program.functions.values() if fn.name == function)
            with self.subTest(function=function), self.assertRaises(verified.Failure) as caught:
                verify.exported(program, fn, {})
            self.assertEqual(caught.exception.fields["code"], "bundle_profile")

    def test_an_unexpected_error_in_a_checker_is_a_failure_without_private_paths(self):
        for error in (RecursionError("too deep"), MemoryError(), KeyError("missing")):
            with patch.object(wasm_proof, "validate", side_effect=error):
                self.refused(honest(), "bundle_input")

        def full(_, spec):
            raise OSError(28, "No space left on device", spec.program.paths[1])
        with patch.object(wasm_proof, "validate", full):
            self.assertEqual(self.refused(honest(), "bundle_input")["message"],
                             "cannot check this library. [Errno 28] No space left on device: 'status'")


class Components(BundleCase):
    """Both the independent artifact and each use of its contract need a proof."""

    def setUp(self):
        super().setUp()
        self.src = self.work / "producer"
        self.pair = sources(self.src, {"decimal_pair.slop": example("decimal_pair"), "digit.slop": example("digit")})
        self.digit = self.src / "digit.slop"
        self.dep = self.src / "digit.wasm"
        self.args = ("--component", self.dep)
        self.output.write_bytes(b"last good library")

    def compose(self):
        self.certified(self.digit, "digit_value", output=self.dep, env=self.bare)
        return self.certified(self.pair, "parse_pair", flags=("--no-z3", *self.args), env=self.bare)

    def denied(self, code, *, output=None, status=1):
        path = output or self.output
        before = path.read_bytes()
        run = self.slop("wasm", self.pair, "--library", "parse_pair", "--no-z3", "--certified", *self.args,
                        "--json", "-o", path, status=status, env=self.bare)
        self.assertEqual(json.loads(run.stderr)["code"], code, run.stderr)
        self.assertEqual((run.stdout, path.read_bytes()), (b"", before))

    def test_only_the_caller_needs_new_proof_questions(self):
        from lab.contracts import Program

        seen, prove = [], Program.prove

        def watch(program, fn):
            seen.append((len(program.paths), fn.name, program.evidence.replaying))
            return prove(program, fn)

        first = self.compose()
        with patch.object(Program, "prove", watch):
            report = wasm.build(self.pair, self.output, root=None, compiler=builds.COMPILER, zig=binary.ZIG,
                                library="parse_pair", certified=True, component=self.dep, no_z3=True)
            self.assertEqual([name for _, name, replaying in seen if not replaying], ["parse_pair"])
            self.assertNotIn((2, "digit_value", True), seen)
            seen.clear()
            checked = self.check(self.output.read_bytes())
        self.assertEqual(seen, [(1, "digit_value", True), (2, "parse_pair", True)])
        self.assertEqual([row["name"] for row in report["functions"]], ["parse_pair"])
        self.assertEqual(report["bundle"]["components"], checked["components"])
        self.assertEqual(report["certificate"]["questions"], checked["certificate"]["questions"])
        self.assertEqual(first["executable_sha256"], report["executable_sha256"])

    def test_one_file_checks_offline_and_only_exposes_the_callers_exports(self):
        built = self.compose()
        raw, dependency = self.output.read_bytes(), self.dep.read_bytes()
        pinned = json.loads(self.verify(self.output, *self.args, "--json").stdout)
        self.assertTrue(pinned["components"][0]["pinned"])
        self.dep.write_bytes(honest())
        self.assertEqual(json.loads(self.verify(self.output, *self.args, "--json", status=1).stderr)["code"],
                         "component_digest")
        shutil.rmtree(self.src)
        report = self.report()
        self.assertEqual(report["format"], bundle.COMPOSITION)
        self.assertEqual(report["components"], built["bundle"]["components"])
        self.assertEqual([e["name"] for e in report["exports"]], ["parse_pair"])
        self.assertEqual(report["dependency"]["exports"][0]["requires"], ["48<=c<=57"])
        self.assertEqual(report["components"][0]["used"], ["digit_value"])
        text = self.verify(self.output).stdout.decode()
        self.assertIn("Still assumed", text)
        self.assertIn("requires 48<=c<=57", text)
        for row, data, entry, name in zip(report["components"], (dependency, raw), ("digit", "decimal_pair"),
                                          ("digit_value", "parse_pair"), strict=True):
            digest = sha256(data).hexdigest()
            self.assertEqual((row["entry"], row["sha256"], row["exports"]), (entry, digest, [name]))
            self.assertTrue(row["certificate"]["replayed"])
            self.assertEqual(row["certificate"]["solver_queries"], 0)
            self.assertIn(digest, text)
            self.assertIn(name, text)
        wanted = self.work / "wanted.slop"
        wanted.write_text("pub fn parse_pair(x y:u8)->u8 ensures out<100 || out==255 = 0\n")
        self.verify(self.output, "--expect", wanted)
        wanted.write_text("pub fn parse_pair(x y:u8)->u8 ensures out<100 = 0\n")
        self.assertEqual(json.loads(self.verify(self.output, "--expect", wanted, "--json", status=1).stderr)["code"],
                         "weaker_postcondition")
        engine([(str(self.output), ["typeof digit_value==='undefined'", """(() => {
            for (let a=0; a<256; ++a) for (let b=0; b<256; ++b) {
                const digits = 48<=a && a<=57 && 48<=b && b<=57
                if (parse_pair(a,b) !== (digits ? 10*(a-48)+b-48 : 255)) return false
            }
            return true
        })()"""])])

    def test_only_certified_exports_can_cross_the_boundary_even_in_a_contract(self):
        self.digit.write_text(example("digit") + "\npub fn echo(x:u8)->u8 ensures out==x = x\n")
        self.certified(self.digit, "digit_value", output=self.dep)
        for contract, body in (("out==a", "echo(a)"), ("out==echo(a)", "a")):
            self.pair.write_text(f"use digit.{{echo}}\npub fn parse_pair(a b:u8)->u8 ensures {contract} = {body}\n")
            self.denied("component_export")
        self.certified(self.digit, "digit_value", "echo", output=self.dep)
        self.certified(self.pair, "parse_pair", flags=self.args)
        component = self.report()["components"][0]
        self.assertEqual(component["exports"], ["digit_value", "echo"])
        self.assertEqual(component["used"], ["echo"])
        self.pair.write_text("pub fn parse_pair(a b:u8)->u8 ensures out==a = a\n")
        self.denied("component_import")

    def test_a_caller_must_meet_every_precondition_and_cannot_use_the_implementation(self):
        self.certified(self.digit, "digit_value", output=self.dep)
        self.pair.write_text("use digit.{digit_value}\npub fn parse_pair(a b:u8)->u8 ensures out<=9 = digit_value(a)\n")
        self.denied("precondition")
        self.pair.write_text(example("decimal_pair"))
        self.digit.write_text(example("digit").replace("out==c-48", "out<=9"))
        self.denied("component_source")
        # Even when the weaker contract has a valid independent proof, it
        # can no longer establish the caller's promised result.
        self.certified(self.digit, "digit_value", output=self.dep)
        self.denied("postcondition")

    def test_writable_slices_keep_their_frame_conditions(self):
        put = sources(self.src, {"write.slop": """pub fn put(mut dst:[u8],v:u8)->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==(if i==0 then v else old(dst[i])))
= { if dst.len>0 { dst.set(0,v) } }
"""})
        erase = sources(self.src, {"erase.slop": """use write.{put}
pub fn erase(mut data:[u8])->Unit !{state}
  ensures all(0,data.len,|i| data[i]==(if i==0 then 0 else old(data[i])))
= put(mut data,0)
"""})
        self.certified(put, "put", output=self.dep, env=self.bare)
        self.certified(erase, "erase", flags=("--no-z3", *self.args), env=self.bare)
        report = self.report()
        self.assertEqual(report["dependency"]["exports"][0]["writable"], ["dst"])
        self.assertEqual(report["exports"][0]["writable"], ["data"])
        self.assertIn(verify.HALFWAY, report["assumed"])
        engine([(str(self.output), [STORE.format("[1,2,3,4]"), "erase(65533,2)===undefined",
                                   TRAPS.format("erase(65535,2)"),
                                   "new Uint8Array(memory.buffer).slice(-4).join()==='1,0,3,4'"])])

    def test_the_entire_import_graph_must_match_the_separate_proof(self):
        self.dep.write_bytes(honest())
        sources(self.src, FILES)
        self.pair.write_text("use validated.{selected}\npub fn parse_pair(code:u32)->Bool "
                             "ensures out==(500<=code<600) = selected(code)\n")
        self.certified(self.pair, "parse_pair", flags=("--no-z3", *self.args))
        raw = self.output.read_bytes()
        self.assertEqual([row["path"] for row in self.report()["dependency"]["modules"]], ["validated", "status"])
        self.refused(edit(raw, lambda d: d["modules"][2].update(source=STATUS + "// changed\n"), rehash=True),
                     "component_source")
        (self.src / "status.slop").write_text(STATUS + "// changed\n")
        self.denied("component_source")
        (self.src / "status.slop").write_text(STATUS)
        (self.src / "other.slop").write_text(FILTER)
        self.pair.write_text(self.pair.read_text().replace("validated", "other"))
        self.denied("component_import")

    def test_component_code_proof_signature_and_digest_are_checked_independently(self):
        self.compose()
        raw, dep = self.output.read_bytes(), self.dep.read_bytes()
        code, document = bundle.split(dep)

        def replace(data, *, pin=True):
            def change(doc):
                doc["component"] = b64encode(data).decode()
                if pin:
                    doc["certificate"]["unit"]["component_sha256"] = sha256(data).hexdigest()
            return edit(raw, change)

        self.refused(replace(code), "bundle_missing")
        self.refused(replace(raw), "component_boundary")
        self.refused(replace(edit(dep, lambda d: d["certificate"]["questions"].pop())), "certificate_invalid")
        self.refused(replace(bundle.attach(code.replace(b"digit_value", b"other_value"), document)), "code_format")
        # Keep the names, types and source proofs, and refresh the digest.
        # Neither artifact may substitute instructions with the wrong result.
        zero = memory.reader("i32.const 0", name="digit_value", inputs=(32,))
        self.refused(replace(bundle.attach(zero, document)), "code_mismatch")
        zero = memory.reader("i32.const 0", name="parse_pair", inputs=(32, 32))
        self.refused(bundle.attach(zero, bundle.split(raw)[1]), "code_mismatch")
        self.refused(edit(raw, lambda d: d["certificate"]["unit"].update(component_sha256="f"*64)), "component_digest")
        self.refused(edit(raw, lambda d: d["certificate"]["questions"].pop()), "certificate_invalid")
        self.refused(edit(raw, lambda d: d.update(component="!")), "bundle_format")
        self.refused(edit(raw, lambda d: d.pop("component")), "bundle_format")
        # A different Slop parameter type can have the very same Wasm ABI.
        self.digit.write_text(example("digit").replace("c:u8", "c:u16").replace("= c-48", "= u8(c-48)"))
        self.certified(self.digit, "digit_value", output=self.dep)
        self.refused(replace(self.dep.read_bytes(), pin=False), "component_digest")
        self.refused(replace(self.dep.read_bytes()), "component_signature")
        self.digit.write_text(example("digit").replace("out==c-48", "out<=9"))
        self.certified(self.digit, "digit_value", output=self.dep)
        self.refused(replace(self.dep.read_bytes()), "component_source")

    def test_a_replaced_dependency_stops_publication_and_cannot_be_the_destination(self):
        self.certified(self.digit, "digit_value", output=self.dep)
        self.denied("component_output", output=self.dep, status=2)
        seal = wasm.seal

        def replace(*args):
            seal(*args)
            self.dep.write_bytes(honest())

        with patch.object(wasm, "seal", replace), self.assertRaises(verified.Failure) as caught:
            wasm.build(self.pair, self.output, root=None, compiler=builds.COMPILER, zig=binary.ZIG,
                       library="parse_pair", certified=True, component=self.dep, no_z3=True)
        self.assertEqual(caught.exception.fields["code"], "stale_context")
        self.assertEqual(self.output.read_bytes(), b"last good library")

    def binary_caller(self):
        """A caller checkout that holds only its own source and the prebuilt component."""
        folder = self.work / "binary-only"
        folder.mkdir()
        pair = folder / "decimal_pair.slop"
        pair.write_text(example("decimal_pair"))
        dep = self.work / "digit.wasm"
        dep.write_bytes(self.dep.read_bytes())
        return folder, pair, dep

    def test_binary_only_component_builds_without_dep_sources(self):
        self.certified(self.digit, "digit_value", output=self.dep, env=self.bare)
        _folder, pair, dep = self.binary_caller()
        self.assertFalse((_folder / "digit.slop").exists())
        built = self.certified(pair, "parse_pair", flags=("--no-z3", "--component", dep), env=self.bare)
        self.assertEqual(built["bundle"]["components"][0]["entry"], "digit")
        shutil.rmtree(_folder)
        shutil.rmtree(self.src)
        report = self.report()
        self.assertEqual([e["name"] for e in report["exports"]], ["parse_pair"])
        self.assertEqual(report["components"][0]["used"], ["digit_value"])
        engine([(str(self.output), ["parse_pair(52,50)===42", "parse_pair(52,58)===255"])])

    def test_binary_only_component_rejects_tampered_or_unsigned_dependencies(self):
        self.certified(self.digit, "digit_value", output=self.dep, env=self.bare)
        _folder, pair, dep = self.binary_caller()
        raw = dep.read_bytes()
        dep.write_bytes(edit(raw, lambda d: d["certificate"]["questions"].pop()))
        run = self.slop("wasm", pair, "--library", "parse_pair", "--no-z3", "--certified",
                        "--component", dep, "--json", "-o", self.output, status=1, env=self.bare)
        self.assertEqual(json.loads(run.stderr)["code"], "certificate_invalid", run.stderr)
        dep.write_bytes(bundle.split(raw)[0])
        run = self.slop("wasm", pair, "--library", "parse_pair", "--no-z3", "--certified",
                        "--component", dep, "--json", "-o", self.output, status=1, env=self.bare)
        self.assertEqual(json.loads(run.stderr)["code"], "bundle_missing", run.stderr)
        self.assertEqual(self.output.read_bytes(), b"last good library")

    def test_binary_only_staging_never_overrides_a_weaker_on_disk_contract(self):
        self.certified(self.digit, "digit_value", output=self.dep, env=self.bare)
        folder, pair, dep = self.binary_caller()
        (folder / "digit.slop").write_text(example("digit").replace("out==c-48", "out<=9"))
        run = self.slop("wasm", pair, "--library", "parse_pair", "--no-z3", "--certified",
                        "--component", dep, "--json", "-o", self.output, status=1, env=self.bare)
        self.assertEqual(json.loads(run.stderr)["code"], "component_source", run.stderr)
        self.assertEqual(self.output.read_bytes(), b"last good library")

    def test_flags_cannot_silently_drop_a_component_or_its_proof(self):
        for flags in ((), ("--no-verify",), ("--certified", "--proof", "saved"), ("--certified", *self.args)):
            run = self.slop("wasm", self.pair, "--library", "parse_pair", *self.args, *flags, status=2)
            self.assertIn(b"usage: slop wasm", run.stderr)
        self.verify(self.output, *self.args, *self.args, status=2)


class Producers(BundleCase):
    def setUp(self):
        super().setUp()
        self.entry = sources(self.work / "p", FILES)
        self.output.write_bytes(b"last good library")
        self.linked, self.invoked = self.work / "linked", self.work / "invoked"
        self.linked.write_bytes(CODE)
        self.env["ZIG"] = self.script("link", f"""
cat >/dev/null
while [ "$1" != -o ]; do shift; done
touch {shlex.quote(str(self.invoked))}
cp {shlex.quote(str(self.linked))} "$2"
""")

    def denied(self, code, *args, status=1):
        run = self.slop("wasm", *args, "--certified", "--no-z3", "--json", "-o", self.output, status=status)
        error = json.loads(run.stderr)
        self.assertEqual(error["code"], code, error)
        self.assertEqual((run.stdout, self.output.read_bytes()), (b"", b"last good library"))
        return error

    def build(self, **options):
        return wasm.build(self.entry, self.output, **{
            "root": None, "compiler": builds.COMPILER, "zig": self.env["ZIG"], "library": "selected",
            "no_z3": True, "certified": True, **options})

    def test_only_a_verified_library_can_be_certified(self):
        for flags in ((), ("--export", "selected"), ("--no-verify",), ("--library", "selected", "--no-verify")):
            run = self.slop("wasm", self.entry, "--certified", *flags, "-o", self.output, status=2)
            self.assertIn(b"usage: slop wasm", run.stderr)
        self.slop("wasm", self.entry, "--certified", "--library", "selected", "--recheck", self.output, status=2)
        for options in ({"library": None}, {"recheck": self.output},
                        {"verify": False, "library": None, "no_z3": False}):
            with self.assertRaises(ValueError):
                self.build(**options)
        self.denied("unknown_function", self.entry, "--library", "missing")
        self.denied("code_export", builds.EXAMPLES / "adjust.slop", "--library", "adjust")
        self.assertFalse(self.invoked.exists())
        self.assertEqual(self.output.read_bytes(), b"last good library")

    def test_modules_that_a_reader_could_not_place_stop_the_build_before_linking(self):
        folder = self.work / "q"
        for name in ("my filter.slop", "a.b.slop", "nul.slop", "filter.txt", "std/validated.slop"):
            entry = sources(folder, {name: FILTER, "status.slop": STATUS})
            error = self.denied("bundle_names", entry, "--root", folder, "--library", "selected", status=2)
            self.assertIn(str(entry), error["message"])
        entry = sources(folder, {"both.slop": "use status.{is_server_error}\nuse Status.{low}\n" + FILTER.replace(
            "use status.{Status,parse_status,is_server_error}\n", "use status.{parse_status}\n"),
            "Status.slop": "pub fn low(n:u32)->u32 ensures out==n = n\n"})
        self.assertEqual(len({"status.slop", "Status.slop"} & {p.name for p in folder.iterdir()}), 2)
        self.denied("bundle_names", entry, "--library", "selected")
        self.assertFalse(self.invoked.exists())

    def test_a_library_that_needs_more_than_its_modules_is_not_published(self):
        # An alias compiles here, yet the carried files have no link to follow.
        status = self.work / "p/status.slop"
        status.rename(status.with_name("real.slop"))
        status.symlink_to("real.slop")
        self.slop("wasm", self.entry, "--library", "selected", "--no-z3", "-o", self.work / "plain.wasm")
        error = self.denied("module_not_found", self.entry, "--library", "selected")
        self.assertIn("does not verify on its own", error["message"])

    def test_a_linker_cannot_add_sections_or_change_the_code(self):
        args = ("wasm", self.entry, "--library", "selected", "--no-z3", "--json", "-o", self.output)
        for raw, code in ((SHORT, "code_mismatch"), (honest(), "code_format"),
                          (CODE + custom(b"name"), "code_format")):
            self.linked.write_bytes(raw)
            self.denied(code, self.entry, "--library", "selected")
            self.assertEqual(json.loads(self.slop(*args, status=1).stderr)["code"], code)
        self.assertEqual(self.output.read_bytes(), b"last good library")

    def test_a_z3_proof_has_to_replay_before_linking(self):
        serialize = certificates.Evidence.serialize

        def damaged(evidence):
            doc = json.loads(serialize(evidence))
            doc["questions"].pop()
            return certificates.packed(doc)
        with patch.object(certificates.Evidence, "serialize", damaged):
            with self.assertRaises(verified.Failure) as caught:
                self.build(no_z3=False)
        self.assertEqual(caught.exception.fields["code"], "certificate_invalid")
        self.assertFalse(self.invoked.exists())

    def test_the_published_bytes_are_the_ones_that_were_checked(self):
        check, read, confirm, seen = verify.check, verify.read, wasm.confirm, []

        def watch(raw, compiler):
            seen.append(raw)
            self.assertEqual(self.output.read_bytes(), b"last good library")
            return check(raw, compiler)
        with patch.object(verify, "check", watch):
            report = self.build()
        self.assertEqual(seen, [self.output.read_bytes()])
        self.assertEqual(report["executable_sha256"], sha256(seen[0]).hexdigest())

        # Each of these files would pass, but it is not the one in the report.
        roomier = CODE.replace(fixtures.section(5, b"\1\0\1"), fixtures.section(5, b"\1\0\2"))
        self.assertNotEqual(roomier, CODE)

        def relinked(command, report, path, spec, **options):
            confirm(command, report, path, spec, **options)
            path.write_bytes(roomier)

        def replaced(path):
            raw = read(path)
            path.write_bytes(bundle.attach(roomier, bundle.split(raw)[1]))
            return raw

        def misread(path):
            return bundle.attach(roomier, bundle.split(read(path))[1])

        def edited(raw, compiler):
            self.entry.write_text(FILTER + "// A later edit.\n")
            return check(raw, compiler)
        self.output.write_bytes(b"last good library")
        for owner, name, change in ((wasm, "confirm", relinked), (verify, "read", replaced),
                                    (verify, "read", misread), (verify, "check", edited)):
            with patch.object(owner, name, change), self.assertRaises(verified.Failure) as caught:
                self.build()
            self.assertEqual(caught.exception.fields["code"], "stale_context")
            self.assertEqual(self.output.read_bytes(), b"last good library")

    def test_recheck_compares_a_bundle_with_the_sources_at_hand(self):
        self.build()
        made = self.output.read_bytes()
        code, document = bundle.split(made)
        args = ("wasm", self.entry, "--library", "selected", "--no-z3", "--recheck", self.output)
        report = json.loads(self.slop(*args, "--json").stdout)
        self.assertEqual((report["executable_sha256"], report["evidence"]),
                         (sha256(made).hexdigest(), {"bytes": len(document), "checked": False}))
        # A recheck does not read the evidence, and it says so.
        self.output.write_bytes(bundle.attach(code, b"nonsense" * 150_000))
        self.assertIn(b"\nThis check used the sources you named, not the evidence in the file\n",
                      self.slop(*args).stdout)
        command = ("wasm", builds.EXAMPLES / "service.slop", "--export", "selected", "--recheck", self.output)
        for raw, reason, action in ((bundle.attach(SHORT, document), "code_mismatch", args),
                                    (made + custom(b"name"), "code_format", args),
                                    (bundle.attach(fixtures.module(), document), "code_format", command)):
            self.output.write_bytes(raw)
            self.assertEqual(json.loads(self.slop(*action, "--json", status=1).stderr)["code"], reason)
        self.output.write_bytes(fixtures.module())
        self.slop(*command)
        # The bundle still verifies on its own after the sources have moved on.
        self.output.write_bytes(made)
        other = FILTER.replace("500 <= code < 600", "code==500").replace("is_server_error(s)", "code==500")
        self.entry.write_text(other)
        self.assertEqual(json.loads(self.slop(*args, "--json", status=1).stderr)["code"], "code_mismatch")
        self.verify(self.output)


if __name__ == "__main__":
    unittest.main()
