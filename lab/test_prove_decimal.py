"""Exercise the proof on complete compiler units and native decimal routines."""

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

from bootstrap.test_compiler import build_native
from lab import prove_decimal as decimal
from tools.diagnostics import Diagnostic


@unittest.skipUnless(decimal.DEFAULT_COMPILER.is_file(), "run make check to build slopc")
class DecimalProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = decimal.compiler_source().encode()
        cls.functions = {fn.children[0].text(cls.source): fn
                         for fn in decimal.declarations(decimal.DEFAULT_COMPILER, cls.source)
                         if fn.kind == "function"}

    def mutate(self, name, old, new):
        fn = self.functions[name]
        text = fn.text(self.source).replace("\r\n", "\n")
        self.assertEqual(text.count(old), 1)
        return self.source[:fn.start] + text.replace(old, new).encode() + self.source[fn.end:]

    def test_both_functions_at_both_widths(self):
        proc = subprocess.run([sys.executable, "-m", "lab.prove_decimal", "--compiler", "build/slopc"],
                              cwd=decimal.ROOT, capture_output=True, check=True)
        report = json.loads(proc.stdout)
        self.assertEqual(report["compiler_source_sha256"], sha256(self.source).hexdigest())
        self.assertEqual(report["slopc_sha256"], sha256(decimal.DEFAULT_COMPILER.read_bytes()).hexdigest())
        self.assertEqual(report["runtime_helpers_sha256"], decimal.HELPERS)
        self.assertEqual(report["buffer_helpers_sha256"], decimal.BUFFER)
        self.assertEqual(report["proved"], ["fits", "decimal"])
        self.assertTrue(report["assumes"] and report["unproved"] and report["requires"])
        self.assertEqual(set(report["checks"]), {"32", "64"})
        for bits, check in report["checks"].items():
            self.assertEqual(check["usize_max"], 2**int(bits) - 1)
            for name in ("fits", "decimal"):
                self.assertIn(f"{name} zero scan canonical nonempty suffix", check[name])
                self.assertIn(f"{name} zero scan measure decreases", check[name])
            self.assertIn("decimal output slice in bounds", check["decimal"])
            for phase in ("comparison", "result"):
                for name in ("digits", "bound"):
                    self.assertIn(f"fits {phase} {name} index in bounds", check["fits"])
            self.assertIn("fits comparison measure decreases", check["fits"])
            self.assertIn("fits comparison first difference or end", check["fits"])
            self.assertIn("fits result first different digit decides", check["fits"])

    def test_equivalent_rewrites(self):
        for edit in (
            ("fits", "start+1<digits.len", "start<digits.len-1"),
            ("fits", "i<length && i<bound.len", "!(i>=bound.len || i>=length)"),
            ("fits", "digits[start+i]<bound[i]", "bound[i]>digits[i+start]"),
            ("fits", "length<bound.len", "length<bound.len && bound[0]!=48"),
            ("decimal", "s[i]==48", "48>=s[i]"),
            ("decimal", "i=i+1", "i=i+2-1"),
            ("decimal", "i..s.len", "s.len-(s.len-i)..s.len"),
        ):
            with self.subTest(edit=edit):
                decimal.verify(self.mutate(*edit))

    def test_unsafe_access_arithmetic_and_progress(self):
        for name, old, new, reason in (
            ("fits", "start+1<digits.len", "start+2<=digits.len", "add fits usize"),
            ("fits", "start=start+1", "start=start", "zero scan measure decreases"),
            ("fits", "i<length && i<bound.len", "i<length", "bound index in bounds"),
            ("fits", "i<length && i<bound.len", "i<bound.len", "digits index in bounds"),
            ("fits", "i==length || digits[start+i]<bound[i]",
             "digits[start+i]<bound[i] || i==length", "digits index in bounds"),
            ("fits", "length-i", "length-i-1", "sub fits usize"),
            ("fits", "i=i+1", "i=i", "comparison measure decreases"),
            ("decimal", "s[i]==48", "s[i+2]==48", "s index in bounds"),
            ("decimal", "i=i+1", "i=i+3-2", "add fits usize"),
            ("decimal", "s.len-i", "i", "zero scan measure decreases"),
            ("decimal", "i..s.len", "i+1..i", "slice in bounds"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason + " counterexample"):
                decimal.verify(self.mutate(name, old, new))

    def test_safe_but_wrong_results(self):
        for name, old, new, reason in (
            ("fits", "digits[start]==48", "digits[start]==49", "zero scan inductive invariant"),
            ("fits", "length=digits.len-start", "length=digits.len", "normalized length"),
            ("fits", "digits[start+i]==bound[i]", "true", "comparison inductive invariant"),
            ("fits", "digits[start+i]==bound[i]", "false", "first difference or end"),
            ("fits", "length<bound.len", "false", "shorter fits"),
            ("fits", "length<bound.len", "length!=bound.len", "longer rejected"),
            ("fits", "i==length ||", "i<length &&", "equal fits"),
            ("fits", "digits[start+i]<bound[i]", "digits[start+i]>bound[i]", "different digit decides"),
            ("decimal", "s[i]==48", "false", "canonical nonempty suffix"),
            ("decimal", "i+1<s.len", "i<s.len", "zero scan inductive invariant"),
            ("decimal", "i..s.len", "0..s.len", "complete normalized suffix"),
            ("decimal", "i..s.len", "i..s.len-1", "complete normalized suffix"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason + " counterexample"):
                decimal.verify(self.mutate(name, old, new))

    def test_failure_only_on_the_wider_target(self):
        for name, old, new in (
            ("fits", "i<length", "i<length && length<=4294967295"),
            ("decimal", "i+1<s.len", "i+1<s.len && s.len<=4294967295"),
        ):
            # The first width succeeds. No partial success may reach stdout.
            data = self.mutate(name, old, new)
            out, error = StringIO(), StringIO()
            with (self.subTest(name=name), patch.object(sys, "argv", ["prove_decimal"]),
                  patch.object(decimal, "compiler_source", return_value=data.decode()),
                  redirect_stdout(out), redirect_stderr(error)):
                self.assertEqual(decimal.main(), 1)
                self.assertEqual(out.getvalue(), "")
                self.assertRegex(json.loads(error.getvalue())["error"], f"64-bit {name} .*counterexample")

    def test_unknown_unsupported_or_unchecked(self):
        for name, old, new, reason in (
            ("fits", "digits bound:Bytes", "digits:Bytes,bound:Bytes", "unsupported fits signature"),
            ("fits", "i=i+1", "i=i+1\ni=i+1", "unsupported fits comparison loop"),
            ("fits", "let length=", "let length:usize=", "unsupported fits block"),
            ("decimal", "s[i]==48", "false && digit(s[i])", "unsupported Bool"),
            ("decimal", "i=i+1", "i=mul(i,1)+1", "unsupported usize"),
            ("decimal", 'write(")")', 'write("u)")', "unsupported decimal block"),
            ("decimal", "i=i+1", "i=true", "compile "),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                decimal.verify(self.mutate(name, old, new))
        with self.assertRaisesRegex(ValueError, "compile "):
            decimal.verify(self.source + b"\nfn unrelated()->usize = false\n")
        with patch.object(decimal, "native", return_value=b""):
            with self.assertRaisesRegex(ValueError, "empty compiler output"):
                decimal.verify(self.source)
        with patch.object(decimal.z3.Solver, "check", return_value=decimal.z3.unsat):
            with self.assertRaisesRegex(ValueError, "empty fits domain"):
                decimal.verify(self.source)
        with patch.object(decimal.z3.Solver, "check", side_effect=[decimal.z3.sat, decimal.z3.unknown]):
            with self.assertRaisesRegex(ValueError, "unknown"):
                decimal.verify(self.source)

    def test_write_cannot_be_shadowed(self):
        declaration = 'provide("Unit","self mut Compiler,u8","write")'
        first = 'service(pure,"Bool","self Bytes,u8","contains")'
        private = 'else if compiler_mode() {'
        for old, new, reason in (
            (first, declaration + "\n " + first, "write declaration"),
            (private, private + "\n if true then " + declaration + " else ()", "prelude registration"),
            (private, private + "\n if true { " + declaration + " }", "prelude registration"),
            ('"compiler_image"', '"compiler_image write"', "write declaration"),
            ('"parameter write"', '"parameter write write"', "write declaration"),
            ('"Buffer,Bytes","buf_append"', '"Bytes,Buffer","buf_append"', "buf_append declaration"),
            ('"buf_append"', '"buf_append buf_append"', "buf_append declaration"),
            ('"buf_append"', '"renamed"', "buf_append declaration"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                decimal.verify(self.mutate("prelude", old, new))
        for services in ("host_services", "core_services"):
            for name in ("write", "buf_append"):
                with (self.subTest(services=services, name=name),
                      self.assertRaisesRegex(ValueError, name + " declaration")):
                    decimal.verify(self.mutate(services, "{", "{\n " + declaration.replace("write", name)))

    def test_live_slop_writer(self):
        for old, new in (
            ("self.output", "buffer()"),
            ("self.output,text", 'self.output,""'),
            ("buf_append(self.output,text)", "{ buf_clear(self.output)\n buf_append(self.output,text) }"),
            ("mut self:Compiler,text:Bytes)->Unit = buf_append(self.output",
             "in self:Compiler,text:Bytes)->Unit = buf_append(buffer()"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "unsupported write definition"):
                decimal.verify(self.mutate("write", old, new))

    def test_compiler_rejects_read_only_writer_before_proof(self):
        with self.assertRaisesRegex(Diagnostic, "read-only compiler context") as error:
            decimal.verify(self.mutate("write", "mut self", "in self"))
        self.assertEqual(error.exception.fields["category"], "compile")

    def test_provenance_and_dependency_drift(self):
        data = "// ✓\n".encode() + self.source + b"\nfn unrelated()->Bool = true\n"
        data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.assertEqual(decimal.verify(data)["compiler_source_sha256"], sha256(data).hexdigest())
        with self.assertRaisesRegex(ValueError, "write declaration"):
            decimal.verify(self.mutate("prelude", "parameter write", "parameter renamed"))
        with patch.dict(decimal.HOST, write=(["mut Compiler", "Bytes"], "Unit")):
            with self.assertRaisesRegex(ValueError, "unexpected write primitive"):
                decimal.check_runtime()
        read = Path.read_bytes
        for old, new, reason in (
            (b"i < s.len", b"i <= s.len", "changed runtime helpers"),
            (b"b->len = end", b"b->len = 0", "changed buffer helpers"),
            (b"b->data + b->len, text.data", b"b->data, text.data", "changed buffer helpers"),
            (b"realloc(data, n * width)", b"realloc(data, n)", "changed buffer helpers"),
        ):
            with patch.object(Path, "read_bytes", lambda path: read(path).replace(old, new)):
                with self.assertRaisesRegex(ValueError, reason):
                    decimal.check_runtime()
        def crlf(path):
            return read(path).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")

        with patch.object(Path, "read_bytes", crlf):
            decimal.check_runtime()

    @unittest.skipUnless(shutil.which(os.environ.get("CC", "cc")), "no C11 compiler")
    def test_long_literals_through_native_compiler(self):
        zeros = "0" * 16384
        program = f"""fn main()->Unit = {{
 print_num({zeros})
 print_num({zeros}8)
 print_num(widen({zeros}255))
 print_num({zeros}4294967295)
}}
"""
        code = decimal.native(decimal.DEFAULT_COMPILER, program.encode())
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "program"
            build_native(code, exe)
            output = subprocess.check_output([exe], timeout=5)
        self.assertEqual(output.splitlines(), [b"0", b"8", b"255", b"4294967295"])
        for digits, expression in (("256", "widen({})"), ("18446744073709551616", "{}")):
            literal = zeros + digits
            program = f"fn main()->Unit = print_num({expression.format(literal)})".encode()
            with self.assertRaisesRegex(Diagnostic, "integer literal out of range") as error:
                decimal.native(decimal.DEFAULT_COMPILER, program)
            issue = error.exception.fields
            self.assertEqual(issue["category"], "compile")
            self.assertEqual(program[issue["start"]:issue["end"]], literal.encode())

    @unittest.skipUnless(shutil.which(os.environ.get("CC", "cc")), "no C11 compiler")
    def test_native_functions_against_integer_oracle(self):
        # Replace just the compile body so decimal runs with the real Slop
        # host and writer even on spellings the regular front end rejects.
        cases = [("0", "0"), ("1", "0"), ("0008", "9"), ("009", "8"), ("099", "100"),
                 ("100", "99"), ("0" * 16384, "0"), ("0" * 16384 + "89", "90"),
                 ("1" + "8" * 500 + "9", "1" + "8" * 500 + "8")]
        for bits in (8, 32, 64):
            maximum = 2**bits - 1
            cases.extend(("000" + str(n), str(maximum)) for n in (maximum - 1, maximum, maximum + 1))
        calls, expected = [], []
        for digits, bound in cases:
            calls.append(f'emit_pair("{digits}","{bound}")')
            value = int(digits.lstrip("0") or "0")
            accepted = "yes" if value <= int(bound) else "no"
            expected.append(f"{accepted} ((size_t){value})")
        body = self.functions["compile"].children[3]
        program = self.source[:body.start] + ("{\n" + "\n".join(calls) + "\n}").encode() + self.source[body.end:]
        program += rb"""
fn emit_pair(mut self:Compiler,s b:Bytes)->Unit = {
 write(if fits(s,b) then "yes " else "no ")
 decimal(s)
 write("\n")
}
"""
        code = decimal.native(decimal.DEFAULT_COMPILER, program, "--compiler")
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "decimal"
            build_native(code, exe)
            output = subprocess.check_output([exe], input=b"fn main()->Unit = ()", timeout=5)
        self.assertEqual(output.decode().splitlines(), expected)


if __name__ == "__main__":
    unittest.main()
