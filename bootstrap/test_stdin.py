"""Exercise stdin through both Slop-to-C compilers and the shared runtime."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap.program_test import PYTHON_COMPILER, Programs, build_c


class StdinChecks(Programs):
    def build(self, source, limit=None):
        result = self.compile(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        flags = [] if limit is None else [f"-DSLOP_STDIN_LIMIT={limit}"]
        build_c(self.exe, result.stdout, "-O0", *flags)

    def execute(self, data=None, *, stdin=None):
        return subprocess.run([self.exe], cwd=self.work, input=data, stdin=stdin,
                              capture_output=True, timeout=10)

    def check_result(self, result, stdout=b"", stderr=b"", status=0):
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stdout, stdout)
        self.assertEqual(result.stderr, stderr)

    def test_raw_bytes_and_exit_status(self):
        self.build("""
fn main(in data:[u8])->usize = {
  echo(data)
  data.len
}
fn echo(s:Bytes)->Unit = print_bytes(s)
""")
        for data in (b"", b"a\x00\xff\r\nb", bytes(range(256)) * 65 + b"!"):
            with self.subTest(length=len(data)):
                self.check_result(self.execute(data), data, status=len(data) % 256)

    def test_zero_argument_main_leaves_stdin_untouched(self):
        cases = [('Unit = print_bytes("ok")', b"ok", 0), ("usize = 513", b"", 1)]
        for body, output, status in cases:
            with self.subTest(body=body), tempfile.TemporaryFile(buffering=0) as stream:
                self.build("fn main()->" + body, limit=0)
                stream.write(b"unread")
                stream.seek(0)
                self.check_result(self.execute(stdin=stream), output, status=status)
                self.assertEqual(stream.tell(), 0)

    def test_utf8_offsets_and_stderr(self):
        self.build("""
fn main(in src:[u8])->Unit = {
  report_error(src,utf8_error(src))
  print_bytes("done")
}
""")
        valid = "\0\x7f\u0080\u07ff\u0800\ud7ff\ue000\uffff\U00010000\U0010ffff".encode()
        invalid = [b"\x80\xff", b"\xff", b"\xc0\x80", b"\xc2", b"\xe0\x9f\xbf",
                   b"\xed\xa0\x80", b"\xe2\x82!", b"\xf0\x8f\xbf\xbf", b"\xf0\x90\x80",
                   b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80"]
        for data in [b"", b"\xff", valid, *(valid + tail for tail in invalid)]:
            with self.subTest(data=data):
                try:
                    data.decode()
                    offset = len(data)
                except UnicodeDecodeError as error:
                    offset = error.start
                message = data + f" at byte {offset}\n".encode()
                self.check_result(self.execute(data), b"done", message)

    def test_input_limits(self):
        for limit in (None, 4097, 7, 0):
            with self.subTest(limit=limit):
                self.build("fn main(in src:[u8])->Unit = print_num(src.len)", limit)
                data = b"x" * (16 * 1024 * 1024 if limit is None else limit)
                self.check_result(self.execute(data), f"{len(data)}\n".encode())
                result = self.execute(data + b"x")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"input too large", result.stderr)
                self.assertIn(b"stdin_chunk", result.stderr)
                self.assertEqual(b"16 MiB" in result.stderr, limit is None)

    def test_read_error_precedes_main(self):
        self.build('fn main(in s:[u8])->usize = { print_line("started")\n0 }')
        with (self.work / "write-only").open("wb") as stream:
            result = self.execute(stdin=stream)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"input error", result.stderr)

    @unittest.skipUnless(Path("/dev/full").is_char_device(), "requires a failing output device")
    def test_buffered_output_error(self):
        for params in ("", "in src:[u8]"):
            for result, tail in (("Unit", ""), ("usize", "\n17")):
                with self.subTest(params=params, result=result), open("/dev/full", "wb") as out:
                    self.build(f'fn main({params})->{result} = {{ print_bytes("hello"){tail} }}')
                    process = subprocess.run([self.exe], input=b"", stdout=out, stderr=subprocess.PIPE, timeout=5)
                    self.assertEqual(process.returncode, 2)
                    self.assertIn(b"output error", process.stderr)

    def test_user_defined_token(self):
        self.build("""
type Token = Word(Bytes) | Eof
fn show(t:Token)->Unit = match t { Word(s) => print_bytes(s), Eof => print_bytes("end") }
fn main(in self:[u8])->Unit = show(if self.len == 0 then Eof else Word(self))
""")
        self.check_result(self.execute(b""), b"end")
        self.check_result(self.execute(b"hi\x00"), b"hi\x00")

    def test_problem_is_private_to_compiler_mode(self):
        result = self.compile("fn main()->Unit = problem()")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"unknown function", result.stderr)

    def test_rejections_emit_no_c(self):
        for source in [
            "fn main(s:Bytes)->Unit = ()",
            "fn main(s:Bytes)->usize = s.len",
            "fn main(in s:Bytes)->Unit = ()",
            "fn main(s:[u8])->Unit = ()",
            "fn main(mut s:[u8])->Unit = ()",
            "fn main(in s:[usize])->Unit = ()",
            "fn main(in s:[u8],n:usize)->Unit = ()",
            "fn main(in s t:[u8])->usize = 0",
            "fn main(in s:[u8])->Bool = true",
            'fn main(in s:[u8])->Unit = { s = "" }',
            "type Entry = main | Other",
            "type Entry = main(Bytes)",
            "fn hidden(t:Token)->Token = t\nfn main()->Unit = ()",
            "fn main()->Unit = print_bytes(0)",
            "fn main()->usize = utf8_error(true)",
            'fn main()->Unit = report_error("bad",false)',
            "fn main(in self:[u8])->Unit = print_bytes()",
            "fn main(in self:[u8])->usize = utf8_error()",
            "fn main(in self:[u8])->Unit = report_error(0)",
        ]:
            with self.subTest(source=source):
                result = self.compile(source)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertRegex(result.stderr, rb"^(syntax|compile) \d+ \d+ .+")


class NativeStdinTests(StdinChecks, unittest.TestCase):
    pass


class PythonStdinTests(StdinChecks, unittest.TestCase):
    compiler = PYTHON_COMPILER


if __name__ == "__main__":
    unittest.main()
