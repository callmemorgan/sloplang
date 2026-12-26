"""Linked code may read only the byte ranges it was given, and stops for no other reason."""

from base64 import b64encode
from itertools import islice
import json
import random
import re
import subprocess
import unittest
from unittest.mock import patch

from lab import codeproof, test_byte_contracts as binary, test_verified as builds, verified, wasm_binary, wasm_proof
from lab.test_wasm_proof import TYPES, prefixed, section, signed_leb, uleb
from tools import wasm


PEEK = builds.EXAMPLES / "peek.slop"
ROW = builds.EXAMPLES / "row_byte.slop"
OPS = {"unreachable": 0x00, "block": 0x02, "loop": 0x03, "if": 0x04, "else": 0x05, "end": 0x0b, "br": 0x0c, "br_if": 0x0d, "br_table": 0x0e,
       "return": 0x0f, "drop": 0x1a, "select": 0x1b, "get": 0x20, "set": 0x21, "tee": 0x22, "i32.store8": 0x3a,
       "memory.size": 0x3f, "memory.grow": 0x40, "i32.const": 0x41, "i64.const": 0x42, "i32.eqz": 0x45,
       "i32.eq": 0x46, "i32.ne": 0x47, "i32.lt_u": 0x49, "i32.gt_u": 0x4b, "i32.le_u": 0x4d, "i32.ge_s": 0x4e,
       "i32.ge_u": 0x4f, "i64.ne": 0x52, "i64.gt_u": 0x56, "i64.le_u": 0x58, "i64.ge_u": 0x5a, "i32.add": 0x6a, "i32.sub": 0x6b,
       "i32.mul": 0x6c, "i32.div_s": 0x6d, "i32.div_u": 0x6e, "i32.and": 0x71, "i32.or": 0x72, "i32.shl": 0x74, "i32.shr_u": 0x76, "i64.add": 0x7c,
       "i64.mul": 0x7e, "i64.and": 0x83, "i64.shl": 0x86, "extend": 0xad, "wrap": 0xa7,
       "i32.load": 0x28, "i64.load": 0x29, "i32.load8_s": 0x2c, "i32.load8_u": 0x2d, "i32.load16_s": 0x2e,
       "i32.load16_u": 0x2f, "i64.load8_s": 0x30, "i64.load8_u": 0x31, "i64.load16_s": 0x32,
       "i64.load16_u": 0x33, "i64.load32_s": 0x34, "i64.load32_u": 0x35}
# Stop unless argument 0, an address, and argument 1, a length, fit in memory.
CHECK = """get 1; extend; get 0; extend; i64.add; memory.size 0; extend; i64.const 16; i64.shl; i64.gt_u; br_if 0;"""
PAST = "get 2; get 1; i32.ge_u; if; i32.const 0; return; end;"
REFUSE = "get 2; get 1; i32.ge_u; br_if 0;"  # Leave the guarded block, and stop.
READ = "get 0; get 2; i32.add; i32.load8_u 0 0; return;"


def assemble(text):
    out = bytearray()
    for line in filter(None, map(str.strip, text.replace("\n", ";").split(";"))):
        name, *args = line.split()
        out.append(OPS[name])
        if name in ("block", "loop", "if"):
            out.append(0x40)
        for arg in args:
            out += signed_leb(int(arg)) if name.endswith(".const") else uleb(int(arg))
    return bytes(out)


KINDS = (("i32.eq", "i32.ne", "i32.lt_u", "i32.gt_u", "i32.le_u", "i32.ge_u", "i32.ge_s"),
         ("i32.add", "i32.sub", "i32.and"), ("i64.gt_u", "i64.le_u", "i64.ge_u"),
         ("i32.load8_u", "i32.load8_s", "i32.load16_u"))


