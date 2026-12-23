"""Check the actual offset proofs, the translated slice calls and their failure paths."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import build_c
from lab import module_proofs, verified
from tools import certify
from tools.ts import capacity


ROOT = capacity.ROOT
FOLDER = Path("tools/ts/translate")
MODULE = ROOT/"std/offsets.slop"
RUNTIME = ROOT/FOLDER/"runtime.slop"
PROOF = ROOT/FOLDER/"offsets-64.proof"
PROBE = b"""
// Translated programs provide this dispatcher. The probes use no callbacks.
fn call(self:G,f:usize)->Unit = ()

fn packed(self:G)->Unit = {
  for i in 0..16 { put_byte(i,u8(i+1)) }
  for i in 0..13 { print_num(four_at(i)) }
}

fn main()->usize = {
  let s=Slice(7,2,5)
  let k=arg(0)
  if k=="packed" {
    packed(G(word_heap(2),word_map()))
    return 0
  }
  if k=="negative" { return item(s,-1,3) }
  if k=="end" { return item(s,2,3) }
  if k=="empty" { return cell(7,0,0,1) }
  if k=="zero_after_end" { return cell(7,2,2,0) }
  if k=="base" { return cell(usize_max(),0,1,1) }
  if k=="extent" { return cell(0,0,9223372036854775807,3) }
  if k=="from" { return part_from(s,3,3).at }
  if k=="reversed" { return part(s,2,1,3).at }
  if k=="limit" { return part(s,2,6,3).at }
  if k=="max" { return part_max(s,0,1,6,3).at }
  if k=="cap" { return part_max(s,0,3,2,3).at }
  if k=="array" { return array_in(s,3) }
  if k=="array_negative" { return array_in(s,-1) }
  let wide=part(s,1,5,3)
  let small=part_max(s,1,2,3,3)
  let empty=part_from(s,2,3)
  print_num(item(s,1,3))
  print_num(array_in(s,2))
  print_num(wide.at)
  print_num(usize(wide.len))
  print_num(usize(wide.cap))
  print_num(small.at)
  print_num(usize(small.len))
  print_num(usize(small.cap))
  print_num(empty.at)
  print_num(usize(empty.len))
  print_num(usize(empty.cap))
  print_num(cell(usize_max(),9223372036854775806,9223372036854775807,0))
  print_num(cell(usize_max()-3,0,1,3))
  0
}
"""


class OffsetProofs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiler = compiler_path()

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop offsets "))).resolve()

    def test_total_contracts_replay_on_both_targets(self):
        for target in ("native", "wasm32-wasi"):
            for local in (True, False):
                with self.subTest(target=target, local=local):
                    args = dict(compiler=self.compiler, library="element_at", target=target)
                    proof = self.work/"fresh.proof"
                    built = certify.certify(MODULE, **args, no_z3=local, output=proof)
                    result = certify.certify(MODULE, **args, recheck=proof)
                    self.assertEqual(built["certificate"]["questions"], result["certificate"]["questions"])
                    self.assertEqual(result["certificate"]["solver_queries"], 0)
                    self.assertEqual({f["name"] for f in result["functions"]},
                                     {"element_at", "end_at", "subspan", "has_prefix"})
                    if target == "native" and built["usize_bits"] == 64 and local:
                        self.assertEqual(PROOF.read_bytes(), proof.read_bytes())

    def test_read_through_a_checked_offset(self):
        source = ROOT/"examples/contracts/row_byte.slop"
        proof = self.work/"read.proof"
        for local in (True, False):
            info = certify.certify(source, compiler=self.compiler, no_z3=local, output=proof)
            replay = certify.certify(source, compiler=self.compiler, recheck=proof)
            self.assertEqual(info["certificate"]["questions"], replay["certificate"]["questions"])
            self.assertEqual(replay["certificate"]["solver_queries"], 0)
        bad = self.work/"bad.slop"
        original = source.read_text()
        bad.write_text(original.replace(",3,2,2,1)", ",3,2,2,2)"))
        with self.assertRaises(verified.Failure) as failed:
            certify.certify(bad, compiler=self.compiler, no_z3=True, output=proof)
        self.assertEqual(failed.exception.fields["code"], "precondition")
        self.assertEqual(failed.exception.fields["arguments"]["index"], 2)
        bad.write_text(original.replace("data[at]", "data[at+width]"))
        with self.assertRaises(verified.Failure) as failed:
            certify.certify(bad, compiler=self.compiler, no_z3=True, output=proof)
        issue = failed.exception.fields
        self.assertEqual(issue["code"], "out_of_bounds")
        self.assertEqual(issue["replay"]["status"], "reproduced")
        self.assertGreaterEqual(issue["outcome"]["index"], issue["outcome"]["length"])

    def test_wrong_offsets_and_weaker_guards_have_counterexamples(self):
        original = MODULE.read_text()
        source = self.work/"bad.slop"
        for old, new, reason in (
                ("i>=n", "i>n", "postcondition"),
                ("i<0", "i< -1", "out_of_range"),
                ("end_at(p,n,w) {", "end_at(p,i,w) {", "postcondition"),
                ("p+usize(i)*w", "p+usize(n)*w", "postcondition"),
                ("a>=0 && a<=b", "a>=0 && a<b", "postcondition"),
                ("b<=c && c<=limit", "b<=limit && c<=limit", "out_of_range"),
                ("c<=limit) { return", "b<=limit) { return", "postcondition"),
                ("w,b-a,c-a", "w,c-a,c-a", "postcondition"),
                ("w,b-a,c-a", "w,b-a,b-a", "postcondition"),
                ("match end_at(p,limit,w)", "match end_at(p,c,w)", "postcondition"),
                ("n>=0 && n<=length", "n>=0 && n<length", "postcondition")):
            with self.subTest(new=new):
                self.assertEqual(original.count(old), 1)
                source.write_text(original.replace(old, new))
                with self.assertRaises(verified.Failure) as failed:
                    certify.certify(source, compiler=self.compiler, library="element_at", no_z3=True,
                                    output=self.work/"invalid.proof")
                issue = failed.exception.fields
                self.assertEqual(issue["code"], reason)
                if issue["witness"] == "contract":
                    self.assertEqual(issue["replay"]["status"], "reproduced")
                else:
                    self.assertEqual(issue["witness"], "input")
                self.assertTrue(issue["inputs"])
                self.assertFalse((self.work/"invalid.proof").exists())

    def test_adapters_use_length_for_access_and_capacity_for_reslicing(self):
        original = RUNTIME.read_bytes()
        capacity.check_slice_calls(self.compiler, original)
        for old, new, name in (
                (b"cell(s.at,i,s.len,w)", b"cell(s.at,i,s.cap,w)", "item"),
                (b"element_at(p,i,n,w)", b"element_at(p,i,n,1)", "cell"),
                (b"part_max(s,a,b,s.cap,w)", b"part_max(s,a,b,s.len,w)", "part"),
                (b"part_max(s,a,s.len,s.cap,w)", b"part_max(s,a,s.cap,s.cap,w)", "part_from"),
                (b"subspan(s.at,a,b,c,s.cap,w)", b"subspan(s.at,a,b,c,s.len,w)", "part_max"),
                (b"Slice(t.at,t.len,t.cap)", b"Slice(t.at,t.cap,t.len)", "part_max"),
                (b"has_prefix(n,s.len)", b"has_prefix(n,s.cap)", "array_in"),
                (b'assert(false,"index out of range")', b'assert(true,"index out of range")', "outside")):
            with self.subTest(name=name):
                self.assertEqual(original.count(old), 1)
                with self.assertRaisesRegex(verified.Failure, "slice adapter "+name):
                    capacity.check_slice_calls(self.compiler, original.replace(old, new))

    def project(self):
        # The real translator needs a 64-bit target. The source-only tests
        # above also run with a 32-bit Slop compiler.
        command = verified.command_for(self.compiler, ROOT, MODULE, subject="element_at")
        if verified.native([*command, "--proof-library"])["usize_bits"] != 64:
            self.skipTest("translated Go programs use 64-bit words")
        folder = self.work/FOLDER
        folder.mkdir(parents=True)
        shutil.copytree(ROOT/"std", self.work/"std")
        for name in ("runtime.slop", "modules.json", "bounds-64.proof", PROOF.name):
            shutil.copyfile(ROOT/FOLDER/name, folder/name)
        self.source = self.work/"program.slop"
        self.source.write_bytes(RUNTIME.read_bytes()+PROBE)
        self.args = self.compiler, self.source, self.work
        return folder

    def test_real_runtime_accepts_endpoints_and_stops_on_invalid_ranges(self):
        self.project()
        code, report = capacity.prepare(*self.args)
        self.assertEqual(report["verification"], "partial")
        self.assertEqual(report["modules"][0]["verification"], "disabled")
        self.assertEqual(report["offsets_module_sha256"], sha256(MODULE.read_bytes()).hexdigest())
        self.assertEqual([p["proved"] for p in report["libraries"]], ["fits_range", "element_at"])
        self.assertTrue(all(p["certificate"]["solver_queries"] == 0 for p in report["libraries"]))
        exe = self.work/"run"
        build_c(exe, code)
        capacity.confirm(self.compiler, self.source, report, self.work)
        packed = subprocess.check_output([exe, "packed"], timeout=10)
        data = bytes(range(1, 17))
        self.assertEqual(list(map(int, packed.split())), [int.from_bytes(data[i:i+4], "little") for i in range(13)])
        numbers = subprocess.check_output([exe, "ok"], timeout=10)
        self.assertEqual(list(map(int, numbers.split())), [10, 7, 10, 4, 4, 10, 1, 2, 13, 0, 3, 2**64-1, 2**64-4])
        cases = "negative end empty zero_after_end base extent from reversed limit max cap array array_negative"
        for case in cases.split():
            with self.subTest(case=case):
                result = subprocess.run([exe, case], capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                why = b"a slice is too short for an array" if case.startswith("array") else b"index out of range"
                self.assertIn(why, result.stderr)

    def test_a_new_proof_cannot_weaken_the_imported_contract(self):
        folder = self.project()
        source = self.work/"std/offsets.slop"
        proof = folder/PROOF.name
        # Reversing the product changes the code without changing the contract.
        source.write_text(MODULE.read_text().replace("p+usize(i)*w", "p+w*usize(i)"))
        with self.assertRaises(verified.Failure) as failed:
            capacity.prepare(*self.args)
        self.assertEqual(failed.exception.fields["code"], "certificate_context")
        certify.certify(source, compiler=self.compiler, library="element_at", no_z3=True, output=proof)
        capacity.prepare(*self.args)
        # Both the body and the specification allow an oversized array.
        text = MODULE.read_text().replace("0<=n<=length", "0<=n").replace(" && n<=length", "")
        source.write_text(text)
        certify.certify(source, compiler=self.compiler, library="element_at", no_z3=True, output=proof)
        with self.assertRaisesRegex(verified.Failure, "review the public contracts"):
            capacity.prepare(*self.args)

    def test_missing_proof_and_an_altered_translation_are_refused(self):
        folder = self.project()
        manifest = folder/"modules.json"
        old = manifest.read_bytes()
        manifest.write_text(json.dumps(json.loads(old)[:1]))
        with self.assertRaisesRegex(verified.Failure, "std.offsets.element_at"):
            capacity.prepare(*self.args)
        manifest.write_bytes(old)
        app = module_proofs.application(self.compiler, self.source, self.work, self.work/"std")
        code = app["candidate_c"]
        i = code.index("v_n", code.index("{", code.index("slop_body_1_element_at(")))
        app["candidate_c"] = code[:i]+"v_i"+code[i+3:]
        with patch.object(module_proofs, "application", return_value=app), self.assertRaises(verified.Failure) as fail:
            capacity.prepare(*self.args)
        self.assertEqual(fail.exception.fields["code"], "module_translation")

    def test_protect_the_inputs_and_recheck_the_runtime_before_publication(self):
        folder = self.project()
        _, report = capacity.prepare(*self.args)
        for path in (folder/"runtime.slop", self.work/"std/offsets.slop", folder/PROOF.name, folder/"modules.json"):
            with self.subTest(path=path), self.assertRaises(verified.Failure):
                capacity.check_destination(report, path)
        runtime = folder/"runtime.slop"
        proof = folder/PROOF.name
        for path in (runtime, proof):
            original = path.read_bytes()
            path.write_bytes(original+b"\n")
            with self.assertRaises(verified.Failure) as failed:
                capacity.confirm(self.compiler, self.source, report, self.work)
            self.assertEqual(failed.exception.fields["code"], "stale_context")
            path.write_bytes(original)
        self.source.write_bytes(self.source.read_bytes().replace(b"cell(s.at,i,s.len,w)", b"cell(s.at,i,s.cap,w)"))
        with self.assertRaisesRegex(verified.Failure, "current runtime"):
            capacity.prepare(*self.args)
