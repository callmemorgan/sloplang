"""Focus edit isolation, the recheck client and its one-edit benchmark."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.test_compiler import SCANNER
from tools.diagnostics import Diagnostic
from tools.focus import DEFAULT_COMPILER, Program, ROOT
from tools.recheck import Session, SessionError, _header, benchmark, response


UNIT = SCANNER + """fn plus(n:usize)->usize = n+1
fn compile(mut self:Compiler)->Unit = write("ok")
"""


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.enterContext(patch("tools.focus.compiler_source", return_value=UNIT))
        self.program = Program.load()
        self.revision = self.program.revision("plus")

    def test_independent_edits_and_focused_errors(self):
        p = self.program
        with Session(p) as session:
            for body in ("n+2", "false", "n+", "n+3", p.body("plus")):
                with self.subTest(body=body):
                    if body in ("false", "n+"):
                        with self.assertRaises(Diagnostic) as clean:
                            p.check("plus", body, self.revision)
                        with self.assertRaises(Diagnostic) as edit:
                            session.check("plus", body, self.revision)
                        self.assertEqual(edit.exception.fields, clean.exception.fields)
                        self.assertIn("body", edit.exception.fields)
                        continue
                    result = session.check("plus", body, self.revision)
                    self.assertEqual(result.output, p.check("plus", body, self.revision))
                    self.assertEqual(result.checked, int(body != "n+1"))
                    self.assertEqual(result.reused + result.checked, len(p.names()))
        self.assertEqual(p.data, UNIT.encode())

    def test_stale_before_after_and_on_diagnostic(self):
        p = self.program
        with Session(p) as session:
            for body in ("false", "n+2"):
                with patch.object(p, "inputs_current", side_effect=(True, False)):
                    with self.assertRaisesRegex(ValueError, "stale"):
                        session.check("plus", body, self.revision)
            self.source.return_value += "// changed elsewhere"
            with self.assertRaisesRegex(ValueError, "stale"):
                session.check("plus", "n+1", self.revision)
        with self.assertRaisesRegex(ValueError, "stale"):
            with Session(p):
                self.fail("opened a stale session")

    def test_isolation_precedes_native_reuse(self):
        with Session(self.program) as session, patch.object(session, "_compile") as compiler:
            with self.assertRaisesRegex(ValueError, "declarations changed"):
                session.check("plus", "n+1\nfn extra()->Unit = ()", self.revision)
            with self.assertRaisesRegex(ValueError, "stale"):
                session.check("plus", "n+2", self.program.revision("parse"))
            with self.assertRaisesRegex(ValueError, "revision"):
                session.check("plus", "n+2", None)
            compiler.assert_not_called()
        file = self.temp / "main.slop"
        file.write_text("fn main()->Unit = ()")
        program = Program.load(file)
        program.flags.remove("--overlay-stdin")
        with self.assertRaisesRegex(ValueError, "unsupported Focus flags"):
            Session(program)

    def test_request_validation_and_ambiguity(self):
        p = self.program
        with Session(p) as session:
            request = {"name": "compile", "revision": p.revision("compile"), "replace": ['"', ""]}
            for invalid in (None, {}, {**request, "body": "()"}, {**request, "replace": [1, 2]}):
                self.assertEqual(response(session, json.dumps(invalid))["code"], "invalid_request")
            stale = response(session, json.dumps({**request, "revision": "wrong"}))
            self.assertEqual(stale["code"], "stale_context")
            self.assertNotIn("ranges", stale)
            repeated = response(session, json.dumps(request))
            self.assertEqual(repeated["code"], "ambiguous_text")
            self.assertEqual(repeated["ranges"], [[6, 7], [9, 10]])
            with patch.object(p, "inputs_current", side_effect=(True, False)):
                changed = response(session, json.dumps(request))
                self.assertEqual(changed["code"], "stale_context")
                self.assertNotIn("ranges", changed)

    def test_benchmark_checks_outputs_and_reuse(self):
        report = benchmark(self.program)
        n = len(self.program.names())
        self.assertEqual(report["clean_matches"], n)
        self.assertEqual(report["changed_c"], n)
        self.assertEqual([row["name"] for row in report["rows"]], list(self.program.names()))
        for row in report["rows"]:
            self.assertEqual((row["checked"], row["reused"]), (1, n-1))
        with patch.object(self.program, "check", return_value=b"wrong C"):
            with self.assertRaisesRegex(ValueError, "clean C differs"):
                benchmark(self.program)

    def fake(self, code):
        # Delegate parsing to the real compiler. Replace only the framed process.
        path = self.temp / "compiler"
        path.write_text(f"""#!{sys.executable}
