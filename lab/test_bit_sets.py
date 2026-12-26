"""Compare the rules for words as sets of bits with Python's integers, then use them on whole programs."""

from itertools import product
import operator
import random
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import z3

from lab import (bit_logic, bit_sets, certificates, codeproof, contracts, evaluate, focus_proof, integer_kernel,
                 integer_terms, local_witness, replay_terms as rt, second_tries, test_verified as builds, verified)
from tools import certify

RULES = {
    "+": operator.add, "-": operator.sub, "*": operator.mul, "div": operator.floordiv, "mod": operator.mod,
    "neg": operator.neg, "<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge,
    "=": operator.eq, "!=": operator.ne, "not": operator.not_, "=>": lambda a, b: not a or b,
    "and": lambda *parts: all(parts), "or": lambda *parts: any(parts), "if": lambda test, yes, no: yes if test else no,
}
WORDS = {"|": operator.or_, "&": operator.and_, "^": operator.xor}


def lowest(word):
    return next((k for k in range(bit_sets.WIDTH) if word >> k & 1), bit_sets.WIDTH)


def shifted(op, word, n):
    if not 0 <= n < bit_sets.WIDTH:
        return 0
    return word << n & bit_sets.FULL if op == "<<" else word >> n


class Samples:
    """The value of an expression for many inputs at once. env maps each name to a list."""

    def __init__(self, sets, count, stray, env):
        self.sets, self.count, self.stray, self.env = sets, count, stray, dict(env)
        self.known = {}

    def __call__(self, term):
        if id(term) not in self.known:
            self.known[id(term)] = term, self.work(term.op, term.args)
        return self.known[id(term)][1]

    def work(self, op, args):
        if op in ("int", "bool"):
            return [args[0]]*self.count
        if op in ("Int", "Bool"):
            name = args[0]
            if name not in self.env:
                self.env[name] = [*map(lowest, self(self.sets.named[name][0]))]
            return self.env[name]
        if op == "read":
            # A read from outside the word must not matter, so it can give anything.
            return [word >> k & 1 if 0 <= k < bit_sets.WIDTH else self.stray
                    for word, k in zip(self.env[args[0]], self(args[1]), strict=True)]
        if op == "forall":
            # Such a claim is about an index i and means 0 <= k && k < limit ==> ... for k=i-start.
            name, claim = args
            guard, claim = claim.args

            def at(i):
                return Samples(self.sets, self.count, self.stray, {**self.env, name: i})
            start = [-k for k in at([0]*self.count)(guard.args[0].args[0])]
            answer = [True]*self.count
            for k in range(-2, bit_sets.WIDTH+2):
                inner = at([k+i for i in start])
                if any(inside := inner(guard)):
                    answer = [a and (not b or c) for a, b, c in zip(answer, inside, inner(claim), strict=True)]
            return answer
        return [RULES[op](*row) for row in zip(*map(self, args), strict=True)]


class Traced(bit_sets.Sets):
    """Record the word and the facts behind each new constant."""

    def __init__(self, ops=rt):
        self.added, self.named = [], {}
        super().__init__(SimpleNamespace(ops=ops, serial=0, program=SimpleNamespace(replaying=ops is rt),
                                         add=lambda *facts: self.added.append(facts)))

    def low(self, x):
        before = len(self.lowest)
        result = super().low(x)
        if self.ops is rt and len(self.lowest) > before and result.op == "Int":
            self.named[result.args[0]] = x, self.added[-1]
        return result

    def decrement(self, x):
        return self.minus(x, 1, x-1, 0, bit_sets.FULL)


