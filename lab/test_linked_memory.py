"""Linked code that writes leaves exactly the promised bytes and touches nothing else."""

from base64 import b64encode
from itertools import islice
import json
import random
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lab import codeproof, linked_memory, loop_samples, replay_terms, test_byte_contracts as binary
from lab import test_verified as builds, verified, wasm_binary, wasm_loops, wasm_proof
from lab.test_wasm_memory import OPS, EngineChecks, assemble, mutants, specs
from lab.test_wasm_proof import TYPES, prefixed, section


OPS.update({"i32.store": 0x36, "i64.store": 0x37, "i32.store16": 0x3b, "i64.store8": 0x3c, "i64.store16": 0x3d,
            "i64.store32": 0x3e, "i32.or": 0x72, "i32.xor": 0x73, "i64.lt_u": 0x54, "i64.shr_u": 0x88, "bulk": 0xfc})
COPY = """pub fn copy(in src:[u8],mut dst:[u8])->Unit !{state}
  requires src.len<=dst.len
  ensures all(0,dst.len,|i| dst[i]==(if i<src.len then src[i] else old(dst[i])))
= {
  for i in 0..src.len
    invariant all(0,dst.len,|j| dst[j]==(if j<i then src[j] else old(dst[j]))) { dst.set(i,src[i]) }
}
"""
LINE = """pub fn line(in src:[u8],mut dst:[u8])->usize !{state}
  ensures (out<=src.len && (out==src.len || src[out]==10) && all(0,out,|i| src[i]!=10)
           && all(0,dst.len,|i| dst[i]==(if i<out then src[i] else old(dst[i]))))
= {
  for i in 0..src.len
    invariant all(0,i,|j| src[j]!=10)
    invariant all(0,dst.len,|j| dst[j]==(if j<i then src[j] else old(dst[j]))) {
    if src[i]==10 { return i }
    if i<dst.len { dst.set(i,src[i]) }
  }
  src.len
}
"""
FILL = """pub fn fill(mut dst:[u8],x:u8)->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==x)
= {
  for i in 0..dst.len
    invariant all(0,i,|j| dst[j]==x) { dst.set(i,x) }
}
"""
REVERSE = """pub fn reverse(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==old(dst[dst.len-1-i]))
= {
  for i in 0..dst.len/2
    invariant all(0,dst.len,|j| dst[j]==(if j<i || j>=dst.len-i then old(dst[dst.len-1-j]) else old(dst[j]))) {
    let far=dst.len-1-i
    let a=dst[i]
    let b=dst[far]
    dst.set(i,b)
    dst.set(far,a)
  }
}
"""
SHIFT = """pub fn shift(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==(if i+1<dst.len then old(dst[i+1]) else old(dst[i])))
= {
  if dst.len<2 { return () }
  for i in 0..dst.len-1
    invariant all(0,dst.len,|j| dst[j]==(if j<i then old(dst[j+1]) else old(dst[j]))) {
    let next=dst[i+1]
    dst.set(i,next)
  }
}
"""
PUT = """pub fn put(mut dst:[u8],x:u32)->Bool !{state}
  ensures out==(dst.len>=4)
  ensures (if dst.len<4 then all(0,dst.len,|i| dst[i]==old(dst[i])) else
           dst[0]==x%256 && dst[1]==x/256%256 && dst[2]==x/65536%256 && dst[3]==x/16777216
           && all(4,dst.len,|i| dst[i]==old(dst[i])))
= {
  if dst.len<4 { return false }
  dst.set(0,u8(x%256))
  dst.set(1,u8(x/256%256))
  dst.set(2,u8(x/65536%256))
  dst.set(3,u8(x/16777216))
  true
}
"""
BOTH = """pub fn both(in src:[u8],mut a b:[u8])->Unit !{state}
  ensures all(0,a.len,|i| a[i]==(if i<src.len then src[i] else old(a[i])))
  ensures all(0,b.len,|i| b[i]==(if i<src.len then 255-src[i] else old(b[i])))
= {
  for i in 0..src.len
    invariant all(0,a.len,|j| a[j]==(if j<i then src[j] else old(a[j])))
    invariant all(0,b.len,|j| b[j]==(if j<i then 255-src[j] else old(b[j]))) {
    if i<a.len { a.set(i,src[i]) }
    if i<b.len { b.set(i,255-src[i]) }
  }
}
"""
TAKE = """pub fn take(in src:[u8],mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|j| dst[j]==(if j==0 && src.len>0 then src[0] else old(dst[j])))
= {
  if src.len>0 && dst.len>0 { dst.set(0,src[0]) }
}
"""
TWICE = """pub fn twice(mut dst:[u8],x y:u8)->Bool !{state}
  ensures out==(dst.len>=4)
  ensures (if dst.len<4 then all(0,dst.len,|i| dst[i]==old(dst[i])) else
           dst[0]==x && dst[1]==x && dst[2]==y && dst[3]==0 && all(4,dst.len,|i| dst[i]==old(dst[i])))
= {
  if dst.len<4 { return false }
  dst.set(0,x)
  dst.set(1,x)
  dst.set(2,y)
  dst.set(3,0)
  true
}
"""
MIX = """pub fn mix(in src:[u8],mut a b:[u8],x y:u32)->u32 !{state}
  ensures (out==0 && all(0,a.len,|i| a[i]==old(a[i])) && all(0,b.len,|i| b[i]==old(b[i])))
= 0
"""
FITS = "get {1}; extend; get {0}; extend; i64.add; memory.size 0; extend; i64.const 16; i64.shl; i64.gt_u; br_if 0;"
# Both are nonempty, and each one starts before the other ends.
APART = ("get {1}; i32.const 0; i32.ne; get {3}; i32.const 0; i32.ne; i32.and; get {0}; extend; get {2}; extend; get {3}; "
         "extend; i64.add; i64.lt_u; i32.and; get {2}; extend; get {0}; extend; get {1}; extend; i64.add; i64.lt_u; "
         "i32.and; br_if 0;")