import json, os, sys, time
if sys.argv[1:] != ["--compiler", "--session"]:
    os.execv({str(DEFAULT_COMPILER)!r}, [{str(DEFAULT_COMPILER)!r}, *sys.argv[1:]])
def read():
    n = int(sys.stdin.buffer.readline())
    data = sys.stdin.buffer.read(n)
    assert len(data) == n
    return data
def send(data):
    header = json.dumps(dict(bytes=len(data), reused=0, checked={len(self.program.names())}))
    for ch in (header + "\\n").encode():
        os.write(1, bytes([ch]))
    for i in range(0, len(data), 317):
        os.write(1, data[i:i+317])
send(read())
""" + code)
        path.chmod(0o700)
        return Program.load(compiler=path)

    def test_large_utf8_request_and_fragmented_reply(self):
        p = self.fake("send(read())\nsys.stdin.buffer.read()")
        body = "n+2 // " + "🐉" * 50000
        with Session(p, timeout=60) as session:
            reply = session.check("plus", body, p.revision("plus"))
            self.assertEqual(reply.output, p.data.replace(b"n+1", body.encode()))

    def test_disappearing_binary_is_stale_even_when_session_is_open(self):
        p = self.fake("sys.stdin.buffer.read()")
        with Session(p) as session:
            p.compiler.unlink()
            with self.assertRaisesRegex(ValueError, "stale"):
                session.check("plus", "n+2", p.revision("plus"))
        with self.assertRaisesRegex(ValueError, "stale"):
            with Session(p):
                self.fail("reopened a stale binary")

    def test_invalid_or_truncated_frames_close_and_reap(self):
        for reply in (b"bad json\n", b'{"bytes":3,"checked":4,"reused":0}\nx',
                      b'{"bytes":1,"checked":0,"reused":0}\nx',
                      b'{"bytes":true,"checked":4,"reused":0}\nx',
                      b'{"category":"compile","start":0,"end":9000,"message":"bad"}\n',
                      b'{"bytes":1,"checked":4,"reused":0}\nxjunk'):
            with self.subTest(reply=reply):
                p = self.fake(f"read()\nos.write(1, {reply!r})")
                with Session(p, timeout=60) as session:
                    child = session.process
                    with self.assertRaises(SessionError):
                        session.check("plus", "n+2", p.revision("plus"))
                    self.assertIsNotNone(child.poll())
                    self.assertTrue(all(pipe.closed for pipe in (child.stdin, child.stdout, child.stderr)))

    def test_timeout_covers_stalled_read_write_and_shutdown(self):
        for code in ("read()\ntime.sleep(60)", "time.sleep(60)", "sys.stdin.buffer.read()\ntime.sleep(60)"):
            with self.subTest(code=code):
                p = self.fake(code)
                with self.assertRaisesRegex(SessionError, "timed out|failed to stop"):
                    with Session(p) as session:
                        child = session.process
                        session.timeout = 0.1
                        if not code.startswith("sys."):
                            session.check("plus", "n+2 //" + "x"*200000, p.revision("plus"))
                self.assertIsNotNone(child.poll())


class FileTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.entry = self.root / "main.slop"

    def test_single_file_input_and_mapped_errors(self):
        src = "fn step(x:usize)->usize !{} = x+1\nfn main()->usize !{} = step(2)\n"
        self.entry.write_text(src)
        p = Program.load(self.entry)
        rev = p.revision("step")
        with Session(p) as session:
            with self.assertRaisesRegex(ValueError, "declarations changed"):
                session.check("step", "x\nfn extra()->Unit = ()", rev)
            for body in ("false", "x+", "{ // 🐉\n print_num(x)\n x }"):
                with self.subTest(body=body):
                    with self.assertRaises(Diagnostic) as fresh:
                        p.check("step", body, rev)
                    with self.assertRaises(Diagnostic) as edit:
                        session.check("step", body, rev)
                    self.assertEqual(edit.exception.fields, fresh.exception.fields)
            for body in ("x+2", "x+3", "x+1"):
                edit = session.check("step", body, rev)
                self.assertEqual(edit.output, p.check("step", body, rev))
                self.assertEqual(edit.checked + edit.reused, 2)
        self.assertEqual(self.entry.read_text(), src)

    def test_imported_private_functions_and_aliases_are_counted_once(self):
        dep = self.root / "lib.slop"
        dep.write_text("fn inner()->usize = 1\npub fn a()->usize = inner()\npub fn b()->usize = a()")
        alias = self.root / "alias.slop"
        alias.symlink_to(dep)
        self.entry.write_text("use lib.{a}\nuse alias.{b}\nfn main()->usize = a()+b()")
        p = Program.load(self.entry)
        rev = p.revision("main")
        with Session(p) as session:
            self.assertEqual(session.baseline.checked, 4)
            edit = session.check("main", "a()", rev)
            self.assertEqual(edit.checked + edit.reused, 4)
            self.assertEqual(edit.output, p.check("main", "a()", rev))
            alias.unlink()
            alias.write_bytes(dep.read_bytes())
            with self.assertRaisesRegex(ValueError, "stale"):
                session.check("main", "a()", rev)

    def test_inline_lambdas_are_counted_with_the_functions_that_hold_them(self):
        for name, lambdas in (("commands", 1), ("pipeline", 2), ("row_error", 2), ("stream", 3),
                              ("sum_even", 3), ("threshold", 2)):
            with self.subTest(name=name):
                p = Program.load(ROOT/"examples"/(name+".slop"))
                with Session(p) as session:
                    self.assertEqual(session.baseline.lambdas, lambdas)
                    edit = session.check("main", p.body("main"), p.revision("main"))
                    self.assertEqual(edit.output, session.baseline.output)
        self.entry.write_text("type Step = fn(usize)->usize !{}\nfn run(f:Step)->usize = f(1)\n"
                              "fn main()->usize = run(|x| x+1)\n")
        p = Program.load(self.entry)
        rev = p.revision("main")
        with Session(p) as session:
            # An edit can add or remove a lambda.
            for body, lambdas in (("7", 0), ("run(|x| x+2)", 1), ("run(|x| x+1)+run(|x| x+2)", 2)):
                edit = session.check("main", body, rev)
                self.assertEqual((edit.lambdas, edit.checked + edit.reused), (lambdas, 2+lambdas))
                self.assertEqual(edit.output, p.check("main", body, rev))

    def test_dependency_diagnostic_is_relative_to_its_own_source(self):
        dep = self.root / "lib.slop"
        dep.write_text("pub fn value()->usize = ".ljust(500) + "false")
        self.entry.write_text("use lib.{value}\nfn main()->usize = value()")
        p = Program.load(self.entry)
        with self.assertRaises(Diagnostic) as fresh:
            p.check("main", p.body("main"), p.revision("main"))
        with self.assertRaises(Diagnostic) as baseline:
            with Session(p):
                self.fail("accepted a broken dependency")
        self.assertEqual(baseline.exception.fields, fresh.exception.fields)
        self.assertEqual(baseline.exception.fields["file_span"], [500, 505])
        run = subprocess.run([sys.executable, "-B", "-m", "tools.recheck", "--json", "--file", self.entry],
                             cwd=ROOT, input=b"", capture_output=True, timeout=20)
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(run.stdout)
        self.assertEqual(json.loads(run.stderr), {"error": str(fresh.exception), **fresh.exception.fields})

    def test_invalid_diagnostic_metadata_fails_closed(self):
        path = str(self.entry)
        data = "// 🐉\r\n  bad".encode()
        error = dict(category="compile", code="bad", message="bad", file=path,
                     start=len(data)-3, end=len(data), line=2, column=3)
        files = {path: data}
        self.assertEqual(_header(json.dumps(error), 1, files)["file_span"], [len(data)-3, len(data)])
        for bad in (dict(file=path + ".other"), dict(file=None), dict(file=[]),
                    dict(end=len(data)+1), dict(column=2), dict(line=1), dict(column=True)):
            with self.subTest(bad=bad), self.assertRaises(SessionError):
                _header(json.dumps({**error, **bad}), 1, files)

    def test_dependency_changed_before_result_is_rejected(self):
        dep = self.root / "lib.slop"
        dep.write_text("pub fn a()->usize = 3")
        self.entry.write_text("use lib.{a}\nfn main()->usize = a()")
        p = Program.load(self.entry)
        with Session(p) as session:
            compile_unit = session._compile

            def change_dependency(data):
                result = compile_unit(data)
                dep.write_text("pub fn a()->usize = 4")
                return result

            with patch.object(session, "_compile", side_effect=change_dependency):
                with self.assertRaisesRegex(ValueError, "stale"):
                    session.check("main", "a()+1", p.revision("main"))

    def test_cli_module_edits_and_owner_benchmark(self):
        (self.root / "sub").mkdir()
        entry = self.root / "sub" / "main.slop"
        (self.root / "lib.slop").write_text(
            "pub type Calc = fn(usize)->usize !{}\npub fn run(f:Calc)->usize = f(1)")
        src = """use lib.{run}
