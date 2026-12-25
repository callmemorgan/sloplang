"""Independent checks of the integer kernel and the untrusted proof search."""

import itertools
import json
import operator
import subprocess
import sys
import unittest
from pathlib import Path

import z3

from lab import (division_kernel, integer_kernel as kernel, integer_search as search, integer_terms as terms, product_kernel,
                 range_kernel, replay_terms, slice_terms)


def question(*facts):
    nodes, _ = terms.encode(facts)
    return kernel.Problem(nodes)


class IntegerProofs(unittest.TestCase):
    def test_replay_in_a_python_process_without_site_packages(self):
        x = z3.Int("x")
        nodes, _ = terms.encode([x > 7, 3*x < 24])
        steps = search.refutation(kernel.Problem(nodes), kernel.Budget())
        script = """import json, sys
from lab import integer_kernel as k
question, steps = json.load(sys.stdin)
k.Problem(question).refute(steps, k.Budget())
assert "z3" not in sys.modules
"""
        subprocess.run([sys.executable, "-S", "-c", script], check=True, timeout=10,
                       cwd=Path(__file__).resolve().parents[1], input=json.dumps([nodes, steps]).encode())

    def test_identical_expressions_with_and_without_solver_bindings(self):
        # No evaluation or solving here. Check literal dispatch, ordering
        # and sharing, including reflected operations and nested choices.
        def formulas(ops):
            x, y = ops.Int("x"), ops.Int("y")
            a, b = ops.Bool("a"), ops.Bool("b")
            numbers = [x, y, ops.IntVal(0), ops.IntVal("42"), ops.IntVal(-9),
                       x-y, x+42, x*-1, 2*x, x/2, (-x)%3, ops.If(a,x,y)]
            predicates = [a, b, ops.BoolVal(True), ops.BoolVal(False), ops.Not(b),
                          x==5, ops.And(), ops.Or()]
            compare = (operator.eq, operator.lt, operator.le, operator.ne, operator.gt, operator.ge)
            for left, right in itertools.product(numbers, repeat=2):
                for op in compare:
                    yield op(left, right)
                for op in (operator.add, operator.sub, operator.mul, operator.truediv, operator.mod):
                    yield op(left, right) == x
            for left, right in itertools.product(predicates, repeat=2):
                for op in (operator.eq, operator.ne, ops.And, ops.Or, ops.Implies):
                    yield op(left, right)
                yield ops.If(left, right, b)
            for item in numbers:
                for op in compare:
                    yield op(item, 7)
                    yield op(-7, item)
                yield 1+item == item+1
                yield 2*item == item*2
                yield 5-item == item-5

        for normal, bare in zip(formulas(z3), formulas(replay_terms), strict=True):
            self.assertEqual(terms.encode([normal])[0], replay_terms.encode([bare]))

    def test_rounding_on_negative_and_positive_bounds_and_complements(self):
        for coeff, offset in itertools.product(range(-5,6), repeat=2):
            if not coeff:
                continue
            raw = {1: coeff, 0: offset}
            row = kernel.normalize(raw)
            neg = kernel.opposite(row)
            for n in range(-10, 11):
                valid = coeff*n+offset <= 0
                self.assertEqual(row[1]*n+row.get(0, 0) <= 0, valid)
                self.assertEqual(neg[1]*n+neg.get(0, 0) <= 0, not valid)
        self.assertEqual(kernel.normalize({1:3, 2:-6, 0:5}), {1:1, 2:-2, 0:2})
        self.assertEqual(kernel.normalize({1:3, 2:-6, 0:-5}), {1:1, 2:-2, 0:-1})

    def test_only_positive_combinations_of_known_inequalities(self):
        x, y = z3.Ints("x y")
        problem = question(2*x <= 2*y+1, 2*x >= 2*y+2)
        steps = search.refutation(problem, kernel.Budget())
        problem.refute(steps, kernel.Budget())
        # 2*x <= 2*y+1 rounds to x<=y. Its opposite gives a
        # propositional contradiction without an elimination step.
        self.assertEqual(steps, [])
        problem = question(x-2*y <= 3, y<=4, x>=12)
        steps = search.refutation(problem, kernel.Budget())
        self.assertGreaterEqual(len(steps), 2)
        problem.refute(steps, kernel.Budget())
        for invalid in ([], steps[:-1], [[0,0,1]], [[-1,1,1]], [[0,3,1]], [[0,1,0]],
                        [[0,True,1]], [[0,1,"1"]], [1,[],[]], [600,[],[]], [False,[],[]]):
            with self.subTest(proof=invalid), self.assertRaises(kernel.Invalid):
                problem.refute(invalid, kernel.Budget())
        with self.assertRaises(kernel.Invalid):
            kernel.eliminate({1:3, 0:2}, {1:7}, 1)
        with self.assertRaises(kernel.Invalid):
            kernel.eliminate({1:1}, {2:-1}, 1)

    def test_substitution_retains_divisibility_before_projecting_the_quotient(self):
        x, a, b, y = z3.Ints("x a b y")
        for m in (2,3,5,17,256):
            for offset in (-1,0,1,m):
                # The inequalities specify y = ceil(3*x/100). Eliminating
                # a and b before x could hide that their remainders differ.
                facts = [x==m*a, x==m*b+offset, 3*x<=100*y, 100*y<=3*x+99]
                nodes, _ = terms.encode(facts)
                problem = kernel.Problem(nodes)
                with self.subTest(m=m, offset=offset):
                    if offset%m:
                        steps = search.refutation(problem, kernel.Budget())
                        kernel.Problem(nodes).refute(steps, kernel.Budget())
                    else:
                        with self.assertRaises(kernel.Unsupported):
                            search.refutation(problem, kernel.Budget())
                        witness = next(search.assignments(problem, kernel.Budget()))
                        words = [witness.get(var, 0) for var in problem.symbols.values()]
                        kernel.evaluate(nodes, words)

    def test_resolutions_use_earlier_clauses_and_opposite_signs(self):
        # (a or b), (!a or b), !b. Resolving on a leaves b, then
        # the last step resolves b with its negation.
        problem = kernel.Problem([("bool", True)])
        a, b = problem.atom(), problem.atom()
        start = len(problem.clauses)
        problem.clause(a,b)
        problem.clause(-a,b)
        problem.clause(-b)
        last = start+3
        first = [start, start+1, a]
        second = [last, start+2, b]
        good = ["resolve", first, second]
        problem.refute(good, kernel.Budget())
        problem.refute(["resolve", [start+1, start, -a], second], kernel.Budget())
        for invalid in (good[:1], good[:2], good+[second], ["resolve", first, []],
                        ["resolve", first, [last+1, start+2, b]],
                        ["resolve", [start,start,a], second],
                        ["resolve", [start,start+1,-a], second],
                        ["resolve", [start,start+1,b], second],
                        ["resolve", [-1,start+1,a], second],
                        ["resolve", first, [last,start+2,True]],
                        ["resolve", [True,start+1,a], second],
                        ["resolve", first, [last,start+2,0]],
                        ["resolve", first, [last,start+2,1<<2000]]):
            with self.subTest(steps=invalid), self.assertRaises(kernel.Invalid):
                problem.refute(invalid, kernel.Budget())
        with self.assertRaises(kernel.Unsupported):
            problem.refute(good, kernel.Budget(1))
        with self.assertRaises(kernel.Invalid):
            problem.refute(["resolve"]+[first]*kernel.MAX_ROWS, kernel.Budget())
        # Removing both complementary pairs at once would turn these
        # satisfiable clauses into an invalid empty clause.
        problem.clauses[start+1] = (-a, -b)
        with self.assertRaises(kernel.Invalid):
            problem.refute(["resolve", first], kernel.Budget())

    def test_resolution_search_agrees_with_every_two_variable_clause_set(self):
        for subset in range(256):
            problem = kernel.Problem([("bool", True)])
            a, b = problem.atom(), problem.atom()
            start = len(problem.clauses)
            options = [(a,), (-a,), (b,), (-b,), (a,b), (a,-b), (-a,b), (-a,-b)]
            for i, clause in enumerate(options):
                if subset & (1 << i):
                    problem.clause(*clause)
            rows = problem.clauses[start:]
            possible = any(all(x in c or y in c for c in rows)
                           for x,y in itertools.product((a,-a),(b,-b)))
            with self.subTest(subset=subset):
                if possible:
                    with self.assertRaises(kernel.Unsupported):
                        search.resolution(problem, kernel.Budget())
                else:
                    steps = search.resolution(problem, kernel.Budget())
                    self.assertEqual(steps[0], "resolve")
                    problem.refute(steps, kernel.Budget())
                    with self.assertRaises(kernel.Invalid):
                        problem.refute(steps[:-1], kernel.Budget())

    def test_boolean_splits_must_cover_both_cases(self):
        a, b = z3.Bools("a b")
        problem = question(z3.Or(a,b), z3.Or(a,~b), z3.Or(~a,b), z3.Or(~a,~b))
        trace = search.refutation(problem, kernel.Budget())
        self.assertIs(type(trace[0]), int)
        problem.refute(trace, kernel.Budget())
        for bad in ([], trace[:2], trace+[[]], [trace[0], [], None], [True, [], []],
                    [trace[0], [trace[0],[],[]], []]):
            with self.assertRaises(kernel.Invalid):
                problem.refute(bad, kernel.Budget())

    def test_integer_splits_need_both_sides_even_if_one_side_is_impossible(self):
        x = z3.Int("x")
        easy = question(x >= 2, x <= 0)
        # Manually split at 1. The two new inequalities are x<=1 and
        # x>=2. Both branches require an actual contradiction.
        trace = ["cut", 1, 1, [[0,2,1]], [[1,2,1]]]
        easy.refute(trace, kernel.Budget())
        for bad in (trace[:-1], ["cut",1,1,trace[3],[]], ["cut",1,-1,*trace[3:]],
                    ["cut",0,1,*trace[3:]], ["cut",1,True,*trace[3:]]):
            with self.assertRaises(kernel.Invalid):
                easy.refute(bad, kernel.Budget())
        # A forged range can never exclude the legal solution x=1.
        valid = question(x>=1, x<=1)
        with self.assertRaises(kernel.Invalid):
            valid.refute(["cut",1,0,[[0,2,1]],[[1,2,1]]], kernel.Budget())

    def test_exact_witnesses_include_types_and_negative_dividends(self):
        x, y = z3.Ints("x y")
        b = z3.Bool("b")
        nodes, _ = terms.encode([x == -7, y == 3, b == (x<0), x/3 == -3, x%3 == 2,
                                 z3.If(b, -x, y) == 7, z3.Implies(b, x!=y)])
        kernel.evaluate(nodes, [-7,3,True])
        for bad in ([-7,3,1], [-7,3], [-7,3,True,4], [-7,3,False], [True,3,True], [-7,4,True], None):
            with self.assertRaises(kernel.Invalid):
                kernel.evaluate(nodes, bad)

    def test_a_question_is_a_closed_typed_formula_with_one_node_for_each_unknown(self):
        # Two values for one name would prove a < a.
        a, b, s, zero, one = ("Int", "a"), ("Bool", "b"), ("array", "s"), ("int", 0), ("int", 1)
        bad = (([a, a, ("<", 0, 1)], [0, 1]), ([b, b, ("not", 1), ("and", 0, 2)], [True, False]),
               ([("bool", True), ("int", 2), ("<", 0, 1)], []), ([zero, ("not", 0)], []),
               ([zero, ("and", 0)], []), ([zero, ("not 0",)], []), ([zero, ("==", 0, 0)], []),
               ([zero, one, ("<", -2, -1)], []), ([zero, ("<", 0, 1)], []), ([zero, one, ("<", False, True)], []),
               ([zero, ("<=", 0)], []), ([a], [1]), ([], []), ([("Int", 0), zero, ("=", 0, 1)], [0]),
               ([("int", True), zero, (">", 0, 1)], []), ([("bound", 0), zero, ("=", 0, 1)], []),
               ([("bound", 1), zero, ("=", 0, 1), ("forall", 2)], []), ([("read",), zero, ("=", 0, 1)], []),
               ([("int", 0, 0), zero, ("=", 0, 1)], []), ([("bound", 1), ("bound", 0), ("=", 0, 1), ("forall", 2)], []),
               ([s, ("bound", 0), ("select", 0, 1), ("=", 2, 2)], []), ([("bool", True), zero, ("if", 0, 1, 0), ("=", 2, 1)], []),
               ([zero, ("if", 0, 0, 0), ("=", 1, 0)], []), ([zero, ("bool", True), ("if", 0, 1, 1)], []), ([s, ("=", 0, 0)], []),
               ([s, ("bool", True), ("select", 0, 1), ("=", 2, 2)], []),
               ([s, zero, ("array_if", 1, 0, 0), ("select", 2, 1), ("=", 3, 1)], []))
        for nodes, witness in bad:
            for check in (lambda: kernel.evaluate(nodes, witness), lambda: kernel.Problem(nodes), lambda: slice_terms.lower(nodes)):
                with self.subTest(nodes=nodes), self.assertRaises(kernel.Invalid):
                    check()
        kernel.evaluate([a, b, one, ("=", 0, 2), ("and", 1, 3)], [1, True])

    def test_the_cases_for_the_proved_checker_get_the_same_answers_here(self):
        # CI gives this file to the checker in proofs/kernel too.
        path = Path(__file__).resolve().parents[1]/"proofs/kernel/cases.json"
        problems = {"scalar": division_kernel.Problem, "slices": division_kernel.Problem, "model": product_kernel.ModelProblem,
                    "operand": lambda nodes, _: kernel.Problem(nodes), "linked": division_kernel.InstructionProblem}
        for case in json.loads(path.read_bytes())["questions"]:
            nodes, kind, budget = [tuple(n) for n in case["nodes"]], "witness" if "witness" in case else "refutation", kernel.Budget()
            with self.subTest(case["why"]):
                try:
                    if case["checker"] == "ranges":
                        range_kernel.check(nodes, case[kind], budget, witness=kind == "witness")
                    elif kind == "witness":
                        kernel.evaluate(slice_terms.lower(nodes), case[kind])
                    else:
                        problems[case["checker"]](slice_terms.lower(nodes), budget).refute(case[kind], budget)
                    answer = "accept"
                except kernel.Invalid:
                    answer = "reject"
                self.assertEqual(answer, case["expected"])

    def test_resource_and_profile_limits_do_not_prove_a_claim(self):
        x, y = z3.Ints("x y")
        for expression in (x*y<9, x/y==1, x%0==0, z3.ForAll([x], x==0)):
            with self.assertRaises(kernel.Unsupported):
                question(expression)
        with self.assertRaises(kernel.Unsupported):
            question(x>3, x<0).refute([], kernel.Budget(0))
        with self.assertRaises(kernel.Invalid):
            kernel.normalize(kernel.linear({0:1<<kernel.MAX_BITS}, {}))
        with self.assertRaises(kernel.Invalid):
            question(x>=2, x<=0).refute(["cut", 1, 1<<kernel.MAX_BITS, [], []], kernel.Budget())

    def test_witness_after_an_integer_projection_loses_a_remainder(self):
        x, y = z3.Ints("x y")
        nodes, _ = terms.encode([x >= -3, x <= 3, y >= -3, y <= 3,
                                 (-x+4*y-2)%5 == (5*x+7*y)/5])
        result = search.evidence(nodes, kernel.Budget())
        kernel.evaluate(nodes, result["witness"])
        a, b = result["witness"]
        self.assertTrue(-3 <= a <= 3 and -3 <= b <= 3)
        self.assertEqual((-a+4*b-2)%5, (5*a+7*b)//5)

    def test_difference_cycles_leave_sibling_branches_independent(self):
        builder = kernel.Problem([("bool", True)])
        x, y, z = (builder.integer() for _ in range(3))
        for lo, mid, hi in ((x, y, z), ({}, x, y), (x, {}, y), (x, y, {})):
            first, second = builder.le(lo, mid), builder.le(mid, hi)
            end = builder.le(lo, hi)
            state, conflict = search.differences(({}, {}, {}), builder, {first, second}, kernel.Budget())
            self.assertIsNone(conflict)
            _, item = search.differences(state, builder, {-end}, kernel.Budget())
            self.assertEqual(set(item[0]), {first, second, -end})
            # The checker derives the contradiction by eliminating only
            # variables. Zero denotes a constant, never a valid pivot.
            builder.conflict(item, kernel.Budget())
            with self.assertRaises(kernel.Invalid):
                builder.conflict([item[0], item[1][:-1]], kernel.Budget())
            _, conflict = search.differences(state, builder, {end}, kernel.Budget())
            self.assertIsNone(conflict)

    def test_adjacent_thresholds_yield_checked_implications(self):
        x, y = z3.Ints("x y")
        form = 2*x-3*y
        problem = question(form<0, form<=4, form>=8, form>17, x>=3)
        implications = list(search.ordered_bounds(problem))
        self.assertEqual(len(implications), 3)
        for literals, proof in implications:
            problem.conflict([literals, proof], kernel.Budget())
            with self.assertRaises(kernel.Invalid):
                problem.conflict([[-a for a in literals], proof], kernel.Budget())

    def test_differential_small_integer_and_boolean_formulas(self):
        x, y = z3.Ints("x y")
        flag = z3.Bool("flag")
        domain = list(itertools.product(range(-2,3), range(-2,3), (False,True)))
        successes = 0
        for k, offset, divisor in itertools.product((-3,-1,0,1,2), range(-3,4), (2,3,5)):
            lhs = z3.If(flag, k*x+y, offset-x)
            rhs = z3.If(x+y < 0, x/divisor, y%divisor)
            nodes, _ = terms.encode([x>=-2, x<=2, y>=-2, y<=2, flag==flag, lhs%divisor==rhs,
                                     x-y>=offset, z3.Or(y==offset, x<=k)])
            witnesses = []
            for a,b,take in domain:
                left = k*a+b if take else offset-a
                right = a//divisor if a+b<0 else b%divisor
                ok = left%divisor==right and a-b>=offset and (b==offset or a<=k)
                if ok:
                    kernel.evaluate(nodes, [a,b,take])
                    witnesses.append((a,b,take))
                else:
                    with self.assertRaises(kernel.Invalid):
                        kernel.evaluate(nodes, [a,b,take])
            suggested = search.evidence(nodes, kernel.Budget())
            problem = kernel.Problem(nodes)
            for constructor in (kernel.Problem, search.SearchProblem):
                learned, assignment = search.solve_cases(constructor(nodes), kernel.Budget())
                if witnesses:
                    numbers, atoms = assignment
                    a, b, condition = problem.symbols.values()
                    self.assertIn((numbers.get(a, 0), numbers.get(b, 0), condition in atoms), witnesses)
                else:
                    # Always replay with the ordinary, fully expanded problem.
                    reduced = problem.subset(learned["clauses"])
                    for conflict in learned["conflicts"]:
                        reduced.conflict(conflict, kernel.Budget())
                    reduced.refute(learned["steps"], kernel.Budget())
            if witnesses:
                self.assertIn(tuple(suggested["witness"]), witnesses)
                kernel.evaluate(nodes, suggested["witness"])
                with self.assertRaises(kernel.Unsupported):
                    search.refutation(problem, kernel.Budget())
            else:
                problem.refute(suggested["refutation"], kernel.Budget())
                successes += 1
        self.assertTrue(0 < successes < 105)
