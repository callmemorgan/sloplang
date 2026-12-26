"""Exercise the actual compiler loop, including checked source mutations."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from lab import prove_scan as scan


@unittest.skipUnless(scan.DEFAULT_COMPILER.is_file(), "run make check to build slopc")
class ScanProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = scan.compiler_source().encode()
        cls.fn, = (node for node in scan.declarations(scan.DEFAULT_COMPILER, cls.source)
                   if node.kind == "function" and node.children[0].text(cls.source) == "end_of")
        cls.body = cls.fn.children[3].text(cls.source).replace("\r\n", "\n")

    def replace_body(self, text):
        node = self.fn.children[3]
        return self.source[:node.start] + text.encode() + self.source[node.end:]

    def mutate(self, old, new):
        self.assertEqual(self.body.count(old), 1)
        return self.replace_body(self.body.replace(old, new))

    def test_compiler_proof(self):
        proc = subprocess.run([sys.executable, "-m", "lab.prove_scan"], cwd=scan.ROOT,
                              capture_output=True, check=True)
        report = json.loads(proc.stdout)
        self.assertEqual(report["compiler_source_sha256"], sha256(self.source).hexdigest())
        self.assertEqual(report["runtime_helpers_sha256"], scan.HELPERS)
        self.assertEqual(report["proved"], "end_of")
        self.assertTrue(report["assumes"] and report["unproved"])
        self.assertEqual(set(report["checks"]), {"32", "64"})
        for bits, check in report["checks"].items():
            maximum = 2**int(bits) - 1
            self.assertEqual(check["usize_max"], maximum)
            self.assertEqual(check["provide_max_length"], maximum - 1)
            self.assertLess(report["longest_provide_input"], maximum)
            for goal in ("s index in bounds", "measure decreases", "first delimiter",
                         "provide additions fit", "overflow at maximum length"):
                self.assertIn(goal, check["goals"])

    def test_equivalent_operations(self):
        scan.verify(self.mutate("i+1", "1+i"))
        scan.verify(self.mutate("i<s.len && !contains(stop,s[i])",
                                "!(i>=s.len || contains(stop,s[i]))"))

    def test_target_width_is_independent_of_host(self):
        # Compiler mode caps usize literals at u32.max. Exercise the translation
        # directly so a more permissive host cannot hide drift.
        limit = ("number", "0004294967296")
        with self.assertRaisesRegex(ValueError, "32-bit usize literal out of range"):
            scan.Proof(32).usize(limit, True, None)
        self.assertEqual(scan.Proof(64).usize(limit, True, None).as_long(), 2**32)
        changed = self.mutate("i<s.len", "i<s.len && i<4294967295")
        body, _ = scan.checked_body(scan.DEFAULT_COMPILER, changed)
        scan.Proof(32).scan(body)
        with self.assertRaisesRegex(ValueError, "64-bit delimiter or end counterexample"):
            scan.Proof(64).scan(body)

    def test_crlf_and_utf8(self):
        data = "// ✓\r\n".encode() + self.source.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.assertEqual(scan.verify(data)["compiler_source_sha256"], sha256(data).hexdigest())
        runtime = (scan.ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
        with patch.object(Path, "read_bytes", return_value=runtime.replace(b"\n", b"\r\n")):
            scan.check_runtime()

    def test_safety_and_meaning_mutations(self):
        for old, new, reason in (
            ("i=start", "i=0", "initial invariant"),
            ("i<s.len", "i<=s.len", "s index in bounds"),
            ("i<s.len && !contains(stop,s[i])", "!contains(stop,s[i]) && i<s.len", "s index in bounds"),
            ("s[i]", "s[i+1]", "s index in bounds"),
            ("i+1", "i+2-1", "add fits usize"),
            ("s.len-i", "s.len+1-i", "add fits usize"),
            ("s.len-i", "s.len-i-1", "sub fits usize"),
            ("i+1", "i", "measure decreases"),
            ("s.len-i", "i", "measure decreases"),
            ("!contains(stop,s[i])", "true", "inductive invariant"),
            ("!contains(stop,s[i])", "false", "delimiter or end"),
            ("\n i\n", "\n s.len\n", "first delimiter"),
        ):
            with self.subTest(old=old, new=new), self.assertRaisesRegex(ValueError, reason + " counterexample"):
                scan.verify(self.mutate(old, new))

    def test_returning_length_meets_only_the_weaker_contract(self):
        body, _ = scan.checked_body(scan.DEFAULT_COMPILER, self.replace_body("s.len"))
        for bits in scan.WIDTHS:
            proof = scan.Proof(bits)
            # Instantiate the symbolic input with end_of("a,b", 0, ",").
            proof.solver.add(proof.start == 0, proof.length == 3, proof.k == 1)
            for index, byte in enumerate(b"a,b"):
                proof.solver.add(proof.hit(index) == (byte in b","))
            with self.assertRaisesRegex(ValueError, "first delimiter counterexample"):
                proof.scan(body)
            self.assertEqual(proof.goals, ["result in range", "delimiter or end"])

    def test_requires_native_checks_for_the_whole_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, "-m", "lab.prove_scan", "--compiler",
                                   Path(tmp) / "missing"], cwd=scan.ROOT, capture_output=True, check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"")
        self.assertIn("missing", json.loads(proc.stderr)["error"])
        with self.assertRaisesRegex(ValueError, "compile "):
            scan.verify(self.mutate("i+1", "true"))
        with self.assertRaisesRegex(ValueError, "compile "):
            scan.verify(self.source + b"\nfn unrelated()->usize = false\n")
        with (
            patch.object(scan, "native", return_value=b""),
            self.assertRaisesRegex(ValueError, "empty compiler output"),
        ):
            scan.verify(self.source)

    def test_rejects_unsupported_nodes_even_on_dead_paths(self):
        for old, new, reason in (
            ("s[i]", "stop[i]", "unsupported Bool"),
            ("!contains(stop,s[i])", "false && letter(s[i])", "unsupported Bool"),
            ("i+1", "mul(i,1)+1", "unsupported usize"),
            ("i=i+1", "i=i+1\n i=i+1", "unsupported end_of block"),
            ("let mut i=start", "let mut i:usize=start", "unsupported end_of block"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                scan.verify(self.mutate(old, new))

    def test_pure_is_the_identity_of_a_service_mask(self):
        for left, right in (("io", "pure"), ("pure", "io"), ("pure", "pure")):
            mask = scan.service_mask(("add", scan.var(left), scan.var(right)), scan.SERVICE_BITS)
            self.assertEqual(mask, scan.SERVICE_BITS[left] | scan.SERVICE_BITS[right])
        source = self.source.replace(b'service(io,"Unit","usize"', b'service(pure+io,"Unit","usize"', 1)
        self.assertNotEqual(source, self.source)
        scan.verify(source)

    def test_reviewed_runtime_requires_unique_anchors(self):
        runtime = (scan.ROOT / "bootstrap/runtime.h").read_bytes()
        declaration, = (line for line in runtime.splitlines() if line.endswith(b"} Bytes;"))
        for extra in (declaration, b"static inline bool sl_starts_with(", b"static inline size_t add("):
            with (self.subTest(extra=extra), patch.object(Path, "read_bytes", return_value=runtime + extra),
                  self.assertRaisesRegex(ValueError, "duplicate")):
                scan.check_runtime()

    def test_dependency_and_caller_drift(self):
        for old, new, reason in (
            (b'"self Bytes,u8","contains"', b'"self Bytes,usize","contains"', "contains declaration"),
            (b"j=next+1", b"j=next+2", "unsupported provide loop"),
            (b"names.len+1-i", b"names.len-i", "unsupported provide loop"),
            (b"method then 5", b"method then 6", "statements in provide"),
            (b'"self Bytes,u8","contains"', b'if true then "self Bytes,u8" else "x","contains"',
             "literal arguments"),
            (b'type_id(TNamed("CompilerState"))!=0 then host_services()',
             b'type_id(TNamed("CompilerState"))==0 then host_services()', "unsupported prelude"),
            (b'type_id(TNamed("CompilerState"))!=0', b'type_id(TNamed("NodeId"))!=0',
             "unsupported prelude"),
            (b'type_id(TNamed("CompilerState"))!=0', b'type_id(TRecordLoan("CompilerState"))!=0',
             "unsupported prelude"),
            (b'compiler_mode() && has_request() &&', b'compiler_mode() &&', "unsupported prelude"),
            (b'if compiler_mode() { provide("Bytes","","compiler_image")',
             b'if true { provide("Bytes","","compiler_image")', "unsupported prelude"),
            (b'"compiler_image"', b'"compiler_image contains"', "contains declaration"),
            (b'provide(result,args,names)', b'provide(result,names,args)', "service registration"),
            (b'service(mask+1024,result,args,names)', b'service(mask+1024,names,args,result)',
             "native registration"),
            (b'service(mask+1024,', b'service(mask+512,', "native registration"),
            (b'let process=256', b'let process=128', "unsupported prelude registration"),
            (b'let serial=512', b'let serial=256', "unsupported prelude registration"),
            (b'process+io+alloc+serial+state', b'process+io+alloc+serial+state+process',
             "overlapping service mask"),
            (b'service(mask,result,args,key)', b'service(mask,result,key,args)', "private registration"),
            (b'library_service(owner,mask+1024', b'library_service(owner,mask+512', "private registration"),
            (b'join_bytes("0N_",name)', b'join_bytes("0X_",name)', "private name construction"),
            (b'!core_mode() { library_services()', b'core_mode() { library_services()', "private registration guard"),
            (b'let io=1', b'let io=2', "unsupported prelude registration"),
            (b'let shared=serial+state', b'let shared=serial+io', "unsupported prelude registration"),
            (b'service(io,"Unit","usize"', b'service(io+io,"Unit","usize"', "overlapping service mask"),
            (b'native(shared,"usize","Input"', b'native(shared+state,"usize","Input"',
             "overlapping service mask"),
            (b'service(pure,"Bool","self Bytes,u8"', b'service(0,"Bool","self Bytes,u8"',
             "unsupported or overlapping service mask"),
            (b'self.signatures[i].mask=mask', b'self.signatures[first].mask=mask', "service registration"),
            (b'match function_id("run_request")', b'match function_id("compile")', "host request guard"),
            (b'"Bool,Bytes","ensure"', b'"Bool,Bytes",if true then "ensure" else "x"', "literal arguments"),
            (b'"Bool,Bytes","ensure"', b'"Bool,Bytes","ensure contains"', "contains declaration"),
            (b'self.config.core', b'!self.config.core', "core mode guard"),
            (b'core_services() else prelude()', b'prelude() else core_services()', "prelude selection"),
            (b'"Bool,Bytes","core_require"', b'"Bool,Bytes",if true then "core_require" else "x"',
             "literal arguments"),
            (b'"Bool,Bytes","core_require"', b'"Bool,Bytes","core_require contains"', "contains declaration"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                self.assertIn(old, self.source)
                scan.verify(self.source.replace(old, new, 1))
        with self.assertRaisesRegex(ValueError, "unexpected end_of callers"):
            scan.verify(self.source + b'\nfn other()->usize = end_of("a",0,",")\n')
        for name in ("host_services", "core_services", "prelude", "library_services"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, f"unexpected {name} callers"):
                scan.verify(self.source + f"\nfn other(mut self:Compiler)->Unit = {name}()\n".encode())
        for fn in ("provide(", "service(0,", "native(0,", 'library_native("fs",0,'):
            with self.subTest(fn=fn), self.assertRaisesRegex(ValueError, "unexpected provide callers"):
                scan.verify(self.source + f'\nfn other(mut self:Compiler)->Unit = {fn}"Unit","","x")\n'.encode())
        runtime = (scan.ROOT / "bootstrap/runtime.h").read_bytes()
        with (
            patch.object(Path, "read_bytes", return_value=runtime.replace(b"!= NULL", b"== NULL")),
            self.assertRaisesRegex(ValueError, "changed runtime helpers"),
        ):
            scan.check_runtime()

    def test_host_and_core_registrations_contribute_to_length_bound(self):
        for name in (b"ensure", b"core_require"):
            names = name + b" " + b"x" * 200
            data = self.source.replace(b'"Bool,Bytes","' + name + b'"', b'"Bool,Bytes","' + names + b'"', 1)
            with self.subTest(name=name):
                self.assertEqual(scan.verify(data)["longest_provide_input"], len(names))
        name = b"x" * 200
        changed = self.source.replace(b'"compiler_image"', b'"' + name + b'"', 1)
        self.assertEqual(scan.verify(changed)["longest_provide_input"], len(name))
        changed = self.source.replace(b'"proc_batch_in"', b'"' + name + b'"', 1)
        self.assertEqual(scan.verify(changed)["longest_provide_input"], len(b"0N_") + len(name))

    def test_inconclusive_is_failure(self):
        with (
            patch.object(scan.z3.Solver, "check", return_value=scan.z3.unsat),
            self.assertRaisesRegex(ValueError, "empty end_of domain"),
        ):
            scan.verify(self.source)
        with (
            patch.object(scan.z3.Solver, "check", return_value=scan.z3.unknown),
            self.assertRaisesRegex(ValueError, "unknown"),
        ):
            scan.verify(self.source)

    @unittest.skipUnless(shutil.which("cc"), "no C11 compiler")
    def test_native_results(self):
        program = self.fn.text(self.source) + """
fn main()->Unit = {
 print_num(end_of("a,b",0,","))
 print_num(end_of("a,,b",1,","))
 print_num(end_of("a,,b",2,","))
 print_num(end_of("a,b",3,","))
 print_num(end_of("abc",0,","))
 print_num(end_of("",0,","))
 print_num(end_of("a,b:c",2,",:"))
 print_num(end_of("abc",0,""))
}
"""
        code = scan.native(scan.DEFAULT_COMPILER, program.encode())
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "scan"
            subprocess.run(["cc", "-std=c11", "-Ibootstrap", "-x", "c", "-", "-o", exe],
                           cwd=scan.ROOT, input=code, check=True, timeout=30)
            output = subprocess.check_output([exe], timeout=5)
            self.assertEqual(output.splitlines(), [b"1", b"1", b"2", b"3", b"3", b"0", b"3", b"3"])


if __name__ == "__main__":
    unittest.main()
