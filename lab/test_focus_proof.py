"""Exercise the proof gate through native Focus and real solver queries."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import chain, repeat
from pathlib import Path
from unittest.mock import patch

import z3

from bootstrap.sources import compiler_path
from lab import contracts, focus_proof, test_verified as builds

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SLOPC = compiler_path()
LAUNCHER = ROOT / "slop"


class FocusProofTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="focus proofs "))).resolve()
        self.entry = self.root / "main.slop"
        self.env = {"SLOPC": str(SLOPC), "PYTHON": sys.executable, "PATH": "/missing", "CC": "/missing"}

    def query(self, name, *args, entry=None, expect=0, data=b"", proof=True, as_json=True):
        cmd = [LAUNCHER, "focus", name, "--file", entry or self.entry, *args]
        if proof:
            cmd.append("--prove")
        if as_json:
            cmd.append("--json")
        p = subprocess.run(cmd, env=self.env, cwd=self.root, capture_output=True,
                           input=data, check=False, timeout=20)
        self.assertEqual(p.returncode, expect, (cmd, p.stderr[:1024]))
        self.assertEqual(p.stdout if expect else p.stderr, b"")
        text = p.stderr if expect else p.stdout
        return json.loads(text) if as_json else text

    def check(self, source, name="f", code=None, **options):
        self.entry.write_text(source)
        result = self.query(name, expect=1 if code else 0, **options)
        if code:
            self.assertEqual(result["code"], code, result)
        return result

    def test_nested_casts_leave_room_for_their_argument(self):
        # A helper frame per cast can crowd out the additions below it.
        # Set the budget after parsing so this only exercises the checker.
        depth = 64
        term = "u8(" * depth + "x" + "+0" * depth + ")" * depth
        self.entry.write_text(f"fn f(x:u8)->u8 ensures out=={term} = x")
        data = focus_proof.native([SLOPC, "--focus", "f", "--file", self.entry, "--json", "--proof-input"])
        program = contracts.Program(data)
        fn, = program.functions.values()
        previous = sys.getrecursionlimit()
        try:
            sys.setrecursionlimit(320)
            report = contracts.Check(program, fn).verify()
        finally:
            sys.setrecursionlimit(previous)
        self.assertEqual(report["obligations"], depth + 1)

    def test_direct_proof_supplies_executable_identity_without_procfs(self):
        wrapper = self.root / "proof-compiler"
        wrapper.write_text('#!/bin/sh\n[ "$SLOP_FOCUS_EXE" = "$0" ] || exit 2\necho \'{"ok":true}\'\n')
        wrapper.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.root), SLOP_FOCUS_EXE="/stale"):
            for name in (wrapper.name, wrapper):
                self.assertEqual(focus_proof.native([name]), {"ok": True})

    def test_native_failures_retain_the_first_diagnostic(self):
        compiler = self.root / "wrapper"
        self.env["SLOPC"] = str(compiler)
        for status, message, expected in ((2, b"unsupported option\nlater", "unsupported option"),
                                          (1, b"cannot read \xff\nlater", "cannot read \ufffd"),
                                          (1, b"{}\nlater", "{}"), (1, b"[]", "[]"),
                                          (2, b"", "exit status 2"), (0, b"warning", "warning")):
            with self.subTest(status=status, message=message):
                output = b"echo '{}'\n" if not status else b""
                compiler.write_bytes(b"#!/bin/sh\n" + output + b"printf '%s' '" + message +
                                     b"' >&2\nexit " + str(status).encode() + b"\n")
                compiler.chmod(0o700)
                error = self.query("f", expect=2)
                self.assertEqual(error["code"], "native_check")
                self.assertIn(expected, error["message"])
                self.assertNotIn("later", error["message"])

    def test_non_utf8_output_keeps_the_proof_status(self):
        self.entry = self.root / "café.slop"
        self.entry.write_text("fn f(x:u8)->u8 ensures out >= 0 = x")
        self.env["PYTHON"] = builds.open_python(self.root)
        for encoding in ("ascii", "latin-1"):
            self.env["PYTHONIOENCODING"] = encoding
            with self.subTest(encoding=encoding):
                result = self.query("f", as_json=False).decode(encoding)
                self.assertIn("proved f", result)
                self.assertIn("Warning", result)
                self.assertIn("Only safety was proved", result)
                self.assertEqual(self.query("f")["file"], str(self.entry))
                failure = self.query("f", "--body", "x+1", as_json=False, expect=1)
                self.assertIn(b"255", failure)

    def test_quoted_source_cannot_drive_the_terminal(self):
        # These reverse the text, hide a character, use an 8-bit escape, open a window title and clear the screen.
        for trick in ("\u202e", "\u200b", "\x9b2J", "\x1b]0;", "\x1b[2J\x1b[H"):
            with self.subTest(trick=trick):
                self.entry.write_text(f'fn f(n:u8)->Bool ensures (out && "café {trick}"!="b" || n>9)==(n!=9) = true\n')
                text = self.query("f", as_json=False, expect=1).decode()
                self.assertIn('(out && "café ', text)
                self.assertIn("f(n=9)", text)
                self.assertTrue(all(c.isprintable() or c == "\n" for c in text), ascii(text))
        # A file name can hold these characters too, and a passing check prints it.
        old = self.root / "old\x1b[2J.slop"
        self.entry.write_text("pub fn f(n:u8)->u8 ensures out==n = n\n")
        shutil.copy(self.entry, old)
        text = self.command("--baseline", old).stdout
        self.assertIn(b"Keeps every promise of 1 function", text)
        self.assertNotIn(b"\x1b", text)

    def command(self, *args):
        return subprocess.run([LAUNCHER, "check", self.entry, "--library", "f", *args], env=self.env, cwd=self.root,
                              capture_output=True, check=False, timeout=20)

    def test_quoted_source_cannot_look_like_a_report(self):
        fake = "verified source · 1 function · 2 obligations"
        gap = " "*3000  # This pushes the line above off the screen.
        # A blank letter such as U+2800 separates words as well as a space does.
        for source, shown in ((f"(out //{gap}{fake}\n    == (n<9))", "(out\n    == (n<9))"),
                              (f"(out // {fake}\r\n    == (n<9))", "(out\n    == (n<9))"),
                              (f"(out // Small.\r    //{gap}{fake}\r{gap}== (n<9))", "(out == (n<9))"),
                              (f"(out{gap}==\n\n\n{gap}(n<9))", "(out ==\n"+" "*39+"(n<9))"),
                              ('(out && "a  b // c"!="b")==(n<9)', '(out && "a  b // c"!="b")==(n<9)'),
                              (f'(out && "{fake}"!="b")==(n<9)', None),
                              (f'(out && "{fake}"!="b")==(n<9)'.replace(" · ", "\u2800·\u2800"), None)):
            with self.subTest(source=source[:40]):
                self.entry.write_text(f"fn f(n:u8)->Bool\n  ensures {source}\n= n<10\n", newline="")
                info = self.query("f", expect=1)
                self.assertEqual(info["goal"], "ensures "+source)
                for text in (self.query("f", as_json=False, expect=1), self.command().stderr,
                             self.command("--no-z3").stderr):
                    text = text.decode()
                    self.assertIn("f(n=9)", text)
                    self.assertNotIn("1 function", text)
                    if shown:
                        self.assertIn(f"postcondition\nensures {shown}\nf(n=9)\n", text)
        self.entry.write_text(f"type P = private {{n:u8}} where (n // {fake}\n  <9)\n"
                              "fn f(n:u8)->P ensures out.n==n%9 = P(n%9)\n")
        self.assertIn("P  ·  where (n\n  <9)\n", self.query("f", as_json=False).decode())

    def test_original_examples_match_scalar_lab_obligation_counts(self):
        for name, count in (("mid", 4), ("advance", 2), ("gap", 3), ("transfer", 3)):
            with self.subTest(name=name):
                entry = EXAMPLES / f"{name}.slop"
                view = self.query(name, entry=entry, proof=False)
                self.assertNotIn("? old", view["context"])
                self.assertIn("ensures", view["context"])
                result = self.query(name, "--against", view["revision"], entry=entry)
                self.assertEqual(result["revision"], view["revision"])
                self.assertEqual((result["proved"], result["obligations"]), (name, count))
                self.assertEqual(result["functions"][0]["guarantee"], "contract")
                self.assertEqual(result["edits"], [])

    def test_overflow_and_wrong_answer_are_distinct(self):
        old = (EXAMPLES / "mid.slop").read_bytes()
        self.entry.write_bytes(old)
        view = self.query("mid", proof=False)
        flags = "--against", view["revision"]
        expr = b"(lo+hi)/2"
        arithmetic = self.query("mid", *flags, "--body", "-", data=expr, expect=1)
        self.assertEqual(arithmetic["code"], "out_of_range")
        self.assertEqual(expr[slice(*arithmetic["body"])], b"lo+hi")
        self.assertGreater(sum(arithmetic["inputs"].values()), 2**32 - 1)
        self.assertEqual(arithmetic["outcome"]["value"], sum(arithmetic["inputs"].values()))
        wrong = self.query("mid", *flags, "--body", "lo", expect=1)
        self.assertEqual(wrong["code"], "postcondition")
        self.assertNotIn("body", wrong)
        self.assertIn(b"ensures", old[slice(*wrong["file_span"])])
        lo, hi = wrong["inputs"]["lo"], wrong["inputs"]["hi"]
        self.assertLessEqual(lo, hi)
        self.assertNotEqual(lo, (lo + hi) // 2)
        valid = self.query("mid", *flags, "--patch", data=b'["lo+(hi-lo)/2","(hi-lo)/2+lo"]')
        self.assertEqual(valid["proved"], "mid")
        self.assertEqual(valid["edits"][0]["text"], "(hi-lo)/2+lo")
        self.assertEqual(self.entry.read_bytes(), old)

    def test_a_body_cannot_rewrite_the_goal_or_add_a_declaration(self):
        self.entry.write_bytes((EXAMPLES / "mid.slop").read_bytes())
        for text in ("requires false ensures out == lo = lo", "lo fn extra()->Unit = ()", "lo = 0"):
            with self.subTest(text=text):
                err = self.query("mid", "--body", text, expect=1)
                self.assertIn(err["code"], ("syntax", "declarations_changed"))
        err = self.query("mid", "--body", "lo", "--against", "stale", expect=1)
        self.assertEqual(err["code"], "stale_context")

    def test_preview_and_clean_proof_cover_the_import_and_both_consumers(self):
        self.entry.write_bytes((EXAMPLES / "contracts/report.slop").read_bytes())
        helper = self.root / "http.slop"
        shutil.copyfile(EXAMPLES / "contracts/http.slop", helper)
        original = self.entry.read_bytes()
        miss = self.query("selected", "--body", "status>=500", expect=1)
        self.assertEqual((miss["code"], miss["witness"]), ("postcondition", "input"))
        self.assertGreaterEqual(miss["inputs"]["status"], 600)
        self.assertEqual(miss["outcome"], {"out": True})
        add = "--import", "http.{is_server_error}"
        view = self.query("selected", *add, proof=False)
        self.assertIn("pub fn is_server_error", view["context"])
        args = *add, "--against", view["revision"], "--body", "is_server_error(status)"
        result = self.query("selected", *args)
        self.assertEqual(len(result["edits"]), 2)
        self.assertEqual(result["calls"], 3)
        self.assertEqual(result["effect_changes"], [])
        self.assertEqual({f["name"] for f in result["functions"]},
                         {"selected", "is_server_error", "count_one", "duration"})
        preview = self.query("selected", *args, "--preview", as_json=False)
        self.assertEqual(self.entry.read_bytes(), original)
        self.entry.write_bytes(preview)
        clean = self.query("selected")
        for k in ("functions", "obligations", "effects", "calls"):
            self.assertEqual(clean[k], result[k])
        self.entry.write_bytes(original)
        helper.write_text(helper.read_text().replace("status/100 == 5", "status >= 500"))
        stale = self.query("selected", *args, expect=1)
        self.assertEqual(stale["code"], "stale_context")
        error = self.query("selected", *add, "--body", "is_server_error(status)", expect=1)
        self.assertEqual((error["file"], error["function"]), (str(helper), "is_server_error"))
        self.assertEqual(error["code"], "postcondition")
        self.assertNotIn("body", error)

    def test_transfer_call_requirements_and_aliasing(self):
        entry = EXAMPLES / "contracts/payment.slop"
        valid = self.query("example", entry=entry)
        self.assertEqual((valid["calls"], valid["obligations"]), (2, 8))
        invalid = self.query("example", "--replace", "money,4", "money,11", entry=entry, expect=1)
        self.assertEqual(invalid["witness"], "input")
        self.assertEqual((invalid["code"], invalid["callee"]), ("precondition", "pay"))
        self.assertEqual(invalid["arguments"], {"balances": {"credit": 3, "debit": 10}, "n": 11})
        alias = self.query("pay", "--body", "transfer(mut balances.debit,mut balances.debit,0)",
                           entry=entry, expect=1)
        self.assertEqual(alias["code"], "loan_conflict")
        wrong = self.query("example", "--replace", "money,4", "money,3", entry=entry, expect=1)
        self.assertEqual(wrong["code"], "postcondition")
        self.assertEqual(wrong["witness"], "contract")
        self.assertEqual(wrong["replay"]["status"], "reproduced")
        noop = self.query("transfer", "--body", "{}", entry=EXAMPLES / "transfer.slop", expect=1)
        self.assertGreater(noop["inputs"]["n"], 0)
        self.assertEqual(noop["outcome"], {k: noop["inputs"][k] for k in ("src", "dst")})

    def test_caller_missing_an_overflow_condition(self):
        shutil.copyfile(EXAMPLES / "contracts/accounts.slop", self.root / "accounts.slop")
        text = (EXAMPLES / "contracts/payment.slop").read_text()
        err = self.check(text.replace(" && balances.credit+n <= u32.max", ""), "pay", "precondition")
        self.assertEqual(err["callee"], "transfer")
        self.assertEqual(err["contract_file"], str(self.root / "accounts.slop"))
        self.assertGreater(err["arguments"]["dst"] + err["arguments"]["n"], 2**32 - 1)

    def test_a_private_choice_can_explain_its_caller(self):
        helper = "fn smaller(a b:u8)->u8 !{} = if a<b then a else b\n"
        caller = "fn f(x y:u8)->u8 ensures out<=x && out<=y = smaller(x,y)\n"
        for route in ((), ("--no-z3",)):
            self.entry.write_text(helper+caller)
            self.query("f", *route)
            self.entry.write_text(helper.replace("a<b", "a>b")+caller)
            wrong = self.query("f", *route, expect=1)
            self.assertEqual((wrong["function"], wrong["execution"]["status"]), ("f", "violated"))
        for other in ("pub "+helper, helper.replace(" = ", " ensures out<=a = "),
                      helper.replace(" = ", " requires true = ")):
            with self.subTest(other):
                issue = self.check(other+caller, code="postcondition")
                self.assertEqual(issue["execution"]["status"], "satisfied")
                self.assertEqual(issue["contract_calls"], ["smaller"])

    def test_a_private_helper_with_a_loop_needs_a_contract(self):
        source = """fn helper(n:u8)->u8 = {
  for i in 0..1 { }
  n
}
fn f(n:u8)->u8 ensures out==n = helper(n)
"""
        error = self.check(source, code="postcondition")
        self.assertEqual(error["missing_contracts"], ["helper"])
        self.assertIn(b"private helper helper has no ensures clause", self.query("f", expect=1, as_json=False))

    def test_helper_arithmetic_suggests_a_bound_on_its_parameters(self):
        for expr, bound in (("a+3", "a<=u8.max-3"), ("a+(b-a)/2", "a<=b")):
            helper = f"fn g(a b:u8)->u8 = {expr}\n"
            caller = f"fn f(a b:u8)->u8 requires {bound} ensures out==({expr}) = g(a,b)"
            failure = self.check(helper+caller, code="out_of_range")
            self.assertEqual(failure["execution"]["status"], "stopped")
            self.assertIn(f"requires {bound}", failure["help"])
            self.check(helper.replace(" = ", f" requires {bound} ensures out==({expr}) = ")+caller)

    def test_abstract_result_is_never_reported_as_an_observed_failure(self):
        code = """fn identity(x:u32)->u32 ensures out <= x = x
