"""Linked range claims need fresh proofs about the actual instructions."""

from itertools import product
import random
import shutil
import unittest
from unittest.mock import patch

import z3

from lab import (address_ranges, certificates, certified_exit, codeproof, integer_kernel as kernel,
                 integer_search, linked_ranges, machine_words, range_kernel, replay_terms as rt,
                 test_byte_contracts as binary, test_linked_proof as linked, test_verified as builds,
                 test_wasm_proof as fixtures, verified, wasm_proof)
from tools import certify


PAIRS = builds.EXAMPLES / "pairs.slop"
NAME = "complete_pairs"
WASI = PAIRS.with_name("pairs-wasm.proof")
LIB = PAIRS.with_name("pairs-native.proof")
FLAGS = ("--export", NAME)
WASM = ("wasm", PAIRS, "--proof", WASI, *FLAGS)
LIBRARY = ("lib", PAIRS, "--proof", LIB, *FLAGS)
RIGHT = bytes.fromhex("20 00 41 01 76")  # x >> 1 unsigned
WRONG = bytes.fromhex("20 00 20 00 41 01 76 6b")  # x - (x >> 1)


def claim(i, lo, hi, body):
    return rt.ForAll(i, rt.Implies(rt.And(i>=lo, i<hi), body))


def decide(expr):
    return linked_ranges.answer(rt.encode([expr]), kernel.Budget())


class Computed:
    """An array described by an expression for the element at each index."""
    def __init__(self, at):
        self.at = at

    def __getitem__(self, index):
        return self.at(index)


ARRAYS = {z3.Z3_OP_CONST_ARRAY: "fill", z3.Z3_OP_STORE: "store"}


def python(ops, term, bound=()):
    """Write a term of either language as a Python expression. Its ranges cover a few small indexes."""
    op, args = address_ranges.operands(ops, term)
    if ops is z3 and z3.is_app(term):
        op = ARRAYS.get(term.decl().kind(), op)
    if op in ("forall", "lambda"):
        name, body = args if ops is rt else (f"k{len(bound)}", term.body())
        body = python(ops, body, (*bound, name))
        if op == "lambda" or ops is z3 and term.is_lambda():
            return f"Computed(lambda {name}: {body})"
        return f"all({body} for {name} in range(-10, 60))"
    if ops is rt and op in ("Int", "int", "bool", "array"):
        return str(args[0])
    if ops is z3 and z3.is_var(term):
        return bound[-1-z3.get_var_index(term)]
    if not args:
        return str(term)
    left, *rest = (str(arg) if isinstance(arg, str) else python(ops, arg, bound) for arg in args)
    if op in ("read", "select"):
        return f"{left}[{rest[0]}]"
    if op in ("if", "array_if"):
        return f"({rest[0]} if {left} else {rest[1]})"
    if op == "fill":
        return f"Computed(lambda _: {left})"
    if op == "store":
        return f"Computed(lambda at: {rest[1]} if at == {rest[0]} else {left}[at])"
    if not rest:
        return f"({'not' if op == 'not' else '-'} {left})"
    if op in ("and", "or"):
        return "(" + f" {op} ".join((left, *rest)) + ")"
    return f"(not {left} or {rest[0]})" if op == "=>" else f"({left} {'==' if op == '=' else op} {rest[0]})"


