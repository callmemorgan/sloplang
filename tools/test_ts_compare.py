"""A comparison needs complete hash batches, including through a slow pipe."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.ts import compare


class ComparisonTests(unittest.TestCase):
    def read(self, text, *, merged=False, status=0):
        result = subprocess.CompletedProcess(["tool"], status, text, "failed to read")
        with patch.object(subprocess, "run", return_value=result):
            return compare.hashes(["tool"], ["file with spaces.ts", "next.tsx"], merged=merged)

    def test_every_file_is_required_exactly_once(self):
        first, second = "0 1 2 file with spaces.ts\n", "3 4 4294967295 next.tsx\n"
        rows = self.read(second + first)
        self.assertEqual(rows["next.tsx"], ("3", "4", "4294967295"))
        self.assertEqual(rows["file with spaces.ts"], ("0", "1", "2"))
        with self.assertRaisesRegex(SystemExit, "1 of 2 rows"):
            self.read(first)
        for invalid in ("", first + first, first + second + second, first + second[:-1],
                        first + "3 4 5 other.tsx\n", first + "missing next.tsx\n",
                        first + "3 4 4294967296 next.tsx\n"):
            with self.subTest(output=invalid), self.assertRaises(SystemExit):
                self.read(invalid)
        with self.assertRaisesRegex(SystemExit, "failed to read"):
            self.read(first + second, status=1)

    def test_only_the_reference_binder_can_omit_a_symbol_hash(self):
        base = "1 2 3 file with spaces.ts\n"
        dash = base + "0 - 0 next.tsx\n"
        with self.assertRaises(SystemExit):
            self.read(dash)
        values = self.read(dash, merged=True)["next.tsx"]
        self.assertTrue(compare.agree(("0", "7", "0"), values))
        self.assertFalse(compare.agree(("1", "7", "0"), values))
        self.assertFalse(compare.agree(("0", "7", "1"), values))
        for other in ("0 0 -", "- 0 0", "0 x 0"):
            with self.assertRaises(SystemExit):
                self.read(base + other + " next.tsx\n", merged=True)

    @unittest.skipUnless(shutil.which("node") and sys.platform == "linux", "needs Node and Linux pipe sizing")
    def test_oracle_drains_stdout_before_exiting(self):
        # Run the real writer against a tiny offline stand-in for the TS API.
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root/"dist/api/sync").mkdir(parents=True)
        (root/"dist/enums").mkdir()
        (root/"package.json").write_text('{"type":"module"}')
        (root/"dist/enums/syntaxKind.enum.js").write_text("export const SyntaxKind={}")
        (root/"dist/api/sync/api.js").write_text("""
const program = {
 getSyntacticDiagnostics() { return [] },
 getSourceFile() { return {kind:1, pos:0, end:0, flags:0, forEachChild() {}} }
}
export class API {
 createSnapshot() { return {getProject() { return {program} }} }
 close() {}
}
""")
        source = root/"empty file.ts"
        source.write_bytes(b"")
        names = root/"files"
        names.write_text(f"{source}\n" * 1024)
        command = ["node", compare.ORACLE, "hash", names, "0", "1", root]
        with subprocess.Popen(command, env=dict(os.environ, TS_API=str(root)), pipesize=4096,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            # Hold the reader back so that a forced exit would drop buffered writes.
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
            try:
                data, errors = process.communicate(timeout=10)
            finally:
                if process.poll() is None:
                    process.kill()
        self.assertEqual(process.returncode, 0, errors[:400])
        self.assertEqual(len(data.splitlines()), 1024)
        self.assertEqual(data.count(bytes(source) + b"\n"), 1024)
