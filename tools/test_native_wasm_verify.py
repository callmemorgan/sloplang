"""Exercise the complete, offline native Wasm verifier against certified files."""

from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_packages import digest
from lab import bundle, certificates, wasm_binary
from lab import test_bundle as fixtures, test_wasm_code_cert as examples
from lab import test_wasm_loops as loops, test_wasm_memory as memory
from lab import test_wasm_proof as scalar, test_wasm_writes as writes
from tools import verify, wasm
from tools.test_native_bundle import COMPILER, EXAMPLES, KERNEL, ROOT, ZIG, build, change


def build_reference(work, name, exports):
    source = EXAMPLES / (name + ".slop")
    if name in examples.WRITTEN:
        source = work / source.name
        source.write_text(examples.WRITTEN[name])
    first, *others = exports.split()
    return build(source, work / (name + ".wasm"), first, exports=others)


def replace_code(raw, code):
    """Even an accurate digest of an altered body must not authenticate the instructions."""
    original, evidence = bundle.split(raw)
    doc = json.loads(evidence)
    # Hand-written fixtures here have one function and no following sections.
    reader = wasm_binary.Reader(code)
    reader.take(8)
    while not reader.done():
        tag, data = reader.byte(), reader.block()
        if tag == 10:
            assert reader.done() and data.integer() == len(doc["exports"]) == 1
            doc["code_certificate"]["functions"][0]["body_sha256"] = sha256(data.block().data).hexdigest()
    assert original != code
    return bundle.attach(code, certificates.packed(doc))


def row(doc):
    return doc["code_certificate"]["functions"][0]


def proof(fn):
    return next(p for p in fn["proofs"] if p)


