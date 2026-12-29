"""Mach-O and AArch64 proofs on every host, without an Apple SDK or emulator."""

from hashlib import sha256
from io import StringIO
import os
import struct
import subprocess
import unittest
from unittest.mock import patch

from lab import arm64_proof as arm, elf_library, macho_library as macho, native_proof
from lab import test_verified as builds, verified
from lab.test_wasm_proof import uleb
from tools import library, wasm


# Words from Apple Clang. The fixtures are parsed, never loaded.
RET, TRAP = 0xd65f03c0, 0xd4200020
SELECTED = (0x5107d008, 0x7101911f, 0x1a9f27e0, RET)  # (w0 - 500) <u 100
RETRIES = (0x5107d008, 0x52800049, 0x7101911f, 0x1a9f3120, RET)
DIVIDE = (0x34000121, 0x52b00008, 0x6b08001f, 0x3a410820, 0x540000a0,
          0x6b08001f, 0x3a410820, 0x54000080, 0x1ac10c02, 0xaa0203e0, RET, TRAP)
START = 1024
LINK = 16384
SEARCH = builds.EXAMPLES/"byte_search.slop"
NAMES = ("peek", "locate", "lower_bound", "row_start", "first_line")
# Stable encodings for individual edits. The integration tests also compile
# the current source and wrappers, independently of these instruction words.
PEEK = (0xab01001f, 0x54000102, 0xeb01005f, 0x54000082, 0x8b020008,
        0x39400100, RET, 0xd2800000, RET, TRAP)
LOCATE = (0xab01001f, 0x540001c2, 0xd2800008, 0xb4000121, 0x12001c49, 0x3868680a,
          0x6b09015f, 0x540000a0, 0x91000508, 0xeb08003f, 0x54ffff61, 0xaa0103e8,
          0xeb01011f, 0x9a813100, RET, TRAP)
LINE = (0xab000028, 0x54000302, 0xab020069, 0x540002c2, 0xf100007f, 0xfa401824,
        0xfa421100, 0xfa408120, 0x54000228, 0xd2800008, 0xb4000181, 0x38686809,
        0x7100293f, 0x7a4d1924, 0x54000100, 0xeb03011f, 0x54000042, 0x38286849,
        0x91000508, 0xeb08003f, 0x54fffee1, 0xaa0103e8, 0xeb01011f, 0x9a813100, RET, TRAP)


def words(*values):
    return struct.pack(f"<{len(values)}I", *values)


def image(*, helpers=None, **functions):
    """Synthesize the loader tables separately from the reader, with inert signature bytes."""
    command = "_start" in functions
    base = 1 << 32 if command else 0
    code = bytearray()
    entries = {b"__mh_execute_header": 0} if command else {}
    private = {}
    starts = bytearray()
    previous = 0
    for name, body in {**functions, **(helpers or {})}.items():
        address = START+len(code)
        if name in functions:
            entries[b"_slop_entry" if command else b"_slop_export_"+name.encode()] = address
        else:
            private[b"_"+name.encode()] = address
        code.extend(words(*body))
        starts.extend(uleb(address-previous))
        previous = address
    starts.extend(bytes(8-len(starts) % 8))

    # Compress shared prefixes, including the two searches starting with l.
    trie = bytearray()

    def node(group):
        if b"" in group:
            addr = uleb(group[b""])
            trie.extend(bytes([1+len(addr), 0])+addr)
        else:
            trie.append(0)
        children = {}
        for key in group:
            if key:
                children.setdefault(key[:1], []).append(key)
        trie.append(len(children))
        pending = []
        for child in children.values():
            prefix = child[0]
            while not all(key.startswith(prefix) for key in child):
                prefix = prefix[:-1]
            trie.extend(prefix+b"\0")
            pending.append((len(trie), {key[len(prefix):]: group[key] for key in child}))
            trie.append(0)
        for offset, child in pending:
            assert len(trie) < 128
            trie[offset] = len(trie)
            node(child)

    node(entries)
    trie = bytes(trie)+bytes(-len(trie) % 8)
    symbols, strings = b"", b" \0"
    for key, addr in {**private, **entries}.items():
        kind = 14 if key in private else 15
        symbols += struct.pack("<IBBHQ", len(strings), kind, 1, 0 if addr else 16, base+addr)
        strings += key+b"\0"
    local = len(private)
    n = local+len(entries)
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
        words(11, 80, 0, local, local, n-local, n, 0)+bytes(48), words(27, 24)+bytes(16),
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
    return arm.library_profile(verified.build_unit(cmd, library=True, no_z3=local)[2], names)


