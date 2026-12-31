"""Decode RV64IMC and resolve direct control flow in a closed ELF text section.

A 16-bit instruction stands for exactly one 32-bit instruction, so nothing
after this file has to know about it except its length. Anything outside the
table is refused. That covers floating point, vectors, atomics, every other
extension and the encodings that the manual reserves or uses as hints.
"""

from dataclasses import dataclass

from . import arm64_flow, codeproof
from .arm64_flow import MAX_CALLS, MAX_STEPS, Point


RA, SP = 1, 2
BRANCHES = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}
LOADS = {0: "lb", 1: "lh", 2: "lw", 3: "ld", 4: "lbu", 5: "lhu", 6: "lwu"}
STORES = {0: "sb", 1: "sh", 2: "sw", 3: "sd"}
IMMEDIATE = {0: "addi", 2: "slti", 3: "sltiu", 4: "xori", 6: "ori", 7: "andi"}
# The third and seventh function fields of each register operation.
REGISTER = {(0, 0): "add", (1, 0): "sll", (2, 0): "slt", (3, 0): "sltu", (4, 0): "xor", (5, 0): "srl", (6, 0): "or",
            (7, 0): "and", (0, 32): "sub", (5, 32): "sra", (0, 1): "mul", (1, 1): "mulh", (2, 1): "mulhsu",
            (3, 1): "mulhu", (4, 1): "div", (5, 1): "divu", (6, 1): "rem", (7, 1): "remu"}
REGISTER_WORD = {(0, 0): "addw", (1, 0): "sllw", (5, 0): "srlw", (0, 32): "subw", (5, 32): "sraw", (0, 1): "mulw",
                 (4, 1): "divw", (5, 1): "divuw", (6, 1): "remw", (7, 1): "remuw"}
TRAPS = {0x00100073, 0xc0001073}  # EBREAK, or a write to a counter that is always read-only
# SLLI on x0 right before a 32-bit EBREAK asks a debugger for a service. QEMU
# provides that too, and the program goes on. The first half may even belong to
# whatever the file holds before the code.
REQUEST = bytes.fromhex("1310f00173001000")
WRITES_NOTHING = {*BRANCHES.values(), *STORES.values(), "trap", "ecall"}


@dataclass(frozen=True)
class Instruction:
    op: str
    rd: int = 0
    rs1: int = 0
    rs2: int = 0
    imm: int = 0
    size: int = 4

    @property
    def key(self):
        """Everything except the length."""
        return self.op, self.rd, self.rs1, self.rs2, self.imm


# The one frame that a caller of a private helper may build, in this order.
# It holds only the return address, which no other instruction can reach.
FRAME = (("addi", SP, SP, 0, -16), ("sd", 0, SP, RA, 8), ("ld", RA, SP, 0, 8), ("addi", SP, SP, 0, 16))
SAVED = 2  # How many of those steps come before a call.


def bits(word, high, low):
    return word >> low & (1 << high-low+1)-1


def signed(value, width):
    return value - (value >> width-1 << width)


def gather(word, places):
    """Join single bits, listed from the most significant one down, as the manual prints them."""
    value = 0
    for place in places:
        value = value << 1 | word >> place & 1
    return value


