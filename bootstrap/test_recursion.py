"""Check recursion limits and depth restoration in generated Slop programs."""

import io
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bootstrap.program_test import ROOT, STRICT, build_c
from bootstrap.sources import compiler_path

SLOPC = compiler_path()
ZIG = os.environ.get("ZIG", "zig")
DOWN = b"""fn down(n:usize)->usize = if n==0 then 0 else 1+down(n-1)
fn main()->Unit = print_num(down(parse_num(arg(0))))
"""
MUTUAL = b"""fn first(n:usize)->usize = if n==0 then 0 else 1+second(n-1)
fn second(n:usize)->usize = if n==0 then 0 else 1+first(n-1)
fn main()->Unit = print_num(first(parse_num(arg(0))))
"""
WORKERS = b"""fn walk(data:Bytes,n:usize)->usize =
  if n==0 then count_byte(data,10) else walk(data,n-1)
fn visit(n:usize,part:Bytes,offset:usize)->usize =
  walk(part,if offset==0 then n else 7)
fn main(in data:[u8])->Unit =
  print_num(sum_chunks(data,10,4,parse_num(arg(0)),visit))
"""
ACYCLIC = MUTUAL.replace(b"1+first(n-1)", b"n")


class RecursionTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def generated(self, source, *flags):
        result = subprocess.run([SLOPC, *flags], cwd=self.work, input=source, check=False,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def native(self, source, limit=None, optimization="-O2", *flags, harness=b""):
        exe = self.work / "program"
        code = self.generated(source)
        if harness:
            code = b"#define main generated_main\n" + code + b"\n#undef main\n" + harness
        if limit is not None:
            flags = f"-DSLOP_RECURSION_LIMIT={limit}", *flags
        build_c(exe, code, optimization, *STRICT, *flags)
        return [exe]

    def check(self, command, output=b"", *, error=None, data=b"", stack=None):
        def set_limits():
            import resource
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            if stack is not None:
                resource.setrlimit(resource.RLIMIT_STACK, (stack, stack))

        run = subprocess.run(command, cwd=self.work, input=data, capture_output=True,
                             check=False, timeout=15,
                             preexec_fn=set_limits if os.name == "posix" else None)
        self.assertEqual(run.returncode, 2 if error else 0, run.stderr)
        self.assertEqual(run.stdout, output)
        expected = f"Slop runtime error: recursion limit exceeded in {error}\n" if error else ""
        self.assertEqual(run.stderr, expected.encode())

    def test_native_boundary_and_deep_non_tail_recursion(self):
        command = self.native(DOWN)
        self.check([*command, "511"], b"511\n")
        self.check([*command, "100000"], b"100000\n", stack=8 << 20)
        self.check([*command, "10000000"], error="down")

    @unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64" and shutil.which(ZIG),
                         "requires Zig on x86-64 Linux")
    def test_musl_main_stack_grows_beyond_its_initial_mapping(self):
        self.enterContext(patch.dict(os.environ, CC=shlex.join([ZIG, "cc", "-target", "x86_64-linux-musl"])))
        command = self.native(DOWN, None, "-O2", "-fno-optimize-sibling-calls")
        self.check([*command, "10"], b"10\n", stack=256 << 10)
        self.check([*command, "100000"], b"100000\n", stack=8 << 20)
        self.check([*command, "10000000"], error="down", stack=8 << 20)
        self.check([*command, "100000"], error="down", stack=256 << 10)
        self.runaway_worker()

    def test_native_tail_calls_on_main_and_workers(self):
        # Run the real launcher so a missing optimization flag is visible.
        source = self.work / "tail.slop"
        exe = self.work / "tail"
        for program, name, data in (
                (b"fn spin()->usize = spin()\nfn main()->usize = spin()", "spin", b""),
                (WORKERS.replace(b"walk(data,n-1)", b"walk(data,n)").replace(b"else 7)", b"else 0)"),
                 "walk", (b"x" * (256 * 1024 - 1) + b"\n") * 12)):
            with self.subTest(function=name):
                source.write_bytes(program)
                subprocess.run([ROOT / "slop", "build", "--no-verify", source, "-o", exe],
                               env=dict(os.environ, SLOPC=str(SLOPC)), cwd=self.work, check=True, timeout=60)
                self.check([exe, "1"], data=data, error=name)

    def test_worker_discovers_its_own_stack_after_main(self):
        self.runaway_worker()

    def runaway_worker(self):
        # The caller can claim the first chunk itself. Force this runaway
        # call onto another thread after main has cached its own limit.
        program = b"fn spin()->usize = spin()\nfn main()->usize = spin()"
        command = self.native(program, harness=b"""
static void *run(void *arg) {
    (void)sl_spin();
    return arg;
}
int main(int argc, char **argv) {
    slop_program_init(argc, argv);
    slop_stack_enter("main");
    slop_stack_leave();
    pthread_t worker;
    if (pthread_create(&worker, NULL, run, NULL)) return 1;
    return pthread_join(worker, NULL);
}
""")
        self.check(command, error="spin")

    def test_native_build_refuses_an_oversized_frame(self):
        # Inject one non-leaf function into the launcher's C translation.
        # An external call keeps the whole array live and out of the red zone.
        entry = self.work / "large.slop"
        entry.write_text("fn main()->Unit = ()\n")
        compiler = self.work / "cc"
        compiler.write_text("""#!/bin/sh
for source; do
    case "$source" in
        *.c) cat >> "$source" <<'C'
void too_large(void) {
    char frame[262145];
    if (fgets(frame, sizeof frame, stdin)) puts(frame);
}
C
    esac
done
exec "$REAL_CC" "$@"
""")
        compiler.chmod(0o755)
        exe = self.work / "large"
        result = subprocess.run([ROOT / "slop", "build", "--no-verify", entry, "-o", exe],
                                env=dict(os.environ, SLOPC=str(SLOPC), CC=str(compiler), REAL_CC=os.getenv("CC", "cc")),
                                cwd=self.work, capture_output=True, timeout=60)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"frame", result.stderr)
        self.assertIn(b"262144", result.stderr)
        self.assertFalse(exe.exists())

    @unittest.skipUnless(sys.platform == "linux", "requires Linux stack bounds")
    def test_small_stack_stops_before_the_configured_depth_limit(self):
        # Keep stack frames even if the optimizer can turn down into a loop.
        command = self.native(DOWN, limit=1000000, optimization="-O0")
        self.check([*command, "10"], b"10\n", stack=256 * 1024)
        self.check([*command, "100000"], error="down", stack=256 * 1024)

    @unittest.skipUnless(sys.platform == "linux", "requires Linux stack bounds")
    def test_one_comparison_stops_at_the_end_of_any_stack(self):
        import resource
        by_stack = "-DSLOP_RECURSION_BY_STACK"
        # The count no longer matters, only the space that is left.
        command = self.native(DOWN, 1, "-O0", by_stack)
        for stack, fits in ((64 << 10, 10), (256 << 10, 100), (8 << 20, 20000), (64 << 20, 200000)):
            with self.subTest(stack=stack):
                self.check([*command, str(fits)], b"%d\n" % fits, stack=stack)
                self.check([*command, "100000000"], error="down", stack=stack)
        # Without a limit, a runaway call still stops after 1 GiB.
        if resource.getrlimit(resource.RLIMIT_STACK)[1] == resource.RLIM_INFINITY:
            self.check([*command, "1000000"], b"1000000\n", stack=resource.RLIM_INFINITY)
            self.check([*command, "100000000"], error="down", stack=resource.RLIM_INFINITY)

    @unittest.skipUnless(sys.platform == "linux", "requires Linux stack bounds")
    def test_one_comparison_uses_the_stack_of_each_worker(self):
        command = self.native(WORKERS, optimization="-O0")
        data = (b"x" * (256 * 1024 - 1) + b"\n") * 12
        # The limit of the process sets the size of each worker's stack. Without
        # one, glibc gives a worker only 2 MiB.
        for stack, fits in ((8 << 20, 10000), (64 << 20, 100000)):
            with self.subTest(stack=stack):
                self.check([*command, "7"], b"12\n", data=data, stack=stack)
                self.check([*command, str(fits)], b"12\n", data=data, stack=stack)
                self.check([*command, "100000000"], error="walk", data=data, stack=stack)

    def test_mutual_calls_share_depth_and_acyclic_calls_do_not_consume_it(self):
        self.check([*self.native(ACYCLIC, limit=1), "20"], b"20\n")
        command = self.native(MUTUAL, limit=4)
        self.check([*command, "3"], b"3\n")
        self.check([*command, "4"], error="first")

    def test_generic_specializations_and_forwarded_callback_cycles(self):
        command = self.native(b"""
type Step[T] = fn(T)->T !{}
fn invoke[T](x:T,f:Step[T])->T = f(x)
fn relay[T](x:T,f:Step[T])->T = invoke(x,f)
fn via(n:usize)->usize = if n==0 then 0 else 1+relay(n-1,via)
fn repeat[T](x:T,n:usize)->T = if n==0 then x else repeat(x,n-1)
fn main()->Unit = {
  let n = parse_num(arg(1))
  if arg(0)=="callback" then print_num(via(n))
  else if arg(0)=="text" then print_line(repeat("ok",n))
  else print_num(repeat(42,n))
}
""", limit=4)
        for mode, output, name in (("callback", b"1\n", "invoke"), ("text", b"ok\n", "repeat"),
                                   ("number", b"42\n", "repeat")):
            with self.subTest(mode=mode):
                self.check([*command, mode, "1"], output)
                self.check([*command, mode, "10000000"], error=name)
        # Only the invoker counts, even though relay and via are also on the cycle.
        self.check([*command, "callback", "4"], b"4\n")
        self.check([*command, "callback", "5"], error="invoke")

    def test_only_the_invoker_that_can_be_reentered_counts(self):
        source = b"""type Step = fn(usize)->usize !{}
fn outside(f:Step,n:usize)->usize = f(n)
fn inside(f:Step,n:usize)->usize = f(n)
fn walk(n:usize)->usize = if n==0 then 0 else 1+inside(walk,n-1)
fn main()->Unit = print_num(outside(walk,parse_num(arg(0))))
"""
        code = self.generated(source)
        self.assertEqual(code.count(b"slop_stack_enter("), 1)
        self.assertIn(b"recursion limit exceeded in inside", code)
        command = self.native(source, limit=3)
        self.check([*command, "3"], b"3\n")
        self.check([*command, "4"], error="inside")

    def test_a_captured_lambda_can_close_a_cycle_across_callback_types(self):
        source = b"""type First = fn(usize)->usize !{}
type Second = fn(usize)->usize !{}
fn first(f:First,n:usize)->usize = f(n)
fn second(f:Second,n:usize)->usize = f(n)
fn back(n:usize)->usize = {
  let inc=1
  if n==0 then 0 else first(|k| inc+second(back,k),n-1)
}
fn main()->Unit = print_num(back(parse_num(arg(0))))
"""
        code = self.generated(source)
        self.assertEqual(code.count(b"slop_stack_enter("), 2)
        self.assertIn(b"recursion limit exceeded in first", code)
        self.assertIn(b"recursion limit exceeded in second", code)
        command = self.native(source, limit=4)
        self.check([*command, "2"], b"2\n")
        self.check([*command, "3"], error="first")

    def test_an_acyclic_callback_can_be_forwarded_to_a_captured_lambda(self):
        source = b"""type Step[T] = fn(T)->T !{}
fn invoke[T](x:T,f:Step[T])->T = f(x)
fn relay[T](x:T,f:Step[T])->T = invoke(x,f)
fn twice(x:usize)->usize = x*2
fn main()->Unit = {
  let inc=parse_num(arg(0))
  print_num(relay(3,|n| n+inc))
  print_num(relay(4,twice))
}
"""
        self.assertNotIn(b"slop_stack_enter(", self.generated(source))
        self.check([*self.native(source, limit=1), "2"], b"5\n8\n")

    def test_return_try_and_fallthrough_restore_depth(self):
        command = self.native(b"""
fn visit(mut hits:usize,n:usize)->Unit = {
  hits = hits+1
  if n==0 then { return () } else ()
  visit(mut hits,n-1)
}
fn walk(n:usize,ok:Bool)->Result[usize,usize] = {
  if n==0 then { return if ok then Ok(1) else Err(13) } else ()
  Ok(walk(n-1,ok)?+1)
}
fn main()->Unit = {
  let mut hits = 0
  for i in 0..40 {
    visit(mut hits,3)
    match walk(3,i%2==0) { Ok(n) => print_num(n), Err(e) => print_num(e) }
  }
  print_num(hits)
}
""", limit=4)
        self.check(command, b"4\n13\n" * 20 + b"160\n")

    def test_chunk_workers_have_independent_depth_and_report_one_overflow(self):
        command = self.native(WORKERS, limit=8)
        # Only the first chunk can fail, regardless of which worker claims it.
        data = (b"x" * (256 * 1024 - 1) + b"\n") * 12
        self.check([*command, "7"], b"12\n", data=data)
        self.check([*command, "8"], error="walk", data=data)

    def test_file_session_adds_and_removes_a_cycle_through_an_unchanged_caller(self):
        entry = self.work / "main.slop"
        entry.write_bytes(ACYCLIC)
        flags = ("--file", entry, "--overlay-stdin")
        fresh = {src: self.generated(src, *flags) for src in (ACYCLIC, MUTUAL)}
        # Sessions keep their first successful baseline. Exercise both directions.
        for base, edited in ((ACYCLIC, MUTUAL), (MUTUAL, ACYCLIC)):
            sources = (base, edited, base)
            frames = b"".join(b"%d\n" % len(src) + src for src in sources)
            stream = io.BytesIO(self.generated(frames, "--session", *flags))
            # Both unchanged functions, including first, must be reusable after the edit.
            for src, reused in zip(sources, (0, 2, 3), strict=True):
                header = json.loads(stream.readline())
                self.assertEqual(header, {"bytes": len(fresh[src]), "reused": reused,
                                          "checked": 3 - reused})
                self.assertEqual(stream.read(header["bytes"]), fresh[src])
            self.assertEqual(stream.read(), b"")

    @unittest.skipUnless(shutil.which(ZIG) and shutil.which("node"), "requires Zig and Node")
    def test_wasi_boundary_and_deep_recursion(self):
        code = self.generated(DOWN, "--target", "wasm32-wasi")
        wasm = self.work / "program.wasm"
        subprocess.run([ZIG, "cc", "-target", "wasm32-wasi", "-std=c11", "-O2",
                        "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", wasm],
                       cwd=self.work, input=code, check=True, timeout=180)
        command = ["node", "--no-warnings", "-e", """
const { WASI } = require("node:wasi")
const wasi = new WASI({version:"preview1", returnOnExit:true, args:process.argv.slice(1)})
const mod = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const app = new WebAssembly.Instance(mod, {wasi_snapshot_preview1:wasi.wasiImport})
process.exitCode = wasi.start(app)
""", wasm]
        self.check([*command, "127"], b"127\n")
        self.check([*command, "128"], error="down")
        self.check([*command, "10000000"], error="down")


if __name__ == "__main__":
    unittest.main()