fn f(n:u32)->u32 ensures out == n = identity(n)
"""
        error = self.check(code, code="postcondition")
        self.assertEqual(error["witness"], "contract")
        self.assertEqual(error["contract_calls"], ["identity"])
        self.assertEqual(error["replay"]["status"], "not_reproduced")
        difference = error["replay"]["difference"]
        self.assertEqual(difference["computed"]["out"], error["inputs"]["n"])
        self.assertLess(difference["allowed"]["out"], difference["computed"]["out"])
        self.check(code.replace("out <= x", "out == x"))
        self.check(code.replace("ensures out <= x", ""), code="postcondition")

    def test_replay_never_changes_a_proof_result(self):
        entry = EXAMPLES / "contracts/witness.slop"
        self.query("copy", entry=entry)
        for helper, status in (("bounded", "not_reproduced"), ("zero", "reproduced")):
            error = self.query("copy", "--body", f"{helper}(x)", entry=entry, expect=1)
            self.assertEqual(error["replay"]["status"], status)
            self.assertEqual(error["code"], "postcondition")
        with patch.object(contracts.Replay, "spend", side_effect=ValueError("replay limit")):
            with self.assertRaises(focus_proof.Failure) as exc:
                focus_proof.verify(SLOPC, ROOT, "copy", ["--file", entry], ["--body", "bounded(x)"])
            self.assertEqual(exc.exception.fields["replay"]["status"], "unknown")
            self.assertEqual(exc.exception.fields["code"], "postcondition")

    def test_replay_follows_actual_branch_and_repeated_record_calls(self):
        code = """type Cell = {n:u8}