def mutants(text, rng, locals_):
    """Endless distinct edits to working code. Most of them break it."""
    lines = [line.split() for line in text.replace("\n", ";").split(";") if line.strip()]
    seen = {str(lines)}
    while True:
        code = [line.copy() for line in lines]
        for _ in range(rng.choice((1, 1, 2))):
            line = code[i := rng.randrange(len(code)-1)]
            if rng.random() < .3:
                code[i:i+2] = code[i+1], line
            elif kind := next((kind for kind in KINDS if line[0] in kind), None):
                line[0] = rng.choice(kind)
            elif line[0] in ("get", "set", "tee"):
                line[1] = str(rng.randrange(locals_))
            elif line[0].endswith(".const"):
                line[1] = str(int(line[1])+rng.choice((-1, 1)))
            elif line[0] in ("br", "br_if"):
                line[1] = str(rng.randrange(3))
        if str(code) not in seen:
            seen.add(str(code))
            yield "; ".join(map(" ".join, code))


def reader(code, name="peek", inputs=(32, 32, 32), result=32, locals_=b"\x00", memory=b"\x00\x01"):
    """A library with one export that reads the exported memory."""
    signature = b"\x60" + prefixed(b"".join(TYPES[t] for t in inputs)) + b"\x01" + TYPES[result]
    interface = b"\x02" + b"\x06memory\x02\x00" + prefixed(name.encode()) + b"\x00\x00"
    return (wasm_binary.MAGIC + section(1, b"\x01"+signature) + section(3, b"\x01\x00") +
            section(5, b"\x01"+memory) + section(7, interface) +
            section(10, b"\x01" + prefixed(locals_ + assemble(code) + b"\x0b")))


def guarded(body, check=CHECK):
    return f"block; {check} {body} end; unreachable"


def specs(source, *names):
    """The same checked source with Z3 and with the local kernel."""
    command = verified.command_for(builds.COMPILER, builds.ROOT, source, target=wasm.TARGET, subject=names[0])
    for local in (False, True):
        program = verified.build_unit(command, library=True, no_z3=local)[2]
        yield codeproof.library_profile(program, names, wasm=True)


class Checks(unittest.TestCase):
    """Send a module to both routes and expect the same verdict."""

    setUp = builds.VerifiedBuild.setUp

    def source_specs(self, text, *names):
        self.source.write_text(text)
        return tuple(specs(self.source, *names))

    def accepts(self, raw, specs=None):
        for spec in specs or self.peek:
            report = wasm_proof.validate(raw, spec)
        return report["functions"][0]

    def denies(self, raw, code, message, specs=None):
        errors = []
        for spec in specs or self.peek:
            with self.assertRaises(verified.Failure) as caught:
                wasm_proof.validate(raw, spec)
            error = caught.exception.fields
            self.assertEqual(error["code"], code, error)
            self.assertIn(message, error["message"])
            errors.append(error)
        return errors


