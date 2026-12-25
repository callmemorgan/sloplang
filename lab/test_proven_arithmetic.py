"""A proof may remove an overflow check, and nothing else."""

from contextlib import redirect_stdout
import io
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.sources import compiler_path
from lab import contracts, proven_arithmetic, verified
from lab.test_versions import one_version


ROOT = Path(__file__).resolve().parents[1]
COMPILER = compiler_path()
EXAMPLE = (ROOT / "examples/contracts/byte_total.slop").read_text()
OPERATORS = {"+": "plus", "-": "minus", "*": "times"}


def small(ty):
    """Every operator on one byte-sized type, called only where it fits."""
    fns = [f"fn {name}(a b:{ty})->{ty} !{{}}\n  requires {ty}.min<=a{op}b && a{op}b<={ty}.max\n"
           f"  ensures out==a{op}b\n= a{op}b\n" for op, name in OPERATORS.items()]
    return "\n".join(fns) + "\nfn main()->usize !{}\n  ensures out==0\n= 0\n"


class ProvenArithmetic(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop arithmetic "))).resolve()
        self.source = self.work / "main.slop"
        self.env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable, TMPDIR=str(self.work), CC="cc")

    def released(self, text, *options):
        self.source.write_text(text)
        args = ["verified.py", str(COMPILER), str(ROOT), "prepare", "--work", str(self.work),
                "--file", str(self.source), "--hosted", *options]
        with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()):
            self.assertEqual(verified.main(), 0)
        report, _ = json.loads((self.work / "verification.json").read_bytes())
        return (self.work / "program.c").read_text(), report

    def slop(self, action, text, *options, data=b""):
        self.source.write_text(text)
        command = [ROOT / "slop", action, *options, self.source]
        if action == "build":
            command += ["-o", self.work / "program"]
        return subprocess.run(command, input=data, capture_output=True, timeout=60, env=self.env)

    def execute(self, code, driver, *, status=0):
        exe = self.work / "driver"
        subprocess.run(["cc", "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", exe],
                       input="#define main slop_entry\n" + code + "\n#undef main\n" + driver,
                       text=True, check=True, timeout=60)
        result = subprocess.run([exe], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def test_report_and_released_translation(self):
        removed, report = self.released(EXAMPLE)
        self.assertEqual(report["arithmetic"], {"sites": 1, "overflow_checks": "removed"})
        self.assertIn("SLOP_AVX2 size_t slop_avx2_0_total(", removed)
        removed = one_version(removed.encode()).decode()
        change = "#define add(a, b) slop_int_usize_wrap_add((a), (b))\n"
        self.assertEqual((removed.count(change), removed.count("#undef add\n")), (1, 1))
        # The aliases must follow the runtime, which keeps its own checks.
        self.assertLess(removed.index('#include "system.h"'), removed.index("#define add("))
        kept, other = self.released(EXAMPLE, "--keep-checks")
        self.assertEqual(other["arithmetic"], {"sites": 1, "overflow_checks": "kept"})
        self.assertTrue(kept.startswith("#define SLOP_KEEP_CHECKS 1\n"))
        self.assertNotIn("#define add(", kept)
        self.assertNotEqual(report["c_sha256"], other["c_sha256"])
        self.assertEqual(kept.split("\n", 1)[1], removed.replace(change, "").replace("#undef add\n", ""))
        # Every caller has shown this clause. GCC needs it to drop the index checks.
        removed, _ = self.released("""fn alike(in a b:[u8])->usize requires a.len==b.len ensures out<=a.len = {
  let mut n=0
  for i in 0..a.len invariant n<=i { if a[i]==b[i] { n=n+1 } }
  n
}
fn main()->usize ensures out<=3 = alike("abc","abd")
""")
        self.assertEqual(one_version(removed.encode()).count(
            b'require((((uint64_t)v_a.len==(uint64_t)v_b.len)), "requires clause");\n'), 1)

    def test_every_operation_has_its_own_wrapping_version(self):
        names = {"add": "usize_wrap_add", "sub": "usize_wrap_sub", "sl_mul": "usize_wrap_mul"}
        for ty in "i8 i16 i32 i64 isize u8 u16 u32 u64".split():
            names.update({f"slop_int_{ty}_{op}": f"{ty}_wrap_{op}" for op in ("add", "sub", "mul")})
        defines = "".join(f"#define {name}(a, b) slop_int_{wrap}((a), (b))\n" for name, wrap in names.items())
        calls = "".join(f"x = {name}(x, y);\n" for name in names)
        self.assertEqual(proven_arithmetic.aliases().decode(), defines)
        # Text in a string is not a call.
        calls += 's = SL_BYTES("add(\\"sub(1, 2)");\n'
        restore = "".join(f"#undef {name}\n" for name in names)
        self.assertEqual(len(proven_arithmetic.checks(calls.encode())), 30)
        self.assertEqual(proven_arithmetic.release_part(calls.encode()), (defines + calls + restore).encode())

    def test_a_loop_with_a_fixed_limit_shows_that_its_index_rises(self):
        def loop(measure, body="", head=""):
            return (f'{head}while (c) {{\nsize_t before = {measure};\n{body}'
                    f'require({measure} < before, "loop measure did not decrease");\n}}\n').encode()

        def rises(limit, index="v_i", body="", head=""):
            return (f'{head}while (c) {{\nsize_t before = {index};\n{body}'
                    f'require({index} - before - 1 < ({limit}) - before, "loop measure did not decrease");\n}}\n').encode()
        for limit in ("v_a.len", "v_r.f_rows.len", "((size_t)13)"):
            self.assertEqual(proven_arithmetic.progress(loop(f"sub({limit}, v_i)")), rises(limit), limit)
        for limit in ("add(v_n, ((size_t)1))", "(v_r.f_src).len", "sl_argc()"):
            self.assertEqual(proven_arithmetic.progress(loop(f"(t_4 = {limit}, sub(t_4, v_i))")), rises(limit), limit)
        self.assertEqual(proven_arithmetic.progress(loop("sub(v_n, v_r.f_pos)")), rises("v_n", "v_r.f_pos"))
        # Both tests give the same answer for all numbers, which a proof could be wrong about.
        for limit, old, new in product(range(16), repeat=3):
            self.assertEqual((limit - new) % 16 < (limit - old) % 16, (new - old - 1) % 16 < (limit - old) % 16)
        # Declaring the limit is fine. Everything else could move it.
        head = "size_t v_n = v_a.len;\nsize_t v_nn = 0;\nv_nn = 1;\nv_i = v_n;\n"
        self.assertEqual(proven_arithmetic.progress(loop("sub(v_n, v_i)", head=head)), rises("v_n", head=head))
        for body in ("v_n = sub(v_n, 1);\n", "v_n.f_len = 0;\n", "sl_0_grow(&v_n);\n", "if (c) { v_n = 3; }\n"):
            for measure in ("sub(v_n, v_i)", "(t_4 = add(v_n, v_k), sub(t_4, v_i))"):
                self.assertEqual(proven_arithmetic.progress(loop(measure, body)), loop(measure, body), body)
        # Neither may a call whose result could change, or a measure of another form.
        for measure in ("(t_4 = sl_word_len(v_w), sub(t_4, v_i))", "sub((*slot_n), v_i)", "v_left", "add(v_n, v_i)",
                        "(t_4 = v_n, sub(t_4, sub(v_i, v_k)))", "sub(v_n, sub(v_i, v_k))"):
            self.assertEqual(proven_arithmetic.progress(loop(measure)), loop(measure), measure)
        # Each loop decides alone, also inside another one.
        inner = loop("sub(v_n, v_i)").decode()
        self.assertEqual(proven_arithmetic.progress(loop("sub(v_m, v_i)", inner + "v_m = 1;\n")),
                         loop("sub(v_m, v_i)", rises("v_n").decode() + "v_m = 1;\n"))

    def test_the_report_counts_one_check(self):
        for options, state in ((), "removed"), (("--keep-checks",), "kept"):
            checked = self.slop("check", EXAMPLE, *options)
            self.assertIn(f" · 1 overflow check {state}\n", checked.stdout.decode())

    def test_both_builds_agree_on_every_permitted_byte_pair(self):
        for ty, ctype, lo, hi in (("u8", "uint8_t", 0, 255), ("i8", "int8_t", -128, 127)):
            driver = "int main(void) {\n" + f"for (int a = {lo}; a <= {hi}; a++) for (int b = {lo}; b <= {hi}; b++) {{\n"
            for op, name in OPERATORS.items():
                driver += (f"if (a{op}b >= {lo} && a{op}b <= {hi} && "
                           f"sl_0_{name}(({ctype})a, ({ctype})b) != a{op}b) return 1;\n")
            driver += "}\nreturn 0;\n}\n"
            for options in ((), ("--keep-checks",)):
                with self.subTest(type=ty, options=options):
                    code, report = self.released(small(ty), *options)
                    self.assertEqual(report["arithmetic"]["sites"], 3)
                    self.execute(code, driver)

    def test_a_wrong_premise_wraps_but_cannot_read_out_of_bounds(self):
        # Break each precondition from C, standing in for a verifier bug.
        text = """fn next(n:u8)->u8 !{}
  requires n<255
  ensures out==n+1
= n+1
fn pick(in xs:[u8],i:usize)->u8 !{}
  requires i+1<xs.len
  ensures out==xs[i+1]
= xs[i+1]
fn main()->usize !{}
  ensures out==0
= 0
"""
        removed, _ = self.released(text)
        kept, _ = self.released(text, "--keep-checks")
        wrap = "int main(void) { return sl_0_next(255) == 0 ? 7 : 8; }\n"
        self.execute(removed, wrap, status=7)
        self.assertIn("addition overflow", self.execute(kept, wrap, status=2).stderr)
        # SIZE_MAX+1 wraps to 0. An empty slice has no such index, but "abc" does.
        for data, index in (("abc", "2"), ("", "SIZE_MAX")):
            read = f"int main(void) {{ return sl_0_pick(SL_BYTES(\"{data}\"), {index}); }}\n"
            self.assertIn("index out of range", self.execute(removed, read, status=2).stderr)
        read = "int main(void) { return sl_0_pick(SL_BYTES(\"abc\"), SIZE_MAX) == 'a' ? 7 : 8; }\n"
        self.execute(removed, read, status=7)
        self.assertIn("addition overflow", self.execute(kept, read, status=2).stderr)

    def test_unproved_overflow_never_reaches_the_c_compiler(self):
        self.env["CC"] = "/no-cc"
        wide = EXAMPLE.replace("requires xs.len<=16777216", "requires xs.len<=usize.max")
        result = self.slop("build", wide, "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(json.loads(result.stderr)["code"], ("out_of_range", "precondition"))
        self.assertFalse((self.work / "program").exists())

    def test_unvisited_arithmetic_fails_closed(self):
        original = contracts.checked_arithmetic

        def another(body):
            yield from original(body)
            yield contracts.Node("add", body.start, body.end, "usize", "", ())

        self.source.write_text(EXAMPLE)
        command = verified.command_for(str(COMPILER), str(ROOT), str(self.source))
        with patch.object(contracts, "checked_arithmetic", another), self.assertRaises(verified.Failure) as caught:
            verified.prove(command)
        self.assertEqual(caught.exception.fields["code"], "unsupported_proof")

    def test_libraries_keep_every_check(self):
        # A C caller can ignore the precondition that ruled out overflow.
        self.source.write_text(EXAMPLE.split("// Exit with", 1)[0])
        command = verified.command_for(str(COMPILER), str(ROOT), str(self.source), subject="total")
        code, report, program = verified.build_unit(command, library=True)
        self.assertNotIn(b"#define add(", code)
        self.assertNotIn("arithmetic", report)
        with self.assertRaises(ValueError):
            proven_arithmetic.release(code, program)

    def test_explicit_opt_out_keeps_checks(self):
        overflow = "fn main(in src:[u8])->usize !{io,alloc} = usize(u8(250)+src[0])\n"
        result = self.slop("build", overflow, "--no-verify")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run([self.work / "program"], input=b"a", capture_output=True, timeout=30)
        self.assertEqual((result.returncode, b"addition overflow" in result.stderr), (2, True))
        self.assertEqual(self.slop("build", EXAMPLE, "--no-verify", "--keep-checks").returncode, 2)
        self.assertEqual(self.slop("check", EXAMPLE, "--keep-checks", "--recheck", "program").returncode, 2)

    def test_cached_proof_releases_the_same_translation(self):
        cache = self.work / "cache"
        reports = [json.loads(self.slop("build", EXAMPLE, "--cache-dir", str(cache), "--json").stdout) for _ in range(2)]
        fresh = json.loads(self.slop("build", EXAMPLE, "--no-z3", "--json").stdout)
        self.assertEqual(reports[0], reports[1])
        for field in ("c_sha256", "arithmetic", "executable_sha256"):
            self.assertEqual(reports[0][field], fresh[field])


if __name__ == "__main__":
    unittest.main()
