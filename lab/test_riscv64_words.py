"""Compare the RISC-V reader with the manual, and with a processor if there is one.

A short interpreter follows the manual one instruction at a time. The reader
follows the same program with unknown inputs, with Z3 and without it. Both have
to agree on every register and branch for words near the constants in the code.
A RISC-V machine or QEMU then runs the same bytes, which checks the interpreter.
"""

from itertools import product
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import z3

from lab import elf_library, linked_integer, native_proof, replay_terms, riscv64_flow as flow, riscv64_proof
from lab.test_byte_contracts import ZIG
from lab.riscv64_flow import Instruction
from lab.test_native_words import Recorder, choices, evaluate, unsearched


FULL = 1 << 64
REGISTERS = sorted(riscv64_proof.VOLATILE)
LETTERS = dict(zip("abcdtuvwxy0", (10, 11, 12, 13, 14, 15, 5, 6, 7, 28, 0)))
OUTCOME = 31  # Whether the last branch was taken.

# Load every register that a function may change, call the code and store them again.
HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <sys/mman.h>

void enter(void *code, uint64_t *registers);
__asm__(".text\n.globl enter\nenter:\n"
    "addi sp, sp, -32\nsd ra, 0(sp)\nsd s0, 8(sp)\nsd s1, 16(sp)\nmv s1, a0\nmv s0, a1\n"
    LOAD "jalr ra, 0(s1)\n" STORE
    "ld ra, 0(sp)\nld s0, 8(sp)\nld s1, 16(sp)\naddi sp, sp, 32\nret\n");