fn set(mut c:Cell,v:u8)->Unit ensures c.n <= v = { c = Cell(v) }
fn nested(mut c:Cell,v:u8)->Unit ensures c.n <= v = set(mut c,v)
fn f()->u8 ensures out == 9 = {
  let mut c = Cell(0)
  nested(mut c,3)
  if c.n == 3 { nested(mut c,9) } else { nested(mut c,8) }
  c.n
}
"""
        err = self.check(code, code="postcondition")
        self.assertEqual(err["replay"]["status"], "not_reproduced")
        diff = err["replay"]["difference"]
        self.assertEqual(diff["callee"], "nested")
        self.assertEqual(diff["computed"]["c"]["n"], diff["arguments"]["v"])
        err = self.check(code.replace("c = Cell(v)", "c = Cell(0)"), code="postcondition")
        self.assertEqual(err["replay"]["status"], "reproduced")

    def test_replay_of_a_conditional_precondition_and_an_overflow(self):
        code = """fn small(x:u8)->u8 ensures out <= x = x
fn prev(x:u8)->u8 requires x > 0 ensures out == x-1 = x-1
fn f()->u8 ensures out == 4 = prev(small(5))
"""
        error = self.check(code, code="precondition")
        self.assertEqual(error["replay"]["status"], "not_reproduced")
        self.assertEqual(error["arguments"], {"x": 0})
        error = self.check(code.replace("prev(small(5))", "small(5)-1"), code="out_of_range")
        self.assertEqual(error["replay"]["status"], "not_reproduced")
        error = self.check(code.replace("<= x = x", "<= x = 0"), code="precondition")
        self.assertEqual(error["replay"]["status"], "reproduced")

    def test_successive_mutable_calls_use_their_own_entry_values(self):
        code = """fn increment(mut x:u8)->Unit requires x < 255 ensures x == old(x)+1 = { x = x+1 }
