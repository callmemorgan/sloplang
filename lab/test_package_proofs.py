"""A saved proof follows its package identities, including unimported sources."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.program_test import ROOT
from bootstrap.test_packages import COMPILER, digest
from lab import certificates, verified
from tools import certify


class PackageProofs(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop proof "))).resolve()
        self.a = self.work / "a"
        self.b = self.work / "b/deep"
        (self.a / "proj").mkdir(parents=True)
        (self.a / "pkg").mkdir()
        (self.a / "proj/main.slop").write_text("""use math.calc.{add_one}
fn main()->usize !{}
  ensures out == 0
= if add_one(41)==42 then 0 else 1
""")
        (self.a / "pkg/calc.slop").write_text("""pub fn add_one(n:u8)->u8 !{}
  requires n < 255
  ensures out == n+1
= n+1
""")
        (self.a / "pkg/spare.slop").write_text("// spare\n")
        self.lock = self.a / "proj/slop.packages"
        self.digest = digest(self.a / "pkg")
        self.lock.write_text(f"math ../pkg {self.digest}\n")
        shutil.copytree(self.a, self.b)
        self.proof = self.work / "saved.json"

    def check(self, checkout, **options):
        return certify.certify(checkout / "proj/main.slop", compiler=COMPILER, **options)

    def denied(self, code, checkout, **options):
        with self.assertRaises(verified.Failure) as rejected:
            self.check(checkout, **options)
        self.assertEqual(rejected.exception.fields["code"], code)

    def test_cross_checkout_replay_and_build_without_solver(self):
        report = self.check(self.a, output=self.proof)
        data = self.proof.read_bytes()
        self.assertNotIn(str(self.work).encode(), data)
        unit = json.loads(data)["unit"]
        self.assertEqual(unit["packages"], {"math": self.digest})
        self.assertEqual(unit["module_ids"], ["main.slop", "math/calc.slop"])
        replayed = self.check(self.b, recheck=self.proof)
        for key in ("revision", "c_sha256", "packages"):
            self.assertEqual(replayed[key], report[key])
        self.assertTrue(replayed["certificate"]["replayed"])
        self.assertEqual(replayed["certificate"]["solver_queries"], 0)
        second = self.work / "other.json"
        self.check(self.b, output=second, no_z3=True)
        self.check(self.a, recheck=second)
        (self.b / "pkg").rename(self.b / "proj/vendor")
        (self.b / "proj/slop.packages").write_text(f"math vendor {self.digest}\n")
        relocated = self.check(self.b, recheck=self.proof)
        self.assertEqual(relocated["revision"], report["revision"])

    def test_cli_build_confirms_the_lock_before_releasing_code(self):
        self.check(self.a, output=self.proof)
        exe = self.work / "answer"
        cmd = [ROOT / "slop", "build", "--json", self.b / "proj/main.slop", "-o", exe]
        env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable)
        subprocess.run([*cmd, "--proof", self.proof], check=True, env=env, capture_output=True, timeout=30)
        subprocess.run([exe], check=True, timeout=5)
        previous = exe.read_bytes()
        source = self.b / "pkg/calc.slop"
        source.write_bytes(source.read_bytes().replace(b"n < 255", b"n < 254"))
        for flags in (["--proof", self.proof], ["--no-verify"]):
            result = subprocess.run([*cmd, *flags], env=env, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(json.loads(result.stderr)["code"], "package_digest")
            self.assertEqual(exe.read_bytes(), previous)

    def test_certified_wasm_rejects_sibling_and_vendored_packages(self):
        (self.b / "pkg").rename(self.b / "proj/vendor")
        (self.b / "proj/slop.packages").write_text(f"math vendor {self.digest}\n")
        output = self.work / "answer.wasm"
        env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable)
        for checkout in (self.a, self.b):
            with self.subTest(checkout=checkout):
                source = checkout / "proj/answer.slop"
                source.write_text("""use math.calc.{add_one}
pub fn answer()->u8 !{} ensures out==42 = add_one(41)
""")
                cmd = [ROOT / "slop", "wasm", source, "--library", "answer", "--certified", "--no-z3",
                       "--json", "-o", output]
                result = subprocess.run(cmd, env=env, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 1, result.stderr)
                issue = json.loads(result.stderr)
                self.assertEqual(issue["code"], "bundle_packages", issue)
                self.assertIn("slop.packages", issue["message"])
                self.assertFalse(output.exists())

    def test_one_byte_change_blocks_build_and_replay_even_after_relocking(self):
        self.check(self.a, output=self.proof)
        for name in ("calc.slop", "spare.slop"):
            with self.subTest(name=name):
                package = self.b / "pkg"
                source = package / name
                original = source.read_bytes()
                source.write_bytes(original + b" ")
                self.denied("package_digest", self.b, recheck=self.proof)
                self.denied("package_digest", self.b, output=self.work / "new")
                lock = self.b / "proj/slop.packages"
                lock.write_text(f"math ../pkg {digest(package)}\n")
                self.denied("certificate_context", self.b, recheck=self.proof)
                source.write_bytes(original)
                shutil.copyfile(self.lock, lock)

    def test_edited_package_identity_and_manifest_destination_are_rejected(self):
        self.check(self.a, output=self.proof)
        document = json.loads(self.proof.read_bytes())
        for key, value in (("packages", {"alias": self.digest}), ("module_ids", ["main.slop", "calc.slop"])):
            with self.subTest(key=key):
                changed = dict(document, unit={**document["unit"], key: value})
                self.proof.write_bytes(certificates.packed(changed))
                self.denied("certificate_context", self.a, recheck=self.proof)
        self.denied("source_output", self.a, output=self.lock)
        self.assertEqual(self.lock.read_text(), f"math ../pkg {self.digest}\n")
