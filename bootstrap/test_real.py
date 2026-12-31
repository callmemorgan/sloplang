"""Check selected binary64 examples through both ordinary Slop compilers."""

import math
import os
import random
import shlex
import shutil
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch

from bootstrap.program_test import PYTHON_COMPILER, Programs, STRICT, build_c
from bootstrap.test_compiler import SCANNER


MAIN = "fn main()->Unit = ()\n"
SHOW = "fn show(x:f64)->Unit !{io,alloc} = print_line(real_text(x))\n"
WORDS = """
fn words_of(x:f64)->Unit !{io} = {
  print_num(real_lo(x))
  print_num(real_hi(x))
}
"""
FROM_BITS = """
fn input()->f64 !{args} = real_bits(parse_num(arg(0)),parse_num(arg(1)))
"""
# The exact product of these two is 1-2**-60, which rounds to one.
FACTORS = repr(1 + 2**-30), repr(1 - 2**-30)
SEPARATE = SHOW + """
fn main()->Unit !{io,alloc,args} = {
  let x = parse_real(arg(0))
  let y = parse_real(arg(1))
  show(real(1)-x*y)
  show(-real(1)+x*y)
  let a = %s
  let b = %s
  show(1.0-a*b)
}
""" % FACTORS
ZIG = shutil.which(os.environ.get("ZIG", "zig"))


def words(value):
    """Split the binary64 encoding into the specified low, high word order."""
    return struct.unpack("<II", struct.pack("<d", value))


def significant(text):
    """Ignore placement of the decimal point and the spelling of the exponent."""
    mantissa = text.partition("e")[0].lstrip("-").replace(".", "")
    return len(mantissa.strip("0"))


