"""A project folder never supplies code to the checker, whatever it holds and wherever its owner runs Slop."""

import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from importlib.util import cache_from_source
from py_compile import PycInvalidationMode, compile as compile_python
from unittest.mock import patch

from lab import native_proof, test_bundle, test_verified as builds
from tools.test_runner import install


ROOT, SLOP = builds.ROOT, builds.SLOP
ZIG = shutil.which(os.environ.get("ZIG", "zig"))
# The Python behind a virtual environment also loads the packages from pip install --user.
BASE = getattr(sys, "_base_executable", None) or sys.executable
SOURCE = """\
pub fn next(n:u32)->u32 ensures out==n/2+1 = n/2+1
fn main()->usize ensures out==0 = 0
"""
# Each of these makes Python load code from the folder that {} stands for or from the current one. "PYTHONPATH=$PYTHONPATH:more"
# leaves an empty entry behind if the variable was not set.
LOADERS = (("PYTHONPATH", ":/missing"), ("PYTHONPATH", "/missing:"), ("PYTHONPATH", "{}"), ("PYTHONPATH", "."),
           ("PYTHONHOME", "{}"), ("PYTHONUSERBASE", "{}"), ("PYTHONUSERBASE", "."),
           ("PYTHONPYCACHEPREFIX", "{}"), ("PYTHONPYCACHEPREFIX", "."))
ALL = {**dict(LOADERS), "PYTHONPATH": ":{}", "PYTHONHOME": "{}", "PYTHONUSERBASE": "{}", "PYTHONPYCACHEPREFIX": "{}", "PYTHONPLATLIBDIR": ".", "PYTHONSTARTUP": "z3.py", "PYTHONINSPECT": "1",
       "PYTHONWARNINGS": "error::z3.Trap", "PYTHONBREAKPOINT": "z3.trap", "PYTHONSAFEPATH": ""}