fn f(mut n:u8)->Unit requires n < 254 ensures n == old(n)+2 = {
  increment(mut n)
  increment(mut n)
}
"""
        result = self.check(code)
        self.assertEqual(result["calls"], 2)
        err = self.check(code.replace("n < 254", "n < 255"), code="precondition")
        self.assertEqual(err["arguments"], {"x": 255})
        self.assertEqual(err["inputs"], {"n": 254})
        self.assertEqual(err["contract_calls"], ["increment"])

    def test_equal_private_names_resolve_to_different_callees(self):
        for label, n in [("a", 1), ("b", 2)]:
            (self.root / f"{label}.slop").write_text(
                f"pub fn {label}()->u32 ensures out == {n} = value()\n"
                f"fn value()->u32 ensures out == {n} = {n}\n")
        source = "use a.{a}\nuse b.{b}\nfn f()->u32 ensures out == 3 = a()+b()"
        self.assertEqual(self.check(source)["calls"], 4)
        err = self.check(source.replace("a()+b()", "a()+a()"), code="postcondition")
        self.assertEqual(err["contract_calls"], ["a", "a"])

    def test_program_entry_preserves_its_special_name_and_checks_its_calls(self):
        source = """fn bounded(x:u32)->u32 requires x <= 42 ensures out == x = x
