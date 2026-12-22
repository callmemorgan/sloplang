"""Check exactly what each invocation writes on each stream."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from bootstrap.test_file_input import build_c
from lab import (output_logic, test_byte_contracts as binary, test_focus_proof as focus,
                 test_induction as induction, verified)


EXAMPLES = focus.EXAMPLES / "contracts"
HELLO = (EXAMPLES / "hello.slop").read_text()
ECHO = (EXAMPLES / "echo.slop").read_text()
LINE = (EXAMPLES / "first_line.slop").read_text()
PRINT = r"""fn say(text:Bytes)->Unit !{io}
  ensures stdout == concat(text,"\n")
= print_line(text)

fn main(in src:[u8])->usize
  ensures stdout == concat("input: ",src,"\n",decimal(src.len),"\n")
  ensures stderr == (if src.len==0 then "empty\n" else "")
  ensures out==0
= {
  print_bytes("input: ")
  say(src)
  print_num(src.len)
  if src.len==0 { err_line("empty") }
  0
}
"""
PATHS = r"""fn read(ok:Bool)->Result[u8,u8] !{io}
  ensures stdout=="q"
  ensures match out { Ok(n)=>ok && n==65, Err(e)=>!ok && e==9 }
= {
  write_byte(113)
  if ok then Ok(65) else Err(9)
}
fn load(ok:Bool)->Result[u8,u8] !{io}
  ensures stdout==(if ok then "rqA" else "rq")
  ensures match out { Ok(n)=>ok && n==65, Err(e)=>!ok && e==9 }
= {
  print_bytes("r")
  let n=read(ok)?
  write_byte(n)
  Ok(n)
}
fn main()->usize !{io}
  ensures stdout=="rqrqA"
  ensures stderr=="bad at byte 9\n"
  ensures out==0
= {
  match load(false) { Ok(n)=>(), Err(e)=>report_error("bad",widen(e)) }
  match load(true) { Ok(n)=>0, Err(e)=>1 }
}
"""
REPEAT = r"""fn repeat(n:u8)->Unit !{io}
 ensures stdout.len==n && all(0,stdout.len,|j| stdout[j]==65)
 decreases n
= {
 if n>0 {
  print_bytes("A")
  repeat(n-1)
 }
}
fn main()->Unit !{io} ensures stdout=="AAAA" = repeat(4)
"""
NUMBERS = r"""fn pair(x:i64,y:u64)->Unit !{io}
  ensures stdout==concat(decimal(x)," ",decimal(y),"\n")
= {
  write_num(x)
  write_byte(32)
  print_num(y)
}
fn main()->Unit !{io}
 ensures stdout=="-9223372036854775808 18446744073709551615\n"
= pair(-9223372036854775808,18446744073709551615)
"""


class OutputContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    check = focus.FocusProofTests.check
    query = focus.FocusProofTests.query
    cli = binary.ByteContracts.cli
    build = binary.ByteContracts.build
    verify = induction.InductionTests.verify

    def execute(self, exe, data=b"", stdout=b"", stderr=b"", status=0):
        result = subprocess.run([exe], input=data, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (status, stdout, stderr))

    def test_hello_build_reports_effect_and_rejects_a_lost_newline(self):
        exe, report = self.build(HELLO)
        self.assertEqual(report["functions"][0]["writes"], ["stdout"])
        self.assertEqual(report["output"]["helpers"], ["print_line"])
        self.assertTrue(report["output"]["requires_successful_writes"])
        self.assertTrue(report["output"]["requires_successful_flush"])
        self.assertIn("Assumes writes and flushing succeed", verified.describe(report, False))
        self.assertIn(b"Assumes writes", self.query("main", as_json=False))
        original = exe.read_bytes()
        self.execute(exe, stdout=b"Hello from Slop!\n")
        error = self.query("main", "--replace", "print_line", "print_bytes", expect=1, as_json=False)
        self.assertIn(b'stdout="Hello from Slop!"', error)
        self.entry.write_text(HELLO.replace("print_line", "print_bytes"))
        error = json.loads(self.cli("build", self.entry, "--json", "-o", exe, status=1).stderr)
        self.assertEqual(error["code"], "postcondition")
        self.assertEqual(binary.materialize(error["outcome"]["stdout"]), b"Hello from Slop!")
        self.assertEqual(exe.read_bytes(), original)

    def test_conditional_decimal_keeps_framing_and_indexed_bytes(self):
        source = r"""fn label(n:u8,ok:Bool)->Unit !{io}
  ensures stdout==(if ok then concat("(",decimal(n),")") else "-")
  ensures stdout.len>0 && stdout[0]==(if ok then 40 else 45)
