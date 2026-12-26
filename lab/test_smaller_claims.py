"""Claims that a proof replaces by smaller ones must never lose a failing input."""

from itertools import product
import random
from types import SimpleNamespace
import unittest

import z3

from lab import instances, integer_kernel as kernel, linked_integer, loop_samples, merging, range_split, remainders, replay_terms


def translated(term):
    """The same expression for Z3."""
    if term.op in ("int", "bool"):
        return z3.IntVal(term.args[0]) if term.op == "int" else z3.BoolVal(term.args[0])
    if term.op in ("Int", "Bool", "array"):
        return z3.Array(term.args[0], z3.IntSort(), z3.IntSort()) if term.op == "array" else getattr(z3, term.op)(term.args[0])
    if term.op == "read":
        return z3.Array(term.args[0], z3.IntSort(), z3.IntSort())[translated(term.args[1])]
    if term.op in ("forall", "lambda"):
        return (z3.ForAll if term.op == "forall" else z3.Lambda)(z3.Int(term.args[0]), translated(term.args[1]))
    args = [translated(arg) for arg in term.args]
    if term.op == "fill":
        return z3.K(z3.IntSort(), *args)
    return {"+": lambda a, b: a+b, "-": lambda a, b: a-b, "*": lambda a, b: a*b, "neg": lambda a: -a, "mod": lambda a, b: a % b,
            "=": lambda a, b: a == b, "!=": lambda a, b: a != b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
            ">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "=>": z3.Implies, "and": z3.And, "or": z3.Or, "not": z3.Not,
            "if": z3.If, "store": z3.Store, "select": z3.Select}[term.op](*args)


class Random:
    """Small claims in either term language. They use few names, so that the same one often means different things."""

    def __init__(self, ops, seed):
        self.ops, self.rng = ops, random.Random(seed)
        self.words = [ops.Int(name) for name in "ijxy"]
        self.arrays = [ops.Array(name, ops.IntSort(), ops.IntSort()) for name in "ab"]

    def number(self, depth=2):
        pick = self.rng.random()
        if depth and pick < .3:
            return self.array(depth-1)[self.number(depth-1)]
        if depth and pick < .4:
            return self.ops.If(self.test(depth-1), self.number(depth-1), self.number(depth-1))
        return self.ops.IntVal(self.rng.randrange(3)) if pick < .55 else self.rng.choice(self.words)

    def array(self, depth):
        pick = self.rng.random()
        if depth and pick < .6:
            return self.ops.Store(self.array(depth-1), self.number(depth-1), self.number(depth-1))
        if depth and pick < .7:
            return self.ops.K(self.ops.IntSort(), self.number(depth-1))
        return self.rng.choice(self.arrays)

    def test(self, depth):
        pick, ops = self.rng.random(), self.ops
        if depth and pick < .15:
            return self.range(self.rng.choice(self.words[:2]), self.test(depth-1))
        if depth and pick < .3:
            return ops.And(self.test(depth-1), self.test(depth-1))
        left, right = self.number(depth), self.number(depth)
        return ops.Not(left == right) if pick < .4 else left < right if pick < .5 else left == right

    def range(self, index, body):
        low = self.rng.choice((self.ops.IntVal(0), self.ops.IntVal(1), self.words[2]))
        return self.ops.ForAll(index, self.ops.Implies(self.ops.And(low <= index, index < low+self.rng.randrange(1, 3)), body))

    def claim(self):
        """A range after a store, or after what a store leaves behind in linked memory."""
        ops, rng = self.ops, self.rng
        index, array = self.words[0], rng.choice(self.arrays)
        place = self.number(rng.randrange(2))
        if rng.random() < .5:
            left = ops.Store(array, place, self.number(1))[index]
        else:
            left = ops.If(index+rng.randrange(2) == place, self.number(1), array[index])
        body = left == self.number(1)
        if rng.random() < .4:
            body = ops.And(body, self.test(2))
        claim = self.range(index, body)
        return ops.Implies(self.test(1), claim) if rng.random() < .3 else claim

    def facts(self, claim):
        rng, ops = self.rng, self.ops
        facts = []
        for _ in range(rng.randrange(4)):
            value = rng.choice(self.words) == self.number(1)
            path = range_split.operands(ops, claim)
            facts.append(ops.Implies(path[1][0], value) if path[0] == "=>" and rng.random() < .5 else value)
        for _ in range(rng.randrange(3)):
            fact = self.range(rng.choice(self.words[:2]), rng.choice(self.arrays)[rng.choice(self.words[:2])] == self.number(1))
            facts.append(ops.Implies(self.test(1), fact) if rng.random() < .3 else fact)
        return facts