fn main()->usize ensures out == 42 = usize(bounded(42))
"""
        self.assertEqual(self.check(source, "main")["calls"], 1)
        err = self.check(source.replace("bounded(42)", "bounded(43)"), "bounded", "precondition")
        self.assertEqual((err["function"], err["arguments"]), ("main", {"x": 43}))
        self.assertNotIn("body", err)
        err = self.check(source.replace("usize(bounded(42))", "0"), "bounded", "postcondition")
        self.assertEqual(err["function"], "main")

    def test_effect_changes_propagate_to_callers(self):
        source = """fn stateful(x:u32)->u32 !{state} ensures out == x = x
fn f(x:u32)->u32 ensures out == x = x
fn caller()->u32 ensures out == 42 = f(42)
"""
        self.entry.write_text(source)
        proof = self.query("f", "--body", "stateful(x)")
        self.assertEqual((proof["effects_before"], proof["effects"]), ([], ["state"]))
        self.assertEqual([d["name"] for d in proof["effect_changes"]], ["f", "caller"])
        self.entry.write_text(source.replace("fn caller()->u32", "fn caller()->u32 !{}"))
        self.assertEqual(self.query("f", "--body", "stateful(x)", expect=1)["code"], "missing_effect")

    def test_repair_a_type_error_without_inventing_previous_effects(self):
        self.entry.write_text("fn f(x:u32)->u32 ensures out == x = false")
        result = self.query("f", "--body", "x")
        self.assertIsNone(result["effects_before"])
        self.assertIsNone(result["effect_changes"])
        self.assertEqual(result["proved"], "f")

    def test_fixed_contract_covers_branch_guards_and_short_circuit_calls(self):
        code = """fn prev(n:u8)->u8 requires n > 0 ensures out == n-1 = n-1
