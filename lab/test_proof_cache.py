"""Cross-process proof reuse must agree with a full proof, including diagnostics."""

import ast
import gc
import json
import mmap
import os
import py_compile
import random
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
from lab import certificates, contracts, focus_proof, proof_cache, shared_cache, verified

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/contracts"
COMPILER = compiler_path()


PROCFS = sys.platform.startswith("linux") and Path("/proc/self/maps").is_file()


@unittest.skipUnless(PROCFS or sys.platform == "darwin", "needs the loaded solver image")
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

    def artifacts(self):
        return {path.name: path.read_bytes() for path in self.directory.glob("slop-proof-*.cache")}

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

    def test_new_importer_reuses_one_module_despite_new_numbers_and_local_types(self):
        # Every function is checked, even if the client names only one.
        self.helper.write_text("".join(f"pub fn value{i}()->usize ensures out=={i} = {i}\n" for i in range(150)))
        self.entry.write_text("use accounts.{value1}\nfn main()->usize ensures out==1 = value1()\n")

        def check(cache):
            command = verified.command_for(self.compiler, ROOT, self.entry)
            return verified.prove_unit(command, cache, lazy=bool(cache))

        with proof_cache.ProofCache(self.directory, self.compiler) as cache:
            self.assertFalse(check(cache)[2].cached)
            record, = self.directory.glob("slop-module-*.cache")
            self.assertEqual(record.stat().st_size, proof_cache.HEADER.size + 150*proof_cache.VERDICT.size)
            (self.root/"local.slop").write_text("pub type Box = {value:usize}\n")
            self.entry = self.root/"another.slop"
            self.entry.write_text("use local.{Box}\nuse accounts.{value42}\n"
                                  "fn main()->usize ensures out==42 = Box(value42()).value\n")
            cold = check(None)
            prove = contracts.Program.prove

            def only_entry(program, fn):
                self.assertEqual(fn.symbol, "main")
                return prove(program, fn)

            with patch.object(contracts.Program, "prove", only_entry):
                warm = check(cache)
            self.assertEqual(cold[:2], warm[:2])
            self.assertEqual(len(warm[2].cached), 150)
            self.assertEqual(cache.stats(warm[1]["functions"])["checked"], 1)
            self.assertEqual(len(check(cache)[2].cached), 151)

    def test_standalone_library_and_resolved_transitive_dependencies(self):
        leaf = self.root/"leaf.slop"
        original = "pub fn step(x:u8)->u8 ensures out==x = x\n"
        leaf.write_text(original)
        self.helper.write_text("use leaf.{step}\npub fn relay(x:u8)->u8 ensures out==x = step(x)\n")
        self.entry, self.name = self.helper, "relay"
        self.assertEqual(self.solve(self.export())["checked"], 2)
        self.entry, self.name = self.root/"client.slop", "client"
        self.entry.write_text("use accounts.{relay}\nfn client()->u8 ensures out==4 = relay(4)\n")

        def reused():
            return {row["name"] for row in self.solve(self.export())["functions"] if row["reused"]}

        self.assertEqual(reused(), {"step", "relay"})
        # The relay contract is unchanged, so the entry's own proof stays valid.
        for change in ("x+0", "0+x"):
            leaf.write_text(original.replace(" = x\n", f" = {change}\n"))
            self.assertEqual(reused(), {"client"})
            self.assertEqual(reused(), {"step", "relay", "client"})
        saved = {p.name: p.read_bytes() for p in self.directory.glob("slop-module-*.cache")}
        leaf.write_text(original.replace("out==x", "out<=x"))
        self.assertEqual(self.paired(code="postcondition")["function"], "relay")
        leaf.write_text(original.replace(" = x\n", " = 0\n"))
        self.assertEqual(self.paired(code="postcondition")["function"], "step")
        self.assertEqual(saved, {p.name: p.read_bytes() for p in self.directory.glob("slop-module-*.cache")})
        leaf.write_text(original)
        self.assertEqual(reused(), {"step", "relay", "client"})

    def test_module_record_binds_compiler_target_width_and_solver_policy(self):
        self.entry.write_text("use accounts.{value}\nfn example()->usize ensures out==7 = value()\n")
        self.helper.write_text("pub fn value()->usize ensures out==7 = 7\n")
        data = self.export()
        self.assertEqual(self.solve(data)["checked"], 2)
        self.assertEqual(self.solve(data)["reused"], 2)
        self.assertEqual(self.solve(dict(data, usize_bits=32 if data["usize_bits"] == 64 else 64))["reused"], 0)
        with proof_cache.ProofCache(self.directory, self.compiler) as cache:
            cache.target = "different-target"
            program = contracts.Program(data)
            program.verify(cache)
            self.assertFalse(program.cached)
        with patch.dict(contracts.OPTIONS, random_seed=17):
            self.assertEqual(self.solve(data)["reused"], 0)
        other = self.root/"different-compiler"
        shutil.copyfile(self.compiler, other)
        other.chmod(0o700)
        with other.open("ab") as output:
            output.write(b"revision")
        self.compiler = other
        self.assertEqual(self.solve(data)["reused"], 0)

    def test_logical_and_unused_imports_invalidate_the_module(self):
        leaf = self.root/"leaf.slop"
        source = "pub fn step(x:u8)->u8 ensures out==x = x\n"
        leaf.write_text(source)
        self.entry.write_text("use accounts.{relay}\nfn example(x:u8)->u8 ensures out==x = relay(x)\n")
        self.helper.write_text("use leaf.{step}\npub fn relay(x:u8)->u8 ensures out==step(x) = x\n")
        self.assertEqual(self.solve(self.export())["checked"], 3)
        leaf.write_text(source.replace("out==x = x", "out==0 = 0"))
        self.assertEqual(self.paired(code="postcondition")["function"], "relay")
        self.helper.write_text("use leaf.{step}\npub fn relay(x:u8)->u8 ensures out==x = x\n")
        self.solve(self.export())
        leaf.write_text(source.replace(" = x\n", " = x+0\n"))
        rows = self.solve(self.export())["functions"]
        self.assertEqual({row["name"] for row in rows if not row["reused"]}, {"step", "relay"})

    def test_renumbered_generic_instances_and_payloads_keep_their_types(self):
        (self.root/"local.slop").write_text("pub type Box = {value:u8}\n")
        prefix = "use local.{Box}\n"
        self.helper.write_text("pub fn keep[T:Copy](x:T)->T ensures out==x = x\n")
        caller = "use accounts.{keep}\nfn example(x:u8)->u8 ensures out==x = keep(x)\n"
        self.entry.write_text(caller)
        self.assertEqual(self.solve(self.export())["checked"], 2)
        self.entry.write_text(prefix + caller)
        rows = self.solve(self.export())["functions"]
        self.assertEqual([r["name"] for r in rows if r["reused"]], ["keep[u8]"])
        self.entry.write_text(prefix + caller.replace("u8", "u32"))
        self.assertEqual(self.solve(self.export())["reused"], 0)
        for name, file, helper, callee in (("first_or", "first_or", "optional", "first"),
                                          ("pair_cost", "charge", "checked", "plus")):
            with self.subTest(file=file):
                self.name = name
                shutil.copy(EXAMPLES/f"{helper}.slop", self.root)
                source = (EXAMPLES/f"{file}.slop").read_text()
                self.entry.write_text(source)
                self.assertEqual(self.solve(self.export())["checked"], 2)
                self.entry.write_text(prefix + source)
                rows = self.solve(self.export())["functions"]
                self.assertEqual([r["name"] for r in rows if r["reused"]], [callee])

    def test_module_key_follows_retargeted_import_with_the_same_source_set(self):
        for tag, value in (("a", 1), ("b", 2)):
            (self.root/f"{tag}.slop").write_text(
                f"pub fn {tag}()->u8 ensures out==0 = 0\npub fn pick()->u8 ensures out=={value} = {value}\n")
        link = self.root/"alias.slop"
        link.symlink_to("a.slop")
        self.helper.write_text("use alias.{pick}\npub fn relay()->u8 ensures out==1 = pick()\n")
        self.entry.write_text("use a.{a}\nuse b.{b}\nuse accounts.{relay}\nfn example()->u8 ensures out==1 = relay()\n")
        data = self.export()
        self.solve(data)
        link.unlink()
        link.symlink_to("b.slop")
        self.assertEqual(data["modules"], self.export()["modules"])
        self.assertEqual(self.paired(code="postcondition")["function"], "relay")

    def test_module_poisoning_rejects_all_rows_and_repairs_after_success(self):
        self.helper.write_text("pub fn first()->u8 ensures out==1 = second()\n"
                               "fn second()->u8 ensures out==1 = 1\n")
        template = "use accounts.{{first}}\nfn example()->u8 ensures out=={} = first()+{}\n"
        self.entry.write_text(template.format(1, 0))
        self.assertEqual(self.solve(self.export())["checked"], 3)
        path, = self.directory.glob("slop-module-*.cache")
        good = path.read_bytes()
        magic, key, _ = proof_cache.HEADER.unpack_from(good)
        payload = good[proof_cache.HEADER.size:-proof_cache.VERDICT.size] + proof_cache.VERDICT.pack(0, 2)
        checksum = shared_cache.BlobStore.checksum("module", key.hex(), payload)
        invalid = proof_cache.HEADER.pack(magic, key, checksum) + payload
        wrong_key = proof_cache.HEADER.pack(magic, bytes(32), checksum) + good[proof_cache.HEADER.size:]
        for i, damaged in enumerate((good[:-1], good + b"x", good[:-1] + bytes([good[-1] ^ 1]), invalid, wrong_key), 1):
            path.write_bytes(damaged)
            self.entry.write_text(template.format(i+1, i))
            meta = self.solve(self.export())
            self.assertEqual((meta["checked"], meta["reason"]), (3, "corrupt"))
            self.assertEqual(path.read_bytes(), good)
        # A valid record for another module cannot supply these verdicts.
        self.helper.write_text(self.helper.read_text().replace(" = 1\n", " = 2\n"))
        with self.assertRaises(contracts.Rejected) as error:
            self.solve(self.export())
        self.assertEqual(error.exception.diagnostic["function"], "second")
        self.assertEqual(path.read_bytes(), good)

    @unittest.skipUnless(PROCFS, "Linux mapping identity")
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
        if sys.platform == "darwin":
            path, device, inode, boot = proof_cache.darwin_solver_image()
            self.assertEqual((os.stat(path).st_dev, os.stat(path).st_ino), (device, inode))
            for dev, ino in ((device, inode + 1), (device + 1, inode)):
                with patch.object(proof_cache, "darwin_solver_image", return_value=(path, dev, ino, boot)):
                    with self.assertRaisesRegex(OSError, "Z3 image changed"):
                        proof_cache.solver_build()
            return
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
        self.assertEqual(len(self.artifacts()), 3)
        for name in self.artifacts():
            self.assertEqual((self.directory / name).stat().st_mode & 0o777, 0o600)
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
        saved = self.artifacts()
        self.helper.write_text(changed.replace("n <= src", "n < src"))
        problem = self.paired(code="precondition")
        self.assertEqual((problem["function"], problem["callee"]), ("pay", "transfer"))
        self.helper.write_text(changed.replace("dst = n+dst", "dst = dst"))
        self.assertEqual(self.paired(code="postcondition")["function"], "transfer")
        self.helper.write_text(changed.replace("n <= src", "false"))
        self.paired(code="empty_domain")
        self.helper.write_text(changed.replace("dst = n+dst", "dst = false"))
        self.paired(code="type_mismatch")
        self.assertEqual(self.artifacts(), saved)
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
        prior = self.artifacts()
        revision = self.export()["revision"]
        self.assertEqual(self.paired()["reused"], 4)
        # Even on a hit an unknown answer for the type itself fails closed.
        with (patch.object(z3.Solver, "check", return_value=z3.unknown),
              patch.object(certificates, "answer", return_value=(None, None)) as local,
              self.assertRaises(contracts.Rejected) as error):
            self.solve(self.export())
        local.assert_called_once()
        self.assertEqual(error.exception.diagnostic["code"], "unknown")
        self.helper.write_text(status.replace("where 100 <= code", "where 600 <= code"))
        self.paired(code="empty_invariant")
        self.helper.write_text(status.replace("where 100 <= code < 600", "where 100 <= code <= 600"))
        self.paired("--against", revision, code="stale_context")
        self.assertEqual(self.paired(code="postcondition")["inputs"], {"status": {"code": 600}})
        self.helper.write_text(status.replace("code<600 then", "code<=600 then"))
        self.assertEqual(self.paired(code="precondition")["arguments"], {"code": 600})
        self.assertEqual(self.artifacts(), prior)
        self.helper.write_text(status.replace("where 100 <= code", "where 99 <= code"))
        self.assertEqual(self.paired()["reused"], 0)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_record_vectors_depend_on_field_order_and_invariants(self):
        source = """type Span = private {start:u32,end:u32} where start<=end
fn example(in xs:[Span])->u32
  requires xs.len>0
  ensures out==xs[0].start && out<=xs[0].end
= {
  let mut v=Vec[Span]()
  v.push(Span(xs[0].start,xs[0].end))
  v[0].start
}
"""
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 1)
        self.assertEqual(self.paired()["cache"], "hit")
        self.entry.write_text(source.replace("start:u32,end:u32", "end:u32,start:u32"))
        self.paired(code="record_invariant")
        self.entry.write_text(source.replace("where start<=end", "where true"))
        self.paired(code="postcondition")
        self.entry.write_text(source)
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
        saved = self.artifacts()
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
        self.assertEqual(self.artifacts(), saved)
        helper.write_text(source.replace("i < xs.len then", "xs.len > i then"))
        self.assertEqual(self.paired()["reused"], 1)
        self.assertEqual(self.paired()["cache"], "hit")
        self.entry.write_text(FIRST.read_text().replace("u32", "u64"))
        helper.write_text(source.replace("u32", "u64"))
        self.assertEqual(self.paired()["reused"], 0)

    def test_private_comparisons_are_part_of_the_callers_cache_key(self):
        source = """fn same(a b:u8)->Bool !{} = a==b
fn example(x:u8)->Bool ensures out==(x==3) = same(x,3)
"""
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        # Rebuild an expression when the caller changes but the helper is cached.
        self.entry.write_text(source.replace("same(x,3)", "same(3,x)"))
        self.assertEqual(self.paired()["reused"], 1)
        self.entry.write_text(source.replace("a==b", "a!=b"))
        failure = self.paired(code="postcondition")
        self.assertEqual((failure["function"], failure["execution"]["status"]), ("example", "violated"))
        self.entry.write_text(source.replace("a==b", "{ a==b }"))
        self.assertEqual(self.paired(code="postcondition")["missing_contracts"], ["same"])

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
        saved = self.artifacts()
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
        self.assertEqual(self.artifacts(), saved)
        helper.write_text(plain)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        helper.write_text(original)
        self.assertEqual(self.paired()["reused"], 2)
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
        saved = self.artifacts()
        self.entry.write_text(source.replace("Flag[u8]", "Flag[u16]"))
        self.paired(code="contract_type")
        self.assertEqual(self.artifacts(), saved)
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
        saved = self.artifacts()
        self.entry.write_text(PHANTOM.replace("fits[u32]", "fits[u16]"))
        problem = self.paired(code="postcondition")
        self.assertEqual((problem["function"], problem["inputs"]), ("fits[u16]", {"x": 65536}))
        self.assertEqual(self.artifacts(), saved)
        self.entry.write_text(PHANTOM)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_union_layout_changes_invalidate_cached_calls_and_counterexamples_replay(self):
        self.name = "alert"
        source = (EXAMPLES / "reading.slop").read_text()
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired()["reused"], 2)
        prior = self.artifacts()
        bad = self.paired("--replace", "High => true", "High => false", code="postcondition")
        self.assertEqual(bad["replay"]["status"], "reproduced")
        self.assertGreaterEqual(bad["inputs"]["r"]["Sample"], 100)
        self.assertEqual(self.artifacts(), prior)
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
        original = self.artifacts()
        bad = self.paired("--body", "magnitude(a -| b)", code="postcondition")
        self.assertEqual(bad["replay"]["status"], "reproduced")
        self.assertGreater(bad["inputs"]["a"] - bad["inputs"]["b"], 32767)
        self.name = "magnitude"
        bad = self.paired("--body", "if x<0 then Ok(-x) else Ok(x)", code="out_of_range")
        self.assertEqual(bad["inputs"], {"x": -32768})
        self.assertEqual(self.artifacts(), original)
        self.assertEqual(self.paired()["cache"], "hit")
        self.entry.write_text(DISTANCE.read_text().replace("i16", "i32"))
        self.assertEqual(self.paired()["reused"], 0)

    def test_each_generic_use_needs_its_own_current_proof(self):
        from lab.test_generic_contracts import NEXT, NARROW

        self.name = "next"
        source = NEXT.read_text()
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 4)
        saved = self.artifacts()
        self.assertEqual(self.paired()["reused"], 4)
        issue = self.paired("--body", NARROW, code="postcondition")
        self.assertEqual((issue["function"], issue["inputs"]), ("next[u32]", {"x": 65535}))
        self.assertEqual(self.artifacts(), saved)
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
        saved = self.artifacts()
        bad = self.paired("--body", "plus(price *| 2,fee)", code="postcondition")
        self.assertEqual((bad["replay"]["status"], bad["inputs"]["fee"]), ("reproduced", 0))
        self.assertEqual(self.artifacts(), saved)
        helper.write_text(source.replace("a +? b", "Ok(a +% b)"))
        bad = self.paired(code="postcondition")
        self.assertEqual(bad["function"], "plus")
        self.assertEqual(self.artifacts(), saved)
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
        saved = self.artifacts()
        self.helper.write_text(self.transfer.replace("dst = dst+n", "dst = n+dst"))
        with patch.object(z3.Solver, "check", return_value=z3.unknown), self.assertRaises(contracts.Rejected) as caught:
            self.solve(self.export())
        self.assertEqual(caught.exception.diagnostic["code"], "unknown")
        self.assertEqual(caught.exception.diagnostic["function"], "transfer")
        self.assertEqual(self.artifacts(), saved)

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
        self.assertEqual(self.paired()["reused"], 4)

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
        self.assertEqual([row["name"] for row in self.paired()["functions"] if not row["reused"]], ["example"])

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
        self.assertEqual(self.paired("--root", self.root.parent)["reused"], 2)
        self.assertEqual(self.paired("--root", self.root)["reused"], 2)
        for directory in ("one", "two"):
            std = self.root / directory
            std.mkdir()
            (std / "probe.slop").write_text("pub fn value()->u8 ensures out==2 = 2")
            self.entry.write_text("use std.probe.{value}\nfn example()->u8 ensures out==2 = value()")
            self.assertEqual(self.paired("--std-root", std)["reused"], 0 if directory == "one" else 2)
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
            self.assertEqual(self.solve(wide)["cache"], "miss")
            self.assertEqual(self.solve(wide)["reused"], 1)
        self.assertEqual(self.solve(wide)["reused"], 1)
        with patch.object(z3, "get_full_version", return_value="different build"):
            self.assertEqual(self.solve(wide)["reused"], 0)
        self.assertEqual(self.solve(wide)["reused"], 1)
        other = self.root / "alternate"
        shutil.copy2(self.compiler, other)
        with other.open("ab") as f:
            f.write(b"new compiler")
        self.compiler = other
        self.assertEqual(self.solve(wide)["cache"], "miss")

    def verifier(self):
        """Copy the verifier, so that a test can replace its files.

        Two edits within a second can leave bytecode behind, so Python must not write any.
        """
        lab = self.root / "lab"
        (self.root / "build").mkdir()
        shutil.copy2(proof_cache.KERNEL, self.root / "build/slop-verify")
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
        self.assertEqual(self.propose(command, "1+usize(x)")["cache"], "miss")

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
            changed = {**proof_cache.LOADED, str(package / name): None}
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
            self.assertIn(str(path), proof_cache.LOADED)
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
        saved = self.artifacts()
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
            self.assertEqual(saved, self.artifacts())
        # The verifier can load a module late, after an update replaced it.
        self.helper.write_text(self.transfer.replace("dst+n", "n+dst"))
        with proof_cache.ProofCache(self.directory, self.compiler) as cache:
            result = contracts.Program(self.export()).verify(cache)
            with patch.object(proof_cache, "LOADED", {}):
                cache.publish(result["functions"])
            self.assertFalse(cache.stored)
            self.assertEqual(saved, self.artifacts())
            cache.publish(result["functions"])
            self.assertTrue(cache.stored)

    def test_invalid_or_unavailable_cache_never_suppresses_a_check(self):
        self.entry.write_text("fn example(x:u8)->u8 ensures out >= 0 = x")
        data = self.export()
        self.paired()
        self.assertEqual(self.paired()["cache"], "hit")  # includes the warning
        item = self.artifact()
        good = item.read_bytes()
        for invalid in (b"", good[:-1], good + good, good[:-1] + bytes([good[-1] ^ 1])):
            item.write_bytes(invalid)
            meta = self.solve(data)
            self.assertEqual((meta["reused"], meta["reason"]), (0, "corrupt"))
            self.assertEqual(item.read_bytes(), good)
        with patch.object(os, "replace", side_effect=OSError("write failed")):
            self.entry.write_text(self.entry.read_text().replace("= x", "= 7"))
            self.assertFalse(self.solve(self.export())["stored"])
        self.assertEqual(item.read_bytes(), good)
        self.assertEqual(self.artifacts(), {item.name: good})
        self.assertFalse(list(self.directory.glob(".slop-proof-*")))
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
        self.assertEqual(len(self.artifacts()), len(args))
        for flags in args:
            self.assertEqual(self.paired(*flags)["cache"], "hit")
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
        saved = self.artifacts()
        self.helper.write_text(self.transfer + "\nfn spare(x:u8)->u8 = x+1\n")
        err = self.paired(code="out_of_range")
        self.assertEqual((err["function"], err["inputs"]), ("spare", {"x": 255}))
        self.assertEqual(self.artifacts(), saved)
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

    def test_store_location_and_negative_environment_inputs(self):
        home = self.root / "home"
        xdg = self.root / "xdg"
        with patch.dict(os.environ, {"HOME": str(home)}, clear=True):
            self.assertEqual(proof_cache.cache_directory(), home / ".cache/sloplang/v2")
            os.environ["XDG_CACHE_HOME"] = str(xdg)
            self.assertEqual(proof_cache.cache_directory(), xdg / "sloplang/v2")
            os.environ["SLOP_CACHE_DIR"] = "relative"
            self.assertIsNone(proof_cache.cache_directory())
            os.environ["SLOP_CACHE_DIR"] = str(self.directory)
            self.assertEqual(proof_cache.cache_directory(), self.directory)
            self.assertEqual(proof_cache.cache_directory(home), home)
        data = self.export()
        self.assertEqual(self.solve(data)["cache"], "miss")
        with patch.dict(os.environ, Z3_TEST_SETTING=""):
            self.assertEqual(self.solve(data)["cache"], "miss")
        self.assertEqual(self.solve(data)["cache"], "hit")
        for limit in ("0", "-1", "nan", "inf", "bad"):
            with patch.dict(os.environ, SLOP_CACHE_MAX_GB=limit):
                self.assertEqual(self.solve(data)["cache"], "bypass")
        for marker in ("file", "folder"):
            checkout = self.root / marker
            checkout.mkdir(mode=0o700)
            git = checkout / ".git"
            if marker == "file":
                git.touch()
            else:
                git.mkdir()
            self.directory = checkout / "sub/cache"
            self.assertEqual(self.solve(data)["cache"], "bypass")
            self.assertFalse(self.directory.parent.exists())
        link = self.root / "parent"
        link.symlink_to(self.root)
        self.directory = link / "unsafe"
        self.assertEqual(self.solve(data)["cache"], "bypass")
        self.assertFalse(self.directory.exists())

    def test_textual_proof_decisions_survive_trivia_removal(self):
        source = "fn example(n:u8)->u8 ensures out==n = { prove all(n+0,n + 0,|i| i<n)\n n }"
        self.entry.write_text(source)
        self.assertTrue(self.paired()["stored"])
        self.entry.write_text("// moved\n" + source.replace("n + 0", "n+0"))
        self.paired(code="empty_range")
        source = "fn example(n:u8)->u8 ensures out==trunc_div(n,255) = n/255"
        self.entry.write_text(source)
        self.assertTrue(self.paired()["stored"])
        self.entry.write_text("fn trunc_div(n d:u8)->u8 = 1\n" + source)
        self.paired(code="operator_shadow")

    def test_mutual_induction_is_cached_as_a_group(self):
        source = ("fn example(x:u8)->u8 ensures out==0 decreases x = if x==0 then 0 else other(x-1)\n"
                  "fn other(x:u8)->u8 ensures out==0 decreases x = if x==0 then 0 else example(x-1)\n")
        self.entry.write_text(source)
        self.assertEqual(self.paired()["checked"], 2)
        self.entry.write_text("// same cycle\n" + source)
        self.assertEqual(self.paired()["reused"], 2)
        self.entry.write_text(source.replace("else example(x-1)", "else example(x)"))
        self.paired(code="recursive_decrease")
        self.entry.write_text(source.replace("else example(x-1)", "else example(x-1)+0"))
        self.assertEqual(self.paired()["checked"], 2)

    def test_bad_lock_rejected_before_flock(self):
        import fcntl

        data = self.export()
        target = self.root / "held"
        target.touch(mode=0o600)
        target.write_bytes(b"intact")
        for kind in ("fifo", "directory", "symlink", "hardlink", "public"):
            self.directory = self.root / kind
            self.directory.mkdir(mode=0o700)
            lock = self.directory / proof_cache.LOCK
            if kind == "fifo":
                os.mkfifo(lock, 0o600)
            elif kind == "directory":
                lock.mkdir(mode=0o700)
            elif kind == "symlink":
                lock.symlink_to(target)
            elif kind == "hardlink":
                lock.hardlink_to(target)
            else:
                lock.touch()
                lock.chmod(0o644)
            with self.subTest(kind=kind), patch.object(fcntl, "flock", side_effect=AssertionError):
                self.assertEqual(self.solve(data)["cache"], "bypass")
                self.assertEqual(target.read_bytes(), b"intact")
                self.assertEqual(list(self.directory.iterdir()), [lock])

    def test_bad_payload_and_special_files(self):
        self.entry.write_text("fn example()->u8 ensures out==0 = 0")
        data = self.export()
        self.solve(data)
        item = self.artifact()
        original = item.read_bytes()
        magic, key, _ = proof_cache.HEADER.unpack_from(original)
        for row in ((0, 0), (1, 2)):
            payload = proof_cache.VERDICT.pack(*row)
            checksum = proof_cache.BlobStore.checksum("proof", key.hex(), payload)
            item.write_bytes(proof_cache.HEADER.pack(magic, key, checksum) + payload)
            self.assertEqual(self.solve(data)["reason"], "corrupt")
            self.assertEqual(item.read_bytes(), original)
        with item.open("wb") as stream:
            stream.truncate(1 << 30)
        self.assertEqual(self.solve(data)["reason"], "corrupt")
        self.assertEqual(item.read_bytes(), original)
        item.unlink()
        os.mkfifo(item, 0o600)
        self.assertEqual(self.solve(data)["cache"], "bypass")
        self.assertTrue(item.is_fifo())
        item.unlink()
        item.mkdir(mode=0o700)
        self.assertEqual(self.solve(data)["cache"], "bypass")
        self.assertTrue(item.is_dir())

    def test_budget_evicts_least_recently_read_safe_blob(self):
        store = proof_cache.BlobStore(self.directory)
        self.addCleanup(store.close)
        keys = [proof_cache.fingerprint("sample", i) for i in range(3)]
        paths = [self.directory / store.name("proof", key) for key in keys]
        store.publish([("proof", key, b"pass") for key in keys[:2]])
        other = self.directory / "unrelated"
        other.write_bytes(b"keep")
        alias = self.directory / store.name("proof", "f" * 64)
        alias.symlink_to(other)
        for i, path in enumerate(paths[:2], 1):
            os.utime(path, (i, i))
        store.limit = sum(max(p.stat().st_size, p.stat().st_blocks * 512) for p in paths[:2])
        self.assertEqual(store.read("proof", keys[0], 4), b"pass")
        store.publish([("proof", keys[2], b"pass")])
        self.assertEqual([path.exists() for path in paths], [True, False, True])
        self.assertEqual(alias.read_bytes(), b"keep")

    def test_usage_hint_only_saves_scans_and_a_damaged_hint_is_ignored(self):
        attributes = {}

        def save(fd, name, data):
            attributes[name] = data

        def read(fd, name):
            return attributes.get(name, b"")

        store = shared_cache.BlobStore(self.directory)
        self.addCleanup(store.close)
        keys = [shared_cache.fingerprint("sample", i) for i in range(5)]
        with (patch.object(os, "getxattr", read, create=True), patch.object(os, "setxattr", save, create=True),
              patch.object(store, "trim", wraps=store.trim) as scan):
            store.publish([("proof", keys[0], b"pass")])
            store.publish([("proof", keys[1], b"pass")])
            self.assertEqual(scan.call_count, 1)
            attributes[shared_cache.USAGE] = bytes(40)
            store.publish([("proof", keys[2], b"pass")])
            self.assertEqual(scan.call_count, 2)
            # An older writer knows nothing about the hint.
            other = self.directory / "other"
            other.write_bytes(b"keep")
            store.publish([("proof", keys[3], b"pass")])
            self.assertEqual(scan.call_count, 3)
            store.limit = 1
            store.publish([("proof", keys[4], b"pass")])
            self.assertEqual(scan.call_count, 4)
            self.assertEqual(self.artifacts(), {})
            self.assertEqual(other.read_bytes(), b"keep")

    def test_collecting_a_checked_helper_cannot_change_the_caller_witness(self):
        self.helper.write_text("""pub fn copy(x:u32)->u32 requires x<10 ensures out>=x
= if x==0 then 0 else x
""")
        source = """use accounts.{copy}
fn relay(x:u32)->u32 requires x<6 ensures out>=x = copy(x)
fn main()->usize ensures out>=1 = usize(relay(1))
"""
        self.entry.write_text(source)
        command = verified.command_for(self.compiler, ROOT, self.entry)
        prove = contracts.Program.prove

        def collect(program, fn):
            if fn.name == "relay":
                gc.collect()
            return prove(program, fn)

        def witness(cache):
            with (patch.object(z3.z3, "_main_ctx", None), patch.object(contracts.Program, "prove", collect),
                  self.assertRaises(verified.Failure) as caught):
                verified.prove_unit(command, cache, lazy=True)
            self.assertEqual(caught.exception.fields["code"], "postcondition")
            return caught.exception.fields

        with proof_cache.ProofCache(self.directory, self.compiler) as cache:
            verified.prove_unit(command, cache, lazy=True)
            self.entry.write_text(source.replace("out>=x", "out==x"))
            self.assertEqual(witness(None), witness(cache))
            self.assertTrue(cache.entries[0][1])

    def test_repeated_reads_preserve_the_full_question_and_witness(self):
        from lab import solver_terms

        source = """pub fn at(s:Bytes,i:usize)->usize !{}
  ensures out==(if i<s.len then widen(s[i]) else 0)
= if i<s.len then widen(s[i]) else 0
pub fn same(s:Bytes,i:usize)->Bool !{}
  requires i<s.len
  ensures out==(at(s,i)==at(s,i) && at(s,i)==widen(s[i]))
= at(s,i)==widen(s[i])
"""
        command = verified.command_for(self.compiler, ROOT, self.entry, subject="same")

        def check(cache):
            with patch.object(z3.z3, "_main_ctx", None):
                try:
                    return verified.prove_unit(command, cache, library=True, lazy=cache is not None)[:2]
                except verified.Failure as error:
                    return None, error.fields

        self.entry.write_text(source)
        with proof_cache.ProofCache(self.directory, self.compiler) as cache:
            cold = check(None)
            self.assertIsNotNone(cold[0], cold[1])
            with patch.object(solver_terms, "Terms", wraps=solver_terms.Terms) as make:
                self.assertEqual(check(cache), cold)
                self.assertEqual(make.call_count, 2)
                self.assertEqual(check(cache), cold)
                self.assertEqual(make.call_count, 2)
            for edit, code in (("at(s,i)!=widen(s[i])", "postcondition"),
                               ("at(s,i)==widen(s[i+1])", "out_of_bounds")):
                self.entry.write_text(source.replace("= at(s,i)==widen(s[i])", "= "+edit))
                cold = check(None)
                self.assertEqual(cold[1]["code"], code)
                self.assertEqual(check(cache), cold)
                self.assertTrue(cache.entries[0][1])

    def test_a_plain_check_only_loads_bindings_when_needed(self):
        # Inspect imports in a new process. Most tests already imported Z3.
        self.entry.write_bytes((EXAMPLES / "increment.slop").read_bytes())
        script = """import sys
from lab import verified, contracts, solver
available = solver.bundled(contracts.MEMORY, verified.solver_errors) is not None
status = verified.main()
print(available, 'z3' in sys.modules, file=sys.stderr)
sys.exit(status)
"""

        def run(status=0, **extra):
            env = dict(os.environ, SLOP_CACHE_DIR=str(self.directory), **extra)
            result = subprocess.run([sys.executable, "-E", "-c", script, self.compiler, ROOT, "check",
                                     "--file", self.entry, "--json"], env=env, cwd=ROOT,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, status, result.stderr)
            return result.stdout, result.stderr.splitlines()

        cold, first = run()
        warm, second = run()
        self.assertEqual(cold, warm)
        self.assertEqual(first[-1].split()[-1], "True")
        self.assertIn(second[-1], ("True False", "False True"))
        # Custom library search paths use the regular loader even on hits.
        self.assertEqual(run(Z3_LIBRARY_PATH="")[1][-1], "False True")
        self.entry.write_text(self.entry.read_text().replace("= n+1\n", "= n\n"))
        _, bad = run(status=1)
        self.assertEqual(json.loads(bad[0])["code"], "postcondition")
        self.assertEqual(bad[-1].split()[-1], "True")

    def test_solver_only_and_checked_verdicts_cannot_cross_cache_domains(self):
        from lab import native_kernel
        self.entry.write_text("use accounts.{value}\nfn main()->usize ensures out==7 = value()\n")
        self.helper.write_text("pub fn value()->usize ensures out==7 = 7\n")
        command = verified.command_for(self.compiler, ROOT, self.entry)
        with proof_cache.ProofCache(self.directory, self.compiler) as cache:
            verified.prove_unit(command, cache)
            self.assertEqual(len(verified.prove_unit(command, cache)[2].cached), 2)
            with patch.object(native_kernel, "check", wraps=native_kernel.check) as check:
                _, _, program = verified.prove_unit(command, cache, evidence=native_kernel.Fresh())
                self.assertFalse(program.cached)
                check.assert_called_once()
                _, _, program = verified.prove_unit(command, cache, evidence=native_kernel.Fresh())
                self.assertEqual(len(program.cached), 2)
                check.assert_called_once()

    def test_auto_store_across_commands_and_certificate_bypass(self):
        self.entry.write_bytes((EXAMPLES / "increment.slop").read_bytes())
        env = dict(os.environ, SLOPC=str(self.compiler), PYTHON=sys.executable, SLOP_CACHE_DIR=str(self.directory))

        def run(*args):
            return subprocess.run([ROOT / "slop", *args], env=env, capture_output=True, check=True, timeout=30)

        run("check", self.entry, "--no-z3")
        self.assertFalse(self.directory.exists())
        run("focus", "main", "--file", self.entry, "--prove")
        self.assertEqual(len(self.artifacts()), 2)
        self.entry.write_text("// moved\n\n" + self.entry.read_text())
        for args in (["check"], ["build", "-o", self.root / "out"]):
            result = run(*args, self.entry, "--cache-dir", self.directory, "--cache-stats")
            self.assertEqual(json.loads(result.stderr)["reused"], 2)
        command = verified.command_for(self.compiler, ROOT, self.entry, target="wasm32-wasi")
        with patch.dict(os.environ, env):
            self.assertFalse(verified.build_unit(command, reuse=True)[2].cached)
            self.assertEqual(len(verified.build_unit(command, reuse=True)[2].cached), 2)
            fresh = verified.build_unit(command)[2]
            self.assertFalse(fresh.cached)
            self.assertEqual(set(fresh.bodies), set(fresh.functions))

    def test_edit_sequences_in_parallel_worktrees(self):
        """Compare the real check driver with and without hits after 1,024 edits."""
        left, right = self.root / "left", self.root / "right"

        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, timeout=15)

        git("init", "-q", left)
        git("-C", left, "-c", "user.name=cache test", "-c", "user.email=test@example.org",
            "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "fixture")
        git("-C", left, "worktree", "add", "--detach", right)

        def check(command, cache):
            try:
                # Each CLI process starts with its own default Z3 context. A
                # shared one lets the first run affect the second witness.
                with patch.object(z3.z3, "_main_ctx", None):
                    code, report, _ = verified.prove_unit(command, cache, lazy=cache is not None)
                return 0, report, code
            except verified.Failure as error:
                return error.status, error.fields, b""

        rng = random.Random(90421)
        successes = failures = hits = partial = 0
        name, ty, pre, post, body = "pick", "u8", 10, "==", "x"
        for step in range(1024):
            edit = rng.randrange(9)
            if step < 2 or step % 13 == 0:
                pre, post, body = 10, "==", "x"
            elif edit == 0:
                name = rng.choice(("pick", "copy", "keep", "value"))
            elif edit == 1:
                ty = rng.choice(("u8", "u16", "u32"))
            elif edit == 2:
                pre = rng.randrange(2, 15)
            elif edit == 3:
                post = rng.choice(("==", "<=", ">="))
            elif edit == 4:
                body = rng.choice(("x", "0", "x+1", "x+0", "if x==0 then 0 else x"))
            root = (left, right)[step % 2]
            entry, helper = root / "main.slop", root / "lib.slop"
            prefix = "\n" * rng.randrange(4) + f"// edit {step}\n"
            args = 1 if step < 2 else rng.randrange(1, 10)
            entry.write_text(f"use lib.{{{name}}}\n{prefix}fn relay(x:{ty})->{ty} requires x<6 "
                             f"ensures out==x = {name}(x)\nfn main()->usize ensures out=={args} = usize(relay({args}))\n")
            if edit == 5 and step >= 2 and step % 13:
                helper.unlink(missing_ok=True)
            else:
                helper.write_text(f"{prefix}pub fn {name}(x:{ty})->{ty} requires x<{pre} ensures out{post}x = {body}\n")
            command = verified.command_for(self.compiler, ROOT, entry)
            cold = check(command, None)
            with proof_cache.ProofCache(self.directory, self.compiler) as cache:
                warm = check(command, cache)
                self.assertEqual(warm, cold, (step, name, ty, pre, post, body, args))
                if cold[0]:
                    failures += 1
                else:
                    successes += 1
                    state = cache.stats(warm[1]["functions"])["cache"]
                    if step == 1:
                        self.assertEqual(state, "hit")  # other tree, fresh spans
                    hits += state == "hit"
                    partial += state == "partial"
        self.assertGreater(min(successes, failures, hits, partial), 10, (successes, failures, hits, partial))


if __name__ == "__main__":
    unittest.main()
