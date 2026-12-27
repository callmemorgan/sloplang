"""Compile a Slop CLI for a test class without modifying the installed tools. Classes with the same code and flags share a build."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path

ROOT = Path(__file__).resolve().parents[1]
BUILDS = tempfile.TemporaryDirectory()
BUILT = {}


class AppTests(unittest.TestCase):
    cppflags = ()

    @classmethod
    def translate(cls, compiler, source):
        return subprocess.check_output([compiler, "--no-verify", "--root", ROOT, "--file", source], cwd=ROOT, timeout=120)

    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / ("s" + cls.name)
        source = ROOT / "apps" / (cls.exe.name + ".slop")
        code = cls.translate(compiler_path(), source)
        command = [*shlex.split(os.environ.get("CC", "cc")), *cls.cppflags, "-std=c11", "-O2", "-Ibootstrap", "-pthread",
                   "-x", "c", "-", "-lm", "-o"]
        key = *command, code
        if key not in BUILT:
            exe = Path(BUILDS.name) / str(len(BUILT))
            subprocess.run([*command, exe], cwd=ROOT, check=True, input=code, timeout=180)
            BUILT[key] = exe
        shutil.copy(BUILT[key], cls.exe)
