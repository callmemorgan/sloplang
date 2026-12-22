"""Compile local modules through both Slop-to-C compilers."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
FILE = ("--file", "src/main.slop")
MAIN = "fn main()->Unit = ()\n"


class ModuleChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.work / "src"

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(source.encode() if isinstance(source, str) else source)
        return path

    def invoke(self, *args, stdin=b"", status=0):
        result = subprocess.run([*self.compiler, *args], cwd=self.work, input=stdin,
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, status, result.stderr)
        if status:
            self.assertEqual(result.stdout, b"")
            self.assertTrue(result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def build_program(self, *args):
        source = self.invoke(*args)
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", exe],
                       cwd=self.work, input=source, check=True, timeout=60)
        return exe

    def check_program(self, expected, *args):
        exe = self.build_program(*args)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        self.assertEqual(run.stdout, expected)

    def test_diamond_shares_types_and_keeps_helpers_private(self):
        self.write("model/data.slop", """pub type Id = {raw:usize}
pub type Reply = Found(usize) | Absent
""")
        self.write("lib/left.slop", """use model.data.{Id}
pub fn make()->Id = Id(helper())
fn helper()->usize = 4
""")
        self.write("lib/right.slop", """use model.data.{Id,Reply}
pub fn lookup(id:Id)->Reply = if id.raw == 0 then Absent else Found(helper()+id.raw)
fn helper()->usize = 38
""")
        self.write("bin/main.slop", """use lib.left.{make}
use lib.right.{lookup}
use model.data.{Reply}
fn get(r:Reply)->usize = match r { Found(n) => n, Absent => 0 }
fn main()->Unit = {
  let Absent = get(Absent)
  print_num(get(lookup(make()))+Absent)
}
""")
        self.check_program(b"42\n", "--file", "src/bin/main.slop", "--root", "src")

    def test_same_spelling_different_record_identity(self):
        for name in ("a", "b"):
            self.write(f"{name}.slop", f"""pub type Id = {{raw:usize}}
pub fn read_{name}(id:Id)->usize = id.raw
pub fn make_{name}()->Id = Id(5)
""")
        uses = "use a.{Id,read_a}\nuse b.{read_b,make_b}\n"
        self.write("main.slop", uses + "fn main()->Unit = print_num(read_a(Id(4))+read_b(make_b()))")
        self.check_program(b"9\n", *FILE)
        self.write("main.slop", uses + "fn main()->Unit = print_num(read_b(Id(4)))")
        self.invoke(*FILE, status=1)

    def test_tokenizer_as_a_library(self):
        self.write("compiler/tokenizer.slop", (ROOT / "compiler/tokenizer.slop").read_bytes())
        self.write("main.slop", """use compiler.tokenizer.{Token,next_token}
fn word(t:Token)->usize = match t {
  Name(i) => i, Keyword(i) => i, Integer(i) => 0, Real(i) => 0, StringLit(i) => 0,
  Operator(i) => 0, Punct(i) => 0, Space(i) => 0, Newline(i) => 0,
  Comment(i) => 0, Eof(i) => 0, Invalid(i) => 0, BadEscape(i) => 0, UnclosedString(i) => 0
}
fn main()->Unit = print_num(word(next_token("Slop =",0)))
""")
        self.check_program(b"4\n", *FILE)

    def test_shared_compiler_spans_in_an_ordinary_program(self):
        exe = self.build_program("--root", ROOT, "--file", ROOT / "examples/first_line.slop")
        for data, expected in [
            (b"", b"\n"), (b"\nlast", b"\n"), (b"one\rtwo", b"one\n"),
            (b"a\0b\nc", b"a\0b\n"), ("🐉\r\nnext".encode(), "🐉\n".encode()),
            (b"unterminated", b"unterminated\n"),
        ]:
            with self.subTest(data=data):
                self.assertEqual(subprocess.check_output([exe], input=data, timeout=5), expected)

    def test_only_explicit_public_names_are_visible(self):
        self.write("lib.slop", """pub type Reply = Found(usize) | Absent
