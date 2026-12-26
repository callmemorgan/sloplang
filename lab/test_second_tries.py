"""What happens to a question that Z3's quick first try leaves open."""

from pathlib import Path
import random
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import contracts, focus_proof, second_tries, test_focus_proof as focus, verified


# Each of these is right, and the first try used to be the only one.
SWAP = """pub fn swap_bytes(n:u32)->u32 !{}
 ensures out&255==n>>24 && out>>24==n&255
 ensures (out>>8)&255==(n>>16)&255 && (out>>16)&255==(n>>8)&255
= n<<24|(n&65280)<<8|(n>>8)&65280|n>>24
"""
HEX = """fn value(c:u8)->u8 !{}
 ensures out==(if 48<=c && c<=57 then c-48 else if 97<=c && c<=102 then c-87 else 255)
= if c>=48 && c<=57 then c-48 else if c>=97 && c<=102 then c-87 else 255

pub fn parse_hex(in src:[u8])->u32 !{}
 requires src.len<8
 ensures out<1<<4*src.len
= {
 let mut n:u32=0
 for i in 0..src.len
  invariant n<1<<4*i
 {
  let d=value(src[i])
  if d==255 { return 0 }
  n=n<<4|u32(d)
 }
 n
}
"""
XOR = """pub fn xor_bytes(mut data:[u8],key:u8)->Unit !{state}
 ensures all(0,data.len,|i| data[i]==old(data[i])^key)
= {
 for i in 0..data.len
  invariant all(0,data.len,|j| data[j]==(if j<i then old(data[j])^key else old(data[j])))
 {
  let c=data[i]
  data.set(i,c^key)
 }
}
"""
TRANSPOSE = """pub fn transpose(in src:[u32],rows columns:usize,mut dst:[u32])->Unit !{state}
 requires rows<=1000 && columns<=1000 && src.len==rows*columns && dst.len==src.len
 ensures all(0,rows,|r| all(0,columns,|c| dst[c*rows+r]==src[r*columns+c]))
= {
 for r in 0..rows
  invariant all(0,r,|a| all(0,columns,|c| dst[c*rows+a]==src[a*columns+c]))
 {
  for c in 0..columns
   invariant all(0,r,|a| all(0,columns,|b| dst[b*rows+a]==src[a*columns+b]))
   invariant all(0,c,|b| dst[b*rows+r]==src[r*columns+b])
  { dst.set(c*rows+r,src[r*columns+c]) }
 }
}
"""


NIBBLES = """pub fn pack_nibbles(in src:[u8],mut dst:[u8])->Unit !{state}
 requires src.len==2*dst.len && all(0,src.len,|i| src[i]<16)
 ensures all(0,dst.len,|i| dst[i]>>4==src[2*i] && dst[i]&15==src[2*i+1])
= {
 for i in 0..dst.len
  invariant all(0,i,|j| dst[j]>>4==src[2*j] && dst[j]&15==src[2*j+1])
 { dst.set(i,src[2*i]<<4|src[2*i+1]) }
}
"""


def answers(*facts, way=None, logic="AUFNIA", limit=100_000):
    ways = second_tries.WAYS if way is None else ((way, 10),)
    with patch.object(second_tries, "WAYS", ways):
        return second_tries.ask(facts, logic, limit, second_tries.FUNCTION*limit)


def power(n):
    """How the verifier writes 1<<n."""
    term = z3.IntVal(0)
    for k in reversed(range(8)):
        term = z3.If(n == k, z3.IntVal(1 << k), term)
    return term


