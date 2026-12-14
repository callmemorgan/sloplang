"""Prove the Python benchmark over the lab's u32 domain with Z3.

Only plain integer inputs, a docstring contract, and one return expression
are admitted. The Python body and contract are both read from its AST.
No Python code is executed by this checker. The transfer tuple represents
the two final values in declaration order, assuming disjoint destinations.
"""

import ast
import operator
from pathlib import Path

import z3

from lab.slop import Check, MAX, Rejected, guarded


HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[1] / "examples"
NAMES = ("advance", "gap", "mid", "transfer")
COMPARE = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
    ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
}


def require(condition, reason="unsupported_python"):
    if not condition:
        raise Rejected(reason)


def parse(source, spec):
    module = ast.parse(source)
    require(len(module.body) == 1 and isinstance(module.body[0], ast.FunctionDef))
    fn = module.body[0]
    args = fn.args
    require(fn.name == spec.name and not fn.decorator_list and not getattr(fn, "type_params", ()))
    require(not (args.posonlyargs or args.kwonlyargs or args.defaults or args.vararg or args.kwarg))
    require([a.arg for a in args.args] == list(spec.initial), "parameter_mismatch")
    require(all(isinstance(a.annotation, ast.Name) and a.annotation.id == "int" for a in args.args))
    expected = "int" if spec.result == "u32" else "tuple[int, int]"
    require(fn.returns and ast.unparse(fn.returns) == expected, "result_mismatch")
    doc = ast.get_docstring(fn)
    require(doc and len(fn.body) == 2 and isinstance(fn.body[1], ast.Return))
    clauses = doc.splitlines()
    pre = None
    if clauses[0].startswith("requires "):
        pre = ast.parse(clauses.pop(0).removeprefix("requires "), mode="eval").body
    require(len(clauses) == 1 and clauses[0].startswith("ensures "), "invalid_contract")
    post = ast.parse(clauses[0].removeprefix("ensures "), mode="eval").body
    return pre, post, fn.body[1].value


def verify(name, source):
    require(name in NAMES)
    spec = Check((EXAMPLES / f"{name}.slop").read_text())
    pre, post, body = parse(source, spec)
    inputs = spec.initial
    mutated = [n for n, mode in spec.modes.items() if mode == "mut"]
    pair = spec.result == "Unit"
    require(not pair or len(mutated) == 2)
    outputs = [z3.FreshInt() for _ in range(2 if pair else 1)]

    def prove(goal, reason, node):
        example = spec.witness(z3.Not(goal))
        if example is not None:
            raise Rejected(reason, line=node.lineno, inputs=example)

    def integer(node, path):
        # A missing path means unbounded mathematical arithmetic in a contract.
        match node:
            case ast.Name(id=n) if n in inputs:
                return inputs[n]
            case ast.Constant(value=n) if type(n) is int and 0 <= n <= MAX:
                return z3.IntVal(n)
            case ast.BinOp(left=a, op=op, right=b):
                left = integer(a, path)
                right = integer(b, path)
                if isinstance(op, ast.Add):
                    result = left + right
                elif isinstance(op, ast.Sub):
                    result = left - right
                else:
                    require(isinstance(op, ast.FloorDiv) and isinstance(b, ast.Constant) and b.value > 0)
                    result = left / right  # Z3 Int division floors for a positive divisor.
                if path is not None:
                    prove(z3.Implies(path, z3.And(0 <= result, result <= MAX)), "out_of_range", node)
                return result
            case ast.IfExp(test=test, body=yes, orelse=no):
                cond = predicate(test, path)
                return z3.If(cond, integer(yes, guarded(path, cond)),
                             integer(no, guarded(path, z3.Not(cond))))
            case _:
                raise Rejected("unsupported_python", line=getattr(node, "lineno", None))

    def predicate(node, path, *, result=False):
        def operand(expr):
            if result and isinstance(expr, ast.Name) and expr.id == "out":
                return outputs
            if pair and result and isinstance(expr, ast.Tuple):
                require(len(expr.elts) == 2)
                return [integer(e, path) for e in expr.elts]
            return [integer(expr, path)]

        facts = []
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            for item in node.values:
                facts.append(predicate(item, path, result=result))
                path = guarded(path, facts[-1])
        else:
            require(isinstance(node, ast.Compare))
            left = operand(node.left)
            for op, expr in zip(node.ops, node.comparators):
                right = operand(expr)
                require(type(op) in COMPARE and len(left) == len(right))
                require(len(left) == 1 or isinstance(op, ast.Eq))
                facts.append(z3.And(*(COMPARE[type(op)](x, y) for x, y in zip(left, right))))
                path = guarded(path, facts[-1])
                left = right
        return z3.And(*facts)

    # Check both interfaces independently of the implementation. Postconditions
    # must agree for arbitrary outputs, not only those the Python body returns.
    domain = predicate(pre, None) if pre else z3.BoolVal(True)
    reference = spec.expr(spec.pre) if spec.pre else z3.BoolVal(True)
    prove(domain == reference, "precondition_mismatch", pre or post)
    spec.solver.add(domain)
    require(spec.witness(z3.BoolVal(True)) is not None, "empty_domain")
    spec.values.update(zip(mutated if pair else ["out"], outputs))
    guarantee = predicate(post, None, result=True)
    prove(guarantee == spec.expr(spec.post, post=True), "postcondition_mismatch", post)

    require(isinstance(body, ast.Tuple) == pair, "result_mismatch")
    parts = body.elts if pair else [body]
    require(len(parts) == len(outputs), "result_mismatch")
    actual = [integer(e, z3.BoolVal(True)) for e in parts]
    prove(z3.substitute(guarantee, *zip(outputs, actual)), "postcondition", body)


if __name__ == "__main__":
    for name in NAMES:
        Check((EXAMPLES / f"{name}.slop").read_text()).verify()
        verify(name, (HERE / f"{name}.py").read_text())
        print(f"{name} proved in both languages with matching input domain and postcondition")
