"""Show what fits where a Slop file has _ in place of an expression."""

import argparse
from bisect import bisect_left
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gc
from itertools import count
import json
import os
import re
import subprocess
import sys

from names import (BINDS, BYTES, INTEGER, MESSAGES, NUMBER, NUMBERS, QUOTED, USIZE, Binding, Problem, could, declared_effects, element,
                   fill, is_callback, is_formal, learn)
from rename import complain, deliver, shown, start, walk

SHOWN = 20
CALLS = 60
# How far to look inside a local, and how many places to try that are more than a field or an element away.
DEEP, PLACES, CLOSEST = 4, 40, 6
STEP = re.compile(r"[.[]")
BORROWED = {"shared": "", "borrowed": "", "exclusive": "mut ", "exclusive_slice": "mut "}
SIZED = {"Vec", "Bytes", "ByteVec", "ByteView"}
# A number that only meets literals can have another type. These show whether it does.
OTHERS = ("f64", "u8", "i8", "u32", "i32", "u64")
LOGIC = {"compare", "both", "either", "negate"}
INDEXED = {"index", "slot_index", "slice"}
# A different type in a hole cannot change these.
CERTAIN = ("unknown local", "unknown function", "wrong number of arguments", "duplicate local", "cannot assign to immutable binding",
           "cannot borrow an immutable place", "fields and slices are read-only", "missing effect")


class State:
    """One try at all the holes. A part of a type that is not known yet is the name of a probe."""

    def __init__(self, types, numbers):
        # Probes that have to be some number stand for a usize or i64, like a literal does.
        self.types, self.numbers = types, numbers
        # How to write the stand-in of a hole, or its exact text.
        self.forms, self.texts = ["value"] * len(types), [None] * len(types)
        # The line that decided a type, unless the hole did, and whether it is a guess.
        self.uses, self.assumed, self.swapped = [None] * len(types), [False] * len(types), frozenset()

    def copy(self):
        other = State(list(self.types), dict(self.numbers))
        other.forms, other.texts, other.uses = list(self.forms), list(self.texts), list(self.uses)
        other.assumed, other.swapped = list(self.assumed), self.swapped
        return other

    def bind(self, name, type, use=None, hole=None, assumed=False):
        """Put a type in place of a probe."""
        def one(part):
            return type if part[0] == name else (part[0], tuple(map(one, part[1])))
        for index, old in enumerate(self.types):
            self.types[index] = one(old)
            if self.types[index] != old:
                self.uses[index] = None if index == hole else use or self.uses[index]
                self.assumed[index] = self.assumed[index] or assumed
        if name in self.numbers:
            number = self.numbers.pop(name)
            if isinstance(type[0], str) and type[0] not in NUMBERS:
                self.numbers.setdefault(type[0], number)


def plain(path):
    return os.fsencode(path).decode(errors="replace")


def parts(type):
    yield type
    for part in type[1]:
        yield from parts(part)


def differ(left, right):
    """The parts where two types are not the same."""
    if left[0] == right[0] and len(left[1]) == len(right[1]):
        for pair in zip(left[1], right[1]):
            yield from differ(*pair)
    else:
        yield left, right


def same(have, want):
    """Tell whether two types are known to be the same, or both a number."""
    if have is None or want is None:
        return False
    if want in (NUMBER, INTEGER):
        return have[0] in NUMBERS or have in (NUMBER, INTEGER)
    return have[0] == want[0] and len(have[1]) == len(want[1]) and all(map(same, have[1], want[1]))


