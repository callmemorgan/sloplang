"""Replay live-view diagnostics and repair scoped writes without copying."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from tools.diagnostics import Diagnostic
from tools.focus import DEFAULT_COMPILER, ROOT, Program
from tools.recheck import Session


SLOPC = Path(os.environ.get("SLOPC", DEFAULT_COMPILER)).resolve()
PAIR = """type Pair={left:Vec[usize],right:Vec[usize]}
fn push[T](mut xs:Vec[T],x:T)->Unit = xs.push(x)
fn fill(mut pair:Pair)->Unit = pair.left.push(9)
"""
SETUP = "let mut p=Pair(Vec[usize](),Vec[usize]())\np.left.push(3)"
VEC = "let mut xs=Vec[usize]()\nxs.push(3)"
VIEW = "let w=xs.view()\nprint_num(w[0])"


def line_col(src, offset):
    before = src[:offset].replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return before.count(b"\n") + 1, len(before.rsplit(b"\n", 1)[-1]) + 1


class ViewDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="view spans "))).resolve()
        self.entry = self.root / "main.slop"

    def reject(self, *args, data=b"", plain=False):
        result = subprocess.run([SLOPC, *args, *([] if plain else ["--json"])],
                                input=data, capture_output=True, timeout=15)
        self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr[:512])
        if plain:
            return result.stderr.decode()
        self.assertEqual(len(result.stderr.splitlines()), 1)
        return json.loads(result.stderr)

    def verify_spans(self, error, src, write, creation, close, *, path=None, body=None):
        self.assertEqual(error["code"], "live_view", error)
        origin, end = error["related"]
        self.assertEqual((origin["role"], end["role"]), ("view_created", "scope_end"))
        self.assertIn(error["owner"], origin["message"])
        self.assertIn(error["view"], end["message"])
        self.assertIn("block", error["help"])
        for note, needle in zip((error, origin, end), (write, creation, b"}")):
            start = close if note is end else src.index(needle)
            span = [start, start + len(needle)]
            self.assertEqual((note["line"], note["column"]), line_col(src, start))
            self.assertEqual([note["start"], note["end"]], span)
            self.assertEqual(src[slice(*span)], needle)
            if path is not None:
                self.assertEqual(note["file"], str(path))
                if note is not error or "file_span" in error:
                    self.assertEqual(note["file_span"], span)
            if body is not None:
                self.assertEqual(note["body"], [i-body for i in span])
                self.assertEqual(note["function"], "main")
            else:
                self.assertNotIn("body", note)

    def test_nested_helper_write_and_closing_brace_agree_across_interfaces(self):
        body = """{
  let mut p=Pair(Vec[usize](),Vec[usize]())
  {
    let items=p.left.view()
    p.right.push(1)
    print_num(items.len)
    if true { push(mut p.left,3) } // } inside a comment
  }
  print_num(p.right[0])
}""".replace("\n", "\r\n").encode()
        prefix = ("// 🦕\r\n" + PAIR + "fn main()->Unit = ").encode()
        src = prefix + body
        self.entry.write_bytes(src)
        flags = "--file", self.entry
        focus = "--focus", "main", *flags
        plain = self.reject(*flags, plain=True)
        self.assertEqual(self.reject(*focus, "--checked", plain=True), plain)
        direct = self.reject(*flags)
        checked = self.reject(*focus, "--checked")
        self.entry.write_bytes(prefix + b"()")
        edit = self.reject(*focus, "--body", body)
        self.assertEqual(plain, self.reject(*focus, "--body", body, plain=True))
        self.assertEqual((edit["view"], edit["owner"], edit["actual"]), ("items", "p.left", "p"))
        for report in (direct, checked, edit):
            self.verify_spans(report, src, b"mut p.left", b"let items=p.left.view()",
                              src.index(b"  }\r\n  print_num") + 2, path=self.entry,
                              body=len(prefix) if report is edit else None)
            for note in (report, *report["related"]):
                self.assertIn(f"{self.entry}:{note['line']}:{note['column']}: ", plain)
                self.assertIn(note["message"], plain)
        self.assertIn(edit["help"], plain)
        self.assertEqual(self.entry.read_bytes(), prefix + b"()")
        # Move the entire helper statement past the view's closing brace.
        # The write to p.right stays inside the loan.
        write_line = b"    if true { push(mut p.left,3) } // } inside a comment\r\n"
        moved = body.replace(write_line, b"").replace(b"  print_num(p.right",
                                                       write_line + b"  print_num(p.right")
        checked = subprocess.check_output([SLOPC, *focus, "--body", moved, "--emit-c"], timeout=15)
        self.assertEqual(checked, subprocess.check_output([SLOPC, *flags, "--overlay-stdin"],
                                                         input=prefix + moved, timeout=15))

    def test_edit_session_maps_related_spans_and_accepts_the_next_repair(self):
        self.entry.write_text("fn main()->Unit = ()\n")
        program = Program.load(self.entry, compiler=SLOPC)
        key = program.revision("main")
        block = f"{{\n{VEC}\n{VIEW}\nxs.push(1)\n}}"
        fixed = block.replace(VIEW, "{\n" + VIEW + "\n}")
        with Session(program) as session:
            for method in (program.check, session.check):
                with self.assertRaises(Diagnostic) as failure:
                    method("main", block, key)
                self.assertIn("view 'w' borrows 'xs'", failure.exception.explain())
                first, last = failure.exception.fields["related"]
                self.assertEqual(block[slice(*first["body"])], "let w=xs.view()")
                self.assertEqual(block[slice(*last["body"])], "}")
            self.assertEqual(session.check("main", fixed, key).output, program.check("main", fixed, key))

    def test_imported_generic_body_uses_the_definition_file_and_its_inner_scope(self):
        dep = self.root / "helper.slop"
        src = ("""// 🦕
