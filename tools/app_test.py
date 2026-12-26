"""Compile a Slop CLI once per test class without modifying the installed tools."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path

ROOT = Path(__file__).resolve().parents[1]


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
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, *cls.cppflags, "-std=c11", "-O2", "-Ibootstrap", "-pthread",
                        "-x", "c", "-", "-lm", "-o", cls.exe],
                       cwd=ROOT, check=True, input=code, timeout=180)
