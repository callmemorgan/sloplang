"""Proof and execution of delimiter-aligned parallel folds."""

from itertools import product
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from bootstrap.test_file_input import build_c
from lab import (contracts, focus_proof, prove_chunks, test_byte_contracts as binary,
                 test_focus_proof as focus, test_induction as induction, verified)

EXAMPLES = focus.EXAMPLES / "contracts"
COUNT = (EXAMPLES / "parallel_count.slop").read_text()
ECHO = (EXAMPLES / "parallel_echo.slop").read_text()
CHUNK = 256 * 1024

# Exercise the real worker entry and join paths after a partial launch.
WRAP = b"""#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif
#include <pthread.h>
#include <errno.h>
#include <stdlib.h>
#include <stdio.h>
static unsigned int calls, launched;
static int attempt(pthread_t *thread, const pthread_attr_t *attr, void *(*run)(void *), void *data) {
    ++calls;
    if (launched >= (unsigned int)atoi(getenv("TEST_LIMIT"))) return EAGAIN;
    int rc = pthread_create(thread, attr, run, data);
    if (!rc) ++launched;
    return rc;
}
#define pthread_create attempt
#define main checked_main
"""
UNWRAP = rb"""#undef main
int main(int argc, char **argv) {
    int result = checked_main(argc, argv);
    fprintf(stderr, "%u %u\n", calls, launched);
    return result;
}
"""


class ParallelContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    check = focus.FocusProofTests.check
    query = focus.FocusProofTests.query
    verify = induction.InductionTests.verify
    cli = binary.ByteContracts.cli
    build = binary.ByteContracts.build

    def test_exact_byte_count_and_published_order_on_real_threads(self):
        count, report = self.build(COUNT)
        count = count.rename(self.root / "lines")
        echo, echoed = self.build(ECHO)
        self.assertEqual(report["parallel"]["calls"][0]["visitor"], "count")
        self.assertEqual(report["calls"], 2)
        self.assertIn("Assumes worker synchronization succeeds", verified.describe(report, False))
        self.assertEqual(echoed["parallel"]["chunk_bytes"], CHUNK)
        self.assertEqual(echoed["parallel"]["checks"], 19)
        self.assertEqual(echoed["parallel"]["worker_limit"], 32)
        self.assertTrue(echoed["parallel"]["requires_successful_allocation"])
        cases = [b"", b"\0\xff", b"one\ntwo\nlast", b"x"*(CHUNK*2),
                 b"x"*(CHUNK-2)+b"\n\nA\n", b"b"*(CHUNK-1)+b"\nC\n", bytes(range(256))*9000,
                 b"".join(bytes([65+j])*(CHUNK+j)+b"\n" for j in range(8))+b"tail"]
        for src in cases:
            for exe, expected in ((count, f"{src.count(bytes([10]))}\n".encode()), (echo, src)):
                with self.subTest(exe=exe, n=len(src)):
                    run = subprocess.run([exe], input=src, capture_output=True, check=True, timeout=15)
                    self.assertTrue(run.stdout == expected)
                    self.assertEqual(run.stderr, b"")

    def test_launch_failure_releases_the_unclaimed_suffix_to_surviving_workers(self):
        data = b"".join(bytes([i+65])*CHUNK+b"\n" for i in range(5)) + b"tail"
        for source, expected in ((ECHO, data), (COUNT, b"5\n")):
            code, _ = self.verify(source)
            exe = self.root / "fold"
            build_c(exe, WRAP+code+UNWRAP)
            for limit in (0, 1, 3):
                result = subprocess.run([exe], input=data, capture_output=True, timeout=15, check=True,
                                        env=dict(os.environ, TEST_LIMIT=str(limit)))
                self.assertTrue(result.stdout == expected)
                self.assertEqual(list(map(int, result.stderr.split())), [min(limit+1, 3), limit])

    def test_a_worker_may_assume_nonempty_input_and_use_the_absolute_offset(self):
        bad = ECHO.replace("part.len>0", "part.len>=2")
        problem = self.verify(bad, "precondition")
        self.assertEqual(problem["witness"], "chunk")
        self.assertEqual(problem["arguments"]["part"]["len"], 1)
        self.assertEqual(problem["callee"], "echo")
        problem = self.verify(ECHO.replace("part.len<=ctx.size", "part.len<ctx.size"), "precondition")
        self.assertEqual(problem["chunk"]["end"], problem["arguments"]["ctx"]["size"])
        # Empty input never calls the visitor, even one whose domain excludes it.
        self.verify(bad.replace("sum_chunks(src,", 'sum_chunks("",').replace(
            'if src.len>usize.max/4 then "" else src', '""').replace("total==src.len", "total==0"))

    def test_unsafe_or_unspecified_contributions_are_rejected(self):
        source = """fn visit(ctx:usize,part:Bytes,base:usize)->usize ensures out==ctx = ctx
fn main(in s:[u8])->usize ensures out<=s.len = sum_chunks(s,10,0,2,visit)
"""
        bad = self.verify(source, "chunk_sum")
        self.assertLess(bad["outcome"]["length"], bad["outcome"]["contribution"])
        self.verify(source.replace("ensures out==ctx", ""), "worker_contract")
        self.verify(source.replace(",2,visit", ",1,visit"))
        weak = self.verify(source.replace(",2,visit", ",1,visit").replace("out<=", "out=="), "postcondition")
        self.assertEqual(weak["witness"], "reduction")
        self.verify(source.replace(",2,visit", ",0,visit").replace("out<=s.len", "out==0"))

    def test_minimum_and_end_delimiters_hold_for_all_interior_chunks(self):
        source = """fn visit(delim:u8,part:Bytes,start:usize)->usize
 requires part.len>0 && (start==0 || start>=262144)
 ensures out==part.len
= part.len
fn main(in s:[u8])->usize ensures out==0 = if sum_chunks(s,10,0,10,visit)==s.len then 0 else 1
"""
        self.verify(source)
        problem = self.verify(source.replace("start>=262144", "start>262144"), "precondition")
        self.assertEqual(problem["chunk"]["start"], CHUNK)

    def test_ungroupable_or_too_large_output_fails_before_publication(self):
        self.verify(ECHO.replace("if src.len>usize_max()/4 { return 2 }", ""), "chunk_output_limit")
        wrong = ECHO.replace("stdout==part", 'stdout=="!"').replace("print_bytes(part)", 'print_bytes("!")')
        self.verify(wrong, "chunk_output")
        self.verify(ECHO.replace("print_bytes(part)", "print_line(part)"), "postcondition")
        # Unique counters and private storage are fine, writable shared state is not.
        impure = ECHO.replace("ctx:Config", "mut ctx:Config")
        self.assertEqual(self.query_compile_failure(impure)["category"], "compile")

    def query_compile_failure(self, source):
        self.entry.write_text(source)
        return self.query("main", expect=1)

    def test_recursive_visitor_requires_a_bounded_initial_stack(self):
        source = """fn down(k:usize)->usize ensures out==0 decreases k = if k==0 then 0 else down(k-1)
fn visit(ctx:usize,part:Bytes,offset:usize)->usize ensures out==0 = down(ctx)
fn main()->usize ensures out==0 = sum_chunks("a",10,3,512,visit)
"""
        self.verify(source, "recursion_limit")
        # The helper accepts arbitrary ctx. Its frame bound must be
        # established by the worker itself, independent of the current job.
        self.verify(source.replace(",512,", ",511,"), "recursion_limit")
        self.verify(source.replace(",512,", ",511,").replace(
            "ensures out==0 = down(ctx)", "requires ctx<512 ensures out==0 = down(ctx)"))
        recursive = """fn visit(ctx:usize,part:Bytes,offset:usize)->usize
 ensures out==0 decreases ctx
= if ctx==0 then 0 else visit(ctx-1,part,offset)
fn main()->usize ensures out==0 = sum_chunks("a",10,3,512,visit)
"""
        self.verify(recursive, "recursion_limit")
        self.verify(recursive.replace(",512,", ",511,"))

    def test_counting_every_subrange_including_nonzero_offsets(self):
        source = COUNT.split("fn main")[0] + """fn f(in s:[u8],i:usize)->usize
 requires i<=s.len
 ensures out==count_byte(s,10)
= lines(s[0..i],1)+lines(s[i..s.len],2)
"""
        self.check(source)
        self.check(source.replace("lines(s[0..i]", "lines(s[0..s.len]"), code="out_of_range")
        self.check(COUNT.replace("part[i]==needle", "part[i]!=needle"), "count", code="invariant_step")
        failed = self.check(COUNT.replace("jobs,10,count", "jobs,11,count"), "lines", code="postcondition")
        self.assertEqual(failed["witness"], "count")

    def test_count_rules_are_valid_on_every_small_binary_string(self):
        functions = []
        for n in range(6):
            for data in map("".join, product("ab", repeat=n)):
                for needle in ("a", "b", "z"):
                    functions.append(f'fn p{len(functions)}()->usize '
                                     f'ensures out==count_byte("{data}",{ord(needle)}) = {data.count(needle)}')
        self.assertEqual(len(self.check("\n".join(functions), name="p0")["functions"]), 189)
        self.check("fn f(s:Bytes)->usize ensures out==count_byte(s,256) = 0", code="contract_range")
        self.check("fn f(s:Bytes)->usize requires count_byte(s,0)==4 ensures out==0 = 0",
                   code="unsupported_proof")
        self.check("fn f(s:Bytes)->usize ensures out==count_byte(s) = 0", code="contract_type")

    def test_worker_loop_has_a_new_output_prefix_on_each_iteration(self):
        source = """fn visit(empty:Bool,part:Bytes,start:usize)->usize
 ensures stdout==part
 ensures out==part.len
= { print_bytes(part)
 part.len }
fn main()->Unit ensures stdout=="abab" = {
 for i in 0..2 invariant stdout.len==i*2 && all(0,stdout.len,|k| stdout[k]==(if k%2==0 then 97 else 98)) {
  let n=sum_chunks("ab",10,2,false,visit)
 }
}
"""
        exe, _ = self.build(source)
        self.assertEqual(subprocess.check_output([exe], timeout=10), b"abab")
        self.verify(source.replace("stdout.len==i*2", "stdout.len==0"), "invariant_step")

    def test_workers_cannot_write_shared_context_or_dispatch_other_workers(self):
        for changed in (ECHO.replace("print_bytes(part)", "err_bytes(part)"),
                        ECHO.replace("  print_bytes(part)", "  let inner=sum_chunks(part,10,1,ctx,echo)")):
            self.assertEqual(self.query_compile_failure(changed)["category"], "compile")
        source = """type Shared = {xs:Vec[u8]}
fn visit(in ctx:Shared,p:Bytes,i:usize)->usize ensures out==0 = 0
fn main()->usize ensures out==0 = {
 let c=Shared(Vec[u8]())
 sum_chunks("a",10,2,c,visit)
}"""
        self.assertIn(self.query_compile_failure(source)["code"], ("compile", "worker_signature", "worker_context"))
        self.verify(COUNT, "unsupported_target", target="wasm32-wasi")

    def test_worker_calls_across_a_module_boundary_and_bad_edits(self):
        visitor, caller = COUNT.split("fn lines")
        (self.root/"visit.slop").write_text(visitor.replace("fn count", "pub fn count"))
        self.entry.write_text("use visit.{count}\nfn lines"+caller)
        result = self.query("lines")
        self.assertEqual(Path(result["parallel"]["calls"][0]["visitor_file"]).name, "visit.slop")
        self.assertEqual(result["functions"][0]["name"], "count")
        helper = self.root/"visit.slop"
        helper.write_text(helper.read_text().replace("==needle", "!=needle"))
        self.assertEqual(self.query("lines", expect=1)["code"], "invariant_step")
        self.assertEqual(self.query("lines", "--against", result["revision"], expect=1)["code"], "stale_context")

    @unittest.skipUnless(sys.platform.startswith("linux") and Path("/proc/self/maps").is_file(),
                         "private proof cache requires procfs")
    def test_visitor_summary_and_runtime_changes_invalidate_reused_results(self):
        cache = self.root / "cache"
        _, proof = self.verify(ECHO, cache=cache)
        _, warm = self.verify(ECHO, cache=cache)
        self.assertEqual((warm["calls"], warm["reuse"]["reused"]), (1, 2))
        with patch.object(prove_chunks, "source_digest", return_value="changed"):
            self.verify(ECHO, "chunk_model", cache=cache)
            with self.assertRaises(verified.Failure):
                verified.confirm(verified.command_for(focus.SLOPC, focus.ROOT, self.entry),
                                 proof["revision"], parallel=proof["parallel"])
        bad = ECHO.replace("out==part.len", "out<=part.len")
        issue = self.verify(bad, "postcondition", cache=cache)
        self.assertEqual(issue, self.verify(bad, "postcondition"))
        self.assertEqual(issue["bounded_workers"], ["echo"])
        self.assertEqual(self.verify(ECHO, cache=cache)[1]["reuse"]["reused"], 2)

    def test_mutated_partition_and_publication_rules_need_a_counterexample(self):
        for name, change in (("boundary", lambda ops, n, lo, hit: lo),
                             ("publish", lambda current, start: current <= start),
                             ("jobs", lambda ops, request, cores, possible: request)):
            for bits in (32, 64):
                with self.subTest(name=name, bits=bits), patch.object(prove_chunks, name, change):
                    with self.assertRaisesRegex(ValueError, "counterexample"):
                        prove_chunks.check_width(bits)

    def test_a_late_failure_cannot_win_or_publish_its_bytes(self):
        for bits in (32, 64):
            self.assertEqual(len(prove_chunks.check_failure(bits)), 5)
            for name, change in (("first_failure", lambda ops, prior, start: start),
                                 ("pending", lambda ops, locked, turn, start, length: length)):
                with self.subTest(name=name, bits=bits), patch.object(prove_chunks, name, change):
                    with self.assertRaisesRegex(ValueError, "counterexample"):
                        prove_chunks.check_failure(bits)

    def test_altered_runtime_and_damaged_visitor_links_are_not_trusted(self):
        original = Path.read_bytes
        for name, before, after in (("chunks.h", b"pool->published != start", b"pool->published == start"),
                                    ("chunks.h", b"pool->next = end", b"pool->next = start"),
                                    ("chunks.h", b"visit(pool->context", b"visit(NULL"),
                                    ("chunks.h", b"pool->published == start", b"pool->published <= start"),
                                    ("runtime.h", b"slop_chunk_failure(true)", b"slop_chunk_failure(false)"),
                                    ("byte_search.h", b"slop_stop();", b"return;"),
                                    ("runtime.h", b"s.data + lo", b"s.data")):
            def changed(path):
                raw = original(path)
                return raw.replace(before, after) if path.name == name else raw
            with patch.object(Path, "read_bytes", changed):
                self.verify(ECHO, "chunk_model")
        self.entry.write_text(COUNT)
        data = focus_proof.native([focus.SLOPC,"--focus","main","--proof-input","--json","--file",self.entry])
        lines = next(x["node"] for x in data["definitions"] if x["node"][5][4] == "0_lines")
        lines[-1][-1][5][4] = "0_missing"
        with self.assertRaises(contracts.Rejected) as bad:
            contracts.Program(data).verify()
        self.assertEqual(bad.exception.diagnostic["code"], "worker_signature")