def cross_compile(work, source, names):
    """Use Zig's actual Mach-O text. The test supplies the Apple linker tables.

    The object must be self-contained. Never lift an unresolved relocation
    as though its placeholder were a linked instruction.
    """
    command = verified.command_for(builds.COMPILER, builds.ROOT, source, subject=names[0])
    code, _, program = verified.build_unit(command, library=True, no_z3=True)
    unit, obj = work/"library.c", work/"library.o"
    with patch.object(native_proof, "apple_arm64", return_value=True):
        unit.write_bytes(library.wrappers(code, arm.library_profile(program, names)))
    subprocess.run([wasm.find_zig(), "cc", "-target", "aarch64-macos", "-Oz", "-mno-outline",
                    "-fno-stack-protector", "-fno-asynchronous-unwind-tables", "-I", builds.ROOT/"bootstrap",
                    "-std=c11", "-c", unit, "-o", obj], check=True, timeout=90)
    raw = obj.read_bytes()
    magic, cpu, _, kind, count, *_ = macho.HEADER.unpack_from(raw)
    assert (magic, cpu, kind) == (0xfeedfacf, 0x100000c, 1)
    pos = macho.HEADER.size
    for _ in range(count):
        tag, size = struct.unpack_from("<II", raw, pos)
        if tag == macho.LC_SEGMENT_64:
            section = macho.SECTION.unpack_from(raw, pos+macho.SEGMENT.size)
            assert section[0].rstrip(b"\0") == b"__text" and section[2] == section[7] == 0
            text = raw[section[4]:section[4]+section[3]]
        if tag == macho.LC_SYMTAB:
            table, n, strings, _ = struct.unpack_from("<4I", raw, pos+8)
        pos += size
    labels = []
    for offset, kind, section, _, at in macho.SYMBOL.iter_unpack(raw[table:table+n*macho.SYMBOL.size]):
        if kind == 15 and section == 1:
            key = raw[strings+offset:].split(b"\0", 1)[0]
            assert key.startswith(macho.PREFIX)
            labels.append((at, key[len(macho.PREFIX):].decode()))
    labels.sort()
    assert labels[0][0] == 0 and sorted(name for _, name in labels) == sorted(names)
    return image(**{name: [word for word, in struct.iter_unpack("<I", text[at:end])]
                    for (at, name), (end, _) in zip(labels, labels[1:]+[(len(text), None)])})