class Memory(Checks):
    @classmethod
    def setUpClass(cls):
        cls.peek = tuple(specs(PEEK, "peek"))

    def test_equivalent_instructions_are_accepted(self):
        report = self.accepts(reader(guarded(PAST+READ)))
        self.assertEqual((report["parameters"], report["parameter_types"], report["reads"]),
                         ([32, 32, 32], ["[u8]", "usize"], 1))
        for code in (
                # A page count scaled by multiplication, compared the other way.
                guarded(PAST+READ, CHECK.replace("i64.const 16; i64.shl", "i64.const 65536; i64.mul")
                        .replace("i64.gt_u; br_if 0", "i64.le_u; i32.eqz; br_if 0")),
                # Compute the address before testing the index, and use it later.
                "block; "+CHECK+"get 0; get 2; i32.add; set 0; get 2; get 1; i32.lt_u; if; "
                "get 0; i32.load8_u 0 0; return; end; i32.const 0; return; end; unreachable",
                # Sign extension that a mask removes, and an unused read of a valid byte.
                guarded(PAST+"get 0; i32.load8_u 0 0; drop; "+READ.replace("8_u 0 0", "8_s 0 0; i32.const 255; i32.and")),
                # The address arithmetic can use 64 bits until the last moment.
                guarded(PAST+"get 2; extend; get 0; extend; i64.add; wrap; i32.load8_u 0 0; return;")):
            with self.subTest(code=code):
                self.accepts(reader(code))

    def test_wide_reads_must_fit_inside_the_slice(self):
        # Two bytes fit only before the last index. The mask keeps the first.
        wide = "get 0; get 2; i32.add; i32.load16_u 0 0; i32.const 255; i32.and; return;"
        room = "get 1; get 2; i32.sub; i32.const 1; i32.gt_u; if; "+wide+" end;"
        self.assertEqual(self.accepts(reader(guarded(PAST+room+READ)))["reads"], 2)
        for error in self.denies(reader(guarded(PAST+wide)), "code_mismatch", "read outside its arguments"):
            address, size = error["outcome"]["address"], error["outcome"]["bytes"]
            start, length, _ = error["abi_inputs"]
            self.assertEqual(size, 2)
            self.assertTrue(start <= address < start+length < address+size)
        # Room for two bytes is not room for four.
        four = room.replace("i32.load16_u", "i32.load")
        self.denies(reader(guarded(PAST+four+READ)), "code_mismatch", "read outside its arguments")

    def test_every_read_needs_a_reason(self):
        extra = "get 0; get 1; i32.add; i32.load8_u 0 0; drop; "
        before = "get 0; i32.const 1; i32.sub; i32.load8_u 0 0; drop; "
        for body, check in (
                (PAST+READ.replace("8_u 0 0", "8_u 0 1"), CHECK),           # the next byte
                (PAST+READ.replace("get 2; i32.add", "get 2; i32.sub"), CHECK),
                (PAST+extra+READ, CHECK),                                    # past the end, then dropped
                (PAST+before+READ, CHECK),                                   # before the start, then dropped
                (PAST+f"get 0; if; {before} end;"+READ, CHECK),              # and never below address zero
                # Take one from the address and give it back in the offset. The engine never wraps that sum.
                (PAST+READ.replace("i32.load8_u 0 0", "i32.const 1; i32.sub; i32.load8_u 0 1"), CHECK),
                (READ, CHECK),                                               # no index test
                (PAST.replace("ge_u", "gt_u")+READ, CHECK),                  # off by one
                (PAST+READ, ""),                                             # no test of the range
                ("get 0; i32.load8_u 0 0; drop; "+PAST+READ, CHECK)):        # an empty slice has no byte
            with self.subTest(body=body, check=check):
                raw = reader(guarded(body, check))
                for error in self.denies(raw, "code_mismatch", "read outside its arguments"):
                    self.assertGreaterEqual(error["memory_pages"], 1)
        # The same read is fine after the test and wrong before it.
        early = reader("block; get 0; i32.load8_u 0 0; drop; "+CHECK+PAST+READ+" end; unreachable")
        self.denies(early, "code_mismatch", "read outside its arguments")
        # A byte of the slice is still off limits until the whole slice is known to fit.
        early = f"block; get 1; if; get 0; i32.load8_u 0 0; drop; end; {CHECK} {PAST} {READ} end; unreachable"
        for error in self.denies(reader(early), "code_mismatch", "read outside its arguments"):
            start, length, _ = error["abi_inputs"]
            self.assertGreater(start+length, 65536*error["memory_pages"])

    def test_a_range_test_must_use_exact_sums(self):
        narrow = "get 1; get 0; i32.add; extend; memory.size 0; extend; i64.const 16; i64.shl; i64.gt_u; br_if 0;"
        for check in (narrow,                                                # the sum can wrap at 4 GiB
                      CHECK.replace("const 16", "const 17"),                 # twice the memory
                      CHECK.replace("get 1; extend; get 0; extend; i64.add", "get 0; extend"),
                      CHECK.replace("memory.size 0; extend", "memory.size 0; i32.const 1; i32.add; extend")):
            with self.subTest(check=check):
                self.denies(reader(guarded(PAST+READ, check)), "code_mismatch", "")

    def test_a_trap_on_valid_input_is_a_failure(self):
        for check in (CHECK.replace("gt_u", "ge_u"),                         # refuses the last byte of memory
                      CHECK.replace("const 16", "const 15"),
                      CHECK+"get 1; i32.eqz; br_if 0;",                      # refuses an empty slice
                      # The size of a full 4 GiB memory does not fit in 32 bits.
                      CHECK.replace("extend; i64.const 16; i64.shl", "i32.const 16; i32.shl; extend")):
            with self.subTest(check=check):
                for error in self.denies(reader(guarded(PAST+READ, check)), "code_mismatch", "can stop on valid input"):
                    start, length, _ = error["abi_inputs"]
                    self.assertLessEqual(start+length, 65536*error["memory_pages"])
                    self.assertEqual(error["memory_pages"] == 65536, "i32.shl" in check)
        # Returning without looking at the range would hide a caller's mistake.
        self.denies(reader("block; "+PAST+CHECK+READ+" end; unreachable"), "code_mismatch", "slice outside memory")

    def test_a_memory_cannot_outgrow_its_declared_maximum(self):
        # Code may rely on one page of memory only if nobody can add another.
        fixed = CHECK.replace("memory.size 0; extend; i64.const 16; i64.shl", "i64.const 65536")
        self.assertNotEqual(fixed, CHECK)
        self.accepts(reader(guarded(PAST+READ, fixed), memory=b"\x01\x01\x01"))
        for memory in (b"\x00\x01", b"\x01\x01\x02", b"\x01\x01\x80\x80\x04"):
            for error in self.denies(reader(guarded(PAST+READ, fixed), memory=memory), "code_mismatch",
                                     "can stop on valid input"):
                self.assertGreater(error["memory_pages"], 1)
        self.accepts(reader(guarded(PAST+READ), memory=b"\x01\x01\x80\x80\x04"))
        # An empty slice still fits in an empty memory.
        empty = guarded(PAST+READ, "memory.size 0; i32.eqz; br_if 0;"+CHECK)
        for error in self.denies(reader(empty, memory=b"\x00\x00"), "code_mismatch", "can stop on valid input"):
            self.assertEqual((error["memory_pages"], error["abi_inputs"][:2]), (0, [0, 0]))
        self.accepts(reader(empty))
        # Fewer pages at most than at first, more than 4 GiB, and two flags with no meaning here.
        for memory in (b"\x01\x02\x01", b"\x01\x01\x81\x80\x04", b"\x02\x01", b"\x04\x01"):
            self.denies(reader(guarded(PAST+READ), memory=memory), "code_format", "limits")

    def test_the_memory_must_stay_as_the_host_left_it(self):
        store = "get 0; i32.const 0; i32.store8 0 0; "
        for code in (guarded(PAST+store+READ), guarded("i32.const 1; memory.grow 0; drop; "+PAST+READ),
                     guarded(PAST+READ.replace("8_u 0 0", "8_u 1 0")),       # too large an alignment
                     guarded(PAST+READ.replace("8_u 0 0", "8_u 4294967295 0")),
                     guarded(PAST+READ, CHECK.replace("memory.size 0", "memory.size 1"))):
            with self.subTest(code=code):
                self.denies(reader(code), "code_format", "cannot validate")
        raw = reader(guarded(PAST+READ))
        # A shared memory could change during the call. Start code and data could prepare it.
        for bad in (reader(guarded(PAST+READ), memory=b"\x03\x01\x02"), raw + section(11, b"\x00"),
                    raw.replace(section(5, b"\x01\x00\x01"), b"")):
            self.denies(bad, "code_format", "cannot validate")
        for tag in (11, 12):
            self.denies(raw + section(tag, b"\x00"), "code_format", "It holds stored data, such as the bytes of a literal")

    def test_results_come_from_the_right_slice_and_byte(self):
        source = """pub fn pick(in a b:[u8],i:usize)->u8 !{}
  ensures out==(if i<a.len && i<b.len then b[i] else 0)
= if i<a.len && i<b.len then b[i] else 0
"""
        both = CHECK + CHECK.replace("get 1", "get 3").replace("get 0", "get 2")
        fits = "get 4; get 1; i32.ge_u; get 4; get 3; i32.ge_u; i32.add; if; i32.const 0; return; end;"
        good = fits+"get 2; get 4; i32.add; i32.load8_u 0 0; return;"
        pair = dict(name="pick", inputs=(32,)*5)
        choices = self.source_specs(source, "pick")
        self.accepts(reader(guarded(good, both), **pair), choices)
        for error in self.denies(reader(guarded(good.replace("get 2;", "get 0;"), both), **pair),
                                 "code_mismatch", "violate its Slop postcondition", choices):
            slices = error["inputs"]
            self.assertNotEqual(slices["a"], slices["b"])
        # Checking only one range leaves the other one open.
        self.denies(reader(guarded(good), **pair), "code_mismatch", "read outside its arguments", choices)
        # Neither slice holds the bytes between them.
        between = """get 0; extend; get 1; extend; i64.add; get 2; extend; i64.ge_u; i32.eqz;
                     if; get 0; get 1; i32.add; i32.load8_u 0 0; drop; end;"""
        self.denies(reader(guarded(between+good, both), **pair), "code_mismatch", "read outside its arguments", choices)
        # Overlapping slices are allowed. Reading a neighbour that happens to be there is not.
        self.denies(reader(guarded(good.replace("8_u 0 0", "8_u 0 1"), both), **pair),
                    "code_mismatch", "read outside its arguments", choices)

    def test_the_contract_must_fix_one_result_for_code_that_reads(self):
        loose = "pub fn pick(in a:[u8])->usize ensures out<=255 = if a.len==0 then 0 else widen(a[0])\n"
        code = guarded("get 1; i32.eqz; if; i32.const 0; return; end; get 0; i32.load8_u 0 0; return;")
        self.denies(reader(code, name="pick", inputs=(32, 32)), "code_result", "allows only one result",
                    self.source_specs(loose, "pick"))

    def test_a_contract_can_join_slices_and_write_numbers(self):
        pair = dict(name="f", inputs=(32, 32))
        promise = 'src.len>=1 && all(0,1,|i| src[i]==7 || starts_with(concat(src[0..i],"a"),0,"a"))'
        choices = self.source_specs(f"pub fn f(in src:[u8])->Bool ensures out==({promise}) = src.len>=1\n", "f")
        self.accepts(reader(guarded("get 1; i32.const 1; i32.ge_u; return;"), **pair), choices)
        # Nothing comes before the first byte, so the joined text is always "a". Code that tests the
        # byte itself is wrong everywhere but at address 0, where an index and its address are equal.
        byte = "get 0; i32.load8_u 0 0; i32.const 7; i32.eq; get 0; i32.load8_u 0 0; i32.const 97; i32.eq; i32.add; return;"
        code = "get 1; i32.eqz; if; i32.const 0; return; end; get 0; i32.eqz; if; i32.const 1; return; end;"+byte
        for error in self.denies(reader(guarded(code), **pair), "code_mismatch", "violate its Slop postcondition", choices):
            self.assertGreater(error["abi_inputs"][0], 0)
        first = "get 1; i32.eqz; if; i32.const 0; return; end; get 0; i32.load8_u 0 0; i32.const 97; i32.eq; return;"
        for promise in ('src.len>=1 && src[0..1]==byte(97)', 'src.len>=1 && starts_with(concat(src,"b"),0,"a")',
                        'src.len>=1 && all(0,1,|i| starts_with(concat(src[0..i],src[i..1]),0,"a"))',
                        '!all(0,src.len,|i| i>0 || concat(src[0..i],src[i..1])!=concat(byte(97),src[0..i]))'):
            with self.subTest(promise=promise):
                choices = self.source_specs(
                    f"pub fn f(in src:[u8])->Bool ensures out==({promise}) = src.len>=1 && src[0]==97\n", "f")
                self.accepts(reader(guarded(first), **pair), choices)
                self.denies(reader(guarded(first.replace("97", "98")), **pair), "code_mismatch", "", choices)
        choices = self.source_specs('pub fn f(x:u8)->Bool ensures out==(decimal(x)=="7") = x==7\n', "f")
        self.accepts(reader("get 0; i32.const 255; i32.and; i32.const 7; i32.eq", "f", (32,)), choices)
        for error in self.denies(reader("get 0; i32.const 7; i32.eq", "f", (32,)), "code_mismatch", "", choices):
            self.assertEqual(error["inputs"], {"x": 7})

    def test_a_contract_that_counts_bytes_is_refused_early(self):
        count = """fn spaces(in src:[u8])->usize ensures out==count_byte(src,32) = {
  let mut n=0
  for i in 0..src.len invariant n==count_byte(src[0..i],32) && n<=i { if src[i]==32 { n=n+1 } }
  n
}
"""
        for source in (count.replace("fn spaces", "pub fn f"),
                       count+"pub fn f(in src:[u8])->usize ensures out==spaces(src) = spaces(src)\n",
                       count+"fn some(in src:[u8])->Bool ensures out==(spaces(src)>0) = spaces(src)>0\n"
                       "pub fn f(in src:[u8])->Bool ensures out==!some(src) = !some(src)\n"):
            with self.subTest(source=source):
                with self.assertRaises(verified.Failure) as caught:
                    self.source_specs(source, "f")
                self.assertEqual(caught.exception.fields["code"], "code_export")
                self.assertIn("the contract of f counts bytes", str(caught.exception))
        # A helper that counts is fine as long as the promise does not mention it.
        self.source_specs(count+"pub fn f(in src:[u8])->usize ensures out==src.len = {\n  let n=spaces(src)\n"
                          "  if n>src.len then 0 else src.len\n}\n", "f")

    def test_native_libraries_and_scalar_exports_keep_their_rules(self):
        command = verified.command_for(builds.COMPILER, builds.ROOT, PEEK, subject="peek")
        program = verified.prove_unit(command, library=True)[2]
        with self.assertRaises(verified.Failure) as caught:
            codeproof.library_profile(program, ["peek"])
        self.assertIn("needs scalar values, no external", str(caught.exception))
        # A product of masked words is right only for two factors that are not negative.
        masked = "get 0; i32.const 65535; i32.and; get 1; i32.const 65535; i32.and; i32.mul;"
        self.denies(reader(f"get 0; if; {masked} return; end; i32.const 0", name="product", inputs=(32, 32)),
                    "code_mismatch", "violate its Slop postcondition",
                    self.source_specs("pub fn product(a b:i16)->i32 ensures out==a*b = i32(a)*i32(b)\n", "product"))
        # Without a slice there is nothing to read, not even the size of memory.
        plain = self.source_specs("pub fn same(x:u32)->u32 ensures out==x = x\n", "same")
        for code in ("get 0; i32.load8_u 0 0; drop; get 0", "memory.size 0; drop; get 0"):
            self.denies(reader(code, name="same", inputs=(32,)), "code_format", "unsupported opcode", plain)