pub fn get()->Reply = Found(secret())
type Private = Hidden
fn secret()->usize = 1
""")
        self.write("other.slop", "pub fn get()->usize = 0\npub type Option = Absent")
        self.write("mid.slop", "use lib.{get}\npub fn run()->Unit = { let r = get() }")
        for source in [
            "use lib.{missing}\n" + MAIN, "use lib.{secret}\n" + MAIN,
            "use lib.{Found}\n" + MAIN, "use mid.{get}\n" + MAIN,
            "use lib.{Private}\n" + MAIN, "use lib.{Hidden}\n" + MAIN,
            "pub use lib.{Reply}\n" + MAIN, "use lib.{get,get}\n" + MAIN,
            "use lib.{get}\nuse lib.{get}\n" + MAIN,
            "use lib.{get}\nuse other.{get}\n" + MAIN,
            "use lib.{Reply}\nuse other.{Option}\n" + MAIN,
            "use lib.{Reply}\nfn Found()->usize = 2\n" + MAIN,
            "use lib.{get}\nfn get()->Unit = ()\n" + MAIN,
            "use lib.{get}\nfn main()->usize = secret()",
            "use mid.{run}\nfn main()->Unit = { let r = get() }",
            "use lib.{get}\nfn main()->Unit = { let r = Found(1) }",
            "use lib.{get}\nfn main()->Unit = { let r = Absent }",
            "use lib.{get}\nfn main()->usize = match get() { Found(n) => n, Absent => 0 }",
            MAIN + "use lib.{Reply}\n",
        ]:
            with self.subTest(source=source):
                self.write("main.slop", source)
                self.invoke(*FILE, status=1)

    def test_bad_declarations_in_dependency(self):
        self.write("main.slop", "use lib.{ok}\n" + MAIN)
        for bad in [
            MAIN, "pub " + MAIN, "pub fn print_num(x:usize)->Unit = ()",
            "pub type usize = Invalid", "pub type T = print_num",
            "type Id = {raw:usize}\npub fn make()->Id = Id(0)",
            "type Id = {raw:usize}\npub type Wrap = {id:Id}",
        ]:
            with self.subTest(bad=bad):
                self.write("lib.slop", "pub fn ok()->Unit = ()\n" + bad)
                self.invoke(*FILE, status=1)

    def test_missing_files_and_self_imports(self):
        self.write("main.slop", "use a.{f}\n" + MAIN)
        self.invoke(*FILE, status=1)
        self.write("a.slop", "use a.{f}\npub fn f()->Unit = ()")
        self.assertRegex(self.invoke(*FILE, status=1), rb"cyclic|cannot import itself")

    def test_root_and_import_syntax(self):
        self.write("../outside.slop", MAIN)
        self.invoke("--file", "outside.slop", "--root", "src", status=1)
        self.write("../outside.slop", "pub fn f()->Unit = ()")
        self.write("lib.slop", "pub fn f()->Unit = ()")
        for path in ("../outside.{f}", '"../outside".{f}', "lib.*", "lib.f", "lib.{}"):
            with self.subTest(path=path):
                self.write("main.slop", f"use {path}\n" + MAIN)
                self.invoke(*FILE, status=1)

    def test_symlink_cannot_escape_root(self):
        outside = self.write("../src_other/outside.slop", "pub fn f()->Unit = ()")
        self.write("main.slop", "use lib.{f}\nfn main()->Unit = f()")
        try:
            (self.root / "lib.slop").symlink_to(outside)
        except (OSError, NotImplementedError) as error:
            self.skipTest(str(error))
        self.invoke(*FILE, status=1)

    def test_diagnostics_use_the_original_file_and_byte_range(self):
        uses = "use lib.{f}\r\n"
        prefix = '// 🐉\r\npub fn f()->usize = if "茶" == "" then 1 else '.encode()
        self.write("main.slop", uses + MAIN)
        for category, token in [("lexical", "é".encode()), ("lexical", b"\xff"),
                                ("syntax", b"]"), ("compile", b"true")]:
            with self.subTest(category=category, token=token):
                path = self.write("lib.slop", prefix + token + b"\r\n")
                self.check_error(path, category, token)
        self.write("lib.slop", "pub fn f()->usize = 1")
        path = self.write("main.slop", uses + "fn main()->usize = false\r\n")
        self.check_error(path, "compile", b"false")

    def check_error(self, path, category, token):
        source = path.read_bytes()
        start = source.rindex(token)
        end = start + len(token)
        error = self.invoke(*FILE, status=1)
        self.assertIn(os.fsencode(path), error)
        self.assertIn(f"{category} {start} {end} ".encode(), error)
        if self.native:
            data = json.loads(self.invoke("--json", *FILE, status=1))
            expected = dict(file=str(path), category=category, start=start, end=end,
                            line=source.count(b"\n", 0, start) + 1,
                            column=start - source.rfind(b"\n", 0, start))
            self.assertEqual({key: data[key] for key in expected}, expected)

    def test_file_mode_is_explicit(self):
        self.write("lib.slop", "pub fn f()->Unit = ()")
        self.write("main.slop", MAIN)
        self.invoke(stdin=b"use src.lib.{f}\nfn main()->Unit = f()", status=1)
        for args in [("--file",), ("--root", "src"), ("--overlay-stdin",),
                     (*FILE, "--compiler"), ("--tree", *FILE)]:
            with self.subTest(args=args):
                self.invoke(*args, status=2)

    def test_overlay_imports_and_line_endings(self):
        disk = self.write("main.slop", MAIN)
        lib = self.write("lib.slop", "// header\rpub fn get()->usize = 7")
        overlay = b"use lib. // wrapped\n{get}\r\nfn main()->Unit = print_num(get())"
        generated = self.invoke(*FILE, "--overlay-stdin", stdin=overlay)
        self.assertNotEqual(generated, self.invoke(*FILE, stdin=overlay))
        lib.write_bytes(b"// header\rpub fn get()->usize = false")
        err = self.invoke(*FILE, "--overlay-stdin", stdin=overlay, status=1)
        self.assertIn(os.fsencode(lib) + b":2:23:", err)
        self.assertEqual(disk.read_text(), MAIN)

    def test_in_root_alias_reuses_module_identity(self):
        original = self.write("data.slop", "pub type Id = {n:usize}\npub fn make()->Id = Id(7)")
        try:
            (self.root / "alias.slop").symlink_to(original)
        except (OSError, NotImplementedError) as error:
            self.skipTest(str(error))
        self.write("main.slop", """use data.{Id}
