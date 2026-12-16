"""Check the core byte and decimal routines through the ordinary Slop prelude."""

import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOPC = os.environ.get("SLOPC", ROOT / "build/slopc")


class CoreLibraryTests(unittest.TestCase):
    def compile(self, source, *flags):
        return subprocess.run([SLOPC, *flags], input=source.encode(), capture_output=True, timeout=10, check=False)

    def build(self, source, *flags):
        result = self.compile(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-pthread", *flags, "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm",
                        "-o", self.exe], input=result.stdout, check=True, timeout=60)

    def invoke(self, data=b"", *args, error=None):
        result = subprocess.run([self.exe, *args], input=data, capture_output=True, timeout=10, check=False)
        if error is None:
            self.assertEqual((result.returncode, result.stderr), (0, b""))
        else:
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            self.assertEqual(result.stderr, b"Slop runtime error: " + error + b"\n")
        return result.stdout

    def test_core_source_reproduces_the_header_and_checks_edits(self):
        source = (ROOT / "std/core.slop").read_text()
        generated = self.compile(source, "--core")
        self.assertEqual((generated.returncode, generated.stderr), (0, b""))
        self.assertEqual(generated.stdout, (ROOT / "bootstrap/core.h").read_bytes())

        edited = self.compile(source.replace("empty decimal number", "missing digits"), "--core")
        self.assertEqual((edited.returncode, edited.stderr), (0, b""))
        self.assertNotEqual(edited.stdout, generated.stdout)
        bad = self.compile(source.replace("core_require(s.len!=0,", "core_require(s.len,"), "--core")
        self.assertEqual((bad.returncode, bad.stdout), (1, b""))
        self.assertIn(b"type mismatch", bad.stderr)

    def test_private_helpers_do_not_enter_the_program_namespace(self):
        for body in ('core_require(true,"")', "write_byte(core_fold_ascii(65))"):
            with self.subTest(body=body):
                result = self.compile("fn main()->Unit = " + body)
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertIn(b"unknown function", result.stderr)
        self.build("""
fn core_require()->Bytes !{} = "local"
fn core_fold_ascii()->usize !{} = 42
fn main()->Unit !{io} = {
  if ascii_eq("Az","aZ") then print_line(core_require()) else ()
  print_num(core_fold_ascii()+parse_num("1"))
}
""")
        self.assertEqual(self.invoke(), b"local\n43\n")

    def test_decimal_boundaries_and_first_failure(self):
        self.build("""
fn read(s:Bytes)->usize !{} = parse_num(s)
fn show(n:usize)->Bytes !{alloc} = number_text(n)
fn main(in s:[u8])->Unit = {
  if argc()==0 then print_num(usize_max()) else {
    let n = read(s)
    print_num(n)
    print_line(show(n))
  }
}
""")
        limit = int(self.invoke())
        values = {0, 1, limit-1, limit}
        for power in range(1, len(str(limit))):
            values.update((10**power-1, 10**power, 10**power+1))
        for value in sorted(values):
            with self.subTest(value=value):
                digits = str(value).encode()
                self.assertEqual(self.invoke(b"000" + digits, "read"), (digits + b"\n") * 2)

        self.invoke(b"", "read", error=b"empty decimal number")
        for data in (b"-1", b"+0", b" 0", b"1\n", b"0\0", b"1/", b"1:", b"\xff", b"x" + b"9"*99):
            with self.subTest(data=data):
                self.invoke(data, "read", error=b"invalid decimal number")
        for data in (str(limit+1).encode(), str(limit).encode() + b"0", b"9"*99 + b"x"):
            with self.subTest(data=data):
                self.invoke(data, "read", error=b"decimal number overflow")

    def test_unsigned_ordering_and_ascii_only_folding(self):
        self.build("""
fn classify(a b:Bytes)->u8 !{} = {
  let order = compare_bytes(a,b)
  let same = if ascii_eq(a,b) then 4 else 0
  narrow(order+same+(if is_ascii(a) then 8 else 0))
}
fn main(in s:[u8])->Unit = {
  for i in 0..s.len {
    for j in 0..s.len { write_byte(classify(s[i..i+1],s[j..j+1])) }
  }
  for i in 0..s.len+1 {
    write_byte(classify(s,s[0..i]))
    write_byte(classify(s[0..i],s))
    write_byte(classify(s[0..i],s[i..s.len]))
  }
}
""", "-DSLOP_KEEP_CHECKS")

        def classify(a, b):
            return 1 + (a > b) - (a < b) + 4 * (a.lower() == b.lower()) + 8 * a.isascii()

        for data in (b"", bytes(range(256)), b"Ab\0\x80aB\0\x80", b"Ab\0\x80aB\0\x81"):
            singles = [data[i:i+1] for i in range(len(data))]
            expected = bytearray(classify(a, b) for a in singles for b in singles)
            for i in range(len(data)+1):
                expected.extend((classify(data, data[:i]), classify(data[:i], data),
                                 classify(data[:i], data[i:])))
            self.assertEqual(self.invoke(data), expected)

    def test_reverse_search_excludes_upper_bound_and_uses_full_length_on_miss(self):
        self.build("""
fn find(s:Bytes,end:usize)->usize !{} = rfind_byte(s,end,0)
fn main(in s:[u8])->Unit = {
  if argc()>0 then print_num(find(s,s.len+1))
  else { for i in 0..s.len+1 { print_num(find(s,i)) } }
}
""")
        for data in (b"", b"\0", b"\xff\x80", b"\0abc\0\x80\0", bytes(range(256))*2):
            positions = [data.rfind(b"\0", 0, i) for i in range(len(data)+1)]
            expected = [len(data) if p == -1 else p for p in positions]
            self.assertEqual(list(map(int, self.invoke(data).splitlines())), expected)
            self.invoke(data, "bad", error=b"reverse search offset out of range")

    def test_snapshots_survive_scratch_and_keep_internal_storage_private(self):
        self.build("""
fn frame(a b:Bytes)->Bytes !{alloc} = join_bytes(a,b)
fn main(in s:[u8])->Unit !{io,alloc} = {
  let split = s.len/2
  let saved = frame(s[split..s.len],s[0..split])
  let size = number_text(saved.len)
  scratch {
    let doubled = frame(saved,saved)
    print_bytes(frame("",doubled))
  }
  print_bytes(frame(saved,""))
  print_line(size)
}
""", "-DSLOP_VEC_TRACE")
        for data in (b"", b"x", b"\xffa\0", bytes(range(256))*129):
            split = len(data)//2
            saved = data[split:] + data[:split]
            self.assertEqual(self.invoke(data), saved*3 + b"%d\n" % len(data))

    def test_allocations_require_the_effect_and_stay_off_file_workers(self):
        for call in ('join_bytes("","")', "number_text(0)"):
            for program, diagnostic in (
                (f"fn main()->usize !{{}} = {call}.len", b"missing effect"),
                (f"""fn visit(c:usize,path data:Bytes)->usize !{{alloc}} = {call}.len
fn main()->usize = sum_files(".",0,1,0,visit)""", b"unsupported operation in parallel visitor"),
            ):
                with self.subTest(program=program):
                    result = self.compile(program)
                    self.assertEqual((result.returncode, result.stdout), (1, b""))
                    self.assertIn(diagnostic, result.stderr)


if __name__ == "__main__":
    unittest.main()
