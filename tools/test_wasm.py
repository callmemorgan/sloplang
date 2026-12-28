"""Check target diagnostics always, plus real WASI modules with ZIG and Node."""

from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import random
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab import verified
from tools import wasm
from tools.wasm import ROOT, TARGET


SLOPC = ROOT / "build/slopc"
CLI = [sys.executable, "-m", "tools.wasm", "--no-verify", "--compiler", SLOPC]
ZIG = shutil.which(os.environ.get("ZIG", "zig"))
NODE = shutil.which("node")


class DriverTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.work / "example.slop"
        self.output = self.work / "example.wasm"
        self.output.write_bytes(b"previous build")
        self.zig = self.work / "fake zig"
        self.zig.write_text("#!/bin/sh\necho 'Zig should not run' >&2\nexit 77\n")
        self.zig.chmod(0o755)

    def invoke(self, source, status=1, flags=()):
        self.source.write_text(source)
        result = subprocess.run([*CLI, self.source, *flags, "--zig", self.zig, "-o", self.output],
                                cwd=ROOT, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertEqual(self.output.read_bytes(), b"previous build")
        self.assertEqual(self.source.read_text(), source)
        self.assertFalse(list(self.work.glob(".slop-wasm-*")))
        return result.stderr

    def test_unsupported_services_rejected_before_zig(self):
        # The same source compiles for the host. Neither unused declarations
        # nor a branch that happens not to run may leak unsupported services.
        for decl in (
            'fn f()->Bytes = read_file("-")', 'fn f()->Bytes = map_file("name")',
            'fn f()->Bytes = read_prefix("name",4)', 'fn f()->Bytes = working_dir()',
            'fn f()->PathTree = scan_tree(".",0,1)', 'type Item = {root:PathTree}',
            'fn f(t:PathTree)->usize = tree_len(t)', 'fn f()->Bool = stdin_is_pipe()',
            'fn f()->Bytes = if false then unpack("a") else "b"',
            'fn f()->Bytes = pcre_error("[a-z]",false)',
            'fn f()->Bool = stdout_is_tty()', 'fn f()->Bytes = env_value("SLOP_TEST")',
            'fn f()->Unit !{env} = ()',
            'fn visit(n:usize,p b:Bytes)->usize = n\nfn f()->usize = sum_files(".",0,1,0,visit)',
            'fn f()->Unit !{fs} = ()', 'fn f()->Unit !{parallel} = ()',
            'fn generic[T](v:T)->T !{parallel} = v',
            'type Holder[T] = {item:T,handle:Input}',
            'fn load[T](v:T)->Bytes = read_file("-")\nfn call()->Bytes = load(1)',
        ):
            with self.subTest(decl=decl):
                source = decl + "\nfn main()->Unit = ()"
                host = subprocess.run([SLOPC], input=source.encode(), capture_output=True, timeout=10)
                self.assertEqual(host.returncode, 0, host.stderr)
                error = self.invoke(source)
                self.assertIn(b"compile ", error)
                self.assertIn(os.fsencode(self.source), error)
                self.assertIn(b"wasm", error.lower())

    def test_native_target_and_structured_rejection(self):
        source = b'fn main()->Unit = print_line(read_file("input"))'

        def slopc(*flags):
            return subprocess.run([SLOPC, *flags], input=source, capture_output=True, timeout=10)

        host = slopc("--target", "native")
        self.assertEqual(host.returncode, 0, host.stderr)
        self.assertEqual(host.stdout, slopc().stdout)
        failure = slopc("--target", TARGET, "--json")
        self.assertEqual((failure.returncode, failure.stdout), (1, b""))
        error = json.loads(failure.stderr)
        self.assertEqual(error["code"], "unsupported_target")
        self.assertEqual(source[error["start"]:error["end"]], b"read_file")
        for flags in (("--tree", "--target", TARGET), ("--target", TARGET, "--compiler"),
                      ("--target", "bogus"), ("--target",), ("--target", "native", "--target", TARGET)):
            with self.subTest(flags=flags):
                result = slopc(*flags)
                self.assertEqual((result.returncode, result.stdout), (2, b""))

    def test_record_layout_uses_target_width(self):
        # Thirty doublings of a 4-byte word would require a 4 GiB value.
        source = "type R0 = {n:usize}\n" + "".join(
            f"type R{i} = {{left:R{i-1},right:R{i-1}}}\n" for i in range(1, 31))
        error = self.invoke(source + "fn main()->Unit = ()")
        self.assertIn(b"record layout too large", error)

    def test_transitive_import_error_names_its_file(self):
        (self.work / "middle.slop").write_text("use disk.{load}\npub fn read()->Bytes = load()")
        disk = self.work / "disk.slop"
        disk.write_text('pub fn load()->Bytes = read_file("config")')
        error = self.invoke("use middle.{read}\nfn main()->Unit = print_line(read())")
        self.assertIn(os.fsencode(disk), error)
        self.assertIn(b"wasm", error.lower())

    def test_target_checks_use_the_selected_library(self):
        local = self.work / "std"
        selected = self.work / "chosen library"
        local.mkdir()
        selected.mkdir()
        (local / "disk.slop").write_text('pub fn load()->Bytes = "local"')
        disk = selected / "disk.slop"
        disk.write_text('pub fn load()->Bytes = read_file("config")')
        source = "use std.disk.{load}\nfn main()->Unit = print_line(load())"
        error = self.invoke(source, flags=("--root", self.work, "--std-root", selected))
        self.assertIn(os.fsencode(disk), error)
        self.assertIn(b"wasm", error.lower())

    def test_types_and_effects_checked_before_zig(self):
        for source, reason in (
            ("fn main()->usize = false", b"type mismatch"),
            ("fn main()->Unit !{} = print_num(1)", b"missing effect"),
            ("fn main()->Unit = print_num(", b"syntax "),
        ):
            with self.subTest(source=source):
                self.assertIn(reason, self.invoke(source))

    def test_failed_link_preserves_output(self):
        for exit_code in (42, 0):
            with self.subTest(exit_code=exit_code):
                # Zig's last argument is its output path. A nominally
                # successful linker still needs to produce a WASM header.
                self.zig.write_text("#!/bin/sh\nfor name do :; done\n"
                                    f'echo partial > "$name"\nexit {exit_code}\n')
                self.invoke("fn main()->Unit = ()", status=exit_code or 2)

    def test_zig_is_found_on_path_or_in_a_virtual_environment(self):
        slop, here, tools = (self.work / name for name in ("slop", "here", "tools"))
        for folder in (slop, here, tools):
            folder.mkdir()
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(here)
        with patch.object(wasm, "ROOT", slop), patch.dict(os.environ, PATH=str(tools)):
            with self.assertRaisesRegex(ValueError, "cannot find Zig"):
                wasm.find_zig()
            # The best one comes last.
            for path in (here / ".venv/lib/python3.12/site-packages/ziglang/zig",
                         slop / ".venv/lib/python3.12/site-packages/ziglang/zig", tools / "zig"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("#!/bin/sh\n")
                # Skip a file that cannot run.
                with self.assertRaises(ValueError) if path.is_relative_to(here) else nullcontext():
                    self.assertNotEqual(Path(wasm.find_zig()), path)
                path.chmod(0o755)
                self.assertEqual(Path(wasm.find_zig()), path)

    def test_a_wrong_program_is_reported_even_without_zig(self):
        def build(source):
            self.source.write_text(source)
            wasm.build(self.source, self.output, root=None, compiler=str(SLOPC), zig=None, verify=False)

        with patch.object(wasm, "find_zig", side_effect=ValueError("cannot find Zig")):
            with self.assertRaises(subprocess.CalledProcessError):
                build("fn main()->Unit = missing()")
            with self.assertRaisesRegex(ValueError, "cannot find Zig"):
                build("fn main()->Unit = ()")
        self.assertEqual(self.output.read_bytes(), b"previous build")

    def test_no_source_overwrite(self):
        source = "fn main()->Unit = ()"
        self.source.write_text(source)
        result = subprocess.run([*CLI, self.source, "--zig", self.zig, "-o", self.source],
                                cwd=ROOT, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"refusing", result.stderr)
        self.assertEqual(self.source.read_text(), source)


@unittest.skipUnless(ZIG and NODE, "set ZIG to a WASI-capable Zig and put Node on PATH")
class WasmTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.wasm = self.work / "program with spaces.wasm"
        self.native = self.work / "native"

    def test_three_direct_components_and_a_replaced_last_input(self):
        def certify(name, export, source, output, components=None):
            entry = self.work / (name + ".slop")
            entry.write_text(source)
            return wasm.build(entry, output, root=None, compiler=SLOPC, zig=ZIG, library=export,
                              certified=True, no_z3=True, component=components)

        paths = []
        for i in range(3):
            paths.append(self.work / f"part{i}.wasm")
            certify(f"part{i}", f"add{i}", f"pub fn add{i}(x:u8)->u16 ensures out==x+{i} = u16(x)+{i}\n", paths[-1])
        source = """use part0.{add0}
use part1.{add1}
use part2.{add2}
pub fn total(x:u8)->u16 ensures out==3*x+3 = add0(x)+add1(x)+add2(x)
"""
        report = certify("sum", "total", source, self.wasm, paths)
        self.assertEqual(len(report["bundle"]["components"][-1]["uses"]), 3)
        subprocess.run([NODE, "-e", """
const m = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const {total} = new WebAssembly.Instance(m).exports
for (let x=0; x<256; x++) if (total(x)!==3*x+3) throw Error(x)
""", self.wasm], timeout=15, check=True)
        before = b"previous build"
        self.wasm.write_bytes(before)
        other = self.work / "other.wasm"
        certify("other", "add2", "pub fn add2(x:u8)->u16 ensures out==x = u16(x)\n", other)
        with self.assertRaises(verified.Failure) as conflict:
            certify("sum", "total", source, self.wasm, [*paths, other])
        self.assertEqual(conflict.exception.fields["code"], "component_conflict")
        with self.assertRaises(verified.Failure) as overlap:
            certify("sum", "total", source, paths[-1], paths)
        self.assertEqual(overlap.exception.fields["code"], "component_output")
        seal = wasm.seal

        def replace(*args):
            seal(*args)
            paths[-1].write_bytes(other.read_bytes())

        with patch.object(wasm, "seal", replace), self.assertRaises(verified.Failure) as stale:
            certify("sum", "total", source, self.wasm, paths)
        self.assertEqual(stale.exception.fields["code"], "stale_context")
        self.assertEqual(self.wasm.read_bytes(), before)

    def build(self, entry, root):
        subprocess.run([*CLI, entry, "--root", root, "--zig", ZIG, "-o", self.wasm],
                       cwd=ROOT, check=True, timeout=180)
        generated = subprocess.check_output([SLOPC, "--file", entry, "--root", root], timeout=10)
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap",
                        "-x", "c", "-", "-lm", "-o", self.native], input=generated, check=True, timeout=60)
        metadata = subprocess.check_output([NODE, "-e", """
const m = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
console.log(JSON.stringify(WebAssembly.Module.imports(m)))
""", self.wasm], timeout=10)
        imports = json.loads(metadata)
        self.assertTrue(all(i["module"] == "wasi_snapshot_preview1" for i in imports), imports)
        self.imports = {i["name"] for i in imports}
        self.assertFalse(any(n.startswith(("path_", "sock_")) for n in self.imports))

    def build_source(self, source):
        entry = self.work / "sample.slop"
        entry.write_text(source)
        self.build(entry, self.work)

    def run_wasi(self, data=b"", *args):
        # Provide no guest environment, preopened directories or Python runtime.
        return subprocess.run([NODE, "--no-warnings", "-e", """
const { WASI } = require("node:wasi")
const wasi = new WASI({version:"preview1", returnOnExit:true, args:process.argv.slice(1)})
const m = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const instance = new WebAssembly.Instance(m, {wasi_snapshot_preview1:wasi.wasiImport})
process.exitCode = wasi.start(instance)
""", self.wasm, *args], cwd=self.work, input=data, capture_output=True, timeout=15)

    def compare(self, data=b"", *args):
        host = subprocess.run([self.native, *args], cwd=self.work, input=data, capture_output=True, timeout=10)
        wasm = self.run_wasi(data, *args)
        self.assertEqual((wasm.returncode, wasm.stdout, wasm.stderr),
                         (host.returncode, host.stdout, host.stderr))
        return wasm

    def check_stream_imports(self):
        self.assertIn("fd_read", self.imports)
        self.assertIn("fd_write", self.imports)
        self.assertNotIn("clock_time_get", self.imports)
        self.assertNotIn("args_get", self.imports)

    def check_stream(self, data, stdout, status=0, stderr=b""):
        result = self.compare(data)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (status, stdout, stderr))

    def test_progress_between_true_tests(self):
        self.build_source("""
fn next(mut i:usize)->Bool = {
  print_num(i)
  i=i+1
  i<3
}
fn reset(mut n:usize)->Bool = {
  n=2
  true
}
fn main()->Unit = {
  let mut i=0
  let mut n=2
  while next(mut i) decreases n { n=n-1 }
  while i<5 decreases 4-i { i=i+1
    continue }
  while i<6 decreases n { i=i+1 }
  print_num(i)
  if argc()>0 { while reset(mut n) decreases n { n=n-1 } }
}
""")
        self.check_stream(b"", b"0\n1\n2\n6\n")
        failed = self.compare(b"", "reset")
        self.assertEqual(failed.returncode, 2)
        self.assertIn(b"loop measure did not decrease", failed.stderr)

    def test_outline_uses_real_imported_tokenizer(self):
        self.build(ROOT / "tools/outline.slop", ROOT)
        self.check_stream_imports()
        for data in (b"", (ROOT / "examples/reply.slop").read_bytes(),
                     (ROOT / "compiler/tokenizer.slop").read_bytes(),
                     b"fn ok()->Unit = ()\r\n@", b"fn ok()->Unit = ()\n//\xff"):
            with self.subTest(length=len(data)):
                self.compare(data)

    def test_examples(self):
        for name in ("wc", "first_line", "hello", "reply", "overlap", "factorial", "history"):
            with self.subTest(name=name):
                self.build(ROOT / "examples" / (name + ".slop"), ROOT)
                self.assertNotIn("clock_time_get", self.imports)
                if name not in ("wc", "first_line"):
                    self.assertNotIn("fd_read", self.imports)
                result = self.compare(b"one two\nthree\0\xff")
                self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_report_success_and_temporary_cleanup_paths(self):
        from bootstrap.test_iter import EXITS

        self.build(ROOT / "examples/report.slop", ROOT)
        self.check_stream(b"", b"3\n5\n8\n")
        self.build_source(EXITS)
        self.check_stream(b"", b"0\n1\n2\n6\n0\n0\n")

    def test_slices_keep_element_width_call_order_and_byte_separation(self):
        from bootstrap.test_slices import BYTES, FIELDS, HELPERS, INDEXED

        self.build(ROOT / "examples/pipeline.slop", ROOT)
        self.check_stream(b"", b"overflow\n10\n3\n4\n8\n0\n")
        for source, expected in ((BYTES, b"65\n66\nASCII\n"), (FIELDS, b"42\n2\n0212042\n53\nll\n108\n"),
                                 (HELPERS, b"4294967297\n4294967300\n12\n13\n"), (INDEXED, b"11\n3\n3\n2\n5\n")):
            self.build_source(source)
            self.check_stream(b"", expected)

    def test_scoped_stream_order_collection_and_early_errors(self):
        from bootstrap.test_streams import EARLY, TRACE

        self.build(ROOT / "examples/stream.slop", ROOT)
        self.check_stream(b"", b"6\n3\n4\noverflow\n")
        self.build_source(TRACE)
        self.check_stream(b"", b"SAB1CD33\nABCDEFGH1357\n")
        self.build_source(EARLY)
        self.check_stream(b"", b"S77\nSPF88\nSPF12\n")

    def test_match_expressions_on_wasm(self):
        from bootstrap.test_match_expressions import LAZY, ORDER, RECORD, VECTOR

        for source, output in [(LAZY, b"7\n3\n3\n2\n1\n0\n11\n13\n11\n12\n"),
                               (ORDER, b"308\n20\n12\n301\n36\n"), (RECORD, b"15\n21\n"), (VECTOR, b"1277\n77\n")]:
            self.build_source(source)
            self.check_stream(b"", output)

    def test_local_match_values_on_wasm(self):
        from bootstrap.test_match_values import OWNERS, LOOPS

        self.build(ROOT / "examples/adjust.slop", ROOT)
        self.check_stream(b"", b"-7\n25\noverflow\noverflow\n")
        self.build_source(OWNERS)
        self.check_stream(b"", b"20\n8\n123\n9\n")
        self.build_source(LOOPS)
        self.check_stream(b"", b"0\n2\n")

    def test_integer_modes_recover_and_propagate_on_wasm(self):
        from bootstrap.test_integer_modes import ORDER, ORDER_OUTPUT

        self.build(ROOT / "examples/sum_even.slop", ROOT)
        self.check_stream(b"", b"6\noverflow at row 3\n")
        self.build(ROOT / "examples/row_error.slop", ROOT)
        self.check_stream(b"", b"6\noverflow at row 3\noverflow at row 2\n")
        self.build_source(ORDER)
        self.check_stream(b"", ORDER_OUTPUT)

    def test_the_digest_behind_a_revision_matches_hashlib(self):
        # Compile the compiler's own function for this computer and for a 32-bit usize.
        self.build_source((ROOT / "compiler/host_digest.slop").read_text() + """
fn main(in src:[u8])->Unit = {
  for n in 0..301 { print_line(focus_digest(src[0..n])) }
  for k in 5..40 {
    for n in 64*k-1..64*k+2 { print_line(focus_digest(src[0..n])) }
  }
  print_line(focus_digest(src))
}
""")
        full = 1 << 20
        sizes = [*range(301), *(64*k + d for k in range(5, 40) for d in (-1, 0, 1)), full]
        for data in (random.Random(7).randbytes(full), b"\xff" * full, b"\x80" * full):
            expected = "".join(hashlib.blake2s(data[:n]).hexdigest() + "\n" for n in sizes)
            self.check_stream(data, expected.encode())

    def test_scoped_lambda_uses_the_callers_environment_and_owns_its_exits(self):
        from bootstrap.test_lambdas import EXITS, RECURSIVE

        self.build(ROOT / "examples/threshold.slop", ROOT)
        self.check_stream(b"", b"8\n5\n0\n")
        self.build_source(RECURSIVE)
        self.check_stream(b"", b"210\n15\n11\n9\n")
        self.build_source(EXITS)
        self.check_stream(b"", b"77\n3\n99\n")

    def test_staged_history_keeps_the_batch_on_validation_error(self):
        from bootstrap.test_history import STAGED

        self.build_source(STAGED)
        self.check_stream(b"", b"128\n129\n0\n385\n385\n0\n1\n1\n0\n5\n385\n385\n0\n0\n")

    def test_generic_modules_and_callback(self):
        self.build(ROOT / "examples/generics.slop", ROOT)
        for data, expected in ((b"port=8080\n", b"8080\n"), (b"port=\n", b"\n"),
                               (b"other=1\n", b"80\n")):
            with self.subTest(data=data):
                result = self.compare(data, "port", "80")
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, b""))

    def test_generic_vector_of_imported_offsets(self):
        self.build(ROOT / "examples/line_offsets.slop", ROOT)
        self.check_stream_imports()
        self.check_stream(b"", b"")
        self.check_stream(b"\xff\n\nabc\0\n", b"3\n2\n0\n")
        self.check_stream(b"a\n" * 4097, b"".join(f"{2 * i}\n".encode() for i in reversed(range(4097))))

    def test_ordered_map_grows_and_checks_target_sized_totals(self):
        self.build(ROOT / "examples/inventory.slop", ROOT)
        self.check_stream_imports()
        self.check_stream(b"washers 4\nbolts 2\nnuts ?\nbolts 3\ngaskets 0\n",
                          b"bolts 5\ngaskets 0\nwashers 4\n", 1, b"line 3: invalid quantity\n")
        rows = [b"bin%04d 1\n" % i for i in range(2049)]
        self.check_stream(b"".join(reversed(rows)), b"".join(rows))
        result = self.run_wasi(b"a 4294967295\na 1\nb 4294967296\nb 0")
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, b"a 4294967295\nb 0\n", b"line 2: total overflow\nline 3: quantity overflow\n"))

    def test_unhex_does_not_print_partial_results(self):
        self.build(ROOT / "examples/unhex.slop", ROOT)
        self.check_stream_imports()
        self.check_stream(b"53\t6C 6f 70\r\n00 ff", b"Slop\0\xff")
        self.check_stream(b"53 6!", b"", 1, b"invalid hex at byte 4\n")
        self.check_stream(b"53 6 \n", b"", 1, b"invalid hex at byte 3\n")

    def test_real_arithmetic_and_conversion(self):
        self.build_source("""
fn main(in src:[u8])->Unit !{io,alloc} = {
  let x = parse_real(src)
  print_line(real_text((x+1.25)*real(2)-5e-1))
  print_line(real_text(real_rem(-x,2.0)))
  print_line(real_text(real_pow(x,2.0)/2.0))
  print_num(real_uint(x))
}
""")
        self.check_stream_imports()
        self.check_stream(b"3.5", b"9\n-1.5\n6.125\n3\n")

    def test_pattern_recovers_from_invalid_regex(self):
        (self.work / "std").mkdir()
        shutil.copy(ROOT / "std/regex.slop", self.work / "std")
        # libc supplies the exact error text. Require a nonempty reason on each target.
        self.build_source("""
use std.regex.{pattern}
fn show(expr:Bytes)->Unit !{io,alloc} = match pattern(expr,true) {
  Ok(p) => print_line(if regex_test(p,"STAR") then "yes" else "no"),
  Err(reason) => err_line(if reason.len>0 then "bad pattern" else "empty reason")
}
fn main(in src:[u8])->Unit !{io,alloc} = {
  show(src)
  show("^st.r$")
  show("moon")
}
""")
        self.check_stream_imports()
        self.check_stream(b"[", b"yes\nno\n", stderr=b"bad pattern\n")

    def test_posix_regex_can_start_after_a_nul_byte(self):
        self.build_source("""
fn main(in src:[u8])->Unit = {
  let p = regex_compile("(b)",false)
  print_num(regex_capture_start(p,src,1,1))
  print_num(regex_end(p,src,1))
}
""")
        self.check_stream(b"\0ab", b"2\n3\n")
        self.check_stream(b"\0" + b"a" * 600 + b"b", b"601\n602\n")
        # WASI libc uses a C string, so a NUL in the actual search must
        # produce an error rather than a silent partial match.
        result = self.run_wasi(b"a\0b")
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertIn(b"binary regex subjects require REG_STARTEND", result.stderr)

    def test_find_non_ascii_from_every_byte(self):
        self.build_source("""
fn main(in src:[u8])->Unit !{io,alloc} = {
  for i in 0..src.len+1 {
    print_num(find_non_ascii(src,i))
    print_num(skip_range(src,i,1,127))
  }
}
""")
        self.check_stream_imports()
        for data in (b"", b"\0" * 129, b"\x7f" * 128 + b"\x80" + b"x" * 32 + b"\xff" + b"a" * 8,
                     b"abc\0\x80abc\0def"):
            with self.subTest(length=len(data)):
                n = len(data)
                offsets = (next((j for j in range(i, n) if not lo <= data[j] <= 127), n)
                           for i in range(n + 1) for lo in (0, 1))
                self.check_stream(data, b"".join(b"%d\n" % offset for offset in offsets))

    def test_marks_from_every_byte(self):
        self.build_source("""
fn main(in src:[u8])->Unit !{io,alloc} = {
  for i in 0..src.len+1 {
    print_num(mark_byte(src,i,0))
    print_num(mark_any(src,i,"a,\\n"))
    print_num(trailing_zeros(mark_byte(src,i,128)))
  }
}
""")
        self.check_stream_imports()
        for data in (b"", b"\0" * 70, b"\x80, a\n\0" * 23, bytes(range(256))):
            with self.subTest(length=len(data)):
                rows = []
                for i in range(len(data) + 1):
                    window = data[i:i+64]
                    marks = [sum(1 << k for k, c in enumerate(window) if c in wanted) for wanted in (b"\0", b"a,\n")]
                    rows += [*marks, window.find(b"\x80") if b"\x80" in window else 64]
                self.check_stream(data, b"".join(b"%d\n" % row for row in rows))

    def test_checked_arithmetic_arguments_and_status(self):
        self.build_source("""
fn main(in src:[u8])->usize !{args,io,alloc} = {
  if argc()==0 then print_num(usize_max())
  else if arg(0)=="index" then write_byte(src[src.len])
  else print_num(parse_num(arg(0))+1)
  513
}
""")
        bits = self.run_wasi()
        self.assertEqual((bits.returncode, bits.stdout, bits.stderr), (1, b"4294967295\n", b""))
        overflow = self.run_wasi(b"", "4294967295")
        self.assertEqual((overflow.returncode, overflow.stdout), (2, b""))
        self.assertIn(b"addition overflow", overflow.stderr)
        self.assertEqual(self.compare(b"x", "index").returncode, 2)
        self.assertEqual(self.compare(b"", "41").stdout, b"42\n")

    def test_portable_services_and_lookalike_names(self):
        self.build_source("""
// read_file("data") and scan_tree(".",0,1) are just comments.
fn tree_helper()->Bytes = "read_file"
fn main()->Unit = {
  let m = word_map()
  map_add(m,tree_helper(),42)
  let b = buffer()
  buf_append(b,number_text(map_get(m,"read_file")))
  if regex_test(regex_compile("^[0-9]+$",false),buf_bytes(b)) then buf_write(b) else ()
  if glob_test("*.slop","file.slop",false) then write_byte(10) else ()
}
""")
        self.assertEqual(self.compare().stdout, b"42\n")

    def test_clock_requested_by_callee(self):
        self.build_source("""
fn now()->usize = monotonic_ms()
fn main()->usize !{clock} = if now() <= now() && now()<60000 then 0 else 1
""")
        self.assertIn("clock_time_get", self.imports)
        self.assertEqual(self.compare().returncode, 0)
