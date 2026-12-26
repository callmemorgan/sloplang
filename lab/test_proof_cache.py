"""Cross-process proof reuse must agree with a full proof, including diagnostics."""

import ast
import json
import mmap
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import z3

from bootstrap.sources import compiler_path
from lab import contracts, focus_proof, proof_cache

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/contracts"
COMPILER = compiler_path()


@unittest.skipUnless(sys.platform.startswith("linux") and Path("/proc/self/maps").is_file(),
                     "private proof cache requires Linux with procfs")
class ProofCacheTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="proof cache "))).resolve()
        self.entry = self.root / "payment.slop"
        self.helper = self.root / "accounts.slop"
        self.directory = self.root / "cache"
        self.pay = (EXAMPLES / self.entry.name).read_text()
        self.transfer = (EXAMPLES / self.helper.name).read_text()
        self.entry.write_text(self.pay)
        self.helper.write_text(self.transfer)
        self.compiler = COMPILER
        self.name = "example"

    def invoke(self, *flags, cache=True, status=0, data=b"", as_json=True, stats=True):
        cmd = [ROOT / "slop", "focus", self.name, "--file", self.entry, "--prove", *flags]
        if as_json:
            cmd.append("--json")
        if cache:
            cmd.extend(("--cache-dir", self.directory))
            if stats:
                cmd.append("--cache-stats")
        env = {"PYTHON": sys.executable, "SLOPC": str(self.compiler), "PATH": "/missing", "CC": "/missing"}
        p = subprocess.run(cmd, env=env, cwd=self.root, capture_output=True, check=False, input=data, timeout=30)
        self.assertEqual(p.returncode, status, (cmd, p.stderr[:1024]))
        if status:
            self.assertFalse(p.stdout)
        elif not cache or not stats:
            self.assertFalse(p.stderr)
        return p

    def paired(self, *flags, code=None, data=b""):
        status = 1 if code else 0
        cold = self.invoke(*flags, cache=False, status=status, data=data)
        warm = self.invoke(*flags, status=status, data=data)
        self.assertEqual(warm.stdout, cold.stdout)
        if code:
            self.assertEqual(warm.stderr, cold.stderr)
            error = json.loads(warm.stderr)
            self.assertEqual(error["code"], code)
            return error
        meta = json.loads(warm.stderr)
        rows = meta["functions"]
        self.assertEqual([row["name"] for row in rows],
                         [row["name"] for row in json.loads(warm.stdout)["functions"]])
        self.assertEqual(meta["reused"], sum(row["reused"] for row in rows))
        self.assertEqual(meta["checked"], len(rows) - meta["reused"])
        return meta

    def artifact(self):
        file, = self.directory.glob("slop-proof-*.cache")
        return file

    def export(self):
        return focus_proof.native([self.compiler, "--focus", self.name, "--file", self.entry,
                                   "--json", "--proof-input"])

    def solve(self, data):
        program = contracts.Program(data)
        with proof_cache.ProofCache(self.directory, self.compiler) as cache:
            result = program.verify(cache)
            cache.publish(result["functions"])
            return cache.stats(result["functions"])

    def test_file_mapping_identity_requires_both_device_and_inode(self):
        # A mapping can report a different device than stat on Btrfs.
        with open(self.entry, "rb") as stream:
            inode = str(os.fstat(stream.fileno()).st_ino).encode()
            with mmap.mmap(stream.fileno(), 1, access=mmap.ACCESS_READ):
                devices = {line.split()[3] for line in Path("/proc/self/maps").read_bytes().splitlines()
                           if line.endswith(os.fsencode(self.entry))}
            device, = devices
            self.assertTrue(proof_cache.mapping_matches(stream, device, inode))
            self.assertFalse(proof_cache.mapping_matches(stream, b"00:00", inode))
            self.assertFalse(proof_cache.mapping_matches(stream, device, b"0"))

    def test_changed_or_ambiguous_solver_image_bypasses_cache(self):
        first = self.root / "libz3.so"
        first.write_bytes(b"example")
        second = self.root / "libz3.so.2"
        second.write_bytes(b"another")

        def mapping(path, ino):
            return b"1000-2000 r--p 0 00:00 %d %s\n" % (ino, os.fsencode(path))

        one = mapping(first, first.stat().st_ino)
        for maps in (b"", one, mapping(first, 0), one + mapping(second, second.stat().st_ino)):
            with self.subTest(maps=maps), patch.object(Path, "read_bytes", return_value=maps):
                with self.assertRaises(OSError):
                    proof_cache.solver_build()

    def test_payment_proves_the_changed_body_before_reusing_both_callers(self):
        first = self.paired()
        self.assertEqual((first["cache"], first["checked"], first["stored"]), ("miss", 3, True))
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.artifact().stat().st_mode & 0o777, 0o600)
        revision = self.export()["revision"]
        self.assertEqual(self.paired()["cache"], "hit")
        stat = self.helper.stat()
        changed = self.transfer.replace("dst = dst+n", "dst = n+dst")
        self.helper.write_text(changed)
        os.utime(self.helper, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.paired("--against", revision, code="stale_context")
        edited = self.paired()
        self.assertEqual((edited["cache"], edited["checked"], edited["stored"]), ("partial", 1, True))
        self.assertEqual({row["name"]: row["reused"] for row in edited["functions"]},
                         {"transfer": False, "pay": True, "example": True})
        saved = self.artifact().read_bytes()
        self.helper.write_text(changed.replace("n <= src", "n < src"))
        problem = self.paired(code="precondition")
        self.assertEqual((problem["function"], problem["callee"]), ("pay", "transfer"))
        self.helper.write_text(changed.replace("dst = n+dst", "dst = dst"))
        self.assertEqual(self.paired(code="postcondition")["function"], "transfer")
        self.helper.write_text(changed.replace("n <= src", "false"))
        self.paired(code="empty_domain")
        self.helper.write_text(changed.replace("dst = n+dst", "dst = false"))
        self.paired(code="type_mismatch")
        self.assertEqual(self.artifact().read_bytes(), saved)
        self.helper.write_text(changed)
        self.assertEqual(self.paired()["cache"], "hit")
        # A new, valid contract also revisits the direct caller. The
        # grandparent depends on pay's unchanged, newly proved contract.
        self.helper.write_text(changed.replace("n <= src", "src >= n"))
        proof = self.paired()
        self.assertEqual([f["name"] for f in proof["functions"] if f["reused"]], ["example"])

    def test_invariant_changes_invalidate_all_consumers(self):
        self.name = "selected"
        status = (EXAMPLES / "status.slop").read_text()
        self.entry.write_text((EXAMPLES / "validated.slop").read_text().replace("use status.", "use accounts."))
        self.helper.write_text(status)
        self.assertEqual(self.paired()["checked"], 4)
        prior = self.artifact().read_bytes()
        revision = self.export()["revision"]
        self.assertEqual(self.paired()["reused"], 4)
        # Even on a hit an unknown answer for the type itself fails closed.
        with patch.object(z3.Solver, "check", return_value=z3.unknown), self.assertRaises(contracts.Rejected) as error:
            self.solve(self.export())
        self.assertEqual(error.exception.diagnostic["code"], "unknown")
        self.helper.write_text(status.replace("where 100 <= code", "where 600 <= code"))
        self.paired(code="empty_invariant")
        self.helper.write_text(status.replace("where 100 <= code < 600", "where 100 <= code <= 600"))
        self.paired("--against", revision, code="stale_context")
        self.assertEqual(self.paired(code="postcondition")["inputs"], {"status": {"code": 600}})
        self.helper.write_text(status.replace("code<600 then", "code<=600 then"))
        self.assertEqual(self.paired(code="precondition")["arguments"], {"code": 600})
        self.assertEqual(self.artifact().read_bytes(), prior)
        self.helper.write_text(status.replace("where 100 <= code", "where 99 <= code"))
        self.assertEqual(self.paired()["reused"], 0)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_slice_replay_and_bounds_on_cached_and_edited_helpers(self):
        from lab.test_slice_contracts import FIRST, LAST, LOOKUP

        self.name = "first"
        self.entry.write_text(FIRST.read_text())
        helper = self.root / LOOKUP.name
        source = LOOKUP.read_text()
        helper.write_text(source)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        saved = self.artifact().read_bytes()
        revision = self.export()["revision"]
        bad = self.paired("--body", LAST, code="postcondition")
        self.assertEqual(bad["replay"]["status"], "reproduced")
        self.paired("--body", "Ok(xs[0])", code="out_of_bounds")
        helper.write_text(source.replace("i < xs.len then", "i <= xs.len then"))
        self.paired("--against", revision, code="stale_context")
        self.assertEqual(self.paired(code="out_of_bounds")["function"], "get")
        helper.write_text(source.replace("i < xs.len && ", ""))
        self.assertEqual(self.paired(code="contract_bounds")["function"], "get")
        helper.write_text(source.replace(" && n == xs[i]", ""))
        self.assertEqual(self.paired(code="postcondition")["replay"]["status"], "not_reproduced")
        self.assertEqual(self.artifact().read_bytes(), saved)
        helper.write_text(source.replace("i < xs.len then", "xs.len > i then"))
        self.assertEqual(self.paired()["reused"], 1)
        self.assertEqual(self.paired()["cache"], "hit")
        self.entry.write_text(FIRST.read_text().replace("u32", "u64"))
        helper.write_text(source.replace("u32", "u64"))
        self.assertEqual(self.paired()["reused"], 0)

    def test_a_cached_helper_explains_a_failure_about_bits(self):
        # The proof that fails uses the rules in bit_sets.py. The helper can only be proved without them.
        self.name = "f"
        self.entry.write_text("""fn clear(flags mask:u32)->u32 !{}
  ensures out & mask == 0
  ensures out | flags == flags
= flags & ~mask

fn f(n:usize,flags mask:u32)->u64 !{}
  requires n<64
  ensures out>>n & 1 == 1
= if clear(flags,mask)==0 then u64(1)<<n else ~(u64(0)<<n)
""")
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        for body, status in (("if clear(flags,mask)==flags & ~mask then 0 else u64(1)<<n", "reproduced"),
                             ("if clear(flags,mask)==flags & ~mask then u64(1)<<n else 0", "not_reproduced")):
            self.assertEqual(self.paired("--body", body, code="postcondition")["replay"]["status"], status)

    def test_lookahead_checks_a_second_iteration_without_adding_a_call_site(self):
        self.entry.write_bytes((EXAMPLES / "accept.slop").read_bytes())
        self.name = "prefix"
        self.assertEqual(self.paired()["checked"], 3)
        self.assertEqual(self.paired()["reused"], 3)
        report = json.loads(self.invoke(cache=False).stdout)
        self.assertEqual(report["calls"], 4)
        self.assertEqual({r["name"]: r["calls"] for r in report["functions"]},
                         {"main": 3, "prefix": 1, "accept": 0})

    def test_optional_results_recheck_tag_payload_and_declaration(self):
        from lab.test_option_contracts import BODY, CALLER, LAST, OPTIONAL

        self.name = "first_or"
        self.entry.write_text(CALLER.read_text())
        helper = self.root / OPTIONAL.name
        original = OPTIONAL.read_text()
        helper.write_text(original)
        self.assertEqual(self.paired()["checked"], 2)
        saved = self.artifact().read_bytes()
        self.assertEqual(self.paired()["reused"], 2)
        wrong = "match first(xs) { None=>0, Some(v)=>v }"
        issue = self.paired("--body", wrong, code="postcondition")
        self.assertEqual(issue["replay"]["status"], "reproduced")
        for body in ("None", LAST, "Some(0)"):
            helper.write_text(original.replace("= " + BODY, "= " + body))
            self.assertEqual(self.paired(code="postcondition")["function"], "first")
        # A different declaration can describe this particular result too.
        # It uses ordinary variants and must not inherit the Option proof.
        plain = original.replace("Some(T)", "Some(u32)")
        helper.write_text(plain.replace("= " + BODY, "= None"))
        self.assertEqual(self.paired(code="postcondition")["function"], "first")
        self.assertEqual(self.artifact().read_bytes(), saved)
        helper.write_text(plain)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        helper.write_text(original)
        self.assertEqual(self.paired()["checked"], 2)
        helper.write_text(original.replace("= " + BODY, "= " + BODY.replace("== 0", "< 1")))
        self.assertEqual(self.paired()["reused"], 1)
        helper.write_text(original.replace("u32", "u16"))
        self.entry.write_text(CALLER.read_text().replace("u32", "u16"))
        self.assertEqual(self.paired()["reused"], 0)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_phantom_data_arguments_are_part_of_the_cache_key(self):
        self.name = "flag"
        source = """type Flag[T] = Off | On(Bool)
fn flag()->Flag[u8] ensures out==On[u8](true) = On(true)
"""
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 1)
        self.assertEqual(self.paired()["reused"], 1)
        saved = self.artifact().read_bytes()
        self.entry.write_text(source.replace("Flag[u8]", "Flag[u16]"))
        self.paired(code="contract_type")
        self.assertEqual(self.artifact().read_bytes(), saved)
        self.entry.write_text(source.replace("u8", "u16"))
        self.assertEqual(self.paired()["checked"], 1)
        self.assertEqual(self.paired()["reused"], 1)

    def test_phantom_type_arguments_affect_the_proof_cache(self):
        # T changes only the contract. The executable body, concrete
        # parameter types and specialization ordinal are identical.
        from lab.test_generic_contracts import PHANTOM

        self.name = "fits"
        self.entry.write_text(PHANTOM)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        saved = self.artifact().read_bytes()
        self.entry.write_text(PHANTOM.replace("fits[u32]", "fits[u16]"))
        problem = self.paired(code="postcondition")
        self.assertEqual((problem["function"], problem["inputs"]), ("fits[u16]", {"x": 65536}))
        self.assertEqual(self.artifact().read_bytes(), saved)
        self.entry.write_text(PHANTOM)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_union_layout_changes_invalidate_cached_calls_and_counterexamples_replay(self):
        self.name = "alert"
        source = (EXAMPLES / "reading.slop").read_text()
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        prior = self.artifact().read_bytes()
        bad = self.paired("--replace", "High => true", "High => false", code="postcondition")
        self.assertEqual(bad["replay"]["status"], "reproduced")
        self.assertGreaterEqual(bad["inputs"]["r"]["Sample"], 100)
        self.assertEqual(self.artifact().read_bytes(), prior)
        self.assertEqual(self.paired()["reused"], 2)
        for changed in (source.replace("Low | Normal | High", "High | Low | Normal"),
                        source.replace("i16", "i32")):
            self.entry.write_text(changed)
            self.assertEqual(self.paired()["checked"], 2)
            self.assertEqual(self.paired()["reused"], 2)

    def test_signed_proofs_keep_the_last_valid_bodies_after_a_failed_repair(self):
        from lab.test_signed_contracts import DISTANCE

        self.name = "distance"
        self.entry.write_text(DISTANCE.read_text())
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["cache"], "hit")
        original = self.artifact().read_bytes()
        bad = self.paired("--body", "magnitude(a -| b)", code="postcondition")
        self.assertEqual(bad["replay"]["status"], "reproduced")
        self.assertGreater(bad["inputs"]["a"] - bad["inputs"]["b"], 32767)
        self.name = "magnitude"
        bad = self.paired("--body", "if x<0 then Ok(-x) else Ok(x)", code="out_of_range")
        self.assertEqual(bad["inputs"], {"x": -32768})
        self.assertEqual(self.artifact().read_bytes(), original)
        self.assertEqual(self.paired()["cache"], "hit")
        self.entry.write_text(DISTANCE.read_text().replace("i16", "i32"))
        self.assertEqual(self.paired()["reused"], 0)

    def test_each_generic_use_needs_its_own_current_proof(self):
        from lab.test_generic_contracts import NEXT, NARROW

        self.name = "next"
        source = NEXT.read_text()
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 4)
        saved = self.artifact().read_bytes()
        self.assertEqual(self.paired()["reused"], 4)
        issue = self.paired("--body", NARROW, code="postcondition")
        self.assertEqual((issue["function"], issue["inputs"]), ("next[u32]", {"x": 65535}))
        self.assertEqual(self.artifact().read_bytes(), saved)
        meta = self.paired("--body", "1 +% x")
        self.assertEqual([r["name"] for r in meta["functions"] if r["reused"]], ["next16", "next32"])
        self.entry.write_text(source.split("fn next32")[0])
        self.assertEqual(self.paired("--body", NARROW)["checked"], 1)
        self.entry.write_text(source)
        self.paired("--body", NARROW, code="postcondition")
        self.entry.write_text(source.split("fn next16")[0])
        self.paired(code="unused_generic")

    def test_checked_arithmetic_replay_and_cache_rejection_after_an_edit(self):
        self.name = "pair_cost"
        self.entry.write_text((EXAMPLES / "charge.slop").read_text())
        helper = self.root / "checked.slop"
        source = (EXAMPLES / "checked.slop").read_text()
        helper.write_text(source)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        saved = self.artifact().read_bytes()
        bad = self.paired("--body", "plus(price *| 2,fee)", code="postcondition")
        self.assertEqual((bad["replay"]["status"], bad["inputs"]["fee"]), ("reproduced", 0))
        self.assertEqual(self.artifact().read_bytes(), saved)
        helper.write_text(source.replace("a +? b", "Ok(a +% b)"))
        bad = self.paired(code="postcondition")
        self.assertEqual(bad["function"], "plus")
        self.assertEqual(self.artifact().read_bytes(), saved)
        helper.write_text(source.replace("a +? b", "b +? a"))
        meta = self.paired()
        self.assertEqual([row["name"] for row in meta["functions"] if row["reused"]], ["pair_cost"])

    def test_result_payload_types_are_in_the_cache_key(self):
        self.name = "carry"
        source = """fn carry(v:Result[u8,u8])->Bool
  ensures out = match v { Ok(n) => n<=255, Err(e) => e<=255 }
"""
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 1)
        self.assertEqual(self.paired()["reused"], 1)
        for changed, tag in [("u16,u8", "Ok"), ("u8,u16", "Err")]:
            self.entry.write_text(source.replace("u8,u8", changed))
            self.assertGreater(self.paired(code="postcondition")["inputs"]["v"][tag], 255)
        self.entry.write_text(source)
        self.assertEqual(self.paired()["reused"], 1)

    def test_hits_skip_solver_calls_and_changed_helpers_cannot_hide_unknown(self):
        self.solve(self.export())
        with patch.object(z3.Solver, "check", side_effect=AssertionError("unexpected solve")):
            self.assertEqual(self.solve(self.export())["reused"], 3)
        saved = self.artifact().read_bytes()
        self.helper.write_text(self.transfer.replace("dst = dst+n", "dst = n+dst"))
        with patch.object(z3.Solver, "check", return_value=z3.unknown), self.assertRaises(contracts.Rejected) as caught:
            self.solve(self.export())
        self.assertEqual(caught.exception.diagnostic["code"], "unknown")
        self.assertEqual(caught.exception.diagnostic["function"], "transfer")
        self.assertEqual(self.artifact().read_bytes(), saved)

    def test_current_body_replay_through_reused_helpers(self):
        self.name = "copy"
        self.entry.write_text("""use accounts.{outer}
fn copy(x:u32)->u32 ensures out == x = x
""")
        loose = """fn inner(x:u32)->u32 ensures out <= x = x
pub fn outer(x:u32)->u32 ensures out <= x = inner(x)
"""
        self.helper.write_text(loose)
        self.paired()
        err = self.paired("--body", "outer(x)", code="postcondition")
        self.assertEqual(err["replay"]["status"], "not_reproduced")
        verify = contracts.Check.verify

        def interrupted(check):
            if check.fn.name == "outer":
                check.reject(check.fn.body, "unknown", "solver interrupted during replay")
            return verify(check)

        with proof_cache.ProofCache(self.directory, self.compiler) as cache, \
                patch.object(contracts.Check, "verify", interrupted), self.assertRaises(focus_proof.Failure) as exc:
            focus_proof.verify(self.compiler, ROOT, self.name, ["--file", self.entry],
                               ["--body", "outer(x)"], cache)
        failure = exc.exception.fields
        self.assertEqual((failure["code"], failure["replay"]["status"]), ("postcondition", "unknown"))
        self.helper.write_text(loose.replace("x = x\n", "x = 0\n"))
        err = self.paired("--body", "outer(x)", code="postcondition")
        self.assertEqual(err["replay"]["status"], "reproduced")
        self.assertEqual(self.paired()["checked"], 1)
        self.paired("--body", "copy(x)", code="recursive_call")
        self.assertEqual(self.paired()["cache"], "hit")

    def test_real_edit_and_import_keys_preserve_the_source_revision_and_preview(self):
        self.name = "selected"
        self.entry.write_bytes((EXAMPLES / "report.slop").read_bytes())
        shutil.copyfile(EXAMPLES / "http.slop", self.root / "http.slop")
        original = self.entry.read_bytes()
        self.paired()
        add = ("--import", "http.{is_server_error}")
        args = (*add, "--body", "is_server_error(status)")
        self.assertEqual(self.paired(*args)["reused"], 0)
        report = self.invoke(*args, stats=False)
        revision = json.loads(report.stdout)["revision"]
        next_edit = self.paired(*add, "--against", revision, "--body", "-",
                                data=b"500<=status && status<=599")
        self.assertEqual((next_edit["checked"], next_edit["reused"]), (1, 3))
        self.paired(*add, "--against", revision, "--body", "status>=500", code="postcondition")
        preview = self.invoke(*args, "--preview", as_json=False).stdout
        self.assertEqual(self.entry.read_bytes(), original)
        self.entry.write_bytes(preview)
        self.paired("--against", revision, code="stale_context")
        self.assertEqual(self.paired()["reused"], 0)

    def test_topology_and_alias_changes_with_identical_source_sets(self):
        for label, value in (("a", 1), ("b", 2)):
            (self.root / f"{label}.slop").write_text(
                f"pub fn {label}()->u8 ensures out == 0 = 0\n"
                f"pub fn pick()->u8 ensures out == {value} = {value}\n")
        link = self.root / "alias.slop"
        link.symlink_to("a.slop")
        self.entry.write_text("""use a.{a}
use b.{b}
use alias.{pick}
fn example()->u8 ensures out <= 2 = pick()
""")
        before = self.export()
        self.paired()
        link.unlink()
        link.symlink_to("b.slop")
        after = self.export()
        self.assertEqual(before["modules"], after["modules"])
        self.assertNotEqual(before["import_graph"], after["import_graph"])
        self.paired("--against", before["revision"], code="stale_context")
        self.assertEqual(self.paired()["reason"], "context")

    def test_changes_in_shapes_and_effects_and_graph_roots(self):
        self.entry.write_text("""type Cell = {a:u8,b:u8}
fn other()->u8 ensures out == 1 = 1
fn example()->u8 ensures out == 1 = Cell(1,2).a
""")
        original = self.entry.read_text()
        self.paired()
        self.entry.write_text(original.replace("a:u8,b:u8", "b:u8,a:u8"))
        self.paired(code="postcondition")
        self.entry.write_text(original.replace("a:u8,b:u8", "a:u8,b:u16"))
        self.assertEqual(self.paired()["reused"], 0)
        self.entry.write_text(original)
        self.paired()
        self.entry.write_text(original.replace("other()->u8", "other()->u8 !{state}"))
        self.assertEqual(self.paired()["reused"], 1)
        self.entry.write_text(original.replace("other()->u8", "other()->u8 !{io}"))
        self.paired(code="unsupported_effect")
        self.entry.write_text(original)
        self.assertEqual(self.paired("--root", self.root.parent)["reused"], 0)
        self.assertEqual(self.paired("--root", self.root)["reused"], 0)
        for directory in ("one", "two"):
            std = self.root / directory
            std.mkdir()
            (std / "probe.slop").write_text("pub fn value()->u8 ensures out==2 = 2")
            self.entry.write_text("use std.probe.{value}\nfn example()->u8 ensures out==2 = value()")
            self.assertEqual(self.paired("--std-root", std)["reused"], 0)
            self.assertEqual(self.paired("--std-root", std)["cache"], "hit")

    def test_solver_settings_compiler_and_target_are_part_of_the_context(self):
        self.entry.write_text("fn example(x:u32)->usize ensures out == x+1 = usize(x)+1")
        data = self.export()
        wide = dict(data, usize_bits=64)
        self.solve(wide)
        with self.assertRaises(contracts.Rejected) as error:
            self.solve(dict(data, usize_bits=32))
        self.assertEqual(error.exception.diagnostic["code"], "out_of_range")
        self.assertEqual(self.solve(wide)["reused"], 1)
        with patch.dict(contracts.OPTIONS, random_seed=7):
            self.assertEqual(self.solve(wide)["reason"], "context")
            self.assertEqual(self.solve(wide)["reused"], 1)
        self.assertEqual(self.solve(wide)["reused"], 0)
        with patch.object(z3, "get_full_version", return_value="different build"):
            self.assertEqual(self.solve(wide)["reused"], 0)
        self.assertEqual(self.solve(wide)["reused"], 0)
        other = self.root / "alternate"
        shutil.copy2(self.compiler, other)
        with other.open("ab") as f:
            f.write(b"new compiler")
        self.compiler = other
        self.assertEqual(self.solve(wide)["reason"], "context")

    def verifier(self):
        """Copy the verifier, so that a test can replace its files.

        Two edits within a second can leave bytecode behind, so Python must not write any.
        """
        lab = self.root / "lab"
        shutil.copytree(ROOT / "lab", lab, ignore=shutil.ignore_patterns("test_*", "__pycache__"))
        self.entry.write_text("fn example(x:u8)->usize ensures out == x+1 = usize(x)+1")
        return lab, [sys.executable, "-B", lab / "focus_proof.py", self.compiler, ROOT, self.name, "--file",
                     self.entry, "--prove", "--json", "--cache-dir", self.directory, "--cache-stats"]

    def broken(self, lab):
        """Return the source of contracts.py and one of the same size that accepts x+2 as x+1."""
        source = (lab / "contracts.py").read_text()
        equal = '"==": operator.eq'
        self.assertEqual(source.count(equal), 1)
        return source, source.replace(equal, '"==": operator.ge')

    def propose(self, command, body, *, code=None):
        run = subprocess.run([*command, "--body", body], capture_output=True, timeout=30, check=False)
        self.assertEqual(run.returncode, 1 if code else 0, run.stderr)
        reply = json.loads(run.stderr)
        self.assertEqual(reply.get("code"), code)
        return reply

    def test_a_session_ends_when_the_verifier_changes(self):
        lab, command = self.verifier()
        source = lab / "contracts.py"
        repaired, broken = self.broken(lab)
        for first in (True, False):
            # The proof modules load with the first proposal, so an update
            # can arrive before it or after it.
            source.write_text(broken)
            with subprocess.Popen([*command, "--session"], text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE) as session:
                def ask(body, session=session):
                    print(json.dumps({"body": body}), file=session.stdin, flush=True)
                    return json.loads(session.stdout.readline())

                self.assertIn("revision", json.loads(session.stdout.readline()))
                if first:
                    self.assertTrue(ask("1+usize(x)")["cache_stats"]["stored"])
                source.write_text(repaired)
                self.assertEqual(ask("usize(x)+2")["error"]["code"], "stale_context")
                self.assertEqual(session.wait(timeout=30), 1)
        self.propose(command, "usize(x)+2", code="postcondition")
        self.assertEqual(self.propose(command, "1+usize(x)")["reason"], "context")

    def test_the_files_are_recorded_before_any_proof_module_loads(self):
        code = """import os, runpy, sys
def hook(event, args):
    if event == "import" and args[0] == "lab.proof_cache":
        print(*(name for name in sys.modules if name.startswith("lab.")), flush=True)
        os._exit(0)
sys.addaudithook(hook)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        for name in ("focus_proof.py", "verified.py"):
            with self.subTest(name=name):
                run = subprocess.run([sys.executable, "-c", code, ROOT / "lab" / name], capture_output=True, text=True,
                                     timeout=30, check=True)
                self.assertEqual(run.stdout.split(), ["lab.solver", "lab.focus_proof"])

    def test_old_bytecode_bypasses_the_cache(self):
        # Two edits in one second can leave the bytecode of the first.
        lab, command = self.verifier()
        source = lab / "contracts.py"
        repaired, broken = self.broken(lab)
        second = (time.time_ns() // 10**9 - 60) * 10**9
        source.write_text(broken)
        os.utime(source, ns=(second, second + 1))
        bytecode = py_compile.compile(source, doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        os.utime(bytecode, ns=(second, second + 2))
        source.write_text(repaired)
        os.utime(source, ns=(second, second + 3))
        stats = self.propose(command, "usize(x)+2")
        self.assertEqual((stats["cache"], stats["stored"]), ("bypass", False))
        # Bytecode for another version is harmless, because Python ignores it.
        os.utime(source, ns=(second, second + 10**9))
        self.propose(command, "usize(x)+2", code="postcondition")
        self.assertTrue(self.propose(command, "1+usize(x)")["stored"])

    def test_a_file_that_cannot_be_read_only_disables_the_cache(self):
        lab, command = self.verifier()
        (lab / "notes.py").symlink_to("missing")
        self.assertEqual(self.propose(command, "1+usize(x)")["cache"], "bypass")
        self.propose(command, "usize(x)+2", code="postcondition")

    def test_a_changed_solver_package_bypasses_the_cache(self):
        data = self.export()
        self.assertTrue(self.solve(data)["stored"])
        package = Path(z3.__file__).parent
        for name in ("__init__.py", "z3core.py", "z3consts.py"):
            changed = {**proof_cache.LOADED, package / name: None}
            with self.subTest(name=name), patch.object(proof_cache, "verifier", return_value=changed):
                self.assertEqual(self.solve(data)["cache"], "bypass")
        with patch.object(z3, "__file__", str(self.root / "z3/__init__.py")):
            self.assertEqual(self.solve(data)["cache"], "bypass")
        self.assertEqual(self.solve(data)["cache"], "hit")

    def test_allocation_needs_a_vector_somewhere_in_the_program(self):
        self.name = "plain"
        program = """fn plain(x:u8)->usize !{alloc} ensures out==x = usize(x)
