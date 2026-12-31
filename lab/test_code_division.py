"""Guarded division, partial registers, branches and traps in finished code."""

import json
import shutil
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import codeproof, native_proof, test_byte_contracts as binary, test_policy as policy, test_verified as builds
from lab import test_wasm_proof as fixtures, verified, wasm_binary, wasm_proof, x86_proof
from tools import library, wasm


DIVIDE = builds.EXAMPLES / "divide_or.slop"
NAMES = ("ratio", "left", "quotient", "remainder")


def arithmetic(bits):
    low = 1 << (bits-1)
    return f"""pub fn ratio(n d:u{bits})->u{bits}
 ensures out==(if d==0 then 0 else n/d)
= if d==0 then 0 else n/d
pub fn left(n d:u{bits})->u{bits}
 ensures out==(if d==0 then n else n%d)
= if d==0 then n else n%d
pub fn quotient(n d:i{bits})->i{bits}
 ensures out==(if d==0 || (n==i{bits}.min && d== -1) then 0 else trunc_div(n,d))
= if d==0 || (n== -{low} && d== -1) then 0 else n/d
pub fn remainder(n d:i{bits})->i{bits}
 ensures out==(if d==0 || (n==i{bits}.min && d== -1) then 0 else trunc_rem(n,d))
= if d==0 || (n== -{low} && d== -1) then 0 else n%d
fn main()->usize ensures out==0 = if quotient(-17,5)== -3 then 0 else 1
"""


