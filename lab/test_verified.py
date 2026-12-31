"""Compile and run the exact unit that supplied the proof obligations."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import z3

from bootstrap.sources import compiler_path
from lab import contracts, native_proof, verified


ROOT = Path(__file__).resolve().parents[1]
SLOP = ROOT / "slop"
COMPILER = compiler_path()
EXAMPLES = ROOT / "examples/contracts"
INCREMENT = (EXAMPLES / "increment.slop").read_text()


def open_python(folder):
    """Write a script for Python with its environment variables, which the launcher tells it to ignore."""
    path = folder / "open python"
    path.write_text("#!/bin/sh\nwhile case $1 in -[EsB]) ;; *) false ;; esac; do shift; done\n"
                    f'exec {shlex.quote(sys.executable)} "$@"\n')
    path.chmod(0o755)
    return str(path)


class VerifiedBuild(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop proof "))).resolve()
        self.env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable, TMPDIR=str(self.work), CC="cc")
        self.source = self.work / "my main.slop"
        self.output = self.work / "last good"
        self.source.write_text(INCREMENT)

    def invoke(self, action="check", *options, status=0, entry=None, as_json=True):
        command = [SLOP, action, "--verify", *options, entry or self.source]
        if action == "build":
            command += ["-o", self.output]
        if as_json:
            command += ["--json"]
        result = subprocess.run(command, capture_output=True, timeout=30, cwd=self.work, env=self.env)
        self.assertEqual(result.returncode, status, (command, result.stderr[:780], result.stdout[:300]))
        self.assertFalse(list(self.work.glob(".slop.*")))
        if status and action != "run":
            self.assertFalse(result.stdout)
        return result

    def issue(self, program, code, action="build", *options, status=1):
        self.source.write_text(program)
        result = self.invoke(action, *options, status=status)
        error = json.loads(result.stderr)
        self.assertEqual(error["code"], code, error)
        self.assertNotIn("candidate_c", error)
        return error

    def script(self, name, code):
        path = self.work / name
        path.write_text("#!/bin/sh\nset -eu\n" + code + "\n")
        path.chmod(0o755)
        return str(path)

    def test_check_build_run_and_executable_identity(self):
        self.env["CC"] = "/no-cc"
        check = json.loads(self.invoke().stdout)
        self.assertEqual((check["verification"], check["proved"], check["obligations"]),
                         ("source", "main", 4))
        self.assertEqual([f["guarantee"] for f in check["functions"]], ["contract", "contract"])
        self.assertEqual(check["modules"], [{"path": str(self.source),
                                              "sha256": sha256(self.source.read_bytes()).hexdigest()}])
        self.assertNotIn("candidate_c", check)
        self.env["CC"] = "cc"
        build = json.loads(self.invoke("build").stdout)
        self.assertEqual(build.pop("executable_sha256"), sha256(self.output.read_bytes()).hexdigest())
        self.assertNotIn("executable_proof", check)
        if native_proof.supported(build["usize_bits"]):
            proof = build.pop("executable_proof")
            target = ("macos-arm64" if native_proof.apple_arm64() else
                      "linux-riscv64" if native_proof.linux_riscv64() else "linux-x86_64")
            self.assertEqual((proof["format"], proof["exit_status"]), (target, 0))
        self.assertEqual(check, build)
        self.assertEqual(subprocess.check_output([self.output]), b"")
        self.source.write_text("fn main()->usize ensures out == 17 = 17")
        run = self.invoke("run", status=17)
        self.assertEqual((run.stdout, run.stderr), (b"", b""))
        self.assertIn(b"verified source", self.invoke(as_json=False).stdout)

    def test_local_search_limit_shows_the_clause_from_the_checked_source(self):
        command = verified.command_for(COMPILER, ROOT, self.source)
        for work, line, clause in ((1, 2, "requires n < 255"), (100, 3, "ensures out == n+1")):
            with self.subTest(clause=clause), patch("lab.certificates.MAX_WORK", work):
                with self.assertRaises(verified.Failure) as caught:
                    verified.build_unit(command, no_z3=True)
                info = caught.exception.fields
                self.assertEqual((info["code"], info["file"], info["function"]),
                                 ("certificate_open", str(self.source), "add_one"))
                self.assertEqual((info["line"], info["column"], info["goal"]), (line, 3, clause))
                self.assertEqual(self.source.read_bytes()[info["start"]:info["end"]], clause.encode())
                self.assertIn(f"{self.source}:{line}:3 add_one", verified.explain(info))
                self.assertIn("\n" + clause, verified.explain(info))

    def test_conditions_joined_with_a_bitwise_operator_are_refused(self):
        # n>=1 & n<=100 compares 1&n with both ends. That is true for every n, so pct(255) and day(0) once had a proof.
        source = """type Pct = private {n:u8} where n>=1 & n<=100
