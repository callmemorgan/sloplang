"""An unrelated promise must not hide an unconstrained output."""

import json
import unittest

from lab import test_focus_proof as focus, test_induction as induction, test_policy as policy, test_verified as builds


SWAP = (builds.EXAMPLES / "swap.slop").read_text()
MAIN = "fn main()->usize ensures out==0 = 0\n"
RESET = """pub fn reset(mut balance stamp:u8)->Unit
  ensures balance==42
  ensures balance==42 || stamp==1
= {
  balance=42
  stamp=9
}
"""
PRINT = """fn main()->usize
  ensures out==0
  ensures out==0 || stdout=="ok"
= {
  print_line("anything")
  0
}
"""


class Coverage(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    verify = induction.InductionTests.verify

    def test_ignored_parameters_and_redundant_clauses(self):
        for target in ("native", "wasm32-wasi"):
            self.verify(SWAP, target=target)
            for clause in ("", "ensures stamp==stamp", "ensures stamp<=u8.max",
                           "ensures old(stamp)>=0", "ensures balance==42 || stamp==1"):
                source = RESET.replace("ensures balance==42 || stamp==1", clause)+MAIN
                error = self.verify(source, "vacuous_postcondition", target=target)
                self.assertEqual((error["function"], error["output"]), ("reset", "stamp"))
                self.assertEqual(error["line"], 3 if clause else 1)
                self.assertEqual(source[error["start"]:error["end"]], clause or "stamp")
        # Private helpers still need safety and every claim they make.
        self.verify(RESET.removeprefix("pub ")+MAIN)
        self.verify(RESET.removeprefix("pub ").replace("balance=42", "balance=41")+MAIN, "postcondition")

    def test_relations_and_guarded_updates(self):
        # Changing either side alone can break the same relation.
        self.verify(RESET.replace("balance==42\n  ensures balance==42 || stamp==1", "balance==stamp+33")+MAIN)
        # The implementation always sets balance to 42. The contract
        # can still constrain stamp in a different permitted outcome.
        self.verify(RESET.replace("  ensures balance==42\n", "")+MAIN)
        # A precondition can make that route impossible, too.
        source = RESET.replace("  ensures balance==42\n", "  requires stamp>0\n  ensures balance==42\n")
        source = source.replace("balance==42 || stamp==1", "old(stamp)>0 || stamp==9")
        self.assertEqual(self.verify(source+MAIN, "vacuous_postcondition")["output"], "stamp")
        self.verify(source.replace("  requires stamp>0\n", "")+MAIN)
        self.verify(SWAP.replace("left=right", "left=saved"), "postcondition")

    def test_every_nonempty_boolean_relation(self):
        # Independently enumerate every two-output truth table. A slot
        # matters iff flipping only that bit can leave the relation.
        for mask in range(1, 16):
            allowed = [n for n in range(4) if mask & (1 << n)]
            expression = " || ".join("("+("a" if n & 1 else "!a")+" && "+
                                     ("b" if n & 2 else "!b")+")" for n in allowed)
            a = "true" if allowed[0] & 1 else "false"
            b = "true" if allowed[0] & 2 else "false"
            for second, signature, result in (("b", "(mut a b:Bool)->Unit", f"b={b}"),
                                              ("out", "(mut a:Bool)->Bool", b)):
                with self.subTest(mask=mask, second=second):
                    rule = expression.replace("b", second)
                    source = f"pub fn set{signature} ensures {rule} = {{ a={a}\n {result} }}\n"+MAIN
                    ignored = [s for bit, s in ((1, "a"), (2, second))
                               if all(n ^ bit in allowed for n in allowed)]
                    if ignored:
                        self.assertEqual(self.verify(source, "vacuous_postcondition")["output"], ignored[0])
                    else:
                        self.verify(source)

    def test_a_second_output_can_make_a_guard_redundant_in_either_direction(self):
        issue = self.verify(PRINT, "vacuous_output")
        self.assertEqual((issue["line"], issue["stream"]), (3, "stdout"))
        self.verify(PRINT.replace('out==0 || stdout=="ok"', 'out==1 || stdout=="anything\\n"'))
        source = PRINT.replace("  ensures out==0\n", '  ensures stdout=="anything\\n"\n')
        source = source.replace('stdout=="ok"', 'stdout=="anything\\n"')
        self.assertEqual(self.verify(source, "vacuous_postcondition")["output"], "out")
        # One clause can legitimately constrain both outputs.
        self.verify(PRINT.replace("  ensures out==0\n", ""))
        source = source.replace('out==0 ||', 'stderr=="no" ||').replace('  0\n', '  err_line("yes")\n  0\n')
        self.assertEqual(self.verify(source, "vacuous_output")["stream"], "stderr")

    def test_records_variants_and_owned_vectors(self):
        programs = ("""pub type Face[T] = {a:T,b:T}
pub fn reset(mut p q:Face[u8])->Unit
 ensures p.a==11
 ensures q.a==13
= { p=Face(11,40)
 q=Face(13,80) }
""", """pub type K = One | Two(u8)
pub fn reset(mut p q:K)->Unit
 ensures p==One
 ensures q==Two(5)
= { p=One
 q=Two(5) }
""", """pub fn both(mut p q:Vec[u16])->Unit
 requires p.len < isize.max/2 && q.len < isize.max/2
 ensures p.len==old(p.len)+1
 ensures q.len==old(q.len)+1
= { p.push(11)
 q.push(13) }
""")
        for program in programs:
            self.verify(program+MAIN)
            for omitted in ("p", "q"):
                partial = "".join(line for line in program.splitlines(keepends=True)
                                  if not line.startswith(" ensures "+omitted))
                issue = self.verify(partial+MAIN, "vacuous_postcondition")
                self.assertEqual(issue["output"], omitted)

    def test_mixed_streams_and_writable_arguments(self):
        source = RESET.replace("stamp=9", 'stamp=9\n  print_bytes("x")')
        source = source.replace("  ensures balance==42\n", '  ensures stdout=="x"\n  ensures balance==42\n')
        self.assertEqual(self.verify(source+MAIN, "vacuous_postcondition")["output"], "stamp")
        self.verify(source.replace('balance==42 || stamp==1', 'balance==41 || stamp==9')+MAIN)
        source = source.replace('stdout=="x"', 'balance==42 || stdout=="x"')
        self.assertEqual(self.verify(source+MAIN, "vacuous_output")["stream"], "stdout")


class CoveragePolicy(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def test_focus_cache_does_not_waive_the_build_requirement(self):
        self.source.write_text(RESET+MAIN)
        args = ("--cache-dir", self.work/"cache", "--json")
        focus_result = self.call("focus", "reset", "--file", self.source, "--prove", *args)
        self.assertEqual(json.loads(focus_result.stdout)["proved"], "reset")
        self.output.write_bytes(b"previous")
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 81")
        error = self.call("build", self.source, *args, "-o", self.output, status=1)
        self.assertEqual(json.loads(error.stderr)["output"], "stamp")
        self.assertFalse((self.work/"invoked").exists())
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.source.write_text(SWAP)
        first = self.call("check", self.source, *args)
        again = self.call("check", self.source, *args, "--cache-stats")
        self.assertEqual(first.stdout, again.stdout)
        self.assertIn(json.loads(again.stderr)["cache"], ("hit", "bypass"))

    def test_library_and_wasm_check_unused_public_outputs_before_link(self):
        self.env["CC"] = self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 81")
        self.source.write_text(RESET+"pub fn ok(n:u8)->u8 ensures out==n = n\n"+MAIN)
        for mode in ("lib", "wasm"):
            result = self.call(mode, self.source, "--export", "ok", "--json", "-o", self.output, status=1)
            self.assertEqual(json.loads(result.stderr)["output"], "stamp")
        self.assertFalse((self.work/"invoked").exists())
        self.assertFalse(self.output.exists())