class RealChecks(Programs):
    def build(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        build_c(self.exe, result.stdout, *STRICT)

    def invoke(self, *args, data=b"", error=None):
        result = subprocess.run([self.exe, *map(str, args)], cwd=self.work, input=data,
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        if error:
            self.assertEqual(result.stdout, b"")
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.stderr, b"")
        return result.stdout

    def test_matching_arithmetic_precedence_and_left_to_right_evaluation(self):
        self.build(SHOW + """
fn trace(n:usize)->f64 = {
  print_num(n)
  real(n)
}
fn main()->Unit !{io,alloc} = {
  let x = parse_real("1.25")
  let y = real(3)
  show(x+y*real(2))
  show(-(x+y)/(y-real(1)))
  show(-x - -y)
  show(-(-x))
  show(real_pow(real(2),-real(3)))
  show(real_rem(-real(7),real(4)))
  show(real_rem(real(7),-real(4)))
  show(real_rem(-real(8),real(4)))
  show(trace(6)/trace(2))
  print_num(real_uint(real(4294967295)))
  print_num(7/2)
  print_num(7%2)
}
""")
        self.assertEqual(self.invoke(), b"7.25\n-2.125\n1.75\n1.25\n0.125\n-3\n3\n-0\n"
                                        b"6\n2\n3\n4294967295\n3\n1\n")

    def test_a_multiply_and_an_add_round_separately(self):
        self.build(SEPARATE)
        self.assertEqual(self.invoke(*FACTORS), b"0\n0\n0\n")

    def test_comparisons_special_values_and_signed_zero(self):
        self.build(SHOW + """
fn flag(ok:Bool)->Unit = write_byte(if ok then 49 else 48)
fn compare(x y:f64)->Unit = {
  flag(x==y)
  flag(x!=y)
  flag(x<y)
  flag(x<=y)
  flag(x>y)
  flag(x>=y)
  write_byte(10)
}
fn main()->Unit = {
  let zero = real(0)
  let inf = real_bits(0,2146435072)
  let nan = real_bits(1,2146959360)
  compare(-real(2),real(3))
  compare(inf,real(3))
  compare(zero,-zero)
  compare(nan,nan)
  compare(zero,nan)
  compare(nan,zero)
  flag(real_finite(-zero))
  flag(real_finite(inf))
  flag(real_finite(-inf))
  flag(real_finite(nan))
  write_byte(10)
  show(zero)
  show(-zero)
  show(inf)
  show(-inf)
  show(nan)
}
""")
        self.assertEqual(self.invoke(), b"011100\n010011\n100101\n010000\n010000\n010000\n"
                                        b"1000\n0\n-0\ninf\n-inf\nnan\n")

    def test_finite_bits_and_short_decimal_round_trips(self):
        self.build(FROM_BITS + WORDS + """
fn main()->Unit = {
  let x = input()
  words_of(x)
  let text = real_text(x)
  print_line(text)
  print_num(real_end(text))
  words_of(parse_real(text))
}
""")
        # Fixed notation wins ties on these examples. Otherwise a compact
        # exponent can save digits without changing the value.
        selected = {
            0.01: "0.01", 0.003: "3e-3", 100.0: "100", 1000.0: "1e3",
            # At 16 digits the two decimals are equally near. Only the upper
            # candidate rounds back to this exact power of two.
            2.0**-24: "5.960464477539063e-8",
        }
        for value in (
            *selected, 0.0, -0.0, 0.1, -0.125, 0.1 + 0.2, math.pi, 1e-25, 1e25,
            math.nextafter(1.0, 0.0), math.nextafter(1.0, 2.0),
            float.fromhex("0x1.23456789abcdep-7"), float(2**53 + 2),
            math.ulp(0.0), -math.ulp(0.0), sys.float_info.min,
            math.nextafter(sys.float_info.min, 0.0), sys.float_info.max,
        ):
            with self.subTest(value=value):
                pair = words(value)
                lo, hi, text, end, back_lo, back_hi = self.invoke(*pair).decode().splitlines()
                self.assertEqual((int(lo), int(hi)), pair)
                self.assertEqual((int(back_lo), int(back_hi)), pair)
                self.assertEqual(words(float(text)), pair)
                self.assertEqual(int(end), len(text))
                self.assertRegex(text, r"^-?[0-9]+(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?$")
                self.assertEqual(significant(text), significant(repr(value)))
                if value in selected:
                    self.assertEqual(text, selected[value])

    def test_truncate_and_check_the_target_unsigned_range(self):
        self.build(FROM_BITS + WORDS + """
fn main()->Unit = {
  if argc()==0 then { return print_num(usize_max()) } else ()
  let x = input()
  if argc()==3 then { return print_num(real_uint(x)) } else ()
  print_line(if real_fits(x) then "yes" else "no")
  words_of(real_trunc(x))
}
""")
        # The executable can target a different word size from Python.
        limit = int(self.invoke()) + 1
        self.assertIn(limit, (2**32, 2**64))
        for x in (0.0, -0.0, -math.ulp(0.0), -0.75, 0.75, 3.9, -3.9,
                  float(2**32 - 1), math.nextafter(2**32, 0.0), float(2**32),
                  math.nextafter(2**64, 0.0), float(2**64), sys.float_info.max,
                  math.inf, -math.inf, math.nan):
            with self.subTest(x=x, limit=limit):
                fits = math.isfinite(x) and 0 <= x < limit
                answer, lo, hi = self.invoke(*words(x)).splitlines()
                self.assertEqual(answer, b"yes" if fits else b"no")
                if math.isfinite(x):
                    self.assertEqual((int(lo), int(hi)), words(math.modf(x)[1]))
                if fits:
                    self.assertEqual(int(self.invoke(*words(x), "convert")), math.trunc(x))
                else:
                    self.invoke(*words(x), "convert", error=b"real conversion out of range")

    def test_decimal_prefix_ends_and_values(self):
        self.build(WORDS + """
fn main(in raw:[u8])->Unit !{alloc,io} = {
  print_num(real_end(raw))
  words_of(parse_real(raw))
}
""")
        # Spell out where the numeric prefix ends. One long decimal is exactly
        # halfway between 1 and its next larger neighbor, the other just above.
        half = b"1.00000000000000011102230246251565404236316680908203125" + b"0"*900
        for prefix, suffix in (
            (b"", b""), (b"", b" \t"), (b"", b"+"), (b"", b"-."),
            (b"", b" .e7"), (b"", b"inf"), (b"", b"-nan"), (b"", b"\xff1"),
            (b"\t\n\v\f\r +1.25E-2", b"!"), (b"-.5", b"xyz"), (b"1.", b".2"),
            (b"0", b"x1.fp4"), (b"2", b"e"), (b"-12", b"E-"), (b"3.", b"e+!"),
            (b"3.e+2", b" "), (b" .50e01", b"\x00.1"), (b"007", b"_123"),
            (b"-0.0", b"-"), (b"1e9999", b"tail"), (b"-1E9999", b""),
            (b"-1e-9999", b"!"), (b"5e-324", b""), (b"1.7976931348623157e308", b"!"),
            (half, b"!"), (half + b"1", b"!"), (b"-." + b"0"*1000 + b"25e1000", b"e"),
            (b"1e" + b"9"*900, b"!"), (b"-1e-" + b"9"*900, b"!"),
        ):
            with self.subTest(prefix=prefix, suffix=suffix):
                end, lo, hi = map(int, self.invoke(data=prefix + suffix).splitlines())
                self.assertEqual(end, len(prefix))
                self.assertEqual((lo, hi), words(float(prefix) if prefix else 0.0))

    def test_short_decimal_scanner_matches_signed_and_prefixed_fallback(self):
        # An embedded suffix takes the slow path. Check the exact encoding,
        # including signed zero and the transition after 15 digits.
        self.build(WORDS + """
fn main(in rows:[u8])->Unit !{io,alloc} = {
  let mut start = 0
  for i in 0..rows.len {
    if rows[i]==10 then {
      let token = rows[start..i]
      print_num(real_end(token))
      words_of(parse_real(token))
      start = i+1
    } else ()
  }
}
""")
        rng = random.Random(15429)
        tokens = []
        for width in range(1, 18):
            for point in range(width + 1):
                for sign in ("", "-", "+"):
                    for digits in ("0" * width, "9" * width, str(rng.randrange(10**width)).zfill(width)):
                        tokens.append(sign + digits[:point] + "." + digits[point:])
        raw = "".join(s + "\n" + s + "ms\n" for s in tokens).encode("ascii")
        results = list(map(int, self.invoke(data=raw).splitlines()))
        self.assertEqual(len(results), 6 * len(tokens))
        for i, text in enumerate(tokens):
            expected = [len(text), *words(float(text))]
            self.assertEqual(results[6*i:6*i+6], expected * 2, text)

    def test_printf_style_modes_precision_and_invalid_formats(self):
        self.build("""
fn main()->Unit !{io,args,alloc} =
  print_bytes(real_format(parse_real(arg(0)),arg(1),parse_num(arg(2))))
""")
        for value, mode, digits, expected in (
            ("-0", "f", 0, b"-0"), ("12.5", "f", 2, b"12.50"), ("12.5", "F", 1, b"12.5"),
            ("12.5", "e", 2, b"1.25e+01"), ("12.5", "E", 2, b"1.25E+01"),
            ("12345", "g", 3, b"1.23e+04"), ("12345", "G", 3, b"1.23E+04"),
            ("12.5", "g", 0, b"1e+01"), ("1", "f", 1024, b"1." + b"0"*1024),
            ("1e999", "f", 2, b"inf"), ("-1e999", "G", 2, b"-INF"),
        ):
            with self.subTest(mode=mode, digits=digits):
                self.assertEqual(self.invoke(value, mode, digits), expected)
        for mode in ("", "ff", "%g", "d"):
            with self.subTest(mode=mode):
                self.invoke("1", mode, 2, error=b"invalid real format")
        self.invoke("1", "f", 1025, error=b"real precision exceeds 1024")

    def test_zero_divisors_and_word_limits_are_checked(self):
        self.build(SHOW + """
fn main()->Unit = {
  if argc()==0 then { return print_num(usize_max()) } else ()
  if arg(0)=="bits" then {
    let x = real_bits(parse_num(arg(1)),parse_num(arg(2)))
    if !real_finite(x) then { return show(x) } else ()
    print_num(real_lo(x))
    return print_num(real_hi(x))
  } else ()
  let divisor = parse_real(arg(1))
  if arg(0)=="div" then show(real(1)/divisor) else show(real_rem(real(1),divisor))
}
""")
        for operation, error in (("div", b"division by zero"), ("rem", b"remainder by zero")):
            for divisor in ("0", "-0"):
                with self.subTest(operation=operation, divisor=divisor):
                    self.invoke(operation, divisor, error=error)
        top = 2**32 - 1
        self.assertEqual(self.invoke("bits", top, 0), b"4294967295\n0\n")
        self.assertEqual(self.invoke("bits", top, top), b"nan\n")
        if int(self.invoke()) > top:
            self.invoke("bits", top + 1, 0, error=b"real word exceeds 32 bits")
            self.invoke("bits", 0, top + 1, error=b"real word exceeds 32 bits")

    def test_callback_reborrows_and_owned_input_survive_early_exits(self):
        self.build(SHOW + """
type Point = {x:f64,y:f64}
type Signal = Gain(f64) | Reverse
type Map = fn(f64)->f64 !{}
fn twice(x:f64)->f64 !{} = x+x
fn update(mut x y:f64,f:Map,signal:Signal)->Unit !{state} = match signal {
  Gain(k) => { x = f(x*k)
               return () },
  Reverse => { y = -y }
}
fn change(mut p:Point,f:Map)->Unit !{state} = {
  update(mut p.x,mut p.y,f,Gain(real(2)))
  update(mut p.x,mut p.y,f,Reverse)
}
fn read_value(raw:Bytes)->Result[f64,Bytes] !{} =
  if real_end(raw)==raw.len && raw.len>0 then Ok(parse_real(raw)) else Err("invalid")
fn run(s:Bytes)->Result[f64,Bytes] = {
  let mut b = byte_vec()
  vec_extend(mut b,s)
  let view = vec_view(b)
  let mut p = Point(read_value(view_bytes(view))?,real(2))
  change(mut p,twice)
  Ok(p.x+p.y)
}
fn main()->Unit !{io,alloc,state,args} = match run(arg(0)) {
  Ok(x) => show(x), Err(e) => print_line(e)
}
""")
        self.assertEqual(self.invoke("1.25"), b"3\n")
        self.assertEqual(self.invoke("1.25x"), b"invalid\n")

    def test_imported_f64_visitor_accepts_pure_helpers(self):
        (self.work / "prices.slop").write_text("""
pub fn cents(scale:f64,path data:Bytes)->usize !{} = {
  let total = scale*parse_real(data)
  if real_fits(total) then real_uint(total) else 0
}
""")
        entry = self.work / "main.slop"
        entry.write_text("""use prices.{cents}
fn main()->Unit !{io,fs,parallel,alloc} =
  print_num(sum_files("data",0,2,real(100),cents))
""")
        directory = self.work / "data"
        directory.mkdir()
        for name, price in (("a", "1.25"), ("b", "2.50"), ("c", "-1.00")):
            (directory / name).write_text(price)
        self.build("", "--file", entry)
        self.assertEqual(self.invoke(), b"375\n")

    def test_literals_round_once_and_do_not_parse_at_runtime(self):
        # Include both sides of a rounding boundary and the end of the
        # binary64 subnormal range. Integer literals retain their own type.
        half = "1.00000000000000011102230246251565404236316680908203125"
        values = ["0.0", "-0.0", "0e0", "01.25", "0.1", "1.2e-002", "1E+20", "-2e-324",
                  "4.9406564584124654e-324", "2.2250738585072014e-308", "1.7976931348623157e308",
                  "9007199254740993.0", half, half + "0" * 1000 + "1", "1e-9999999999999"]
        body = "\n".join(f"words_of({text})" for text in values)
        source = WORDS + "fn main()->Unit = {\n" + body + "\nwords_of(3.75e2/2.5)\n}\n"
        self.build(source)
        compiled = self.compile(source)
        self.assertNotIn(b"sl_parse_real(", compiled.stdout)
        expected = [n for value in [*map(float, values), 150.0] for n in words(value)]
        self.assertEqual(list(map(int, self.invoke().split())), expected)
        for text in ("1.8e309", "1e9999999999999"):
            self.reject(MAIN + f"fn huge()->f64 = {text}", reason=b"floating literal out of range")
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = { let value = 1.25 }", "--compiler")

    def test_implicit_conversions_and_wrong_operators_are_rejected(self):
        for result, value in (
            ("f64", "1"), ("usize", "1.25"), ("f64", "1.25+1"), ("f64", "real(1)+1"), ("f64", "1-real(1)"),
            ("f64", "narrow(2)*real(3)"), ("f64", "real(2)/true"), ("f64", "real(1)%real(2)"),
            ("f64", "real(real(1))"), ("f64", "real_bits(0,real(2))"), ("f64", "parse_real(1)"),
            ("Bool", "real(1)==1"), ("Bool", "1<real(2)"), ("Bool", "real(0)&&true"),
            ("Bool", "!real(1)"), ("usize", "-1"), ("usize", "real(1)"), ("usize", "real_uint(1)"),
            ("Bytes", 'real_format(real(1),"f",real(2))'),
        ):
            with self.subTest(value=value):
                self.reject(MAIN + f"fn bad()->{result} = {value}\n")
        self.reject("fn main()->Unit = print_num(real(1))")
        self.reject("fn main()->Unit = { let mut n = real(1)\n n = 2 }")
        self.reject("fn main()->Unit = { for i in real(0)..real(3) { print_num(i) } }")
        self.reject("fn set(mut n:f64,x:f64)->Unit = { n = x }\n"
                    "fn main()->Unit = { let mut n = real(1)\n set(mut n,n) }",
                    reason=b"overlapping access")
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = ()\n"
                    "fn bad(x:f64)->f64 = x", "--compiler")

    def test_effect_boundaries(self):
        self.build("""
fn compute(n:usize)->Bool !{} = {
  let x = real_bits(real_lo(real(n)),real_hi(real(n)))
  let y = real_rem(real_pow(x,real(2)),real(3))
  real_finite(y) && real_fits(y) && real_uint(real_trunc(y))==real_end("0")
}
fn main()->usize !{} = if compute(2) then 0 else 1
""")
        self.assertEqual(self.invoke(), b"")
        for text in ("real_text(x)", 'real_format(x,"f",2)'):
            with self.subTest(text=text):
                self.reject(MAIN + f"fn bad(x:f64)->Bytes !{{}} = {text}", reason=b"missing effect")


class NativeRealTests(RealChecks, unittest.TestCase):
    @unittest.skipUnless(ZIG and shutil.which("qemu-riscv64"), "needs Zig and QEMU for RISC-V")
    def test_a_processor_that_can_multiply_and_add_in_one_step(self):
        # Clang uses such an instruction unless told not to.
        compiler = shlex.join([ZIG, "cc", "-target", "riscv64-linux-musl", "-static"])
        with patch.dict(os.environ, CC=compiler, ZIG_LOCAL_CACHE_DIR=str(self.work)):
            build_c(self.exe, self.generated(SEPARATE), *STRICT, timeout=120)
        run = subprocess.run(["qemu-riscv64", self.exe, *FACTORS], capture_output=True, timeout=60)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"0\n0\n0\n", b""))


class PythonRealTests(RealChecks, unittest.TestCase):
    compiler = PYTHON_COMPILER


if __name__ == "__main__":
    unittest.main()
