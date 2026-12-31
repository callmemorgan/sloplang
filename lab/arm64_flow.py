"""Resolve direct AArch64 control flow in the closed Mach-O text section."""

from dataclasses import dataclass
import struct

from . import codeproof


RET = 0xd65f03c0
TRAP = 0xd4200020  # Clang's __builtin_trap
SAVE = 0xa9bf7bfd  # stp x29, x30, [sp, #-16]!
FRAME = 0x910003fd  # mov x29, sp
RESTORE = 0xa8c17bfd  # ldp x29, x30, [sp], #16
MAX_STEPS = 128
MAX_VISITS = 1024
MAX_CALLS = 8


def displacement(word, bits, shift=5):
    sign = 1 << (bits-1)
    offset = (word >> shift) & (2*sign-1)
    return 4*((offset ^ sign) - sign)


def conditional(word):
    if word & 0xff000010 == 0x54000000 or word & 0x7e000000 == 0x34000000:
        return displacement(word, 19)
    if word & 0x7e000000 == 0x36000000:
        return displacement(word, 14)
    return None


def memory(word):
    """Integer load/store, excluding signed loads, unprivileged accesses and SIMD."""
    return (word & 0x3f800000 == 0x39000000 or word & 0x3fa00c00 in
            (0x38200800, 0x38000000, 0x38000400, 0x38000c00))


def writeback(word):
    return word & 0x3fa00400 == 0x38000400


@dataclass(frozen=True)
class Point:
    at: int
    returns: tuple = ()
    frame: int = 0


class Text:
    """Function boundaries come from the image, never from a branch."""

    def __init__(self, bodies):
        self.words, self.owner, self.starts = {}, {}, {}
        for name, code in bodies.items():
            if not code or len(code) % 4 or len(code) > 4*MAX_STEPS:
                codeproof.fail("code_format", "invalid arm64 function length")
            self.starts[name] = 4*len(self.words)
            for word, in struct.iter_unpack("<I", code):
                at = 4*len(self.words)
                self.owner[at], self.words[at] = name, word
        self.visited = set()

    def complete(self):
        if self.visited != self.words.keys():
            codeproof.fail("code_format", "unreachable instructions")


class Flow:
    """Expand calls at their actual return addresses. Only a fixed frame
    for the saved frame pointer and link register may touch the stack.
    """

    @staticmethod
    def returns(word):
        return word == RET

    @staticmethod
    def traps(word):
        return word == TRAP

    @staticmethod
    def moves_only(word):
        """Whether next() already covers everything that this instruction does."""
        return word in (RET, SAVE, FRAME, RESTORE) or word & 0x7c000000 == 0x14000000

    def __init__(self, text, name, loops):
        self.text, self.name = text, name
        self.entry = Point(text.starts[name])
        self.edges, self.heads, self.calls = {}, {}, set()
        active = set()

        def visit(point):
            if point in active:
                if not loops:
                    self.invalid(point, "unexpected cycle")
                self.heads[point] = set()
            if point in self.edges:
                return
            if len(self.edges) >= MAX_VISITS:
                self.invalid(point, "too many paths through helpers")
            self.edges[point] = tuple(self.next(point))
            active.add(point)
            for successor in self.edges[point]:
                visit(successor)
            active.remove(point)

        visit(self.entry)
        # A trial follows only instructions that can lead back to its head.
        # Reject intersecting loops rather than assuming an inner one stops.
        parents = {point: [] for point in self.edges}
        for point, edges in self.edges.items():
            for target in edges:
                parents[target].append(point)
        for head, body in self.heads.items():
            todo = [head]
            while todo:
                point = todo.pop()
                if point in body:
                    continue
                body.add(point)
                todo.extend(parents[point])
            # Discard the entry path and any other code outside this cycle.
            todo, inside = [head], set()
            while todo:
                point = todo.pop()
                if point in body and point not in inside:
                    inside.add(point)
                    todo.extend(self.edges[point])
            body.intersection_update(inside)
            if any(other in body for other in self.heads if other != head):
                self.invalid(head, "nested or overlapping loops")

    def invalid(self, point, reason):
        offset = point.at - self.text.starts[self.text.owner[point.at]]
        codeproof.fail("code_format", f"{self.name} at instruction byte {offset}. {reason}",
                       function=self.name, offset=offset)

    def next(self, point):
        at, stack, frame = point.at, point.returns, point.frame
        word, owner = self.text.words[at], self.text.owner
        if word == TRAP:
            return
        if word == RET:
            if frame:
                self.invalid(point, "unrestored call frame")
            if stack:
                yield Point(stack[-1], stack[:-1], 2)
            return
        if word & 0xfc000000 == 0x94000000:  # BL
            target = at + displacement(word, 26, 0)
            if (frame != 2 or len(stack) >= MAX_CALLS or target not in self.text.starts.values()
                    or owner.get(at+4) != owner[at]):
                self.invalid(point, "invalid helper call or return address")
            self.calls.add(at)
            yield Point(target, stack+(at+4,))
            return
        if word in (SAVE, FRAME, RESTORE):
            if frame != (SAVE, FRAME, RESTORE).index(word):
                self.invalid(point, "invalid call frame")
            frame = (frame+1) % 3
        if (offset := conditional(word)) is not None:
            if owner.get(at+offset) != owner[at]:
                self.invalid(point, "out-of-body conditional jump")
            yield Point(at+offset, stack, frame)
        if word & 0xfc000000 == 0x14000000:
            target = at + displacement(word, 26, 0)
            if owner.get(target) != owner[at]:
                if frame or target not in self.text.starts.values():
                    self.invalid(point, "out-of-body jump")
                self.calls.add(at)
            yield Point(target, stack, frame)
            return
        if owner.get(at+4) != owner[at]:
            self.invalid(point, "fallthrough outside function")
        yield Point(at+4, stack, frame)