def status(*facts):
    solver = z3.Solver()
    solver.set(rlimit=200_000, random_seed=0)
    solver.add(*facts)
    return solver.check()


def proof(**fields):
    return SimpleNamespace(pool=loop_samples.Pool(replay_terms), lemmas={}, factors={}, unknown=[], outputs=(), **fields)


class SplitRanges(unittest.TestCase):
    def test_a_failing_input_breaks_one_of_the_parts(self):
        split = {z3: 0, replay_terms: 0}
        for seed in range(1500):
            ops = (z3, replay_terms)[seed % 2]
            made = Random(ops, seed)
            claim = made.claim()
            facts = made.facts(claim)
            questions = range_split.questions(ops, facts, claim)
            if not questions:
                continue
            split[ops] += 1
            to = (lambda term: term) if ops is z3 else translated
            with self.subTest(seed=seed):
                if status(*map(to, facts), z3.Not(to(claim))) == z3.sat:
                    self.assertTrue(any(status(*map(to, question)) != z3.unsat for question in questions))
        self.assertGreater(min(split.values()), 100, split)

    def test_a_failing_input_breaks_one_of_the_linked_parts(self):
        split = 0
        for seed in range(1500):
            made = Random(replay_terms, seed)
            claim = made.claim()
            facts = made.facts(claim)
            ranges = [fact for fact in facts if range_split.ranged(replay_terms, fact) is not None]
            plain = [fact for fact in facts if not any(fact is other for other in ranges)]
            if (parts := range_split.linked(claim, ranges, plain)) is None:
                continue
            split += 1
            known = [*map(translated, facts)]
            with self.subTest(seed=seed):
                if status(*known, z3.Not(translated(claim))) == z3.sat:
                    self.assertTrue(any(status(*known, z3.Not(translated(part))) != z3.unsat for part in parts))
        self.assertGreater(split, 100)

    def test_names_keep_their_meaning(self):
        ops = replay_terms
        i, j, x = map(ops.Int, "ijx")
        a = ops.Array("a", "Int", "Int")
        yes = ops.BoolVal(True)
        stored = ops.Store(a, 0, 0)
        kept = stored[i] == stored[i]
        # Another store in an inner range, a name for the index, and an index that only an array mentions.
        inner = ops.ForAll(j, ops.Implies(j == 0, ops.Store(a, 1, 1)[i] == 0))
        hidden = ops.Store(a, ops.K("Int", i)[0], 1)[i] == 0
        for facts, body in (([a[1] == 0], ops.And(kept, inner)), ([x == i, i == 0], ops.And(kept, x == i)), ([i == 0], hidden)):
            self.assertEqual(range_split.questions(ops, facts, ops.ForAll(i, ops.Implies(i == 1, body))), [])
        self.assertEqual(len(range_split.questions(ops, [], ops.ForAll(i, ops.Implies(i == 1, kept)))), 2)
        # In linked code, neither a fact nor the way there may say what the index is.
        claim, other = ops.ForAll(i, ops.Implies(yes, i == 0)), ops.ForAll(j, ops.Implies(yes, j == j))
        for domain, guard in (([i == 0], yes), ([], i == 0)):
            self.assertIsNot(linked_integer.in_parts(proof(), domain, guard, claim, [other]), True)
        guarded = ops.Implies(j == 0, ops.ForAll(j, ops.Implies(yes, j < 0)))
        claim = ops.ForAll(i, ops.Implies(yes, ops.Not(i == 0)))
        self.assertIsNot(linked_integer.in_parts(proof(), [j == 1], yes, claim, [guarded]), True)
        with self.assertRaises(range_split.Capture):
            range_split.put(ops, ops.ForAll(j, x < j), (x, j+1))
        self.assertTrue(range_split.put(ops, ops.ForAll(x, x < j), (x, j)).eq(ops.ForAll(x, x < j)))


