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

    def build_wasm(self, checkout, output):
        source = checkout / "proj/answer.slop"
        source.write_text("""use math.calc.{add_one}
pub fn answer()->u8 !{} ensures out==42 = add_one(41)
""")
        env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable)
        cmd = [ROOT / "slop", "wasm", source, "--library", "answer", "--certified", "--no-z3",
               "--json", "-o", output]
        result = subprocess.run(cmd, env=env, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def verify_wasm(self, path, code=None):
        env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable)
        result = subprocess.run([ROOT / "slop", "verify", "--json", path],
                                env=env, capture_output=True, timeout=120, cwd=path.parent)
        if code is None:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stderr)["code"], code, result.stderr)

    def test_certified_wasm_supports_sibling_and_vendored_packages_offline(self):
        (self.b / "pkg").rename(self.b / "proj/vendor")
        (self.b / "proj/slop.packages").write_text(f"math vendor {self.digest}\n")
        for checkout in (self.a, self.b):
            with self.subTest(checkout=checkout):
                output = self.work / f"answer-{checkout.parent.name}-{checkout.name}.wasm"
                self.build_wasm(checkout, output)
                from lab import bundle as bundle_module
                _code, carried = bundle_module.library(output.read_bytes())
                self.assertEqual(carried.packages, {"math": self.digest})
                self.assertEqual({row.path for row in carried.package_files},
                                 {"calc.slop", "spare.slop"})
                self.assertEqual({m.module_id for m in carried.modules},
                                 {"answer.slop", "math/calc.slop"})
                isolated = self.work / "isolated"
                isolated.mkdir(exist_ok=True)
                moved = isolated / output.name
                moved.write_bytes(output.read_bytes())
                report = self.verify_wasm(moved)
                self.assertEqual(report["packages"], {"math": self.digest})
                self.assertEqual([m["path"] for m in report["modules"] if m["role"] == "package"],
                                 ["math.calc"])

    def test_certified_wasm_package_tampering_is_refused(self):
        from lab import bundle as bundle_module
        from lab import certificates as certificates_module
        output = self.work / "answer.wasm"
        self.build_wasm(self.a, output)
        raw = output.read_bytes()
        code, document = bundle_module.split(raw)

        def edited(change):
            doc = json.loads(document)
            change(doc)
            return bundle_module.attach(code, certificates_module.packed(doc))

        def refuse(data, code_expected):
            path = self.work / "forged.wasm"
            path.write_bytes(data)
            self.verify_wasm(path, code_expected)

        # An unused package file is covered by the lock digest too.
        refuse(edited(lambda d: d["package_files"][1].update(
            source=d["package_files"][1]["source"] + " ")), "package_digest")
        refuse(edited(lambda d: d.update(packages={"math": "0" * 64})), "package_digest")
        refuse(edited(lambda d: d["package_files"][0].update(path="../evil.slop")), "bundle_packages")
        refuse(edited(lambda d: d["modules"][1].update(
            source=d["modules"][1]["source"].replace("n+1", "n+2"))), "bundle_packages")
        refuse(edited(lambda d: d["certificate"]["questions"].pop()), "certificate_invalid")

    def test_binary_only_component_from_a_package_builds_without_sources(self):
        dep = self.work / "dep.wasm"
        self.build_wasm(self.a, dep)
        folder = self.work / "caller"
        folder.mkdir()
        caller = folder / "caller.slop"
        caller.write_text("""use answer.{answer}
pub fn caller()->u8 !{} ensures out==42 = answer()
""")
        output = self.work / "caller.wasm"
        env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable)
        cmd = [ROOT / "slop", "wasm", caller, "--library", "caller", "--certified", "--no-z3",
               "--component", dep, "--json", "-o", output]
        result = subprocess.run(cmd, env=env, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((folder / "answer.slop").exists())
        self.assertFalse((folder / "slop.packages").exists())
        isolated = self.work / "caller-isolated"
        isolated.mkdir()
        moved = isolated / "caller.wasm"
        moved.write_bytes(output.read_bytes())
        report = self.verify_wasm(moved)
        self.assertEqual(report["components"][0]["used"], ["answer"])
        self.assertEqual(report["dependency"]["packages"], {"math": self.digest})

    def test_certified_wasm_build_refuses_symlinked_or_mislocked_packages(self):
        env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable)
        source = self.a / "proj/answer.slop"
        source.write_text("""use math.calc.{add_one}
pub fn answer()->u8 !{} ensures out==42 = add_one(41)
""")
        output = self.work / "answer.wasm"
        cmd = [ROOT / "slop", "wasm", source, "--library", "answer", "--certified", "--no-z3",
               "--json", "-o", output]
        spare = self.a / "pkg/spare.slop"
        saved = spare.rename(self.work / "spare-original")
        spare.symlink_to(saved)
        result = subprocess.run(cmd, env=env, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(output.exists())
        spare.unlink()
        saved.rename(spare)
        self.lock.write_text(f"math ../pkg {'0' * 64}\n")
        result = subprocess.run(cmd, env=env, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stderr)["code"], "package_digest")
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
