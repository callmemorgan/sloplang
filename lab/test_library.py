"""Libraries built from checked Slop modules, and changes that must block publication."""

from hashlib import sha256
import json
import shutil
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import codeproof, contracts, elf_library, native_proof, test_policy as policy, test_verified as builds
from lab import test_wasm_proof as wasm, verified, x86_proof
from tools import library


STATUS = builds.EXAMPLES / "validated.slop"
FILTER = "pub fn selected(code:u32)->Bool ensures out==(500<=code<600) = code>=500 && code<600\n"
TYPED = wasm.TYPED.split("fn main(")[0] + """
pub fn low(a b:u32)->u32 ensures out==(if a<b then a else b) = if a<b then a else b
pub fn scale(x:u32)->u32 ensures out==(x*3+5)%4294967296 = (x *% 3) +% 5
pub fn combine(a b c d e f:u32)->u32 ensures out==(a+b+c+d+e+f)%4294967296 = a +% b +% c +% d +% e +% f
pub fn previous(x:i8)->i8 ensures out==(if x==i8.min then i8.max else x-1) = x -% 1
pub fn promoted(x:u8)->usize ensures out==x = widen(x)
pub fn nega(x:i8)->i8 ensures out==(if x==i8.min then i8.min else -x) = 0 -% x
"""
EXPORTED = wasm.EXPORTS + ["low", "scale", "combine", "previous", "promoted", "nega"]


def unit(source=STATUS, subject="selected"):
    command = verified.command_for(builds.COMPILER, builds.ROOT, source, subject=subject)
    return verified.prove_unit(command, library=True)


def changed(raw, pos, value):
    return raw[:pos]+value+raw[pos+len(value):]


