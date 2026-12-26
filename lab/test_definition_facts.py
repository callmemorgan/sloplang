"""Is every fact that a definition adds to a proof true for the function itself?

A proof may only use what holds for the real function. So collect the facts of many proofs, pick random
values for every name in them, run the real body for each call and evaluate the facts. A cell outside the
domain gets any value of its type. A new kind of fact needs a program that uses it.
"""

import random
from collections import Counter
from unittest.mock import patch
import unittest

from lab import certificates, definitions, evaluate, test_definitions as programs, verified
from lab.focus_proof import Failure


ROUNDS = 30
WIDE = 40  # Longer lists take too long to run again and again.
NUMBERS = (0, 0, 1, 1, 2, 3, 4, 5, 6, 12, -1, 300)
CELLS = (0, 1, 1, 2, 3, 9, 40, 41, 92, 255, 300, -1, -5)


class TooLong(Exception):
    pass


class World:
    """One random value for each unknown of a proof. The table of a definition holds what its body returns."""

    def __init__(self, tables, owners, seed):
        self.tables, self.owners, self.program = tables, owners, tables.check.program
        self.random = random.Random(seed)
        self.names, self.arrays, self.cells = {}, {}, {}

    def cell(self, name, i):
        if (name, i) not in self.cells:
            self.cells[name, i] = self.call(name, i) if name in self.owners else self.item(name, i)
        return self.cells[name, i]

    def item(self, name, i):
        lo, hi = self.program.bounds[self.tables.elements[name]]
        # Contents outside a list never matter, so keep them out of the way.
        return max(lo, min(hi, self.random.choice((*CELLS, lo, hi)))) if -3 <= i <= 2*WIDE else 0

    def call(self, name, i):
        """Take the arguments out of the index again and run the body with them."""
        d, given = self.owners[name]
        bounds, fn = self.program.bounds, d.fn
        types = {name: "usize" if name in d.slices else ty for name, ty, _ in fn.params}
        order = sorted((name for name in types if name not in d.slices or name == d.count or name in d.sized),
                       key=lambda name: name != d.count)
        parts = {}
        for name in order[:0:-1]:
            lo, hi = bounds.get(types[name], (0, 1))
            parts[name], i = i % (hi-lo+1)+lo, i // (hi-lo+1)
        if order:
            parts[order[0]] = i
        if any(types[name] == "usize" and value > WIDE for name, value in parts.items()):
            raise TooLong
        # The index leaves out a length that cannot matter. Then every length has to give the same value.
        sizes = range(WIDE+1) if any(name not in parts for name in d.slices) else (0,)
        found = {self.run({name: parts.get(name, size) for name in types}, d, given) for size in sizes}-{None}
        if len(found) > 1:
            raise AssertionError(f"{fn.name} depends on a length that its table leaves out")
        lo, hi = bounds.get(fn.result, (0, 1))
        return found.pop() if found else max(lo, min(hi, self.random.choice(CELLS)))

    def run(self, arguments, d, given):
        """The value for these numbers and list lengths, or None outside the domain."""
        for name, ty, _ in d.fn.params:
            if name in d.slices:
                arguments[name] = self.contents(given[name], arguments[name], "u8" if ty == "Bytes" else ty)
            elif ty == "Bool":
                arguments[name] = bool(arguments[name])
        if None in arguments.values() or not evaluate.admits(self.program, d.fn, arguments):
            return None
        return int(evaluate.meaning(self.program, d.fn, arguments))

    def contents(self, view, size, element):
        start, (lo, hi) = self.value(view.start), self.program.bounds[element]
        cells = [self.at(view.data, start+k, {}) for k in range(size)]
        if size < 0 or not all(lo <= cell <= hi for cell in cells):
            return None
        return {"len": size, "default": 0, "items": [[k, cell] for k, cell in enumerate(cells) if cell]}

    def value(self, term, bound=None):
        bound = bound or {}
        op, args = term.op, term.args
        if op in ("int", "bool"):
            return args[0]
        if op in ("Int", "Bool"):
            if args[0] in bound:
                return bound[args[0]]
            if args[0] in self.tables.starts:
                return 0
            if args[0] not in self.names:
                self.names[args[0]] = self.random.choice(NUMBERS) if op == "Int" else self.random.random() < 0.5
            return self.names[args[0]]
        if op == "read":
            return self.cell(args[0], self.value(args[1], bound))
        if op == "select":
            return self.at(args[0], self.value(args[1], bound), bound)
        if op == "forall":
            return all(self.value(args[1], {**bound, args[0]: x}) for x in range(-2, 9))
        if op == "=>":
            return not self.value(args[0], bound) or self.value(args[1], bound)
        if op in ("and", "or"):
            return (all if op == "and" else any)(self.value(arg, bound) for arg in args)
        if op == "if":
            return self.value(args[1 if self.value(args[0], bound) else 2], bound)
        values = [self.value(arg, bound) for arg in args]
        if op in ("div", "mod", "quot") and values[1] == 0:
            return 0
        return RULES[op](*values)

    def at(self, data, i, bound):
        op, args = data.op, data.args
        if op == "array":
            return self.cell(args[0], i)
        if op == "fill":
            return self.value(args[0], bound)
        if op == "store":
            return self.value(args[2], bound) if self.value(args[1], bound) == i else self.at(args[0], i, bound)
        if op == "array_if":
            return self.at(args[1 if self.value(args[0], bound) else 2], i, bound)
        return self.value(args[1], {**bound, args[0]: i})


