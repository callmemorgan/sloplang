import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import cover  # noqa: E402
from names import Problem  # noqa: E402
import receipt  # noqa: E402

COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()


class ReceiptTests(unittest.TestCase):
    """The proofs work with Z3 and without it, so these tests don't need it."""

    maxDiff = None
    NEXT = "pub fn next(n:usize)->usize !{}\n  requires n<100\n  ensures out==n+1\n= n+1\n"

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop receipt "))).resolve()
        # The first receipt should run the suite even if another checkout has already passed it.
        self.enterContext(mock.patch.dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable,
                                          SLOP_CACHE_DIR=str(self.work / "cache")))

    def receipt(self, source, tests=(), **options):
        (self.work / "main.slop").write_text(source)
        rows = ["\t".join([name, str(self.work / program), "", output, "", str(code), *arguments]) for name, program, output, code, *arguments in tests]
        (self.work / "tests.tsv").write_text("\n".join(rows) + "\n")
        args = SimpleNamespace(**{"file": str(self.work / "main.slop"), "suite": str(self.work / "tests.tsv") if tests else None, "json": False,
                                  "root": str(self.work), "std_root": None, "jobs": 2, "timeout": None, "skip": [], **options})
        return receipt.Receipt(args).result()

    def checks(self, result):
        return {row["check"]: (row["status"], row["message"]) for row in result["checks"]}

    def test_a_program_that_is_proved(self):
        source = self.NEXT + "pub fn main()->usize !{}\n  ensures out==0\n= if next(2)==3 then 0 else 1\n"
        result = self.receipt(source, [("t", "main.slop", "", 0)])
        self.assertEqual(self.checks(result), {
            "types": ("passed", "Types, ownership and effects are valid."),
            "proof": ("passed", "The whole program is proved: 2 contracts for every input."),
            "tests": ("passed", "1 of 1 test passed. They ran 1 of 2 branches."),
            "inputs": self.checks(result)["inputs"]})
        self.assertEqual(self.checks(result)["inputs"][0], "passed")
        self.assertEqual((result["failed"], result["effects"], result["usize_bits"]), (False, [], 64))
        self.assertEqual(result["modules"], [{"path": str(self.work / "main.slop"), "sha256": hashlib.sha256(source.encode()).hexdigest()}])
        self.assertEqual([(row["function"], row["line"], row["proof"]["status"], row["tests"]["ran"], row["tests"]["branches"]) for row in result["functions"]],
                         [("next", 1, "proved", 0, 0), ("main", 5, "proved", 1, 2)])
        self.assertEqual([row["code"] for row in result["assumed"]], ["trusted"])

    def test_choices_in_imported_and_private_functions(self):
        (self.work / "lib.slop").write_text("""// slop allow-choice
pub fn sort(mut xs:Vec[u32])->Unit !{state} ensures xs.len==old(xs.len) = ()
fn pick(n:u8)->u8 ensures out<=n = n
""")
        for body in ("()", 'print_line("no proof of this output")'):
            source = "use lib.{sort}\nfn main()->Unit = "+body+"\n"
            result = self.receipt(source, skip=["inputs"])
            reports = {row["function"]: row["outcomes"][0] for row in result["functions"] if "outcomes" in row}
            for name in ("pick", "sort"):
                report = reports[name]
                self.assertEqual((report["status"], report["confirmed"]), ("open", True))
                self.assertNotEqual(*report["allowed"])
                self.assertEqual(report.get("intended", False), name == "sort")
            self.assertIn("sort allows more than one result for the same input (intentional)",
                          receipt.outcome_lines(reports["sort"])[0])
        self.assertTrue(all("outcomes" not in row for row in self.receipt(source, skip=["inputs", "proof"])["functions"]))

    def test_a_contract_that_fails(self):
        source = self.NEXT.replace("= n+1", "= n+2") + "fn main()->Unit = print_num(next(3))\n"
        result = self.receipt(source, [("t", "main.slop", "5\\n", 0)])
        self.assertTrue(result["failed"])
        checks = self.checks(result)
        self.assertEqual(checks["proof"], ("failed", "0 of 1 contract proved. 1 function can fail."))
        self.assertEqual(checks["tests"], ("passed", "1 of 1 test passed. They ran 0 of 0 branches."))
        self.assertEqual(checks["inputs"], ("failed", "1 function failed."))
        row = result["functions"][0]
        self.assertEqual((row["proof"]["status"], row["proof"]["goal"]), ("refuted", "ensures out==n+1"))
        self.assertLess(row["proof"]["inputs"]["n"], 100)
        self.assertEqual(row["inputs"]["status"], "failed")
        failures = [*receipt.failures(result)]
        self.assertEqual(len(failures), 2)
        self.assertRegex(failures[0], r"main\.slop:1 next: the result can violate the postcondition for n=\d+$")
        self.assertRegex(failures[1], r"main\.slop:1 next: this ensures clause is false for n=\d+$")

    def test_a_generated_counterexample_overrides_a_false_proof(self):
        # Simulate a verifier fault. Let the real input search find and
        # shrink a counterexample for the actual program.
        source = self.NEXT.replace("= n+1", "= n+2") + "fn main()->usize !{} ensures out==0 = 0\n"
        path = str(self.work / "main.slop")
        proof = {"revision": "fault", "target": "native", "usize_bits": 64, "functions": [
            {"file": path, "name": name, "effects": [], "guarantee": "contract"} for name in ("next", "main")],
            "outcomes": [{"file": path, "name": "next", "status": "unique"}]}
        with mock.patch.object(receipt.Receipt, "run_proof", return_value=(proof, None)):
            result = self.receipt(source)
        self.assertTrue(result["failed"])
        check = next(row for row in result["checks"] if row["check"] == "proof")
        self.assertEqual((check["status"], check["whole_program"], check["contradictions"]), ("failed", False, ["next"]))
        self.assertNotIn("The whole program is proved", json.dumps(result))
        row, main = result["functions"]
        self.assertEqual((row["proof"]["status"], main["proof"]["status"]), ("contradiction", "proved"))
        self.assertLess(row["inputs"]["input"]["n"], 100)
        self.assertIn("--input", row["inputs"]["replay"])
        with mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            receipt.report(result)
        text = output.getvalue()
        self.assertNotIn("The whole program is proved", text)
        self.assertIn("A generated input contradicts the proof of next.", text)
        self.assertIn("The verifier or one of its assumptions may be wrong. Do not rely on this proof.", text)
        self.assertRegex(text, r"next\s+contradiction\s+failed")
        self.assertRegex(text, r"next: this ensures clause is false for n=\d+")
        self.assertIn("next allows at most one result", text)

    def test_an_instance_outside_the_program_does_not_contradict_its_proof(self):
        source = """fn narrow[T:Copy](x:T)->T !{}
  ensures out==x
= if x>255 then 0 else x
fn main()->usize !{} ensures out==0 = usize(narrow(u8(0)))
"""
        result = self.receipt(source)
        self.assertTrue(result["failed"])
        self.assertEqual(result["functions"][0]["inputs"]["function"], "narrow[usize]")
        self.assertEqual(self.checks(result)["proof"], ("passed", "The proof only covers the types used in this program. "
                                                        "It does not cover narrow[usize], where a generated input failed."))
        self.assertNotIn("The whole program is proved", json.dumps(result))

    def test_a_partial_proof_can_also_be_contradicted(self):
        source = ("fn same[T:Copy](x:T)->T !{} ensures out==x = x\n"
                  "fn main()->Unit = print_num(same(3))\n")
        for name, status in (("same[usize]", "failed"), ("same[Bool]", "passed")):
            failure = {"function": name, "status": "failed", "message": "this ensures clause is false",
                       "input": {"x": 1 if name == "same[usize]" else True}}
            with self.subTest(name=name), mock.patch.object(receipt.Receipt, "run_inputs", return_value=[failure]):
                result = self.receipt(source)
                self.assertTrue(result["failed"])
                self.assertEqual(self.checks(result)["proof"][0], status)
                self.assertEqual("contradicts" in self.checks(result)["proof"][1], status == "failed")

    def test_what_a_proof_leaves_out(self):
        source = self.NEXT + "fn twice(n:usize)->usize = n*2\nfn main()->Unit = {\n  for i in 0..argc() { print_num(next(i)) }\n  print_num(twice(4))\n}\n"
        result = self.receipt(source)
        self.assertFalse(result["failed"])
        checks = self.checks(result)
        self.assertEqual(checks["proof"], ("passed", "1 of 1 contract proved."))
        self.assertEqual(checks["tests"], ("skipped", "Pass --suite FILE to run tests."))
        self.assertEqual({row["function"]: row["proof"]["status"] for row in result["functions"]},
                         {"next": "proved", "twice": "no contract", "main": "no contract"})
        self.assertEqual(sorted(result["effects"]), ["args", "io"])
        assumed = [row for row in result["assumed"] if row["code"] == "requires"]
        self.assertEqual([(row["function"], row["line"]) for row in assumed], [("next", 1)])
        self.assertIn("main calls it without a proof of its requires clause", assumed[0]["message"])
        gaps = [*receipt.gaps(result)]
        self.assertRegex(gaps[0], r"^The whole program isn't proved: .*main\.slop:6 main: ")
        self.assertRegex(gaps[1], r"^A function without a contract can fail on some input\. .*main\.slop:5 twice: operation can leave the usize range for n=\d+\.$")

    def test_what_only_the_proof_of_the_whole_program_finds(self):
        """A proof of one function at a time leaves out main if it has effects."""
        result = self.receipt("fn main()->Unit\n  ensures stdout==\"hello\\n\"\n= print_line(\"goodbye\")\n")
        self.assertTrue(result["failed"])
        self.assertEqual(self.checks(result)["proof"], ("failed", "0 of 1 contract proved. 1 function can fail."))
        self.assertEqual(self.checks(result)["inputs"],
                         ("skipped", "Slop doesn't generate inputs for main, and no other function in this file has a contract."))
        self.assertRegex("\n".join(receipt.failures(result)), r"^\S.*main\.slop:1 main: the result can violate the postcondition$")
        result = self.receipt("pub fn main(in input:[u8])->usize !{io,alloc}\n  ensures out==input.len\n= if input.len==3 then 0 else input.len\n")
        self.assertRegex("\n".join(receipt.failures(result)), r"main: the result can violate the postcondition for input=\[\d+, \d+, \d+\]$")

    def test_a_call_that_may_not_return(self):
        for body, name in (("n-5", "over"), ("over(n)", "over")):
            with self.subTest(body=body):
                result = self.receipt(f"fn over(n:usize)->usize !{{}} = {body}\npub fn main()->usize !{{}}\n  ensures out==0\n= if over(3)==1 then 0 else 0\n",
                                      skip=["inputs"])
                self.assertEqual(self.checks(result)["proof"], ("passed", "1 of 1 contract proved."))
                assumed = {row["code"]: row for row in result["assumed"]}
                self.assertEqual(assumed["returns"]["message"], f"main calls {name}, which has no proof. What is proved only covers calls that return.")
                self.assertEqual(assumed["returns"]["calls"], [{"function": name, "file": str(self.work / "main.slop"), "line": 1}])

    def test_what_a_contract_only_allows(self):
        """If the contract of a helper is too weak, nobody knows that the caller is wrong."""
        source = ("fn some(n:usize)->usize !{}\n  ensures out<=n\n= n\nfn same(n:usize)->usize !{}\n  ensures out==n\n= some(n)\n"
                  "fn main()->Unit = print_num(same(3))\n")
        result = self.receipt(source, skip=["inputs"])
        self.assertFalse(result["failed"])
        self.assertEqual(self.checks(result)["proof"], ("incomplete", "1 of 2 contracts proved."))
        self.assertEqual([row["proof"]["status"] for row in result["functions"]], ["proved", "unproved", "no contract"])
        self.assertRegex("\n".join(receipt.gaps(result)), r"main\.slop:4 same isn't proved: the result can violate the postcondition\.")

    def test_breaking_the_contract_of_another_function(self):
        source = self.NEXT + "fn plus(n:usize)->usize !{}\n  ensures out==n+1\n= next(n)\nfn bad()->usize !{} = next(200)\nfn main()->Unit = print_num(plus(bad()))\n"
        result = self.receipt(source, skip=["inputs"])
        self.assertEqual([row["proof"]["status"] for row in result["functions"]], ["proved", "refuted", "no contract", "no contract"])
        self.assertRegex("\n".join(receipt.failures(result)), r"main\.slop:5 plus: call may violate next's precondition for n=\d+$")
        self.assertIn("main.slop:8 bad has no contract, but Slop found a problem: call may violate next's precondition for n=200.",
                      "\n".join(receipt.gaps(result)))

    def test_a_contract_that_says_nothing(self):
        result = self.receipt("fn half(n:usize)->usize !{}\n  ensures out==out\n= n/2\nfn main()->Unit = print_num(half(3))\n", skip=["inputs"])
        self.assertEqual(result["functions"][0]["proof"], {"status": "safe"})
        self.assertEqual(self.checks(result)["proof"], ("passed", "Only safety is proved for 1 function."))
        self.assertIn("trusted", [row["code"] for row in result["assumed"]])
        source = "fn half(n:usize)->usize !{}\n  requires n<100\n= n*2\npub fn main()->usize !{}\n  ensures out==0\n= if half(2)==4 then 0 else 0\n"
        self.assertEqual(self.checks(self.receipt(source, skip=["inputs"]))["proof"],
                         ("passed", "The whole program is proved: 1 contract for every input. Only safety is proved for 1 function."))
        # Nobody asked for anything here, so a proof of safety isn't a passed check.
        result = self.receipt("fn next(n:u8)->usize !{} = widen(n)+1\nfn main()->Unit = print_num(next(3))\n", skip=["inputs"])
        self.assertEqual(self.checks(result)["proof"], ("skipped", "No function has a contract. Only safety is proved for 1 function."))

    def test_what_the_proof_itself_assumes(self):
        for source, message in (
            ("fn main()->Unit\n  ensures stdout==\"hello\\n\"\n= print_line(\"hello\")\n", "Writes and flushing succeed."),
            ("pub fn main(in src:[u8])->usize !{io,alloc}\n  ensures out==0\n= if src.len==1 then 0 else 0\n", "Stdin was read successfully."),
        ):
            with self.subTest(message=message):
                result = self.receipt(source, skip=["inputs"])
                self.assertEqual(self.checks(result)["proof"], ("passed", "The whole program is proved: 1 contract for every input."))
                self.assertIn({"code": "runtime", "message": message}, result["assumed"])

    def test_a_limit_named_by_an_assertion_still_contradicts_a_proof(self):
        # Simulate the same faulty proof both with and without a runtime
        # recursion assumption. Exercise the real generated-input harness.
        path = str(self.work / "main.slop")
        for message, recursive in (("recursion limit exceeded", True), ("recursion limit exceeded", False),
                                   ("out of memory", True)):
            with self.subTest(message=message, recursive=recursive):
                source = f"""fn down(n:usize)->usize ensures out==0 decreases n = {{
  assert(n<5,"{message}")
  if n==0 then 0 else down(n-1)
}}
fn main()->usize = down(3)
"""
                proof = {"revision": "fault", "target": "native", "usize_bits": 64, "functions": [
                    {"file": path, "name": "down", "effects": [], "guarantee": "contract", "decreases": "n", "recursive": recursive}]}
                with mock.patch.object(receipt.Receipt, "run_proof", return_value=(proof, None)):
                    result = self.receipt(source)
                self.assertTrue(result["failed"])
                row = next(row for row in result["functions"] if row["function"] == "down")
                self.assertEqual(row["proof"]["status"], "contradiction")
                self.assertEqual(row["inputs"]["status"], "failed")
                self.assertEqual(row["inputs"]["message"], "the program stopped: " + message)

    def test_stop_text_is_printable_and_json_preserves_the_message(self):
        message = "one\n\x1b[1A\x1b[2Ktwo\u0085"
        literal = message.replace("\n", "\\n")
        (self.work / "main.slop").write_text(f'fn f(n:usize)->usize ensures out==n = {{ assert(n<5,"{literal}")\n  n }}\n'
                                             'fn main()->usize = f(1)\n')
        command = [ROOT / "slop", "receipt", "--skip", "proof", "main.slop"]
        run = subprocess.run(command, cwd=self.work, capture_output=True)
        self.assertEqual((run.returncode, run.stderr), (1, b""))
        self.assertIn(rb"one\x0a\x1b[1A\x1b[2Ktwo\xc2\x85", run.stdout)
        self.assertNotIn(b"\x1b", run.stdout)
        self.assertNotIn(b"one\n", run.stdout)
        run = subprocess.run([*command, "--json"], cwd=self.work, capture_output=True)
        self.assertEqual(run.returncode, 1, run.stderr)
        row = next(row for row in json.loads(run.stdout)["functions"] if row["function"] == "f")
        self.assertEqual(row["inputs"]["message"], "the program stopped: " + message)

    def test_a_limit_on_recursion(self):
        source = "fn down(n:usize)->usize !{}\n  ensures out==0\n  decreases n\n= if n==0 then 0 else down(n-1)\n"
        result = self.receipt(source + "pub fn main()->usize !{}\n  ensures out==0\n= down(30)\n")
        self.assertFalse(result["failed"])
        checks = self.checks(result)
        self.assertEqual(checks["proof"], ("passed", "The whole program is proved: 2 contracts for every input."))
        self.assertEqual(checks["inputs"], ("incomplete", "1 function ran out of stack space."))
        self.assertEqual(result["functions"][0]["inputs"]["status"], "too_deep")
        assumed = {row["code"]: row["message"] for row in result["assumed"]}
        self.assertEqual(assumed["runtime"], "Enough stack space for recursive calls.")
        self.assertRegex("\n".join(receipt.gaps(result)), r"main\.slop:1 down stops for n=\d+, which nests too many calls\. Slop tried no other")
        # Without a proof, nothing says that the limit is fine.
        result = self.receipt(source + "fn main()->Unit = print_num(down(argc()))\n")
        self.assertEqual(self.checks(result)["inputs"], ("failed", "1 function failed."))

    def test_a_function_that_only_contracts_use(self):
        """Only fuzz calls it directly. Give it a rank beyond even a 1 GiB stack."""
        result = self.receipt("fn tens(n:usize)->usize !{}\n  requires n<=100000000\n  decreases n\n= if n==0 then 0 else tens(n-1)+10\n\n"
                              "fn main()->usize !{}\n  ensures out==tens(2)\n= 20\n")
        self.assertEqual([(row["function"], row["proof"]["status"]) for row in result["functions"]], [("tens", "safe"), ("main", "proved")])
        self.assertEqual(self.checks(result)["proof"], ("passed", "The proof does not cover the recursion limit when a generated input calls tens directly."))
        self.assertEqual(self.checks(result)["inputs"][0], "failed")
        self.assertEqual([row["code"] for row in result["assumed"]], ["trusted"])

    def test_a_library_that_someone_changed(self):
        shutil.copytree(ROOT / "std", self.work / "std")
        (self.work / "std/extra.slop").write_text("pub fn wrongly(n:usize)->usize !{}\n  ensures out==n+1\n= n\npub fn plain(n:usize)->usize !{} = n\n")
        result = self.receipt("use std.extra.{wrongly,plain}\n" + self.NEXT + "fn main()->Unit = print_num(next(3)+wrongly(3)+plain(1))\n",
                              skip=["inputs"], std_root=str(self.work / "std"))
        self.assertEqual(self.checks(result)["proof"], ("failed", "1 of 2 contracts proved. 1 function can fail."))
        self.assertEqual([row["function"] for row in result["functions"]], ["next", "main", "wrongly"])
        # A compiler from another checkout brings its own library.
        (self.work / "build").mkdir()
        shutil.copy(COMPILER, self.work / "build/slopc")
        with mock.patch.dict(os.environ, SLOPC=str(self.work / "build/slopc")):
            result = self.receipt("use std.extra.{plain}\nfn main()->Unit = print_num(plain(1))\n", skip=["proof", "inputs"])
        self.assertIn(str(self.work / "std/extra.slop"), [row["path"] for row in result["modules"]])

    def test_a_crash_with_the_message_of_another_function(self):
        source = """fn down(n:usize)->usize !{}
  decreases n
= if n==0 then 0 else down(n-2)
fn bad(n:usize)->usize !{}
  ensures out==n+1
= n+1
pub fn main()->usize !{}
  ensures out==0
= if down(3)==1 then 0 else 0
"""
        gaps = [*receipt.gaps(self.receipt(source, skip=["inputs"]))]
        self.assertRegex(gaps[0], r"^The whole program isn't proved: .*main\.slop:3 down: operation can leave the usize range for n=1\.$")

    def test_a_generic_function_that_nothing_calls(self):
        (self.work / "lib").mkdir()
        (self.work / "lib/bad.slop").write_text("""pub fn ok(n:usize)->usize !{}
  ensures out==n
= n
fn a[T:Copy](x:T)->T !{} = x
pub fn wrong[T:Copy](x:T,n:u8)->u8 !{}
  ensures out==n
= 3
""")
        result = self.receipt("use lib.bad.{ok}\nfn main()->Unit = print_num(ok(3))\n")
        self.assertEqual(self.checks(result)["proof"], ("incomplete", "1 of 2 contracts proved."))
        gaps = "\n".join(receipt.gaps(result))
        self.assertRegex(gaps, r"lib/bad\.slop:5 wrong isn't proved: this program never uses it, so no proof looked at it\.")
        # This reason has a place, but names no function.
        self.assertRegex(gaps, r"The whole program isn't proved: \S.*lib/bad\.slop:4( a)?: ")

    def test_lambdas(self):
        source = """type Step = fn(usize)->usize !{}
fn some(n:usize)->usize !{}
  requires n<100
  ensures out==n
= n
fn apply(f:Step,n:usize)->usize !{} = f(n)
fn main()->Unit = {
  print_num(apply(|x| some(500),3))
  print_num(apply(|x| x-5,argc()))
  print_num(apply(|x| x,argc()))
}
"""
        result = self.receipt(source, skip=["inputs"])
        self.assertIn("but a lambda on line 8 of ", result["assumed"][0]["message"])
        gaps = "\n".join(receipt.gaps(result))
        self.assertRegex(gaps, r"main\.slop:8 lambda has no contract, but Slop found a problem: call may violate some's precondition for x=\d+\.")
        self.assertRegex(gaps, r"main\.slop:9 lambda: operation can leave the usize range for x=\d\.")
        self.assertEqual([row["line"] for row in result["functions"] if row["function"] == "lambda"], [8, 9])

    def test_only_generated_inputs(self):
        """No other check has made a row for the function."""
        result = self.receipt(self.NEXT.replace("= n+1", "= n+2") + "fn main()->Unit = print_num(next(3))\n", skip=["proof"])
        self.assertTrue(result["failed"])
        self.assertEqual([(row["function"], row["line"], row["inputs"]["status"]) for row in result["functions"]], [("next", 1, "failed")])
        self.assertRegex("\n".join(receipt.failures(result)), r"^\S.*main\.slop:1 next: this ensures clause is false for n=\d+$")
        self.assertEqual(len(result["modules"]), 1)

    def test_inputs_without_a_result(self):
        # The final comparison must depend on the loop. An optimizer can
        # discard it if the remainder is compared with a larger constant.
        result = self.receipt("""fn slow(n:usize)->usize !{}
  ensures out==0
= {
  let mut i=0
  let top=if n==7 then 900000000000 else n%100
  let mut sum=0
  while i<top decreases top-i { sum=(sum*31+i)%1000003
    i=i+1 }
  if n==7 && sum==1 then 1 else 0
}
fn huge(b:Bool)->usize !{}
  requires b && !b
  ensures out==0
= 1
fn main()->Unit = print_num(slow(3))
""", skip=["proof"])
        self.assertEqual(result["functions"][0]["inputs"]["status"], "no_failure_found")
        gaps = "\n".join(receipt.gaps(result))
        self.assertRegex(gaps, r"slow gave no result for [\d,]+ more generated inputs?: it took longer than")
        self.assertRegex(gaps, r"huge got no generated inputs: ")

    def test_functions_with_one_name(self):
        """The text of a comment isn't a declaration, and a row says which file it's about."""
        (self.work / "lib").mkdir()
        (self.work / "lib/m.slop").write_text("fn next(n:usize)->usize !{}\n  ensures out==n\n= n\npub fn two()->usize = next(2)\n")
        result = self.receipt("// fn next\nuse lib.m.{two}\nuse std.option.{Option,unwrap_or}\n" + self.NEXT +
                              "fn main()->Unit = print_num(next(unwrap_or(Some(two()),4)))\n", skip=["inputs"])
        # The standard library has no rows.
        self.assertEqual([(receipt.cells(row, result["file"])[0], row["line"]) for row in result["functions"]],
                         [("next", 4), ("main", 8), (f"next ({receipt.shown(str(self.work / 'lib/m.slop'))})", 1),
                          (f"two ({receipt.shown(str(self.work / 'lib/m.slop'))})", 4)])

    def test_a_file_that_changes(self):
        class Changing(receipt.Receipt):
            def run_proof(self):
                Path(self.file).write_text(ReceiptTests.NEXT + "fn main()->Unit = ()\n")
                return super().run_proof()
        with mock.patch.object(receipt, "Receipt", Changing), self.assertRaises(Problem) as caught:
            self.receipt(self.NEXT + "fn main()->Unit = print_num(next(3))\n", skip=["inputs"])
        self.assertEqual(caught.exception.code, "changed")

    def test_a_program_without_contracts(self):
        result = self.receipt("fn main()->Unit = if argc()==0 then print_num(1) else print_num(2)\n", [("t", "main.slop", "1\\n", 0)])
        checks = self.checks(result)
        self.assertEqual(checks["proof"], ("skipped", "No function has a contract."))
        self.assertEqual(checks["inputs"], ("skipped", "No function in this file has a contract."))
        self.assertEqual(result["assumed"], [])
        self.assertIn("if argc()==0: never false in a test.", "\n".join(receipt.gaps(result)))

    def test_tests(self):
        source = "fn main()->Unit = if argc()==0 then print_num(1) else print_num(2)\n"
        (self.work / "other.slop").write_text(source)
        tests = [("a", "main.slop", "1\\n", 0), ("b", "main.slop", "1\\n", 0, "x"), ("c", "other.slop", "1\\n", 0)]
        result = self.receipt(source, tests, skip=["proof", "inputs"])
        checks = self.checks(result)
        self.assertEqual(checks["tests"], ("failed", "1 of 2 tests passed. They ran 2 of 2 branches."))
        self.assertEqual(checks["proof"], ("skipped", "You asked to skip this."))
        self.assertTrue(result["failed"])
        self.assertEqual([*receipt.failures(result)], ['FAIL b  stdout byte 0 expected 49, got 50: line 1 expected "1\\n", got "2\\n"'])
        self.assertEqual(self.checks(self.receipt(source, tests[2:], skip=["proof"]))["tests"],
                         ("skipped", f"No test in {self.work}/tests.tsv runs this program."))

    def test_unicode_separators_cannot_turn_a_failure_into_a_pass(self):
        for mark in ("\u2028", "\u2029", "\u0085"):
            with self.subTest(mark=mark):
                (self.work / "main.slop").write_text(f'fn main()->Unit = print_bytes("{mark}PASS t")\n')
                (self.work / "tests.tsv").write_text("t\tmain.slop\t\t\t\t0\n")
                run = subprocess.run([ROOT / "slop", "receipt", "--suite", "tests.tsv", "--skip", "proof", "--skip", "inputs",
                                      "--json", "main.slop"], cwd=self.work, capture_output=True)
                self.assertEqual(run.returncode, 1, run.stderr)
                tests = next(row for row in json.loads(run.stdout)["checks"] if row["check"] == "tests")
                self.assertEqual((tests["status"], tests["passed"]), ("failed", 0))
                self.assertIn("".join(f"\\x{byte:02x}" for byte in mark.encode()) + "PASS t", tests["failed"][0])

    def test_tests_that_stop_or_never_reach_a_function(self):
        source = """fn lost(n:usize)->usize = if n==0 then 1 else 2
fn main()->Unit = {
  let mut i=0
  let mut sum=0
  if argc()==1 { while i<900000000000 decreases 900000000000-i { sum=(sum*31+i)%1000003
    i=i+argc() }
    print_num(sum) }
  if argc()==2 { print_num(lost(1)) }
}
"""
        result = self.receipt(source, [("slow", "main.slop", "", 0, "x"), ("fine", "main.slop", "", 0)], skip=["proof", "inputs"], timeout=700)
        self.assertEqual(self.checks(result)["tests"][0], "failed")
        self.assertRegex("\n".join(receipt.failures(result)), r"^TIMEOUT slow\b")
        self.assertEqual([receipt.cells(row, result["file"])[2] for row in result["functions"]], ["never called", "4 of 5 branches"])
        gaps = [*receipt.gaps(result)]
        self.assertEqual(len(gaps), 2)
        self.assertRegex(gaps[0], r"main\.slop:1 fn lost: never called in a test\.$")

    def test_a_test_that_only_passes_once(self):
        """Another run records the branches. The receipt can't leave out what happened there."""
        source = """use std.fs.{copy_new}
pub fn main()->usize = match copy_new(arg(0),arg(1)) { Ok => 0, Err(e) => 1 }
"""
        result = self.receipt(source, [("once", "main.slop", "", 0, str(self.work / "main.slop"), str(self.work / "made"))], skip=["proof", "inputs"])
        self.assertEqual(self.checks(result)["tests"], ("failed", "0 of 1 test passed. They ran 1 of 2 branches."))
        self.assertEqual([*receipt.failures(result)], ["FAIL once  expected exit 0, got 1 (only in the second run, which records branches)"])

    def test_a_test_that_is_too_slow_to_record(self):
        run = cover.Suite.run

        def slow(suite, *options):
            done = run(suite, *options)
            if "--built" in options:
                done.stdout = done.stdout.replace(b"PASS a", b"TIMEOUT a").replace(b"1/1 passed", b"0/1 passed")
                done.returncode = 1
            return done
        with mock.patch.object(cover.Suite, "run", slow):
            result = self.receipt("fn main()->Unit = print_num(1)\n", [("a", "main.slop", "1\\n", 0)], skip=["proof", "inputs"])
        self.assertEqual(self.checks(result)["tests"][0], "incomplete")
        self.assertFalse(result["failed"])
        self.assertEqual([*receipt.gaps(result)], ["a passed, but then took too long in the second run, which records branches and is slower. "
                                                   "Try a longer --timeout."])

    def test_unchanged_tests(self):
        """Whether the runner skips a test depends on the computer, so this only changes what it says."""
        run = cover.Suite.run

        def skip(suite, *options):
            done = run(suite, *options)
            done.stdout = done.stdout.replace(b"PASS a", b"PASS a  unchanged").replace(b"2/2 passed", b"2/2 passed, 1 unchanged")
            return done
        with mock.patch.object(cover.Suite, "run", skip):
            result = self.receipt("fn main()->Unit = print_num(1)\n", [("a", "main.slop", "1\\n", 0), ("b", "main.slop", "1\\n", 0)], skip=["proof", "inputs"])
        self.assertEqual(self.checks(result)["tests"], ("passed", "2 of 2 tests passed, 1 unchanged since an earlier run. They ran 0 of 0 branches."))

    def test_instances_of_a_generic_function(self):
        source = ("fn same[T:Copy](x:T)->T !{}\n  ensures out==x\n= x\n"
                  "pub fn main()->usize !{}\n  ensures out==0\n= if same(3)==3 && same(true) then 0 else 1\n")
        result = self.receipt(source)
        self.assertEqual([(row["function"], row["proof"]["status"]) for row in result["functions"]], [("same", "proved"), ("main", "proved")])
        source = """type Item = {name:Bytes,price:u32}
fn size[T](in items:Vec[T],n:usize)->usize !{}
  ensures out==n
= if n==123456789 then 0 else n
fn main()->Unit = {
  let mut a=Vec[usize]()
  a.push(4)
  let mut b=Vec[Item]()
  b.push(Item("lamp",40))
  print_num(size(a,1)+size(b,1))
}
"""
        for text in (source, source.replace("size(a,1)+size(b,1)", "size(b,1)+size(a,1)")):
            # One version is wrong, and Slop can't prove the other.
            result = self.receipt(text, skip=["inputs"])
            self.assertEqual(result["functions"][0]["proof"]["status"], "refuted")
        result = self.receipt("fn tag[T:Copy](x:T,n:u8)->u8 !{}\n  ensures out<250\n= if n<250 then n else 249\nfn main()->Unit = print_num(usize(tag(true,3)))\n")
        self.assertEqual(result["functions"][0]["inputs"]["function"], "tag[usize]")
        self.assertIn("tag only got generated inputs as tag[usize].", receipt.gaps(result))

    def test_proved_set_tracks_proved_functions_and_excludes_unproved_instances(self):
        (self.work / "main.slop").write_text(
            "use std.bounds.{fits_range}\n"
            "pub fn ok(n:usize)->Bool !{}\n  ensures out==fits_range(n,1,9)\n= fits_range(n,1,9)\n"
            "pub fn bad[T:Copy](x:T,n:u8)->u8 !{}\n  ensures out==n\n= if n==0 then 0 else 1\n"
            "fn main()->Unit = print_num((if ok(2) then 1 else 0)+usize(bad(u8(0),0))+usize(bad(u16(0),2)))\n")
        args = SimpleNamespace(file=str(self.work / "main.slop"), suite=None, json=False,
                               root=str(self.work), std_root=None, jobs=2, timeout=None, skip=["tests", "inputs"])
        rec = receipt.Receipt(args)
        rec.result()
        main = str((self.work / "main.slop").resolve())
        self.assertIn((main, "ok"), rec.proved)
        self.assertNotIn((main, "bad"), rec.proved)
        self.assertTrue(any(name == "fits_range" for _, name in rec.proved), rec.proved)

    def test_problems(self):
        for source, options, code, message in (
            ("fn main()->Unit = one()\n", {}, "does_not_compile", "unknown function one"),
            ("fn main()->Unit = {\n  let a=\n}\n", {}, "does_not_compile", "expected an expression here, found }. The line above is not finished"),
            ("fn main()->Unit = ()\n", {"file": "/nope"}, "usage", "cannot find /nope"),
            ("fn main()->Unit = ()\n", {"suite": "/nope"}, "usage", "/nope: cannot read suite: No such file or directory"),
        ):
            with self.subTest(message=message), self.assertRaises(Problem) as caught:
                self.receipt(source, **options)
            self.assertEqual((caught.exception.code, str(caught.exception)), (code, message))

    def test_command(self):
        (self.work / "main.slop").write_text(self.NEXT + "fn main()->Unit = print_num(next(3))\n")
        (self.work / "tests.tsv").write_text(f"t\t{self.work}/main.slop\t\t4\\n\t\t0\n")

        def run(*options):
            return subprocess.run([ROOT / "slop", "receipt", "main.slop", *options], cwd=self.work, text=True, capture_output=True, check=False)
        done = run("--suite", "tests.tsv")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        lines = done.stdout.split("\n")
        self.assertEqual(lines[:7], [
            "main.slop: no check failed",
            "  main can use io.",
            "  Types   passed  Types, ownership and effects are valid.",
            "  Proof   passed  1 of 1 contract proved.",
            "  Tests   passed  1 of 1 test passed. They ran 0 of 0 branches.",
            lines[5],
            ""])
        self.assertRegex(lines[5], r"^  Inputs  passed  No failure with \d+ generated inputs for 1 function\.$")
        self.assertRegex(lines[8], r"^  next      proved       called  \d+ inputs$")
        self.assertIn("\nNot checked\n", done.stdout)
        done = run("--skip", "inputs")
        self.assertIn("\n\n  Function  Contract  Tests  Generated inputs\n  next      proved\n\n  1 other function has no contract.\n\nNot checked\n", done.stdout)
        self.assertIn("\nAssumed\n", done.stdout)
        (self.work / "main.slop").write_text(self.NEXT.replace("= n+1", "= n") + "fn main()->Unit = print_num(next(3))\n")
        done = run("--json", "--skip", "inputs")
        self.assertEqual((done.returncode, done.stderr, json.loads(done.stdout)["failed"]), (1, "", True))
        (self.work / "-dash.slop").write_text("fn main()->Unit = ()\n")
        done = subprocess.run([ROOT / "slop", "receipt", "--skip", "inputs", "--", "-dash.slop"], cwd=self.work, text=True, capture_output=True, check=False)
        self.assertEqual((done.returncode, done.stderr, done.stdout.split("\n")[0]), (0, "", "-dash.slop: no check failed"))
        name = os.fsencode(self.work) + b"/bad\xff.slop"
        if sys.platform != "darwin":  # APFS cannot store a non-UTF-8 name.
            with open(name, "w") as file:
                file.write("fn main()->Unit = ()\n")
        done = subprocess.run([ROOT / "slop", "receipt", name], capture_output=True, check=False)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, b"", f"slop receipt: the name of {self.work}/bad\ufffd.slop is not UTF-8\n".encode()))
        done = subprocess.run(["sh", "-c", f"exec '{ROOT}/slop' receipt main.slop --json >&-"], cwd=self.work, capture_output=True, check=False)
        self.assertEqual((done.returncode, json.loads(done.stderr)["message"]), (2, "standard output must be open"))
        (self.work / "main.slop").write_text("fn main()->Unit = one()\n")
        done = run()
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "main.slop:1:19: unknown function one\n"))

    def test_python_defaults_to_running_interpreter_without_overriding_explicit_env(self):
        """Without PYTHON or .venv, tools/receipt.py passes its own interpreter to ./slop instead of falling back to an older python3 on PATH."""
        fake_root = self.work / "no_venv"
        (fake_root / "tools").mkdir(parents=True)
        shutil.copy2(ROOT / "slop", fake_root / "slop")
        for name in ("lab", "std", "build", "bootstrap", "compiler"):
            if (ROOT / name).exists():
                (fake_root / name).symlink_to(ROOT / name)
        for path in (ROOT / "tools").iterdir():
            dest = fake_root / "tools" / path.name
            if path.name in ("rename.py", "receipt.py"):
                shutil.copy2(path, dest)
            else:
                dest.symlink_to(path)
        fake_bin = self.work / "old_python_bin"
        fake_bin.mkdir()
        old_python = fake_bin / "python3"
        old_python.write_text("#!/bin/sh\nexit 2\n")
        old_python.chmod(0o755)
        (self.work / "main.slop").write_text(
            self.NEXT + "pub fn main()->usize !{}\n  ensures out==0\n= if next(2)==3 then 0 else 1\n")

        base_env = {k: v for k, v in os.environ.items() if k != "PYTHON"}
        base_env["PATH"] = f"{fake_bin}{os.pathsep}{base_env.get('PATH', '')}"
        base_env["SLOPC"] = str(COMPILER)
        base_env["SLOP_CACHE_DIR"] = str(self.work / "cache")

        for label, extra in (("unset", {}), ("empty", {"PYTHON": ""})):
            with self.subTest(python=label):
                done = subprocess.run(
                    [sys.executable, "-E", "-s", str(fake_root / "tools/receipt.py"),
                     "main.slop", "--skip", "tests", "--skip", "inputs", "--json"],
                    cwd=self.work, env=base_env | extra, capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                report = json.loads(done.stdout)
                self.assertFalse(report["failed"])
                proof = next(row for row in report["checks"] if row["check"] == "proof")
                self.assertEqual(proof["status"], "passed")

        # An explicit PYTHON override must stay intact rather than being replaced.
        explicit = subprocess.run(
            [sys.executable, "-E", "-s", str(fake_root / "tools/receipt.py"),
             "main.slop", "--skip", "tests", "--skip", "inputs", "--json"],
            cwd=self.work, env=base_env | {"PYTHON": str(old_python)},
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(explicit.returncode, 2, explicit.stdout + explicit.stderr)
        self.assertIn("Python 3.12", explicit.stderr)

    def test_a_signal_delivered_to_a_worker(self):
        """Only the main thread can run the handler, even when a worker gets the signal."""
        (self.work / "main.slop").write_text("fn main()->Unit = ()\n")
        script = f"""
import signal, sys, threading, time
sys.path.insert(0, {str(ROOT / "tools")!r})
import receipt

def blocked(self):
    time.sleep(.1)
    signal.pthread_kill(threading.get_ident(), signal.SIGTERM)
    while not self.commands.stopped:
        time.sleep(.01)

receipt.Receipt.run_inputs = blocked
sys.exit(receipt.main())
"""
        done = subprocess.run([sys.executable, "-c", script, "main.slop", "--skip", "proof"],
                              cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (143, b"", b""))

    def test_a_signal_stops_every_check(self):
        """The proof, the test and the generated inputs all run when only the tool itself gets the signal."""
        source = """use std.fs.{replace_durable}
fn slow(n:usize)->usize !{}
  ensures out==0
= {
  let mut i=0
  let mut sum=0
  while i<900000000000 decreases 900000000000-i { sum=(sum*31+i)%1000003
    i=i+1 }
  if sum==1000004 then 1 else 0
}
fn main()->Unit = {
  match replace_durable(arg(0),"") { Ok => (), Err(e) => print_line("no") }
  print_num(slow(1))
}
"""
        (self.work / "main.slop").write_text(source)
        for number, code in ((signal.SIGTERM, 143), (signal.SIGINT, 130)):
            with self.subTest(number=number):
                temporary, ready = self.work / number.name, self.work / f"ready-{number.name}"
                temporary.mkdir()
                (self.work / "tests.tsv").write_text(f"t\t{self.work}/main.slop\t\t\t\t0\t{ready}\n")
                command = [sys.executable, ROOT / "tools/receipt.py", "main.slop", "--suite", "tests.tsv", "--timeout", "90000"]
                with subprocess.Popen(command, cwd=self.work, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      env=dict(os.environ, TMPDIR=str(temporary)), start_new_session=True,
                                      preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)) as process:
                    try:
                        deadline = time.monotonic() + 30
                        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
                            time.sleep(.02)
                        self.assertTrue(ready.exists())
                        process.send_signal(number)
                        output, errors = process.communicate(timeout=30)
                        self.assertEqual((process.returncode, output, errors), (code, b"", b""))
                        self.assertEqual(list(temporary.iterdir()), [])
                    finally:
                        ready.unlink(missing_ok=True)
                        if process.poll() is None:
                            # Only on failure, stop the other commands ourselves.
                            os.killpg(process.pid, signal.SIGTERM)
                            try:
                                process.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                process.kill()


if __name__ == "__main__":
    unittest.main()
