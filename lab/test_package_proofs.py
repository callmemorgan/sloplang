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


class ProofTest(unittest.TestCase):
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


class PackageProofs(ProofTest):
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


class TransitiveProofs(ProofTest):
    """The package locks another one, which only it can import."""

    def setUp(self):
        super().setUp()
        for checkout in (self.a, self.b):
            (checkout / "base/deep").mkdir(parents=True)
            (checkout / "base/deep/one.slop").write_text("pub fn one()->u8 !{} ensures out==1 = 1\n")
            (checkout / "base/idle.slop").write_text("// idle\n")
            (checkout / "pkg/calc.slop").write_text("""use base.deep.one.{one}
pub fn add_one(n:u8)->u8 !{}
  requires n < 255
  ensures out == n+1
= n+one()
""")
            self.relock(checkout)
        # The second checkout has the packages inside of the project.
        vendor = self.b / "proj/vendor"
        vendor.mkdir()
        for name in ("pkg", "base"):
            (self.b / name).rename(vendor / name)
        self.vendored = vendor
        (self.b / "proj/slop.packages").write_text(f"math vendor/pkg {self.digest}\n")
        self.packages = {"math": self.digest, "base": self.base}

    def relock(self, checkout):
        self.base = digest(checkout / "base")
        # Neither the comment nor the spaces are part of a lock.
        (checkout / "pkg/slop.packages").write_text(f"# The number one.\n\nbase  ../base {self.base}\n")
        self.digest = digest(checkout / "pkg")
        (checkout / "proj/slop.packages").write_text(f"math ../pkg {self.digest}\n")

    def test_replay_in_another_checkout(self):
        report = self.check(self.a, output=self.proof)
        unit = json.loads(self.proof.read_bytes())["unit"]
        self.assertEqual(unit["packages"], self.packages)
        self.assertEqual(unit["module_ids"], ["main.slop", "math/calc.slop", "base/deep/one.slop"])
        replayed = self.check(self.b, recheck=self.proof)
        for key in ("revision", "c_sha256", "packages"):
            self.assertEqual(replayed[key], report[key])
        self.assertEqual(replayed["certificate"]["solver_queries"], 0)

    def test_a_change_far_below_blocks_the_replay(self):
        self.check(self.a, output=self.proof)
        for name in ("deep/one.slop", "idle.slop"):
            with self.subTest(name=name):
                source = self.a / "base" / name
                original = source.read_bytes()
                source.write_bytes(original + b" ")
                self.denied("package_digest", self.a, recheck=self.proof)
                self.relock(self.a)
                self.denied("certificate_context", self.a, recheck=self.proof)
                source.write_bytes(original)
                self.relock(self.a)
        self.check(self.a, recheck=self.proof)

    def test_certified_wasm_carries_every_package(self):
        from lab import bundle
        libraries = []
        for index, checkout in enumerate((self.a, self.b)):
            output = self.work / f"answer{index}.wasm"
            self.build_wasm(checkout, output)
            libraries.append(output.read_bytes())
        # Where the packages are doesn't matter.
        self.assertEqual(libraries[0], libraries[1])
        _code, carried = bundle.library(libraries[0])
        self.assertEqual(carried.packages, self.packages)
        self.assertEqual({(row.package, row.path): row.source for row in carried.package_files if row.path == "slop.packages"},
                         {("math", "slop.packages"): f"base ../base {self.base}\n".encode()})
        self.assertEqual({(row.package, row.path) for row in carried.package_files},
                         {("math", "calc.slop"), ("math", "spare.slop"), ("math", "slop.packages"), ("base", "deep/one.slop"), ("base", "idle.slop")})
        for checkout in (self.a, self.b):
            shutil.rmtree(checkout)
        isolated = self.work / "isolated"
        isolated.mkdir()
        (isolated / "answer.wasm").write_bytes(libraries[0])
        report = self.verify_wasm(isolated / "answer.wasm")
        self.assertEqual(report["packages"], self.packages)
        self.assertEqual(sorted(m["path"] for m in report["modules"] if m["role"] == "package"), ["base.deep.one", "math.calc"])

    def test_tampering_with_a_carried_manifest_is_refused(self):
        from lab import bundle
        output = self.work / "answer.wasm"
        self.build_wasm(self.a, output)
        code, document = bundle.split(output.read_bytes())

        def row(doc, package, path):
            return next(one for one in doc["package_files"] if (one["package"], one["path"]) == (package, path))

        def locks(source):
            return lambda doc: row(doc, "math", "slop.packages").update(source=source)
        zeros = "0" * 64
        extra = {"package": "base", "path": "slop.packages", "source": f"math ../math {self.digest}\n"}
        for name, change, expected in (
                ("another package", lambda doc: row(doc, "base", "idle.slop").update(source="// busy\n"), "package_digest"),
                ("its lock", lambda doc: doc["packages"].update(base=zeros), "package_digest"),
                ("no manifest", lambda doc: doc["package_files"].remove(row(doc, "math", "slop.packages")), "package_digest"),
                ("no package", lambda doc: (doc["packages"].pop("base"), doc.update(package_files=[one for one in doc["package_files"] if one["package"] != "base"])), "bundle_packages"),
                ("a cycle", lambda doc: doc["package_files"].append(extra), "package_digest"),
                ("a manifest further down", lambda doc: row(doc, "math", "slop.packages").update(path="deep/slop.packages"), "bundle_packages"),
                ("an empty manifest", locks(""), "bundle_packages"),
                ("a comment", locks(f"# hi\nbase ../base {self.base}\n"), "bundle_packages"),
                ("another folder", locks(f"base ../../base {self.base}\n"), "bundle_packages"),
                ("another lock", locks(f"base ../base {zeros}\n"), "bundle_packages"),
                ("the same row twice", locks(f"base ../base {self.base}\n" * 2), "bundle_packages"),
                ("not text", locks("\u00e9"), "bundle_packages")):
            with self.subTest(name):
                doc = json.loads(document)
                change(doc)
                path = self.work / "forged.wasm"
                path.write_bytes(bundle.attach(code, certificates.packed(doc)))
                self.verify_wasm(path, expected)

    def compose(self, folder, source, dep):
        """Build a library that uses another one, and check it on its own."""
        (folder / "caller.slop").write_text(source)
        output = self.work / "caller.wasm"
        env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable)
        result = subprocess.run([ROOT / "slop", "wasm", folder / "caller.slop", "--library", "caller", "--certified", "--no-z3", "--component", dep, "--json", "-o", output],
                                env=env, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        isolated = self.work / "caller-isolated"
        isolated.mkdir()
        (isolated / "caller.wasm").write_bytes(output.read_bytes())
        return self.verify_wasm(isolated / "caller.wasm")

    def test_a_component_brings_its_packages(self):
        dep, folder = self.work / "dep.wasm", self.work / "caller"
        self.build_wasm(self.a, dep)
        folder.mkdir()
        report = self.compose(folder, "use answer.{answer}\npub fn caller()->u8 !{} ensures out==42 = answer()\n", dep)
        self.assertEqual(report["dependency"]["packages"], self.packages)
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["caller.slop"])

    def test_a_caller_and_its_component_have_different_packages(self):
        dep, caller = self.work / "dep.wasm", self.work / "other/caller"
        self.build_wasm(self.a, dep)
        caller.mkdir(parents=True)
        for name, source in (("low/two.slop", "pub fn two()->u8 !{} ensures out==2 = 2\n"),
                             ("mid/two.slop", "use low.two.{two}\npub fn twice()->u8 !{} ensures out==4 = two()*2\n")):
            path = self.work / "other" / name
            path.parent.mkdir()
            path.write_text(source)
        (self.work / "other/mid/slop.packages").write_text(f"low ../low {digest(self.work / 'other/low')}\n")
        (caller / "slop.packages").write_text(f"mid ../mid {digest(self.work / 'other/mid')}\n")
        report = self.compose(caller, "use answer.{answer}\nuse mid.two.{twice}\npub fn caller()->u8 !{} ensures out==46 = answer()+twice()\n", dep)
        self.assertEqual(set(report["packages"]), {"math", "base", "mid", "low"})

    def test_a_build_refuses_a_nested_lock_that_does_not_hold(self):
        source, output = self.b / "proj/answer.slop", self.work / "answer.wasm"
        source.write_text("use math.calc.{add_one}\npub fn answer()->u8 !{} ensures out==42 = add_one(41)\n")
        (self.vendored / "base/idle.slop").write_text("// busy\n")
        result = subprocess.run([ROOT / "slop", "wasm", source, "--library", "answer", "--certified", "--no-z3", "--json", "-o", output],
                                env=dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable), capture_output=True, timeout=120)
        self.assertEqual((result.returncode, json.loads(result.stderr)["code"]), (1, "package_digest"))
        self.assertFalse(output.exists())
