"""Source and runtime proofs for ordinary and supervised native chunks."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, integer_search, integer_terms, local_ranges, prove_chunks,
                 prove_range, prove_receipts, replay_terms as rt, test_focus_proof as focus,
                 test_linked_proof as linked, test_parallel_contracts as parallel,
                 test_supervised_contracts as supervised, test_verified as builds, verified)
from tools import certify


EXAMPLES = ("parallel_count", "parallel_echo", "supervised_count")
DEMO = builds.EXAMPLES/"supervised_count.slop"


class WorkerModels(unittest.TestCase):
    def test_checked_protocol_and_partition_match_the_standard_model(self):
        for bits in (32, 64):
            original, local = [], []

            def collect(proof, name, path, claim):
                original.extend((name, integer_terms.encode(facts)[0])
                                for facts in ([path], [path, z3.Not(claim)]))
                proof.goals.append(name)

            class Questions:
                def model(self, helper, name, facts, *, reachable):
                    local.append((name, rt.encode(facts)))

            with patch.object(prove_range.Proof, "prove", collect):
                prove_chunks.check(bits)
                prove_receipts.check(bits)
            prove_chunks.check(bits, Questions())
            prove_receipts.check(bits, Questions())
            self.assertEqual(len(local), 94)
            self.assertEqual(local, original)


class ParallelCertificates(unittest.TestCase):
    setUp = linked.LinkedEvidence.setUp
    call = linked.LinkedEvidence.call
    script = linked.LinkedEvidence.script
    error = linked.LinkedEvidence.error

    def test_both_writers_and_saved_proofs_include_every_model_question(self):
        for name in EXAMPLES:
            source = builds.EXAMPLES/(name+".slop")
            expected = None
            for local in (True, False):
                report = certify.certify(source, compiler=builds.COMPILER, output=self.proof, no_z3=local)
                summary = report["certificate"]
                self.assertEqual(summary["format"], certificates.PARALLEL_FORMAT)
                self.assertEqual(summary["solver_queries"] == 0, local)
                self.assertEqual(summary["model_questions"], 94 if source == DEMO else 38)
                doc = json.loads(self.proof.read_bytes())
                questions = [(row["question"], "witness" in row) for row in doc["questions"]]
                if expected is not None:
                    self.assertEqual(questions, expected)
                expected = questions
                with patch.object(z3, "SolverFor", side_effect=AssertionError("solver")), \
                        patch.object(integer_search, "refutation", side_effect=AssertionError("search")), \
                        patch.object(local_ranges, "evidence", side_effect=AssertionError("search")):
                    replay = certify.certify(source, compiler=builds.COMPILER, recheck=self.proof)
                self.assertEqual(replay["parallel"], report["parallel"])
                self.assertEqual(replay["functions"], report["functions"])
                self.assertEqual(replay["certificate"]["solver_queries"], 0)
            saved = source.with_name(name+"-native.proof")
            if report["usize_bits"] == 64:
                report = json.loads(self.call("build", source, "--proof", saved,
                                              "-o", self.output, "--json").stdout)
                self.assertNotIn("executable_proof", report)
                data = b"x"*parallel.CHUNK+b"\n\0\xff\nend"
                actual = subprocess.check_output([self.output], input=data, timeout=15)
                self.assertEqual(actual, data if name == "parallel_echo" else b"2\n")
            else:
                self.error("check", source, "--proof", saved, expected="certificate_context")

    def test_corrupt_evidence_cannot_reach_the_linker(self):
        report = certify.certify(DEMO, compiler=builds.COMPILER, output=self.proof, no_z3=True)
        doc = json.loads(self.proof.read_bytes())
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 83")
        self.output.write_bytes(b"last good")
        count = report["certificate"]["model_questions"]
        # Each model rule has both a reachable premise and a checked
        # implication. The last section checks the source, including
        # the postconditions used to justify a reduction summary.
        for start, end in ((0, 38), (38, 72), (72, count), (count, len(doc["questions"]))):
            for field in ("witness", "refutation"):
                wrong = deepcopy(doc)
                choices = [row for row in wrong["questions"][start:end] if field in row]
                row = max(choices, key=lambda r: len(str(r[field])))
                row[field] = [False, None]
                self.proof.write_bytes(certificates.packed(wrong))
                self.error("build", DEMO, "--proof", self.proof, "-o", self.output,
                           expected="certificate_invalid")
                self.assertEqual(self.output.read_bytes(), b"last good")
        self.assertFalse((self.work/"invoked").exists())

    def test_changed_protocol_cannot_use_a_saved_or_fresh_proof(self):
        certify.certify(DEMO, compiler=builds.COMPILER, output=self.proof, no_z3=True)
        protocol, consumer = prove_receipts.sources()
        for old, new in (("s->published && n == 1", "s->published || n == 1"),
                         ("++p->next", "--p->next")):
            self.assertEqual(protocol.count(old), 1)
            with patch.object(prove_receipts, "sources", return_value=(protocol.replace(old, new), consumer)):
                self.deny(recheck=self.proof, expected="certificate_invalid")
                self.deny(output=self.output, no_z3=True, expected="certificate_open")
        with patch.object(prove_chunks, "source_digest", return_value="changed"):
            self.deny(recheck=self.proof, expected="chunk_model")
        self.assertFalse(self.output.exists())

    def deny(self, *, expected, **opts):
        with self.assertRaises(verified.Failure) as caught:
            certify.certify(DEMO, compiler=builds.COMPILER, **opts)
        self.assertEqual(caught.exception.fields["code"], expected, caught.exception.fields)

    def test_last_runtime_check_precedes_installation(self):
        self.output.write_bytes(b"old proof")
        write = Path.write_bytes
        protocol, consumer = prove_receipts.sources()

        def changed(file, data):
            result = write(file, data)
            if file.name == "proof":
                self.enterContext(patch.object(prove_receipts, "sources", return_value=(protocol, consumer+" ")))
            return result

        with patch.object(Path, "write_bytes", changed):
            self.deny(output=self.output, no_z3=True, expected="stale_context")
        self.assertEqual(self.output.read_bytes(), b"old proof")
        self.assertFalse(list(self.work.glob(".slop-cert-*")))

    def test_concrete_counts_contributions_and_unconfirmed_results(self):
        self.source.write_text(parallel.COUNT.replace("jobs,10,count", "jobs,11,count"))
        failure = self.error("check", self.source, "--no-z3", expected="postcondition")
        self.assertEqual(failure["witness"], "input")
        data = failure["inputs"]["src"]

        def count(byte):
            return (data["len"]-len(data["items"]))*(data["default"] == byte) + sum(
                v == byte for _, v in data["items"])

        self.assertNotEqual(count(10), count(11))
        self.assertEqual(failure["outcome"]["out"], count(11))

        self.source.write_text(supervised.DEMO.replace("Err(at) => at<", "Err(at) => false && at<"))
        failure = self.error("check", self.source, "--no-z3", expected="postcondition")
        self.assertEqual(failure["witness"], "supervision")
        at = failure["worker_losses"][0]["unconfirmed_from"]
        self.assertLess(at, failure["inputs"]["src"]["len"])
        self.assertEqual(failure["outcome"]["out"], {"Err": at})

    def test_overlapping_counts_can_overflow_a_word(self):
        self.source.write_text(parallel.COUNT.split("fn main")[0]+"""fn f(in s:[u8],i:usize)->usize
 requires i<=s.len
 ensures out==count_byte(s,10)