ONE = FITS.format(0, 1)
TWO = ONE + FITS.format(2, 3) + APART.format(0, 1, 2, 3)
ROOM = "get 3; get 1; i32.lt_u; br_if 0;"
THREE = (ONE + FITS.format(2, 3) + FITS.format(4, 5) + APART.format(0, 1, 2, 3) + APART.format(0, 1, 4, 5) +
         APART.format(2, 3, 4, 5))


def module(code, name, inputs, results=(), locals_=4, memory=b"\x00\x01"):
    """A library with one export, some 32-bit locals after its arguments and one page of memory."""
    signature = b"\x60" + prefixed(b"".join(TYPES[t] for t in inputs)) + prefixed(b"".join(TYPES[t] for t in results))
    interface = b"\x02" + b"\x06memory\x02\x00" + prefixed(name.encode()) + b"\x00\x00"
    return (wasm_binary.MAGIC + section(1, b"\x01"+signature) + section(3, b"\x01\x00") +
            section(5, b"\x01"+memory) + section(7, interface) +
            section(10, b"\x01" + prefixed(bytes((1, locals_, 0x7f)) + assemble(code) + b"\x0b")))


def guarded(body, checks):
    return f"block; {checks} {body} end; unreachable"


def step(index, amount=1):
    return f"get {index}; i32.const {amount}; i32.add; set {index};"


# How each function looks from outside: its source, words and test, and a plain model of the call.
def copied(view, src, dst):
    if len(src) <= len(dst):  # Nothing is promised otherwise.
        dst[:len(src)] = src
        return ""


def first_line(view, src, dst):
    n = bytes(src).find(10) if 10 in src else len(src)
    count = min(n, len(dst))
    dst[:count] = src[:count]
    return str(n)


def filled(view, dst, x):
    dst[:] = bytes([x % 256])*len(dst)
    return ""


def turned(view, dst):
    dst[:] = bytes(dst)[::-1]
    return ""


def shifted(view, dst):
    if len(dst) > 1:
        dst[:-1] = bytes(dst[1:])
    return ""


def stored(view, dst, x):
    if len(dst) >= 4:
        dst[:4] = x.to_bytes(4, "little")
    return str(int(len(dst) >= 4))


def taken(view, src, dst):
    if src and dst:
        dst[0] = src[0]
    return ""


def doubled(view, dst, x, y):
    if len(dst) >= 4:
        dst[:4] = bytes((x % 256, x % 256, y % 256, 0))
    return str(int(len(dst) >= 4))


def split(view, src, a, b):
    a[:min(len(a), len(src))] = src[:min(len(a), len(src))]
    b[:min(len(b), len(src))] = bytes(255-x for x in src[:min(len(b), len(src))])
    return ""


# The kinds are r for a readable slice, w for a writable one and n for a number.
# A promise about the room in a buffer is no reason to leave out the test for it.
CALLS = {"copy": (COPY, "rw", (), TWO+ROOM, copied), "line": (LINE, "rw", (32,), TWO, first_line),
         "fill": (FILL, "wn", (), ONE, filled), "reverse": (REVERSE, "w", (), ONE, turned),
         "shift": (SHIFT, "w", (), ONE, shifted), "put": (PUT, "wn", (32,), ONE, stored),
         "both": (BOTH, "rww", (), THREE, split), "take": (TAKE, "rw", (), TWO, taken),
         "twice": (TWICE, "wnn", (32,), ONE, doubled)}
# The bodies start after the test of the slices. The first local after the arguments counts from zero.
LOAD, STORE = "get 0; get 4; i32.add; i32.load8_u 0 0;", "i32.store8 0 0;"
AT = "get 2; get 4; i32.add;"
DONE = "get 4; get 1; i32.ge_u; br_if 1;"
LOOP = f"block; loop; {DONE} {{}} {step(4)} br 0; end; end;"
MOVE = f"{AT} {LOAD} {STORE}"
COPIES = LOOP.format(MOVE)
SOME = "get 4; get 3; i32.lt_u; if; {} end;"
LINES = (f"block; loop; {DONE} {LOAD} i32.const 10; i32.eq; br_if 1; {SOME.format(MOVE)} {step(4)} br 0; end; end; "
         "get 4; return;")