class RangeProofs(unittest.TestCase):
    def test_agreement_with_nested_finite_ranges_and_either_polarity(self):
        i, j = rt.Int("i"), rt.Int("j")
        for hi, hi2, a, b, delta in product(range(-1, 3), range(-1, 3), (False, True),
                                             (False, True), (-1, 0, 1)):
            inner = claim(j, -1, hi2, i+delta<j)
            outer = claim(i, -1, hi, rt.Not(inner) if b else inner)
            expected = a ^ all(b ^ all(x+delta<y for y in range(-1,hi2)) for x in range(-1,hi))
            self.assertEqual(decide(rt.Not(outer) if a else outer), [] if expected else None)

    def test_every_machine_size_and_one_failing_index(self):
        n, i = rt.Int("n"), rt.Int("i")
        self.assertEqual(decide(rt.ForAll(i, n==37)), [37])
        for width in (8, 16, 32, 64):
            limit = 1 << width
            domain = rt.And(n>=0, n<limit)
            fits = claim(i, 0, n/2, 2*i+1 < n)
            self.assertIsNone(decide(rt.And(domain, rt.Not(fits))))
            bad = claim(i, 0, n, i!=limit-2)
            self.assertEqual(decide(rt.And(domain, rt.Not(bad))), [limit-1])
            nested = claim(i, 0, n, claim(rt.Int("j"), i, n, rt.Int("j")>=i))
            self.assertIsNone(decide(rt.And(domain, rt.Not(nested))))

    def test_low_bits_of_the_entry_status_may_be_ambiguous(self):
        out, i = rt.Int("out"), rt.Int("i")
        maxval = (1 << 64) - 1
        for predicate, expected in (
            (claim(i,0,8,i+out<8), 0),
            (claim(i,0,3,i+out<4), None),
            (rt.And(out>=256, claim(i,0,256,i+out<512)), 0),
            (claim(i,0,1,rt.Or(out==37, out==293)), 37),
            (claim(i,0,1,rt.Or(out==37, out==294)), None),
            (rt.Not(claim(i,0,1,out!=maxval)), 255),
        ):
            answers = [out>=0, out<=maxval, predicate]
            self.assertEqual(certified_exit.status(answers, out, maxval), expected)

    def test_a_binder_cannot_inherit_the_bounds_of_an_input_word(self):
        for ops in (z3, rt):
            x = ops.Int("x")
            # x%256==x holds on an eight-bit input, but not under this binder.
            term = ops.ForAll(x, x%256==x)
            simple = machine_words.simplify(ops, term, [(x,8)])
            self.assertTrue(simple.eq(term))
        self.assertIsNone(decide(simple))

    def test_no_success_from_a_missing_proof_or_an_unchecked_assignment(self):
        n, i = rt.Int("n"), rt.Int("i")
        expr = rt.And(n>=0, n<100, rt.Not(claim(i,0,n,i<98)))
        self.assertEqual(decide(expr), [99])
        with patch.object(integer_search, "assignments", return_value=iter(())), \
                patch.object(integer_search, "refutation", return_value=[]), self.assertRaises(kernel.Invalid):
            decide(expr)
        with patch.object(integer_search, "assignments", side_effect=lambda *a, **k: iter([({}, set())])), \
                self.assertRaises(kernel.Invalid):
            decide(expr)
        with patch.object(range_kernel, "MAX_INSTANCES", 0), self.assertRaises(kernel.Unsupported):
            decide(expr)
        with self.assertRaises(kernel.Unsupported):
            decide(rt.ForAll(i, rt.Bool("x")))

    def test_addresses_say_the_same_as_indexes(self):
        claims = {
            "a slice": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[p(ops)+i] < 3),
            "the index first": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[i+p(ops)] < 3),
            "steps on either side": lambda ops, i: ops.Implies(ops.And(2 <= i, i <= n(ops)), m(ops)[p(ops)+(i-2)+1] < 3),
            "a difference": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[(q(ops)+i)-p(ops)] < 3),
            "two slices": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[p(ops)+i] == m(ops)[q(ops)+i]),
            "the index as a value": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[p(ops)+i] <= i),
            "an address without a start": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[i] < 3),
            "a mirrored slice": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[p(ops)-i] < 3),
            "every other byte": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[p(ops)+2*i] < 3),
            "a range inside": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), ops.ForAll(
                ops.Int("j"), ops.Implies(ops.And(0 <= ops.Int("j"), ops.Int("j") < i),
                                          m(ops)[q(ops)+ops.Int("j")] <= m(ops)[p(ops)+i]))),
            # The inner index is unknown outside its range, so it can't become part of a start.
            "both indexes in one address": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), ops.ForAll(
                ops.Int("j"), ops.Implies(ops.And(0 <= ops.Int("j"), ops.Int("j") < n(ops)-i),
                                          m(ops)[p(ops)+(i+ops.Int("j"))] <= m(ops)[q(ops)+ops.Int("j")]))),
            "both, then one": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), ops.ForAll(
                ops.Int("j"), ops.Implies(ops.And(0 <= ops.Int("j"), ops.Int("j") < n(ops)-i),
                                          m(ops)[p(ops)+(i+ops.Int("j"))] <= m(ops)[p(ops)+i]))),
            "an inner index of the same name": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), ops.And(
                m(ops)[p(ops)+i] < 4, ops.ForAll(i, ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[q(ops)+i] < 4)))),
            # The first byte of two joined slices, and a byte of a text that is the same for every index.
            "a joined slice": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), ops.And(m(ops)[p(ops)+i] < 4, ops.Lambda(
                ops.Int("k"), ops.If(ops.Int("k") < i, m(ops)[q(ops)+ops.Int("k")], m(ops)[p(ops)+ops.Int("k")-i]))[0] < 3)),
            "a fixed text": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), m(ops)[p(ops)+i] <= ops.Lambda(
                ops.Int("k"), ops.If(ops.Int("k") < 1, m(ops)[q(ops)+ops.Int("k")], 3))[i]),
            # Here the inner index is part of the address, but only as a byte of a text.
            "a text of the inner index": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), ops.ForAll(
                ops.Int("j"), ops.Implies(ops.And(0 <= ops.Int("j"), ops.Int("j") < 2),
                                          m(ops)[p(ops)+(i+ops.K(ops.IntSort(), ops.Int("j"))[0])] < 4))),
            "an address inside a text": lambda ops, i: ops.Implies(ops.And(0 <= i, i < n(ops)), ops.Lambda(
                ops.Int("k"), m(ops)[p(ops)+i+ops.Int("k")])[1] < 3),
        }
        m = lambda ops: ops.Array("m", ops.IntSort(), ops.IntSort())
        n, p, q = (lambda ops, name=name: ops.Int(name) for name in "npq")
        rng = random.Random(34)
        for ops in (z3, rt):
            for name, claim in claims.items():
                plain, moved = (python(ops, terms.ForAll(ops.Int("i"), claim(terms, ops.Int("i"))))
                                for terms in (ops, address_ranges.Addresses(ops)))
                # Only a sum of the index and a start can become an address.
                self.assertEqual("m[k0]" in moved or "m[i]" in moved, name not in (
                    "a mirrored slice", "every other byte", "both indexes in one address", "a text of the inner index",
                    "an address inside a text"))
                answers = set()
                for _ in range(60):
                    inputs = {"Computed": Computed, "m": rng.choices(range(5), (4, 4, 4, 1, 1), k=80), "n": rng.randrange(5),
                              "p": rng.randrange(30, 40), "q": rng.randrange(40, 50)}
                    expected = eval(plain, inputs)
                    self.assertEqual(eval(moved, inputs), expected, (name, inputs))
                    answers.add(expected)
                self.assertEqual(answers, {False, True}, name)

    def test_short_ranges_say_the_same_written_out(self):
        def every(ops, name, low, high, claim):
            i = ops.Int(name)
            return ops.ForAll(i, ops.Implies(ops.And(low <= i, i < high), claim(i)))

        claims = {
            "a few bytes": lambda ops: every(ops, "i", 1, 5, lambda i: m(ops)[p(ops)+i] <= i),
            "an empty range": lambda ops: ops.And(every(ops, "i", 3, 1, lambda i: i < i), m(ops)[0] < 3),
            "a negative start": lambda ops: every(ops, "i", -2, 2, lambda i: m(ops)[p(ops)+i] < 4),
            "rows": lambda ops: every(ops, "i", 0, n(ops), lambda i: every(
                ops, "j", 0, 4, lambda j: m(ops)[p(ops)+4*i+j] < 4)),
            "rows with one good byte": lambda ops: every(ops, "i", 0, n(ops), lambda i: ops.Not(every(
                ops, "j", 0, 4, lambda j: m(ops)[p(ops)+4*i+j] < 2))),
            "short rows of a few bytes": lambda ops: every(ops, "i", 0, 3, lambda i: ops.Not(every(
                ops, "j", 0, 2, lambda j: m(ops)[p(ops)+2*i+j] == m(ops)[q(ops)+j]))),
            "an inner end that depends on the index": lambda ops: every(ops, "i", 0, 3, lambda i: every(
                ops, "j", 0, i, lambda j: m(ops)[p(ops)+i] != m(ops)[q(ops)+j])),
            "an inner index of the same name": lambda ops: every(ops, "i", 0, 3, lambda i: ops.And(
                m(ops)[p(ops)+i] < 4, every(ops, "i", 0, n(ops), lambda i: m(ops)[q(ops)+i] < 4))),
            "one byte too many": lambda ops: every(ops, "i", 0, address_ranges.SPELLED+1, lambda i: m(ops)[p(ops)-20+i] < i+4),
            "an unknown end": lambda ops: every(ops, "i", 0, n(ops), lambda i: m(ops)[p(ops)+i] < 3),
            "an end that is too large": lambda ops: every(ops, "i", 0, 2**32, lambda i: ops.Or(i >= 3, m(ops)[p(ops)+i] < 3)),
            "an end past the largest size": lambda ops: every(ops, "i", 0, 2**64, lambda i: ops.Or(i >= 3, m(ops)[p(ops)+i] < 3)),
            "a joined slice": lambda ops: every(ops, "i", 0, 3, lambda i: ops.Lambda(ops.Int("k"), ops.If(
                ops.Int("k") < i, m(ops)[q(ops)+ops.Int("k")], m(ops)[p(ops)+ops.Int("k")-i]))[1] < 4),
        }
        # How many ranges are left of each claim. One about rows of four bytes becomes four about one byte.
        stay = 0, 0, 0, 4, 1, 0, 3, 3, 1, 1, 1, 1, 0
        m = lambda ops: ops.Array("m", ops.IntSort(), ops.IntSort())
        n, p, q = (lambda ops, name=name: ops.Int(name) for name in "npq")
        rng = random.Random(36)
        for ops in (z3, rt):
            written = address_ranges.Addresses(ops, spelled=True)
            for (name, claim), left in zip(claims.items(), stay, strict=True):
                plain = python(ops, claim(ops))
                out = " and ".join(f"({python(ops, part)})" for part in address_ranges.columns(ops, claim(written)))
                self.assertEqual(out.count("range("), left, name)
                answers = set()
                for _ in range(80):
                    inputs = {"Computed": Computed, "m": rng.choices(range(5), (4, 4, 4, 1, 1), k=80), "n": rng.randrange(5),
                              "p": rng.randrange(30, 40), "q": rng.randrange(40, 50)}
                    expected = eval(plain, inputs)
                    self.assertEqual(eval(out, inputs), expected, (name, inputs))
                    answers.add(expected)
                self.assertEqual(answers, {False, True}, name)

    def test_an_array_lambda_is_not_a_universal_claim(self):
        for ops in (z3, rt):
            i, j = ops.Int("i"), ops.Int("j")
            array = ops.Lambda(i, ops.If(ops.ForAll(j, i <= j), 0, i))
            self.assertEqual(list(address_ranges.outermost(ops, array[0] == 0)), [])

    def test_what_a_range_says_about_one_number(self):
        def claims(ops):
            i, j, n, m = ops.Int("i"), ops.Int("j"), ops.Int("n"), ops.Array("m", ops.IntSort(), ops.IntSort())
            inner = ops.ForAll(j, ops.Implies(ops.And(0 <= j, j < 3), m[4*i+j] != m[i]+j))
            k, zeros = ops.Int("k"), ops.K(ops.IntSort(), ops.IntVal(0))
            yield i, ops.Implies(ops.And(0 <= i, i < n), ops.Not(inner))
            # The next inner range has an index of the same name. After that the index describes an array.
            for body in (ops.And(m[i] < 4, ops.ForAll(i, ops.Implies(ops.And(0 <= i, i < n), m[i] < 5))),
                         m[ops.K(ops.IntSort(), i)[0]] < 4, ops.Store(zeros, i, m[i])[j] < 4, ops.Store(zeros, j, i)[2] != 1,
                         ops.If(m[i] < 3, zeros, ops.K(ops.IntSort(), i))[0] < 2,
                         ops.Lambda(k, ops.If(k < i, m[k], m[k-i]))[2] < 4,
                         ops.And(m[i] < 4, ops.Lambda(i, m[i])[1] < 4)):
                yield i, ops.ForAll(j, ops.Implies(ops.And(0 <= j, j < 3), ops.Implies(ops.And(0 <= i, i < n), body)))

        rng = random.Random(37)
        for ops in (z3, rt):
            for i, body in claims(ops):
                every = ops.ForAll(i, body)
                found = [*address_ranges.outermost(ops, ops.Or(every, ops.Not(every), ops.Int("n") < 3))]
                self.assertTrue(len({id(term) if ops is rt else term.get_id() for term in found}) == 1 and found[0].eq(every))
                at = python(ops, address_ranges.instance(ops, every, ops.Int("p")+2))
                answers = set()
                for _ in range(60):
                    inputs = {"Computed": Computed, "m": rng.choices(range(6), k=300), "n": rng.randrange(6),
                              "p": rng.randrange(-2, 5)}
                    expected = eval(python(ops, body), {**inputs, "i": inputs["p"]+2})
                    self.assertEqual(eval(at, inputs), expected)
                    answers.add(expected)
                self.assertEqual(answers, {False, True})

    def test_ranges_can_read_one_memory(self):
        cells, i = rt.Array("a", "Int", "Int"), rt.Int("i")
        # An assignment is a default byte and any exceptions to it.
        self.assertEqual(decide(claim(i, 0, 3, cells[i]>=1)), [[1, []]])
        self.assertIsNone(decide(rt.And(claim(i, 0, 3, cells[i]>=1), cells[2]==0)))
        # The next byte is outside the claim, so it can still be zero.
        default, cases = decide(rt.And(claim(i, 0, 3, cells[i]>=1), cells[3]==0))[0]
        known = dict(cases)
        self.assertEqual(known.get(3, default), 0)
        self.assertTrue(all(known.get(n, default) >= 1 for n in range(3)))