int main(void) {
    static uint64_t w[COUNT];
    uint32_t head[2];
    unsigned char *code = mmap(0, 4096, PROT_READ|PROT_WRITE|PROT_EXEC, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
    if (code == MAP_FAILED) return 2;
    while (fread(head, 4, 2, stdin) == 2) {
        if (head[0] > 4096 || fread(code, 1, head[0], stdin) != head[0]) return 1;
        __builtin___clear_cache((char *)code, (char *)code+4096);
        while (head[1]--) {
            if (fread(w, 8, COUNT, stdin) != COUNT) return 1;
            enter(code, w);
            fwrite(w, 8, COUNT, stdout);
        }
    }
    return 0;
}
"""

NAMES = ("zero ra sp gp tp t0 t1 t2 s0 s1 a0 a1 a2 a3 a4 a5 a6 a7 s2 s3 s4 s5 s6 s7 s8 s9 s10 s11 t3 t4 t5 t6").split()
GROUPS = {"sum": "add|sub|addw|subw", "both": "add|sub|mul", "low": "addw|subw|mulw", "logic": "and|or|xor", "flag": "slt|sltu",
          "same": "beq|bne", "less": "blt|bge|bltu|bgeu", "branch": "beq|bne|blt|bge|bltu|bgeu", "left": "slli|slliw",
          "right": "srli|srai|srliw|sraiw", "plus": "addi|addiw", "divide": "div|divu|rem|remu|divw|divuw|remw|remuw",
          "turn": "sll|srl|sra|sllw|srlw|sraw", "high": "mulh|mulhsu|mulhu"}
MASK = "sub|subw:u,0,t/plus:u,t,-1/plus:u,t,-1/srai:u,a,63|31/sraiw:u,a,31"
# Orders of instructions that the reader treats specially, and others that only
# look like them. A bar separates choices, and a slash does so for whole
# instructions. The first four letters are arguments. A question mark stands
# for a number, and "any" for any instruction.
SHAPES = f"""
add|addw:t,a,b sltu:u,t,a|b|c bltu:t,b
add|addw:t,a,b bltu|bgeu:t,a|b|c
plus:t,a,? sltu:u,t,a bltu|bgeu:t,a
add|addw:t,a,b slt:u,t,a slti:v,b,0 bne:u,v
sub|subw:t,a,b slt:u,t,a slt:v,0,b bne:u,v
sum:t,a,b slt:u,t,a|b|c blt|bge:t,a|b|c
plus:t,a,? slt:u,t,a blt|bge:t,a
sum:t,a,b flag:u,t,a|b slt:v,0|a|b,0|a|b same:u,v
add:t,a,b add:u,t,c sltu:v,t,a sltu:w,u,t or|add:x,v,w same:x,0
add:t,a,b addw:u,a|b,a|b same:t,u
sub:t,a,b subw:u,a|b,a|b same:u,t
mul:t,a,b mulw:u,a|b,a|b same:t,u
both:t,a,b low:u,a|b,a|b same:t|u,t|u
both:t,a,b addiw:u,t,0 same:u,t
plus:t,a,? plus:u,a|t,?|0 same:t|u,t|u
both:t,a,b both:u,t,c low:v,t,c same:u,v
mul:t,a,b mulh:u,a|b,a|b srai:v,t,63 same:u,v
mul:t,a,b mulh:u,a,b srai:v,t,63 same:v,u
mul:t,a,b mulh:u,a,b srai|sraiw:v,t,62|31 same:u,v
mul:t,a,b high:u,a|b,a|b srai|sraiw:v,t,63|63|62|31 same:u|v,u|v
low:t,a,b high:u,a,b srai:v,t,63 same:u,v
addiw:t,a,0 addiw:u,b,0 mul:v,t,u mulh:w,t|a,u srai:x,v,63 same:w,x
high:t,a,b sltiu:u,t,1
flag:t,a,b flag:u,a|c,b|d logic|flag|sum:v,t,u same:t,u
flag:t,a,b xori:u,t,1 logic|sum:v,u,c same:v,0
flag:t,a,b andi|ori|xori:u,t,-1|0|1|2 logic:v,u,t
flag:t,a,b addi:u,0,-1|0|1|2 both|low:v,t|u,t|u
flag:t,a,b plus:u,t,-2|-1|0|1 branch:u,0
sltiu:t,a,1 sltu:u,0,b logic:v,t,u branch:v,0
flag:t,a,b {MASK} logic:v,u|c,u|c
flag:t,a,b {MASK} logic:v,u|c,u|c logic:w,v,u|t
flag:t,a,b {MASK} sum|flag:v,u|c,u|c branch:u|v,0|c
flag:t,a,b {MASK} sub|subw|mul:v,0|t,u plus:w,u,-1|1 xori:x,u,1|-1
flag:t,a,b {MASK} right:v,u,? branch:v,u|0
flag:t,a,b {MASK} slli:v,u,32 srli:w,v,32 blt|bge:w,0
flag:t,a,b {MASK} slli:v,u,? srli|srai:w,v,? flag:x,w,0|c
flag:t,a,b {MASK} mul|mulw|mulhu|mulh:v,u|c,u|c
flag:t,a,b {MASK} divide:v,c|u,c|u
srai:t,a,63 xor:u,a,t sum:v,u,t
sraiw:t,a,31 xor:u,a,t sum:v,u,t branch:v,0
addi:t,0,-1|0|1|2 flag:u,a|t,a|t branch:a,t
addi:t,0,-1|0|1|2 branch:t,a
addi:t,0,-1|0|1|2|? both:u,a|t,a|t low:v,a|t,a|t
sltiu|slti:t,a,-1|0|1|2 branch:t,0|a
lui:t,-2147483648 addi:u,t,-1|-2048|0|1 flag:v,u|a,u|a branch:u,a
addi:t,0,-1|? slli:u,t,?|33|63 flag:v,u|a,u|a sum|logic:w,u|a,u|a
addi:t,0,-1|? slli:u,t,?|33|63 right:v,u,? blt|bge:u|a,u|a
left:t,a,? right:u,t,?
left:t,a,? right:u,t,? sum|logic|flag:v,u,b branch:v,b
left:t,a,? right:u,t,? left:v,u,? right:w,v,?
slli:t,a,30|31|32|33 srli|srai:u,t,30|31|32|33 branch:u,0|b
slliw:t,a,1|15|16|31 right:u,t,1|15|16|31 branch:u,0|b
left:t,a,? andi:u,b,? or:v,t|u,t|u logic:w,v,c
slli:t,a,33 slli:u,b,1 or:v,t,u srli:w,v,1
sum:t,a,b slli:u,t,?|56|48|32 srli|srai:v,u,?|56|48|32 branch:v,0|b
slli:t,a,32 slli:u,b,32 srli:v,t,32 srli:w,u,32 mul|add|sub:x,v,w srli:y,x,?|32
slli:t,a,32 srli:u,t,32 logic:v,u|b,u|b
slli:t,a,32 srli:u,t,?|32|30 logic|sum:v,u,b
srli:t,a,33|40|56|63 srli:u,b,33|40|56|63 both|low|sub:v,t,u right:w,v,? branch:v,t
srli:t,a,33|40|56 right:u,t,1|2|7|30 branch:u,b
addi:t,0,1|?/lui:t,? turn:u,t,a andi:v,u,?
addi:t,0,1|? turn:u,t,a and:v,u,b branch:v,0
lui:t,? plus:u,t,? turn:v,u,a and:w,v,b|u
turn:t,a,b turn:u,t,c
andi:t,a,? turn:u,b,t right:v,u,?
addi:t,0,1|128|? turn:u,t,a both|sum:v,b,c same:u|v,v|u
divide:t,a,b divide:u,a,b mul|mulw:v,t,b sum:w,a,v same:w,u
plus:t,0,? divide:u,a,t divide:v,t,a
andi:t,a,? both|low:u,t,b both|low:v,u,t
andi:t,a,? andi:u,b,? both|low:v,t,u right:w,v,? branch:v,t|u
andi:t,a,? plus:u,t,? sltiu:v,u,? branch:u,0|t
andi:t,a,? slli:u,t,? or|add:v,u,b logic:w,v,t
xori:t,a,-1 logic:u,t,b logic:v,u,a branch:u|v,0
xori:t,a,? sltiu:u,t,1 branch:t,a
lui:t,? logic:u,a,t logic:v,t,u
lui:t,? plus:u,t,? sum:v,a,u flag:w,v,a branch:v,a
sum:t,a,b sltiu|slti:u,t,? branch:t,u
right:t,a,? branch:t,0|b
right:t,a,31|63 flag:u,t,b sum|logic:v,t,b
add:t,a,0 add:u,0,b sum:v,t,u flag:w,v,a
xor|sub|subw:t,a,b sltiu:u,t,1 branch:t,0
xor|sub|subw:t,a|b,a|b sltu:u,0,t andi:v,a,255 xor|sub|subw:w,v,b sltiu:x,w,1 or:y,x,u
addi:t,0,-1 srli:u,t,1|2|31|32|33 flag:v,u|a,u|a blt|bge:u|a,u|a
flag:t,a,b {MASK} logic:v,u|t,u|t sum:w,v,c
flag:t,a,b mul|mulw|sub|subw:u,0|t,0|t sltu:v,0,u
flag:t,a,b addi:u,0,-1 sub|subw|mul|mulw:v,t|u,t|u
flag:t,a,b xori:u,t,2|3|-2 branch:u,0|t
addi:t,0,1|-1|2 sub|subw:u,a,t branch:u,0|b
divide:t,a,0 divide:u,0,b branch:t,0|a
xori:t,a,-2|-1|0|1 sum:u,t,a branch:t,u
slli|srli|srai:t,a,0 slliw|srliw|sraiw:u,a,0 branch:t,u|a
andi:t,a,8|64|1024|5 slli:u,t,1|2 srli|srai:v,u,3|4|1 mulw|and:w,v,b
right:t,a,63|31 addi:u,0,-1|?/lui:u,? right:v,u,1|33 logic|sum:w,t|v,v|u branch:w,a|b
flag:t,a,b {MASK} andi|ori|xori|plus:v,u,? left|right|plus|andi:w,v,? sum|logic|flag:x,w,c
slli:t,a,30|32 slli:u,b,32|34 mulhu|mulh:v,t,u branch:v,0|c
mulhu:t,a,b branch:t|0,0|t
mulhu:t,a,b flag:u,0|t,t|0 or:v,u,t
left:t,a,8|16|24|32|33|48|56 right:u,t,8|16|24|32|33|48|56 same:u|a,a|u
both:t,a,b left:u,t,8|16|24|32|48|56 right:v,u,8|16|24|32|48|56 same:v|t,t|v
or:t,a,b right:u,t|a,? same:u,0
or:t,a,b or:u,t,c sltiu:v,u|t,1|2|16|1024 branch:v,0
or|and|xor:t,a,b addi:u,0,1|15|16|255|-1 flag:v,t|u,u|t
sum:t,a,b xor:u,a,t xor:v,b|a,t|b logic:w,u,v blt|bge:w,0
xor:t,a,b left:u,t,? right:v,u,? blt|bge:v|t,0
xor:t,a|c,b right:u,t,31|63 branch:u,0|b
slli:t,a,32|33|1 srli:u,t,32|33|1 both:v,u|b,b|u srai|srli:w,v,63 flag:x,v,0|b
addi:t,0,1|-1|3 slli:u,t,62|63 both:v,a|u,u|a srai:w,v,63 flag:x,v,0|a
srli:t,a,1|2|32 srli:u,b,1|2|32 both:v,t,u flag:w,v,0|t blt|bge:v,0
logic:t,a,b left:u,t,? blt|bge:u,0
logic:t,a,b right:u,t,? andi:v,u,1|2|64 branch:v,0
left|right:t,a,? logic:u,t,b andi:v,u,1|128|1024 branch:v,0
left:t,a,? right:u,t,31|63 flag|logic:v,u,b
slli:t,a,16|48|56|63 srli|srai:u,t,16|48|56|63 andi:v,u,1|8|128 branch:v,0
andi:t,a,1|2|128|1024 both|logic:u,t,b branch:t,0
andi:t,a,1|2|128|1024 slli:u,t,? or|xor:v,u,b
xor|sub|subw:t,a,b xor:u,b,c or:v,t,u andi:w,v,1|15|255|1023 sltiu:x,w,1 branch:w,0
xor|sub|subw:t,a,b slli:u,t,32|48|56 srli:v,u,32|48|56 same:v,0
mul|mulw:t,a,a|b andi:u,t,253|251|5|-3 branch:u,0
andi:t,a,255 slli:u,t,?|8|16 or|xor:v,t,u slli|slliw:w,v,8|24 or|xor|add:x,v,w
andi:t,a,255 andi:u,b,255 slliw:v,u,8|16|23|24 or|xor:w,t|v,v|t slli:x,w,8 or|xor:y,x,w
flag:t,a,b sub:u,0,t addi:v,t,-1 and:w,c,u and:x,d,v or|xor|and:y,w|x,x|w
flag:t,a,b {MASK} and:v,c,u xori:w,u,-1 and:x,d,w or|xor|and|add:y,v|x,x|v
flag:t,a,b and:u,t|c,c|t branch:u,0
flag:t,a,b xori:u,t,-1 flag:v,b|c,c|d and:w,u|v,v|u branch:w,0
slli:t,a,32|48|56|? slli:u,b,32|16|8|? mulhu:v,t,u branch:v,0|c
slli:t,a,32|48 lui:u,? slli|srli:v,u,4|12|1 mulhu:w,t|v,v|t srli:x,w,17|16|3
slli:t,a,32|48|? addi:u,0,? mulhu:v,t,u|b branch:v,0
addi:t,0,? lui:u,? logic:v,t,u logic:w,v,a
andi:t,a,255|7 addi:u,0,1 slli:v,u,63 sub:w,t,v flag:x,w,0|t blt|bge:w,0
srli:t,a,1 andi:u,b,255 add:v,t,u addi:w,v,-256|-255|-2048|-1 flag:x,w,0|t blt|bge:w,0
andi:t,a,1024 andi:u,b,1024 slli:v,t,52 slli:w,u,52 add:x,v,w blt|bge:x,0
andi:t,a,1024 andi:u,b,1024 slli:v,t,20 slli:w,u,20 add|addw:x,v,w blt|bge:x,0
andi:t,a,1024 andi:u,b,1024 slli:v,t,6 slli:w,u,6 mulw:x,v,w branch:x,0|v
andi:t,a,128|1024|64 andi:u,b,128|1024|64 add|addw:v,t,u slli|slliw:w,v,8|16 srli|srliw|srai:x,w|v,1|9|12|17|20 branch:x,t|0
andi:t,a,255|15|127 andi:u,b,255|15|127 add|addw|mul:v,t,u andi:w,v,255|15|1 branch:w|v,0
andi:t,a,255|2047 andi:u,b,255 sum|mul:v,t,u xori:w,v,-1 sum|flag:x,w,t|b|0 branch:x|w,0|t
andi:t,a,15|255 slli|slliw:u,b,4|8|32 logic:v,t|u,u|t branch:v,0|t
slli:t,a,31|32|33|62 slli:u,b,31|32|1|2 mulhu:v,t,u branch:v,0|c
addi:t,0,33|40|63|-1|? turn:u,a,t turn:v,u,t|b branch:v|u,0|b
flag:t,a,b flag:u,c,d|a sub:v,0,t and:w,u,v xori|andi|ori:x,w,1 logic:y,x,w|c branch:x,0
flag:t,a,b sub:u,0,t flag:v,c,d|a|b addi:w,v,-1 and:x,c,u and:y,d,w or|xor|and|add:t,x|y,y|x branch:t,0|c
flag:t,a,b {MASK} lui:v,-2147483648 logic:w,u,v plus|right|xori:x,w,?|-1|0|1|31 sum|flag:y,x,c branch:x,0|v
flag:t,a,b slli|plus:u,t,? logic:v,u|c,c|u logic|sum:w,v,u|t branch:w,c
flag:t,a,b {MASK} andi|plus:v,u,? logic:w,v|c,c|v sum|flag:x,w,c branch:x,0|w
flag:t,a,b {MASK} andi:v,u,? flag:w,c,d slli:x,w,? logic:y,v|x,x|v branch:y,0|c
left:t,a,? slli:u,t,?|1|30|31 srli:v,u,?|61|62|63 logic:w,v,b branch:w,0|v
slliw:t,a,28|29|30|31 slli:u,t,30|31|32 srli:v,u,60|61|62|63 logic|sum:w,v,b branch:w,0|v
slli:t,a,40|48|56 srai:u,t,40|48|56 andi:v,u,-64|-128|-256|-2048|-255 logic|sum:w,v,b branch:w,0|v
slli:t,a,40|48|56 srai:u,t,40|48|56 lui:v,-4096|-65536|-131072|-2147483648 and:w,u|v,v|u logic|sum:x,w,b branch:x,0|w
andi:t,a,1|128 andi:u,b,1|128 add|addw:v,t,u andi:w,v,-2|-256 logic|sum:x,w,c branch:w,0
slli:t,a,40|48|56 srai:u,t,40|48|56 both|low:v,u,u|b both|low:w,v,u|t branch:w,0|v
addiw:t,a,0 addiw:u,b,0 mul:v,t,u both|sub:w,v|t,t|v both|low:x,w,u|c branch:x,0|v
any any any any
any any any any any any any
""".strip().splitlines()
ROUNDS = 20


def signed(value, bits=64):
    value %= 1 << bits
    return value-(1 << bits) if value >> bits-1 else value


def quotient(a, b):
    """Rounded toward zero."""
    return abs(a)//abs(b) if (a < 0) == (b < 0) else -(abs(a)//abs(b))


def divided(name, a, b, bits):
    """The four divisions, for operands of any width."""
    a, b = (value % (1 << bits) if name.endswith("u") else signed(value, bits) for value in (a, b))
    if not b:
        return -1 if name.startswith("div") else a
    q = quotient(a, b)
    return q if name.startswith("div") else a-q*b


def execute(word, registers):
    """What the manual says about one instruction, with every register as an unsigned number."""
    op, k = word.op, word.imm % FULL
    a, b = (registers[reg] if reg else 0 for reg in (word.rs1, word.rs2))
    if op in (*flow.IMMEDIATE.values(), "addiw", "slli", "srli", "srai", "slliw", "srliw", "sraiw"):
        # Every one of them does the same as another instruction with two registers.
        op, b = {"sltiu": "sltu"}.get(op, op.replace("i", "")), k
    name, half = op.removesuffix("w"), op.endswith("w")
    bits = 32 if half else 64
    a, b = a % (1 << bits), b % (1 << bits)
    count = b % bits
    value = (k if op == "lui" else
             a+b if name == "add" else a-b if name == "sub" else a*b if name == "mul" else
             a & b if name == "and" else a | b if name == "or" else a ^ b if name == "xor" else
             a << count if name == "sll" else a >> count if name == "srl" else signed(a, bits) >> count if name == "sra" else
             int(signed(a) < signed(b)) if name == "slt" else int(a < b) if name == "sltu" else
             signed(a)*signed(b) >> 64 if name == "mulh" else signed(a)*b >> 64 if name == "mulhsu" else
             a*b >> 64 if name == "mulhu" else divided(name, a, b, bits))
    return {**registers, word.rd: signed(value, bits) % FULL} if word.rd else registers


def follows(word, registers):
    """Whether a branch is taken."""
    a, b = (registers[reg] if reg else 0 for reg in (word.rs1, word.rs2))
    if not word.op.endswith("u"):
        a, b = signed(a), signed(b)
    return {"beq": a == b, "bne": a != b, "blt": a < b, "bge": a >= b}[word.op.removesuffix("u")]


def encode(word):
    """The 32-bit form of an instruction."""
    def numbers(table):
        return next((fields for fields, op in table.items() if op == word.op), None)

    fields, k = word.rd << 7 | word.rs1 << 15, word.imm
    if word.op in ("trap", "ecall"):
        value = {"trap": 0x00100073, "ecall": 0x73}[word.op]
    elif word.op == "lui":
        value = k % (1 << 32) | word.rd << 7 | 0x37
    elif word.op == "jal":
        value = (k >> 20 & 1) << 31 | (k >> 1 & 1023) << 21 | (k >> 11 & 1) << 20 | (k >> 12 & 255) << 12 | word.rd << 7 | 0x6f
    elif word.op == "jalr":
        value = (k & 0xfff) << 20 | fields | 0x67
    elif (kind := numbers(flow.LOADS)) is not None:
        value = (k & 0xfff) << 20 | fields | kind << 12 | 0x03
    elif (kind := numbers(flow.STORES)) is not None:
        value = (k >> 5 & 127) << 25 | word.rs2 << 20 | word.rs1 << 15 | kind << 12 | (k & 31) << 7 | 0x23
    elif (kind := numbers(flow.BRANCHES)) is not None:
        value = ((k >> 12 & 1) << 31 | (k >> 5 & 63) << 25 | word.rs2 << 20 | word.rs1 << 15 | kind << 12
                 | (k >> 1 & 15) << 8 | (k >> 11 & 1) << 7 | 0x63)
    elif (kind := numbers(flow.REGISTER) or numbers(flow.REGISTER_WORD)) is not None:
        value = kind[1] << 25 | word.rs2 << 20 | fields | kind[0] << 12 | (0x3b if word.op.endswith("w") else 0x33)
    else:
        low = 0x1b if word.op.endswith("w") else 0x13
        name = word.op.removesuffix("w")
        kind = {"slli": 1, "srli": 5, "srai": 5}.get(name)
        if kind is None:
            kind = next(kind for kind, op in flow.IMMEDIATE.items() if op == name)
        value = (k & 0xfff | (0x400 if name == "srai" else 0)) << 20 | fields | kind << 12 | low
    return value.to_bytes(4, "little")


def spell(word):
    """The same instruction in assembler text."""
    rd, rs1, rs2 = (NAMES[reg] for reg in (word.rd, word.rs1, word.rs2))
    op, k = word.op, word.imm
    if op in ("trap", "ecall"):
        return {"trap": "ebreak"}.get(op, op)
    if op in flow.BRANCHES.values():
        return f"{op} {rs1}, {rs2}, .{k:+}"
    if op == "jal":
        return f"{op} {rd}, .{k:+}"
    if op == "lui":
        return f"{op} {rd}, {k >> 12 & 0xfffff}"
    if op in (*flow.LOADS.values(), *flow.STORES.values(), "jalr"):
        return f"{op} {rs2 if op in flow.STORES.values() else rd}, {k}({rs1})"
    return f"{op} {rd}, {rs1}, {rs2 if op in (*flow.REGISTER.values(), *flow.REGISTER_WORD.values()) else k}"


def assemble(source, *, small=False):
    """The bytes of a few lines of assembler text. Branches name a line, and small prefers 16-bit forms."""
    lines = [re.fullmatch(r"\s*(?:(\w+):)?\s*(\w*)(.*)", line).groups() for line in source.strip().splitlines()]
    places = {}

    def read(op, operands, at):
        shorter = {"li": ("addi", 1, "zero"), "mv": ("add", 1, "zero"), "ret": ("jalr", 0, "zero"), "j": ("jal", 0, "zero")}
        if op in shorter:
            op, position, name = shorter[op]
            operands.insert(position, name)
            operands.extend([] if op != "jalr" else ["ra"])
        regs = [NAMES.index(name) for name in operands if name in NAMES]
        numbers = [name for name in operands if name not in NAMES]
        k = 0 if not numbers else places.get(numbers[0], at)-at if numbers[0].isidentifier() else int(numbers[0], 0)
        if op in flow.STORES.values():
            return Instruction(op, 0, regs[1], regs[0], k)
        if op in flow.BRANCHES.values():
            return Instruction(op, 0, *regs, k)
        return Instruction({"ebreak": "trap"}.get(op, op), *regs, *[0]*(3-len(regs)), signed(k << 12, 32) if op == "lui" else k)

    # The length of a jump can depend on how far away its line is.
    for _ in range(9):
        before, code = places.copy(), b""
        for label, op, operands in lines:
            if label:
                places[label] = len(code)
            if op:
                word = read(op, re.findall(r"-?\w+", operands), len(code))
                code += small and short(word) or encode(word)
        if places == before:
            return code
    raise ValueError("these jumps never settle")


class Program:
    """Fill in one shape. The same seed always gives the same program."""

    def __init__(self, shape, seed):
        self.pick = choices(f"{shape} {seed}")
        self.types = [self.pick(("u64", "i64", "u64", "i64", "u32", "i32", "u16", "i8")) for _ in "abcd"]
        self.numbers = [0, 1, 2, 3, 1 << 31, 1 << 32, 1 << 62, 1 << 63]
        self.known = [LETTERS[letter] for letter in "abcd"]
        self.words, self.branch = [], None
        for step in shape.split():
            self.add(self.pick(step.split("/")))
        if self.branch is None:
            last = self.words[-1].rd or self.known[0]
            self.branch = Instruction(self.pick(list(flow.BRANCHES.values())), 0, last, self.pick([0, *self.known]), 8)

    def number(self, most):
        """Close to a power of two, up to the largest one that fits."""
        n = (1 << self.pick(range(most)))-self.pick((0, 0, 1))
        return self.pick((n, n, -n, 0, 1, -1, 255, -128 if most > 7 else 1))

    def add(self, step):
        name, _, operands = step.partition(":")
        random = name == "any"
        if random:
            name = self.pick(("logic", "sum", "both", "low", "flag", "left", "right", "plus", "turn", "high", "divide", "lui",
                              "andi|ori|xori|slti|sltiu"))
        op = self.pick(GROUPS.get(name, name).split("|"))
        op = self.pick(GROUPS.get(op, op).split("|"))
        fields = [self.pick(field.split("|")) for field in operands.split(",")]
        if random:
            fields = [self.pick("abtuvw"), "", ""]

        def source(field):
            if random or self.pick(range(12)) == 0:
                return self.pick([*self.known, *self.known[-2:], 0])
            return LETTERS[field]

        def constant(field, choose):
            n = choose() if field in ("?", "") else int(field)
            self.numbers += [n, 1 << (n % 64)]
            return n

        if op in flow.BRANCHES.values():
            self.branch = Instruction(op, 0, source(fields[0]), source(fields[1]), 8)
            return
        rd = LETTERS[fields[0]]
        if op == "lui":
            # A constant with its lowest 12 bits clear.
            k = constant(fields[1], lambda: signed(self.number(20) << 12, 32))
            word = Instruction(op, rd, imm=k)
        elif op.removesuffix("w") in ("slli", "srli", "srai"):
            most = 32 if op.endswith("w") else 64
            k = constant(fields[2], lambda: self.pick((1, 7, 8, 16, 24, 31, 32, 33, 48, 56, 63, self.pick(range(64)))))
            word = Instruction(op, rd, source(fields[1]), imm=k % most)
        elif op in (*flow.IMMEDIATE.values(), "addiw"):
            word = Instruction(op, rd, source(fields[1]), imm=constant(fields[2], lambda: self.number(11)))
        else:
            word = Instruction(op, rd, source(fields[1]), source(fields[2]))
        self.words.append(word)
        self.known.append(rd)

    def rows(self, count):
        """Arguments near the numbers in the code. Two of them are often equal or opposite."""
        rows = []
        for _ in range(count):
            row = []
            for _ in self.types:
                n = self.pick(self.numbers)+self.pick((0, 0, 1, -1))
                kind = self.pick(range(12))
                if kind < 2:
                    n = self.pick(range(1 << 32)) << 32 | self.pick(range(1 << 32))
                elif kind < 4:
                    n = signed(n, 32)+(self.pick((0, 0, 1, -1)) << 32)
                elif kind < 7 and row:
                    n = self.pick((1, 1, -1, 0))*row[-1]+self.pick((0, 0, 1, -1, 1 << 32))
                row.append(self.pick((n, n, -n)) % FULL)
            rows.append(row)
        return rows

    def enter(self, row, widths):
        """The registers of a caller that extends each 32-bit argument."""
        return {10+i: signed(n, bits) % FULL for i, (n, bits) in enumerate(zip(row, widths))}

    def code(self):
        """The bytes of this program, with a register that shows whether the branch was taken."""
        body = b"".join(self.pick((short(word), encode(word))) or encode(word) for word in self.words)
        return body+b"".join(map(encode, (
            Instruction("addi", OUTCOME, imm=1), self.branch, Instruction("addi", OUTCOME), Instruction("jalr", 0, flow.RA))))


FORMS = {}


def short(word):
    """The 16-bit form of an instruction, or nothing."""
    if not FORMS:
        FORMS.update({made.key: number for number in range(1 << 16) if number & 3 != 3 and (made := flow.short(number))})
    return FORMS[word.key].to_bytes(2, "little") if word.key in FORMS else b""


def differences(program, count, ops=replay_terms, module=riscv64_proof):
    """Every way in which the reader disagrees with the manual about one program."""
    proof = Recorder(ops, program.types)
    if program.pick((True, False)):
        proof.regions = [None]  # Functions with slices take another route for some operations.
    machine = module.Machine(proof, b"")
    rows = program.rows(count)
    before = [program.enter(row, proof.params) for row in rows]
    columns = {}
    for i, (_, ty, _) in enumerate(proof.spec.exports["f"].params):
        words, bits = [row[i] % (1 << proof.params[i]) for row in rows], proof.spec.width(ty)
        columns[f"machine_arg_{i}"] = [word % (1 << bits) for word in words]
        columns[f"machine_high_{i}"] = [word >> bits for word in words]

    def values(term):
        if ops is replay_terms:
            return evaluate(replay_terms.encode_value(term), columns, count)
        found = []
        for i in range(count):
            words = [(z3.Int(name), z3.IntVal(column[i])) for name, column in columns.items()]
            answer = z3.simplify(z3.substitute(term, *words))
            found.append(answer.as_long() if z3.is_int_value(answer) else z3.is_true(answer))
        return found

    # A rule may ask for a fact about the inputs first. These are all the inputs here.
    proof.implied = lambda guard, claim: all(values(claim))
    for number, word in enumerate(program.words):
        machine.step(word)
        before = [execute(word, registers) for registers in before]
        if not word.rd:
            continue
        held, wanted = machine.regs[word.rd], [registers[word.rd] for registers in before]
        at, bits = program.pick((0, 1, 7, 15, 16, 30, 31, 32, 47, 62, 63)), program.pick((1, 8, 16, 31, 32, 33, 63, 64))
        again = machine.entering(machine.part(held, held.bits), held.bits)
        for name, term, expected in (
                ("all 64 bits", machine.part(held, 64), wanted),
                ("the lower half", machine.part(held, 32), [n % (1 << 32) for n in wanted]),
                ("the lowest byte", machine.part(held, 8), [n % 256 for n in wanted]),
                ("the signed value", machine.signed(held), list(map(signed, wanted))),
                ("the signed lower half", machine.signed(held, 32), [signed(n, 32) for n in wanted]),
                ("the state of a loop", machine.part(again, 64), wanted),
                (f"bit {at}", machine.bit(held, at), [n >> at & 1 for n in wanted]),
                (f"the lowest {bits} bits", machine.nonzero(held, bits), [n % (1 << bits) != 0 for n in wanted])):
            if values(term) != expected:
                yield number, word, name
        if not all(0 <= n < held.limit for n in values(held.value)) or held.extended and held.limit != 1 << 32:
            yield number, word, "a limit"
        if any(n % (1 << bits) & ~machine.possible(held, bits) for n in wanted):
            yield number, word, "a bit that can be set"
    taken = [follows(program.branch, registers) for registers in before]
    if [bool(test) for test in values(machine.branch(program.branch))] != taken:
        yield len(program.words), program.branch, "a branch"


def assembled(lines, work):
    """The bytes that LLVM's assembler makes of this text."""
    (work/"code.s").write_text("\n".join([".text", ".option norelax", *lines, ""]))
    subprocess.run([ZIG, "cc", "-target", "riscv64-linux-musl", "-c", work/"code.s", "-o", work/"code.o"], check=True,
                   timeout=120, env={**os.environ, "ZIG_LOCAL_CACHE_DIR": str(work/"cache")})
    raw = (work/"code.o").read_bytes()
    header = native_proof.HEADER.unpack_from(raw)
    sections = elf_library.SECTION.iter_unpack(raw[header[6]:header[6]+header[12]*elf_library.SECTION.size])
    text, = (raw[row[4]:row[4]+row[5]] for row in sections if row[1:3] == (1, 6) and row[5])
    return text


def words(code):
    """Every instruction from the first byte to the last one."""
    pos = 0
    while pos < len(code):
        word = flow.decode(code, pos)
        if word is None:
            raise ValueError(f"unknown instruction {code[pos:pos+4].hex()} at byte {pos}")
        yield code[pos:pos+word.size], word
        pos += word.size


class EncodingTests(unittest.TestCase):
    def test_every_accepted_number_has_one_reading(self):
        # Each opcode, with every function field and a few registers and
        # immediate values. The reader may not skip over a bit it doesn't know.
        accepted = set()
        for opcode, middle, high, regs in product(range(3, 128, 4), range(8), range(128), ((0, 0, 0), (1, 2, 3), (31, 17, 9))):
            number = opcode | regs[0] << 7 | middle << 12 | regs[1] << 15 | regs[2] << 20 | high << 25
            if (word := flow.wide(number)) and word.op != "trap":
                self.assertEqual(encode(word), number.to_bytes(4, "little"), word)
                accepted.add(word.op)
        self.assertEqual(accepted, {*flow.LOADS.values(), *flow.STORES.values(), *flow.BRANCHES.values(), *flow.IMMEDIATE.values(),
                                    *flow.REGISTER.values(), *flow.REGISTER_WORD.values(), "lui", "jal", "jalr", "addiw",
                                    "slli", "srli", "srai", "slliw", "srliw", "sraiw", "ecall"})
        self.assertEqual([flow.wide(n).op for n in (0x00100073, 0xc0001073)], ["trap", "trap"])
        # AUIPC, FENCE, MRET, a counter, shifts with an unknown bit or by 32 in a 32-bit word, and unused functions.
        for number in (0x17, 0x0f, 0x30200073, 0xc0002073, 0x04051513, 0x44055513, 0x0205151b, 0x4205551b, 0x0200d01b,
                       0x00001067, 0x00002063, 0x00007003, 0x00004023):
            self.assertIsNone(flow.wide(number), hex(number))

    @unittest.skipUnless(ZIG, "Zig required")
    def test_every_form_matches_an_assembler(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        short_forms = {number: word for number in range(1 << 16) if number & 3 != 3 and (word := flow.short(number))}
        ends = [0, -1, -2048, 2047, *(1 << i for i in range(11))]
        wide = [Instruction(op, rd, rs1, imm=k) for op in (*flow.IMMEDIATE.values(), *flow.LOADS.values(), "addiw", "jalr")
                for k in ends for rd, rs1 in ((10, 11), (31, 1), (0, 30))]
        wide += [Instruction(op, 0, rs1, rs2, k) for op in flow.STORES.values() for k in ends for rs1, rs2 in ((10, 11), (31, 1), (0, 30))]
        wide += [Instruction(op, 0, rs1, rs2, 2*k) for op in flow.BRANCHES.values() for k in ends[1:] for rs1, rs2 in ((10, 11), (31, 1), (0, 30))]
        wide += [Instruction("jal", rd, imm=k) for rd in (0, 1, 30) for k in (-2, -(1 << 20), *(1 << i for i in range(1, 20)))]
        wide += [Instruction("lui", rd, imm=signed(k << 12, 32)) for rd in (10, 31) for k in (0, 0xfffff, *(1 << i for i in range(20)))]
        wide += [Instruction(op, rd, rs1, rs2) for op in (*flow.REGISTER.values(), *flow.REGISTER_WORD.values())
                 for rd, rs1, rs2 in ((10, 11, 12), (1, 2, 4), (8, 16, 31), (0, 0, 0))]
        wide += [Instruction(op+half, 10, 11, imm=k) for op in ("slli", "srli", "srai") for half, bits in (("", 64), ("w", 32)) for k in range(bits)]
        wide += [Instruction("ecall")]

        # Without 16-bit forms, the assembler has to write the same bytes.
        found = list(words(assembled([".option norvc", *map(spell, [*wide, *short_forms.values()])], work)))
        self.assertEqual([word.key for _, word in found], [word.key for word in [*wide, *short_forms.values()]])
        for data, word in found:
            self.assertEqual(data, encode(word))
        # With them, it picks one for each instruction that has any. Jumps have to ask for theirs.
        names = {"jal": "c.j .{:+}", "beq": "c.beqz {1}, .{0:+}", "bne": "c.bnez {1}, .{0:+}"}
        lines = [names[word.op].format(word.imm, NAMES[word.rs1]) if word.op in names else spell(word) for word in short_forms.values()]
        found = list(words(assembled([".option rvc", *lines], work)))
        self.assertEqual([word for _, word in found], list(short_forms.values()))
        # Only a trap and three moves of the stack pointer have a second form.
        second = {number for number, (data, _) in zip(short_forms, found) if number.to_bytes(2, "little") != data}
        self.assertEqual(second, {0, 0x6141, 0x713d, 0x717d})


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(linked_integer, "operand", unsearched))

    def test_each_shape_on_both_routes(self):
        for shape, seed in product(SHAPES, range(ROUNDS)):
            for ops, count in ((replay_terms, 40), (z3, 3))[:1+(seed % 12 == 0)]:
                program = Program(shape, seed)
                with self.subTest(shape=shape, seed=seed, ops=ops.__name__):
                    self.assertEqual(list(differences(program, count, ops)), [])

    def test_every_instruction_has_a_shape(self):
        used = {word.op for shape, seed in product(SHAPES, range(ROUNDS)) for word in Program(shape, seed).words}
        self.assertEqual(used, {*flow.IMMEDIATE.values(), *flow.REGISTER.values(), *flow.REGISTER_WORD.values(),
                                "lui", "addiw", "slli", "srli", "srai", "slliw", "srliw", "sraiw"})


class ProcessorTests(unittest.TestCase):
    """A RISC-V machine runs the programs itself. Other Linux machines can do it with QEMU."""

    def command(self, work):
        lines = "".join(f'"{{0}} x{reg}, {8*i}(s0)\\n"' for i, reg in enumerate(REGISTERS))
        (work/"run.c").write_text(HARNESS.replace("LOAD", lines.format("ld")).replace("STORE", lines.format("sd"))
                                  .replace("COUNT", str(len(REGISTERS))))
        native = native_proof.linux_riscv64()
        compiler = ["cc"] if native else [ZIG, "cc", "-target", "riscv64-linux-musl", "-static"]
        subprocess.run([*compiler, "-O1", work/"run.c", "-o", work/"run"], check=True, timeout=120,
                       env={**os.environ, "ZIG_LOCAL_CACHE_DIR": str(work/"cache")})
        return [work/"run"] if native else ["qemu-riscv64", work/"run"]

    @unittest.skipUnless(native_proof.linux_riscv64() or shutil.which("qemu-riscv64") and ZIG,
                         "needs a RISC-V machine, or QEMU and Zig")
    def test_the_interpreter_agrees_with_a_processor(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        command, jobs, data = self.command(work), [], bytearray()
        for shape, seed in product(SHAPES, range(ROUNDS)):
            program = Program(shape, seed)
            widths = [64 if ty in ("u64", "i64") else 32 for ty in program.types]
            rows = [{reg: program.pick((0, 1, FULL-1)) for reg in REGISTERS} | program.enter(row, widths)
                    for row in program.rows(12)]
            code = program.code()
            # The reader has to find the same instructions in these bytes.
            text = flow.Text({"f": code})
            self.assertEqual([word.key for word in text.words.values()][:len(program.words)], [word.key for word in program.words])
            data += struct.pack("<II", len(code), len(rows))+code
            data += b"".join(struct.pack(f"<{len(REGISTERS)}Q", *row.values()) for row in rows)
            jobs.append((shape, seed, program, rows))
        output = subprocess.run(command, input=data, capture_output=True, timeout=120, check=True).stdout
        answers = struct.iter_unpack(f"<{len(REGISTERS)}Q", output)
        for shape, seed, program, rows in jobs:
            for registers, answer in zip(rows, answers):
                expected = registers
                for word in program.words:
                    expected = execute(word, expected)
                expected = {**expected, OUTCOME: int(follows(program.branch, expected))}
                self.assertEqual(expected, dict(zip(REGISTERS, answer)), (shape, seed, registers))
        self.assertIsNone(next(answers, None))


if __name__ == "__main__":
    unittest.main()
