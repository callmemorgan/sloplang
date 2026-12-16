"""Exercise the generic standard library through ordinary file imports."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_file_input import ROOT, build_c


class GenericLibraryChecks:
    def compile(self, source):
        command = [*self.compiler, "--root", ROOT, "--file", ROOT / "examples/generics.slop"]
        if source is not None:
            command.append("--overlay-stdin")
        return subprocess.run(command, input=b"" if source is None else source.encode(),
                              capture_output=True, timeout=10)

    def build(self, source=None):
        result = self.compile(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        build_c(exe, result.stdout)
        return exe

    def test_nested_options_and_mixed_pairs(self):
        exe = self.build("""
use std.option.{Option,is_some,is_none,unwrap_or,flatten}
use std.pair.{Pair,swap}

fn show(nested:Option[Option[Pair[usize,Bytes]]])->Unit !{io} = {
  let value = flatten(nested)
  if is_some(value) then print_bytes("+") else ()
  if is_none(value) then print_bytes("-") else ()
  let row = swap(unwrap_or(value,Pair(0,"missing")))
  print_bytes(row.first)
  print_num(row.second)
}

fn main()->Unit = {
  show(Some(Some(swap(Pair("row",3)))))
  show(Some(None))
  show(None)
  let empty = if true then None else Some(3)
  let fallback = unwrap_or(None,7)
  print_num(unwrap_or(empty,fallback))
  let byte = unwrap_or(Some(3),narrow(7))
  print_num(widen(byte))
  print_num(unwrap_or[usize](Some(0),7))
  print_line(unwrap_or[Bytes](None,"fallback"))
}
""")
        result = subprocess.run([exe], input=b"", capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(result.stdout, b"+row3\n-missing0\n-missing0\n7\n3\n0\nfallback\n")

    def test_map_infers_the_provider_signature_and_skips_none(self):
        exe = self.build("""
use std.option.{Option,Transform,map,unwrap_or}

fn first(text:Bytes)->u8 !{} = text[0]
fn size(text:Bytes)->usize !{} = text.len
fn byte(text:Option[Bytes],convert:Transform[Bytes,u8])->u8 !{} =
  unwrap_or(map(text,convert),0)

fn main()->Unit !{io} = {
  print_num(widen(byte(Some("A"),first)))
  print_num(widen(byte(None,first)))
  let inferred = unwrap_or(map(None,first),255)
  print_num(widen(inferred))
  let absent = map(None,first)
  print_num(widen(unwrap_or(absent,7)))
  let count = map(Some("abc"),size)
  print_num(unwrap_or(count,99))
}
""")
        result = subprocess.run([exe], input=b"", capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(result.stdout, b"65\n0\n255\n7\n3\n")

    def test_map_rejects_effectful_provider_even_for_none(self):
        result = self.compile("""
use std.option.{Option,map}
fn noisy(text:Bytes)->usize = {
  print_line(text)
  text.len
}
fn main()->Unit = { let value = map[Bytes,usize](None,noisy) }
""")
        self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
        self.assertIn(b"callback exceeds effect bound", result.stderr)

    def test_convert_errors_before_propagation_and_chain_successes(self):
        exe = self.build("""
use std.result.{map_ok,map_error,and_then}
type FileError = {path:Bytes}
fn load(ready:Bool)->Result[Bytes,FileError] !{} =
 if ready then Ok("cab") else Err(FileError("missing"))
fn path(error:FileError)->Bytes !{} = error.path
fn size(data:Bytes)->usize !{} = data.len
fn bump(n:usize)->Result[usize,Bytes] !{} = if n>0 then Ok(n+1) else Err("empty")
fn count(ready:Bool)->Result[usize,Bytes] !{} = {
 let data = map_error(load(ready),path)?
 let measured = map_ok[Bytes,usize,Bytes](Ok(data),size)
 and_then(measured,bump)
}
fn show(ready:Bool)->Unit = match count(ready) {
 Ok(n) => print_num(n),
 Err(msg) => print_line(msg)
}
fn main()->Unit = {
 show(true)
 show(false)
}
""")
        self.assertEqual(subprocess.check_output([exe], timeout=5), b"4\nmissing\n")

    def test_lookup_distinguishes_missing_and_empty(self):
        exe = self.build()
        for data, expected in [
            (b"", b"80\n"),
            (b"port\nportal=4\nPort=5", b"80\n"),
            (b"port=\nport=9", b"\n"),
            (b"host=local\r\nport=42\r\nport=9", b"42\n"),
            (b"port=a=b\0\xff", b"a=b\0\xff\n"),
        ]:
            with self.subTest(data=data):
                result = subprocess.run([exe, "port", "80"], input=data, capture_output=True, timeout=5)
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertEqual(result.stdout, expected)
        result = subprocess.run([exe, "port"], input=b"", capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertIn(b"usage:", result.stderr)


class NativeGenericLibraryTests(GenericLibraryChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]


class PythonGenericLibraryTests(GenericLibraryChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


if __name__ == "__main__":
    unittest.main()