class Remainders(unittest.TestCase):
    def setUp(self):
        self.names = [replay_terms.Int(name) for name in ("i", "w", "h", "n")]
        i, w, h, n = self.names
        self.facts = [w > 0, h > 0, w*h == n, 0 <= i, i < n]

    def holds(self, term, state):
        nodes = replay_terms.encode_value(term)
        return kernel.value_of(nodes, [state[node[1]] for node in nodes if node[0] in ("Int", "Bool")])

    def states(self, facts):
        for i, w, h in product(range(-2, 13), range(-2, 5), range(-2, 5)):
            state = {"i": i, "w": w, "h": h, "n": w*h}
            if w > 0 and all(self.holds(fact, state) for fact in facts):
                yield state

    def test_a_grid_that_wraps_around(self):
        i, w, h, n = self.names
        ops = replay_terms
        up, down = ops.If(i < w, i+(n-w), i-w), ops.If(i+w < n, i+w, i+w-n)
        right = [ops.If(at % w == w-1, at-(w-1), at+1) for at in (i, up, down)]
        claims = [up % w == i % w, down % w == i % w, *(ops.And(0 <= at, at < n) for at in right),
                  (i+1) % w == ops.If(i % w+1 == w, 0, i % w+1)]
        for claim in claims:
            self.assertIs(linked_integer.alike(proof(), self.facts, claim), True)
        self.assertGreater(len([*self.states(self.facts)]), 50)
        for claim in ((i+1) % w == i % w, (i+h) % w == i % w, right[0] < n-1, up % w == 0):
            self.assertIsNot(linked_integer.alike(proof(), self.facts, claim), True)

    def test_random_claims_keep_their_failing_inputs(self):
        ops, rng = replay_terms, random.Random(4)
        i, w, h, n = self.names
        proved = changed = 0

        def number():
            at = rng.choice((i, i+1, i+w, i-w, i+n, i+(n-w), i+h, ops.If(i < w, i+(n-w), i-w), n-1-i))
            return at % w if rng.random() < .7 else at

        for _ in range(120):
            facts = [fact for fact in self.facts if rng.random() < .85]
            a, b = number(), number()
            claim = rng.choice((a == b, a < b, a <= n, a == ops.If(b+1 == w, 0, b+1), ops.Not(a == b)))
            wrong = [state for state in self.states([*facts, w*h == n]) if not self.holds(claim, state)]
            made = proof()

            def prove(facts, claim):
                return linked_integer.settled(ops.encode([*facts, ops.Not(claim)]), 200_000) is True

            found = remainders.related(facts, claim, prove)
            if found is not None:
                changed += 1
                for state in wrong:
                    if all(self.holds(fact, state) for fact in facts):
                        self.assertTrue(all(self.holds(fact, state) for fact in found[0]))
                        self.assertFalse(self.holds(found[1], state))
            if not wrong or rng.random() < .3:
                answer = linked_integer.alike(made, facts, claim)
                if answer is True:
                    proved += 1
                    self.assertEqual(wrong, [])
        self.assertGreater(changed, 40)
        self.assertGreater(proved, 5)

    def test_a_divisor_that_may_be_zero(self):
        i, w, h, n = self.names
        for facts in ([], [w == 0], [w >= 0], [w < 0]):
            self.assertIsNone(remainders.related(facts, w % w == 0, lambda facts, claim: linked_integer.settled(
                replay_terms.encode([*facts, replay_terms.Not(claim)]), 200_000) is True))
            self.assertIsNot(linked_integer.alike(proof(), facts, w % w == 0), True)
        self.assertIs(linked_integer.alike(proof(), [w > 0], w % w == 0), True)

    def test_a_remainder_becomes_any_number(self):
        i, w, h, n = self.names
        nodes = remainders.named(replay_terms.encode([i % w == h, i % 3 == 0]))
        self.assertEqual([node[0] for node in nodes].count("mod"), 1)
        with self.assertRaises(kernel.Unsupported):
            at = next(k for k, node in enumerate(replay_terms.encode([i % w == h])) if node[0] == "mod")
            remainders.named([*replay_terms.encode([i % w == h]), ("Int", f"remainder_{at}")])


