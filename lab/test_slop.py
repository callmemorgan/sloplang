import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab.slop import Check, MAX, Rejected, emit_c, z3


HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "examples"
SCALARS = ("mid", "advance", "gap", "transfer")


def source(name):
    return (EXAMPLES / f"{name}.slop").read_text()


class Verification(unittest.TestCase):
    def rejects(self, code, error, body=None):
        with self.assertRaises(Rejected) as caught:
            Check(code, body).verify()
        detail = caught.exception.diagnostic
        self.assertEqual(detail["error"], error, detail)
        return detail.get("inputs")

    def test_examples(self):
        for name in SCALARS:
            with self.subTest(name=name):
                self.assertEqual(Check(source(name)).verify()["proved"], name)

    def test_failing_intermediate(self):
        inp = self.rejects(source("mid"), "out_of_range", "(lo+hi)/2")
        self.assertGreater(inp["lo"] + inp["hi"], MAX)
        self.assertLessEqual(inp["lo"], inp["hi"])

    def test_weak_contract(self):
        weak = source("mid").replace("out == (lo+hi)/2", "lo <= out <= hi")
        Check(weak, "lo").verify()
        inp = self.rejects(source("mid"), "postcondition", "lo")
        self.assertNotEqual(inp["lo"], (inp["lo"] + inp["hi"]) // 2)

    def test_feasibility_and_budget(self):
        self.rejects(source("mid").replace("lo <= hi", "lo < 0"), "empty_domain")
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.rejects(source("mid"), "unknown")

    def test_repairs_cannot_rewrite_header(self):
        job = Check(source("mid"))
        with self.assertRaisesRegex(Rejected, "stale_context"):
            Check(source("mid") + " ", "lo", job.revision)
        self.rejects(source("mid"), "syntax", "ensures out == lo = lo")
        self.assertNotIn("hi-lo", job.header)
        Check(source("mid"), "hi-(hi-lo)/2-((hi-lo)-(hi-lo)/2*2)", job.revision).verify()

    def test_guarded_arithmetic(self):
        code = "fn f(x:u32)->u32 ensures out == x = "
        Check(code + "if x > 0 && x-1 < x then x else 0").verify()
        Check(code + "if 0 < x <= x-1 then 0 else x").verify()
        self.rejects(code + "if x-1 < x && x > 0 then x else 0", "out_of_range")
        self.rejects(code + "if x == 0 then x-1 else x", "out_of_range")

    def test_mutation(self):
        code = source("transfer")
        self.rejects(code, "postcondition", "{ src = src-n }")
        self.rejects(code, "write_requires_mut", "{ n = 1 }")
        self.rejects(code.replace("mut", "in"), "write_requires_mut")
        self.rejects(code.replace(" && dst+n <= u32.max", ""), "out_of_range")
        self.rejects(code, "wrong_result_type", "0")

    def test_static_errors(self):
        code = source("mid")
        for expr, reason in [
            ("out", "unknown_name"), ("old(lo)", "old_outside_ensures"),
            ("lo/0", "zero_divisor"), ("lo/hi", "syntax"),
            ("4294967296", "literal_out_of_range"), ("1.5", "syntax"),
            ("if lo <= hi then lo else x", "unknown_name"),
        ]:
            with self.subTest(expr=expr):
                self.rejects(code, reason, expr)
        self.rejects(code.replace("lo hi:", "lo lo:"), "invalid_parameter")
        self.rejects(code.replace("lo hi:", "out hi:"), "invalid_parameter")

    def test_syntax_locations_distinguish_file_and_replacement(self):
        for file, body, where, line in ((source("mid"), "lo+\n?", "body", 2),
                                        ("?", "lo+\n?", "file", 1)):
            with self.subTest(where=where), self.assertRaises(Rejected) as caught:
                Check(file, body)
            self.assertEqual(caught.exception.diagnostic,
                             {"error": "syntax", "where": where, "line": line, "column": 1})

    def test_no_c_after_failure(self):
        proc = subprocess.run([sys.executable, HERE / "slop.py", EXAMPLES / "mid.slop",
                               "--emit-c", "--body", "(lo+hi)/2"], text=True, capture_output=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(json.loads(proc.stderr)["error"], "out_of_range")

    @unittest.skipUnless(shutil.which("cc"), "no C11 compiler")
    def test_native(self):
        kernels = []
        for name in SCALARS:
            job = Check(source(name))
            job.verify()
            kernels.append(emit_c(job))
        kernels.append("""
#include <assert.h>
int main(void) {
    uint32_t cases[] = {0, 1, 2, 3, UINT32_MAX/2, UINT32_MAX-1, UINT32_MAX};
    for (int i = 0; i < 7; ++i) {
        for (int j = 0; j < 7; ++j) {
            uint32_t x = cases[i], y = cases[j];
            assert(sl_gap(x,y) == (x < y ? y-x : x-y));
            if (x <= y) {
                assert(sl_mid(x,y) == ((uint64_t)x+y)/2);
                assert(sl_advance(x,y) == (x < y ? x+1 : x));
                uint32_t src = y, dst = 0;
                sl_transfer(&src,&dst,x);
                assert(src == y-x && dst == x);
            }
        }
    }
}
""")
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "kernels"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-O3", "-x", "c",
                            "-", "-o", exe], input="\n".join(kernels), text=True, check=True)
            subprocess.run([exe], check=True)


if __name__ == "__main__":
    unittest.main()
