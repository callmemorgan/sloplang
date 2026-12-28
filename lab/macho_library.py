"""Read the restricted, thin arm64 Mach-O images emitted by the native builder.

No dependency on the host loader or disassembler. An export must have the
same address in dyld's export trie, the nlist table and LC_FUNCTION_STARTS.
Private functions have local text symbols and no export trie entries.
Only dyld and libSystem may participate in startup. Code signing and whether
macOS will allow the file to load are outside the instruction proof.
"""

import struct

from .codeproof import MAX_EXPORTS, fail
from .native_proof import MAX_SIZE


HEADER = struct.Struct("<8I")
SEGMENT = struct.Struct("<II16s4Q4I")
SECTION = struct.Struct("<16s16sQQ8I")
SYMBOL = struct.Struct("<IBBHQ")
PAGE = 16384
BASE = 1 << 32
PREFIX = b"_slop_export_"
ENTRY = b"_slop_entry"
IMAGE = b"__mh_execute_header"
SYSTEM = b"/usr/lib/libSystem.B.dylib"

LC_SEGMENT_64, LC_SYMTAB, LC_DYSYMTAB = 0x19, 2, 0xb
LC_LOAD_DYLIB, LC_ID_DYLIB, LC_LOAD_DYLINKER = 0xc, 0xd, 0xe
LC_UUID, LC_CODE_SIGNATURE, LC_FUNCTION_STARTS, LC_DATA_IN_CODE = 0x1b, 0x1d, 0x26, 0x29
LC_SOURCE_VERSION, LC_BUILD_VERSION = 0x2a, 0x32
LC_MAIN, LC_EXPORTS, LC_FIXUPS = 0x80000028, 0x80000033, 0x80000034


def require(ok, reason):
    if not ok:
        fail("code_format", "invalid arm64 Mach-O image. " + reason)


def uleb(data, pos):
    # All supported offsets fit within a 1 MiB file. Reject overlong
    # encodings so that different readers cannot disagree on their ends.
    n = 0
    for shift in (0, 7, 14):
        require(pos < len(data), "truncated variable-length integer")
        byte = data[pos]
        pos += 1
        n |= (byte & 127) << shift
        if byte < 128:
            require(not shift or byte, "noncanonical variable-length integer")
            return n, pos
    require(False, "oversized variable-length integer")


def exports(data, expected):
    """Accept only regular, non-weak definitions with unambiguous lookup."""
    todo = [(0, b"")]
    seen, spans, found = set(), [], {}
    while todo:
        start, name = todo.pop()
        require(start not in seen and len(seen) <= 2*len(expected), "repeated or excessive trie node")
        seen.add(start)
        size, pos = uleb(data, start)
        if size:
            end = pos + size
            flags, pos = uleb(data, pos)
            address, pos = uleb(data, pos)
            require(pos == end and flags == 0 and name in expected and name not in found,
                    "unexpected export, alias or resolver")
            found[name] = address
        require(pos < len(data), "missing trie child count")
        children = data[pos]
        pos += 1
        require((size or children) and children <= len(expected), "invalid trie child count")
        initials = set()
        for _ in range(children):
            end = data.find(b"\0", pos)
            require(end > pos and data[pos] not in initials, "ambiguous export name")
            initials.add(data[pos])
            child = name + data[pos:end]
            require(any(key.startswith(child) for key in expected), "unrequested export")
            target, pos = uleb(data, end+1)
            todo.append((target, child))
        spans.append((start, pos))
    previous = 0
    for lo, hi in sorted(spans):
        require(lo >= previous and not any(data[previous:lo]), "overlapping or hidden trie entries")
        previous = hi
    require(not any(data[previous:]) and found.keys() == expected, "missing or trailing exports")
    return found


