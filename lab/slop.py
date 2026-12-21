"""Executable Sloplang design experiment. See design/lab.md for the limits."""

import argparse
import hashlib
import json
import operator
from pathlib import Path
import sys

from lark import Lark, UnexpectedInput
import z3


PARSER = Lark.open(
    str(Path(__file__).with_name("scalar.lark")), parser="lalr", lexer="basic",
    start=["function", "body"], propagate_positions=True,
)
MAX = 2**32 - 1
OPS = {
    "+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv,
    "<": operator.lt, "<=": operator.le, "==": operator.eq, "!=": operator.ne,
    ">": operator.gt, ">=": operator.ge,
}


class Rejected(Exception):
    def __init__(self, reason, **info):
        self.diagnostic = {"error": reason, **info}
        super().__init__(reason)


def parse(text, start):
    try:
        return PARSER.parse(text, start=start)
    except UnexpectedInput as error:
        where = "body" if start == "body" else "file"
        raise Rejected("syntax", where=where, line=error.line, column=error.column) from error


def literal(token):
    if len(token) > 10 or int(token) > MAX:
        raise Rejected("literal_out_of_range", line=token.line)
    return z3.IntVal(str(token))


def guarded(path, fact):
    # None is a mathematical expression in a contract. A Boolean path is code.
    return None if path is None else z3.And(path, fact)


class Check:
    def __init__(self, source, replacement=None, against=None):
        self.revision = hashlib.sha256(b"scalar-v1\0" + source.encode()).hexdigest()
        if against is not None and against != self.revision:
            raise Rejected("stale_context")
        fn = parse(source, "function")
        self.name, *params, self.result, self.pre, self.post, body = fn.children
        self.header = source[:body.meta.container_start_pos].rstrip()
        self.body = body if replacement is None else parse(replacement, "body")
        self.modes = {}
        for group in params:
            mode, *names, typ = group.children
            if typ != "u32":
                raise Rejected("expected_u32_parameter")
            for name in names:
                if name == "out" or name in self.modes:
                    raise Rejected("invalid_parameter", name=name)
                self.modes[str(name)] = str(mode or "own")
        self.initial = {name: z3.Int(name) for name in self.modes}
        self.values = self.initial.copy()
        self.solver = z3.SolverFor("QF_LIA")
        self.solver.set(rlimit=100_000, random_seed=0)
        for value in self.initial.values():
            self.solver.add(0 <= value, value <= MAX)
        self.obligations = 0

    def witness(self, condition):
        status = self.solver.check(condition)
        if status == z3.unknown:
            raise Rejected("unknown", detail=self.solver.reason_unknown())
        if status == z3.unsat:
            return None
        model = self.solver.model()
        return {k: model.eval(v, model_completion=True).as_long()
                for k, v in self.initial.items()}

    def prove(self, goal, reason, at):
        self.obligations += 1
        example = self.witness(z3.Not(goal))
        if example is not None:
            raise Rejected(reason, line=at.line, column=at.column, inputs=example)

    def expr(self, node, path=None, *, post=False):
        """Symbolic execution. Keep every arithmetic operation's own guard."""
        kind, args = node.data, node.children
        if kind == "number":
            return literal(args[0])
        if kind == "maximum":
            if args[0] != "u32":
                raise Rejected("expected_u32")
            return z3.IntVal(MAX)
        if kind in ("variable", "old"):
            name, = args
            if kind == "old" and not post:
                raise Rejected("old_outside_ensures")
            scope = self.initial if kind == "old" else self.values
            if name not in scope:
                raise Rejected("unknown_name", name=name)
            return scope[name]
        if kind == "branch":
            test, yes, no = args
            cond = self.expr(test, path, post=post)
            return z3.If(cond, self.expr(yes, guarded(path, cond), post=post),
                         self.expr(no, guarded(path, z3.Not(cond)), post=post))
        if kind == "binary":
            left, op, right = args
            a = self.expr(left, path, post=post)
            if op in ("*", "/"):
                b = literal(right)
                if op == "/" and b.as_long() == 0:
                    raise Rejected("zero_divisor", line=op.line)
            else:
                b = self.expr(right, path, post=post)
            value = OPS[op](a, b)
            if path is not None:
                fits = z3.And(0 <= value, value <= MAX)
                self.prove(z3.Implies(path, fits), "out_of_range", op)
            return value
        # Both && and a chain of comparisons stop at the first false link.
        facts = []
        if kind == "comparison":
            left = self.expr(args[0], path, post=post)
            for op, operand in zip(args[1::2], args[2::2]):
                right = self.expr(operand, path, post=post)
                facts.append(OPS[op](left, right))
                path = guarded(path, facts[-1])
                left = right
        elif kind == "pred":
            for part in args:
                facts.append(self.expr(part, path, post=post))
                path = guarded(path, facts[-1])
        else:
            raise AssertionError(kind)
        return z3.And(*facts)

    def verify(self):
        if self.pre is not None:
            self.solver.add(self.expr(self.pre))
        if self.witness(z3.BoolVal(True)) is None:
            raise Rejected("empty_domain")
        if (self.body.data == "block") != (self.result == "Unit"):
            raise Rejected("wrong_result_type")
        if self.result == "Unit":
            for assignment in self.body.children:
                name, rhs = assignment.children
                if self.modes.get(name) != "mut":
                    raise Rejected("write_requires_mut", name=name)
                self.values[name] = self.expr(rhs, z3.BoolVal(True))
        else:
            self.values["out"] = self.expr(self.body, z3.BoolVal(True))
        self.prove(self.expr(self.post, post=True), "postcondition", self.post.meta)
        return {"proved": self.name, "obligations": self.obligations}


