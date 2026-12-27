"""Mach-O and AArch64 proofs on every host, without an Apple SDK or emulator."""

from hashlib import sha256
import os
import struct
import unittest
from unittest.mock import patch

from lab import arm64_proof as arm, codeproof, macho_library as macho, native_proof
from lab import test_verified as builds, verified
from lab.test_wasm_proof import uleb
from tools import library


# Words from Apple Clang. The fixtures are parsed, never loaded.
RET, TRAP = 0xd65f03c0, 0xd4200020
SELECTED = (0x5107d008, 0x7101911f, 0x1a9f27e0, RET)  # (w0 - 500) <u 100
RETRIES = (0x5107d008, 0x52800049, 0x7101911f, 0x1a9f3120, RET)
DIVIDE = (0x34000121, 0x52b00008, 0x6b08001f, 0x3a410820, 0x540000a0,
          0x6b08001f, 0x3a410820, 0x54000080, 0x1ac10c02, 0xaa0203e0, RET, TRAP)
START = 1024
LINK = 16384


def words(*values):
    return struct.pack(f"<{len(values)}I", *values)


def image(**functions):
    """Synthesize the loader tables separately from the reader, with inert signature bytes."""
    command = "_start" in functions
    base = 1 << 32 if command else 0
    code = bytearray()
    entries = {b"__mh_execute_header": 0} if command else {}
    starts = bytearray()
    previous = 0
    for name, body in functions.items():
        address = START+len(code)
        entries[b"_slop_entry" if command else b"_slop_export_"+name.encode()] = address
        code.extend(words(*body))
        starts.extend(uleb(address-previous))
        previous = address
    starts.extend(bytes(8-len(starts) % 8))

    # Root, common prefix, then one edge per distinct suffix initial.
    prefix = os.path.commonprefix(list(entries)) if len(entries) > 1 else b"_"
    root = b"\0\1"+prefix+b"\0"+bytes([len(prefix)+4])
    edges = b"\0"+bytes([len(entries)])
    leaves = b""
    first = len(root)+len(edges)+sum(len(key)-len(prefix)+2 for key in entries)
    symbols, strings = b"", b" \0"
    for key, addr in entries.items():
        edges += key[len(prefix):]+b"\0"+bytes([first+len(leaves)])
        leaves += bytes([1+len(uleb(addr)), 0])+uleb(addr)+b"\0"
        symbols += struct.pack("<IBBHQ", len(strings), 15, 1, 0 if addr else 16, base+addr)
        strings += key+b"\0"
    trie = root+edges+leaves
    trie += bytes(-len(trie) % 8)
    n = len(entries)
    end = 48 if command else 44
    fix = words(0, 32, end, end, 0, 1, 0, 0, 3 if command else 2)+bytes(20 if command else 12)
    metadata = fix+trie+starts+symbols+strings
    signature = bytes(256)
    sym = LINK+len(fix+trie+starts)
    commands = []
    if command:
        commands.append(struct.pack("<II16s4Q4I", 25, 72, b"__PAGEZERO", 0, base, 0, 0, 0, 0, 0, 0))
    commands.extend([
        struct.pack("<II16s4Q4I", 25, 152, b"__TEXT", base, LINK, 0, LINK, 5, 5, 1, 0) +
        struct.pack("<16s16sQQ8I", b"__text", b"__TEXT", base+START, len(code), START, 2, 0, 0,
                    0x80000400, 0, 0, 0),
        struct.pack("<II16s4Q4I", 25, 72, b"__LINKEDIT", base+LINK, LINK, LINK,
                    len(metadata+signature), 1, 1, 0, 0),
        words(0x80000034, 16, LINK, len(fix)), words(0x80000033, 16, LINK+len(fix), len(trie)),
        words(2, 24, sym, n, sym+len(symbols), len(strings)),
        words(11, 80, 0, 0, 0, n, n, 0)+bytes(48), words(27, 24)+bytes(16),
        words(50, 32, 1, 0xf0000, 0xf0000, 1, 3, 1), words(42, 16, 0, 0),
        words(12, 56, 24, 2, 0, 0)+b"/usr/lib/libSystem.B.dylib".ljust(32, b"\0"),
        words(38, 16, sym-len(starts), len(starts)), words(41, 16, sym, 0),
        words(29, 16, LINK+len(metadata), len(signature))])
    if command:
        commands += [words(14, 32, 12)+b"/usr/lib/dyld".ljust(20, b"\0"), words(0x80000028, 24, START, 0, 0, 0)]
    else:
        commands.append(words(13, 56, 24, 1, 0, 0)+b"@loader_path/test.dylib".ljust(32, b"\0"))
    table = b"".join(commands)
    header = words(0xfeedfacf, 0x100000c, 0, 2 if command else 6, len(commands), len(table),
                   0x200085 if command else 0x100085, 0)
    return ((header+table).ljust(START, b"\0")+code).ljust(LINK, b"\0")+metadata+signature