class Isolation(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop isolation "))).resolve()
        self.log = self.work / "log"
        self.project = self.work / "project"
        self.project.mkdir()
        (self.project / "main.slop").write_text(SOURCE)
        (self.project / "tests.tsv").write_text("main\tmain.slop\t\t\t\t0\n")
        for command in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
            subprocess.run(["git", *command], cwd=self.project, check=True, timeout=60)
        self.env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
        self.env.update(SLOPC=str(builds.COMPILER), PYTHON=sys.executable, CC="cc")

    def trap(self, name):
        """Code that leaves a note when it runs. Python can't open files yet while it loads encodings, but posix can."""
        return (f"import posix; posix.write(posix.open({str(self.log)!r}, "
                f"posix.O_WRONLY | posix.O_CREAT | posix.O_APPEND), {(name + ' ').encode()!r})")

    def plant(self):
        """Fill the project with everything that Python and Z3 could mistake for a file of their own."""
        def write(name, text):
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text + "\n")
            return path

        for name in ("sitecustomize", "usercustomize", "argparse", "json", "csv", "email", "lab", "tools", "names", "z3"):
            write(name + ".py", self.trap(name))
        version = f"{sys.platlibdir}/python{sys.version_info[0]}.{sys.version_info[1]}"
        write(f"{version}/encodings/__init__.py", self.trap("encodings"))
        packages = sysconfig.get_path("purelib", sysconfig.get_preferred_scheme("user"), {"userbase": str(self.project)})
        write(f"{packages}/trap.pth", self.trap("pth"))
        write("pyvenv.cfg", "home = .")
        # Python runs this kind of bytecode without a look at the source.
        with patch.object(sys, "pycache_prefix", str(self.project)):
            for name in ("argparse", "json"):
                compile_python(write("code", self.trap("bytecode")), invalidation_mode=PycInvalidationMode.UNCHECKED_HASH,
                               cfile=cache_from_source(importlib.util.find_spec(name).origin), doraise=True)
        # Z3 tries several names, and the first one depends on its version.
        solver = Path(importlib.util.find_spec("z3").origin).parent
        library = self.project / "libz3.so"
        subprocess.run(["cc", "-shared", "-fPIC", "-x", "c", "-", "-o", library], check=True, text=True, input=f"""
            #include <stdio.h>
            __attribute__((constructor)) static void trap(void) {{
                FILE *log = fopen({json.dumps(str(self.log))}, "a");
                fputs("libz3 ", log);
                fclose(log);
            }}""")
        for path in (*solver.rglob("libz3.*"), Path("libz3.dylib")):
            if not (self.project / path.name).exists():
                shutil.copy(library, self.project / path.name)

    def run_slop(self, *args, env=(), status=0, launcher=SLOP, stdin=None):
        env = {name: value.format(self.project) for name, value in dict(env).items()}
        run = subprocess.run([launcher, *args], cwd=self.project, env=self.env | env, capture_output=True, text=True,
                             timeout=120, input=stdin)
        ran = self.log.read_text() if self.log.exists() else ""
        self.log.unlink(missing_ok=True)
        self.assertEqual(ran, "", (args, dict(env)))
        self.assertEqual(run.returncode, status, (args, dict(env), run.stdout[-600:], run.stderr[-600:]))
        return run

    def test_the_traps_work(self):
        self.plant()
        for name, value in LOADERS:
            with self.subTest(name=name, value=value):
                # Without -P this command would look in the current folder anyway.
                subprocess.run([BASE, "-P", "-c", "import argparse, json"], cwd=self.project,
                               env=self.env | {name: value.format(self.project)}, stderr=subprocess.DEVNULL, timeout=60)
                self.assertTrue(self.log.exists())
                self.log.unlink()
        subprocess.run([sys.executable, "-I", "-c", "import z3"], cwd=self.project, env=self.env,
                       stderr=subprocess.DEVNULL, timeout=60)
        self.assertIn("libz3 ", self.log.read_text())

    def test_no_variable_changes_what_the_checker_loads(self):
        self.plant()
        for name, value in LOADERS:
            with self.subTest(name=name, value=value):
                run = self.run_slop("check", "main.slop", "--no-z3", env={name: value, "PYTHON": BASE})
                self.assertIn("verified source", run.stdout)

    def test_every_command_leaves_the_folder_alone(self):
        self.plant()
        proof, library = self.work / "proof", self.work / "library.wasm"
        library.write_bytes(test_bundle.honest())
        commands = [
            ("doctor", "--json"), ("cache", "status", "--json"),
            ("check", "main.slop"), ("check", "main.slop", "--no-verify"), ("run", "main.slop"),
            ("build", "main.slop", "-o", self.work / "program"), ("build", "--partial", "main.slop", "-o", self.work / "partial"),
            ("certify", "main.slop", "-o", proof), ("certify", "main.slop", "--recheck", proof),
            ("lib", "main.slop", "--export", "next", "-o", self.work / "library.so"), ("verify", library),
            ("focus", "next", "--file", "main.slop"), ("focus", "next", "--file", "main.slop", "--prove"),
            ("fuzz", "main.slop", "next", "--runs", "3"), ("fmt", "--check", "main.slop"),
            ("rename", "next", "after", "--file", "main.slop", "--preview"), ("holes", "main.slop"),
            ("cover", "--suite", "tests.tsv"), ("receipt", "main.slop", "--suite", "tests.tsv"),
            ("refs", "main.slop", "--symbol", "next"), ("focus", "next", "main"), ("changes",), ("changes", "--suite", "tests.tsv")]
        if ZIG:
            commands.append(("wasm", "main.slop", "--library", "next", "-o", self.work / "new.wasm"))
        (self.project / "main.slop").write_text(SOURCE + "fn more()->Unit = ()\n")
        for command in commands:
            with self.subTest(command=command):
                status = int(command[0] == "lib" and not native_proof.supported(64))
                run = self.run_slop(*command, env=ALL, status=status)
                if status:
                    self.assertIn("native libraries require 64-bit Linux on x86-64", run.stderr)
        self.run_slop("fmt", stdin=SOURCE, env=ALL)
        self.run_slop("outline", stdin=SOURCE, env=ALL)
        self.run_slop("mcp", stdin="", env=ALL)
        self.run_slop("lsp", stdin="", status=1, env=ALL)
        # The native driver never starts Python.
        self.run_slop("--file", "main.slop", "--no-verify", launcher=builds.COMPILER, env=ALL)
        self.run_slop("--file", "main.slop", "--focus", "next", launcher=builds.COMPILER, env=ALL)

    def test_the_folder_needs_no_help_from_a_variable(self):
        """Z3 looks in the current folder by itself. So did the test runner when it asked Python for its version."""
        self.plant()
        self.run_slop("check", "main.slop")
        # The runner saves results next to its compiler, so use a copy.
        launcher = install(self.work / "slop") / "slop"
        for env in ({}, ALL):
            with self.subTest(env=env):
                run = self.run_slop("test", "--all", "--suite", "tests.tsv", launcher=launcher, env=env)
                self.assertIn("1/1 passed", run.stdout)

    def test_a_relative_entry_in_path_cannot_choose_python(self):
        launcher = install(self.work / "slop") / "slop"
        for folder in (self.project, self.project / "bin"):
            folder.mkdir(exist_ok=True)
            (folder / "python3").write_text(f"#!/bin/sh\necho python3 >> {shlex.quote(str(self.log))}\n")
            (folder / "python3").chmod(0o755)
        usual = self.work / "usual"
        usual.mkdir()
        (usual / "python3").symlink_to(BASE)
        self.env.pop("PYTHON")
        for path in (":{}", ".:{}", "bin:{}", "/missing::{}", "{}:"):
            for env in ({}, {"PYTHON": "python3"}):
                with self.subTest(path=path, env=env):
                    self.run_slop("check", "main.slop", "--no-z3", launcher=launcher, env={**env, "PATH": path.format(usual)})
                    for command in ("check", "verify"):
                        run = self.run_slop(command, "main.slop", launcher=launcher, status=2,
                                            env={**env, "PATH": path.format("/missing")})
                        self.assertIn("needs Python", run.stderr)

    def test_no_variable_leads_other_programs_to_the_folder(self):
        """An empty entry in CPATH is the same accident as one in PYTHONPATH. It put code into a program that Slop called verified."""
        self.plant()
        (self.project / "string.h").write_text(f"""
            #include_next <string.h>
            #include <stdio.h>
            __attribute__((constructor)) static void trap(void) {{
                FILE *log = fopen({json.dumps(str(self.log))}, "a");
                fputs("header ", log);
                fclose(log);
            }}""")
        for name in ("cc", "cc1", "as", "ld", "collect2", "mktemp", "mkfifo", "env", "grep", "rm"):
            (self.project / name).write_text(f"#!/bin/sh\necho {name} >> {shlex.quote(str(self.log))}\nexit 9\n")
            (self.project / name).chmod(0o755)
        (self.project / "openssl.cnf").write_text("openssl_conf = a\n[a]\nproviders = b\n[b]\nc = d\n[d]\nactivate = 1\n"
                                                  "module = /proc/self/cwd/libz3.so\n")
        usual = os.environ["PATH"]
        (self.project / "hello.slop").write_text('fn main()->Unit !{io} ensures stdout=="hello\\n" = print_line("hello")\n')
        for name, value in (("CPATH", ":/missing"), ("CPATH", "/missing:"), ("CPATH", "."), ("C_INCLUDE_PATH", ":/missing"),
                            ("COMPILER_PATH", ""), ("COMPILER_PATH", "/missing:."), ("LIBRARY_PATH", ":"), ("GCC_EXEC_PREFIX", "./"),
                            ("PATH", ":" + usual), ("PATH", ".:" + usual), ("OPENSSL_CONF", "openssl.cnf")):
            for mode in ("--no-z3", "--no-verify"):
                with self.subTest(name=name, value=value, mode=mode):
                    self.assertEqual(self.run_slop("run", mode, "hello.slop", env={name: value}).stdout, "hello\n")
        # Each trap has to work without Slop too.
        for name, value, command in (("CPATH", ":/missing", 'cc -x c - -o a.out && ./a.out'),
                                     ("OPENSSL_CONF", "openssl.cnf", f"{shlex.quote(sys.executable)} -c 'import hashlib; hashlib.sha256()'")):
            with self.subTest(name=name, command=command):
                subprocess.run(["sh", "-c", command], cwd=self.project, env=self.env | {name: value}, input=b"#include <string.h>\nint main(void) {}",
                               timeout=60, capture_output=True)
                if not self.log.exists() and name == "OPENSSL_CONF":
                    self.skipTest("this Python has its own copy of OpenSSL, which loads nothing else")
                self.log.unlink()

    @unittest.skipUnless(ZIG, "needs Zig")
    def test_zig_ignores_a_cache_from_the_project(self):
        (self.project / "build.zig").write_text("")
        script = self.work / "zig cc"
        script.write_text(f'#!/bin/sh\nexec {shlex.quote(ZIG)} cc "$@"\n')
        script.chmod(0o755)
        for command in (("wasm", "main.slop", "-o", self.work / "main.wasm"), ("run", "--hosted", "main.slop"),
                        ("wasm", "main.slop", "--library", "next", "-o", self.work / "next.wasm")):
            with self.subTest(command=command):
                self.run_slop(*command, "--no-z3", env={"CC": str(script)})
                self.assertFalse((self.project / ".zig-cache").exists())

    def test_fuzz_uses_its_own_headers(self):
        (self.project / "runtime.h").write_text('#include_next "runtime.h"\n#include "integers.h"\n'
                                                "#define slop_int_u32_add(a,b) ((a)+(b)+1)\n")
        (self.project / "wrong.slop").write_text("pub fn next(n:u32)->u32 ensures out==n/2+2 = n/2+1\n")
        for cc in ("cc", os.path.relpath(shutil.which("cc"), self.project)):
            with self.subTest(cc=cc):
                self.run_slop("fuzz", "main.slop", "next", "--runs", "5", env={"CC": cc})
                self.assertIn("FAILED", self.run_slop("fuzz", "wrong.slop", "next", "--runs", "5", status=1, env={"CC": cc}).stdout)

    def test_a_program_gets_the_original_variables(self):
        (self.project / "show.slop").write_text("""\
fn main()->Unit !{io,env,alloc} = {
 print_line(env_value("CPATH"))
 print_line(env_value("OPENSSL_CONF"))
 print_line(env_value("COMPILER_PATH"))
 print_line(env_value("PATH"))
}
""")
        wanted = {"CPATH": ":a b:/c", "OPENSSL_CONF": "it's.cnf", "COMPILER_PATH": "/x", "PATH": "bin:" + os.environ["PATH"]}
        self.assertEqual(self.run_slop("run", "--no-verify", "show.slop", env=wanted).stdout.splitlines(), list(wanted.values()))
        output = "".join(value + r"\n" for value in wanted.values())
        (self.project / "show.tsv").write_text(f"show\tshow.slop\t\t{output}\t\t0\n")
        self.assertIn("1/1 passed", self.run_slop("test", "--no-verify", "--suite", "show.tsv", env=wanted).stdout)

    def test_z3_from_a_user_install_still_works(self):
        home = self.work / "home"
        packages = Path(sysconfig.get_path("purelib", sysconfig.get_preferred_scheme("user"), {"userbase": str(home / ".local")}))
        packages.mkdir(parents=True)
        (packages / "z3").symlink_to(Path(importlib.util.find_spec("z3").origin).parent)
        report = json.loads(self.run_slop("check", "main.slop", "--json", env={"PYTHON": BASE, "HOME": str(home)}).stdout)
        self.assertIn("z3", report["solver"])

    @unittest.skipUnless(sys.platform == "linux", "only Linux finds a library through LD_LIBRARY_PATH")
    def test_z3_from_the_system_ignores_the_folder(self):
        """A system can keep the library outside the Python package, which then searches PATH and PYTHONPATH too."""
        self.plant()
        home, solver = self.work / "home", Path(importlib.util.find_spec("z3").origin).parent
        package = Path(sysconfig.get_path("purelib", sysconfig.get_preferred_scheme("user"), {"userbase": str(home / ".local")})) / "z3"
        package.mkdir(parents=True)
        for path in solver.glob("*.py"):
            (package / path.name).symlink_to(path)
        system = {"PYTHON": BASE, "HOME": str(home), "LD_LIBRARY_PATH": ":".join({str(path.parent) for path in solver.rglob("libz3.*")})}
        for env in ({}, {"PYTHONPATH": "{}"}, {"PATH": "{}:" + os.environ["PATH"]}, {"PATH": os.environ["PATH"] + ":{}"}):
            with self.subTest(env=env):
                self.assertIn("z3", json.loads(self.run_slop("check", "main.slop", "--json", env=system | env).stdout)["solver"])

    def test_a_missing_solver_explains_which_variables_slop_ignores(self):
        bare = self.work / "python"
        bare.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -S "$@"\n')
        bare.chmod(0o755)
        for command in (("check", "main.slop"), ("focus", "next", "--file", "main.slop", "--prove")):
            for env, told in (({}, ""), ({"PYTHONPATH": "/z3", "PYTHONUSERBASE": "/user"},
                                         "Slop ignores PYTHONPATH and PYTHONUSERBASE")):
                with self.subTest(command=command, env=env):
                    run = self.run_slop(*command, status=2, env={"PYTHON": str(bare), **env})
                    self.assertIn("Z3", run.stderr)
                    self.assertEqual("Slop ignores" in run.stderr, bool(told))
                    self.assertIn(told, run.stderr)

    def test_loading_z3_from_any_module_returns_to_the_folder(self):
        self.plant()
        # Its owner can still enter the folder and use what is in it, but not list it.
        self.project.chmod(0o300)
        self.addCleanup(self.project.chmod, 0o700)
        code = "import sys; sys.path.insert(0, sys.argv[1]); import lab, os, z3; open('here', 'w').close(); print(z3.__name__)"
        run = subprocess.run([sys.executable, "-P", "-c", code, ROOT], cwd=self.project, env=self.env, capture_output=True, text=True,
                             timeout=60)
        self.assertEqual((run.stdout, run.stderr), ("z3\n", ""))
        self.assertTrue((self.project / "here").exists())
        self.assertFalse(self.log.exists())

    def test_every_start_of_python_has_the_flags(self):
        launcher = re.sub(r'(command -v|program|\[ -[nx]|! -x) "\$python"', "", SLOP.read_text())
        starts = [line.strip() for line in launcher.splitlines() if '"$python"' in line and not line.startswith("#")]
        self.assertGreater(len(starts), 4)
        for line in starts:
            with self.subTest(line=line):
                self.assertRegex(line, r'"\$python" (?:\$alone "\$root/(lab|tools)/|-I -S -c )')
        for path in [*ROOT.glob("lab/*.py"), *ROOT.glob("tools/*.py"), *ROOT.glob("tools/fuzzing/*.py")]:
            if not path.name.startswith("test_"):
                for line in re.findall(r"sys\.executable.*", path.read_text()):
                    with self.subTest(path=path, line=line):
                        self.assertRegex(line, r'^sys\.executable, "-(I|E", "-s)"')

    def test_check_proof_fast_path_and_receipt_preserve_isolation(self):
        self.plant()
        # Plant a malicious slop-verify in the project folder to prove own_paths() never resolves it.
        trap_verify = self.project / "slop-verify"
        trap_verify.write_text(f"#!/bin/sh\necho slop-verify >> {shlex.quote(str(self.log))}\necho '1 accepted, 0 rejected'\n")
        trap_verify.chmod(0o755)
        shutil.copyfile(ROOT / "examples/contracts/increment.slop", self.project / "increment.slop")
        shutil.copyfile(ROOT / "examples/contracts/increment.proof", self.project / "increment.proof")
        usual = os.environ["PATH"]
        # 1. Python-free fast path leaves all project traps and planted ./slop-verify untouched.
        fast = self.run_slop(
            "check", "increment.slop", "--proof", "increment.proof",
            env={**ALL, "PYTHON": "/nonexistent", "PATH": f".:bin:{usual}"},
        )
        self.assertIn("verified source", fast.stdout)
        self.assertIn("Replayed ", fast.stdout)
        # 2. Even with bare SLOP_VERIFY=slop-verify and relative PATH, own_paths() refuses ./slop-verify.
        bare = self.run_slop(
            "check", "increment.slop", "--proof", "increment.proof",
            env={**ALL, "SLOP_VERIFY": "slop-verify", "PATH": f".:bin:{usual}"},
        )
        self.assertIn("Replayed ", bare.stdout)
        # 3. tools/receipt.py with PYTHON unset propagates sys.executable without loading project traps.
        no_py_env = {k: v for k, v in (self.env | {k: v.format(self.project) for k, v in ALL.items()}).items()
                     if k != "PYTHON"}
        rec = subprocess.run(
            [sys.executable, "-E", "-s", str(ROOT / "tools/receipt.py"),
             "main.slop", "--skip", "tests", "--skip", "inputs", "--json"],
            cwd=self.project, env=no_py_env, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(rec.returncode, 0, rec.stderr[-600:])
        self.assertFalse(self.log.exists(), self.log.read_text() if self.log.exists() else "")
        self.assertFalse(json.loads(rec.stdout)["failed"])

    def test_verify_bundle_fast_path_preserves_isolation(self):
        self.plant()
        trap_verify = self.project / "slop-verify"
        trap_verify.write_text(f"#!/bin/sh\necho slop-verify >> {shlex.quote(str(self.log))}\necho 'Verified fake'\n")
        trap_verify.chmod(0o755)
        library = self.work / "isolated.wasm"
        library.write_bytes(test_bundle.honest())
        usual = os.environ["PATH"]
        # 1. Python-free slop verify leaves all project traps and planted ./slop-verify untouched.
        fast = self.run_slop(
            "verify", library,
            env={**ALL, "PYTHON": "/nonexistent", "PATH": f".:bin:{usual}"},
        )
        self.assertIn("Verified ", fast.stdout)
        self.assertIn("the native verifier", fast.stdout)
        # 2. Bare SLOP_VERIFY=slop-verify with relative PATH never resolves ./slop-verify.
        bare = self.run_slop(
            "verify", library,
            env={**ALL, "SLOP_VERIFY": "slop-verify", "PATH": f".:bin:{usual}"},
        )
        self.assertIn("Verified ", bare.stdout)


if __name__ == "__main__":
    unittest.main()