class Words(unittest.TestCase):
    """The translation has to give every integer term its exact value."""

    def test_random_terms_have_the_same_value_over_words(self):
        rng, kinds = random.Random(5), set()
        for round_ in range(150):
            spans = [(0, 0), (0, 255), (-128, 127), (-3, 9), (0, 2**32-1), (-2**63, 2**63-1), (0, 2**64-1)]
            names = {z3.Int(f"x{i}"): rng.choice(spans) for i in range(4)}
            facts = [part for x, (low, high) in names.items() for part in (low <= x, x <= high)]
            terms, tests = [*names, z3.IntVal(rng.randrange(-300, 300))], [z3.Bool("p")]
            for _ in range(12):
                a, b = rng.choice(terms), rng.choice(terms)
                n = rng.choice((1, 2, 3, 7, 10, 16, 256, 1000, 65536))
                terms.append(rng.choice((
                    lambda: a+b, lambda: a-b, lambda: -a, lambda: a*rng.choice((-3, 2, 5, 256)), lambda: a/n,
                    lambda: a%n, lambda: z3.If(rng.choice(tests), a, b), lambda: a/(b%n+1), lambda: a%(b%n+1),
                    lambda: z3.BV2Int(z3.Int2BV(a, 8) ^ ~z3.Int2BV(b, 8), is_signed=True), lambda: z3.BV2Int(z3.Int2BV(a, 90) & z3.Int2BV(b, 90)),
                    lambda: z3.BV2Int(z3.If(rng.choice(tests), z3.Int2BV(a, 16), z3.Int2BV(b, 16) << 3)),
                    lambda: a*power(b%5), lambda: power(b%4)*a, lambda: a/power(b%8), lambda: a%power(b%6)))())
                a, b = rng.choice(terms), rng.choice(terms)
                p, q = rng.choice(tests), rng.choice(tests)
                tests.append(rng.choice((
                    lambda: a <= b, lambda: a < b, lambda: a >= b, lambda: a > b, lambda: a == b, lambda: a != b,
                    lambda: z3.Not(p), lambda: z3.And(p, q), lambda: z3.Or(p, q), lambda: z3.Implies(p, q),
                    lambda: z3.Xor(p, q), lambda: p == q))())
            result = z3.Int("result")
            try:
                words = second_tries.Words([*facts, result == 0, terms[-1] == result, tests[-1] == tests[-1]])
            except second_tries.Unfit:
                continue  # Too wide.
            inner = {node.get_id(): word for node, word in words.names}
            for _ in range(20):
                values = {x: rng.choice((low, high, rng.randint(low, high))) for x, (low, high) in names.items()}
                chosen = [(x, z3.IntVal(n)) for x, n in values.items()]
                flag = z3.BoolVal(rng.random() < .5)
                over = [(inner[x.get_id()], z3.BitVecVal(n, words.width)) for x, n in values.items() if x.get_id() in inner]
                for term in terms:
                    if term.get_id() not in words.terms:
                        continue
                    exact = z3.simplify(z3.substitute(term, *chosen, (z3.Bool("p"), flag))).as_long()
                    word = z3.simplify(z3.substitute(words.terms[term.get_id()], *over, (z3.Bool("p"), flag)))
                    self.assertEqual(word.as_signed_long(), exact, (round_, term))
                    low, high = words.spans[term.get_id()]
                    self.assertTrue(low <= exact <= high, (round_, term))
                    kinds.add(term.decl().kind())
        self.assertLessEqual({z3.Z3_OP_ADD, z3.Z3_OP_SUB, z3.Z3_OP_UMINUS, z3.Z3_OP_MUL, z3.Z3_OP_IDIV, z3.Z3_OP_MOD,
                              z3.Z3_OP_ITE, z3.Z3_OP_BV2INT}, kinds)

    def test_terms_without_an_exact_form_stay_out(self):
        x, y, a = z3.Int("x"), z3.Int("y"), z3.Array("a", z3.IntSort(), z3.IntSort())
        near, f = [0 <= x, x <= 9], z3.Function("f", z3.IntSort(), z3.IntSort())
        # Nothing limits y or a function. A divisor of zero has no value. An array has no width.
        for fact in (y > x, f(x) <= 9, z3.Product([x]*8) == 1, x/(x-1) == 3, x%x == 0,
                     z3.Store(a, x, 1)[0] == 1, z3.ForAll(y, y*y >= x), z3.ToReal(x) > .5):
            with self.subTest(fact=fact):
                words = second_tries.Words([*near, fact])
                self.assertEqual(len(words.questions), 2)
        huge = [*near, x*2**200 == 8]
        self.assertRaises(second_tries.Unfit, second_tries.Words, huge)

    def test_an_example_has_to_meet_the_facts_that_were_left_out(self):
        x, y, z, a = z3.Int("x"), z3.Int("y"), z3.Int("z"), z3.Array("a", z3.IntSort(), z3.IntSort())
        near = 0 <= x, x <= 9
        for facts, want in (((y > x, x == 5), z3.sat), ((y > x, x == 5, x == 6), z3.unsat), ((y > x, z > y, z < y), z3.unknown),
                            ((z3.ForAll(y, a[y] == x), a[3] == 7, x == 7), z3.sat), ((z3.ForAll(y, a[y] == x), a[3] != x), z3.unknown)):
            with self.subTest(facts=facts):
                answer, model, *_ = answers(*near, *facts, way=second_tries.over_words)
                self.assertEqual(answer, want)
                if want == z3.sat:
                    self.meets(model, *near, *facts)

    def meets(self, model, *facts):
        for fact in facts:
            solver = z3.Solver(ctx=model.ctx)
            solver.add(z3.Not(model.eval(fact.translate(model.ctx), model_completion=True)))
            self.assertEqual(solver.check(), z3.unsat, fact)

    def test_a_choice_by_number_leaves_out_what_the_number_rules_out(self):
        n, y = z3.Ints("n y")
        powers = power(n)
        twice = z3.If(n == 2, z3.IntVal(5), z3.If(n == 2, z3.IntVal(9), z3.If(n == 3, z3.IntVal(6), z3.IntVal(7))))
        mixed = z3.If(n == 2, z3.IntVal(5), z3.If(y == 3, z3.IntVal(6), z3.IntVal(7)))
        for low, high, term, want in ((0, 7, powers, (1, 128)), (0, 3, powers, (1, 8)), (2, 2, powers, (4, 4)),
                                      (0, 8, powers, (0, 128)), (-1, 2, powers, (0, 4)), (2, 3, twice, (5, 6)),
                                      (2, 4, twice, (5, 7)), (3, 2, powers, (0, 0)), (3, 0, twice, (7, 7)),
                                      (2, 3, mixed, (5, 7)), (2, 2, mixed, (5, 5))):
            with self.subTest(low=low, high=high, term=term):
                words = second_tries.Words([low <= n, n <= high, 0 <= y, y <= 9, term == 4])
                self.assertEqual(words.spans[term.get_id()], want)
        # The divisor can't be zero for these shifts.
        self.assertEqual(answers(0 <= n, n <= 7, 0 <= y, y <= 999, y%powers >= powers, way=second_tries.over_words)[0], z3.unsat)
        self.assertEqual(answers(0 <= n, n <= 8, 0 <= y, y <= 999, y%powers >= powers, way=second_tries.over_words)[0], z3.unknown)

    def test_one_name_can_limit_the_next(self):
        a, b, c, d = z3.Ints("a b c d")
        words = second_tries.Words([c < b, b <= a+1, a <= 9, 0 <= c, 3 <= d, d != c])
        self.assertEqual([words.limits.get(x.get_id(), (None, None)) for x in (a, b, c, d)], [(None, 9), (None, None), (0, None), (3, None)])
        words = second_tries.Words([c < b, b <= a+1, a <= 9, 0 <= a, 0 <= c, 2 <= b, d == b-c])
        self.assertEqual([words.limits.get(x.get_id(), (None, None)) for x in (a, b, c, d)], [(0, 9), (2, 10), (0, 9), (-7, 10)])

    def test_arrays_keep_their_writes_and_the_range_of_their_type(self):
        a, i, n = z3.Array("a", z3.IntSort(), z3.IntSort()), z3.Int("i"), z3.Int("n")
        near = 0 <= i, i <= 9, 0 <= n, n <= 9
        typed = z3.ForAll(i, z3.And(0 <= a[i], a[i] <= 255))
        some = z3.ForAll(i, z3.Implies(0 <= i, z3.And(0 <= a[i], a[i] <= 255)))
        shifted = z3.ForAll(i, z3.And(0 <= a[i+1], a[i+1] <= 255))
        later = z3.Store(a, i, 7)
        for facts, want in (((typed, a[n] == 256), z3.unsat), ((typed, a[n]/16 > 15), z3.unsat),
                            ((typed, a[n] == 255), z3.sat), ((some, a[n] == 256), z3.unknown),
                            ((shifted, a[n] == 256), z3.unknown), ((typed, a[i] == 1, a[n] == 2, i == n), z3.unsat),
                            ((typed, later[n] != 7, n == i), z3.unsat), ((typed, later[n] != a[n], n != i), z3.unsat),
                            ((typed, later[n] != 7), z3.sat), ((typed, later == a, a[i] != 7), z3.unknown),
                            ((typed, z3.If(n > 3, later, a)[i] > 255), z3.unsat)):
            with self.subTest(facts=facts):
                self.assertEqual(answers(*near, *facts, way=second_tries.over_words)[0], want)

    def test_translated_names_cannot_alias_existing_words(self):
        x = z3.Int("x")
        named = z3.BitVec("word!0", 3)
        result, model, *_ = answers(x == 1, named == 0, way=second_tries.over_words, logic="ALL")
        self.assertEqual(result, z3.sat)
        self.meets(model, x == 1, named == 0)

    def test_an_example_over_words_is_an_example_over_integers(self):
        x, y, p = z3.Int("x"), z3.Int("y"), z3.Bool("p")
        facts = [-128 <= x, x <= 127, -128 <= y, y <= 127, x/16 == -3, y == 3*x+40, p == (y < -100)]
        answer, model, *_ = answers(*facts, way=second_tries.over_words)
        self.assertEqual(answer, z3.sat)
        self.meets(model, *facts)