EACH = "block; loop; get {0}; get 1; i32.ge_u; br_if 1; get 0; get {0}; i32.add; {1} " + "{2} br 0; end; end;"
FILLS = EACH.format(3, f"get 2; {STORE}", step(3))
SWAPS = f"""block; get 1; i32.eqz; br_if 0; get 1; i32.const 1; i32.sub; set 3;
    loop; get 2; get 3; i32.ge_u; br_if 1;
        get 0; get 2; i32.add; i32.load8_u 0 0; set 4;
        get 0; get 2; i32.add; get 0; get 3; i32.add; i32.load8_u 0 0; {STORE}
        get 0; get 3; i32.add; get 4; {STORE}
        {step(2)} {step(3, -1)} br 0; end; end;"""
SHIFTS = f"""block; get 1; i32.eqz; br_if 0; loop; get 2; i32.const 1; i32.add; get 1; i32.ge_u; br_if 1;
    get 0; get 2; i32.add; get 0; get 2; i32.add; i32.load8_u 0 1; {STORE} {step(2)} br 0; end; end;"""
PUTS = "get 1; i32.const 4; i32.lt_u; if; i32.const 0; return; end; {} i32.const 1; return;"
BYTES = " ".join(f"get 0; get 2; i32.const {8*i}; i32.shr_u; i32.store8 0 {i};" for i in range(4))
SPLITS = f"""block; loop; get 6; get 1; i32.ge_u; br_if 1; get 0; get 6; i32.add; i32.load8_u 0 0; set 7;
    get 6; get 3; i32.lt_u; if; get 2; get 6; i32.add; get 7; {STORE} end;
    get 6; get 5; i32.lt_u; if; get 4; get 6; i32.add; i32.const 255; get 7; i32.sub; {STORE} end; {step(6)} br 0; end; end;"""
END = "return;"


def mixed(rng):
    """Random reads and writes of all sizes in the first 24 bytes of three slices, some of them on one path only."""
    index = lambda: rng.choice(("", "", "get 6; i32.const 7; i32.and; i32.add;", "get 7; i32.const 3; i32.and; i32.add;"))
    place = lambda *bases: f"get {rng.choice(bases)}; {index()}"
    reads = ("i32.load8_u", "i32.load8_s", "i32.load16_u", "i32.load16_s", "i32.load", "i64.load", "i64.load32_u", "i64.load16_s")

    def word(depth=2):
        choices = [lambda: f"get {rng.randrange(6, 12)};", lambda: f"i32.const {rng.choice((0, 1, 255, 256, 65535, -1, 1 << 24))};"]
        if depth:
            choices += [lambda: f"{word(depth-1)} i32.const {rng.choice((1, 8, 16, 24))}; {rng.choice(('i32.shr_u', 'i32.shl'))};",
                        lambda: f"{word(depth-1)} {word(depth-1)} {rng.choice(('i32.add', 'i32.sub'))};",
                        lambda: f"{word(0)} i32.const 255; i32.and; i32.const {rng.choice((3, 257, 65537, 0x01010101))}; i32.mul;",
                        # The way to put a word together from bytes.
                        lambda: f"{word(0)} i32.const 255; i32.and; {word(0)} i32.const 255; i32.and; i32.const 8; i32.shl; i32.or;"]
        return rng.choice(choices)()

    def one(depth):
        kind = rng.randrange(8 if depth else 7)
        if kind < 2:
            read = rng.choice(reads)
            return f"{place(0, 2, 4)} {read} 0 {rng.randrange(9)}; {'wrap;'*(read[:3] == 'i64')} set {rng.randrange(8, 12)};"
        if kind < 4:
            return f"{place(2, 4)} {word()} {rng.choice(('i32.store8', 'i32.store16', 'i32.store'))} 0 {rng.randrange(9)};"
        if kind == 4:
            wide = rng.choice((f"{word()} extend;", f"{word(1)} extend; i64.const 32; i64.shl; {word(1)} extend; i64.add;"))
            store = rng.choice(("i64.store8", "i64.store16", "i64.store32", "i64.store"))
            return f"{place(2, 4)} {wide} {store} 0 {rng.randrange(9)};"
        size = rng.choice((f"i32.const {rng.randrange(9)};", "get 7; i32.const 7; i32.and;"))
        if kind == 5:
            return f"{place(2, 4)} {word()} {size} bulk 11 0;"
        if kind == 6:
            return f"{place(2, 4)} {place(0, 2, 4)} {size} bulk 10 0 0;"
        return (f"get {rng.randrange(6, 12)}; i32.const {rng.choice((1, 2, 128))}; i32.and; if; {several(3, depth-1)} "
                f"{rng.choice(('', 'else; ' + several(2, depth-1)))} end;")

    def several(count, depth):
        return " ".join(one(depth) for _ in range(count))

    room = " ".join(f"get {i}; i32.const 24; i32.lt_u; if; i32.const 0; return; end;" for i in (1, 3, 5))
    return f"{room} {several(7, 2)} get 8; get 9; i32.add; get 10; i32.add; get 11; i32.add; return;"
