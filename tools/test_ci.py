"""CI runs every test module once, and every proof in lab/ has a test."""

import ast
import hashlib
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from tools import ci_run

LAB = ROOT / "lab"
MAKEFILE = (ROOT / "Makefile").read_text().replace("\\\n", " ")
WORKFLOW = re.sub(r"^ *#.*\n", "", (ROOT / ".github/workflows/ci.yml").read_text(), flags=re.M).replace("\\\n", " ")
MACOS_WORKFLOW = re.sub(r"^ *#.*\n", "", (ROOT / ".github/workflows/macos.yml").read_text(), flags=re.M).replace("\\\n", " ")
WINDOWS_WORKFLOW = re.sub(r"^ *#.*\n", "", (ROOT / ".github/workflows/windows.yml").read_text(), flags=re.M)
GROUPS = " ".join(re.findall(r"^(?:check-verified:|TESTS :=) (.+)$", MAKEFILE, re.M)).split()
MACOS_CASES = [
    "bootstrap.test_workers.WorkerTests.test_fragmented_stream_keeps_publication_and_ack_separate",
    "bootstrap.test_workers.WorkerTests.test_out_of_order_results_are_committed_in_order",
    "bootstrap.test_inspect.InspectTypes.test_read_link_pins_each_component",
    "bootstrap.test_search_runtime.SearchRuntimeTests.test_bounded_regex_matches_whole_subject_search",
]


def workflow_blocks(workflow):
    return dict(re.findall(r"^  ([\w-]+):\n(.*?)(?=^  [\w-]+:|\Z)", workflow.split("\njobs:\n")[1], re.M | re.S))


def check_log_guard(case, job, scripts, count):
    """The last step fails on a skip, and only looks for lines that the scripts print."""
    guard = job.rsplit("      - name: ", 1)[1].partition("      - uses:")[0]
    case.assertRegex(guard, r"^Fail if a (?:test|check of the Windows archive) was skipped\n")
    case.assertIn("if (!$log -or $log -match '(?m)^Skipped|skipped=' -or", guard)
    lines = re.findall(r"\$log -notmatch '([^']+)'", guard)
    case.assertEqual(len(lines), count)
    printed = "".join((ROOT / "tools" / name).read_text() for name in scripts)
    for line in lines:
        # The certificate counts come from a format string.
        case.assertIn(re.sub(r"Win64 verified 52 proofs", "Win64 verified 52 proofs and", line), printed)


