"""Recoverable supervised folds and the distinction between data and confirmation."""

from collections import Counter
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from bootstrap.test_file_input import build_c
from lab import (prove_receipts, test_byte_contracts as binary, test_focus_proof as focus,
                 test_induction as induction, verified)


DEMO = (focus.EXAMPLES/"contracts/supervised_count.slop").read_text()
CHUNK = 256 * 1024
PARTS = [(bytes([65+i])*(CHUNK-1) + b"\n") for i in range(3)]
DATA = b"".join(PARTS)
PLAIN = """fn size(ctx:Bool,part:Bytes,base:usize)->usize !{} = part.len
fn main(in data:[u8])->usize = match try_sum_chunks(data,10,3,true,size) {
 Ok(n)=>if n==data.len then 0 else 3, Err(i)=>1
}
"""

# Fail a real fork after one child starts or stop one worker before the
# publication, between its two packets, or after its last acknowledgement.
BEFORE = rb"""
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static unsigned attempts;
static pid_t supervised_test_fork(void) {
    if (attempts++ == 1 && !strcmp(getenv("DROP_HERE"), "launch")) {
        errno = EAGAIN;
        return -1;
    }
    return fork();
}
#define fork supervised_test_fork
#define SLOP_CREW_TRACE
#define main fixture_main
"""
AFTER = rb"""
#undef fork
#undef main
void slop_crew_trace(const char *event, size_t id, size_t worker, const void *data, size_t count) {
    (void)worker; (void)data; (void)count;
    if (!strcmp(event,"send") || !strcmp(event,"retire"))
        dprintf(2, "%s %zu\n", event, id);
    if (id == (size_t)atoi(getenv("JOB")) && !strcmp(event, getenv("DROP_HERE"))) _Exit(22);
}
int main(int argc, char **argv) {
    slop_program_init(argc, argv);
    Bytes input = slop_entry_input();
    for (int run=0; run<2; ++run) {
        ty_0R0 answer = sl_0_checked(input, 3);
        if (answer.tag == 1) printf("ok %zu\n", answer.data.p_Ok);
        else if (answer.tag == 2) printf("err %zu\n", answer.data.p_Err);
        else return 100;
        if (slop_crew || waitpid(-1, NULL, WNOHANG) != -1 || errno != ECHILD) return 101;
        dprintf(2, "forks %u\n", attempts);
        if (setenv("DROP_HERE", "never", 1)) return 102;
    }
    return finish_program(0);
}
"""


class SupervisedContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    check = focus.FocusProofTests.check
    query = focus.FocusProofTests.query
    verify = induction.InductionTests.verify
    cli = binary.ByteContracts.cli
    build = binary.ByteContracts.build

    def instrument(self):
        code, _ = self.verify(DEMO)
        self.assertIn(b"SLOP_TRY_CHUNKS(ty_0R0)", code)
        exe = self.root / "crash"
        build_c(exe, BEFORE + code + AFTER)
        return exe

    def interrupt(self, exe, when, job, expected, data=DATA):
        env = dict(os.environ, DROP_HERE=when, JOB=str(job))
        result = subprocess.run([exe], env=env, input=data, timeout=15, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"{expected}\nok {data.count(bytes([10]))}\n".encode())
        log = result.stderr.decode().splitlines()
        sends = Counter(line for line in log if line.startswith("send "))
        # The second team always starts at zero. No admitted task repeats.
        if not data:
            self.assertEqual(log, ["forks 0", "forks 0"])
        elif when == "launch":
            self.assertEqual(log[0], "forks 2")
            self.assertEqual(sends, Counter({"send 0":1, "send 1":1, "send 2":1}))
        else:
            self.assertEqual(sends, Counter({"send 0":2, "send 1":2, "send 2":2}))
            self.assertEqual([line for line in log if line.startswith("retire ")][:job+1],
                             [f"retire {i}" for i in range(job+1)])

    def test_publication_alone_never_releases_a_total(self):
        exe = self.instrument()
        for stage in ("receive", "published"):
            for job in range(3):
                with self.subTest(stage=stage, job=job):
                    self.interrupt(exe, stage, job, f"err {job*CHUNK}")
        for job in range(3):
            self.interrupt(exe, "ack", job, "ok 3")

    def test_partial_launch_and_empty_input_leave_no_live_team(self):
        exe = self.instrument()
        self.interrupt(exe, "launch", 0, "err 0")
        self.interrupt(exe, "launch", 0, "ok 0", b"")

    def test_verified_program_counts_irregular_chunks_and_reused_slots(self):
        exe, report = self.build(DEMO)
        model = report["parallel"]["supervision"]
        self.assertEqual((model["protocol_checks"], model["consumer_checks"]), (17, 11))
        self.assertEqual(model["success"], "all_confirmed")
        self.assertEqual(model["failure"], "first_unconfirmed_offset")
        self.assertEqual(report["parallel"]["calls"][0]["operation"], "try_sum_chunks")
        self.assertIn("Only confirmed", verified.describe(report, False))
        for data in (b"", b"last", b"\n", b"abc\x00\xff\ntail", b"a"*(CHUNK*2), DATA,
                     DATA*4+b"tail\n", bytes(range(256))*5000):
            run = subprocess.run([exe], input=data, capture_output=True, timeout=20)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (0, str(data.count(b"\n")).encode()+b"\n", b""))

    def test_no_claim_of_delivery_or_retry_after_loss(self):
        issue = self.verify(DEMO.replace("Err(at) => at<", "Err(at) => false && at<"), "postcondition")
        self.assertEqual(issue["witness"], "supervision")
        offset = issue["worker_losses"][0]["unconfirmed_from"]
        self.assertEqual(issue["outcome"], {"out":{"Err":offset}})
        self.assertLess(offset, issue["inputs"]["src"]["len"])
        self.verify(DEMO.replace("at==0 || ", "at==0 && "), "contract_bounds")
        self.verify(DEMO.replace("|| src[at-1]==10", "|| src[at-1]==11"), "postcondition")
        self.verify(DEMO.replace("out==1 && src", "out==2 && src"), "postcondition")
        self.verify(DEMO.replace("out==1 && src", "out==0 && src"), "postcondition")

    def test_success_is_guaranteed_for_empty_input_only(self):
        source = """fn zero(ctx:usize,p:Bytes,offset:usize)->usize ensures out==0 = 0
fn main()->usize ensures out==0 =
 match try_sum_chunks("",0,0,2,zero) { Ok(n)=>n, Err(i)=>1 }
"""
        self.verify(source)
        failed = self.verify(source.replace('""', '"a"'), "postcondition")
        self.assertEqual(failed["worker_losses"], [{"worker":"zero", "unconfirmed_from":0}])

    def test_raw_result_inference_effect_rows_and_try_propagation(self):
        self.entry.write_text(PLAIN)
        self.cli("run", "--no-verify", self.entry, data=DATA)
        context = self.query("main", proof=False)["context"]
        self.assertIn("try_sum_chunks(Bytes,u8,usize,T,fn(T,Bytes,usize)->usize !{})->Result[usize,usize]", context)
        self.verify(DEMO.replace(",process}", "}"), "missing_effect")
        self.verify(DEMO, "unsupported_target", target="wasm32-wasi")
        source = DEMO.replace("= try_sum_chunks(src,10,jobs,10,count)",
                              "= Ok(try_sum_chunks(src,10,jobs,10,count)?)")
        self.verify(source)
        self.verify(source.replace("10,count)?", "11,count)?"), "postcondition")

    def test_shared_visitor_must_be_pure_in_either_declaration_order(self):
        for order in (False, True):
            checks = ["fn plain()->usize = sum_chunks(\"a\",10,1,0,f)",
                      "fn isolated()->Result[usize,usize] = try_sum_chunks(\"a\",10,1,0,f)"]
            source = """fn f(c:usize,p:Bytes,i:usize)->usize = { print_bytes(p)
 p.len }
""" + "\n".join(reversed(checks) if order else checks) + "\nfn main()->usize = plain()\n"
            self.entry.write_text(source)
            failure = self.cli("check", self.entry, "--no-verify", status=1)
            self.assertIn(b"try_sum_chunks requires a pure visitor", failure.stderr)
            self.entry.write_text(source.replace("print_bytes(p)", "()"))
            self.cli("check", "--no-verify", self.entry)

    def test_each_guard_has_a_counterexample_when_reversed(self):
        guards = prove_receipts.extract(prove_receipts.sources()[1])
        for name, comparison in guards.items():
            changed = {**guards, name: lambda x, y: z3.Not(comparison(x, y))}
            for bits in (32, 64):
                with self.subTest(guard=name, bits=bits):
                    with self.assertRaisesRegex(ValueError, "counterexample"):
                        prove_receipts.check_width(changed, bits)

    @unittest.skipUnless(sys.platform.startswith("linux") and Path("/proc/self/maps").is_file(),
                         "private proof cache requires procfs")
    def test_recheck_confirmation_and_consumer_when_reusing_a_proof(self):
        cache = self.root / "cache"
        _, report = self.verify(DEMO, cache=cache)
        _, warm = self.verify(DEMO, cache=cache)
        self.assertEqual(warm["reuse"]["reused"], 3)
        command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry)
        protocol, consumer = prove_receipts.sources()
        for runtime, fold in ((protocol, consumer.replace("crew_wait(key, 0) != 1", "crew_wait(key, 0) == 1")),
                              (protocol, consumer.replace("? total : committed", "? total : total")),
                              (protocol + "\n/* transport changed */", consumer)):
            with patch.object(prove_receipts, "sources", return_value=(runtime, fold)):
                self.verify(DEMO, "chunk_model", cache=cache)
                with self.assertRaises(verified.Failure) as failure:
                    verified.confirm(command, report["revision"], parallel=report["parallel"])
                self.assertEqual(failure.exception.fields["code"], "stale_context")
        self.assertEqual(self.verify(DEMO, cache=cache)[1]["reuse"]["reused"], 3)

    def test_multiple_result_layouts_and_mixed_fold_calls(self):
        source = DEMO.replace("fn main(", """fn some(n:u8)->Result[u8,Bool] ensures match out {Ok(v)=>v==n, Err(e)=>false} = Ok(n)
fn another(src:Bytes)->Result[usize,usize] ensures match out {Ok(n)=>n==count_byte(src,1), Err(i)=>i<src.len}
= try_sum_chunks(src,0,1,1,count)
fn threaded(src:Bytes)->usize ensures out==count_byte(src,1) = sum_chunks(src,10,0,1,count)
fn main(""")
        c, proof = self.verify(source)
        self.assertEqual(c.count(b"SLOP_TRY_CHUNKS("), 1)
        self.assertEqual(len(proof["parallel"]["calls"]), 3)
        exe = self.root/"mixed"
        build_c(exe, c)
        self.assertEqual(subprocess.check_output([exe], input=b"a\nb\n", timeout=10), b"2\n")