class NativeWasmVerify(unittest.TestCase):
    maxDiff = 2500

    @classmethod
    def setUpClass(cls):
        cls.base = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="native wasm "))).resolve()
        cls.libs = {}
        for name, export, *deps in (
                ("digit", "digit_value"), ("decimal_pair", "parse_pair", "digit"),
                ("decimal_hundreds", "hundreds", "digit"), ("decimal_year", "parse_year", "decimal_pair"),
                ("decimal_triple", "parse_triple", "decimal_pair", "decimal_hundreds")):
            cls.libs[name] = build(EXAMPLES / (name + ".slop"), cls.base / (name + ".wasm"), export,
                                   *(cls.base / (dep + ".wasm") for dep in deps))
        cls.scalar = fixtures.honest()
        cls.search = fixtures.produce({"find.slop": examples.LOCATE}, examples.finder(loops.FIRST),
                                      ("locate",), proofs=True)
        cls.copy = fixtures.produce({"copy.slop": examples.COPY}, examples.copier(examples.ENOUGH + examples.MOVED),
                                    ("copy",), proofs=True)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.base)))
        self.file = self.work / "library.wasm"

    def native(self, data, *pins, status=0, display=None, compiler=COMPILER, parent=None):
        self.file.write_bytes(data)
        directory = Path(tempfile.mkdtemp(dir=parent or self.work, prefix="private tree "))
        run = subprocess.run([KERNEL, "--verify-bundle", (parent or self.work) / self.file.name,
                              "--work-dir", directory, "--project", ROOT, "--slopc", compiler,
                              *(("--display-name", display) if display is not None else ()),
                              *(arg for pin in pins for arg in ("--component", pin))],
                             capture_output=True, env=dict(os.environ, PATH=""), timeout=180)
        self.assertEqual(run.returncode, status, (run.stdout[:300], run.stderr[:500]))
        self.assertNotIn(bytes(directory), run.stdout + run.stderr)
        if status == 0:
            self.assertEqual(run.stderr, b"")
            self.assertTrue(run.stdout)
            self.assertNotRegex(run.stdout, rb"[^\n -~]")
            return run.stdout.decode()
        self.assertEqual(run.stdout, b"")
        self.assertTrue(run.stderr)
        self.assertNotRegex(run.stderr, rb"[^\n -~]|erified|runtime error|Sanitizer")
        if status == 2:
            self.assertEqual(run.stderr, b"unsupported_native_verify\n")
        else:
            self.assertNotIn(b"unsupported_native_verify", run.stderr)
        return run.stderr

    def compare(self, data, *pins, display="supplied.wasm"):
        _, _, report = verify.check(data, COMPILER, pin=[p.read_bytes() for p in pins])
        report["file"] = display
        report["assumed"][0] = report["assumed"][0].replace("the Python verifier", "the native verifier")
        report["assumed"][2] = "This computer works correctly."
        expected = verify.describe(report) + "\n"
        text = self.native(data, *pins, display=display)
        self.assertEqual(text, expected)
        return text

    def test_reference_libraries(self):
        # Use the producer's corpus, including nested searches, shifts, signed
        # products, weak contracts, and all the byte and writable-slice cases.
        with ProcessPoolExecutor(4) as pool:
            jobs = {name: pool.submit(build_reference, self.work, name, names)
                    for name, names in reversed(examples.LIBRARIES.items())}
            for name, job in jobs.items():
                with self.subTest(library=name):
                    self.compare(job.result())
        self.compare(build(EXAMPLES / "byte_search.slop", self.work / "line.wasm", "first_line"))

    def test_signed_products_and_checked_body_calls(self):
        source = self.work / "signed_products.slop"
        types = ("i8", "i16", "i32", "i64", "isize")
        source.write_text("\n".join(f"""pub fn sat_{ty}(x y:{ty})->{ty} !{{}}
  ensures out==(if x*y<{ty}.min then {ty}.min else if x*y>{ty}.max then {ty}.max else x*y)
= x *| y""" for ty in types))
        names = [f"sat_{ty}" for ty in types]
        self.compare(build(source, self.work / "products.wasm", names[0], exports=names[1:]))
        source = self.work / "mutable.slop"
        source.write_text("""fn pick(mut n:u8,code:u32)->Unit !{state}
  ensures n<=2
= { n=if code>=500 && code<600 then 2 else 0 }
pub fn retry(code:u32)->u8 !{state} ensures out<=2 = {
 let mut n:u8=1
 pick(mut n,code)
 n
}
""")
        data = build(source, self.work / "retry.wasm", "retry")
        self.assertIn("carried Slop body instead", self.compare(data))
        self.native(change(data, lambda d: row(d).update(result_check="definition")), status=1)

    def test_search_primitives_and_generic_contracts(self):
        source = self.work / "patterns.slop"
        source.write_text(fixtures.WRITTEN["words"])
        self.compare(build(source, self.work / "patterns.wasm", "same", exports=["is_get", "is_form", "first"]))
        source.write_text("""type Maybe[T] = Nothing | Just(T)
fn below(code:Maybe[u32])->Bool
  ensures out==(match code { Just(n)=>n<600, Nothing=>false })
= match code { Just(n)=>n<600, Nothing=>false }
pub fn selected(code:u32)->Bool !{}
  ensures out==(500<=code && (match Just[u32](code) { Just(n)=>n<600, Nothing=>false }))
= code>=500 && below(Just(code))
""")
        self.assertIn("type Maybe[T]", self.compare(build(source, self.work / "generic.wasm", "selected")))

    def test_component_reports_and_pins(self):
        leaf = self.base / "digit.wasm"
        pair = self.base / "decimal_pair.wasm"
        for name in ("decimal_pair", "decimal_year", "decimal_triple"):
            with self.subTest(name=name):
                data = self.libs[name]
                self.compare(data)
                self.compare(data, *((leaf,) if name == "decimal_pair" else (pair, leaf)))
                self.native(data, self.base / (name + ".wasm"), status=1)
        self.native(self.libs["decimal_triple"], leaf, leaf, status=1)
        self.native(self.libs["decimal_pair"], self.base / "decimal_hundreds.wasm", status=1)

    def test_package_reports(self):
        app, math, base = (self.work / name for name in ("project", "math", "base"))
        for path in (app, math, base):
            path.mkdir()
        (base / "num.slop").write_text("pub fn twice(n:u8)->u16 !{} ensures out==2*n = 2*u16(n)\n")
        lock = f"base ../base {digest(base)}\n"
        (math / "slop.packages").write_text(lock)
        (math / "calc.slop").write_text("use base.num.{twice}\n"
                                        "pub fn more(n:u8)->u16 !{} ensures out==2*n+1 = twice(n)+1\n")
        for manifest, dependency, result in ((lock, "base.num.{twice}", "twice(n)"),
                                              (f"math ../math {digest(math)}\n", "math.calc.{more}", "more(n)-1")):
            (app / "slop.packages").write_text(manifest)
            source = app / "answer.slop"
            source.write_text(f"use {dependency}\npub fn answer(n:u8)->u16 !{{}} ensures out==2*n = {result}\n")
            self.compare(build(source, self.work / "answer.wasm", "answer"))

    def test_memory_limits_and_symlinked_parents(self):
        raw = build(EXAMPLES / "newline.slop", self.work / "newline.wasm", "locate")
        code, doc = bundle.split(raw)
        original = b"\x05\x03\x01\x00\x01"
        self.assertEqual(code.count(original), 1)
        for lo, hi in ((0, 0), (1, 1), (1, 48)):
            with self.subTest(lo=lo, hi=hi):
                self.compare(bundle.attach(code.replace(original, bytes((5, 4, 1, 1, lo, hi))), doc))
        parent = self.work / "alias"
        parent.symlink_to(self.work, target_is_directory=True)
        self.assertIn(f"Verified {parent / self.file.name}", self.native(raw, parent=parent))

    def test_local_std_comparison(self):
        std = self.work / "alternative"
        std.mkdir()
        (std / "bounds.slop").write_text("pub fn fits_range(a b c:usize)->Bool ensures out==(a<=c) = a<=c\n")
        (std / "extra.slop").write_text("pub fn low(n:usize)->Bool ensures out==(n<3) = n<3\n")
        source = self.work / "usable.slop"
        source.write_text("use std.bounds.{fits_range}\nuse std.extra.{low}\n"
                          "pub fn usable(a b c:usize)->Bool !{} ensures out==(fits_range(a,b,c) && !low(b))\n"
                          "= !low(b) && fits_range(a,b,c)\n")
        output = self.work / "usable.wasm"
        wasm.build(source, output, root=self.work, compiler=COMPILER, zig=ZIG, library="usable",
                   std_root=std, certified=True, no_z3=True)
        text = self.compare(output.read_bytes())
        self.assertIn("WARNING std.bounds is NOT the same as your copy", text)
        self.assertIn("WARNING std.extra is NOT in your copy of Slop", text)

    def test_quoting_and_type_references(self):
        fake = "The contract states this value directly. Any larger number gives false."
        source = f'''pub fn selected(code:u32)->Bool !{{}} // \x1b[1mhidden
  ensures out==(500<=code // \x1b[8m ignored
    && code<600 && "ok"!="{fake}")
= code>=500 && code<600
'''
        data = fixtures.produce({"filter.slop": source}, proofs=True)
        text = self.compare(data, display="\x1b[8mlibrary\nVerifiedé.wasm")
        self.assertNotIn(fake, text)
        self.assertNotIn("ignored", text)
        self.assertIn(r"The\x20contract", text)
        data = fixtures.produce({"filter.slop": "use lib.{Range}\npub fn selected(code:u32)->Bool !{}\n"
                                 "  ensures out==(Range(500,600).lo<=code<Range(500,600).hi)\n= false\n",
                                 "lib.slop": "pub type Range = {hi:u32,lo:u32}\n"},
                                scalar.library_module(b"\x41\x00"), proofs=True)
        self.assertIn("Refers to lib.Range", self.compare(data))

    def test_only_legacy_and_mismatched_bodies_fall_back(self):
        code, evidence = bundle.split(self.scalar)
        self.native(bundle.attach(fixtures.SHORT, evidence), status=2)
        legacy = change(self.scalar, lambda d: d.pop("code_certificate"))
        self.native(legacy, status=2)
        self.native(legacy, self.base / "digit.wasm", status=1)
        self.native(change(legacy, lambda d: d["certificate"]["questions"].pop()), status=1)
        self.native(change(self.scalar, lambda d: row(d).update(body_sha256="0"*64)), status=2)
        for fn in (lambda d: row(d).update(body_sha256="A"*64), lambda d: row(d).update(name="elsewhere"),
                   lambda d: row(d).update(proofs=None), lambda d: row(d).update(proofs=[False]),
                   lambda d: row(d).update(unknown=True), lambda d: row(d).update(loops=[{}]),
                   lambda d: d["code_certificate"].update(format="bad"), lambda d: d.update(code_certificate=[])):
            forged = change(self.scalar, fn)
            self.native(forged, status=1)
            self.native(bundle.attach(fixtures.SHORT, bundle.split(forged)[1]), status=1)
        self.native(bundle.attach(code, evidence[:-1]), status=1)
        self.native(bundle.attach(code, evidence.replace(b'"proofs":', b'"proofs":[],"proofs":')), status=1)

    def test_integer_instruction_profile(self):
        # Keep one return contract and exercise both widths of each stack
        # operation, including operations a particular Zig may never emit.
        instructions = bytearray(b"\x01")
        for const, eqz, cmp, binary, casts in (
                (0x41, 0x45, 0x46, 0x6a, (0xac, 0xad, 0xc0, 0xc1)),
                (0x42, 0x50, 0x51, 0x7c, (0xa7, 0xc2, 0xc3, 0xc4))):
            for opcode in (eqz, *casts):
                instructions.extend((const, 0x7f, opcode, 0x1a))
            for opcode in (*range(cmp, cmp + 10), *range(binary, binary + 15)):
                instructions.extend((const, 5, const, 2, opcode, 0x1a))
        instructions.extend(b"\x41\x01\x41\x02\x41\x00\x1b\x1a")
        self.compare(fixtures.produce(code=scalar.library_module(bytes(instructions) + scalar.SELECT), proofs=True))

    def test_caller_witness_uses_actual_memory(self):
        code = memory.reader(memory.guarded(memory.REFUSE + memory.READ), name="at", memory=b"\x01\x01\x30")
        data = fixtures.produce({"at.slop": examples.WRITTEN["at"]}, code, ("at",), proofs=True)
        self.compare(data)
        self.assertIn("caller", row(json.loads(bundle.split(data)[1])))
        # Identical instructions, but no byte can satisfy i < len in zero pages.
        smaller = code.replace(b"\x05\x04\x01\x01\x01\x30", b"\x05\x04\x01\x01\x00\x00")
        self.assertNotEqual(smaller, code)
        self.native(bundle.attach(smaller, bundle.split(data)[1]), status=1)

    def test_rehashed_wrong_instructions(self):
        for instructions in (b"\x41\x00", b"\x00", b"\x01"*2048+b"\x41\x00", b"\x02\x40"*65+b"\x0b"*65+b"\x41\x00"):
            self.native(replace_code(self.scalar, scalar.library_module(instructions)), status=1)
        for wrong in (loops.FIRST.replace(loops.NEXT, loops.NEXT.replace("const 1", "const 0")),
                      loops.FIRST.replace(loops.NEXT, loops.NEXT.replace("const 1", "const 2")),
                      loops.FIRST.replace(loops.MORE, loops.MORE.replace("ge_u", "gt_u"))):
            self.native(replace_code(self.search, examples.finder(wrong)), status=1)
        peek = memory.reader(memory.guarded(memory.REFUSE + memory.READ), name="at")
        data = fixtures.produce({"at.slop": examples.WRITTEN["at"]}, peek, ("at",), proofs=True)
        self.compare(data)
        for body in (memory.READ, memory.REFUSE + memory.READ.replace("load8_u 0 0", "load8_u 0 1")):
            self.native(replace_code(data, memory.reader(memory.guarded(body), name="at")), status=1)
        data = fixtures.produce({"take.slop": writes.TAKE}, writes.module(writes.RIGHT["as_compiled"]),
                                ("take",), proofs=True)
        self.compare(data)
        for name, wrong, _ in writes.WRONG:
            with self.subTest(name=name):
                self.native(replace_code(data, writes.module(wrong)), status=1)
        self.compare(self.copy)
        self.native(replace_code(self.copy, examples.copier(examples.MOVED)), status=1)
        fill = fixtures.produce({"clear.slop": writes.CLEAR}, examples.FILL, ("clear",), proofs=True)
        self.compare(fill)
        wrong = writes.guarded("get 0; i32.const 0; get 1; i32.const 1; i32.add; bulk 11 0; return;",
                               examples.linked.FITS.format(0, 1))
        self.native(replace_code(fill, writes.module(wrong, "clear", (32,)*2)), status=1)

    def test_invalid_proofs_and_witnesses(self):
        self.compare(self.search)
        wrong_name = [["Int", "local:256"], ["int", 0], ["=", 0, 1]]
        for update in (
                lambda f: f.update(result_check="definition"), lambda f: f.update(result_check="body"),
                lambda f: f["proofs"].pop(), lambda f: f["proofs"].append(0),
                lambda f: f["loops"].pop(), lambda f: f["loops"].append(None),
                lambda f: f["loops"][0].update(measure=[["int", 0]]),
                lambda f: f["loops"][0].update(measure=[["int", 0]] + [["neg", i] for i in range(4095)]),
                lambda f: f["proofs"].__setitem__(0, [proof(f)[-1]]*8193),
                lambda f: f["loops"][0]["facts"].append(wrong_name),
                lambda f: f["loops"][0]["facts"].append([["bool", True], ["bool", True]]),
                lambda f: f["loops"][0]["facts"].append([["bound", 0], ["=", 0, 0]]),
                lambda f: proof(f)[-1].update(refutation=None), lambda f: proof(f)[-1].update(use=[False]),
                lambda f: proof(f)[-1].update(use=[0, 0]), lambda f: proof(f)[-1].update(use=[10**6]),
                lambda f: proof(f)[-1].update(free=[]), lambda f: proof(f)[-1].update(free=[-1]),
                lambda f: proof(f)[-1].update(checker="unknown"),
                lambda f: proof(f).insert(0, dict(proof(f)[0], claim=wrong_name))):
            with self.subTest(line=update.__code__.co_firstlineno):
                self.native(change(self.search, lambda d: update(row(d))), status=1)
        for update in (lambda f: f.pop("caller"), lambda f: f.update(caller={}),
                       lambda f: f["caller"].update(values=[])):
            self.native(change(self.copy, lambda d: update(row(d))), status=1)

    def test_bound_index_is_never_free(self):
        code, spec, cert = examples.libraries(self.search)[0]
        asked = []
        examples.wasm_code_cert.verify_code_cert(code, spec, cert, asked=asked)
        steps = [(i, j) for i, p in enumerate(cert["functions"][0]["proofs"]) if p for j in range(len(p))]
        for (i, j), item in zip(steps, asked):
            bound = next((k for k, node in enumerate(item["nodes"]) if node[0] == "bound"), None)
            if bound is not None:
                forged = change(self.search, lambda d: row(d)["proofs"][i][j].update(free=[bound]))
                self.native(forged, status=1)
                return
        self.fail("expected at least one question about a bound index")

    def test_changed_inputs(self):
        pin = self.work / "pin.wasm"
        wrapper = self.work / "compiler"
        for changed in (pin, self.file):
            pin.write_bytes(self.libs["digit"])
            wrapper.write_text(f"""#!{sys.executable}
import os, sys
from pathlib import Path
Path({str(changed)!r}).write_bytes(b'changed')
os.execv({str(COMPILER)!r}, [{str(COMPILER)!r}, *sys.argv[1:]])
""")
            wrapper.chmod(0o700)
            error = self.native(self.libs["decimal_pair"], pin, compiler=wrapper, status=1)
            self.assertIn(b"changed during the check", error)
