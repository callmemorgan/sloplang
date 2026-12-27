"""Validate a linked native command without loading or executing it."""

import os
import struct
import sys

if __package__:
    from .codeproof import closed_command, fail, profile
else:
    from codeproof import closed_command, fail, profile


HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
SEGMENT = struct.Struct("<IIQQQQQQ")
IDENT = b"\x7fELF\x02\x01\x01" + bytes(9)
BASE = 0x400000
START = HEADER.size + 2 * SEGMENT.size
MAX_SIZE = 1024 * 1024
FORMAT = "linux-x86_64"
EXIT_GROUP = 231


def linux_x86_64():
    return sys.platform.startswith("linux") and os.uname().machine in ("x86_64", "amd64")


def apple_arm64():
    return sys.platform == "darwin" and os.uname().machine == "arm64"


def supported(bits):
    return bits == 64 and (linux_x86_64() or apple_arm64())


def standalone(program):
    return supported(program.data["usize_bits"]) and closed_command(program)


def select(program, *, required=False):
    """Return the expected byte and its source justification."""
    if not supported(program.data["usize_bits"]):
        if required:
            fail("code_profile", "native code proofs require Linux x86-64 or macOS arm64")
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
#if !defined(__linux__) || !defined(__x86_64__) || defined(__ILP32__)
#error "native code proof requires Linux x86-64"
#endif
#include <sys/syscall.h>
__attribute__((noreturn)) void _start(void) {
    """ + evaluate + """
    __asm__ volatile("syscall" :: "a"((size_t)SYS_exit_group), "D"(status) : "rcx","r11","memory");
    __builtin_unreachable();
}
""").encode()


def instructions(data):
    if len(data) < START or len(data) > MAX_SIZE:
        fail("code_format", "invalid native command size")
    (ident, kind, arch, version, entry, phoff, _, flags, size, phsize,
     count, _, _, _) = HEADER.unpack_from(data)
    # Use exactly the loader's entry and mappings. Section names, symbols
    # and all other non-loaded metadata carry no evidence of behavior.
    if (ident, kind, arch, version, entry, phoff, flags, size, phsize, count) != (
            IDENT, 2, 62, 1, BASE+START, HEADER.size, 0, HEADER.size, SEGMENT.size, 2):
        fail("code_format", "expected a freestanding Linux x86-64 command")
    image = SEGMENT.unpack_from(data, phoff)
    stack = SEGMENT.unpack_from(data, phoff + phsize)
    end = image[5]
    if (not START < end <= len(data) or
            image != (1, 5, 0, BASE, BASE, end, end, 4096) or
            stack[:-1] != (0x6474e551, 6, 0, 0, 0, 0, 0) or stack[-1] not in (0, 1, 8, 16)):
        fail("code_format", "expected a single read-only code mapping and a non-executable stack")
    return data[entry-BASE:end]


def validate(data, expected):
    """Prove a concrete trace from a completely unknown initial register file."""
    if apple_arm64():
        from .arm64_proof import command
        return command(data, expected)
    code = instructions(data)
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
    if code[pos:] != b"\x0f\x05" or registers.get(0) != EXIT_GROUP or 7 not in registers:
        fail("code_format", "expected an unconditional Linux exit_group")
    status = registers[7]
    if status > 255:
        fail("code_format", "expected a normalized exit status in the range 0 through 255")
    if status != expected:
        fail("code_mismatch", f"native code exits with {status} instead of {expected}",
             function="_start", witness="executable", outcome={"status": status}, expected=expected)
    return {"format": FORMAT, "exit_status": expected, "obligations": 1, "entry": BASE+START,
            "functions": [{"name": "_start", "instructions": steps+1, "obligations": 1}]}
