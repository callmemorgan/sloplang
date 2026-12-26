"""Compile and run checked integer programs with the native Slop compiler."""

import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.sources import compiler_path

ROOT = Path(__file__).resolve().parent.parent
SLOPC = compiler_path()
ZIG = os.environ.get("ZIG", "zig")
WASI = ("--target", "wasm32-wasi")
MAIN = "fn main()->Unit = ()\n"
RANGE = "integer literal out of range"


def limits(word_bits):
    result = {}
    for suffix in (8, 16, 32, 64, "size"):
        width = word_bits if suffix == "size" else suffix
        sign = 1 << (width - 1)
        result[f"i{suffix}"] = (-sign, sign - 1)
        result[f"u{suffix}"] = (0, 2 * sign - 1)
    return result


def native(code, exe):
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c11", "-O2", "-pedantic", "-Wall", "-Wextra", "-Werror",
                    "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", exe],
                   cwd=exe.parent, input=code, check=True, timeout=60)


class IntegerPrograms:
    """Common compile, run and diagnostic checks for ordinary and explicit operators."""

    @classmethod
    def setUpClass(cls):
        # A native build can use a different word size from the Python test runner.
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.exe = cls.work / "program"
        native(b'#include <stdio.h>\nint main(void) { printf("%zu", 8 * sizeof(size_t)); }\n',
               cls.exe)
        width = int(subprocess.check_output([cls.exe], cwd=cls.work, timeout=10))
        cls.bounds = limits(width)

    def compile(self, source, *flags):
        return subprocess.run([SLOPC, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10, check=False)

    def generated(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout)
        return result.stdout

    def reject(self, source, *flags, message=None, span=None):
        result = self.compile(source, "--json", *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        issue = json.loads(result.stderr)
        self.assertEqual(issue["category"], "compile", issue)
        self.assertTrue(issue["message"].strip())
        if message:
            self.assertEqual(issue["message"], message, issue)
        if span:
            token = span.encode()
            start = source.encode().rindex(token)
            self.assertEqual((issue["start"], issue["end"]), (start, start + len(token)), issue)
        return issue

    def run_program(self, source, data=b"", *, flags=()):
        native(self.generated(source, *flags), self.exe)
        result = subprocess.run([self.exe], cwd=self.work, input=data, capture_output=True,
                                timeout=10, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def check_values(self, cases, declarations=""):
        statements = "\n".join(f"print_num({expr})" for expr, _ in cases)
        output = self.run_program(declarations + "fn main()->Unit = {\n" + statements + "\n}")
        lines = output.splitlines(keepends=True)
        self.assertEqual(len(lines), len(cases))
        for (expr, value), line in zip(cases, lines):
            self.assertEqual(line, f"{value}\n".encode(), expr)

    def check_failure(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertTrue(result.stderr.startswith(b"Slop runtime error: "), result.stderr)
        self.assertIn(message.encode(), result.stderr)

    def check_traps(self, cases, declarations=""):
        # One build, one failing path per process. Signals and C crashes must fail the test.
        arms = "\n".join(f"if i=={i} then print_num({expr}) else ()"
                         for i, (expr, _) in enumerate(cases))
        native(self.generated(declarations + "fn main()->Unit = {\nlet i=parse_num(arg(0))\n"
                              + arms + "\n}"), self.exe)
        for i, (expr, message) in enumerate(cases):
            with self.subTest(expr=expr):
                result = subprocess.run([self.exe, str(i)], cwd=self.work, input=b"",
                                        capture_output=True, timeout=10, check=False)
                self.check_failure(result, message)


class NativeIntegerTests(IntegerPrograms, unittest.TestCase):
    def test_decimal_extremes_in_arguments_returns_and_output(self):
        declarations, statements, expected = [], [], []
        for t, (lo, hi) in self.bounds.items():
            declarations.append(f"""fn show_{t}(a b:{t})->{t} !{{io}} = {{
  write_num(a)
  write_byte(32)
  b
}}
""")
            for a, b in ((lo, hi), (hi, lo)):
                statements.append(f"print_num(show_{t}({a},{b}))")
                expected.append(f"{a} {b}\n")
        statements.append("print_num(stdout_bytes())")
        output = "".join(expected).encode()
        source = "".join(declarations) + "fn main()->Unit = {\n" + "\n".join(statements) + "\n}"
        self.assertEqual(self.run_program(source), output + f"{len(output)}\n".encode())

    def test_context_and_default_types(self):
        self.assertEqual(self.run_program("""
fn positive(x:usize)->usize = x
fn negative(x:i64)->i64 = x
fn small(x:i16)->i16 = x
fn first[T](a b:T)->T = a
fn difference()->i16 = 10-5*3
fn main()->Unit = {
  let n = 008
  let m = -0009
  print_num(positive(n))
  print_num(negative(m))
  let x = small(-7)
  let a = 2+x
  let b = -1+x*2
  let c = if true then -3 else x
  let d = first(4,x)
  let e = first(-5,x)
  print_num(small(a))
  print_num(small(b))
  print_num(small(c))
  print_num(small(d))
  print_num(small(e))
  print_num(difference())
  print_num(if -8<x && x<0 && -7==x && x!=-1 && 0>=x && x<=-7 then 1 else 0)
  print_num(2 + -7)
  print_num(-(2+7))
  print_num(-9223372036854775808)
  print_num(u64(00018446744073709551615))
}
"""), b"8\n-9\n-5\n-15\n-3\n4\n-5\n-5\n1\n-5\n-9\n-9223372036854775808\n18446744073709551615\n")

    def test_generic_record_fields_constrain_literals_in_either_order(self):
        declarations = """
type Row[T] = {value:T,count:usize}
type Duo[T] = {left:T,right:T}
type Pair[A,B] = {left:A,right:B}
fn get[T](r:Row[T])->T = r.value
fn pick[T](d:Duo[T])->T = d.left
fn left[A,B](p:Pair[A,B])->A = p.left
fn first[T](a b:T)->T = a
"""
        cases = []
        for value in ("get(Row(i16(2),3))", "pick(Duo(i16(2),3))",
                      "pick(Duo(2,i16(3)))", "left(Pair(i16(2),3))"):
            cases.extend([(f"1+{value}", 3), (f"{value}+1", 3),
                          (f"-1+{value}", 1), (f"{value} + -1", 1),
                          (f"first(-1,{value})", -1), (f"first({value},-1)", 2)])
        cases.extend([("first(Duo(1,2),Duo(i16(3),4)).left", 1),
                      ("first(Duo(i16(3),4),Duo(1,2)).left", 3)])
        self.check_values(cases, declarations)
        main = declarations + "fn main()->Unit = print_num("
        for expr in ("128+get(Row(i8(2),3))", "pick(Duo(i8(2),3))+128"):
            self.reject(main + expr + ")", message=RANGE, span="128")
        self.reject(main + "1+get(Row(i16(2),3,4)))", message="wrong number of constructor arguments")
        self.reject(main + "1+pick(Duo(i16(2),i32(3))))", message="type mismatch")

    def test_sibling_records_share_context_without_reordering_evaluation(self):
        prefix = """
type Pair[A,B] = {x:A,y:B}
fn first[T](a b:T)->T = a
fn second[T](a:T,b:T)->T = b
fn assert_widths(a:i16,b:i32)->Unit = {
 print_num(a)
 print_num(b)
}
fn mark16()->i16 = {
 write_byte(66)
 4
}
fn mark32()->i32 = {
 write_byte(65)
 -3
}
"""
        self.assertEqual(self.run_program(prefix + """
fn main()->Unit = {
 let p=first(Pair(1,mark32()),Pair(mark16(),2))
 assert_widths(p.x,p.y)
 let q=second(Pair(i16(1),2),Pair(3,i32(-4)))
 assert_widths(q.x,q.y)
 let r=if false then Pair(5,i32(6)) else Pair(i16(-7),8)
 assert_widths(r.x,r.y)
 let s=first(Pair(1,2),Pair(i16(3),4))
 print_num(s.x)
}
"""), b"AB1\n-3\n3\n-4\n-7\n8\n1\n")
        self.reject(prefix + "fn main()->Unit = print_num(first(Pair(128,1),Pair(i8(2),3)).x)",
                    message=RANGE, span="128")

    def test_bytes_keep_their_width(self):
        self.assertEqual(self.run_program("""
fn shift(x:u8)->u8 = x+1
fn main(in data:[u8])->Unit = {
  let a = data[0]+data[1]
  let b = 255-data[0]
  let c = data[0]*2
  let d = data[0]/data[1]
  let e = data[0]%7
  print_num(widen(a))
  print_num(widen(b))
  print_num(widen(c))
  print_num(widen(d))
  print_num(widen(e))
  write_byte(shift(data[0]))
  write_byte(narrow(widen(data[0])+2))
}
""", b"A\x03"), b"68\n190\n130\n21\n2\nBC")

    def test_records_generics_callbacks_and_mutation(self):
        self.assertEqual(self.run_program("""
type Reading = {offset:i16,total:u64}
type Option[T] = None | Some(T)
type Pair[A,B] = {left:A,right:B}
type Map = fn(i16)->i16 !{}
fn identity[T](x:T)->T = x
fn half(x:i16)->i16 !{} = x/2
fn update(mut n:i16,f:Map)->Unit !{state} = { n = f(n) }
fn item()->Option[Pair[i16,u64]] = Some(Pair(identity(-301),18446744073709551615))
fn signed()->Result[i32,Bytes] = Ok(-2147483648)
fn main()->Unit = {
  let mut r = Reading(-1,4294967296)
  match item() {
    Some(p) => {
      r = Reading(p.left,p.right)
      update(mut r.offset,half)
    },
    None => ()
  }
  print_num(r.offset)
  print_num(r.total)
  let mut xs = Vec[i16]()
  xs.push(-32768)
  xs.push(r.offset+1)
  print_num(identity[i16](xs[0]))
  print_num(xs.pop())
  match signed() { Ok(v) => print_num(v), Err(msg) => print_line(msg) }
}
"""), b"-150\n18446744073709551615\n-32768\n-149\n-2147483648\n")

    def test_imported_functions_use_the_same_conversion_rules(self):
        (self.work / "scale.slop").write_text("""
pub fn product(x:i16,y:u32)->i64 !{} = i64(x)*i64(y)
pub fn identity[T](x:T)->T !{} = x
""")
        entry = self.work / "main.slop"
        entry.write_text("""use scale.{product,identity}
fn main()->Unit !{io} = {
  print_num(product(identity(-2),4294967295))
  print_num(usize(identity[u32](42)))
}
""")
        self.assertEqual(self.run_program("", flags=("--file", entry)), b"-8589934590\n42\n")

    def test_arithmetic_and_truncation_towards_zero(self):
        cases = []
        for t, (lo, hi) in self.bounds.items():
            cases.extend([
                (f"{t}({hi - 1})+1", hi), (f"{t}({lo + 1})-1", lo),
                (f"{t}({hi})/3", hi // 3), (f"{t}({hi})%3", hi % 3),
                (f"2*{t}({hi // 2})", hi - 1),
            ])
            if lo < 0:
                cases.extend([
                    (f"-{t}({hi})", -hi), (f"{t}({lo})*1", lo), (f"{t}({lo})/1", lo),
                    (f"{t}({lo})%1", 0), (f"-2*{t}({hi // 2 + 1})", lo),
                    (f"{t}(-7)/3", -2), (f"{t}(-7)%3", -1), (f"{t}(7)/-3", -2),
                    (f"{t}(7)%-3", 1), (f"{t}(-7)/-3", 2), (f"{t}(-7)%-3", -1),
                ])
        self.check_values(cases)

    def test_arithmetic_traps_at_each_width(self):
        cases = []
        for t, (lo, hi) in self.bounds.items():
            cases.extend([
                (f"{t}({hi})+1", "addition overflow"),
                (f"{t}({lo})-1", "subtraction overflow" if lo else "subtraction underflow"),
                (f"{t}({hi})*2", "multiplication overflow"),
                (f"{t}(1)/0", "division by zero"), (f"{t}(1)%0", "remainder by zero"),
            ])
            if lo < 0:
                cases.extend([
                    (f"{t}({lo}) + -1", "addition overflow"),
                    (f"{t}({hi}) - -1", "subtraction overflow"),
                    (f"{t}({lo})*2", "multiplication overflow"),
                    (f"{t}({lo})*-1", "multiplication overflow"),
                    (f"-{t}({lo})", "negation overflow"),
                    (f"{t}({lo})/-1", "division overflow"),
                    (f"{t}({lo})%-1", "remainder overflow"),
                ])
        self.check_traps(cases)

    def test_checked_conversions_between_all_integer_types(self):
        declarations, valid, traps = [], [], []
        for src, (a, b) in self.bounds.items():
            for dst, (lo, hi) in self.bounds.items():
                # Check a typed variable at runtime, even if its caller passes a literal.
                name = f"convert_{src}_{dst}"
                declarations.append(f"fn {name}(x:{src})->{dst} !{{}} = {dst}(x)\n")
                for value in (max(lo, a), min(hi, b)):
                    valid.append((f"{name}({value})", value))
                for value in (lo - 1, hi + 1):
                    if a <= value <= b:
                        traps.append((f"{name}({value})", "integer conversion out of range"))
        self.check_values(valid, "".join(declarations))
        self.check_traps(traps, "".join(declarations))

    def test_out_of_range_literals_fail_before_emitting_c(self):
        for t, (lo, hi) in self.bounds.items():
            for value in (lo - 1, hi + 1):
                with self.subTest(t=t, value=value):
                    self.reject(MAIN + f"fn bad()->{t} = {value}", message=RANGE)
                    self.reject(f"fn main()->Unit = print_num({t}({value}))", message=RANGE)
        for literal in ("9" * 1024, str(self.bounds["usize"][1] + 1), "-9223372036854775809"):
            with self.subTest(literal=literal):
                self.reject(f"fn main()->Unit = print_num({literal})", message=RANGE)
        for body in (
            "fn f()->i8 = 127+128",
            "fn f(x:i8)->Bool = 128>x",
            "type Cell = {n:i16}\nfn f()->Cell = Cell(-32769)",
            "type Box[T] = {n:T}\nfn f()->Box[u32] = Box(4294967296)",
            "fn id[T](v:T)->T = v\nfn f()->i32 = id(2147483648)",
            "fn f()->Unit = { let mut xs=Vec[i8]()\nxs.push(-129) }",
        ):
            with self.subTest(body=body):
                self.reject(MAIN + body, message=RANGE)
        self.reject("// 🐉\n" + MAIN + "fn f()->u64 = 18446744073709551616",
                    message=RANGE, span="18446744073709551616")

    def test_integer_types_remain_distinct_even_at_the_same_width(self):
        for src in self.bounds:
            for dst in self.bounds:
                if src != dst:
                    with self.subTest(src=src, dst=dst):
                        issue = self.reject(MAIN + f"fn bad(x:{src})->{dst} = x",
                                            message="type mismatch", span="x")
                        self.assertEqual((issue["code"], issue["expected"], issue["actual"]),
                                         ("type_mismatch", dst, src))
        source = MAIN + "fn take(n:i32)->i32 = n\nfn bad(x:u32)->i32 = take(x)"
        issue = self.reject(source, message="type mismatch", span="x")
        self.assertEqual((issue["code"], issue["expected"], issue["actual"],
                          issue["callee"], issue["argument"]),
                         ("argument_type", "i32", "u32", "take", 1))
        for op in ("+", "-", "*", "/", "%", "==", "!=", "<", ">", "<=", ">="):
            with self.subTest(op=op):
                result = "i16" if op in "+-*/%" else "Bool"
                self.reject(MAIN + f"fn bad(x:i16,y:u16)->{result} = x{op}y",
                            message="type mismatch")

    def test_no_implicit_conversions_in_calls_fields_or_assignments(self):
        for body in (
            "fn f(x:i16,y:i32)->i32 = if true then x else y",
            "fn f(x:i8)->i64 = x+1",
            "fn f(x:u8)->usize = x+1",
            "fn f(x:u32)->u32 = -x",
            "fn f(x:i16)->Unit = { let mut y=i32(0)\ny=x }",
            "type Cell = {n:u32}\nfn f(x:usize)->Cell = Cell(x)",
            "fn id[T](x:T)->T = x\nfn f(x:i8)->i32 = id[i32](x)",
            "fn f(x:u32,s:Bytes)->u8 = s[x]",
            "fn f(x:i32)->Unit = { for i in 0..x { print_num(i) } }",
            "fn f(x:i8)->usize = widen(x)",
            "fn f(x:i32)->Bytes = number_text(x)",
            "fn f()->i8 = i8(true)",
            'fn f()->u16 = u16("1")',
            "fn f()->i32 = i32()",
            "fn f()->u8 = u8(1,2)",
            "fn f()->Unit = print_num(false)",
            "fn f()->Unit = write_num(1.0)",
        ):
            with self.subTest(body=body):
                self.reject(MAIN + body)
        for function in ("print_num", "write_num"):
            self.reject(f"fn main()->Unit !{{}} = {function}(i8(-1))",
                        message="missing effect io. Write !{io} after the result type of main instead of !{}")

    def test_evaluation_order_and_float_arithmetic(self):
        self.assertEqual(self.run_program("""
fn tick(x:i32)->i32 !{io} = {
  print_num(x)
  x
}
fn main()->Unit = {
  print_num(i8(tick(-7))/i8(tick(3)))
  print_num(-tick(-4))
  print_line(real_text(-7.0/2.0))
  print_line(real_text(-0.0))
  print_num(-7/2)
}
"""), b"-7\n3\n-2\n-4\n4\n-3.5\n-0\n-3\n")
        for body in (
            "fn f()->f64 = -1", "fn f()->f64 = -1.0+1", "fn f()->i8 = i8(1.0)",
            "fn f()->f64 = 1.0%2.0", "fn f(x:i32)->Bool = x<1.0",
            "fn f(x:u64)->f64 = real(x)", "fn f(x:f64)->usize = usize(x)",
        ):
            with self.subTest(body=body):
                self.reject(MAIN + body)

    def test_wasi_word_limits_do_not_restrict_fixed_width_types(self):
        for t, (lo, hi) in limits(32).items():
            with self.subTest(t=t):
                source = MAIN + f"fn first()->{t} = {lo}\nfn last()->{t} = {hi}"
                self.generated(source, *WASI)
                for value in (lo - 1, hi + 1):
                    self.reject(MAIN + f"fn bad()->{t} = {value}", *WASI, message=RANGE)
        self.reject("fn main()->Unit = print_num(4294967296)", *WASI, message=RANGE)

    @unittest.skipUnless(shutil.which(ZIG) and shutil.which("node"), "requires Zig and Node")
    def test_wasi_execution_preserves_all_64_bits(self):
        code = self.generated("""
fn main()->Unit = {
  let high = u64(18446744073709551615)
  let low = i64(-9223372036854775808)
  if argc()>0 then {
    if arg(0)=="usize" then { return print_num(usize(high)) } else ()
    return print_num(isize(low))
  } else ()
  print_num(high)
  print_num(high/3)
  print_num(low)
  print_num(low+1)
  print_num(usize(high/4294967297))
  print_num(isize(low/4294967296))
}
""", *WASI)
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
        run = subprocess.run(command, cwd=self.work, capture_output=True, timeout=15, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        self.assertEqual(run.stdout, b"18446744073709551615\n6148914691236517205\n"
                                     b"-9223372036854775808\n-9223372036854775807\n"
                                     b"4294967295\n-2147483648\n")
        for t in ("usize", "isize"):
            with self.subTest(t=t):
                run = subprocess.run([*command, t], cwd=self.work, capture_output=True, timeout=15, check=False)
                self.check_failure(run, "integer conversion out of range")


if __name__ == "__main__":
    unittest.main()