class WorkflowTests(unittest.TestCase):
    maxDiff = None

    def test_every_group_has_a_job(self):
        jobs = ", ".join(re.findall(r"^ +group: \[(.+)\]$", WORKFLOW, re.M)).split(", ")
        self.assertEqual(sorted(jobs), sorted(GROUPS))
        for job in re.split(r"^  (?=\w)", WORKFLOW, flags=re.M):
            if "matrix:" in job:
                self.assertIn("make -s ${{ matrix.group }} ", job)

    def test_local_ci_covers_every_linux_job(self):
        singles = [name for name, job in workflow_blocks(WORKFLOW).items() if "matrix:" not in job]
        jobs = ci_run.select(ci_run.workflow_jobs())
        self.assertCountEqual([job.name for job in jobs], [*singles, *GROUPS])
        for job in jobs:
            if job.name in GROUPS:
                self.assertIn(f"make -s {job.name} ", job.script)
            if job.name not in ("library", "recipient"):
                self.assertRegex(job.script, r"\| tee (?:-a )?tests\.log\b", job.name)

    def test_gitless_proof_inventory_matches_the_checkout(self):
        if (ROOT / ".git").exists():
            names = subprocess.check_output(["git", "ls-files", "-z", "*.proof"], cwd=ROOT)
        else:
            paths = sorted(p.relative_to(ROOT) for p in ROOT.rglob("*.proof"))
            names = b"".join(bytes(p) + b"\0" for p in paths if p.parts[0] not in ("build", ".venv"))
        self.assertEqual(hashlib.sha256(names).hexdigest(), ci_run.PROOF_PATHS,
                         "Review the change to saved proofs and update tools/ci_run.py PROOF_PATHS")

    def test_skip_guards_require_an_earlier_log(self):
        for workflow in (WORKFLOW, MACOS_WORKFLOW):
            for name, job in workflow_blocks(workflow).items():
                steps = re.split(r"^      - ", job, flags=re.M)[1:]
                guards = [i for i, step in enumerate(steps) if "skipped=" in step]
                if name in ("native", "verified", "tests", "kernel-proof", "macos-15"):
                    self.assertTrue(guards, name)
                for i in guards:
                    pattern = "-E '^Skipped|skipped='" if name == "kernel-proof" else "'skipped='"
                    self.assertIn(f'run: "test -s tests.log && ! grep {pattern} tests.log"', steps[i], name)
                    self.assertTrue(any(re.search(r"\| tee (?:-a )?tests\.log\s*$", step, re.M)
                                        for step in steps[:i]), name)

    def test_native_job_checks_unused_code(self):
        job = WORKFLOW.partition("\n  native:\n")[2].partition("\n\n")[0]
        commands = re.findall(r"^ +make -s (.+)$", job, re.M)
        self.assertIn("check-unused", [word for cmd in commands for word in shlex.split(cmd, comments=True)])

    def test_apple_silicon_smoke_job(self):
        self.assertNotIn("\n  macos-15:\n", WORKFLOW)
        triggers = MACOS_WORKFLOW.partition("\non:\n")[2].partition("\npermissions:")[0]
        for trigger in ("schedule:", "cron:", "workflow_dispatch:", "workflow_call:"):
            self.assertIn(trigger, triggers)
        self.assertNotIn("push:", triggers)
        self.assertIn("on:\n  push:\n    tags: ['v*']", RELEASE)
        self.assertIn("uses: ./.github/workflows/macos.yml", JOBS["macos"])
        self.assertIn("needs: [metadata, linux, macos, windows, archives]", JOBS["assemble"])
        job = MACOS_WORKFLOW.partition("\n  macos-15:\n")[2].partition("\n\n")[0]
        job = " ".join(job.split())
        for command in ("runs-on: macos-15", 'test "$(uname -m)" = arm64',
                        "make -s bootstrap verify-seed check check-apps CFLAGS=-O1 APPFLAGS=-O0",
                        "python3 -m unittest " + " ".join(MACOS_CASES) + " 2>&1 | tee tests.log",
                        "! grep 'skipped=' tests.log"):
            self.assertIn(command, job)

    def test_windows_job(self):
        self.assertNotIn("windows-2025", WORKFLOW)
        triggers = WINDOWS_WORKFLOW.partition("\non:\n")[2].partition("\npermissions:")[0]
        for trigger in ("schedule:", "cron:", "workflow_dispatch:", "workflow_call:"):
            self.assertIn(trigger, triggers)
        self.assertNotIn("push:", triggers)
        self.assertIn("uses: ./.github/workflows/windows.yml", JOBS["windows"])
        self.assertIn("permissions:\n  contents: read\n", WINDOWS_WORKFLOW)
        self.assertEqual(WINDOWS_WORKFLOW.count("permissions:"), 1)
        uses = re.findall(r"^ +(?:- )?uses: (\S+)", WINDOWS_WORKFLOW, re.M)
        for action in uses:
            self.assertRegex(action, r"^actions/[\w-]+@[0-9a-f]{40}$")
        self.assertEqual(sum(action.startswith("actions/checkout@") for action in uses), 2)
        self.assertEqual(WINDOWS_WORKFLOW.count("persist-credentials: false"), 2)
        # A called workflow sees its caller's name, so a shared pattern would make two of them wait for each other.
        groups = [re.search(r"^  group: (.+)$", workflow, re.M)[1] for workflow in (MACOS_WORKFLOW, WINDOWS_WORKFLOW)]
        self.assertEqual(groups, ["${{ github.workflow }}-${{ github.ref }}", "windows-${{ github.ref }}"])
        jobs = workflow_blocks(WINDOWS_WORKFLOW)
        self.assertEqual(list(jobs), ["library", "windows-2025"])
        job = jobs["windows-2025"]
        self.assertIn("runs-on: windows-2025", job)
        self.assertIn("needs: library", job)
        self.assertLess(job.index("./tools/test_windows.ps1"), job.index("-LiteralPath tests.log"))
        self.assertRegex(job, r"test_windows\.ps1 .*\| Tee-Object -FilePath tests\.log\n")
        check_log_guard(self, job, ["test_windows.ps1", "windows_cli_checks.py"], 14)

    def test_the_proof_of_the_kernel_has_a_job(self):
        job = WORKFLOW.partition("\n  kernel-proof:\n")[2].partition("\n\n")[0]
        for command in ("make -s fetch-lean", "make -s build/slopc32 ", "make -s check-kernel-proof 2>&1 | tee tests.log",
                        "! grep -E '^Skipped|skipped=' tests.log"):
            self.assertIn(command, job)

    def test_every_module_runs_once(self):
        """Without a job, a test can stay broken until someone runs it by hand."""
        commands = [line for line in WORKFLOW.splitlines() if "-m unittest" in line]
        made = " ".join(re.findall(r"\bmake -s ([^|\n]+)", WORKFLOW)).split()
        for target in {*GROUPS, *made}:
            recipes = re.findall(rf"^{re.escape(target)}:.*\n((?:\t.*\n)+)", MAKEFILE, re.M)
            if target in GROUPS:
                self.assertEqual(len(recipes), 1, f"{target} needs exactly one recipe")
            for recipe in recipes:
                self.assertNotRegex(recipe, r"(?m)^\t[@+]*-", "make would ignore a failure")
            commands += [recipe for recipe in recipes if "-m unittest" in recipe]
        # The shell skips a name after #, and one class is not the whole module.
        run = [word for command in commands for word in shlex.split(command, comments=True)
               if re.match(r"(bootstrap|benchmarks|lab|tools)\.(\w+\.)*test_", word)]
        found = [".".join(path.relative_to(ROOT).with_suffix("").parts)
                 for folder in ("bootstrap", "benchmarks", "lab", "tools")
                 for path in (ROOT / folder).rglob("test_*.py")]
        # Each full test module runs once in the main Linux CI workflow.
        self.assertCountEqual(run, found)

    def test_every_proof_has_a_test(self):
        imports = set()
        for path in LAB.glob("test_*.py"):
            for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
                if isinstance(node, ast.Import):
                    imports.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or "lab"
                    imports.add(module)
                    imports.update(f"{module}.{alias.name}" for alias in node.names)
        self.assertEqual([path.name for path in LAB.glob("prove_*.py") if f"lab.{path.stem}" not in imports], [])


