"""Solver-free replay of typed slice reads, aliases and data-dependent indices."""

from itertools import product
import json
import shlex
import shutil
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, integer_kernel as kernel, integer_search, integer_terms,
                 loan_check, replay_terms, slice_terms, test_policy as policy, test_verified as builds, verified)
from tools import certify


WINDOW = builds.EXAMPLES / "window.slop"
SAVED = WINDOW.with_name("window-wasm.proof")
WASM = "wasm32-wasi"


class SliceTerms(unittest.TestCase):
    def test_same_selection_order_for_both_builders(self):
        def example(ops):
            a, b = (ops.Array(n, ops.IntSort(), ops.IntSort()) for n in ("xs", "ys"))
            i, j = ops.Int("i"), ops.Int("j")
            return [a[b[i]] == a[j], b[i] == j, i < j+1, b[i]+a[0] > a[i-j],
                    ops.If(i == j, a[i], b[i]) == b[i]]
        graph, variables = integer_terms.encode(example(z3))
        self.assertEqual(graph, replay_terms.encode(example(replay_terms)))
        self.assertEqual([str(v) for v in variables],
                         ["i", "ys[i]", "xs[ys[i]]", "j", "xs[j]", "xs[0]", "xs[i - j]", "xs[i]"])
        self.assertGreater(len(slice_terms.lower(graph)), len(graph))
        array = replay_terms.Array("xs", "Int", "Int")
        self.assertTrue(replay_terms.simplify(array[0]).eq(array[0]))
        self.assertFalse(array[0].eq(replay_terms.Array("ys", "Int", "Int")[0]))

    def test_consistency_is_required_even_if_the_source_does_not_ask_for_it(self):
        # Every pair of equal effective indices into xs must carry the
        # same value. ys is independent, even at the same index.
        i, j = z3.Ints("i j")
        xs, ys = (z3.Array(n, z3.IntSort(), z3.IntSort()) for n in ("xs", "ys"))
        raw, terms = integer_terms.encode([xs[i] >= -1, xs[j] >= -1, ys[i] >= -1,
                                           xs[i+j] >= -1, xs[xs[j]] >= -1])
        self.assertEqual([str(x) for x in terms],
                         ["i", "xs[i]", "j", "xs[j]", "ys[i]", "xs[i + j]", "xs[xs[j]]"])
        question = slice_terms.lower(raw)
        for a, x, b, y, z, p, q in product(range(-1, 2), repeat=7):
            cells = ((a,x), (b,y), (a+b,p), (y,q))
            consistent = all(u==v for i,u in cells for j,v in cells if i==j)
            witness = [a,x,b,y,z,p,q]
            self.assertEqual(kernel.matches(question, witness), consistent, witness)

    def test_equal_addresses_prove_equal_reads_and_are_not_interchangeable_across_arrays(self):
        xs, ys = (z3.Array(n, z3.IntSort(), z3.IntSort()) for n in ("xs", "ys"))
        i, j = z3.Ints("i j")
        same, _ = integer_terms.encode([i == j+1, xs[i] != xs[j+1]])
        different, _ = integer_terms.encode([i == j+1, xs[i] != ys[j+1]])
        impossible = slice_terms.lower(same)
        problem = kernel.Problem(impossible)
        proof = integer_search.refutation(problem, kernel.Budget())
        problem.refute(proof, kernel.Budget())
        with self.assertRaises(kernel.Invalid):
            kernel.evaluate(impossible, [1,0,3,7])
        possible = slice_terms.lower(different)
        kernel.evaluate(possible, [1,0,3,7])
        with self.assertRaises(kernel.Invalid):
            kernel.Problem(possible).refute(proof, kernel.Budget())

    def test_literal_offsets_skip_only_disjoint_addresses(self):
        xs = z3.Array("xs", z3.IntSort(), z3.IntSort())
        i = z3.Int("i")
        raw, _ = integer_terms.encode([xs[i+k] >= 0 for k in range(200)])
        self.assertEqual(len(slice_terms.lower(raw)), len(raw))
        for a, b in ((i, i+0), (i-1, i+(-1)), (1+i, i+1), (i-1, i+2-3)):
            raw, _ = integer_terms.encode([xs[a] != xs[b]])
            problem = kernel.Problem(slice_terms.lower(raw))
            problem.refute(integer_search.refutation(problem, kernel.Budget()), kernel.Budget())
        different, _ = integer_terms.encode([xs[1] != xs[0]])
        kernel.evaluate(slice_terms.lower(different), [39, 42])

    def test_no_array_equality_stores_sort_confusion_or_unbounded_growth(self):
        xs, ys = (z3.Array(n, z3.IntSort(), z3.IntSort()) for n in ("xs", "ys"))
        flags = z3.Array("flags", z3.IntSort(), z3.BoolSort())
        limits = z3.Array("limits", z3.BoolSort(), z3.IntSort())
        for expr in (xs == ys, z3.Store(xs, 0, 3)[0] == 3, flags[0], limits[True] == 0,
                     z3.If(z3.Bool("b"), xs, ys)[0] > 1):
            with self.subTest(expr=expr), self.assertRaises(kernel.Unsupported):
                integer_terms.encode([expr])
        with self.assertRaises(kernel.Unsupported):
            replay_terms.Array("flags", "Int", "Bool")
        with self.assertRaises(TypeError):
            replay_terms.Array("xs", "Int", "Int")[True]
        with self.assertRaises(kernel.Unsupported):
            raw, _ = integer_terms.encode([xs[z3.Int(f"i{k}")] >= 0 for k in range(100)])
            slice_terms.lower(raw)


