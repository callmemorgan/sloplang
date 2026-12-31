"""RISC-V proofs on every host. Only a RISC-V machine or QEMU runs the libraries."""

from hashlib import sha256
import itertools
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import time
import unittest
from unittest.mock import patch

from lab import codeproof, elf_library, native_proof, riscv64_flow as flow, riscv64_proof
from lab import test_arm64_proof as apple, test_policy as policy, test_verified as builds, verified
from lab.arm64_proof import prove
from lab.test_byte_contracts import ZIG
from lab.test_library import LIMITS
from lab.test_riscv64_words import assemble, encode, execute, follows, signed
from lab.test_wasm_writes import CLEAR
from tools import library


SEARCH, NAMES = apple.SEARCH, apple.NAMES
spec, altered = apple.spec, apple.altered
# What GCC writes for these functions. Each one is checked with 32-bit
# instructions alone and with the 16-bit forms that a compiler would pick.
SELECTED = """
    addiw a0, a0, -500
    sltiu a0, a0, 100
    ret
"""
RETRIES = SELECTED.replace("ret", "slli a0, a0, 1\n ret")
DIVIDE = """
    beq a1, zero, done
    lui a5, 0x80000
    bne a0, a5, divide
    addi a5, a1, 1
    beq a5, zero, done
divide: divw a2, a0, a1
done: mv a0, a2
    ret
"""
PEEK = """
    add a4, a0, a1
    mv a5, a0
    bgeu a4, a0, fits
    ebreak
fits: li a0, 0
    bgeu a2, a1, done
    add a5, a5, a2
    lbu a0, 0(a5)
done: ret
"""
LOCATE = """
    add a4, a0, a1
    andi a2, a2, 255
    li a5, 0
    bgeu a4, a0, next
    ebreak
loop: add a4, a0, a5
    lbu a4, 0(a4)
    beq a4, a2, done
    addi a5, a5, 1
next: bne a1, a5, loop
done: mv a0, a5
    ret
"""
LINE = """
    add a7, a0, a1
    bgeu a7, a0, start
trap: ebreak
start: add a4, a2, a3
    bltu a4, a2, trap
    sltu a6, zero, a1
    sltu t1, zero, a3
    and a6, a6, t1
    sltu a4, a0, a4
    and a4, a4, a6
    li a5, 0
    beq a4, zero, next
    bltu a2, a7, trap
next: bne a1, a5, body
done: mv a0, a5
    ret
body: add a4, a0, a5
    lbu a4, 0(a4)
    addi a7, a4, -10
    addiw a6, a4, 0
    beq a7, zero, done
    addi a6, a6, -13
    beq a6, zero, done
    bgeu a5, a3, skip
    add a6, a2, a5
    sb a4, 0(a6)
skip: addi a5, a5, 1
    j next
"""
PUT = """
    add a5, a0, a1
    bgeu a5, a0, fits
trap: ebreak
fits: bgeu a2, a1, trap
    add a0, a0, a2
    sb zero, 0(a0)
    ret
"""


def cross_compilers():
    """This machine's own compilers on RISC-V. Elsewhere Zig, and GCC with GNU's linker if it is there."""
    if native_proof.linux_riscv64():
        return [cc for cc in ("cc", "clang") if shutil.which(cc)]
    found = [f"{ZIG} cc -target riscv64-linux-gnu -Wl,--as-needed -lc"] if ZIG else []
    return found+["riscv64-linux-gnu-gcc"]*bool(shutil.which("riscv64-linux-gnu-gcc"))


def without_short_instructions(cc):
    return cc+(" -mcpu=baseline_rv64-c-zca" if " cc " in cc else " -march=rv64g")


def without_products(cc):
    return cc+(" -mcpu=baseline_rv64-m-zmmul" if " cc " in cc else " -march=rv64iafdc")


def image(functions, *helpers, gnu=False, flags=5):
    """The file that LLD writes around these bodies, or GNU ld. The reader has no part in this."""
    local, page, unit = 1+gnu, 4096, 2 if flags & 1 else 4
    count = local+len(functions)
    names = b"\0"+b"".join(b"slop_export_"+name.encode()+b"\0" for name in functions)
    lookup = 64+4*56
    symbols = lookup+4*(3+count)+7 & -8
    strings = symbols+24*count
    text = strings+len(names)+unit-1 & -unit
    code = b"".join(functions.values())+b"".join(helpers)
    end = text+len(code)
    base = end+page-1 & -page
    # One bucket holds every name, so the chain visits them in order.
    chain = [*[0]*local, *range(local+1, count), 0]
    raw = bytearray(struct.pack(f"<3I{count}I", 1, count, local, *chain).ljust(symbols-lookup, b"\0"))
    raw += bytes(24)+(struct.pack("<IBBHQQ", 0, 3, 0, 4, text, 0) if gnu else b"")
    at, name = text, 1
    for key, body in functions.items():
        raw += struct.pack("<IBBHQQ", name, 0x12, 0, 4, at, len(body))
        at, name = at+len(body), name+len(key)+13
    raw = bytes(lookup)+raw+names
    raw = (raw.ljust(text, b"\0")+code).ljust(base, b"\0")
    entries = [(4, lookup), (5, strings), (6, symbols), (10, len(names)), (11, 24)]
    entries += [(7, 0), (8, 0), (9, 24)]*gnu+[(0, 0)]*2
    length, got = 16*len(entries), struct.pack("<Q", base)*gnu
    raw += b"".join(struct.pack("<QQ", *entry) for entry in entries)+got
    labels = [b"", b".hash", b".dynsym", b".dynstr", b".text", b".dynamic", *[b".got"]*gnu, b".shstrtab"]
    titles, places = b"\0".join(labels)+b"\0", len(raw)
    sections = [(0,)*9, (5, 2, lookup, lookup, 4*(3+count), 2, 0, 8, 4), (11, 2, symbols, symbols, 24*count, 3, local, 8, 24),
                (3, 2, strings, strings, len(names), 0, 0, 1, 0), (1, 6, text, text, len(code), 0, 0, 2, 0),
                (6, 3, base, base, length, 3, 0, 8, 16), *[(1, 3, base+length, base+length, 8, 0, 0, 8, 8)]*gnu,
                (3, 0, 0, places, len(titles), 0, 0, 1, 0)]
    raw += titles
    raw += bytes(-len(raw) % 8)
    table, spot = len(raw), 0
    for label, row in zip(labels, sections):
        raw += struct.pack("<IIQQQQIIQQ", spot, *row)
        spot += len(label)+1
    total = length+len(got)
    head = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\2\1\1", 3, 243, 1, 0, 64, table, flags, 64, 56, 4, 64, len(labels), len(labels)-1)
    for row in ((1, 5, 0, 0, 0, end, end, page), (1, 6, base, base, base, total, total, page),
                (2, 6, base, base, base, length, length, 8), (0x6474e551, 6, 0, 0, 0, 0, 0, 16)):
        head += struct.pack("<IIQQQQQQ", *row)
    return head+raw[lookup:]


def command_image(code, *, flags=5):
    """A file with nothing but a system call to end the program."""
    end = 64+2*56+len(code)
    head = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\2\1\1", 2, 243, 1, 0x400000+176, 64, 0, flags, 64, 56, 2, 64, 0, 0)
    head += struct.pack("<IIQQQQQQ", 1, 5, 0, 0x400000, 0x400000, end, end, 4096)
    return head+struct.pack("<IIQQQQQQ", 0x6474e551, 6, 0, 0, 0, 0, 0, 16)+code


def run(code, *arguments):
    """What a function without slices returns, or None if it stops the program."""
    registers = {reg: 0 for reg in range(32)} | {10+i: n for i, n in enumerate(arguments)}
    pos = 0
    for _ in range(1000):
        word = flow.decode(code, pos)
        if word.op == "trap":
            return None
        if word.op == "jalr":
            return registers[10]
        if word.op == "jal" or word.op in flow.BRANCHES.values() and follows(word, registers):
            pos += word.imm
            continue
        if word.op not in flow.BRANCHES.values():
            registers = execute(word, registers)
        pos += word.size
    raise ValueError("this function runs for too long")