class Rules(unittest.TestCase):
    def small(self):
        """Work with 8 bits, so that every word and every pair of words can take part."""
        for module, name, value in ((bit_logic, "WIDTH", 8), (bit_sets, "WIDTH", 8), (bit_sets, "FULL", 255)):
            change = patch.object(module, name, value)
            change.start()
            self.addCleanup(change.stop)

    def check(self, sets, x, want, env, places=None, distances=(0, -2, 3)):
        """Compare the value and every bit of a word with Python's answer for each sample."""
        self.assertTrue(sets.word(x))
        self.assertTrue(all(0 <= word <= bit_sets.FULL for word in want))
        p = rt.Int("p")
        for stray in (0, 1):
            samples = Samples(sets, len(want), stray, env)
            self.assertEqual(samples(x), want)
            self.assertEqual(samples(sets.low(x)), [*map(lowest, want)])
            # Every word fits a u64, and so does the one before it if there is one.
            self.assertTrue(all(samples(sets.fits(x, 0, bit_sets.FULL))))
            self.assertEqual(samples(rt.term(sets.fits(x-1, 0, bit_sets.FULL))), [word > 0 for word in want])
            for k in places or range(bit_sets.WIDTH):
                bits = [word >> k & 1 == 1 for word in want]
                self.assertEqual(samples(sets.bit(x, None, k)), bits)
                for d in distances:
                    at = Samples(sets, len(want), stray, {**env, "p": [k-d]*len(want)})
                    self.assertEqual(at(sets.bit(x, p, d)), bits)

    def test_every_operation_on_every_small_word(self):
        self.small()
        sets = Traced()
        a, b, n, c = sets.variable("a"), sets.variable("b"), rt.Int("n"), rt.Bool("c")
        every = [*range(256)]
        left, right = map(list, zip(*product(every, repeat=2)))
        env = {"a": left, "b": right}
        self.check(sets, a, left, env, distances=(0,))
        for op, rule in WORDS.items():
            with self.subTest(op=op):
                self.check(sets, sets.combine(op, a, b, 0, 255), [*map(rule, left, right)], env, distances=(-2,))
        self.check(sets, sets.combine("~", a, None, 0, 255), [255-word for word in every], {"a": every})
        self.check(sets, sets.decrement(a), [(word-1) % 256 for word in every], {"a": every})
        # A shift count outside the word has an obligation of its own. The expression still has one meaning.
        words, counts = map(list, zip(*product(every, range(-3, 12))))
        for op in bit_logic.SHIFTS:
            with self.subTest(op=op):
                want = [shifted(op, word, k) for word, k in zip(words, counts)]
                self.check(sets, sets.combine(op, a, n, 0, 255), want, {"a": words, "n": counts})
                self.check(sets, sets.combine(op, rt.IntVal(1), n, 0, 255), [shifted(op, 1, k) for k in counts],
                           {"n": counts})
                for k in range(8):
                    self.check(sets, sets.combine(op, a, rt.IntVal(k), 0, 255),
                               [shifted(op, word, k) for word in every], {"a": every})
        for test in (False, True):
            self.check(sets, rt.If(c, a, b), left if test else right, {**env, "c": [test]*len(left)}, distances=(0,))

    def test_every_literal_mask_on_every_small_word(self):
        self.small()
        every = [*range(256)]
        for mask in every:
            sets = Traced()
            a = sets.variable("a")
            for op, rule in WORDS.items():
                x = sets.combine(op, a, rt.IntVal(mask), 0, 255)
                if mask == 1 and op == "&":
                    self.assertEqual(x.op, "if")
                if not rt.is_int_value(x):
                    self.check(sets, x, [rule(word, mask) for word in every], {"a": every}, distances=(1,))

    def pool(self, sets, draw, inputs, steps):
        """Apply random operations to words. Return each result with its values."""
        full, width = bit_sets.FULL, bit_sets.WIDTH
        count = len(inputs["a"])
        ops = sets.ops
        numbers = [sets.variable(name) for name in "abc"]
        found = [(x, inputs[name]) for name, x in zip("abc", numbers)]
        for word in (0, 1, full, full//3, 1 << width-1, draw.getrandbits(width)):
            found.append((ops.IntVal(word), [word]*count))
        for _ in range(steps):
            op = draw.choice(["|", "&", "^", "~", "<<", ">>", "-", "if", "one"])
            (x, u), (y, v) = draw.choice(found[-12:]), draw.choice(found)
            if op in WORDS:
                new = sets.combine(op, x, y, 0, full), [*map(WORDS[op], u, v)]
            elif op == "~":
                new = sets.combine("~", x, None, 0, full), [full-word for word in u]
            elif op in bit_logic.SHIFTS:
                n, counts = ((ops.Int("n"), inputs["n"]) if draw.random() < .5
                             else (ops.IntVal(k := draw.randrange(width)), [k]*count))
                new = sets.combine(op, x, n, 0, full), [shifted(op, word, k) for word, k in zip(u, counts)]
            elif op == "-":
                new = sets.decrement(x), [word-1 & full for word in u]
            elif op == "if":
                new = ops.If(ops.Bool("t"), x, y), [i if t else j for t, i, j in zip(inputs["t"], u, v)]
            else:
                new = sets.combine("&", x, ops.IntVal(1), 0, full), [word & 1 for word in u]
            found.append(new)
        return found

    def inputs(self, draw, count):
        width, full = bit_sets.WIDTH, bit_sets.FULL
        edges = [0, 1, 2, 3, full, full-1, full >> 1, 1 << width-1, full//3, full//3*2, full//255]

        def word():
            kind = draw.randrange(4)
            return (draw.choice(edges) if not kind else 1 << draw.randrange(width) if kind == 1
                    else draw.getrandbits(width) & draw.getrandbits(width) if kind == 2 else draw.getrandbits(width))
        return {**{name: [word() for _ in range(count)] for name in "abc"},
                "n": [draw.randrange(-2, width+3) for _ in range(count)],
                "t": [draw.random() < .5 for _ in range(count)]}

    def ask(self, seed, count, steps, pairs):
        """Compare each word of a random program, and each answer about it, with Python's."""
        draw, sets = random.Random(seed), Traced()
        inputs = self.inputs(draw, count)
        found = self.pool(sets, draw, inputs, steps)
        for x, want in found:
            if rt.is_int_value(x):
                self.assertEqual([x.as_long()]*count, want)
            else:
                self.check(sets, x, want, inputs, places=draw.sample(range(bit_sets.WIDTH), 4), distances=(0, 1))
        samples = Samples(sets, count, 1, inputs)
        for _ in range(pairs):
            (x, u), (y, v) = draw.choice(found), draw.choice(found)
            for test in (operator.eq, operator.ne):
                self.assertEqual(samples(rt.term(sets.compare(test, x, y))), [*map(test, u, v)])
        # Exactly one number meets the facts about each new constant.
        for name, (x, facts) in sets.named.items():
            truth = samples(rt.Int(name))
            for guess in {-1, 0, 1, bit_sets.WIDTH-1, bit_sets.WIDTH, bit_sets.WIDTH+1, *truth}:
                other = Samples(sets, count, 1, {**samples.env, name: [guess]*count})
                self.assertEqual(other(rt.And(*facts)), [k == guess for k in truth])
        return len(sets.named)

    def test_random_programs_with_64_bits(self):
        self.assertTrue(sum(self.ask(seed, 8, 25, 6) for seed in range(6)))

    def test_random_programs_with_8_bits(self):
        self.small()
        self.assertTrue(sum(self.ask(seed, 40, 30, 20) for seed in range(20)))

    def test_a_word_under_a_quantifier_gets_no_constant(self):
        sets = Traced()
        m, i = sets.variable("m"), rt.Int("i")
        sets.depth = 1
        x = sets.combine(">>", m, i, 0, bit_sets.FULL)
        self.assertEqual(sets.low(x).op, "if")
        self.assertFalse(sets.named)
        words = [0, 1, 6 << 40, 1 << 63]*3
        places = [0]*4+[7]*4+[40]*4
        samples = Samples(sets, 12, 0, {"m": words, "i": places})
        self.assertEqual(samples(sets.low(x)), [lowest(word >> k) for word, k in zip(words, places)])
        self.assertEqual(sets.low(m).op, "Int")  # This one was made outside.

    def test_other_integers_keep_the_ordinary_rules(self):
        sets, words = Traced(), bit_logic.Words(rt)
        n, m = rt.Int("n"), sets.variable("m")
        full = bit_sets.FULL
        for op, y in ((">>", rt.IntVal(3)), ("&", rt.IntVal(1)), ("|", rt.IntVal(5)), ("~", None), ("<<", rt.Int("k"))):
            new = sets.combine(op, n, y, 0, full)
            self.assertFalse(sets.word(new))
            self.assertTrue(new.eq(words.combine(op, n, y, 0, full)))
        self.assertTrue(sets.fits(n, 0, full).eq(rt.And(0 <= n, n <= full)))
        for lo, hi in ((0, 255), (-2**63, 2**63-1)):
            self.assertTrue(sets.fits(m, lo, hi).eq(rt.And(lo <= m, m <= hi)))
            self.assertFalse(sets.word(sets.combine("|", n, rt.IntVal(5), lo, hi)))
            # u8(m) is the word m again, but ~ and << give it only 8 bits.
            for op, y in (("~", None), ("<<", rt.IntVal(1)), ("|", sets.variable("k")), (">>", rt.Int("k"))):
                self.assertFalse(sets.word(sets.combine(op, m, y, lo, hi)))
        self.assertFalse(sets.word(rt.If(n == 0, m, n)))
        self.assertFalse(sets.word(rt.IntVal(-1)))
        self.assertFalse(sets.word(rt.IntVal(full+1)))
        self.assertTrue(sets.compare(operator.eq, m, n).eq(m == n))
        self.assertTrue(sets.compare(operator.lt, m, m).eq(m < m))
        self.assertFalse(sets.made.keys() & {sets.key(n)})
        # Only the word before another one has a rule of its own.
        for x, less in ((m, 0), (m, 2), (m, 3), (n, 1)):
            y = x-less
            self.assertIs(sets.minus(x, less, y, 0, full), y)
            self.assertTrue(sets.fits(y, 0, full).eq(words.fits(y, 0, full)))
        self.assertIs(sets.minus(m, 1, y, 0, 255), y)

    def test_a_claim_about_up_to_64_numbers_is_written_out(self):
        solver = SimpleNamespace(set=lambda **limits: None)
        sets = bit_sets.Spelled(SimpleNamespace(ops=z3, solver=solver))
        i, on = z3.Int("i"), z3.Function("on", z3.IntSort(), z3.BoolSort())
        for start, end in ((0, 3), (5, 9), (7, 7), (9, 5), (3, -3), (-2, 2), (0, 64), (70, 134)):
            claim = sets.listed(i, z3.IntVal(start), z3.IntVal(end), on(i))
            for k in range(-4, 136):
                # If only number k breaks the claim, it is false exactly for a range with k in it.
                broken = z3.simplify(z3.substitute_funs(claim, (on, z3.Var(0, z3.IntSort()) != k)))
                self.assertEqual(z3.is_false(broken), start <= k < end, (start, end, k))
        for start, end in ((0, 65), (5, 70), (-1, 64), (0, 2**64-1), (-2**63, 2**63-1)):
            self.assertIsNone(sets.listed(i, z3.IntVal(start), z3.IntVal(end), on(i)))
        self.assertIsNone(sets.listed(i, z3.IntVal(0), i, on(i)))
        self.assertIsNone(sets.listed(i, i, z3.IntVal(9), on(i)))

    def test_a_failing_case_compares_words_by_value(self):
        sets = Traced(z3)
        text, stops, ones = (z3.Array(name, z3.IntSort(), z3.IntSort()) for name in ("text", "stops", "ones"))
        i, zero = z3.Int("i"), z3.IntVal(0)

        def stop(byte):
            return z3.Not(z3.ForAll(i, z3.Implies(z3.And(0 <= i, i < 1143), stops[i] != byte)))
        marks = sets.given(lambda k: z3.And(k+1 < 66, stop(text[k+1])), z3.IntVal(1))
        a = sets.given(lambda k: ones[k] > 0)
        # The third claim is about a word that depends on the first two.
        first = sets.compare(operator.eq, marks, zero)
        second = sets.compare(operator.ne, marks, a)
        flipped = sets.combine("~", a, None, 0, bit_sets.FULL)
        third = sets.compare(operator.eq, z3.If(z3.And(first, second), a, flipped), a)

        def runs(last, *parts):
            """A solver describes a text by its runs of equal bytes, also outside of the text."""
            value = z3.IntVal(last)
            for lo, hi, byte in parts:
                value = z3.If(z3.And(lo <= i, i < hi), byte, value)
            return z3.Lambda(i, value)
        # From a counterexample for a loop. Z3 could not say if the first claim holds in it.
        kept = runs(21, (229, 1142, 95))
        shown = ((-24364, -8575, 1), (-20693, -8575, 20), (-8575, 0, 1), (0, 1, 0), (1, 65, 20), (65, 66, 95),
                 (66, 99, 0))
        for change, word in (((3, 3, 0), 0), ((3, 5, 95), 12), ((64, 65, 21), 1 << 63), ((1, 65, 21), bit_sets.FULL)):
            for other in (0, word, 1 << 40):
                model = z3.Model()
                model.update_value(text, runs(1, *shown, change))
                model.update_value(stops, kept)
                model.update_value(ones, runs(0, *((k, k+1, 1) for k in range(64) if other >> k & 1)))
                reading = sets.reading(model)
                want = [word == 0, word != other, word == 0 and word != other]
                self.assertEqual([contracts.values(reading, claim) for claim in (first, second, third)], want)
                self.assertEqual(contracts.values(reading, marks), word)

    def test_a_word_can_get_a_value_in_a_model(self):
        for ops in (z3, rt):
            sets, n = Traced(ops), ops.Int("n")
            x = sets.variable("x")
            model = sets.reading(z3.Model() if ops is z3 else local_witness.Model({}, integer_kernel.Budget()))
            for word, k in product((0, 1, 6 << 40, 1 << 63, bit_sets.FULL), (0, 1, 41, 63)):
                sets.assign(model, x, ops.IntVal(word))
                sets.assign(model, n, ops.IntVal(k))
                terms = x, sets.combine(">>", x, n, 0, bit_sets.FULL), sets.combine("&", x, ops.IntVal(1), 0, bit_sets.FULL)
                self.assertEqual([contracts.values(model, term) for term in terms], [word, word >> k, word & 1])

    def test_both_expression_builders_ask_the_same_questions(self):
        for seed in range(8):
            claims = []
            for ops in (z3, rt):
                draw = random.Random(seed)
                sets = Traced(ops)
                found = self.pool(sets, draw, self.inputs(draw, 1), 20)
                self.assertTrue(all(sets.word(x) for x, _ in found))
                p = ops.Int("p")
                parts = [sets.bit(x, p, 2) for x, _ in found]+[sets.low(x) >= 0 for x, _ in found]
                parts += [sets.compare(operator.eq, x, y) for (x, _), (y, _) in zip(found, found[3:])]
                claims.append([*(fact for facts in sets.added for fact in facts), *parts])
            nodes, _ = integer_terms.encode(claims[0], ranges=True)
            self.assertEqual([*map(tuple, nodes)], [*map(tuple, rt.encode(claims[1]))])


A, B = "a>>k & 1 != 0", "b>>k & 1 != 0"
# An operation, what holds for bit k of its result, and claims that are false for some words.
CLAIMS = (
    ("a|b", f"({A}) || ({B})", (A, f"({A}) && ({B})", f"({A}) != ({B})", "true")),
    ("a&b", f"({A}) && ({B})", (B, f"({A}) || ({B})", "false")),
    ("a^b", f"({A}) != ({B})", (f"({A}) == ({B})", f"({A}) || ({B})")),
    ("a&~b", f"({A}) && !({B})", (f"({A}) && ({B})", f"({A}) != ({B})")),
    ("~a", f"!({A})", (A, "true")),
    ("a<<n", "k>=n && a>>(k-n) & 1 != 0", ("k>n && a>>(k-n) & 1 != 0", "k>=n", A)),
    ("a>>n", "k+n<64 && a>>(k+n) & 1 != 0", ("k+n<63 && a>>(k+n) & 1 != 0", "k+n<64", A)),
    ("a-%1", f"k<trailing_zeros(a) || k!=trailing_zeros(a) && ({A})",
     (f"k<trailing_zeros(a) || ({A})", f"k!=trailing_zeros(a) && ({A})", f"k<=trailing_zeros(a) || ({A})")),
    ("a&(a-%1)", f"({A}) && k!=trailing_zeros(a)", (A, f"({A}) && k>=trailing_zeros(a)+2")),
    ("if a==0 then 0 else a&(a-1)", f"({A}) && k!=trailing_zeros(a)", (A,)),
    ("a^(a-%1)", "k<=trailing_zeros(a)", ("k<trailing_zeros(a)", "k>=trailing_zeros(a)")),
    ("~u64(0)>>(63-n)", "k<=n", ("k<n", "k<=n+1")),
    ("u64(1)<<n", "k==n", ("k==n+1", "k<=n")),
    ("(u64(1)<<n)-%1", "k<n", ("k<=n", "k+1<n")),
    ("a|~a", "true", ("false", A)),
    ("if n==0 then a else b", f"if n==0 then {A} else {B}", (f"if n==1 then {A} else {B}", A)),
    ("(a<<1|b)>>1&15", "k<4 && ((a>>k & 1 != 0 && k<63) || b>>(k+1) & 1 != 0)", ("k<4 && a>>k & 1 != 0",)),
)
# The same for a claim about the whole result.
WHOLE = (
    ("~(a|b)", "out==~a&~b", ("out==~a|~b", "out!=0")),
    ("a^b", "out^b==a && (out==0)==(a==b)", ("out^b==b", "(out==0)==(a==0)")),
    ("a<<1>>1", "out==a&~(u64(1)<<63)", ("out==a",)),
    ("a", "trailing_zeros(out)<=trailing_zeros(a) && (trailing_zeros(out)==64)==(a==0)", ("trailing_zeros(out)<64", "out==b")),
    ("a>>n", "trailing_zeros(u64(1)<<n)==n", ("trailing_zeros(u64(1)<<n)==n+1", "trailing_zeros(out)==n")),
    ("a", "a==0 || a>>trailing_zeros(a) & 1 == 1", ("a>>(trailing_zeros(a)%64) & 1 == 1",)),
    ("a|b", "trailing_zeros(out)<=trailing_zeros(a)", ("trailing_zeros(out)==trailing_zeros(a)",)),
    ("a&1", "out==a%2 && out<=1", ("out==1",)),
    ("a+%1", "out!=a", ("out<a || a==0", "out>a")),
    ("a-%1", "out!=a", ("out<a", "out==a-1")),
    ("a-%2", "out!=a", ("out<a", "(out==0)==(a==1)")),
    ("a-|1", "a!=0 || out==0", ("out!=a", "a!=0 || out!=0")),
)
# Searches that visit the marks of a window, and the parts of a text inside quotes.
VISITS = """pub fn first(s:Bytes,from:usize,set:Bytes)->usize !{}
  requires from<=s.len
  ensures from<=out && out<=s.len && all(from,out,|i| !contains(set,s[i])) && (out==s.len || contains(set,s[out]))
= {
  let mut base=from
  while base<s.len
    invariant from<=base && base<=s.len && all(from,base,|i| !contains(set,s[i]))
    decreases s.len-base {
    let m=mark_any(s,base,set)
    if m!=0 { return base+trailing_zeros(m) }
    if s.len-base<=64 { return s.len }
    base=base+64
  }
  s.len
}

pub fn final_mark(s:Bytes,c:u8)->usize !{}
  ensures out<=s.len && out<=64 && (out==0 || s[out-1]==c) && all(out,64,|i| i>=s.len || s[i]!=c)
= {
  let mut m=mark_byte(s,0,c)
  let mut last=0
  while m!=0
    invariant last<=64 && last<=s.len && (last==0 || s[last-1]==c)
    invariant all(0,64,|k| (m>>k & 1 != 0) == (k>=last && k<s.len && s[k]==c))
    decreases 64-trailing_zeros(m) {
    last=trailing_zeros(m)+1
    m=m&(m-%1)
  }
  last
}

fn spread(quotes x:u64,n:usize)->u64 !{}
  requires 1<=n && n<=32 && x^x<<1==quotes^quotes<<n
  ensures out^out<<1==(if n<32 then quotes^quotes<<(2*n) else quotes)
= x^x<<n

pub fn inside(quotes:u64,open:Bool)->u64 !{}
  ensures (out & 1 != 0) == ((quotes & 1 != 0) != open)
  ensures all(1,64,|k| (out>>k & 1 != 0) == ((quotes>>k & 1 != 0) != (out>>(k-1) & 1 != 0)))
= {
  let a=spread(quotes,quotes,1)
  let b=spread(quotes,a,2)
  let c=spread(quotes,b,4)
  let d=spread(quotes,c,8)
  let e=spread(quotes,d,16)
  let f=spread(quotes,e,32)
  if open then ~f else f
}

fn main()->Unit = ()
"""
WRONG = (
    ("first", "return base+trailing_zeros(m)", "return base+trailing_zeros(m)+1"),
    ("first", "s.len-base<=64", "s.len-base<=65"), ("first", "base=base+64", "base=base+65"),
    ("first", "mark_any(s,base,set)", "mark_any(s,from,set)"), ("first", "if m!=0 {", "if m>1 {"),
    ("final_mark", "last=trailing_zeros(m)+1", "last=trailing_zeros(m)"),
    ("final_mark", "    m=m&(m-%1)\n", "    m=m&(m-%1)\n    m=m&(m-%1)\n"),
    ("final_mark", "    m=m&(m-%1)\n", "    m=m-%1\n"),
    ("final_mark", "decreases 64-trailing_zeros(m)", "decreases trailing_zeros(m)"),
    ("final_mark", "mark_byte(s,0,c)", "mark_byte(s,0,c)<<1"), ("final_mark", "mark_byte(s,0,c)", "mark_byte(s,1,c)"),
    ("spread", "= x^x<<n\n", "= x|x<<n\n"), ("spread", "= x^x<<n\n", "= x^x<<(n-1)\n"),
    ("inside", "spread(quotes,e,32)", "e"), ("inside", "spread(quotes,b,4)", "b"),
    ("inside", "then ~f else f", "then f else ~f"), ("inside", "then ~f else f", "then f^1 else f"),
)


class Programs(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    invoke = builds.VerifiedBuild.invoke

    def query(self, source, name="f", evidence=None):
        """Prove a function and all that it uses. Return the program and the error, if there is one."""
        self.source.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject=name)
        program = contracts.Program(focus_proof.native([*command, "--proof-input"]), evidence=evidence)
        try:
            program.verify()
        except contracts.Rejected as error:
            return program, error.diagnostic
        return program, None

    def holds(self, source, name="f"):
        with self.subTest(source=source):
            self.assertIsNone(self.query(source, name)[1])

    def fails(self, source, code="postcondition", name="f"):
        """The error has to come with inputs for which the body really breaks its promise."""
        with self.subTest(source=source):
            program, error = self.query(source, name)
            self.assertIsNotNone(error)
            self.assertEqual((error["code"], error["witness"]), (code, "input"), error)
            fn = next(f for f in program.functions.values() if f.name == name)
            self.assertTrue(evaluate.admits(program, fn, error["inputs"]))
            result = evaluate.call(program, fn, error["inputs"])
            self.assertEqual(result["out"], error["outcome"]["out"])
            self.assertFalse(evaluate.permits(program, fn, error["inputs"], result))

    def test_each_operation_gets_its_own_bits_and_no_others(self):
        shape = "pub fn f(a b:u64,n:usize)->u64 !{{}}\n requires n<64\n ensures {}\n= {}\n"
        for body, truth, lies in CLAIMS:
            whole = "all(0,64,|k| (out>>k & 1 != 0) == ({}))"
            self.holds(shape.format(whole.format(truth), body))
            for lie in lies:
                self.fails(shape.format(whole.format(lie), body))
        # Only x-%1 has a meaning for 0.
        error = self.query(shape.format("out==out", "a&(a-1)"))[1]
        self.assertEqual((error["code"], error["inputs"]["a"]), ("out_of_range", 0))
        # In a contract a+1 has no limit, but trailing_zeros still takes a u64.
        error = self.query(shape.format("trailing_zeros(a+1)<=64", "a"))[1]
        self.assertEqual((error["code"], error["inputs"]["a"]), ("contract_range", bit_sets.FULL))
        self.holds(shape.format("a==0 || trailing_zeros(a-1)<=64", "a"))
        for body, truth, lies in WHOLE:
            # A claim about some range asks for the same rules.
            checked = "{ prove all(0,64,|k| u64(1)<<k!=0)\n " + body + " }"
            self.holds(shape.format(truth, checked))
            for lie in lies:
                self.fails(shape.format(lie, checked))

    def test_trailing_zeros_takes_one_word_in_a_contract(self):
        for args in ("", "a,a"):
            with self.subTest(args=args):
                error = self.query(f"pub fn f(a:u64)->u64 !{{}} ensures trailing_zeros({args})<=64 = a\n")[1]
                self.assertEqual(error["code"], "contract_type")
                self.assertIn("trailing_zeros(word)", error["message"])

    def test_a_lemma_cannot_assume_that_a_shifted_word_fits_a_byte(self):
        source = """fn small(c:u8)->Unit !{}
  ensures c<=255
= ()

pub fn f(x:u64,n:usize)->u64 !{}
  requires n<64
  ensures out<=255
= {
  let y=x>>n
  prove small(y)
  y
}
"""
        error = self.query(source)[1]
        self.assertEqual((error["code"], error["callee"]), ("contract_range", "small"))
        self.assertGreater(error["inputs"]["x"] >> error["inputs"]["n"], 255)
        self.holds(source.replace("n<64", "n<64 && x<=255"))

    def test_a_position_under_a_quantifier_depends_on_the_index(self):
        shape = "pub fn f(a:u64)->Bool !{{}}\n {}\n ensures out==true\n= {}\n"
        # If one constant stood for all 64 positions, the first clause would settle the others.
        self.assertIn(self.query(shape.format("requires all(0,2,|k| trailing_zeros(a>>k)==5-k)",
                                              "a & 32 != 0 && a & 64 != 0"))[1]["code"], ("postcondition", "unknown"))
        self.assertIsNotNone(self.query(shape.format("ensures all(0,64,|k| trailing_zeros(a>>k)==trailing_zeros(a))",
                                                     "true"))[1])
        self.holds(shape.format("ensures out==all(0,64,|k| trailing_zeros(u64(1)<<k)==k)", "true"))

    def test_loops_that_visit_marks_and_their_wrong_versions(self):
        self.source.write_text(VISITS)
        for local in (False, True):
            report = certify.certify(self.source, compiler=builds.COMPILER, output=self.output, no_z3=local)
            self.assertEqual({row["guarantee"] for row in report["functions"] if row["name"] != "main"}, {"contract"})
            certify.certify(self.source, compiler=builds.COMPILER, recheck=self.output)
        for name, before, after in WRONG:
            with self.subTest(function=name, change=after):
                self.assertEqual(VISITS.count(before), 1)
                changed = VISITS.replace(before, after)
                self.assertIsNotNone(self.query(changed, name)[1])
        with self.assertRaises(focus_proof.Failure) as caught:
            certify.certify(self.source, compiler=builds.COMPILER, recheck=self.output)
        self.assertEqual(caught.exception.fields["code"], "certificate_context")

    def test_the_position_of_the_lowest_bit_is_a_measure(self):
        loop = """pub fn f(m:u64)->usize !{}
  ensures out<=64 && (out==0)==(m==0)
= {
  let mut x=m
  let mut n=0
  while x!=0
    invariant n<=trailing_zeros(x) && (n==0 && x==m || n>0 && m!=0)
    decreases 64-trailing_zeros(x) {
    n=n+1
    x=x&(x-%1)
  }
  n
}
"""
        call = """pub fn f(m:u64)->usize !{}
  ensures out<=64-trailing_zeros(m)
  decreases 64-trailing_zeros(m)
= if m==0 then 0 else 1+f(m&(m-%1))
"""
        self.holds(loop)
        # Only the exit state has 64 trailing zeros.
        self.holds(loop.replace("decreases 64-trailing_zeros(x)", "decreases 63-trailing_zeros(x)"))
        self.holds(call)
        for source, before, after, code in (
                (loop, "decreases 64-trailing_zeros(x)", "decreases trailing_zeros(x)", "loop_decrease"),
                (loop, "decreases 64-trailing_zeros(x)", "decreases 64-trailing_zeros(m)", "loop_decrease"),
                (loop, "decreases 64-trailing_zeros(x)", "decreases 62-trailing_zeros(x)", "out_of_range"),
                (call, "decreases 64-trailing_zeros(m)", "decreases 63-trailing_zeros(m)", "negative_measure"),
                (call, "f(m&(m-%1))", "f(m-%1)", "recursive_decrease")):
            with self.subTest(change=after):
                self.assertEqual(self.query(source.replace(before, after))[1]["code"], code)

    def test_a_saved_scalar_shift_still_replays(self):
        self.source.write_text("""pub fn f(x:u64,n:usize)->Bool !{}
  requires n<64
  ensures out==((x>>n)!=0)
= (x>>n)!=0
""")
        with patch.object(bit_sets, "wanted", return_value=False):
            certify.certify(self.source, compiler=builds.COMPILER, output=self.output, library="f", no_z3=True)
        with patch.object(bit_sets, "Sets", side_effect=AssertionError("scalar evidence needs no bits")):
            report = certify.certify(self.source, compiler=builds.COMPILER, recheck=self.output, library="f")
            self.assertTrue(report["certificate"]["replayed"])

    def test_restarting_a_proof_does_not_reset_its_work_limits(self):
        evidence = certificates.Evidence(no_z3=True)
        for attempt in range(2):
            place = evidence.mark_words()
            evidence.budget.use(1)
            evidence.search_budget.use(certificates.MAX_WORK)
            evidence.rewind_words(place)
            self.assertEqual(evidence.budget.remaining, certificates.MAX_WORK-attempt-1)
            self.assertEqual(evidence.search_budget.remaining, certificates.MAX_WORK if attempt == 0 else 0)

    def test_a_claim_about_a_number_can_use_the_ordinary_rules(self):
        # Here the size of the word matters. The first attempt works with its bits and gives up.
        source = """pub fn f(x:u64,n:usize)->u64 !{}
  requires n<8 && all(0,8,|k| k<8)
  ensures out<=x
= x>>n
"""
        self.holds(source)
        self.assertIsNotNone(self.query(source.replace("out<=x", "out<x"))[1])
        # A saved proof starts this function over as well, both when it is made and when it is checked.
        self.source.write_text(source)
        certify.certify(self.source, compiler=builds.COMPILER, output=self.output, library="f", no_z3=True)
        report = certify.certify(self.source, compiler=builds.COMPILER, recheck=self.output, library="f")
        self.assertEqual((report["certificate"]["questions"], report["certificate"]["solver_queries"]), (4, 0))

    def test_a_function_without_such_claims_keeps_its_own_logic(self):
        # Claims about every bit need quantifiers. With those, the proof about the mask is out of reach.
        clear = """pub fn clear(flags mask:u32)->u32 !{}
  ensures out & mask == 0
  ensures out | flags == flags
= flags & ~mask
"""
        without = """pub fn without(x:u64,n:usize)->u64 !{}
  requires n<64
  ensures out>>n & 1 == 0
= x & ~(u64(1)<<n)
"""
        for source, local in product((clear+without, without+clear), (False, True)):
            with self.subTest(source=source, no_z3=local):
                self.source.write_text(source)
                certify.certify(self.source, compiler=builds.COMPILER, output=self.output, library="clear", no_z3=local)
                report = certify.certify(self.source, compiler=builds.COMPILER, recheck=self.output, library="clear")
                self.assertEqual({row["guarantee"] for row in report["functions"]}, {"contract"})
                self.assertEqual((len(report["functions"]), report["certificate"]["questions"]), (2, 16))

    def test_the_rule_of_a_record_can_be_about_its_bits(self):
        # Nothing else in these functions asks for the rules, and the record is a part of another one.
        records = """pub type Bits = private {word:u64,n:usize} where n<=64 && (n==64 || word>>n==0)
pub type Pair = {first:Bits,second:Bits}
"""
        self.holds(records+"""pub fn f(p:Pair)->Bool !{}
  requires p.first.n<=5 && p.second.n<=40
  ensures !out
= (p.first.word|p.second.word) & 1099511627776 != 0
""")
        source = records+"""pub fn f(p:Pair,m:u64)->Pair !{}
  requires p.first.n<=p.second.n
  ensures out.first.n==out.second.n
= Pair(Bits(p.first.word,p.second.n),Bits(p.second.word&m,p.second.n))
"""
        self.holds(source)
        for before, after in (("p.second.word&m", "p.second.word|m"), ("p.second.word&m", "p.second.word^m"),
                              ("Bits(p.first.word,p.second.n)", "Bits(p.second.word,p.first.n)")):
            with self.subTest(change=after):
                self.assertEqual(source.count(before), 1)
                error = self.query(source.replace(before, after))[1]
                self.assertEqual((error["code"], error["witness"]), ("record_invariant", "input"))
                self.assertTrue(error["outcome"]["word"] >> error["outcome"]["n"])

    def test_a_contract_can_use_the_bits_of_a_word_through_other_functions(self):
        source = """fn bit(x:u64,k:usize)->Bool !{}
  requires k<64
  ensures out==(x>>k & 1 != 0)
= x>>k & 1 != 0

fn on(x:u64,k:usize)->Bool !{}
  requires k<64
  ensures out==bit(x,k)
= bit(x,k)

pub fn f(x y:u64)->u64 !{}
  ensures all(0,64,|k| on(out,k)==(on(x,k) || on(y,k)))
= x|y
"""
        self.holds(source)
        self.fails(source.replace("= x|y", "= x^y"))

    def test_a_stored_lambda_can_use_a_bit(self):
        # Its body stands in for each call, so it has to stay an ordinary expression.
        source = """type Op = static fn(u64,usize)->u64 !{}
fn run(op:Op,x:u64,n:usize)->u64 !{}
  ensures out==op(x,n)
= op(x,n)

pub fn f(x:u64,n:usize)->u64 !{}
  requires n<64
  ensures out<=1
= {
  let op:Op=|a k| a>>(k%64) & 1
  run(op,x,n)
}
"""
        self.holds(source)
        self.assertEqual(self.query(source.replace("out<=1", "out==1"))[1]["code"], "postcondition")

    def test_a_failing_case_is_tried_with_the_helper_itself(self):
        source = """fn half(x:u64)->u64 !{}
  ensures out<=x
= x>>1

pub fn f(x y:u64,n:usize)->u64 !{}
  requires n<63
  ensures out==x>>n>>1
= half(x>>n)
"""
        # The second claim is wrong for every input, because Z3 can pick another one in each run.
        for local, (claim, status) in product((False, True), (("x>>n>>1", "not_reproduced"), ("(x>>n)|1", "reproduced"))):
            with self.subTest(claim=claim, no_z3=local):
                error = self.query(source.replace("x>>n>>1", claim), evidence=certificates.Evidence(no_z3=True) if local else None)[1]
                replay, value = error["replay"], error["inputs"]["x"] >> error["inputs"]["n"]
                self.assertEqual((error["code"], error["witness"], replay["status"]), ("postcondition", "contract", status))
                if "difference" in replay:  # The contract of the helper allows any smaller number as well.
                    self.assertEqual((replay["difference"]["arguments"], replay["difference"]["computed"]),
                                     ({"x": value}, {"out": value >> 1}))

    def test_a_command_can_end_with_what_a_function_computes(self):
        # Its contract allows several exit bytes, so the build has to work out the one from the bodies.
        self.source.write_text("""fn pick(m:u64,n:usize)->u64 !{}
  requires n<64
  ensures out==m>>n && all(0,64,|k| (out>>k & 1 != 0) == (n+k<64 && m>>(n+k) & 1 != 0))
= m>>n

fn main()->usize !{}
  ensures out<=255
= usize(pick(40,3))
""")
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        for local in (False, True):
            program = verified.build_unit(command, no_z3=local)[2]
            self.assertTrue(any(bit_sets.wanted(program, fn) for fn in program.functions.values()))
            spec = codeproof.profile(program, required=True)
            self.assertEqual((spec.status, spec.exit_check), (5, "body"))

    def test_a_case_that_is_too_large_to_show_is_still_a_failure(self):
        source = "pub fn f(s set:Bytes)->u64 !{}\n ensures all(0,64,|k| out>>k & 1 == 0)\n= mark_any(s,0,set)\n"
        self.fails(source)
        with patch.object(contracts.Check, "counterexample", side_effect=ValueError("too large")):
            error = self.query(source)[1]
        self.assertEqual((error["code"], error["line"], error["detail"]), ("postcondition", 2, "too large"))
        self.assertNotIn("inputs", error)
        self.assertTrue(focus_proof.explain(error).endswith("\nNo example: too large"))

    def test_a_word_can_come_from_many_choices(self):
        # There are 2^40 ways through these swaps, but only two words for each step.
        swaps = "".join(f" if c>{k} {{\n  let t=a\n  a=b\n  b=t\n }}\n" for k in range(40))

        def source(ty, claim, out):
            return (f"pub fn f(x y:u64,n c:usize)->{ty} !{{}}\n requires n<64\n ensures {claim}\n= {{\n"
                    f" let mut a=x>>n\n let mut b=y>>n\n{swaps} {out}\n}}\n")
        self.holds(source("u64", "out==x>>n || out==y>>n", "a"))
        self.holds(source("usize", "out==trailing_zeros(x>>n) || out==trailing_zeros(y>>n)", "trailing_zeros(a)"))
        self.assertIsNotNone(self.query(source("u64", "out==x>>n", "a"))[1])

    def test_a_word_that_depends_on_too_many_others(self):
        # x, x>>n and out>>63 are words as well, and each step makes two. So this is as long as a chain can be.
        most, top = (bit_sets.DEEP-3)//2, "out>>63 & 1 == x>>n>>63 & 1"

        def ask(claim, steps, local=False):
            source = (f"pub fn f(x:u64,n:usize)->u64 !{{}}\n requires n<64\n ensures {claim}\n= {{\n let mut y=x>>n\n"
                      + " y=y^(y>>1)\n"*steps+" y\n}\n")
            return self.query(source, evidence=certificates.Evidence(no_z3=True) if local else None)[1]
        for local in (False, True):
            self.assertIsNone(ask(top, most, local))
            self.assertIsNone(ask("n<64", most+1, local))  # The ordinary rules can still prove what they know.
        # The bit rules still stop here. A separate solver can now prove
        # the claim on the ordinary representation of the word.
        with patch.object(second_tries, "WAYS", ()):
            error = ask(top, most+1)
            self.assertEqual((error["code"], error["line"]), ("unknown", 3))
            with patch.object(bit_sets, "BITS", 10):
                self.assertIsNone(ask(top, 2))
                self.assertEqual(ask(top, 20)["code"], "unknown")
        self.assertIsNone(ask(top, most+1))
        with patch.object(bit_sets, "BITS", 10):
            self.assertIsNone(ask(top, 20))

    def test_marks_of_a_part_of_a_text(self):
        shape = """pub fn f(s set:Bytes,a b:usize)->u64 !{{}}
  requires a<=b && b<=s.len
  ensures all(0,64,|k| (out>>k & 1 != 0) == ({}))
= mark_any(s[a..b],0,set)
"""
        self.holds(shape.format("a+k<b && contains(set,s[a+k])"))
        self.fails(shape.format("a+k<s.len && contains(set,s[a+k])"))
        self.fails(shape.format("a+k<b && contains(set,s[k])"))
        program, error = self.query(shape.format("true || k==0").replace("[a..b],0", "[a..b],1"))
        self.assertEqual((error["code"], error["witness"]), ("out_of_bounds", "input"))
        with self.assertRaisesRegex(evaluate.Stopped, "search offset out of range"):
            evaluate.call(program, next(f for f in program.functions.values() if f.name == "f"), error["inputs"])

    def test_marks_near_the_end_of_a_text(self):
        source = "pub fn f(s:Bytes,from:usize,c:u8)->Bool !{}\n requires from<=s.len\n ensures out\n= true\n" \
                 "pub fn one(s:Bytes,from:usize,c:u8)->u64 !{} = mark_byte(s,from,c)\n" \
                 "pub fn any(s:Bytes,from:usize,set:Bytes)->u64 !{} = mark_any(s,from,set)\n" \
                 "fn main()->Unit = ()\n"
        self.source.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        program = contracts.Program(focus_proof.native([*command, "--proof-input"]))
        functions = {f.name: f for f in program.functions.values()}
        draw = random.Random(3)

        def text(cells):
            return {"len": len(cells), "default": 0, "items": [[i, c] for i, c in enumerate(cells)]}
        for size, stops in product((0, 1, 63, 64, 65, 200), (b"", b"a", b"ab", b"aab")):
            cells = draw.choices(b"abcd", k=size)
            calls = [("any", {"set": text(stops)})]
            if len(stops) == 1:
                calls.append(("one", {"c": stops[0]}))
            for start in {0, 1, size//2, size, size+1}:
                want = sum(1 << k for k, c in enumerate(cells[start:start+64]) if c in stops)
                for name, last in calls:
                    inputs = {"s": text(cells), "from": start, **last}
                    if start > size:
                        with self.assertRaisesRegex(evaluate.Stopped, "search offset out of range"):
                            evaluate.call(program, functions[name], inputs)
                    else:
                        self.assertEqual(evaluate.call(program, functions[name], inputs), {"out": want})
        self.fails(source.replace("= true\n", "= mark_byte(s,from,c)!=1\n"))


if __name__ == "__main__":
    unittest.main()
