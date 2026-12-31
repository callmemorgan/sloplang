"""Validate a linked native command without loading or executing it."""

import os
import struct
import sys

from .codeproof import closed_command, fail, profile


HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
SEGMENT = struct.Struct("<IIQQQQQQ")
IDENT = b"\x7fELF\x02\x01\x01" + bytes(9)
BASE = 0x400000
START = HEADER.size + 2 * SEGMENT.size
MAX_SIZE = 1024 * 1024
X86_64 = 62
RISCV64 = 243
# The LP64D calling convention. The lowest bit says that there are 16-bit instructions.
RISCV_FLAGS = (4, 5)


def linux_x86_64():
    return sys.platform.startswith("linux") and os.uname().machine in ("x86_64", "amd64")


def linux_riscv64():
    return sys.platform.startswith("linux") and os.uname().machine == "riscv64"


def apple_arm64():
    return sys.platform == "darwin" and os.uname().machine == "arm64"


def supported(bits):
    return bits == 64 and (linux_x86_64() or linux_riscv64() or apple_arm64())


def standalone(program):
    return supported(program.data["usize_bits"]) and closed_command(program)


def select(program, *, required=False):
    """Return the expected byte and its source justification."""
    if not supported(program.data["usize_bits"]):
        if required:
            fail("code_profile", "native code proofs require Linux x86-64, Linux riscv64, or macOS arm64")
        return None
    spec = profile(program, required=required)
    return None if spec is None else (spec.status, spec.exit_check)


def inline_functions(code):
    # Even at -O3 GCC 13 can leave a call to a helper whose arguments
    # are constants. Only the generated, acyclic Slop computation needs
    # forced inlining. Keep the regular headers and hosted builds intact.
    headers = b'#include "system.h"\n'
    if code.count(headers) != 1:
        fail("code_format", "expected one system header before the Slop definitions")
    return code.replace(headers, headers + b"#undef SL_LOCAL\n"
                        b"#define SL_LOCAL static inline __attribute__((unused, always_inline))\n")


def command(code, entry):
    # Compile the actual body. No expected answer is passed to the backend.
    # Freestanding commands cannot call the hosted error printer. Any
    # surviving trap or helper call still fails instruction validation.
    code = b"#define SLOP_VERIFIED_COMMAND 1\n" + inline_functions(code)
    evaluate = "sl_main(); size_t status = 0;" if entry.result == "Unit" else "size_t status = sl_main() % 256u;"
    if apple_arm64():
        # LC_MAIN calls this function directly. The linker discards the hosted main.
        return code + ("\nint slop_entry(void) { " + evaluate + " return (int)status; }\n").encode()
    return code + ("""
#if !defined(__linux__) || !defined(__LP64__) || !defined(__x86_64__) && !defined(__riscv)
#error "native code proof requires Linux x86-64 or riscv64"
#endif
#include <sys/syscall.h>
__attribute__((noreturn)) void _start(void) {
    """ + evaluate + """
#ifdef __riscv
    register size_t number __asm__("a7") = SYS_exit_group;
    register size_t result __asm__("a0") = status;
    __asm__ volatile("ecall" :: "r"(number), "r"(result) : "memory");
#else
    __asm__ volatile("syscall" :: "a"((size_t)SYS_exit_group), "D"(status) : "rcx","r11","memory");
#endif
    __builtin_unreachable();
}
""").encode()


def unit(data):
    """The size that every instruction in a RISC-V file is a multiple of. Without 16-bit ones, it runs on more processors."""
    return 2 if HEADER.unpack_from(data)[7] & 1 else 4