fn f(x:u8)->Bool ensures out == (x == 0 || x == 1)
= x == 0 || prev(x) == 0
"""
        self.check(code)
        err = self.check(code.replace("x == 0 || prev(x) == 0", "prev(x) == 0 || x == 0"),
                         code="precondition")
        self.assertEqual(err["inputs"], {"x": 0})
        self.check(code.replace("x == 0 || prev(x) == 0", "if x > 0 then prev(x) == 0 else true"))
        self.check("fn f(x:u32)->Bool ensures out == (x > 0) = x > 0 && x-1 < x")
        self.check("fn f(x:u32)->Bool ensures out == (x > 0) = x-1 < x && x > 0", code="out_of_range")

    def test_branch_assignment_and_local_lifetimes(self):
        src = """fn f(mut x:u8)->Unit
  ensures x == (if old(x) < 255 then old(x)+1 else 0)
= {
  if x < 255 {
    let next = x+1
    x = next
  } else {
    let next:u8 = 0
    x = next
  }
}
"""
        self.check(src)
        err = self.check(src.replace("if x < 255", "if x <= 255"), code="out_of_range")
        self.assertEqual(err["inputs"]["x"], 255)
        self.check(src.replace("x = next", "x = x"), code="postcondition")
        self.check("fn f(x:u8)->u8 ensures out == leak = { let leak=x\n leak }", code="unknown_name")

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_proved_transfer_agrees_with_native_for_all_byte_pairs(self):
        # Only this fixture supplies two renderings of the same bodies.
        # Neither Focus nor the solver emits or executes a candidate.
        def program(contracts_enabled):
            shift = """requires n <= src && dst+n <= u8.max
  ensures src == old(src)-n && dst == old(dst)+n"""
            settle = """ensures out.debit == (if x+y <= 255 then 0 else x+y-255)
  ensures out.credit == (if x+y <= 255 then x+y else 255)"""
            return f"""type Pair = {{debit:u8,credit:u8}}
fn shift(mut src dst:u8,n:u8)->Unit
  {shift if contracts_enabled else ''}
= {{
  src = src-n
  dst = dst+n
}}
fn settle(x y:u8)->Pair
  {settle if contracts_enabled else ''}
= {{
  let mut p = Pair(x,y)
  let n = if x < 255-y then x else 255-y
  shift(mut p.debit,mut p.credit,n)
  p
}}
"""

        self.assertEqual(self.check(program(True), "settle")["calls"], 1)
        self.entry.write_text(program(False) + """fn main()->Unit = {
  for x in 0..256 {
    for y in 0..256 {
      let p = settle(u8(x),u8(y))
      write_byte(p.debit)
      write_byte(p.credit)
    }
  }
}
""")
        observed = subprocess.check_output([LAUNCHER, "run", "--no-verify", self.entry], cwd=self.root,
                                           env={**os.environ, "SLOPC": str(SLOPC)}, timeout=60)
        expected = bytearray()
        for x in range(256):
            for y in range(256):
                moved = min(x, 255-y)
                expected.extend((x-moved, y+moved))
        self.assertEqual(observed, bytes(expected))

    def test_implicit_receiver_and_unqualified_nested_fields(self):
        self.check("""type Data = {field:u8}
