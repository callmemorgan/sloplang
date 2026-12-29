"""Search regressions on contracts with nested ranges, writes and products."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.sources import compiler_path
from lab import certificates, native_kernel, verified
from tools import replay_proofs
from tools.test_native_kernel import shared_native_binary


ROOT = Path(__file__).resolve().parents[1]
BEND = ROOT/"benchmarks/bend"
COMPILER = compiler_path()


class LocalSearch(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def test_repeated_counterexamples_stop_at_the_open_clause(self):
        trials = json.loads((BEND/"undecided.json").read_text())["trial"]
        file = self.work/"streak.slop"
        command = verified.command_for(COMPILER, ROOT, file, subject="streak")
        for trial in trials[:2]:
            with self.subTest(program=trial["from"]):
                file.write_text(trial["text"])
                evidence = certificates.Evidence(no_z3=True)
                with self.assertRaises(verified.Failure) as caught:
                    verified.prove_unit(command, library=True, evidence=evidence)
                info = caught.exception.fields
                self.assertEqual(info["code"], "certificate_open")
                self.assertIn("search limit", info["message"])
                self.assertGreater(evidence.search_budget.remaining, 3*certificates.MAX_WORK//4)
                goal = file.read_text().splitlines()[6].strip()
                self.assertEqual((info["file"], info["function"], info["line"], info["column"], info["goal"]),
                                 (str(file), "streak", 7, 3, goal))
                self.assertEqual(file.read_bytes()[info["start"]:info["end"]], goal.encode())
                self.assertIn(f"{file}:7:3 streak", verified.explain(info))
                self.assertIn("\n"+goal, verified.explain(info))
                with self.assertRaises(verified.Failure):
                    evidence.serialize()

    def test_circular_contract_fails_before_native_replay(self):
        file = BEND/"homework/easy/refused_sum.slop"
        command = verified.command_for(COMPILER, ROOT, file, root=file.parent, subject=file.stem)
        for local in (False, True):
            with self.subTest(local=local), patch.object(native_kernel, "check") as check:
                with self.assertRaises(verified.Failure) as error:
                    if local:
                        verified.build_unit(command, library=True, no_z3=True)
                    else:
                        verified.checked_unit(command, None, library=True, reader=None, lazy=False)
                self.assertEqual(error.exception.fields["code"], "unsupported_proof")
                self.assertIn("total cannot use itself in its own contract", str(error.exception))
                check.assert_not_called()

    def test_copy_chain_needs_the_right_offset(self):
        from lab import integer_kernel, local_ranges, range_kernel, replay_terms as rt

        base, i, shift = rt.Ints("base i shift")
        a, b, c = (rt.Array(name, "Int", "Int") for name in "abc")

        def window(start, body):
            return rt.ForAll(i, rt.Implies(rt.And(i >= start, i < start+2), body))

        facts = [base == 0, shift == 1, c[base] == 1, c[base+1] == 0,
                 window(shift, a[base+i] == b[base+(i-shift)]), window(base, b[base+i] == c[base+i])]
        for index, kind in ((i-shift, "refutation"), (i, "witness")):
            goal = window(shift, a[base+i] == c[base+index])
            nodes = rt.encode([*facts, rt.Not(goal)])
            proof = local_ranges.evidence(nodes, integer_kernel.Budget())[kind]
            range_kernel.check(nodes, proof, integer_kernel.Budget(), witness=kind == "witness")

    def test_homework_proofs_replay_with_both_checkers(self):
        verifier = shared_native_binary()
        # A pass requires a complete proof of every function in the source.
        examples = {"easy": ("arena_carve", "journey_count", "queue_prefix", "theme_mirror",
                             "cursor_pages_full", "stack_split_merge", "conservation_timeline",
                             "inventory_pruning", "postfix_bijection", "looper_cancellation"),
                    "hard": ("pomodoro_tally", "tictactoe_undo", "audit_undo")}
        for tier, names in examples.items():
            for name in names:
                with self.subTest(name=name):
                    file = BEND/"homework"/tier/(name+".slop")
                    library = "fn main(" not in file.read_text()
                    command = verified.command_for(COMPILER, ROOT, file, root=file.parent,
                                                   subject=name if library else "main")
                    evidence = certificates.Evidence(no_z3=True)
                    _, report, _ = verified.prove_unit(command, library=library, evidence=evidence)
                    data, _ = verified.replay_generated(command, report, evidence, library=library)
                    self.assertEqual(report["certificate"]["solver_queries"], 0)
                    proof = self.work/(name+".proof")
                    proof.write_bytes(data)
                    sources = {replay_proofs.digest(file): file}
                    self.assertEqual(replay_proofs.replay_native(proof, sources, report["usize_bits"],
                                                                  COMPILER, verifier), ("", ""))
                    if name == "arena_carve":
                        self.check_split(command, data)

    def check_split(self, command, data):
        # The last three refutations cover an empty range, equal factors
        # and different factors. None is interchangeable or optional.
        saved = certificates.parse(data)
        questions = saved["questions"]
        self.assertTrue(all("refutation" in row for row in questions[-3:]))
        for i in range(-3, 0):
            damaged = questions.copy()
            del damaged[i]
            replay = certificates.Evidence(certificates.packed(dict(saved, questions=damaged)))
            with self.assertRaises(verified.Failure) as caught:
                verified.prove_unit(command, library=True, evidence=replay)
            self.assertEqual(caught.exception.fields["code"], "certificate_invalid")

    def test_unused_instances_leave_no_bindings_in_the_next_trial(self):
        from lab import integer_kernel, range_instances, range_kernel, replay_terms as rt

        i, j = rt.Ints("i j")
        a = rt.Array("a", "Int", "Int")
        nodes = rt.encode([rt.ForAll(i, rt.ForAll(j, a[i+j] < i))])
        g = range_kernel.Ground(nodes, integer_kernel.Budget())
        q, = g.claims

        def inspect(probe):
            # Rebuild from scratch at each position, including repeated
            # trials and a different index after a nested quantifier.
            other = range_kernel.Ground(nodes, integer_kernel.Budget())
            other.instance(probe.actions[-1])
            for key in ("nodes", "ids", "memo", "integers", "claims", "fresh", "actions", "rules", "seen"):
                self.assertEqual(getattr(probe, key), getattr(other, key))
            return False

        test = range_instances.trials(g, inspect)
        for action in ([q], [q, "int", 3], [q, 0], [q, "int", -1], [q]):
            self.assertFalse(test(action))
        self.assertEqual(g.actions, [])
