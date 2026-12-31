"""Recover exported function bytes using the loader's restricted ELF view."""

from dataclasses import dataclass
import struct

from .codeproof import fail
from .native_proof import HEADER, IDENT, MAX_SIZE, RISCV_FLAGS, RISCV64, SEGMENT, X86_64


SYMBOL = struct.Struct("<IBBHQQ")
DYNAMIC = struct.Struct("<QQ")
SECTION = struct.Struct("<IIQQQQIIQQ")
PREFIX = "slop_export_"
START = HEADER.size + 4*SEGMENT.size
AARCH64 = 183


def require(ok, reason):
    if not ok:
        fail("code_format", "invalid Slop shared library. " + reason)


def symbol_bucket(name, buckets):
    # The ELF System V lookup function. Check the actual chains used by
    # the loader, including collisions and the terminating zero.
    n = 0
    for byte in name:
        n = (n << 4) + byte & 0xffffffff
        high = n & 0xf0000000
        n = (n ^ (high >> 24)) & ~high
    return n % buckets


def architecture(raw, *, expected=None):
    require(START <= len(raw) <= MAX_SIZE, "file size is outside the supported range")
    machine = HEADER.unpack_from(raw)[2]
    require(machine in (X86_64, AARCH64, RISCV64) and (expected is None or machine == expected),
            "expected a Linux x86-64, ARM64 or RISC-V shared object")
    return machine


def layout(raw, *, machine=None):
    arch = architecture(raw, expected=machine)
    (ident, kind, _, version, entry, phoff, _, flags, size, phsize,
     count, _, _, _) = HEADER.unpack_from(raw)
    require((ident, kind, version, entry, phoff, size, phsize, count) ==
            (IDENT, 3, 1, 0, HEADER.size, HEADER.size, SEGMENT.size, 4) and
            flags in (RISCV_FLAGS if arch == RISCV64 else (0,)),
            "expected a Linux x86-64, ARM64 or RISC-V shared object")
    image, data, dynamic, stack = SEGMENT.iter_unpack(raw[phoff:START])
    end, length, total = image[5], dynamic[5], data[5]
    page = 65536 if arch == AARCH64 else 4096
    base = (end+page-1) & -page
    # GNU ld reserves four words on AArch64 and one on RISC-V even with no
    # bindings. The first holds _DYNAMIC. No tag can request a relocation or a PLT.
    require(START < end and base+total <= len(raw), "unexpected memory mapping or loading service")
    reserved = struct.pack("<4Q", base, 0, 0, 0)[:{AARCH64: 32, RISCV64: 8}.get(arch, 0)]
    require((total == length or total == length+len(reserved) and raw[base+length:base+total] == reserved) and
            image == (1, 5, 0, 0, 0, end, end, page) and
            data == (1, 6, base, base, base, total, total, page) and
            dynamic == (2, 6, base, base, base, length, length, 8) and
            stack[:-1] == (0x6474e551, 6, 0, 0, 0, 0, 0) and stack[-1] in (0, 1, 8, 16),
            "unexpected memory mapping or loading service")
    require(length % DYNAMIC.size == 0, "incomplete dynamic table")
    entries, table = list(DYNAMIC.iter_unpack(raw[base:base+length])), {}
    if arch == RISCV64 and entries[5:8] == [(7, 0), (8, 0), (9, 24)]:
        del entries[5:8]  # GNU ld always describes a relocation table here. This one has no entries.
    require(len(entries) > 5, "incomplete dynamic table")
    # Only DT_HASH, STRTAB, SYMTAB, STRSZ and SYMENT, then zeroes.
    # In particular, no relocation, dependency, initializer or finalizer.
    for i, (tag, value) in enumerate(entries):
        if i < 5:
            require(tag in (4, 5, 6, 10, 11) and tag not in table, "unexpected dynamic tag")
            table[tag] = value
        else:
            require(tag == value == 0, "missing terminator or trailing loader entries")
    require(table[11] == SYMBOL.size, "wrong symbol width")
    return end, table[4], table[6], table[5], table[10]