= lines(s[0..s.len],1)+lines(s[i..s.len],2)
fn main()->usize ensures out==0 = 0
""")
        error = self.error("check", self.source, "--no-z3", expected="out_of_range")
        self.assertEqual(error["witness"], "contract")
        data = error["inputs"]["s"]
        self.assertEqual((data["default"], data["items"]), (10, []))
        self.assertEqual(error["outcome"]["value"], 2*data["len"]-error["inputs"]["i"])
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        bits = verified.native([*cmd, "--proof-unit"])["usize_bits"]
        self.assertGreaterEqual(error["outcome"]["value"], 1 << bits)

    def test_check_an_arbitrary_chunk_and_the_output_limit(self):
        for source, code in ((parallel.ECHO.replace("part.len>0", "part.len>=2"), "precondition"),
                             (parallel.ECHO.replace("if src.len>usize_max()/4 { return 2 }", ""),
                              "chunk_output_limit"),
                             (parallel.ECHO.replace("stdout==part", 'stdout=="!"').replace(
                                 "print_bytes(part)", 'print_bytes("!")'), "chunk_output")):
            self.source.write_text(source)
            issue = self.error("check", self.source, "--no-z3", expected=code)
            self.assertEqual(issue["witness"], "chunk")


class WorkerExecution(unittest.TestCase):
    """Run the actual failure fixtures on C accepted by the local checker."""
    setUp = focus.FocusProofTests.setUp
    instrument = supervised.SupervisedContracts.instrument
    interrupt = supervised.SupervisedContracts.interrupt
    test_partial_thread_launch = (
        parallel.ParallelContracts.test_launch_failure_releases_the_unclaimed_suffix_to_surviving_workers)
    test_missing_acknowledgement = supervised.SupervisedContracts.test_publication_alone_never_releases_a_total
    test_partial_process_launch = supervised.SupervisedContracts.test_partial_launch_and_empty_input_leave_no_live_team

    def verify(self, source):
        self.entry.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.entry)
        code, report, _ = verified.build_unit(command, no_z3=True)
        self.assertEqual(report["certificate"]["solver_queries"], 0)
        return code, report