class LinuxImages(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call
    failure = apple.AppleImages.failure

    def check(self, profile, *helpers, small=True, **functions):
        """Check assembler text as part of a library, with the layout of either linker."""
        bodies = {name: assemble(text, small=small) if isinstance(text, str) else text for name, text in functions.items()}
        extra = [assemble(text, small=small) if isinstance(text, str) else text for text in helpers]
        return riscv64_proof.validate(image(bodies, *extra, gnu=small), profile)["functions"]

    def both(self, profile, *helpers, **functions):
        rows = self.check(profile, *helpers, small=False, **functions)
        self.assertEqual(self.check(profile, *helpers, small=True, **functions), rows)
        return rows

    def refused(self, profile, name, text, code="code_format", pattern=".", helpers=()):
        for small in (False, True):
            with self.subTest(text=text, small=small):
                issue = self.failure(code, self.check, profile, *helpers, small=small, **{name: text})
                self.assertRegex(issue["message"], pattern)
        return issue

    def compiled(self, source, names):
        """Build a library with every compiler here, and check it again without one."""
        if not (compilers := cross_compilers()):
            self.skipTest("Zig or a compiler for RISC-V required")
        path = self.work/"test.so"
        with patch.object(native_proof, "apple_arm64", return_value=False), patch.object(library, "supported", return_value=True):
            for cc in compilers:
                with self.subTest(cc=cc):
                    options = dict(compiler=builds.COMPILER, no_z3=True)
                    first = library.build(source, names, output=path, cc=cc, **options)
                    second = library.build(source, names, recheck=path, cc="/no-cc", **options)
                    self.assertEqual(first["executable_proof"], second["executable_proof"])
                    self.assertEqual(first["executable_sha256"], sha256(path.read_bytes()).hexdigest())
                    self.assertEqual(first["executable_proof"]["format"], "linux-riscv64-elf")
                    rows = {row["name"]: row for row in first["executable_proof"]["functions"]}
                    self.assertEqual(list(rows), list(names))
                    yield rows

    def test_flags_for_a_compiler_of_any_name(self):
        if not (compilers := cross_compilers()):
            self.skipTest("Zig or a compiler for RISC-V required")
        def options(*driver):
            start = time.monotonic()
            found = library.options(driver, os.environ, self.work)
            self.assertLess(time.monotonic()-start, 30)
            return found

        script, header = self.work/"a compiler", self.work/"own.h"
        header.write_text("int from_this_header;\n")
        for cc in compilers:
            with self.subTest(cc=cc):
                # Nothing that a script prints is part of the answer, and what it leaves running may take its time.
                script.write_text(f'#!/bin/sh\necho Ready.\nsleep 30 &\n{cc} "$@"\ncode=$?\necho Done.\nexit $code\n')
                script.chmod(0o755)
                *rest, baseline = options(*shlex.split(cc))
                self.assertEqual(baseline, "-mcpu=baseline" if ZIG and ZIG in cc else "-march=rv64gc")
                gcc = "gcc" in cc or cc == "cc"
                self.assertEqual(("-fno-tree-switch-conversion" in rest, "-mllvm" in rest), (gcc, not gcc))
                # The flag for the linker has no use in the probe. That alone must not look like an unknown compiler.
                for flags in ([], ["-Werror", "-fuse-ld=lld", "-MD"], ["-include", header]):
                    self.assertEqual(options(script, *flags), [*rest, baseline])
                # CC can name another processor. A compiler can also have a smaller one in mind without saying so.
                self.assertEqual(options(script, baseline), rest)
                for smaller in (without_short_instructions(cc), without_products(cc)):
                    script.write_text(f'#!/bin/sh\nexec {smaller} "$@"\n')
                    self.assertEqual(options(script), rest)
        for text in ("exit 1", "exit 0"):
            script.write_text(f"#!/bin/sh\n{text}\n")
            self.assertEqual(options(script)[0], "-fno-jump-tables")

    def test_compiled_search_library_and_recheck(self):
        for rows in self.compiled(SEARCH, NAMES):
            self.assertEqual([rows[name]["reads"] for name in NAMES], [1]*5)
            for name in ("locate", "first_line", "lower_bound"):
                self.assertEqual((rows[name]["loops"], rows[name]["result_check"]), (1, "unique_contract"))
            self.assertTrue(rows["lower_bound"]["precondition"])
            self.assertEqual(rows["first_line"]["writes"], 1)
            self.assertEqual(rows["row_start"]["parameters"], [64]*6+[32])

    def test_compiled_flags_records_offsets_masks_and_unit_writes(self):
        from lab.test_wasm_loops import OTHERS, SETS
        from lab.test_wasm_writes import PUT as WRITE
        self.source.write_text(OTHERS+SETS+WRITE)
        names = ("has", "record", "match_at", "blanks", "put")
        for rows in self.compiled(self.source, names):
            self.assertEqual([rows[name]["loops"] for name in names[:-1]], [1]*4)
            self.assertEqual(rows["match_at"]["reads"], 2)
            self.assertEqual((rows["put"]["results"], rows["put"]["writes"]), ([], 1))

    def test_compiled_locals_that_stay_small(self):
        # The highest byte so far never needs the upper bits of its local, whatever type that has.
        source = """pub fn top(in src:[u8])->TYPE !{}
  ensures all(0,src.len,|j| src[j]<=out) && (out==0 || !all(0,src.len,|j| src[j]!=out)) && out>=0
= {
  let mut best:TYPE=0
  for i in 0..src.len
    invariant all(0,i,|j| src[j]<=best) && (best==0 || !all(0,i,|j| src[j]!=best)) && best>=0 {
    if TYPE(src[i])>best { best=TYPE(src[i]) }
  }
  best
}
"""
        for ty in ("u8", "u16", "i16", "u32", "i32", "usize", "i64"):
            self.source.write_text(source.replace("TYPE", ty))
            for rows in self.compiled(self.source, ("top",)):
                self.assertEqual(rows["top"]["loops"], 1)
        # Here the upper half of a 64-bit local repeats the sign of the lower one.
        self.source.write_text("""pub fn lowest(in src:[u8])->i64 !{}
  ensures out<=0 && all(0,src.len,|j| out<=src[j]-128) && (out==0 || !all(0,src.len,|j| src[j]-128!=out))
= {
  let mut least:i64=0
  for i in 0..src.len
    invariant least<=0 && all(0,i,|j| least<=src[j]-128) && (least==0 || !all(0,i,|j| src[j]-128!=least)) {
    let level=i64(src[i])-128
    if level<least { least=level }
  }
  least
}
pub fn missing(in src:[u8],byte:u8)->u64 !{}
  ensures out==(if all(0,src.len,|j| src[j]!=byte) then 18446744073709551615 else 0)
= {
  let mut mask:u64=18446744073709551615
  for i in 0..src.len
    invariant mask==(if all(0,i,|j| src[j]!=byte) then 18446744073709551615 else 0) { if src[i]==byte { mask=0 } }
  mask
}
""")
        for rows in self.compiled(self.source, ("lowest", "missing")):
            self.assertEqual([row["loops"] for row in rows.values()], [1, 1])

    def test_compiled_short_numbers_that_change_in_a_loop(self):
        # In the last function, GCC starts a counter in the register that a branch has just found to be zero.
        self.source.write_text("""pub fn stripes(mut dst:[u8],a b:u8)->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==(if j%2==0 then a else b))
= {
  let mut odd:u8=0
  for i in 0..dst.len
    invariant odd==i%2 && all(0,i,|j| dst[j]==(if j%2==0 then a else b)) {
    dst.set(i,if odd==0 then a else b)
    odd=1-odd
  }
}
pub fn length(in src:[u8])->i8 !{}
  ensures out==(src.len+128)%256-128
= {
  let mut n:i8=0
  for i in 0..src.len
    invariant n==(i+128)%256-128 { n=n +% 1 }
  n
}
pub fn repeats(in src:[u8],byte:u8,skip:u32)->usize !{}
  ensures if skip!=0 then out==src.len else out<=src.len && all(0,out,|j| src[j]==byte) && (out==src.len || src[out]!=byte)
= {
  if skip!=0 { return src.len }
  let mut n=0
  while n<src.len && src[n]==byte
    invariant n<=src.len && all(0,n,|j| src[j]==byte)
    decreases src.len-n { n=n+1 }
  n
}
""")
        for rows in self.compiled(self.source, ("stripes", "length", "repeats")):
            self.assertEqual((rows["stripes"]["loops"], rows["repeats"]["loops"]), (1, 1))

    def test_a_register_that_only_holds_zero_or_one(self):
        # The source has no flag. GCC writes loops like this to tell the first iteration from the others.
        self.source.write_text("""pub fn has(in src:[u8],byte:u8)->Bool ensures out==!all(0,src.len,|i| src[i]!=byte)
= {
  for i in 0..src.len invariant all(0,i,|j| src[j]!=byte) { if src[i]==byte { return true } }
  false
}
""")
        text = """
    add a5, a0, a1
    bgeu a5, a0, start
    ebreak
start: andi a2, a2, 255
    li a5, 0
    li a3, 0
next: bne a5, a1, body
    li a0, 0
    ret
body: add a4, a0, a5
    lbu a4, 0(a4)
    beq a4, a2, found
    li a3, 1
    addi a5, a5, 1
    j next
found: ori a0, a3, 1
    ret
"""
        for local in (True, False):
            profile = spec(self.source, "has", local=local)
            self.both(profile, has=text)
            self.refused(profile, "has", text.replace("li a3, 1", "li a3, 2"), "code_loop", "noncanonical")

    def test_a_register_cannot_outgrow_its_place_in_a_loop(self):
        # The counter begins as zero, which fits in one bit. If the search for the widths left it at that, nothing would be proved.
        def narrow(machine, graph, point, wrote):
            return tuple((reg, held.bits) for reg, held in sorted(machine.regs.items()))

        profile = spec(SEARCH, "locate")
        self.both(profile, locate=LOCATE)
        with patch.object(riscv64_proof.Machine, "carried", narrow):
            self.refused(profile, "locate", LOCATE, pattern="unexpected register width on a loop back-edge")

    def test_a_loop_that_keeps_a_number_without_its_sign(self):
        # The low half of a2 is always right. A 32-bit result also needs its highest bit repeated above it, and only ADDIW does that.
        self.source.write_text("""pub fn last(in src:[u8],k:u32)->u32 !{}
  ensures out==(if src.len==0 then k else 4294967295-src[src.len-1])
= {
  let mut v:u32=k
  for i in 0..src.len
    invariant v==(if i==0 then k else 4294967295-src[i-1]) { v=4294967295-u32(src[i]) }
  v
}
""")
        text = """
    add a4, a0, a1
    bgeu a4, a0, start
    ebreak
start: slli a2, a2, 32
    srli a2, a2, 32
    li a5, 0
next: beq a5, a1, done
    add a4, a0, a5
    lbu a4, 0(a4)
    sub a2, zero, a4
    addi a2, a2, -1
    slli a2, a2, 32
    srli a2, a2, 32
    addi a5, a5, 1
    j next
done: addiw a0, a2, 0
    ret
"""
        for profile in (spec(self.source, "last"), spec(self.source, "last", local=True)):
            self.both(profile, last=text)
            self.refused(profile, "last", text.replace("addiw a0, a2, 0", "mv a0, a2"), "code_loop", "not sign-extended")

    def test_compiled_loops_that_add_an_unchanged_byte(self):
        # The proof keeps no more than the width of a register that stays the same, so the sum gets wider than it looks.
        self.source.write_text("""pub fn plus(in src:[u8],k:u8)->u32 !{}
  ensures all(0,src.len,|j| src[j]+k<=out) && (out==0 || !all(0,src.len,|j| src[j]+k!=out))
= {
  let mut best:u32=0
  for i in 0..src.len
    invariant all(0,i,|j| src[j]+k<=best) && (best==0 || !all(0,i,|j| src[j]+k!=best)) {
    let v=u32(src[i])+u32(k)
    if v>best { best=v }
  }
  best
}
pub fn last(in src:[u8],k:u16)->usize !{}
  ensures out==(if src.len==0 then 0 else usize(src[src.len-1])+usize(k))
= {
  let mut v:usize=0
  for i in 0..src.len
    invariant v==(if i==0 then 0 else usize(src[i-1])+usize(k)) { v=usize(src[i])+usize(k) }
  v
}
""")
        for rows in self.compiled(self.source, ("plus", "last")):
            self.assertEqual(rows["plus"]["loops"], 1)

    def test_compiled_words_in_either_byte_order(self):
        # GCC would move the five or more products into a helper and save registers around each call.
        # Clang joins the bytes in pairs that overlap in range but share no bit.
        def word(name, places, result):
            fits = f"src.len>={len(places)} && at<=src.len-{len(places)}"
            total, sum_ = ("+".join(f"{256**k}*{byte.format(i)}" for i, k in enumerate(places))
                           for byte in ("src[at+{}]", result+"(src[at+{}])"))
            return f"""pub fn {name}(in src:[u8],at:usize)->{result} !{{}}
  ensures out==(if {fits} then {total} else 0)
= if {fits} then {sum_} else 0
"""

        self.source.write_text(word("little", range(8), "u64") + word("big", (3, 2, 1, 0), "u32"))
        for rows in self.compiled(self.source, ("little", "big")):
            self.assertEqual([(row["reads"], "calls" in row) for row in rows.values()], [(8, False), (4, False)])

    def test_compiled_loops_that_write_one_after_another(self):
        # The code tests for overlap first, so several paths lead into each loop.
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
        for rows in self.compiled(self.source, ("wipe_both",)):
            self.assertEqual(rows["wipe_both"]["loops"], 2)

    def test_compiled_loops_up_to_a_computed_limit(self):
        # The limit of the last loop fits in a byte, and its counter needs a whole register.
        self.source.write_text(LIMITS)
        for rows in self.compiled(self.source, ("fill", "found", "capped")):
            self.assertEqual([row["loops"] for row in rows.values()], [1, 1, 1])

    def test_compiled_signed_bytes_sums_and_saturation(self):
        for file, names in (("row_byte", ("first_byte", "first_byte_or")), ("scale", ("capped",))):
            for rows in self.compiled(builds.EXAMPLES/(file+".slop"), names):
                self.assertEqual([row.get("reads") for row in rows.values()], [1, 1] if file == "row_byte" else [None])

    def test_compiled_polynomials_choices_and_signed_halves(self):
        # Signed products, one of two constants joined with a word, copies of one bit, a sign in the middle of a word,
        # and lists of cases and large numbers that Clang or GCC would rather look up in a table.
        self.source.write_text("""pub fn parabola(a b c x:i16)->i64 !{} ensures out==(a*x+b)*x+c = (i64(a)*i64(x)+i64(b))*i64(x)+i64(c)
pub fn lower(c:u8)->u8 !{} ensures out==(if 65<=c<=90 then c+32 else c) = if c>=65 && c<=90 then c|32 else c
pub fn toggled(flags a:u8)->u8 !{} ensures out==(if flags&4!=0 then a^3 else a) = if flags&4!=0 then a^3 else a
pub fn half(in src:[u8],at:usize)->i32 !{}
  ensures out==(if src.len<2 || at>src.len-2 then i32.min else if src[at]<128 then src[at]*256+src[at+1] else src[at]*256+src[at+1]-65536)
= {
  if src.len<2 || at>src.len-2 { return -2147483648 }
  let n=i32(src[at])*256+i32(src[at+1])
  if n<32768 then n else n-65536
}
pub fn vowel(c:u8)->Bool !{} ensures out==(c==97 || c==101 || c==105 || c==111 || c==117) = c==97 || c==101 || c==105 || c==111 || c==117
pub fn price(size:u8)->u32 !{} ensures out==(if size==0 then 7 else if size==1 then 100 else if size==2 then 31 else if size==3 then 5000 else 0)
= if size==0 then 7 else if size==1 then 100 else if size==2 then 31 else if size==3 then 5000 else 0
pub fn seed(a b:u64)->u64 !{} ensures out==(if a<b then 11400714819323198485 else 1099511628211)
= if a<b then 11400714819323198485 else 1099511628211
""")
        for rows in self.compiled(self.source, ("parabola", "lower", "toggled", "half", "vowel", "price", "seed")):
            self.assertEqual(rows["half"]["reads"], 2)

    def test_a_processor_without_short_instructions(self):
        # CC can name one. The file then has to say that it runs there, and keep that promise.
        # What goes around the functions must not cause a warning either.
        plain = [without_short_instructions(cc)+" -Wpedantic -Werror" for cc in cross_compilers()]
        with patch(f"{__name__}.cross_compilers", return_value=plain):
            for _ in self.compiled(SEARCH, NAMES[:2]):
                raw = (self.work/"test.so").read_bytes()
                self.assertEqual(native_proof.HEADER.unpack_from(raw)[7], 4)
                self.assertEqual({body.code[at] & 3 for body in elf_library.functions(raw, NAMES[:2]).values()
                                  for at in range(0, len(body.code), 4)}, {3})
        short = image({"retries": assemble(RETRIES, small=True)}, flags=4)
        issue = self.failure("code_format", riscv64_proof.validate, short, spec(builds.EXAMPLES/"retries.slop", "retries"))
        self.assertRegex(issue["message"], "unsupported riscv64 instruction")

    def test_actual_contracts_and_changed_instruction(self):
        cases = (("validated", "selected", SELECTED, ("100", "101"), {"code": 600}),
                 ("retries", "retries", RETRIES, ("slli a0, a0, 1", "slli a0, a0, 2"), None),
                 ("divide_or", "divide_or", DIVIDE, ("divw", "divuw"), None))
        for local in (True, False):
            for file, name, text, change, inputs in cases:
                with self.subTest(name=name, local=local):
                    profile = spec(builds.EXAMPLES/(file+".slop"), name, local=local)
                    row, = self.both(profile, **{name: text})
                    self.assertEqual((row["symbol"], row["instructions"]), ("slop_export_"+name, len(text.strip().splitlines())))
                    issue = self.refused(profile, name, text.replace(*change), "code_mismatch")
                    if inputs:
                        self.assertEqual(issue["inputs"], inputs)

    def test_a_changed_bit_cannot_change_an_accepted_answer(self):
        edges = [0, 1, 2, 7, 499, 500, 599, 600, 601, 65535, 2**31-1, 2**31, 2**32-2, 2**32-1]
        words = [signed(n, 32) % 2**64 for n in edges]
        for file, name, text, arguments in (("validated", "selected", SELECTED, [(n,) for n in words]),
                                            ("divide_or", "divide_or", DIVIDE, [(a, b, 77) for a in words for b in words])):
            profile, code = spec(builds.EXAMPLES/(file+".slop"), name), assemble(text, small=True)
            answers, same = [run(code, *row) for row in arguments], 0
            for bit in range(8*len(code)):
                changed = altered(code, bit//8, bytes([code[bit//8] ^ 1 << bit % 8]))
                try:
                    self.check(profile, **{name: changed})
                except verified.Failure:
                    continue
                same += 1
                self.assertEqual([run(changed, *row) for row in arguments], answers, (name, bit))
            self.assertLess(same, 8)

    def test_every_register_result_and_argument_is_extended(self):
        self.source.write_text("""pub fn increment(n:u32)->u32 ensures out==(n+1)%4294967296 = n +% 1
pub fn wide(n:u64)->u64 ensures out==(n+1)%(u64.max+1) = n +% 1
pub fn below(a b:u32)->Bool ensures out==(a<b) = a<b
pub fn widened(n:u32)->u64 ensures out==n = u64(n)
""")
        profile = spec(self.source, "wide", "increment", "below", "widened")
        good = {"increment": "addiw a0, a0, 1\n ret", "wide": "addi a0, a0, 1\n ret", "below": "sltu a0, a0, a1\n ret",
                "widened": "slli a0, a0, 32\n srli a0, a0, 32\n ret"}
        rows = self.both(profile, **good)
        self.assertEqual([row["parameters"] for row in rows], [[64], [32], [32, 32], [32]])
        # The caller compares whole registers, so a 32-bit sum has to be extended first.
        # A caller also extends an unsigned argument, so it can't serve as a 64-bit one.
        for name, text, message in (("increment", "addi a0, a0, 1\n ret", "not sign-extended"),
                                    ("wide", "addiw a0, a0, 1\n ret", "."), ("widened", "ret", ".")):
            issue = self.failure("code_mismatch", self.check, profile, **{**good, name: text})
            self.assertRegex(issue["message"], message)
        self.assertEqual(self.failure("code_mismatch", self.check, profile, **{**good, "widened": "ret"})["inputs"]["n"] >> 31, 1)

    def test_addresses_bounds_and_even_discarded_loads(self):
        for local in (True, False):
            profile = spec(builds.EXAMPLES/"peek.slop", "peek", local=local)
            row, = self.both(profile, peek=PEEK)
            self.assertEqual(row["reads"], 1)
            # One byte too far, the end itself, a truncated address, an index that wraps and a load nobody uses.
            for change in (("0(a5)", "1(a5)"), ("bgeu a2, a1", "bltu a1, a2"), ("add a5, a5, a2", "addw a5, a5, a2"),
                           ("bgeu a2, a1", "bge a2, a1"), ("lbu a0", "lhu a0"), ("mv a5, a0", "mv a5, a0\n add a6, a0, a1\n lb zero, 0(a6)")):
                self.refused(profile, "peek", PEEK.replace(*change), "code_mismatch", "read outside|misaligned")
            # Memory can hold anything else, even at a fixed address or on the stack.
            for text in ("lbu a0, 0(zero)", "lbu a0, 0(sp)", "ld a0, 8(sp)", "sb zero, 0(a0)", "lbu a0, 0(gp)"):
                self.refused(profile, "peek", PEEK.replace("mv a5, a0", f"mv a5, a0\n {text}"),
                             "code_mismatch" if "zero)" in text else "code_format")

    def test_an_or_adds_two_words_only_if_a_branch_keeps_them_apart(self):
        text = """
    srli a5, a0, 12
    bne a5, zero, none
    li a4, LIMIT
    bgeu a1, a4, none
    slli a0, a0, 4
    or a0, a0, a1
    ret
none: li a0, 0
    ret
"""
        source = """pub fn join(hi lo:u64)->u64 !{} ensures out==(if hi<4096 && lo<LIMIT then hi*16+lo else 0)
= if hi<4096 && lo<LIMIT then hi*16+lo else 0
"""
        for local in (True, False):
            wrong = "code_unknown" if local else "code_mismatch"
            self.source.write_text(source.replace("LIMIT", "16"))
            profile, code = spec(self.source, "join", local=local), text.replace("LIMIT", "16")
            self.both(profile, join=code)
            self.refused(profile, "join", code.replace("a0, a0, 4", "a0, a0, 3"), wrong)
            # With one more value, both words can set the same bit.
            self.source.write_text(source.replace("LIMIT", "17"))
            issue = self.refused(spec(self.source, "join", local=local), "join", text.replace("LIMIT", "17"), wrong)
            if not local:
                self.assertEqual((issue["inputs"]["hi"] % 2, issue["inputs"]["lo"]), (1, 16))

    def test_wide_accesses_have_to_be_aligned(self):
        for load, size, ty, others in (("lhu", 2, "u32", ("lh", "lbu", "lw")), ("lw", 4, "u32", ("lwu", "lhu")),
                                       ("lwu", 4, "u64", ("lw", "ld")), ("ld", 8, "u64", ("lwu",))):
            total, parts = ("+".join(f"{byte.format(i)}*{256**i}" for i in range(size)) for byte in ("src[{}]", ty+"(src[{}])"))
            self.source.write_text(f"""pub fn gather(in src:[u8])->{ty} !{{}}
  ensures out==(if src.len>={size} then {total} else 0)
= if src.len>={size} then {parts} else 0
""")
            profile = spec(self.source, "gather")
            shift = "slliw" if ty == "u32" else "slli"
            rest = "".join(f"    {shift} a4, a4, 8\n    lbu a5, {i}(a0)\n    or a4, a4, a5\n" for i in reversed(range(size-1)))
            text = f"""
    add a4, a0, a1
    bgeu a4, a0, fits
    ebreak
fits: li a5, {size}
    bgeu a1, a5, long
    li a0, 0
    ret
long: andi a4, a0, {size-1}
    bne a4, zero, bytes
    {load} a0, 0(a0)
    ret
bytes: lbu a4, {size-1}(a0)
{rest}    mv a0, a4
    ret
"""
            with self.subTest(load=load):
                self.assertEqual(self.both(profile, gather=text)[0]["reads"], size+1)
                self.refused(profile, "gather", text.replace("bne a4", "beq a4"), "code_mismatch", "misaligned")
                self.refused(profile, "gather", text.replace(f"li a5, {size}", f"li a5, {size-1}"), "code_mismatch", "read outside")
                for other in others:
                    self.refused(profile, "gather", text.replace(load+" a0", other+" a0"), "code_mismatch")

    def test_one_byte_store_and_wider_or_early_writes(self):
        from lab.test_wasm_writes import PUT as WRITE
        self.source.write_text(WRITE)
        profile = spec(self.source, "put")
        self.assertEqual(self.both(profile, put=PUT)[0]["writes"], 1)
        # The precondition does not excuse a store on a path where the caller has broken it.
        issue = self.refused(profile, "put", PUT.replace("bgeu a2, a1, trap", "bltu a1, a2, trap"), "code_mismatch", "write outside")
        self.assertTrue(issue["breaks_precondition"])
        for op in ("sh", "sw", "sd"):
            self.refused(profile, "put", PUT.replace("sb", op), "code_mismatch")
        self.refused(profile, "put", PUT.replace("sb zero", "sb a2"), "code_mismatch")
        self.refused(profile, "put", PUT.replace("0(a0)", "-1(a0)"), "code_mismatch")

    def test_character_set_mask_and_range(self):
        from lab.test_byte_sets import BLANK
        self.source.write_text(BLANK)
        text = """
    andi a4, a0, 255
    li a5, 32
    bltu a5, a4, no
    lui a5, 0x800
    addi a5, a5, 19
    slli a5, a5, 9
    srl a0, a5, a0
    andi a0, a0, 1
    ret
no: li a0, 0
    ret
"""
        for local in (True, False):
            profile = spec(self.source, "blank", local=local)
            self.both(profile, blank=text)
            # Drop the tab from the mask, add another character or stop before the space.
            for change, c in ((("a5, 19", "a5, 18"), 9), (("a5, 19", "a5, 23"), 11), (("a5, 32", "a5, 31"), 32)):
                issue = self.refused(profile, "blank", text.replace(*change), "code_mismatch")
                self.assertEqual(issue["inputs"], {"c": c})

    def test_first_match_not_last_and_progress(self):
        from lab.test_wasm_loops import SEARCHES
        self.source.write_text(SEARCHES.split("pub fn skip")[0]+SEARCHES.split("pub fn last")[0].replace("locate", "first"))
        profile = spec(self.source, "locate", "first", "last")
        # Count down from len, stopping at the first hit from the right.
        last = """
    add a4, a0, a1
    bgeu a4, a0, fits
    ebreak
fits: mv a5, a1
    andi a2, a2, 255
loop: beq a5, zero, none
    addi a5, a5, -1
    add a4, a0, a5
    lbu a4, 0(a4)
    bne a4, a2, loop
    mv a0, a5
    ret
none: mv a0, a1
    ret
"""
        # A jump to another export takes the place of a call and a return.
        jump = "j next\nnext:"
        rows = self.both(profile, locate=jump, first=LOCATE, last=last)
        self.assertEqual([(row["name"], row.get("calls"), row["loops"]) for row in rows], [("locate", 1, 1), ("first", None, 1), ("last", None, 1)])
        self.failure("code_loop", self.check, profile, locate=jump, first=last, last=last)
        for change in (("a5, a5, 1", "a5, a5, 0"), ("a5, a5, 1", "a5, a5, 2"), ("li a5, 0", "li a5, 1"), ("beq a4, a2", "bne a4, a2")):
            self.failure("code_loop", self.check, profile, locate=jump, first=LOCATE.replace(*change), last=last)

    def test_loop_counters_of_every_width(self):
        # A counter starts as a small constant that fits any width. It can
        # stay a 32-bit word, fill the register or move between the two.
        self.source.write_text((builds.EXAMPLES/"newline.slop").read_text().split("fn main")[0])
        profile = spec(self.source, "locate")
        self.both(profile, locate=LOCATE)
        for change in (("addi a5, a5, 1", "addiw a5, a5, 1"), ("next: bne", "next: slli a5, a5, 32\n srli a5, a5, 32\n bne")):
            # Neither of them can count to the end of a slice of 4 GiB.
            self.refused(profile, "locate", LOCATE.replace(*change), "code_loop")
        self.source.write_text("""pub fn low(in src:[u8],n:u32)->u32 !{}
  requires n<=src.len
  ensures out<=n && all(0,out,|i| src[i]!=0) && (out<n ==> src[out]==0)
= {
  let mut i:u32=0
  while i<n && src[usize(i)]!=0
    invariant i<=n && all(0,i,|k| src[k]!=0)
    decreases usize(n-i) { i=i+1 }
  i
}
""")
        text = """
    add a4, a0, a1
    bltu a4, a0, trap
    li a5, 0
    j next
trap: ebreak
loop: slli a4, a5, 32
    srli a4, a4, 32
    bgeu a4, a1, trap
    add a4, a0, a4
    lbu a4, 0(a4)
    beq a4, zero, done
    addiw a5, a5, 1
next: bne a5, a2, loop
done: mv a0, a5
    ret
"""
        profile = spec(self.source, "low")
        self.assertEqual(self.both(profile, low=text)[0]["loops"], 1)
        # Without the W, the counter misses a limit whose upper half has every bit set.
        self.refused(profile, "low", text.replace("addiw", "addi"), "code_loop")

    def test_a_difference_of_two_bytes_that_a_loop_carries(self):
        # It starts as zero, which fits any width. Only the two bytes show that it needs a 32-bit word.
        self.source.write_text("""pub fn most(in a b:[u8])->i32 !{}
  ensures a.len!=b.len ==> out==0
  ensures a.len==b.len ==> out>=0 && all(0,a.len,|j| a[j]-b[j]<=out) && (out==0 || !all(0,a.len,|j| a[j]-b[j]!=out))
= {
  if a.len!=b.len { return 0 }
  let mut best:i32=0
  for i in 0..a.len
    invariant a.len==b.len && best>=0 && all(0,i,|j| a[j]-b[j]<=best) && (best==0 || !all(0,i,|j| a[j]-b[j]!=best)) {
    let d=i32(a[i])-i32(b[i])
    if d>best { best=d }
  }
  best
}
""")
        text = """
    add a4, a0, a1
    bltu a4, a0, trap
    add a4, a2, a3
    bltu a4, a2, trap
    li a6, 0
    bne a1, a3, done
    li a5, 0
    j next
trap: ebreak
loop: add a4, a0, a5
    lbu a4, 0(a4)
    add a7, a2, a5
    lbu a7, 0(a7)
    subw a4, a4, a7
    bge a6, a4, skip
    mv a6, a4
skip: addi a5, a5, 1
next: bne a5, a1, loop
done: mv a0, a6
    ret
"""
        for local in (True, False):
            profile = spec(self.source, "most", local=local)
            row, = self.check(profile, most=text)
            self.assertEqual((row["loops"], row["reads"]), (1, 2))
            for change in (("subw a4, a4, a7", "subw a4, a7, a4"), ("bge a6", "bgeu a6"), ("subw a4, a4, a7", "subw a4, a4, a4")):
                with self.subTest(local=local, change=change):
                    self.failure("code_loop", self.check, profile, most=text.replace(*change))

    def test_a_byte_that_a_loop_leaves_alone(self):
        # The product fits in a word only because the third argument still is a byte, as the code before the loop made it.
        self.source.write_text("""pub fn scale(in src:[u8],mut dst:[u8],volume:u8)->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==(if i<src.len then src[i]*volume/256 else old(dst[i])))
= {
  let n=if src.len<dst.len then src.len else dst.len
  for i in 0..n
    invariant all(0,dst.len,|j| dst[j]==(if j<i then src[j]*volume/256 else old(dst[j]))) { dst.set(i,u8(u32(src[i])*u32(volume)/256)) }
}
""")
        text = """
    add t1, a0, a1
    bgeu t1, a0, both
trap: ebreak
both: add a6, a2, a3
    bltu a6, a2, trap
    sltu a7, zero, a1
    sltu t3, zero, a3
    and a7, a7, t3
    sltu a6, a0, a6
    and a6, a6, a7
    li a5, 0
    beq a6, zero, apart
    bltu a2, t1, trap
apart: mv a7, a1
    bgeu a3, a1, start
    mv a7, a3
start: andi a4, a4, 255
next: bne a7, a5, body
    ret
body: beq a1, a5, trap
    add a6, a0, a5
    lbu a6, 0(a6)
    mulw a6, a6, a4
    srli a6, a6, 8
    beq a3, a5, trap
    add t1, a2, a5
    sb a6, 0(t1)
    addi a5, a5, 1
    j next
"""
        for local in (True, False):
            profile = spec(self.source, "scale", local=local)
            row, = self.check(profile, scale=text)
            self.assertEqual((row["loops"], row["reads"], row["writes"]), (1, 1, 1))
            for change in (("start: andi a4, a4, 255\n", "start: \n"), ("    j next", "    lbu a4, 0(a0)\n    j next")):
                with self.subTest(local=local, change=change):
                    self.failure("code_loop", self.check, profile, scale=text.replace(*change))

    def test_overlap_wrong_destination_and_missing_contract(self):
        profile = spec(SEARCH, "first_line")
        row, = self.both(profile, first_line=LINE)
        self.assertEqual((row["writes"], "calls" in row), (1, False))
        for change in (("bltu a2, a7, trap", "bltu a2, a7, next"), ("add a6, a2, a5", "add a6, a0, a5"), ("bgeu a5, a3, skip", "bltu a3, a5, skip")):
            with self.assertRaises(verified.Failure) as exc:
                self.check(profile, first_line=LINE.replace(*change))
            self.assertIn(exc.exception.fields["code"], ("code_loop", "code_mismatch"))
            self.assertRegex(str(exc.exception), "overlap|write outside")
        self.source.write_text((builds.EXAMPLES/"newline.slop").read_text().split("fn main")[0].replace(
            "&& all(0,out,|j| src[j]!=needle)", ""))
        self.refused(spec(self.source, "locate"), "locate", LOCATE, "code_result")

    def test_calls_follow_the_helper_in_the_callers_state(self):
        profile = spec(builds.EXAMPLES/"peek.slop", "peek")
        caller = "addi sp, sp, -16\n sd ra, 8(sp)\n jal ra, helper\n ld ra, 8(sp)\n addi sp, sp, 16\n ret\nhelper:"
        fn, = self.both(profile, PEEK, peek=caller)
        self.assertEqual((fn["calls"], fn["reads"]), (1, 1))
        self.assertEqual(self.both(profile, PEEK, peek="j helper\nhelper:")[0]["calls"], 1)
        for change in (("sd ra, 8(sp)\n", ""), ("8(sp)\n jal", "0(sp)\n jal"), ("sd ra", "sd a0"), ("ld ra, 8(sp)\n", ""),
                       ("ld ra", "ld a0"), ("addi sp, sp, 16\n", ""), ("sp, 16", "sp, 32"), ("sp, -16", "sp, -32"),
                       ("jal ra", "jal t0"), ("jal ra, helper", "mv t0, t0"), ("jal ra", "mv ra, a0\n jal ra"),
                       ("ret", "jalr zero, 4(ra)"),
                       ("ret", "jalr zero, 0(a0)"), ("ret", "jalr ra, 0(ra)"), ("ret", "ecall\n ret"), ("addi sp, sp, -16\n", "")):
            self.refused(profile, "peek", caller.replace(*change), helpers=(PEEK,))
        # The helper starts at its first byte, and nothing may be left over.
        self.refused(profile, "peek", caller.replace("helper:", "ret\nhelper:"), helpers=(PEEK,))
        self.refused(profile, "peek", PEEK, helpers=("ret",), pattern="unreachable|unvisited|left|cover")
        self.refused(profile, "peek", caller, "code_mismatch", helpers=(PEEK.replace("0(a5)", "1(a5)"),))
        search = spec(builds.EXAMPLES/"newline.slop", "locate")
        fn, = self.both(search, LOCATE, locate=caller)
        self.assertEqual((fn["calls"], fn["loops"]), (1, 1))

    def test_nested_calls_and_steps_out_of_order(self):
        profile = spec(builds.EXAMPLES/"validated.slop", "selected")

        def calling(*after):
            return "\n".join(("addi sp, sp, -16", "sd ra, 8(sp)", "jal ra, next", *after, "ld ra, 8(sp)", "addi sp, sp, 16", "ret", "next:"))

        def calls(*texts):
            bodies = {i or "selected": assemble(text, small=len(texts) % 2) for i, text in enumerate(texts)}
            return prove(profile, bodies, flow.Text(bodies), riscv64_proof.Machine, "riscv64")["functions"][0]["calls"]

        # Each function calls the one after it and then has work left to do.
        texts = [calling("sltiu a0, a0, 100"), calling("addiw a0, a0, -250"), "addiw a0, a0, -250\n ret"]
        self.assertEqual(calls(*texts), 2)
        for i, change in enumerate((("100", "101"), ("-250", "-251"), ("-250", "-249"))):
            self.failure("code_mismatch", calls, *(text.replace(*change) if i == j else text for j, text in enumerate(texts)))
        for depth in (flow.MAX_CALLS-1, flow.MAX_CALLS):
            self.assertEqual(calls(*[calling()]*depth, SELECTED), depth)
        issue = self.failure("code_format", calls, *[calling()]*(flow.MAX_CALLS+1), SELECTED)
        self.assertRegex(issue["message"], "invalid helper call")
        for text, pattern in (
                # The frame before its space, or the space given back before the load.
                ("sd ra, 8(sp)\n addi sp, sp, -16\n jal ra, next\n ld ra, 8(sp)\n addi sp, sp, 16\n ret\nnext:", "invalid call frame"),
                ("addi sp, sp, -16\n sd ra, 8(sp)\n jal ra, next\n addi sp, sp, 16\n ld ra, 8(sp)\n ret\nnext:", "invalid call frame"),
                ("addi sp, sp, -16\n sd ra, 8(sp)\n j next\nnext:", "out-of-body jump"),
                # A call into its own function, one with nowhere to return to, and a jump past the start of another function.
                (calling().replace("next:", "nop: addi a0, a0, 0\n ret").replace("ra, next", "ra, nop"), "invalid helper call"),
                ("addi sp, sp, -16\n sd ra, 8(sp)\n jal ra, next\nnext:", "invalid helper call"),
                ("j 8", "out-of-body jump"),
                # An address in T0, which looks like the number that was there before.
                ("li t0, 100\n jal t0, here\nhere: addiw a0, a0, -500\n sltu a0, a0, t0\n ret", "out-of-body jump")):
            self.refused(profile, "selected", text, helpers=(SELECTED,), pattern=pattern)

    def test_a_call_inside_a_loop(self):
        profile = spec(builds.EXAMPLES/"newline.slop", "locate")
        load = "addi sp, sp, -16\n sd ra, 8(sp)\n jal ra, byte\n ld ra, 8(sp)\n addi sp, sp, 16"
        text = LOCATE.replace("lbu a4, 0(a4)", load)+"byte:"
        row, = self.both(profile, "lbu a4, 0(a4)\n ret", locate=text)
        self.assertEqual((row["calls"], row["loops"], row["reads"]), (1, 1, 1))
        self.refused(profile, "locate", text, "code_loop", helpers=("lbu a4, 1(a4)\n ret",))

    def test_a_loop_called_twice_with_other_registers_in_use(self):
        # After the second call nothing needs the saved words, so its loop has fewer slots. Facts from the first one count on more.
        self.source.write_text(CLEAR)
        helper = """
    add a4, a0, a1
    li a5, 0
    bgeu a4, a0, next
    ebreak
loop: add a4, a0, a5
    sb zero, 0(a4)
    addi a5, a5, 1
next: bne a1, a5, loop
    ret
"""
        call = "addi sp, sp, -16\n sd ra, 8(sp)\n jal ra, helper\n ld ra, 8(sp)\n addi sp, sp, 16\n"
        for local, kept in itertools.product((True, False), (("t3", "t4"), ("t0", "t1"), ("t0", "t3"))):
            with self.subTest(local=local, kept=kept):
                text = "mv {0}, a0\n mv {1}, a1\n CALL mv a0, {0}\n mv a1, {1}\n CALL ret\nhelper:".replace("CALL", call).format(*kept)
                row, = self.check(spec(self.source, "clear", local=local), helper, clear=text)
                self.assertEqual((row["calls"], row["loops"], row["writes"]), (2, 1, 1))

    @staticmethod
    def thorough(proof):
        proof.thorough = True
        return proof

    def test_loop_facts_from_another_path_can_be_too_weak(self):
        self.source.write_text("""pub fn copy(in src:[u8],mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==(if i<src.len then src[i] else old(dst[i])))
= {
  let mut i:usize=0
  while i<src.len && i<dst.len
    invariant i<=src.len && all(0,dst.len,|j| dst[j]==(if j<i then src[j] else old(dst[j])))
    decreases src.len-i {
    dst.set(i,src[i])
    i=i+1
  }
}
""")
        # The path with src.len bytes only shows that the counter stays below that. The loop also stops there on the
        # other path, so this holds again, but a store needs a counter below dst.len.
        text = """
    add a7, a0, a1
    bltu a7, a0, trap
    add a4, a2, a3
    bltu a4, a2, trap
    sltu a6, zero, a1
    sltu t1, zero, a3
    and a6, a6, t1
    sltu a4, a0, a4
    and a4, a4, a6
    sltu a6, a2, a7
    and a4, a4, a6
    bne a4, zero, trap
    li a5, 0
    mv a6, a3
    bgeu a1, a3, next
    mv a6, a1
    j next
trap: ebreak
loop: bgeu a5, a1, trap
    add a4, a0, a5
    lbu a4, 0(a4)
    add a7, a2, a5
    sb a4, 0(a7)
    addi a5, a5, 1
next: bne a5, a6, loop
    ret
"""
        afresh = codeproof.Obligation.afresh
        for local in (True, False):
            with self.subTest(local=local), patch.object(codeproof.Obligation, "afresh", autospec=True, side_effect=afresh) as again:
                profile = spec(self.source, "copy", local=local)
                row, = self.check(profile, copy=text)
                self.assertEqual((row["loops"], row["writes"], again.call_count), (1, 1, 1))
                # The report is the same as with a full search from the start.
                report = riscv64_proof.validate(image({"copy": assemble(text)}), profile)
                with patch.object(codeproof.Obligation, "patiently", lambda proof, check: (check(self.thorough(proof)), proof)):
                    self.assertEqual(riscv64_proof.validate(image({"copy": assemble(text)}), profile), report)
                self.assertEqual(report.get("integer_refutations"), None if local else 1)
                self.failure("code_loop", self.check, profile, copy=text.replace("mv a6, a3\n", "addi a6, a3, 1\n"))

    def test_a_trap_that_asks_for_a_service_instead(self):
        from lab.test_wasm_writes import PUT as WRITE
        self.source.write_text(WRITE)
        profile = spec(self.source, "put")
        text = PUT.replace("trap: ebreak", "trap: slli zero, zero, {}\n ebreak")
        self.check(profile, small=False, put=text.format(30))
        self.check(profile, small=True, put=text.format(31))  # A 16-bit EBREAK always stops.
        issue = self.failure("code_format", self.check, profile, small=False, put=text.format(31))
        self.assertRegex(issue["message"], "request to a debugger")
        # The first half can also hide in front of the code.
        raw = image({"put": assemble("ebreak"+PUT)}, flags=4)
        at = raw.index(assemble("ebreak"+PUT))
        issue = self.failure("code_format", riscv64_proof.validate, altered(raw, at-4, assemble("slli zero, zero, 31")), profile)
        self.assertRegex(issue["message"], "request to a debugger")

    def test_no_unknown_registers_reserved_forms_cycles_or_hidden_traps(self):
        profile = spec(builds.EXAMPLES/"validated.slop", "selected")
        for extra in ("mv a0, a1", "mv a0, s0", "mv s0, a0", "mv ra, a0", "mv sp, a0", "mv gp, a0", "mv tp, a0", "li s11, 0", "lui s1, 1",
                      "add a0, a0, t6", "sltu a0, a1, a0", "beq a0, a1, next\nnext:", "loop: j loop", "j next\n ebreak\nnext:",
                      "sd a0, 8(sp)", "addi sp, sp, -16", "addi sp, sp, 16", "ecall", "jalr zero, 0(a0)", "jal ra, next\nnext:"):
            self.refused(profile, "selected", extra+SELECTED)
        plain = assemble(SELECTED)
        # AUIPC, FENCE, an atomic, a CSR, two floating-point and one vector instruction, Zbb's MIN,
        # Zba's SH1ADD, and 16-bit forms for floating point, a hint and a reserved encoding.
        for raw in (0x00000517, 0x0ff0000f, 0x1005252f, 0xc0002573, 0x00052507, 0x02a57553, 0x0c0577d7, 0x0ab54533, 0x20b52533):
            self.refused(profile, "selected", raw.to_bytes(4, "little")+plain, pattern="unsupported riscv64 instruction")
        for raw in (0x2108, 0x0505 & 0xf07f | 0x0001, 0x6101, 0x8002, 0x9c41, 0x1002):
            self.refused(profile, "selected", raw.to_bytes(2, "little")+plain, pattern="unsupported riscv64 instruction")
        for body in (plain[:-1], plain[:-4], plain+encode(flow.Instruction("trap")), b"\0\0"*129+plain, b""):
            self.failure("code_format", self.check, profile, selected=body)
        self.refused(profile, "selected", "ebreak", "code_mismatch")
        self.refused(profile, "selected", b"\0\0", "code_mismatch")

    def test_no_jump_into_the_middle_of_an_instruction(self):
        profile = spec(builds.EXAMPLES/"validated.slop", "selected")
        # The immediate value of this LUI holds two short instructions. One path runs LUI, the other its second half.
        hidden = encode(flow.Instruction("lui", 5, imm=signed(0x80820000 | 0x5000, 32) & ~0xfff))
        jump = encode(flow.Instruction("beq", 0, 10, 10, 6))
        self.assertEqual(flow.decode(hidden, 2).op, "jalr")
        self.failure("code_format", self.check, profile, selected=jump+hidden+assemble(SELECTED))
        # The same jump to the instruction after it is fine.
        jump = encode(flow.Instruction("beq", 0, 10, 10, 8))
        self.check(profile, selected=jump+hidden+assemble(SELECTED))

    def test_only_the_layouts_of_two_linkers(self):
        profile, code = spec(builds.EXAMPLES/"validated.slop", "selected"), assemble(SELECTED, small=True)
        for gnu in (False, True):
            raw = image({"selected": code}, gnu=gnu)
            row = riscv64_proof.validate(raw, profile)
            self.assertEqual((row["format"], row["functions"][0]["instructions"]), ("linux-riscv64-elf", 3))
            # A processor without 16-bit instructions runs a file with flags 4, but only if it has none.
            for flags, small in itertools.product(range(8), (False, True)):
                changed = image({"selected": assemble(SELECTED, small=small)}, gnu=gnu, flags=flags)
                if flags == 5 or flags == 4 and not small:
                    self.assertEqual(riscv64_proof.validate(changed, profile), row)
                else:
                    self.failure("code_format", riscv64_proof.validate, changed, profile)
            aligned = image({"selected": assemble(SELECTED)}, gnu=gnu)
            self.assertEqual(aligned.index(assemble(SELECTED)) % 4, 2)
            self.failure("code_format", riscv64_proof.validate, altered(aligned, 48, b"\4"), profile)
            # Nothing that a loader or a linker reads may differ, apart from
            # alignments, section names' places and padding.
            base = raw.index(code)+4095 & -4096
            free = 0
            for pos in [*range(raw.index(code)), *range(base, len(raw))]:
                try:
                    riscv64_proof.validate(altered(raw, pos, bytes([raw[pos] ^ 4])), profile)
                except verified.Failure:
                    continue
                free += 1
            self.assertEqual(free, 74 if gnu else 68)
            for machine in (elf_library.X86_64, elf_library.AARCH64):
                self.failure("code_format", elf_library.functions, raw, ["selected"], machine=machine)
                self.failure("code_format", riscv64_proof.validate, altered(raw, 18, bytes([machine])), profile)
            for size in (0, 63, 288, raw.index(code), len(raw)-1):
                self.failure("code_format", riscv64_proof.validate, raw[:size], profile)
        # An empty relocation table is fine, and one with an entry is not.
        table = raw.index(struct.pack("<QQ", 7, 0))
        for pos in range(table, table+48, 8):
            self.failure("code_format", riscv64_proof.validate, altered(raw, pos, bytes([raw[pos] ^ 16])), profile)
        self.failure("code_format", riscv64_proof.validate, altered(raw, table+48, struct.pack("<QQ", 23, 0)), profile)

    @unittest.skipUnless(shutil.which("qemu-riscv64") and cross_compilers(), "QEMU and a compiler for RISC-V required")
    def test_a_command_for_another_machine(self):
        service, script = builds.EXAMPLES/"service.slop", self.work/"cc"
        self.env["CC"] = script
        for cc in cross_compilers():
            if ZIG and ZIG in cc:
                # A checked command has no C library. Without one, Zig leaves out the headers too.
                about = subprocess.run([ZIG, "env"], capture_output=True, text=True, check=True, timeout=30).stdout
                headers = Path(re.search(r'lib_dir"?\s*[:=]\s*"([^"]+)"', about)[1]).absolute()/"libc/include"
                cc = shlex.join([ZIG, "cc", "-target", "riscv64-linux-musl", "-fomit-frame-pointer", *(
                    f"-I{headers/name}" for name in ("riscv64-linux-musl", "generic-musl", "riscv-linux-any", "any-linux-any"))])
            with self.subTest(cc=cc):
                script.write_text(f'#!/bin/sh\nexec {cc} "$@"\n')
                script.chmod(0o755)
                report = json.loads(self.call("build", service, "--no-z3", "--require-code-proof", "-o", self.output, "--json").stdout)
                self.assertEqual((report["executable_proof"]["format"], report["executable_proof"]["exit_status"]), ("linux-riscv64", 0))
                self.call("check", service, "--no-z3", "--recheck", self.output)
                subprocess.run(["qemu-riscv64", self.output], check=True, timeout=30)

    def test_stale_library_fails_without_compiling_or_loading_it(self):
        self.output = self.work/"test.so"
        raw = image({"retries": assemble(RETRIES)})
        self.output.write_bytes(raw)
        args = dict(compiler=builds.COMPILER, recheck=self.output, cc="/no-cc", no_z3=True)
        source = builds.EXAMPLES/"retries.slop"
        with patch.object(native_proof, "apple_arm64", return_value=False), patch.object(library, "supported", return_value=True):
            report = library.build(source, ["retries"], **args)
            self.assertEqual(report["executable_sha256"], sha256(raw).hexdigest())
            self.source.write_text(source.read_text().replace(">=500", ">=501"))
            error = self.failure("code_mismatch", library.build, self.source, ["retries"], **args)
            self.assertEqual((error["inputs"], error["outcome"]), ({"code": 500}, {"out": 2, "source": 0}))
        self.assertEqual(self.output.read_bytes(), raw)


class Commands(unittest.TestCase):
    failure = apple.AppleImages.failure

    def setUp(self):
        self.enterContext(patch.object(native_proof, "apple_arm64", return_value=False))

    def test_every_exit_byte_and_nothing_else(self):
        for small in (False, True):
            for status in range(256):
                raw = command_image(assemble(f"li a0, {status}\n li a7, 94\n ecall", small=small))
                proof = native_proof.validate(raw, status)
                self.assertEqual((proof["format"], proof["exit_status"], proof["functions"][0]["instructions"]), ("linux-riscv64", status, 3))
                self.failure("code_mismatch", native_proof.validate, raw, (status+1) % 256)
        for text in ("li a7, 94\n li a0, 0\n ecall", "li a7, 94\n mv a0, a7\n ecall", "li a0, 94\n addi a7, a0, 0\n ecall",
                     "li a7, 90\n li a0, 0\n ecall", "li a0, 0\n ecall"):
            status = 94 if "a7\n" in text or "a0, 94" in text else 0
            raw = command_image(assemble(text))
            if "90" in text or text.count("li") < 2 and "mv" not in text and "addi" not in text:
                self.failure("code_format", native_proof.validate, raw, status)
            else:
                native_proof.validate(raw, status)

    def test_other_code_around_the_system_call(self):
        good = "li a0, 7\n li a7, 94\n ecall"
        native_proof.validate(command_image(assemble(good)), 7)
        for text in ("li a0, 7\n li a7, 93\n ecall", "li a7, 94\n ecall", "li a0, 256\n li a7, 94\n ecall", "li a0, -1\n li a7, 94\n ecall",
                     good+"\n ret", good+"\n ecall", "ecall\n"+good, "li a1, 0\n"+good, "li a0, 0\n"+good, "li a0, 7\n li a7, 94",
                     "mv a0, a1\n li a7, 94\n ecall", "addi a0, a0, 7\n li a7, 94\n ecall", "lbu a0, 0(zero)\n li a7, 94\n ecall",
                     "li a0, 7\n li a7, 94\n ebreak", "j next\nnext: "+good, "lui a0, 0\n"+good, "li a0, 7\n li a7, 94\n sub a0, a0, zero\n ecall", ""):
            with self.subTest(text=text):
                self.failure("code_format", native_proof.validate, command_image(assemble(text) if text else b""), 7)

    def test_header_and_mapping_changes(self):
        text = "li a0, 7\n li a7, 94\n ecall"
        raw = command_image(assemble(text))
        for flags, small in itertools.product(range(8), (False, True)):
            changed = command_image(assemble(text, small=small), flags=flags)
            if flags == 5 or flags == 4 and not small:
                native_proof.validate(changed, 7)
            else:
                self.failure("code_format", native_proof.validate, changed, 7)
        for size in range(len(raw)):
            self.failure("code_format", native_proof.validate, raw[:size], 7)
        for pos in (0, 4, 5, 6, 16, 18, 20, 24, 32, 52, 54, 56, 64, 68, 72, 80, 96, 104, 112, 120, 124, 128, 136, 152, 160, 168):
            with self.subTest(pos=pos):
                self.failure("code_format", native_proof.validate, altered(raw, pos, bytes([raw[pos] ^ 4])), 7)
        for bit in range(8*native_proof.START, 8*len(raw)):
            # A different exit or an unknown instruction are both good reasons.
            with self.assertRaises(verified.Failure):
                native_proof.validate(altered(raw, bit//8, bytes([raw[bit//8] ^ 1 << bit % 8])), 7)


if __name__ == "__main__":
    unittest.main()
