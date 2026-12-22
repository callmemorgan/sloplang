"""Check the instructions in a finished command and its scalar exports.

The operand stack carries unsigned mathematical integers. Each opcode
narrows its own result and requests a new proof for every possible trap.
The decoder and this checker consume only the linked bytes and source
contracts. They never execute provided code or consult a compiler listing.
"""

import operator

import z3

from . import codeproof
from .wasm_binary import Invalid, Reader, read


CMP = (operator.eq, operator.ne, operator.lt, operator.lt, operator.gt,
       operator.gt, operator.le, operator.le, operator.ge, operator.ge)
MAX_LOCALS = 256
MAX_STEPS = 2048


def signed(n, bits):
    half = 1 << (bits-1)
    return z3.If(n < half, n, n - (1 << bits))


def constant(term):
    n = z3.simplify(term)
    return n.as_long() if z3.is_int_value(n) else None


def binary(proof, op, bits, x, y):
    width = 1 << bits
    if op == 0:
        return x+y
    if op == 1:
        return x-y
    if op == 2:
        return x*y
    if op in (3, 4, 5, 6):
        # Signed quotient truncates toward zero. Only div_s traps at
        # MIN / -1. The signed remainder of MIN and -1 is zero.
        proof.require(y != 0, "can divide by zero")
        if op in (4, 6):
            return x / y if op == 4 else x % y
        if op == 3:
            proof.require(z3.Not(z3.And(x == width//2, y == width-1)), "can overflow in signed division")
        a, b = signed(x, bits), signed(y, bits)
        q = z3.Abs(a) / z3.Abs(b)
        q = z3.If((a < 0) == (b < 0), q, -q)
        return q if op == 3 else a-q*b
    if op == 7:
        mask = constant(y)
        if mask is not None and (mask & (mask+1)) == 0:
            return x % (mask+1)
    if 10 <= op <= 12 and (count := constant(y)) is not None:
        factor = 1 << (count % bits)
        if op == 10:
            return x*factor
        return (signed(x, bits) if op == 11 else x) / factor
    # Mixed bit operations require full bit-vector semantics. If the
    # solver cannot discharge a conversion the build stays unproved.
    a, b = z3.Int2BV(x, bits), z3.Int2BV(y, bits)
    if 7 <= op <= 9:
        return z3.BV2Int((operator.and_, operator.or_, operator.xor)[op-7](a, b))
    shift = b & (bits-1)
    if 10 <= op <= 14:
        shift_op = (operator.lshift, operator.rshift, z3.LShR, z3.RotateLeft, z3.RotateRight)[op-10]
        return z3.BV2Int(shift_op(a, shift))
    raise Invalid("unknown integer operation")


def body(proof, data, exits):
    code = Reader(data)
    slots = list(zip(proof.params, proof.raw))
    for _ in range(code.count(MAX_LOCALS)):
        count = code.count(MAX_LOCALS - len(slots))
        slots.extend([(code.width(), z3.IntVal(0))] * count)
    stack = []

    def pop(expect=None):
        if not stack:
            raise Invalid("operand stack underflow")
        width, value = stack.pop()
        if expect is not None and width != expect:
            raise Invalid("wrong operand width")
        return value

    def push(width, value):
        stack.append((width, value % (1 << width)))

    def flag(test):
        stack.append((32, z3.If(test, 1, 0)))

    command = proof.name == "_start"
    for steps in range(1, MAX_STEPS+1):
        op = code.byte()
        if op == 0x0b:  # end
            result = z3.IntVal(0) if command else pop(proof.results[0])
            break
        if op == 0x10:  # call the non-returning proc_exit import
            if not (command and exits and code.integer() == 0 and code.take(2) == b"\x00\x0b"):
                raise Invalid("the only supported call is a terminal WASI exit")
            result = pop(32)
            break
        if op == 0x01:
            continue
        if op == 0x1a:  # drop
            pop()
        elif op == 0x1b:  # select
            test = pop(32)
            if not stack:
                raise Invalid("missing select operands")
            bits = stack[-1][0]
            no, yes = pop(bits), pop(bits)
            stack.append((bits, z3.If(test != 0, yes, no)))
        elif 0x20 <= op <= 0x22:  # local.get, set, tee
            index = code.integer()
            if index >= len(slots):
                raise Invalid("invalid local index")
            if op != 0x20:
                bits = slots[index][0]
                slots[index] = (bits, pop(bits))
            if op != 0x21:
                stack.append(slots[index])
        elif op in (0x41, 0x42):
            bits = 32 if op == 0x41 else 64
            stack.append((bits, z3.IntVal(code.integer(bits, signed=True) % (1 << bits))))
        elif op in (0x45, 0x50):
            flag(pop(32 if op == 0x45 else 64) == 0)
        elif 0x46 <= op <= 0x5a:
            bits, rel = (32, op-0x46) if op < 0x50 else (64, op-0x51)
            y, x = pop(bits), pop(bits)
            if rel in (2, 4, 6, 8):
                x, y = signed(x, bits), signed(y, bits)
            flag(CMP[rel](x, y))
        elif 0x6a <= op <= 0x78 or 0x7c <= op <= 0x8a:
            bits, index = (32, op-0x6a) if op < 0x7c else (64, op-0x7c)
            y, x = pop(bits), pop(bits)
            push(bits, binary(proof, index, bits, x, y))
        elif op == 0xa7:
            push(32, pop(64))
        elif op in (0xac, 0xad):
            value = pop(32)
            push(64, signed(value, 32) if op == 0xac else value)
        elif 0xc0 <= op <= 0xc4:
            bits, narrow = ((32, 8), (32, 16), (64, 8), (64, 16), (64, 32))[op-0xc0]
            push(bits, signed(pop(bits) % (1 << narrow), narrow))
        else:
            raise Invalid(f"unsupported opcode 0x{op:02x} at body byte {code.pos-1}")
    else:
        raise Invalid("function exceeds the instruction budget")
    code.finish()
    if stack:
        raise Invalid("extra operands at function end")
    proof.finish(result)
    return {**proof.report(), "instructions": steps}


def validate(data, spec):
    signatures = {name: spec.signature(name) for name in ("_start", *spec.exports)}
    try:
        module = read(data, signatures)
        checked = []
        for name, code in module.bodies.items():
            proof = codeproof.Obligation(spec, name)
            checked.append(body(proof, code, module.exits))
    except Invalid as exc:
        codeproof.fail("code_format", f"cannot validate this WebAssembly module. {exc}")
    except z3.Z3Exception as exc:
        codeproof.fail("code_unknown", f"could not decide a WebAssembly obligation. {exc}")
    return {"format": "wasm32-wasi", "exit_status": spec.status, "memory_pages": module.pages,
            "solver": {"z3": z3.get_version_string(), **codeproof.OPTIONS},
            "imports": ["wasi_snapshot_preview1.proc_exit"] if module.exits else [],
            "functions": checked, "obligations": sum(item["obligations"] for item in checked)}
