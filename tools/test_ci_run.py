"""Exercise local CI with tiny real shell steps, without recursively building Slop."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import ci_run as ci


class WorkflowTests(unittest.TestCase):
    def test_matrix_and_conditional_steps(self):
        jobs = ci.workflow_jobs()
        self.assertEqual(len(jobs), 22)
        self.assertIn("make -s tests-apps CFLAGS=-O1", jobs["tests-apps"].script)
        self.assertIn("tee -a tests.log", jobs["tests-apps"].script)
        self.assertEqual([j.name for j in jobs.values() if "test-repairs" in j.script], ["tests-apps"])
        self.assertIn("make -s check-ts", jobs["native"].script)
        self.assertIn("make -s check-kernel-proof", jobs["kernel-proof"].script)
        self.assertIn("--unshare-net", jobs["recipient"].script)
        self.assertIn("python3 bootstrap/test_marks.py", jobs["recipient"].script)
        for job in jobs.values():
            for setup in ("sudo ", "pip install", "apt-get", "${{", "GITHUB_PATH"):
                self.assertNotIn(setup, job.script)

    def test_download_versions_match_workflow(self):
        workflow = ci.WORKFLOW.read_text()
        self.assertIn(f"go-version: '{ci.GO.removeprefix('go').rsplit('.', 1)[0]}'", workflow)
        self.assertIn(f"node-version: '{ci.NODE.removeprefix('node-v').split('.')[0]}'", workflow)

    def test_reads_changed_workflow_and_rejects_unknown_matrix(self):
        file = Path(self.enterContext(tempfile.TemporaryDirectory())) / "ci.yml"
        workflow = ci.WORKFLOW.read_text().replace("tests-modules,", "tests-new,")
        file.write_text(workflow)
        self.assertIn("make -s tests-new ", ci.workflow_jobs(file)["tests-new"].script)
        file.write_text(workflow.replace("group: [", "platform: ["))
        with self.assertRaisesRegex(ValueError, "unsupported matrix"):
            ci.workflow_jobs(file)

    def test_filters_and_priorities(self):
        jobs = ci.workflow_jobs()

        def names(*args):
            return [job.name for job in ci.select(jobs, *args)]

        self.assertEqual(names()[:5], list(ci.PRIORITY))
        self.assertEqual(names("tests-tools,verified-replay,tests-tools"), ["tests-tools", "verified-replay"])
        self.assertEqual(names("recipient"), ["library", "recipient"])
        self.assertEqual(names("native", True), ["native", "check-dist", "check-dist-musl", "check-dist-riscv64"])
        for only in ("", "unknown", "native,"):
            with self.assertRaisesRegex(ValueError, "unknown job"):
                names(only)


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = ci.environment(self.work)

    def execute(self, script):
        return ci.execute(ci.Job("example", script), self.work, self.work, self.env)

    def test_missing_or_empty_log_fails_even_if_the_command_passed(self):
        for script in ("echo OK", "true | tee tests.log", "echo OK | tee tests.log; rm tests.log"):
            status, skipped, detail = self.execute(script)
            self.assertNotEqual(status, 0)
            self.assertEqual(skipped, 0)
            self.assertIn("missing or empty tests.log", detail)

    def test_any_skip_marker_fails(self):
        for marker, expected in (("OK (skipped=3)", 3), ("Skipped a.proof", 1), ("skipped=", 1), ("skipped=0", 1)):
            status, skipped, _ = self.execute(f"echo OK | tee tests.log\necho '{marker}' | tee -a tests.log")
            self.assertNotEqual(status, 0)
            self.assertEqual(skipped, expected)
        self.assertEqual(self.execute("echo OK | tee tests.log"), (0, 0, ""))

    def test_failure_in_pipeline_is_preserved(self):
        status, _, _ = self.execute("(echo broken; exit 13) | tee tests.log\necho unreachable")
        self.assertEqual(status, 13)

    def test_background_worker_does_not_inherit_ignored_interrupts(self):
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            status, _, _ = self.execute('python3 -c "import signal; print(signal.getsignal(signal.SIGINT) == signal.SIG_IGN)" | tee tests.log')
        finally:
            signal.signal(signal.SIGINT, old)
        self.assertEqual(status, 0)
        self.assertEqual((self.work / "tests.log").read_text(), "False\n")

    def test_emulator_for_the_riscv_archive_stays_out_of_the_shared_list(self):
        env = dict(PATH="/bin", TMPDIR="/tmp", XDG_CACHE_HOME="/tmp")
        maps = {"/proc/self/uid_map": "0 100000 65536\n", "/proc/self/gid_map": "0 0 4294967295\n"}
        with (patch.object(ci.platform, "machine", return_value="x86_64"),
              patch.object(ci.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}" if name == "qemu-riscv64" else None),
              patch.object(Path, "read_text", autospec=True, side_effect=lambda path: maps[str(path)])):
            command = ci.shell("check-dist-riscv64", Path("/tmp"), env)
        # Only a new user namespace gets a list of its own. All users stay the same in it.
        script = command.index("-ec")+1
        self.assertEqual(command[:script-2], ["sudo", "-n", "unshare", "--user", "--map-users=0,0,65536",
                                              "--map-groups=0,0,4294967295", "--mount", "--propagation", "private"])
        mounted, registered, back = command[script].splitlines()
        self.assertTrue(mounted.startswith("mount -t binfmt_misc "))
        self.assertIn("/binfmt_misc/register", registered)
        self.assertIn('sudo -n -u "$SUDO_USER"', back)
        self.assertRegex(command[script+1], r":/usr/bin/qemu-riscv64:FP$")
        with patch.object(ci.platform, "machine", return_value="riscv64"):
            self.assertNotIn("unshare", ci.shell("check-dist-riscv64", Path("/tmp"), env))
        with (patch.object(ci.platform, "machine", return_value="x86_64"), patch.object(ci.shutil, "which", return_value=None),
              self.assertRaisesRegex(ValueError, "qemu-user")):
            ci.shell("check-dist-riscv64", Path("/tmp"), env)

    def test_emulator_package_never_registers_itself(self):
        for packages, rest in ((["git", "qemu-user", "zstd"], ["git", "zstd"]), (["qemu-user"], None), (["git"], ["git"])):
            with self.subTest(packages=packages), patch.object(ci, "setup") as setup:
                ci.install_packages(packages)
            commands = [call.args for call in setup.call_args_list]
            self.assertEqual(commands.pop(0), ("sudo", "-n", "apt-get", "update", "-qq"))
            install = ("sudo", "-n", "apt-get", "install", "-qy", "--no-remove")
            expected = [(*install, "--no-install-recommends", "qemu-user")] if "qemu-user" in packages else []
            self.assertEqual(commands, expected + ([(*install, *rest)] if rest else []))

    def test_only_and_json_report_real_worker_failure(self):
        jobs = {
            "ok": ci.Job("ok", "echo OK | tee tests.log"),
            "bad": ci.Job("bad", "echo failed | tee tests.log; exit 7"),
            "extra": ci.Job("extra", "exit 8"),
        }
        output = io.StringIO()
        with patch.object(ci, "prepare", lambda temp, env: (temp / "base").mkdir()), \
                patch.object(ci, "stack_limit"), patch.object(ci, "workflow_jobs", return_value=jobs), \
                redirect_stdout(output), redirect_stderr(io.StringIO()):
            self.assertNotEqual(ci.main(["--only", "ok,bad", "--jobs", "2", "--json"]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual((result["passed"], result["failed"], result["skipped"]), (1, 1, 0))
        self.assertEqual([(j["name"], j["returncode"]) for j in result["jobs"]], [("ok", 0), ("bad", 7)])
        self.assertTrue(all(j["seconds"] >= 0 for j in result["jobs"]))

    def test_private_cache(self):
        cache = Path(self.env["XDG_CACHE_HOME"])
        self.assertEqual(cache.stat().st_mode & 0o777, 0o700)
        self.assertEqual(cache.parent, self.work)

    def test_workers_share_venv_without_relinking_or_sharing_build_output(self):
        base = self.work / "base"
        (base / "build").mkdir(parents=True)
        (base / "build/tool").write_text("shared")
        venv = self.work / "installed"
        venv.mkdir()
        module = venv / "solver.py"
        module.touch()
        (base / ".venv").symlink_to(venv)
        before = module.stat().st_ctime_ns
        for name in ("one", "two"):
            job = ci.Job(name, 'test "$(cat build/tool)" = shared\necho changed >build/tool\necho "$TMPDIR" | tee tests.log')
            result = ci.worker(job, self.work, self.env, None)
            self.assertEqual(result.returncode, 0, result.detail)
            self.assertEqual((self.work / name / ".venv").resolve(), venv)
        self.assertNotEqual((self.work / "one/tests.log").read_text(), (self.work / "two/tests.log").read_text())
        self.assertEqual(module.stat().st_ctime_ns, before)

    def test_recipient_uses_host_and_adds_emulation_only_with_both_tools(self):
        script = ci.workflow_jobs()["recipient"].script
        with patch.object(ci.platform, "machine", return_value="x86_64"):
            for available in ({"qemu-aarch64"}, {"aarch64-linux-gnu-gcc"}, {"qemu-aarch64", "aarch64-linux-gnu-gcc"}):
                with patch.object(ci.shutil, "which", side_effect=lambda name: name if name in available else None):
                    commands, detail = ci.recipient(script)
                self.assertIn("host x86_64", detail)
                self.assertEqual("emulated ARM64" in detail, len(available) == 2)
                self.assertEqual(commands.count("bwrap --unshare-net"), len(available))
                self.assertEqual(commands.count("bootstrap/test_marks.py"), 1)

    def test_proof_inventory_in_gitless_copies(self):
        source = self.work / "source"
        source.mkdir()
        proof_names = b"a.proof\0b.proof\0"
        with patch.object(ci, "PROOF_PATHS", hashlib.sha256(proof_names).hexdigest()):
            for missing in (False, True):
                work = self.work / str(missing)
                work.mkdir()
                (work / "a.proof").write_text("first")
                if missing:
                    with self.assertRaisesRegex(ValueError, "missing or unexpected proof"):
                        ci.proof_index(work, source, self.env)
                else:
                    (work / "b.proof").write_text("second")
                    ci.proof_index(work, source, self.env)
                    self.assertEqual(subprocess.check_output(["git", "ls-files", "-z"], cwd=work), proof_names)
                    self.assertFalse((work / ".git/index").stat().st_mode & 0o222)
        self.assertFalse((source / ".git").exists())


if __name__ == "__main__":
    unittest.main()