class Finder:
    """Compile a file in memory with something else in place of each hole."""

    def __init__(self, program, module, every=False):
        # Some files can call hundreds of functions with one result type. Try the likeliest, unless asked for every one.
        self.program, self.module, self.every, self.left, self.number = program, module, every, 0, "usize"
        self.base = base = module.base or program.root
        self.command = [program.compiler, "--json", "--no-verify", "--file", module.path, "--root", base, "--std-root",
                        str(program.std), "--overlay-stdin"]
        self.holes = sorted(module.holes.values(), key=lambda hole: hole.leaf.start)
        self.index = {hole: index for index, hole in enumerate(self.holes)}
        self.any = "zq"
        while any(self.any.encode() in item.source for item in program.modules.values()):
            self.any += "q"
        # The compiler names a file by its path from the folder where imports start, and prints one that is not UTF-8 with
        # replacement characters.
        self.labels = {plain(item.label if (item.standard or item.locked) and item is not module else os.path.relpath(item.path, base)).replace(os.sep, "/"): item
                       for item in program.modules.values()}
        self.paths = {plain(path): item for path, item in program.modules.items()}
        self.sources = {item.path: label.removesuffix(".slop").replace("/", ".") for label, item in self.labels.items()}
        labels = "|".join(re.escape(label) for label in sorted(self.labels, key=len, reverse=True))
        self.place = re.compile(rf"(?:{labels})\.")
        self.words = re.compile(rf"(?:({labels})\.)?(\w+)|([\[\],])")
        # The names that an import could not bring in, because the file has them or two modules do.
        self.taken = {leaf.text for leaf in module.names} | {*module.types, *module.values}
        brought = Counter(name for item in program.modules.values() for own in item.own.values() if own.public for name in self.brings(own))
        self.taken |= {name for name, number in brought.items() if number > 1}
        # A probe is a type of its own that nothing expects, so the compiler reports the type that it wants instead.
        self.probes, self.cache = 0, {}
        self.top = max((use.end for use, _, _ in module.uses), default=0)
        self.head, self.opaque, self.state, self.locals = "", {}, None, {}
        self.reached = [self.reach(hole) for hole in self.holes]

    def brings(self, item):
        """The names that importing a type brings along."""
        return {item.name, *(member.name for member in item.members if item.kind == "union")}

    # Types

    def fresh(self, state=None, number="usize"):
        """A type that is not known yet, or some number."""
        self.probes += 1
        name = f"{self.any}{self.probes}p"
        if state:
            state.numbers[name] = number
        return name, ()

    def unknown(self, type):
        return isinstance(type[0], str) and type[0].startswith(self.any) and type[0].endswith("p")

    def intake(self, state, type):
        """Turn a type from the resolver, where None is not known, into one with probes."""
        if type is None or type[0] == "plain":
            return self.fresh()
        if type in (INTEGER, NUMBER):
            return self.fresh(state)
        return type[0], tuple(self.intake(state, part) for part in type[1])

    def known(self, state, type):
        """Turn a type with probes into one for the resolver."""
        if type is None:
            return None
        if self.unknown(type):
            return self.classes.get(type[0], INTEGER) if type[0] in state.numbers else None
        return type[0], tuple(self.known(state, part) for part in type[1])

    def parse(self, text):
        """Read a type as the compiler writes it, with the file that declares each name."""
        rows = list(self.words.finditer(text.removeprefix("view ")))

        def one(index):
            label, name = rows[index][1], rows[index][2]
            found, index, given = self.opaque.get(name) or label and self.labels[label].own.get(name) or name, index + 1, []
            if index < len(rows) and rows[index][3] == "[":
                while rows[index][3] != "]":
                    part, index = one(index + 1)
                    given.append(part)
                index += 1
            return (found, tuple(given)), index
        return one(0)[0]

    def spell(self, type, state=None):
        """Write a type, for a person or for the compiler."""
        if type is None or type[0] == "plain" or not state and self.unknown(type):
            return "_"
        name = type[0].name if isinstance(type[0], Binding) else type[0]
        if state:
            name = state.numbers.get(name, self.number if type in (INTEGER, NUMBER) else name)
        elif name == "fn":
            return f"fn({','.join(map(self.spell, type[1][:-1]))})->{self.spell(type[1][-1])}"
        return name + (f"[{','.join(self.spell(part, state) for part in type[1])}]" if type[1] else "")

    def foreign(self, type):
        """The types that the file would have to import to write this one."""
        name = type[0]
        known = not isinstance(name, Binding) or is_formal(type) or self.module.types.get(name.name) is name
        return [name] * (not known) + [item for part in type[1] for item in self.foreign(part)]

    def missing(self, type):
        """Tell whether the file could not even import a type, because its names are taken or its package isn't declared here."""
        return any(self.brings(item) & self.taken or self.hidden(item) for item in self.foreign(type))

    def hidden(self, item):
        """Whether a declaration is in a package that only another package uses."""
        return item.module.locked and item.module.locked not in self.program.locks(self.base).visible()

    def clean(self, text):
        """Take the names that only this tool uses out of a message."""
        text = self.place.sub("", text)
        for name, formal in self.opaque.items():
            text = re.sub(rf"\b{name}\b", formal.name, text)
        text = re.sub(rf"\b{self.any}\d+p\b", "_", text)
        # Advice about a call can quote the stand-in of a hole.
        return re.split(r"(?:\. Use a block here)?\. Write let ", text)[0] if self.any in text else text

    # Compiling

    def callers(self, numbers):
        """The compiler skips a generic function until something calls it. Call each one with types that support nothing, or
        with numbers that the file does not use."""
        owners = {hole.owner.key: hole.owner for hole in self.holes if hole.owner.formals}
        formals = [formal for owner in owners.values() for formal in owner.formals]
        source, head = self.module.source, ""
        if numbers:
            names = [name for name in ("i16", "u16", "i8", "i32", "u32", "u64", "i64", "u8") if name.encode() not in source]
            if len(names) < len(formals):
                return False
        else:
            names = [f"{self.any}{index}t" for index in range(len(formals))]
            head = "".join(f"\ntype {name} = {{{name}:usize}}" for name in names)
        self.opaque = dict(zip(names, formals))
        types = {formal: name for name, formal in self.opaque.items()}

        def text(node):
            written, last = [], node.start
            for leaf in self.leaves(node):
                item = self.module.table[leaf.index]
                if isinstance(item, Binding) and item in types:
                    written += [source[last:leaf.start].decode(), types[item]]
                    last = leaf.end
            return "".join(written) + source[last:node.end].decode()
        for number, owner in enumerate(owners.values()):
            groups = owner.node.kids[2].kids
            arguments = [BORROWED.get(group.kind, "") + leaf.text for group in groups for leaf in group.kids[:-1]]
            head += (f"\nfn {self.any}{number}c({','.join(map(text, groups))})->{text(owner.node.kids[3])} = "
                     f"{owner.name}({','.join(arguments)})\n")
        self.head = head
        return True

    def value(self, state, type, literal=False):
        """An expression that can have any type and no effects."""
        if is_callback(type) and (literal or type[0] == "fn" or type[0].node.kind != "static_callback"):
            names = len(type[0].type) if isinstance(type[0], Binding) else len(type[1]) - 1
            used = {leaf.text for leaf in self.module.names}
            free = (name for number in count() for letter in "xyzwuvabcdefghijklmnopqrst" for name in [letter + str(number or "")]
                    if name not in used and name not in self.taken)
            return f"|{' '.join(next(free) for _ in range(names))}| {self.any}()"
        if type[0] == "Unit":
            return "()"
        if self.missing(type):
            return f"{self.any}()"
        if type[0] == "Result" and type[1][0] != ("Unit", ()):
            # A type parameter cannot be a result that owns something.
            return f"{self.any}r[{','.join(self.spell(part, state) for part in type[1])}]()"
        return f"{self.any}[{self.spell(type, state)}]()"

    def stand(self, state, index):
        """What to write in a hole for now, with a local for its function, and code for the end of the file."""
        hole, type, form = self.holes[index], state.types[index], state.forms[index]
        if state.texts[index]:
            return state.texts[index], "", ""
        if form == "value" and hole.kind == "value":
            return self.value(state, type), "", ""
        name = f"{self.any}{index}m"
        if is_callback(type) and isinstance(type[0], Binding):
            known, item = dict(zip(type[0].formals, type[1])), type[0]
            given = ",".join(f"{self.any}{number}a:{self.spell(fill(part, known), state)}" for number, part in enumerate(item.type))
            result, effects = fill(item.result, known), declared_effects(item)
            effects = "" if effects is None else f"!{{{','.join(effects)}}}"
            return name, "", f"fn {name}({given})->{self.spell(result, state)} {effects} = {self.value(state, result)}\n"
        local = f"let {'mut ' * (hole.kind == 'mut')}{name}={self.value(state, type)}\n"
        return f"move({name})" if form == "move" and hole.kind == "value" else name, local, ""

    def check(self, state):
        """Return the compiler's error, or None. Its place is one in the file, or the number of a hole."""
        rows = [self.stand(state, index) for index in range(len(self.holes))]
        edits = [(hole.leaf.start, hole.leaf.end, row[0], index) for index, (hole, row) in enumerate(zip(self.holes, rows))]
        foreign = dict.fromkeys(item for type in state.types if not self.missing(type) for item in self.foreign(type))
        uses = "".join(f"\nuse {self.sources[item.module.path]}.{{{item.name}}}" for item in foreign)
        edits.append((self.top, self.top, uses + self.head, None))
        for body in {hole.owner.key: hole.owner.node.kids[-1] for hole in self.holes}.values():
            locals = "".join(row[1] for hole, row in zip(self.holes, rows) if hole.owner.node.kids[-1] is body)
            if locals and body.kind == "block":
                edits.append((body.start + 1, body.start + 1, locals, None))
            elif locals:
                edits += [(body.start, body.start, "{ " + locals, None), (body.end, body.end, "\n}", None)]
        source, written, last, size, moved = self.module.source, [], 0, 0, []
        for first, end, text, index in sorted(edits, key=lambda edit: edit[:2]):
            written += [source[last:first], text.encode()]
            size += first - last
            moved.append((size, size + len(written[-1]), first, end, index))
            size, last = moved[-1][1], end
        tail = f"\nfn {self.any}[T]()->T = {self.any}[T]()\nfn {self.any}r[A,B]()->Result[A,B] = {self.any}r[A,B]()\n" \
            f"type {self.any}y = {{{self.any}y:usize}}\nfn {self.any}s[T](x:{self.any}y)->T = {self.any}[T]()\n"
        tail += "".join(row[2] for row in rows) + ("" if self.module.has_main else "fn main()->Unit = ()\n")
        probes = sorted(set(re.findall(rf"\b{self.any}\d+p\b", "".join(map("".join, rows)))))
        tail += "".join(f"type {name} = {{{name}:usize}}\n" for name in probes)
        text = b"".join(written) + source[last:] + tail.encode()
        if text not in self.cache:
            result = subprocess.run(self.command, input=text, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=False)
            self.cache[text] = result.stderr if result.returncode else None
        if self.cache[text] is None:
            return None
        try:
            error = json.loads(self.cache[text])
        except ValueError:
            raise Problem("unsupported", self.cache[text].decode(errors="replace").strip() or "the compiler stopped") from None

        def back(row):
            """Where this was in the file, and in which hole."""
            row["module"] = self.paths.get(plain(os.path.realpath(row["file"]))) if "file" in row else self.module
            row["hole"], place = None, row["start"]
            for first, end, start, after, index in moved if row["module"] is self.module else ():
                if first <= place < end:
                    row["hole"], row["start"] = index, start
                    break
                if place >= end:
                    row["start"] = place - end + after
            if row["module"]:
                row["start"] = min(row["start"], len(row["module"].source))
            return row
        error["message"] = MESSAGES.get(error["message"], error["message"])
        if error["message"] == "missing effect":
            error["message"] += f" {error['expected']}"
        elif error["message"] == "type mismatch":
            error["message"] += ", expected {} but found {}".format(error["expected"], error["actual"])
        for row in error.get("related", ()):
            back(row)
        return back(error)

    # What depends on a hole

    def leaves(self, node):
        """The names in a part of the file."""
        names = self.module.names
        return names[bisect_left(names, node.start, key=lambda leaf: leaf.start):bisect_left(names, node.end, key=lambda leaf: leaf.start)]

    def flow(self, node, top=True):
        """The names in an expression that its type can depend on. A condition or an index has no say in that."""
        kids = node.kids
        if node.kind == "NAME":
            yield node
        elif node.kind in ("branch", "match"):
            kids = kids[1:]
        elif node.kind in ("arm", "block", "scratch", "lambda"):
            kids = kids[-1:]
        elif node.kind in LOGIC and not top:
            kids = []
        elif node.kind in INDEXED and not top:
            kids = kids[:1]
        for kid in kids:
            yield from self.flow(kid, False)

    def touches(self, node, hole, locals):
        return any(leaf is hole.leaf or isinstance(self.module.table[leaf.index], Binding) and self.module.table[leaf.index] in locals
                   for leaf in self.flow(node))

    def reach(self, hole):
        """The locals that get their value or type from a hole."""
        found, size, nodes = set(), -1, list(walk(hole.owner.node.kids[-1]))
        while size != len(found):
            size = len(found)
            for node in nodes:
                source, names = None, []
                if node.kind in BINDS:
                    source, names = node.kids[-1], node.kids[:1]
                elif node.kind == "match":
                    source, names = node.kids[0], [leaf for arm in node.kids[1:] for leaf in arm.kids[1:-1]]
                elif node.kind in ("call", "pipe"):
                    source, names = node, [leaf for kid in node.kids if kid.kind == "lambda" for leaf in kid.kids[:-1]]
                if names and self.touches(source, hole, found):
                    # A lambda without parameters starts with || instead of names.
                    found |= {self.module.table[leaf.index] for leaf in names if leaf.kind == "NAME"}
        return found

    def related(self, error):
        """The holes that an error can come from, because its statement uses them or something that depends on them."""
        if error["hole"] is not None:
            return [error["hole"]]
        module, place = error["module"], error["start"]
        owner = next((node for node, _ in module.declarations() if node.start <= place < node.end), None) if module else None
        item = owner and module.table[owner.kids[0].index]
        if isinstance(item, Binding) and item.formals and all(hole.owner is not item for hole in self.holes):
            # A generic function can fail because of the types that a call gives it.
            return list(range(len(self.holes)))
        if module is not self.module or not owner:
            return []
        # Look at the statement, or at the condition in it. What an index says does not reach the rest of its statement.
        units, node = [], owner
        while node:
            inner = next((kid for kid in node.kids if kid.start <= place < kid.end), None)
            if not inner and node.kind in ("branch", "match"):
                units.append(node.kids[0])
            elif inner and (node.kind in ("function", "block", "scratch", "loop", "range_loop", "both", "either", "negate")
                            or node.kind in ("branch", "match") and inner is node.kids[0] or inner.kind == "compare"):
                units = [inner]
            elif inner and inner.kind in INDEXED:
                units.append(inner)
            node = inner
        return [index for index, hole in enumerate(self.holes) if any(self.touches(unit, hole, self.reached[index]) for unit in units)]

    def pieces(self, state, index):
        """The type of a hole and of what a match takes out of it, each with the local that has it."""
        hole, type = self.holes[index], state.types[index]
        nodes = sorted(walk(hole.owner.node.kids[-1]), key=lambda node: node.start)
        # The local that starts as the hole, and the ones that start as that.
        locals = []
        for node in nodes:
            leaf = node.kids[-1].kids[0] if node.kind in BINDS and node.kids[-1].kind == "variable" else None
            if leaf and (leaf is hole.leaf or self.module.table[leaf.index] in locals):
                locals.append(self.module.table[node.kids[0].index])
        for local in locals or [None]:
            yield type, local
        for node in nodes:
            subject = node.kids[0].kids[0] if node.kind == "match" and node.kids[0].kind == "variable" else None
            if not subject or subject is not hole.leaf and self.module.table[subject.index] not in locals:
                continue
            for arm in node.kids[1:]:
                label = arm.kids[0].kids[0] if arm.kids[0].kids else arm.kids[0]
                item, piece = self.module.table[label.index], None
                if type[0] == "Result" and label.text in ("Ok", "Err"):
                    piece = type[1][label.text == "Err"]
                elif isinstance(item, Binding) and item.kind == "variant" and type[0] is item.owner and item.type:
                    piece = fill(item.type, dict(zip(item.owner.formals, type[1])))
                for leaf in arm.kids[1:-1] if piece else ():
                    yield piece, self.module.table[leaf.index]

    # Finding the types

    def literal(self, error):
        """Tell whether an error is about a number in the source, and whether that is negative."""
        found = error["module"] and re.match(rb"(-?)\s*\d", error["module"].source[error["start"]:])
        return found and (found[1] or b"+")

    def learn(self, state, error):
        """Fill in a part of a type from what the compiler wanted instead. Tell if that worked."""
        near, place, close, message = error["hole"], (error["module"], error["start"]), self.related(error), error["message"]
        order = sorted(range(len(self.holes)), key=lambda index: (index != near, index not in close))
        names = [part[0] for index in order for part in parts(state.types[index]) if self.unknown(part)]
        if message == "integer literal out of range":
            # A negative number does not fit in the usize that stands for any number.
            name = next((name for name in names if state.numbers.get(name) == "usize"), None)
            if name:
                state.numbers[name] = "i64"
            return bool(name)
        # A result that nobody uses is a mismatch with Unit in words of its own.
        unused = (error.get("code"), error.get("expected")) == ("type_mismatch", "Unit")
        if "type mismatch" not in message and not unused or not error.get("expected") or not error.get("actual"):
            return False
        sides = self.parse(error["expected"]), self.parse(error["actual"])
        pairs = list(differ(*sides))
        pairs += [pair[::-1] for pair in pairs]
        for one, other in pairs:
            if not self.unknown(one) or one in parts(other):
                continue
            if other in (USIZE, ("i64", ())) and (self.literal(error) or other[0] in state.numbers.values()):
                # This can be a literal, or the stand-in for another number that is not known yet.
                other = self.fresh(state, other[0])
            # What comes from a guess is one too.
            assumed = any(guess and (index == near and type != one or other in parts(type))
                          for index, (type, guess) in enumerate(zip(state.types, state.assumed))) \
                and (near is None or self.holes[near].type != other)
            state.bind(one[0], self.intake(state, other), place, near, assumed)
            return True
        for one, other in pairs:
            if one[0] not in ("usize", "i64") or other[0] not in NUMBERS and not is_formal(other):
                continue
            for name in dict.fromkeys(name for name in names if state.numbers.get(name) == one[0]):
                if other[0] == "i64" and self.literal(error) == b"-":
                    state.numbers[name] = "i64"
                    return True
                # Several numbers can be in the way. The right one gets rid of this error.
                trial = state.copy()
                trial.bind(name, other, place, near)
                again = self.check(trial)
                if not again or (again["module"], again["start"], again["message"]) != (*place, message):
                    state.bind(name, other, place, near)
                    return True
            # A literal can also be a part of a type that another line decided.
            index = next((index for index in order if state.uses[index] and index not in state.swapped
                          and one in parts(state.types[index])), None)
            if index is not None:
                state.swapped |= {index}
                whole = next((pair for pair in (sides, sides[::-1])
                              if pair[0] in parts(state.types[index]) and (one, other) in differ(*pair)), (one, other))
                state.types[index] = self.swap(state.types[index], *whole)
                return True
        return False

    def swap(self, type, one, other):
        return other if type == one else (type[0], tuple(self.swap(part, one, other) for part in type[1]))

    def guesses(self, state, index):
        """What a hole could be, from what its function does with it, with the line that says so and whether others are as likely."""
        hole, body = self.holes[index], list(walk(self.holes[index].owner.node.kids[-1]))
        if not any(self.unknown(part) and part[0] not in state.numbers for part in parts(state.types[index])):
            return
        for type, place in [(hole.type, None), *hole.hints]:
            if type:
                yield state.types[index], type, place, False
        for piece, local in self.pieces(state, index):
            if not self.unknown(piece) or piece[0] in state.numbers:
                continue
            fields, found = set(hole.fields) if piece is state.types[index] else set(), []
            for node in body if local else ():
                head = node.kids[0] if node.kids else None
                head = head.kids[0] if head and head.kind in ("variable", "borrow_mut") else head
                if not head or head.kind != "NAME" or self.module.table[head.index] is not local:
                    continue
                if node.kind in ("field", "project"):
                    fields.add(node.kids[1].text)
                elif node.kind == "method":
                    found += [("Vec", (None,)), ("ByteVec", ())]
                elif node.kind in ("length", "index", "slot_index", "slice"):
                    found += [("Vec", (None,)), BYTES]
                elif node.kind == "call":
                    found += [(item, (None,) * len(item.formals)) for item in self.module.types.values()
                              if item.kind == "callback type" and len(item.type) == len(node.kids) - 1]
            found = list(dict.fromkeys(found + self.records(fields)))
            for type in found:
                yield piece, type, None, len(found) > 1
        # Something in scope can have the type, or something that a function returns.
        results = [item.result for item in self.module.values.values() if item.kind == "function" and item.result and not item.formals]
        for type in dict.fromkeys([item.type for item in reversed(hole.names.values())] + results[:CALLS]):
            if type and could(type, self.known(state, state.types[index])) and type[0] not in ("number", "plain", "Unit"):
                yield state.types[index], type, None, True

    def records(self, fields):
        """The records that have these fields, among the ones that the file can name or get from a function."""
        results = [item.result for item in self.module.values.values() if item.kind == "function" and item.result]
        found = [*self.module.types.values(), *(part[0] for result in results for part in (result, *result[1])
                                                if part and isinstance(part[0], Binding))]
        return [(item, (None,) * len(item.formals)) for item in dict.fromkeys(found)
                if item.kind == "record" and fields and fields <= {field.name for field in item.members}]

    def options(self, state, error):
        """What else to try when an error does not name a type. Each one is a new state."""
        for index in self.related(error):
            hole, type = self.holes[index], state.types[index]
            if state.texts[index]:
                continue
            named = error["hole"] == index and error["message"] in ("expected a named callback", "expected a named visitor function")
            for piece, guess, place, assumed in self.guesses(state, index):
                if named and not is_callback(guess):
                    continue
                other, new = state.copy(), False
                for one, wanted in differ(piece, self.intake(other, guess)):
                    if self.unknown(one) and (not self.unknown(wanted) or wanted[0] in other.numbers and one[0] not in other.numbers):
                        other.bind(one[0], wanted, None if place is None else (self.module, place), None, assumed)
                        new = True
                if new:
                    yield other
            forms = ["value", "move", "name"]
            for form in forms[forms.index(state.forms[index]) + 1:] if error["hole"] == index and hole.kind == "value" else ():
                other = state.copy()
                other.forms[index] = form
                yield other
            for name, item in self.module.values.items() if named else ():
                # The name of a function shows the type.
                if item.kind == "function" and item.result and not item.formals and name != "main":
                    other = state.copy()
                    other.texts[index], other.assumed[index] = name, True
                    other.types[index] = "fn", (*(member.type for member in item.members), item.result)
                    yield other
            # The file can call a function for a type that it cannot import, or already have something with that type.
            known = self.known(state, type)
            for name, item in self.module.values.items():
                if item.kind == "function" and item.result and not item.formals and name != "main" and hole.kind == "value" \
                        and self.missing(item.result) and could(item.result, known):
                    for _, call, _, _ in self.calls(name, item, hole, item.result):
                        yield self.given(state, index, call, item.result)
            for name, item in reversed(hole.names.items()) if error["hole"] == index or self.missing(type) else ():
                if could(item.type, known):
                    yield self.given(state, index, name, item.type)

    def given(self, state, index, text, type):
        """A state with a certain text in a hole, and with what its type says about the other holes."""
        other = state.copy()
        for one, wanted in differ(state.types[index], self.intake(other, type)) if type else ():
            for one, wanted in ((one, wanted), (wanted, one)):
                if self.unknown(one):
                    other.bind(one[0], wanted, None, None, True)
                    break
        other.texts[index] = text
        return other

    def follow(self, state):
        """Learn from one error after the other. Return the first one that says nothing new."""
        while error := self.check(state):
            if not self.learn(state, error):
                return error
        return None

    def certain(self, error):
        """Tell whether something else than a hole has to change to get rid of an error."""
        if error["hole"] is not None or not error["message"].startswith(CERTAIN):
            return False
        # A local that starts as a hole can be called if it is a function.
        leaf = next((leaf for leaf in self.module.names if leaf.start == error["start"]), None) if error["module"] is self.module else None
        return not (error["message"].startswith(("unknown function", "wrong number")) and leaf
                    and any(self.module.table[leaf.index] in reached for reached in self.reached))

    def search(self, state):
        """Follow the compiler's errors to a state that compiles. Where they stop helping, try one option after the other."""
        error = self.follow(state)
        if not error:
            return state
        # The first error says the most, unless a guess leads to one that no hole can cause.
        certain = self.certain(error)
        if not self.stuck or (certain or not self.related(error)) and not self.certain(self.stuck[1]) and self.related(self.stuck[1]):
            self.stuck = state, error
        key = tuple(self.known(state, type) for type in state.types), tuple(state.forms), tuple(state.texts)
        if key in self.seen or certain:
            return None
        self.seen.add(key)
        for option in self.options(state, error):
            self.budget -= 1
            if self.budget < 0:
                return None
            found = self.search(option)
            if found:
                return found
        return None

    def solve(self):
        """Find a type for every hole."""
        owners = {hole.owner.key: hole.owner for hole in self.holes if hole.owner.formals}
        failed = None
        for numbers in (False, True) if owners else ():
            if self.callers(numbers):
                state = self.start()
                if state:
                    return self.classify(state)
                failed = self.stuck
        # The function can need more than any of these types support. Only its own callers can tell.
        self.head, self.opaque, opaque = "", {}, self.opaque
        state = self.start()
        if not state:
            raise self.explain(*self.stuck)
        for owner in owners.values():
            other = state.copy()
            for index, hole in enumerate(self.holes):
                if hole.owner is owner:
                    other.texts[index] = f"{self.any}u"
            if not self.check(other):
                self.opaque = opaque
                raise self.explain(*failed, f"nothing calls {owner.name} with a known type yet, and it does not work with every type")
        return self.classify(state)

    def start(self):
        self.budget, self.stuck, self.classes, self.seen = 20 + 20 * len(self.holes), None, {}, set()
        state = State([self.fresh() for _ in self.holes], {})
        for index, hole in enumerate(self.holes):
            state.forms[index] = "value" if hole.kind == "value" else "name"
        return self.search(state)

    def explain(self, state, error, reason=None):
        """Say what to fix. A hole is only to blame if its type is not certain, and if the line that fails depends on it."""
        message = self.clean(error["message"])
        if self.module.standard and message.startswith(("private operation", "cannot redefine")):
            return Problem("unsupported", "this file of the standard library only compiles as an import", self.module, 0, 0)
        certain = self.certain(error)
        reason = None if certain else reason
        open = [index for index in self.related(error) if error["hole"] == index or state.uses[index] or state.assumed[index]
                or any(map(self.unknown, parts(state.types[index])))]
        module, place = error["module"], error["start"]
        if reason or certain or not open:
            return Problem("does_not_compile", f"{reason or 'fix this first'}: {message}", module, place, place)
        leaf = self.holes[open[0]].leaf
        line = module.position(place)[0] if module is self.module else None
        line = f" because of line {line}" if line and line != module.position(leaf.start)[0] else ""
        return Problem("does_not_compile", f"cannot tell what fits here{line}: {message}", self.module, leaf.start, leaf.end)

    def classify(self, state):
        """Find out which numbers can have another type, and which ones only together."""
        state.swapped = frozenset(range(len(self.holes)))
        for index, hole in enumerate(self.holes):
            # The compiler may only want this type because a literal next to the hole has it by default.
            type = state.types[index]
            for part in {*parts(type)} & {USIZE, ("i64", ())} if type != hole.type and not state.assumed[index] else ():
                state.types[index] = self.swap(state.types[index], part, self.fresh(state, part[0]))
        for name in {part[0]: None for type in state.types for part in parts(type) if part[0] in state.numbers}:
            works, number = [], state.numbers.get(name)
            for other in OTHERS if number else ():
                if other == number or other in self.opaque or works and works[-1] != "f64":
                    continue
                trial = state.copy()
                trial.bind(name, (other, ()))
                if self.follow(trial):
                    continue
                works.append(other)
                if other != "f64":
                    # Whatever had to change along with it is the same number.
                    for old, new in zip(state.types, trial.types):
                        for one, wanted in list(differ(old, new)):
                            if one[0] in state.numbers and one[0] != name and wanted == (other, ()):
                                state.bind(one[0], (name, ()))
            if works:
                self.classes[name] = NUMBER if works[0] == "f64" else INTEGER
            elif number:
                state.bind(name, (number, ()), hole=-1)
        for index, hole in enumerate(self.holes):
            # An argument like a lambda causes no error that says what it has to return.
            trial = state.copy()
            for one, wanted in differ(state.types[index], self.intake(trial, hole.type)) if hole.type else ():
                if self.unknown(one) and one[0] not in state.numbers and not self.unknown(wanted):
                    trial.bind(one[0], wanted, hole=index)
            if trial.types != state.types and not self.check(trial):
                state = trial
        # Something in the file stands in some holes. It shows the type if nothing else did.
        for index, text in enumerate(state.texts):
            if text and self.unknown(state.types[index]) and self.holes[index].kind == "value":
                state.types[index] = self.ask(index, text, state) or state.types[index]
                state.assumed[index] = True
        self.state = state

    # Suggestions

    def candidates(self, index, want):
        """Things to try: what to show, what to compile, what it is and its type. The nearest names come first."""
        hole = self.holes[index]
        names = [(name, item.kind, self.locals.get(item) or item.type) for name, item in reversed(hole.names.items())]
        for name, kind, type in names:
            yield name, name, kind, self.linked.get(hole.names[name], type)
        near, far = [], []
        for name, _, type in names:
            for steps, row in self.places(name, name, type, "", hole.kind == "value"):
                if could(row[3], want):
                    (near if steps in ("field", "element", "elementfield") else far).append(row)
        # Of the places further inside, only the closest ones come before constructors and calls.
        far.sort(key=lambda row: len(STEP.findall(row[0])))
        self.left = len(far[PLACES:]) if not self.every else 0
        yield from near + far[:CLOSEST]
        if hole.kind == "value":
            yield from self.values(index, want, names)
        yield from far[CLOSEST:len(far) - self.left]

    def values(self, index, want, names):
        """Constructors, lambdas and calls."""
        hole, state = self.holes[index], self.state
        stand = f"{self.any}()"
        for name in ("true", "false") if want[0] == "Bool" else ():
            yield name, name, "value", want
        for name, part in zip(("Ok", "Err"), want[1]) if want[0] == "Result" else ():
            blank = part != ("Unit", ())
            yield (f"{name}(_)", f"{name}({stand})", "variant", None) if blank else (f"{name}()", f"{name}()", "variant", None)
        if want[0] == "ByteVec":
            yield "byte_vec()", "byte_vec()", "empty vector", None
        if want[0] == "Vec" and all(part[0] in state.numbers for part in parts(state.types[index]) if self.unknown(part)):
            text = f"{self.spell(state.types[index], state)}()"
            yield text, text, "empty vector", None
        if is_callback(want):
            text = self.value(state, state.types[index], True)
            yield text.replace(stand, "_"), text, "lambda", None
        for name, kind, type in names:
            if is_callback(type):
                result = fill(type[0].result, dict(zip(type[0].formals, type[1]))) if isinstance(type[0], Binding) else type[1][-1]
                blanks = len(type[0].type) if isinstance(type[0], Binding) else len(type[1]) - 1
                if could(result, want):
                    yield f"{name}({','.join('_' * blanks)})", f"{name}({','.join([stand] * blanks)})", kind, None
        calls, types = [], {type for _, _, type in names if type and isinstance(type[0], Binding)}
        common = Counter(item.key for item in self.module.table if isinstance(item, Binding) and item.kind == "function")
        type = state.types[index]
        given = f"[{','.join(self.spell(part, state) for part in type[1])}]" if type[1] and not self.missing(type) else ""
        for name, item in {**self.module.types, **self.module.values}.items():
            if item.kind == "record" and want[0] is item or item.kind == "variant" and want[0] is item.owner:
                blanks = len(item.members) if item.kind == "record" else 1 if item.type else 0
                # Without a type around it, a generic constructor only works if it says its own.
                members = item.members if item.kind == "record" else [item] * blanks
                yield from self.written(name, given, ["_"] * blanks, [stand] * blanks, item, want[0].formals, members)
            elif item.kind == "function" and name != "main":
                if is_callback(want):
                    wanted = want[0].type if isinstance(want[0], Binding) else want[1][:-1]
                    known = dict(zip(want[0].formals, want[1])) if isinstance(want[0], Binding) else {}
                    if len(item.members) == len(wanted) and all(could(member.type, fill(type, known))
                                                                for member, type in zip(item.members, wanted)):
                        yield name, name, "function", None
                if could(item.result, want):
                    # The likeliest calls take a record or union from here, or are common in this file. Calls that can return
                    # anything come late, and so does recursion.
                    fed = any(member.type in types for member in item.members)
                    calls.append((item is hole.owner, bool(item.result and is_formal(item.result)), not fed, -common[item.key],
                                  len(calls), name, item))
        calls.sort(key=lambda call: call[:5])
        extra = len(calls[CALLS:]) if not self.every else 0
        self.left += extra
        for *_, name, item in calls[:len(calls) - extra]:
            yield from self.calls(name, item, hole, want)

    def places(self, shown, tried, type, steps, elements):
        """Every place inside a value, with the kinds of the steps that lead to it. It is at most DEEP steps away."""
        inside = []
        if type and isinstance(type[0], Binding) and type[0].kind == "record":
            known = dict(zip(type[0].formals, type[1]))
            inside = [("field", f".{field.name}", f".{field.name}", fill(field.type, known)) for field in type[0].members]
        elif type and type[0] in SIZED:
            inside = [("length", ".len", ".len", USIZE)]
        if elements and element(type):
            inside.append(("element", "[_]", "[0]", element(type)))
        for kind, text, call, part in inside:
            yield steps + kind.replace("length", "field"), (shown + text, tried + call, kind, part)
            if len(STEP.findall(shown)) < DEEP - 1:
                yield from self.places(shown + text, tried + call, part, steps + kind, elements)

    def fields(self, shown, tried, type, want):
        """The fields that a call could borrow."""
        for steps, row in self.places(shown, tried, type, "", False):
            if steps == "field" and could(row[3], want):
                yield row

    def calls(self, name, item, hole, want):
        """A call with a stand-in for each argument. Where the function borrows one, try the locals that could fit."""
        members, known = iter(item.members), {}
        learn(item.result, want, known)
        rows = [([], [], known)]
        for group in item.node.kids[2 if item.formals else 1].kids:
            for _ in group.kids[:-1]:
                pattern, longer = next(members).type, []
                for shown, tried, known in rows:
                    type, names = fill(pattern, known), []
                    for other, binding in reversed(hole.names.items()) if group.kind in BORROWED else ():
                        text, have = BORROWED[group.kind] + other, self.locals.get(binding) or binding.type
                        if have and could(have, type) and (binding.mutable and text not in tried or not BORROWED[group.kind]):
                            names.append((text, text, {**known}))
                            learn(pattern, have, names[-1][2])
                    # A field can also be borrowed, if there is nothing better.
                    for other, binding in reversed(hole.names.items()) if type and group.kind in BORROWED and not names else ():
                        have = self.locals.get(binding) or binding.type
                        if have and isinstance(have[0], Binding) and (binding.mutable or not BORROWED[group.kind]):
                            for text, _, _, inner in self.fields(BORROWED[group.kind] + other, "", have, type):
                                names.append((text, text, {**known}))
                                learn(pattern, inner, names[-1][2])
                    if group.kind not in BORROWED or group.kind == "shared" or type == BYTES and not names:
                        names[3:] = [("_", self.value(self.state, type, True) if is_callback(type) else f"{self.any}()", known)]
                    longer += [([*shown, text], [*tried, call], more) for text, call, more in names[:4]]
                rows = longer[:9]
        for shown, tried, known in rows:
            for rest in (USIZE, (f"{self.any}y", ())) if any(not known.get(formal) for formal in item.formals) else (None,):
                types = [known.get(formal) or rest for formal in item.formals]
                # The compiler can work out a type from the arguments, even one that the file does not import.
                told = types and all(map(self.whole, types)) and not any(map(self.foreign, types))
                given = f"[{','.join(self.spell(type, self.state) for type in types)}]" if told else ""
                yield from self.written(name, given, shown, tried, item, item.formals, item.members)

    def written(self, name, given, shown, tried, item, formals, members):
        """A call as a person would write it. It only has to say its types if no argument shows them and nothing around it does."""
        if formals and not {part[0] for member in members for part in parts(member.type)}.issuperset(formals):
            bare = item.kind == "variant" and not shown
            yield name if bare else f"{name}({','.join(shown)})", name if bare else f"{name}({','.join(tried)})", item.kind, None
            if given and f"{self.any}y" not in given:
                yield self.clean(f"{name}{given}({','.join(shown)})"), f"{name}{given}({','.join(tried)})", item.kind, None
        elif item.kind == "variant" and not shown:
            yield name, name, item.kind, None
        else:
            yield f"{name}({','.join(shown)})", f"{name}{given}({','.join(tried)})", item.kind, None

    def whole(self, type):
        """The type if all of it is known."""
        return type if type and None not in map(self.whole, type[1]) and not self.missing(type) else None

    def fit(self, index, text, type):
        """Try a text in one hole. If other holes share a part of its type, they follow."""
        state = self.given(self.state, index, text, type)
        return self.check(state)

    def ask(self, index, name, state):
        """The type of a local that the resolver could not tell."""
        type = state.types[index]
        for text in (name, f"move({name})"):
            state = state.copy()
            state.texts[index] = f"{self.any}s[{'usize' if self.missing(type) else self.spell(type, state)}]({text})"
            error = self.check(state)
            if error and error["hole"] == index and error.get("expected", "").endswith(f".{self.any}y"):
                return self.parse(error["actual"])
        return None

    def fits(self, index):
        """Compile every candidate in one hole. Also explain why a local of the right type cannot go there."""
        hole, state, found, blocked = self.holes[index], self.state, {}, []
        self.left, self.linked = 0, {}
        self.number = next((state.numbers[part[0]] for part in parts(state.types[index]) if part[0] in state.numbers), "usize")
        for other in range(len(self.holes)):
            for piece, local in self.pieces(state, other):
                if local:
                    self.linked[local] = piece
        for name, item in hole.names.items():
            if hole.kind == "value" and item not in self.linked and (item.type is None or item.type[0] in ("number", "plain")):
                item.type = self.ask(index, name, state) or item.type
        want = self.known(state, state.types[index])
        self.locals = {local: self.known(state, type) for local, type in self.linked.items()}
        if want is None:
            return [], []
        rows = list(self.candidates(index, want))
        with ThreadPoolExecutor(2) as pool:
            errors = list(pool.map(lambda row: self.fit(index, row[1], row[3]), rows))
        for (text, _, kind, type), error in zip(rows, errors):
            if not error:
                head, bracket, rest = text.partition("[")
                if not bracket or kind not in ("variant", "function") or not {head, f"{head}({rest.rpartition('](')[2]}"} & {*found}:
                    found.setdefault(text, {"text": text, "kind": kind, **self.signature(text, kind)})
            elif text in hole.names and hole.kind == "value" and "move" in error["message"]:
                again = self.fit(index, f"move({text})", type)
                if again:
                    error = again
                else:
                    found[f"move({text})"] = {"text": f"move({text})", "kind": kind}
                    continue
            if error and text in hole.names and same(type and self.known(state, type), want):
                blocked.append({"text": text, "message": self.clean(error["message"]), "related": [
                    {"message": row["message"], **self.where(row["start"], row["module"])} for row in error.get("related", ())
                    if row["module"]]})
        return list(found.values()), blocked

    def signature(self, text, kind):
        """What a call takes and returns, as its declaration says it."""
        name = re.match(r"\w*", text)[0]
        item = {"function": self.module.values, "variant": self.module.values, "record": self.module.types}.get(kind, {}).get(name)
        if not item or text == name:
            return {}
        if kind == "function":
            source, result = self.program.modules[item.module.path].source, item.node.kids[3 if item.formals else 2]
            head = QUOTED.sub(b"", source[item.node.kids[0].start:result.end])
            return {"signature": " ".join(head.decode(errors="replace").split())}
        members = [f"{member.name}:{self.spell(member.type)}" for member in item.members] if kind == "record" else [self.spell(item.type)]
        return {"signature": f"{name}({','.join(members)})"}

    def where(self, offset, module=None):
        module = module or self.module
        line, column = module.position(offset)
        return {"file": module.path, "line": line, "column": column, "start": offset}

    def lent(self, hole):
        """Tell whether a hole stands for a place that a call borrows as a writable slice."""
        for node in walk(hole.owner.node.kids[-1]):
            if node.kind not in ("call", "pipe"):
                continue
            piped = node.kind == "pipe"
            head, given = node.kids[piped], [*node.kids[:piped], *node.kids[1 + piped:]]
            item = self.module.table[(head.kids[0] if head.kids else head).index]
            if isinstance(item, Binding) and item.kind == "function":
                groups = item.node.kids[2 if item.formals else 1].kids
                # The compiler can add self in front.
                modes = [group.kind for group in groups for _ in group.kids[:-1]][-len(given):]
                if any(mode == "exclusive_slice" and part.kind == "borrow_mut" and part.kids[0] is hole.leaf
                       for mode, part in zip(modes, given)):
                    return True
        return False

    def describe(self, index):
        hole, state = self.holes[index], self.state
        found, blocked = self.fits(index)
        type, use = state.types[index], state.uses[index]
        used = {leaf.text for leaf in self.module.names} | {*self.module.types, *self.module.values}
        foreign = {item.name: self.sources[item.module.path] for item in self.foreign(type) if not self.brings(item) & used and not self.hidden(item)}
        type = self.known(state, type)
        return {**self.where(hole.leaf.start), "end": hole.leaf.end, "function": hole.owner.name,
                "type": type and (f"mut [{self.spell(element(type))}]" if self.lent(hole) else self.spell(type)),
                "assumed": state.assumed[index], "use": type and use and self.where(use[1], use[0]), "effects": hole.effects,
                "fits": found, "blocked": blocked, "unchecked": self.left,
                "imports": [{"name": name, "from": place} for name, place in foreign.items()],
                "names": [{"name": name, "kind": item.kind, "type": known and not self.unknown(known) and self.spell(known) or None}
                          for name, item in hole.names.items() for known in [self.locals.get(item) or item.type]]}