RULES = {"not": lambda a: not a, "neg": lambda a: -a, "=": lambda a, b: a == b, "!=": lambda a, b: a != b,
         "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
         "+": lambda a, b: a+b, "-": lambda a, b: a-b, "*": lambda a, b: a*b, "div": lambda a, b: a//b,
         "mod": lambda a, b: a % b, "quot": lambda a, b: evaluate.truncate(a, b)[0]}


class Facts(programs.Prover):
    def collect(self, source):
        """Each fact of one proof, whether or not the proof succeeds, and the call behind each table."""
        facts, owners = {}, {}
        state, table = definitions.Tables.state, definitions.Tables.table

        def add(tables, key, local, make, **place):
            def kept():
                fact = make()
                facts.setdefault(tables, []).append((key[0], fact))
                return fact
            state(tables, key, local, kept, **place)

        def named(tables, d, actual):
            name, array = table(tables, d, actual)
            owners.setdefault(tables, {}).setdefault(array.args[0], (d, actual))
            return name, array

        with patch.object(definitions.Tables, "state", add), patch.object(definitions.Tables, "table", named):
            try:
                self.prove(source, no_z3=True)
            except Failure:
                pass
        return [(tables, owners[tables], found) for tables, found in facts.items()]

    def false(self, source, rounds=ROUNDS):
        """Count the facts of each kind and return the first false one."""
        seen = Counter()
        for tables, owners, facts in self.collect(source):
            for seed in range(rounds):
                world = World(tables, owners, seed)
                with evaluate.limits():
                    for kind, fact in facts:
                        try:
                            if not world.value(fact):
                                return seen, (kind, seed)
                        except TooLong:
                            continue
                        seen[kind] += 1
        return seen, None

    def test_every_fact_is_true(self):
        total = Counter()
        for name, (_, source) in programs.PROGRAMS.items():
            with self.subTest(program=name):
                seen, wrong = self.false(source)
                self.assertIsNone(wrong)
                total += seen
        # All kinds came up, each of them often.
        self.assertEqual(total.keys(), {"unfold", "growth", "same", "write", "promise"})
        self.assertGreater(min(total.values()), 200)

    def test_a_missing_condition_shows_up(self):
        """Take one condition away at a time. If nothing turned false, the test above would check too little."""
        changes = {
            ("written", lambda *_: ()): ("byte_cell", "untaken"),
            ("domain", lambda tables, *_: tables.check.ops.BoolVal(True)): (
                "outside", "dead_branch", "divide_outside", "cell_rule", "trap_let")}
        for (name, wrong), sources in changes.items():
            for source in sources:
                with self.subTest(missing=name, program=source), patch.object(definitions.Tables, name, wrong):
                    self.assertIsNotNone(self.false(programs.PROGRAMS[source][1], 200)[1])
        for name, source in (("grows", "reset_bad"), ("reads_below", "trap_cell_n")):
            with self.subTest(unproved=name, program=source), patch.object(definitions, name, return_value=True):
                self.assertIsNotNone(self.false(programs.PROGRAMS[source][1], 200)[1])
        with patch.object(definitions, "reads_length", return_value=False), self.assertRaises(AssertionError):
            self.false(programs.PROGRAMS["lenhelper"][1], 200)


if __name__ == "__main__":
    unittest.main()
