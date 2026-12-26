"""Formatting changes spaces and blank lines, and nothing else."""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPILER = os.environ.get("SLOPC", str(ROOT / "build/slopc"))
TOKEN = re.compile(rb'[ \t]+|\r\n|[\r\n]|//[^\r\n]*|[A-Za-z_0-9]+(?:\.[0-9]+)?|"(?:\\.|[^"\\\r\n])*"'
                   rb'|==>|[=!<>]=|[=\-|]>|[+\-*][?%|]|&&|\|\||\.\.|<<|>>|.', re.S)


def sources():
    for folder, inner, names in os.walk(ROOT):
        inner[:] = sorted(name for name in inner if not name.startswith(".") and name != "build")
        yield from (Path(folder, name) for name in sorted(names) if name.endswith(".slop"))


def tree(source):
    """The compiler's own syntax tree, with the text of each leaf and no offsets."""
    result = subprocess.run([COMPILER, "--tree"], input=source, capture_output=True, timeout=30)
    if result.returncode:
        return None
    rows = (row.split() for row in result.stdout.splitlines())
    return [(event, kind, count, source[int(lo):int(hi)] if event == b"L" else b"")
            for event, lo, hi, count, kind in rows]


class FormatTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="slop fmt ")))
        cls.exe = cls.work / "build/slop-fmt"
        cls.exe.parent.mkdir()
        generated = subprocess.run([COMPILER, "--root", ROOT, "--file", ROOT / "tools/fmt.slop"],
                                   capture_output=True, check=True, timeout=30).stdout
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O1", "-DSLOP_RECURSION_LIMIT=100000",
                        "-I", ROOT / "bootstrap", "-pthread", "-x", "c", "-", "-lm", "-o", cls.exe],
                       input=generated, check=True, timeout=120)
        (cls.work / "tools").mkdir()
        shutil.copy(ROOT / "slop", cls.work)
        shutil.copy(ROOT / "tools/fmt.py", cls.work / "tools")

    def run_native(self, source):
        return subprocess.run([self.exe], input=source, capture_output=True, timeout=30)

    def layout(self, source):
        result = self.run_native(source)
        self.assertEqual((result.returncode, result.stderr), (0, b""), source)
        return result.stdout

    def check(self, before, after):
        self.assertEqual(self.layout(before.encode()).decode(), after)
        self.assertEqual(self.layout(after.encode()).decode(), after)

    def compare(self, source):
        """Return the parse tree before and after, the result and the result of doing it again."""
        before = tree(source)
        if before is None:
            return None
        first = self.run_native(source)
        return before, tree(first.stdout), first, self.run_native(first.stdout)

    def compare_all(self, inputs):
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            yield from pool.map(self.compare, inputs)

    def same_program(self, before, after, first, second):
        self.assertEqual((first.returncode, first.stderr), (0, b""))
        self.assertEqual(after, before)
        self.assertEqual(second.stdout, first.stdout)

    def test_every_source_keeps_its_tree(self):
        """New syntax needs a rule here as well as in compiler/parser.slop."""
        found = list(sources())
        self.assertGreater(len(found), 300)
        texts = [path.read_bytes() for path in found]
        for path, source, result in zip(found, texts, self.compare_all(texts)):
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertIsNotNone(result)
                self.same_program(*result)
                notes = [[line[line.index(b"//"):].rstrip() for line in text.splitlines() if b"//" in line]
                         for text in (source, result[2].stdout)]
                self.assertEqual(*notes)

    def test_only_tokens_and_line_breaks_matter(self):
        rng = random.Random(7)
        for name in ("std/map.slop", "std/history.slop", "examples/contracts/lower_bound.slop",
                     "examples/stream.slop", "apps/grep/search.slop", "apps/json/eval.slop", "tools/fmt.slop"):
            source = (ROOT / name).read_bytes()
            laid = self.layout(source)
            # The jumbled copies below have no single spaces, so they get two.
            wide = re.sub(rb"(?m)^ +", lambda m: m[0] if self.unit(laid) == 2 else m[0] * 2, laid)
            for attempt in range(4):
                mixed, fresh, gap = [], True, False
                for token in TOKEN.findall(source):
                    if token.isspace() and token.strip(b" \t") == b"":
                        gap = True
                        continue
                    if token in (b"\n", b"\r\n", b"\r"):
                        mixed.append(rng.choice([b"\n", b" \n", b"\r\n", b"\t\r\n"]))
                        fresh, gap = True, False
                        continue
                    if fresh:
                        mixed.append(b" " * rng.choice([0, 2, 3, 5]))
                    elif gap or rng.random() < 0.3:
                        mixed.append(rng.choice([b" ", b"   ", b"\t"]))
                    mixed.append(token)
                    fresh = gap = False
                with self.subTest(name=name, attempt=attempt):
                    self.assertEqual(self.layout(b"".join(mixed)), wide)

    def unit(self, laid):
        return min(len(line) - len(line.lstrip()) for line in laid.splitlines() if line.startswith(b" "))

    def test_edited_programs_agree_with_the_compiler(self):
        """If the compiler can parse it, so can the formatter, to the same tree."""
        rng = random.Random(11)
        extra = (rb'( ) [ ] { } , . : = == | || |> && ! - ~ +? *% ? .. => -> & << ==> "s" 1 f old out in mut'
                 rb' let if then else match return break move true () scratch prove where static').split()
        breaks = [b"\n", b"\n\n", b" // note\n"]
        parts = []
        for name in ("std/map.slop", "std/iter.slop", "examples/generics.slop", "examples/commands.slop",
                     "examples/permissions.slop", "examples/contracts/lower_bound.slop", "examples/contracts/trees.slop",
                     "examples/contracts/charge.slop", "apps/csv/columns.slop", "compiler/tokenizer.slop"):
            parts += re.split(rb"(?m)^(?=(?:pub )?(?:fn|type) )", (ROOT / name).read_bytes())[1:]
        inputs = []
        for attempt in range(500):
            tokens = TOKEN.findall(rng.choice(parts))
            for change in range(rng.choice([1, 1, 2])):
                at = rng.randrange(len(tokens))
                kind = rng.randrange(3)
                word = rng.choice(rng.choice([extra, breaks]))
                tokens[at:at + (kind == 1)] = [] if kind == 1 else [b" ", word, b" "]
            inputs.append(b"".join(tokens))
        results = [(source, result) for source, result in zip(inputs, self.compare_all(inputs)) if result]
        self.assertGreater(len(results), 150)
        for source, result in results:
            with self.subTest(source=source):
                self.same_program(*result)

    def test_spacing(self):
        for before, after in [
            ("let n  =  0", "let n=0"),
            ("let mut n:usize = a + b * c", "let mut n:usize=a+b*c"),
            ("f ( a , mut b.c , ! d )", "f(a,mut b.c,!d)"),
            ("a . b [ i ] . push ( 1 )", "a.b[i].push(1)"),
            ("a.b = c [ 0 .. n ]", "a.b=c[0..n]"),
            ("swap( mut a [ 1 .. a . len ] , 0 )", "swap(mut a[1..a.len],0)"),
            ("swap(0,mut r.xs[ lo+1..hi*2 ])", "swap(0,mut r.xs[lo+1..hi*2])"),
            ("return( 1 )", "return (1)"),
            ("let x=a&&! b||c==d", "let x=a && !b || c==d"),
            # An operator never looks tighter than one inside its operands.
            ("let x=a|b==c&d", "let x=a | b == c&d"),
            ("let x=a|(b|c)==0", "let x=a | (b | c) == 0"),
            ("let x=a+?b*c", "let x=a +? b*c"),
            ("let x=(a*?b)?+?c", "let x=(a *? b)? +? c"),
            ("let x=a[b+?1..n]", "let x=a[b +? 1 .. n]"),
            ("let x=a&b==0", "let x=a&b==0"),
            ("let x=a&1<<n!=0", "let x=a & 1<<n != 0"),
            ("let x=a+7&~7", "let x=a+7 & ~7"),
            ("let x=a- -b*- 1", "let x=a- -b* -1"),
            ("let x=a== -1&&- a<b", "let x=a== -1 && -a<b"),
            ("let x=if(a)then(b)else- 1", "let x=if (a) then (b) else -1"),
            ("let x=xs|>keep(|x|x>0)|>sum[u8]?", "let x=xs |> keep(|x| x>0) |> sum[u8]?"),
            ("let x=f(||1,|a  b|a)", "let x=f(|| 1,|a b| a)"),
            ("match x{A=>1,B|C=>2,D(n)=>{n}}", "match x { A => 1, B | C => 2, D(n) => { n } }"),
            ("match x{A( )=>1,B|C ()=>2,D( )|E=>{f()}}", "match x { A() => 1, B | C() => 2, D() | E => { f() } }"),
            ("match x{A(\n)=>1,B|C(\n\n)=>2,D(n)=>0}", "match x { A(\n  ) => 1, B | C(\n  ) => 2, D(n) => 0 }"),
            ("match x{A( // a\n)=>1,B|C( // c\n)=>2}", "match x { A( // a\n  ) => 1, B | C( // c\n  ) => 2 }"),
            ("if a{b()}else if c then{d()}else{}", "if a { b() } else if c then { d() } else {}"),
            ("scratch{f()}", "scratch { f() }"),
            ("ghost g=old( x )", "ghost g=old(x)"),
            ("prove a==>b", "prove a ==> b"),
            ("while a<b invariant c decreases b-a{a=a+1}", "while a<b invariant c decreases b-a { a=a+1 }"),
            ("for i in 0 .. n{f(i)}", "for i in 0..n { f(i) }"),
            ("for i in a||b..n{f(i)}", "for i in a || b .. n { f(i) }"),
            ("let r=Vec [ u8 ] ( )", "let r=Vec[u8]()"),
            ("let r=1.5e-3", "let r=1.5e-3"),
        ]:
            with self.subTest(before=before):
                self.check(f"fn f(a:T)->U={{\n{before}\n}}", f"fn f(a:T)->U = {{\n  {after}\n}}\n")

    def test_declarations(self):
        self.check("use a . b.{ c , d }", "use a.b.{c,d}\n")
        self.check("fn a()->Unit={} fn b()->Unit=c", "fn a()->Unit = {} fn b()->Unit = c\n")
        self.check("pub  type T[ A , B:Copy ]={a : A,b:Vec[ B ]}", "pub type T[A,B:Copy] = {a:A,b:Vec[B]}\n")
        self.check("type T=private{a:u8} where a<9", "type T = private {a:u8} where a<9\n")
        self.check("type T=A|B( u8 )|C", "type T = A | B(u8) | C\n")
        self.check("type T=static fn( )->Unit!{ io,fs }", "type T = static fn()->Unit !{io,fs}\n")
        self.check("pub fn f[ T ](in a b:[ T ],mut c:Vec[T])->T!{}=c", "pub fn f[T](in a b:[T],mut c:Vec[T])->T !{} = c\n")

    def test_line_breaks_stay_and_indentation_follows(self):
        self.check('''fn total(rows:Rows,
limit:usize
)->usize
requires limit>0 &&
limit<9
ensures match out{
Ok(n)=>n<limit,
Err(e)=>
false
}
={
let first=if limit==1 then 0
else if limit==2 then 1
else 2
let sum=rows|>pick(
|r|r.size)
|>add(0)
if sum>limit||
sum==0{
stop(rows,
|r|{
r.size
})
}else{ go() }
while a<b
invariant a<=b
decreases b-a{
a=a+1
}
f((a||
b)&&
c)
}''', '''fn total(rows:Rows,
    limit:usize
)->usize
  requires limit>0 &&
    limit<9
  ensures match out {
    Ok(n) => n<limit,
    Err(e) =>
      false
  }
= {
  let first=if limit==1 then 0
    else if limit==2 then 1
    else 2
  let sum=rows |> pick(
    |r| r.size)
    |> add(0)
  if sum>limit ||
      sum==0 {
    stop(rows,
      |r| {
        r.size
      })
  } else { go() }
  while a<b
    invariant a<=b
    decreases b-a {
    a=a+1
  }
  f((a ||
    b) &&
    c)
}
''')

    def test_continued_lines_stand_apart_from_what_follows(self):
        self.check("fn f(a:T,\nb:U)->V={\ng()\n}", "fn f(a:T,\n    b:U)->V = {\n  g()\n}\n")
        self.check("fn f(a:T)->V\n!{io}={\ng()\n}", "fn f(a:T)->V\n    !{io} = {\n  g()\n}\n")
        self.check("type T[\nA:Copy\n+B,\nC\n]={\na:\nA\n}", "type T[\n  A:Copy\n    +B,\n  C\n] = {\n  a:\n    A\n}\n")
        for before, after in [
            ("if a&&(b||\nc){\ng()\n}", "if a && (b ||\n      c) {\n    g()\n  }"),
            ("while a decreases b+\n1{\ng()\n}", "while a decreases b+\n      1 {\n    g()\n  }"),
            ("let x=if a then f(b,\nc)\nelse d", "let x=if a then f(b,\n      c)\n    else d"),
            ("if a{b}else{c}||\nd", "if a { b } else { c } ||\n    d"),
            ("match a{\nA=>1\n,B=>2\n,C=>3\n}", "match a {\n    A => 1\n    , B => 2\n    , C => 3\n  }"),
        ]:
            with self.subTest(before=before):
                self.check(f"fn f(a:T)->U={{\n{before}\n}}", f"fn f(a:T)->U = {{\n  {after}\n}}\n")

    def test_braces_and_else_line_up(self):
        for before, after in [
            ("if a\n{\nb\n}", "if a\n  {\n    b\n  }"),
            ("while a\ndecreases b\n{\nc\n}", "while a\n    decreases b\n  {\n    c\n  }"),
            ("for i in a..b\n{\nc\n}", "for i in a..b\n  {\n    c\n  }"),
            ("let x=if a then{\nb\n}\nelse{\nc\n}", "let x=if a then {\n    b\n  }\n  else {\n    c\n  }"),
            ("let x=if a{\nb\n}\nelse if c then d\nelse e", "let x=if a {\n    b\n  }\n  else if c then d\n  else e"),
            ("let x=if a{b}\nelse{c}", "let x=if a { b }\n    else { c }"),
            ("let x=if a then if b then 1\nelse 2\nelse 3", "let x=if a then if b then 1\n      else 2\n    else 3"),
        ]:
            with self.subTest(before=before):
                self.check(f"fn f(a:T)->U={{\n{before}\n}}", f"fn f(a:T)->U = {{\n  {after}\n}}\n")

    def test_body_below_its_signature(self):
        self.check("fn f(a:Bool)->usize=\nif a then 1\nelse 2", "fn f(a:Bool)->usize =\n  if a then 1\n  else 2\n")
        self.check("fn f(a:Bool)->usize=if a then 1\nelse 2", "fn f(a:Bool)->usize = if a then 1\n  else 2\n")
        self.check("fn f(a:T)->usize=match a{\nA=>1,\nB=>2\n}", "fn f(a:T)->usize = match a {\n  A => 1,\n  B => 2\n}\n")

    def test_comments_and_blank_lines(self):
        self.check('''

//first  //  "words"\t
//

type T={//fields


a:u8, // a  b


b:u8
      // last

}
fn f(a:T)->Unit={

    // one


    g(a) //two


    // three

}
// end


''', '''//first  //  "words"
//

type T = { //fields
  a:u8, // a  b

  b:u8
  // last
}
fn f(a:T)->Unit = {
  // one

  g(a) //two

  // three
}
// end
''')
        self.check("", "")
        self.check(" \n\t\n", "")
        self.check("// only", "// only\n")

    def test_line_endings_and_text(self):
        self.check('fn f()->Bytes={\r\n\tg("a\\"//  b\t é")\r\r\n\n  // é 🐉\r\n  ""}',
                   'fn f()->Bytes = {\n  g("a\\"//  b\t é")\n\n  // é 🐉\n  "" }\n')

    def test_most_lines_choose_the_indentation(self):
        one = "type T = A |\n B\nfn f(a:T)->Unit = {\n g()\n if a==A {\n  h()\n }\n}\n"
        two = re.sub("(?m)^( +)", r"\1\1", one)
        self.check(one, one)
        for width in ("  ", "    ", "\t", " \t", ""):
            with self.subTest(width=width):
                self.check(re.sub("(?m)^ +", width, one), two)
        self.check(two.replace("\n  g", "\n g"), two)
        self.check(one.replace("\n B", "\n   B"), one)

    def test_errors_name_the_place_and_print_nothing(self):
        for source, error in [
            (b"fn f()->Unit = {\n  g(\n}\n", b"3:1: expected an expression here, found }\n"),
            (b"fn f()->Unit = a b\n", b"1:18: expected fn or type here, found b\n"),
            (b"fn f()->Unit = {\n a b\n}\n", b"2:4: expected a new line or } here, found b\n"),
            (b"fn f()", b"1:7: expected -> here, found the end of the file\n"),
            (b"fn f()->Unit = {\r\n\r\n", b"3:1: expected } here, found the end of the file\n"),
            (b'fn f()->Unit = g("a" "b")', b"1:22: expected ) here, found a string\n"),
            (b"fn if()->Unit = ()", b"1:4: expected a name here, found if\n"),
            (b"fn f()->Unit = {\n while a { }\n}", b"2:10: expected decreases here, found {\n"),
            (b'// \xc3\xa9\nfn f()->Bytes = "a\\q"', b"2:17: invalid escape\n"),
            (b'fn f()->Bytes = "a\n"', b"1:17: unclosed string\n"),
            ("fn f()->Bytes = é".encode(), b"1:17: invalid character\n"),
            (b"fn f()->Unit = ()\n// \xff\n", b"2:4: invalid UTF-8\n"),
        ]:
            with self.subTest(source=source):
                result = self.run_native(source)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", error))

    def test_lists_indices_and_slices(self):
        for source in (
                "type T = A | B()", "fn f(a:Vec[])->Unit = ()", "type T = {}", "type T = private {}", "type T = opaque {}",
                "use a.b.{}", "type T[] = A", "fn f[]()->Unit = ()",
                "fn f(in a:[])->T=a", "fn f(mut a:[T,U])->T=a", "fn f()->T=g[]()", "fn f()->T=a |> g[]",
                *("fn f(a b:T)->U = " + expr for expr in (
                    "a[]", "a[i,j]", "a[0..1].f(1)", "a.b[0..1].f(1)", "g(a[i]).f()",
                    "{ a[0..1] = b }", "{ a.b[0..1] = c }", "{ a.b[i] = x }", "{ a[i][j] = x }", "{ a }.f()"))):
            with self.subTest(source=source):
                self.assertIsNone(tree(source.encode()))
                result = self.run_native(source.encode())
                self.assertEqual((result.returncode, result.stdout), (1, b""))
        for source in (
                "type T=static fn()->Unit !{}", "fn f()->Unit !{}=()", "fn f(in a:[Vec[T,U]],mut b:[T])->T=a",
                "fn f(x:T)->usize = match x { A() => 1 }",
                *("fn f(a:T)->T = " + expr for expr in (
                    "g(mut a[0])", "g(mut a.b[0])", "a.f(mut b[0])", "a |> g(mut b[0])", "g(mut a[T])",
                    "g(mut a[b[i..j]])",
                    "g()", "g(mut a.b.c)", "g(mut a.b[lo+?1..hi*2])", "g(mut a[lo // first\n..hi])",
                    "a[i..j][k].f()", "{ a[i..j].field=x }", "(a[i..j])[k]", "a[b[i..j]].f()", "{ a[b[i..j]]=x }"))):
            with self.subTest(source=source):
                same = self.compare(source.encode())
                self.assertIsNotNone(same)
                self.same_program(*same)

    def test_deep_nesting(self):
        for depth in (120, 2000):
            source = b"fn f()->Unit = " + b"g(" * depth + b"1" + b")" * depth + b"\n"
            self.assertEqual(self.layout(source), source)
        chain = b"fn f(a:usize)->usize = " + b"if a==1 then 2 else " * 5000 + b"3\n"
        self.assertEqual(self.layout(chain), chain)

    # The rest run the launcher from another directory.
    def slop(self, *args, source=b"", status=0, cwd=None, **env):
        result = subprocess.run([self.work / "slop", "fmt", *args], input=source, capture_output=True, timeout=30,
                                cwd=cwd or self.folder, env={**os.environ, "PYTHON": sys.executable, **env})
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop files ")))

    def write(self, name, text):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    UGLY, NEAT = "fn f()->Unit=g( 1 )\n", "fn f()->Unit = g(1)\n"

    def test_standard_input_needs_no_python(self):
        result = self.slop(source=self.UGLY.encode(), PYTHON="/no-python")
        self.assertEqual((result.stdout, result.stderr), (self.NEAT.encode(), b""))
        self.slop(source=b"fn", status=1, PYTHON="/no-python")
        self.assertEqual(self.slop("--check", source=self.UGLY.encode(), status=1).stdout, b"<stdin>\n")
        self.assertEqual(self.slop("--check", source=self.NEAT.encode()).stdout, b"")

    def test_formats_in_place_once(self):
        path = self.write("a b.slop", self.UGLY)
        neat = self.write("neat.slop", self.NEAT)
        path.chmod(0o640)
        before = neat.stat()
        self.assertEqual(self.slop("a b.slop", "neat.slop", "./a b.slop").stdout, b"formatted a b.slop\n")
        self.assertEqual(path.read_text(), self.NEAT)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        self.assertEqual((neat.stat().st_ino, neat.stat().st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        self.assertEqual(self.slop("a b.slop").stdout, b"")
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["a b.slop", "neat.slop"])

    def test_check_and_diff_leave_files_alone(self):
        path = self.write("one.slop", "fn a()->Unit = ()\n" * 9 + self.UGLY.rstrip())
        text = path.read_text()
        self.assertEqual(self.slop("--check", "one.slop", status=1).stdout, b"one.slop\n")
        os.link(path, self.folder / "a b.slop")
        self.assertTrue(self.slop("--diff", "a b.slop", status=1).stdout.startswith(b"--- a b.slop\t\n+++ a b.slop\t\n"))
        self.assertEqual(self.slop("--diff", "one.slop", status=1).stdout.decode(), '''--- one.slop
+++ one.slop
@@ -7,4 +7,4 @@
 fn a()->Unit = ()
 fn a()->Unit = ()
 fn a()->Unit = ()
-fn f()->Unit=g( 1 )
\\ No newline at end of file
+fn f()->Unit = g(1)
''')
        self.assertEqual(path.read_text(), text)
        path.write_text(self.NEAT)
        for option in ("--check", "--diff"):
            self.assertEqual(self.slop(option, "one.slop").stdout, b"")
        self.slop("--check", "--diff", "one.slop", status=2)

    def test_directories(self):
        for name in ("src/b.slop", "src/deep/a.slop", "src/.hidden/c.slop", "src/.c.slop", "src/notes.txt", "other.slop"):
            self.write(name, self.UGLY)
        (self.folder / "src/link.slop").symlink_to(self.folder / "other.slop")
        (self.folder / "src/loop").symlink_to(self.folder)
        self.assertEqual(self.slop("--check", "src", status=1).stdout, b"src/b.slop\nsrc/deep/a.slop\n")
        self.slop("src")
        self.assertEqual((self.folder / "other.slop").read_text(), self.UGLY)
        self.assertEqual((self.folder / "src/notes.txt").read_text(), self.UGLY)

    def test_a_link_keeps_pointing_at_the_file(self):
        path = self.write("real/a.slop", self.UGLY)
        link = self.folder / "link.slop"
        link.symlink_to("real/a.slop")
        self.slop("link.slop")
        self.assertTrue(link.is_symlink())
        self.assertEqual(path.read_text(), self.NEAT)

    def test_one_bad_file_does_not_stop_the_rest(self):
        bad = self.write("bad.slop", "fn f(\n")
        good = self.write("good.slop", self.UGLY)
        result = self.slop("bad.slop", "missing.slop", "good.slop", status=2)
        self.assertEqual(result.stderr, b"bad.slop:2:1: expected a name here, found the end of the file\nmissing.slop: No such file or directory\n")
        self.assertEqual(result.stdout, b"formatted good.slop\n")
        self.assertEqual((bad.read_text(), good.read_text()), ("fn f(\n", self.NEAT))

    def test_only_a_named_path_is_formatted(self):
        path = self.write("a.slop", self.UGLY)
        self.assertIn(b"a path cannot be empty", self.slop("", status=2).stderr)
        os.mkfifo(self.folder / "pipe")
        with ThreadPoolExecutor(1) as pool:
            writer = pool.submit((self.folder / "pipe").write_text, self.UGLY)
            self.assertEqual(self.slop("pipe", status=2).stderr, b"pipe: not a regular file\n")
            writer.result(timeout=10)
        self.assertEqual(path.read_text(), self.UGLY)

    def test_attributes_survive(self):
        path = self.write("a.slop", self.UGLY)
        try:
            os.setxattr(path, "user.note", b"kept")
        except (AttributeError, OSError):
            return  # This system or directory has no attributes to keep.
        self.slop("a.slop")
        self.assertEqual(path.read_text(), self.NEAT)
        self.assertEqual(os.getxattr(path, "user.note"), b"kept")

    def test_output_that_nobody_can_take(self):
        self.write("a.slop", self.UGLY)
        command = [self.work / "slop", "fmt", "--check", "a.slop"]
        env = {**os.environ, "PYTHON": sys.executable}
        reader, writer = os.pipe()
        os.close(reader)
        broken = subprocess.run(command, cwd=self.folder, env=env, stdout=writer, stderr=subprocess.PIPE, timeout=30)
        os.close(writer)
        self.assertEqual((broken.returncode, broken.stderr), (141, b""))
        if not os.path.exists("/dev/full"):
            return
        with open("/dev/full", "wb") as full:
            result = subprocess.run(command, cwd=self.folder, env=env, stdout=full, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual((result.returncode, result.stderr),
                         (2, b"slop fmt: cannot write the output: No space left on device\n"))

    def test_missing_tools_are_not_a_formatting_result(self):
        self.write("a.slop", self.UGLY)
        self.assertIn(b"needs Python", self.slop("--check", "a.slop", status=2, PYTHON="/no-python").stderr)
        exe = self.work / "build/slop-fmt"
        away = exe.rename(exe.with_name("away"))
        try:
            for args in (["--check", "a.slop"], ["a.slop"], []):
                self.assertIn(b"Run make check", self.slop(*args, status=2).stderr)
        finally:
            away.replace(exe)

    @unittest.skipIf(os.geteuid() == 0, "root can read every directory")
    def test_a_closed_directory_is_an_error(self):
        self.write("src/a.slop", self.UGLY)
        closed = self.write("src/closed/b.slop", self.UGLY).parent
        for mode in (0, 0o444):
            closed.chmod(mode)
            try:
                result = self.slop("--check", "src", status=2)
            finally:
                closed.chmod(0o755)
            self.assertEqual(result.stdout, b"src/a.slop\n")
            self.assertRegex(result.stderr, rb"src/closed(/b\.slop)?: Permission denied\n")

    @unittest.skipIf(os.geteuid() == 0, "root can write to read-only files")
    def test_read_only_file(self):
        path = self.write("a.slop", self.UGLY)
        path.chmod(0o444)
        self.assertEqual(self.slop("a.slop", status=2).stderr, b"a.slop: the file is read-only\n")
        self.assertEqual(path.read_text(), self.UGLY)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["a.slop"])

    def test_an_edit_during_formatting_wins(self):
        path = self.write("a.slop", self.UGLY)
        exe = self.work / "build/slop-fmt"
        real = exe.rename(exe.with_name("real-fmt"))
        try:
            exe.write_text(f'#!/bin/sh\necho "// newer" > "{path}"\nexec "{real}"\n')
            exe.chmod(0o755)
            result = self.slop("a.slop", status=2)
        finally:
            real.replace(exe)
        self.assertIn(b"changed while it was being formatted", result.stderr)
        self.assertEqual(path.read_text(), "// newer\n")
        self.assertEqual([p.name for p in self.folder.iterdir()], ["a.slop"])


if __name__ == "__main__":
    unittest.main()