def holes(args):
    program, file = start(args)
    module = program.find(file)
    program.resolve()
    for leaf in module.names:
        hole = module.holes.get(leaf.index)
        if hole and hole.logic:
            raise Problem("unsupported", "a hole in a contract cannot be checked", module, leaf.start, leaf.end)
        if hole.kind == "place" if hole else leaf.text == "_" == module.table[leaf.index]:
            raise Problem("unsupported", "put _ in place of the whole expression", module, leaf.start, leaf.end)
    finder = Finder(program, module, args.all)
    if finder.holes:
        finder.solve()
    return {"version": 1, "file": module.path, "holes": [finder.describe(index) for index in range(len(finder.holes))]}


def report(result):
    if not result["holes"]:
        print(f"{shown(result['file'])}: there is no _ to fill")
    for row in result["holes"]:
        note, use = "", row["use"]
        if use and (use["file"], use["line"]) != (row["file"], row["line"]):
            note = ", because of " + (f"line {use['line']}" if use["file"] == row["file"] else f"{shown(use['file'])}:{use['line']}")
        print(f"{shown(row['file'])}:{row['line']}:{row['column']}: {row['type'] or 'any type'} in {row['function']}{note}"
              f"{', or another type' if row['assumed'] else ''}")
        width = max((len(item["text"]) for item in row["fits"][:SHOWN]), default=0)
        for item in row["fits"][:SHOWN]:
            signature = f"  {item['signature']}" if "signature" in item else ""
            print(f"  {item['text']:{width}}  {item['kind']:{8 if signature else 0}}{signature}")
        if row["type"] and not row["fits"]:
            print("  no name here fits")
        if len(row["fits"]) > SHOWN:
            print(f"  {len(row['fits']) - SHOWN} more with --json")
        if row["unchecked"]:
            print(f"  {row['unchecked']} other places and calls have this type and were not tried. Add --all to try them")
        for item in row["blocked"]:
            print(f"  not {item['text']}: {item['message']}" + "".join(f"\n    line {other['line']}: {other['message']}"
                                                                     for other in item["related"]))
        for item in row["imports"]:
            print(f"  To write this type, import {item['from']}.{{{item['name']}}}")
        if row["effects"] is not None:
            print(f"  Effects allowed: {', '.join(row['effects']) or 'none'}")
    sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(prog="slop holes", description=__doc__)
    parser.add_argument("file", metavar="FILE", help="a file with _ where an expression is missing")
    parser.add_argument("--root", metavar="DIR", help="the folder where imports start")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to check against")
    parser.add_argument("--all", action="store_true", help="try every function with the right result, however many there are")
    parser.add_argument("--json", action="store_true", help="print one JSON object, or the error as JSON")
    args = parser.parse_args()
    # Trees and bindings point at each other until the end, so looking for garbage only takes time.
    gc.disable()
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        if sys.stdout is None:
            raise Problem("usage", "standard output must be open")
        result = holes(args)
    except Problem as problem:
        complain(args, problem, "holes")
        return 2 if problem.code == "usage" else 1
    except OSError as error:
        reason = error.strerror or str(error)
        complain(args, Problem("usage", f"{shown(error.filename)}: {reason}" if error.filename else reason), "holes")
        return 2
    if (status := deliver("holes", args, result, report)) is not None:
        return status
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