class LinkedRanges(unittest.TestCase):
    call = linked.LinkedEvidence.call
    script = linked.LinkedEvidence.script
    setUp = linked.LinkedEvidence.setUp
    check = linked.LinkedEvidence.check
    error = linked.LinkedEvidence.error

    def test_replay_uses_no_linker_or_solver_and_rejects_each_direction(self):
        self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 84")
        self.output.write_bytes(fixtures.module(RIGHT, name=NAME))
        checked = self.check(*WASM, "--recheck", self.output)
        self.assertEqual(checked["exit_status"], 0)
        self.assertEqual(checked["functions"][1]["name"], NAME)
        for instructions, n, out in ((WRONG, 1, 1), (bytes.fromhex("20 00 41 02 76"), 2, 0)):
            self.output.write_bytes(fixtures.module(instructions, name=NAME))
            issue = self.error(*WASM, "--recheck", self.output, expected="code_mismatch")
            self.assertEqual(issue["inputs"], {"n": n})
            self.assertEqual(issue["abi_inputs"], [n])
            self.assertEqual(issue["outcome"], {"out": out})
        self.assertFalse((self.work/"invoked").exists())

    def test_compiler_and_replay_both_check_the_command_postcondition(self):
        self.source.write_text(PAIRS.read_text().replace("out==0", "all(0,8,|i| i+out<8)"))
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target="wasm32-wasi")
        made = certificates.Evidence()
        solved = verified.prove_unit(cmd, evidence=made)[2]
        replayed = verified.prove_unit(cmd, evidence=certificates.Evidence(made.serialize()))[2]
        for program in (solved, replayed):
            spec = codeproof.profile(program, [NAME], required=True)
            self.assertEqual(spec.status, 0)
            wasm_proof.validate(fixtures.module(RIGHT, name=NAME), spec)
            with self.assertRaises(verified.Failure) as bad:
                wasm_proof.validate(fixtures.module(WRONG, name=NAME), spec)
            self.assertEqual(bad.exception.fields["code"], "code_mismatch")

    def test_replay_rejects_an_unproved_answer_without_reporting_a_guessed_input(self):
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, PAIRS, target="wasm32-wasi")
        spec = codeproof.profile(verified.replay_unit(cmd, WASI)[2], [NAME])
        module = fixtures.module(WRONG, name=NAME)
        with patch.object(range_kernel, "check", side_effect=kernel.Invalid("bad evidence")), \
                self.assertRaises(verified.Failure) as bad:
            wasm_proof.validate(module, spec)
        self.assertEqual(bad.exception.fields["code"], "code_unknown")
        self.assertNotIn("inputs", bad.exception.fields)

    @unittest.skipUnless(linked.NATIVE, "native code proof required")
    def test_native_links_and_separate_rechecks(self):
        for cc in ("cc", "clang"):
            if not shutil.which(cc):
                continue
            self.env["CC"] = cc
            linked_proof = self.check(*LIBRARY, "-o", self.output)
            self.env["CC"] = "/no-compiler"
            self.assertEqual(linked_proof, self.check(*LIBRARY, "--recheck", self.output))
        self.source.write_text("""pub fn complete_pairs(n:usize)->usize
  ensures out==(n+1)/2
= n-n/2
""")
        self.env["CC"] = "cc"
        certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, library=NAME)
        self.check("lib", self.source, "--proof", self.proof, *FLAGS, "-o", self.output)
        issue = self.error(*LIBRARY, "--recheck", self.output, expected="code_mismatch")
        self.assertEqual(issue["inputs"], {"n": 1})

    @unittest.skipUnless(binary.ZIG, "Zig required to link a new WASI module")
    def test_zig_link_and_recheck(self):
        proof = self.check(*WASM, "--zig", binary.ZIG, "-o", self.output)
        self.assertEqual(self.check(*WASM, "--zig", "/no-linker", "--recheck", self.output), proof)