pub fn grow[T](mut xs:Vec[T],value:T)->Unit = {
  for i in 0..1 {
    let loan=xs.view()
    print_num(loan.len)
    xs.push(value)
  }
}
""").replace("\n", "\r").encode()
        dep.write_bytes(src)
        self.entry.write_bytes(b"use helper.{grow}\nfn main()->Unit = ()")
        body = b"{let mut ys=Vec[usize]()\ngrow(mut ys,2)}"
        flags = "--file", self.entry, "--focus", "main", "--body", body
        issue = self.reject(*flags)
        self.verify_spans(issue, src, b"xs.push(value)", b"let loan=xs.view()", src.index(b"}"), path=dep)
        self.assertEqual(issue["owner"], "xs")
        self.assertNotIn(str(self.entry), self.reject(*flags, plain=True))

    def test_stdin_move_keeps_the_old_code_and_marks_the_correct_of_two_borrows(self):
        src = f"""{PAIR}fn main()->Unit = {{
{SETUP}
let right=p.right.view()
let left=p.left.view()
let target=move(p)
}}""".encode()
        issue = self.reject(data=src)
        self.assertEqual((issue["view"], issue["actual"], issue["owner"]), ("right", "p", "p.right"))
        self.assertIn("move", issue["message"])
        self.verify_spans(issue, src, b"move(p)", b"let right=p.right.view()", src.rindex(b"}"))
        text = self.reject(data=src, plain=True)
        for note in (issue, *issue["related"]):
            self.assertIn(f"<stdin>:{note['line']}:{note['column']}", text)
        src = src.replace(b"let target=move(p)", b"p.left.clear()")
        second = self.reject(data=src)
        self.assertEqual((second["view"], second["owner"]), ("left", "p.left"))
        self.verify_spans(second, src, b"p.left.clear()", b"let left=p.left.view()", src.rindex(b"}"))

    def test_only_lexical_views_get_block_end_notes(self):
        for invalid, code in [
            ("let y=move(xs)\nxs.push(4)", "use_after_move"),
            ("xs.push(xs[0])", "loan_conflict"),
            ("let v=xs.view()\nprint_num(v[false])", "type_mismatch"),
        ]:
            with self.subTest(code=code):
                issue = self.reject(data=f"fn main()->Unit={{\n{VEC}\n{invalid}\n}}".encode())
                self.assertEqual(issue["code"], code)
                self.assertNotIn("related", issue)
                self.assertNotIn("view", issue)

    def test_scoped_fixes_preserve_output_and_vector_allocation_counts(self):
        # Each fixture has one last use before the conflicting statement.
        # Let the diagnostic locate the region. Insert only braces and LFs.
        # This is a repair regression, not a user study or an automatic fix.
        fields = "let part=p.left.view()\np.right.push(7)\nprint_num(part[0])"
        for code, protected, output, owners in [
            (f"{VEC}\n{VIEW}\nxs.push(8)\nprint_num(xs.len)", "xs", b"3\n2\n", 1),
            (f"{VEC}\n{VIEW}\npush(mut xs,6)\nprint_num(xs[1])", "xs", b"3\n6\n", 1),
            (f"{VEC}\n{VIEW}\nxs.set(0,9)\nprint_num(xs[0])", "xs", b"3\n9\n", 1),
            (f"{VEC}\n{VIEW}\nlet n=xs.pop()\nprint_num(n)", "xs", b"3\n3\n", 1),
            (f"{VEC}\n{VIEW}\nlet next=move(xs)\nprint_num(next[0])", "xs", b"3\n3\n", 1),
            (f"{VEC}\nfor i in 0..2 {{\n{VIEW}\nxs.push(i)\n}}\nprint_num(xs.len)", "xs", b"3\n3\n3\n", 1),
            (f"{VEC}\nscratch {{\n{VIEW}\nxs.clear()\n}}\nprint_num(xs.len)", "xs", b"3\n0\n", 1),
            (f"{SETUP}\n{fields}\np.left.clear()\nprint_num(p.right[0])", "p.left", b"3\n7\n", 2),
            (f"{SETUP}\n{fields}\nfill(mut p)\nprint_num(p.left[1])", "p.left", b"3\n9\n", 2),
            ("let mut data=byte_vec()\nvec_push(mut data,65)\nlet w:ByteView=vec_view(data)\n"
             "print_view(w)\nvec_push(mut data,66)\nprint_num(vec_len(data))", "data", b"A2\n", 1),
            ("let mut grid=Vec[Vec[usize]]()\ngrid.push(Vec[usize]())\ngrid.push(Vec[usize]())\n"
             "let row=grid[0].view()\nprint_num(row.len)\ngrid[1].push(4)\nprint_num(grid[1][0])",
             "grid", b"0\n4\n", 2),
            ("let mut box=Nest(Pair(Vec[usize](),Vec[usize]()))\nlet w=box.inner.left.view()\n"
             "box.inner.right.push(8)\nprint_num(w.len)\nfill(mut box.inner)\nprint_num(box.inner.left[0])",
             "box.inner.left", b"0\n9\n", 2),
        ]:
            with self.subTest(code=code):
                prefix = (PAIR + "type Nest={inner:Pair}\nfn main()->Unit = ").encode()
                self.entry.write_bytes(prefix + b"()")
                body = ("{\n" + code + "\n}").encode()
                focus = "--file", self.entry, "--focus", "main", "--body"
                issue = self.reject(*focus, body)
                self.assertEqual((issue["code"], issue["owner"]), ("live_view", protected))
                origin, end = issue["related"]
                start = origin["body"][0]
                stop = body.rindex(b"\n", 0, issue["body"][0]) + 1
                self.assertLess(start, stop)
                self.assertLess(stop, end["body"][0])
                repaired = body[:start] + b"{\n" + body[start:stop] + b"}\n" + body[stop:]
                c = subprocess.check_output([SLOPC, *focus, repaired, "--emit-c"], timeout=10)
                clean = subprocess.check_output([SLOPC, "--file", self.entry, "--overlay-stdin"],
                                                input=prefix + repaired, timeout=10)
                self.assertEqual(c, clean)
                self.assertNotIn(b"sl_vec_bytes(", c)
                exe = self.root / "case"
                cc = shlex.split(os.environ.get("CC", "cc"))
                subprocess.run([*cc, "-std=c11", "-DSLOP_VEC_TRACE", "-pthread", "-I", ROOT / "bootstrap",
                                "-x", "c", "-", "-lm", "-o", exe], input=c, check=True, timeout=30)
                result = subprocess.run([exe], capture_output=True, check=True, timeout=10)
                self.assertEqual(result.stdout, output)
                self.assertCountEqual(result.stderr.splitlines(), [b"vec alloc", b"vec free"] * owners)
