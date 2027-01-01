"""Run the program that tests Windows services here too, so both systems give the same answers."""

from pathlib import Path
import subprocess
import sys
import unittest

from bootstrap.program_test import ROOT, Programs, build_c


class RuntimeTests(Programs, unittest.TestCase):
    # The program finds itself through /proc, which only Linux has.
    if sys.platform == "linux":
        def test_commands_pools_and_files(self):
            code = subprocess.run([*self.compiler, "--root", ROOT, "--file", ROOT / "tools/windows_runtime.slop", "--no-verify"],
                                  capture_output=True, timeout=30)
            self.assertEqual((code.returncode, code.stderr), (0, b""))
            build_c(self.exe, code.stdout)
            for args in (["commands", "."], ["pool"], ["files", "."]):
                with self.subTest(mode=args[0]):
                    result = subprocess.run([self.exe, *args], cwd=self.work, input=b"hello", capture_output=True, timeout=60)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"ok\n", b""))
            # A directory from make_dir belongs to this user alone.
            self.assertEqual((self.work / "é dir").stat().st_mode & 0o777, 0o700)

    def test_an_app_sees_absolute_names_and_backslashes_literally(self):
        source = '''use apps.common.paths.{absolute,portable,on_windows}
fn main()->Unit = {
  print_line(portable("a\\\\b"))
  print_line(if absolute("/a") && !absolute("a") && !absolute("C:/a") && !on_windows() then "ok" else "bad")
}
'''
        # Modules of the apps are only visible to a file below the same root.
        code = subprocess.run([*self.compiler, "--root", ROOT, "--file", ROOT / "apps/sfd.slop", "--overlay-stdin", "--no-verify"],
                              input=source.encode(), capture_output=True, timeout=30)
        self.assertEqual((code.returncode, code.stderr), (0, b""))
        build_c(self.exe, code.stdout)
        result = subprocess.run([self.exe], capture_output=True, timeout=30)
        self.assertEqual(result.stdout, b"a\\b\nok\n")


if __name__ == "__main__":
    unittest.main()
