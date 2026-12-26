"""Replay live-view diagnostics and repair blocked writes without copying."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from tools.diagnostics import Diagnostic
from tools.focus import ROOT, Program
from tools.recheck import Session


SLOPC = compiler_path()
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

    def verify_spans(self, error, src, write, creation, read, *, used=None, path=None, body=None):
        # The last read is the last match in the source, unless used gives its offset.
        self.assertEqual(error["code"], "live_view", error)
        origin, last = error["related"]
        self.assertEqual((origin["role"], last["role"]), ("view_created", "view_used"))
        self.assertIn(error["owner"], origin["message"])
        # Only a loop can come back to a read above the write.
        above = (src.rindex(read) if used is None else used) < src.index(write)
        self.assertEqual(last["message"], f"view '{error['view']}' is used " + ("here in the same loop" if above else "again here"))
        action = "Move" if write.startswith(b"move(") else "Write to"
        self.assertEqual(error["help"], f"{action} the owner after the last use of the view." if not above else
                         "Write to the owner after the loop, or create the view inside it.")
        for note, needle in zip((error, origin, last), (write, creation, read)):
            start = src.index(needle)
            if note is last:
                start = src.rindex(needle) if used is None else used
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

    def test_nested_helper_write_and_last_read_agree_across_interfaces(self):
        body = """{
  let mut p=Pair(Vec[usize](),Vec[usize]())
  {
    let items=p.left.view()
    p.right.push(1)
    print_num(items.len)
    if true { push(mut p.left,3) }
    print_num(items.len) // } and items.len inside a comment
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
            self.verify_spans(report, src, b"mut p.left", b"let items=p.left.view()", b"items.len",
                              used=src.index(b"items.len", src.index(b"mut p.left")), path=self.entry,
                              body=len(prefix) if report is edit else None)
            for note in (report, *report["related"]):
                self.assertIn(f"{self.entry}:{note['line']}:{note['column']}: ", plain)
                self.assertIn(note["message"], plain)
        self.assertIn(edit["help"], plain)
        self.assertEqual(self.entry.read_bytes(), prefix + b"()")
        # Move the entire helper statement past the last read, inside the block or after it.
        # The write to p.right stays inside the loan.
        write_line = b"    if true { push(mut p.left,3) }\r\n"
        for after in (b"  }\r\n  print_num(p.right", b"  print_num(p.right"):
            with self.subTest(after=after):
                moved = body.replace(write_line, b"").replace(after, write_line + after)
                checked = subprocess.check_output([SLOPC, *focus, "--body", moved, "--emit-c"], timeout=15)
                self.assertEqual(checked, subprocess.check_output([SLOPC, *flags, "--overlay-stdin"],
                                                                 input=prefix + moved, timeout=15))

    def test_edit_session_maps_related_spans_and_accepts_the_next_repair(self):
        self.entry.write_text("fn main()->Unit = ()\n")
        program = Program.load(self.entry, compiler=SLOPC)
        key = program.revision("main")
        block = f"{{\n{VEC}\n{VIEW}\nxs.push(1)\nprint_num(w.len)\n}}"
        later = f"{VIEW}\nprint_num(w.len)"
        repairs = [f"{{\n{VEC}\n{view}\nxs.push(1)\n}}" for view in (later, "{\n" + later + "\n}")]
        with Session(program) as session:
            for method in (program.check, session.check):
                with self.assertRaises(Diagnostic) as failure:
                    method("main", block, key)
                self.assertIn("view 'w' borrows 'xs'", failure.exception.explain())
                first, last = failure.exception.fields["related"]
                self.assertEqual(block[slice(*first["body"])], "let w=xs.view()")
                self.assertEqual(block[slice(*last["body"])], "w.len")
            for fixed in repairs:
                self.assertEqual(session.check("main", fixed, key).output, program.check("main", fixed, key))

    def test_imported_generic_body_uses_the_definition_file_and_its_last_read(self):
        dep = self.root / "helper.slop"
        src = ("""// 🦕
pub fn grow[T](mut xs:Vec[T],value:T)->Unit = {
  for i in 0..1 {
    let loan=xs.view()
    print_num(loan.len)
    xs.push(value)
    print_num(loan.len)
  }
}
""").replace("\n", "\r").encode()
        dep.write_bytes(src)
        self.entry.write_bytes(b"use helper.{grow}\nfn main()->Unit = ()")
        body = b"{let mut ys=Vec[usize]()\ngrow(mut ys,2)}"
        flags = "--file", self.entry, "--focus", "main", "--body", body
        issue = self.reject(*flags)
        self.verify_spans(issue, src, b"xs.push(value)", b"let loan=xs.view()", b"loan.len", path=dep)
        self.assertEqual(issue["owner"], "xs")
        self.assertNotIn(str(self.entry), self.reject(*flags, plain=True))
        # Each round makes a new view. The write can follow its last read.
        write, read = b"    xs.push(value)\r", b"    print_num(loan.len)\r"
        self.assertEqual(src.count(write + read), 1)
        dep.write_bytes(src.replace(write + read, read + write))
        subprocess.run([SLOPC, *flags], capture_output=True, check=True, timeout=15)

    def test_stdin_move_keeps_the_old_code_and_marks_the_correct_of_two_borrows(self):
        src = f"""{PAIR}fn main()->Unit = {{
{SETUP}
let right=p.right.view()
let left=p.left.view()
let target=move(p)
print_num(right.len+left.len)
}}""".encode()
        issue = self.reject(data=src)
        self.assertEqual((issue["view"], issue["actual"], issue["owner"]), ("right", "p", "p.right"))
        self.assertIn("move", issue["message"])
        self.verify_spans(issue, src, b"move(p)", b"let right=p.right.view()", b"right.len")
        text = self.reject(data=src, plain=True)
        for note in (issue, *issue["related"]):
            self.assertIn(f"<stdin>:{note['line']}:{note['column']}", text)
        # A view that nothing reads after the move does not block it.
        other = src.replace(b"right.len+left.len", b"left.len")
        issue = self.reject(data=other)
        self.assertEqual((issue["view"], issue["actual"], issue["owner"]), ("left", "p", "p.left"))
        self.verify_spans(issue, other, b"move(p)", b"let left=p.left.view()", b"left.len")
        src = src.replace(b"let target=move(p)", b"p.left.clear()")
        second = self.reject(data=src)
        self.assertEqual((second["view"], second["owner"]), ("left", "p.left"))
        self.verify_spans(second, src, b"p.left.clear()", b"let left=p.left.view()", b"left.len")
        for unread in (other.replace(b"left.len", b"1"), src.replace(b"right.len+left.len", b"right.len")):
            with self.subTest(unread=unread):
                subprocess.run([SLOPC], input=unread, capture_output=True, check=True, timeout=15)

    def test_the_second_note_marks_the_read_that_blocks_the_write(self):
        for code, creation, read, fixed in [
            # The next round of the loop reads the view again.
            ("let w=xs.view()\nfor i in 0..2 {\nprint_num(w[0])\nxs.push(4)\n}", b"let w=xs.view()", b"w[0]",
             "for i in 0..2 {\nlet w=xs.view()\nprint_num(w[0])\nxs.push(4)\n}"),
            # The bounds are read once, but the body reads the view too.
            ("let w=xs.view()\nfor i in 0..w.len {\nxs.push(4)\nprint_num(w[i])\n}", b"let w=xs.view()", b"w[i]",
             "let w=xs.view()\nfor i in 0..w.len {\nxs.push(4)\nprint_num(xs[i])\n}"),
            # The arm that reads the view is protected. The other one is not.
            ("let w=xs.view()\nif xs.len>1 then print_num(0) else {\nxs.push(4)\nprint_num(w[0])\n}",
             b"let w=xs.view()", b"w[0]",
             "let w=xs.view()\nif xs.len>1 then xs.push(4) else {\nprint_num(w[0])\n}"),
            # The inner view reads the same storage.
            ("let w=xs.view()\nlet part=w[0..1]\nxs.push(4)\nprint_num(part[0])", b"let part=w[0..1]", b"part[0]",
             "let w=xs.view()\nlet part=w[0..1]\nprint_num(part[0])\nxs.push(4)"),
            ("let w=xs.view()\nlet part=w[0..1]\nprint_num(part[0])\nxs.push(4)\nprint_num(w[0])",
             b"let w=xs.view()", b"w[0]",
             "let w=xs.view()\nlet part=w[0..1]\nprint_num(part[0]+w[0])\nxs.push(4)"),
        ]:
            with self.subTest(code=code):
                src, clean = (f"fn main()->Unit={{\n{VEC}\n{text}\n}}".encode() for text in (code, fixed))
                self.verify_spans(self.reject(data=src), src, b"xs.push(4)", creation, read)
                subprocess.run([SLOPC], input=clean, capture_output=True, check=True, timeout=15)

    def test_only_named_views_get_notes(self):
        for invalid, code in [
            ("let y=move(xs)\nxs.push(4)", "use_after_move"),
            ("xs.push(xs.pop())", "loan_conflict"),
            ("let v=xs.view()\nprint_num(v[false])", "type_mismatch"),
        ]:
            with self.subTest(code=code):
                issue = self.reject(data=f"fn main()->Unit={{\n{VEC}\n{invalid}\n}}".encode())
                self.assertEqual(issue["code"], code)
                self.assertNotIn("related", issue)
                self.assertNotIn("view", issue)

    def test_later_writes_preserve_output_and_vector_allocation_counts(self):
        # Each fixture has one conflicting statement before the last use.
        # Let the diagnostic locate both lines. Move only the write.
        # This is a repair regression, not a user study or an automatic fix.
        view, read = VIEW.split("\n")
        fields = "let part=p.left.view()\np.right.push(7)"
        for code, protected, output, owners in [
            (f"{VEC}\n{view}\nxs.push(8)\n{read}\nprint_num(xs.len)", "xs", b"3\n2\n", 1),
            (f"{VEC}\n{view}\npush(mut xs,6)\n{read}\nprint_num(xs[1])", "xs", b"3\n6\n", 1),
            (f"{VEC}\n{view}\nxs.set(0,9)\n{read}\nprint_num(xs[0])", "xs", b"3\n9\n", 1),
            (f"{VEC}\n{view}\nlet n=xs.pop()\n{read}\nprint_num(n)", "xs", b"3\n3\n", 1),
            (f"{VEC}\n{view}\nlet next=move(xs)\n{read}\nprint_num(next[0])", "xs", b"3\n3\n", 1),
            (f"{VEC}\nfor i in 0..2 {{\n{view}\nxs.push(i)\n{read}\n}}\nprint_num(xs.len)",
             "xs", b"3\n3\n3\n", 1),
            (f"{VEC}\nscratch {{\n{view}\nxs.clear()\n{read}\n}}\nprint_num(xs.len)", "xs", b"3\n0\n", 1),
            (f"{SETUP}\n{fields}\np.left.clear()\nprint_num(part[0])\nprint_num(p.right[0])",
             "p.left", b"3\n7\n", 2),
            (f"{SETUP}\n{fields}\nfill(mut p)\nprint_num(part[0])\nprint_num(p.left[1])",
             "p.left", b"3\n9\n", 2),
            ("let mut data=byte_vec()\nvec_push(mut data,65)\nlet w:ByteView=vec_view(data)\n"
             "vec_push(mut data,66)\nprint_view(w)\nprint_num(vec_len(data))", "data", b"A2\n", 1),
            ("let mut grid=Vec[Vec[usize]]()\ngrid.push(Vec[usize]())\ngrid.push(Vec[usize]())\n"
             "let row=grid[0].view()\ngrid[1].push(4)\nprint_num(row.len)\nprint_num(grid[1][0])",
             "grid", b"0\n4\n", 2),
            ("let mut box=Nest(Pair(Vec[usize](),Vec[usize]()))\nlet w=box.inner.left.view()\n"
             "box.inner.right.push(8)\nfill(mut box.inner)\nprint_num(w.len)\nprint_num(box.inner.left[0])",
             "box.inner.left", b"0\n9\n", 2),
        ]:
            with self.subTest(code=code):
                prefix = (PAIR + "type Nest={inner:Pair}\nfn main()->Unit = ").encode()
                self.entry.write_bytes(prefix + b"()")
                body = ("{\n" + code + "\n}").encode()
                focus = "--file", self.entry, "--focus", "main", "--body"
                issue = self.reject(*focus, body)
                self.assertEqual((issue["code"], issue["owner"]), ("live_view", protected))
                origin, last = issue["related"]
                self.assertTrue(body[slice(*last["body"])].startswith(issue["view"].encode()))
                start = origin["body"][0]
                write = body.rindex(b"\n", 0, issue["body"][0]) + 1
                rest = body.index(b"\n", write) + 1
                stop = body.index(b"\n", last["body"][1]) + 1
                self.assertLess(start, write)
                self.assertLess(rest, stop)
                line, kept = body[write:rest], body[start:write] + body[rest:stop]
                # The view can stay in the same block. Its own block works as well.
                for uses in (kept, b"{\n" + kept + b"}\n"):
                    repaired = body[:start] + uses + line + body[stop:]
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