PAIR = f"""block; loop; get 1; get 4; i32.sub; i32.const 2; i32.lt_u; br_if 1;
    {AT} get 0; get 4; i32.add; i32.load16_u 0 0; i32.store16 0 0; {step(4, 2)} br 0; end; end;"""
LAST = f"get 4; get 1; i32.lt_u; if; {MOVE} end;"
FIELDS = "get 0; get 2; i32.const 255; i32.and; i32.const 257; i32.mul; get 3; i32.const 255; i32.and; i32.const 16; i32.shl; i32.or; i32.store 0 0;"
RIGHT = {
    "bytes in order": ("copy", COPIES),
    "two addresses and a countdown": ("copy", f"""block; get 1; i32.eqz; br_if 0; loop; get 2; get 0; i32.load8_u 0 0; {STORE}
        {step(0)} {step(2)} {step(1, -1)} get 1; br_if 0; end; end;"""),
    "two bytes at a time": ("copy", PAIR+LAST),
    "eight bytes at a time": ("copy", PAIR.replace("const 2", "const 8").replace("i32.load16_u", "i64.load")
                              .replace("i32.store16", "i64.store")+COPIES),
    "all at once": ("copy", "get 2; get 0; get 1; bulk 10 0 0;"),
    "a zero first": ("copy", LOOP.format(f"{AT} i32.const 0; {STORE} {MOVE}")),
    "the first line": ("line", LINES),
    "each byte with a value": ("fill", FILLS),
    "a whole range with a value": ("fill", "get 0; get 2; get 1; bulk 11 0;"),
    "one byte and then a copy of itself": ("fill", f"""get 1; i32.eqz; if; return; end; get 0; get 2; {STORE}
        i32.const 1; set 3; loop; get 3; get 1; i32.lt_u; if; get 0; get 3; i32.add; get 0; i32.load8_u 0 0; {STORE}
        {step(3)} br 1; end; end;"""),
    "from both ends": ("reverse", SWAPS),
    "the next byte": ("shift", SHIFTS),
    "a move onto itself": ("shift", "get 1; i32.eqz; if; return; end; get 0; get 0; i32.const 1; i32.add; get 1; i32.const 1; "
                           "i32.sub; bulk 10 0 0;"),
    "four stores": ("put", PUTS.format(BYTES)),
    "one store": ("put", PUTS.format("get 0; get 2; i32.store 0 0;")),
    "a store from a wide word": ("put", PUTS.format("get 0; get 2; extend; i64.store32 0 0;")),
    "two halves": ("put", PUTS.format("get 0; get 2; i32.store16 1 0; get 0; get 2; i32.const 16; i32.shr_u; i32.store16 1 2;")),
    "two buffers": ("both", SPLITS),
    # LLVM multiplies by 257 to fill two bytes at once.
    "a byte that fills two places": ("twice", PUTS.format(FIELDS)),
}
OUTSIDE, READS, BROKEN, STOPS = ("can write outside its writable arguments", "can read outside its arguments",
                                 "can violate its Slop postcondition", "can stop on valid input")