= {
  if ok {
    print_bytes("(")
    write_num(n)
    print_bytes(")")
  } else { print_bytes("-") }
}
fn main()->Unit ensures stdout=="(72)-" = {
  label(72,true)
  label(0,false)
}
"""
        self.verify(source)
        for old, new in (("decimal(n)", "decimal(0)"), ('"(",decimal', '"[",decimal'),
                         ('decimal(n),")"', 'decimal(n),"]"'), ("then 40", "then 41"), ('else "-"', 'else "+"')):
            with self.subTest(change=new):
                self.verify(source.replace(old, new), "postcondition")

    def test_first_line_and_echo_handle_all_bytes(self):
        first, report = self.build(LINE)
        self.assertIn("input", report)
        self.assertIn("output", report)
        first = first.rename(self.root / "first")
        echo, _ = self.build(ECHO)
        for data in (b"", b"\n", b"\r\n", b"a\xff\x00b", b"first\rnext\nlast", b"x\ny\rz",
                     b"\x00\xff\n", bytes(range(256)), bytes(reversed(range(256))),
                     b"x"*65536+b"\nend", b"z"*131072):
            with self.subTest(n=len(data)):
                wanted = data.split(b"\r", 1)[0].split(b"\n", 1)[0]
                self.execute(first, data, wanted + b"\n")
                self.execute(echo, data, data)

    def test_stream_order_and_conditional_stderr(self):
        exe, report = self.build(PRINT)
        self.assertEqual(report["functions"][-1]["writes"], ["stdout", "stderr"])
        for data in (b"", b"abc", b"\x00\n", bytes(range(256))):
            self.execute(exe, data, b"input: "+data+b"\n"+str(len(data)).encode()+b"\n",
                         b"" if data else b"empty\n")
        self.verify(PRINT.replace('print_bytes("input: ")\n  say(src)', 'say(src)\n  print_bytes("input: ")'),
                    "postcondition")
        self.verify(PRINT.replace("err_line(", "err_bytes("), "postcondition")
        self.verify(PRINT.replace('  ensures stderr == (if src.len==0 then "empty\\n" else "")\n', ""),
                    "missing_output_contract")

    def test_every_effectful_caller_including_private_helpers_must_specify_writes(self):
        for source, name in ((PRINT.replace('  ensures stdout == concat(text,"\\n")\n', ''), "say"),
                             (ECHO.replace("  ensures stdout==src\n", ""), "main")):
            error = self.verify(source, "missing_output_contract")
            self.assertEqual((error["function"], error["stream"]), (name, "stdout"))
        # Every function in the loaded graph is checked, even when never called.
        self.verify(HELLO+'\nfn unused()->Unit = err_bytes("x")', "missing_output_contract")

    def test_a_return_code_cannot_disguise_a_vacuous_stream_and_vice_versa(self):
        source = 'fn main()->usize ensures stdout==stdout ensures out==0 = { print_bytes("x")\n 0 }'
        self.verify(source, "vacuous_output")
        self.verify(source.replace("stdout==stdout", "stdout.len>=0 && out==0"), "vacuous_output")
        source = source.replace("stdout==stdout", 'stdout=="x"')
        self.verify(source)
        self.verify(source.replace("ensures out==0", ""), "vacuous_postcondition")
        self.verify(source.replace("out==0", "out>=0"), "vacuous_postcondition")
        self.verify(HELLO.replace('print_line("Hello from Slop!")', "()"), "postcondition")
        self.verify(HELLO.replace('print_line("Hello from Slop!")', 'err_line("Hello from Slop!")'),
                    "missing_output_contract")

    def test_mixed_width_numbers_and_every_value_of_both_byte_types(self):
        exe, _ = self.build(NUMBERS)
        self.execute(exe, stdout=b"-9223372036854775808 18446744073709551615\n")
        source = NUMBERS.replace("x:i64,y:u64", "x:i8,y:u8").split("fn main")[0] + 'fn main()->Unit = ()'
        code, _ = self.verify(source)
        harness = b"#define main compiled_entry\n" + code + b"""
