"""The C test of a requires clause must agree with the clause for every input."""

from functools import reduce
import operator
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
import unittest

from lab import partial_proofs as partial, promises
from lab.contracts import Program
from lab.test_verified import COMPILER, ROOT


LIMITS = {f"{'iu'[p]}{n}": (0, 2**n - 1) if p else (-2**(n - 1), 2**(n - 1) - 1) for p in (0, 1) for n in (8, 16, 32, 64)}
LIMITS.update(usize=LIMITS["u64"], isize=LIMITS["i64"])
C_TYPES = {ty: f"{'u' * (ty[0] == 'u')}int{ty[1:]}_t" for ty in LIMITS if ty[1:].isdigit()} | {"usize": "size_t", "isize": "ptrdiff_t"}
C_TYPES.update(Bool="bool", Bytes="Bytes", Point="Point")
PARAMS = {"a": "u8", "b": "u64", "c": "i64", "d": "i8", "e": "usize", "f": "u32", "g": "i32", "yes": "Bool",
          "s": "Bytes", "t": "Bytes", "p": "Point"}
SLOP = ("type Point = {x:i32,n:u64,ok:Bool}\n",
        "a:u8,b:u64,c:i64,d:i8,e:usize,f:u32,g:i32,yes:Bool,s:Bytes,in t:[u8],p:Point")