fn text(src:Bytes)->usize !{} ensures out==src.len = src.len
"""
        self.entry.write_text(program + """fn boxed(x:u8)->usize ensures out==1 = {
  let mut v=byte_vec()
  vec_push(mut v,x)
  vec_len(v)
}
""")
        self.assertTrue(self.paired()["stored"])
        self.entry.write_text(program)
        self.paired(code="unsupported_effect")

    def test_the_key_covers_every_module_the_verifier_can_import(self):
        lab = ROOT / "lab"
        seen, todo = set(), [lab / "focus_proof.py", lab / "verified.py"]
        while todo:
            path = todo.pop()
            if path in seen:
                continue
            seen.add(path)
            self.assertIn(path, proof_cache.LOADED)
            for node in ast.walk(ast.parse(path.read_bytes())):
                if isinstance(node, ast.Import):
                    names = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [f"{node.module}.{item.name}" if node.module else item.name for item in node.names]
                else:
                    continue
                for name in names:
                    parts = name.split(".")
                    files = [folder.joinpath(*parts[:n]).with_suffix(".py")
                             for folder in (lab, ROOT) for n in range(1, len(parts)+1)]
                    todo.extend(file for file in files if file.is_file())
        self.assertIn(lab / "local_ranges.py", seen)

    def test_cache_never_publishes_a_stale_result(self):
        self.solve(self.export())
        saved = self.artifact().read_bytes()
        original = contracts.Program.verify
        for edit in ([], ["--replace", "money,4", "money,3+1"]):
            self.helper.write_text(self.transfer)

            def change(program, cache):
                result = original(program, cache)
                self.helper.write_text("// changed\n" + self.transfer)
                return result

            with proof_cache.ProofCache(self.directory, self.compiler) as cache, \
                    patch.object(contracts.Program, "verify", change):
                with self.assertRaises(focus_proof.Failure) as exc:
                    focus_proof.verify(self.compiler, ROOT, self.name, ["--file", self.entry], edit, cache)
                self.assertEqual(exc.exception.fields["code"], "stale_context")
            self.assertEqual(saved, self.artifact().read_bytes())
        # The verifier can load a module late, after an update replaced it.
        self.helper.write_text(self.transfer.replace("dst+n", "n+dst"))
        with proof_cache.ProofCache(self.directory, self.compiler) as cache:
            result = contracts.Program(self.export()).verify(cache)
            with patch.object(proof_cache, "LOADED", {}):
                cache.publish(result["functions"])
            self.assertFalse(cache.stored)
            self.assertEqual(saved, self.artifact().read_bytes())
            cache.publish(result["functions"])
            self.assertTrue(cache.stored)

    def test_invalid_or_unavailable_cache_never_suppresses_a_check(self):
        self.entry.write_text("fn example(x:u8)->u8 ensures out >= 0 = x\nfn plain()->u8=7")
        data = self.export()
        self.paired()
        self.assertEqual(self.paired()["cache"], "hit")  # includes the warning
        item = self.artifact()
        good = item.read_bytes()
        for invalid in (b"", good[:-1], good + good, good[:90] + bytes([good[90] ^ 1]) + good[91:]):
            item.write_bytes(invalid)
            meta = self.solve(data)
            self.assertEqual((meta["reused"], meta["reason"]), (0, "corrupt"))
            self.assertEqual(item.read_bytes(), good)
        with patch.object(os, "replace", side_effect=OSError("write failed")):
            self.entry.write_text(self.entry.read_text().replace("=7", "=8"))
            self.assertFalse(self.solve(self.export())["stored"])
        self.assertEqual(item.read_bytes(), good)
        self.assertEqual(list(self.directory.iterdir()), [item])
        self.entry.write_text("fn example(x:u8)->u8 ensures out >= 0 = x+1")
        self.paired(code="out_of_range")
        for path in (item, self.directory):
            path.chmod(0o755)
            self.assertEqual(self.solve(data)["cache"], "bypass")
            path.chmod(0o600 if path == item else 0o700)
        held = self.root / "keep"
        item.rename(held)
        item.symlink_to(held)
        self.assertEqual(self.solve(data)["cache"], "bypass")
        self.assertEqual(held.read_bytes(), good)
        item.unlink()
        item.hardlink_to(held)
        self.assertEqual(self.solve(data)["cache"], "bypass")
        other = self.root / "other"
        other.symlink_to(self.directory)
        self.directory = other
        self.assertEqual(self.solve(data)["cache"], "bypass")

    def test_publication_only_recovers_abandoned_proof_temporaries(self):
        import fcntl

        self.entry.write_text("fn example(x:u8)->u8 ensures out == x = x")
        data = self.export()
        self.directory.mkdir(mode=0o700)

        def temp(number):
            return self.directory / f".slop-proof-{'a' * 64}.cache.{number:020x}"

        stale, busy, fresh, linked, alias, shared = map(temp, range(6))
        other = self.directory / ".slop-proof-unrelated.cache.1234"
        for path in (stale, busy, fresh, linked, shared, other):
            path.touch(mode=0o600)
            if path != fresh:
                os.utime(path, (1, 1))
        shared.chmod(0o644)
        (self.root / "other").hardlink_to(linked)
        alias.symlink_to(other)
        before = set(self.directory.iterdir())
        with busy.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            self.assertTrue(self.solve(data)["stored"])
            self.assertEqual(before - set(self.directory.iterdir()), {stale})
        self.artifact().unlink()
        self.assertTrue(self.solve(data)["stored"])
        self.assertEqual(before - set(self.directory.iterdir()), {stale, busy})

    def test_concurrent_publish_and_cli_usage(self):
        self.entry.write_text("fn example(x:u8)->u8 ensures out == x = x")
        args = [("--body", f"if x=={v} then {v} else x") for v in range(8)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda flags: self.invoke(*flags), args))
        self.assertTrue(all(json.loads(p.stderr)["stored"] for p in results))
        self.assertEqual(len(list(self.directory.iterdir())), 1)
        self.assertEqual(self.paired()["reason"], "functions")
        for flags in (("--cache-stats",), ("--cache-dir", ""), ("--cache-dir", "x", "--cache-dir", "y"),
                      ("--cache-dir", "--cache-stats")):
            result = self.invoke(*flags, status=2, cache=False)
            self.assertEqual(json.loads(result.stderr)["code"], "usage")

    def test_a_cached_proof_cannot_authorize_a_native_build_or_the_reverse(self):
        self.name = "main"
        proof = "fn main()->usize ensures out == 42 = 42"
        plain = "fn main()->usize = 42"
        self.entry.write_text(proof)
        self.paired()
        slot = self.artifact()
        saved = slot.read_bytes()
        command = [self.compiler, "--file", self.entry, "--json", "--cache-dir", self.directory, "--cache-stats"]
        failed = subprocess.run(command, capture_output=True, timeout=10, check=False)
        self.assertEqual((failed.returncode, failed.stdout), (1, b""))
        self.assertIn("contracts", json.loads(failed.stderr)["message"])
        self.entry.write_text(plain)
        for state in ("miss", "hit"):
            run = subprocess.run(command, capture_output=True, timeout=10, check=True)
            self.assertEqual(json.loads(run.stderr)["cache"], state)
            self.assertIn(b"int main(", run.stdout)
        self.paired(code="missing_contract")
        self.assertEqual(slot.read_bytes(), saved)
        self.entry.write_text(proof)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_unchanged_contract_never_excuses_an_unused_broken_helper(self):
        self.helper.write_text(self.transfer + "\nfn spare(x:u8)->u8 = x\n")
        self.paired()
        saved = self.artifact().read_bytes()
        self.helper.write_text(self.transfer + "\nfn spare(x:u8)->u8 = x+1\n")
        err = self.paired(code="out_of_range")
        self.assertEqual((err["function"], err["inputs"]), ("spare", {"x": 255}))
        self.assertEqual(self.artifact().read_bytes(), saved)
        self.helper.write_text(self.transfer + "\nfn spare(x:u8)->u8 ensures out == x = x\n")
        self.assertEqual(self.paired()["checked"], 1)

    def test_contract_effect_and_resolution_changes_revisit_the_right_callers(self):
        a = "fn leaf(x:u8)->u8 ensures out == x = x"
        b = "fn other(x:u8)->u8 ensures out == x = x"
        caller = "fn example(x:u8)->u8 ensures out == x = leaf(x)"
        self.entry.write_text(f"{a}\n{b}\n{caller}")
        before = self.export()["revision"]
        self.paired()
        self.entry.write_text("// 🦕\n" + self.entry.read_text())
        self.assertNotEqual(before, self.export()["revision"])
        self.assertEqual(self.paired()["reused"], 3)
        self.paired("--against", before, code="stale_context")
        changed = a.replace("ensures", "!{state} ensures")
        self.entry.write_text(f"{changed}\n{b}\n{caller}")
        self.assertEqual(self.paired()["checked"], 2)
        self.entry.write_text("\n".join((changed.replace("==", "<="), b, caller)))
        err = self.paired(code="postcondition")
        self.assertEqual(err["function"], "example")
        self.assertEqual(err["replay"]["status"], "not_reproduced")
        self.entry.write_text("\n".join((changed, b, caller.replace("leaf", "other"))))
        self.assertEqual(self.paired()["checked"], 1)


if __name__ == "__main__":
    unittest.main()