#undef main
int main(void) {
    for(int i=-128; i<=127; ++i)
        for(int j=0; j<=255; ++j) sl_0_pair(i, j);
    return 0;
}
"""
        build_c(exe, harness)
        expected = b"".join(f"{i} {j}\n".encode() for i in range(-128,128) for j in range(256))
        self.assertTrue(subprocess.check_output([exe], timeout=20) == expected)
        self.verify(NUMBERS.replace("write_num(x)", "print_num(x)"), "postcondition")

    def test_prefix_written_before_propagation_and_successor_are_distinct(self):
        exe, _ = self.build(PATHS)
        self.execute(exe, stdout=b"rqrqA", stderr=b"bad at byte 9\n")
        problem = self.verify(PATHS.replace('else "rq"', 'else "r"'), "postcondition")
        self.assertEqual((problem["function"], problem["inputs"]), ("load", {"ok": False}))
        self.assertEqual(binary.materialize(problem["outcome"]["stdout"]), b"rq")
        self.verify(PATHS.replace('print_bytes("r")', 'print_bytes("rr")'), "postcondition")
        self.verify(PATHS.replace("bad at byte 9", "bad at byte 8"), "postcondition")

    def test_output_is_part_of_induction_and_of_recursive_summaries(self):
        self.execute(self.build(REPEAT)[0], stdout=b"AAAA")
        self.verify(REPEAT.replace('print_bytes("A")', 'print_bytes("B")'), "postcondition")
        bad = ECHO.replace("emit(src[i])", "emit(42)")
        self.verify(bad, "invariant_step")
        self.verify(ECHO.replace("invariant stdout==src[0..i]", "invariant stdout.len==0"), "invariant_step")
        self.verify(ECHO.replace("invariant stdout==src[0..i]", ""), "postcondition")
        self.verify(ECHO.replace("emit(src[i])", "if i==1 { return () }\n    emit(src[i])"), "postcondition")

    def test_output_in_a_guard_cannot_be_skipped_by_induction(self):
        source = """fn log()->Bool ensures out && stdout=="?" = {
 print_bytes("?")
 true
}
fn main()->Unit ensures stdout=="" = {
 let mut n=2
 while log() && n>0 decreases n { n=n-1 }
}
"""
        self.verify(source, "unsupported_proof")

    def test_read_only_views_and_mutable_state_do_not_rewrite_output(self):
        source = r"""fn main()->Unit ensures stdout=="AB" = {
 let mut xs=byte_vec()
 vec_push(mut xs,65)
 {
  let text=vec_view(xs)
  print_view(text)
 }
 vec_clear(mut xs)
 vec_push(mut xs,66)
 print_view(vec_view(xs))
}"""
        exe, report = self.build(source)
        self.assertEqual(report["output"]["helpers"], ["print_view"])
        self.assertTrue(report["storage"]["requires_successful_allocation"])
        self.execute(exe, stdout=b"AB")
        self.verify(source.replace("vec_clear(mut xs)", "()"), "postcondition")
        self.verify(source.replace("vec_push(mut xs,66)", "vec_push(mut xs,67)"), "postcondition")

    def test_missing_stream_or_unknown_operation_cannot_claim_verified_io(self):
        source = 'fn main()->Unit ensures stdout=="x" = { print_bytes("x")\n err_bytes("x") }'
        self.assertEqual(self.verify(source, "missing_output_contract")["stream"], "stderr")
        both = source.replace('ensures stdout=="x"', 'ensures stdout=="x" && stderr=="x"')
        self.execute(self.build(both)[0], stdout=b"x", stderr=b"x")
        self.verify(both.replace("err_bytes", "print_bytes"), "postcondition")
        self.verify(both.replace("err_bytes", "err_line"), "postcondition")
        self.verify('fn main()->Unit ensures stdout=="x" = { print_bytes("x")\n flush_stdout() }',
                    "unsupported_proof")

    def test_input_output_and_loop_counter_names_do_not_overlap(self):
        self.check("fn f(stdout:usize)->usize ensures out==stdout = stdout")
        self.check("fn f(stdout:Bytes)->Unit ensures stdout.len>0 = print_line(stdout)", code="stream_shadow")
        self.verify('fn main()->Unit ensures stdout=="x" = { let stdout="x"\n print_bytes(stdout) }',
                    "stream_shadow")
        self.verify('fn main()->Unit ensures stdout=="x" = { for stdout in 0..1 { print_bytes("x") } }',
                    "stream_shadow")
        self.verify('fn main()->Unit ensures stdout[0]==88 = print_bytes("X")', "contract_bounds")

    def test_ghost_bytes_and_decimal_are_total_only_on_their_domains(self):
        self.check("fn f(n:u8)->Unit ensures stdout==byte(n) = write_byte(n)")
        self.check("fn f(n:u8)->Unit ensures stdout==byte(n+1) = write_byte(n)", code="contract_range")
        self.check("fn f(n:u64)->Unit ensures stdout==decimal(n+1) = write_num(n)", code="contract_range")
        self.check("fn f(n:i64)->Unit ensures stdout==decimal(n-1) = write_num(n)", code="contract_range")
        for expr in ("concat()", 'concat("x")', 'concat("x",true)', "decimal()", "byte(1,2)"):
            with self.subTest(expr=expr):
                self.check(f'fn f()->Unit ensures stdout=={expr} = print_bytes("x")', code="contract_type")

    def test_only_the_chosen_call_can_contribute_to_the_stream(self):
        source = r"""fn guard()->Bool ensures out && stdout=="g" = { write_byte(103)
 true }