# Each entry has a body, or a pair of a body and another test of the slices.
WRONG = {
    # Where it writes.
    "one byte past the end": ("copy", COPIES+f"get 2; get 1; i32.add; i32.const 0; {STORE}", OUTSIDE),
    "one byte before the start": ("copy", COPIES+f"get 2; i32.const 1; i32.sub; i32.const 0; {STORE}", OUTSIDE),
    "an offset past the end": ("copy", COPIES.replace("i32.store8 0 0", "i32.store8 0 1"), OUTSIDE),
    "a pair where one byte is left": ("copy", PAIR.replace("i32.const 2; i32.lt_u", "i32.const 1; i32.lt_u"), READS),
    "a wide store of the last byte": ("copy", COPIES.replace("i32.store8", "i32.store16"), OUTSIDE),
    "four bytes where three fit": ("put", PUTS.replace("const 4", "const 3").format("get 0; get 2; i32.store 0 0;"), OUTSIDE),
    "a byte of the readable slice": ("copy", f"get 1; if; get 0; i32.const 0; {STORE} end; {COPIES}", OUTSIDE),
    "a readable byte that it restores": ("copy", f"""get 1; if; get 0; i32.load8_u 0 0; set 5; get 0; i32.const 7; {STORE}
        get 0; get 5; {STORE} end; {COPIES}""", OUTSIDE),
    "a readable byte with its own value": ("copy", f"get 1; if; get 0; get 0; i32.load8_u 0 0; {STORE} end; {COPIES}", OUTSIDE),
    "address zero": ("fill", f"i32.const 0; get 2; {STORE} {FILLS}", OUTSIDE),
    "a copy the other way": ("copy", "get 0; get 2; get 1; bulk 10 0 0;", OUTSIDE),
    "a copy of one byte too many": ("copy", "get 2; get 0; get 1; i32.const 1; i32.add; bulk 10 0 0;", READS),
    "a copy as long as the buffer": ("copy", "get 2; get 0; get 3; bulk 10 0 0;", READS),
    "a fill of one byte too many": ("fill", "get 0; get 2; get 1; i32.const 1; i32.add; bulk 11 0;", OUTSIDE),
    "no test of the index": ("line", LINES.replace("get 4; get 3; i32.lt_u; if;", "i32.const 1; if;"), OUTSIDE),
    # What it writes.
    "a different last byte": ("copy", COPIES+f"get 1; if; get 2; get 1; i32.add; i32.const 1; i32.sub; i32.const 0; {STORE} end;",
                              BROKEN),
    "a skipped first byte": ("copy", step(4)+COPIES, BROKEN),
    "every other byte": ("copy", COPIES.replace(step(4), step(4, 2)), BROKEN),
    "a byte from before the loop": ("copy", f"get 1; if; get 0; i32.load8_u 0 0; set 5; end; {LOOP.format(AT+'get 5;'+STORE)}",
                                    BROKEN),
    "the next byte of the source": ("line", LINES.replace(LOAD+" "+STORE, LOAD+"i32.const 1; i32.add;"+STORE), BROKEN),
    "a zero after the line": ("line", LINES.replace("get 4; return;", SOME.format(f"{AT} i32.const 0; {STORE}")+"get 4; return;"),
                              BROKEN),
    "the delimiter as well": ("line", LINES.replace(f"{LOAD} i32.const 10; i32.eq; br_if 1; {SOME.format(MOVE)}",
                                                    f"{SOME.format(MOVE)} {LOAD} i32.const 10; i32.eq; br_if 1;"), BROKEN),
    "nothing at all": ("fill", "", BROKEN),
    "everything but the last byte": ("fill", FILLS.replace("get 3; get 1; i32.ge_u", "get 3; i32.const 1; i32.add; get 1; i32.ge_u"),
                                     BROKEN),
    "a fill that starts one late": ("fill", "get 1; i32.eqz; if; return; end; get 0; i32.const 1; i32.add; get 2; get 1; "
                                    "i32.const 1; i32.sub; bulk 11 0;", BROKEN),
    "one more than the value": ("fill", FILLS.replace("get 2; "+STORE, "get 2; i32.const 1; i32.add; "+STORE), BROKEN),
    "the wrong byte order": ("put", PUTS.format(" ".join(f"get 0; get 2; i32.const {24-8*i}; i32.shr_u; i32.store8 0 {i};"
                                                         for i in range(4))), BROKEN),
    "a later store over an earlier one": ("put", PUTS.format(BYTES+"get 0; i32.const 0; i32.store8 0 2;"), BROKEN),
    "a factor that reaches one byte": ("twice", PUTS.format(FIELDS.replace("i32.const 257", "i32.const 256")), BROKEN),
    "a wide store over a byte": ("put", PUTS.format("get 0; get 2; i32.store 0 0; get 0; get 2; i32.store16 0 1;"), BROKEN),
    # What it reads back.
    "a swap without a copy": ("reverse", SWAPS.replace(f"get 0; get 3; i32.add; get 4; {STORE}",
                                                       f"get 0; get 3; i32.add; get 0; get 2; i32.add; i32.load8_u 0 0; {STORE}"),
                              BROKEN),
    "a stop one swap early": ("reverse", SWAPS.replace("get 2; get 3; i32.ge_u", "get 2; i32.const 2; i32.add; get 3; i32.ge_u"),
                              BROKEN),
    "a shift from the far end": ("shift", f"""get 1; i32.eqz; if; return; end; get 1; i32.const 1; i32.sub; set 2;
        block; loop; get 2; i32.eqz; br_if 1; {step(2, -1)}
        get 0; get 2; i32.add; get 0; get 2; i32.add; i32.load8_u 0 1; {STORE} br 0; end; end;""", BROKEN),
    "buffers the wrong way round": ("both", SPLITS.replace("get 2; get 6", "get X; get 6").replace("get 4; get 6", "get 2; get 6")
                                    .replace("get X", "get 4").replace("get 6; get 3", "get 6; get X")
                                    .replace("get 6; get 5", "get 6; get 3").replace("get X", "get 5"), BROKEN),
    # How it ends.
    "a trap after the last write": ("copy", COPIES+"i32.const 1; br_if 0;", STOPS),
    "a loop that only flips a byte": ("fill", f"""get 1; i32.eqz; if; return; end;
        loop; get 0; get 0; i32.load8_u 0 0; i32.const 1; i32.xor; {STORE} br 0; end;""", "cannot show that a loop"),
    # Which calls it refuses.
    "any overlap": ("copy", (COPIES, ONE+FITS.format(2, 3)+ROOM), ""),
    "no limit for the buffer": ("copy", (COPIES, ONE+APART.format(0, 1, 2, 3)+ROOM), ""),
    "one side of an overlap": ("copy", (COPIES, TWO.replace("i32.and; get 2; extend; get 0; extend; get 1; extend; i64.add; "
                                                            "i64.lt_u; i32.and;", "i32.and;")+ROOM), STOPS),
    "slices that only touch": ("copy", (COPIES, TWO.replace("i64.lt_u", "i64.le_u")+ROOM), STOPS),
    "an empty slice inside another": ("copy", (COPIES, TWO.replace("get 1; i32.const 0; i32.ne;", "i32.const 1;")+ROOM), STOPS),
    "sums that wrap": ("copy", (COPIES, TWO[:-len(APART.format(0, 1, 2, 3))] + APART.format(0, 1, 2, 3)
                                .replace("get 2; extend; get 3; extend; i64.add", "get 2; get 3; i32.add; extend")+ROOM), ""),
    "a write before the test": ("copy", (COPIES, f"get 1; if; get 3; if; get 2; get 0; i32.load8_u 0 0; {STORE} end; end; "+TWO+ROOM),
                                READS),
    "a promise instead of a test": ("copy", (COPIES, TWO), OUTSIDE),
    "an overlap of the two buffers": ("both", (SPLITS, THREE[:-len(APART.format(2, 3, 4, 5))]), ""),
}