@unittest.skipUnless(binary.ZIG and binary.NODE, "Zig and Node required")
class EngineChecks(Checks):
    """Compare the proved meaning with a real engine on real memory."""

    def run_node(self, jobs):
        subprocess.run([binary.NODE, "-e", """
const assert = require("node:assert/strict")
for (const [file, name, bytes, cases] of JSON.parse(require("node:fs").readFileSync(0,"utf8"))) {
    const source = require("node:fs").readFileSync(file)
    const lib = new WebAssembly.Instance(new WebAssembly.Module(source)).exports
    const before = Buffer.from(bytes, "base64")
    new Uint8Array(lib.memory.buffer).set(before)
    for (const [args, expected] of cases) {
        if (expected===null) assert.throws(() => lib[name](...args), WebAssembly.RuntimeError, name+":"+args)
        else assert.equal(BigInt(lib[name](...args)).toString(), expected, name+":"+args)
    }
    assert.ok(before.equals(Buffer.from(lib.memory.buffer)))
}
"""], input=json.dumps(jobs).encode(), check=True, timeout=60)

    def build(self, source, *names, **options):
        output = self.work / (names[0]+".wasm")
        report = wasm.build(source, output, root=None, compiler=builds.COMPILER, zig=binary.ZIG,
                            library=names[0], exports=names[1:], **options)
        return output, report

    def survivors(self, checkers, codes, module, answer, calls):
        """Whatever the checker accepts has to match a plain answer in the engine."""
        accepted = {}
        for n, code in enumerate(codes):
            raw = module(code)
            try:
                wasm_proof.validate(raw, checkers[n % 2])
                accepted[raw] = code
            except verified.Failure as error:
                self.assertIn(error.fields["code"], ("code_format", "code_mismatch", "code_loop", "code_unknown"))
        rng = random.Random(37)
        memory = bytes(rng.choice(b"\x00\x01 a\x7f\x80\xff") for _ in range(65536))
        rows = []
        for start, length, extra in calls(rng):
            view = memory[start:start+length] if start+length <= 65536 else None
            rows.append([[start, length, extra], None if view is None else str(answer(view, extra))])
        jobs = []
        for n, raw in enumerate(accepted):
            path = self.work / f"{n}.wasm"
            path.write_bytes(raw)
            jobs.append([str(path), checkers[0].exports.copy().popitem()[0], b64encode(memory).decode(), rows])
        self.run_node(jobs)
        return accepted

    def edges(self, rng):
        for _ in range(400):
            length = rng.choice((0, 0, 1, 2, 3, rng.randrange(12)))
            start = rng.choice((0, 1, 40, 65535-length, 65536-length, 65537-length, 65537, 2**32-1))
            yield start, length, rng.choice((0, 1, 2, max(0, length-1), length, 97, 255, 256, 256+97, 2**32-1))