RELEASE = re.sub(r"^ *#.*\n", "", (ROOT / ".github/workflows/release.yml").read_text(), flags=re.M)
JOBS = workflow_blocks(RELEASE)


class ReleaseTests(unittest.TestCase):
    def test_tag_and_dry_run_use_pinned_actions_with_minimal_permissions(self):
        self.assertIn("on:\n  push:\n    tags: ['v*']\n  workflow_dispatch:", RELEASE)
        self.assertIn("permissions:\n  contents: read\n", RELEASE)
        self.assertEqual(RELEASE.count("permissions:"), 2)
        self.assertIn("permissions:\n      contents: write", JOBS["draft"])
        self.assertEqual(RELEASE.count(": write"), 1)
        uses = re.findall(r"^ +(?:- )?uses: (\S+)", RELEASE, re.M)
        for action in uses:
            if not action.startswith("./"):
                self.assertRegex(action, r"^actions/[\w-]+@[0-9a-f]{40}$")
        checkouts = sum(action.startswith("actions/checkout@") for action in uses)
        self.assertEqual(RELEASE.count("persist-credentials: false"), checkouts)
        self.assertNotIn("actions/checkout", JOBS["draft"])

    def test_signature_and_version_gate_the_existing_suites(self):
        job = JOBS["metadata"]
        for text in ("github.ref_name || inputs.tag", "tools/distribute.py tag",
                     "tools.test_lsp.LspTests.test_the_start_and_the_end", "tools.test_mcp.McpTests.test_a_session",
                     "if: github.event_name == 'push'", "git rev-parse --verify", "^{tag}", "git/tags/$object",
                     ".verification.verified == true", ".tag == $tag", ".object.sha == $commit"):
            self.assertIn(text, job)
        for name, file, workflow in (("linux", "ci", WORKFLOW), ("macos", "macos", MACOS_WORKFLOW),
                                     ("windows", "windows", WINDOWS_WORKFLOW)):
            self.assertIn("on:\n  workflow_call:", workflow)
            self.assertIn("needs: metadata", JOBS[name])
            self.assertIn("uses: ./.github/workflows/"+file+".yml", JOBS[name])

    def test_native_runners_test_before_upload(self):
        job = JOBS["archives"]
        self.assertEqual(re.findall(r"- runner: (\S+)\s+target: (\S+)", job), [
            ("ubuntu-24.04", "linux-x86_64"), ("ubuntu-24.04-arm", "linux-arm64"), ("ubuntu-24.04", "linux-riscv64"),
            ("macos-15", "macos-arm64"), ("windows-2025", "windows-x86_64")])
        for text in ("runs-on: ${{ matrix.runner }}", "needs: metadata", "SLOP_RELEASE_TAG: ${{ needs.metadata.outputs.tag }}",
                     "if: matrix.runner == 'ubuntu-24.04'", "lab/wasm-requirements.txt",
                     "if: matrix.target == 'linux-x86_64'\n        run: make -s check-dist-musl\n",
                     "if: matrix.target == 'linux-riscv64'", "qemu-user-static\n          make -s check-dist-riscv64\n",
                     "if: matrix.target == 'linux-arm64' || matrix.target == 'macos-arm64'\n        run: make -s check-dist\n",
                     "tools/distribute.py dist-windows\n", "tools/windows_archive_checks.py | Tee-Object -FilePath tests.log\n"):
            self.assertLess(job.index(text), job.index("uses: actions/upload-artifact@"))
        # Each step that depends on the runner says so, and the Windows ones use PowerShell.
        windows = [step for step in re.split(r"^      - ", job, flags=re.M) if "if: matrix.target == 'windows-x86_64'" in step]
        self.assertEqual([step.count("shell: pwsh") for step in windows], [1, 1, 1])
        for step in windows[:2]:
            self.assertIn("          $PSNativeCommandUseErrorActionPreference = $true\n", step)
        check_log_guard(self, job, ["windows_archive_checks.py"], 5)
        self.assertIn("name: archives-${{ matrix.target }}", job)
        self.assertIn("if-no-files-found: error", job)
        self.assertIn("check-dist-musl: dist-musl", MAKEFILE)
        self.assertIn("SLOP_DIST_MUSL=1", MAKEFILE)
        self.assertIn("check-dist-riscv64: dist-riscv64", MAKEFILE)
        self.assertIn("SLOP_DIST_MUSL=linux-riscv64", MAKEFILE)

    def test_all_checks_and_source_comparison_gate_the_draft(self):
        job = JOBS["assemble"]
        self.assertIn("needs: [metadata, linux, macos, windows, archives]", job)
        self.assertIn("fetch-depth: 0", job)
        self.assertIn("pattern: archives-*", job)
        self.assertNotIn("merge-multiple: true", job)
        self.assertIn("path: build/archives", job)
        steps = ["actions/download-artifact@", 'tools/distribute.py assemble --previous "$PREVIOUS"',
                 "sha256sum --check --strict SHA256SUMS", "sha256sum SHA256SUMS", "actions/upload-artifact@"]
        self.assertEqual([job.index(step) for step in steps], sorted(job.index(step) for step in steps))
        draft = JOBS["draft"]
        self.assertIn("needs: [metadata, assemble]", draft)
        self.assertIn("if: github.event_name == 'push' && github.ref_type == 'tag'", draft)
        self.assertIn("needs.assemble.outputs.digest", draft)
        self.assertIn("needs.metadata.outputs.object", draft)
        self.assertIn("name: release", draft)
        self.assertEqual(draft.count("sha256sum --check --strict"), 2)
        self.assertEqual(RELEASE.count("gh release "), 1)
        self.assertIn('gh release create "$GITHUB_REF_NAME"', draft)
        self.assertIn("--verify-tag --draft", draft)

    def test_draft_command_uses_only_verified_assets_and_marks_candidates(self):
        # Execute the actual final step with a local stand-in for gh.
        command = textwrap.dedent(JOBS["draft"].rsplit("run: |\n", 1)[1])
        stub = r"""
gh() {
    if [[ $1 == api ]]; then echo verified; else printf '%s\n' "$@"; fi
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            files = ["api-diff.txt", "source.tar.gz", "native.tar.gz", "windows.zip"]
            (pathlib.Path(tmp)/"SHA256SUMS").write_text("".join("0"*64+"  "+name+"\n" for name in files))
            for tag, oid in (("v0.4.0", "verified"), ("v0.4.0-rc1", "verified"), ("v0.4.0", "moved")):
                env = dict(GITHUB_REF_NAME=tag, GITHUB_REPOSITORY="owner/repo", TAG_OBJECT=oid)
                result = subprocess.run(["bash", "-euc", stub+command], cwd=tmp, env=env, text=True, capture_output=True)
                args = result.stdout.splitlines()
                if oid == "moved":
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(args)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(args[:3], ["release", "create", tag])
                    self.assertIn("--draft", args)
                    self.assertEqual("--prerelease" in args, "-rc" in tag)
                    self.assertEqual(args[-5:], ["SHA256SUMS", *files])


if __name__ == "__main__":
    unittest.main()
