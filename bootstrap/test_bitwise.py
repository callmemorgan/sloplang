"""Compare bitwise operators with Python integers on every width."""

import itertools
import subprocess
import unittest

from bootstrap.test_compiler import SCANNER, build_native
from bootstrap.test_integer_modes import operands
from bootstrap.test_integers import IntegerPrograms, MAIN, RANGE, WASI


def program(ty, values, width):
    setup = "\n  ".join(f"xs.push({n})" for n in values)
    return f"""fn pair_{ty}(a b:{ty})->Unit = {{
  write_num(a&b)
  write_byte(32)
  write_num(a|b)
  write_byte(32)
  print_num(a^b)
}}
fn shifts_{ty}(a:{ty})->Unit = {{
  write_num(~a)
  for n in 0..{width} {{
    write_byte(32)
    write_num(a<<n)
    write_byte(32)
    write_num(a>>n)
  }}
  write_byte(10)
}}
fn sweep_{ty}()->Unit = {{
  let mut xs=Vec[{ty}]()
  {setup}
  for i in 0..xs.len {{
    shifts_{ty}(xs[i])
    for j in 0..xs.len {{ pair_{ty}(xs[i],xs[j]) }}
  }}
}}
"""


class Bitwise(IntegerPrograms, unittest.TestCase):
    def test_all_pairs_for_bytes_and_boundaries_for_wider_types(self):
        cases = {ty: operands(*bounds) for ty, bounds in self.bounds.items()}
        widths = {ty: (hi - lo + 1).bit_length() - 1 for ty, (lo, hi) in self.bounds.items()}
        source = "".join(program(ty, xs, widths[ty]) for ty, xs in cases.items())
        source += "fn main()->Unit = {\n" + "".join(f"sweep_{ty}()\n" for ty in cases) + "}\n"
        lines = iter(self.run_program(source).splitlines())
        for ty, values in cases.items():
            lo, hi = self.bounds[ty]
            wrap = lambda n: lo + (n - lo) % (hi - lo + 1)
            for a in values:
                row = [wrap(~a)]
                for n in range(widths[ty]):
                    row += [wrap(a << n), a >> n]
                self.assertEqual(next(lines, None), " ".join(map(str, row)).encode(), (ty, a))
                for b in values:
                    expected = f"{a & b} {a | b} {a ^ b}".encode()
                    self.assertEqual(next(lines, None), expected, (ty, a, b))
        self.assertIsNone(next(lines, None))

    def test_precedence_matches_python(self):
        ops = ("&", "<<", ">>", "|", "^", "+", "-", "*", "/")
        cases = [(f"i32(1000){a}3{b}2", eval(f"1000{a}3{b}2".replace("/", "//")))
                 for a, b in itertools.product(ops, repeat=2)]
        self.check_values(cases)
        for op, test in itertools.product(ops[:5], ("==", "!=", "<", ">")):
            truth = eval(f"(6{op}2){test}2")
            self.check_values([(f"if u32(6){op}2{test}2 then 1 else 0", int(truth))])
        self.assertEqual(self.run_program("""fn main()->Unit = {
  let flags=u32(12)
  if flags&4==4 && flags&3==0 { print_line("masked") }
  if flags & 1<<3 != 0 || false { print_line("shifted") }
  print_num(-i8(6)&~1)
  print_num(~~u8(9))
}
"""), b"masked\nshifted\n-6\n9\n")

    def test_literals_take_the_width_of_the_other_operand(self):
        last = self.bounds["usize"][1].bit_length()-1
        self.check_values([
            (f"1<<{last}", 1 << last), ("1<<3|u8(1)", 9), ("u8(1)|1<<3", 9), ("~1&u8(255)", 254),
            ("u64(1)<<u8(63)", 1 << 63), ("mask(3)", 8), ("low(i16(-1))", 255), ("wide(1<<9)", 512),
        ], """fn mask(n:usize)->u8 = 1<<n
fn low(n:i16)->i16 = n&255
fn wide(n:u16)->u16 = n
""")
        self.reject("fn f()->u8 = 1<<8|256\n" + MAIN, message=RANGE)
        self.reject("fn f(a:usize)->u8 = 1|a\n" + MAIN, message="type mismatch")
        self.reject("fn f()->usize = 4294967296&1\n" + MAIN, *WASI, message=RANGE)

    def test_bars_still_separate_lambda_parameters_and_patterns(self):
        source = """type Bit = Low(u8) | High(u8) | Off | Unset
type Merge = fn(u8,u8)->u8 !{}
fn apply(f:Merge)->u8 = f(9,3)
fn value(b:Bit)->u8 = match b { Low(n)=>n|16, High(n)=>n<<4|1, Off | Unset=>0 }
fn set(b:Bit)->Bool = match b { Low(n)=>true, High(n)=>true, Off | Unset=>false }
"""
        self.assertEqual(self.run_program(source + """fn main()->Unit = {
  print_num(apply(|a b| a|b))
  print_num(apply(|a b| a^b))
  print_num(value(Low(2)))
  print_num(value(High(2)))
  if set(Low(1)) { print_num(1) }
  let n=u8(255)
  let joined=n&15
    |> twice
  print_num(joined)
}
fn twice(n:u8)->u8 = n*2
"""), b"11\n10\n18\n33\n1\n30\n")

    def test_operands_run_once_in_order(self):
        self.assertEqual(self.run_program("""fn mark(n:u8)->u8 !{io} = {
  print_num(n)
  n
}
fn main()->Unit = print_num(mark(1)<<mark(2)|mark(3)^~mark(4))
"""), b"1\n2\n3\n4\n252\n")

    def test_shift_counts_are_checked(self):
        width = self.bounds["usize"][1].bit_length()
        message = "shift count out of range"
        self.check_traps([
            ("u8(1)<<8", message), ("u64(1)>>64", message), ("i32(1)<<i8(-1)", message),
            ("i8(-1)>>i64(-9223372036854775808)", message), (f"usize(1)<<usize({width})", message),
        ])

    def test_compiler_mode_has_bits_and_modes_for_usize(self):
        # Literals in the compiler's source stop at 32 bits, so ~ makes the wide values.
        width = self.bounds["usize"][1].bit_length()
        mask = (1 << width) - 1
        values = [0, 1, 7, 255, 4294967295, mask, mask >> 1, mask ^ 1]
        ops = ("&", "|", "^", "+%", "-%", "*%", "+|", "-|", "*|")
        source = SCANNER + """
fn put(mut self:Compiler,n:usize)->Unit = {
  write(number_text(n))
  write(" ")
}
fn compile(mut self:Compiler)->Unit = {
  let xs=words(0)
""" + "".join(f"  word_push(xs,{n})\n" for n in ("0", "1", "7", "255", "4294967295", "~0", "~0>>1", "~1")) + """
  for i in 0..8 { for j in 0..8 { pair(word_get(xs,i),word_get(xs,j)) } }
}
fn pair(mut self:Compiler,a b:usize)->Unit = {
""" + "".join(f"  put(a{op}b)\n" for op in ops) + """  put(~a)
  put(a<<(b&MASK))
  put(a>>(b&MASK))
}
""".replace("MASK", str(width - 1))
        expected = []
        for a in values:
            for b in values:
                expected += [a & b, a | b, a ^ b, (a + b) & mask, (a - b) & mask, (a * b) & mask,
                             min(a + b, mask), max(a - b, 0), min(a * b, mask), ~a & mask,
                             (a << (b % width)) & mask, a >> (b % width)]
        # The archived host of a small compiler has helpers that this one never calls.
        build_native(self.generated(source, "--compiler"), self.exe)
        output = subprocess.check_output([self.exe], input=b"", timeout=10)
        self.assertEqual(list(map(int, output.split())), expected)
        entry = SCANNER + "fn compile(mut self:Compiler)->Unit = ()\nfn f(a:u8)->u8 = "
        for body in ("a&1", "a|1", "a^1", "a<<1", "a>>1", "~a"):
            self.reject(entry + body, "--compiler", message="bitwise operators require integers")
        for op in ops[3:]:
            self.reject(entry + f"a{op}a", "--compiler", message="explicit arithmetic modes require integers")
        for op in ("+?", "-?", "*?"):
            self.reject(SCANNER + f"fn compile(mut self:Compiler)->Unit = {{ let x=1{op}2 }}", "--compiler",
                        message="fallible arithmetic is unavailable in compiler mode")

    def test_compiler_mode_checks_shift_counts_at_word_width(self):
        width = self.bounds["usize"][1].bit_length()
        source = SCANNER + """
fn shift(n:u8)->usize = 1<<n
fn compile(mut self:Compiler)->Unit = write(number_text(shift(narrow(COUNT))))
"""
        for count in (width - 1, width):
            with self.subTest(count=count):
                code = source.replace("COUNT", str(count))
                build_native(self.generated(code, "--compiler"), self.exe)
                run = subprocess.run([self.exe], input=b"", capture_output=True, timeout=10)
                if count == width:
                    self.assertEqual((run.returncode, run.stdout), (2, b""))
                    self.assertIn(b"bootstrap failure: shift count out of range", run.stderr)
                else:
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(run.stdout, str(1 << count).encode())

    def test_type_errors(self):
        for op in ("&", "|", "^", "<<", ">>"):
            for a, b in (("1.5", "2.5"), ("true", "false"), ('"a"', '"b"')):
                self.reject(f"fn main()->Unit = {{ let x={a}{op}{b} }}")
        for op in ("&", "|", "^"):
            self.reject(f"fn main()->Unit = {{ let x=u8(1){op}i8(2) }}", message="type mismatch")
        self.reject("fn main()->Unit = { let x=1<<1.5 }", message="a shift count must be an integer", span="1.5")
        self.reject("fn main()->Unit = { let x=~true }", message="bitwise operators require integers")
        self.reject("fn main()->Unit = { let x=!u8(1) }", message="type mismatch")


if __name__ == "__main__":
    unittest.main()