def assembled(name, code, **options):
    _, kinds, results, checks, _ = CALLS[name]
    if isinstance(code, tuple):
        code, checks = code
    return module(guarded(code+END*(not results), checks), name, (32,)*(len(kinds)+sum(kind != "n" for kind in kinds)),
                  results, **options)


class Writes(EngineChecks):
    checked = {}

    def specs_of(self, name):
        """The checked source of one function for both routes, proved once for all tests."""
        if name not in self.checked:
            self.checked[name] = self.source_specs(CALLS[name][0], name)
        return self.checked[name]

    def run_calls(self, jobs, agree=True):
        """Compare the result, or the trap, and all of memory after each call with the plain model."""
        script = """
const lines = JSON.parse(require("node:fs").readFileSync(0,"utf8")), found = []
const zeros = Buffer.alloc(65536-192)
for (const [code, name, calls] of lines) {
    const make = () => new WebAssembly.Instance(new WebAssembly.Module(Buffer.from(code, "base64"))).exports
    let bad = null
    for (const [args, before, after, expected] of calls) {
        const lib = make(), memory = new Uint8Array(lib.memory.buffer)
        memory.set(Buffer.from(before, "base64"))
        memory.set(Buffer.from(before, "base64"), 65536-96)
        let result
        try { result = String(lib[name](...args) ?? "") } catch (e) {
            if (!(e instanceof WebAssembly.RuntimeError)) throw e
            result = null
        }
        const low = Buffer.from(memory.slice(0, 96)).toString("base64")
        const high = Buffer.from(memory.slice(65536-96)).toString("base64")
        const middle = Buffer.compare(memory.subarray(96, 65536-96), zeros) === 0
        if (expected !== undefined && (result !== expected || low !== after[0] || high !== after[1] || !middle)) {
            bad = {args, before, result, expected, low, high, after, middle}
            break
        }
    }
    found.push(bad)
}
console.log(JSON.stringify(found))
"""
        run = subprocess.run([binary.NODE, "-e", script], input=json.dumps(jobs).encode(), check=True, timeout=120,
                             stdout=subprocess.PIPE)
        return json.loads(run.stdout)

    def calls(self, name, rng, count=400):
        """Random calls at both ends of memory, including slices that overlap or leave it."""
        _, kinds, _, _, model = CALLS[name]
        rows = []
        while len(rows) < count:
            half = bytes(rng.choice(b"\x00\x01\x0a\x0aabz\x7f\x80\xff") for _ in range(96))
            memory = bytearray(half + bytes(65536-192) + half)
            args, slices, at = [], [], rng.choice((0, 65536-64))
            sizes = [rng.choice((0, 0, 1, 2, 3, 4, 5, 8, 9, 17)) for _ in kinds]
            if name == "copy" and rng.random() < .9:
                sizes[1] = max(sizes)
            if rng.random() < .6:
                # Next to each other in a random order, sometimes up to the very end.
                order = [i for i, kind in enumerate(kinds) if kind != "n"]
                rng.shuffle(order)
                places, used = {}, sum(sizes[i] for i in order)
                here = at + rng.choice((0, 0, 1, max(0, 64-used-len(order))))
                for i in order:
                    places[i] = here
                    here += sizes[i] + rng.choice((0, 0, 1))
            else:
                near = at+rng.randrange(60)
                places = {i: near+rng.randrange(8) for i in range(len(kinds))}
                if rng.random() < .3:
                    places[rng.randrange(len(kinds))] = rng.choice((65536, 2**32-1))
            for i, kind in enumerate(kinds):
                if kind == "n":
                    args.append(rng.choice((0, 1, 255, 256, 511, 2**31, 2**32-1, rng.randrange(2**32))))
                    slices.append(args[-1])
                else:
                    args.extend((places[i], sizes[i]))
                    slices.append(range(places[i], places[i]+sizes[i]))
            ranges = [part for part in slices if isinstance(part, range)]
            clash = any(set(a) & set(b) for n, a in enumerate(slices) if kinds[n] == "w"
                        for m, b in enumerate(slices) if n != m and isinstance(b, range))
            result, after = None, memory
            if not clash and all(part.stop <= 65536 for part in ranges):
                views = [memory[part.start:part.stop] if isinstance(part, range) else part for part in slices]
                result = model(memory, *views)
                if result is None:
                    continue  # The caller broke a promise.
                after = memory.copy()
                for part, value in zip(slices, views):
                    if isinstance(part, range):
                        after[part.start:part.stop] = value
            row = [args, b64encode(half).decode(), [b64encode(after[:96]).decode(), b64encode(after[-96:]).decode()], result]
            rows.append(row)
        return rows

    def job(self, raw, name, rng):
        return [b64encode(raw).decode(), name, self.calls(name, rng)]

    def accept(self, names):
        jobs, rng = [], random.Random(41)
        for label in names:
            name, code = RIGHT[label]
            with self.subTest(label):
                raw = assembled(name, code)
                report = self.accepts(raw, self.specs_of(name))
                self.assertEqual(report["result_check"], "unique_contract")
                self.assertGreater(report["writes"], 0)
                jobs.append(self.job(raw, name, rng))
        self.assertEqual(self.run_calls(jobs), [None]*len(jobs))

    def test_copies_in_many_shapes(self):
        self.accept(label for label, (name, _) in RIGHT.items() if name == "copy")

    def test_buffers_changed_in_place(self):
        self.accept(label for label, (name, _) in RIGHT.items() if name in ("fill", "reverse", "shift", "put", "twice"))

    def test_a_line_and_two_buffers(self):
        self.accept(label for label, (name, _) in RIGHT.items() if name in ("line", "both"))

    def predict(self, raw, spec, calls):
        """What the checker takes the result and the final memory of each call to be, given what was there."""
        found = []

        def finish(proof, result, memory, *, guard=None):
            ops, cell = proof.ops, proof.ops.Int(loop_samples.CELL)
            found.append((loop_samples.Question(ops, ops.BoolVal(True) if guard is None else guard),
                          loop_samples.Question(ops, result),
                          [(region, loop_samples.Question(ops, memory.within(region)[cell]))
                           for region in proof.outputs.values()]))

        with patch.object(codeproof.Obligation, "finish", finish):
            wasm_proof.validate(raw, spec)
        for args, half in calls:
            memory = bytearray(half + bytes(65536-192) + half)
            words = {f"machine_arg_{i}": arg for i, arg in enumerate(args)} | {"machine_pages": 1}
            state = loop_samples.State(words, {"machine_memory": dict(enumerate(memory[:96]))}, ())
            (_, result, slices), = (case for case in found if case[0].value(state) is not False)
            after = memory.copy()
            for ((start, length), byte), at in zip(slices, (2, 4)):
                for i in range(args[at], args[at]+args[at+1]):
                    after[i] = byte.value(loop_samples.State({**words, loop_samples.CELL: i}, state.cells, ()))
            yield [args, b64encode(half).decode(), [b64encode(after[:96]).decode(), b64encode(after[-96:]).decode()],
                   str(result.value(state) - (result.value(state) >> 31 << 32))]

    def test_random_writes_against_an_independent_engine(self, seeds=range(5)):
        jobs, specs_ = [], self.source_specs(MIX, "mix")
        for seed in seeds:
            rng = random.Random(seed)
            raw = module(guarded(mixed(rng), THREE), "mix", (32,)*8, (32,))
            calls = []
            for _ in range(24):
                sizes = [rng.randrange(24, 31) for _ in range(3)]
                order, places = rng.sample(range(3), 3), {}
                for n, i in enumerate(order):
                    places[i] = sum(sizes[j] for j in order[:n])
                args = [n for i in range(3) for n in (places[i], sizes[i])]
                args += (rng.choice((rng.randrange(9), rng.randrange(2**32))) for _ in range(2))
                calls.append((args, rng.randbytes(96)))
            jobs.append([b64encode(raw).decode(), "mix", list(self.predict(raw, specs_[seed % 2], calls))])
        self.assertEqual(self.run_calls(jobs), [None]*len(jobs))

    def test_a_stored_word_falls_apart_into_its_bytes(self):
        # The checker looks for fields that don't touch. Plain integers have the last word on each byte.
        rng = random.Random(44)
        factors = (1, 2, 3, 255, 256, 257, 512, 768, 65536, 65537, 1 << 24, 0x01010101, 1 << 32, 257 << 16, -1, -256)
        for _ in range(400):
            size, names = rng.choice((2, 4, 8)), "abcde"[:rng.randrange(2, 6)]
            fields = [(name, rng.choice((1, 4, 8, 8, 12, 16, 32)), rng.choice(factors), rng.choice((1, 16)))
                      for name in names]
            constant, wraps = rng.choice((0, 0, 1, 256, 257, 0x0a00, 0x01010101, -1)), rng.random() < .5
            parts = [(replay_terms.Int(name), bits) for name, bits, _, _ in fields]
            word = replay_terms.IntVal(constant)
            for (term, _), (_, _, factor, shift) in zip(parts, fields):
                word += term*shift*factor
            if wraps:
                word %= 1 << 8*size
            proof = SimpleNamespace(ops=replay_terms, parts=parts, simplify=lambda term: term)
            found = [loop_samples.Question(replay_terms, byte) for byte in linked_memory.split(proof, word, size)]
            for _ in range(4):
                values = {name: rng.choice((0, 1, (1 << bits)-1, rng.randrange(1 << bits))) for name, bits, _, _ in fields}
                total = constant + sum(values[name]*factor*shift for name, _, factor, shift in fields)
                self.assertEqual([byte.value(loop_samples.State(values, {}, ())) for byte in found],
                                 [(total >> 8*i) % 256 for i in range(size)], (fields, constant, wraps, size, values))

    def refuse(self, part, of=4):
        jobs, seen, rng = [], [], random.Random(42)
        for label, (name, code, message) in list(WRONG.items())[part::of]:
            with self.subTest(label):
                raw = assembled(name, code)
                for spec in self.specs_of(name):
                    with self.assertRaises(verified.Failure) as caught:
                        wasm_proof.validate(raw, spec)
                    error = caught.exception.fields
                    self.assertIn(error["code"], ("code_mismatch", "code_loop"), error)
                    self.assertIn(message.replace("can ", "") if error["code"] == "code_loop" else message, error["message"])
                # Some of these change nothing. Others need a caller who breaks a promise or 4 GiB of memory.
                if not any(words in label for words in ("own value", "restores", "flips", "a promise", "sums that wrap")):
                    seen.append(label)
                    jobs.append(self.job(raw, name, rng))
        # The engine agrees that each of these is wrong.
        for label, bad in zip(seen, self.run_calls(jobs)):
            with self.subTest(label, engine=True):
                self.assertIsNotNone(bad)

    def test_wrong_writes_a(self):
        self.refuse(0)

    def test_wrong_writes_b(self):
        self.refuse(1)

    def test_wrong_writes_c(self):
        self.refuse(2)

    def test_wrong_writes_d(self):
        self.refuse(3)

    def test_a_mistaken_search_proves_nothing(self):
        written = wasm_proof.written

        def anything(proof, entry, start, head, edges, guesses, *known, proved=None):
            return [wasm_loops.noted(proof.ops, guess, start, head) for guess in guesses]

        def anything_true_at_first(proof, entry, start, head, edges, guesses, *known, proved=None):
            return anything(proof, entry, start, head, edges, [g for g in guesses if proof.implied(entry, g(start))])

        self.enterContext(patch.object(loop_samples, "runs", return_value=[]))
        for wrong in (anything, anything_true_at_first):
            # A real run finds an input for the first one. The second one is right, and only its facts are wrong.
            for label, error in (("everything but the last byte", "code_mismatch"), ("each byte with a value", "code_loop")):
                name, code, *_ = WRONG.get(label) or RIGHT[label]
                with self.subTest(label, search=wrong.__name__), patch.object(wasm_loops, "inductive", wrong):
                    self.denies(assembled(name, code), error, "", self.specs_of(name))
        # Without this check a write that the scan misses would leave the old contents for every iteration.
        def misses_memory(code):
            assigned, needed, depth = written(code)
            return tuple(i for i in assigned if i != wasm_proof.MEMORY), needed, depth

        with patch.object(wasm_proof, "written", misses_memory):
            self.denies(assembled("fill", FILLS), "code_format", "unexpected write inside a loop", self.specs_of("fill"))

    def test_accepted_mutants_do_what_the_contract_says(self):
        rng, jobs, codes = random.Random(43), [], []
        for name, code, locals_ in (("line", LINES, 6), ("reverse", SWAPS, 5), ("put", PUTS.format(BYTES), 3), ("shift", SHIFTS, 3)):
            for text in islice(mutants(code+"return", rng, locals_), 12):
                try:
                    raw = assembled(name, text+";")
                    wasm_proof.validate(raw, self.specs_of(name)[len(codes) % 2])
                except verified.Failure as error:
                    self.assertIn(error.fields["code"], ("code_format", "code_mismatch", "code_loop", "code_unknown"))
                else:
                    jobs.append(self.job(raw, name, rng))
                codes.append(text)
        self.assertEqual(self.run_calls(jobs), [None]*len(jobs))


if __name__ == "__main__":
    unittest.main()