fn pct(x:u8)->Pct ensures out.n==x = Pct(x)
fn day(d:u8)->u8 requires d>=1 & d<=31 ensures out==d = d
fn main()->usize ensures out==0 = {
 let a=pct(255)
 let b=day(0)
 0
}
"""
        for route in ((), ("--no-z3",)):
            with self.subTest(route=route):
                error = self.issue(source, "grouping", "check", *route)
                self.assertEqual(source[error["start"]:error["end"]], "1 & n")
                self.issue(source.replace("1 & n", "1 && n"), "grouping", "check", *route)
                self.issue(source.replace(" & ", " && "), "record_invariant", "check", *route)

    def test_a_range_that_is_always_empty_is_refused(self):
        source = """fn sevens(in xs:[u8])->Bool requires xs.len<5 ensures out==all(BOUNDS,|i| xs[i]==7) = true
fn main()->usize ensures out==0 = 0
"""
        for route in ((), ("--no-z3",)):
            for bounds, code in (("xs.len,0", "empty_range"), ("3,0", "empty_range"), ("2,2", "empty_range"), ("xs.len,xs.len", "empty_range"),
                                 ("5,-1", "empty_range"), ("0,xs.len", "postcondition")):
                with self.subTest(route=route, bounds=bounds):
                    self.issue(source.replace("BOUNDS", bounds), code, "check", *route)
        # A range can be empty for some inputs, or because of the numbers that a caller passes.
        self.source.write_text("""fn zero(in xs:[u8],n:usize)->Unit requires n<=xs.len && all(0,n,|i| xs[i]==0) = ()
fn low(n:i8)->Bool ensures out==all(-2,0,|i| i<n) = n>=0
fn main()->usize ensures out==0 = {
 zero("",0)
 0
}
""")
        self.invoke()

    def test_emitted_function_on_its_entire_input_domain(self):
        code, report = verified.prove(self.proof_command())
        self.assertEqual(sha256(code).hexdigest(), report["c_sha256"])
        harness = b"#define main slop_entry\n" + code + b"""
#undef main
int main(void) {
    for (unsigned i = 0; i < 255; i++) {
        if (sl_0_add_one((uint8_t)i) != i+1) return 1;
    }
    return 0;
}
"""
        subprocess.run(["cc", "-std=c11", "-O2", "-I", ROOT / "bootstrap", "-pthread",
                        "-x", "c", "-", "-lm", "-o", self.output],
                       input=harness, timeout=25, check=True)
        subprocess.run([self.output], timeout=5, check=True)

    def test_each_postcondition_must_rule_out_a_result(self):
        signature = "pub fn same(n:u8)->u8 requires n<10\n"
        for clauses, empty in (
            ("ensures out==out\n ensures out==n", "out==out"),
            ("ensures out==n\n ensures out<=u8.max", "out<=u8.max"),
            ("ensures (out==n && (n>=10 ==> out==0))", "n>=10 ==> out==0"),
            ("ensures (out==out && out==n) && out<10", "out==out"),
            ("ensures out==n && (out<10 && n<10)", "n<10"),
        ):
            with self.subTest(clauses=clauses):
                source = signature + " " + clauses + "\n= n\n"
                issue = self.issue(source, "empty_clause", "check", "--library", "same")
                self.assertEqual(issue["goal"].strip("()"), empty)
                self.assertEqual(source[issue["start"]:issue["end"]], issue["goal"])

        # Each side rules out a result on its own, even though the two
        # conditions can't both be false for the same input.
        self.source.write_text(signature + " ensures (n==0 ==> out==0) && (n!=0 ==> out==n) = n\n")
        self.invoke("check", "--library", "same")
        wrong = signature + " ensures out==out && out==n = 0\n"
        self.issue(wrong, "postcondition", "check", "--library", "same")

    def test_a_clause_check_leaves_later_counterexamples_alone(self):
        self.source.write_text("""fn first(n:u8)->u8 ensures out<=n && out>=n = n
