"""Check real file and worker effects through fresh and replayed native proofs."""

import json
import shutil
import subprocess
import unittest
from unittest.mock import patch

from bootstrap.program_test import build_c
from lab import (certificates, file_logic, native_kernel, test_policy, test_verified as builds,
                 verified, worker_logic)
from tools import certify


EXAMPLES = builds.EXAMPLES/"effects"
STAGED, REGULAR, WORKERS = [(EXAMPLES/(name+".slop")).read_text() for name in ("staged", "regular", "workers")]
ROUTES = ((), ("--no-z3",))


class EffectProofs(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = test_policy.ProofPolicy.call

    def execute(self, status=0):
        run = subprocess.run([self.output], cwd=self.work, capture_output=True, timeout=15)
        self.assertEqual(run.returncode, status, run.stderr)
        return run

    def check(self, source, code=None, **fields):
        self.source.write_text(source)
        for route in ROUTES:
            with self.subTest(route=route):
                result = self.call("check", self.source, "--json", *route, status=int(bool(code)))
                if code:
                    issue = json.loads(result.stderr)
                    self.assertEqual(issue["code"], code, issue)
                    for key, value in fields.items():
                        self.assertEqual(issue[key], value, issue)
                else:
                    report = json.loads(result.stdout)
                    self.assertTrue(report["effect_proof"]["assumptions"])
                    if route:
                        self.assertTrue(report["certificate"]["replayed"])
                        self.assertEqual(report["certificate"]["solver_queries"], 0)

    def mutate(self, source, *changes):
        for old, new, code in changes:
            self.assertIn(old, source)
            with self.subTest(edit=new):
                self.check(source.replace(old, new, 1), code)

    def test_the_native_kernel_checks_each_route_and_rejects_damaged_evidence(self):
        for source in sorted(EXAMPLES.glob("*.slop")):
            for local in (False, True):
                with self.subTest(source=source.name, local=local):
                    proof = self.work/"saved.proof"
                    report = certify.certify(source, compiler=builds.COMPILER, output=proof, no_z3=local)
                    self.assertEqual(report["certificate"]["solver_queries"] == 0, local)
                    self.assertGreater(report["certificate"]["model_questions"], 0)
                    command = verified.command_for(builds.COMPILER, builds.ROOT, source)
                    with patch.object(native_kernel, "check", wraps=native_kernel.check) as kernel:
                        verified.checked_unit(command, None, library=False, reader=None, lazy=False)
                        self.assertTrue(kernel.called)
                        kernel.reset_mock()
                        _, replay, _ = verified.replay_unit(command, proof)
                        kernel.assert_called_once()
                    self.assertEqual(replay["effect_proof"], report["effect_proof"])
                    doc = json.loads(proof.read_bytes())
                    for at in (0, -1):
                        row = doc["questions"][at]
                        summary = "witness" if "witness" in row else "refutation"
                        original, row[summary] = row[summary], [None, False]
                        proof.write_bytes(certificates.packed(doc))
                        with self.assertRaises(verified.Failure) as caught:
                            verified.replay_unit(command, proof)
                        self.assertEqual(caught.exception.fields["code"], "certificate_invalid")
                        row[summary] = original

    def test_untrusted_standard_library_and_changed_runtime_are_rejected(self):
        custom = self.work/"std"
        shutil.copytree(builds.ROOT/"std", custom)
        for demo, module, model in ((STAGED, "fs", file_logic), (REGULAR, "inspect", file_logic),
                                    (WORKERS, "workers", worker_logic)):
            with self.subTest(module=module):
                self.source.write_text(demo)
                command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, std_root=custom)
                proof = self.work/"saved.proof"
                certify.certify(self.source, compiler=builds.COMPILER, output=proof, std_root=custom, no_z3=True)
                _, report, _ = verified.replay_unit(command, proof)
                with patch.object(model, "source_digest", return_value="changed"):
                    with self.assertRaises(verified.Failure) as stale:
                        verified.confirm(command, report["revision"], report)
                    self.assertEqual(stale.exception.fields["code"], "stale_context")
                    with self.assertRaises(verified.Failure) as invalid:
                        verified.replay_unit(command, proof)
                    self.assertEqual(invalid.exception.fields["code"], "effect_model")
                path = custom/(module+".slop")
                path.write_bytes(path.read_bytes()+b"\n")
                with self.assertRaises(verified.Failure) as changed:
                    verified.build_unit(command, no_z3=True)
                self.assertEqual(changed.exception.fields["code"], "effect_model")

    def test_machine_and_human_reports_name_the_trust_boundary(self):
        for path, words in (("staged", ("no-replace", "CreationUnknown", "fsync", "published(path,data)",
                                        "unpublished(path)", "exact path bytes", '"x" and "./x"')),
                            ("regular", ("no-follow", "device and inode", "EOF")),
                            ("workers", ("child processes", "IPC socket", "acknowledgement"))):
            source = EXAMPLES/(path+".slop")
            report = json.loads(self.call("check", source, "--no-z3", "--json").stdout)
            detail = report["effect_proof"]
            self.assertIn("runtime_helpers_sha256", detail["workers" if path == "workers" else "files"])
            human = verified.describe(report, False)
            for word in words:
                self.assertIn(word, human)
                self.assertIn(word, " ".join(detail["assumptions"]))
        self.assertIn(b"IPC socket", self.call("check", builds.EXAMPLES/"supervised_count.slop",
                                               "--no-z3").stdout)

    def test_real_publish_no_replace_and_regular_read_boundaries(self):
        note = self.work/"note.txt"
        for route in ROUTES:
            with self.subTest(route=route):
                note.unlink(missing_ok=True)
                self.call("build", EXAMPLES/"staged.slop", *route, "-o", self.output)
                self.execute()
                self.assertEqual(note.read_bytes(), b"hello\n")
                note.write_bytes(b"older")
                self.execute(status=1)
                self.assertEqual(note.read_bytes(), b"older")
                self.assertFalse(list(self.work.glob(".slop-out-*")))
                self.call("build", EXAMPLES/"regular.slop", *route, "-o", self.output)
                for data in (b"", bytes(range(64))):
                    note.write_bytes(data)
                    self.assertEqual(self.execute().stdout, data)
                note.write_bytes(bytes(range(65)))
                run = self.execute(status=2)
                self.assertEqual((run.stdout, run.stderr), (b"", b"too large\n"))
                note.unlink()
                for link in (False, True):
                    if link:
                        note.symlink_to(EXAMPLES/"regular.slop")
                    run = self.execute(status=1)
                    self.assertEqual((run.stdout, run.stderr), (b"", b"read failed\n"))

    def test_every_owner_must_close_and_only_the_complete_bytes_can_appear(self):
        self.mutate(STAGED,
                    ('write_chunk(file,"hello', 'write_chunk(file,"world', "postcondition"),
                    ('create_new("note', 'create_new("other', "postcondition"),
                    ("CreationUnknown(e)=>2", "CreationUnknown(e)=>1", "postcondition"),
                    ("CreationUnknown(e)=>2", "CreationUnknown(e)=>0", "postcondition"),
                    ("Err(e)=>1", "Err(e)=>0", "postcondition"),
                    ("Ok=>0", "Ok=>1", "postcondition"),
                    ("match cancel_new(file) { Ok=>1, Err(c)=>1 }", "1", "unclosed_file"))

    def test_publication_matches_the_exact_path_bytes(self):
        self.check(STAGED.replace("= match create_new", '  ensures unpublished("./note.txt")\n= match create_new'))
        self.check(STAGED.replace('published("note.txt",', 'published("./note.txt",'), "postcondition")

    def test_cancellation_and_propagated_create_error_never_publish(self):
        source = """use std.fs.{create_new,cancel_new}
use std.io.{FileError}
fn discard()->Result[Unit,FileError]
  ensures unpublished("discard")
= {
  let file=create_new("discard")?
  match cancel_new(file) { Ok=>Ok(), Err(e)=>Err(e) }
}
fn main()->usize
  ensures unpublished("discard")
  ensures out<=1
= match discard() { Ok=>0, Err(e)=>1 }
"""
        self.check(source)
        self.call("build", self.source, "--no-z3", "-o", self.output)
        self.execute()
        self.assertFalse((self.work/"discard").exists())
        self.assertFalse(list(self.work.glob(".slop-out-*")))
        for clause in ("", 'ensures out<=1 || unpublished("discard")'):
            with self.subTest(clause=clause):
                self.check(source.replace("ensures out<=1", clause), "vacuous_postcondition", output="out")

    def test_ordered_appends_and_sticky_write_error(self):
        source = STAGED.replace('Ok(file)=>match write_chunk(file,"hello', '''Ok(file)=>{
    match write_chunk(file,"hel") {
      Ok=>(),
      Err(e)=>match finish_new(file) { Ok=>{return 0}, Err(reason)=>{return 1} }
    }
    match write_chunk(file,"lo''')+"}\n"
        self.check(source)
        self.check(source.replace('"hel"', '"leh"'), "postcondition")
        self.check(source.replace("Err(reason)=>{return 1}", "Err(reason)=>{return 0}"), "postcondition")

    def test_failed_or_oversize_reads_cannot_supply_output(self):
        self.mutate(REGULAR,
                    ('read_regular("note.txt",64)', 'read_regular("note.txt",65)', "postcondition"),
                    ("print_bytes(data)", 'print_bytes("")', "postcondition"),
                    ('err_line("too large")', "()", "postcondition"),
                    ('err_line("read failed")', "()", "postcondition"),
                    ('err_line("read failed")', 'print_line("read failed")', "postcondition"),
                    ('read_bytes("note.txt",stdout)', 'read_bytes("other",stdout)', "postcondition"))

    def test_effects_across_a_call_and_early_return(self):
        source = REGULAR.replace("fn main()->usize", "fn read_note()->usize")+'''
fn main()->usize
  ensures out!=0 || read_bytes("note.txt",stdout)
  ensures out==0 || (stdout=="" && stderr!="")
= read_note()
'''
        self.check(source)
        self.check(source.replace('out!=0 || read_bytes', 'read_bytes'), "postcondition")

    def test_real_worker_fold_and_saved_build(self):
        for route in ROUTES:
            self.call("build", EXAMPLES/"workers.slop", *route, "-o", self.output)
            self.assertEqual(self.execute().stdout, b"2\n")
        proof = self.work/"saved.proof"
        self.call("certify", EXAMPLES/"workers.slop", "--no-z3", "-o", proof)
        report = self.call("build", EXAMPLES/"workers.slop", "--proof", proof, "-o", self.output)
        self.assertIn(b"acknowledgement", report.stdout)
        self.assertEqual(self.execute().stdout, b"2\n")
        self.source.write_text(WORKERS.replace("total+n", "total+n+n"))
        rejected = self.call("build", self.source, "--proof", proof, "-o", self.output, "--json", status=1)
        self.assertEqual(json.loads(rejected.stderr)["code"], "certificate_context")
        self.assertEqual(self.execute().stdout, b"2\n")

    def test_lost_acknowledgement_in_either_child_suppresses_the_total(self):
        command = verified.command_for(builds.COMPILER, builds.ROOT, EXAMPLES/"workers.slop")
        code, _, _ = verified.build_unit(command, no_z3=True)
        # The runtime exposes these trace points on both sides of the
        # acknowledgement. Kill one child, leaving the other untouched.
        trace = b"""
void slop_crew_trace(const char *event, size_t id, size_t worker, const void *data, size_t count) {
    (void)worker; (void)data; (void)count;
    if (id == (size_t)atoi(getenv("JOB")) && !strcmp(event, getenv("DROP_HERE"))) _Exit(23);
}
"""
        build_c(self.output, b"#define SLOP_CREW_TRACE\n"+code+trace)
        for job in ("0", "1"):
            for point in ("receive", "published", "ack"):
                with self.subTest(job=job, point=point):
                    env = dict(self.env, JOB=job, DROP_HERE=point)
                    run = subprocess.run([self.output], cwd=self.work, env=env, capture_output=True, timeout=15)
                    expected = (0, b"2\n") if point == "ack" else (1, b"")
                    self.assertEqual((run.returncode, run.stdout), expected, run.stderr)

    def test_a_publication_is_not_a_confirmation(self):
        self.mutate(WORKERS,
                    ("Uncertain(reply)=>{ return Err(Closed) }", "Uncertain(reply)=>()", "worker_unconfirmed"),
                    ("Uncertain(reply)=>{ return Err(Closed) }", "Uncertain(reply)=>{ return Ok(2) }", "worker_unconfirmed"),
                    ("total=total+n", "total=total+n+n", "worker_total"),
                    ("Ok(total)", "Ok(1)", "worker_total"),
                    ("total=total+n", "if i==0 { total=n+n }", "worker_total"),
                    ("Err(e)=>1", "Err(e)=>0", "worker_unconfirmed"),
                    ("Value(size(job))", "Value(0)", "postcondition"),
                    ("print_num(n)", "print_num(3)", "postcondition"))
        # A published value can still be unconfirmed, even when the
        # message is intact and contains the correct number.
        uncertain = "Uncertain(reply)=>{ return Err(Closed) }"
        lost = """Uncertain(reply)=>match reply {
          Some(a)=>{ return Ok(2) }, None=>{ return Err(Closed) }
        }"""
        self.check("use std.option.{Option}\n"+WORKERS.replace(uncertain, lost), "worker_unconfirmed")

    def test_worker_failure_must_exit_with_a_nonzero_status_byte(self):
        for status in (256, 512, 257):
            with self.subTest(status=status):
                source = WORKERS.replace("out==1", f"out=={status}").replace("Err(e)=>1", f"Err(e)=>{status}")
                self.check(source, None if status == 257 else "worker_unconfirmed")

    def test_timeout_or_missing_receipt_must_report_failure(self):
        source = WORKERS.replace("wait,size", "wait_for,size").replace("wait(team)", "wait_for(team,100)")
        self.check(source)
        self.check(source.replace("Stopped=>{ return Err(Closed) }", "Stopped=>{ return Ok(2) }"),
                   "worker_unconfirmed")
        self.check(source.replace("for i in 0..2 {\n    match", "for i in 0..1 {\n    match"),
                   "worker_unconfirmed")

    def test_confirmed_failure_cannot_contribute(self):
        source = WORKERS.replace("Failed(e)=>false", "Failed(e)=>true").replace(
            "Value(size(job))", "if size(job)==1 then Failed(9) else Value(size(job))")
        self.check(source)
        self.check(source.replace("Failed(e)=>{ return Err(Closed) }", "Failed(e)=>{ total=total+1 }"),
                   "worker_unconfirmed")

    def test_handler_uses_the_submitted_row_and_checks_its_precondition(self):
        source = WORKERS.replace("wait,size}", "wait,size,item}").replace(
            "ensures match out { Value(n)=>n==job_size(job)",
            "requires job_size(job)==1\n  ensures match out { Value(n)=>n==job_value(job,0)").replace(
            "Value(size(job))", "Value(item(job,0).value)").replace("Row(0,i)", "Row(0,1)")
        self.check(source)
        self.check(source.replace("Row(0,1)", "Row(0,2)"), "postcondition")
        self.check(source.replace("requires job_size(job)==1", "requires job_size(job)==2"), "precondition")
