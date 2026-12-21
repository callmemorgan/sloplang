"""Compare every explicit integer operation with unbounded arithmetic."""

import itertools
from math import isqrt
import random
import unittest

from bootstrap.test_integers import IntegerPrograms, MAIN, RANGE, ROOT, WASI


MARKER = "type Overflow = Overflow\n"
ORDER = """type Overflow = Overflow
fn mark(n:i8)->i8 !{io} = {
 print_num(n)
 n
}
fn total(x:i8)->Result[i8,Overflow] = {
 let mut taken=Vec[i8]()
 taken.push(x)
 let a:i8=(mark(x)+?mark(1))?
 Ok(mark(2)+%((a*?mark(3))?))
}
fn show(x:i8)->Unit = match total(x) {
 Ok(n)=>print_num(n),
 Err(e)=>if e==Overflow then print_line("overflow") else print_line("wrong tag")
}
fn main()->Unit = {
 show(127)
 show(99)
 show(2)
 print_num(i8(-128)-%1)
 print_num(i16(-32768)*|-1)
 print_num(u16(65535)*%65535)
 print_num(i64(-9223372036854775808)*%-1)
 print_num(u64(18446744073709551615)+|1)
}
"""
ORDER_OUTPUT = b"127\n1\noverflow\n99\n1\n2\n3\noverflow\n2\n1\n2\n3\n11\n127\n32767\n1\n-9223372036854775808\n18446744073709551615\n"

# Each body can be the first to discover a distinct Result layout. Changing
# the first one must also update calls from the untouched second body.
CACHE = b"""type Overflow = Overflow
fn left()->Unit = match u32(3)+?4 { Ok(n)=>print_num(n), Err(e)=>print_num(0) }
fn right()->Unit = match u8(250)+?5 { Ok(n)=>print_num(n), Err(e)=>print_num(0) }
fn main()->Unit = {
 left()
 right()
}
"""


