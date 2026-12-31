"""Check the instructions in a linked WebAssembly command or scalar library.

The operand stack carries unsigned mathematical integers. Each opcode
narrows its own result and requests a new proof for every possible trap.
The decoder and this checker consume only the linked bytes and source
contracts. They never execute provided code or consult a compiler listing.
"""

import copy
from dataclasses import dataclass, field, replace
import operator

from . import bit_logic, codeproof, linked_memory, machine_words, replay_terms, wasm_loops
from .address_ranges import operands
from .contracts import Rejected, solver_problem, truncating_division
from .focus_proof import Failure
from .machine_words import constant
from .wasm_binary import Invalid, Reader, read


CMP = (operator.eq, operator.ne, operator.lt, operator.lt, operator.gt,
       operator.gt, operator.le, operator.le, operator.ge, operator.ge)
# Operations that work entry by entry on a table of constants.
CONSTANTS = {0: operator.add, 1: operator.sub, 7: operator.and_, 8: operator.or_, 9: operator.xor}
# Result width, bytes read and sign extension for each integer load.
LOADS = {0x28: (32, 4, False), 0x29: (64, 8, False),
         0x2c: (32, 1, True), 0x2d: (32, 1, False), 0x2e: (32, 2, True), 0x2f: (32, 2, False),
         0x30: (64, 1, True), 0x31: (64, 1, False), 0x32: (64, 2, True), 0x33: (64, 2, False),
         0x34: (64, 4, True), 0x35: (64, 4, False)}
# Operand width and bytes written for each integer store.
STORES = {0x36: (32, 4), 0x37: (64, 8), 0x3a: (32, 1), 0x3b: (32, 2), 0x3c: (64, 1), 0x3d: (64, 2), 0x3e: (64, 4)}
MEMORY = -1  # where a state keeps the memory, after all of its locals
# Instructions that take nothing from the bytes after them.
BARE = {0x00, 0x01, 0x05, 0x0f, 0x1a, 0x1b, 0x45, *range(0x46, 0x5b), *range(0x6a, 0x79), *range(0x7c, 0x8b),
        0xa7, 0xac, 0xad, *range(0xc0, 0xc5)}
MAX_LOCALS = 256
MAX_STEPS = 2048
MAX_DEPTH = 64
MAX_EDGES = 128
MAX_PATHS = 16
MAX_ROUNDS = 4  # iterations to try when looking for a real failing input


def shared(ops, prior, value):
    """The value of a local where two paths meet with equal terms.

    trace() notes facts about a term, such as what each amount of a shift
    gives. They can rest on tests that only one path made, and they belong to
    that one object. So continue with a new one, unless both paths got theirs
    from before they split.
    """
    return value if prior is value else copy.copy(value) if ops is replay_terms else copy.deepcopy(value)


@dataclass
class Block:
    incoming: list = field(default_factory=list)
    otherwise: tuple | None = None

    def merge(self, live, slots, proof):
        ops = proof.ops
        # Branches can jump across several blocks. Rejoin only the states
        # that target this end, plus the implicit false side of an if.
        if self.otherwise is not None:
            self.incoming.append(self.otherwise)
        for guard, saved in self.incoming:
            if ops.is_false(guard):
                continue
            if ops.is_false(live):
                # An unconditional transfer leaves no fallthrough state.
                slots[:] = saved
                live = guard
                continue
            # Whatever follows assumes the tests that both paths have passed,
            # so the others are enough to tell the two apart.
            chosen = proof.apart_from(guard, live)
            live = proof.either(live, guard)
            for i, (bits, prior) in enumerate(saved):
                value = slots[i][1]
                slots[i] = (bits, shared(ops, prior, value) if prior.eq(value) else
                            linked_memory.merge(ops, chosen, prior, value))
        return live


def signed(ops, n, bits):
    half = 1 << (bits-1)
    return ops.If(n < half, n, n - (1 << bits))


def square_word(ops, value):
    """A square is 0 or 1 modulo four, so clearing its second bit is redundant."""
    if hasattr(ops, "Int2BV"):
        if not ops.is_mod(value) or not ops.is_int_value(value.arg(1)):
            return False
        if value.arg(1).as_long() < 4 or value.arg(1).as_long() % 4:
            return False
        term = value.arg(0)
        return ops.is_mul(term) and term.num_args() == 2 and term.arg(0).eq(term.arg(1))
    if value.op != "mod" or not ops.is_int_value(value.args[1]):
        return False
    if value.args[1].as_long() < 4 or value.args[1].as_long() % 4:
        return False
    term = value.args[0]
    return term.op == "*" and term.args[0].eq(term.args[1])