def instructions(data):
    """The machine that a command runs on, and its code from the entry point to the end."""
    if len(data) < START or len(data) > MAX_SIZE:
        fail("code_format", "invalid native command size")
    (ident, kind, arch, version, entry, phoff, _, flags, size, phsize,
     count, _, _, _) = HEADER.unpack_from(data)
    # Use exactly the loader's entry and mappings. Section names, symbols
    # and all other non-loaded metadata carry no evidence of behavior.
    if ((ident, kind, version, entry, phoff, size, phsize, count) !=
            (IDENT, 2, 1, BASE+START, HEADER.size, HEADER.size, SEGMENT.size, 2) or
            flags not in {X86_64: (0,), RISCV64: RISCV_FLAGS}.get(arch, ())):
        fail("code_format", "expected a freestanding Linux x86-64 or riscv64 command")
    image = SEGMENT.unpack_from(data, phoff)
    stack = SEGMENT.unpack_from(data, phoff + phsize)
    end = image[5]
    if (not START < end <= len(data) or
            image != (1, 5, 0, BASE, BASE, end, end, 4096) or
            stack[:-1] != (0x6474e551, 6, 0, 0, 0, 0, 0) or stack[-1] not in (0, 1, 8, 16)):
        fail("code_format", "expected a single read-only code mapping and a non-executable stack")
    return arch, data[entry-BASE:end]


def x86_64(code):
    """The exit status and the number of instructions up to the system call."""
    pos = steps = 0
    registers = {}
    if code.startswith(b"\xf3\x0f\x1e\xfa"):  # endbr64 at the entry point
        pos, steps = 4, 1
    # A 32-bit write clears the high half. Only a fully defined register
    # can supply a copy. No instruction can observe flags, read memory,
    # branch or reach a second system call.
    while pos < len(code) and len(registers) < 2:
        op = code[pos]
        if op in (0xb8, 0xbf) and pos+5 <= len(code):
            register = op - 0xb8
            value = int.from_bytes(code[pos+1:pos+5], "little")
            pos += 5
        elif code[pos:pos+3] == b"\x48\x89\xc7" and 0 in registers:
            # GCC can reuse the exit_group number for status 231.
            register, value = 7, registers[0]
            pos += 3
        elif code[pos:pos+2] in (b"\x31\xff", b"\x33\xff"):
            register, value = 7, 0
            pos += 2
        else:
            fail("code_format", f"unexpected native instruction at entry byte {pos}")
        if register in registers:
            fail("code_format", "duplicate register initialization")
        registers[register] = value
        steps += 1
    if code[pos:] != b"\x0f\x05" or registers.get(0) != 231 or 7 not in registers:
        fail("code_format", "expected an unconditional Linux exit_group")
    return registers[7], steps+1


def riscv64(code, unit):
    from .riscv64_flow import decode
    pos = steps = 0
    registers = {0: 0}
    # Only constants and copies of them can reach the two registers that
    # the system call reads. Nothing else can come before or after it.
    while (word := decode(code, pos)) and word.op != "ecall":
        if word.op == "addi" and word.rs1 in registers:
            value = (registers[word.rs1]+word.imm) % (1 << 64)
        elif word.op == "add" and word.rs1 == 0 and word.rs2 in registers:
            value = registers[word.rs2]
        else:
            fail("code_format", f"unexpected native instruction at entry byte {pos}")
        if word.size % unit:
            fail("code_format", "found a 16-bit instruction in a file that denies having any")
        if word.rd not in (10, 17) or word.rd in registers:
            fail("code_format", "duplicate or unexpected register initialization")
        registers[word.rd] = value
        pos += word.size
        steps += 1
    if word is None or pos+word.size != len(code) or registers.get(17) != 94 or 10 not in registers:
        fail("code_format", "expected an unconditional Linux exit_group")
    return registers[10], steps+1


def validate(data, expected):
    """Prove a concrete trace from a completely unknown initial register file."""
    if apple_arm64():
        from .arm64_proof import command
        return command(data, expected)
    arch, code = instructions(data)
    status, steps = riscv64(code, unit(data)) if arch == RISCV64 else x86_64(code)
    if status > 255:
        fail("code_format", "expected a normalized exit status in the range 0 through 255")
    if status != expected:
        fail("code_mismatch", f"native code exits with {status} instead of {expected}",
             function="_start", witness="executable", outcome={"status": status}, expected=expected)
    return {"format": "linux-riscv64" if arch == RISCV64 else "linux-x86_64", "exit_status": expected,
            "obligations": 1, "entry": BASE+START,
            "functions": [{"name": "_start", "instructions": steps, "obligations": 1}]}