class CertifiedSlices(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    script = builds.VerifiedBuild.script
    call = policy.ProofPolicy.call

    def certify(self, entry=None, name="f", target="native", *, replay=False):
        dest = {"recheck": self.output} if replay else {"output": self.output}
        return certify.certify(entry or self.source, compiler=builds.COMPILER,
                               library=name, target=target, **dest)

    def both(self, *args, **kwargs):
        made = self.certify(*args, **kwargs)
        with patch.object(z3, "SolverFor", side_effect=AssertionError("solver")), \
                patch.object(z3, "Array", side_effect=AssertionError("array builder")), \
                patch.object(integer_search, "refutation", side_effect=AssertionError("search")):
            checked = self.certify(*args, **kwargs, replay=True)
        self.assertEqual(made["functions"], checked["functions"])
        self.assertEqual(made["certificate"]["format"], certificates.SLICE_FORMAT)
        self.assertEqual(checked["certificate"]["solver_queries"], 0)
        self.assertNotIn("storage", checked)
        self.assertNotIn("executable_proof", checked)
        return checked

    def test_named_window_plain_and_generic_views_and_calls(self):
        for filename, name in (("first", "first"), ("first_or", "first_or"), ("generic_first", "large"),
                               ("lookup", "get"), ("window", "window_at")):
            for target in ("native", WASM):
                with self.subTest(file=filename, target=target):
                    checked = self.both(builds.EXAMPLES / (filename+".slop"), name, target)
                    self.assertNotIn("solver", checked)
                    self.assertEqual(checked["proved"], name)

    def test_signed_and_unsigned_cells_at_both_widths(self):
        for ty in ("u16", "u32", "u64", "usize", "i8", "i16", "i32", "i64", "isize"):
            for target in ("native", WASM):
                with self.subTest(element=ty, target=target):
                    self.source.write_text(f"""pub fn f(in xs:[{ty}],i:usize)->{ty}
 requires i<xs.len
 ensures out==xs[i]
= {{
 prove {ty}.min<=xs[i]<={ty}.max
 let tail=xs[i..xs.len]
 tail[0]
}}
""")
                    result = self.both(target=target)
                    self.assertEqual(result["functions"][0]["guarantee"], "contract")

    def test_nested_reads_and_an_index_set_by_an_earlier_read(self):
        self.source.write_text("""fn f(in xs ys:[usize])->usize
 requires xs.len>0 && xs[0]<ys.len
 ensures out==ys[xs[0]]
= ys[xs[0]]
""")
        self.both()
        self.source.write_text(self.source.read_text().replace("= ys[xs[0]]", "= xs[0]"))
        with self.assertRaises(verified.Failure) as failure:
            self.certify()
        self.assertEqual(failure.exception.fields["code"], "postcondition")
        self.assertIn("ys", failure.exception.fields["inputs"])

    def test_named_view_retains_loan_checks(self):
        seen = []

        def record(unit):
            result = check(unit)
            seen.append(result)
            return result

        check = loan_check.check
        with patch.object(loan_check, "check", record):
            self.both(WINDOW, "window_at")
        # Generation includes a fresh replay before writing the file.
        self.assertEqual(seen, [{"moves": 0, "named_views": 1}]*3)
        # An owning vector and a borrowed range still need the full
        # storage model, regardless of which one appears first.
        owner = self.certify(builds.EXAMPLES / "countdown.slop", None)
        self.assertEqual(owner["certificate"]["format"], certificates.VECTOR_FORMAT)
        self.assertEqual(owner["storage"]["lexical_checks"], {"moves": 1, "named_views": 1})

    def test_checked_in_window_proof_travels_without_a_solver(self):
        self.env["PYTHON"] = self.script("plain", "exec " + shlex.quote(sys.executable) + ' -I -S "$@"')
        self.env["CC"] = self.env["ZIG"] = self.script("unused", "touch invoked; exit 80")
        for src in (WINDOW, WINDOW.with_name("lookup.slop")):
            shutil.copyfile(src, self.work / src.name)
        entry = self.work / WINDOW.name
        args = ("certify", entry, "--library", "window_at", "--target", WASM,
                "--json", "--recheck", SAVED)
        result = json.loads(self.call(*args).stdout)
        self.assertEqual(result["certificate"]["questions"], 10)
        self.assertEqual(result["certificate"]["solver_queries"], 0)
        self.assertEqual(result["usize_bits"], 32)
        self.assertEqual(result["target"], WASM)
        self.assertNotIn("executable_proof", result)
        self.assertFalse((self.work/"invoked").exists())
        with (self.work/"lookup.slop").open("a") as stream:
            stream.write("\n// changed import\n")
        issue = json.loads(self.call(*args, status=1).stderr)
        self.assertEqual(issue["code"], "certificate_context")

    def test_an_alias_cannot_carry_two_different_witness_values(self):
        self.source.write_text("""pub fn f(in xs:[u16],i j:usize)->u16
 requires i==j && i<xs.len
 requires xs[i]<100 && xs[j]<100
 ensures out==xs[i]
= xs[j]
""")
        self.both()
        original = self.output.read_bytes()
        for replacements in ([15,16], [True,True], [-1,-1], [65536,65536]):
            document = json.loads(original)
            witness = next(q["witness"] for q in document["questions"] if "witness" in q)
            # Length, start, i, j and both cells. Alter only the cells,
            # retaining the original input, question and source digests.
            self.assertEqual(len(witness), 6)
            self.assertEqual(witness[2], witness[3])
            self.assertEqual(witness[4], witness[5])
            witness[4:] = replacements
            self.output.write_bytes(certificates.packed(document))
            with self.assertRaises(verified.Failure) as denied:
                self.certify(replay=True)
            self.assertEqual(denied.exception.fields["code"], "certificate_invalid")

    def test_unsafe_edits_and_false_postconditions_preserve_last_good_proof(self):
        shutil.copyfile(WINDOW.with_name("lookup.slop"), self.work/"lookup.slop")
        original = WINDOW.read_text()
        self.source.write_text(original)
        self.both(name="window_at")
        old = self.output.read_bytes()
        for before, after, code in (("get(window,i)", "get(xs,i)", "postcondition"),
                                    ("xs[lo..hi]", "xs[hi..lo]", "out_of_bounds"),
                                    ("i<hi-lo && ", "", "contract_bounds"),
                                    ("lo<=hi", "lo<lo", "empty_domain")):
            with self.subTest(after=after):
                self.source.write_text(original.replace(before, after))
                with self.assertRaises(verified.Failure) as issue:
                    self.certify(name="window_at")
                self.assertEqual(issue.exception.fields["code"], code)
                self.assertEqual(self.output.read_bytes(), old)
                with self.assertRaises(verified.Failure) as stale:
                    self.certify(name="window_at", replay=True)
                self.assertEqual(stale.exception.fields["code"], "certificate_context")

    def test_wrong_proof_format_and_missing_equalities(self):
        shutil.copyfile(SAVED, self.output)
        for field in ("format", "library", "entry"):
            document = json.loads(SAVED.read_bytes())
            document["unit"][field] = {"format": certificates.FORMAT, "library": False,
                                       "entry": "main"}[field]
            self.output.write_bytes(certificates.packed(document))
            with self.assertRaises(verified.Failure) as failure:
                self.certify(WINDOW, "window_at", WASM, replay=True)
            self.assertEqual(failure.exception.fields["code"], "certificate_context")
        document = json.loads(SAVED.read_bytes())
        row = next(q for q in document["questions"] if q.get("refutation"))
        row["refutation"] = []
        self.output.write_bytes(certificates.packed(document))
        with self.assertRaises(verified.Failure) as failed:
            self.certify(WINDOW, "window_at", WASM, replay=True)
        self.assertEqual(failed.exception.fields["code"], "certificate_invalid")

    def test_source_certificate_cannot_authorize_a_borrowed_abi(self):
        from lab import codeproof

        self.both(WINDOW, "window_at")
        command = verified.command_for(builds.COMPILER, builds.ROOT, WINDOW, subject="window_at")
        _, _, program = verified.replay_unit(command, self.output, library=True)
        with self.assertRaises(verified.Failure) as failed:
            codeproof.library_profile(program, ["window_at"])
        self.assertEqual(failed.exception.fields["code"], "code_export")