def emit_c(checked):
    """Internal C11 kernel. Caller must satisfy requires and pointer exclusivity."""
    places, params = {}, []
    for i, (name, mode) in enumerate(checked.modes.items()):
        ptr = mode == "mut"
        params.append(f"uint32_t {'*restrict ' if ptr else ''}a{i}")
        places[name] = f"(*a{i})" if ptr else f"a{i}"

    def emit(node):
        kind, args = node.data, node.children
        if kind == "variable":
            return places[args[0]]
        if kind == "maximum":
            return "UINT32_C(4294967295)"
        if kind == "number":
            return f"UINT32_C({args[0]})"
        if kind == "branch":
            cond, yes, no = map(emit, args)
            return f"({cond} ? {yes} : {no})"
        if kind == "binary":
            left, op, right = args
            rhs = f"UINT32_C({right})" if op in ("*", "/") else emit(right)
            return f"({emit(left)} {op} {rhs})"
        if kind == "pred":
            return "(" + " && ".join(map(emit, args)) + ")"
        if kind == "comparison":
            parts = [f"({emit(args[i-1])} {args[i]} {emit(args[i+1])})"
                     for i in range(1, len(args), 2)]
            return "(" + " && ".join(parts) + ")"
        raise AssertionError(kind)

    unit = checked.result == "Unit"
    ret = "void" if unit else "uint32_t"
    lines = ["#include <stdint.h>", "/* Internal kernel. Respect the Sloplang contract and exclusive borrows. */",
             f"{ret} sl_{checked.name}({', '.join(params)}) {{"]
    if unit:
        for assignment in checked.body.children:
            target, rhs = assignment.children
            lines.append(f"    {places[target]} = (uint32_t){emit(rhs)};")
    else:
        lines.append(f"    return (uint32_t){emit(checked.body)};")
    return "\n".join([*lines, "}"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--body", help="check a replacement expression or block in memory")
    parser.add_argument("--against", help="require this source revision")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--context", action="store_true", help="show signature and revision only")
    mode.add_argument("--emit-c", action="store_true", help="emit a C11 kernel after proof")
    args = parser.parse_args()
    try:
        job = Check(args.file.read_text(encoding="utf-8"), args.body, args.against)
        if args.context:
            print(json.dumps({"goal": job.header, "revision": job.revision}))
        else:
            status = job.verify()
            print(emit_c(job) if args.emit_c else json.dumps(status))
    except Rejected as error:
        print(json.dumps(error.diagnostic), file=sys.stderr)
        return 1
    except (OSError, UnicodeError, RecursionError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