class AppleImages(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def failure(self, code, fn, *args, **kwargs):
        with self.assertRaises(verified.Failure) as exc:
            fn(*args, **kwargs)
        self.assertEqual(exc.exception.fields["code"], code, exc.exception.fields)
        return exc.exception.fields

    def compiled(self, source, names):
        path = self.work/"test.dylib"
        opts = dict(compiler=builds.COMPILER)
        if native_proof.apple_arm64():
            first = library.build(source, names, output=path, no_z3=True, **opts)
        else:
            path.write_bytes(cross_compile(self.work, source, names))
            with patch.object(native_proof, "apple_arm64", return_value=True):
                first = library.build(source, names, recheck=path, no_z3=True, **opts)
        with patch.object(native_proof, "apple_arm64", return_value=True):
            second = library.build(source, names, recheck=path, cc="/no-cc", **opts)
        for report in (first, second):
            self.assertEqual(report["executable_sha256"], sha256(path.read_bytes()).hexdigest())
            rows = {row["name"]: row for row in report["executable_proof"]["functions"]}
            self.assertEqual(list(rows), list(names))
            yield rows

    def test_compiled_search_library_and_recheck(self):
        for rows in self.compiled(SEARCH, NAMES):
            for name in NAMES:
                self.assertEqual(rows[name]["parameters"][:2], [64, 64])
                self.assertEqual(rows[name]["reads"], 1)
            for name in ("locate", "first_line", "lower_bound"):
                self.assertEqual(rows[name]["loops"], 1)
                self.assertEqual(rows[name]["result_check"], "unique_contract")
            self.assertTrue(rows["lower_bound"]["precondition"])
            self.assertEqual(rows["first_line"]["writes"], 1)
            self.assertEqual(len(rows["row_start"]["parameters"]), 7)

    def test_plain_library_output_for_native_slices(self):
        path = self.work/"test.dylib"
        for source, functions in ((builds.EXAMPLES/"peek.slop", {"peek": PEEK}),
                                  (SEARCH, {"locate": LOCATE, "first_line": LINE})):
            path.write_bytes(image(**functions))
            args = ["slop lib", str(source), "--no-z3", "--recheck", str(path)]
            for name in functions:
                args.extend(("--export", name))
            with (self.subTest(exports=list(functions)), patch.object(native_proof, "apple_arm64", return_value=True),
                  patch.dict(os.environ, SLOPC=str(builds.COMPILER)), patch("sys.argv", args),
                  patch("sys.stdout", new_callable=StringIO) as out, patch("sys.stderr", new_callable=StringIO) as err):
                self.assertEqual(library.main(), 0, err.getvalue())
                lines = out.getvalue().splitlines()
                self.assertIn(f'Reads stay inside the slices passed to {", ".join(functions)}.', lines)
                self.assertNotIn("leaves memory", out.getvalue())
                self.assertNotIn("KiB", out.getvalue())
                if "first_line" in functions:
                    self.assertIn("Writes stay inside the writable slices passed to first_line. "
                                  "A writable slice that overlaps another slice stops the call.", lines)
                else:
                    self.assertNotIn("Writes stay", out.getvalue())

    def test_compiled_bytes_and_signed_rows(self):
        for file, names in (("peek", ("peek",)), ("row_byte", ("first_byte", "first_byte_or"))):
            for rows in self.compiled(builds.EXAMPLES/(file+".slop"), names):
                self.assertTrue(all(row["reads"] == 1 for row in rows.values()))

    def test_compiled_flags_records_offsets_masks_and_unit_writes(self):
        from lab.test_wasm_loops import OTHERS, SETS
        from lab.test_wasm_writes import PUT
        self.source.write_text(OTHERS+SETS+PUT)
        names = ("has", "record", "match_at", "blanks", "put")
        for rows in self.compiled(self.source, names):
            for name in names[:-1]:
                self.assertEqual(rows[name]["loops"], 1)
            self.assertEqual(rows["match_at"]["reads"], 2)
            self.assertEqual((rows["put"]["results"], rows["put"]["writes"]), ([], 1))

    def test_clang_size_optimized_counters(self):
        from lab.test_wasm_loops import OTHERS, SETS
        self.source.write_text(OTHERS+SETS)
        # Clang -Oz can count down from zero while advancing two pointers,
        # and keep a previous measure without a separate remaining count.
        match = (0xab01001f, 0x54000382, 0xab03005f, 0x54000342, 0xeb040028, 0xfa482062,
                 0x54000069, 0x52800000, RET, 0xd280000b, 0x8b040008, 0xcb010089, 0xcb0303ea,
                 0xaa0b03ec, 0xeb0b015f, 0x54000140, 0xd100058b, 0xeb0b009f, 0x54000168,
                 0xeb0c013f, 0x54000120, 0x3840150d, 0x3840144e, 0x6b0e01bf, 0x54fffea0,
                 0xcb0c03e8, 0xeb03011f, 0x1a9f37e0, RET, TRAP)
        blanks = (0xab01001f, 0x54000382, 0xaa0003e8, 0xd280000b, 0xd2800000, 0x52800029,
                  0xd284c00a, 0xf2c0002a, 0x5280002d, 0xeb00002c, 0x54000220, 0x3860690e,
                  0x710081df, 0x9ace212e, 0x8a0a01ce, 0xfa4099c4, 0x54000180, 0xcb0b002b,
                  0xeb0b001f, 0x1a9f97eb, 0x2a0b01ab, 0x3600010b, 0xb1000400, 0x540000c2,
                  0x5280000d, 0xaa0c03eb, 0x17ffffef, 0xaa0103e0, RET, TRAP)
        profile = spec(self.source, "match_at", "blanks")
        rows = arm.validate(image(match_at=match, blanks=blanks), profile)["functions"]
        self.assertEqual([row["reads"] for row in rows], [2, 1])

    def test_clang_17_negated_progress_measure(self):
        from lab.test_wasm_loops import SETS
        self.source.write_text(SETS)
        # Clang 17 -Oz for arm64-apple-macos15 saves i-len in x12.
        # After the first iteration, (x12+len) must be below the new i.
        blanks = (0xab01001f, 0x54000382, 0xaa0003e8, 0xd280000c, 0xd2800000, 0x52800029,
                  0xd284c00a, 0xf2c0002a, 0x5280002d, 0xeb01000b, 0x54000220, 0x3860690e,
                  0x710081df, 0x9ace212e, 0x8a0a01ce, 0xfa4099c4, 0x54000180, 0x8b01018c,
                  0xeb00019f, 0x1a9f27ec, 0x2a0c01ac, 0x3600010c, 0xb1000400, 0x540000c2,
                  0x5280000d, 0xaa0b03ec, 0x17ffffef, 0xaa0103e0, RET, TRAP)
        raw = image(blanks=blanks)
        for local in (True, False):
            profile = spec(self.source, "blanks", local=local)
            row, = arm.validate(raw, profile)["functions"]
            self.assertEqual((row["loops"], row["reads"], row["result_check"]), (1, 1, "unique_contract"))
            # Clear the first-iteration flag, stop incrementing i, or drop tab from the mask.
            for index, bit in ((8, 5), (22, 10), (6, 14)):
                with self.subTest(local=local, index=index):
                    bad = altered(raw, START+4*index, words(blanks[index] ^ (1 << bit)))
                    self.failure("code_loop", arm.validate, bad, profile)

    def test_addresses_bounds_and_even_discarded_loads(self):
        for local in (True, False):
            profile = spec(builds.EXAMPLES/"peek.slop", "peek", local=local)
            raw = image(peek=PEEK)
            arm.validate(raw, profile)
            # ldrb [x8,#1], b.hi instead of b.hs, and a truncated W address.
            for i, change in ((5, 1024), (3, 10), (4, 1 << 31)):
                bad = altered(raw, START+4*i, words(PEEK[i] ^ change))
                issue = self.failure("code_mismatch", arm.validate, bad, profile)
                self.assertIn("read outside", issue["message"])
                if i == 4:
                    self.assertGreaterEqual(sum(issue["abi_inputs"][:3]), 1 << 32)
            # LDRB WZR,[x0,x1] touches one byte just past the end.
            bad = image(peek=(0x3861681f, *PEEK))
            self.failure("code_mismatch", arm.validate, bad, profile)
            for op in (0xd4000001, 0xd4001001, 0xffffffff, 0x39000000, 0xf94003e0, 0xd63f0000):
                self.failure("code_format", arm.validate, image(peek=(op, *PEEK)), profile)

    def test_calls_follow_the_helper_in_the_callers_state(self):
        profile = spec(builds.EXAMPLES/"peek.slop", "peek")
        # Save FP/LR, establish a frame, BL to a local symbol, restore and return.
        caller = (0xa9bf7bfd, 0x910003fd, 0x94000003, 0xa8c17bfd, RET)
        raw = image(peek=caller, helpers={"read": PEEK})
        fn, = arm.validate(raw, profile)["functions"]
        self.assertEqual((fn["calls"], fn["reads"]), (1, 1))
        for i, word in ((0, 0xd503201f), (2, 0x94000004), (2, 0x97fffffe), (3, RET),
                        (3, 0xa8c27bfd), (6, 0xd4000001)):
            self.failure("code_format", arm.validate, altered(raw, START+4*i, words(word)), profile)
        self.failure("code_mismatch", arm.validate, altered(raw, START+40, words(PEEK[5]^1024)), profile)
        self.failure("code_format", arm.validate, image(peek=PEEK, helpers={"unused": (RET,)}), profile)
        # The private symbol must agree with the function starts table.
        sym = struct.unpack_from("<I", raw, raw.index(words(2, 24))+8)[0]
        self.failure("code_format", arm.validate, altered(raw, sym+8, words(START+24)), profile)
        search = spec(builds.EXAMPLES/"newline.slop", "locate")
        fn, = arm.validate(image(locate=caller, helpers={"search": LOCATE}), search)["functions"]
        self.assertEqual((fn["calls"], fn["loops"]), (1, 1))

    def test_elf_helper_before_the_export_uses_the_real_branch_offset(self):
        profile = spec(builds.EXAMPLES/"peek.slop", "peek")
        helper = words(*PEEK[:-1], 0xd4207d00)  # GCC's BRK #1000
        call = 0x94000000 | (-(len(PEEK)+2) & 0x3ffffff)
        caller = words(0xa9bf7bfd, 0x910003fd, call, 0xa8c17bfd, RET)

        def check(data):
            fn = elf_library.Function(data, len(helper), len(data), ((0, len(helper)),))
            with patch.object(elf_library, "functions", return_value={"peek": fn}):
                return arm.validate(data, profile, elf=True)["functions"][0]

        row = check(helper+caller)
        self.assertEqual((row["calls"], row["reads"]), (1, 1))
        self.failure("code_format", check, helper+altered(caller, 8, words(call+1)))
        self.failure("code_mismatch", check, altered(helper, 20, words(PEEK[5] ^ 1024))+caller)

    def test_gcc_can_compute_a_low_word_without_defining_the_high_word(self):
        self.source.write_text("pub fn scale(x:u32)->u32 ensures out==(x*3)%4294967296 = x *% 3\n")
        profile = spec(self.source, "scale")
        # ADD X0,X0,X0,LSL #1. A W0 return is safe. Reading its high half is not.
        arm.validate(image(scale=(0x8b000400, RET)), profile)
        self.failure("code_format", arm.validate, image(scale=(0x8b000400, 0xd360fc00, RET)), profile)

    def test_one_byte_store_and_wider_or_early_writes(self):
        from lab.test_wasm_writes import PUT
        self.source.write_text(PUT)
        profile = spec(self.source, "put")
        # Check i < len, then STRB WZR,[x0,x2]. The precondition does
        # not excuse a store on a path where the caller has broken it.
        put = (0xab01001f, 0x540000a2, 0xeb01005f, 0x54000062, 0x3822681f, RET, TRAP)
        raw = image(put=put)
        arm.validate(raw, profile)
        for size in (1, 2, 3):
            bad = altered(raw, START+16, words(put[4] | size << 30))
            issue = self.failure("code_mismatch", arm.validate, bad, profile)
            self.assertEqual(issue["outcome"]["bytes"], 1 << size)
        issue = self.failure("code_mismatch", arm.validate, altered(raw, START+12, words(put[3] ^ 10)), profile)
        self.assertTrue(issue["breaks_precondition"])
        # Writeback to the data register has unpredictable semantics.
        self.failure("code_format", arm.validate, altered(raw, START+16, words(0x38001400)), profile)

    def test_character_set_mask_and_range(self):
        from lab.test_byte_sets import BLANK, BRACKET
        self.source.write_text(BLANK+BRACKET)
        blank = (0x12001c08, 0x7100811f, 0x54000148, 0x92401c08, 0x52800029, 0x9ac82128, 0xd284c009,
                 0xf2c00029, 0xea09011f, 0x54000060, 0x52800020, RET, 0x52800000, RET)
        bracket = (0x12001c08, 0x52800029, 0x5100a108, 0x7100d51f, 0x5280002a, 0x9ac82148,
                   0xd280006a, 0xf2e0050a, 0x8a0a0108, 0xfa409904, 0x1a9f1120, RET)
        raw = image(blank=blank, bracket=bracket)
        for local in (True, False):
            profile = spec(self.source, "blank", "bracket", local=local)
            arm.validate(raw, profile)
            for index, bit, c in ((6, 14, 9), (6, 16, 11), (7, 5, 32), (len(blank)+7, 8, 91)):
                wrong = altered(raw, START+4*index, words((blank+bracket)[index] ^ (1 << bit)))
                issue = self.failure("code_mismatch", arm.validate, wrong, profile)
                self.assertEqual(issue["inputs"], {"c": c})

    def test_first_line_rejects_an_underconstrained_write(self):
        source = "pub fn first_line"+SEARCH.read_text().split("pub fn first_line")[1]
        self.source.write_text(source.replace("dst[i]==(if i<out then src[i] else old(dst[i]))",
                                              "i<out ==> dst[i]==src[i]"))
        profile = spec(self.source, "first_line")
        self.failure("code_result", arm.validate, image(first_line=LINE), profile)

    def test_first_match_not_last_and_progress(self):
        from lab.test_wasm_loops import SEARCHES
        self.source.write_text(SEARCHES.split("pub fn skip")[0] +
                               SEARCHES.split("pub fn last")[0].replace("locate", "first"))
        profile = spec(self.source, "locate", "first", "last")
        # Count down from len, stopping at the first hit from the right.
        last = (0xab01001f, 0x54000182, 0xaa0103e8, 0x12001c49, 0xb40000e8,
                0xd1000508, 0x3868680a, 0x6b09015f, 0x54ffff81, 0xaa0803e0, RET, 0xaa0103e0, RET, TRAP)
        raw = image(locate=(0x14000001,), first=LOCATE, last=last)
        arm.validate(raw, profile)
        # A single byte redirects the tail call from first to last.
        bad = altered(raw, START, bytes([1+len(LOCATE)]))
        self.failure("code_loop", arm.validate, bad, profile)
        # Stop advancing the counter, without changing any exit test.
        bad = altered(raw, START+4*9, words(LOCATE[8]^1024))
        self.failure("code_loop", arm.validate, bad, profile)

    def test_overlap_wrong_destination_and_missing_contract(self):
        profile = spec(SEARCH, "first_line")
        raw = image(first_line=LINE)
        arm.validate(raw, profile)
        # Branch to the next instruction even on overlap, or store into src.
        for i, word in ((8, 0x54000028), (17, 0x38286809)):
            with self.assertRaises(verified.Failure) as exc:
                arm.validate(altered(raw, START+4*i, words(word)), profile)
            self.assertIn(exc.exception.fields["code"], ("code_loop", "code_mismatch"))
            self.assertRegex(str(exc.exception), "overlap|write outside")
        self.source.write_text((builds.EXAMPLES/"newline.slop").read_text().split("fn main")[0].replace(
            "&& all(0,out,|j| src[j]!=needle)", ""))
        weak = spec(self.source, "locate")
        self.failure("code_result", arm.validate, image(locate=LOCATE), weak)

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

    def test_variable_shift_counts_wrap_at_the_word_width(self):
        for bits in (32, 64):
            left = 0x1ac12000 | ((bits == 64) << 31)
            x = (1 << (bits-1))+5
            for n in (0, bits-1, bits, 3*bits+7):
                self.assertEqual(self.run_words([left], x, n, bits), (x << (n % bits)) % (1 << bits))
                self.assertEqual(self.run_words([left | 1024], x, n, bits), x >> (n % bits))