class DivisionGuards:
    setUp = builds.VerifiedBuild.setUp

    def spec(self, bits=32):
        self.source.write_text(arithmetic(bits))
        return codeproof.profile(fixtures.source_program(self.source), NAMES)

    def test_missing_x86_guard_reports_the_faulting_dividend_and_divisor(self):
        spec = self.spec()
        for name, tail in (("quotient", ""), ("remainder", "89 d0")):
            divide = bytes.fromhex("89 f8 99 f7 fe "+tail+" c3")
            proof = codeproof.Obligation(spec, name)
            with self.assertRaises(verified.Failure) as first:
                x86_proof.Machine(proof, divide).verify()
            self.assertEqual(first.exception.fields["inputs"]["d"], 0)
            # Even if the quotient is discarded, idiv faults at MIN/-1.
            guarded = bytes.fromhex("85 f6 74") + bytes([len(divide)]) + divide + bytes.fromhex("31 c0 c3")
            with self.assertRaises(verified.Failure) as error:
                x86_proof.Machine(proof, guarded).verify()
            self.assertEqual(error.exception.fields["code"], "code_mismatch")
            self.assertEqual(error.exception.fields["inputs"], {"n":-(1<<31), "d":-1})

    def test_nonzero_high_word_can_overflow_div_and_flags_cannot_be_reused(self):
        spec = self.spec()
        # An upper word of 1 divided by 1 overflows the quotient even
        # though the divisor is nonzero and the low word fits in eax.
        for high, suffix, code in (("ba 01 00 00 00", "", "code_mismatch"),
                                   ("31 d2", "0f 94 c0", "code_format")):
            divide = bytes.fromhex("89 f8 "+high+" f7 f6 "+suffix+" c3")
            raw = bytes.fromhex("85 f6 74") + bytes([len(divide)]) + divide + bytes.fromhex("31 c0 c3")
            with self.assertRaises(verified.Failure) as error:
                x86_proof.Machine(codeproof.Obligation(spec, "ratio"), raw).verify()
            self.assertEqual(error.exception.fields["code"], code)
            if code == "code_mismatch":
                self.assertEqual(error.exception.fields["inputs"]["d"], 1)

    def test_unreachable_native_traps_must_be_proved(self):
        # The second jump tests the same flags. Only the opposite test
        # can make the explicit ud2 reachable.
        spec = self.spec()
        for jump in ("74", "75"):
            raw = bytes.fromhex(f"31 c0 85 f6 74 08 {jump} 07 89 f8 31 d2 f7 f6 c3 0f 0b")
            engine = x86_proof.Machine(codeproof.Obligation(spec, "ratio"), raw)
            if jump == "74":
                engine.verify()
            else:
                with self.assertRaisesRegex(verified.Failure, "native trap"):
                    engine.verify()

    def test_byte_quotient_and_high_byte_remainder(self):
        spec = self.spec(8)
        for name in ("ratio", "left"):
            first = "31 c0" if name == "ratio" else "89 f8"
            result = "c0" if name == "ratio" else "c4"
            raw = bytes.fromhex(first+" 40 84 f6 74 0a 40 0f b6 c7 40 f6 f6 0f b6 "+result+" 0f b6 c0 c3")
            x86_proof.Machine(codeproof.Obligation(spec, name), raw).verify()
            mutated = raw.replace(bytes.fromhex("0f b6 "+result+" 0f"), bytes.fromhex(
                "0f b6 "+("c4" if result=="c0" else "c0")+" 0f"))
            with self.assertRaises(verified.Failure) as error:
                x86_proof.Machine(codeproof.Obligation(spec, name), mutated).verify()
            self.assertEqual(error.exception.fields["code"], "code_mismatch")

    def test_wasm_branch_guard_and_remainder_trap_difference(self):
        spec = self.spec()
        # block; if d != 0 jump to end; return 0; end; divide.
        guard = bytes.fromhex("02 40 20 01 0d 00 41 00 0f 0b")
        operands = bytes.fromhex("20 00 20 01")
        for name, op in (("ratio",0x6e), ("quotient",0x6d), ("remainder",0x6f)):
            divide = operands+bytes([op, 0x0b])
            proof = codeproof.Obligation(spec, name)
            with self.assertRaises(verified.Failure) as error:
                wasm_proof.body(proof, b"\x00"+divide, False)
            self.assertEqual(error.exception.fields["inputs"]["d"], 0)
            if name == "quotient":
                with self.assertRaises(verified.Failure) as error:
                    wasm_proof.body(proof, b"\x00"+guard+divide, False)
                self.assertEqual(error.exception.fields["inputs"], {"n":-(1<<31), "d":-1})
            else:
                # rem_s is defined and zero for the signed minimum and -1.
                wasm_proof.body(proof, b"\x00"+guard+divide, False)

    def test_wasm_if_else_and_nested_block_merges(self):
        spec = self.spec()
        # Both sides of if write to the same local.
        body = "20 01 04 40 20 00 20 01 6e 21 00 05 41 00 21 00 0b 20 00"
        # A branch targets the outer label, bypassing the divide. The
        # nonzero path uses the inner label first and updates the same local.
        nested = "02 40 02 40 20 01 0d 00 41 00 21 00 0c 01 0b 20 00 20 01 6e 21 00 0c 00 0b 20 00"
        for text in (body, nested):
            raw = bytes.fromhex("00 "+text+" 0b")
            wasm_proof.body(codeproof.Obligation(spec, "ratio"), raw, False)
            with self.assertRaises(verified.Failure) as issue:
                wasm_proof.body(codeproof.Obligation(spec, "ratio"), raw.replace(b"\x6e", b"\x70"), False)
            self.assertEqual(issue.exception.fields["code"], "code_mismatch")
        # The false branch would trap for d==0. An incorrectly merged
        # guard that only followed the true branch would miss that case.
        bad = bytes.fromhex("00 "+body.replace("05 41 00 21 00", "05 00")+" 0b")
        with self.assertRaises(verified.Failure) as issue:
            wasm_proof.body(codeproof.Obligation(spec, "ratio"), bad, False)
        self.assertEqual(issue.exception.fields["inputs"]["d"], 0)

    def test_select_does_not_guard_a_divide_and_all_paths_must_return(self):
        spec = self.spec()
        # select(d, n/d, 0) still evaluates n/d for zero.
        body = bytes.fromhex("00 20 00 20 01 6e 41 00 20 01 1b 0b")
        proof = codeproof.Obligation(spec, "ratio")
        with self.assertRaises(verified.Failure) as issue:
            wasm_proof.body(proof, body, False)
        self.assertEqual(issue.exception.fields["inputs"]["d"], 0)
        with self.assertRaises(verified.Failure) as issue:
            codeproof.finish_paths(proof, [(proof.raw[1] != 0, proof.raw[0] / proof.raw[1])])
        self.assertEqual(issue.exception.fields["inputs"]["d"], 0)

    def test_reject_invalid_targets_block_types_and_stacks(self):
        spec = self.spec()
        for text in ("03 40 0b", "02 7f 41 01 0b", "05", "0c 00", "02 40 0c 01 0b", "02 40 0d 00 0b",
                     "41 00 02 40 0b", "02 40 41 00 0b", "02 40 41 00 0c 00 0b",
                     "41 01 04 40 05 05 0b", "41 01 0f 01", "02 40 "*(wasm_proof.MAX_DEPTH+1),
                     "02 40 "+"41 00 0d 00 "*(wasm_proof.MAX_EDGES+1)+"0b"):
            with self.subTest(text=text[:60]), self.assertRaises(wasm_binary.Invalid):
                wasm_proof.body(codeproof.Obligation(spec, "ratio"), bytes.fromhex("00 "+text+" 0b"), False)


class GuardChecks(DivisionGuards, unittest.TestCase):
    def test_partial_register_write_cannot_hide_or_invent_bits(self):
        proof = codeproof.Obligation(self.spec(), "ratio")
        machine = x86_proof.Machine(proof, b"")
        machine.put(0, 32, z3.IntVal(0xffffeecc))
        machine.put(4, 8, z3.IntVal(0xdd))  # high byte ah
        self.assertEqual(z3.simplify(machine.get(0, 64)).as_long(), 0xffffddcc)
        machine.put(0, 16, z3.IntVal(0x2387))
        self.assertEqual(z3.simplify(machine.get(0, 32)).as_long(), 0xffff2387)
        self.assertEqual(z3.simplify(machine.get(4, 8)).as_long(), 0x23)
        machine.put(1, 16, z3.IntVal(42))
        with self.assertRaisesRegex(verified.Failure, "unspecified register bits"):
            machine.get(1, 32)

    def test_argument_replacement_needs_a_proof_of_equality(self):
        proof = codeproof.Obligation(self.spec(8), "quotient")
        original = proof.inputs["n"]
        same = original+1-1
        self.assertTrue(proof.operand(same).eq(original))
        other = original+1
        self.assertTrue(proof.operand(other).eq(other))
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertTrue(proof.operand(same).eq(same))
            with self.assertRaises(verified.Failure) as inconclusive:
                proof.finish(same)
            self.assertEqual(inconclusive.exception.fields["code"], "code_unknown")