COMPARE = {"==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}


class Clause:
    """Build a clause as Slop text and as a Python function that computes it with exact numbers."""

    def __init__(self, seed):
        self.random = random.Random(seed)

    def leaf(self):
        kind = self.random.randrange(4)
        if kind == 0:
            n = self.random.choice([0, 1, 2, 7, 200, 255, 256, 2**31, 2**32 - 1, 2**63 - 1, 2**63, 2**64 - 1])
            return str(n), lambda _: n
        if kind == 1:
            ty = self.random.choice(list(LIMITS))
            side = self.random.randrange(2)
            return f"{ty}.{('min', 'max')[side]}", lambda _: LIMITS[ty][side]
        name = self.random.choice(["a", "b", "c", "d", "e", "f", "g", "s.len", "t.len", "p.x", "p.n"])
        return name, lambda env: env[name]

    def number(self, depth):
        kind = self.random.randrange(8) if depth else 0
        if kind < 2:
            return self.leaf()
        if kind == 2:
            text, value = self.number(depth - 1)
            return f"(-({text}))", lambda env: -value(env)
        if kind == 3:
            (test, holds), (left, x), (right, y) = self.truth(depth - 1), self.number(depth - 1), self.number(depth - 1)
            return f"(if {test} then {left} else {right})", lambda env: x(env) if holds(env) else y(env)
        if kind == 4:
            # Without a negative number, a contract and C round the same way.
            name, op = self.random.choice(["a", "b", "e", "f", "s.len", "p.n"]), self.random.choice(["/", "%"])
            by, divisor = self.random.choice([("1", lambda _: 1), ("3", lambda _: 3), ("u64.max", lambda _: 2**64 - 1),
                                              ("(a+2)", lambda env: env["a"] + 2), ("(f%9+1)", lambda env: env["f"] % 9 + 1)])
            return f"({name}{op}{by})", lambda env: (operator.floordiv if op == "/" else operator.mod)(env[name], divisor(env))
        (left, x), (right, y) = self.number(depth - 1), self.number(depth - 1)
        op = self.random.choice("+-*")
        return f"({left}{op}{right})", lambda env: {"+": operator.add, "-": operator.sub, "*": operator.mul}[op](x(env), y(env))

    def truth(self, depth):
        kind = self.random.randrange(10) if depth else 0
        if kind < 5:
            terms = [self.number(max(depth - 1, 0)) for _ in range(self.random.choice([2, 2, 2, 3]))]
            ops = [self.random.choice(list(COMPARE)) for _ in terms[1:]]
            text = terms[0][0] + "".join(op + term for op, (term, _) in zip(ops, terms[1:]))

            def holds(env):
                values = [value(env) for _, value in terms]
                return all(COMPARE[op](x, y) for op, x, y in zip(ops, values, values[1:]))
            return f"({text})", holds
        if kind == 5:
            text, value = self.random.choice([("yes", lambda env: env["yes"]), ("p.ok", lambda env: env["p.ok"]),
                                              ("true", lambda _: True), ("false", lambda _: False)])
            return text, value
        if kind == 6:
            text, value = self.truth(depth - 1)
            return f"(!{text})", lambda env: not value(env)
        if kind == 7:
            (test, holds), (left, x), (right, y) = (self.truth(depth - 1) for _ in range(3))
            return f"(if {test} then {left} else {right})", lambda env: x(env) if holds(env) else y(env)
        (left, x), (right, y) = self.truth(depth - 1), self.truth(depth - 1)
        op = self.random.choice(["&&", "||", "==>", "==", "!="])
        apply = {"&&": lambda a, b: a and b, "||": lambda a, b: a or b, "==>": lambda a, b: not a or b,
                 "==": operator.eq, "!=": operator.ne}[op]
        return f"({left}{op}{right})", lambda env: apply(x(env), y(env))


def conditions(folder, functions, **changes):
    """Compile the requires clauses of functions with an empty loop."""
    source = Path(folder) / "app.slop"
    source.write_text(SLOP[0] + "".join(functions) + "fn main()->Unit = {}\n")
    app = partial.module_proofs.application(str(COMPILER), source, None, ROOT / "std", tree=True)
    tree = partial.Tree({**app, **changes})
    result = {}
    for symbol in tree.functions:
        # A writable parameter counts as an effect, which has no proof of its own yet.
        tree.items[symbol]["effects"] = []
        if any(clause[0] == "requires" for clause in tree.functions[symbol][8:-1]):
            program = Program(tree.unit(symbol, tree.functions))
            result[symbol] = promises.condition(program, program.functions[symbol])
    return result


class Promises(unittest.TestCase):
    def holds(self, condition, declarations, params, *inputs):
        """Evaluate one condition in C. Return a digit for each input."""
        with TemporaryDirectory() as folder:
            program = Path(folder) / "check.c"
            program.write_text(
                "#include <stdbool.h>\n#include <stddef.h>\n#include <stdint.h>\n#include <stdio.h>\n"
                f"typedef struct {{ const uint8_t *data; size_t len; }} Bytes;\n{declarations}"
                f"static bool holds({params}) {{ return {condition}; }}\nint main(void) {{\n"
                + "".join(f"putchar('0' + holds({row}));\n" for row in inputs) + "}\n")
            subprocess.run(["cc", "-std=c11", "-w", "-fsanitize=undefined", "-fno-sanitize-recover=all", program,
                            "-o", program.with_suffix("")], check=True, capture_output=True)
            return subprocess.run([program.with_suffix("")], check=True, capture_output=True, text=True).stdout

    def test_names_that_look_like_something_else(self):
        types = """type Lens = {len:u8,max:i64,min:Bool}
type Outer = {len:u8,inner:Lens,max:Bytes}
"""
        with TemporaryDirectory() as folder:
            found = conditions(folder, [types, *(f"fn {head}->Unit requires {clause} = {{ for i in 0..1 {{}} }}\n" for head, clause in (
                ("named(u16:Lens,s:Bytes)", "u16.max<300 && u16.min && u16.len<s.len"),
                ("nested(o:Outer,in v:Vec[u32],in w:[i32])", "o.inner.len<o.len && o.inner.max<o.max.len && v.len==w.len"),
                ("generic[A:Copy,T:Copy](a:A,n:usize)", "n<=T.max && n>=A.max"),
                ("written(mut u16:Lens)", "u16.max>300"))),
                "fn go(n:usize)->Unit = generic[u8,u16](3,n)\n"])
        lens = "typedef struct { uint8_t f_len; int64_t f_max; bool f_min; } Lens;\n"
        self.assertEqual(self.holds(found["0_named"], lens, "Lens v_u16, Bytes v_s", *(
            f"(Lens){{{row}}}, (Bytes){{0, 2}}" for row in ("1, 299, true", "1, 300, true", "1, 299, false", "2, 299, true",
                                                            "1, -5, true"))), "10001")
        outer = lens + ("typedef struct { size_t len; } View;\n"
                        "typedef struct { uint8_t f_len; Lens f_inner; Bytes f_max; } Outer;\n")
        self.assertEqual(self.holds(found["0_nested"], outer, "Outer v_o, View v_v, View v_w", *(
            f"(Outer){{{n}, {{1, {m}, 0}}, {{0, 9}}}}, (View){{5}}, (View){{{k}}}"
            for n, m, k in ((2, 8, 5), (1, 8, 5), (2, 9, 5), (2, 8, 6)))), "1000")
        generic, = (condition for name, condition in found.items() if name.startswith("0G"))
        self.assertEqual(self.holds(generic, "", "size_t v_n", "254", "255", "65535", "65536"), "0110")
        # This one reads a field, not the limit of a type.
        self.assertIsNone(found["0_written"])

    def test_several_clauses(self):
        with TemporaryDirectory() as folder:
            found = conditions(folder, [f"fn {name}(a b:u8)->Unit {clauses} = {{ for i in 0..1 {{}} }}\n" for name, clauses in (
                ("both", "requires a<9 requires b<9"), ("first", "requires all(0,1,|i| a+i<9) requires b<9"),
                ("second", "requires a<9 requires all(0,1,|i| b+i<9)"))])
        self.assertEqual(self.holds(found["0_both"], "", "uint8_t v_a, uint8_t v_b", "8, 8", "8, 9", "9, 8", "9, 9"), "1000")
        self.assertEqual((found["0_first"], found["0_second"]), (None, None))

    def test_a_result_can_need_less_room_than_its_operands(self):
        with TemporaryDirectory() as folder:
            found = conditions(folder, ["fn clause(b:u64)->Unit requires b*b%10==9 && b*b/18446744073709551615<=b "
                                        "= { for i in 0..1 {} }\n"])
        rows = [2**64 - 3, 2**63 + 5, 2**33 + 3, 7]
        self.assertEqual(self.holds(found["0_clause"], "", "uint64_t v_b", *(f"{n}ull" for n in rows)),
                         "".join(str(int(n**2 % 10 == 9 and n**2 // (2**64 - 1) <= n)) for n in rows))

    def test_a_32_bit_target_has_no_128_bit_type(self):
        functions = [f"fn {name}->Unit requires {clause} = {{ for i in 0..1 {{}} }}\n" for name, clause in (
            ("a(b:u64)", "b+1>0"), ("c(n:usize)", "n*n<9 && n<=usize.max"))]
        with TemporaryDirectory() as folder:
            wide, narrow = conditions(folder, functions), conditions(folder, functions, usize_bits=32)
        self.assertIn("unsigned __int128", wide["0_a"])
        self.assertIn("unsigned __int128", wide["0_c"])
        self.assertIsNone(narrow["0_a"])
        self.assertNotIn("__int128", narrow["0_c"])
        self.assertIn("UINT64_C(4294967295)", narrow["0_c"])

    def test_clauses_without_a_quick_test(self):
        clauses = ["all(0,s.len,|i| s[i]<9)", "s==t", "s.len>0 && s[0]==1", "big(a)", "trunc_div(c,2)<1", "n>0", "decimal(a)==decimal(a)",
                   # A contract rounds down, so these differ from C.
                   "c/2<1", "c%2==1", "d/(-2)<1",
                   # The verifier rejects this one, because b can be zero.
                   "e/b<1",
                   # This number needs more than 128 bits.
                   "b*b*b<9",
                   # Each level would double the C.
                   reduce(lambda text, _: f"0<=(if {text} then 1 else 2)<=9", range(40), "0<=a<=9")]
        with TemporaryDirectory() as folder:
            found = conditions(folder, [
                "fn big(a:u8)->Bool ensures out==(a>9) = a>9\n",
                *(f"fn clause{i}({SLOP[1]},mut n:u8)->Unit requires {text} = {{ for i in 0..1 {{}} }}\n" for i, text in enumerate(clauses))])
        self.assertEqual([found[f"0_clause{i}"] for i in range(len(clauses))], [None] * len(clauses))

    def test_a_test_needs_a_loop(self):
        with TemporaryDirectory() as folder:
            found = conditions(folder, ["fn plain(n:u8)->Unit requires n<9 = {}\n",
                                        "fn loop(n:u8)->Unit requires n<9 = { while false decreases 0 {} }\n"])
        self.assertEqual((found["0_plain"], found["0_loop"]), ("", "(((uint64_t)v_n<(uint64_t)UINT64_C(9)))"))

    def test_random_clauses(self):
        clauses = [Clause(seed).truth(3) for seed in range(400)]
        rng = random.Random(1)

        def pick(ty):
            lo, hi = LIMITS[ty]
            return min(hi, max(lo, rng.choice([lo, lo + 1, -1, 0, 1, 2, 7, 199, 200, 255, 256, hi // 2, hi - 1, hi])))
        inputs = []
        for _ in range(60):
            env = {name: pick(ty) for name, ty in PARAMS.items() if ty in LIMITS}
            env |= {"yes": rng.random() < .5, "s.len": pick("usize"), "p.x": pick("i32"), "p.n": pick("u64"), "p.ok": rng.random() < .5}
            env["t.len"] = env["s.len"] if rng.random() < .5 else pick("usize")
            inputs.append(env)

        def literal(value):
            return str(value).lower() if isinstance(value, bool) else f"{value}u" + "ll" if value >= 0 else f"(-{-value - 1}ll-1)"
        with TemporaryDirectory() as folder:
            found = conditions(folder, [f"fn clause{i}({SLOP[1]})->Unit requires {text} = {{ for i in 0..1 {{}} }}\n" for i, (text, _) in enumerate(clauses)])
            tested = {int(name.removeprefix("0_clause")): c for name, c in found.items() if c}
            # Most clauses have a test. The others need more than 128 bits.
            self.assertGreater(len(tested), 300)
            params = ", ".join(f"{C_TYPES[ty]} v_{name}" for name, ty in PARAMS.items())
            rows = ",\n".join("{" + ", ".join([*(literal(env[n]) for n, ty in PARAMS.items() if ty in (*LIMITS, "Bool")),
                              f"{{0, {literal(env['s.len'])}}}", f"{{0, {literal(env['t.len'])}}}",
                              f"{{{literal(env['p.x'])}, {literal(env['p.n'])}, {literal(env['p.ok'])}}}"]) + "}" for env in inputs)
            fields = " ".join(f"{C_TYPES[ty]} v_{name};" for name, ty in PARAMS.items())
            arguments = ", ".join(f"r->v_{name}" for name in PARAMS)
            program = Path(folder) / "check.c"
            program.write_text(
                "#include <stdbool.h>\n#include <stddef.h>\n#include <stdint.h>\n#include <stdio.h>\n"
                "typedef struct { const uint8_t *data; size_t len; } Bytes;\n"
                "typedef struct { int32_t f_x; uint64_t f_n; bool f_ok; } Point;\n"
                f"typedef struct {{ {fields} }} Row;\nstatic const Row rows[] = {{\n{rows}\n}};\n"
                + "".join(f"static bool f{i}({params}) {{ return {c}; }}\n" for i, c in tested.items())
                + "int main(void) { for (const Row *r = rows; r < rows + sizeof rows / sizeof *rows; ++r) {\n"
                + "".join(f"putchar('0' + f{i}({arguments}));\n" for i in tested) + "putchar('\\n'); } }\n")
            subprocess.run(["cc", "-std=c11", "-w", "-fsanitize=undefined", "-fno-sanitize-recover=all", program,
                            "-o", program.with_suffix("")], check=True, capture_output=True)
            ran = subprocess.run([program.with_suffix("")], check=True, capture_output=True, text=True)
        for env, line in zip(inputs, ran.stdout.split(), strict=True):
            for i, digit in zip(tested, line, strict=True):
                text, holds = clauses[i]
                self.assertEqual(digit == "1", bool(holds(env)), (text, env, tested[i]))


if __name__ == "__main__":
    unittest.main()
