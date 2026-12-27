"""Contracts tested on generated inputs, and how clearly a report says that this is no proof."""

from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from tools import fuzz
from tools.fuzzing import inputs
from tools.fuzzing.contracts import Contracts, Undefined, after, entry
from tools.fuzzing.harness import Finished, Harness, Stopped, Undecided
from tools.fuzzing.syntax import Program, Rejected, TooLong, Unsupported
from tools.fuzzing.values import Case, Record, decode, encode


ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).absolute()
CHEAPEST = ROOT / "examples/cheapest.slop"
CONTRACTS = ROOT / "examples/contracts"
NOTE = "This is a test, not a proof."


class FuzzCase(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.work = Path(folder.name).resolve()

    def write(self, source, name="case.slop"):
        path = self.work / name
        path.write_bytes(source if isinstance(source, bytes) else source.encode())
        return path

    def fuzz(self, *arguments, status=None, cwd=ROOT):
        run = subprocess.run([ROOT / "slop", "fuzz", *map(str, arguments)], capture_output=True, text=True, cwd=cwd,
                             timeout=120, env=dict(os.environ, SLOPC=str(SLOPC)))
        if status is not None:
            self.assertEqual(run.returncode, status, run.stdout + run.stderr)
        return run

    def report(self, *arguments, status=None):
        """Run with --json. Every report has to say that it is no proof."""
        run = self.fuzz(*arguments, "--json", status=status)
        data = json.loads(run.stdout)
        self.assertEqual((data["evidence"], data["proof"], run.stderr), ("tests", False, ""))
        return data["functions"]

    def one(self, source, *arguments, status, name="case.slop"):
        """Test one function without starting another Python."""
        path = self.write(source, name)
        options = fuzz.parser().parse_args([str(path), *map(str, arguments), "--json"])
        try:
            report, code = fuzz.test(Program(SLOPC, ROOT, path), options.names[0], options)
        except (Rejected, Unsupported) as exc:
            report, code = {"status": "not_tested", "message": str(exc)}, 2
        self.assertEqual(code, status, report)
        return report

    def each(self, cases, check):
        """Check independent cases side by side. The C compiler takes most of their time."""
        def run(case):
            try:
                check(*case)
            except Exception as exc:  # noqa: BLE001
                return exc
            return None

        with ThreadPoolExecutor(4) as pool:
            for case, problem in zip(cases, pool.map(run, cases), strict=True):
                with self.subTest(case[0]):
                    if problem:
                        raise problem


class MilestoneTests(FuzzCase):
    """Break a function that the verifier can't handle, shrink the failure and run it again."""

    def test_break_shrink_replay_and_repair(self):
        slop = [ROOT / "slop", "focus", "cheapest", "--file", CHEAPEST, "--prove"]
        refused = subprocess.run(slop, capture_output=True, text=True, env=dict(os.environ, SLOPC=str(SLOPC)))
        self.assertNotEqual(refused.returncode, 0)

        good = self.fuzz(CHEAPEST, status=0)
        self.assertEqual(good.stdout, f"cheapest: no failure in 1,000 different inputs. {NOTE}\n")

        # Skip the second item, and the search still works for most inputs.
        text = CHEAPEST.read_text()
        broken = self.write(text.replace("for i in 1..", "for i in 2.."), "broken cheapest's.slop")
        self.assertNotEqual(broken.read_text(), text)
        run = self.fuzz(broken, status=1)
        # Without room in the budget the first ensures clause fails, and with it the second.
        self.assertRegex(run.stdout, r'items  = \[Item\("", 1\), Item\("", 0\)\]\n  budget = [01]\n  out    = 0\n')
        self.assertNotIn(NOTE, run.stdout)

        # The input meets the requires clause by an independent calculation.
        command = run.stdout.splitlines()[-1].strip()
        data = json.loads(shlex.split(command)[-1])
        self.assertFalse(all(item["price"] > data["budget"] for item in data["items"]))

        again = subprocess.run(["sh", "-c", command], capture_output=True, text=True, cwd=ROOT,
                               env=dict(os.environ, SLOPC=str(SLOPC)))
        self.assertEqual(again.returncode, 1, again.stderr)
        self.assertEqual(again.stdout.splitlines()[1:], run.stdout.splitlines()[1:-2])

        broken.write_text(text)
        repaired = subprocess.run(["sh", "-c", command], capture_output=True, text=True, cwd=ROOT,
                                  env=dict(os.environ, SLOPC=str(SLOPC)))
        self.assertEqual((repaired.returncode, repaired.stdout),
                         (0, f"cheapest: this input meets the contract now. {NOTE}\n"))

    def test_no_report_sounds_like_a_proof(self):
        source = """fn half(n:u16)->u16 !{}
  ensures out==n/2
= n/2
fn small(n:u8)->u8 !{}
  requires n<3
  ensures out==n
= n
fn never(n:u8)->u8 !{}
  requires n>300
  ensures out==n
= n
fn files(p:Bytes)->usize = read_file(p).len
fn free(n:u8)->u8 = n
"""
        for arguments, status in ((["half"], 0), (["small"], 0), (["never"], 2), (["files"], 2),
                                  (["half", "--input", '{"n":5}'], 0), (["free"], 0), (["free", "--input", '{"n":5}'], 0),
                                  ([], 2)):
            with self.subTest(arguments=arguments):
                run = self.fuzz(self.write(source), *arguments, status=status)
                claims = re.sub(re.escape(NOTE), "", run.stdout + run.stderr)
                self.assertNotRegex(claims.lower(), r"prov|proof|verif|correct|safe|guarantee")
                if status == 0:
                    self.assertTrue(run.stdout.rstrip().endswith(NOTE))
        counts = {found["function"]: found for found in self.report(self.write(source), "half", "small", status=0)}
        self.assertEqual({found["status"] for found in counts.values()}, {"no_failure_found"})
        self.assertIn("It has no ensures clause, so this only shows that it returned.",
                      self.fuzz(self.write(source), "free", status=0).stdout)
        # Three permitted inputs exist, and the report says so instead of hiding it.
        self.assertEqual((counts["small"]["inputs"], counts["small"]["every_input"]), (3, True))
        self.assertEqual((counts["half"]["inputs"], counts["half"]["every_input"]), (1000, False))

    def test_the_verifier_never_sees_these_tests(self):
        for path in [*(ROOT / "lab").glob("*.py"), ROOT / "tools/certify.py", ROOT / "tools/library.py",
                     ROOT / "tools/wasm.py", ROOT / "tools/verify.py"]:
            self.assertNotIn("fuzz", path.read_text(), path)
        broken = self.write("fn next(n:u8)->u8 !{}\n  requires n<255\n  ensures out==n+2\n= n+1\n"
                            "fn main()->usize !{}\n  ensures out==0\n= 0\n")
        before = broken.read_bytes()
        self.assertEqual(self.report(broken, "next", "--input", '{"n":255}', status=2)[0]["status"], "not_tested")
        self.fuzz(broken, "next", status=1)
        self.assertEqual(broken.read_bytes(), before)
        self.assertEqual(os.listdir(broken.parent).count(broken.name), 1)


class FailureTests(FuzzCase):
    """Each kind of failure, with the smallest input that shows it."""

    CASES = (
        ("a false promise", "fn f(n:usize)->usize !{}\n  ensures out==n\n= if n>=1000 then 0 else n\n",
         "ensures", {"n": 1000}),
        ("an overflow", "fn f(a b:u8)->u8 !{}\n  ensures out>=a\n= a+b\n", "stopped", {"a": 1, "b": 255}),
        ("an index", "fn f(in xs:[u32],i:usize)->u32 !{}\n  requires i<=xs.len\n  ensures out==out\n= xs[i]\n",
         "stopped", {"xs": [], "i": 0}),
        ("a promise about nothing", "fn f(in xs:Vec[u8])->u8 !{}\n  ensures out==xs[0]\n= if xs.len==0 then 7 else xs[0]\n",
         "meaning", {"xs": []}),
        ("a requires clause without a meaning", "fn f(in xs:Vec[u8])->u8 !{}\n  requires xs[0]>1\n  ensures out==1\n= 1\n",
         "requires", {"xs": []}),
        ("printed text", 'fn f(name:Bytes)->Unit !{io}\n  ensures stdout==concat(name,"!")\n'
         '= { print_bytes(name)\n  if name.len!=2 { write_byte(33) } }\n', "ensures", {"name": "aa"}),
        ("text on stderr", 'fn f(n:u8)->u8 !{io}\n  ensures stderr=="" && out==n\n= { if n==77 { err_line("no") }\n  n }\n',
         "ensures", {"n": 77}),
        ("a changed argument", "fn f(mut xs:Vec[i16],i:usize)->Unit !{state}\n  requires i<xs.len\n"
         "  ensures all(0,xs.len,|j| xs[j]==old(xs[j]) || j==i)\n= { if i>0 { xs.set(0,9) }\n  xs.set(i,1) }\n",
         "ensures", {"xs": [0, 0], "i": 1}),
        ("a byte after the text", "fn f(in src:[u8],mut dst:[u8])->Unit !{state}\n"
         "  ensures all(0,dst.len,|i| dst[i]==(if i<src.len then src[i] else old(dst[i])))\n= {\n"
         "  for i in 0..src.len { if i<dst.len { dst.set(i,src[i]) } }\n"
         "  if src.len<dst.len { dst.set(src.len,0) }\n}\n", "ensures", {"src": "", "dst": [1]}),
        ("a swap that forgets", "fn f(mut a b:[u16])->Unit !{state}\n  requires a.len==b.len\n"
         "  ensures all(0,a.len,|i| a[i]==old(b[i]) && b[i]==old(a[i]))\n= {\n"
         "  for i in 0..a.len { a.set(i,b[i])\n  b.set(i,a[i]) }\n}\n", "ensures", {"a": [0], "b": [1]}),
        ("an old cell at the result", "fn f(mut dst:[u8])->usize !{state}\n  requires dst.len>0\n"
         "  ensures out<dst.len && old(dst[out])==dst[out]\n= {\n  dst.set(dst.len-1,7)\n  dst.len-1\n}\n", "ensures", {"dst": [0]}),
        ("two equal items", "type R = {k:u16,v:Bytes}\nfn f(in rows:Vec[R])->Bool !{}\n"
         "  ensures out==!all(0,rows.len,|i| all(0,i,|j| rows[j].k!=rows[i].k))\n= {\n"
         "  for i in 1..rows.len { if rows[i-1].k==rows[i].k { return true } }\n  false\n}\n", "ensures",
         {"rows": [{"k": 0, "v": ""}, {"k": 1, "v": ""}, {"k": 0, "v": ""}]}),
        ("a missing line", "fn f(n:u8)->u8 !{}\n  ensures out==n && stdout==decimal(n)\n= n\n", "ensures", {"n": 0}),
        ("a type rule without a meaning", "type Word = private {text:Bytes,at:usize} where text[at]==65\n"
         "fn f(s:Bytes,at:usize)->Word !{}\n  ensures out.at==at\n= Word(s,at)\n", "invariant", {"s": "", "at": 0}),
        ("a slow contract", "fn f(n:u32)->Bool !{}\n  ensures out==(n>1 && all(2,n,|d| n%d!=0))\n= {\n"
         "  if n<2 { return false }\n  let mut d=u32(2)\n  while d<n/d decreases usize(n-d) {\n"
         "    if n%d==0 { return false }\n    d=d+1\n  }\n  true\n}\n", "ensures", {"n": 4}),
        ("a missing bound", "fn f(in xs:Vec[u8],n:usize)->Bool !{}\n  ensures out==all(0,n,|i| xs[i]!=10)\n= n==0\n",
         "meaning", {"xs": [], "n": 1}),
        ("a list inside a related list", "fn f(key:Bytes,in rows:Vec[Bytes])->usize !{}\n  ensures out<100\n= {\n"
         "  let mut n=key.len\n  for i in 0..rows.len { n=n+rows[i].len }\n  if n>8 then 100 else n\n}\n", "ensures",
         {"key": "", "rows": ["a" * 9]}),
        ("an assertion about size", "fn f(n:usize)->usize !{alloc,state}\n  ensures out==n\n"
         "= {\n  assert(n<=5,\"input too large\")\n  n\n}\n", "stopped", {"n": 6}),
        ("a message after part of a line", "fn f(name:Bytes,n:usize)->usize !{alloc,state,io}\n  ensures out<=n\n"
         "= {\n  err_bytes(name)\n  assert(n<10 || name.len<3,\"name too long\")\n  n/2\n}\n", "stopped",
         {"name": "aaa", "n": 10}),
        ("a grid", "fn f(in cells:[u8],w h:usize)->Bool !{}\n  requires w>=3 && h>=3 && cells.len==w*h\n  ensures out\n= false\n", "ensures", {"cells": "a" * 9, "w": 3, "h": 3}),
        ("a scaled length", "fn f(in xs:Vec[u32],n:usize)->Bool !{}\n  requires xs.len==2*n && n>0\n  ensures out\n= false\n", "ensures", {"xs": [0, 0], "n": 1}),
        ("a text with its length", "fn f(src:Bytes)->Bool !{}\n  requires src.len>=4 && src[0]==src.len && src[1]==src[2]\n  ensures out\n= false\n", "ensures", {"src": "\x04aaa"}),
        ("equal texts", "fn f(a b:Bytes)->Bool !{}\n  requires a==b && a.len>2\n  ensures out\n= false\n", "ensures", {"a": "aaa", "b": "aaa"}),
        ("a multiple", "fn f(a b:u32)->Bool !{}\n  requires a==10*b && b>0\n  ensures out\n= false\n", "ensures", {"a": 10, "b": 1}),
        ("a product", "fn f(a b:u32,c:u64)->Bool !{}\n  requires c==a*b && a>1000 && b>1000\n  ensures out\n= false\n", "ensures", {"a": 1001, "b": 1001, "c": 1002001}),
        ("the smallest number", "fn f(x:i8)->i8 !{}\n  ensures out+x==0\n= i8(0-i32(x))\n", "stopped", {"x": -128}),
        ("a sum of two types", "fn f(a:u16,b:u8)->u8 !{}\n  requires a+b<1000\n  ensures out==a+b\n"
         "= u8(usize(a)+widen(b))\n", "stopped", {"a": 1, "b": 255}),
        ("a text and a list", "fn f(sep:Bytes,in names:[Bytes])->usize !{}\n  ensures out==0\n"
         "= if names.len>0 && sep.len>0 && names[0].len>0 then sep.len else 0\n", "ensures", {"sep": "a", "names": ["a"]}),
        ("a message with a number", "fn f(n:u32)->u32 !{alloc,state}\n  ensures out==n\n"
         "= {\n  assert(n<100,number_text(usize(n)))\n  n\n}\n", "stopped", {"n": 100}),
        ("a size in the code", "fn f(in xs:[u8])->usize !{}\n  ensures out==xs.len/256\n= if xs.len==256 then 0 else xs.len/256\n",
         "ensures", {"xs": "a" * 256}),
        ("records with rules", "type Named = private {name:Bytes,size:usize} where size==name.len && size>0 && 65<=name[0]<=90\n"
         "fn f(in ns:Vec[Named])->usize !{}\n  requires ns.len==1\n  ensures out<20\n= {\n  let mut t=0\n  for i in 0..ns.len { t=t+ns[i].size }\n"
         "  t\n}\n", "ensures", {"ns": [{"name": "A" + "a" * 19, "size": 20}]}),
        ("a guarded range", "fn f(in xs:[u32],n:usize)->Bool !{}\n  requires n<=xs.len\n  requires all(0,n,|i| xs[i]>0)\n"
         "  ensures out\n= n<3\n", "ensures", {"xs": [1, 1, 1], "n": 3}),
        ("an argument's rule without a meaning", "type Rate = private {per:u8} where 100/per>=2\nfn f(r:Rate)->u8 !{}\n"
         "  ensures out>0\n= r.per\n", "rule", {"r": {"per": 0}}),
        ("a broken type rule", "type Span = private {lo:usize,hi:usize} where lo<=hi\n"
         "fn f(a b:usize)->Span !{}\n  ensures out.lo==a\n= Span(a,b)\n", "invariant", {"a": 1, "b": 0}),
        ("a real number", "fn f(x:f64)->f64 !{}\n  ensures out>=0.0\n= if x<100.0 then x*x else 0.0-x\n",
         "ensures", {"x": 100}),
        ("endless recursion", "fn f(n:u8)->u8 = if n==200 then f(n) else n\n", "stopped", {"n": 200}),
    )

    def test_each_kind_shrinks_to_a_small_permitted_input(self):
        def check(name, source, code, smallest):
            found = self.one(source, "f", status=1, name=f"{name}.slop")
            self.assertEqual((found["code"], found["input"]), (code, smallest))
            again = self.one(source, "f", "--input", json.dumps(found["input"]), status=1, name=f"{name}.slop")
            self.assertEqual((again["code"], again["message"]), (found["code"], found["message"]))
        self.each(self.CASES, check)

    def test_shrinking_keeps_related_values_together(self):
        source = """fn f(in xs ys:Vec[i32],n:usize)->Bool !{}
  requires xs.len==ys.len && n==xs.len && n>0
  requires all(1,n,|i| xs[i-1]<xs[i]) && all(0,n,|i| -100000<=xs[i]<=100000)
  ensures out
= !(xs[n-1]>=50 && ys[0]>=7)
"""
        found = self.one(source, "f", status=1)
        self.assertEqual(found["input"], {"xs": [50], "ys": [7], "n": 1})

    def test_common_mistakes_are_found(self):
        """Each bug only shows for a certain kind of input. Any seed should find one within the default runs."""
        every = "for i in 0..{0}.len {{ if {1} {{ return false }} }}\n  true\n}}\n"
        cases = (
            ("the limit of a real number", "fn f(t:f64)->Bool !{}\n  ensures out==(t>=37.5)\n= t>37.5\n"),
            ("a capital", 'fn f(word:Bytes)->Bool !{}\n  ensures out==(word=="content-length")\n= ascii_eq(word,"content-length")\n'),
            ("the last letter", 'fn f(word:Bytes)->Bool !{}\n  ensures out==(word=="content-length")\n'
             '= word.len==14 && starts_with(word,0,"content-lengt")\n'),
            ("a constant of another function", "fn slow(code:u32)->Bool !{}\n  ensures out==(code==429)\n= code==429\n"
             "fn f(code:u32,in seen:Vec[f64])->usize !{}\n  ensures out==(if slow(code) then 30 else 0)\n= 0\n"),
            ("equal long names", "type Name = {text:Bytes,rank:f64}\nfn f(a b:Name)->Bool !{}\n  ensures out==(a.text==b.text)\n"
             "= {\n  let x=a.text\n  let y=b.text\n  if x.len!=y.len || x.len>6 { return false }\n  "
             + every.format("x", "x[i]!=y[i]")),
            ("the same order", "fn f(in a b:Vec[u32])->Bool !{}\n"
             "  ensures out==(a.len==b.len && all(0,a.len,|i| a[i]==b[a.len-1-i]))\n= {\n"
             "  if a.len!=b.len { return false }\n  " + every.format("a", "a[i]!=b[b.len-1-i] && a[i]!=b[i]")),
            ("only the low bits", "fn f(in a b:Vec[u32])->Bool !{}\n  ensures out==(a.len==b.len && all(0,a.len,|i| a[i]==b[i]))\n"
             "= {\n  if a.len!=b.len { return false }\n  " + every.format("a", "a[i]&255!=b[i]&255")),
            ("a counter that is too small", "fn f(in xs:Vec[Bool])->usize !{}\n  ensures all(0,xs.len,|i| xs[i]) ==> out==xs.len\n"
             "= {\n  let mut n:u8=0\n  for i in 0..xs.len { if xs[i] { n=n+1 } }\n  usize(n)\n}\n"),
            ("bytes compared one at a time", "fn f(s:Bytes,i:usize)->Bool !{}\n"
             "  ensures out==(i+3<=s.len && s[i]==226 && s[i+1]==128 && (s[i+2]==168 || s[i+2]==169))\n"
             "= i<s.len && s.len-i>=3 && s[i]==226 && s[i+1]==128 && s[i+2]==168\n"),
            ("a narrow contract", "fn number(s:Bytes)->usize !{} = {\n  let mut n=0\n  for i in 0..s.len { n=n*10+usize(s[i])-48 }\n"
             "  n\n}\nfn f(s:Bytes)->Bool !{}\n  requires s.len==3 && all(0,s.len,|i| 48<=s[i]<=57)\n"
             "  ensures out==(number(s)<256)\n= number(s)<=256\n"),
        )
        self.each([(f"{name}, seed {seed}", source, seed) for name, source in cases for seed in (1, 2, 3)],
                  lambda label, source, seed: self.one(source, "f", "--seed", seed, status=1, name=f"{abs(hash(label))}.slop"))

    def test_more_runs_find_at_least_as_much(self):
        source = "fn f(src:Bytes)->usize !{}\n  ensures out==src.len\n= if src.len>8 && src.len<15 then 15 else src.len\n"
        for runs in (1000, 20_000):
            self.assertEqual(self.one(source, "f", "--runs", runs, status=1)["input"], {"src": "a" * 9})
        good = self.one(source.replace("then 15", "then src.len"), "f", "--runs", 3000, status=0)
        self.assertEqual(good["inputs"], 3000)

    def test_an_interrupted_search_for_a_simpler_input_says_so(self):
        source = "fn f(in xs:Vec[u16])->Bool !{}\n  ensures out\n= xs.len<9\n"
        self.assertEqual(self.one(source, "f", status=1)["shrinking_ended_early"], False)
        with mock.patch.object(fuzz, "SHRINK_RUNS", 1):
            self.assertEqual(self.one(source, "f", status=1)["shrinking_ended_early"], True)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                fuzz.main([str(self.work / "case.slop")])
            self.assertIn("  Shrinking ended early, so a simpler input may exist.\n", out.getvalue())

    def test_a_loop_over_a_large_number_does_not_use_up_the_time(self):
        source = ("fn f(n:usize)->usize !{}\n  ensures out==n/2\n= {\n  let mut x=1\n  for i in 0..n { x=x*%31+%i }\n"
                  "  if x==12345 then 0 else n/2\n}\n")
        found = self.one(source, "f", "--timeout", 100, "--runs", 300, status=0)
        self.assertLess(found["undecided"]["inputs"], 5)
        self.assertGreater(found["inputs"], 290)

    def test_the_same_seed_gives_the_same_report(self):
        source = "fn f(in xs:Vec[u16])->Bool !{}\n  ensures out\n= xs.len<3 || xs[0]!=xs[2]\n"
        first, second, other = (self.one(source, "f", "--seed", seed, status=1) for seed in (9, 9, 10))
        self.assertEqual(first, second)
        self.assertNotEqual(first["inputs"], other["inputs"])

    def test_assertion_messages_do_not_identify_a_runtime_limit(self):
        for message in ("out of memory", "recursion limit exceeded", "collection too large"):
            with self.subTest(message=message):
                source = f'fn f(n:usize)->usize ensures out==n = {{ assert(n<5,"{message}")\n  n }}\n'
                path = self.write(source)
                self.assertIn("f: FAILED", self.fuzz(path, status=1).stdout)
                row, = self.report(path, status=1)
                self.assertEqual((row["status"], row["code"], row["input"]), ("failed", "stopped", {"n": 5}))
                self.assertNotIn("limit", row)

    def test_stop_text_is_printable_and_json_preserves_the_message(self):
        message = "one\n\x1b[1A\x1b[2Ktwo\u2028"
        literal = message.replace("\n", "\\n")
        path = self.write(f'fn f(n:usize)->Unit = assert(n<5,"{literal}")\n')
        args = (path, "f", "--input", '{"n":5}')
        run = self.fuzz(*args, status=1)
        self.assertEqual(run.stderr, "")
        self.assertIn(r"one\x0a\x1b[1A\x1b[2Ktwo\xe2\x80\xa8", run.stdout)
        self.assertNotIn("\x1b", run.stdout)
        self.assertNotIn("one\n", run.stdout)
        row, = self.report(*args, status=1)
        self.assertEqual(row["message"], "the program stopped: " + message)

    def test_limits_are_no_verdict(self):
        slow = "fn f(n:usize)->usize !{}\n  ensures out==n\n= {\n  let mut i=0\n  while i<n decreases n-i { i=i+1 }\n  i\n}\n"
        # The C compiler can remove a loop this simple, so make each step depend on the last one.
        slow = slow.replace("{ i=i+1 }", "{ i=i+1\n    if i==n/2 { assert(find_byte(\"abc\",0,narrow(i%200))<=3,\"no\") } }")
        found = self.one(slow, "f", "--timeout", 20, "--runs", 60, status=0)
        self.assertEqual(found["status"], "no_failure_found")
        self.assertEqual(found["inputs"] + found.get("undecided", {"inputs": 0})["inputs"], 60)

    def test_a_report_shows_an_input_that_hit_a_limit(self):
        source = ("fn f(n:u32)->u32\n  ensures out<=n\n= {\n  let mut a=0\n  for i in 0..if n%2==0 then 0 else usize_max() {\n"
                  "    a=(a+i)%7\n    if a>9 { print_line(\"x\") }\n  }\n  n/2\n}\n").replace("->u32\n", "->u32 !{io}\n")
        slow = self.one(source, "f", "--timeout", 50, status=0)["undecided"]
        self.assertEqual((slow["inputs"], slow["example"]["reason"]), (fuzz.PATIENCE, "it took longer than 50 ms"))
        self.assertEqual(slow["example"]["input"]["n"] % 2, 1)
        run = subprocess.run(slow["example"]["replay"], shell=True, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual((run.returncode, "no answer for this input" in run.stdout), (2, True), run.stdout + run.stderr)
        never = self.one(source.replace("n%2==0", "n%2==3"), "f", "--timeout", 50, status=2)
        self.assertRegex(never["message"], r"^no input gave a result: it took longer than 50 ms\n.*\n    .* --input ")


class RefusalTests(FuzzCase):
    def test_nothing_that_reaches_outside_runs(self):
        cases = {
            "files": "fn f(p:Bytes)->usize = read_file(p).len\n",
            "the clock": "fn f(n:usize)->usize = monotonic_ms()+n\n",
            "environment variables": "fn f(p:Bytes)->usize = env_value(p).len\n",
            "the program's arguments": "fn f(n:usize)->usize = argc()+n\n",
            "other programs": "use std.process.{capture}\nfn f(p:Bytes)->usize = {\n  let mut cmd=Vec[Bytes]()\n"
                              "  cmd.push(p)\n  capture(cmd,\"\").stdout.len\n}\n",
        }
        def check(place, source):
            found = self.one(source, "f", status=2, name=f"{place}.slop")
            # std.process also reads the clock, and the compiler reports one effect at a time.
            self.assertRegex(found["message"], f"^f can reach ({place}|the clock), so it can't run on random inputs$")
        self.each(list(cases.items()), check)

    def test_polite_refusals(self):
        cases = (
            ("main reads its input from outside", "fn main()->usize = 0\n"),
            ("can't generate a value of type WordMap", "fn f(m:WordMap)->usize = map_len(m)\n"),
            ("can't generate a value of type Test", "type Test = fn(u8)->Bool !{}\nfn f(t:Test)->Bool = t(1)\n"),
            ("only the module that defines Text", "use std.text.{Text,byte_len}\nfn f(t:Text)->usize = byte_len(t)\n"),
            ("nonsense", "fn f(n:u8)->u8\n  ensures nonsense(n)\n= n\n"),
            ("rename the parameter out", "fn f(mut out:usize)->usize = out\n"),
            ("rename the parameter stdout", "fn f(mut stdout:Vec[u8])->Unit !{alloc,state,io}\n"
             "  ensures stdout.len==old(stdout.len)\n= print_line(\"a\")\n"),
            ("needs the built-in buffer, but this file has its own buffer", "fn buffer()->usize = 1\n"
             "fn f(n:u8)->u8\n  ensures out==n\n= n\n"),
            ("trunc_div is a built-in operator, not your own", "fn trunc_div(a b:u8)->u8 = 1\n"
             "fn f(n:u8)->u8\n  ensures out==trunc_div(n,3)\n= 1\n"),
            ("Just(Red) would accept any payload", "type Color = Red | Blue\ntype Box = Just(Color)\n"
             "fn f(b:Box)->u8\n  ensures match b { Just(Red) => out==1 }\n= 1\n"),
            ("Just(red) would accept any payload", "use paint.{Box,box}\nfn f(n:u8)->u8\n"
             "  ensures match box() { Just(red) => out==1 }\n= 1\n"),
            (".slop:1:18: unknown function", "fn f(n:u8)->u8 = missing(n)\n"),
            (".slop:2:1: expected an expression here", "fn f(n:u8)->u8 = \n"),
        )
        self.write("pub type Color = red | blue\npub type Box = Just(Color)\npub fn box()->Box\n  ensures out==Just(blue)\n= Just(blue)\n",
                   "paint.slop")

        def check(message, source):
            self.assertIn(message, self.one(source, "main" if "fn main" in source else "f", status=2,
                                            name=f"{abs(hash(message))}.slop")["message"])
        self.each(cases, check)
        for names, message in ((["g"], "doesn't define a function named g"), ([], "has no function with a contract"),
                               (["f[Vec]"], "Vec needs 1 type argument"), (["f[Result[u8]]"], "Result needs 2 type arguments"),
                               (["f[u8[u8]]"], "u8 needs 0 type arguments")):
            found, = self.report(self.write("fn f[T:Copy](x:T)->T = x\n"), *names, status=2)
            self.assertIn(message, found["message"])

    def test_usage(self):
        path = self.write("fn f(n:u8)->u8\n  requires n<9\n  ensures out==n\n= n\n")
        for arguments in (["--runs", "0"], ["--runs", "x"], ["--seed", "-1"], ["--timeout", "0"], ["--verify"]):
            with self.subTest(arguments), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                fuzz.main([str(path), *arguments])
            self.assertEqual(stop.exception.code, 2)
        self.each([(data,) for data in ("[]", "{}", '{"n":-1}', '{"n":256}', '{"n":"1"}', '{"n":true}', '{"n":1,"m":2}',
                                        '{"n":9}', "null", "{", "@none", '{"n":1,"n":2}', "[" * 200_000)],
                  lambda data: self.one(path.read_text(), "f", "--input", data, status=2, name=f"{abs(hash(data))}.slop"))
        span = "type Span = private {lo:usize,hi:usize} where lo<=hi\nfn f(s:Span)->usize\n  ensures out==s.hi-s.lo\n= s.hi-s.lo\n"
        self.one(span, "f", "--input", '{"s":{"lo":1,"hi":2}}', status=0, name="span.slop")
        found = self.one(span, "f", "--input", '{"s":{"lo":2,"hi":1}}', status=2, name="span.slop")
        self.assertIn("breaks the rule of its type", found["message"])
        (self.work / "input.json").write_text('{"n":3}')
        self.report(path, "f", "--input", f"@{self.work}/input.json", status=0)


    def test_odd_values_are_refused(self):
        """Exit status 1 means that a failure was found, so nothing else may end that way."""
        path = self.write("fn f(s:Bytes,x:f64,in xs:Vec[u16])->Unit = ()\n")
        good = {"s": "", "x": 0, "xs": []}
        self.one(path.read_text(), "f", "--input", json.dumps(good), status=0)
        self.each([(f"{name} {str(value)[:30]}", name, value) for name, value in (
            ("s", "\ud800"), ("s", {"hex": "0"}), ("s", [256]), ("s", {"hex": 5}), ("x", 10**400), ("x", {"bits": "x"}),
            ("x", {"bits": "1" * 17}), ("xs", {"len": 1, "items": 5}), ("xs", {"len": 1, "items": [5]}),
            ("xs", {"len": 1, "items": [[0, 1, 2]]}), ("xs", {"len": 1, "items": [[1, 1]]}), ("xs", {"len": 2**40}),
            ("xs", {"len": -1}), ("xs", 5), ("xs", {"length": 1}))],
            lambda label, name, value: self.one(path.read_text(), "f", "--input", json.dumps(good | {name: value}), status=2,
                                                name=f"{abs(hash(label))}.slop"))

    def test_missing_tools_are_not_failures(self):
        path = self.write("fn f(n:u8)->u8\n  ensures out==0\n= n\n")
        for name in ("SLOPC", "CC"):
            for value in ("/missing/tool", str(self.work)):
                with self.subTest(name=name, value=value), mock.patch.dict(os.environ, {name: value}):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        self.assertEqual(fuzz.main([str(path), "--json"]), 2)
                    self.assertIn(f"{value}: ", json.loads(out.getvalue())["functions"][0]["message"])
        # A lower limit than the tool would set
        limit = "ulimit -t 30;" if sys.platform == "darwin" else "ulimit -v 3000000;"
        run = subprocess.run(["bash", "-c", f"{limit} ./slop fuzz '{path}'"], capture_output=True, text=True,
                             cwd=ROOT, env=dict(os.environ, SLOPC=str(SLOPC)))
        self.assertEqual((run.returncode, run.stderr), (1, ""))
        with mock.patch.object(fuzz.Test, "search", side_effect=ZeroDivisionError("odd")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(fuzz.main([str(path)]), 2)
            self.assertIn("NOT TESTED\n  internal error", out.getvalue())


class ReplayTests(FuzzCase):
    def test_a_command_survives_every_shell(self):
        path = self.write("fn f(s:Bytes)->Unit = ()\n", "-an odd $name's.slop")
        program = Program(SLOPC, ROOT, path)
        fn = program.function("f")
        options = fuzz.parser().parse_args(["--", path.name])
        texts = [b"\\n", b"\\\\", b"'", b"\\'", b'"$(touch bad)`"', b"\x7f\x00\x1b", "\u0080\u202e\u200b\u2028é😀".encode(),
                 b"\xff\xfe", b"!!\n#", b"~ * ? {a,b}"]
        shells = [shell for shell in ("sh", "bash", "zsh", "fish", "dash") if shutil.which(shell)]
        self.assertIn("sh", shells)
        echo = shlex.join([sys.executable, "-c", "import sys, json; print(json.dumps(sys.argv[1:]))"])
        commands = [fuzz.command_line(options, fn, {"s": text}) for text in texts]
        for command in commands:
            self.assertTrue(command.isascii() and command.isprintable(), command)
        # Give the arguments of all the commands to one process per shell.
        arguments = " ".join(command.partition(" fuzz ")[2] for command in commands)
        for shell in shells:
            with self.subTest(shell):
                run = subprocess.run([shell, "-c", f"{echo} {arguments}"], capture_output=True, text=True, check=True)
                arrived = json.loads(run.stdout)
                size = len(arrived) // len(texts)
                self.assertEqual(len(arrived), size * len(texts))
                for i, text in enumerate(texts):
                    again = fuzz.parser().parse_args(arrived[i*size:(i+1)*size])
                    self.assertEqual((again.file, again.names), (Path(path.name), ["f"]))
                    self.assertEqual(decode(program, fuzz.given_input(again.input)["s"], fn.params["s"], "s"), text)

    def test_a_command_names_the_tools_and_options(self):
        path = self.write("fn f(n:u8)->u8\n  ensures out==0\n= n\n")
        with mock.patch.dict(os.environ, {"SLOPC": str(SLOPC), "CC": "cc"}):
            found = self.one(path.read_text(), "f", "--timeout", 900, "--root", self.work, status=1)
        self.assertEqual(shlex.split(found["replay"]), [
            "env", f"SLOPC={SLOPC}", "CC=cc", "./slop" if Path.cwd() == ROOT else str(ROOT / "slop"), "fuzz", str(path), "f",
            "--root", str(self.work), "--timeout", "900", "--input", '{"n":1}'])

    def test_a_failure_near_the_time_limit_is_still_reported(self):
        source = "fn f(n:u8)->u8\n  ensures out==0\n= n\n"
        with mock.patch.object(fuzz.Test, "replay", side_effect=TooLong("it took longer than 1000 ms")):
            found = self.one(source, "f", status=1)
        self.assertEqual((found["input"], found["outcome"]), ({"n": 1}, {"out": 1}))
        self.assertIn("--timeout 10000 ", found["replay"])

    def test_a_result_that_changes_is_not_blamed_on_the_contract(self):
        with mock.patch.object(fuzz.Test, "replay", return_value=None):
            found = self.one("fn f(n:u8)->u8\n  ensures out==0\n= n\n", "f", status=2)
        self.assertIn("aren't repeatable", found["message"])


class ProcessTests(FuzzCase):
    SPIN = ("fn f(n:usize)->usize\n  ensures out==0\n= {\n  let mut a=n\n  let mut b=0\n  for i in 0..usize_max() { b=(a+i)%7\n"
            "    a=b }\n  b-b\n}\n")

    def running(self, folder):
        found = []
        for entry in Path("/proc").iterdir():
            with contextlib.suppress(OSError):
                if entry.name.isdigit() and os.readlink(entry / "exe").startswith(str(folder)):
                    found.append(int(entry.name))
        return found

    @unittest.skipUnless(Path("/proc/self/exe").exists(), "needs /proc")
    def test_nothing_outlives_the_tool(self):
        path = self.write(self.SPIN, "spin.slop")
        for number, status in ((signal.SIGTERM, 143), (signal.SIGHUP, 129), (signal.SIGINT, 130), (signal.SIGKILL, -9)):
            with self.subTest(number.name), tempfile.TemporaryDirectory(prefix="slop signal ") as folder:
                folder = Path(folder).resolve()
                tool = subprocess.Popen([sys.executable, ROOT / "tools/fuzz.py", path, "f", "--input", '{"n":1}',
                                         "--timeout", "1000" if number == signal.SIGKILL else "600000"],
                                        env=dict(os.environ, SLOPC=str(SLOPC), TMPDIR=str(folder)), start_new_session=True,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler))
                deadline = time.monotonic() + 60
                while not self.running(folder) and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(self.running(folder))
                tool.send_signal(number)
                _, errors = tool.communicate(timeout=30)
                self.assertEqual((tool.returncode, errors), (status, b""))
                if number == signal.SIGKILL:
                    # Nothing can clean up after this signal, but the program can only use so much processor time.
                    while self.running(folder) and time.monotonic() < deadline:
                        time.sleep(0.05)
                else:
                    self.assertEqual(list(folder.iterdir()), [])
                self.assertEqual(self.running(folder), [])

    def test_a_closed_pipe_is_quiet(self):
        path = self.write("".join(f"fn f{i}(n:u8)->u8\n  ensures out==n\n= n\n" for i in range(3)))
        tool = subprocess.Popen([sys.executable, ROOT / "tools/fuzz.py", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=dict(os.environ, SLOPC=str(SLOPC)))
        self.assertTrue(tool.stdout.readline().startswith(b"f0: no failure"))
        tool.stdout.close()
        self.assertEqual((tool.wait(60), tool.stderr.read()), (2, b""))
        tool.stderr.close()

    def test_a_function_that_reads_stdin_finds_it_empty(self):
        source = "fn f(n:u32)->usize !{io,alloc}\n  ensures out==0\n= stdin_chunk(10).len\n"
        found = self.one(source, "f", "--runs", 30, status=0)
        self.assertEqual((found["inputs"], found.get("undecided")), (30, None))


class HarnessTests(FuzzCase):
    def program(self, source):
        return Program(SLOPC, ROOT, self.write(source))

    def test_every_kind_of_value_survives_the_trip(self):
        source = """use std.option.{Option}
use std.pair.{Pair}
type Id = {raw:i64}
type Spot = private {at:u16}
type Shape = Dot | Line(Id) | Name(Bytes) | Both(Pair[f64,Bool])
type Bag = {ids:Vec[Id],data:ByteVec,note:Option[Shape]}
fn numbers(a:u8,b:i8,c:u16,d:i16,e:u32,g:i32)->Pair[Pair[u8,i8],Pair[Pair[u16,i16],Pair[u32,i32]]] =
  Pair(Pair(a,b),Pair(Pair(c,d),Pair(e,g)))
fn wide(a:u64,b:i64,c:usize,d:isize)->Pair[Pair[u64,i64],Pair[usize,isize]] = Pair(Pair(a,b),Pair(c,d))
fn plain(x:f64,b:Bool,s:Bytes,m:Spot)->Pair[Pair[f64,Bool],Pair[Bytes,Spot]] = Pair(Pair(x,b),Pair(s,m))
fn cases(a:Shape,b:Option[Option[u8]])->Pair[Shape,Option[Option[u8]]] = Pair(a,b)
fn nested(mut rows:Vec[Vec[Shape]],mut data:ByteVec,mut bag:Bag)->Unit !{state} = ()
fn copied[T:Copy](in xs:[T])->Vec[T] = {
  let mut ys=Vec[T]()
  for i in 0..xs.len { ys.push(xs[i]) }
  move(ys)
}
fn owned(in xs:Vec[u32])->Vec[u32] = copied[u32](xs)
fn maybe(in xs:Vec[Bytes],ok:Bool)->Result[Vec[Bytes],Id] = {
  if !ok { return Err(Id(-3)) }
  let ys=copied[Bytes](xs)
  Ok(move(ys))
}
fn done(ok:Bool)->Result[Unit,Bytes] = if ok then Ok() else Err("no")
fn swap[A:Copy,B:Copy](a:A,b:B)->Pair[B,A] = Pair(b,a)
fn count[T:Copy](in xs:[T],in s:[u8])->usize = xs.len*1000+s.len
"""
        program = self.program(source)
        contracts = Contracts(program)
        names = ["numbers", "wide", "plain", "cases", "nested", "owned", "maybe", "done", "swap[Bytes,i32]", "count[Bytes]"]
        functions = [program.function(name) for name in names]

        def flat(value):
            if isinstance(value, Record):
                return [leaf for part in value.values for leaf in flat(part)]
            return [value]

        with Harness(program, functions) as harness:
            for index, fn in enumerate(functions):
                with self.subTest(fn.name):
                    make = inputs.Generator(contracts, fn, random.Random(5))
                    given = [make.input(i / 200) for i in range(200)]
                    for values, result in zip(given, harness.run(given, index), strict=True):
                        self.assertIsInstance(result, Finished)
                        got, sent = result.outcome, list(values.values())
                        if fn.decl.name == "nested":
                            self.assertEqual(inputs.freeze(got), inputs.freeze(values))
                        elif fn.decl.name == "owned":
                            self.assertEqual(got["out"], sent[0])
                        elif fn.decl.name == "maybe":
                            self.assertEqual(got["out"].payload, sent[0] if sent[1] else got["out"].payload)
                            self.assertEqual(got["out"].label, "Ok" if sent[1] else "Err")
                        elif fn.decl.name == "done":
                            self.assertEqual((got["out"].label, got["out"].payload), ("Ok", ()) if sent[0] else ("Err", b"no"))
                        elif fn.decl.name == "count":
                            self.assertEqual(got["out"], len(sent[0]) * 1000 + len(sent[1]))
                        else:
                            if fn.decl.name == "swap":
                                sent.reverse()
                            # NaN differs from itself, so compare the spelling.
                            self.assertEqual(repr(flat(got["out"])), repr([x for v in sent for x in flat(v)]))
                        for name, value in values.items():
                            data = json.loads(json.dumps(encode(program, value, fn.params[name])))
                            self.assertEqual(repr(decode(program, data, fn.params[name], name)), repr(value))

    def test_a_stopped_program_loses_no_other_answer(self):
        program = self.program("fn f(n:u8)->u8 = 100/(n%5)\n")
        fn = program.function("f")
        with Harness(program, [fn]) as harness:
            results = harness.run([{"n": n} for n in range(40)])
        for n, result in enumerate(results):
            self.assertEqual(result, Finished({"out": 100 // (n % 5)}) if n % 5 else Stopped("division by zero"))

    def test_output_never_mixes_with_answers(self):
        program = self.program('fn f(s:Bytes)->usize = { print_bytes(s)\n  err_bytes("<")\n  err_bytes(s)\n  s.len }\n')
        fn = program.function("f")
        texts = [b"", b"\0", b"12 34 \n", bytes(range(256)), b"x" * 100_000]
        with Harness(program, [fn]) as harness:
            for text, result in zip(texts, harness.run([{"s": text} for text in texts])):
                self.assertEqual(result, Finished({"out": len(text), "stdout": text, "stderr": b"<" + text}))

    def test_runaway_memory_is_undecided(self):
        program = self.program("fn f(n:u8)->usize = {\n  let mut xs=Vec[usize]()\n  let mut left=usize_max()\n"
                               "  while left>0 decreases left {\n    xs.push(left)\n    left=left-1\n  }\n  xs.len\n}\n")
        with Harness(program, [program.function("f")], timeout=20_000) as harness:
            result, = harness.run([{"n": 1}])
        self.assertEqual(result, Undecided("out of memory"))

    def test_assertions_can_quote_any_runtime_limit(self):
        program = self.program("fn f(s:Bytes)->Unit = assert(false,s)\n")
        messages = ("out of memory", "byte allocation too large", "byte string too large", "collection too large",
                    "text too large", "map too large", "cannot reserve the word heap", "recursion limit exceeded in f")
        with Harness(program, [program.function("f")]) as harness:
            results = harness.run([{"s": message.encode()} for message in messages])
        self.assertEqual(results, [Stopped(message) for message in messages])

    def test_a_real_collection_limit_is_not_an_assertion(self):
        program = self.program("fn f(n:usize)->usize = heap_len(word_heap(n))\n")
        with Harness(program, [program.function("f")]) as harness:
            result = harness.fresh({"n": (1 << 64) - 1})
        self.assertEqual(result, Undecided("collection too large"))

    def test_too_much_output_is_undecided(self):
        flood = ("fn f(n:u8)->Unit = {\n  let mut b=byte_vec()\n  for i in 0..100000 { vec_push(mut b,65) }\n  let s=vec_bytes(b)\n"
                 "  for i in 0..usize_max() { print_bytes(s) }\n}\n")
        for source in (flood, flood.replace("print_bytes", "err_bytes"),
                       "fn f(n:u8)->Vec[u8] = {\n  let mut xs=Vec[u8]()\n  for i in 0..9000000 { xs.push(1) }\n  move(xs)\n}\n"):
            program = self.program(source)
            with self.subTest(source), Harness(program, [program.function("f")], timeout=20_000) as harness:
                self.assertEqual(harness.run([{"n": 1}]), [Undecided("it wrote more than 8 MiB")])

    def test_a_program_killed_by_the_system_gives_no_verdict(self):
        program = self.program(ProcessTests.SPIN)
        with Harness(program, [program.function("f")], timeout=20_000) as harness:
            def kill():
                while not harness.process or not harness.spent():
                    time.sleep(0.01)
                os.kill(harness.process.pid, signal.SIGKILL)
            with ThreadPoolExecutor() as pool:
                pool.submit(kill)
                result, = harness.run([{"n": 1}])
        self.assertEqual(result, Undecided("the system stopped it, probably because memory ran out"))

    def test_calls_in_one_process_do_not_disturb_each_other(self):
        heap = ("fn f(n:usize)->usize = {\n  let h=word_heap(2)\n  heap_set(h,0,n)\n  assert(n!=7,\"seven\")\n  heap_get(h,0)\n}\n")
        program = self.program(heap)
        with Harness(program, [program.function("f")]) as harness:
            results = harness.run([{"n": n} for n in range(12)])
            self.assertTrue(harness.alone)
        self.assertEqual(results, [Finished({"out": n}) if n != 7 else Stopped("seven") for n in range(12)])
        # Each call keeps 320 MB, and a process may use 4 GiB.
        program = self.program("fn f(n:usize)->usize = {\n  let w=words(40000000)\n  word_set(w,n,n)\n  word_get(w,n)\n}\n")
        with Harness(program, [program.function("f")]) as harness:
            self.assertEqual(harness.run([{"n": n} for n in range(30)]), [Finished({"out": n}) for n in range(30)])
            self.assertFalse(harness.alone)


class ContractTests(FuzzCase):
    """The meaning of a clause has to match the verifier's."""

    def test_clauses(self):
        source = """use std.option.{Option}
type Pt = {x:i8,y:u8}
type Kind = Low | High(Pt) | Mid
fn double(n:usize)->usize !{}
  ensures out==n*2
= n*2
fn odd(n:usize)->usize !{}
  requires n%2==1
  ensures n==out
= n
fn after(n:u8)->usize !{}
  ensures out==old(n)+1
= usize(n)+1
fn same(n:u8)->u8 !{}
  ensures out==n
= n
fn length(s:Bytes,n:usize)->usize !{}
  requires n<=s.len
  ensures out==(if n==0 then 0 else length(s,n-1)+1)
= n
fn f(a:i8,b:u8,c:usize,s:Bytes,in xs:[i32],p:Pt,k:Kind,o:Option[u8],x:f64,in v:Vec[u8])->Unit
"""
        true = """1<=2<3 && !(1<=2<=1)
a/2==-2 && a%2==1 && trunc_div(a,2)==-1 && trunc_rem(a,2)==-1
c-10<0 && 18446744073709551615+1>usize.max && i8.min==-128
b*b*b*b*b*b*b*b*b>u64.max
~b==55 && b&15==8 && b|7==207 && b^b==0 && b<<1==144 && b>>3==25
~a==2 && a&3==1 && a>>1==-2 && -1&a==-3
1<<63==9223372036854775808
trailing_zeros(40)==3 && trailing_zeros(0)==64 && trailing_zeros(1<<63)==63 && trailing_zeros(~0)==0
all(0,xs.len,|i| xs[i]>=0) && all(5,2,|i| xs[i]==9) && all(0,s.len,|i| s[i]!=0)
s=="a\\n\\"b\\\\" && s[0]==97 && s[1..3]=="\\n\\"" && s.len==5
starts_with(s,1,"\\n") && !starts_with(s,9,"") && contains(s,98) && count_byte(s,34)==1
concat(s[0..1],byte(33),decimal(0-5))=="a!-5" && ascii_eq("aB","Ab") && is_ascii(s)
xs.len==0 ==> xs[0]==1
(xs.len>7 && xs[7]==1) || true
p.x==-1 && p==Pt(-1,2) && k==High(Pt(-1,2)) && k!=Low
match k { Low | Mid => false, High(q) => q.y==2 }
o==Some(7) && o!=None && (match o { None => 0, Some(n) => n+1 })==8
if a<0 then b==200 else false
double(c)==6 && odd(c)==3 && double(double(1))==4
x*2.0==3.0 && x/0.5>=3.0 && 0.1+0.2!=0.3
Pt(200,1)!=p && o!=Some(b+100) && k==High(Pt(~0,2))
!contains(s,300) && !contains(s,0-1) && widen(0-1)==-1
~u8(0)==255 && !(b>255) && same(~0)==255 && (if a<0 then ~0 else b)==255
p.y<<7==0 && s[0]<<1==194 && 0<~0==18446744073709551615
match o { None => false, Some(n) => n<<6==192 && ~n==248 }
after(b)==201 && stdout=="" && stderr==""
contains(v,10) && concat(v,"x")=="\\nx" && v=="\\n" && starts_with(v[0..1],0,"\\n")
length(s,5)==5 && length("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",100)==100
u8(b)==200 && widen(b)==200 && find_byte(s,0,98)==3""".splitlines()
        undefined = """xs[3]==0
xs.len==3 && xs[0-1]==0
s[2..9]==""
s[3..2]==""
a/0==1
b%(0-2)==1
trunc_div(a,0)==0
all(0,2,|i| xs[i+2]==9)
u8(b+100)==44
odd(2)==2
1<<64==0
trailing_zeros(0-1)==0
double(0-1)==0
u8(~0)==255
x/0.0>1e300
all(0,18446744073709551615,|i| xs[i]!=1)""".splitlines()
        unsupported = ["a==x", "unknown(a)", "missing==1", "a", "k<Low", "all(0,18446744073709551615,|i| i>=0)", "Some(1)==s"]
        path = self.write(source + "".join(f"  ensures {line}\n" for line in true + undefined + unsupported) + "= ()\n")
        program = Program(SLOPC, ROOT, path)
        fn = program.function("f")
        pt = Record(fn.params["p"], (-1, 2))
        values = {"a": -3, "b": 200, "c": 3, "s": b'a\n"b\\', "xs": (4, 0, 6), "p": pt,
                  "k": Case(fn.params["k"], "High", pt), "o": Case(fn.params["o"], "Some", 7), "x": 1.5,
                  "v": (10,)}
        contracts, scope = Contracts(program), after(fn, values, {})
        clauses = iter(fn.post)
        for text in true:
            with self.subTest(text):
                self.assertIs(contracts.holds(next(clauses), scope), True)
        for text in undefined:
            with self.subTest(text), self.assertRaises(Undefined):
                contracts.holds(next(clauses), scope)
        for text in unsupported:
            with self.subTest(text), self.assertRaises(Unsupported):
                contracts.holds(next(clauses), scope)

    # The type of each bit operation depends on where the values around it come from.
    WORDS = """type Maybe = Missing | Small(u8) | Wide(i16)
type Pt = {x:i8,y:u8}
type Line = {from:Pt,text:Bytes}
fn same(x:u8)->u8 !{} ensures out==x = x
fn wide(x:i16)->u32 !{} ensures out==(if x<0 then ~0 else 1<<9) = if x<0 then ~0 else 512
fn payload(m:Maybe)->i32 !{} ensures out==(match m { Missing => 0, Small(b) => b<<4, Wide(w) => ~w>>2 })
= match m { Missing => 0, Small(b) => i32(b<<4), Wide(w) => i32(~w>>2) }
fn built(n:u8)->u16 !{} ensures out==(match Small(n) { Small(b) => ~b, Missing => 0, Wide(w) => 1 }) = u16(~n)
fn argument(c:Bool,n:u8)->u8 !{} ensures out==same(if c then ~0 else n<<1) = if c then 255 else n<<1
fn nested(w:i16)->u32 !{} ensures out==wide(~w)&wide(~0) = if w>=0 then ~0 else 512
fn choice(c:Bool,n:u32)->u64 !{} ensures out==(if c then ~0 else 1<<40) && ~n<=u32.max = if c then ~0 else 1<<40
fn swapped(c:Bool,n:i8)->i8 !{} ensures (if c then ~7 else n^3)==out = if c then -8 else n^3
fn cells(s:Bytes,l:Line)->usize !{} requires s.len>2 && l.text.len>0
  ensures out==(s[1..3][0]<<3)+(l.text[0]&~l.from.y)+(~l.from.x&1) = {
  let t=l.text
  let p=l.from
  usize(s[1]<<3)+usize(t[0]&~p.y)+usize(~p.x&1)
}
"""

    def test_the_verifiers_evaluator_agrees(self):
        """Compare with lab/evaluate.py on random inputs and outcomes, some right and some wrong."""
        from lab import contracts as checked, evaluate, verified

        compared = {True: 0, False: 0}
        self.write(self.WORDS + "fn main()->Unit = ()\n", "words.slop")
        for name in ("words", "accept", "after_transfer", "byte_window", "cursor", "divide_or", "flags", "header",
                     "lower_bound", "midpoint", "pairs", "parity", "peek", "row_byte", "scale", "split", "swap"):
            root = self.work if name == "words" else CONTRACTS
            path = root / f"{name}.slop"
            command = verified.command_for(SLOPC, ROOT, path, root)
            data = verified.native([*command, "--proof-unit"])
            old = checked.Program(data)
            program = Program(SLOPC, ROOT, path, root)
            mine = Contracts(program)
            for target in old.functions.values():
                if target.file or target.symbol == "main" or not target.post or target.template:
                    continue
                fn = program.function(target.name)
                make = inputs.Generator(mine, fn, random.Random(3))
                for i in range(150):
                    values = make.input(i / 150)
                    given = {key: encode_for_verifier(program, values[key], ty) for key, ty in fn.params.items()}
                    with self.subTest(f"{name}.{fn.name}", values=values):
                        try:
                            allowed = inputs.permitted(mine, fn, values)
                        except TooLong:
                            continue
                        self.assertEqual(allowed, evaluate.admits(old, target, given))
                        if not allowed:
                            continue
                        slots = {**{key: fn.params[key] for key in fn.writable}, "out": fn.result}
                        slots = {key: ty for key, ty in slots.items() if ty.kind != "unit"}
                        outcome = {key: make.value(ty) for key, ty in slots.items()}
                        if i % 2:
                            result = evaluate.call(old, target, given)
                            outcome = {key: decode(program, result[key], ty, key) for key, ty in slots.items()}
                        raw = {key: encode_for_verifier(program, outcome[key], ty) for key, ty in slots.items()}
                        try:
                            verdict = mine.first_broken(fn.post, after(fn, values, outcome)) is None
                        except TooLong:
                            continue
                        self.assertEqual(verdict, evaluate.permits(old, target, given, raw))
                        compared[verdict] += 1
        self.assertGreater(min(compared.values()), 300, compared)

    def test_repair_reaches_narrow_contracts(self):
        source = """fn f(in xs ys:Vec[u32],n:u64,s t:Bytes)->Unit
  requires xs.len==ys.len && xs.len>=4 && all(1,xs.len,|i| xs[i-1]<=xs[i])
  requires 4000000000<=n<=4000000100 && n%4==1
  requires s==t || s.len==t.len+1
= ()
"""
        program = Program(SLOPC, ROOT, self.write(source))
        fn, contracts = program.function("f"), Contracts(program)
        make = inputs.Generator(contracts, fn, random.Random(1))
        found = [make.repair(make.input(0.5), 2000) for _ in range(40)]
        found = [values for values in found if values is not None]
        self.assertGreater(len(found), 35)
        for v in found:
            self.assertTrue(len(v["xs"]) == len(v["ys"]) >= 4 and list(v["xs"]) == sorted(v["xs"]))
            self.assertTrue(4000000000 <= v["n"] <= 4000000100 and v["n"] % 4 == 1)
            self.assertTrue(v["s"] == v["t"] or len(v["s"]) == len(v["t"]) + 1)
            self.assertIsNone(contracts.first_broken(fn.pre, entry(fn, v)))


def encode_for_verifier(program, value, ty):
    """The verifier's reports describe text by its bytes."""
    if ty.kind in ("bytes", "byte_vec", "vec", "slice"):
        return {"len": len(value), "default": 0, "items": [[i, x] for i, x in enumerate(value) if x]}
    if ty.kind == "record":
        return {name: encode_for_verifier(program, item, part)
                for item, (name, part) in zip(value.values, program.fields(ty).items())}
    if ty.kind in ("union", "result") and value.payload is not None:
        return {value.label: encode_for_verifier(program, value.payload, program.variants(ty)[value.label])}
    return value.label if ty.kind in ("union", "result") else value


class ExampleTests(FuzzCase):
    """The contracts of verified examples hold for every input, so any failure here is a mistake in this tool."""

    def quiet(self, part):
        functions = []
        for path in sorted(CONTRACTS.glob("*.slop"))[part::3]:
            program = Program(SLOPC, ROOT, path)
            functions += [(f"{path.stem}.{name}", program, name) for name, decl in program.entry.functions.items()
                          if decl.module is program.entry and name != "main" and not decl.generics
                          and any(clause.kind in ("requires", "ensures") for clause in decl.parts)]
        refused = []

        def check(label, program, name):
            if label == "parcels.total":
                # Only contracts call this helper. Running it as native code
                # now works on both sides of the old depth limit.
                for size in (511, 512):
                    options = fuzz.parser().parse_args([str(program.path), "--json", "--input",
                                                        json.dumps({"weights": [0] * size})])
                    report, status = fuzz.test(program, name, options)
                    self.assertEqual(status, 0, report)
                return
            options = fuzz.parser().parse_args([str(program.path), "--json", "--runs", "100"])
            try:
                report, status = fuzz.test(program, name, options)
                self.assertEqual(status, 0, report)
            except Unsupported as exc:
                refused.append((label, str(exc)))
        self.each(functions, check)
        self.assertLess(len(refused), len(functions) // 4, refused)

    def test_verified_programs_raise_no_alarm(self):
        """The verifier proves each of these. An earlier version of this tool misread their contracts."""
        option = "type Option[T] = None | Some(T)\n"
        cases = (
            ("a payload out of range", option + "fn f(n:u8)->Option[u8] !{}\n  ensures out==Some(n+1) || n==255 && out==None\n"
             "= if n==255 then None else Some(n+1)\n"),
            ("bits of a payload", option + "fn f(o:Option[u8])->usize !{}\n"
             "  ensures match o { None => out==0, Some(q) => out==q<<1 }\n= match o { None => 0, Some(q) => usize(q<<1) }\n"),
            ("bits of a field", "type P = {data:Bytes,at:usize}\nfn f(p:P)->usize !{}\n  requires p.data.len>0\n"
             "  ensures out==p.data[0]<<4\n= {\n  let d=p.data\n  usize(d[0]<<4)\n}\n"),
            ("bits of a conversion", "fn f(n:u8)->usize !{}\n  ensures out==~u8(0)-n\n= usize(~n)\n"),
            ("bits of a choice", "fn f(c:Bool)->u64 !{}\n  ensures out==(if c then ~0 else 0)\n= if c then ~0 else 0\n"),
            ("bits of an argument", "fn same(x:u8)->u8 !{}\n  ensures out==x\n= x\n"
             "fn f(c:Bool)->u8 !{}\n  ensures out==same(~0)\n= 255\n"),
            ("a byte out of range", "fn f(in xs:[u8],c:u8)->Bool !{}\n  ensures out==contains(xs,c+1)\n"
             "= if c==255 then false else contains(xs,c+1)\n"),
            ("bits of a parameter called out", "fn f(out:u8,mut n:u8)->u32 !{state}\n  requires ~out<=250 && n<5\n"
             "  ensures n<=250\n= {\n  n=~out\n  7\n}\n"),
            ("a rule of an argument", "type Span = private {lo:usize,hi:usize} where lo<=hi\n"
             "fn f(in xs:[u8],s:Span)->u8 !{}\n  requires s.hi<=xs.len\n  requires xs[s.lo..s.hi].len>0\n"
             "  ensures out==xs[s.lo]\n= xs[s.lo]\n"),
        )

        def check(label, source):
            path = self.write(source + "fn main()->usize !{}\n  ensures out==0\n= 0\n", f"{label}.slop")
            run = subprocess.run([ROOT / "slop", "check", path], capture_output=True, text=True, timeout=120,
                                 env=dict(os.environ, SLOPC=str(SLOPC)))
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.one(path.read_text(), "f", status=0, name=f"{label}.slop")
        self.each(cases, check)

    def test_first_part(self):
        self.quiet(0)

    def test_second_part(self):
        self.quiet(1)

    def test_third_part(self):
        self.quiet(2)


if __name__ == "__main__":
    unittest.main()
