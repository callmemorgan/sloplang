"""Require both the recognizer and the solver to reject unsafe translations."""

from dataclasses import replace
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import z3

from bootstrap.sources import compiler_path, compiler_source
from lab import prove_report as proof, report_flow as flow


class ReportProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiler = compiler_path()
        cls.bodies, _ = flow.extract(cls.compiler, "native")

    def changed(self, name, old, new):
        source = self.bodies[name]
        self.assertIn(old, source)
        return source.replace(old, new, 1)

    def test_current_report_for_both_widths_and_wasm(self):
        result = proof.verify(self.compiler)
        for target, widths in [("native", [32, 64]), ("wasm32-wasi", [32])]:
            item = result["targets"][target]
            self.assertEqual(list(item["checks"]), widths)
            for bits in widths:
                self.assertEqual(set(item["checks"][bits]), set(flow.CONSUMERS))
            plan = {c["name"]: c for c in item["consumers"]}
            self.assertEqual(plan["try_fold"]["failure"], ())
            self.assertEqual(plan["try_collect"]["failure"], ("drop_prefix",))
            self.assertEqual(plan["try_collect"]["after_step"], ("append",))
            self.assertEqual(plan["collect"]["transfer"], "take")

    def test_recognized_unsafe_operations_need_counterexamples(self):
        drop = b"slop_vec_drop(&v_values);"
        push = b"SL_VEC_PUSH(size_t, &v_values, (v_value));"
        for name, old, new, reason in [
                ("try_collect", drop + b"\n", b"", "early error releases"),
                ("try_collect", drop, b"slop_vec_drop(&v_xs);", "early error"),
                ("try_collect", b"slop_vec_take(&v_values)", b"v_values", "transfers"),
                ("collect", b"slop_vec_take(&v_values)", b"v_values", "transfers"),
                ("collect", drop, b"slop_vec_drop(&v_xs);", "borrowed input"),
                ("collect", push + b"\n", b"", "successful step"),
                ("try_collect", push, push + b"\n" + push, "successful step"),
                ("try_collect", b"ty_0R0 try_", push + b"\nty_0R0 try_", "before any write"),
                ("try_fold", b"v_i < stop", b"v_i <= stop", "borrowed row")]:
            for bits in (32, 64):
                with self.subTest(name=name, bits=bits, reason=reason):
                    plan = flow.consumer(name, self.changed(name, old, new))
                    with self.assertRaisesRegex(ValueError, reason + ".*counterexample"):
                        proof.check_consumer(plan, bits)

    def test_empty_descriptor_drop_is_harmless(self):
        body = self.changed("collect", b"slop_vec_drop(&v_values);\n", b"")
        proof.check_consumer(flow.consumer("collect", body), 64)
        drop = b"slop_vec_drop(&v_values);"
        body = self.changed("try_collect", drop, drop + b"\n" + drop)
        proof.check_consumer(flow.consumer("try_collect", body), 64)

    def test_caller_must_dispose_of_both_owners(self):
        for statement, why in [(b"drop_0G1(&v_r);\n", "Ok"), (b"slop_vec_drop(&v_rows);\n", "Ok")]:
            caller = flow.caller(self.changed("main", statement, b""))
            with self.assertRaisesRegex(ValueError, why + ".*counterexample"):
                proof.check_caller(caller)
        caller = flow.caller(self.bodies["main"])
        with self.assertRaisesRegex(ValueError, "Err.*counterexample"):
            proof.check_caller(replace(caller, ok=(*caller.ok, "drop_rows"), end=()))
        with self.assertRaisesRegex(ValueError, "outside"):
            proof.check_caller(replace(caller, end=("drop_result", "drop_rows")))

    def test_unrecognized_statement_or_escaping_view_stops_the_proof(self):
        unbound = self.changed("try_fold", b"return (slop_return_type)",
                               b"slop_vec_drop(&v_values);\nreturn (slop_return_type)")
        with self.assertRaisesRegex(ValueError, "no output vector"):
            flow.consumer("try_fold", unbound)
        for old, new in [
                (b"slop_vec_view(v_xs)", b"slop_vec_view(v_values)"),
                (b"v_items, (v_i)", b"v_items, (v_i+1)"),
                (b"v_pick(SL_VEC_AT", b"other(SL_VEC_AT"),
                (b"(void)v_items;", b"save_for_later(v_items);"),
                (b"(void)v_items;", b"(void)v_items;\nslop_vec_drop(&v_xs);"),
                (b"v_step(v_total, v_value, v_i)", b"v_step(v_total, v_value, 0)"),
                (b".tag == 2", b".tag == 1"),
                (b"++v_i", b"--v_i"),
                (b"return out_t_", b"leak(v_items);\nreturn out_t_")]:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "review emitted"):
                flow.consumer("try_collect", self.changed("try_collect", old, new))

    def test_unreviewed_code_and_unknown_results_are_not_proofs(self):
        with patch.dict(flow.CONTEXT, {"native": "new"}), self.assertRaisesRegex(ValueError, "context"):
            flow.extract(self.compiler, "native")
        with patch.object(flow, "scalar_digest", return_value="changed"), self.assertRaisesRegex(
                ValueError, "arithmetic"):
            proof.verify(self.compiler)
        reader = flow.consumer("try_fold", self.bodies["try_fold"])
        with patch.object(z3.Solver, "check", return_value=z3.unknown), self.assertRaisesRegex(
                ValueError, "unknown"):
            proof.check_consumer(reader, 64)
        with patch.object(flow, "source_digests", side_effect=[{}, {"x": "changed"}]), self.assertRaisesRegex(
                ValueError, "sources changed"):
            proof.verify(self.compiler)

    def test_compiler_without_try_cleanup_fails_the_proof(self):
        # Rebuild the actual translator with one emitter operation omitted.
        # Only run the compiler. Its intentionally incorrect report stays data.
        source = compiler_source()
        old = ' drop_to(0,false)\n render(input,"return (slop_return_type)'
        self.assertEqual(source.count(old), 1)
        mutant = source.replace(old, ' render(input,"return (slop_return_type)')
        generated = subprocess.check_output([self.compiler, "--compiler"], input=mutant.encode(), timeout=30)
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "omit_cleanup"
            cc = shlex.split(os.environ.get("CC", "cc"))
            subprocess.run([*cc, "-O0", "-std=c11", "-pthread", "-I", flow.ROOT / "bootstrap",
                            "-x", "c", "-", "-lm", "-o", exe], input=generated, check=True, timeout=90)
            with self.assertRaisesRegex(ValueError, "early error releases.*counterexample"):
                proof.verify(exe)