def binary(proof, op, bits, x, y, live):
    ops = proof.ops
    width = 1 << bits
    if op == 0:
        if (n := constant(ops, y)) is not None and n >= width//2:
            # Compilers subtract a small number by adding a large one. The
            # caller drops whole words, and x-1 itself is usually in range.
            return x-(width-n)
        return x+y
    if op == 1:
        return x-y
    if op == 2:
        return x*y
    if op in (3, 4, 5, 6):
        # Signed quotient truncates toward zero. Only div_s traps at
        # MIN / -1. The signed remainder of MIN and -1 is zero.
        proof.require(ops.Implies(live, y != 0), "can divide by zero")
        if op in (4, 6):
            if op == 4 and getattr(proof, "product_guards", False):
                y = proof.operand(y, path=live, magnitudes=True)
            return x / y if op == 4 else x % y
        if op == 3:
            proof.require(ops.Implies(live, ops.Not(ops.And(x == width//2, y == width-1))),
                          "can overflow in signed division")
        a, b = proof.operand(signed(ops, x, bits)), proof.operand(signed(ops, y, bits))
        q, r = truncating_division(ops, a, b)
        return q if op == 3 else r
    if 7 <= op <= 9:
        name = ("and", "or", "xor")[op-7]
        for join in (machine_words.combine_flags, machine_words.with_flag):
            if (result := join(ops, name, x, y)) is not None:
                return result
    if op == 7:
        mask = constant(ops, y)
        if mask is None and (other := constant(ops, x)) is not None:
            mask, x = other, y
        if mask is not None:
            mask &= width-1
            if mask & 7 == 5 and square_word(ops, x):
                mask |= 2
            if (mask & (mask+1)) == 0:
                return x % (mask+1)
            # For a single run of ones, discard bits both above and
            # below the run. The optimizer can fold this into a shift.
            unit = mask & -mask
            if mask & (mask+unit) == 0:
                return (x % (mask+unit)) / unit * unit
            return bit_logic.Words(ops).masked(x, mask, bits, False)
    if op == 8 and (whole := machine_words.joined(ops, x, y, getattr(proof, "parts", ()))) is not None:
        return whole
    if op in (7, 8) and (flag := proof.flags(op == 7, x, y, live)) is not None:
        return flag
    if op in (7, 8) and not hasattr(ops, "Int2BV"):
        return bit_logic.Words(ops).expand("&" if op == 7 else "|", x, y, 0, width-1)
    if op == 9:
        if x.eq(y):
            return ops.IntVal(0)
        mask = constant(ops, y)
        if mask is None and (other := constant(ops, x)) is not None:
            mask, x, y = other, y, x
        if mask == width-1:
            return width-1-x
        if mask is not None and mask & (mask+1) == 0:
            # Complement just the low run of bits.
            return x + mask - 2*(x % (mask+1))
        if not hasattr(ops, "Int2BV"):
            return bit_logic.Words(ops).expand("^", x, y, 0, width-1)
    if 10 <= op <= 14:
        count = constant(ops, y)
        if count is not None:
            return shifted(ops, op, x, count % bits, bits)
        # Only the low bits of an amount count, so try everything they can hold.
        amount, result = proof.amount(y, bits, live), ops.IntVal(0)
        for k in reversed(range(bits)):
            result = ops.If(amount == k, shifted(ops, op, x, k, bits), result)
        return result
    if not 7 <= op <= 9:
        raise Invalid("unknown integer operation")
    # Mixed bit operations require full bit-vector semantics. If the
    # solver cannot discharge a conversion the build stays unproved.
    a, b = ops.Int2BV(x, bits), ops.Int2BV(y, bits)
    return ops.BV2Int((operator.and_, operator.or_, operator.xor)[op-7](a, b))


def shifted(ops, op, x, k, bits):
    """Shift or rotate a word by a known amount. Any bits above its width are dropped later."""
    if k == 0:
        return x
    if op == 10:
        return x*(1 << k)
    if op == 11:
        return signed(ops, x, bits) / (1 << k)
    if op == 12:
        return x / (1 << k)
    if op == 14:
        k = -k % bits  # Rotating right is the same as rotating left the rest of the way.
    return x % (1 << (bits-k))*(1 << k) + x / (1 << (bits-k))


def body(proof, data, exits, *, rounds=0):
    ops = proof.ops
    code = Reader(data)
    slots = list(zip(proof.params, proof.raw))
    for _ in range(code.count(MAX_LOCALS)):
        count = code.count(MAX_LOCALS - len(slots))
        slots.extend([(code.width(), ops.IntVal(0))] * count)
    slots.append((0, proof.start))
    if not proof.trial and proof.depth > 1:
        proof.unrolled = written(code)[2] < proof.depth
    # Every continuation starts just after an empty-stack block. The
    # first one keeps any pending outer branches. Additional paths only
    # carry the enclosing block depth and their own incoming edges.
    cases = []
    steps = explore(proof, code, exits, (code.pos, 0, 0, (), ops.BoolVal(True), slots), cases, rounds)
    if proof.trial:
        return None
    if rounds:
        # Longer runs are missing, so this can only find a failure.
        for guard, result, *memory in cases:
            if result is not None:
                proof.finish(result, *memory, guard=guard)
        return None
    codeproof.finish_paths(proof, cases)
    return {**proof.report(), "instructions": steps}


def explore(proof, code, exits, start, cases, rounds=0):
    """Follow every continuation of one state, in the order they are found."""
    work = [start]
    for item in work:
        steps = trace(proof, code, exits, item, work, cases, rounds)
    return steps


def kept_loops(frames):
    """Enclosing loops keep their facts on every path. Blocks start afresh."""
    return tuple(None if isinstance(frame, Block) else frame for frame in frames)


def unsupported(op, code):
    return Invalid(f"unsupported opcode 0x{op:02x} at body byte {code.pos-1}")


def written(code):
    """Locals assigned before the end of the loop that starts here, then the memory if it writes any.

    Any whose value at the start of an iteration can matter come first, and
    the second result counts them. Each iteration replaces the others before
    it reads them, so they say nothing about the next one. That count only
    guides a search. The main pass still forgets every local listed here.
    The third result is the greatest loop depth inside this block.
    """
    scan = Reader(code.data)
    scan.pos = code.pos
    found, exposed, stores = {}, set(), ()
    levels = 0
    # The locals that every path to this point has replaced, or None after a jump.
    # Each open block has those on every branch to its end, with those before an if.
    now, blocks, leaving = frozenset(), [["loop", None, None]], None

    def meet(left, right):
        return right if left is None else left if right is None else left & right

    later = set()  # what the code after the loop reads
    while blocks or scan.pos < len(scan.data):
        op = scan.byte()
        if not blocks:
            # All that matters here is which locals this reads.
            if op in (0x02, 0x03, 0x04, 0x3f):
                scan.byte()
            elif op in (0x0c, 0x0d, 0x10) or 0x20 <= op <= 0x22:
                index = scan.integer()
                if op == 0x20:
                    later.add(index)
            elif op in (0x41, 0x42):
                scan.integer(32 if op == 0x41 else 64, signed=True)
            elif op in LOADS or op in STORES:
                scan.integer(), scan.integer()
            elif op == 0xfc:
                scan.take(bulk(scan)[1])
            elif op not in BARE and op not in (0x00, 0x05, 0x0b, 0x0f):
                raise unsupported(op, scan)
        elif op in (0x02, 0x03, 0x04):
            scan.byte()
            blocks.append([{0x02: "block", 0x03: "loop", 0x04: "if"}[op], None, now])
            if op == 0x03:
                levels = max(levels, sum(block[0] == "loop" for block in blocks[1:]))
        elif op == 0x05:
            blocks[-1][1] = meet(blocks[-1][1], now)
            now, blocks[-1][0] = blocks[-1][2], "else"
        elif op == 0x0b:
            kind, ends, before = blocks.pop()
            if kind != "loop":
                now = meet(ends, now)
            if kind == "if":
                now = meet(now, before)
        elif op in (0x0c, 0x0d):
            depth = scan.integer()
            if depth >= len(blocks):
                leaving = meet(leaving, now)
            elif blocks[-depth-1][0] != "loop":
                blocks[-depth-1][1] = meet(blocks[-depth-1][1], now)
            if op == 0x0c:
                now = None
        elif op in (0x00, 0x0f):
            now = None
        elif op == 0x3f:
            scan.byte()
        elif op == 0x10:
            scan.integer()
        elif 0x20 <= op <= 0x22:
            index = scan.integer()
            if op != 0x20:
                found.setdefault(index)
                now = None if now is None else now | {index}
            elif now is not None and index not in now:
                exposed.add(index)
        elif op in (0x41, 0x42):
            scan.integer(32 if op == 0x41 else 64, signed=True)
        elif op in LOADS or op in STORES:
            scan.integer(), scan.integer()
            if op in STORES:
                stores = MEMORY,
        elif op == 0xfc:
            scan.take(bulk(scan)[1])
            stores = MEMORY,
        elif op not in BARE:
            raise unsupported(op, scan)
        # The main pass stops at any write that this scan missed.
    leaving = meet(leaving, now)
    if leaving is not None:
        # The code after the loop can still read what an iteration left alone.
        exposed.update(later & found.keys() - leaving)
    needed = sorted(found.keys() & exposed)
    changed = (*needed, *sorted(found.keys() - exposed), *stores)
    return changed, len(needed), levels


def bulk(code):
    """A copy or fill of a whole range, with the number of memory indexes that follow."""
    op = code.integer()
    if op not in (10, 11):
        raise Invalid(f"unsupported opcode 0xfc {op} at body byte {code.pos-1}")
    return op == 10, 2 if op == 10 else 1


def loop_start(proof, code, exits, live, slots, frames):
    """Learn what every iteration preserves, then continue from an arbitrary one."""
    changed, needed, nested = written(code)
    if any(i >= len(slots)-1 for i in changed):
        raise Invalid("invalid local index")

    def follow(trial, loop, state):
        position = code.pos
        try:
            explore(trial, code, exits, (position, 0, 0, (loop,), proof.ops.BoolVal(True), state), [])
        finally:
            code.pos = position

    new = not proof.trial and code.pos not in proof.loops
    if new:
        proof.loops.add(code.pos)
    outer = next((frame for frame in reversed(frames) if isinstance(frame, wasm_loops.Loop)), None)
    loop = wasm_loops.enter(proof, live, slots, changed, needed, follow, code.pos, outer=outer, nested=bool(nested))
    if new and loop.measure is None:
        proof.loops.remove(code.pos)  # Nothing branches back to it.
    if proof.recorder is not None and not proof.trial:
        proof.recorder.append((code.pos, loop))
    return loop


def trace(proof, code, exits, start, work, cases, rounds=0):
    ops = proof.ops
    code.pos, previous, edges, outer, live, slots = start
    frames = [loop or Block() for loop in outer]
    stack = []
    or_value = xor_value = masked = None
    extended, tables = {}, {}
    joined = {}  # the two words behind each bitwise or

    def pop(expect=None):
        if not stack:
            raise Invalid("operand stack underflow")
        width, value = stack.pop()
        if expect is not None and width != expect:
            raise Invalid("wrong operand width")
        return value

    def push(width, value):
        stack.append((width, value % (1 << width)))

    def push_signed(width, value):
        # A sign extension fits its destination. Preserve the signed
        # value for a later signed comparison of this exact stack word.
        push(width, value)
        word = stack[-1][1]
        extended[id(word)] = word, value

    def as_signed(value, width):
        if id(value) in extended:
            return extended[id(value)][1]
        return signed(ops, value, width)

    def nonzero(word):
        if masked and word is masked[0]:
            return ops.Not(masked[1])
        # Every premise of a path goes through here, so keep a comparison as it was.
        test = machine_words.predicate_bit(ops, word)
        if test is None and id(word) in joined:
            # No bit is set in either word if none is set in both together.
            return ops.Or(*(nonzero(part) for part in joined[id(word)][1:]))
        return ops.Not(same(word, ops.IntVal(0))) if test is None else test

    def same(x, y):
        """Test for equality, and if one side depends on a single byte, say which of its values pass."""
        for word, other in ((x, y), (y, x)):
            if id(word) in tables and (n := constant(ops, other)) is not None:
                _, tested, amount, values = tables[id(word)]
                if not proof.keys(tested) <= proof.keys(live):
                    continue
                if (count := values.count(n)) <= 4:
                    return ops.Or(*(amount == k for k, value in enumerate(values) if value == n)) if count else ops.BoolVal(False)
        return x == y

    def flag(test):
        stack.append((32, ops.If(test, 1, 0)))

    def table(index, bits, x, y):
        """List what this instruction gives for each amount of a shift or each value of a byte, if every result is a constant.

        Compilers test a byte against a set of characters with (1 << n) & mask.
        The amount can rest on what this path has tested, so the list only
        counts on paths that passed the same tests. They come first.
        """
        if index >= 10 and constant(ops, x) is not None and constant(ops, y) is None:
            return (live, proof.amount(y, bits, live),
                    [constant(ops, shifted(ops, index, x, k, bits) % (1 << bits)) for k in range(bits)])
        for word, other in ((x, y), (y, x)):
            if index in CONSTANTS and id(word) in tables and (k := constant(ops, other)) is not None:
                _, tested, amount, values = tables[id(word)]
                if proof.keys(tested) <= proof.keys(live):
                    op = CONSTANTS[index]
                    return tested, amount, [(op(n, k) if word is x else op(k, n)) % (1 << bits) for n in values]
        return None

    def leave(live):
        """A normal return, with the memory that the caller finds afterwards."""
        result = pop(proof.results[0]) if proof.results else ops.IntVal(0)
        cases.append((live, result, slots[MEMORY][1]) if proof.outputs else (live, result))

    def write(memory):
        if any(not isinstance(f, Block) and MEMORY not in f.changed for f in frames):
            raise Invalid("unexpected write inside a loop")
        slots[MEMORY] = 0, memory
        if not proof.trial:
            proof.writes.add(code.pos)

    command = proof.name == "_start"
    closed = False
    for steps in range(previous+1, MAX_STEPS+1):
        op = code.byte()
        if closed and op not in (0x05, 0x0b):
            raise Invalid("unexpected instructions after control transfer")
        if not proof.trial and (op in (0x03, 0xfc) or op in LOADS or op in STORES):
            live = proof.restated(live)
        if op == 0x03:  # loop
            if len(frames) >= MAX_DEPTH or code.byte() != 0x40 or stack:
                raise Invalid("expected a loop without operands or results")
            if rounds:
                frames.append(wasm_loops.Rounds(code.pos, rounds, frozenset(written(code)[0]), slots.copy()))
                continue
            if not proof.trial:
                live = proof.admitted(live)
            frames.append(loop_start(proof, code, exits, live, slots, frames))
            continue
        if op in (0x02, 0x04):  # block, if
            if len(frames) >= MAX_DEPTH or code.byte() != 0x40:
                raise Invalid("expected an empty block type within the nesting limit")
            frame = Block()
            if op == 0x04:
                condition = pop(32)
                test = nonzero(condition)
                frame.otherwise = (ops.And(live, ops.Not(test)), slots.copy())
                live = ops.And(live, test)
            if stack:
                raise Invalid("block requires an empty incoming stack")
            frames.append(frame)
            continue
        if op == 0x05:  # else
            if not frames or frames[-1].otherwise is None or stack:
                raise Invalid("unexpected else or stack values")
            frame = frames[-1]
            frame.incoming.append((live, slots))
            live, slots = frame.otherwise
            frame.otherwise = None
            closed = False
            continue
        if op == 0x0b:  # end
            if not frames:
                if not closed:
                    leave(live)
                break
            if stack:
                raise Invalid("block leaves unexpected stack values")
            block = frames.pop()
            if not isinstance(block, Block):
                # Only a branch goes back. Falling through leaves the loop.
                closed = False
                if block is proof.loop:
                    return steps
                continue
            # Separate product guards by sign instead of multiplying
            # across a large disjunction. If we run out of paths, keep
            # every remaining input in the ordinary merged expression.
            if (getattr(proof, "split_paths", False) and len(work) < MAX_PATHS
                    and not (proof.outputs and not all(isinstance(f, Block) for f in frames)
                             and all(slots[MEMORY][1].eq(saved[MEMORY][1]) for guard, saved in (*block.incoming, *([block.otherwise] if block.otherwise else ()))
                                     if not ops.is_false(guard)))
                    and not any(f.otherwise is not None for f in frames)):
                if block.otherwise is not None:
                    block.incoming.append(block.otherwise)
                    block.otherwise = None
                while block.incoming and len(work) < MAX_PATHS:
                    guard, saved = block.incoming.pop()
                    if ops.is_false(guard):
                        continue
                    if ops.is_false(live):
                        live, slots = guard, saved
                    elif proof.outputs and all(a[1].eq(b[1]) for a, b in zip(slots, saved)):
                        # The test for overlapping slices has several ways to
                        # pass, and what follows is the same for each of them.
                        live = proof.either(live, guard)
                        slots = [(bits, shared(ops, prior, value)) for (bits, value), (_, prior) in zip(slots, saved)]
                    else:
                        work.append((code.pos, steps, edges, kept_loops(frames), guard, saved))
            live = block.merge(live, slots, proof)
            closed = False
            continue
        if op in (0x0c, 0x0d):  # br, br_if
            depth = code.integer()
            edges += 1
            if depth >= len(frames) and proof.loop is None or edges > MAX_EDGES:
                raise Invalid("invalid branch depth or too many branches")
            test = ops.BoolVal(True) if op == 0x0c else nonzero(pop(32))
            if stack:
                raise Invalid("branch carries unexpected stack values")
            closed = op == 0x0c
            taken = live if closed else ops.And(live, test)
            target = frames[-depth-1] if depth < len(frames) else None
            if isinstance(target, wasm_loops.Rounds):
                proof.require(ops.Implies(taken, ops.Not(target.same(ops, slots))), "can repeat a loop forever")
                if target.left > 1 and len(work) < MAX_PATHS:
                    again = replace(target, left=target.left-1, head=slots.copy())
                    inside = (*kept_loops(frames[:len(frames)-depth-1]), again)
                    work.append((target.position, steps, edges, inside, taken, slots.copy()))
            elif isinstance(target, wasm_loops.Loop):
                # Progress rules out repeating forever, so this path counts
                # as settled without a result of its own.
                target.again(proof, taken, slots.copy())
                cases.append((taken, None))
            elif target is not None:
                target.incoming.append((taken, slots.copy()))
            live = ops.BoolVal(False) if closed else ops.And(live, ops.Not(test))
            continue
        if op in (0x00, 0x0f):  # unreachable, return
            if op == 0x00:
                proof.stop(live)
                cases.append((live, None))
            else:
                leave(live)
            if stack:
                raise Invalid("unexpected operands at an early exit")
            live, closed = ops.BoolVal(False), True
            continue
        if op == 0x10:  # call the non-returning proc_exit import
            if not (command and exits and not frames and code.integer() == 0 and code.take(2) == b"\x00\x0b"):
                raise Invalid("the only supported call is a terminal WASI exit")
            cases.append((live, pop(32)))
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
            stack.append((bits, ops.If(nonzero(test), yes, no)))
        elif 0x20 <= op <= 0x22:  # local.get, set, tee
            index = code.integer()
            if index >= len(slots)-1:
                raise Invalid("invalid local index")
            if op != 0x20:
                if any(not isinstance(f, Block) and index not in f.changed for f in frames):
                    raise Invalid("unexpected write inside a loop")
                bits = slots[index][0]
                value = pop(bits)
                if bits == 32 and (proof.regions or any(not isinstance(f, Block) for f in frames)):
                    # Facts are easier to match without a wrap that never happens.
                    value = proof.unwrapped(value, live, value)
                slots[index] = (bits, value)
            if op != 0x21:
                stack.append(slots[index])
        elif op in LOADS and proof.regions:
            bits, size, extend = LOADS[op]
            align, offset = code.integer(), code.integer()
            if align > 3 or 1 << align > size:
                raise Invalid("invalid load alignment")
            value = proof.load(pop(32), offset, size, live, slots[MEMORY][1])
            if not proof.trial:
                proof.reads.add(code.pos)
            if extend:
                push_signed(bits, signed(ops, value, 8*size))
            else:
                stack.append((bits, value))
                if size == 1 and operands(ops, value)[0] == "read":
                    # This cell holds a byte for every input, not only on this path.
                    tables[id(value)] = value, ops.BoolVal(True), value, [*range(256)]
        elif op in STORES and proof.outputs:
            bits, size = STORES[op]
            align, offset = code.integer(), code.integer()
            if align > 3 or 1 << align > size:
                raise Invalid("invalid store alignment")
            value, address = pop(bits), pop(32)
            write(proof.store(address, offset, size, value, live, slots[MEMORY][1]))
        elif op == 0xfc and proof.outputs:  # memory.copy, memory.fill
            copies, indexes = bulk(code)
            if any(code.take(indexes)):
                raise Invalid("expected the only memory")
            size, value, target = pop(32), pop(32), pop(32)
            write(proof.move(target, value, size, live, slots[MEMORY][1]) if copies else
                  proof.fill(target, size, value, live, slots[MEMORY][1]))
        elif op == 0x3f and proof.regions:  # memory.size
            if code.byte() != 0:
                raise Invalid("expected the only memory")
            stack.append((32, proof.pages))
        elif op in (0x41, 0x42):
            bits = 32 if op == 0x41 else 64
            stack.append((bits, ops.IntVal(code.integer(bits, signed=True) % (1 << bits))))
        elif op in (0x45, 0x50):
            word = pop(32 if op == 0x45 else 64)
            flag(ops.Not(nonzero(word)) if id(word) in joined or machine_words.predicate_bit(ops, word) is not None else same(word, ops.IntVal(0)))
        elif 0x46 <= op <= 0x5a:
            bits, rel = (32, op-0x46) if op < 0x50 else (64, op-0x51)
            y, x = pop(bits), pop(bits)
            if rel in (2, 4, 6, 8):
                x, y = as_signed(x, bits), as_signed(y, bits)
            if or_value is not None and rel in (3, 5, 7, 9):  # unsigned lt, gt, le, ge
                if rel in (5, 7):
                    x, y = y, x
                less = machine_words.unsigned_less(ops, x, y, or_value)
                flag(ops.Not(less) if rel in (7, 9) else less)
            elif rel < 2:
                flag(same(x, y) if rel == 0 else ops.Not(same(x, y)))
            else:
                flag(CMP[rel](x, y))
        elif 0x6a <= op <= 0x78 or 0x7c <= op <= 0x8a:
            bits, index = (32, op-0x6a) if op < 0x7c else (64, op-0x7c)
            y, x = pop(bits), pop(bits)
            if 3 <= index <= 6 and proof.promised is not None:
                # A caller who breaks a precondition can end the call here.
                trap = ops.And(live, y == 0)
                if index == 3:
                    trap = ops.And(live, ops.Or(y == 0, ops.And(x == 1 << (bits-1), y == (1 << bits)-1)))
                proof.stop(trap)
                cases.append((trap, None))
                live = ops.And(live, ops.Not(trap))
            # An arithmetic shift can leave only copies of the sign bit.
            # A preceding sign extension can move that bit to the left.
            if index == 11 and xor_value and x is xor_value[0]:
                _, narrow, a, b = xor_value
                count = constant(ops, y)
                if count is not None and count % bits >= narrow-1:
                    push(bits, ops.If(machine_words.xor_sign(a, b, narrow), -1, 0))
                    continue
            found = table(index, bits, x, y)
            if found is not None and len(found[2]) <= 64:
                tested, amount, values = found
                usual = max(values, key=values.count)
                word = ops.IntVal(usual)
                for k in reversed(range(len(values))):
                    if values[k] != usual:
                        word = ops.If(amount == k, values[k], word)
                stack.append((bits, word))
                tables[id(word)] = word, tested, amount, values
                continue
            push(bits, binary(proof, index, bits, x, y, live))
            if found is not None:
                tables[id(stack[-1][1])] = stack[-1][1], *found
            if index == 7 and or_value:
                empty = machine_words.masked_or_zero(ops, x, y, or_value, bits)
                if empty is not None:
                    masked = stack[-1][1], empty
            elif index == 8:
                or_value = joined[id(stack[-1][1])] = stack[-1][1], x, y
            elif index == 9:
                xor_value = stack[-1][1], bits, x, y
        elif op == 0xa7:
            push(32, pop(64))
        elif op in (0xac, 0xad):
            value = pop(32)
            if op == 0xac:
                push_signed(64, as_signed(value, 32))
            else:
                push(64, value)
        elif 0xc0 <= op <= 0xc4:
            bits, narrow = ((32, 8), (32, 16), (64, 8), (64, 16), (64, 32))[op-0xc0]
            value = pop(bits)
            push_signed(bits, signed(ops, value % (1 << narrow), narrow))
            if xor_value and value is xor_value[0]:
                _, prior, a, b = xor_value
                xor_value = stack[-1][1], min(prior, narrow), a, b
        else:
            raise unsupported(op, code)
    else:
        raise Invalid("function exceeds the instruction budget")
    code.finish()
    if stack:
        raise Invalid("extra operands at function end")
    return steps


class ShortRun(codeproof.Obligation):
    """Look for a real failing input, and pass over any question left open."""

    def require(self, condition, message, **observed):
        try:
            super().require(condition, message, **observed)
        except Failure as error:
            if error.fields["code"] == "code_mismatch":
                raise


def require_a_caller(spec, name, pages):
    """Some call has to keep its promises and fit in memory. If none can, the proof says nothing about any result.

    The source proof can't tell, since it knows nothing about this memory.
    """
    proof = codeproof.Obligation(spec, name, pages)
    most = pages[1]*codeproof.PAGE
    # An empty slice always fits, and 4 GiB has room for any single slice. Two that can't overlap may need more.
    if proof.promised is None or len(proof.regions) < (2 if most >= 1 << 32 else 1):
        return
    ops = proof.ops
    never = ops.Not(ops.And(proof.promised, proof.valid))
    # Give each slice an equal share of the memory first. Known addresses make an allowed call easier to find.
    share = most // len(proof.regions)
    apart = ops.And(*(ops.And(start == i*share, length <= share) for i, (start, length) in enumerate(proof.regions)))
    limit = f"This module never has more than {'4 GiB' if most >= 1 << 32 else f'{most >> 10} KiB'} of memory"
    for claim in (ops.Implies(apart, never), never):
        try:
            proof.require(claim, "has a caller")
        except Failure as error:
            if error.fields["code"] == "code_mismatch":
                return
            if claim is never:
                codeproof.fail("code_unknown", f"could not find a call of {name} that meets its requires clauses and "
                               f"fits in memory. {limit}", function=name, detail=error.fields.get("detail", ""))
    codeproof.fail("code_mismatch", f"{name} stops on every input that meets its requires clauses. {limit}", function=name)


def check(spec, name, data, exits, pages, errors, recorder=None):
    """Check every input to one function. A recorder gets the proof with the loops of the pass that succeeded."""
    # Read it once without proofs, so a malformed body fails at once.
    body(wasm_loops.Trial(codeproof.Obligation(spec, name, pages)), data, exits)
    proof = codeproof.Obligation(spec, name, pages)
    if proof.regions:
        # Only the contract can settle the result here. If it can't, say so
        # before spending any time on the loops.
        proof.settle()
    settled, failed = (proof.count, proof.integer_refutations), None
    while True:
        if recorder is not None:
            proof.recorder = []
        try:
            report = body(proof, data, exits)
            break
        except Failure as error:
            if not proof.loops and error.fields["code"] != "code_loop":
                raise
            # The state that broke this proof may never occur. Run the first few
            # iterations as they are to find an input that really goes wrong.
            if failed is None:
                attempt = ShortRun(spec, name, pages)
                attempt.result_check, attempt.expected = proof.result_check, proof.expected
                try:
                    body(attempt, data, exits, rounds=MAX_ROUNDS)
                except Failure as example:
                    raise example from error
                except (Invalid, *errors):
                    pass
            if failed is not None or not (proof.skipped or proof.reused):
                raise
            # The source may say something about a local that this code no longer reads,
            # or what was enough for a loop on one path may be too little on another.
            failed, proof = error, proof.afresh(settled, pages)
    require_a_caller(spec, name, pages)
    if recorder is not None:
        recorder[name] = proof
    return report, proof.integer_refutations


def validate(data, spec, recorder=None):
    errors, too_deep = codeproof.undecided(spec.program)
    names = spec.exports if spec.library else ("_start", *spec.exports)
    signatures = {name: spec.signature(name) for name in names}
    try:
        module = read(data, signatures)
        checked = []
        count = 0
        for name, code in module.bodies.items():
            report, refutations = check(spec, name, code, module.exits, module.pages, errors+too_deep, recorder)
            checked.append(report)
            count += refutations
    except Invalid as exc:
        codeproof.fail("code_format", f"cannot validate this WebAssembly module. {exc}")
    except errors as exc:
        codeproof.fail("code_unknown", f"could not decide a WebAssembly obligation. {solver_problem(exc)}")
    except too_deep:
        codeproof.fail("code_unknown", "could not decide a WebAssembly obligation. It chains too many operations")
    except Rejected as exc:
        # The source proof got past this contract, but the linked code asks for more.
        codeproof.fail("code_unknown", f"could not decide a WebAssembly obligation. The contract has {exc}"
                       if exc.diagnostic["code"] == "proof_limit" else f"could not decide a WebAssembly obligation. {exc}",
                       **{key: value for key, value in exc.diagnostic.items() if key not in ("category", "code", "message")})
    entry = {} if spec.library else {"exit_status": spec.status, "exit_check": spec.exit_check}
    return {"format": "wasm32-wasi", **entry, "memory_pages": module.pages[0], "memory_limit_pages": module.pages[1],
            **codeproof.engine(spec, count),
            "imports": ["wasi_snapshot_preview1.proc_exit"] if module.exits else [],
            "functions": checked, "obligations": sum(item["obligations"] for item in checked)}