def commands(raw, library):
    require(HEADER.size <= len(raw) <= MAX_SIZE, "file size outside supported range")
    magic, cpu, subtype, kind, count, length, flags, reserved = HEADER.unpack_from(raw)
    require((magic, cpu, subtype, reserved) == (0xfeedfacf, 0x100000c, 0, 0) and
            (kind, flags) == ((6, 0x100085) if library else (2, 0x200085)),
            "expected a thin arm64 " + ("dylib" if library else "executable"))
    sizes = {LC_UUID: 24, LC_FIXUPS: 16, LC_EXPORTS: 16, LC_SYMTAB: 24, LC_DYSYMTAB: 80,
             LC_BUILD_VERSION: 32, LC_SOURCE_VERSION: 16, LC_LOAD_DYLIB: 56,
             LC_FUNCTION_STARTS: 16, LC_DATA_IN_CODE: 16, LC_CODE_SIGNATURE: 16}
    if library:
        sizes[LC_ID_DYLIB] = None
    else:
        sizes.update({LC_LOAD_DYLINKER: 32, LC_MAIN: 24})
    pos = HEADER.size
    end = pos + length
    require(count == len(sizes) + (2 if library else 3) and end < len(raw), "bad load command table")
    segments, table = [], {}
    for _ in range(count):
        require(pos+8 <= end, "truncated load command")
        tag, size = struct.unpack_from("<II", raw, pos)
        require(size >= 8 and size % 8 == 0 and pos+size <= end, "invalid load command size")
        cmd = raw[pos:pos+size]
        if tag == LC_SEGMENT_64:
            require(size in (SEGMENT.size, SEGMENT.size+SECTION.size), "bad segment size")
            segments.append(cmd)
        else:
            require(tag in sizes and tag not in table and sizes[tag] in (size, None),
                    "unexpected or repeated load command")
            table[tag] = cmd
        pos += size
    require(pos == end and table.keys() == sizes.keys(), "incomplete load commands")
    return end, segments, table


def mapping(raw, end, segments, library):
    base = 0 if library else BASE
    if not library:
        require(segments.pop(0) == SEGMENT.pack(LC_SEGMENT_64, SEGMENT.size, b"__PAGEZERO",
                                                0, BASE, 0, 0, 0, 0, 0, 0), "wrong page zero")
    text, link = segments
    size = SEGMENT.unpack_from(text)[6]
    require(size % PAGE == 0 and end < size < len(raw) and
            text[:SEGMENT.size] == SEGMENT.pack(LC_SEGMENT_64, SEGMENT.size+SECTION.size, b"__TEXT",
                                                base, size, 0, size, 5, 5, 1, 0),
            "expected a single read-only executable mapping")
    length = len(raw)-size
    require(link == SEGMENT.pack(LC_SEGMENT_64, SEGMENT.size, b"__LINKEDIT", base+size,
                                 (length+PAGE-1) & -PAGE, size, length, 1, 1, 0, 0),
            "bad read-only link metadata mapping")
    section = text[SEGMENT.size:]
    _, _, _, length, start, *_ = SECTION.unpack(section)
    stop = start + length
    require(section == SECTION.pack(b"__text", b"__TEXT", base+start, length, start, 2,
                                    0, 0, 0x80000400, 0, 0, 0) and
            end <= start < stop <= size and start % 4 == length % 4 == 0 and
            not any(raw[end:start]) and not any(raw[stop:size]), "invalid code section or padding")
    return start, stop, size


def path(cmd, offset):
    require(len(cmd) > offset and struct.unpack_from("<I", cmd, 8)[0] == offset,
            "bad load path offset")
    name, zero, pad = cmd[offset:].partition(b"\0")
    require(zero and not any(pad), "invalid load path")
    return name