def operands(lo, hi):
    if hi - lo == 255:
        return range(lo, hi + 1)
    root = isqrt(hi)
    values = {lo, lo + 1, lo // 2, -2, -1, 0, 1, 2, hi // 2, hi - 1, hi}
    for n in (root - 1, root, root + 1):
        values.update((n, -n))
    r = random.Random(313)
    values.update(r.randint(lo, hi) for _ in range(10))
    return sorted(n for n in values if lo <= n <= hi)


def program(ty, values):
    expressions = []
    for op in "+-*":
        expressions.extend((
            f'match a{op}?b {{ Ok(n)=>write_num(n), Err(e)=>if e==Overflow then write_byte(69) else write_byte(88) }}',
            "write_byte(32)",
            f"write_num(a{op}%b)",
            "write_byte(32)",
            f"write_num(a{op}|b)",
            "write_byte(32)" if op != "*" else "write_byte(10)",
        ))
    body = "\n  ".join(expressions)
    setup = "\n  ".join(f"xs.push({n})" for n in values)
    return f"""fn pair_{ty}(a b:{ty})->Unit = {{
  {body}
}}
fn sweep_{ty}()->Unit = {{
  let mut xs=Vec[{ty}]()
  {setup}
  for i in 0..xs.len {{
    for j in 0..xs.len {{ pair_{ty}(xs[i],xs[j]) }}
  }}
}}
"""


def expected(a, b, lo, hi):
    row = []
    for value in (a + b, a - b, a * b):
        row.append(str(value) if lo <= value <= hi else "E")
        row.append(str(lo + (value - lo) % (hi - lo + 1)))
        row.append(str(max(lo, min(hi, value))))
    return " ".join(row).encode()


class IntegerModes(IntegerPrograms, unittest.TestCase):
    def test_all_pairs_for_bytes_and_boundaries_for_wider_types(self):
        cases = {ty: operands(*bounds) for ty, bounds in self.bounds.items()}
        source = MARKER + "".join(program(*item) for item in cases.items())
        source += "fn main()->Unit = {\n" + "".join(f"sweep_{ty}()\n" for ty in cases) + "}\n"
        lines = iter(self.run_program(source).splitlines())
        for ty, values in cases.items():
            for a, b in itertools.product(values, repeat=2):
                self.assertEqual(next(lines, None), expected(a, b, *self.bounds[ty]), (ty, a, b))
        self.assertIsNone(next(lines, None))

    def test_local_propagation_order_and_cleanup(self):
        self.assertEqual(self.run_program(ORDER), ORDER_OUTPUT)

    def test_result_inference_propagation_and_precedence(self):
        source = MARKER + """
fn pick[T](x:T)->T = x
fn small_sum()->Result[u8,Overflow] = Ok((253+?2)?)
fn wide_sum()->Result[i64,Overflow] = -9223372036854775808-?1
fn use_it(x:u8)->Result[u8,Overflow] = x+?1
fn main()->Unit = {
  let fallible=pick(u16(65535)+?1)
  match fallible { Ok(n)=>print_num(n), Err(e)=>print_line("overflow") }
  match small_sum() { Ok(n)=>print_num(n), Err(e)=>print_line("bad") }
  match wide_sum() { Ok(n)=>print_num(n), Err(e)=>print_line("underflow") }
  let small:Result[i8,Overflow]=1+?-128
  match small { Ok(n)=>print_num(n), Err(e)=>print_line("bad") }
  match use_it(2) { Ok(n)=>print_num(n), Err(e)=>print_line("bad") }
  print_num(1+%u8(255)*%2)
  print_num(i16(10)-|3-|2)
  print_num(-4+|-3)
  print_num((1+%2)*|3)
  let a=if true then Ok(42) else 1+?u16(9)
  match a { Ok(n)=>print_num(n), Err(e)=>print_line("bad") }
}
"""
        self.assertEqual(self.run_program(source), b"overflow\n255\nunderflow\n-127\n3\n255\n5\n-7\n9\n42\n")

    def test_marker_and_type_errors(self):
        for decl in ("", "type Overflow = {row:usize}\n", "type Overflow = Bad\n",
                     "type Overflow = Overflow(u8)\n", "type Overflow = Overflow | Another\n",
                     "type Overflow[T] = Overflow\n", "type Another = Overflow\n"):
            with self.subTest(decl=decl):
                issue = self.reject(decl + "fn main()->Unit = { let x=1+?2 }", span="+?")
                self.assertEqual(issue["code"], "overflow_type")
        for expr in ("1.0+?2.0", "1.0-|3.0", "4.0*%5.0", "true+?false", '"a"*|"b"'):
            self.reject(MARKER + "fn main()->Unit = { let x=" + expr + " }",
                        message="explicit arithmetic modes require integers")
        for op in ("+?", "-?", "*?", "+%", "-%", "*%", "+|", "-|", "*|"):
            self.reject(MARKER + f"fn main()->Unit = {{ let x=u8(1){op}i8(2) }}", message="type mismatch")
        for expr in ("u8(3)+?256", "256*|u8(1)", "u8(1)-%256"):
            self.reject(MARKER + "fn main()->Unit = { let x=" + expr + " }", message=RANGE)
        self.reject(MARKER + "fn bad()->Result[u8,u32] = 1+?2\n" + MAIN, message="type mismatch")
        self.reject(MARKER + "fn bad()->Result[u8,u32] = Ok((1+?2)?)\n" + MAIN,
                    message="? cannot change the error type")
        self.reject(MARKER + "fn bad()->u32 = 1+?2\n" + MAIN, message="type mismatch")
        self.reject("fn bad()->u8 = (1+%2)?\n" + MAIN, message="? requires a Result return type")
        self.reject(MARKER + "fn small()->Result[usize,Overflow] = 1+?4294967296\n" + MAIN,
                    *WASI, message=RANGE)

    def test_markers_in_distinct_modules_keep_their_identity(self):
        (self.work / "math.slop").write_text("""pub type Overflow = Overflow
pub fn bigger(x:u16)->Result[u16,Overflow] = x+?1
""")
        path = self.work / "main.slop"
        flags = ("--file", path)
        source = """use math.{bigger,Overflow}
fn grow(x:u16)->Result[u16,Overflow] = (bigger(x)?)*?2
fn main()->Unit = match grow(32767) { Ok(n)=>print_num(n), Err(e)=>print_line("overflow") }
"""
        path.write_text(source)
        self.assertEqual(self.run_program("", flags=flags), b"overflow\n")
        for other in ("type Overflow = Overflow", "use std.arithmetic.{Overflow}"):
            path.write_text(source.replace("bigger,Overflow}", "bigger}\n" + other))
            self.reject("", *flags, "--std-root", ROOT / "std", message="? cannot change the error type")

    def test_standard_marker_in_nested_lambdas_returns_original_index(self):
        output = self.run_program("", flags=("--file", ROOT / "examples/sum_even.slop",
                                            "--std-root", ROOT / "std"))
        self.assertEqual(output, b"6\noverflow at row 3\n")


if __name__ == "__main__":
    unittest.main()