def vectors(bits):
    """All byte pairs and wider word boundaries, including noncanonical arguments."""
    size = 1 << bits
    half = size//2
    abi = 1 << max(32, bits)
    edges = {0, 1, 2, 3, 7, half-1, half, half+1, size-2, size-1, abi-1, abi-3, 1 << 31}
    if bits == 64:
        edges.update((2**32-1, 2**32, 2**32+1, 2**63+2**32))
    if bits == 8:
        edges.update(range(256))
    for a in sorted(edges):
        for b in sorted(edges):
            n, d = a % size, b % size
            x, y = (n+half) % size-half, (d+half) % size-half
            uq, ur = divmod(n, d) if d else (0, n)
            q = r = 0
            if y and (x, y) != (-half, -1):
                q, r = divmod(abs(x), abs(y))
                q = -q if (x < 0) != (y < 0) else q
                r = -r if x < 0 else r
            yield struct.pack("<6Q", a, b, uq, ur, q % abi, r % abi)


class LinkedDivision(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call

    @unittest.skipUnless(native_proof.supported(64), "native code proof required")
    def test_linked_libraries_across_widths(self):
        for bits in (8, 16, 32, 64):
            self.source.write_text(arithmetic(bits))
            fixtures_ = b"".join(vectors(bits))
            for cc in ("cc", "clang"):
                if not shutil.which(cc):
                    continue
                with self.subTest(cc=cc, bits=bits):
                    result = library.build(self.source, NAMES, compiler=builds.COMPILER, output=self.output, cc=cc)
                    rows = result["executable_proof"]["functions"]
                    self.assertEqual([row["name"] for row in rows], list(NAMES))
                    # Load only the libraries just built by this test.
                    subprocess.run([sys.executable, "-c", """
import ctypes as c, struct, sys
library = c.CDLL(sys.argv[1])
word = c.c_uint64 if sys.argv[2] == "64" else c.c_uint32
functions = [getattr(library, "slop_export_"+name) for name in sys.argv[3:]]
for fn in functions:
    fn.argtypes, fn.restype = [word, word], word
for a, b, *expected in struct.iter_unpack("<6Q", sys.stdin.buffer.read()):
    actual = [fn(a,b) for fn in functions]
    if actual != expected:
        raise ValueError((a,b,expected,actual))
""", self.output, str(bits), *NAMES], check=True, input=fixtures_, timeout=20)

    @unittest.skipUnless(binary.ZIG and binary.NODE, "Zig and Node required")
    def test_linked_webassembly_across_widths(self):
        for bits in (8, 16, 32, 64):
            with self.subTest(bits=bits):
                self.source.write_text(arithmetic(bits))
                result = wasm.build(self.source, self.output, root=None, compiler=builds.COMPILER,
                                    zig=binary.ZIG, exports=NAMES)
                proof = result["executable_proof"]
                self.assertEqual([row["name"] for row in proof["functions"]], ["_start", *NAMES])
                subprocess.run([binary.NODE, "-e", """
const fs = require("node:fs"), assert = require("node:assert/strict")
const code = new WebAssembly.Module(fs.readFileSync(process.argv[1]))
const f = new WebAssembly.Instance(code).exports
f._start()
const data = fs.readFileSync(0), width = Math.max(32,Number(process.argv[2]))
const input = width===64 ? BigInt : Number
const functions = process.argv.slice(3).map(name=>f[name])
for (let p=0;p<data.length;p+=48) {
    const a = input(data.readBigUInt64LE(p)), b = input(data.readBigUInt64LE(p+8))
    functions.forEach((fn,i)=> {
        const actual = BigInt.asUintN(width,BigInt(fn(a,b)))
        assert.equal(actual,data.readBigUInt64LE(p+16+i*8))
    })
}
""", self.output, str(bits), *NAMES], input=b"".join(vectors(bits)), timeout=20, check=True)

    @unittest.skipUnless(native_proof.supported(64), "native code proof required")
    def test_recheck_detects_a_changed_fallback(self):
        args = ("--json", "--export", "divide_or")
        self.call("lib", DIVIDE, *args, "-o", self.output)
        self.source.write_text(DIVIDE.read_text().replace("then fallback", "then 7"))
        result = self.call("lib", self.source, *args, "--recheck", self.output, status=1)
        error = json.loads(result.stderr)
        self.assertEqual(error["code"], "code_mismatch")
        case = error["inputs"]
        self.assertTrue(case["d"] == 0 or (case["n"],case["d"]) == (-2**31,-1))
        self.assertNotEqual(case["fallback"], 7)
