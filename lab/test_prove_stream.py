"""Exercise the emitted checked folds, their recognizer and the induction."""

from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import z3

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import build_c
from lab import prove_stream as proof, stream_flow as flow


ZIG = os.environ.get("ZIG", "zig")
VALUES = (0, 1, 2, 2**31, 2**32-2, 2**32-1)
WIDTH = 5


def expected(indexed):
    """Use unbounded sums on all contiguous slices, including empty ones."""
    output = []
    for xs in product(VALUES, repeat=WIDTH):
        for lo in range(WIDTH+1):
            for hi in range(lo, WIDTH+1):
                total = 0
                for i, x in enumerate(xs[lo:hi]):
                    if x & 1:
                        continue
                    total += x
                    if total >= 2**32:
                        output.append(f"E{i}" if indexed else "E")
                        break
                else:
                    output.append(str(total))
    return output


def harness(source, indexed):
    # Replace only main. Feed views into the exact, uninstrumented sum_even,
    # including all callbacks, stack guards and the checked C primitives.
    assert source.count(b"\nint main(") == 1
    error = ("if (r.data.p_Err.f_error.tag != 1) return 3;\n"
             '                    printf("E%zu\\n",r.data.p_Err.f_row);' if indexed else
             'if (r.data.p_Err.tag != 1) return 3;\n                    puts("E");')
    driver = f"""
int main(void) {{
    slop_program_init(0,NULL);
    uint32_t values[] = {{{','.join(map(str, VALUES))}}};
    uint32_t xs[{WIDTH}];
    for (size_t k = 0; k < {len(VALUES)**WIDTH}; k++) {{
        size_t key = k;
        for (size_t j = {WIDTH}; j > 0; --j) {{
            xs[j-1] = values[key % {len(VALUES)}];
            key /= {len(VALUES)};
        }}
        SlopView all = {{xs, {WIDTH}}};
        for (size_t lo = 0; lo <= {WIDTH}; lo++) {{
            for (size_t hi = lo; hi <= {WIDTH}; hi++) {{
                ty_0R0 r = sl_0_sum_even(slop_vec_slice(all, lo, hi, sizeof(uint32_t)));
                if (r.tag == 1) printf("%llu\\n",(unsigned long long)r.data.p_Ok);
                else if (r.tag == 2) {{
                    {error}
                }} else return 4;
            }}
        }}
    }}
    return finish_program(0);
}}
"""
    return source.split(b"\nint main(")[0] + driver.encode()


class StreamProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiler = compiler_path()
        cls.bodies = {program: flow.extract(cls.compiler, "native", program)[0] for program in flow.PROGRAMS}

    def changed(self, program, function, old, new):
        bodies = self.bodies[program].copy()
        self.assertEqual(bodies[function].count(old), 1, old)
        bodies[function] = bodies[function].replace(old, new)
        return flow.read(program, bodies)

    def test_all_checked_loops_and_target_widths(self):
        report = proof.verify(self.compiler)
        for target, widths in (("native", [32, 64]), ("wasm32-wasi", [32])):
            for program, name in flow.PROGRAMS.items():
                item = report["targets"][target][program]
                self.assertEqual(item["fold"]["name"], name)
                self.assertEqual(list(item["checks"]), widths)
                for goals in item["checks"].values():
                    self.assertEqual(len(goals), 13 if program == "row_error" else 12)
                    self.assertEqual(len(set(goals)), len(goals))

    def test_changed_operations_need_counterexamples(self):
        for program, name in flow.PROGRAMS.items():
            for fn, old, new, goal in [
                    ("sum_even", b"{0}", b"{1}", "empty prefix"),
                    (name, b"UINT64_C(0)", b"UINT64_C(1)", "empty prefix"),
                    (name, b"v_i < stop", b"v_i <= stop", "live element"),
                    ("keep", b"==((uint32_t)", b"!=((uint32_t)", "exactly even"),
                    ("step", b"_add(", b"_sub(", "step succeeds"),
                    (name, b"v_step(v_total, v_x", b"v_step(v_total, v_total", "step succeeds"),
                    (name, b"v_step(v_total, v_x", b"v_step(v_total, 0", "step succeeds")]:
                with self.subTest(program=program, fn=fn, new=new):
                    plan = self.changed(program, fn, old, new)
                    for bits in (32, 64):
                        with self.assertRaisesRegex(ValueError, goal + ".*counterexample"):
                            proof.check_fold(plan, bits)
            store, = [s for s in self.bodies[program][name].splitlines() if s.startswith(b"v_total = ")]
            plan = self.changed(program, name, store, b"v_total = v_total;")
            with self.assertRaisesRegex(ValueError, "stores the exact.*counterexample"):
                proof.check_fold(plan, 64)
            # A spelling change can preserve the semantics.
            equivalent = self.changed(program, "keep", b"==((uint32_t){0}", b"!=((uint32_t){1}")
            proof.check_fold(equivalent, 32)

    def test_real_source_edits_reach_the_solver(self):
        # Keep the library and wrappers unchanged. Compile each edited
        # program normally so this also checks the index and C reader.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "examples").mkdir()
            source = (flow.ROOT / "examples/pipeline.slop").read_text()
            for old, replacement, goal in [
                    ("try_fold(0,", "try_fold(1,", "empty prefix"),
                    ("x%2 == 0", "x%2 != 0", "exactly even"),
                    ("acc +? x", "acc -? x", "step succeeds")]:
                with self.subTest(replacement=replacement), patch.object(flow, "ROOT", root):
                    self.assertEqual(source.count(old), 1)
                    (root / "examples/pipeline.slop").write_text(source.replace(old, replacement))
                    bodies, _ = flow.extract(self.compiler, "native", "pipeline")
                    plan = flow.read("pipeline", bodies)
                    with self.assertRaisesRegex(ValueError, goal + ".*counterexample"):
                        proof.check_fold(plan, 64)

    def test_index_survives_all_three_handoffs(self):
        for fn, old, new in [
                ("try_fold_at", b"v_step(v_total, v_x, v_i)", b"v_step(v_total, v_x, 0)"),
                ("step", b", v_i));", b", 0));"),
                ("at_row", b"sl_0G0(v_i,", b"sl_0G0(0,")]:
            with self.subTest(fn=fn):
                plan = self.changed("row_error", fn, old, new)
                for bits in (32, 64):
                    with self.assertRaisesRegex(ValueError, "error row.*counterexample"):
                        proof.check_fold(plan, bits)

    def test_unrecognized_calls_storage_and_error_paths_stop_the_proof(self):
        for fn, old, new in [
                ("sum_even", b"sl_0L9,", b"other,"),
                ("try_fold_at", b"(v_i));", b"(v_i+1));"),
                ("try_fold_at", b"(void)v_x;", b"(void)v_x;\nsave(v_xs);"),
                ("try_fold_at", b"v_step(v_total", b"other(v_total"),
                ("try_fold_at", b"tag == 2", b"tag == 1"),
                ("try_fold_at", b"return (slop_return_type)", b"continue;\nreturn (slop_return_type)"),
                ("try_fold_at", b"++v_i", b"v_i+=2"),
                ("keep", b"slop_int_u32_rem", b"slop_int_u32_div"),
                ("step", b"slop_try_ty_0R1_add", b"slop_int_u32_wrap_add"),
                ("at_row", b"v_i, v_error", b"v_i, other")]:
            with self.subTest(fn=fn, old=old), self.assertRaisesRegex(ValueError, "review emitted"):
                self.changed("row_error", fn, old, new)

    def test_missing_or_ambiguous_spans_and_changed_context_stop_the_proof(self):
        command = [self.compiler, "--file", flow.ROOT / "examples/pipeline.slop", "--std-root",
                   flow.ROOT / "std", "--target", "native"]
        source = subprocess.check_output(command, timeout=30)
        index = json.loads(subprocess.check_output([*command, "--index"], timeout=30))
        for altered in (index[1:], [index[0], *index], [dict(index[0], c_start=-1), *index[1:]],
                        [dict(index[0], file=str(flow.STREAM)), *index[1:]],
                        [dict(index[0], c_end=len(source)+1), *index[1:]]):
            with patch.object(subprocess, "check_output", side_effect=[source, json.dumps(altered)]), \
                    self.assertRaisesRegex(ValueError, "invalid|missing"):
                flow.extract(self.compiler, "native", "pipeline")
        with patch.dict(flow.CONTEXT, {("pipeline", "native"): "changed"}), \
                self.assertRaisesRegex(ValueError, "context"):
            flow.extract(self.compiler, "native", "pipeline")
        with patch.object(flow, "source_digests", side_effect=[{}, {"input": "changed"}]), \
                self.assertRaisesRegex(ValueError, "sources changed"):
            proof.verify(self.compiler)
        loop = flow.read("pipeline", self.bodies["pipeline"])
        with patch.object(z3.Solver, "check", return_value=z3.unknown), self.assertRaisesRegex(ValueError, "unknown"):
            proof.check_fold(loop, 32)

    def run_slices(self, target):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for program in flow.PROGRAMS:
            indexed = program == "row_error"
            with self.subTest(target=target, program=program):
                _, digest = flow.extract(self.compiler, target, program)
                code = subprocess.check_output([self.compiler, "--file", flow.ROOT / f"examples/{program}.slop",
                                               "--std-root", flow.ROOT / "std", "--target", target], timeout=30)
                self.assertEqual(sha256(code).hexdigest(), digest)
                driver = harness(code, indexed)
                if target == "native":
                    exe = root / program
                    build_c(exe, driver)
                    command = [exe]
                else:
                    wasm = root / f"{program}.wasm"
                    subprocess.run([ZIG, "cc", "-target", target, "-std=c11", "-O2", "-I", flow.ROOT / "bootstrap",
                                    "-x", "c", "-", "-o", wasm], input=driver, check=True, timeout=180)
                    command = ["node", "--no-warnings", "-e", """
const { WASI } = require("node:wasi")
const wasi = new WASI({version:"preview1", returnOnExit:true})
const mod = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const app = new WebAssembly.Instance(mod, {wasi_snapshot_preview1:wasi.wasiImport})
process.exitCode = wasi.start(app)
""", wasm]
                lines = subprocess.check_output(command, cwd=root, timeout=30).decode().splitlines()
                oracle = expected(indexed)
                self.assertEqual(len(lines), 163296)
                self.assertEqual(len(lines), len(oracle))
                for j, (actual, want) in enumerate(zip(lines, oracle)):
                    if actual != want:
                        self.fail(f"slice {j} in {program} returned {actual}, expected {want}")

    def test_native_slices(self):
        self.run_slices("native")

    @unittest.skipUnless(shutil.which(ZIG) and shutil.which("node"), "requires Zig and Node for WASI execution")
    def test_wasi_slices(self):
        self.run_slices("wasm32-wasi")


if __name__ == "__main__":
    unittest.main()