class Places(unittest.TestCase):
    """A fact about a range is used at the index where the claim has to fail."""

    def test_each_result_follows_from_the_fact(self):
        a, i, j, n = z3.Array("a", z3.IntSort(), z3.IntSort()), z3.Int("i"), z3.Int("j"), z3.Int("n")
        p, q = z3.Bools("p q")
        rising = z3.ForAll(i, z3.Implies(z3.And(0 <= i, i < n), z3.ForAll(j, z3.Implies(z3.And(i <= j, j < n), a[i] <= a[j]))))
        small = z3.ForAll(i, a[i] < 9)
        x, y, more = z3.Ints("x y more")
        places = [x, y]
        wide = z3.ForAll(i, z3.Implies(i < n, a[more+i] < a[2*i]))
        for fact, count in ((rising, 6), (z3.Implies(p, small), 2), (z3.Or(p, small, rising), 8), (z3.And(small, q), 2),
                            (z3.Implies(z3.Not(small), p), 2), (z3.Not(z3.Implies(small, p)), 2), (z3.Implies(small, p), 0),
                            (z3.Not(small), 0), (small == p, 0), (z3.ForAll([i, j], a[i] <= a[j]+i), 4)):
            self.follow(fact, places, [], count)
        for fact, seen, count in ((wide, [more+(n+1), 2*n, n, n+more, a[more]], 3), (wide, [more+x], 1), (small, [n+1, y], 3),
                                  (z3.Implies(small, p), [n], 0), (rising, [n], 8)):
            self.follow(fact, places if fact is not wide else [x], seen, count)

        def cell(row, column):
            return z3.Implies(row < column, a[row*10+column] == 0)
        found = second_tries.placed(z3.ForAll([i, j], cell(i, j)), places, [x*10+(y+1), y*10+x, x])
        self.assertEqual({str(claim) for claim in found}, {str(cell(*at)) for at in ((x, x), (x, y), (y, x), (y, y), (x, y+1))})

    def follow(self, fact, places, seen, count):
        with self.subTest(fact=fact, seen=seen):
            found = list(second_tries.placed(fact, places, seen))
            self.assertEqual(len(found), count)
            for claim in found:
                solver = z3.Solver()
                solver.add(fact, z3.Not(claim))
                self.assertEqual(solver.check(), z3.unsat)

    def test_choices_use_the_sort_of_each_binder(self):
        i, flag = z3.Int("i"), z3.Bool("flag")
        claim = z3.ForAll(i, i+i >= i)
        self.assertEqual(list(second_tries.placed(claim, [flag], [])), [])
        self.assertEqual(len(list(second_tries.placed(claim, [i, flag], []))), 1)

    def test_a_fresh_index_is_distinct_from_existing_names_in_a_new_context(self):
        i, at = z3.Ints("i at!0")
        fact = z3.Not(z3.ForAll(i, i == at))
        result, _, *_ = answers(fact, way=second_tries.by_places)
        self.assertEqual(result, z3.sat)

    def test_whole_range_names_can_only_refute_and_distinct_claims_stay_distinct(self):
        i, n = z3.Ints("i n")
        a = z3.Array("a", z3.IntSort(), z3.IntSort())
        small = z3.ForAll(i, z3.Implies(i < n, a[i] < 9))
        other = z3.ForAll(i, z3.Implies(i < n, a[i] < 8))
        # A single truth value stands for a whole claim, even across
        # different uses. A model of that abstraction proves nothing.
        for fact, answer in ((z3.Not(small), z3.unsat), (z3.Not(other), z3.unknown),
                             (a[0] == 10, z3.unknown), (z3.Bool("range!0"), z3.unknown)):
            self.assertEqual(second_tries.by_claims([fact], [small], "AUFLIA", 10000), (answer, None))

    def test_two_ranges_share_a_truth_value_only_at_equal_endpoints(self):
        i, n, m = z3.Ints("i n m")
        a = z3.Array("a", z3.IntSort(), z3.IntSort())

        def clear(end):
            return z3.ForAll(i, z3.Implies(z3.And(0 <= i, i < end), a[i] == 0))

        for relation, expected in ((n == m, z3.unsat), (n < m, z3.unknown)):
            result = second_tries.by_claims([relation, clear(n)], [z3.Not(clear(m))],
                                            "AUFLIA", 10000, (n, m))
            self.assertEqual(result, (expected, None))

    def test_naming_an_index_changes_no_answer(self):
        a, i, n, p = z3.Array("a", z3.IntSort(), z3.IntSort()), z3.Int("i"), z3.Int("n"), z3.Bool("p")
        small = z3.ForAll(i, z3.Implies(z3.And(0 <= i, i < n), a[i] < 9))
        for fact, count in ((small, 0), (z3.Not(small), 1), (z3.Or(p, z3.Not(z3.And(small, p))), 1),
                            (z3.Implies(small, p), 1), (small == p, 0), (z3.Not(z3.Implies(p, small)), 1),
                            (z3.Not(small == p), 1), (z3.Not(p == z3.Not(small)), 1)):
            for more in ((), (n == 0,), (z3.Not(p), n > 5), (p, a[3] == 10, n == 4), (z3.K(z3.IntSort(), z3.IntVal(1)) == a,)):
                with self.subTest(fact=fact, more=more):
                    places = []
                    named = second_tries.opened(fact, places)
                    self.assertEqual(len(places), count)
                    verdicts = []
                    for form in (fact, named):
                        solver = z3.Solver()
                        solver.add(form, *more)
                        verdicts.append(solver.check())
                    self.assertEqual(*verdicts)
                    self.assertNotEqual(verdicts[0], z3.unknown)


