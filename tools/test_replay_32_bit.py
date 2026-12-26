"""Use a 32-bit compiler to replay the saved proof that only it can check, and to compute revisions."""

import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.sources import compiler_path, compiler_source


ROOT = Path(__file__).resolve().parents[1]
ZIG = shutil.which(os.environ.get("ZIG", "zig"))


@unittest.skipUnless(ZIG and sys.platform == "linux" and platform.machine() == "x86_64",
                     "requires Zig on Linux x86-64")
class NarrowReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiler = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "slopc"
        code = subprocess.check_output([compiler_path(), "--compiler"], input=compiler_source().encode(), timeout=60)
        # Zig brings its own musl, so a static program needs no 32-bit libraries here.
        subprocess.run([ZIG, "cc", "-target", "x86-linux-musl", "-std=c11", "-O1", "-I", ROOT/"bootstrap",
                        "-pthread", "-x", "c", "-", "-lm", "-o", cls.compiler], input=code, check=True, timeout=600)
        try:
            subprocess.run([cls.compiler], input=b"", capture_output=True, timeout=10)
        except OSError as exc:
            if exc.errno != errno.ENOEXEC:
                raise
            raise unittest.SkipTest("this kernel cannot run 32-bit programs") from exc

    def test_the_reader_proof_for_32_bit_targets(self):
        env = {**os.environ, "SLOPC": str(self.compiler), "SLOP_STD_ROOT": str(ROOT)}
        ran = subprocess.run([sys.executable, "-I", "-S", ROOT/"tools/replay_proofs.py", ROOT/"apps/ts"],
                             env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual((ran.returncode, ran.stderr), (0, ""))
        self.assertEqual(ran.stdout, "Skipped positions.proof, which needs a 64-bit compiler.\n"
                                     "Skipped utf8-64.proof, which needs a 64-bit compiler.\n"
                                     "Replayed 1 saved proofs without Z3. 0 failed.\n")

    def test_revisions_use_the_same_digest(self):
        image = self.compiler.read_bytes()
        for n in range(66):
            code = b"fn main()->Unit = () //" + b"x"*n
            digest = hashlib.blake2s(b"slop-focus-v1\n")
            for item in (image, b"program", b"native", b"main", b"", b"0", code):
                digest.update(f"{len(item)}:".encode() + item)
            view = subprocess.check_output([self.compiler, "--focus", "main", "--json"], input=code, timeout=10)
            self.assertEqual(json.loads(view)["revision"], digest.hexdigest())


if __name__ == "__main__":
    unittest.main()