fn broken(n:u8)->u8 ensures out==n = 0
fn main()->Unit = ()
""")

        def diagnostic():
            with self.assertRaises(verified.Failure) as caught:
                verified.prove(self.proof_command())
            issue = caught.exception.fields
            self.assertEqual((issue["function"], issue["code"]), ("broken", "postcondition"))
            return issue

        with patch.object(contracts.Check, "empty_clause", return_value=None):
            before = diagnostic()
        self.assertEqual(diagnostic(), before)

    def test_promising_silence_is_meaningful_even_for_a_quiet_body(self):
        quiet = 'pub fn quiet(n:u8)->u8 !{io} ensures out==n && stdout=="" = n\n'
        self.source.write_text(quiet)
        self.invoke("check", "--library", "quiet")
        self.issue(quiet.replace('stdout==""', "stdout==stdout"), "empty_clause", "check", "--library", "quiet")
        self.issue(quiet.replace("= n\n", '= { print_line("x")\n n }\n'), "postcondition", "check", "--library", "quiet")
        self.source.write_text('fn main()->Unit !{io} ensures stdout=="" = ()\n')
        report = json.loads(self.invoke().stdout)
        self.assertEqual(report["functions"][0]["guarantee"], "contract")

    def test_no_link_or_run_on_a_failed_proof(self):
        self.output.write_bytes(b"previous")
        self.env["CC"] = self.script("forbidden cc", 'touch invoked; exit 9')
        bad = INCREMENT.replace("= n+1\n\n", "= n\n\n")
        failure = self.issue(bad, "postcondition")
        self.assertEqual(failure["function"], "add_one")
        call = self.issue(INCREMENT.replace("add_one(41)", "add_one(255)"), "precondition")
        self.assertEqual(call["arguments"], {"n": 255})
        self.issue(INCREMENT.replace("requires n < 255", ""), "out_of_range", "run")
        self.issue(INCREMENT.replace("requires n < 255", "requires false"), "empty_domain")
        self.issue(INCREMENT.replace("ensures out == 0", ""), "missing_contract")
        self.issue(INCREMENT.replace("ensures out == 0", "requires false ensures out == 0"),
                   "entry_precondition")
        self.issue(INCREMENT.replace("ensures out == 0", "ensures true"), "vacuous_postcondition")
        self.issue('fn main()->Unit = print_line("unproved")', "missing_output_contract")
        self.assertFalse((self.work / "invoked").exists())
        self.assertEqual(self.output.read_bytes(), b"previous")

    def test_public_contracts_private_safety_and_unreachable_failures(self):
        hidden = "fn unused(n:u8)->u8 = n\n"
        self.source.write_text(hidden + INCREMENT)
        report = json.loads(self.invoke().stdout)
        self.assertIn("unused", [r["name"] for r in report["functions"] if r["guarantee"] == "safety_only"])
        self.issue("pub " + hidden + INCREMENT, "missing_contract")
        self.issue(hidden.replace("= n", "= n+1") + INCREMENT, "out_of_range")
        self.issue("pub fn write(mut n:u8)->Unit = { n=3 }\n" + INCREMENT, "missing_contract")
        self.source.write_text("fn main()->Unit = ()")
        result = json.loads(self.invoke("build").stdout)
        self.assertEqual(result["functions"][0]["guarantee"], "safety_only")
        self.assertIn(b"Safety only for main", self.invoke(as_json=False).stdout)

    def test_an_operation_without_a_proof_rule_names_its_place(self):
        call = "run_copies(2,buffer(),words(0),0,work)"
        program = f'fn work(c i:usize)->Bytes = "x"\nfn main()->Unit = print_num(if {call} then 1 else 0)\n'
        for options in ((), ("--no-z3",)):
            error = self.issue(program, "unsupported_operation", "check", *options)
            self.assertEqual(program[error["start"]:error["end"]], call)
            self.assertEqual(error["message"], "run_copies has no proof rule yet")

    def test_modules_refinements_and_side_effects(self):
        check = json.loads(self.invoke("build", entry=EXAMPLES / "service.slop").stdout)
        self.assertEqual([Path(item["path"]).name for item in check["modules"]],
                         ["service.slop", "validated.slop", "status.slop"])
        self.assertEqual(check["invariants"][0]["record"], "Status")
        self.assertEqual(subprocess.check_output([self.output]), b"")
        shutil.copy(EXAMPLES / "accounts.slop", self.work)
        self.source.write_text((EXAMPLES / "payment.slop").read_text() + """
