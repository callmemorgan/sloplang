"""Compilers test a byte against a set of characters with one shift and a mask."""

from base64 import b64encode
import random
import unittest
from unittest.mock import patch

from lab import codeproof, test_byte_contracts as binary
from lab.test_wasm_memory import Checks, EngineChecks, guarded, reader


BLANK = """pub fn blank(c:u8)->Bool !{}
  ensures out==(c==32 || c==9 || c==10 || c==13)
= c==32 || c==9 || c==10 || c==13
"""
BRACKET = """pub fn bracket(c:u8)->Bool !{}
  ensures out==contains("()[]",c)
= c==40 || c==41 || c==91 || c==93
"""
# Bit n of a mask stands for character 9+n, or 40+n in the second one.
BLANKS = sum(1 << c-9 for c in b"\t\n\r ")
BRACKETS = sum(1 << c-40 for c in b"()[]")
LOW = "get 0; i32.const 255; i32.and;"
# Leave the distance in local 1. Return false if it doesn't fit in the word.
NEAR = LOW+"i32.const -9; i32.add; tee 1; i32.const {last}; i32.gt_u; if; i32.const 0; return; end;"
TEST = "i32.const 1; get 1; i32.shl; i32.const {mask}; i32.and; i32.const 0; i32.ne"
PICK = "i32.const {mask}; get 1; i32.shr_u; i32.const 1; i32.and"
WIDE = (NEAR.replace("-9", "-40").format(last=63) +
        "i64.const 1; get 1; extend; i64.shl; i64.const {mask}; i64.and; i64.const 0; i64.ne")
OTHERS = """pub fn sign(c:u8)->Bool !{}
  ensures out==contains("+-.eE",c)
= c==43 || c==45 || c==46 || c==69 || c==101
pub fn vowel(c:u8)->Bool !{}
  ensures out==contains("aeiouAEIOU",c)
= c==97 || c==101 || c==105 || c==111 || c==117 || c==65 || c==69 || c==73 || c==79 || c==85
pub fn has_bit(in map:[u8],i:usize)->Bool !{}
  ensures out==(i/8<map.len && (map[i/8]>>(i%8))&1==1)
= {
  let at=i/8
  if at>=map.len { return false }
  (map[at]>>(i%8))&1==1
}
"""


def module(code, name="blank"):
    return reader(code, name=name, inputs=(32,), locals_=b"\x01\x01\x7f")


