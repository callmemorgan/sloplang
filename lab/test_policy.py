"""No public executable build may silently skip a requested or default proof."""

from hashlib import sha256
import json
import os
import shutil
import subprocess
import unittest

from lab import test_verified as builds, verified


COMPILER = builds.COMPILER
SLOP = builds.SLOP
BAD = "fn main()->usize ensures out == 0 = 1\n"
GOOD = "fn main()->usize ensures out == 0 = 0\n"
ZIG = shutil.which(os.environ.get("ZIG", "zig"))
NODE = shutil.which("node")


class ProofPolicy(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    script = builds.VerifiedBuild.script

    def call(self, *args, status=0, timeout=30):
        result = subprocess.run([SLOP, *args], cwd=self.work, env=self.env,
                                capture_output=True, timeout=timeout)
        self.assertEqual(result.returncode, status, (args, result.stdout[:300], result.stderr[:500]))
        self.assertFalse(list(self.work.glob(".slop*")))
        return result

    def test_only_the_installed_kernel_can_authorize_a_default_build(self):
        # An independent install lets us change the verifier with the
        # launcher and compiler held fixed, even while other tests run.
        install = self.work / "toolchain"
        (install / "build").mkdir(parents=True)
        launcher = shutil.copy2(SLOP, install)
        for name in ("std", "bootstrap", "compiler"):
            (install / name).symlink_to(builds.ROOT / name)
        shutil.copytree(builds.ROOT / "lab", install / "lab", ignore=shutil.ignore_patterns("test_*", "__pycache__"))
        kernel = install / "build/slop-verify"
        store = self.work / "store"
        self.env.update(SLOP_CACHE_DIR=str(store), SLOP_VERIFY="/bin/true")
        self.output.write_bytes(b"previous")

        def run(*args, status=0):
            proc = subprocess.run([launcher, *args, "--json", self.source], env=self.env, cwd=self.work,
                                  capture_output=True, timeout=30)
            self.assertEqual(proc.returncode, status, (args, proc.stderr[:500]))
            self.assertEqual(self.output.read_bytes(), b"previous")
            if status:
                self.assertFalse(proc.stdout)
                return json.loads(proc.stderr)["code"]

        self.assertEqual(run("check", status=2), "proof_dependencies")
        run("check", "--no-verify")
        shutil.copy2(builds.ROOT / "build/slop-verify", kernel)
        run("check")

        def records():
            return {path.name: path.read_bytes() for path in store.glob("slop-proof-*.cache")}

        saved = records()
        self.assertTrue(saved)
        # A stale hit, a zero exit with the wrong count, or a failure must
        # never authorize a link, replace an output or publish verdicts.
        kernel.write_text("#!/bin/sh\necho '0 accepted, 0 rejected'\n")
        self.assertEqual(run("check", status=1), "certificate_invalid")
        kernel.write_text("#!/bin/sh\nexit 1\n")
        for flags in ((), ("--no-z3",), ("--proof", builds.EXAMPLES / "increment.proof")):
            with self.subTest(flags=flags):
                self.assertEqual(run("build", *flags, "-o", self.output, status=1), "certificate_invalid")
        self.assertEqual(records(), saved)

    def test_default_and_explicit_proof_agree(self):
        check = self.call("check", self.source, "--json")
        self.assertEqual(self.call("check", "--verify", "--json", self.source).stdout, check.stdout)
        build = json.loads(self.call("build", self.source, "--json", "-o", self.output).stdout)
        self.assertEqual(build.pop("executable_sha256"), sha256(self.output.read_bytes()).hexdigest())
        if builds.native_proof.supported(build["usize_bits"]):
            self.assertEqual(build.pop("executable_proof")["exit_status"], 0)
        self.assertEqual(build, json.loads(check.stdout))
        self.assertEqual((build["target"], build["verification"]), ("native", "source"))
        self.assertIn(b"verified source", self.call("check", self.source).stdout)
        self.assertFalse(self.call("run", self.source).stdout)

    def test_no_fallback_or_flag_injection_after_separator(self):
        self.source.write_text(BAD)
        self.output.write_bytes(b"previous")
        refuse = self.script("refuse", "touch invoked; exit 75")
        self.env.update(CC=refuse, ZIG=refuse, SLOP_NO_VERIFY="1", VERIFY="0")
        for args in [("check",), ("run",), ("build", "-o", self.output), ("wasm", "-o", self.output)]:
            with self.subTest(args=args):
                tail = ["--", "--no-verify"] if args[0] == "run" else []
                failed = self.call(*args, "--json", self.source, *tail, status=1)
                self.assertFalse(failed.stdout)
                self.assertEqual(json.loads(failed.stderr)["code"], "postcondition")
        self.assertFalse((self.work / "invoked").exists())
        self.assertEqual(self.output.read_bytes(), b"previous")

    def test_a_failed_proof_never_suggests_skipping_it(self):
        self.source.write_text(BAD)
        suite = self.work / "cases.tsv"
        suite.write_text(f"sample\t{self.source.name}\t\t\t\t1\n")
        for args in [("check", self.source), ("build", self.source, "-o", self.output),
                     ("run", self.source), ("test", "--suite", suite, "--root", "."),
                     ("wasm", self.source, "-o", self.output)]:
            with self.subTest(command=args[0]):
                failed = self.call(*args, status=2 if args[0] == "test" else 1)
                report = failed.stdout + failed.stderr
                self.assertIn(b"the result can violate the postcondition", report)
                self.assertNotRegex(report, b"--no-verify|--partial")
        self.assertFalse(self.output.exists())

    def test_no_solver_means_no_verified_build(self):
        self.env.update(PYTHON="/missing", CC=self.script("refuse", "touch invoked; exit 75"))
        for args in [("check",), ("run",), ("build", "-o", self.output)]:
            result = self.call(*args, "--json", self.source, status=2)
            self.assertEqual(json.loads(result.stderr)["code"], "proof_dependencies")
        self.assertFalse((self.work / "invoked").exists())
        self.assertFalse(self.output.exists())

    def test_opt_out_is_explicit_and_local_to_one_command(self):
        self.source.write_text(BAD)
        self.env["PYTHON"] = "/missing"
        report = self.call("check", self.source, "--json", "--no-verify")
        self.assertEqual(json.loads(report.stdout), {"verification": "disabled"})
        build = self.call("build", "--no-verify", self.source, "-o", self.output)
        self.assertIn(b"verification disabled", build.stdout)
        self.assertEqual(subprocess.run([self.output]).returncode, 1)
        run = self.call("run", self.source, "--no-verify", "--", "--verify", status=1)
        self.assertEqual((run.stdout, run.stderr), (b"", b""))
        self.call("run", self.source, status=2)
        self.call("run", "--no-verify", builds.EXAMPLES / "service.slop")
        self.source.write_text((builds.EXAMPLES / "generic_first.slop").read_text() + "\n" + GOOD)
        self.call("run", "--no-verify", self.source, "--std-root", builds.ROOT / "std")

    def test_opt_out_preserves_native_checks(self):
        self.env["PYTHON"] = "/missing"
        for program, code in [
            ("fn f()->Unit = ()", "compile"),
            ("fn main()->usize ensures false = false", "type_mismatch"),
            ("fn main()->Unit !{} = print_num(0)", "missing_effect"),
            ("fn f(mut a b:usize)->Unit = {a=b}\n"
             "fn main()->Unit = { let mut x=0\n f(mut x,mut x) }", "loan_conflict"),
        ]:
            with self.subTest(program=program):
                self.source.write_text(program)
                failure = self.call("check", "--no-verify", "--json", self.source, status=1)
                self.assertEqual(json.loads(failure.stderr)["code"], code, failure.stderr)
                self.assertEqual(failure.stdout, b"")

    def test_no_repeated_or_conflicting_modes(self):
        for args in (("check", self.source), ("build", self.source, "-o", self.output),
                     ("run", self.source), ("wasm", self.source), ("test", "--list")):
            for first in ("--verify", "--no-verify"):
                for second in ("--verify", "--no-verify"):
                    with self.subTest(args=args, first=first, second=second):
                        self.call(*args, first, second, status=2)
        self.call("wasm", self.source, "--no-v", status=2)

    def test_the_two_caches_cannot_grant_an_opt_out(self):
        self.source.write_text(BAD)
        cache = self.work / "private"
        args = (self.source, "--cache-dir", cache, "--json")
        self.call("build", "--no-verify", *args, "-o", self.output)
        self.call("check", "--no-verify", *args)
        raw = subprocess.run([COMPILER, "--file", *args], capture_output=True, timeout=10)
        self.assertEqual((raw.returncode, raw.stdout), (1, b""))
        self.assertIn("contracts", json.loads(raw.stderr)["message"])
        self.assertEqual(json.loads(self.call("check", *args, status=1).stderr)["code"], "postcondition")
        self.source.write_text(GOOD)
        self.call("check", *args)
        self.source.write_text(BAD)
        self.call("run", "--no-verify", *args, status=1)
        self.assertEqual(json.loads(self.call("check", *args, status=1).stderr)["code"], "postcondition")

    def test_suite_does_not_run_a_failed_build_or_assume_a_prebuilt_proof(self):
        self.source.write_text(BAD)
        suite = self.work / "cases.tsv"
        suite.write_text(f"sample\t{self.source.name}\t\t\t\t1\n")
        opts = ("test", "--suite", suite, "--root", ".")
        failed = self.call(*opts, status=2)
        self.assertIn(b"postcondition", failed.stdout + failed.stderr)
        self.assertIn(b"1/1 passed", self.call(*opts, "--no-verify").stdout)
        self.script("sample", "touch invoked; exit 1")
        prebuilt = (*opts, "--built", self.work)
        self.assertIn(b"--no-verify", self.call(*prebuilt, status=2).stderr)
        self.assertFalse((self.work / "invoked").exists())
        self.call(*prebuilt, "--no-verify")
        self.assertTrue((self.work / "invoked").exists())

    def test_raw_opt_out_never_supplies_a_proof_or_compiler_session(self):
        for flags in (["--compiler"], ["--focus", "main"], ["--focus", "main", "--proof-unit", "--json"],
                      ["--focus", "main", "--proof-input", "--json"], ["--symbols"], ["--overlay-stdin", "--session"],
                      ["--focus", "f", "--proof-library", "--json"], ["--tree"], ["--no-verify"]):
            result = subprocess.run([COMPILER, "--no-verify", "--file", self.source, *flags],
                                    capture_output=True, timeout=10)
            self.assertEqual((result.returncode, result.stdout), (2, b""), flags)

    def test_checked_symbols_can_erase_contracts_without_a_proof(self):
        library = "use std.bounds.{fits_range}\nfn main()->Unit = print_num(if fits_range(1,2,3) then 1 else 0)\n"
        raw = [COMPILER, "--file", self.source, "--std-root", builds.ROOT / "std", "--symbols", "--checked"]
        for program, effects in [
            ("fn size()->usize ensures out==0 = 1\nfn main()->Unit = print_num(size())\n",
             {"size": [], "main": ["io"]}),
            (library, {"main": ["io"]}),
        ]:
            with self.subTest(program=program):
                self.source.write_text(program)
                default = subprocess.run(raw, capture_output=True, timeout=10)
                self.assertEqual((default.returncode, default.stdout), (1, b""))
                self.assertIn(b"contracts", default.stderr)
                erased = subprocess.run([*raw, "--no-verify", "--json"], capture_output=True, timeout=10)
                self.assertEqual((erased.returncode, erased.stderr), (0, b""))
                self.assertEqual(json.loads(erased.stdout)["effects"], effects)
                draft = subprocess.check_output([*raw, "--no-verify", "--overlay-stdin"],
                                                input=program.encode()+b"\n", timeout=10)
                self.assertEqual(json.loads(draft)["bytes"], len(program)+1)
        for flags in (["--module-map"], ["--module-map", "--json"], ["--module-map", "--json", "--proof-tree"],
                      ["--proof-tree"], ["--index"], ["--tree"], ["--compiler"],
                      ["--cache-dir", self.work / "cache"], ["--target", "native"], ["--session", "--overlay-stdin"],
                      ["--focus", "main"], ["--focus", "main", "--proof-input", "--json"], ["--at", "0"],
                      ["--preview"], ["--emit-c"], ["--no-verify"]):
            with self.subTest(flags=flags):
                result = subprocess.run([*raw, "--no-verify", *flags], capture_output=True, input=b"", timeout=10)
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertIn(b"usage: slopc", result.stderr)
        stdin = subprocess.run([COMPILER, "--symbols", "--checked", "--no-verify"], input=library.encode(),
                               capture_output=True, timeout=10)
        self.assertEqual((stdin.returncode, stdin.stdout), (2, b""))

    def test_file_views_and_edits_require_an_explicit_opt_out(self):
        helper = self.work/"value.slop"
        helper.write_text("pub fn value()->usize ensures out==0 = 1")
        source = "use value.{value}\nfn main()->usize ensures out==0 = value()\n"
        self.source.write_text(source)
        focus = ("focus", "main", "--file", self.source)
        self.call(*focus, "--checked", status=1)
        self.call(*focus, "--body", "0", "--emit-c", status=1)
        self.call(*focus, "--prove", "--no-verify", status=2)
        self.call(*focus, "--no-verify", "--prove", status=2)
        self.assertIn(b"verification disabled", self.call(*focus, "--checked", "--no-verify").stderr)
        opts = (*focus, "--no-verify", "--json")
        view = json.loads(self.call(*opts, "--checked").stdout)
        self.assertEqual((view["checked"], view["verification"]), (True, "disabled"))
        edit = json.loads(self.call(*opts, "--body", "0", "--against", view["revision"]).stdout)
        self.assertEqual((edit["body_checked"], edit["verification"]), (True, "disabled"))
        self.call(*opts, "--body", "false", status=1)
        replacement = source.replace(" = value()", " = 0").encode()
        raw = [COMPILER, "--file", self.source, "--overlay-stdin"]
        for extra in ([], ["--index"]):
            default = subprocess.run([*raw, *extra], input=replacement, capture_output=True, timeout=10)
            self.assertEqual((default.returncode, default.stdout), (1, b""))
        checked = subprocess.check_output([*raw, "--index", "--no-verify"], input=replacement, timeout=10)
        self.assertIn("main", {fn["name"] for fn in json.loads(checked)})
        direct = subprocess.check_output([*raw, "--no-verify"], input=replacement, timeout=10)
        edited = self.call(*focus, "--no-verify", "--body", "0", "--emit-c")
        self.assertEqual(edited.stdout, direct)
        self.assertEqual(self.source.read_text(), source)
        failed = self.call("check", self.source, "--json", status=1)
        self.assertEqual(json.loads(failed.stderr)["code"], "postcondition")

    def test_wasm_proof_and_revision_are_target_specific(self):
        self.source.write_text("fn main()->usize ensures out == usize.max - 4294967295 = 0")
        command = verified.command_for(COMPILER, builds.ROOT, self.source)
        native = verified.native(command)
        _, proof = verified.prove([*command, "--target", "wasm32-wasi"])
        self.assertEqual((proof["usize_bits"], proof["target"]), (32, "wasm32-wasi"))
        self.assertNotEqual(proof["revision"], native["revision"])
        if json.loads(self.call("check", "--json", builds.EXAMPLES / "increment.slop").stdout)["usize_bits"] == 64:
            self.assertEqual(json.loads(self.call("check", "--json", self.source, status=1).stderr)["code"],
                             "postcondition")

    def test_wasm_rechecks_the_import_graph_after_linking(self):
        dep = self.work / "dep.slop"
        dep.write_text("pub fn result()->usize ensures out==42 = 42")
        self.source.write_text("use dep.{result}\nfn main()->usize ensures out==42 = result()")
        self.output.write_bytes(b"before")
        self.env["ZIG"] = self.script("changed", r"""
cat >/dev/null
while [ "$1" != -o ]; do shift; done
printf '\000asm\001\000\000\000' > "$2"
echo >> dep.slop""")
        bad = self.call("wasm", "--json", self.source, "-o", self.output, status=1)
        self.assertEqual(json.loads(bad.stderr)["code"], "stale_context")
        self.assertEqual(self.output.read_bytes(), b"before")

    @unittest.skipUnless(ZIG and NODE, "Zig and Node required for WASI execution")
    def test_running_webassembly_has_the_reported_digest(self):
        report = self.call("wasm", "--json", "--zig", ZIG, builds.EXAMPLES / "service.slop",
                           "-o", self.output, timeout=180)
        self.assertEqual(json.loads(report.stdout)["executable_sha256"], sha256(self.output.read_bytes()).hexdigest())
        subprocess.run([NODE, "--no-warnings", "-e", """
const wasi = new (require("node:wasi").WASI)({version:"preview1"})
const module_ = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
process.exitCode = wasi.start(new WebAssembly.Instance(module_, {wasi_snapshot_preview1: wasi.wasiImport}))
""", self.output], timeout=20, check=True)


if __name__ == "__main__":
    unittest.main()