def altered(data, pos, value):
    return data[:pos]+value+data[pos+len(value):]


def spec(source, *names, local=True):
    cmd = verified.command_for(builds.COMPILER, builds.ROOT, source, subject=names[0])
    return codeproof.library_profile(verified.build_unit(cmd, library=True, no_z3=local)[2], names)


class AppleImages(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def failure(self, code, fn, *args, **kwargs):
        with self.assertRaises(verified.Failure) as exc:
            fn(*args, **kwargs)
        self.assertEqual(exc.exception.fields["code"], code, exc.exception.fields)
        return exc.exception.fields

    def test_entry_and_exit_byte(self):
        raw = image(_start=(0x52800000, RET))
        with patch.object(native_proof, "apple_arm64", return_value=True):
            for value in range(256):
                data = altered(raw, START, words(0x52800000 | value << 5))
                check = native_proof.validate(data, value)
                self.assertEqual((check["format"], check["exit_status"]), ("macos-arm64", value))
            issue = self.failure("code_mismatch", native_proof.validate, data, 0)
            self.assertEqual(issue["outcome"], {"status": 255})
        main = raw.index(words(0x80000028, 24))
        for bad in (altered(raw, main+8, words(START+4)), altered(raw, START, words(0x52802000)),
                    altered(raw, START+4, words(0xd65f0000)), image(_start=(0x52800000, RET, TRAP)),
                    altered(raw, raw.index(b"/usr/lib/dyld"), b"x"), image(selected=SELECTED)):
            self.failure("code_format", arm.command, bad, 0)

    def test_closed_mapping_and_lookup(self):
        raw = image(selected=SELECTED)
        self.assertEqual(macho.bodies(raw, ["selected"])[1]["selected"], words(*SELECTED))
        sym = struct.unpack_from("<I", raw, raw.index(words(2, 24))+8)[0]
        trie = LINK+48
        text = raw.index(b"__text")
        for pos, change in ((0, words(0xcafebabe)), (4, words(0x1000007)), (8, words(2)),
                            (16, words(0xffffffff)), (36, words(0)), (32+56, words(7)),
                            (text+32, words(START+4)), (text+48, words(START+4)),
                            (text+60, words(1)), (text+64, words(9)), (START+16, words(TRAP)),
                            (LINK+16, words(1)), (LINK+36, words(START)), (sym+8, words(START+4)),
                            (sym+4, b"\x0b"), (sym-8, uleb(START+4)),
                            (raw.index(uleb(START), trie), uleb(START+4)),
                            (trie+4, b"\0"), (trie+2, b"X"), (raw.index(b"libSystem"), b"X"),
                            (raw.index(words(27, 24)), words(0x1a))):
            with self.subTest(pos=pos):
                self.failure("code_format", macho.bodies, altered(raw, pos, change), ["selected"])
        for n in (0, 31, 100, START, LINK, sym+8, len(raw)-1):
            self.failure("code_format", macho.bodies, raw[:n], ["selected"])
        self.failure("code_format", macho.bodies, raw+bytes(native_proof.MAX_SIZE), ["selected"])
        self.failure("code_format", macho.bodies, raw, ["selected"], filename=b"other.dylib")
        self.failure("code_format", macho.bodies, raw, ["other"])

    def test_actual_contracts_and_changed_instruction(self):
        for local in (True, False):
            for file, name, body in (("validated", "selected", SELECTED), ("divide_or", "divide_or", DIVIDE),
                                     ("retries", "retries", RETRIES)):
                with self.subTest(name=name, local=local):
                    profile = spec(builds.EXAMPLES/(file+".slop"), name, local=local)
                    result = arm.validate(image(**{name: body}), profile)
                    self.assertIn("checker" if local else "solver", result)
                    fn, = result["functions"]
                    self.assertEqual((fn["symbol"], fn["instructions"]), ("slop_export_"+name, len(body)))
                    if name == "selected":
                        # cmp w8,#101 now admits 600 too.
                        bad = image(selected=(body[0], body[1] ^ 1024, *body[2:]))
                        issue = self.failure("code_mismatch", arm.validate, bad, profile)
                        self.assertEqual(issue["inputs"], {"code": 600})
                    if name == "divide_or":
                        bad = image(divide_or=(*body[:7], body[7] ^ 1, *body[8:]))
                        self.failure("code_mismatch", arm.validate, bad, profile)

    def test_multiple_functions_and_abi_widths(self):
        self.source.write_text("""pub fn increment(n:u32)->u32 ensures out==(n+1)%4294967296 = n +% 1
pub fn wide(n:u64)->u64 ensures out==(n+1)%(u64.max+1) = n +% 1
""")
        profile = spec(self.source, "wide", "increment")
        raw = image(increment=(0x11000400, RET), wide=(0x91000400, RET))
        rows = arm.validate(raw, profile)["functions"]
        self.assertEqual([row["parameters"] for row in rows], [[64], [32]])
        bad = image(increment=(0x11000400, RET), wide=(0x11000400, RET))
        self.failure("code_mismatch", arm.validate, bad, profile)
        self.failure("code_format", macho.bodies, raw, ["increment"])

    def test_no_unknown_registers_stack_memory_calls_cycles_or_hidden_traps(self):
        profile = spec(builds.EXAMPLES/"validated.slop", "selected")
        for extra in (0x94000000, 0x14000000, 0x17ffffff, 0xd61f0000, 0x910003e0, 0x9100001f,
                      0x11000012, 0x11000013, 0x91000000, 0xf9400000, 0xb9000000, 0x54000040,
                      0x1a9f27e0, 0x52c00000, 0x0bc00000, 0xffffffff):
            with self.subTest(word=hex(extra)):
                self.failure("code_format", arm.validate, image(selected=(extra, *SELECTED)), profile)
        for body in ((*SELECTED, TRAP), (0x14000002, TRAP, *SELECTED), SELECTED[:-1], (0x14000001,)*129):
            self.failure("code_format", arm.validate, image(selected=body), profile)
        self.failure("code_mismatch", arm.validate, image(selected=(TRAP,)), profile)

    def test_stale_dylib_fails_without_compiling_or_loading_it(self):
        self.output = self.work/"test.dylib"
        raw = image(retries=RETRIES)
        self.output.write_bytes(raw)
        args = dict(compiler=builds.COMPILER, recheck=self.output, cc="/no-cc", no_z3=True)
        source = builds.EXAMPLES/"retries.slop"
        with patch.object(native_proof, "apple_arm64", return_value=True):
            report = library.build(source, ["retries"], **args)
            self.assertEqual(report["executable_sha256"], sha256(raw).hexdigest())
            self.source.write_text(source.read_text().replace(">=500", ">=501"))
            error = self.failure("code_mismatch", library.build, self.source, ["retries"], **args)
            self.assertEqual((error["inputs"], error["outcome"]), ({"code": 500}, {"out": 2, "source": 0}))
        self.assertEqual(self.output.read_bytes(), raw)


class InstructionValues(unittest.TestCase):
    """Compare the decoded arithmetic and flags with independent integer examples."""

    @staticmethod
    def machine(x, y, bits):
        from lab.test_wasm_proof import Concrete

        class Inputs(Concrete):
            def operand(self, value, *, path):
                return value

            def implied(self, guard, claim):
                return self.ops.is_true(self.ops.simplify(self.ops.Implies(guard, claim)))

        return arm.Machine(Inputs((bits, bits), bits, (x, y)), b"")

    def run_words(self, body, x, y, bits=32):
        state = self.machine(x, y, bits)
        state.code = words(*body, RET)
        state.verify()
        return int(state.proof.answer)

    def test_flags_including_signed_overflow_and_unsigned_borrow(self):
        for bits in (32, 64):
            m = 1 << bits
            s = m//2
            for x, y in ((0, 0), (1, 2), (s-1, 1), (s, 1), (s, m-1), (s, s), (m-1, 1), (m-1, m-1)):
                for subtract in (False, True):
                    state = self.machine(x, y, bits)
                    state.step(0x2b010002 | (subtract << 30) | ((bits == 64) << 31))
                    a, b = (x+s) % m-s, (y+s) % m-s
                    total = a-b if subtract else a+b
                    n, z = total % m >= s, total % m == 0
                    c, v = (x >= y if subtract else x+y >= m), not -s <= total < s
                    tests = (z, c, n, v, c and not z, n == v, not z and n == v)
                    for cc in range(14):
                        got = state.ops.is_true(state.ops.simplify(state.condition(cc)))
                        self.assertEqual(got, tests[cc//2] != bool(cc % 2), (bits, x, y, subtract, cc))

    def test_division_is_total_and_msub_needs_the_matching_operands(self):
        m = 1 << 32
        for x, y in ((-17, 5), (17, -5), (-17, -5), (42, 0), (-m//2, -1)):
            q = int(x/y) if y else 0
            a, b = x % m, y % m
            self.assertEqual(self.run_words([0x1ac10c00], a, b), q % m)
            self.assertEqual(self.run_words([0x1ac10800], a, b), a//b if b else 0)
            self.assertEqual(self.run_words([0x1ac10c02, 0x1b018040], a, b), (x-q*y) % m)
            self.assertEqual(self.run_words([0x1ac10c02, 0x1b008040], a, b), (x-q*x) % m)

    def test_signed_high_and_low_products_and_saturation(self):
        # smulh, mul, cmp against sign, eor, asr, eor, csel.
        body = [0x9b417c08, 0x9b007c29, 0xeb89fd1f, 0xca000028, 0x937ffd08, 0xd240f908, 0x9a891100]
        m = 1 << 64
        low, high = -m//2, m//2-1
        for x, y in ((low, -1), (low, 1), (low, 0), (high, 2), (high, -2), (-3, -4), (-3, 4)):
            self.assertEqual(self.run_words(body, x % m, y % m, 64), max(low, min(high, x*y)) % m)
        # Changing the lower product to x*x invalidates the overflow shortcut.
        changed = [body[0], 0x9b007c09, *body[2:]]
        self.assertEqual(self.run_words(changed, -low, m-1, 64), 0)

    def test_bit_fields_overlap_unless_a_guard_rules_it_out(self):
        body = [0xaa010c08, 0xf100201f, 0x9a9f3100]  # x < 8 ? (x | y << 3) : 0
        for x, y in ((0, 0), (5, 9), (7, 2**63), (8, 1), (15, 1)):
            self.assertEqual(self.run_words(body, x, y, 64), (x | y << 3) % (1 << 64) if x < 8 else 0)
            self.assertEqual(self.run_words([0xaa010c00], x, y, 64), (x | y << 3) % (1 << 64))
        self.assertEqual(arm.mask(0x12001c00, 32), 255)
        self.assertIsNone(arm.mask(0x12401c00, 32))
