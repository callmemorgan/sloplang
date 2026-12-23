"""Check the actual tokenizer, including edits to recovery and lookahead paths."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.sources import SOURCE
from bootstrap.test_compiler import build_native
from lab import prove_tokenizer as tok


@unittest.skipUnless(tok.DEFAULT_COMPILER.is_file(), "run make check to build slopc")
class TokenizerProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = tok.compiler_source().encode()
        cls.functions = {node.children[0].text(cls.source): node
                         for node in tok.declarations(tok.DEFAULT_COMPILER, cls.source)
                         if node.kind == "function"}

    def mutate(self, name, old, new):
        fn = self.functions[name]
        text = fn.text(self.source).replace("\r\n", "\n")
        self.assertEqual(text.count(old), 1)
        return self.source[:fn.start] + text.replace(old, new).encode() + self.source[fn.end:]

    def test_both_widths_on_live_source(self):
        result = subprocess.run([sys.executable, "-m", "lab.prove_tokenizer", "--compiler", "build/slopc"],
                                cwd=tok.ROOT, check=True, capture_output=True)
        report = json.loads(result.stdout)
        self.assertEqual(report["proved"], "next_token")
        self.assertEqual(report["compiler_source_sha256"], sha256(self.source).hexdigest())
        self.assertEqual(report["slopc_sha256"], sha256(tok.DEFAULT_COMPILER.read_bytes()).hexdigest())
        self.assertEqual(report["runtime_helpers_sha256"], tok.HELPERS)
        self.assertEqual(report["host_helpers_sha256"], tok.HOST_HELPERS)
        self.assertTrue(report["assumes"] and report["requires"] and report["unproved"])
        self.assertEqual(set(report["checks"]), {"32", "64"})
        for bits, details in report["checks"].items():
            self.assertEqual(details["usize_max"], 2**int(bits) - 1)
            goals = details["goals"]
            for routine in ("word", "number", "fraction", "exponent", "space", "quoted", "comment", "invalid"):
                for check in ("initial invariant", "inductive invariant", "measure decreases", "src index in bounds"):
                    self.assertIn(f"{routine} {check}", goals)
            for goal in ("word src slice in bounds", "quoted BadEscape span", "quoted UnclosedString span",
                         "number fraction precondition", "number has_exponent precondition",
                         "fraction has_exponent precondition", "has_exponent src index in bounds",
                         "number exponent precondition", "fraction exponent precondition",
                         "fraction Real span", "exponent Real span",
                         "scan comment precondition", "symbol invalid precondition", "next_token Eof span",
                         "next_token scan precondition"):
                self.assertIn(goal, goals)

    def test_stall_overrun_and_incorrect_eof(self):
        for name, old, new, reason in (
            ("next_token", "i>=src.len", "i>src.len", "src index in bounds"),
            ("next_token", "i>=src.len", "i<=src.len", "Eof span"),
            ("next_token", "Eof(src.len)", "Eof(0)", "Eof span"),
            ("next_token", "Eof(src.len)", "Invalid(src.len)", "Invalid span"),
            ("word", "src[i..j]", "src[j..i]", "src slice in bounds"),
            ("number", "j=j+1", "j=j+2-1", "add fits usize"),
            ("fraction", "j=j+1", "j=j", "measure decreases"),
            ("exponent", "Real(j)", "Real(i)", "Real span"),
            ("exponent", "then i+2", "then i+3", "add fits usize"),
            ("space", "j=j+1", "j=j", "measure decreases"),
            ("comment", "src.len-j", "j", "measure decreases"),
            ("invalid", "Invalid(j)", "Invalid(i)", "Invalid span"),
            ("quoted", "BadEscape(j+1)", "BadEscape(i)", "BadEscape span"),
            ("quoted", "UnclosedString(j)", "UnclosedString(j+1)", "add fits usize"),
            ("quoted", "StringLit(j+1)", "StringLit(j+2)", "add fits usize"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, f"{name} {reason} counterexample"):
                tok.verify(self.mutate(name, old, new))

    def test_lookahead_and_short_circuiting(self):
        for name, old, new, reason in (
            ("number", "j+1<src.len", "j+1<=src.len", "src index in bounds"),
            ("number", "fraction(src,j+1)", "fraction(src,j+2)", "fraction precondition"),
            ("number", "then exponent(src,j)", "then exponent(src,0)", "exponent precondition"),
            ("fraction", "j<src.len && has_exponent", "has_exponent", "has_exponent precondition"),
            ("has_exponent", "i+1<src.len", "i+1<=src.len", "src index in bounds"),
            ("has_exponent", "i+2<src.len", "i+2<=src.len", "src index in bounds"),
            ("has_exponent", "i+2<src.len", "i+3-1<src.len", "add fits usize"),
            ("exponent", "i+1<src.len", "i+1<=src.len", "src index in bounds"),
            ("quoted", "j+1<src.len", "j+1<=src.len", "src index in bounds"),
            ("quoted", "escape &&", "!escape &&", "src index in bounds"),
            ("quoted", "j==src.len ||", "j==src.len &&", "src index in bounds"),
            ("quoted", "then j+2", "then j+3", "add fits usize"),
            ("scan", '"//"', '"/"', "comment precondition"),
            ("scan", r'"\r\n") then Newline', r'"\n") then Newline', "add fits usize"),
            ("symbol", '"==>"', '"=="', "add fits usize"),
            ("symbol", "pair(src[i],src[i+1])", "pair(src[i],src[i+2])", "src index in bounds"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, f"{name} {reason} counterexample"):
                tok.verify(self.mutate(name, old, new))

    def test_equivalent_edits_and_classification_boundary(self):
        for edit in (
            ("quoted", "j+1<src.len", "j<src.len-1"),
            ("symbol", "i+3", "1+i+2"),
            ("scan", '"//"', '"é"'),  # Two bytes, even though the comment marker changed.
            ("number", "Integer(j)", "Space(j)"),  # Progress does not imply classification.
        ):
            with self.subTest(edit=edit):
                tok.verify(self.mutate(*edit))

    def test_target_width_and_no_partial_success(self):
        arg = "if i==4294967294 then i+2-1 else i+1"
        changed = self.mutate("number", "j=i+1", "j=" + arg)
        program = tok.checked_bodies(tok.DEFAULT_COMPILER, changed)
        tok.Progress(64).check(*program)
        with self.assertRaisesRegex(ValueError, "32-bit number add fits usize counterexample"):
            tok.Progress(32).check(*program)
        data = self.mutate("scan", "Newline(i+1)", "if i<4294967295 then Newline(i+1) else Eof(i)")
        out, err = StringIO(), StringIO()
        with (patch.object(sys, "argv", ["prove_tokenizer"]),
              patch.object(tok, "compiler_source", return_value=data.decode()),
              redirect_stdout(out), redirect_stderr(err)):
            self.assertEqual(tok.main(), 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("64-bit scan Eof span counterexample", json.loads(err.getvalue())["error"])

    def test_unchecked_unknown_recursive_and_unsupported(self):
        for name, old, new, reason in (
            ("digit", 'contains("0123456789",c)', "digit(c)", "unsupported tokenizer predicate"),
            ("has_exponent", "digit(src[i+1])", "has_exponent(src,i)", "unsupported Bool"),
            ("pair", "a==b", "false && pair(a,b)", "unsupported tokenizer predicate"),
            ("scan", "symbol(src,i)", "scan(src,i,c)", "unsupported token result"),
            ("quoted", "bad=false", "bad=letter(src[i]) && false && keyword(src)", "unsupported Bool"),
            ("comment", "j=j+1", "j=mul(j,1)+1", "unsupported usize"),
            ("word", "j=j+1", "j=j+1\nj=j+1", "unsupported tokenizer loop"),
            ("word", "let mut j=i+1", "let mut j:usize=i+1", "unsupported tokenizer block"),
            ("word", "j=j+1", "j=false", "compile "),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                tok.verify(self.mutate(name, old, new))
        with self.assertRaisesRegex(ValueError, "compile "):
            tok.verify(self.source + b"\nfn unrelated()->usize = false")
        with patch.object(tok.z3.Solver, "check", return_value=tok.z3.unsat):
            with self.assertRaisesRegex(ValueError, "empty word boundary"):
                tok.verify(self.source)
        with patch.object(tok.z3.Solver, "check", side_effect=[tok.z3.sat, tok.z3.unknown]):
            with self.assertRaisesRegex(ValueError, "unknown"):
                tok.verify(self.source)

    def test_live_parser_contract(self):
        for old, new in (
            ("next_token(src,start)", "next_token(src,0)"),
            ("start==src.len", "start!=src.len"),
            ('end==src.len && tag=="Eof"', 'end==src.len || tag=="Eof"'),
            ("start<end", "start<=end"),
            ("end<=src.len", "true"),
            ('tag!="Eof"', 'tag=="Eof"'),
            ("Lookahead(start,tag,end,newline)", "Lookahead(end,tag,start,newline)"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "changed scan_one contract"):
                tok.verify(self.mutate("scan_one", old, new))
        with self.assertRaisesRegex(ValueError, "changed Lookahead layout"):
            tok.verify(self.source.replace(b"start:usize,kind:Bytes,end:usize", b"end:usize,kind:Bytes,start:usize"))

    def test_trusted_dependencies(self):
        for name, old, new, reason in (
            ("prelude", '"starts_with"', '"starts_with starts_with"', "starts_with declaration"),
            ("prelude", '"contains"', '"renamed"', "contains declaration"),
            ("prelude", '"contains"', '"contains letter"', "shadows a tokenizer definition"),
            ("host_services", '"token_tag"', '"token_tag token_tag"', "token_tag declaration"),
            ("host_services", '"Token","token_end"', '"Bytes","token_end"', "token_end declaration"),
            ("host_services", '"ensure"', '"renamed"', "ensure declaration"),
            ("host_services", '"ensure"', '"ensure scan_one"', "shadows a tokenizer definition"),
            ("core_services", '"core_require"', '"core_require scan_one"', "shadows a tokenizer definition"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                tok.verify(self.mutate(name, old, new))
        with patch.dict(tok.scan.HOST, token_end=(["Token"], "Bytes")):
            with self.assertRaisesRegex(ValueError, "unexpected token_end signature"):
                tok.verify(self.source)
        read = Path.read_bytes
        for old, new, reason in (
            (b"word.len <= s.len - at", b"true", "changed runtime helpers"),
            (b"((s).data[(i)])", b"((s).data[(i)+1])", "changed runtime helpers"),
            (b"strlen(token.kind)", b"0", "changed parser host helpers"),
            (b"return token.end;", b"return 0;", "changed parser host helpers"),
            (b"return token.end; }", b"return token.end; } /* longer line */", "changed parser host helpers"),
            (b"return token.end; }", b"\n if (token.end) { return token.end; }\n return 0;\n}",
             "changed parser host helpers"),
            (b"if (test) return;", b"if (!test) return;", "changed parser host helpers"),
        ):
            with self.subTest(old=old), patch.object(Path, "read_bytes", lambda path: read(path).replace(old, new)):
                with self.assertRaisesRegex(ValueError, reason):
                    tok.check_runtime()
        with patch.object(Path, "read_bytes", lambda path: read(path).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")):
            tok.check_runtime()

    @unittest.skipUnless(shutil.which(os.environ.get("CC", "cc")), "no C11 compiler")
    def test_native_parser_rejects_bad_token_spans(self):
        # Give the unchanged Slop caller a missing EOF, a stalled token, an
        # early EOF and an overrun. Each must stop before the grammar runs.
        body = self.functions["next_token"].children[3]
        broken = b"""if i==src.len then Space(i)
 else if src[i]==97 then Name(i)
 else if src[i]==98 then Eof(i+1)
 else Name(i+2)"""
        data = self.source[:body.start] + broken + self.source[body.end:]
        code = tok.native(tok.DEFAULT_COMPILER, data, "--compiler")
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "parser"
            build_native(code, exe)
            for src in (b"", b"a", b"b", b"c"):
                with self.subTest(src=src):
                    proc = subprocess.run([exe, "--tree"], input=src, capture_output=True, timeout=5)
                    self.assertEqual(proc.returncode, 2, proc.stderr)
                    self.assertIn(b"invalid token span" if src else b"missing EOF", proc.stderr)
                    self.assertEqual(proc.stdout, b"")

    @unittest.skipUnless(shutil.which(os.environ.get("CC", "cc")), "no C11 compiler")
    def test_native_progress_from_every_byte(self):
        # Exercise the same tokenizer in ordinary Slop on arbitrary bytes, even
        # offsets within an invalid UTF-8 sequence, and on the empty suffix.
        cases = ["Eof(end) => i==n && end==n"]
        kinds, _ = tok.checked_bodies(tok.DEFAULT_COMPILER, self.source)
        cases.extend(f"{kind}(end) => i<end && end<=n" for kind in sorted(kinds - {"Eof"}))
        source = SOURCE.read_bytes() + b"\n" + ("""
fn valid(t:Token,i n:usize)->Bool = match t {
""" + ",\n".join(cases) + """
}
fn main(in src:[u8])->usize = {
 let mut failed = 0
 for i in 0..src.len+1 {
  if !valid(next_token(src,i),i,src.len) then { failed = 1 } else ()
 }
 failed
}
""").encode()
        code = tok.native(tok.DEFAULT_COMPILER, source)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "check"
            build_native(code, exe)
            for data in (b"", bytes(range(256)), b'//a\r\n==>"\\q" "bad\\',
                         b"0..3 1. 12e-4 3.40E+05 .2 1.2e-", SOURCE.read_bytes()):
                result = subprocess.run([exe], input=data, capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