class LibraryPolicy(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def test_native_proof_export_is_read_only_and_comes_from_the_same_tree(self):
        args = verified.command_for(builds.COMPILER, builds.ROOT, STATUS, subject="selected")
        tree = verified.native([*args, "--proof-input"])
        actual = verified.native([*args, "--proof-library"])
        code = actual.pop("candidate_c")
        mapping = actual.pop("module_map")
        self.assertEqual(mapping["parts"][0][1], mapping["prefix"])
        self.assertEqual(mapping["parts"][-1][2], mapping["end"])
        self.assertEqual(mapping["end"], len(code.encode()))
        self.assertNotIn("int main(", code)
        self.assertEqual(tree, actual)
        self.assertTrue(unit()[0].startswith(code.encode()))
        for extra in (["--body", "false"], ["--against", tree["revision"]], ["--emit-c"],
                      ["--proof-unit"], ["--proof-input"], ["--preview"], ["--no-verify"]):
            run = subprocess.run([*args, "--proof-library", *extra], capture_output=True, timeout=10)
            self.assertEqual((run.returncode, run.stdout), (2, b""), extra)
        self.call("focus", "selected", "--file", STATUS, "--json", "--proof-library", status=2)
        self.call("lib", STATUS, "-o", self.output, status=2)
        self.call("lib", STATUS, "--export", "selected", "-o", self.output, "--no-verify", status=2)
        self.assertFalse(self.output.exists())

    def test_no_cc_on_weak_unsafe_or_ineligible_libraries(self):
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 93")
        self.output.write_bytes(b"previous")
        for source, code in ((FILTER.replace("code<600\n", "code<601\n"), "postcondition"),
                             (FILTER+"fn unused(n:u8)->u8 = n+1\n", "out_of_range"),
                             (FILTER+"pub fn other(n:u8)->u8 = n\n", "missing_contract"),
                             (FILTER+"pub fn other(n:u8)->u8 ensures out<=255 = n\n", "vacuous_postcondition"),
                             (FILTER+"fn broken(x:u8)->u8 requires x>255 = x\n", "empty_domain")):
            self.source.write_text(source)
            args = ["lib", self.source, "--json", "--export", "selected", "-o", self.output]
            with self.subTest(code=code):
                error = self.call(*args, status=1)
                self.assertEqual(json.loads(error.stderr)["code"], code)
        self.assertFalse((self.work/"invoked").exists())
        self.assertEqual(self.output.read_bytes(), b"previous")


@unittest.skipUnless(native_proof.supported(64), "native library proof required")
class LibraryBuilds(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def build(self, source=STATUS, names=("selected",), **opts):
        return library.build(source, names, output=self.output, compiler=builds.COMPILER, **opts)

    def denied(self, data, spec, code="code_format"):
        with self.assertRaises(verified.Failure) as caught:
            x86_proof.validate(data, spec)
        error = caught.exception.fields
        self.assertEqual(error["code"], code, error)
        return error

    def test_command_rechecks_every_supplied_export_without_loading_any_code(self):
        args = ("lib", STATUS, "--export", "selected", "--json")
        report = json.loads(self.call(*args, "-o", self.output).stdout)
        self.assertEqual((report["proved"], report["verification"], report["artifact"]),
                         ("selected", "source", "shared_library"))
        self.assertEqual(len(report["functions"]), 4)
        item, = report["executable_proof"]["functions"]
        self.assertEqual((item["symbol"], item["parameter_types"], item["result_type"]),
                         ("slop_export_selected", ["u32"], "Bool"))
        self.assertEqual(report["executable_sha256"], sha256(self.output.read_bytes()).hexdigest())
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 80")
        saved = json.loads(self.call(*args, "--recheck", self.output).stdout)
        self.assertEqual(report["executable_proof"], saved["executable_proof"])
        self.assertEqual(saved["rechecked"], str(self.output))
        self.assertNotIn("c_sha256", saved)
        self.source.write_text(FILTER.replace("600", "599"))
        bad = self.call("lib", self.source, "--export", "selected", "--recheck", self.output, "--json", status=1)
        error = json.loads(bad.stderr)
        self.assertEqual((error["code"], error["inputs"]), ("code_mismatch", {"code":599}))
        self.assertFalse((self.work/"invoked").exists())

    def test_headers_in_the_current_directory_are_never_compiled(self):
        args = ("lib", STATUS, "--export", "selected", "-o", self.output)
        self.call(*args)
        clean = self.output.read_bytes()
        for name in ("system.h", "runtime.h", "integers.h"):
            (self.work/name).write_text("#error wrong header\n")
        self.call(*args)
        self.assertEqual(self.output.read_bytes(), clean)

    def test_c_caller_uses_a_function_proved_across_modules(self):
        self.build()
        main = self.work/"caller.c"
        main.write_text("""#include <stdint.h>
extern uint32_t slop_export_selected(uint32_t);
int main(void) {
    for (uint32_t n=0; n<=65535; n++) {
        if (slop_export_selected(n) != (500 <= n && n < 600)) return 1;
        if (slop_export_selected(UINT32_MAX-n)) return 2;
    }
    return 0;
}
""")
        path = self.work/"host"
        subprocess.run(["cc", "-O2", main, self.output, "-o", path], check=True, timeout=10)
        subprocess.run([path], timeout=10, check=True)

    def test_typed_calls_and_raw_word_edges(self):
        self.source.write_text(TYPED)
        for cc in ("cc", "clang"):
            if not shutil.which(cc):
                continue
            with self.subTest(compiler=cc):
                report = self.build(self.source, EXPORTED, cc=cc)
                rows = report["executable_proof"]["functions"]
                self.assertEqual([row["name"] for row in rows], EXPORTED)
                # Each subprocess loads only our own compiled test fixture.
                subprocess.run([sys.executable, "-c", """
from ctypes import CDLL,c_uint32,c_uint64
import sys
lib=CDLL(sys.argv[1])
def f(name, n=1, arg=c_uint32, result=c_uint32):
    fn=getattr(lib, "slop_export_"+name)
    fn.argtypes=[arg]*n
    fn.restype=result
    return fn
succ,signed,flag,quarter,tail,tiny,previous,negate,scale,sat=[f(name) for name in
    ("next","signed","flag","quarter","tail","tiny","previous","nega","scale","sat")]
promote=f("promoted", result=c_uint64)
warm=f("warm",arg=c_uint64)
diff=f("diff",2,c_uint64,c_uint64)
low,combine=f("low",2),f("combine",6)
for n in range(-32768,32768):
    assert succ(n)==(n+1)&255 and tiny(n)==min(n&65535,7)
    assert signed(n)==((n+128)%256-128)&0xffffffff
    assert previous(n)==((n+127)%256-128)&0xffffffff
    assert negate(n)==((-n+128)%256-128)&0xffffffff
    assert quarter(n)==int(n/4)&0xffffffff and tail(n)==(n-int(n/10)*10)&0xffffffff
    assert flag(n)==(n==0) and promote(n)==n&255
for n in (0,1,127,128,65535,2**31-1,2**31,2**32-1):
    assert scale(n)==(n*3+5)&0xffffffff
    assert sat(n)==(n if n==2**31-1 else (n+1)&0xffffffff)
    assert combine(n,1,2,3,4,5)==(n+15)&0xffffffff
    assert low(n,2**31)==min(n,2**31)
for a in (0,1,999999,1000000,2**63-1,2**63,2**64-6,2**64-5,2**64-1):
    assert warm(a)==(-5<=(a if a<2**63 else a-2**64)<1000000)
    for b in (0,2**63,2**64-1):
        assert diff(a,b)==abs(a-b)
""", self.output], timeout=20, check=True)

    def test_nonpublic_exports_and_unsupported_boundaries(self):
        for source in (FILTER.replace("pub ", ""), FILTER.replace("ensures", "requires code>0 ensures"),
                       "pub fn selected(in data:[u16])->usize ensures out==data.len = data.len" if native_proof.apple_arm64() else
                       "pub fn selected(data:Bytes)->usize ensures out==data.len = data.len",
                       "pub fn selected(a b c d e f g:u8)->u8 ensures out==g = g",
                       'pub fn selected(n:u8)->u8 ensures stdout=="x" ensures out==n = {print_bytes("x")\n n}'):
            self.source.write_text(source)
            with self.subTest(source=source), self.assertRaises(verified.Failure) as caught:
                self.build(self.source)
            self.assertEqual(caught.exception.fields["code"], "code_export")
            if "requires" in source:
                self.assertIn("selected has a precondition, but nothing makes an outside caller respect it",
                              str(caught.exception))
        for names in (["selected", "selected"], ["selected", "parse_status"], ["selected", "missing"],
                      ["selected", "not-a-symbol"], ["selected", "main"]):
            with self.assertRaises(verified.Failure) as issue:
                self.build(names=names)
            self.assertEqual(issue.exception.fields["code"], "code_export")

    @unittest.skipUnless(native_proof.linux_x86_64(), "ELF required")
    def test_reject_mapping_and_symbol_table_changes(self):
        self.build()
        spec = codeproof.library_profile(unit()[2], ["selected"])
        data = self.output.read_bytes()
        end, lookup, symbols, strings, _ = elf_library.layout(data)
        base = (end+4095) & ~4095
        for pos in (0, 5, 16, 18, 24, 32, 48, 56, 64, 68, 88, 96, 104, 120, 124,
                    176, 180, 232, 236, lookup+4, symbols, symbols+24, symbols+28,
                    symbols+29, symbols+30, symbols+32, symbols+40, strings, strings+1):
            with self.subTest(pos=pos):
                self.denied(changed(data, pos, bytes([data[pos]^4])), spec)
        for n in (1, 7, 12, 17, 23, 25, 26, 0x6ffffef5):
            self.denied(changed(data, base, struct.pack("<Q", n)), spec)
        buckets, count = struct.unpack_from("<II", data, lookup)
        chain = lookup+8+4*buckets
        self.assertEqual(count, 2)
        self.denied(changed(data, chain+4, struct.pack("<I",1)), spec)
        self.denied(changed(data, lookup+8, bytes(buckets*4)), spec)
        for n in (0, 40, elf_library.START-1, end-1, base+16):
            self.denied(data[:n], spec)
        self.denied(data+bytes(native_proof.MAX_SIZE), spec)

    @unittest.skipUnless(native_proof.linux_x86_64(), "ELF required")
    def test_section_headers_cannot_show_a_linker_another_library(self):
        # "cc caller.c ./filter.so" follows these headers. The loader never reads them.
        self.build()
        spec = codeproof.library_profile(unit()[2], ["selected"])
        data = self.output.read_bytes()
        start, = struct.unpack_from("<Q", data, 40)
        rows = [list(row) for row in elf_library.SECTION.iter_unpack(data[start:start+7*64])]
        self.assertEqual(rows[5][1], 6)

        def linked(extra, rows):
            raw = data+extra
            table = b"".join(elf_library.SECTION.pack(*row) for row in rows)
            return changed(raw, 40, struct.pack("<Q", len(raw)))+table

        x86_proof.validate(linked(b"", rows), spec)
        # A name for the library makes the caller load that file instead.
        renamed = [row.copy() for row in rows]
        strings = data[rows[3][4]:rows[3][4]+rows[3][5]]+b"./other.so\0"
        entries = data[rows[5][4]:rows[5][4]+80]+struct.pack("<4Q", 14, rows[3][5], 0, 0)
        renamed[3][4:6] = len(data), len(strings)
        renamed[5][4:6] = len(data)+len(strings), len(entries)
        fake = linked(strings+entries, renamed)
        self.denied(fake, spec)
        main, path = self.work/"caller.c", self.work/"host"
        main.write_text("extern unsigned slop_export_selected(unsigned);\n"
                        "int main(void) { return slop_export_selected(1); }\n")
        self.output.write_bytes(fake)
        subprocess.run(["cc", main, self.output, "-o", path], check=True, timeout=10)
        self.assertIn(b"./other.so", path.read_bytes())
        # GCC takes bytecode sections as source code to compile into the caller.
        names = data[rows[6][4]:rows[6][4]+rows[6][5]]+b".gnu.lto_.main\0"
        extra = [row.copy() for row in rows]
        extra[6][4:6] = len(data), len(names)
        bytecode = [rows[6][5], 1, 0, 0, len(data), 8, 0, 0, 1, 0]
        fake = changed(linked(names, [*extra, bytecode]), 60, struct.pack("<H", 8))
        self.denied(fake, spec)
        for i, row in enumerate(rows):
            for j in range(len(row)):
                # Alignment, the length of the code and the place of the names can vary.
                if j != 8 and (i, j) not in ((4, 5), (6, 4), (6, 5)):
                    with self.subTest(section=i, field=j):
                        bad = [r.copy() for r in rows]
                        bad[i][j] += 1 << 20
                        self.denied(linked(b"", bad), spec)

    def test_changed_binary_or_source_never_replaces_a_good_library(self):
        self.source.write_text(FILTER)
        self.build(self.source)
        original = self.output.read_bytes()
        library_path = self.work/"fixture"
        args = ("lib", self.source, "--export", "selected", "--json", "-o", self.output)
        self.env["CC"] = self.script("wrong", 'cat >/dev/null\nfor last do :; done\ncp fixture "$last"')
        library_path.write_bytes(b"not a shared object")
        self.assertEqual(json.loads(self.call(*args, status=1).stderr)["code"], "code_format")
        library_path.write_bytes(original)
        self.source.write_text(FILTER.replace("600","599"))
        failure = self.call(*args, status=1)
        self.assertEqual(json.loads(failure.stderr)["inputs"], {"code":599})
        self.assertEqual(self.output.read_bytes(), original)
        self.source.write_text(FILTER)
        self.env["CC"] = self.script("stale", 'cc "$@"\necho >> "my main.slop"')
        self.assertEqual(json.loads(self.call(*args,status=1).stderr)["code"], "stale_context")
        self.assertEqual(self.output.read_bytes(), original)
        self.assertFalse(list(self.work.glob(".slop-lib-*")))

    def test_aliases_and_files_changed_while_checking(self):
        self.source.write_text(FILTER)
        self.output.hardlink_to(self.source)
        with self.assertRaises(verified.Failure) as issue:
            self.build(self.source)
        self.assertEqual(issue.exception.fields["code"], "source_output")
        self.output.unlink()
        self.build(self.source)
        from lab import arm64_proof
        checker = arm64_proof if native_proof.apple_arm64() else x86_proof
        real = checker.validate

        def change(data, spec, **kwargs):
            proof = real(data, spec, **kwargs)
            self.output.write_bytes(data+b"extra")
            return proof

        with patch.object(checker, "validate", change), self.assertRaises(verified.Failure) as failure:
            library.build(self.source, ["selected"], compiler=builds.COMPILER, recheck=self.output)
        self.assertEqual(failure.exception.fields["code"], "stale_context")


class Instructions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = codeproof.library_profile(unit()[2], ["selected"])

    def test_changed_immediate_is_a_real_input_not_a_format_error(self):
        # Both sequences were generated for the same classifier. A changed
        # upper bound excludes exactly 599 from the range.
        for code in ("81 ef f4 01 00 00 31 c0 83 ff 63 0f 96 c0 c3",
                     "81 c7 0c fe ff ff 31 c0 83 ff 64 0f 92 c0 c3"):
            raw = bytes.fromhex(code)
            proof = codeproof.Obligation(self.spec, "selected")
            x86_proof.Machine(proof, raw).verify()
            altered = changed(raw, 10, bytes([raw[10]-1]))
            with self.assertRaises(verified.Failure) as error:
                x86_proof.Machine(proof, altered).verify()
            self.assertEqual(error.exception.fields["code"], "code_mismatch")
            self.assertEqual(error.exception.fields["inputs"], {"code":599})
            self.assertFalse(error.exception.fields["outcome"]["out"])

    def test_no_memory_stack_calls_unknown_flags_or_unspecified_inputs(self):
        for code in ("", "31 c0", "31 c0 c3 90", "8b 07 c3", "89 07 c3", "0f 05", "ff d0 c3", "eb 00 c3",
                     "89 fb 31 c0 c3", "89 fc 31 c0 c3", "50 58 c3", "48 89 f8 c3", "89 f0 c3",
                     "0f 94 c0 c3", "0f 94 c0 0f b6 c0 c3", "85 ff 0f 94 c0 c3", "31 c0 0f 9a c0 c3",
                     "8d 05 00 00 00 00 c3", "31 c0 0f be c7 c3", "31 c0 c1 e0 02 0f 90 c0 c3",
                     "31 c0 0f af c7 0f 94 c0 c3", "31 c0 " * 129 + "c3"):
            with self.subTest(code=code), self.assertRaises(verified.Failure) as error:
                x86_proof.Machine(codeproof.Obligation(self.spec, "selected"), bytes.fromhex(code)).verify()
            self.assertEqual(error.exception.fields["code"], "code_format")

    def test_z3_stops_at_its_memory_limit(self):
        # Without names for large products and without a limit, these forty squares take many gigabytes.
        with patch.object(contracts, "MEMORY", 256):
            spec = codeproof.library_profile(unit()[2], ["selected"])
        self.addCleanup(z3.set_param, "memory_max_size", contracts.MEMORY)
        self.assertEqual(z3.get_param("memory_max_size"), "256")
        raw = bytes.fromhex("0f af ff "*40 + "89 f8 21 f8 c3")
        image = elf_library.Function(raw, 0, len(raw), ())
        with (patch.object(elf_library, "functions", return_value={"selected": image}),
              patch.object(contracts, "FACTORS", 1 << 64), self.assertRaises(verified.Failure) as error):
            x86_proof.validate(raw, spec)
        self.assertEqual((error.exception.fields["code"], str(error.exception)),
                         ("code_unknown", "could not decide a native function obligation. Z3 ran out of memory"))

    def test_both_conditional_paths_and_their_join_are_checked(self):
        # Compare against zero, default to n and set the output to 1
        # only on the nonzero path. This also checks the long form of je.
        for skip in ("74 05", "0f 84 05 00 00 00"):
            data = bytes.fromhex(f"89 f8 85 ff {skip} b8 01 00 00 00 c3")
            for n in (0, 7, 1 << 31):
                proof = wasm.Concrete((32,), 32, (n,))
                x86_proof.Machine(proof, data).verify()
                self.assertEqual(proof.answer, str(int(bool(n))))
        for altered in ("74 fe", "74 06", "74 04", "0f 84 ff ff ff ff"):
            # Back edge, off the end, or inside the immediate of mov.
            data = bytes.fromhex(f"89 f8 85 ff {altered} b8 01 00 00 00 c3")
            with self.assertRaises(verified.Failure) as issue:
                x86_proof.Machine(wasm.Concrete((32,), 32, (2,)), data).verify()
            self.assertEqual(issue.exception.fields["code"], "code_format")
        # The last byte of the immediate looks like a valid ret instruction.
        with self.assertRaisesRegex(verified.Failure, "overlapping instructions"):
            x86_proof.Machine(wasm.Concrete((32,), 32, (0,)),
                              bytes.fromhex("89 f8 85 ff 74 04 b8 01 00 00 c3 c3")).verify()
        # Although the zero path is unreachable here, a bad instruction
        # there must still fail structural validation.
        with self.assertRaises(verified.Failure):
            x86_proof.Machine(wasm.Concrete((32,), 32, (2,)),
                              bytes.fromhex("31 c0 85 ff 74 01 c3 0f 05 c3")).verify()
        # Both paths end in valid returns, but one selects the wrong value.
        proof = codeproof.Obligation(self.spec, "selected")
        branch = bytes.fromhex("31 c0 85 ff 74 06 b8 01 00 00 00 c3 c3")
        with self.assertRaises(verified.Failure) as issue:
            x86_proof.Machine(proof, branch).verify()
        self.assertEqual(issue.exception.fields["code"], "code_mismatch")

    def test_signed_and_unsigned_condition_codes_over_all_word_values(self):
        # Compare the machine's flags against mathematical relations. A
        # subtraction can wrap even when the signed comparison is true.
        for width, compare in ((8,"40 38 f7"), (16,"66 39 f7"), (32,"39 f7"), (64,"48 39 f7")):
            modulus = 1 << width
            half = modulus // 2
            x, y = z3.Ints("left right")
            a = (x+half) % modulus-half
            b = (y+half) % modulus-half
            conditions = {0:z3.Or(a-b < -half, a-b >= half), 2:x < y, 4:x == y, 6:x <= y,
                          8:(x-y) % modulus >= half, 12:a < b, 14:a <= b}
            for mask, condition in conditions.items():
                for invert in (0,1):
                    probe = wasm.Concrete((width, width), 32, ())
                    probe.raw = (x, y)
                    results = []
                    probe.finish = results.append
                    op = bytes.fromhex("31 c0 "+compare+" 0f") + bytes([0x90+mask+invert, 0xc0, 0xc3])
                    x86_proof.Machine(probe, op).verify()
                    solver = z3.SolverFor("QF_LIA")
                    solver.set(**codeproof.OPTIONS)
                    expected = z3.If(condition, 1-invert, invert)
                    solver.add(0 <= x, x < modulus, 0 <= y, y < modulus, results[0] != expected)
                    self.assertEqual(solver.check(), z3.unsat, (width, mask, invert))
