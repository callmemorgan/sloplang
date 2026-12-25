"""Recover exported function bytes using the loader's restricted ELF view."""

from dataclasses import dataclass
import struct

from .codeproof import fail
from .native_proof import HEADER, IDENT, MAX_SIZE, SEGMENT


SYMBOL = struct.Struct("<IBBHQQ")
DYNAMIC = struct.Struct("<QQ")
SECTION = struct.Struct("<IIQQQQIIQQ")
PREFIX = "slop_export_"
START = HEADER.size + 4*SEGMENT.size


def require(ok, reason):
    if not ok:
        fail("code_format", "invalid Slop shared library. " + reason)


def symbol_bucket(name, buckets):
    # The ELF System V lookup function. Check the actual chains used by
    # the loader, including collisions and the terminating zero.
    n = 0
    for byte in name:
        n = (n << 4) + byte
        high = n & 0xf0000000
        n = (n ^ (high >> 24)) & ~high
    return n % buckets


def layout(raw):
    require(START <= len(raw) <= MAX_SIZE, "file size is outside the supported range")
    (ident, kind, arch, version, entry, phoff, _, flags, size, phsize,
     count, _, _, _) = HEADER.unpack_from(raw)
    require((ident, kind, arch, version, entry, phoff, flags, size, phsize, count) ==
            (IDENT, 3, 62, 1, 0, HEADER.size, 0, HEADER.size, SEGMENT.size, 4),
            "expected a Linux x86-64 shared object")
    image, data, dynamic, stack = SEGMENT.iter_unpack(raw[phoff:START])
    end, length = image[5], data[5]
    base = (end+4095) & ~4095
    require(START < end and base+length <= len(raw) and
            image == (1, 5, 0, 0, 0, end, end, 4096) and
            data == (1, 6, base, base, base, length, length, 4096) and
            dynamic == (2, 6, base, base, base, length, length, 8) and
            stack[:-1] == (0x6474e551, 6, 0, 0, 0, 0, 0) and stack[-1] in (0, 1, 8, 16),
            "unexpected memory mapping or loading service")
    require(length >= 6*DYNAMIC.size and length % DYNAMIC.size == 0, "incomplete dynamic table")
    table = {}
    # Only DT_HASH, STRTAB, SYMTAB, STRSZ and SYMENT, then zeroes.
    # In particular, no relocation, dependency, initializer or finalizer.
    for i, (tag, value) in enumerate(DYNAMIC.iter_unpack(raw[base:base+length])):
        if i < 5:
            require(tag in (4, 5, 6, 10, 11) and tag not in table, "unexpected dynamic tag")
            table[tag] = value
        else:
            require(tag == value == 0, "missing terminator or trailing loader entries")
    require(table[11] == SYMBOL.size, "wrong symbol width")
    return end, table[4], table[6], table[5], table[10]


def sections(raw, end, count, hashes, symtab, strings, size):
    """A linker reads these headers instead of the ones that the loader uses.

    Both have to describe the same tables. Otherwise "cc caller.c ./filter.so"
    could take a function from another file, or from code hidden in this one.
    """
    base = (end+4095) & ~4095
    length = SEGMENT.unpack_from(raw, HEADER.size+SEGMENT.size)[5]
    _, _, _, _, _, _, start, _, _, _, _, width, rows, last = HEADER.unpack_from(raw)
    require((width, rows, last) == (SECTION.size, 7, 6) and start+rows*width <= len(raw),
            "unexpected section header table")
    table = list(SECTION.iter_unpack(raw[start:start+rows*width]))
    names = raw[table[last][4]:table[last][4]+table[last][5]]
    code = table[4]
    # Type, flags, address, offset, size, links to other sections and the size of an entry.
    # The alignment and the place of the names vary between linkers and change nothing.
    for (name, *found, _, entry), (label, *expected) in zip(table, (
            (b"", 0, 0, 0, 0, 0, 0, 0, 0),
            (b".hash", 5, 2, START, START, hashes, 2, 0, 4),
            (b".dynsym", 11, 2, symtab, symtab, count*SYMBOL.size, 3, 1, SYMBOL.size),
            (b".dynstr", 3, 2, strings, strings, size, 0, 0, 0),
            (b".text", 1, 6, code[3], code[3], code[5], 0, 0, 0),
            (b".dynamic", 6, 3, base, base, length, 3, 0, DYNAMIC.size),
            (b".shstrtab", 3, 0, 0, table[last][4], table[last][5], 0, 0, 0)), strict=True):
        require([*found, entry] == expected and names.startswith(label+b"\0", name),
                "unexpected section " + (label.decode() or "header"))
    require(strings+size <= code[3] <= code[3]+code[5] <= end, "code section outside the code mapping")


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


def functions(raw, names):
    """Accept only a closed lookup table with disjoint, in-bounds bodies."""
    end, lookup, symtab, strings, size = layout(raw)
    expected = {(PREFIX+name).encode(): name for name in names}
    require(lookup == START and lookup+8 <= end, "bad symbol lookup address")
    buckets, count = struct.unpack_from("<II", raw, lookup)
    require(1 <= buckets <= 512 and count == len(expected)+1, "unexpected symbol count")
    require(lookup + 4*(2+buckets+count) <= symtab and symtab % 8 == 0 and
            symtab + count*SYMBOL.size == strings and size >= 1 and strings+size < end,
            "invalid symbol or string table span")
    sections(raw, end, count, 4*(2+buckets+count), symtab, strings, size)
    heads = struct.unpack_from(f"<{buckets}I", raw, lookup+8)
    chain = struct.unpack_from(f"<{count}I", raw, lookup+8+4*buckets)
    text = raw[strings:strings+size]
    require(chain[0] == 0 and text[0] == text[-1] == 0 and not any(raw[symtab:symtab+SYMBOL.size]),
            "bad symbol table sentinel")
    found = {}
    used = set()
    for bucket, index in enumerate(heads):
        while index:
            require(0 < index < count and index not in used, "invalid or repeated symbol index")
            used.add(index)
            offset, info, visibility, section, address, length = SYMBOL.unpack_from(raw, symtab+index*SYMBOL.size)
            require(0 < offset < size and (info, visibility, section) == (0x12, 0, 4),
                    "expected a defined global function")
            name = text[offset:text.index(0, offset)]
            require(name in expected and symbol_bucket(name, buckets) == bucket,
                    "unrequested or unreachable symbol")
            key = expected[name]
            require(key not in found and strings+size <= address < address+length <= end,
                    "duplicate name or body outside code mapping")
            found[key] = (address, address+length)
            index = chain[index]
    require(found.keys() == set(expected.values()),
            "missing requested export")
    gaps = []
    previous = strings+size
    for lo, hi in sorted(found.values()):
        require(lo >= previous, "overlapping function bodies")
        if lo > previous:
            gaps.append((previous, lo))
        previous = hi
    if previous < end:
        gaps.append((previous, end))
    outside = tuple(gaps)
    return {name: Function(raw, lo, hi, outside) for name, (lo, hi) in found.items()}