fn step(x:usize)->usize = x+1
fn length(in data:ByteVec)->usize !{} = vec_len(data)
fn main()->usize !{alloc} = {
 let b=byte_vec()
 if length(b)==0 then { return run(step) } else ()
 0
}
"""
        entry.write_text(src)
        p = Program.load(entry, root=self.root)
        rev = p.revision("step")
        cmd = [sys.executable, "-B", "-m", "tools.recheck", "--json",
               "--file", entry, "--root", self.root]
        bad = "{ // 🐉\n print_num(x)\n x }"
        with self.assertRaises(Diagnostic) as fresh:
            p.check("step", bad, rev)
        requests = [{"body": bad}, {"replace": ["x+1", "x+2"]}]
        lines = "".join(json.dumps(dict(row, name="step", revision=rev)) + "\n" for row in requests)
        run = subprocess.run(cmd, cwd=ROOT, input=lines.encode(), capture_output=True, timeout=20)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        error, edit = map(json.loads, run.stdout.splitlines())
        self.assertEqual(error, {"ok": False, **fresh.exception.fields})
        self.assertEqual(error["function"], "main")
        self.assertEqual(edit["reused"] + edit["checked"], 4)
        report = json.loads(subprocess.check_output([*cmd, "--benchmark"], cwd=ROOT, timeout=20))
        self.assertEqual((report["functions"], report["total_functions"]), (3, 4))
        self.assertEqual((report["changed_c"], report["clean_matches"]), (3, 3))
        self.assertTrue(all(r["checked"] + r["reused"] == 4 for r in report["rows"]))
        self.assertEqual(entry.read_text(), src)


class CliTests(unittest.TestCase):
    def test_stream_survives_invalid_inputs(self):
        program = Program.load()
        base = {"name": "letter", "revision": program.revision("letter")}
        rows = [{"body": "0"}, {"replace": [program.body("letter"), "true"]}, {"body": "false"}]
        data = "bad json\n" + "".join(json.dumps({**base, **row}) + "\n" for row in rows)
        run = subprocess.run([sys.executable, "-B", "-m", "tools.recheck", "--json"],
                             cwd=ROOT, input=data.encode(), capture_output=True, timeout=20)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        invalid, diagnostic, *checked = map(json.loads, run.stdout.splitlines())
        self.assertEqual(invalid["code"], "invalid_request")
        self.assertEqual(diagnostic["body"], [0, 1])
        self.assertEqual(diagnostic["function"], "letter")
        self.assertEqual(len(checked), 2)
        for item in checked:
            self.assertTrue(item["ok"])
            self.assertEqual((item["checked"], item["reused"]), (1, len(program.names())-1))
            self.assertEqual(item["revision"], base["revision"])


if __name__ == "__main__":
    unittest.main()