use alias.{make}
fn take(x:Id)->usize = x.n
fn main()->Unit = print_num(take(make()))""")
        self.check_program(b"7\n", *FILE)

    def test_graph_survives_growth(self):
        self.write("main.slop", "use step0.{step_fn0}\nfn main()->Unit = print_num(step_fn0())")
        for i in range(66):
            self.write(f"step{i}.slop", f"use step{i+1}.{{step_fn{i+1}}}\n"
                       f"pub fn step_fn{i}()->usize = step_fn{i+1}()+1")
        self.write("step66.slop", "pub fn step_fn66()->usize = 0")
        self.check_program(b"66\n", *FILE)


class NativeModuleTests(ModuleChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]
    native = True

    def test_modules_can_import_each_other(self):
        self.write("main.slop", """use tree.{Node,leaf,total}
use list.{size}
pub fn weight(n:usize)->usize = n*10
fn main()->Unit = {
  let mut all=Vec[Node]()
  all.push(leaf(3))
  all.push(leaf(4))
  print_num(total(all,2))
  print_num(size(all))
}""")
        tree = """use list.{sum}
use main.{weight}
pub type Node = {n:usize}
pub fn leaf(n:usize)->Node = Node(n)
pub fn value(n:Node)->usize = weight(n.n)
pub fn total(in all:Vec[Node],k:usize)->usize = if k==0 then 0 else sum(all,k)"""
        items = """use tree.{Node,value,total}
pub fn size(in all:Vec[Node])->usize = all.len
pub fn sum(in all:Vec[Node],k:usize)->usize = value(all[k-1])+total(all,k-1)"""
        for a, b in (("tree", "list"), ("list", "tree")):
            # The entry can reach either file first.
            text = (self.root / "main.slop").read_text().split("\n")
            text[:2] = sorted(text[:2], key=lambda line: not line.startswith(f"use {a}"))
            self.write("main.slop", "\n".join(text))
            self.write("tree.slop", tree)
            self.write("list.slop", items)
            self.check_program(b"70\n2\n", *FILE)
        self.write("tree.slop", tree.replace("pub fn value", "fn value"))
        self.assertIn(b"private declaration", self.invoke(*FILE, status=1))
        self.write("tree.slop", tree.replace("use main.{weight}", "use main.{absent}"))
        self.assertIn(b"unknown import", self.invoke(*FILE, status=1))

    def test_types_can_refer_across_a_cycle_but_not_contain_each_other(self):
        self.write("main.slop", "use a.{A,make}\npub type B = {n:usize}\n"
                   "fn main()->Unit = print_num(make(4).b.n)")
        self.write("a.slop", "use main.{B}\npub type A = {b:B}\npub fn make(n:usize)->A = A(B(n))")
        self.check_program(b"4\n", *FILE)
        self.write("main.slop", "use a.{A}\npub type B = {a:A}\n" + MAIN)
        self.write("a.slop", "use main.{B}\npub type A = {b:B}")
        self.assertIn(b"recursive record layout", self.invoke(*FILE, status=1))

    def test_tree_parses_imports_without_reading_files(self):
        source = b"use missing.lib.{T,f}\npub fn run()->Unit = f()"
        tree = self.invoke("--tree", stdin=source)
        self.assertTrue(tree.endswith(f"N 0 {len(source)} 2 start\n".encode()), tree)


class PythonModuleTests(ModuleChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]
    native = False


if __name__ == "__main__":
    unittest.main()