def wide(word):
    """A 32-bit instruction, or None if it is not in the table."""
    opcode, rd, funct3, rs1, rs2, funct7 = (bits(word, *at) for at in ((6, 0), (11, 7), (14, 12), (19, 15), (24, 20), (31, 25)))
    imm = signed(word >> 20, 12)
    if word in TRAPS:
        return Instruction("trap")
    if word == 0x73:
        return Instruction("ecall")
    if opcode == 0x37:
        return Instruction("lui", rd, imm=signed(word >> 12, 20) << 12)
    if opcode == 0x6f:
        return Instruction("jal", rd, imm=2*signed(gather(word, (31, *range(19, 11, -1), 20, *range(30, 20, -1))), 20))
    if opcode == 0x67 and funct3 == 0:
        return Instruction("jalr", rd, rs1, imm=imm)
    if opcode == 0x63 and funct3 in BRANCHES:
        imm = 2*signed(gather(word, (31, 7, *range(30, 24, -1), *range(11, 7, -1))), 12)
        return Instruction(BRANCHES[funct3], 0, rs1, rs2, imm)
    if opcode == 0x03 and funct3 in LOADS:
        return Instruction(LOADS[funct3], rd, rs1, imm=imm)
    if opcode == 0x23 and funct3 in STORES:
        return Instruction(STORES[funct3], 0, rs1, rs2, signed(funct7 << 5 | rd, 12))
    if opcode in (0x13, 0x1b):
        suffix, most = ("w", 32) if opcode == 0x1b else ("", 64)
        if funct3 in (1, 5):
            # The count takes six bits here, or five for a 32-bit shift.
            kind, count = word >> 26, bits(word, 25, 20)
            name = {(1, 0): "slli", (5, 0): "srli", (5, 16): "srai"}.get((funct3, kind))
            return Instruction(name+suffix, rd, rs1, imm=count) if name and count < most else None
        if funct3 in IMMEDIATE and (not suffix or funct3 == 0):
            return Instruction(IMMEDIATE[funct3]+suffix, rd, rs1, imm=imm)
    if opcode in (0x33, 0x3b):
        name = (REGISTER if opcode == 0x33 else REGISTER_WORD).get((funct3, funct7))
        return Instruction(name, rd, rs1, rs2) if name else None
    return None


def short(word):
    """The 32-bit instruction that a 16-bit one stands for, or None."""
    quadrant, funct3 = word & 3, word >> 13
    rd, rs2 = bits(word, 11, 7), bits(word, 6, 2)
    # Three-bit fields name x8 to x15.
    left, right = 8+bits(word, 9, 7), 8+bits(word, 4, 2)
    imm = signed(gather(word, (12, 6, 5, 4, 3, 2)), 6)
    count = imm & 63

    def made(op, rd=0, rs1=0, rs2=0, imm=0):
        return Instruction(op, rd, rs1, rs2, imm, 2)

    if word == 0:
        return made("trap")  # The manual keeps this one illegal forever.
    if quadrant == 0:
        single, double = 4*gather(word, (5, 12, 11, 10, 6)), 8*gather(word, (6, 5, 12, 11, 10))
        return {0: lambda: (up := 4*gather(word, (10, 9, 8, 7, 12, 11, 5, 6))) and made("addi", right, SP, imm=up) or None,
                2: lambda: made("lw", right, left, imm=single), 3: lambda: made("ld", right, left, imm=double),
                6: lambda: made("sw", 0, left, right, single), 7: lambda: made("sd", 0, left, right, double),
                }.get(funct3, lambda: None)()
    if quadrant == 1:
        if funct3 == 0:
            # Adding zero to x0 is the usual way to do nothing. Other such forms are hints.
            return made("addi", rd, rd, imm=imm) if bool(rd) == bool(imm) else None
        if funct3 == 1:
            return made("addiw", rd, rd, imm=imm) if rd else None
        if funct3 == 2:
            return made("addi", rd, 0, imm=imm) if rd else None
        if funct3 == 3 and rd == SP:
            down = 16*signed(gather(word, (12, 4, 3, 5, 2, 6)), 6)
            return made("addi", SP, SP, imm=down) if down else None
        if funct3 == 3:
            return made("lui", rd, imm=imm << 12) if rd and imm else None
        if funct3 == 4:
            action = bits(word, 11, 10)
            if action < 3:
                if action == 2:
                    return made("andi", left, left, imm=imm)
                return made(("srli", "srai")[action], left, left, imm=count) if count else None
            name = {0: "sub", 1: "xor", 2: "or", 3: "and", 4: "subw", 5: "addw"}.get(bits(word, 12, 12) << 2 | bits(word, 6, 5))
            return made(name, left, left, right) if name else None
        if funct3 == 5:
            return made("jal", 0, imm=2*signed(gather(word, (12, 8, 10, 9, 6, 7, 2, 11, 5, 4, 3)), 11))
        return made(("beq", "bne")[funct3-6], 0, left, 0, 2*signed(gather(word, (12, 6, 5, 2, 11, 10, 4, 3)), 8))
    # The rest use a full register field, and the stack pointer as the base.
    if funct3 == 0:
        return made("slli", rd, rd, imm=count) if rd and count else None
    if funct3 == 2:
        return made("lw", rd, SP, imm=4*gather(word, (3, 2, 12, 6, 5, 4))) if rd else None
    if funct3 == 3:
        return made("ld", rd, SP, imm=8*gather(word, (4, 3, 2, 12, 6, 5))) if rd else None
    if funct3 == 4:
        if word >> 12 & 1:
            if rs2:
                return made("add", rd, rd, rs2) if rd else None
            return made("jalr", RA, rd) if rd else made("trap")
        if rs2:
            return made("add", rd, 0, rs2) if rd else None
        return made("jalr", 0, rd) if rd else None
    if funct3 == 6:
        return made("sw", 0, SP, rs2, 4*gather(word, (8, 7, 12, 11, 10, 9)))
    if funct3 == 7:
        return made("sd", 0, SP, rs2, 8*gather(word, (9, 8, 7, 12, 11, 10)))
    return None