class Budget(unittest.TestCase):
    def endless(self):
        """Every instance of this claim makes two more."""
        f, x = z3.Function("f", z3.IntSort(), z3.IntSort()), z3.Int("x")
        return (z3.ForAll(x, f(f(x)+1) > f(x+1)+f(x+2)+x, patterns=[f(x)]), f(0) == 0)

    def test_steps_and_not_the_clock_end_a_try(self):
        facts = self.endless()
        runs = {answers(*facts, limit=3_000)[2] for _ in range(3)}
        self.assertEqual(len(runs), 1)
        self.assertLess(runs.pop(), 1.1*3_000*sum(times*(len(second_tries.RETRY_SEEDS) if way is second_tries.restart else 1)
                                                for way, times in second_tries.WAYS))

    def test_a_restart_uses_each_fixed_seed_until_the_first_decision(self):
        x = z3.Int("x")
        result = (z3.unknown, None)
        with patch.object(second_tries, "run", side_effect=[result, (z3.unsat, None)]) as run:
            self.assertEqual(answers(x != x)[0], z3.unsat)
        self.assertEqual([call.kwargs["seed"] for call in run.call_args_list], [1, 2])

    def test_a_function_has_one_allowance_for_all_its_questions(self):
        facts = self.endless()
        self.assertEqual(second_tries.ask(facts, "AUFLIA", 1000, 0), (z3.unknown, None, 0, "function"))
        answer, _, steps, reason = second_tries.ask(facts, "AUFLIA", 10_000, 150_000)
        self.assertEqual((answer, reason), (z3.unknown, "function"))
        self.assertLess(steps, 170_000)

    def test_a_way_that_gave_up_early_gets_no_second_turn(self):
        asked = []

        def early(facts, points, logic, limit):
            asked.append(limit)
            return z3.unknown, None

        def late(facts, points, logic, limit):
            asked.append(limit)
            return second_tries.for_logic(facts, points, logic, limit)
        with patch.object(second_tries, "WAYS", ((early, 1), (late, 1), (early, 5), (late, 2))):
            second_tries.ask(self.endless(), "AUFLIA", 10_000, 10**6)
        self.assertEqual(asked, [10_000, 10_000, 20_000])

    def test_running_out_of_memory_leaves_the_question_open(self):
        # Z3's memory ceiling applies to the entire process. Start with
        # no solver contexts or allocations left over from earlier tests.
        script = "from lab.test_second_tries import Budget\nBudget().check_memory_limit()"
        subprocess.run([sys.executable, "-c", script], cwd=focus.ROOT, check=True, timeout=90)

    def check_memory_limit(self):
        try:
            z3.set_param("memory_max_size", 200)
            answer, model, _, reason = answers(*self.endless(), limit=100_000_000, way=second_tries.by_places)
            self.assertEqual((answer, model, reason), (z3.unknown, None, "memory"))
            x = z3.Int("x")
            self.assertEqual(answers(x > 3)[0], z3.sat)
        finally:
            z3.set_param("memory_max_size", contracts.MEMORY)

    def test_tiny_allowance_never_starts_an_unlimited_check(self):
        x = z3.Int("x")
        with patch.object(second_tries, "run", side_effect=AssertionError("no room")):
            self.assertEqual(second_tries.over_words([x == 1], [], "QF_LIA", 9), (z3.unknown, None))

    def test_other_errors_still_stop_the_proof(self):
        def for_logic(*_):
            raise z3.Z3Exception("interrupted")
        with self.assertRaisesRegex(z3.Z3Exception, "interrupted"):
            answers(z3.Int("x") > 3, way=for_logic)