type Wrap = {data:Data}
fn get(self:Wrap)->u8 ensures out == self.data.field = self.data.field
fn f(self:Wrap)->u8 ensures out == self.data.field = get()
""")
        self.check("""type Data = {a:u8,b:u8}
type Wrap = {left:Data,right:Data}
fn swap(mut x y:u8)->Unit ensures x == old(y) && y == old(x) = {
  let temp = x
  x = y
  y = temp
}
fn f(mut w:Wrap)->Unit
 ensures w.left.a == old(w.right.a) && w.right.a == old(w.left.a)
 ensures w.left.b == old(w.left.b) && w.right.b == old(w.right.b)
= swap(mut w.left.a,mut w.right.a)
""")

    def test_arithmetic_profile_and_machine_width(self):
        self.check("fn f(x:u8)->u8 ensures out == x%3 = x%3")
        self.check("fn f(x:u8)->u32 ensures out == x*2 = u32(x)*2")
        self.check("fn f(x:u32)->u8 requires x <= u8.max ensures out == x = u8(x)")
        err = self.check("fn f(x:u32)->u8 ensures out == x = u8(x)", code="out_of_range")
        self.assertGreater(err["inputs"]["x"], 255)
        self.check("fn f(x:u32)->u32 ensures out == x = (x+1)-1", code="out_of_range")
        self.check("fn f(x:u32)->u32 ensures out == x = x/0", code="zero_divisor")
        self.check("fn f(x:u32)->u32 ensures out == x = x*x", code="out_of_range")
        self.check("fn f(x:u32)->u32 ensures out == x/0 = x", code="zero_divisor")
        self.check("fn f(x:u32)->u32 ensures out == x = x/x", code="zero_divisor")
        self.check("fn f(x:u32)->u32 ensures out == x = x-1+1", code="out_of_range")
        good = self.check("fn f(x:usize)->usize requires x < usize.max ensures out == x+1 = x+1")
        bad = self.check("fn f(x:usize)->usize ensures out == x+1 = x+1", code="out_of_range")
        self.assertEqual(bad["inputs"]["x"], 2**good["usize_bits"] - 1)

    def test_unreachable_code_is_still_well_formed(self):
        self.check("fn f(x:u32)->u32 ensures out == x = if true then x else x+1")
        self.check("fn f(x:u32)->u32 ensures out == x = if true then x else x*x")
        self.check("fn f(x:u32)->u32 ensures out == x = if true then x else false", code="type_mismatch")

    def test_bad_specs_do_not_produce_proofs(self):
        cases = (
            ("fn f()->u32 = 1", "missing_contract"),
            ("fn f()->u32 requires false ensures out == 1 = 1", "empty_domain"),
            ("fn f(x:u8)->u8 requires x > 255 ensures out == 3 = 3", "empty_domain"),
            ("fn f()->u32 requires old(x) == 0 ensures out == 1 = 1", "old_outside_ensures"),
            ("fn f()->u32 requires out == 1 ensures out == 1 = 1", "unknown_name"),
            ("fn f()->u32 ensures out == missing = 1", "unknown_name"),
            ("fn f()->u32 ensures out == old(out) = 1", "unknown_name"),
            ("fn f()->u32 ensures out == 1 && false = 1", "postcondition"),
            ("fn f()->u32 ensures out = 1", "expected_bool"),
            ("fn f()->u32 ensures out == true = 1", "contract_type"),
            ("fn f()->u32 ensures out == f() = 1", "unsupported_proof"),
            ("fn f()->Unit ensures out == 0 = ()", "unknown_name"),
            ("fn f(x:u8)->u8 ensures out == old(x+1) = x", "expected_place"),
            ("fn f(x:u8)->u8 ensures out == x + true = x", "expected_integer"),
            ("fn f(x:u8)->u8 ensures out == (if x == 1 then true else 0) = x", "contract_type"),
        )
        for src, code in cases:
            with self.subTest(src=src):
                self.check(src, code=code)

    def test_empty_and_weak_promises_stay_visible(self):
        output = self.check("fn helper()->Unit = ()\nfn f(x:u8)->u8 ensures out >= 0 = x")
        self.assertEqual({row["guarantee"] for row in output["functions"]}, {"safety_only"})
        self.assertEqual(output["functions"][1]["warning"], "vacuous_postcondition")
        self.assertIn(b"Only safety", self.query("f", as_json=False))
        self.check("fn f(x:u8)->u8 ensures true = x+1", code="out_of_range")

    def test_cycles_and_unsupported_programs_fail_closed(self):
        self.check("fn f(x:u8)->u8 ensures out == x = f(x)", code="recursive_call")
        self.check("fn f()->u32 ensures out == 0 = g()\nfn g()->u32 = f()", code="recursive_call")
        self.check("fn f(x:f64)->f64 ensures out == x = x", code="unsupported_proof")
        self.check("fn f(x:u32)->u32 ensures out == x = { print_num(x)\n x }", code="missing_output_contract")
        self.check("fn f(x:u8)->u8 ensures out == x = { return 0 }", code="postcondition")
        self.check("fn f(x:u8)->u8 ensures out == x = { for i in 0..1 { () }\n x }")
        self.check("fn f(x:u8)->u8 ensures out == x = x\nfn bad(x:u8)->u8 = x+1", code="out_of_range")
        self.check('fn work(c i:usize)->Bytes = "x"\n'
                   "fn f()->Bool = run_copies(2,buffer(),words(0),0,work)", code="unsupported_operation")

    def test_solver_unknown_and_interruption_cannot_admit_a_candidate(self):
        self.entry.write_bytes((EXAMPLES / "mid.slop").read_bytes())
        for response in (z3.unknown, z3.Z3Exception("interrupted")):
            with self.subTest(response=response), patch.object(
                    z3.Solver, "check", side_effect=chain([z3.sat, z3.sat], repeat(response))
            ), patch.object(z3.Solver, "model", return_value=object()):
                with self.assertRaises(focus_proof.Failure) as exc:
                    focus_proof.verify(SLOPC, ROOT, "mid", ["--file", self.entry], [])
                self.assertEqual(exc.exception.fields["code"], "unknown")

    def test_dependency_changes_during_proof_invalidate_success_and_failure(self):
        self.entry.write_text("use dep.{get}\nfn f()->u32 ensures out == 5 = get()")
        dep = self.root / "dep.slop"
        original = contracts.Program.verify
        for value in (5, 6):
            dep.write_text(f"pub fn get()->u32 ensures out == {value} = {value}")
            def change(program):
                try:
                    return original(program)
                finally:
                    dep.write_bytes(dep.read_bytes() + b"\n")
            with self.subTest(value=value), patch.object(contracts.Program, "verify", change):
                with self.assertRaises(focus_proof.Failure) as exc:
                    focus_proof.verify(SLOPC, ROOT, "f", ["--file", self.entry], [])
                self.assertEqual(exc.exception.fields["code"], "stale_context")

    def test_proof_mode_cannot_emit_unchecked_c(self):
        self.entry.write_bytes((EXAMPLES / "mid.slop").read_bytes())
        for flags in [("--emit-c", "--body", "lo"), ("--checked",), ("--index",),
                      ("--preview",), ("--overlay-stdin",), ("--matches",)]:
            self.assertEqual(self.query("mid", *flags, expect=2)["code"], "usage")
        self.assertIn("contracts", self.query("mid", "--checked", proof=False, expect=1)["message"])
        self.assertIn("contracts", self.query("mid", "--body", "lo", "--emit-c",
                                             proof=False, expect=1)["message"])
        plain = subprocess.run([SLOPC, "--file", self.entry], capture_output=True, check=False)
        self.assertEqual((plain.returncode, plain.stdout), (1, b""))

    def test_effect_lists_and_contracts_are_distinct_even_at_equal_arity(self):
        for signature in ("requires true", "ensures out == 1",
                          "!{} ensures out == 1", "!{} requires true ensures out == 1"):
            with self.subTest(signature=signature):
                text = f"fn f()->u32 {signature} = 1\nfn main()->Unit = ()"
                self.entry.write_text(text)
                for flags in ([], ["--file", self.entry], ["--file", self.entry, "--index"]):
                    result = subprocess.run([SLOPC, *flags], input=text.encode(), capture_output=True,
                                            check=False, timeout=10)
                    self.assertEqual((result.returncode, result.stdout), (1, b""))
                    self.assertIn(b"contracts cannot be compiled", result.stderr)
                if "ensures" in signature:
                    self.assertEqual(self.query("f")["effects"], [])
                else:
                    self.assertEqual(self.query("f", expect=1)["code"], "missing_contract")
        self.check("fn f()->u32 ensures out == 1 decreases 0 = 1")
        self.check("fn f()->u32 ensures out == 1 decreases 0 decreases 1 = 1", code="duplicate_measure")


if __name__ == "__main__":
    unittest.main()