def decode(code, pos=0):
    """The instruction at this byte, or None. The two lowest bits give its length."""
    if len(code)-pos < 2:
        return None
    if code[pos] & 3 != 3:
        return short(int.from_bytes(code[pos:pos+2], "little"))
    return wide(int.from_bytes(code[pos:pos+4], "little")) if len(code)-pos >= 4 else None


class Text(arm64_flow.Text):
    """Each function is one run of instructions from its first byte.

    A branch into the middle of one finds no entry here, so no byte can
    belong to two instructions.
    """

    def __init__(self, bodies, unit=2):
        self.words, self.owner, self.starts = {}, {}, {}
        self.visited = set()
        at = 0
        for name, code in bodies.items():
            self.starts[name] = start = at
            while at < start+len(code):
                pos = at-start
                word = decode(code, pos)
                if word is None or word.size % unit:
                    raw = code[pos:pos+(4 if code[pos] & 3 == 3 else 2)]
                    codeproof.fail("code_format", f"{name} at instruction byte {pos}. unsupported riscv64 instruction "
                                   f"0x{int.from_bytes(raw, 'little'):0{2*len(raw)}x}", function=name, offset=pos)
                self.owner[at], self.words[at] = name, word
                at += word.size
            if not 0 < sum(owner == name for owner in self.owner.values()) <= MAX_STEPS:
                codeproof.fail("code_format", "invalid riscv64 function length")


class Flow(arm64_flow.Flow):
    @staticmethod
    def returns(word):
        return word.key == ("jalr", 0, RA, 0, 0)

    @staticmethod
    def traps(word):
        return word.op == "trap"

    @staticmethod
    def moves_only(word):
        return word.op in ("jal", "jalr") or word.key in FRAME

    def next(self, point):
        at, stack, frame = point.at, point.returns, point.frame
        word, owner = self.text.words[at], self.text.owner
        after = at+word.size
        if self.traps(word):
            return
        if self.returns(word):
            if frame:
                self.invalid(point, "unrestored call frame")
            if stack:
                yield Point(stack[-1], stack[:-1], SAVED)
            return
        if word.op == "jal":
            target, inside = at+word.imm, owner.get(at+word.imm) == owner[at]
            if word.rd == RA:
                if (frame != SAVED or len(stack) >= MAX_CALLS or target not in self.text.starts.values()
                        or owner.get(after) != owner[at]):
                    self.invalid(point, "invalid helper call or return address")
                self.calls.add(at)
                yield Point(target, stack+(after,))
                return
            if word.rd or not inside and (frame or target not in self.text.starts.values()):
                self.invalid(point, "out-of-body jump")
            if not inside:
                self.calls.add(at)
            yield Point(target, stack, frame)
            return
        if word.op in ("jalr", "ecall"):
            self.invalid(point, "indirect jump or system call")
        if word.key in FRAME:
            if frame != FRAME.index(word.key):
                self.invalid(point, "invalid call frame")
            frame = (frame+1) % len(FRAME)
        if word.op in BRANCHES.values():
            if owner.get(at+word.imm) != owner[at]:
                self.invalid(point, "out-of-body conditional jump")
            yield Point(at+word.imm, stack, frame)
        if owner.get(after) != owner[at]:
            self.invalid(point, "fallthrough outside function")
        yield Point(after, stack, frame)
