"""Libraries built from checked Slop modules, and changes that must block publication."""

from ctypes import CDLL
import gc
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import arm64_proof, codeproof, contracts, elf_library, native_proof, test_policy as policy, test_verified as builds
from lab import riscv64_proof, test_wasm_proof as wasm, verified, x86_proof
from tools import library


STATUS = builds.EXAMPLES / "validated.slop"
SEARCH = builds.EXAMPLES / "byte_search.slop"
NAMES = ("peek", "locate", "lower_bound", "row_start", "first_line")
CALLER = r"""#include "bytes.h"
#include "bytes.h"
#include <string.h>

int main(int argc, char **argv) {
    (void)argv;
    uint8_t data[] = "aaabce";
    uint8_t buffer[] = ".........";
    slop_bytes src = {data, 6};
    slop_mut_bytes dst = {buffer, 9};
    uint64_t a = (uintptr_t)src.data, b = (uintptr_t)dst.data;
    if (argc == 2) {
        slop_export_first_line(a, src.len, a + 1, 1);
        return 9;
    }
    if (slop_export_peek(a, 6, 0, 7) != 'a' || slop_export_peek(a, 6, UINT64_MAX, 7) != 7) return 1;
    if (slop_export_locate(a, 6, 'b') != 3 || slop_export_locate(a, 6, 'z') != 6) return 2;
    if (slop_export_lower_bound(a, 6, 'd') != 5) return 3;
    if (slop_export_row_start(a, 6, 0, 2, 3, 2, 77) != 'c') return 4;
    if (slop_export_row_start(a, 6, 0, 2, UINT64_MAX, 2, 77) != 77) return 5;
    data[3] = '\n';
    if (slop_export_first_line(a, src.len, b, dst.len) != 3 || memcmp(buffer, "aaa......", 9)) return 6;
    if (slop_export_first_line(a, 6, a, 0) != 3) return 7;
    if (slop_export_first_line(a, 3, a + 3, 2) != 3 || memcmp(data, "aaaaae", 6)) return 8;
    return 0;
}
"""
# The machine in each file format, and the signals that __builtin_trap can raise there.
TARGETS = {"linux-x86_64-sysv": (elf_library.X86_64, {signal.SIGILL}), "linux-arm64-elf": (elf_library.AARCH64, {signal.SIGTRAP}),
           "linux-riscv64-elf": (elf_library.RISCV64, {signal.SIGTRAP, signal.SIGILL})}
# Loops up to a number that a helper works out. A compiler can turn it into an address and test for that after the body.
LIMITS = """fn least(a b:usize)->usize ensures out==(if a<b then a else b) = if a<b then a else b
fn cap(n:u8)->u8 ensures out==(if n>100 then 100 else n) = if n>100 then 100 else n
pub fn fill(mut dst:[u8],most:usize,c:u8)->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==(if j<most then c else old(dst[j])))
= {
  let n=least(most,dst.len)
  for i in 0..n
    invariant all(0,dst.len,|j| dst[j]==(if j<i then c else old(dst[j]))) { dst.set(i,c) }
}
pub fn found(in src:[u8],most:usize,c:u8)->Bool
  ensures out==!all(0,if src.len<most then src.len else most,|j| src[j]!=c)
= {
  let n=least(src.len,most)
  let mut seen=false
  for i in 0..n
    invariant seen==!all(0,i,|j| src[j]!=c) { if src[i]==c { seen=true } }
  seen
}
pub fn capped(mut dst:[u8],most:u8,c:u8)->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==(if j<most && j<100 && dst.len>=100 then c else old(dst[j])))
= {
  let n=cap(most)
  if dst.len>=100 {
    for i in 0..usize(n)
      invariant all(0,dst.len,|j| dst[j]==(if j<i then c else old(dst[j]))) { dst.set(i,c) }
  }
}
"""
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

    def test_header_option_in_completions_and_builds_only(self):
        for shell in ("bash", "zsh", "fish"):
            lines = self.call("completions", shell).stdout.splitlines()
            line, = (line for line in lines if b"--header" in line)
            self.assertIn(b"lib", line)
        args = ("lib", STATUS, "--export", "selected", "--header")
        self.call(*args, status=2)
        self.call(*args, self.output, "--recheck", self.output, status=2)
        self.assertFalse(self.output.exists())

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