def layout(raw, library, filename=None):
    end, segments, table = commands(raw, library)
    start, stop, link = mapping(raw, end, segments, library)
    require(path(table[LC_LOAD_DYLIB], 24) == SYSTEM and
            struct.unpack_from("<I", table[LC_BUILD_VERSION], 8)[0] == 1 and
            struct.unpack_from("<II", table[LC_BUILD_VERSION], 20) == (1, 3),
            "expected only macOS and libSystem")
    if library:
        name = path(table[LC_ID_DYLIB], 24)
        prefix = b"@loader_path/"
        leaf = name[len(prefix):]
        require(name.startswith(prefix) and leaf not in (b"", b".", b"..") and b"/" not in leaf and
                (filename is None or leaf == filename), "unexpected dylib install name")
    else:
        require(path(table[LC_LOAD_DYLINKER], 12) == b"/usr/lib/dyld" and
                struct.unpack_from("<QQ", table[LC_MAIN], 8) == (start, 0), "wrong command entry point")

    def span(tag):
        off, size = struct.unpack_from("<II", table[tag], 8)
        require(link <= off <= off+size <= len(raw), "metadata outside __LINKEDIT")
        return off, off+size

    fix, fix_end = span(LC_FIXUPS)
    trie, trie_end = span(LC_EXPORTS)
    starts, starts_end = span(LC_FUNCTION_STARTS)
    data, data_end = span(LC_DATA_IN_CODE)
    signature, final = span(LC_CODE_SIGNATURE)
    symbols, count, strings, length = struct.unpack_from("<4I", table[LC_SYMTAB], 8)
    require(fix == link and fix_end <= trie < trie_end <= starts < starts_end <= data == data_end <=
            symbols < strings <= strings+length <= signature < final == len(raw) and
            1 <= count <= MAX_EXPORTS and symbols+count*SYMBOL.size == strings,
            "invalid or overlapping link tables")
    # Empty starts-in-image, no imports, no chained pointers in any segment.
    n = 2 if library else 3
    offset = 32 + 4*(n+1)
    empty = struct.pack("<9I", 0, 32, offset, offset, 0, 1, 0, 0, n)
    require(fix_end-fix >= offset and raw.startswith(empty, fix) and not any(raw[fix+len(empty):fix_end]),
            "unexpected dynamic fixups")
    dynamic = struct.unpack_from("<18I", table[LC_DYSYMTAB], 8)
    local = dynamic[1]
    require((not local or library and local < count) and
            dynamic == (0, local, local, count-local, count, 0) + (0,)*12,
            "unexpected imports or relocations")
    return (start, stop, raw[trie:trie_end], raw[starts:starts_end],
            raw[symbols:strings], raw[strings:strings+length], local)


def bodies(raw, names=None, *, filename=None):
    library = names is not None
    start, stop, trie, starts, symbols, strings, local = layout(raw, library, filename)
    expected = {PREFIX+name.encode(): name for name in names} if library else {ENTRY: "_start", IMAGE: None}
    found = exports(trie, expected.keys())
    require(len(symbols) == (local+len(expected))*SYMBOL.size, "wrong symbol count")
    seen, helpers = set(), []
    for i, (offset, kind, section, flags, address) in enumerate(SYMBOL.iter_unpack(symbols)):
        end = strings.find(b"\0", offset)
        require(end > offset, "bad symbol name")
        name = strings[offset:end]
        if i < local:
            require((kind, section, flags) == (14, 1, 0) and not name.startswith(PREFIX) and name not in seen,
                    "expected a private text symbol")
            seen.add(name)
            helpers.append((address, f"@{i}"))
            continue
        require(name in found and name not in seen and (kind, section, flags) == (15, 1, 16 if name == IMAGE else 0)
                and address == found[name] + (0 if library else BASE), "symbol disagrees with export trie")
        seen.add(name)
    if not library:
        require(found.pop(IMAGE) == 0 and found[ENTRY] == start, "wrong entry symbol")
    positions = sorted(helpers + [(address, expected[name]) for name, address in found.items()])
    require(positions[0][0] == start, "code before first function")
    pos = previous = 0
    result = {}
    for i, (address, name) in enumerate(positions):
        delta, pos = uleb(starts, pos)
        end = positions[i+1][0] if i+1 < len(positions) else stop
        require(delta and previous+delta == address and address % 4 == 0 and address < end <= stop,
                "invalid function boundary")
        result[name] = raw[address:end]
        previous = address
    require(pos < len(starts) and not any(starts[pos:]), "unexpected function starts")
    return start, result
