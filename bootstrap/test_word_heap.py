"""word_heap: one array of words for a program, at a known address when the build allows it."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.program_test import STRICT, build_c
from bootstrap.sources import compiler_path

WORDS = 1 << 20
FIXED = (f"-DSLOP_HEAP_WORDS={WORDS}", "-fPIE") + (() if sys.platform == "darwin" else ("-pie",))
WALK = """
type G = {h:WordHeap}
fn put(self:G,i v:usize)->Unit = heap_set(self.h,i,v)
fn total(self:G)->usize = {
  let mut sum=0
  for i in 0..heap_len(self.h) { sum=sum+heap_get(self.h,i) }
  sum
}
fn main()->Unit = {
  let g=G(word_heap(1048576))
  print_num(total(g))
  put(g,0,1)
  put(g,1048575,41)
  print_num(total(g))
  print_num(heap_get(g.h,parse_num(arg(0))))
}
"""
COPIES = """
type State={h:WordHeap}
fn work(s:State,i:usize)->Bytes = {
  heap_set(s.h,7,heap_get(s.h,7)+i)
  number_text(heap_get(s.h,7))
}
fn main()->Unit = {
  let h=word_heap(1048576)
  heap_set(h,7,40)
  let dst=buffer()
  let ends=words(0)
  print_num(if run_copies(3,dst,ends,State(h),work) then 1 else 0)
  print_bytes(buf_bytes(dst))
  print_line("")
  print_num(heap_get(h,7))
}
"""


class WordHeapTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compile(self, source):
        return subprocess.run([compiler_path()], cwd=self.work, input=source.encode(), capture_output=True, timeout=30)

    def native(self, source, *flags):
        made = self.compile(source)
        self.assertEqual((made.returncode, made.stderr), (0, b""))
        exe = self.work / "program"
        build_c(exe, made.stdout, *STRICT, *flags)
        return exe

    def run_tool(self, exe, *args):
        done = subprocess.run([exe, *args], cwd=self.work, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        return done.returncode, done.stdout, done.stderr

    def test_both_layouts_start_empty_and_check_every_index(self):
        for flags in ((), FIXED):
            with self.subTest(flags=flags):
                exe = self.native(WALK, *flags)
                self.assertEqual(self.run_tool(exe, "1048575"), (0, "0\n42\n41\n", ""))
                for index in ("1048576", str(1 << 61), str((1 << 64)-1)):
                    self.assertEqual(self.run_tool(exe, index),
                                     (2, "0\n42\n", "Slop runtime error: word index out of range\n"))

    def test_a_program_has_one_heap(self):
        for flags in ((), FIXED):
            with self.subTest(flags=flags):
                exe = self.native("fn main()->Unit = {\n  let a=word_heap(1048576)\n  let b=word_heap(1048576)\n"
                                  "  print_num(heap_len(a)+heap_len(b))\n}\n", *flags)
                self.assertEqual(self.run_tool(exe), (2, "", "Slop runtime error: a program can have only one word heap\n"))

    def test_an_empty_heap_has_no_words(self):
        exe = self.native("fn main()->Unit = {\n  let h=word_heap(0)\n  print_num(heap_len(h))\n  print_num(heap_get(h,0))\n}\n")
        self.assertEqual(self.run_tool(exe), (2, "0\n", "Slop runtime error: word index out of range\n"))

    def test_resource_checks_keep_the_normal_runtime_status_and_message(self):
        exe = self.native('fn main()->Unit = {\n  assert(argc()==0,"collection too large")\n'
                          '  print_num(heap_len(word_heap(usize_max())))\n}\n')
        for args in ((), ("assert",)):
            self.assertEqual(self.run_tool(exe, *args), (2, "", "Slop runtime error: collection too large\n"))

    @unittest.skipUnless(sys.platform == "linux" and sys.maxsize > 1 << 32, "needs 64-bit Linux")
    def test_a_known_address_needs_the_length_of_the_build(self):
        exe = self.native(WALK, "-DSLOP_HEAP_WORDS=4096", "-fPIE", "-pie")
        self.assertEqual(self.run_tool(exe, "0"), (2, "", "Slop runtime error: the word heap differs from SLOP_HEAP_WORDS\n"))
        # Without PIE, the program itself may use those addresses.
        exe = self.native(WALK, "-DSLOP_HEAP_WORDS=4096", "-fno-pie", "-no-pie")
        self.assertEqual(self.run_tool(exe, "0"), (0, "0\n42\n1\n", ""))

    @unittest.skipUnless(sys.platform in ("linux", "darwin"), "needs fork")
    def test_each_copy_writes_to_its_own_heap(self):
        for flags in ((), FIXED):
            with self.subTest(flags=flags):
                self.assertEqual(self.run_tool(self.native(COPIES, *flags)), (0, "1\n404142\n40\n", ""))

    def test_a_worker_cannot_receive_or_make_one(self):
        for source in ('fn visit(h:WordHeap,p data:Bytes)->usize = 1\n'
                       'fn main()->usize = sum_files(".",0,1,word_heap(8),visit)\n',
                       'fn visit(n:usize,p data:Bytes)->usize = heap_len(word_heap(n))\n'
                       'fn main()->usize = sum_files(".",0,1,8,visit)\n'):
            with self.subTest(source=source):
                made = self.compile(source)
                self.assertNotEqual(made.returncode, 0)
                self.assertEqual(made.stdout, b"")

    def test_a_heap_is_not_a_vector(self):
        for source in ("fn main()->Unit = word_push(word_heap(8),1)\n", "fn main()->Unit = print_num(heap_get(words(8),1))\n",
                       "fn main()->usize = word_get(word_heap(8),1)\n"):
            with self.subTest(source=source):
                self.assertNotEqual(self.compile(source).returncode, 0)


if __name__ == "__main__":
    unittest.main()