@unittest.skipUnless(library.supported(64), "native library proof required")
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

    def test_compilers_with_strict_warnings(self):
        # Each library starts with a few lines that work around a compiler. They must not cause a warning.
        for cc in filter(shutil.which, ("cc", "clang")):
            with self.subTest(cc=cc):
                self.build(cc=f"{cc} -Wpedantic -Werror")

    def test_no_compiler_looks_up_cases_in_a_table(self):
        # GCC and Clang both like to, each with a flag of its own against it. The proof covers no data.
        cases = "".join(f"if kind=={i} then {n} else " for i, n in enumerate((7000000001, 100000000003, 31000000007, 5000000000011, 1200000009)))
        # Without a table, GCC picks one of two numbers by subtracting the carry flag and a register from that register.
        prices = "if size==0 then 7 else if size==1 then 100 else if size==2 then 31 else if size==3 then 5000 else 0"
        steps = "if n==0 then 1 else if n==1 then 2 else if n==2 then 3 else if n==3 then 4 else 0"
        self.source.write_text(f"""pub fn seed(kind:u8)->u64 !{{}} ensures out==({cases}0) = {cases}0
pub fn price(size:u8)->u32 !{{}} ensures out==({prices}) = {prices}
pub fn tier(n:u8)->u8 !{{}} ensures out==({steps}) = {steps}
pub fn near(code:u32)->u32 !{{}} ensures out==(if 10<=code<=12 then 5 else 1) = if code==10 || code==11 || code==12 then 5 else 1
""")
        for cc in filter(shutil.which, ("cc", "clang")):
            with self.subTest(cc=cc):
                self.build(self.source, ("seed", "price", "tier", "near"), cc=cc)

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
        header = self.work/"filter.h"
        self.call("lib", STATUS, "--export", "selected", "--header", header, "-o", self.output)
        self.assertIn(sha256(self.output.read_bytes()).hexdigest(), header.read_text())
        main = self.work/"caller.c"
        main.write_text("""#include "filter.h"
#include "filter.h"
_Static_assert(_Generic(&slop_export_selected, uint32_t (*)(uint32_t): 1, default: 0), "scalar ABI");
int main(void) {
    for (uint32_t n=0; n<=65535; n++) {
        if (slop_export_selected(n) != (500 <= n && n < 600)) return 1;
        if (slop_export_selected(UINT32_MAX-n)) return 2;
    }
    return 0;
}
""")
        path = self.work/"host"
        subprocess.run(["cc", "-std=c11", "-pedantic-errors", "-O2", main, self.output, "-o", path], check=True, timeout=10)
        subprocess.run([path], timeout=10, check=True)

    def test_header_destinations_and_failed_proofs_preserve_both_files(self):
        self.source.write_text(FILTER)
        header = self.work/"filter.h"
        self.output.write_bytes(b"old library")
        header.write_bytes(b"old header")
        alias, linked = self.work/"alias.h", self.work/"linked.h"
        alias.hardlink_to(self.output)
        linked.symlink_to(self.source)
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 93")
        args = ("lib", self.source, "--export", "selected", "-o", self.output, "--json", "--header")
        for path in (self.output, alias, linked, self.source, self.work/"new.slop",
                     self.work, self.work/"missing"/"filter.h"):
            with self.subTest(header=path):
                self.call(*args, path, status=2)
        self.assertFalse((self.work/"invoked").exists())
        self.assertEqual(self.source.read_text(), FILTER)
        self.env["CC"] = self.script("bad", 'for last do :; done\nprintf invalid > "$last"')
        self.assertEqual(json.loads(self.call(*args, header, status=1).stderr)["code"], "code_format")
        self.assertEqual((self.output.read_bytes(), header.read_bytes()), (b"old library", b"old header"))
        replace = os.replace

        def fail_header(src, dst):
            if dst == header:
                raise OSError("header rename failed")
            replace(src, dst)

        with patch.object(os, "replace", fail_header), self.assertRaisesRegex(OSError, "header rename failed"):
            self.build(header=header)
        self.assertEqual((self.output.read_bytes(), header.read_bytes()), (b"old library", b"old header"))
        self.assertFalse(list(self.work.glob(".slop-*")))

    def test_unit_result_and_writable_slice_header(self):
        from lab.test_wasm_writes import PUT

        # The eighth word is on the stack on x86-64 and in a register elsewhere.
        self.source.write_text(PUT + """
pub fn eighth(in src:[u8],a b c d e f:usize)->usize ensures out==f = f
""")
        self.build(self.source, ["put", "eighth"], header=self.work/"put.h", no_z3=True)
        caller, host = self.work/"put.c", self.work/"host"
        caller.write_text("""#include "put.h"
int main(void) {
    void (*put)(uint64_t, uint64_t, uint64_t) = slop_export_put;
    uint8_t data[] = {1, 2};
    put((uintptr_t)data, 2, 1);
    if (slop_export_eighth((uintptr_t)data, 2, 1, 2, 3, 4, 5, UINT64_MAX) != UINT64_MAX) return 2;
    return data[0] != 1 || data[1] != 0;
}
""")
        subprocess.run(["cc", "-std=c11", "-pedantic-errors", caller, self.output, "-o", host], check=True, timeout=10)
        subprocess.run([host], check=True, timeout=10)

    def test_two_loops_that_write_one_after_another(self):
        # Each loop needs facts of its own, also about the buffer that the other one fills.
        self.source.write_text("""fn wipe(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==0)
= {
  for i in 0..dst.len
    invariant all(0,dst.len,|j| dst[j]==(if j<i then 0 else old(dst[j]))) { dst.set(i,0) }
}
pub fn wipe_both(mut a b:[u8])->Unit !{state}
  ensures all(0,a.len,|i| a[i]==0) && all(0,b.len,|i| b[i]==0)
= {
  wipe(mut a)
  wipe(mut b)
}
""")
        proof = self.build(self.source, ["wipe_both"], no_z3=True)["executable_proof"]
        self.assertEqual(proof["functions"][0]["loops"], 2)

    def test_loops_up_to_a_computed_limit(self):
        self.source.write_text(LIMITS)
        for cc in filter(shutil.which, ("cc", "clang")):
            with self.subTest(cc=cc):
                rows = self.build(self.source, ("fill", "found", "capped"), cc=cc, no_z3=True)["executable_proof"]["functions"]
                self.assertEqual([row["loops"] for row in rows], [1, 1, 1])

    @unittest.skipUnless(sys.platform.startswith("linux"), "ELF required")
    def test_elf_slices_and_real_c_caller(self):
        self.check_search("cc", "linux-x86_64-sysv" if native_proof.linux_x86_64() else
                          "linux-riscv64-elf" if native_proof.linux_riscv64() else "linux-arm64-elf")

    @unittest.skipUnless(native_proof.linux_x86_64(), "Linux x86-64 required")
    def test_cross_compiled_elf_slices_and_offline_recheck(self):
        self.cross("aarch64", "linux-arm64-elf")

    @unittest.skipUnless(native_proof.linux_x86_64(), "Linux x86-64 required")
    def test_cross_compiled_riscv_slices_and_offline_recheck(self):
        self.cross("riscv64", "linux-riscv64-elf")

    def cross(self, name, target):
        cc = name+"-linux-gnu-gcc"
        if not shutil.which(cc):
            from tools.wasm import find_zig
            try:
                zig = os.fspath(find_zig())
            except ValueError:
                self.skipTest(f"Zig or {cc} required")
            # Zig needs -lc for target headers under -nostdlib. Link
            # only if used, since the ELF proof rejects dependencies.
            cc = shlex.join([zig, "cc", "-target", name+"-linux-gnu", "-Wl,--as-needed", "-lc"])
        qemu, libraries = f"qemu-{name}", Path(f"/usr/{name}-linux-gnu")
        # Other packages put their files there too. A program needs the loader of the C library.
        emulator = [qemu, "-L", libraries] if shutil.which(qemu) and any(libraries.glob("lib/ld-linux-*")) else None
        self.check_search(cc, target, emulator)
        if not emulator:
            self.skipTest(f"{qemu} and {libraries} required to run the C program")

    def check_search(self, cc, target, emulator=()):
        machine, signals = TARGETS[target]
        self.output = self.work/"last good.so"
        header, caller, host = (self.work/name for name in ("bytes.h", "caller.c", "caller"))
        self.env["CC"] = cc
        exports = [word for name in NAMES for word in ("--export", name)]
        args = ("lib", SEARCH, *exports, "--json")
        build = self.call(*args, "--header", header, "-o", self.output, timeout=240)
        data = self.output.read_bytes()
        self.assertIn(sha256(data).hexdigest(), header.read_text())
        checked = json.loads(build.stdout)["executable_proof"]
        self.assertEqual(checked["format"], target)
        self.env["CC"] = "/no-cc"
        saved = self.call(*args, "--no-z3", "--recheck", self.output, timeout=240)
        for proof in (checked, json.loads(saved.stdout)["executable_proof"]):
            rows = {row["name"]: row for row in proof["functions"]}
            self.assertEqual(tuple(rows), NAMES)
            self.assertEqual(rows["row_start"]["parameters"], [64]*6+[32])
            self.assertEqual(rows["first_line"]["writes"], 1)
            self.assertTrue(rows["lower_bound"]["precondition"])
            for name in ("locate", "lower_bound", "first_line"):
                self.assertEqual((rows[name]["loops"], rows[name]["result_check"]), (1, "unique_contract"))
        caller.write_text(CALLER)
        subprocess.run([*shlex.split(cc), "-std=c11", "-pedantic-errors", "-Werror", caller, self.output, "-o", host],
                       check=True, cwd=self.work, timeout=120)
        if emulator is not None:
            run = [*emulator, host]
            subprocess.run(run, check=True, cwd=self.work, timeout=10)
            trapped = subprocess.run([*run, "overlap"], capture_output=True, cwd=self.work, timeout=10)
            self.assertIn(-trapped.returncode, signals)

        # A contract that leaves the choice of match open cannot justify
        # this loop. Recheck the same library without recompiling it.
        shutil.copyfile(SEARCH.with_name("halves.slop"), self.work/"halves.slop")
        self.source.write_text(SEARCH.read_text().replace("&& all(0,out,|i| src[i]!=needle)", ""))
        bad = self.call("lib", self.source, *exports, "--recheck", self.output, "--json", status=1, timeout=90)
        self.assertEqual(json.loads(bad.stderr)["code"], "code_result")
        peek = elf_library.functions(data, NAMES)["peek"]
        for other, _ in TARGETS.values():
            if other != machine:
                with self.assertRaises(verified.Failure):
                    elf_library.functions(data, NAMES, machine=other)
        # An otherwise valid symbol must be within the linker's .text.
        table = native_proof.HEADER.unpack_from(data)[6]
        no_text = changed(data, table+4*elf_library.SECTION.size+32, bytes(8))
        with self.assertRaises(verified.Failure):
            elf_library.functions(no_text, NAMES)
        _, load, dynamic, _ = native_proof.SEGMENT.iter_unpack(data[native_proof.HEADER.size:elf_library.START])
        for got in range(load[2]+dynamic[5], load[2]+load[5], 8):
            with self.assertRaises(verified.Failure):
                elf_library.functions(changed(data, got, b"\x01"), NAMES)
        # HLT on x86-64, and numbers that no other processor accepts.
        pos = peek.start + (3 if machine == elf_library.AARCH64 else 0)
        self.output.write_bytes(changed(data, pos, b"\xf4" if machine == elf_library.X86_64 else b"\xff"))
        bad = self.call(*args, "--no-z3", "--recheck", self.output, status=1, timeout=90)
        self.assertEqual(json.loads(bad.stderr)["code"], "code_format")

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
                       "pub fn selected(in data:[u16])->usize ensures out==data.len = data.len",
                       "pub fn selected(in src:[u8],a b c d e f g:usize)->usize ensures out==g = g",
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
        for pos in range(64+32, elf_library.START, 56):
            self.denied(changed(data, pos, struct.pack("<Q", 2**64-1)), spec)  # The size of a segment.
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

    @unittest.skipUnless(sys.platform.startswith("linux"), "ELF required")
    def test_symbol_hash_drops_whatever_leaves_32_bits(self):
        # Adding the last letter of this name carries out of the top. Few names do that.
        names = ["hazardous_telephone", "left", "right"]
        self.source.write_text("".join(f"pub fn {name}(a:u32)->u32 ensures out==a = a\n" for name in names))
        self.assertEqual(elf_library.symbol_bucket(b"slop_export_hazardous_telephone", 1 << 28), 0x645)
        self.build(self.source, names)
        found = CDLL(os.fspath(self.output))
        for name in names:
            self.assertEqual(found["slop_export_"+name](7), 7)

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
        checker = x86_proof if native_proof.linux_x86_64() else riscv64_proof if native_proof.linux_riscv64() else arm64_proof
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

    def test_private_helper_and_mutated_read_bounds(self):
        profile = arm64_proof.library_profile(unit(builds.EXAMPLES/"peek.slop", "peek")[2], ["peek"])
        # CALL the private body just after RET. Trap on end overflow,
        # return zero for i >= len, otherwise load one byte.
        caller = bytes.fromhex("e8 01 00 00 00 c3")
        body = bytes.fromhex("48 89 f8 48 01 f0 72 0c 31 c0 48 39 f2 73 04 0f b6 04 17 c3 0f 0b")

        def check(data):
            fn = elf_library.Function(data, 0, len(caller), ((len(caller), len(data)),))
            with patch.object(elf_library, "functions", return_value={"peek": fn}):
                return x86_proof.validate(data, profile)["functions"][0]

        row = check(caller+body)
        self.assertEqual((row["calls"], row["reads"]), (1, 1))
        # JA instead of JAE reads a byte beyond the end.
        with self.assertRaisesRegex(verified.Failure, "read outside"):
            check(caller+changed(body, 13, b"\x77"))
        with self.assertRaisesRegex(verified.Failure, "invalid helper"):
            check(changed(caller, 1, b"\x02")+body)

    def test_saved_registers_and_stack_operands_are_not_slice_storage(self):
        profile = arm64_proof.library_profile(unit(SEARCH, "row_start")[2], ["row_start"])
        for encoded in ("48 8b 44 24 08", "8b 44 24 10", "89 7c 24 08", "53 8b 44 24 08",
                        "53 31 c0 c3", "53 5d", "53 53", "5b", "53 5b 89 d8"):
            with self.subTest(encoded=encoded), self.assertRaises(verified.Failure) as caught:
                proof = arm64_proof.Obligation(profile, "row_start")
                x86_proof.Machine(proof, bytes.fromhex(encoded+" c3")).verify()
            self.assertEqual(caught.exception.fields["code"], "code_format")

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
        # Release solver contexts from earlier loop proofs before lowering
        # Z3's process-wide limit for this one instruction sequence.
        gc.collect()
        self.addCleanup(z3.set_param, "memory_max_size", contracts.MEMORY)
        with patch.object(contracts, "MEMORY", 256):
            spec = codeproof.library_profile(unit()[2], ["selected"])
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