class Engine(EngineChecks):
    def test_compiled_readers_agree_with_their_contracts(self):
        rng = random.Random(34)
        memory = rng.randbytes(65536)
        jobs = []

        def cases(pick, answer):
            rows = []
            for _ in range(4000):
                start, length = pick()
                rest, value = answer(memory[start:start+length] if start+length <= 65536 else None)
                rows.append([[start, length, *rest], value if value is None else str(value)])
            return rows

        def ranges():
            # Prefer the edges of memory, where an off-by-one error shows up.
            start = rng.choice((0, rng.randrange(65536), 65536-rng.randrange(12), 65536, 65537, 2**32-1))
            return start, rng.choice((0, 1, rng.randrange(12), max(0, 65536-start), 65537-min(start, 65536), 2**32-1))

        def peek(view):
            i = rng.choice((0, 1, rng.randrange(12), 2**32-1, len(view or b"")))
            return [i], None if view is None else view[i] if i < len(view) else 0

        def row(view):
            header, width = rng.randrange(4), rng.choice((0, 1, 2, 3, 2**31, 2**32-1))
            count, index = rng.choice((0, 1, 2, 3, 65536, 2**31-1, -1)), rng.choice((-1, 0, 1, 2, 65535))
            args = [header, width, count, index, 7]
            if view is None:
                return args, None
            fits = width > 0 and 0 <= index < count and header+count*width <= len(view)
            return args, view[header+index*width] if fits else 7

        for source, name, answer, options in ((PEEK, "peek", peek, {}), (ROW, "first_byte_or", row, {"no_z3": True})):
            output, report = self.build(source, name, **options)
            self.assertEqual(report["executable_proof"]["functions"][0]["result_check"], "definition")
            jobs.append([str(output), name, b64encode(memory).decode(), cases(ranges, answer)])
            self.assertTrue({None} < {value for _, value in jobs[-1][3]})
        # The compiler could look these up in a table, but a checked module can't hold any data.
        kinds = {97: 3, 98: 9, 99: 1, 100: 77, 101: 5, 102: 12}
        rule = " ".join(f"if src[0]=={byte} then {kind} else" for byte, kind in kinds.items())
        self.source.write_text(f"pub fn kind(in src:[u8])->usize !{{}}\n  ensures out==(if src.len==0 then 0 else {rule} 0)\n= {{\n"
                               "  if src.len==0 { return 0 }\n  let c=src[0]\n" +
                               "".join(f"  if c=={byte} {{ return {kind} }}\n" for byte, kind in kinds.items()) + "  0\n}\n")
        output, _ = self.build(self.source, "kind")
        memory = bytes(rng.choice(b"abcdefg\0") for _ in range(65536))
        jobs.append([str(output), "kind", b64encode(memory).decode(),
                     cases(ranges, lambda view: ([], None if view is None else kinds.get(view[0], 0) if view else 0))])
        self.run_node(jobs)

    def test_a_missing_c_function_is_explained(self):
        output = self.work / "same.wasm"
        output.write_bytes(b"old")
        self.source.write_text("pub fn same(a b:Bytes)->Bool !{} ensures out==(a==b) = a==b\n")
        # Put back the fast comparison that other builds use.
        headers, module = b'#include "system.h"\n', wasm.standalone
        with (patch.object(wasm, "standalone", lambda code, spec: module(code.replace(headers, headers+b"#undef equal\n"), spec)),
              self.assertRaisesRegex(verified.Failure, "needs memcmp from the C library") as caught):
            self.build(self.source, "same")
        self.assertEqual(caught.exception.fields["code"], "code_link")
        self.assertEqual(output.read_bytes(), b"old")

    def test_each_load_matches_the_engine(self):
        rng = random.Random(35)
        memory = bytes(range(256)) + rng.randbytes(65536-256)
        jobs = []
        for opcode, (bits, size, extend) in wasm_proof.LOADS.items():
            name = next(k for k, v in OPS.items() if v == opcode)
            low = "+".join(f"src[{i}]*{256**i}" for i in range(size-1)) or "0"
            top = f"src[{size-1}]"
            # A full-width result has the same bits whether or not the load extends it.
            minus = extend or bits == 8*size
            sign = f"(if {top}<128 then {top} else {top}-256)" if minus else top
            # The body computes the same number in a wide signed type, then narrows it.
            parts = "+".join(f"i64(src[{i}])*{256**i}" for i in range(size-1)) or "0"
            high = f"(if {top}<128 then i64({top}) else i64({top})-256)" if minus else f"i64({top})"
            source = (f"pub fn load(in src:[u8])->i{bits} !{{}}\n"
                      f"  ensures out==(if src.len>={size} then {low}+{sign}*{256**(size-1)} else 0)\n"
                      f"= if src.len>={size} then i{bits}({parts}+{high}*{256**(size-1)}) else 0\n")
            path = self.work / "load.slop"
            path.write_text(source)
            zero = f"i{bits}.const 0"
            code = guarded(f"get 1; i32.const {size}; i32.lt_u; if; {zero}; return; end; get 0; {name} 0 0; return;")
            raw = reader(code, name="load", inputs=(32, 32), result=bits)
            for spec in specs(path, "load"):
                with self.subTest(name=name, local=spec.program.replaying):
                    wasm_proof.validate(raw, spec)
            module = self.work / f"{opcode}.wasm"
            module.write_bytes(raw)
            rows = []
            for start in (0, 1, 127, 128, 250, 65536-size, 65537-size):
                view = memory[start:start+size]
                rows.append([[start, size], None if len(view) < size else str(int.from_bytes(
                    view, "little", signed=minus))])
            jobs.append([str(module), "load", b64encode(memory).decode(), rows])
        self.run_node(jobs)

    def test_accepted_edits_to_a_reader_agree_with_the_engine(self):
        codes = islice(mutants(guarded(PAST+READ), random.Random(38), 3), 300)
        accepted = self.survivors(tuple(specs(PEEK, "peek")), codes, reader,
                                  lambda view, i: view[i] if i < len(view) else 0, self.edges)
        # A few edits change nothing that matters, such as the order of a sum.
        self.assertTrue(accepted)

    def test_a_saved_library_is_checked_again_without_the_linker(self):
        output, _ = self.build(ROW, "first_byte_or")
        options = dict(root=None, compiler=builds.COMPILER, zig="/no-zig", library="first_byte_or", recheck=output)
        for no_z3 in (False, True):
            report = wasm.build(ROW, output, no_z3=no_z3, **options)
            self.assertEqual(report["executable_proof"]["functions"][0]["parameter_types"][0], "[u8]")
        self.source.write_text(re.sub(r"index<count &&(.*\n.*)data\[header\+index\*width\] else",
                                      r"index<count &&\1data[header] else", ROW.read_text()))
        self.assertNotEqual(self.source.read_text(), ROW.read_text())
        with self.assertRaises(verified.Failure):
            wasm.build(self.source, output, **options)


if __name__ == "__main__":
    unittest.main()
