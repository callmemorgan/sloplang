"""Check the skip_range proof and require counterexamples for broken models."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import prove_range as proof


class RangeProof(unittest.TestCase):
    def test_offline_job(self):
        output = subprocess.check_output([sys.executable, "-B", "-m", "lab.prove_range"], cwd=proof.ROOT)
        report = json.loads(output)
        self.assertEqual(report["proved"], "sl_skip_range model")
        self.assertEqual(report["runtime_helpers_sha256"], proof.HELPERS)
        self.assertIn("reversed range consumes nothing", report["byte_goals"])
        self.assertIn("nonzero mask selects first miss", report["byte_goals"])
        self.assertEqual(set(report["checks"]), {"32", "64"})
        for bits, check in report["checks"].items():
            self.assertEqual(check["usize_max"], 2**int(bits) - 1)
            for goal in ("32-byte load", "scalar progress", "full block progress", "first miss offset",
                         "vector load", "vector progress", "vector first miss", "vector end",
                         "both loops stop at the same place"):
                self.assertIn(goal, check["goals"])

    def test_predicate_and_mask_counterexamples(self):
        mask, ctz = proof.miss_mask, proof.ctz
        for name, broken, expected in (
            ("scalar", lambda x, lo, hi: z3.ULT(x - lo, hi - lo), "unsigned scalar predicate"),
            ("scalar", lambda x, lo, hi: x - lo <= hi - lo, "unsigned scalar predicate"),
            ("lane", lambda x, lo, hi: proof.cmp_byte((x - lo) - (hi - lo) == 0), "AVX2 lane comparison"),
            ("vector_miss", lambda x, lo, hi: x - lo > hi - lo, "RISC-V lane comparison"),
            ("vector_miss", lambda x, lo, hi: z3.UGE(x - lo, hi - lo), "RISC-V lane comparison"),
            ("vector_miss", lambda x, lo, hi: z3.UGT(x, hi), "RISC-V lane comparison"),
            ("miss_mask", lambda flags: ~mask(flags), "empty miss mask"),
            ("miss_mask", lambda flags: mask(flags[::-1]), "nonzero mask selects first miss"),
            ("ctz", lambda word: ctz(word) + 1, "nonzero mask selects first miss"),
        ):
            with self.subTest(name=name), patch.object(proof, name, broken):
                with self.assertRaisesRegex(ValueError, expected + " counterexample"):
                    proof.check_bytes()

    def test_short_block_is_unsafe(self):
        with patch.object(proof, "can_load", lambda remaining: remaining >= 31):
            for bits in (32, 64):
                with self.subTest(bits=bits), self.assertRaisesRegex(ValueError, "32-byte load counterexample"):
                    proof.check_indices(bits)

    def test_vector_length_outside_the_request_is_unsafe(self):
        for broken, goal in ((lambda length, rest: z3.And(1 <= length, length <= rest + 1), "vector load"),
                             (lambda length, rest: z3.And(0 <= length, length <= rest), "vector progress")):
            with self.subTest(goal=goal), patch.object(proof, "granted", broken):
                with self.assertRaisesRegex(ValueError, goal + " counterexample"):
                    proof.check_indices(64)

    def test_each_byte_proof_has_its_own_solver_context(self):
        contexts = []
        scalar = proof.scalar

        def observe(x, low, high):
            contexts.append(x.ctx)
            return scalar(x, low, high)

        with patch.object(proof, "scalar", observe):
            self.assertEqual(proof.check_bytes(), proof.check_bytes())
        self.assertEqual(len(contexts), 2)
        self.assertIsNot(contexts[0], contexts[1])
        self.assertNotIn(z3.main_ctx(), contexts)

    def test_changed_source_requires_review(self):
        read = Path.read_bytes
        for file, old, new in (
            ("byte_search.h", b"high < low", b"high <= low"),
            ("byte_search.h", b"_mm256_subs_epu8(x, width)", b"_mm256_sub_epi8(x, width)"),
            ("byte_search.h", b"~(unsigned)_mm256_movemask_epi8(", b"(unsigned)_mm256_movemask_epi8("),
            ("byte_search.h", b"i += 32;", b"i += 33;"),
            ("byte_search.h", b"__riscv_vmsgtu_vx_u8m4_b2(x, (uint8_t)(high - low), n)",
             b"__riscv_vmsgt_vx_i8m4_b2(x, (uint8_t)(high - low), n)"),
            ("byte_search.h", b"n = __riscv_vsetvl_e8m4(s.len - i);\n        vuint8m4_t x = __riscv_vsub",
             b"n = __riscv_vsetvl_e8m4(s.len);\n        vuint8m4_t x = __riscv_vsub"),
            ("byte_search.h", b"if (slop_has_rvv()) return slop_rvv_skip_range(s, i,", b"if (slop_has_rvv()) return slop_rvv_skip_range(s, 0,"),
            ("rvv.h", b"__riscv_v_min_vlen >= 128", b"__riscv_v_min_vlen >= 64"),
            ("rvv.h", b"answer == 2", b"answer == 1"),
            ("rvv.h", b"!= OFF", b"== OFF"),
            ("byte_search.h", b"(s.data[i] - low) <=", b"(s.data[i] - low) <"),
            ("byte_search.h", b"memcpy(&bytes, p,", b"memcpy(&bytes, p + 1,"),
            ("byte_search.h", b"require(from == s.len", b"require(from < s.len"),
            ("runtime.h", b"if (!ok) slop_fail_check", b"if (ok) slop_fail_check"),
        ):
            def edited(path):
                data = read(path)
                return data.replace(old, new) if path.name == file else data

            with self.subTest(old=old), patch.object(Path, "read_bytes", edited):
                with self.assertRaisesRegex(ValueError, "review changed"):
                    proof.check_runtime()

    def test_vacuous_or_unknown_goals_fail(self):
        job = proof.Proof("QF_BV")
        with self.assertRaisesRegex(ValueError, "reachable path"):
            job.prove("impossible", False, True)
        with (patch.object(z3.Solver, "check", return_value=z3.unknown),
              patch.object(z3.Solver, "reason_unknown", return_value="timeout"),
              self.assertRaisesRegex(ValueError, "pending reachability unknown: timeout")):
            job.prove("pending", True, True)
        with patch.object(z3.Solver, "check", side_effect=[z3.sat, z3.unknown]):
            with self.assertRaisesRegex(ValueError, "unknown"):
                job.prove("unfinished", True, True)
        self.assertEqual(job.goals, [])
