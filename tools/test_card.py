"""Compile the examples on the language card and check the habits it warns about."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SLOPC = os.environ.get("SLOPC", ROOT / "build/slopc")
CARD = (ROOT / "design/card.md").read_text()
MAIN = "\nfn main()->Unit = ()\n"
USES = "use std.option.{Option}\n"


class CardTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def compile(self, source):
        path = self.root / "card.slop"
        path.write_text(source)
        for name in re.findall(r"use compiler\.(\w+)", source):
            (self.root / "compiler").mkdir(exist_ok=True)
            shutil.copy(ROOT / f"compiler/{name}.slop", self.root / "compiler")
        return subprocess.run([SLOPC, "--no-verify", "--file", path, "--std-root", ROOT / "std"], capture_output=True, timeout=30)

    def run_program(self, source):
        result = self.compile(source)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        binary = self.root / "card"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-I", ROOT / "bootstrap", "-pthread", "-x", "c", "-", "-lm", "-o", binary],
                       input=result.stdout, check=True, timeout=60)
        return subprocess.run([binary], capture_output=True, timeout=10)

    def test_every_example_compiles(self):
        native, lab = CARD.split("## Scalar lab")
        blocks = re.findall(r"```slop\n(.*?)```", native, re.S)
        self.assertGreater(len(blocks), 15)
        for block in blocks:
            with self.subTest(block=block):
                # The second half of an example can use what the first half declares.
                helper = re.search(r"(?m)^fn accept.*?^}\n", native, re.S)[0] if "accept(src" in block and "fn accept" not in block else ""
                result = self.compile(block + helper + ("" if "fn main" in block else MAIN))
                self.assertEqual((result.returncode, result.stderr.decode()), (0, ""))
        for block in re.findall(r"```slop\n(.*?)```", lab, re.S):
            with self.subTest(block=block):
                self.assertIn(block, [(ROOT / f"examples/{name}.slop").read_text() for name in ("mid", "transfer")])

    def test_a_cursor_moves_in_the_body_of_a_loop(self):
        blocks = re.findall(r"```slop\n(.*?)```", CARD, re.S)
        reader = "".join(block for block in blocks if "fn accept" in block or "fn signs" in block)
        used = 'fn main()->Unit = {\n  let mut at=0\n  print_num(signs("+++x",mut at))\n  print_num(at)\n}\n'
        self.assertEqual(self.run_program(reader + used).stdout, b"3\n3\n")
        moved = ('fn main()->Unit = {\n  let src="+++x"\n  let mut at=0\n'
                 '  while accept(src,mut at,43) decreases src.len-at { print_num(at) }\n}\n')
        stopped = self.run_program(reader + moved)
        self.assertEqual(stopped.returncode, 2)
        self.assertIn(b"loop measure did not decrease", stopped.stderr)

    def test_the_habits(self):
        pair = "type P = {x:usize,y:usize}\n"
        # Each row holds the declarations, the habit and what the card says to write instead.
        for before, habit, fixed in (
                ("fn f(c:Bool)->usize = {\n", "let x = if c { 1 } else { 2 }\nx", "let x=if c then 1 else 2\nx"),
                ("fn f(mut xs:Vec[u8])->Unit = {\n", "xs[0]=1", "xs.set(0,1)"),
                (pair + "fn f(mut p:P)->Unit = {\n", "p.x=1", "p=P(1,p.y)"),
                ("fn f(mut xs:Vec[u8])->Unit = {\n", "xs.set(0,xs[0]+1)", "let v=xs[0]\nxs.set(0,v+1)"),
                ("fn g(mut xs:Vec[u8],n:usize)->Unit = xs.clear()\nfn f(mut xs:Vec[u8])->Unit = {\n", "g(mut xs,xs.len)",
                 "let n=xs.len\ng(mut xs,n)"),
                ("fn f(m:usize)->usize = {\nlet mut n=m\n", "n += 1\nn", "n=n+1\nn"),
                ("fn f(x:usize)->u32 = {\n", "x as u32", "u32(x)"),
                ("fn f(in xs:[u8])->usize = {\n", "xs.len()", "xs.len"),
                ("fn g(mut n:usize)->Unit = { n=1 }\nfn f(mut n:usize)->Unit = {\n", "g(&mut n)", "g(mut n)"),
                ("fn f()->usize = {\n", "'a'", "97"), ("fn f()->usize = {\n", "0x41", "65"), ("fn f()->usize = {\n", "1_000", "1000"),
                ("fn f()->Unit = {\n", "let n=1u32", "let n:u32=1"),
                ("fn f(in xs:[u8])->Unit = {\n", "for x in xs { print_num(x) }", "for i in 0..xs.len { print_num(xs[i]) }"),
                ("fn f(n:usize)->Unit = {\n", "for i in 0..=n { print_num(i) }", "for i in 0..n+1 { print_num(i) }"),
                ("fn f(m:usize)->Unit = {\nlet mut n=m\n", "while n>0 { n=n-1 }", "while n>0 decreases n { n=n-1 }"),
                ("fn f(m:usize)->Unit = {\nlet mut n=m\n", "loop { break }", "while true decreases n { break }"),
                (USES + "fn f(o:Option[u8])->u8 = {\n", "match o { Some(x) => x, _ => 0 }", "match o { Some(x) => x, None => 0 }"),
                (USES + "fn f(o:Option[u8])->Unit = {\n", "if let Some(x)=o { print_num(x) }",
                 "match o { Some(x) => print_num(x), None => () }"),
                ("fn f()->Unit = ()\ntype Size = {w:u32,h:u32}\nfn g(s:Size)->Unit = {\n",
                 "()\n}\ntype Shape = Box(u32,u32)\nfn h()->Unit = {", "()\n}\ntype Shape = Box(Size)\nfn h()->Unit = {"),
                ("fn f(in xs:[u16])->usize = {\n", "let w=xs[1..]\nw.len", "let w=xs[1..xs.len]\nw.len"),
                ("fn f(mut xs:Vec[u8])->Unit = {\n", "xs.pop()\nxs.clear()", "let ignored=xs.pop()\nxs.clear()"),
                ("fn f(x:usize)->usize = {\nlet y=x\n", "let y=2\ny", "let z=2\nz"),
                (USES + "fn f(o:Option[u8])->u8 = {\nlet x:u8=1\n", "match o { Some(x) => x, None => 0 }",
                 "match o { Some(n) => n+x, None => 0 }"),
                ("fn f(a b:usize)->usize = {\n", "min(a,b)", "if a<b then a else b"),
                ("fn f(x:i64)->i64 = {\n", "x.abs()", "if x<0 then -x else x"),
                ("fn g(a b:usize)->usize = a+b\nfn f()->usize = {\n", "g(1,2,)", "g(1,2)"),
                ("fn f(a b:usize)->usize = {\n", "a\n+b", "a+\nb"),
                ("fn f()->Unit = {\n", "return", "return ()"),
                ("fn g(in xs:[u16])->usize = xs.len\nfn h()->Vec[u16] = Vec[u16]()\nfn f()->usize = {\n", "g(h())", "let v=h()\ng(v)"),
                ("fn f()->Vec[u8] = {\nlet mut xs=Vec[u8]()\n", "xs=Vec[u8]()\nmove(xs)", "xs.clear()\nmove(xs)")):
            with self.subTest(habit=habit):
                self.assertEqual(self.compile(before + habit + "\n}" + MAIN).returncode, 1)
                result = self.compile(before + fixed + "\n}" + MAIN)
                self.assertEqual((result.returncode, result.stderr.decode()), (0, ""))

    def test_the_names(self):
        words = re.search(r"Reserved keywords are `([a-z ]+)`", CARD)[1].split()
        tokenizer = (ROOT / "compiler/tokenizer.slop").read_text()
        rule = tokenizer[tokenizer.index("fn keyword("):tokenizer.index("fn word(")]
        self.assertEqual(sorted(words), sorted(re.findall(r'w=="(\w+)"', rule)))
        folds = (ROOT / "compiler/parallel.slop").read_text().split("fn fold_effects(")[0]
        taken = re.search(r"The names that stay reserved are (.*?)\. A case", CARD)[1]
        self.assertEqual(sorted(set(re.findall(r"`([a-z]\w+)`", taken))), sorted(set(re.findall(r'n=="(\w+)"', folds))))
        for name in re.findall(r"`(\w+)`", taken):
            generic = "[T]" if name == "Result" else ""
            kind = f"fn {name}()->Unit = ()" if name[0].islower() else f"type {name}{generic} = One"
            with self.subTest(name=name):
                self.assertIn(f"{name} is a built-in".encode(), self.compile(kind + MAIN).stderr)
        self.assertEqual(self.compile("type Buffer = Bool(Bool) | Bytes(Bytes) | Unit\nfn contains(old:Buffer)->Buffer = {\n"
                                      "  let out=old\n  out\n}" + MAIN).stderr, b"")


if __name__ == "__main__":
    unittest.main()