fn run(ok:Bool)->Bool
 ensures out==ok && stdout==(if ok then "g!" else "?")
= {
 let yes=ok && guard()
 if yes { print_bytes("!") } else { print_bytes("?") }
 yes
}
fn main()->usize ensures out==0 ensures stdout=="?g!" = if !run(false) && run(true) then 0 else 1
"""
        self.execute(self.build(source)[0], stdout=b"?g!")
        bad = self.verify(source.replace("ok && guard()", "guard() && ok"), "postcondition")
        self.assertEqual(bad["function"], "run")
        self.assertEqual(binary.materialize(bad["outcome"]["stdout"]), b"g?")
        self.assertEqual(bad["replay"]["status"], "reproduced")

    def test_more_than_usize_bytes_of_output_is_not_assumed_impossible(self):
        source = """fn f(s:Bytes)->Unit
 requires s.len==usize.max
 ensures stdout.len==usize.max+1
= print_line(s)
"""
        self.check(source)
        wrong = self.check(source.replace("==usize.max+1", "==0"), code="postcondition")
        self.assertIn(wrong["outcome"]["stdout"]["len"], (2**32, 2**64))

    def test_weak_callee_promises_cannot_imply_the_actual_contents(self):
        source = """fn send()->Unit ensures stdout.len==1 = write_byte(65)