class Programs(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp

    def prove(self, source, cache=None):
        self.entry.write_text(source)
        name = source.split("pub fn ")[1].split("(")[0]
        command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry, subject=name)
        return verified.prove_unit(command, cache, library=True)[1]

    def refuse(self, source, code, cache=None):
        with self.assertRaises(verified.Failure) as caught:
            self.prove(source, cache)
        self.assertEqual(caught.exception.fields["code"], code, caught.exception.fields)
        return caught.exception.fields

    def first_try_only(self):
        return patch.object(second_tries, "WAYS", ())

    def test_right_programs_that_the_first_try_leaves_open(self):
        for source in (SWAP, HEX, XOR, TRANSPOSE, NIBBLES):
            with self.subTest(source=source.split("(")[0]):
                with self.first_try_only():
                    self.refuse(source, "unknown")
                self.prove(source)

    def test_wrong_versions_get_a_counterexample(self):
        bad = self.refuse(SWAP.replace("&65280|n>>24", "&255|n>>24"), "postcondition")
        n, out = bad["inputs"]["n"], bad["outcome"]["out"]
        self.assertNotEqual(out, int.from_bytes(n.to_bytes(4, "big"), "little"))
        for change in ("<<3|", "<<4&"):
            self.refuse(NIBBLES.replace("<<4|", change), "invariant_step")
        bad = self.refuse(HEX.replace("n<<4|", "n<<5|"), "invariant_step")
        self.assertEqual(bad["witness"], "induction")

    def test_checked_local_retry_can_prove_a_claim_but_does_not_invent_a_model(self):
        source = "pub fn same(x:u8)->u8 !{} ensures out==x = x"
        with (patch.object(contracts.Check, "check", return_value=z3.unknown),
              patch.object(second_tries, "ask", return_value=(z3.unknown, None, 0, "steps"))):
            # Only the first open question gets a local retry. A witness
            # that requires is feasible does not also prove the body.
            error = self.refuse(source, "unknown")
            self.assertIn("hasn't checked the body", error["help"])
        original = contracts.Check.prove

        def interrupt(check, *args, **options):
            with (patch.object(check, "check", return_value=z3.unknown),
                  patch.object(second_tries, "ask", return_value=(z3.unknown, None, 0, "steps"))):
                return original(check, *args, **options)

        with patch.object(contracts.Check, "prove", interrupt):
            self.assertEqual(self.prove(source)["retry_routes"], ["local_ranges"])
            self.refuse(source.replace("out==x", "out!=x"), "unknown")

    def test_an_open_question_reports_the_claim_and_the_limit(self):
        with self.first_try_only():
            error = self.refuse(SWAP, "unknown")
        self.assertEqual((error["detail"], error["obligation"]), ("steps", "postcondition"))
        self.assertIn("postcondition", error["message"])
        self.assertIn("lemma", error["help"])
        self.assertEqual(focus_proof.explain(error).count(error["help"]), 1)

    def test_a_short_witness_does_not_need_a_model_in_the_shared_context(self):
        source = """pub fn pick(in left right:[usize],root:usize)->usize !{}
 requires left.len==right.len && root<left.len
 requires all(0,left.len,|i| left[i]<=i)
 requires all(0,right.len,|i| right[i]<=i)
 ensures out<=root
= if left[root]<right[root] then left[root] else right[root]
"""
        with patch.object(z3.ModelRef, "translate", side_effect=AssertionError("unused model")):
            self.prove(source)
            self.prove(source.replace("left[i]<=i)\n requires all(0,right.len,|i|", "left[i]<=i &&"))

    def test_small_slices_cannot_establish_a_proof_or_an_empty_domain(self):
        source = """pub fn length(in xs:[u8])->usize !{}
 requires all(0,xs.len,|i| xs[i]!=0)
 ensures out==xs.len
= xs.len
"""
        self.prove(source.replace("requires", "requires xs.len>2\n requires"))
        self.refuse(source.replace("requires", "requires xs.len>2 && xs.len<3\n requires"), "empty_domain")
        error = self.refuse(source.replace("= xs.len", "= if xs.len<=2 then xs.len else 0"), "postcondition")
        self.assertGreater(error["inputs"]["xs"]["len"], 2)

    def test_the_answer_does_not_depend_on_earlier_functions(self):
        other = SWAP.replace("pub fn swap_bytes", "fn again").replace("n&255\n", "n&255 && (n==0 ==> out==0)\n")
        alone = self.prove(SWAP)["functions"]
        self.assertEqual(self.prove(other+SWAP)["functions"][-1:], alone)

    def test_a_cache_keeps_no_open_question_and_no_other_budget(self):
        with focus_proof.ProofCache(self.root / "cache", focus.SLOPC) as cache:
            with self.first_try_only():
                self.refuse(SWAP, "unknown", cache)
            self.prove(SWAP, cache)
            self.assertEqual(cache.stats(self.prove(SWAP, cache)["functions"])["cache"], "hit")
            for change in (patch.dict(contracts.OPTIONS, rlimit=90_000), patch.object(second_tries, "FUNCTION", 290),
                           patch.object(contracts, "MEMORY", 1536), patch.object(second_tries, "RETRY_SEEDS", (2,)),
                           patch.object(second_tries, "WAYS", second_tries.WAYS[:-1])):
                with self.subTest(change=change), change:
                    self.assertEqual(cache.stats(self.prove(SWAP, cache)["functions"])["reused"], 0)


if __name__ == "__main__":
    unittest.main()
