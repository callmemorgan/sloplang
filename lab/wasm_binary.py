"""Decode the closed integer-only Wasm profile, without loading or running it.

Every function body must be accounted for by an export. A command may end
with a WASI proc_exit call. Libraries cannot import any functions.
"""

from dataclasses import dataclass

from .codeproof import MAX_EXPORTS


MAGIC = b"\0asm\x01\0\0\0"
EVIDENCE = "slop.evidence"
MAX_SIZE = 1024 * 1024
MAX_FUNCTIONS = MAX_EXPORTS + 1
TYPES = {0x7f: 32, 0x7e: 64}


class Invalid(ValueError):
    pass


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, size):
        end = self.pos + size
        if end > len(self.data):
            raise Invalid("truncated WebAssembly data")
        result = self.data[self.pos:end]
        self.pos = end
        return result

    def byte(self):
        return self.take(1)[0]

    def done(self):
        return self.pos == len(self.data)

    def finish(self):
        if not self.done():
            raise Invalid("unexpected trailing bytes")

    def integer(self, bits=32, *, signed=False):
        # Wasm permits padded LEB128 encodings, e.g. call relocations.
        value = 0
        for shift in range(0, bits, 7):
            byte = self.byte()
            value |= (byte & 127) << shift
            if byte < 128:
                if signed and byte & 64:
                    value -= 1 << (shift + 7)
                low = -(1 << (bits-1)) if signed else 0
                if not low <= value < low + (1 << bits):
                    raise Invalid("integer outside its encoded width")
                return value
        raise Invalid("overlong integer")

    def block(self):
        return Reader(self.take(self.integer()))

    def name(self):
        try:
            return self.take(self.integer()).decode("utf-8")
        except UnicodeError as exc:
            raise Invalid("malformed WebAssembly name") from exc

    def count(self, limit):
        n = self.integer()
        if n > limit:
            raise Invalid(f"more than {limit} entries in a vector")
        return n

    def width(self):
        ty = TYPES.get(self.byte())
        if ty is None:
            raise Invalid("expected an i32 or i64 value")
        return ty

    def signature(self):
        if self.byte() != 0x60:
            raise Invalid("expected a function type")
        return (tuple(self.width() for _ in range(self.count(32))),
                tuple(self.width() for _ in range(self.count(1))))

    def limits(self, cap, most):
        """A declared size and the largest it can grow to."""
        flag = self.byte()
        if flag not in (0, 1):
            raise Invalid("unsupported limits")
        minimum = self.count(cap)
        maximum = self.integer() if flag else most
        if not minimum <= maximum <= most:
            raise Invalid("invalid limits")
        return minimum, maximum


@dataclass(frozen=True)
class Module:
    exits: bool
    pages: tuple  # the size of the memory at the start and at most
    bodies: dict


def split(data):
    """Take one slop.evidence section off the end. The rest is what an engine runs.

    A caller that expects evidence asks for this first. read() still rejects
    every custom section, so no other check can overlook one.
    """
    source = Reader(data)
    if source.take(8) != MAGIC:
        raise Invalid("expected a WebAssembly 1 module")
    previous = 0
    while not source.done():
        start = source.pos
        tag = source.byte()
        section = source.block()
        if tag == 0:
            if previous != 10 or not source.done() or section.name() != EVIDENCE:
                raise Invalid(f"only one custom section named {EVIDENCE} may follow the code")
            return data[:start], section.data[section.pos:]
        if tag <= previous:
            raise Invalid(f"unexpected WebAssembly section {tag}")
        previous = tag
    return data, None


def read(data, signatures):
    if len(data) > MAX_SIZE:
        raise Invalid("module exceeds the code proof size limit")
    source = Reader(data)
    if source.take(8) != MAGIC:
        raise Invalid("expected a WebAssembly 1 module")
    sections = {}
    previous = 0
    while not source.done():
        tag = source.byte()
        if tag <= previous or tag not in (1, 2, 3, 4, 5, 6, 7, 10):
            why = ". It holds stored data, such as the bytes of a literal" if tag in (11, 12) else ""
            raise Invalid(f"unexpected WebAssembly section {tag}{why}")
        previous = tag
        sections[tag] = source.block()
    if not {1, 3, 5, 7, 10} <= sections.keys():
        raise Invalid("missing a required WebAssembly section")

    types = sections[1]
    table = [types.signature() for _ in range(types.count(MAX_FUNCTIONS + 1))]

    def signature(reader):
        index = reader.integer()
        if index >= len(table):
            raise Invalid("unknown function type")
        return table[index]

    exits = 2 in sections
    if exits:
        if "_start" not in signatures:
            raise Invalid("a WebAssembly library cannot import any functions")
        imports = sections[2]
        if (imports.integer() != 1 or imports.name() != "wasi_snapshot_preview1" or
                imports.name() != "proc_exit" or imports.byte() != 0 or
                signature(imports) != ((32,), ())):
            raise Invalid("only the WASI process exit import is supported")

    functions = sections[3]
    declared = [signature(functions) for _ in range(functions.count(MAX_FUNCTIONS))]
    if len(declared) != len(signatures):
        raise Invalid("expected exactly one body for each requested export")

    # Zig can emit an unused funcref table and a stack pointer. Neither
    # can be accessed by code in the proof profile or initialized by a host.
    if 4 in sections:
        refs = sections[4]
        if refs.integer() != 1 or refs.byte() != 0x70:
            raise Invalid("unexpected table declaration")
        refs.limits(1, 1)
    memory = sections[5]
    if memory.integer() != 1:
        raise Invalid("expected a single private memory")
    pages = memory.limits(256, 65536)
    if 6 in sections:
        glob = sections[6]
        if glob.integer() != 1 or glob.width() != 32 or glob.byte() != 1 or glob.byte() != 0x41:
            raise Invalid("unexpected global declaration")
        glob.integer(signed=True)
        if glob.byte() != 0x0b:
            raise Invalid("unexpected global initializer")

    exports = sections[7]
    indices = {}
    for _ in range(exports.count(MAX_FUNCTIONS + 1)):
        name, kind, index = exports.name(), exports.byte(), exports.integer()
        if name in indices:
            raise Invalid("duplicate export")
        if name == "memory" and kind == 2 and index == 0:
            indices[name] = None
            continue
        index -= int(exits)
        if (kind != 0 or name not in signatures or not 0 <= index < len(declared)
                or declared[index] != signatures[name] or index in indices.values()):
            raise Invalid(f"unexpected export or signature for {name!r}")
        indices[name] = index
    if indices.keys() != {*signatures, "memory"}:
        raise Invalid("export names do not match the proved interface")

    code = sections[10]
    if code.integer() != len(declared):
        raise Invalid("function count differs from code count")
    bodies = [code.block().data for _ in declared]
    for section in sections.values():
        section.finish()
    return Module(exits, pages, {name: bodies[indices[name]] for name in signatures})