fn main()->Unit ensures stdout=="A" = send()
"""
        wrong = self.verify(source, "postcondition")
        self.assertEqual(wrong["replay"]["status"], "not_reproduced")
        self.assertNotEqual(binary.materialize(wrong["outcome"]["stdout"]), b"A")
        self.verify(source.replace("stdout.len==1", 'stdout=="A"'))

    def test_output_contracts_survive_continue_break_and_early_return(self):
        source = """fn f(stop:Bool)->Unit
 ensures stdout==(if stop then "x" else "xy")
= {
 for i in 0..2 invariant i<=1 && stdout==(if i==0 then "" else "x") {
  if i==0 { write_byte(120)
    continue }
  if stop { break }
  write_byte(121)
  return ()
 }
}
fn main()->Unit ensures stdout=="xxy" = { f(true)
 f(false) }
"""
        weak = self.verify(source.replace("i<=1 && ", ""), "postcondition")
        self.assertEqual(weak["loop_heads"][0]["values"]["i"], 2)
        self.execute(self.build(source)[0], stdout=b"xxy")
        self.verify(source.replace("write_byte(121)", "write_byte(120)"), "postcondition")

    def test_source_model_check_and_recheck_survive_cache_hits(self):
        cache = self.root / "cache"
        _, report = self.verify(ECHO, cache=cache)
        _, warm = self.verify(ECHO, cache=cache)
        if sys.platform.startswith("linux") and Path("/proc/self/maps").is_file():
            self.assertEqual(warm["reuse"]["reused"], 2)
        with patch.object(output_logic, "source_digest", return_value="changed"):
            self.verify(ECHO, "output_model", cache=cache)
            with self.assertRaises(verified.Failure) as error:
                command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry)
                verified.confirm(command, report["revision"], output=report["output"])
            self.assertEqual(error.exception.fields["code"], "stale_context")
        wrong = ECHO.replace("write_byte(c)", "write_byte(c +% 1)")
        self.assertEqual(self.verify(wrong, "postcondition", cache=cache), self.verify(wrong, "postcondition"))
        self.verify(ECHO.replace("write_byte(c)", 'err_bytes("x")'), "missing_output_contract", cache=cache)

    @unittest.skipUnless(Path("/dev/full").exists(), "a rejecting output stream is required")
    def test_external_write_failure_stays_an_explicit_runtime_failure(self):
        exe, report = self.build(HELLO)
        self.assertTrue(report["output"]["requires_successful_flush"])
        with open("/dev/full", "wb") as sink:
            run = subprocess.run([exe], stdout=sink, stderr=subprocess.PIPE, timeout=10)
        self.assertNotEqual(run.returncode, 0)

    @unittest.skipUnless(binary.ZIG and binary.NODE, "Zig and Node required for WASI execution")
    def test_webassembly_binary_output_and_signed_decimals(self):
        for source, data, stdout, stderr in (
                (ECHO, b"\xff\0\n", b"\xff\0\n", b""),
                (LINE, b"A\r\nB", b"A\n", b""),
                (NUMBERS, b"", b"-9223372036854775808 18446744073709551615\n", b""),
                (PATHS, b"", b"rqrqA", b"bad at byte 9\n")):
            with self.subTest(expected=stdout):
                self.entry.write_text(source)
                wasm = self.root / "out.wasm"
                report = json.loads(self.cli("wasm", self.entry, "--json", "--zig", binary.ZIG, "-o", wasm).stdout)
                self.assertTrue(report["output"]["requires_successful_writes"])
                run = subprocess.run([binary.NODE, "--no-warnings", "-e", """
const wasi = new (require("node:wasi").WASI)({version:"preview1"})
const m = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
process.exitCode = wasi.start(new WebAssembly.Instance(m, {wasi_snapshot_preview1:wasi.wasiImport}))
""", wasm], input=data, capture_output=True, timeout=20)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (0, stdout, stderr))