def sections(raw, end, count, local, hashes, symtab, strings, size):
    """A linker reads these headers instead of the ones that the loader uses.

    Both have to describe the same tables. Otherwise "cc caller.c ./filter.so"
    could take a function from another file, or from code hidden in this one.
    """
    data = SEGMENT.unpack_from(raw, HEADER.size+SEGMENT.size)
    base, length = data[2], SEGMENT.unpack_from(raw, HEADER.size+2*SEGMENT.size)[5]
    got = [(b".got", 1, 3, base+length, base+length, data[5]-length, 0, 0, 8)] if data[5] != length else []
    _, _, _, _, _, _, start, _, _, _, _, width, rows, last = HEADER.unpack_from(raw)
    require((width, rows, last) == (SECTION.size, 7+len(got), 6+len(got)) and start+rows*width <= len(raw),
            "unexpected section header table")
    table = list(SECTION.iter_unpack(raw[start:start+rows*width]))
    names = raw[table[last][4]:table[last][4]+table[last][5]]
    code = table[4]
    # Type, flags, address, offset, size, links to other sections and the size of an entry.
    # The alignment and the place of the names vary between linkers and change nothing.
    for (name, *found, _, entry), (label, *expected) in zip(table, (
            (b"", 0, 0, 0, 0, 0, 0, 0, 0),
            (b".hash", 5, 2, START, START, hashes, 2, 0, 4),
            (b".dynsym", 11, 2, symtab, symtab, count*SYMBOL.size, 3, local, SYMBOL.size),
            (b".dynstr", 3, 2, strings, strings, size, 0, 0, 0),
            (b".text", 1, 6, code[3], code[3], code[5], 0, 0, 0),
            (b".dynamic", 6, 3, base, base, length, 3, 0, DYNAMIC.size),
            *got,
            (b".shstrtab", 3, 0, 0, table[last][4], table[last][5], 0, 0, 0)), strict=True):
        require([*found, entry] == expected and names.startswith(label+b"\0", name),
                "unexpected section " + (label.decode() or "header"))
    require(strings+size <= code[3] <= code[3]+code[5] <= end, "code section outside the code mapping")
    return code[3], code[3]+code[5]


@dataclass(frozen=True)
class Function:
    raw: bytes
    start: int
    end: int
    gaps: tuple

    @property
    def code(self):
        return self.raw[self.start:self.end]

    def external_trap(self, target):
        # GCC can put a cold UD2 outside the symbol. Both bytes must
        # belong to executable space outside all exports and metadata.
        pos = self.start + target
        return (any(lo <= pos and pos+2 <= hi for lo, hi in self.gaps)
                and self.raw[pos:pos+2] == b"\x0f\x0b")


def functions(raw, names, *, machine=None):
    """Accept only a closed lookup table with disjoint, in-bounds bodies."""
    end, lookup, symtab, strings, size = layout(raw, machine=machine)
    expected = {(PREFIX+name).encode(): name for name in names}
    require(lookup == START and lookup+8 <= end, "bad symbol lookup address")
    buckets, count = struct.unpack_from("<II", raw, lookup)
    # The table starts with an empty symbol. GNU ld for RISC-V adds a local one for .text.
    local = 2 if architecture(raw) == RISCV64 and count == len(expected)+2 else 1
    require(1 <= buckets <= 512 and count == len(expected)+local, "unexpected symbol count")
    require(lookup + 4*(2+buckets+count) <= symtab and symtab % 8 == 0 and
            symtab + count*SYMBOL.size == strings and size >= 1 and strings+size < end,
            "invalid symbol or string table span")
    first, last = sections(raw, end, count, local, 4*(2+buckets+count), symtab, strings, size)
    heads = struct.unpack_from(f"<{buckets}I", raw, lookup+8)
    chain = struct.unpack_from(f"<{count}I", raw, lookup+8+4*buckets)
    text = raw[strings:strings+size]
    unnamed = bytes(SYMBOL.size) + SYMBOL.pack(0, 3, 0, 4, first, 0)
    require(not any(chain[:local]) and text[0] == text[-1] == 0 and
            raw[symtab:symtab+local*SYMBOL.size] == unnamed[:local*SYMBOL.size], "bad symbol table sentinel")
    found = {}
    used = set()
    for bucket, index in enumerate(heads):
        while index:
            require(local <= index < count and index not in used, "invalid or repeated symbol index")
            used.add(index)
            offset, info, visibility, section, address, length = SYMBOL.unpack_from(raw, symtab+index*SYMBOL.size)
            require(0 < offset < size and (info, visibility, section) == (0x12, 0, 4),
                    "expected a defined global function")
            name = text[offset:text.index(0, offset)]
            require(name in expected and symbol_bucket(name, buckets) == bucket,
                    "unrequested or unreachable symbol")
            key = expected[name]
            require(key not in found and first <= address < address+length <= last,
                    "duplicate name or body outside code mapping")
            found[key] = (address, address+length)
            index = chain[index]
    require(found.keys() == set(expected.values()),
            "missing requested export")
    gaps = []
    previous = first
    for lo, hi in sorted(found.values()):
        require(lo >= previous, "overlapping function bodies")
        if lo > previous:
            gaps.append((previous, lo))
        previous = hi
    if previous < last:
        gaps.append((previous, last))
    outside = tuple(gaps)
    return {name: Function(raw, lo, hi, outside) for name, (lo, hi) in found.items()}