class Sets(Checks):
    def test_every_bit_of_a_mask_counts(self):
        both = self.source_specs(BLANK, "blank")
        for code in (TEST, PICK, TEST.replace("i32.const {mask}; i32.and", "i32.const {mask}; i32.and; i32.const {mask}; i32.and")):
            self.accepts(module((NEAR+code).format(last=23, mask=BLANKS)), both)
        for bit in range(24):
            wrong = (NEAR+(TEST if bit % 2 else PICK)).format(last=23, mask=BLANKS ^ 1 << bit)
            for error in self.denies(module(wrong), "code_mismatch", "violate its Slop postcondition", both):
                self.assertEqual(error["inputs"], {"c": 9+bit})
                self.assertIs(error["outcome"]["out"], 9+bit not in b"\t\n\r ")

    def test_an_amount_counts_modulo_the_width(self):
        # Without a check of its size, the distance starts over after 32 characters.
        both = self.source_specs(BLANK, "blank")
        for last in (31, 32, 255):
            code = module((NEAR+TEST).format(last=last, mask=BLANKS))
            if last == 31:
                self.accepts(code, both)
                continue
            for error in self.denies(code, "code_mismatch", "violate its Slop postcondition", both):
                c = error["inputs"]["c"]
                self.assertIn(9+(c-9) % 32, b"\t\n\r ")
                self.assertNotIn(c, b"\t\n\r ")

    def test_an_amount_can_be_a_sum(self):
        # The first branch keeps the sum small, so it never wraps there.
        both = self.source_specs("pub fn pick(n:u32)->Bool !{} ensures out==(n==2 || n==5) = n==2 || n==5\n", "pick")
        code = """get 0; i32.const 8; i32.lt_u; if; i32.const 1; get 0; i32.const {more}; i32.add; i32.shl;
                  i32.const {mask}; i32.and; i32.const 0; i32.ne; return; end; i32.const 0"""
        members = 1 << 2 | 1 << 5
        for more in (0, 1, 24):
            self.accepts(module(code.format(more=more, mask=members << more), "pick"), both)
            for error in self.denies(module(code.format(more=more, mask=members << more+1), "pick"),
                                     "code_mismatch", "violate its Slop postcondition", both):
                self.assertIn(error["inputs"]["n"], (2, 3, 5, 6))

    def test_a_malformed_body_costs_no_proof(self):
        # The amounts here take a proof, but nobody needs it for a body with an unknown instruction.
        code = (NEAR+TEST+"; memory.grow 0").format(last=23, mask=BLANKS)
        with patch.object(codeproof.Obligation, "implied") as asked:
            self.denies(module(code), "code_format", "unsupported opcode 0x40", self.source_specs(BLANK, "blank"))
        asked.assert_not_called()

    def test_bits_past_the_width_are_lost(self):
        # The highest bit of a word falls out unless the amount is a multiple of 32.
        both = self.source_specs("pub fn kept(n:u32)->Bool !{} ensures out==(n%32==0) = n%32==0\n", "kept")
        self.accepts(module("i32.const -2147483648; get 0; i32.shl; i32.const 0; i32.ne", "kept"), both)

    def test_a_mask_can_fill_a_64_bit_word(self):
        both = self.source_specs(BRACKET, "bracket")
        self.accepts(module(WIDE.format(mask=BRACKETS), "bracket"), both)
        for bit in (0, 1, 2, 31, 32, 51, 52, 53, 62):
            wrong = module(WIDE.format(mask=BRACKETS ^ 1 << bit), "bracket")
            for error in self.denies(wrong, "code_mismatch", "violate its Slop postcondition", both):
                self.assertEqual(error["inputs"], {"c": 40+bit})

    def test_what_one_path_knows_about_a_shift_stays_there(self):
        # Shift a word by the first byte in 64 bits if it is 32 or more, and in 32 bits otherwise. Both paths then hold
        # the same expression. It only stands for one of 32 constants on the second path.
        word, mask, top = 0xffbfec3a, 0x80268840, 1 << 31
        members = [k for k in range(32) if word << k & top]
        code = f"""get 1; i32.eqz; if; i32.const 0; return; end; get 0; i32.load8_u 0 0; tee 3;
            i32.const 63; i32.gt_u; if; i32.const 0; return; end; get 1; i32.const 77; i32.ne; if;
            get 3; i32.const 32; i32.ge_u; if; i64.const {word}; get 3; extend; i64.shl; i64.const {mask}; i64.and; wrap; set 2;
            else; i32.const {word-2**32}; get 3; i32.shl; i32.const {mask-2**32}; i32.and; set 2; end;
            get 2; i32.const {-top}; i32.and; i32.const 31; i32.shr_u; return; else; i32.const 0; return; end;"""
        raw = reader(guarded(code), name="odd", inputs=(32, 32), locals_=b"\x01\x02\x7f")
        for more in ((), range(32, 64)):
            test = " || ".join(f"s[0]=={k}" for k in (*members, *more))
            both = self.source_specs(f"""pub fn odd(s:Bytes)->Bool !{{}}
  ensures out==(s.len>0 && s.len!=77 && ({test}))
= s.len>0 && s.len!=77 && ({test})
""", "odd")
            if more:
                self.denies(raw, "code_mismatch", "violate its Slop postcondition", both)
            else:
                self.accepts(raw, both)


@unittest.skipUnless(binary.NODE and binary.ZIG, "Node and Zig required to run compiled libraries")
class Engine(EngineChecks):
    def test_compiled_sets_agree_with_plain_ones(self):
        rng = random.Random(44)
        self.source.write_text(BLANK+BRACKET+OTHERS)
        names = "blank", "bracket", "sign", "vowel", "has_bit"
        output, _ = self.build(self.source, *names, no_z3=True)
        memory = rng.randbytes(65536)
        jobs = []
        for name, members in zip(names, (b" \t\r\n", b"()[]", b"+-.eE", b"aeiouAEIOU")):
            rows = [[[c+256*high], str(int(c in members))] for c in range(256) for high in (0, 1, 2**24-1)]
            jobs.append([str(output), name, b64encode(memory).decode(), rows])
        rows = []
        for _ in range(4000):
            start, length = rng.choice((0, 9, 65530, 65536)), rng.choice((0, 1, 2, 6, 65536))
            i = rng.choice((0, 7, 8, rng.randrange(8*length+9), 2**32-1))
            bits = memory[start:start+length] if start+length <= 65536 else None
            rows.append([[start, length, i], None if bits is None else str(bits[i//8] >> i % 8 & 1 if i//8 < length else 0)])
        jobs.append([str(output), "has_bit", b64encode(memory).decode(), rows])
        self.run_node(jobs)


if __name__ == "__main__":
    unittest.main()