class EqualParts(unittest.TestCase):
    def test_merging_keeps_the_value_of_a_claim(self):
        ops, merges = replay_terms, 0
        x, y = map(ops.Int, "xy")
        for seed in range(60):
            rng, made = random.Random(seed), proof()
            facts = [0 <= x, x < 6, 0 <= y, y < 6, *([x <= y] if seed % 2 else [])]
            made.pool.states.extend(loop_samples.State({"x": a, "y": b}, {}, ()) for a, b in ((0, 0), (1, 2), (3, 3), (5, 1)))

            def number(depth):
                if not depth or rng.random() < .2:
                    return rng.choice((x, y, ops.IntVal(rng.randrange(3))))
                a, b = number(depth-1), number(depth-1)
                return rng.choice((lambda: a+b, lambda: a-b, lambda: ops.If(a < b, a, b), lambda: ops.If(a == b, b, a)))()

            claim = number(3) <= number(3)
            simple = merging.flat([claim])[0]

            def prove(fact, facts=facts, made=made):
                answer = linked_integer.settled(ops.encode([*facts, ops.Not(fact)]), 200_000)
                return answer if answer in (True, None) else loop_samples.State(dict(zip("xy", answer)), {}, ()) if len(answer) == 2 else None

            small = merging.merged(made.pool, facts, simple, prove)
            merges += small is not None and len(ops.encode_value(small)) < len(ops.encode_value(simple))
            for a, b in product(range(6), repeat=2):
                if seed % 2 and a > b:
                    continue
                values = [self.value(term, a, b) for term in (claim, simple, simple if small is None else small)]
                self.assertEqual(len(set(values)), 1, (seed, a, b))
        self.assertGreater(merges, 20)

    def value(self, term, a, b):
        nodes = replay_terms.encode_value(term)
        return kernel.value_of(nodes, [{"x": a, "y": b}[node[1]] for node in nodes if node[0] == "Int"])


class Plain(Random):
    """Claims about bytes that nothing was stored over."""

    def array(self, depth):
        return self.rng.choice(self.arrays)


class SampleStates(unittest.TestCase):
    def test_a_state_says_what_a_solver_says(self):
        known = 0
        for seed in range(400):
            made = Plain(replay_terms, seed)
            claim = made.test(3)
            question, rng = loop_samples.Question(replay_terms, claim), random.Random(seed)
            words = {name: rng.randrange(4) for name in "ijxy"}
            cells = {name: {at: rng.randrange(4) for at in range(4)} for name in "ab"}
            answer = question.value(loop_samples.State(words, cells, (0, 1, 2)))
            if answer is None:
                continue
            known += 1
            values = [z3.Int(name) == n for name, n in words.items()]
            for name, bytes_ in cells.items():
                array = z3.K(z3.IntSort(), z3.IntVal(0))
                for at, n in bytes_.items():
                    array = z3.Store(array, at, n)
                values.append(z3.Array(name, z3.IntSort(), z3.IntSort()) == array)
            with self.subTest(seed=seed):
                self.assertEqual(status(*values, translated(claim) != answer), z3.unsat)
        self.assertGreater(known, 200)


class Instances(unittest.TestCase):
    def test_what_is_called_impossible_has_no_model(self):
        ruled_out = 0
        for seed in range(1200):
            made = Random(z3, seed)
            claim = made.claim()
            facts = made.facts(claim)
            with self.subTest(seed=seed):
                if instances.impossible(z3, facts, z3.Not(claim), 100_000):
                    ruled_out += 1
                    self.assertNotEqual(status(*facts, z3.Not(claim)), z3.sat)
        self.assertGreater(ruled_out, 50)

    def test_products_and_remainders_only_get_facts_that_always_hold(self):
        a, b, c = z3.Ints("a b c")
        claims = [a % b >= 0, a % b < b, a/b <= a, a % b == (a+b) % b, (a+1) % b == z3.If(a % b+1 == b, 0, a % b+1), a*b == b*a, a/b >= 0]
        for assumed in ([], [b > 0], [b > 0, a >= 0], [b < 0], [b == 0]):
            for claim in claims:
                if instances.impossible(z3, assumed, z3.Not(claim), 100_000):
                    for x, y in product(range(-4, 5), repeat=2):
                        if y:
                            pairs = (a, z3.IntVal(x)), (b, z3.IntVal(y))
                            self.assertTrue(z3.is_true(z3.simplify(z3.substitute(z3.Implies(z3.And(*assumed), claim), *pairs))))

    def test_a_new_name_is_new_in_every_context(self):
        context = z3.Context()
        i = z3.Int("i", context)
        for number in range(3):
            goal = z3.Not(z3.ForAll(i, i == z3.Int(f"place!{number}", context)))
            self.assertFalse(instances.impossible(z3, [], goal, 100_000))
        # What is known about terms stays with the context that numbers them.
        known = instances.Terms(z3)
        for number in range(40):
            other = z3.Context()
            x = z3.Int("x", other)
            for wrong in (x != x, x == number):
                self.assertIs(instances.impossible(z3, [x >= number], wrong, 100_000, terms=known), wrong.arg(0).eq(wrong.arg(1)))


if __name__ == "__main__":
    unittest.main()