fn main()->usize ensures out == 0 = {
 let balance = example()
 if balance.debit==6 && balance.credit==7 then 0 else 1
}
""")
        result = self.invoke("run")
        self.assertEqual((result.stdout, result.stderr), (b"", b""))

    def test_generic_and_sum_payloads(self):
        for name, body in [
            ("reading", "if alert(Sample(100)) && !alert(Offline) then 0 else 1"),
            ("charge", "match pair_cost(2147483648,1) { Ok(value)=>1, Err(e)=>0 }"),
            ("generic_first", "0"),
        ]:
            with self.subTest(name=name):
                if name == "charge":
                    shutil.copy(EXAMPLES / "checked.slop", self.work)
                self.source.write_text((EXAMPLES / (name+".slop")).read_text() +
                                       "\nfn main()->usize ensures out==0 = " + body)
                result = json.loads(self.invoke("build", "--std-root", ROOT / "std").stdout)
                if name == "generic_first":
                    self.assertEqual({f["name"] for f in result["functions"] if "type_arguments" in f},
                                     {"first[u16]", "first[u32]"})
                self.assertEqual(subprocess.check_output([self.output]), b"")

    def test_changes_after_compilation_cannot_publish(self):
        self.output.write_bytes(b"original")
        dep = self.work / "lib.slop"
        dep.write_text("pub fn number()->usize ensures out==3 = 3")
        entry = "use lib.{number}\nfn main()->usize ensures out==3 = number()\n"
        for step in ('echo >> "my main.slop"', "echo >> lib.slop", "rm lib.slop",
                     'echo >> "$TMPDIR/program.c"'):
            with self.subTest(change=step):
                dep.write_text("pub fn number()->usize ensures out==3 = 3")
                self.env["CC"] = self.script("change inputs", 'cc "$@"\n' + step)
                self.issue(entry, "stale_context")
                self.assertEqual(self.output.read_bytes(), b"original")

    def test_output_cannot_replace_an_import_through_an_alias(self):
        original = "pub fn number()->usize ensures out == 9 = 9"
        library = self.work / "lib.slop"
        library.write_text(original)
        self.output.hardlink_to(library)
        self.issue("use lib.{number}\nfn main()->usize ensures out == 9 = number()",
                   "source_output", "build", status=2)
        self.assertEqual(self.output.read_text(), original)

    def test_missing_solver_and_inconclusive_proof_stop_before_cc(self):
        self.env["CC"] = "/no-cc"
        for python in ("/no-interpreter", self.script("no z3", 'exec "$PROOF_PYTHON" -S "$@"')):
            self.env.update(PYTHON=python, PROOF_PYTHON=sys.executable)
            self.issue(INCREMENT, "proof_dependencies", status=2)
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            with self.assertRaises(verified.Failure) as caught:
                verified.prove(self.proof_command())
        self.assertEqual(caught.exception.fields["code"], "unknown")
        self.assertFalse(self.output.exists())

    def proof_command(self):
        return [COMPILER, "--project", ROOT, "--focus", "main", "--file", self.source, "--json"]

    def test_revision_checked_after_solver_even_on_failure(self):
        original = contracts.Program.verify

        def change(instance, *args, **kwargs):
            try:
                return original(instance, *args, **kwargs)
            finally:
                self.source.write_bytes(self.source.read_bytes() + b"\n")

        for value in ("== 0", "== 1"):
            self.source.write_text(INCREMENT.replace("== 0", value))
            with patch.object(contracts.Program, "verify", change):
                with self.assertRaises(verified.Failure) as caught:
                    verified.prove(self.proof_command())
                self.assertEqual(caught.exception.fields["code"], "stale_context")

    def test_raw_export_only_accepts_the_unedited_entry(self):
        command = self.proof_command()
        plain = verified.native([*command, "--proof-input"])
        self.assertNotIn("candidate_c", plain)
        unit = verified.native([*command, "--proof-unit"])
        self.assertIn("int main(", unit.pop("candidate_c"))
        self.assertEqual(unit.pop("module_map")["version"], 1)
        self.assertEqual(unit, plain)
        for flags in (["--body", "1"], ["--overlay-stdin"], ["--proof-input"],
                      ["--import", "status.{Status}"], ["--checked"], ["--emit-c"],
                      ["--index"], ["--against", unit["revision"]]):
            result = subprocess.run([*command, "--proof-unit", *flags], capture_output=True)
            self.assertEqual((result.returncode, result.stdout), (2, b""), flags)
        public = subprocess.run([SLOP, "focus", "main", "--file", self.source, "--json", "--proof-unit"],
                                capture_output=True, env=self.env)
        self.assertEqual((public.returncode, public.stdout), (2, b""))
        wrong = [str(x) if x != "main" else "add_one" for x in command]
        self.assertEqual(subprocess.run([*wrong, "--proof-unit"], capture_output=True).returncode, 2)

    def test_cache_never_substitutes_a_stale_translation(self):
        args = ("--cache-dir", self.work / "proofs", "--cache-stats")
        self.invoke("build", *args)
        first = self.output.read_bytes()
        second = self.invoke("build", *args)
        state = json.loads(second.stderr)
        self.assertIn(state["cache"], ("hit", "bypass"))
        self.issue(INCREMENT.replace("add_one(41)", "add_one(255)"), "precondition", "build", *args)
        self.assertEqual(self.output.read_bytes(), first)
        self.source.write_text(INCREMENT.replace("== 0", "== 1").replace("then 0", "then 1"))
        self.invoke("build", *args)
        self.assertEqual(subprocess.run([self.output]).returncode, 1)

    def test_focus_cache_cannot_bypass_executable_policy(self):
        self.source.write_text(INCREMENT.replace("ensures out == 0", "ensures true"))
        cache = self.work / "proofs"
        run = subprocess.run([SLOP, "focus", "main", "--file", self.source, "--prove",
                              "--cache-dir", cache, "--json"], env=self.env, capture_output=True, check=True)
        self.assertEqual(json.loads(run.stdout)["functions"][-1]["warning"], "vacuous_postcondition")
        self.issue(self.source.read_text(), "vacuous_postcondition", "build", "--cache-dir", cache)

    def test_link_failure_preserves_the_previous_executable(self):
        self.output.write_bytes(b"prior")
        self.env["CC"] = self.script("fail cc", "exit 27")
        self.invoke("build", status=27)
        self.assertEqual(self.output.read_bytes(), b"prior")


if __name__ == "__main__":
    unittest.main()
