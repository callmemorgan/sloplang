"""Modular proofs over the checked trees from native Focus.

Contracts use mathematical integers. Ordinary machine arithmetic carries
a range obligation. Explicit overflow policies have their own equations.
Calls rely on contracts, types and the frame enforced by Slop's loan checker.
A recursive edge can use the induction hypothesis only after proving descent.
"""

from __future__ import annotations

import operator
from dataclasses import dataclass, replace
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import z3
    from .replay_terms import Term

if __package__:
    from . import bit_logic, bit_sets, byte_logic, chunk_logic, data_types, definitions, loan_check, output_logic, proof_calls
    from . import static_calls, storage, tally
    from .focus_proof import Failure
    from .induction import PROOF_ONLY, frame_allowance, loop_parts, loops, preorder, proof_order
else:
    import bit_logic
    import bit_sets
    import byte_logic
    import chunk_logic
    import tally
    import data_types
    import definitions
    import loan_check
    import output_logic
    import proof_calls
    import static_calls
    import storage
    from focus_proof import Failure
    from induction import PROOF_ONLY, frame_allowance, loop_parts, loops, preorder, proof_order

OPTIONS = {"rlimit": 100_000, "random_seed": 0}
MEMORY = 2048  # megabytes for Z3
FACTORS = 8  # unknowns multiplied in one product
CORRECTIONS = 8  # tries to find an example where each recursive function has its real value
LOGIC = "QF_LIA"
PARAMETERS = {"values", "borrowed", "shared", "exclusive", "exclusive_slice"}
SLICE_ELEMENTS = {"u8", "u16", "u32", "u64", "usize", "i8", "i16", "i32", "i64", "isize"}
COMPARE = {"<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge,
           "==": operator.eq, "!=": operator.ne}
ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul,
              "/": operator.truediv, "%": operator.mod}
EXPLICIT = {op + suffix for op in "+-*" for suffix in "?%|"}
# A call to one of these in a contract is an operator, even beside a function of
# the same name. The compiler reserves the names of the other operators.
OPERATORS = {"all", "byte", "concat", "count_byte", "decimal", "old", "trailing_zeros", "trunc_div", "trunc_rem",
             "widen", *byte_logic.PREDICATES}
OWN_OUT = "out (parameter)"
# A call can change what these parameters name. The second kind is a view of
# elements that the caller owns, so only their contents can change.
WRITABLE = ("exclusive", "exclusive_slice")


def own_out(node):
    """Give a parameter called out a key of its own, because out is the key of every result."""
    if node.kind != "function" or not any(name.text == "out" for group in node.args[1].args for name in group.args[:-1]):
        return node
    # The compiler rejects this function if an ensures clause mentions out.
    if any(clause.kind == "ensures" and proof_calls.uses_result(clause) for clause in node.args[3:-1]):
        raise ValueError("a parameter hides the result in proof input")

    def rename(node):
        # Leave out a field, a method, a type, a union case and another function.
        others = {"field": (1,), "length": (1,), "project": (1,), "method": (1,), "arm": (0,), "proof_call": (0,),
                  "typed_bind": (1,), "typed_mutable": (1,), "function": (0, 2)}.get(node.kind, ())
        if node.kind in ("type_apply", "alternatives", "effects"):
            return node
        if node.kind in PARAMETERS:
            others = (len(node.args)-1,)
        elif node.kind == "borrow_mut":
            others = range(1, len(node.args))
        return replace(node, args=tuple(
            item if item.kind == "NAME" and (i in others or item.text != "out") else
            replace(item, text=OWN_OUT) if item.kind == "NAME" else rename(item) for i, item in enumerate(node.args)))

    return rename(node)


def shown(value):
    """Call a parameter out again in a report. Keep its key where the result stands beside it."""
    if isinstance(value, dict):
        own = OWN_OUT if "out" in value else "out"
        return {own if key == OWN_OUT else key: shown(item) for key, item in value.items()}
    return [shown(item) for item in value] if isinstance(value, list) else value


def settings(z3, **more):
    """What decides if a question gets an answer. A cached proof has to match all of it."""
    from . import second_tries
    return {"z3": z3.get_version_string(), **OPTIONS, **more, "second_tries": second_tries.settings(MEMORY)}


def literal(node):
    return node.kind == "number" or (node.kind == "minus" and node.args[0].kind == "number")


@lru_cache(maxsize=16)
def declared_names(source):
    text = re.sub(rb'"(?:[^"\\]|\\.)*"|//[^\r\n]*', b" ", source)
    # The parser allows spaces and line breaks around every part of an import. A declaration
    # can follow a number without a space, as in 0fn f. So look at every fn and type, even at
    # the end of a longer word. A name too many only refuses more.
    found = re.findall(rb"(?:fn|type)(?=\s+(\w+))|\buse\b[^{]*\{([^}]*)\}", text)
    return {name.decode() for names in found for text in names for name in re.findall(rb"\w+", text)}


def truncating_division(ops, left, divisor):
    # Take magnitudes in mathematical integers so abs(MIN) is defined.
    # Keep a literal divisor in linear arithmetic when possible.
    if isinstance(divisor, int):
        magnitude = abs(divisor)
        q = ops.If(left < 0, -((-left) / magnitude), left / magnitude)
        if divisor < 0:
            q = -q
    elif hasattr(ops, "trunc_div"):
        q = ops.trunc_div(left, divisor)
    else:
        magnitude = ops.Abs(left) / ops.Abs(divisor)
        q = ops.If((left < 0) == (divisor < 0), magnitude, -magnitude)
    return q, left - q * divisor


class RetryProgress(Exception):
    """Repeat a certificate proof using only consecutive loop entries."""


class Rejected(Exception):
    def __init__(self, diagnostic):
        self.diagnostic = diagnostic
        super().__init__(diagnostic["message"])


@dataclass(frozen=True, slots=True)
class Node:
    kind: str
    start: int
    end: int
    ty: str
    text: str
    args: tuple

    @classmethod
    def read(cls, row):
        kind, start, end, ty, text, *children = row
        return cls(kind, start, end, ty, text, tuple(cls.read(item) for item in children))

    def variable_divisor(self):
        if self.kind == "binary":
            return self.args[1].text in ("/", "%") and not literal(self.args[2])
        return (self.kind == "call" and self.args[0].text in ("trunc_div", "trunc_rem")
                and len(self.args) == 3 and not literal(self.args[2]))

    def has_variable_divisor(self, bounds):
        # A wrapping contract often spells the word modulus as
        # T.max-T.min+1. The kernel checks its actual value.
        def closed(node):
            if node.kind == "field":
                return node.args[0].text in bounds and node.args[1].text in ("min", "max")
            if node.kind in ("add", "sub") or node.kind == "binary" and node.args[1].text == "*":
                return closed(node.args[0]) and closed(node.args[-1])
            return literal(node)
        return any(n.variable_divisor() and not closed(n.args[-1]) for n in preorder(self))

    def nonlinear(self):
        # Include contracts and proof statements, even though call graph
        # traversal skips them. A constant on either side is still linear.
        if self.kind == "binary":
            left, op, right = self.args
            if op.text in ("*", "*?", "*%", "*|") and not (literal(left) or literal(right)):
                return True
        return self.variable_divisor() or any(child.nonlinear() for child in self.args)

    def uses_arrays(self, *, include_all=True, skip_assert_literals=False):
        if (skip_assert_literals and self.kind == "call" and len(self.args) == 3 and
                self.args[0].text == "assert" and self.args[2].kind == "string"):
            # The source proof checks both arguments. A literal failure
            # message has no evaluation effects on the successful path.
            return self.args[1].uses_arrays(include_all=include_all, skip_assert_literals=True)
        if self.kind == "string" or self.ty == "Bytes":
            return True
        if self.kind == "NAME" and self.text == "Bytes":
            return True
        if self.kind == "call":
            name = self.args[0].text
            if name in ("concat", "byte", "decimal", "count_byte", "sum_chunks", "try_sum_chunks"):
                return True
            if include_all and name == "all":
                return True
        return any(child.uses_arrays(include_all=include_all, skip_assert_literals=skip_assert_literals)
                   for child in self.args)

    def calls(self, providers=None):
        if self.kind in PROOF_ONLY:
            return
        if self.kind in ("call", "implicit_call"):
            yield self.args[0].text
            if worker := chunk_logic.visitor(self):
                yield worker
        if self.kind == "indirect_call" and providers is not None:
            yield from providers[self.text]
        for item in self.args:
            yield from item.calls(providers)


def conjuncts(node, term):
    """Pair each top-level part of a promise with the term we already built for it."""
    if node.kind == "both":
        for side, child in zip(node.args, term.children(), strict=True):
            yield from conjuncts(side, child)
    else:
        yield node, term


def checked_arithmetic(body):
    """Runtime +, - and * that stop on overflow, including loop measures."""
    for node in preorder(body):
        if node.kind in ("add", "sub") or node.kind == "binary" and node.args[1].text == "*":
            yield node


@dataclass(frozen=True, slots=True)
class Function:
    file: int
    node: Node
    public: bool
    effects: list
    params: tuple
    result: str
    pre: tuple
    post: tuple
    template: str
    substitution: tuple

    @classmethod
    def read(cls, item, node):
        _, groups, result, *clauses, _ = node.args
        params = tuple((name.text, group.args[-1].text, group.kind)
                       for group in groups.args for name in group.args[:-1])
        template, args = data_types.binding(item, node.args[0].text)
        return cls(item["file"], node, item.get("public", False), item["effects"], params, result.text,
                   tuple(c for c in clauses if c.kind == "requires"),
                   tuple(c for c in clauses if c.kind == "ensures"), template, args)

    @property
    def symbol(self):
        return self.node.args[0].text

    @property
    def base(self):
        # The linker entry "main" is the only name without a module prefix.
        return (self.template or self.symbol).split("_", 1)[-1]

    @property
    def name(self):
        if self.symbol.startswith("0L"):
            return f"lambda@{self.node.start}"
        if not self.template:
            return self.base
        return self.base + "[" + ",".join(label for _, _, label in self.substitution) + "]"

    @property
    def body(self):
        return self.node.args[-1]

    @property
    def stdin(self):
        return (self.symbol == "main" and len(self.params) == 1
                and self.params[0][1:] == ("u8", "borrowed"))

    @property
    def output_slots(self):
        slots = {name: "0V"+ty if mode == "exclusive_slice" else ty
                 for name, ty, mode in self.params if mode in WRITABLE}
        if self.result != "Unit":
            slots["out"] = self.result
        return slots

    @property
    def measures(self):
        return tuple(c for c in self.node.args[3:-1] if c.kind == "decreases")

    def report(self, program, obligations, vacuous):
        induction = list(loops(self.body))
        logical = program.equations.report(program, self)
        guarantee = "contract" if self.post and not vacuous else "safety_only"
        if self.symbol in program.definitions and not self.post:
            guarantee = "definition"  # Its body says it all.
        if self.symbol in program.equations.lemmas:
            guarantee = "lemma"
        assertions, guards, ghosts = [], [], []
        for node in preorder(self.body):
            if node.kind == "prove":
                assertions.append({"start": node.start, "end": node.end})
            if node.kind == "call" and node.args[0].text == "assert":
                guards.append({"start": node.start, "end": node.end})
            if node.kind == "ghost":
                ghosts.append({"name": node.args[0].text, "start": node.start, "end": node.end})
        return {
            **({"input": "stdin"} if self.stdin else {}),
            **({"writes": list(program.output.writes[self.symbol])} if program.output.writes[self.symbol] else {}),
            **({"loops": induction} if induction else {}),
            **({"assertions": assertions} if assertions else {}),
            **({"runtime_assertions": guards} if guards else {}),
            **({"ghosts": ghosts} if ghosts else {}),
            **({"proof_calls": logical} if logical else {}),
            **({"decreases": program.source(self, self.measures[0])} if self.measures else {}),
            **({"recursive": True} if self.symbol in program.recursive and self.symbol not in program.unused else {}),
            **({"definition": True} if self.symbol in program.definitions else {}),
            "name": self.name, "file": program.paths[self.file], "effects": self.effects,
            **({"type_arguments": {p: name for p, _, name in self.substitution}} if self.template else {}),
            "guarantee": guarantee,
            "obligations": obligations, "calls": program.static.call_count(self, program.runtime_calls),
            **({"warning": "vacuous_postcondition"} if vacuous else {}),
        }


@dataclass(frozen=True, slots=True)
class TypeDeclaration:
    file: int
    node: Node

    @property
    def symbol(self):
        return self.node.args[0].text

    @property
    def name(self):
        return self.symbol.split("_", 1)[-1]


@dataclass(frozen=True, slots=True)
class Record(TypeDeclaration):
    private: bool
    invariant: Node | None


class Program:
    def __init__(self, data, *, evidence=None):
        # Use the same contract and control-flow rules for both paths.
        # Only expression construction and the source of answers change.
        self.evidence = evidence
        # Fresh local search and saved certificates both replay checked
        # steps on the same expression builder, with no solver context.
        self.replaying = evidence is not None and evidence.uses_kernel
        if self.replaying:
            from . import replay_terms as operations
        else:
            import z3 as operations
            # Nested products can use up all memory long before they reach the step limit.
            operations.set_param("memory_max_size", MEMORY)
        self.ops = operations
        self.retry_routes = set()
        self.retry_steps = {}
        self.local_retries = set()
        if data.get("proof_ir") != 1 or data["usize_bits"] not in (32, 64):
            raise ValueError("unsupported native proof input")
        self.data = data
        self.bounds = {}
        for suffix in ("8", "16", "32", "64", "size"):
            width = data["usize_bits"] if suffix == "size" else int(suffix)
            half = 2**(width - 1)
            self.bounds["u" + suffix] = (0, 2*half - 1)
            self.bounds["i" + suffix] = (-half, half - 1)
        self.paths = [item["path"] for item in data["modules"]]
        self.sources = [item["source"].encode() for item in data["modules"]]
        self.records = {}
        self.layouts = {}
        self.markers = {}
        self.unions = {}
        self.union_decls = {}
        self.types = data_types.DataTypes(data["modules"])
        self.visible_unions = [tuple(module.get("unions", ())) for module in data["modules"]]
        self.results = data.get("result_types", {})
        self.options = data.get("option_types", {})
        self.visible_option = [module.get("option") for module in data["modules"]]
        for ty, (owner, payload) in self.options.items():
            if (not ty.startswith("0G") or not ty[2:].isdecimal() or not isinstance(owner, str)
                    or owner not in self.visible_option or not isinstance(payload, str) or not payload
                    or ty in self.results):
                raise ValueError("invalid Option specialization in proof input")
            module = owner.removesuffix("_Option")
            if (not module.isdecimal() or owner != f"{module}_Option"
                    or int(module) >= len(self.paths) or self.visible_option[int(module)] != owner):
                raise ValueError("invalid Option declaration in proof input")
        self.functions = {}
        function_types = {}
        self.bodies = {}
        self.cached = set()
        self.recursive = {}
        self.unused = set()
        self.frame_budget = 0
        self.check_slots = set()
        self.parallel = None
        self.dispatchers = set()
        self.supervisors = set()
        for item in data["definitions"]:
            node = own_out(Node.read(item["node"]))
            name = node.args[0].text
            if (name in self.functions or name in self.records or name in self.markers or name in self.unions
                    or name in self.options or name in self.results or name in function_types):
                raise ValueError("duplicate resolved name in proof input")
            if node.kind in ("tags", "record"):
                self.types.register(item, node, name)
            if node.kind == "record":
                private = item.get("private_constructor", False)
                fields = node.args[1:]
                rule = fields[-1] if fields and fields[-1].kind == "where" else None
                if rule:
                    if not private:
                        raise ValueError("a record invariant requires a private constructor")
                    fields = fields[:-1]
                if not fields or any(f.kind != "field_decl" or len(f.args) != 2 for f in fields):
                    raise ValueError("invalid record fields in proof input")
                self.records[name] = {f.args[0].text: f.args[1].text for f in fields}
                self.layouts[name] = Record(item["file"], node, private, rule)
            elif node.kind == "tags" and item.get("union"):
                file = item["file"]
                prefix = f"{file}_"
                owner = self.types.family(name)
                if (not owner.startswith(prefix) or len(node.args) < 2 or
                        (name == owner and name not in self.visible_unions[file])):
                    raise ValueError("invalid tagged union in proof input")
                variants = {}
                for variant in node.args[1:]:
                    if (variant.kind != "variant" or len(variant.args) not in (1, 2)
                            or variant.args[0].kind != "NAME" or not variant.args[0].text.startswith(prefix)):
                        raise ValueError("invalid union variant in proof input")
                    label = variant.args[0].text[len(prefix):]
                    payload = variant.args[1].text if len(variant.args) == 2 else None
                    if not label or label in variants or payload == "":
                        raise ValueError("invalid union layout in proof input")
                    variants[label] = payload
                self.unions[name] = variants
                self.union_decls[name] = TypeDeclaration(file, node)
            elif node.kind == "tags":
                # Only this exact singleton may stand for an arithmetic error.
                if (name != f"{item['file']}_Overflow" or len(node.args) != 2
                        or node.args[1].kind != "variant" or len(node.args[1].args) != 1
                        or node.args[1].args[0].text != name):
                    raise ValueError("invalid Overflow marker in proof input")
                self.markers[name] = node
            elif node.kind == "static_callback":
                function_types[name] = static_calls.Signature.read(item, node)
            elif node.kind == "function":
                self.functions[name] = Function.read(item, node)
            else:
                raise ValueError("unsupported declaration in proof input")
        self.constructors = self.types.scopes(self.unions, self.visible_unions, self.visible_option)
        self.targets = [f for f in self.functions.values() if (f.template or f.symbol) == data["target"]]
        self.specialized = any(f.template for f in self.functions.values())
        self.typed_slices = any(mode in ("borrowed", "exclusive_slice") and ty != "u8"
                                for f in self.functions.values() for _, ty, mode in f.params)
        self.writable_slices = any(mode == "exclusive_slice" for f in self.functions.values()
                                   for _, _, mode in f.params)
        self.storage = storage.profile(self.functions.values(), self.bounds, self.records, self.results, function_types)
        self.static = static_calls.Registry(self, function_types)
        self.output = output_logic.Effects(self.functions, self.static.targets)
        # Count resolved source calls once, including named chunk workers.
        # Induction may evaluate the same test twice. Both checks contribute
        # obligations, but a fresh and a cached proof have the same callers.
        self.runtime_calls = {name: tuple(c for c in fn.body.calls(self.static.targets) if c in self.functions)
                              for name, fn in self.functions.items()}
        self.equations = proof_calls.Equations(self.functions, self.static)
        self.definitions = definitions.find(self)
        # What Z3 leaves open gets a second look without a solver, for at most this many steps.
        # A record read involves several arrays. The local search can often
        # supply a small checked witness for all of them at once.
        retry = self.definitions or self.writable_slices or (self.storage or {}).get("record_widths")
        self.second_look = 8_000_000 if retry else 0
        clauses = [item.node for group in (self.functions, self.layouts, self.union_decls)
                   for item in group.values()]
        self.called_names = {n.args[0].text for root in clauses for n in preorder(root)
                            if n.kind in ("call", "implicit_call")}
        self.byte_terms = (any(node.uses_arrays(include_all=False) for node in clauses)
                           or any(ty == "u8" and mode in ("borrowed", "exclusive_slice") for f in self.functions.values()
                                  for _, ty, mode in f.params)
                           or any("Bytes" in t for t in (*self.results.values(), *self.options.values())))
        self.quantified = (self.storage is not None or any(self.output.used.values()) or bool(self.definitions)
                           or self.byte_terms or any(node.uses_arrays() for node in clauses))
        self.logic = "AUFLIA" if self.quantified else "QF_AUFLIA" if self.typed_slices else LOGIC
        if (any(fn.node.nonlinear() for fn in self.functions.values()) or
                any(record.node.nonlinear() for record in self.layouts.values())):
            self.logic = self.logic.replace("LIA", "NIA")
        self.rules = None  # Rules for the bits of words that stand in for the ordinary ones. See decide.
        self.usual = self.quantified, self.logic, self.rules
        # The input for one function of a larger program has no target. See verify_function.
        if data["target"] is not None and (
                not self.targets or any(f.file != 0 or f.base != data["name"] for f in self.targets)):
            raise ValueError("invalid target in proof input")
        bit_logic.annotate(self)

    @property
    def effects(self):
        return list(dict.fromkeys(label for fn in self.targets for label in fn.effects))

    def declares(self, file, name):
        """Does this module define or import a function or type of that name? The proof input omits unused ones."""
        return name in declared_names(self.sources[file])

    def source(self, fn, node):
        return self.sources[fn.file][node.start:node.end].decode()

    def place(self, fn, node):
        lo, hi = node.start, node.end
        prefix = self.sources[fn.file][:lo]
        line = 1 + prefix.count(b"\n") + prefix.count(b"\r") - prefix.count(b"\r\n")
        col = lo - max(prefix.rfind(b"\n"), prefix.rfind(b"\r"))
        info = dict(function=fn.name, file=self.paths[fn.file], start=lo, end=hi, file_span=[lo, hi],
                    line=line, column=col, revision=self.data["revision"])
        base, end = self.data["body"]
        if any(fn is target for target in self.targets) and base <= lo <= hi <= end:
            info["body"] = [lo - base, hi - base]
        return info

    def reject(self, fn, node, code, message, **extra):
        raise Rejected(shown(dict(category="proof", code=code, message=message, **self.place(fn, node), **extra)))

    def check_invariants(self):
        # An inconsistent refinement must never supply a false assumption,
        # even for an unused record or a symbolic result in a dead branch.
        types = self.records.keys() | self.results.keys() | self.options.keys() | self.unions.keys()
        graph = {k: [t for t in fields.values() if t in types] for k, fields in self.records.items()}
        graph.update({k: [t for t in payloads if t in types] for k, payloads in self.results.items()})
        graph.update({k: [t] if t in types else [] for k, (_, t) in self.options.items()})
        graph.update({k: [t for t in cases.values() if t in types] for k, cases in self.unions.items()})
        try:
            order = tuple(TopologicalSorter(graph).static_order())
        except CycleError as exc:
            record = next((self.layouts[k] for k in exc.args[1] if k in self.layouts), None)
            if record is not None:
                self.reject(record, record.node, "recursive_record", "recursive record layout")
            union = next((self.union_decls[k] for k in exc.args[1] if k in self.union_decls), None)
            if union is not None:
                self.reject(union, union.node, "recursive_union", "recursive tagged union layout")
            raise ValueError("recursive payload in proof input") from exc
        rules = []
        for symbol in order:
            if symbol not in self.layouts:
                continue
            record = self.layouts[symbol]
            rule = record.invariant
            if rule:
                def possible(symbol=symbol, record=record, rule=rule):
                    check = Check(self, record)
                    check.fresh(symbol, rule)
                    return check.model(self.ops.BoolVal(True), rule, existence_only=True,
                                       about="find a value that meets the record invariant") is not None

                if not decide(possible, (self, record)):
                    self.reject(record, rule, "empty_invariant", "no value meets the record invariant")
                rules.append({"record": record.name, "file": self.paths[record.file],
                              "goal": self.source(record, rule)})
        return rules

    def check_setting(self, model=storage.verify_model):
        """Check what every proof of a body takes for granted: loans, vectors and record rules."""
        self.output.check(self)
        if self.typed_slices and not self.storage:
            # A named subrange still needs its loan checked even in a
            # program that never creates or owns a vector.
            loan_check.check(self)
        if self.storage:
            self.storage["lexical_checks"] = loan_check.check(self)
            try:
                self.storage.update(model(self.data["usize_bits"], self.evidence, lent=self.writable_slices))
            except (OSError, ValueError) as exc:
                f = next(iter(self.targets or self.functions.values()))
                self.reject(f, f.node.args[0], "storage_model", str(exc))
        return self.check_invariants()

    def idle(self):
        """Definitions that no build runs. They only give contracts a meaning.

        Only the entry file and the code that runs can call a public one from another file.
        """
        running, todo = set(), [f.symbol for f in self.functions.values() if f in self.targets or
                                f.public and (not f.file or f.symbol not in self.definitions)]
        while todo:
            if (symbol := todo.pop()) not in running:
                running.add(symbol)
                todo.extend(self.runtime_calls[symbol])
        return self.definitions.keys() - running

    def verify_function(self, symbol, model=storage.verify_model):
        """Prove one function of a larger program. partial_proofs prepares its input.

        The other functions have no body here. Each contract they still have
        needs a proof of its own, and no proof may rest on itself.
        """
        fn = self.functions[symbol]
        if self.evidence is not None:
            self.evidence.begin(self, "native", False, focus=True)
        self.static.check(self)
        self.check_setting(model)
        _, recursive, _ = self.equations.plan(self, self.runtime_calls)
        if recursive:
            self.reject(fn, fn.node.args[0], "recursive_call", "a recursive function needs a proof of the whole program")
        self.equations.checked.update(self.functions.keys() - {symbol})
        return self.prove(fn)

    def prove(self, fn):
        # Existing certificates prove a stronger condition on every body
        # exit that reaches the test. Try those questions first. If that
        # fails, discard the entire attempt, including any extra facts.
        mark = self.evidence.mark_words() if self.evidence is not None else None

        def prove(check):
            check.strong_progress = mark is not None
            report = check.verify()
            if check.words.sets:
                self.bodies[fn.symbol] = None  # Its inputs are bits. A caller cannot replace those. See equation.
            return report
        try:
            try:
                return self.decide(fn, prove)
            except RetryProgress:
                self.evidence.rewind_words(mark)
                mark = None
                if definition := self.definitions.get(fn.symbol):
                    definition.growth, definition.framed = None, False
                return self.decide(fn, prove)
        except Rejected as error:
            # Only after the proof has failed. Never use a concrete run to
            # discharge an obligation, or to explain another function's error.
            info = error.diagnostic
            if ("inputs" in info and info.get("function") == fn.name and info.get("file") == self.paths[fn.file]
                    and info.get("witness") in ("induction", "contract", "input", "count")):
                from . import evaluate
                info["execution"] = evaluate.example(self, fn, info["inputs"])
            raise

    def decide(self, fn, ask):
        """Ask one question about a function. If it uses a bit at a computed position, try the rules in bit_sets.py."""
        if not bit_sets.wanted(self, fn):
            return ask(Check(self, fn))
        place = self.evidence.mark_words() if self.evidence is not None else None
        doubt = None
        # All three are exact, so the first clear answer counts. The ordinary rules know more about a word's value.
        # To write out every claim takes the most work.
        if place is None:
            attempts = bit_sets.Sets, None, bit_sets.Spelled
        elif self.evidence.uses_kernel and not self.quantified and self.called_names.isdisjoint(bit_sets.CALLS):
            # For an ordinary shift, try the old scalar proof first. The local
            # search can spend its whole budget trying to reconstruct 64 bits.
            attempts = None, bit_sets.Sets
        else:
            attempts = bit_sets.Sets, None
        for rules in attempts:
            if rules:
                # A claim about every bit needs a quantifier. Other functions keep the logic that suits them.
                self.quantified, self.logic = True, "AUFNIA" if self.logic.endswith("NIA") else "AUFLIA"
            try:
                check = Check(self, fn)
                if rules:
                    check.words = rules(check)
                return ask(check)
            except (Rejected, Failure) as error:
                if isinstance(error, Rejected) and error.diagnostic["code"] != "unknown":
                    raise
                if definition := self.definitions.get(fn.symbol):
                    definition.growth, definition.framed = None, False
                doubt = doubt if isinstance(doubt, Rejected) else error  # Only this kind names a line.
                if place is not None:
                    self.evidence.rewind_words(place)
            finally:
                self.quantified, self.logic, _ = self.usual
        raise doubt

    def equation(self, fn):
        """What a proved function computes from its inputs."""
        # A failed proof can ask for this, and every later question can use the answer. So it gets no special rules.
        now = self.quantified, self.logic, self.rules
        self.quantified, self.logic, self.rules = self.usual
        try:
            if fn.symbol not in self.bodies:
                self.prove(fn)  # A cache entry stores only the verdict. Use this build's checked tree.
            if self.bodies[fn.symbol] is None:
                Equation(self, fn).verify()
        finally:
            self.quantified, self.logic, self.rules = now
        return self.bodies[fn.symbol]

    def verify(self, cache=None, *, executable=False, library=False, target="native"):
        deployed = executable or library
        self.retry_routes.clear()
        self.retry_steps.clear()
        self.local_retries.clear()
        self.equations.checked.clear()
        for definition in self.definitions.values():
            definition.growth, definition.framed = None, False
        if "run_copies" in self.called_names:
            for fn in self.functions.values():
                for n in preorder(fn.node):
                    if n.kind == "call" and n.args[0].text == "run_copies":
                        self.reject(fn, n, "unsupported_operation", "run_copies has no proof rule yet")
        self.static.check(self)
        if self.evidence is not None:
            if cache is not None or not deployed and not self.evidence.uses_kernel:
                raise ValueError("a certificate needs a fresh proof of the entire unit")
            self.evidence.begin(self, target, library, focus=not deployed)
        if executable:
            if self.data["target"] != "main" or self.targets[0].result not in ("Unit", "usize"):
                raise ValueError("expected an executable entry point")
            entry = self.targets[0]
            if entry.pre:
                self.reject(entry, entry.pre[0], "entry_precondition",
                            "main must handle every input. Check the condition in its body instead")
        self.check_slots = set()
        if deployed:
            # A public contract must restrict every writable parameter.
            # A single result without streams is covered by the ordinary
            # vacuity check. A Focus proof can still study a partial spec.
            required = {f.symbol for f in self.functions.values()
                        if (f.public or f.symbol == "main") and f.output_slots}
            self.check_slots = {name for name in required if len(self.functions[name].output_slots) > 1}
            for name in sorted(required):
                f = self.functions[name]
                if not f.post and name not in self.definitions:
                    self.reject(f, f.node.args[0], "missing_contract",
                                "an entry or public function with outputs needs an ensures clause")
        for selected in self.targets:
            if not executable and not selected.post and selected.symbol not in self.definitions:
                self.reject(selected, selected.node.args[0], "missing_contract",
                            "the selected function needs an ensures clause")
        self.parallel = chunk_logic.plan(self)
        self.dispatchers = chunk_logic.dispatchers(self.functions) if self.parallel else set()
        if self.parallel and "supervision" in self.parallel:
            self.supervisors = chunk_logic.dispatchers(self.functions, ("try_sum_chunks",))
        invariants = self.check_setting()
        # Check every caller and every imported function, including code that
        # does not occur in the editor's compact view. In a recursive group
        # the induction hypothesis is available only at a smaller argument.
        graph = self.runtime_calls
        reports = []
        self.bodies.clear()
        self.cached.clear()
        solver = None if self.replaying else settings(self.ops, logic=self.logic)
        order, self.recursive, layers = self.equations.plan(self, graph)
        self.unused = self.idle() if self.definitions else set()
        if self.unused:
            graph = {s: tuple(t for t in calls if t not in self.unused) for s, calls in graph.items() if s not in self.unused}
            _, _, layers = proof_order(graph)
        limit = 128 if target == "wasm32-wasi" else 512
        # A group consumes one guarded frame per call, down to rank zero.
        # Reserve disjoint allowances for nested groups on a single stack.
        self.frame_budget = limit // layers if deployed and layers else 0
        if deployed and self.static.sites:
            available = frame_allowance(graph, self.recursive, self.static.sites, limit)
            if not available:
                caller, sites = next(iter(self.static.sites.items()))
                self.reject(self.functions[caller], sites[0], "recursion_limit",
                            "too many nested guarded calls for this target", frames=limit)
            if layers:
                self.frame_budget = available
        for name in order:
            fn = self.functions[name]
            if len(fn.measures) > 1:
                self.reject(fn, fn.measures[1], "duplicate_measure", "use one integer decreases clause")
            if name in self.recursive:
                if not fn.measures:
                    self.reject(fn, fn.node.args[0], "recursive_call", "recursive functions need a decreases clause")
                if deployed and not self.frame_budget and name not in self.unused:
                    self.reject(fn, fn.measures[0], "recursion_limit", "too many nested recursive groups")
        if cache is not None:
            cache.prepare(self, solver)
        for name in order:
            # A cache hit is conditional on the whole program passing.
            # The cache includes induction groups and the stack allowance.
            fn = self.functions[name]
            prior = cache.lookup(self, fn, self.runtime_calls[name]) if cache is not None else None
            if prior is not None:
                self.cached.add(name)
            report = prior if prior is not None else self.prove(fn)
            if deployed and name in required and report["guarantee"] not in ("contract", "definition"):
                self.reject(fn, fn.post[0], "vacuous_postcondition",
                            "this contract permits every well-typed output", goal=self.source(fn, fn.post[0]))
            self.equations.checked.add(name)
            reports.append(report)
        runtime = sorted({name for f in self.functions.values() for name in f.body.calls()
                          if name in byte_logic.PRIMITIVES})
        return {
            **({"runtime_functions": runtime} if runtime else {}),
            **({"static_functions": self.static.report(self)} if self.static.types else {}),
            **({"open_to_functions": takers} if library and (takers := self.static.takers(self)) else {}),
            **({"storage": self.storage} if self.storage else {}),
            **({"output": self.output.report()} if self.output.direct else {}),
            **({"parallel": self.parallel} if self.parallel else {}),
            **({"data_types": [t.report(self.paths) for t in self.types.instances.values()]}
               if self.types.instances else {}),
            "proved": self.data["name"], "effects": self.effects,
            **({"instances": [f.name for f in self.targets]} if self.targets[0].template else {}),
            "obligations": sum(row["obligations"] for row in reports),
            "calls": sum(row["calls"] for row in reports), "functions": reports,
            "usize_bits": self.data["usize_bits"],
            **({"recursion_limit": limit} if deployed and (self.frame_budget or self.static.sites) else {}),
            **({"frames_per_group": self.frame_budget} if self.frame_budget else {}),
            **({"solver": solver} if solver else {}),
            **({"retry_routes": sorted(self.retry_routes)} if self.retry_routes else {}),
            **({"invariants": invariants} if invariants else {}),
        }


@dataclass(frozen=True, slots=True)
class Marker:
    symbol: str


@dataclass(frozen=True, slots=True)
class Union:
    """Only the active variant's payload is observable."""

    ty: str
    tag: z3.ArithRef | Term
    slots: dict

    def active(self, model, *, complete=False):
        resolved = model.eval(self.tag, model_completion=complete)
        if not model_ops(model).is_int_value(resolved):
            raise ValueError("incomplete variant tag")
        tag = resolved.as_long()
        if not 0 <= tag < len(self.slots):
            raise ValueError("invalid variant tag")
        return tuple(self.slots)[tag]


@dataclass(frozen=True, slots=True)
class Option:
    ty: str
    present: z3.BoolRef | Term
    payload: object


@dataclass(frozen=True, slots=True)
class Slice:
    """Immutable view. All subranges share the array and its observed indices."""

    element: str
    data: z3.ArrayRef | storage.Columns
    start: z3.ArithRef
    length: z3.ArithRef
    reads: list
    literal: bytes | None = None
    encoding: byte_logic.Decimal | byte_logic.Choice | None = None
    labels: tuple = ()
    parts: tuple = ()
    # A writable slice keeps its place and length. Only its contents change.
    fixed: bool = False

    def concrete(self, model):
        import z3

        # No expression can inspect a complete array. Preserve every index
        # observed by the failing query and use zero elsewhere. In particular,
        # unseen reads in a replayed callee must see the published default.
        size = values(model, self.length)
        cells = z3.K(z3.IntSort(), z3.IntVal(0))
        for i in sorted({values(model, pos) for pos in self.reads}):
            if 0 <= i < size:
                n = values(model, self.data[i])
                if n:
                    cells = z3.Store(cells, i, n)
        return cells

    def decode(self, raw):
        if not self.labels:
            return raw
        # Each function slot denotes one of a finite set of providers.
        # Reading modulo its size covers all choices, preserves every tag
        # stored by push/set, and needs no quantified bound on raw cells.
        return static_calls.Reference(self.element, raw % len(self.labels), self.labels)

    def describe(self, model):
        start, size = values(model, self.start), values(model, self.length)

        def describe(array):
            if hasattr(model, "describe_array"):
                return model.describe_array(array, start, size)
            return byte_logic.describe(model, array, start, size)

        if isinstance(self.data, storage.Columns):
            return self.data.describe(describe, size)
        description = describe(self.data)
        if self.labels and "default" in description:
            def label(index):
                name, file = self.labels[index % len(self.labels)]
                return {"function": name, "file": file}
            description["default"] = label(description["default"])
            description["items"] = [[i, value] for i, index in description["items"]
                                    if (value := label(index)) != description["default"]]
        return description


@dataclass(frozen=True, slots=True)
class Outcome:
    # The two payloads are logical slots. Only the active one can be bound
    # by a match, shown in a witness or read while replaying a call.
    ok: z3.BoolRef | Term
    success: object
    error: object


def model_ops(model):
    if hasattr(model, "ops"):
        return model.ops
    import z3
    return z3


def settled(ops, term):
    """Decide the ranges that evaluation left in a term, as in `if all(0,3,...) then 1 else 2`.

    No unknowns are left in it, so each range is either true or false.
    """
    ranges, todo, seen = [], [term], set()
    while todo:
        part = todo.pop()
        if part.get_id() in seen:
            continue  # Nested calls can repeat an argument many times.
        seen.add(part.get_id())
        if ops.is_quantifier(part):
            ranges.append(part)
        else:
            todo.extend(part.children())
    answers = []
    for claim in ranges:
        solver = ops.Solver()
        solver.set(**OPTIONS)
        solver.add(claim)
        answer = solver.check()
        if answer == ops.unknown:
            raise ValueError("found a failing case, but could not work out all of its values")
        answers.append((claim, ops.BoolVal(answer == ops.sat)))
    return ops.simplify(ops.substitute(term, *answers))


def solver_problem(error):
    """What stopped a solver, in words. Z3 gives its own reason as bytes."""
    reason = getattr(error, "value", error)
    reason = reason.decode(errors="replace") if isinstance(reason, bytes) else str(reason)
    return "Z3 ran out of memory" if reason == "out of memory" else reason


class Products:
    """Give each large product a name before Z3 sees it.

    Z3 multiplies nested products out, even through the remainder of a word.
    After 25 squares in a row it works on a polynomial with millions of terms,
    where neither its step limit nor a timeout stops it. The name can stand for
    any integer. So whatever holds for the name also holds for the product, but
    a failing case may not be real.
    """

    def __init__(self, ops):
        self.ops, self.seen, self.names = ops, {}, []

    def hide(self, *terms):
        for term in terms:
            self.read(term)
        return [self.ops.substitute(term, *self.names) if self.names else term for term in terms]

    def read(self, term):
        """Find out how many unknowns each part multiplies. A name counts as one."""
        ops, todo = self.ops, [term]
        while todo:
            part = todo[-1]
            args = [] if part.get_id() in self.seen else part.children()
            if missing := [arg for arg in args if arg.get_id() not in self.seen]:
                todo.extend(missing)
                continue
            todo.pop()
            if part.get_id() in self.seen:
                continue
            kind = part.decl().kind() if ops.is_app(part) else None
            sizes = [self.seen[arg.get_id()][1] for arg in args]
            # An index bound by all() has no meaning outside, so nothing can name it.
            bound = ops.is_var(part) or any(self.seen[arg.get_id()][2] for arg in args)
            size = 1
            if kind == ops.Z3_OP_MUL:
                size = sum(sizes)
                if size > FACTORS and not bound:
                    self.names.append((part, ops.Int(f"product{len(self.names)}")))
                    size = 1
            elif kind in (ops.Z3_OP_ADD, ops.Z3_OP_SUB, ops.Z3_OP_UMINUS, ops.Z3_OP_MOD):
                size = max(sizes)
            elif kind == ops.Z3_OP_ITE:
                size = max(sizes[1:])
            elif ops.is_int_value(part):
                size = 0
            # Keep the part, or a later one could get its identity.
            self.seen[part.get_id()] = part, size, bound

    def confirm(self, model, facts):
        """Whether these facts really hold in a model, and not just for some value of a name."""
        return not self.names or self.ops.is_true(model.eval(self.ops.And(*facts), model_completion=True))


def values(model, value):
    if isinstance(value, static_calls.Reference):
        index = values(model, value.tag)
        if not 0 <= index < len(value.labels):
            raise ValueError("invalid stored function choice")
        name, file = value.labels[index]
        return {"function": name, "file": file}
    if isinstance(value, Union):
        name = value.active(model, complete=True)
        payload = value.slots[name]
        return name if payload is None else {name: values(model, payload)}
    if isinstance(value, Option):
        return {"Some": values(model, value.payload)} if values(model, value.present) else "None"
    if isinstance(value, Slice):
        return value.describe(model)
    if isinstance(value, Marker):
        return "Overflow"
    if isinstance(value, Outcome):
        if values(model, value.ok):
            return {"Ok": values(model, value.success)}
        return {"Err": values(model, value.error)}
    if isinstance(value, dict):
        return {k: values(model, v) for k, v in value.items()}
    result = model.eval(value, model_completion=True)
    ops = model_ops(model)
    if not (ops.is_true(result) or ops.is_false(result) or ops.is_int_value(result)):
        result = settled(ops, result)
    return ops.is_true(result) if ops.is_bool(result) else result.as_long()


def update(scope, path, value):
    """Copy the spine so old(...) and earlier arguments keep their values."""
    key, *tail = path
    if tail:
        child = scope[key].copy()
        update(child, tail, value)
        scope[key] = child
    else:
        scope[key] = value


def settled_start(ops, *views):
    return all(ops.is_int_value(v.start) and v.start.as_long() == 0 for v in views)


def merge(ops, test, yes, no):
    if yes is no:
        return yes
    if isinstance(yes, static_calls.Reference):
        if not isinstance(no, static_calls.Reference) or no.ty != yes.ty:
            raise ValueError("incompatible static function types")
        return yes.select(ops.If(test, yes.tag, no.tag))
    if isinstance(yes, Union):
        if not isinstance(no, Union) or yes.ty != no.ty:
            raise ValueError("incompatible tagged unions")
        return Union(yes.ty, ops.If(test, yes.tag, no.tag), merge(ops, test, yes.slots, no.slots))
    if isinstance(yes, Option):
        if not isinstance(no, Option) or yes.ty != no.ty:
            raise ValueError("incompatible option types")
        return Option(yes.ty, ops.If(test, yes.present, no.present), merge(ops, test, yes.payload, no.payload))
    if isinstance(yes, Slice):
        if not isinstance(no, Slice) or yes.element != no.element:
            raise ValueError("incompatible vector elements")
        data = storage.map_arrays(lambda a, b: ops.If(test, a, b), yes.data, no.data)
        if yes.fixed and no.fixed and yes.length is no.length and settled_start(ops, yes, no):
            return replace(yes, data=data, reads=[], literal=None, encoding=None, parts=())
        return Slice(yes.element, data, ops.If(test, yes.start, no.start),
                     ops.If(test, yes.length, no.length), [], encoding=byte_logic.choice(test, yes, no),
                     labels=yes.labels)
    if isinstance(yes, Marker):
        if yes != no:
            raise ValueError("incompatible markers")
        return yes
    if isinstance(yes, Outcome):
        return Outcome(ops.If(test, yes.ok, no.ok), merge(ops, test, yes.success, no.success),
                       merge(ops, test, yes.error, no.error))
    if isinstance(yes, dict):
        fields = {k: merge(ops, test, v, no[k]) for k, v in yes.items()}
        if isinstance(yes, data_types.Product):
            if not isinstance(no, data_types.Product) or no.ty != yes.ty:
                raise ValueError("incompatible record types")
            return data_types.Product(yes.ty, fields)
        return fields
    return ops.If(test, yes, no)


@dataclass(frozen=True, slots=True)
class Call:
    guard: z3.BoolRef | Term
    target: Function
    args: dict
    results: dict


@dataclass(frozen=True, slots=True)
class Body:
    inputs: dict
    changes: dict
    calls: list


class Replay:
    """Evaluate proved equations only to explain an already failed query.

    One model per invocation keeps formal arguments separate. Bind the same
    inputs as the original witness, then fill each active call's fresh slots
    from the callee body. Never add any of these facts to a proof solver.
    """

    def __init__(self, program, witness, words):
        self.program = program
        self.witness = witness
        self.words = words
        self.difference = None
        self.remaining = 4096

    def spend(self):
        self.remaining -= 1
        if self.remaining < 0:
            raise ValueError("replay limit")

    def frame(self):
        return self.witness.frame() if self.program.replaying else self.program.ops.Model()

    def symbol(self, term):
        ops = self.program.ops
        if self.program.replaying:
            return term.op == "Int"
        return ops.is_const(term) and term.decl().kind() == ops.Z3_OP_UNINTERPRETED

    def bind(self, dest, formals, src, actuals):
        ops = self.program.ops

        for name, formal in formals.items():
            actual = actuals[name]
            if isinstance(formal, Slice):
                self.spend()

                def bind_array(variable, data):
                    if formal.fixed and values(src, actual.start):
                        i = ops.Int("replay_index")
                        data = ops.Lambda(i, data[i+actual.start])
                    dest.update_value(variable, src.eval(data))

                storage.map_arrays(bind_array, formal.data, actual.data)
                if formal.fixed:
                    # The callee counts elements from zero. The length is a
                    # new name on entry and a term of the caller afterwards.
                    if self.symbol(formal.length):
                        self.bind(dest, {"len": formal.length}, src, {"len": actual.length})
                    elif values(dest, formal.length) != values(src, actual.length):
                        raise ValueError("a writable slice changed its length")
                    continue
                self.bind(dest, {"start": formal.start, "len": formal.length}, src,
                          {"start": actual.start, "len": actual.length})
            elif isinstance(formal, static_calls.Reference):
                if not isinstance(actual, static_calls.Reference) or formal.ty != actual.ty:
                    raise ValueError("incompatible stored function in replay")
                self.bind(dest, {"tag": formal.tag}, src, {"tag": actual.tag})
            elif isinstance(formal, Marker):
                if actual != formal:
                    raise ValueError("different replay markers")
            elif isinstance(formal, Union):
                if formal.ty != actual.ty:
                    raise ValueError("incompatible replay union")
                self.spend()
                label = actual.active(src)
                dest.update_value(formal.tag, src.eval(actual.tag))
                if formal.slots[label] is not None:
                    self.bind(dest, {label: formal.slots[label]}, src, actual.slots)
            elif isinstance(formal, Option):
                present = src.eval(actual.present)
                if formal.ty != actual.ty or not (ops.is_true(present) or ops.is_false(present)):
                    raise ValueError("incompatible replay option")
                self.spend()
                dest.update_value(formal.present, present)
                if ops.is_true(present):
                    self.bind(dest, {"payload": formal.payload}, src, {"payload": actual.payload})
            elif isinstance(formal, Outcome):
                ok = src.eval(actual.ok)
                if not (ops.is_true(ok) or ops.is_false(ok)):
                    raise ValueError("incomplete result tag")
                self.spend()
                dest.update_value(formal.ok, ok)
                a, b = ((formal.success, actual.success) if ops.is_true(ok)
                        else (formal.error, actual.error))
                self.bind(dest, {"payload": a}, src, {"payload": b})
            elif isinstance(formal, dict):
                self.bind(dest, formal, src, actual)
            else:
                self.spend()
                term = src.eval(actual)
                if not (ops.is_int_value(term) or ops.is_true(term) or ops.is_false(term)):
                    raise ValueError("incomplete replay")
                self.words.assign(dest, formal, term)

    def calls(self, frame, calls, depth):
        ops = self.program.ops

        if depth > 64:
            raise ValueError("replay depth")
        for call in calls:
            self.spend()
            active = frame.eval(call.guard)
            if ops.is_false(active):
                continue
            if not ops.is_true(active):
                raise ValueError("unknown call guard")
            if (call.target.symbol in self.program.recursive or any(loops(call.target.body))
                    or not set(call.target.body.calls()).isdisjoint(chunk_logic.FOLDS)):
                # An arbitrary induction state is not a concrete trace.
                raise ValueError("replay would need to execute an induction proof")
            if self.program.replaying and call.target.symbol not in self.program.bodies:
                raise ValueError("missing helper body in local replay")
            # Rebuild only the bodies that this failed witness visits.
            body = self.program.equation(call.target)
            child = self.frame()
            self.bind(child, body.inputs, frame, call.args)
            self.calls(child, body.calls, depth + 1)
            self.bind(frame, call.results, child, body.changes)
            if not depth and self.difference is None:
                allowed = values(self.witness, call.results)
                actual = values(frame, call.results)
                if allowed != actual:
                    self.difference = {
                        "callee": call.target.name, "file": self.program.paths[call.target.file],
                        "arguments": values(frame, call.args), "allowed": allowed, "computed": actual,
                    }

    def explain(self, initial, calls, condition):
        ops = self.program.ops

        failures = (Rejected, ValueError, RecursionError)
        if not self.program.replaying:
            failures += (ops.Z3Exception,)
        try:
            frame = self.words.reading(self.frame())
            self.bind(frame, initial, self.witness, initial)
            self.calls(frame, calls, 0)
            answer = frame.eval(condition)
            if ops.is_true(answer) or ops.is_false(answer):
                result = {"status": "reproduced" if ops.is_false(answer) else "not_reproduced"}
                if self.difference:
                    result["difference"] = self.difference
                return result
        except failures:
            # Even if reconstructing a cached callee runs out of solver
            # budget, keep the caller's original counterexample and error.
            pass
        return {"status": "unknown"}


def decide(ask, *subjects):
    """Ask Z3 about contracts and record rules. Every check that ask() makes uses the same rules for words.

    Each subject is a program with one of its functions or records. Program.decide asks about a body. Here a new
    attempt starts from nothing, so ask() must not share evidence between attempts. Without Z3, there is only one.
    """
    programs = [*{id(program): program for program, _ in subjects}.values()]
    if (any(program.evidence is not None for program in programs)
            or not any(bit_sets.wanted(program, item, body=False) for program, item in subjects)):
        return ask()
    usual = [(program.quantified, program.logic, program.rules) for program in programs]
    doubt = None
    for rules in (bit_sets.Sets, None, bit_sets.Spelled):  # As in Program.decide.
        for program in programs if rules else ():
            logic = "AUFNIA" if program.logic.endswith("NIA") else "AUFLIA"
            program.quantified, program.logic, program.rules = True, logic, rules
        try:
            return ask()
        except (Rejected, Failure) as error:
            if isinstance(error, Rejected) and error.diagnostic["code"] != "unknown":
                raise
            doubt = doubt if isinstance(doubt, Rejected) else error  # Only this kind names a line.
        finally:
            for program, before in zip(programs, usual):
                program.quantified, program.logic, program.rules = before
    raise doubt


class Check:
    def __init__(self, program, fn):
        self.program = program
        self.ops = program.ops
        self.fn = fn
        self.strong_progress = False
        self.scope = fn
        self.streams = program.output.used[fn.symbol] if isinstance(fn, Function) else ()
        # A cache hit skips earlier declarations. Keep their allocation
        # order out of array solving so cold and warm witnesses agree.
        # Only the solver needs this context. Replay shares the outer one.
        separate = program.logic != LOGIC or program.specialized or program.unions
        self.context = self.ops.Context() if separate and not program.replaying else None
        self.facts = []
        self.solver = None
        if not program.replaying:
            self.solver = self.ops.SolverFor(program.logic, ctx=self.context)
            self.solver.set(**OPTIONS)
        self.serial = 0
        self.obligations = 0
        self.ranged = set()
        self.expansions = 0
        self.calls = []
        self.counts = tally.Counts()
        self.precondition = None
        self.windows = []
        self.reductions = []
        self.losses = []
        self.initial = {}
        self.live = self.ops.BoolVal(True)
        self.returns = []
        self.jumps = []
        self.heads = []
        self.locals = {}
        self.words = program.rules(self) if program.rules else bit_logic.Words(self.ops)
        self.products = Products(self.ops) if "NIA" in program.logic and not program.replaying else None
        self.substituted = False
        self.ghosts = {}
        self.strangers = False
        self.literals = {}
        self.rank = None
        self.tables = definitions.Tables(self)
        self.admission = None  # An older contract can supply the input domain in a comparison.
        # In a claim to prove, 1 marks a part that has to hold and -1 one that has to fail.
        self.polarity = None

    def reject(self, node, code, message, **extra):
        if code == "out_of_range" and (hint := self.parameter_bound(node)):
            extra["help"] = f"If all callers meet this bound, add requires {hint} to {self.fn.name}."
        self.program.reject(self.fn, node, code, message, **extra)

    def parameter_bound(self, node):
        """A bound on an unsigned helper's own inputs that would make this operation safe."""
        f = self.fn
        if (f.public or f.symbol == "main" or f.pre or f.post or f.template or f.symbol.startswith("0L")
                or node.kind not in ("add", "sub") or not node.ty.startswith("u")):
            return None
        names = {name for name, ty, mode in f.params if ty == node.ty and mode == "values"}
        left, right = node.args
        if left.kind != "variable" or left.args[0].text not in names:
            return None
        a = left.args[0].text
        if right.kind == "variable" and right.args[0].text in names:
            b = right.args[0].text
        elif right.kind == "number":
            b = right.args[0].text
        else:
            return None
        return f"{b}<={a}" if node.kind == "sub" else f"{a}<={node.ty}.max-{b}"

    def unsupported(self, node, feature):
        self.reject(node, "unsupported_proof", f"cannot prove {feature} in this profile")

    def element_labels(self, ty, site):
        if ty in SLICE_ELEMENTS or ty in (self.program.storage or {}).get("record_widths", {}):
            return ()
        static = self.program.static
        if ty not in static.types:
            self.unsupported(site, f"vector element {ty}")
        if not static.targets[ty]:
            self.unsupported(site, "a vector of functions without any stored targets")
        return static.labels[ty][:len(static.targets[ty])]

    def columns(self, ty, site, *, empty=False):
        """Check all field bounds and record rules at the same arbitrary index."""
        fields = self.program.records[ty]
        arrays = {}
        for key, field in fields.items():
            if field in self.program.records:
                arrays[key] = self.columns(field, site, empty=empty)
            elif empty:
                arrays[key] = self.ops.K(self.ops.IntSort(), self.ops.IntVal(0))
            else:
                self.serial += 1
                if self.serial > 4096:
                    self.reject(site, "proof_limit", "too many symbolic values")
                arrays[key], typed = self.cells(field, (), site)
                self.add(*typed)
        data = storage.Columns(ty, fields, arrays)
        owner = self.program.layouts[ty]
        if not empty and owner.invariant:
            i = self.ops.Int("cell")
            self.add(self.ops.ForAll(i, self.predicate(owner.invariant, data[i], owner=owner)))
        return data

    def cells(self, ty, labels, site):
        """Arbitrary contents, once the length and place are known."""
        if ty in self.program.records:
            return self.columns(ty, site), ()
        data = self.ops.Array(f"slice{self.serial}", self.ops.IntSort(), self.ops.IntSort())
        self.tables.elements[f"slice{self.serial}"] = ty
        if self.program.quantified and not labels:
            lo, hi = (0, 1) if ty == "Bool" else self.program.bounds[ty]
            i = self.ops.Int("cell")
            return data, (self.ops.ForAll(i, self.ops.And(lo <= data[i], data[i] <= hi)),)
        return data, ()

    def rewritten(self, view, site):
        """The same elements after somebody wrote to any of them.

        The length stays the very same term. No contract or invariant has
        to say that it is unchanged. Count from zero, so that a claim about
        every element does not carry the offset of a lent range.
        """
        self.serial += 1
        if self.serial > 4096:
            self.reject(site, "proof_limit", "too many symbolic values")
        data, typed = self.cells(view.element, view.labels, site)
        self.add(*typed)
        return replace(view, data=data, start=self.ops.IntVal(0), reads=[], literal=None, encoding=None, parts=())

    def final(self, ty, mode, before, site):
        """Any value that a call can leave in a writable parameter."""
        return self.rewritten(before, site) if mode == "exclusive_slice" else self.fresh(ty, site)

    def parameter(self, name, ty, mode, site):
        """Any argument that a caller can pass."""
        if mode in ("borrowed", "exclusive_slice"):
            value = self.borrowed(ty, site)
            if mode == "borrowed":
                return value
            self.locals[name] = "0V"+ty
            return replace(value, start=self.ops.IntVal(0), fixed=True)
        if mode == "exclusive":
            self.locals[name] = ty
        return self.fresh(ty, site)

    def element_limit(self, ty):
        if ty in self.program.records:
            return self.program.storage["element_limits"][ty]
        return storage.limit(self.program.bounds, ty, self.program.static.types)

    def borrowed(self, ty, site, *, owner=False):
        labels = self.element_labels(ty, site)
        length = self.fresh("usize", site)
        start = self.ops.Int(f"start{self.serial}")
        self.tables.starts.add(f"start{self.serial}")
        data, typed = self.cells(ty, labels, site)
        self.add(start == 0)
        # Only typed vector storage has the slop_grow_array size bound.
        # Byte strings include files, stdin, literals and subranges.
        if ty != "u8" or owner:
            self.add(length <= self.element_limit(ty))
        self.add(*typed)
        return Slice(ty, data, start, length, [], labels=labels)

    def literal(self, data):
        if data not in self.literals:
            self.literals[data] = Slice("u8", byte_logic.literal_array(self.ops, data), self.ops.IntVal(0),
                                        self.ops.IntVal(len(data)), [], data)
        return self.literals[data]

    def trace(self, site):
        # A trace can span several writes and may exceed a single usize.
        # Its length is a nonnegative mathematical integer.
        self.serial += 1
        if self.serial > 4096:
            self.reject(site, "proof_limit", "too many symbolic values")
        size = self.ops.Int(f"trace_length{self.serial}")
        data = self.ops.Array(f"trace{self.serial}", self.ops.IntSort(), self.ops.IntSort())
        self.tables.elements[f"trace{self.serial}"] = "u8"
        start = self.ops.Int(f"trace_start{self.serial}")
        i = self.ops.Int("trace_byte")
        self.add(start == 0, size >= 0, self.ops.ForAll(i, self.ops.And(0 <= data[i], data[i] <= 255)))
        return Slice("u8", data, start, size, [])

    def add_streams(self, fn, env, site):
        effects = self.program.output
        for stream in effects.used[fn.symbol]:
            env[stream] = self.trace(site) if stream in effects.writes[fn.symbol] else self.literal(b"")

    def fresh(self, ty, site):
        if ty == "Bytes":
            return self.borrowed("u8", site)
        if item := storage.element(ty):
            return self.borrowed(item, site, owner=True)
        if ty in self.program.options:
            _, element = self.program.options[ty]
            return Option(ty, self.fresh("Bool", site), self.fresh(element, site))
        if ty in self.program.results:
            success, error = self.program.results[ty]
            return Outcome(self.fresh("Bool", site), self.fresh(success, site), self.fresh(error, site))
        if ty in self.program.records:
            value = data_types.Product(ty, {k: self.fresh(t, site) for k, t in self.program.records[ty].items()})
            # Inputs and results of already checked calls are well-formed.
            # Private fields cannot be lent for mutation. Every construction
            # in every body must establish this property under its path guard.
            owner = self.program.layouts[ty]
            rule = owner.invariant
            if rule:
                # Check definedness on arbitrary fields once, before the
                # invariant itself can establish a bound on those fields.
                defining = self.fn is owner
                if defining:
                    self.initial = value
                self.add(self.predicate(rule, value, owner=owner, check_reads=defining))
            return value
        self.serial += 1
        if self.serial > 4096:
            self.reject(site, "proof_limit", "too many symbolic values")
        name = f"v{self.serial}"
        if ty in self.program.static.types:
            return self.program.static.arbitrary(self, site, ty, name)
        if ty in self.program.markers:
            return Marker(ty)
        if ty in self.program.unions:
            cases = self.program.unions[ty]
            tag = self.ops.Int(name)
            self.add(0 <= tag, tag < len(cases))
            return Union(ty, tag, {k: self.fresh(t, site) if t else None for k, t in cases.items()})
        if ty == "Bool":
            return self.ops.Bool(name)
        if ty not in self.program.bounds:
            self.unsupported(site, f"type {ty}")
        if ty == "u64" and self.words.sets:
            return self.words.variable(name)
        x = self.ops.Int(name)
        lo, hi = self.program.bounds[ty]
        self.add(lo <= x, x <= hi)
        return x

    def terms(self, facts):
        if self.products is not None:
            facts = self.products.hide(*facts)
        # Reduce reads through concatenation and decimal formatting before
        # the array solver sees them. This is an exact rewrite, including
        # under a quantifier over a symbolic output position.
        if self.program.output.expand:
            facts = [self.ops.simplify(f, blast_select_store=True, expand_select_ite=True) for f in facts]
        return facts if self.context is None else [t.translate(self.context) for t in facts]

    def add(self, *facts):
        # A checked local retry needs the original terms, before hiding products.
        self.facts.extend(facts)
        if self.solver is not None:
            self.solver.add(*self.terms(facts))

    def certify(self, step, site, *rest, **options):
        """Take one step of a certificate. A question that stays open names its place in the source."""
        from .certificates import Failure
        try:
            return step(self.fn, site, *rest, **options)
        except Failure as exc:
            if exc.fields["code"] == "certificate_open":
                exc.fields = {**exc.fields, **self.program.place(self.fn, site or self.fn.node)}
            raise

    def check(self, solver, *terms):
        """Running out of memory leaves a question open, just like running out of steps."""
        try:
            return solver.check(*terms)
        except self.ops.Z3Exception as exc:
            if "out of memory" not in str(exc):
                raise
            return self.ops.unknown

    def model(self, test, site, *assumptions, diagnostic=False, defer_failure=False, split_returns=False,
              about="settle this question", asked=None, existence_only=False):
        # A smaller counterexample after an established failure is only
        # for display. Do not spend proof resources on optional queries.
        evidence = None if diagnostic else self.program.evidence
        if evidence is not None:
            question = (*self.facts, test, *assumptions)
            if evidence.uses_kernel:
                return self.certify(evidence.decide, site, question)
        terms = self.terms((test, *assumptions))
        solver = self.solver
        # A caller asking only about existence needs no model unless a
        # certificate or an abstract count or product needs checking too.
        enough = existence_only and evidence is None and not self.counts.used and self.products is None
        if enough and site is not None and self.program.quantified:
            # A short input is a witness to the full question. The bounds
            # are assumptions for just this check. Any other answer means
            # we must still ask about inputs of every length.
            short = [v.length <= 2 for v in self.initial.values() if isinstance(v, Slice)]
            if short and self.check(solver, *terms, *self.terms(short)) == self.ops.sat:
                return True
        result = self.check(solver, *terms)
        if result == self.ops.unknown and self.program.quantified and self.program.writable_slices:
            from . import instances
            if evidence is not None:
                evidence.probe()
            if instances.impossible(self.ops, [*self.solver.assertions(), *terms[1:]], terms[0], OPTIONS["rlimit"]):
                result = self.ops.unsat
            slices = [v for v in self.initial.values() if isinstance(v, Slice)]
            if result == self.ops.unknown and slices and not defer_failure and not self.counts.used:
                # Such a question asks for an example. Look at slices of at
                # most one element before anything longer.
                probe = self.ops.Then("simplify", "propagate-values", "solve-eqs", "simplify", "smt",
                                      ctx=self.context).solver()
                probe.set(random_seed=0, rlimit=4*OPTIONS["rlimit"])
                probe.add(*self.solver.assertions(), *terms, *self.terms([v.length <= 1 for v in slices]))
                if evidence is not None:
                    evidence.probe()
                if self.check(probe) == self.ops.sat:
                    result, solver = self.ops.sat, probe
        expanded = (self.words.used or self.substituted) and self.program.logic in (LOGIC, "QF_NIA")
        dispatch = self.program.storage and self.program.storage.get("function_elements")
        if result == self.ops.unknown and (expanded or dispatch):
            # Simplify quantified table updates or substitute equalities
            # before splitting words. Keep the original facts and guards.
            # A second unknown still cannot discharge an obligation.
            passes = ("qe-light",) if dispatch else ("propagate-values", "solve-eqs", "simplify")
            solver = self.ops.Then("simplify", *passes, "smt", ctx=self.context).solver()
            solver.set(rlimit=OPTIONS["rlimit"])
            solver.add(*self.solver.assertions(), *terms)
            if evidence is not None:
                evidence.probe()
            result = self.check(solver)
        if result == self.ops.unknown and self.program.second_look:
            # The answers to earlier questions can lead this one astray. Ask
            # a new solver, which sees the same facts and nothing else.
            solver = self.ops.SolverFor(self.program.logic, ctx=self.context)
            solver.set(**OPTIONS)
            solver.add(*self.solver.assertions(), *terms)
            if evidence is not None:
                evidence.probe()
            result = self.check(solver)
        # A merged return can put a large choice inside a quantified
        # read. Retry the full question under each of a few path guards.
        # Their complement covers the fallthrough and any other returns,
        # even if the guards overlap or do not describe all paths.
        if result == self.ops.unknown and split_returns and self.program.quantified and self.returns:
            guards = [taken for taken, _ in self.returns[:8]]
            guards.append(self.ops.Not(self.ops.Or(*guards)))
            solver = self.solver
            for guard in self.terms(guards):
                if evidence is not None:
                    evidence.case_probe()
                result = self.check(solver, *terms, guard)
                if result != self.ops.unsat:
                    break
        model = solver.model() if result == self.ops.sat else None
        if result == self.ops.unknown and (self.words.used or self.substituted):
            model = bit_logic.small_witness(self.ops, self.solver, terms)
        if result == self.ops.unknown and self.program.quantified and self.heads and defer_failure:
            # Small lengths cannot expose index-sum overflow. Try uniform
            # bytes at any length, retaining the entire original question.
            # Assert the equalities up front so Z3 can substitute them
            # before instantiating quantifiers. Only a witness is useful.
            arrays = [v.data for v in self.initial.values() if isinstance(v, Slice) and v.element == "u8"]
            if arrays and not self.counts.used:
                zeros = self.ops.K(self.ops.IntSort(), self.ops.IntVal(0))
                probe = self.ops.SolverFor(self.program.logic, ctx=self.context)
                probe.set(**OPTIONS)
                probe.add(*self.solver.assertions(), *terms, *self.terms([a == zeros for a in arrays]))
                if evidence is not None:
                    evidence.probe()
                if self.check(probe) == self.ops.sat:
                    model = probe.model()
        reason = None
        if result == self.ops.unknown and model is None and (site is not None or evidence is not None):
            if defer_failure or not self.counts.used:
                example = self.small_case(test, assumptions, evidence)
                if example is not None:
                    if evidence is not None and not defer_failure:
                        if not self.certify(evidence.record, site, question, example):
                            return None
                    return example
            result, model, reason = self.ask_again(terms, evidence)
            if result != self.ops.unknown:
                self.program.retry_routes.add("z3")
            elif not diagnostic and not self.counts.used:
                from . import certificates, second_tries
                work = self.program.second_look
                if not work and self.fn.symbol not in self.program.local_retries and second_tries.WAYS:
                    self.program.local_retries.add(self.fn.symbol)
                    work = second_tries.LOCAL_WORK
                if work:
                    question = (*self.facts, test, *assumptions)
                    kind, found = certificates.answer(question, work)
                    if kind == "refutation":
                        self.program.retry_routes.add("local_ranges")
                        result = self.ops.unsat
                    elif kind == "witness" and existence_only and (evidence is None or evidence.ranges):
                        # A range witness establishes existence. Scalar and
                        # lowered slice certificates need a model to fill in
                        # their variables, just like the exit status checker.
                        if evidence is not None:
                            self.certify(evidence.record, site, question, found)
                        self.program.retry_routes.add("local_ranges")
                        return True
        if model is not None:
            if enough:
                # Copying even an unread model into the shared context moves
                # Z3's fresh-name counter for unrelated functions.
                return True
            if self.context is not None:
                model = model.translate(test.ctx)
            if self.products is not None and not self.products.confirm(model, (*self.facts, test, *assumptions)):
                model, result, reason = None, self.ops.unknown, "it depends on a product of too many unknowns"
        if model is not None:
            if evidence is not None and not defer_failure:
                if not self.certify(evidence.record, site, question, model):
                    # A checked refutation can rule out an abstract count.
                    return None
            elif not diagnostic and self.counts.used:
                # An abstract count cannot establish nonvacuity. A checked
                # refutation can also rule out a spurious counterexample.
                try:
                    possible = tally.possible((*self.facts, test, *assumptions), model)
                except ValueError as exc:
                    if defer_failure:
                        return model  # Still reject the unproved obligation.
                    if site is None:
                        return None  # An optional coverage probe can fail.
                    self.reject(site, "unknown", "could not validate a byte count witness", detail=str(exc))
                if not possible:
                    if evidence is not None:
                        self.certify(evidence.record, site, question, None)
                    return None
            return model
        if result == self.ops.unsat:
            if evidence is not None:
                self.certify(evidence.record, site, question, None)
            return None
        if site is not None or evidence is not None:
            self.undecided(site or self.fn.node, reason or "steps", about, asked)
        return None

    def small_case(self, test, assumptions, evidence):
        """Look for a counterexample with small numbers. An empty search proves nothing."""
        # Finding one can be expensive with an arbitrary loop head or
        # several related byte counts. A bounded one refutes the full claim.
        if not self.program.quantified:
            return None
        states = (self.initial, self.heads[-1][2]) if self.heads else (self.initial,)
        small = [v.length if isinstance(v, Slice) else v
                 for state in states
                 for v in state.values() if isinstance(v, Slice) or self.ops.is_int(v)]
        if not small:
            return None
        if evidence is not None:
            evidence.probe()
        bounds = self.ops.And(*(self.ops.And(-4 <= x, x <= 4) for x in small))
        return self.model(test, None, *assumptions, bounds, diagnostic=True)

    def ask_again(self, terms, evidence):
        """Spend more steps, in other ways, on a question that the first try left open."""
        from . import second_tries
        limit = OPTIONS["rlimit"]
        used = self.program.retry_steps.get(self.fn.symbol, 0)
        result, model, steps, reason = second_tries.ask(
            [*self.solver.assertions(), *terms], self.program.logic, limit,
            second_tries.FUNCTION*limit-used, evidence.probe if evidence is not None else None)
        self.program.retry_steps[self.fn.symbol] = used+steps
        return result, None if model is None else model.translate(self.solver.ctx), reason

    def undecided(self, site, reason, about, asked):
        """Say that the solver gave up and what to try. Nobody knows yet if the program is right."""
        limit = {"steps": "ran out of steps", "memory": "ran out of memory",
                 "function": "used up all its steps for this function"}.get(reason)
        if asked and asked["obligation"] == "storage_limit":
            why = f"The solver {limit}" if limit else f"The solver could not prove the allocation fits because {reason}"
            self.reject(site, "unknown", f"{about}. {why}", detail=reason, **asked,
                        help="Limit the length of the input with requires or the length of the vector with an invariant.")
        if not limit:
            self.reject(site, "unknown", f"solver could not decide this obligation because {reason}",
                        detail=reason, **(asked or {}))
        advice = {}
        if about in ("find an input that meets the requires clauses", "find a result that this contract rules out"):
            advice["help"] = "Slop hasn't checked the body yet. Try a simpler contract or add a lemma."
        if asked:
            rule = "put the rule behind this claim in a lemma and apply it here with prove."
            if reason == "function":
                tip = "Move part of this function into a helper with its own contract."
            elif self.heads:
                tip = "Add an invariant with what this claim needs from the loop, or " + rule
            else:
                tip = rule.capitalize()
            advice = {**asked, "help": f"Your code may still be right. {tip}"}
        self.reject(site, "unknown", f"solver could not decide this obligation. It {limit} before it could {about}",
                    detail=reason, **advice)

    def settles(self, kind, test, site, *more):
        """Whether this question surely has a witness or a refutation. An open one leaves no trace."""
        facts = (*self.tables.local, *more)

        def ask():
            return self.model(test, site, *facts, existence_only=True) is not None

        evidence = self.program.evidence
        try:
            if evidence is not None:
                return evidence.optional(self.fn, site, (*self.facts, test, *facts), kind, ask)
            return ask() == (kind == "witness")
        except Rejected:
            return False

    def claim(self, clause, env, old, *, guard=None):
        """A claim to prove. An all(..) that has to hold can speak about one arbitrary index instead."""
        self.polarity = 1 if definitions.uses(self.program, clause) else None
        try:
            return self.predicate(clause, env, old, guard=guard)
        finally:
            self.polarity = None

    def slice_witness(self, model, violation, node):
        inputs = [v for v in self.initial.values() if isinstance(v, Slice)]
        if not inputs:
            return model
        # A satisfying assignment can have an enormous length. Prefer a
        # short example without restricting the original proof or losing
        # the first witness when an optional follow-up is inconclusive.
        lengths = (0, 1, 2, 4, 8)
        for limit in lengths:
            if all(values(model, x.length) <= limit for x in inputs):
                break
            short = self.ops.And(*(x.length <= limit for x in inputs))
            smaller = self.model(violation, None, *self.tables.local, short, diagnostic=True)
            if smaller is not None:
                model = smaller
                break
        else:
            # An incremental solver can leave a short input undecided even
            # after finding a violation on a slice far too long to replay.
            # Pin lengths and try zero offsets before solving from scratch.
            # Only a witness for the original violation can replace it.
            if (self.program.quantified and isinstance(self.fn, Function) and
                    any(values(model, x.length) > 128 for x in inputs)):
                fixed = [x.length == lengths[-1] for x in inputs]
                fixed.extend(self.initial[k] == 0 for k, ty, mode in self.fn.params
                             if ty == "usize" and mode == "values")
                facts = (*self.facts, violation, *self.tables.local, *fixed)
                probe = self.ops.SolverFor(self.program.logic, ctx=self.context)
                probe.set(rlimit=10*OPTIONS["rlimit"], random_seed=0)
                probe.add(*self.terms(facts))
                if self.check(probe) == self.ops.sat:
                    found = probe.model().translate(violation.ctx)
                    if self.products is None or self.products.confirm(found, facts):
                        model = found
        # Prefer small cell values too, while keeping any short lengths.
        if any(x.reads for x in inputs):
            sizes = [x.length == values(model, x.length) for x in inputs]
            bits = [self.ops.And(-1 <= a[i], a[i] <= 1) for x in inputs
                    for a in (x.data.leaves() if isinstance(x.data, storage.Columns) else (x.data,)) for i in x.reads]
            smaller = self.model(violation, None, *self.tables.local, *sizes, *bits, diagnostic=True)
            if smaller is not None:
                model = smaller
        if self.program.quantified:
            # Whole-range predicates also observe indices not explicitly
            # selected in the tree. Keep the solver's complete model.
            return model
        # Materialize all inputs before replacing any array. A read on
        # one slice may select the index to observe on a different slice.
        arrays = [(x.data, x.concrete(model)) for x in inputs]
        for data, cells in arrays:
            model.update_value(data, cells)
        if not self.ops.is_true(model.eval(violation, model_completion=True)):
            self.reject(node, "unknown", "could not reconstruct a slice witness")
        return model

    def prove(self, condition, node, code, message, *, args=None, outcome=None, **extra):
        self.obligations += 1
        violation = self.ops.Not(condition)
        if self.in_parts(condition, node):
            return
        broad = [fact for fact, _ in self.tables.broad]
        if broad and self.settles("refutation", violation, node, *broad):
            return
        asked = {"obligation": code, **{k: extra[k] for k in ("goal", "callee", "contract_file", "record") if k in extra}}
        model = self.model(violation, node, *self.tables.local, defer_failure=True, split_returns=(code == "postcondition"),
                           about=message if code == "storage_limit" else f"rule out this problem ({message})", asked=asked)
        if model is None:
            return
        if self.program.replaying:
            # The kernel has already established a violation. Display
            # the checked assignment on fresh searches only. A saved
            # certificate must never trigger search during replay.
            evidence = self.program.evidence
            if evidence is not None and not evidence.replaying:
                from . import local_witness
                try:
                    row = evidence.questions[-1]
                    model = local_witness.assignment((*self.facts, violation, *self.tables.local), row["witness"])
                    model = self.confirmed(model, violation, node, code, message, extra, outcome)
                    extra.update(self.counterexample(model, condition, args, outcome))
                except (ValueError, RecursionError, KeyError, TypeError, IndexError, AttributeError):
                    # A display limit cannot replace or reverse the source error.
                    pass
            self.reject(node, code, message, **extra)
        if self.heads:
            # Try a readable counterexample after failure. Inconclusive
            # shrinking never changes the verdict or discards a witness.
            operands = [v for state in (self.initial, self.heads[-1][2])
                        for v in state.values() if self.ops.is_int(v)]
            if operands:
                for cap in (1, 3, 8, 16, 255):
                    small = self.model(violation, None, *self.tables.local, self.ops.And(
                        *[self.ops.And(-cap <= term, term <= cap) for term in operands]), diagnostic=True)
                    if small is not None:
                        model = small
                        break
        model = self.confirmed(self.slice_witness(model, violation, node), violation, node, code, message, extra, outcome)
        if self.program.evidence is not None:
            # Only this path rejects a satisfying assignment. Try recording
            # the small example, but always report the original violation.
            self.certify(self.program.evidence.record, node, (*self.facts, violation, *self.tables.local), model, failure=True)
        try:
            extra.update(self.counterexample(model, condition, args, outcome))
        except ValueError as exc:
            extra["detail"] = str(exc)  # The claim is still false, even if this case is too large to show.
        self.reject(node, code, message, **extra)

    def in_parts(self, condition, node):
        """Certify a range after a store as two questions. If either fails, ask the whole one instead."""
        evidence = self.program.evidence
        if evidence is None or not self.program.writable_slices or self.counts.used:
            return False
        from . import instances, range_split
        from .focus_proof import Failure
        questions = [*range_split.questions(self.ops, self.facts, condition)]
        if not questions or not evidence.expects(self.fn, node, questions[0]):
            return False
        before = evidence.mark_split()
        failed = False
        try:
            for question in questions:
                if evidence.uses_kernel:
                    failed = self.certify(evidence.decide, node, question) is not None
                elif not self.certify(evidence.refute, node, question):
                    *facts, goal = self.terms(question)
                    evidence.probe()
                    failed = not instances.impossible(self.ops, facts, goal, OPTIONS["rlimit"])
                    if not failed:
                        self.certify(evidence.record, node, question, None)
                if failed:
                    break
            else:
                return True
        except (Failure, Rejected):
            if evidence.replaying:
                raise
        evidence.rewind_split(before)
        return False

    def confirmed(self, model, violation, node, code, message, extra, outcome):
        """A failing case in which every recursive function has its real value."""
        from . import outcomes

        lists = [v.length for v in self.initial.values() if isinstance(v, Slice)] if self.tables.arrays else ()
        for most in (8, definitions.WIDE):
            if any(values(model, size) > most for size in lists):
                model = self.another(violation, [size <= most for size in lists]) or model
        known = [size <= definitions.WIDE for size in lists]
        first = detail = None
        for _ in range(CORRECTIONS):
            try:
                wrong = definitions.mistakes(self, model)
                if not wrong and not definitions.forbidden(self, model):
                    if code == "postcondition" and definitions.permits(self, model, node, outcome):
                        detail = "the proposed example satisfies this postcondition when the recursive calls run"
                        break
                    return model
                if wrong and first is None:
                    first = wrong[0]
                same = [fact for name, term in self.initial.items()
                        for fact in outcomes.fixed(self.ops, term, values(model, term))]
                if wrong:
                    # The same inputs can still break the claim. If not, try others.
                    known += [fact for mistake in wrong for fact in definitions.corrected(self, *mistake)]
                    model = self.another(violation, [*known, *same]) or self.another(violation, known)
                else:
                    known.append(self.ops.Not(self.ops.And(*same)))
                    model = self.another(violation, known)
                if model is None:
                    break
            except (Rejected, ValueError):
                if first is None:
                    detail = "Slop could not finish evaluating a recursive call for this example"
                break
        if detail:
            extra["detail"] = detail
            self.reject(node, code, message, **extra)
        self.reject(node, code, definitions.unconfirmed(*first) if first else definitions.UNCONFIRMED+
                    "Every one that Slop tried breaks a requires clause. A fact about a function in that clause is missing", **extra)

    def another(self, violation, known):
        """An example for a message. It never decides anything."""
        if not self.program.replaying:
            return self.model(violation, None, *self.tables.local, *known, diagnostic=True)
        from . import certificates, local_witness
        question = (*self.facts, violation, *self.tables.local, *known)
        kind, found = certificates.answer(question, 3*certificates.OPTIONAL_WORK, replaying=True)
        return local_witness.assignment(question, found) if kind == "witness" else None

    def counterexample(self, model, condition, args, outcome):
        model, extra = self.words.reading(model, complete=True), {}
        if args is not None:
            extra["arguments"] = values(model, args)
        if outcome is not None:
            extra["outcome"] = values(model, outcome)
        # A callee's contract can allow more than its particular body does.
        # Never present arbitrary allowed outputs as observed executions.
        active = [call.target for call in self.calls if values(model, call.guard)]
        heads = [{"start": loop.start, "values": values(model, state)}
                 for guard, loop, state in self.heads if values(model, guard)]
        if active:
            extra["contract_calls"] = [target.name for target in active]
            missing = [target.name for target in active if not target.public and not target.post
                       and target.symbol not in self.program.definitions]
            if missing:
                extra["missing_contracts"] = list(dict.fromkeys(missing))
        summaries = [name for path, name in self.reductions if values(model, path)]
        losses = [{"worker": name, "unconfirmed_from": values(model, start)}
                  for path, name, start in self.losses if values(model, path)]
        witness = "input"
        if self.windows:
            _, worker, lo, hi = self.windows[-1]
            extra["chunk"] = {"worker": worker, "start": values(model, lo), "end": values(model, hi)}
            witness = "chunk"
        elif heads:
            extra["loop_heads"] = heads
            witness = "induction"
        elif losses:
            extra["worker_losses"] = losses
            witness = "supervision"
        elif summaries:
            extra["bounded_workers"] = summaries
            witness = "reduction"
        elif self.counts.used and not self.program.replaying:
            # Local witnesses already checked all prefix counts exactly.
            witness = "count"
        elif active:
            extra["replay"] = Replay(self.program, model, self.words).explain(self.initial, self.calls, condition)
            witness = "contract"
        return dict(inputs=values(model, self.initial), witness=witness, **extra)

    def enter(self):
        """Any arguments that a caller can pass."""
        f = self.fn
        for name, ty, mode in f.params:
            if (mode not in ("values", "borrowed", *WRITABLE) and
                    not (mode == "shared" and (storage.element(ty) or ty in self.program.records))):
                self.unsupported(f.node.args[1], f"parameter mode {mode}")
            self.initial[name] = self.parameter(name, ty, mode, f.node.args[1])

    def outcome(self):
        """Any result and final contents of the right types."""
        f, possible = self.fn, self.initial.copy()
        for name, ty, mode in f.params:
            if mode in WRITABLE:
                possible[name] = self.final(ty, mode, self.initial[name], f.node.args[1])
        if f.result != "Unit":
            possible["out"] = self.fresh(f.result, f.node.args[2])
        # Consider other possible bodies here. A promise of silence rules out
        # printing even if the current body never writes to that stream.
        for stream in self.streams:
            possible[stream] = self.trace(f.node)
        return possible

    def verify(self):
        f = self.fn
        # The native driver reads the input before calling the body.
        # Calls in the body must still have a supported contract or model.
        allowed = {"state", "io", "alloc"} if f.stdin else {"state"}
        if self.program.storage or self.program.data["target"] is None:
            allowed.add("alloc")
        if f.symbol in self.program.dispatchers:
            allowed.update(("alloc", "parallel"))
        if f.symbol in self.program.supervisors:
            allowed.update(("io", "process", "clock"))
        if self.streams:
            allowed.add("io")
        if set(f.effects) - allowed:
            self.reject(f.node.args[0], "unsupported_effect", "this effect has no proof model",
                        effects=f.effects)
        self.enter()
        for clause in f.pre:
            self.precondition = clause
            self.add(self.predicate(clause, self.initial, check_reads=True))
            self.precondition = None
        if not self.possible(f.pre):
            self.reject(f.pre[0] if f.pre else f.node, "empty_domain", "no input meets the precondition")

        if f.measures:
            self.rank = self.measure(f, self.initial, self.ops.BoolVal(True))
            self.prove(self.rank >= 0, f.measures[0], "negative_measure",
                       "a termination measure must be nonnegative", outcome={"rank": self.rank})
            if (f.symbol in self.program.recursive and self.program.frame_budget
                    and (f.public or f.symbol == "main")):
                self.frame_check(f, self.rank, f.measures[0], self.ops.BoolVal(True))

        # Would every well-typed outcome already satisfy this contract?
        # Check against arbitrary result and write slots, before using the
        # body. A vacuous postcondition cannot justify a behavioral claim.
        possible = self.outcome()
        if self.program.definitions:
            self.tables.spare = definitions.unknowns(self, possible)-definitions.unknowns(self, self.initial)
        promises = [self.predicate(c, possible, self.initial, check_reads=True) for c in f.post]
        contract = self.ops.And(*promises)
        # A lemma has no outputs. Its claim about inputs must be proved
        # below, using any intermediate steps in the body.
        check_contract = bool(f.post) and f.symbol not in self.program.equations.lemmas
        vacuous = check_contract and not self.restricts(contract, possible)
        empty = self.empty_clause(promises) if check_contract and not vacuous else None

        self.default = possible.get("out")
        env = self.initial.copy()
        for stream in self.streams:
            env[stream] = self.literal(b"")
        result = self.body(f.body, env, self.ops.BoolVal(True), f.result != "Unit")
        changes = self.outputs(env, result)
        exits = self.live
        for taken, change in self.returns:
            changes = merge(self.ops, taken, change, changes)
            exits = self.ops.Or(exits, taken)
        after = {**self.initial, **changes}
        for clause in f.post:
            promise = self.claim(clause, after, self.initial)
            # A symbolic back edge is neither a normal nor an early exit.
            if self.heads:
                promise = self.ops.Implies(exits, promise)
            self.prove(promise, clause, "postcondition",
                       "the result can violate the postcondition", goal=self.program.source(f, clause),
                       outcome=changes)
            self.tables.settle()
        if d := self.program.definitions.get(f.symbol):
            for promise in definitions.bound(self, d, self.initial, after["out"]):
                self.prove(promise, f.node.args[0], "automatic_bound",
                           f"the steps of {f.name} do not lead to the limits that Slop expected", outcome=changes)
            self.obligations += definitions.learn(self, d)
        self.check_output_coverage(possible, contract, after, exits)
        # Give a broken promise or an unconstrained output priority.
        if empty is not None:
            self.reject(empty, "empty_clause", "this clause is true for every well-typed result",
                        goal=self.program.source(f, empty))
        # A build can drop these overflow checks. Do not infer a range proof
        # from the absence of an error in code that this walk never visited.
        for site in checked_arithmetic(f.body):
            if id(site) not in self.ranged:
                self.unsupported(site, "arithmetic outside the checked paths")
        self.program.bodies[f.symbol] = Body(self.initial, changes, self.calls)
        return f.report(self.program, self.obligations, vacuous)

    def possible(self, clauses, *, inputs=None):
        """Can any input meet these requires clauses?"""
        if not any(definitions.uses(self.program, clause) for clause in clauses):
            return self.model(self.ops.BoolVal(True), self.fn.node, existence_only=True,
                              about="find an input that meets the requires clauses") is not None
        yes = self.ops.BoolVal(True)
        return definitions.example(self, clauses[0], lambda probe, after: yes, lambda: yes,
                                   "found no short input that meets the precondition", inputs=inputs)

    def restricts(self, contract, possible):
        """Does the contract rule out any outcome at all?"""
        f, program = self.fn, self.program
        if not any(definitions.uses(program, clause) for clause in (*f.pre, *f.post)):
            return self.model(self.ops.Not(contract), f.post[0], existence_only=True,
                              about="find a result that this contract rules out") is not None
        if list(f.output_slots) == ["out"] and f.result in (*program.bounds, "Bool") and proof_calls.equation(f):
            return True  # Any other number breaks out==..
        plain = [clause for clause in f.post if not definitions.uses(program, clause)]
        if plain and not any(definitions.uses(program, clause) for clause in f.pre) and self.settles(
                "witness", self.ops.Not(self.ops.And(*[self.predicate(c, possible, self.initial) for c in plain])), plain[0]):
            return True

        def broken(check, after):
            return check.ops.Not(check.ops.And(*[check.claim(c, after, check.initial) for c in f.post]))

        return definitions.example(self, f.post[0], broken, lambda: broken(self, possible),
                                   "found no short example that this contract rules out")

    def empty_clause(self, promises):
        """Look for a tautology under the input and type constraints alone."""
        # A generic clause can rule out a result at one type but not another.
        # Certificate replay uses no Z3 and keeps the whole-contract check.
        if self.fn.template or self.solver is None:
            return None
        parts = [part for clause, term in zip(self.fn.post, promises)
                 for part in conjuncts(clause.args[0], term)]
        if len(parts) < 2:
            return None
        # An optional diagnostic must not consume the proof's budget or
        # change the names (and witnesses) Z3 picks for later questions.
        context = self.ops.Context()
        solver = self.ops.SolverFor(self.program.logic, ctx=context)
        solver.set(**{**OPTIONS, "rlimit": OPTIONS["rlimit"] // 5})
        solver.add(*(fact.translate(context) for fact in self.facts))
        tests = [self.ops.Not(term.translate(context)) for _, term in parts]
        # One outcome can often break all the clauses at once. An unknown
        # answer never justifies rejecting one.
        if self.check(solver, *tests) != self.ops.sat:
            for (node, _), test in zip(parts, tests):
                if self.check(solver, test) == self.ops.unsat:
                    return node
        return None

    def check_output_coverage(self, possible, contract, actual, exits):
        f = self.fn
        writes = self.program.output.writes[f.symbol]
        if not self.streams and f.symbol not in self.program.check_slots:
            return

        counted = any(definitions.uses(self.program, c) for c in (*f.pre, *f.post))

        def check(name, make, *, stream=False):
            other = make(self)
            # Hold inputs and all other outputs fixed. Only clauses naming
            # this output can change, but the original outcome must meet
            # *every* clause. For example out==0 makes out==0 || x==1
            # impose no restriction on x.
            rules = [c for c in f.post if any(n.kind == "NAME" and n.text == name for n in preorder(c))]

            def violates(env):
                changed = {**env, name: other}
                return self.ops.Not(self.ops.And(*[self.predicate(c, changed, self.initial) for c in rules]))

            # The body just proved the whole contract on every exit. Try
            # that solution first to avoid synthesizing formatted arrays.
            if rules and counted:
                def spare(check, after):
                    changed = {**after, name: make(check)}
                    return check.ops.And(*[check.predicate(c, after, check.initial) for c in f.post], check.ops.Not(
                        check.ops.And(*[check.claim(c, changed, check.initial) for c in rules])))

                if name == "out" and proof_calls.equation(f) or definitions.example(
                        self, rules[0], spare, lambda: spare(self, possible),
                        f"found no short example that shows how the contract limits {name}"):
                    return
            elif rules:
                if self.model(self.ops.And(exits, violates(actual)), None, existence_only=True) is not None:
                    return
                # Another permitted outcome might distinguish this output.
                if self.model(self.ops.And(contract, violates(possible)), rules[0], existence_only=True,
                              about=f"find a change to {name} that this contract rules out") is not None:
                    return
            # Point to a redundant clause, or the declaration if the
            # contract leaves the parameter or return value out entirely.
            site = rules[0] if rules else next((arg for group in f.node.args[1].args
                                               for arg in group.args[:-1] if arg.text == name), f.node.args[2])
            message = f"the contract does not constrain {name}"
            if stream:
                self.reject(site, "vacuous_output", message, stream=name)
            self.reject(site, "vacuous_postcondition", message, output=name)

        for name in writes:
            if not any(output_logic.defines(rule, name) for rule in f.post):
                check(name, lambda check: check.trace(f.node), stream=True)
        if f.public or f.symbol == "main":
            slots = {name: (ty, mode) for name, ty, mode in f.params if mode in WRITABLE}
            if f.result != "Unit":
                slots["out"] = f.result, "values"
            for name, (ty, mode) in slots.items():
                check(name, lambda check: check.final(ty, mode, check.initial.get(name), f.node))

    def equation(self, fn, actual):
        """The value that a checked equation gives for these arguments."""
        # The definition was checked for all allowed inputs. As at an ordinary
        # call, reuse its definedness proof when substituting the arguments.
        previous = self.scope
        self.scope = fn
        try:
            return self.expr(self.program.equations.values[fn.symbol], actual, None, old=actual)
        finally:
            self.scope = previous

    def measure(self, fn, env, guard=None):
        previous = self.scope
        self.scope = fn
        try:
            term = fn.measures[0].args[0]
            return self.integer(self.expr(term, env, None, logic=guard), term)
        finally:
            self.scope = previous

    def frame_check(self, target, rank, site, path):
        if self.fn.symbol in self.program.unused:
            return
        budget = self.program.frame_budget
        advice = ""
        if target.symbol in self.program.definitions:
            advice = f". Compute it with a loop in a second function that promises out=={target.base}(..)"
            if target is self.fn:
                advice = f", because pub lets any code call it{advice} and leave pub out here"
        self.prove(self.ops.Implies(path, rank < budget), site, "recursion_limit",
                   f"{target.name} needs an initial rank below {budget} for this target{advice}",
                   callee=target.name, outcome={"rank": rank}, frames=budget,
                   contract_file=self.program.paths[target.file],
                   goal=self.program.source(target, target.measures[0]))

    def induction_call(self, node, target, actual, path):
        group = self.program.recursive.get(target.symbol)
        if group is None:
            return
        rank = self.measure(target, actual)
        if self.fn.symbol in group:
            # Prove descent before importing the callee's postcondition.
            self.prove(self.ops.Implies(path, self.ops.And(0 <= rank, rank < self.rank)), node,
                       "recursive_decrease", "a recursive call must decrease the measure",
                       callee=target.name, args=actual, outcome={"before": self.rank, "after": rank},
                       contract_file=self.program.paths[target.file],
                       goal=self.program.source(target, target.measures[0]))
        elif self.program.frame_budget:
            self.frame_check(target, rank, node, path)

    def predicate(self, clause, env, old=None, *, check_reads=False, owner=None, guard=None):
        # Establish totality once at the declaration, including for arbitrary
        # well-typed outputs. Calls can then substitute under their own guards.
        guard = self.ops.BoolVal(True) if check_reads else guard
        # Only facts written in this body see its proof bindings. A
        # callee's contract must never capture a name from the caller.
        if clause.kind in PROOF_ONLY and self.ghosts:
            env = env | self.ghosts
        # A substituted contract still sees its defining module's constructors.
        previous = self.scope
        self.scope = owner or self.fn
        try:
            return self.boolean(self.expr(clause.args[0], env, None, old, guard), clause)
        finally:
            self.scope = previous

    def boolean(self, value, node):
        if not self.ops.is_bool(value):
            self.reject(node, "expected_bool", "expected a Boolean condition")
        return value

    def integer(self, value, node):
        if not self.ops.is_int(value):
            self.reject(node, "expected_integer", "expected an integer")
        return value

    def field(self, env, name):
        if isinstance(env, Slice) and name.text == "len":
            return env.length
        if not isinstance(env, dict) or name.text not in env:
            self.reject(name, "unknown_name", f"unknown name {name.text}")
        return env[name.text]

    def path(self, node):
        if node.kind in ("variable", "field", "length", "borrow_mut"):
            return [arg.text for arg in node.args]
        if node.kind == "project":
            return self.path(node.args[0]) + [node.args[1].text]
        self.reject(node, "expected_place", "expected a variable or record field")

    def looks_known(self, name, payload, logical):
        """Tell whether a pattern seems to test its payload for a case, function or constant, but names the payload instead.

        A body can use the name of a function for another kind of value. A promise about Some(limit) must not be about any Some.
        """
        file = self.scope.file
        return (name in ("Ok", "Err") or name in self.program.constructors[file]
                or isinstance(payload, Union) and name in payload.slots
                or isinstance(payload, Option) and name in ("Some", "None")
                or logical and name == "usize_max"
                or (logical or isinstance(payload, static_calls.Reference)) and self.program.declares(file, name))

    def empty_range(self, lo, hi, start, end, env):
        """Recognize bounds that leave no index for any input, even before solving."""
        if not literal(hi):
            return self.program.source(self.scope, lo) == self.program.source(self.scope, hi)
        if literal(lo):
            return end.as_long() <= start.as_long()
        # The parser also calls a signed record field named len a length.
        size = (lo.kind == "length" and isinstance(env.get(lo.args[0].text), Slice)
                or lo.kind == "project" and lo.args[0].kind == "slice" and lo.args[1].text == "len")
        return size and end.as_long() <= 0

    def match(self, node, env, path, old=None, returns=True, logic=None, expected=None):
        subject, *arms = node.args
        value = self.expr(subject, env, path, old, logic)
        prefix = ""
        if isinstance(value, Union):
            if value.ty not in self.program.visible_unions[self.scope.file]:
                self.reject(subject, "union_scope", "import the tagged union to match its variants")
            if path is not None:
                prefix = f"{self.program.union_decls[value.ty].file}_"
            cases = {label: (value.tag == i, data) for i, (label, data) in enumerate(value.slots.items())}
            issue = "union_pattern"
        elif isinstance(value, Option):
            self.option_owner(value.ty, subject)
            cases = {"Some": (value.present, value.payload), "None": (self.ops.Not(value.present), None)}
            issue = "option_pattern"
        elif isinstance(value, Outcome):
            cases = {"Ok": (value.ok, value.success), "Err": (self.ops.Not(value.ok), value.error)}
            issue = "result_pattern"
        else:
            self.reject(subject, "contract_type", "expected a tagged union, Result or Option")

        # Check the complete partition before using the last alternative as
        # the default. A shared arm contributes one body and one set of calls.
        pending = cases.copy()
        choices = []
        for arm in arms:
            pattern = arm.args[0]
            labels = pattern.args if pattern.kind == "alternatives" else (pattern,)
            tests = []
            payload = None
            for label in labels:
                name = label.text.removeprefix(prefix) if isinstance(value, Union) else arm.text
                if label.kind != "NAME" or not label.text.startswith(prefix) or name not in pending:
                    self.reject(label, issue, f"duplicate or unknown case {name}")
                test, payload = pending.pop(name)
                if len(labels) > 1 and payload is not None:
                    self.reject(label, issue, "shared cases cannot bind a payload")
                tests.append(test)
            if not tests or len(arm.args) != (3 if payload is not None else 2):
                self.reject(arm, issue, "wrong number of pattern bindings")
            local = env.copy()
            if payload is not None:
                binding = arm.args[1]
                if binding.text in env or path is not None and binding.text in self.ghosts:
                    self.reject(binding, issue, "payload binding hides an existing name")
                if self.looks_known(binding.text, payload, path is None):
                    self.reject(binding, "payload_name", f"{binding.text} would accept any payload here. "
                                "Choose a new name and test it in the arm")
                local[binding.text] = payload
            choices.append((tests[0] if len(tests) == 1 else self.ops.Or(*tests), arm.args[-1], local))
        if pending:
            self.reject(node, issue, f"missing case {next(iter(pending))}")

        branches = []
        for taken, body, local in choices:
            if path is None:
                result = self.expr(body, local, None, old, self.ops.And(logic, taken) if logic is not None else None,
                                   expected)
                first = branches[0][1] if branches else result
                scalars = self.ops.is_expr(result) and self.ops.is_expr(first) and result.sort() == first.sort()
                binary = (isinstance(result, Slice) and isinstance(first, Slice)
                          and result.element == first.element == "u8")
                nominal = (isinstance(result, (Union, Option, data_types.Product))
                           and type(result) is type(first) and first.ty == result.ty)
                if not (scalars or binary or nominal):
                    self.reject(node, "contract_type", "expected matching arm types")
            else:
                result = self.body(body, local, self.ops.And(path, taken), returns)
                if returns and result is None:
                    # A return or loop jump has no value in this arm. Its
                    # guard has already been removed from the continuation.
                    result = self.fresh(node.ty or self.fn.result, body)
            branches.append((taken, result, local))
        _, result, changes = branches.pop()
        for taken, item, local in reversed(branches):
            if returns:
                result = merge(self.ops, taken, item, result)
            if path is not None:
                for key in env:
                    changes[key] = merge(self.ops, taken, local[key], changes[key])
        if path is not None:
            for key in env:
                env[key] = changes[key]
        return result if returns else None

    def active(self, path):
        # An earlier evaluation, including a sibling operand, may have
        # returned an error. A path alone describes only enclosing branches.
        return path if self.ops.is_true(self.live) else self.ops.And(path, self.live)

    def outputs(self, env, value):
        changes = {key: env[key] for key, _, mode in self.fn.params if mode in WRITABLE}
        for stream in self.streams:
            changes[stream] = env[stream]
        if self.fn.result != "Unit":
            changes["out"] = self.default if value is None else value
        return changes

    def leave(self, taken, changes):
        self.returns.append((taken, changes))
        self.live = self.ops.And(self.live, self.ops.Not(taken))

    def propagate(self, node, value, path, env):
        source = self.program.results.get(node.args[0].ty)
        result = self.program.results.get(self.fn.result)
        if (not isinstance(value, Outcome) or not source or not result
                or source[0] != node.ty or source[1] != result[1]):
            self.unsupported(node, "incompatible Result propagation")
        # Guards are disjoint by construction. Retain the first payload
        # from an active failure, including when the two Ok types differ.
        failed = self.ops.And(self.active(path), self.ops.Not(value.ok))
        # An Err writes back everything changed up to this operand. Later
        # operands and the enclosing assignment run only on the Ok path.
        error = Outcome(self.ops.BoolVal(False), self.default.success, value.error)
        self.leave(failed, self.outputs(env, error))
        return value.success

    def explicit_integer(self, node, policy, value):
        left, _, right = node.args
        ty = left.ty
        if ty != right.ty or ty not in self.program.bounds:
            self.unsupported(node, f"explicit arithmetic on {ty}")
        lo, hi = self.program.bounds[ty]
        if policy == "?":
            payloads = self.program.results.get(node.ty)
            if not payloads or payloads[0] != ty or payloads[1] not in self.program.markers:
                self.unsupported(node, "fallible arithmetic without the matching Overflow marker")
            return Outcome(self.ops.And(lo <= value, value <= hi), value, Marker(payloads[1]))
        if node.ty != ty:
            self.unsupported(node, "inconsistent arithmetic width")
        if policy == "%":
            return lo + (value - lo) % (hi - lo + 1)
        return self.ops.If(value < lo, lo, self.ops.If(value > hi, hi, value))

    def divide(self, node, op, left, right, path, logic):
        denominator = node.args[-1]
        known = literal(denominator)
        floor = path is None and op in ("/", "%")
        if known:
            divisor = right.as_long()
            if not divisor:
                self.reject(denominator, "zero_divisor", "expected a nonzero divisor")
            if floor and divisor < 0:
                self.reject(denominator, "negative_divisor",
                            "logical / and % need a positive divisor. Use trunc_div or trunc_rem for either sign")
        else:
            divisor = right
            # Substitution reuses the declaration's definedness proof.
            # In bodies, a preceding ? or return may have left this path.
            guard = self.active(path) if path is not None else logic
            if guard is not None:
                self.prove(self.ops.Implies(guard, right != 0), denominator, "zero_divisor",
                           "the divisor can be zero", outcome={"divisor": right})
                if floor:
                    self.prove(self.ops.Implies(guard, right > 0), denominator, "negative_divisor",
                               "logical / and % need a positive divisor. Use trunc_div or trunc_rem for either sign",
                               outcome={"divisor": right})
        if floor or (path is not None and node.ty.startswith("u")):
            return ARITHMETIC[op](left, right)
        quotient, remainder = truncating_division(self.ops, left, divisor)
        if op in ("/", "trunc_div"):
            return quotient
        if path is not None and (not known or divisor == -1):
            # MIN % -1 traps even though its mathematical remainder is zero.
            lo, _ = self.program.bounds[node.ty]
            safe = self.ops.Or(left != lo, right != -1)
            self.prove(self.ops.Implies(self.active(path), safe), node, "out_of_range",
                       f"remainder needs a representable {node.ty} quotient", outcome={"quotient": quotient})
        return remainder

    def access(self, node, base, bounds, path, logic):
        if not isinstance(base, Slice):
            self.unsupported(node, "indexing a value other than a vector or slice")
        length = base.length
        if node.kind == "slice":
            lo, hi = bounds
            safe = self.ops.And(0 <= lo, lo <= hi, hi <= length)
            detail = {"lower": lo, "upper": hi, "length": length}
            message = "slice bounds may violate 0 <= lower <= upper <= length"
        else:
            i, = bounds
            safe = self.ops.And(0 <= i, i < length)
            detail = {"index": i, "length": length}
            message = "index may be outside the slice"
        if path is not None:
            self.prove(self.ops.Implies(self.active(path), safe), node, "out_of_bounds", message, outcome=detail)
        elif logic is not None:
            self.prove(self.ops.Implies(logic, safe), node, "contract_bounds",
                       f"contract is undefined because the {message}", outcome=detail)
        if node.kind == "slice":
            return Slice(base.element, base.data, base.start + lo, hi - lo, base.reads, labels=base.labels)
        # Each observed cell has the element type's range. Unobserved
        # cells can always be filled with zero. Never assume index safety.
        position = base.start + i
        base.reads.append(position)
        value = base.data[position]
        if not self.program.quantified and not base.labels:
            lo, hi = self.program.bounds[base.element]
            self.add(lo <= value, value <= hi)
        return base.decode(value)

    def payload_equal(self, ty, left, right, node):
        # The enclosing union establishes one concrete layout on both
        # sides. Do not infer nominal record types from field spellings.
        if ty in self.program.bounds or ty == "Bool":
            return self.words.compare(operator.eq, left, right)
        if ty in self.program.static.types:
            return static_calls.require(self, left, ty, node).tag == static_calls.require(self, right, ty, node).tag
        if ty == "Bytes":
            return byte_logic.equal(self.ops, left, right)
        if ty in self.program.markers:
            return self.ops.BoolVal(True)
        if ty in self.program.unions:
            return self.union_equal(left, right, node)
        if ty in self.program.options:
            return self.option_equal(left, right, node)
        if ty in self.program.records:
            return self.ops.And(*(self.payload_equal(t, left[k], right[k], node)
                            for k, t in self.program.records[ty].items()))
        if ty in self.program.results:
            ok, err = self.program.results[ty]
            return self.ops.And(left.ok == right.ok,
                          self.ops.If(left.ok, self.payload_equal(ok, left.success, right.success, node),
                                self.payload_equal(err, left.error, right.error, node)))
        self.unsupported(node, "equality on this variant payload")

    def union_equal(self, left, right, node):
        if not isinstance(right, Union) or left.ty != right.ty:
            self.reject(node, "contract_type", "expected the same tagged union")
        tests = [left.tag == right.tag]
        for i, (name, ty) in enumerate(self.program.unions[left.ty].items()):
            if ty is None:
                continue
            if any(self.ops.is_int_value(tag) and tag.as_long() != i for tag in (left.tag, right.tag)):
                continue
            equal = self.payload_equal(ty, left.slots[name], right.slots[name], node)
            tests.append(self.ops.Implies(left.tag == i, equal))
        return self.ops.And(*tests)

    def type_reference(self, ref):
        """Resolve a written type against the definition, never the caller."""
        if ref.kind == "NAME":
            if isinstance(self.scope, Function):
                for param, key, _ in self.scope.substitution:
                    if param == ref.text:
                        return key
            if ref.text in self.program.bounds or ref.text in ("Unit", "Bool", "Bytes"):
                return ref.text
            visible = self.program.types.visible[self.scope.file].get(ref.text)
            if visible in self.program.records or visible in self.program.unions or visible in self.program.markers:
                return visible
        elif ref.kind == "type_apply":
            base = ref.args[0].text
            owner = self.program.types.visible[self.scope.file].get(base)
            arguments = tuple(self.type_reference(x) for x in ref.args[1:])
            if base == "Result":
                for ty, types in self.program.results.items():
                    if tuple(types) == arguments:
                        return ty
            elif owner is not None:
                return self.application(owner, arguments, ref)
        self.reject(ref, "contract_type", "expected an in-scope concrete type")

    def application(self, owner, arguments, site):
        ty = self.program.types.applications.get((owner, arguments))
        if ty is None:
            ty = next((key for key, (decl, element) in self.program.options.items()
                       if decl == owner and arguments == (element,)), None)
        if ty is None:
            self.reject(site, "contract_type", "no checked instance has these type arguments")
        return ty

    def constructor_type(self, owner, head, expected):
        if head.kind == "type_apply":
            args = tuple(self.type_reference(n) for n in head.args[1:])
            return self.application(owner, args, head)
        if owner in self.program.unions or owner in self.program.records:
            return owner
        if expected is None:
            self.reject(head, "ambiguous_constructor",
                        "supply type arguments or compare with a value of the expected type")
        if self.program.types.family(expected) != owner:
            self.reject(head, "contract_type", "constructor belongs to a different declaration")
        return expected

    def check_payload(self, element, payload, node):
        if element == "Bool":
            self.boolean(payload, node)
        elif element in self.program.bounds:
            self.integer(payload, node)
        elif element in self.program.static.types:
            static_calls.require(self, payload, element, node)
        elif element == "Bytes":
            self.require_bytes(payload, node)
        elif element in self.program.unions or element in self.program.options or element in self.program.records:
            if not isinstance(payload, (Union, Option, data_types.Product)) or payload.ty != element:
                self.reject(node, "contract_type", "expected the declared payload type")
        elif element in self.program.markers:
            if not isinstance(payload, Marker) or payload.symbol != element:
                self.reject(node, "contract_type", "expected an overflow marker")
        else:
            self.unsupported(node, "this constructor payload in a contract")

    def logical_constructor(self, node, env, expected, evaluate):
        head = node.args[0]
        label = head.args[0].text if head.kind == "type_apply" else head.text
        if label in env or label in ("old", "trunc_div", "trunc_rem"):
            return None
        file = self.scope.file
        owner = self.program.constructors[file].get(label)
        if owner:
            ty = self.constructor_type(owner, head, expected)
            return self.construct_union(ty, label, node, evaluate, True)
        owner = self.program.types.visible[file].get(label)
        if (node.kind == "call" and owner is not None and
                (owner in self.program.records or owner in self.program.types.named[file] and
                 owner in self.program.types.families)):
            ty = self.constructor_type(owner, head, expected)
            record = self.program.layouts.get(ty)
            if record is None or record.private:
                self.unsupported(node, "a private constructor in a contract")
            fields = self.program.records[ty]
            if len(fields) != len(node.args)-1:
                self.reject(node, "contract_type", "wrong number of record fields")
            result = data_types.Product(ty, {})
            for (key, element), arg in zip(fields.items(), node.args[1:], strict=True):
                result[key] = evaluate(arg, want=element)
                self.check_payload(element, result[key], arg)
            return result
        return None

    def construct_union(self, ty, label, node, evaluate, logical):
        cases = self.program.unions[ty]
        element = cases[label]
        if len(node.args) != (2 if element else 1):
            self.reject(node, "contract_type", f"wrong number of arguments for {label}")
        payload = evaluate(node.args[1], want=element) if element else None
        if logical and element:
            self.check_payload(element, payload, node)
        slots = {k: payload if k == label else self.fresh(t, node) if t else None for k, t in cases.items()}
        return Union(ty, self.ops.IntVal(tuple(cases).index(label)), slots)

    def option_owner(self, ty, node):
        owner, _ = self.program.options[ty]
        if self.program.visible_option[self.scope.file] != owner:
            self.reject(node, "option_scope", "import the matching Option type to use its constructors")

    def option_equal(self, left, right, node):
        if not isinstance(right, Option) or left.ty != right.ty:
            self.reject(node, "contract_type", "expected the same Option specialization")
        tag = left.present == right.present
        if self.ops.is_false(left.present) or self.ops.is_false(right.present):
            return tag
        _, element = self.program.options[left.ty]
        equal = self.payload_equal(element, left.payload, right.payload, node)
        return self.ops.And(tag, self.ops.Implies(left.present, equal))

    def callee(self, node, env):
        """A local, payload or ghost that holds a function hides any function or operator of that name.

        The compiler resolves the calls in a contract without looking at these bindings.
        """
        name = node.args[0].text
        if isinstance(env.get(name), static_calls.Reference) and id(node) not in self.program.equations.choices:
            self.unsupported(node, f"a call through {name}, which holds a function here,")

    def expr(self, node, env, path, old=None, logic=None, expected=None):
        # None is contract logic. A Boolean guard (even false) is machine code.
        k, a = node.kind, node.args
        if (path is not None and node.ty and node.ty not in ("Bool", "Unit", "Bytes", "ByteVec", "ByteView")
                and node.ty not in self.program.bounds and node.ty not in self.program.records
                and node.ty not in self.program.results and node.ty not in self.program.markers
                and node.ty not in self.program.options and node.ty not in self.program.unions
                and node.ty not in self.program.static.types
                and not (node.ty.startswith("0V") and (node.ty[2:] in SLICE_ELEMENTS or
                                                       node.ty[2:] in self.program.records or
                                                       node.ty[2:] in self.program.static.types))):
            self.unsupported(node, f"type {node.ty}")

        def evaluate(part, when=None, want=None):
            def under(guard):
                return guard if guard is None or when is None else self.ops.And(guard, when)
            if path is not None and when is not None:
                # A match inside an expression can assign an outer local.
                # The right side of && or || and the two arms of if change
                # their caller's state only when that operand runs.
                local = env.copy()
                value = self.expr(part, local, under(path), old, under(logic), want)
                for key in env:
                    env[key] = merge(self.ops, when, local[key], env[key])
                return value
            before = self.polarity
            if before is not None:
                self.polarity = before*side(part)
            try:
                return self.expr(part, env, under(path), old, under(logic), want)
            finally:
                self.polarity = before

        def side(part):
            """Whether this part of a claim has to hold, has to fail or can do either."""
            if k in ("both", "either") or k == "branch" and part is not a[0]:
                return 1
            if k == "binary" and a[1].text == "==>":
                return -1 if part is a[0] else 1
            return -1 if k == "negate" else 0

        if path is None and k in ("call", "proof_call"):
            self.callee(node, env)
        if k == "proof_call" and path is None:
            return proof_calls.apply(self, node, evaluate, logic)
        if k == "function_ref" and path is not None:
            return self.program.static.reference(self, node, node.ty)
        if k == "indirect_call" and path is not None:
            return static_calls.invoke(self, node, env, path, merge)
        if k == "string":
            return self.literal(byte_logic.decode_literal(a[0].text))
        if k == "number":
            digits = a[0].text.lstrip("0") or "0"
            if len(digits) > 20 or int(digits) >= 2**64:
                self.reject(node, "literal_out_of_range", "integer literal exceeds u64")
            return self.ops.IntVal(digits)
        if bit_logic.operation(node):
            return self.bitwise(node, path, logic, evaluate)
        if k == "minus":
            operand = self.integer(evaluate(a[0]), a[0])
            if a[0].kind == "number":
                # The native checker accepts MIN as one signed literal.
                return self.ops.IntVal(-operand.as_long())
            value = -operand
            if path is not None:
                self.range_check(node, value, path)
            return value
        if k in ("yes", "no"):
            return self.ops.BoolVal(k == "yes")
        # Native constructors have already been resolved. In a contract
        # the opposite side of an equality supplies the specialization.
        choice = node.ty if path is not None else expected
        if k in ("variable", "call"):
            if path is None:
                logical = self.logical_constructor(node, env, choice, evaluate)
                if logical is not None:
                    return logical
            elif choice in self.program.unions:
                prefix = f"{self.program.union_decls[choice].file}_"
                name = a[0].text
                label = name.removeprefix(prefix)
                if name.startswith(prefix) and label in self.program.unions[choice]:
                    return self.construct_union(choice, label, node, evaluate, False)
        if (path is None and k == "call" and a[0].kind == "type_apply" and
                a[0].args[0].text in ("Some", "None") and self.program.visible_option[self.scope.file]):
            owner = self.program.visible_option[self.scope.file]
            explicit = self.constructor_type(owner, a[0], choice)
            if choice is not None and explicit != choice:
                self.reject(a[0], "contract_type", "expected the same Option specialization")
            choice = explicit
        if k in ("variable", "call") and choice in self.program.options:
            owner, element = self.program.options[choice]
            prefix = owner.removesuffix("Option") if path is not None else ""
            label = a[0].text
            if path is None and a[0].kind == "type_apply":
                label = a[0].args[0].text
            if label in (prefix + "Some", prefix + "None") and label not in env:
                self.option_owner(choice, a[0])
                some = label == prefix + "Some"
                if len(a) != 1 + int(some):
                    self.reject(node, "contract_type", "expected None or Some(value)")
                payload = evaluate(a[1], want=element) if some else self.fresh(element, node)
                if path is None and some:
                    self.check_payload(element, payload, node)
                return Option(choice, self.ops.BoolVal(some), payload)
        if k == "variable":
            if path is None and node.text and a[0].text not in env and expected in self.program.static.types:
                return self.program.static.reference(self, node, expected)
            if path is not None and node.ty in self.program.markers and a[0].text == node.ty:
                return Marker(node.ty)
            return self.field(env, a[0])
        if k == "try" and path is not None:
            return self.propagate(node, evaluate(a[0]), path, env)
        if k in ("slice", "index", "slot_index"):
            base = self.field(env, a[0]) if a[0].kind == "NAME" else evaluate(a[0])
            bounds = [self.integer(evaluate(b), b) for b in a[1:]]
            return self.access(node, base, bounds, path, logic)
        if k in ("field", "length", "project"):
            if path is None and k == "field" and a[0].text not in env and a[1].text in ("min", "max"):
                name = a[0].text
                if isinstance(self.scope, Function):
                    name = next((key for p, key, _ in self.scope.substitution if p == name), name)
                if name in self.program.bounds:
                    lo, hi = self.program.bounds[name]
                    return self.ops.IntVal(lo if a[1].text == "min" else hi)
            base = evaluate(a[0]) if k == "project" else self.field(env, a[0])
            return self.field(base, a[1])
        if k == "call" and path is None:
            if id(node) in self.program.equations.choices:
                return proof_calls.dispatch(self, node, env, evaluate, logic)
            if a[0].text in OPERATORS and (self.program.declares(self.scope.file, a[0].text) or
                                           a[0].text in self.program.constructors[self.scope.file]):
                self.reject(node, "operator_shadow", f"in a contract, {a[0].text} is a built-in operator, not your own "
                            f"{a[0].text}. Rename yours")
            if a[0].text in self.program.bounds and len(a) == 2:
                ty = a[0].text
                arg = self.integer(evaluate(a[1]), a[1])
                return bit_logic.operand(self, arg, ty, node, logic)
            if a[0].text == "count_byte":
                if len(a) != 3:
                    self.reject(node, "contract_type", "count_byte expects a byte string and a byte")
                # A checked equation can contain a count several calls away.
                if self.precondition is not None:
                    self.unsupported(self.precondition, "count_byte in a precondition")
                if isinstance(self.fn, Record) or isinstance(self.scope, Record):
                    self.unsupported(node, "count_byte in a record invariant")
                view = self.require_bytes(evaluate(a[1]), a[1])
                value = self.integer(evaluate(a[2]), a[2])
                if logic is not None:
                    self.prove(self.ops.Implies(logic, self.ops.And(0 <= value, value <= 255)), node,
                               "contract_range", "count_byte needs a byte from 0 through 255")
                return self.counts(self, view, value)
            if a[0].text == "concat":
                if len(a) < 3:
                    self.reject(node, "contract_type", "concat expects at least two byte strings")
                joined = self.literal(b"")
                for arg in a[1:]:
                    joined = byte_logic.concat(self.ops, joined, self.require_bytes(evaluate(arg), arg))
                return joined
            if a[0].text in ("byte", "decimal"):
                if len(a) != 2:
                    self.reject(node, "contract_type", f"{a[0].text} expects one integer")
                value = self.integer(evaluate(a[1]), a[1])
                byte = a[0].text == "byte"
                lo, hi = (0, 255) if byte else (-2**63, 2**64-1)
                if logic is not None:
                    self.prove(self.ops.Implies(logic, self.ops.And(lo <= value, value <= hi)), node,
                               "contract_range", f"{a[0].text} argument may be outside {lo} through {hi}")
                render = output_logic.single if byte else output_logic.decimal
                return render(self.ops, self.literal(b""), value)
            if a[0].text == "all":
                if (len(a) != 4 or a[3].kind != "lambda" or len(a[3].args) != 2
                        or a[3].args[0].kind != "NAME"):
                    self.reject(node, "contract_type", "expected all(lo,hi,|i| condition)")
                start = self.integer(evaluate(a[1]), a[1])
                end = self.integer(evaluate(a[2]), a[2])
                if self.empty_range(a[1], a[2], start, end, env):
                    self.reject(node, "empty_range", "this range is empty for every input, so the claim is always true. "
                                "Write the smaller bound first")
                binding, body = a[3].args
                if binding.text in env or binding.text == "out":
                    self.reject(binding, "duplicate_binder", "a quantified index needs its own name")
                self.serial += 1
                name, tables = f"index{self.serial}", self.tables

                def claim(i, guard=None):
                    old_scope = {**old, binding.text: i} if old is not None else None
                    self.words.depth += 1
                    try:
                        return self.boolean(self.expr(body, {**env, binding.text: i}, None, old_scope, guard), body)
                    finally:
                        self.words.depth -= 1

                i = self.ops.Int(name)
                inside = self.ops.And(start <= i, i < end)
                # If the claim fails, it fails for one index. Naming that one says the same.
                # Never lift a universal over an enclosing quantifier. Its
                # witness could depend on the enclosing index.
                free = self.polarity == 1 and all(tables.binders.values())
                tables.binders[name] = free
                if tables.limit is not None and not free and definitions.uses(self.program, body):
                    try:
                        return tables.every(start, end, name, claim)
                    finally:
                        del tables.binders[name]
                mark = tables.mark()
                value = claim(i, self.ops.And(logic, inside) if logic is not None else None)
                if free:
                    return self.ops.Implies(inside, value)
                del tables.binders[name]
                tables.release(mark)
                listed = self.words.listed(i, start, end, value)
                return self.ops.ForAll(i, self.ops.Implies(inside, value)) if listed is None else listed
            if a[0].text == "trailing_zeros":
                if len(a) != 2:
                    self.reject(node, "contract_type", "expected trailing_zeros(word)")
                return self.words.low(bit_logic.operand(self, self.integer(evaluate(a[1]), a[1]), "u64", a[1], logic))
            if a[0].text in byte_logic.PREDICATES or a[0].text == "widen":
                return self.byte_call(node, [evaluate(arg) for arg in a[1:]])
            if a[0].text in ("trunc_div", "trunc_rem") and len(a) == 3 and a[0].kind == "NAME":
                left = self.integer(evaluate(a[1]), a[1])
                right = self.integer(evaluate(a[2]), a[2])
                return self.divide(node, a[0].text, left, right, None, logic)
            if a[0].text != "old" or len(a) != 2:
                self.unsupported(node, "calls inside a contract")
            if old is None:
                self.reject(node, "old_outside_ensures", "old needs an ensures clause, loop invariant or proof statement")
            place = a[1]
            indexed = place.kind in ("index", "slot_index")
            base = place.args[0] if indexed else place
            root = base.text if base.kind == "NAME" else self.path(base)[0]
            if root in env and root not in old:
                self.reject(place, "unknown_name", f"{root} did not exist when the function began")
            if not indexed:
                return self.expr(place, old, None, logic=logic)
            view = self.field(old, base) if base.kind == "NAME" else self.expr(base, old, None, logic=logic)
            # The contents and each parameter in the index have their entry value.
            # A name that came later has only a current one.
            index = self.expr(place.args[1], {**env, **old}, None, logic=logic)
            return self.access(place, view, [self.integer(index, place.args[1])], None, logic)
        if k in ("call", "implicit_call", "method") and path is not None:
            return self.call(node, env, path)
        if k in ("ok", "err") and path is not None:
            if len(a) != 2 or node.ty not in self.program.results:
                self.unsupported(node, "a Result without a value payload")
            success, error = self.program.results[node.ty]
            payload = evaluate(a[1])
            if k == "ok":
                return Outcome(self.ops.BoolVal(True), payload, self.fresh(error, node))
            return Outcome(self.ops.BoolVal(False), self.fresh(success, node), payload)
        if k == "match":
            return self.match(node, env, path, old, logic=logic, expected=expected)
        if k == "negate":
            return self.ops.Not(self.boolean(evaluate(a[0]), a[0]))
        if k == "branch" and len(a) == 3:
            test = self.boolean(evaluate(a[0]), a[0])
            yes = evaluate(a[1], test, expected)
            no = evaluate(a[2], self.ops.Not(test), expected)
            tagged = (isinstance(yes, (Option, Union, data_types.Product, static_calls.Reference))
                      and type(yes) is type(no) and yes.ty == no.ty)
            binary = isinstance(yes, Slice) and isinstance(no, Slice) and yes.element == no.element == "u8"
            if path is None and not (tagged or binary or
                                     self.ops.is_expr(yes) and self.ops.is_expr(no) and yes.sort() == no.sort()):
                self.reject(node, "contract_type", "expected matching scalar branch types")
            return merge(self.ops, test, yes, no)
        if k in ("both", "either"):
            left = self.boolean(evaluate(a[0]), a[0])
            guard = left if k == "both" else self.ops.Not(left)
            right = self.boolean(evaluate(a[1], guard), a[1])
            return self.ops.And(left, right) if k == "both" else self.ops.Or(left, right)
        if k == "compare":
            if path is None and len(a) == 3 and a[1].text in ("==", "!=") and a[0].kind in ("variable", "call"):
                head = a[0].args[0]
                name = head.args[0].text if head.kind == "type_apply" else head.text
                # A typed operand can select the other side's constructor or function.
                if head.kind == "NAME" and name not in env and (
                        a[0].text or name in ("None", "Some") or name in self.program.constructors[self.scope.file]
                        or name in self.program.types.visible[self.scope.file]):
                    a = a[::-1]
            left = evaluate(a[0])
            facts = []
            for before, op, term in zip(a[::2], a[1::2], a[2::2]):
                hint = left.ty if isinstance(left, (Option, Union, data_types.Product, static_calls.Reference)) else None
                right = evaluate(term, want=hint)
                if path is None and isinstance(left, static_calls.Reference) and op.text in ("==", "!="):
                    equal = self.payload_equal(left.ty, left, right, op)
                    facts.append(equal if op.text == "==" else self.ops.Not(equal))
                    left = right
                    continue
                if isinstance(left, data_types.Product) and op.text in ("==", "!="):
                    if not isinstance(right, data_types.Product) or left.ty != right.ty:
                        self.reject(op, "contract_type", "expected the same record specialization")
                    equal = self.payload_equal(left.ty, left, right, op)
                    if path is not None and self.program.quantified:
                        equal = self.runtime_predicate(equal, op)
                    facts.append(equal if op.text == "==" else self.ops.Not(equal))
                    left = right
                    continue
                if (isinstance(left, Slice) and isinstance(right, Slice)
                        and left.element == right.element == "u8" and op.text in ("==", "!=")):
                    same = byte_logic.equal(self.ops, left, right)
                    if path is not None:
                        same = self.runtime_predicate(same, op)
                    facts.append(same if op.text == "==" else self.ops.Not(same))
                    left = right
                    continue
                if isinstance(left, (Union, Option)) and op.text in ("==", "!="):
                    equal = (self.option_equal(left, right, op) if isinstance(left, Option)
                             else self.union_equal(left, right, op))
                    if path is not None and self.program.quantified:
                        equal = self.runtime_predicate(equal, op)
                    facts.append(equal if op.text == "==" else self.ops.Not(equal))
                    left = right
                    continue
                if (isinstance(left, Marker) and isinstance(right, Marker) and left == right
                        and op.text in ("==", "!=")):
                    facts.append(self.ops.BoolVal(op.text == "=="))
                    left = right
                    continue
                if not (self.ops.is_int(left) and self.ops.is_int(right) or
                        op.text in ("==", "!=") and self.ops.is_bool(left) and self.ops.is_bool(right)):
                    self.reject(op, "contract_type", "expected comparable scalar values")
                facts.append(self.words.compare(COMPARE[op.text], left, right))
                if op.text == "==" and path is None:
                    self.tables.equate(before, term)
                left = right
            return self.ops.And(*facts)
        if k in ("add", "sub", "binary"):
            op = a[1].text if k == "binary" else "+" if k == "add" else "-"
            if op == "==>" and path is None:
                test = self.boolean(evaluate(a[0]), a[0])
                return self.ops.Implies(test, self.boolean(evaluate(a[2], test), a[2]))
            policy = None
            if op in EXPLICIT:
                if path is None:
                    self.unsupported(node, "machine overflow policies in contracts")
                op, policy = op[0], op[1]
            left = self.integer(evaluate(a[0]), a[0])
            right = self.integer(evaluate(a[-1]), a[-1])
            if op not in ARITHMETIC:
                self.unsupported(node, f"operator {op}")
            value = (self.divide(node, op, left, right, path, logic) if op in ("/", "%")
                     else ARITHMETIC[op](left, right))
            if policy is not None:
                value = self.explicit_integer(node, policy, value)
            elif path is not None:
                self.range_check(node, value, path)
                self.ranged.add(id(node))
            if path is not None and op == "-" and policy in (None, "%") and self.ops.is_int_value(right):
                return self.words.minus(left, right.as_long(), value, *self.program.bounds[node.ty])
            return value
        self.unsupported(node, k)

    def bitwise(self, node, path, logic, evaluate):
        args = node.args
        op = "~" if node.kind == "complement" else args[1].text
        if node.ty not in self.program.bounds:
            # An operand with a mistake of its own, such as a misspelled name, has a clearer error.
            for part in args[::2]:
                self.integer(evaluate(part), part)
        ty = bit_logic.word_type(self, node)
        lo, hi = self.program.bounds[ty]
        width = (hi-lo).bit_length()

        def word(part):
            if path is not None and part.ty != ty:
                self.unsupported(part, "inconsistent bitwise operand type")
            value = self.integer(evaluate(part), part)
            if path is None and not bit_logic.operation(part):
                return bit_logic.operand(self, value, ty, part, logic)
            return value

        left = word(args[0])
        right = None
        if op in bit_logic.SHIFTS:
            count = args[-1]
            right = self.integer(evaluate(count), count)
            guard = self.active(path) if path is not None else logic
            if guard is not None:
                safe = self.ops.And(0 <= right, right < width)
                self.prove(self.ops.Implies(guard, safe), count, "shift_count",
                           f"shift count must be between 0 and {width-1} for {ty}",
                           outcome={"count": right, "width": self.ops.IntVal(width)})
        elif op != "~":
            right = word(args[-1])
        return self.words.combine(op, left, right, lo, hi)

    def range_check(self, node, value, path):
        if node.ty not in self.program.bounds:
            self.unsupported(node, f"arithmetic on {node.ty}")
        fits = self.words.fits(value, *self.program.bounds[node.ty])
        d = self.program.definitions.get(self.fn.symbol)
        self.prove(self.ops.Implies(self.active(path), fits), node, "out_of_range",
                   f"operation can leave the {node.ty} range" + (definitions.advice(self.program, d, node) if d else ""),
                   outcome={"value": value})

    def proof_slice(self, value, element, node, guard, target, name):
        if not isinstance(value, Slice) or value.element != element:
            self.reject(node, "contract_type", f"expected a read-only [{element}] argument to {target.name}")
        if guard is not None:
            # Logical byte strings (e.g. concat or an output trace) can be
            # longer than any runtime argument. Establish the same bounds
            # that the helper's proof assumed at entry.
            limit = (self.program.bounds["usize"][1] if element == "u8"
                     else self.element_limit(element))
            fits = self.ops.And(0 <= value.length, value.length <= limit)
            self.prove(self.ops.Implies(guard, fits), node, "contract_range",
                       f"argument {name} to {target.name} may be too long",
                       callee=target.name, outcome={"length": value.length, "limit": self.ops.IntVal(limit)})
        return value

    def require_bytes(self, value, node):
        if not isinstance(value, Slice) or value.element != "u8":
            self.reject(node, "contract_type", "expected a byte string")
        return value

    def runtime_predicate(self, result, node):
        # A quantified condition may not reduce when evaluated directly in
        # a model. Give its machine Bool a concrete slot for diagnostics.
        if not self.ops.is_bool(result):
            return result
        value = self.fresh("Bool", node)
        self.add(value == result)
        return value

    def byte_call(self, node, args):
        name = node.args[0].text
        if name == "widen" and len(args) == 1:
            return self.integer(args[0], node)
        if args and isinstance(args[0], Slice) and args[0].element == "u8":
            if name == "is_ascii" and len(args) == 1:
                return byte_logic.is_ascii(self.ops, args[0])
            if name == "ascii_eq" and len(args) == 2:
                return byte_logic.ascii_equal(self.ops, args[0], self.require_bytes(args[1], node))
            if name == "contains" and len(args) == 2:
                return byte_logic.contains(self.ops, args[0], self.integer(args[1], node))
            if (name == "starts_with" and len(args) == 3
                    and isinstance(args[2], Slice) and args[2].element == "u8"):
                return byte_logic.starts_with(self.ops, args[0], self.integer(args[1], node), args[2])
        self.reject(node, "contract_type", f"invalid arguments to {name}")

    def storage_operation(self, node, env, path, op):
        if op == "new":
            item = storage.element(node.ty)
            labels = self.element_labels(item, node)
            zero = self.ops.IntVal(0)
            data = (self.columns(item, node, empty=True) if item in self.program.records else
                    self.ops.K(self.ops.IntSort(), zero))
            return Slice(item, data, zero, zero, [], labels=labels)
        if op == "move":
            # Native move checking consumes the binding. All reads of the
            # new name see the transferred contents. No copy of data occurs.
            return self.expr(node.args[1], env, path)
        if node.kind == "method":
            receiver, _, *args = node.args
        else:
            _, receiver, *args = node.args
        if op in ("len", "view", "snapshot"):
            view = self.expr(receiver, env, path)
            if not isinstance(view, Slice):
                self.unsupported(receiver, "this vector receiver")
            if op == "len":
                return view.length
            if op == "snapshot":
                maximum = storage.snapshot_limit(self.program.bounds)
                self.prove(self.ops.Implies(self.active(path), view.length <= maximum), node, "storage_limit",
                           "a byte snapshot may exceed the target allocation limit",
                           outcome={"length": view.length, "limit": self.ops.IntVal(maximum)})
            return view
        place = self.path(receiver)
        operands = [self.expr(arg, env, path) for arg in args]
        # Runtime helpers take the current owner after evaluating the other
        # operands. A propagation in an operand can skip this mutation.
        view = env
        for name in place:
            view = view[name]
        if not isinstance(view, Slice):
            self.unsupported(receiver, "this vector receiver")
        if view.fixed and op != "set":
            self.unsupported(node, "a change to the length of a writable slice")
        if op == "extend":
            self.require_bytes(operands[0], node)
        if view.labels and op in ("set", "push"):
            operands[-1] = static_calls.require(self, operands[-1], view.element, node).tag
        updated, result = storage.change(self.ops, view, op, operands, self.active(path), self.prove, node,
                                         self.program.storage["element_limits"])
        if op == "pop":
            result = view.decode(result)
        update(env, place, updated)
        return result

    def preconditions(self, node, target, actual, path):
        for clause in target.pre:
            self.prove(self.ops.Implies(path, self.predicate(clause, actual, owner=target)), node, "precondition",
                       f"call may violate {target.name}'s precondition", args=actual,
                       callee=target.name, contract_file=self.program.paths[target.file],
                       goal=self.program.source(target, clause))

    def call(self, node, env, path):
        op = storage.operation(node)
        if op:
            return self.storage_operation(node, env, path, op)
        name, *args = node.args
        symbol = name.text
        if symbol == "usize_max":
            return self.ops.IntVal(self.program.bounds["usize"][1])
        if symbol == "assert":
            # Evaluate both arguments in source order, including effects and
            # early exits. Only paths that reach the call owe the assertion.
            condition, message = args
            ok = self.boolean(self.expr(condition, env, path), condition)
            self.require_bytes(self.expr(message, env, self.active(path)), message)
            fact = self.ops.Implies(self.active(path), ok)
            self.prove(fact, node, "assertion", "the runtime assertion may fail",
                       goal=self.program.source(self.fn, condition))
            self.add(fact)
            return None
        if worker := chunk_logic.visitor(node):
            return chunk_logic.fold(self, node, env, path, worker)
        if symbol in output_logic.WRITERS:
            actual = [self.expr(arg, env, path) for arg in args]
            channel = output_logic.destination(symbol)
            part = actual[0]
            if symbol in ("write_num", "print_num"):
                part = output_logic.decimal(self.ops, self.literal(b""), part)
            elif symbol == "write_byte":
                part = output_logic.single(self.ops, self.literal(b""), part)
            elif symbol == "report_error":
                part = byte_logic.concat(self.ops, part, self.literal(b" at byte "))
                part = byte_logic.concat(self.ops, part, output_logic.decimal(self.ops, self.literal(b""), actual[1]))
            if symbol in ("print_num", "print_line", "err_line", "report_error"):
                part = byte_logic.concat(self.ops, part, self.literal(b"\n"))
            env[channel] = byte_logic.concat(self.ops, env[channel], self.require_bytes(part, node))
            return None
        if symbol in byte_logic.PRIMITIVES:
            actual = [env["self"]] if node.kind == "implicit_call" else []
            actual.extend(self.expr(arg, env, path) for arg in args)
            if symbol == "narrow":
                value = self.integer(actual[0], node)
                self.range_check(node, value, path)
                return value
            if symbol == "trailing_zeros":
                return self.words.low(self.integer(actual[0], node))
            if symbol in byte_logic.SEARCHES | byte_logic.MARKS:
                view, start, *terms = actual
                path = self.active(path)
                self.prove(self.ops.Implies(path, self.ops.And(0 <= start, start <= view.length)),
                           node, "out_of_bounds", "search offset may be outside the byte string",
                           outcome={"offset": start, "length": view.length})
                if symbol in byte_logic.MARKS:
                    return self.words.given(byte_logic.marks(self.ops, symbol, view, start, *terms), view.start+start)
                result = self.fresh("usize", node)
                self.add(self.ops.Implies(path, byte_logic.search(self.ops, symbol, view, start, terms, result)))
                return result
            return self.runtime_predicate(self.byte_call(node, actual), node)
        if symbol in self.program.bounds and len(args) == 1:
            value = self.integer(self.expr(args[0], env, path), args[0])
            self.range_check(node, value, path)
            return value
        if symbol in self.program.markers and not args and symbol == node.ty:
            return Marker(symbol)
        if symbol in self.program.records:
            record = self.program.layouts[symbol]
            if record.private and self.fn.file != record.file:
                self.reject(name, "private_constructor", "only the defining module can construct this record")
            value = data_types.Product(symbol, {field: self.expr(arg, env, path)
                                                for field, arg in zip(self.program.records[symbol], args, strict=True)})
            rule = record.invariant
            if rule:
                self.prove(self.ops.Implies(self.active(path), self.predicate(rule, value, owner=record)),
                           node, "record_invariant",
                           f"construction can violate the invariant of {record.name}",
                           record=record.name, goal=self.program.source(record, rule), outcome=value)
            return value
        target = self.program.functions.get(symbol)
        if target is None:
            self.unsupported(name, f"call to {symbol}")
        if node.kind == "implicit_call":
            args.insert(0, None)
        # Eager arguments run once from left to right. A plain argument
        # retains its earlier value even if a later one changes its source.
        # A mutable loan freezes its place through the rest of this call.
        actual, writes = {}, {}
        for (param, ty, mode), arg in zip(target.params, args, strict=True):
            if mode in WRITABLE:
                place = ["self"] if arg is None else self.path(arg.args[0] if self.lends_range(arg, mode) else arg)
                value = self.place(env, place)
                if mode == "exclusive_slice":
                    actual[param] = self.lend(arg, ty, value, env, path)
                elif isinstance(value, Slice) and value.fixed:
                    # The callee could change the length of its own vector.
                    self.unsupported(arg or node, "a writable slice in place of a vector")
                else:
                    actual[param] = value
                writes[param] = place, value
            else:
                actual[param] = env["self"] if arg is None else self.expr(arg, env, path)
        for param, (place, value) in writes.items():
            # Native checking freezes a lent place until the call ends.
            if isinstance(value, Slice) and self.place(env, place) is not value:
                self.unsupported(node, "a write to an argument that is already lent")
        # Arguments run first. A ? in any of them can skip this call.
        return self.invoke(node, target, actual, writes, env, self.active(path))

    @staticmethod
    def place(env, path):
        for key in path:
            env = env[key]
        return env

    @staticmethod
    def lends_range(arg, mode):
        return (mode == "exclusive_slice" and arg.kind == "slice" and len(arg.args) == 3
                and arg.args[0].kind == "borrow_mut")

    def lend(self, arg, ty, value, env, path):
        """The elements that a call can write, as the callee sees them."""
        # The head of a loop finds the places that change by this node.
        borrows = arg is None or arg.kind == "borrow_mut" or self.lends_range(arg, "exclusive_slice")
        if not isinstance(value, Slice) or value.element != ty or not borrows:
            self.unsupported(arg or self.fn.node, "this writable slice argument")
        if arg is not None and self.lends_range(arg, "exclusive_slice"):
            bounds = [self.integer(self.expr(b, env, path), b) for b in arg.args[1:]]
            value = self.access(arg, value, bounds, path, None)
        return replace(value, literal=None, encoding=None, parts=(), fixed=True)

    def returned(self, before, lent, after):
        """Put the callee's contents back. Every element outside the loan keeps its value."""
        data = after.data
        start = after.start
        if lent.length is not before.length:
            i = self.ops.Int("lent_index")
            inside = self.ops.And(lent.start <= i, i < lent.start+lent.length)

            def restore(new, old):
                return self.ops.Lambda(i, self.ops.If(inside, new[i-lent.start], old[i]))
            data = storage.map_arrays(restore, data, before.data)
            start = before.start
        return replace(before, data=data, start=start, reads=[], literal=None, encoding=None, parts=())

    def invoke(self, node, target, actual, writes, env, path):
        self.preconditions(node, target, actual, path)

        self.induction_call(node, target, actual, path)
        if target.symbol in self.program.static.expressions or target.symbol in self.program.static.helpers:
            # A proved scalar expression has no abstract output to replay.
            return static_calls.substitute(self, target, actual)

        # Only these slots may change. Native checking has already established
        # that the mutable paths do not overlap, including nested fields.
        after = actual.copy()
        for param, ty, mode in target.params:
            if param in writes:
                after[param] = self.final(ty, mode, actual[param], node)
        if target.result != "Unit":
            after["out"] = self.fresh(target.result, node)
        self.add_streams(target, after, node)
        for clause in target.post:
            self.add(self.ops.Implies(path, self.predicate(clause, after, actual, owner=target)))
        if d := self.program.definitions.get(target.symbol):
            # Inside its own proof only the promises about smaller inputs are known.
            proved = target.symbol in self.program.equations.checked
            value = self.tables.value(d, actual, unfold=proved)
            limits = () if proved else definitions.bound(self, d, actual, after["out"])
            self.add(self.ops.Implies(path, self.ops.And(after["out"] == value, *limits)))
        # The result and final values are one outcome constrained by the
        # entire contract. Publish them only after taking the old snapshot.
        # update copies the record path, preserving earlier reads of it.
        results = {key: after[key] for key in writes}
        for param, _, mode in target.params:
            if param in writes:
                place, before = writes[param]
                update(env, place, results[param] if mode == "exclusive" else
                       self.returned(before, actual[param], results[param]))
        for stream in self.program.output.writes[target.symbol]:
            results[stream] = after[stream]
            env[stream] = byte_logic.concat(self.ops, env[stream], after[stream])
        if "out" in after:
            results["out"] = after["out"]
        self.calls.append(Call(path, target, actual, results))
        return after.get("out")

    def changed_streams(self, part):
        if part.kind == "indirect_call":
            return {k for t in self.program.static.targets[part.text] for k in self.program.output.writes[t]}
        if part.kind in ("call", "implicit_call"):
            return self.program.output.changed(chunk_logic.visitor(part) or part.args[0].text)
        return ()

    def writes_self(self, part):
        return (part.kind == "implicit_call" and part.args[0].text in self.program.functions
                and self.program.functions[part.args[0].text].params[0][2] in WRITABLE)

    def lent_slices(self, body):
        """The places that this code only lends as slices. Their lengths stay the same."""
        for item in body:
            for part in preorder(item):
                target = part.kind == "call" and self.program.functions.get(part.args[0].text)
                for (_, _, mode), arg in zip(target.params, part.args[1:]) if target else ():
                    if mode == "exclusive_slice":
                        yield id(arg.args[0] if self.lends_range(arg, mode) else arg)

    def loop_head(self, body, env, first):
        # Native checking forbids shadowing. Preserve the frame, including
        # untouched siblings of a field which is written or lent via mut.
        modified = set()
        contents, whole = set(), set()
        lent = set(self.lent_slices(body))
        for item in body:
            for part in preorder(item):
                modified.update((key,) for key in self.changed_streams(part))
                if part.kind == "method" and storage.operation(part) != "view":
                    place = self.path(part.args[0])
                elif self.writes_self(part):
                    place = ["self"]
                elif part.kind == "assign":
                    place = [part.args[0].text]
                elif part.kind == "store":
                    place = self.path(part.args[0])
                elif part.kind == "borrow_mut":
                    place = self.path(part)
                else:
                    continue
                if place[0] in env:
                    modified.add(tuple(place))
                    (contents if id(part) in lent else whole).add(tuple(place))
        head = env.copy()
        for place in sorted(modified):
            if any(place[:i] in modified for i in range(1, len(place))):
                continue
            ty = self.locals.get(place[0])
            value = env[place[0]]
            if place[0] in self.streams:
                fresh = self.trace(body[0])
                update(head, place, fresh if first is None else merge(self.ops, first, value, fresh))
                continue
            for field in place[1:]:
                ty = self.program.records[ty][field]
                value = value[field]
            if not ty:
                self.unsupported(body[0], "mutation without a local type")
            if isinstance(value, Slice) and (value.fixed or place in contents-whole):
                # Every write in the loop keeps the length. The old value of
                # an element survives only if the invariant says so.
                fresh = self.rewritten(value, body[0])
                update(head, place, fresh if first is None else merge(self.ops, first, value, fresh))
                continue
            fresh = self.fresh(ty, body[0])
            update(head, place, fresh if first is None else merge(self.ops, first, value, fresh))
        return head, {p[0]: head[p[0]] for p in sorted(modified)}

    def check_rules(self, rules, env, guard, stage):
        for rule in rules:
            claim = self.claim(rule, env, self.initial, guard=guard)
            self.prove(self.ops.Implies(guard, claim), rule, "invariant_" + stage,
                       ("loop invariant may fail on entry" if stage == "entry" else
                        "an iteration may break the loop invariant"), goal=self.program.source(self.fn, rule),
                       outcome={k: v for k, v in env.items()
                                if k in self.locals and (not isinstance(v, Slice) or v.fixed)})
            self.tables.settle()

    def join_jumps(self, state, jumps):
        # Each jump freezes the state at that statement. Discard any locals
        # declared inside the body or a match arm.
        for guard, local in jumps:
            state = {key: merge(self.ops, guard, local[key], value) for key, value in state.items()}
        return state

    def loop(self, node, env, path):
        rules, measure, body = loop_parts(node)
        ranged = measure is None
        start = stop = index = None
        test_writes = False
        if ranged:
            name, lower, upper = node.args[:3]
            index = name.text
            if index in self.ghosts:
                self.reject(name, "ghost_shadow", "the loop index hides a proof binding")
            # The endpoints are evaluated once, in order, outside the loop.
            start = self.integer(self.expr(lower, env, path), lower)
            stop = self.integer(self.expr(upper, env, path), upper)
        else:
            # The test may call a mutating helper. The measure is read
            # once per successful test, after any writes by that test.
            for expression in (node.args[0], measure):
                for part in preorder(expression):
                    if part.kind == "borrow_mut" or self.writes_self(part):
                        if expression is measure:
                            self.unsupported(part, "a write in a loop measure")
                        test_writes = True
                    if part.kind in ("assign", "store", "try", "return", "loop", "range_loop", "break", "continue"):
                        self.unsupported(part, "control flow or a direct write in a loop header")
                    if part.kind == "method" and storage.operation(part) != "view":
                        self.unsupported(part, "a vector write in a loop header")
                    if chunk_logic.visitor(part):
                        self.unsupported(part, "a parallel fold in a loop header")
                    if self.changed_streams(part):
                        self.unsupported(part, "output in a loop header")
                    if expression is measure and (part.kind == "indirect_call" or (
                            part.kind in ("call", "implicit_call") and part.args[0].text in self.program.functions)):
                        self.unsupported(part, "a function call in a loop measure")

        entry = self.active(path)
        initial = env.copy()
        if ranged:
            initial[index] = start
        # Establish every invariant before introducing any assumption.
        self.check_rules(rules, initial, entry, "entry")
        if ranged:
            counter = self.fresh("usize", name)
            # Reversed and empty ranges execute zero iterations. Say nothing
            # about a path that skips the loop. Its endpoints may fit no
            # usize, and then this fact would rule out that whole path.
            for fact in (start <= counter, counter <= self.ops.If(start <= stop, stop, start)):
                self.add(fact if self.ops.is_true(entry) else self.ops.Implies(entry, fact))
        # The invariant describes the state *before* the test. Anything
        # the test can change must be arbitrary at an induction head too.
        repeated = (node.args[0], *body) if test_writes else body
        head, changed = self.loop_head(repeated, env, counter == start if ranged else None)
        if ranged:
            changed[index] = head[index] = counter
        self.heads.append((entry, node, changed))
        self.tables.heads = []
        for rule in rules:
            self.add(self.ops.Implies(entry, self.predicate(rule, head, self.initial)))
        self.tables.forward([counter] if ranged else [v for v in changed.values() if self.ops.is_int(v)])

        if ranged:
            test = counter < stop
        else:
            guard = node.args[0]
            test = self.boolean(self.expr(guard, head, entry), guard)
        taken = self.ops.And(entry, test)
        if not ranged:
            before = self.integer(self.expr(measure, head, taken), measure)
        self.jumps.append({"continue": [], "break": []})
        step = head.copy()
        self.statements(body, step, taken, False)
        jumps = self.jumps.pop()
        continued = jumps["continue"]
        step = self.join_jumps({key: step[key] for key in head}, continued)
        if continued:
            self.live = self.ops.Or(self.live, *(guard for guard, _ in continued))
        back = self.active(taken)
        if ranged:
            step[index] = counter + 1
            # The implicit increment is safe even when stop is usize.max.
            self.prove(self.ops.Implies(back, self.ops.And(counter < step[index], step[index] <= stop)),
                       node, "range_progress", "the induction variable must advance within the range")
        elif self.strong_progress:
            try:
                after = self.integer(self.expr(measure, step, back), measure)
                self.prove(self.ops.Implies(back, self.ops.And(0 <= after, after < before)), measure, "loop_decrease",
                           "the loop measure must decrease on every back edge",
                           goal=self.program.source(self.fn, measure), outcome={"before": before, "after": after})
            except (Rejected, Failure) as error:
                raise RetryProgress from error
        self.check_rules(rules, step, back, "step")
        if not ranged and (test_writes or not self.strong_progress):
            # The invariant holds before testing again, even on exit.
            # Compare only two consecutive entries to the body. Evaluate
            # the next test on a copy to preserve the induction head.
            following = step.copy()
            again = self.boolean(self.expr(guard, following, back), guard)
            continuing = self.ops.And(back, again)
            after = self.integer(self.expr(measure, following, continuing), measure)
            self.prove(self.ops.Implies(continuing, self.ops.And(0 <= after, after < before)),
                       measure, "loop_decrease", "the loop measure must decrease before the next iteration",
                       goal=self.program.source(self.fn, measure), outcome={"before": before, "after": after})

        # The induction step ends here. Only a false test or a break can
        # reach the next statement. Earlier returns have their own guards.
        breaks = jumps["break"]
        self.live = self.ops.Or(self.ops.And(self.live, self.ops.Not(back)), *(guard for guard, _ in breaks))
        env.update(self.join_jumps({key: head[key] for key in env}, breaks))

    def statements(self, items, env, path, returns):
        # A block and one symbolic iteration each own their proof names.
        # Back edges keep only the bindings visible at the loop header.
        outer = self.ghosts
        self.ghosts = outer.copy()
        try:
            for item in items[:-1] if returns else items:
                self.body(item, env, path, False)
            return self.body(items[-1], env, path, True) if returns else None
        finally:
            self.ghosts = outer

    def body(self, node, env, path, returns):
        if node.kind == "block":
            local = env.copy()
            result = self.statements(node.args, local, path, returns)
            for name in env:
                env[name] = local[name]
            return result
        if node.kind == "return":
            value = self.body(node.args[0], env, path, self.fn.result != "Unit")
            self.leave(self.active(path), self.outputs(env, value))
            return None
        if node.kind in ("break", "continue"):
            if not self.jumps:
                self.unsupported(node, "a jump outside a loop")
            taken = self.active(path)
            self.jumps[-1][node.kind].append((taken, env.copy()))
            self.live = self.ops.And(self.live, self.ops.Not(taken))
            return None
        if returns:
            return self.expr(node, env, path)
        if node.kind == "ghost":
            name, value = node.args
            if name.text == "self" or name.text in env or name.text in self.ghosts:
                self.reject(name, "ghost_shadow", "a proof binding needs its own local name")
            # Expressions are immutable snapshots. Updates to records
            # copy the affected fields and vector writes produce new arrays.
            self.ghosts[name.text] = self.expr(value, env | self.ghosts, None,
                                               self.initial, self.active(path))
        elif node.kind == "prove":
            # Discharge the claim before making it available. Both the
            # obligation and the new fact refer to this path and state.
            guard = self.active(path)
            if proof_calls.use_lemma(self, node, env, guard):
                return None
            claim = self.claim(node, env, self.initial, guard=guard)
            fact = self.ops.Implies(guard, claim)
            names = {term.text for term in preorder(node.args[0]) if term.kind == "NAME"}
            self.prove(fact, node, "assertion", "the claim may be false here",
                       goal=self.program.source(self.fn, node),
                       outcome={k: v for k, v in (env | self.ghosts).items() if k in names and
                                (k not in self.initial or k in self.locals)})
            if definitions.uses(self.program, node):
                self.tables.settle()
                fact = self.ops.Implies(guard, self.predicate(node, env, self.initial))
            self.add(fact)
        elif node.kind in ("loop", "range_loop"):
            self.loop(node, env, path)
        elif node.kind == "match":
            self.match(node, env, path, returns=False)
        elif node.kind == "branch":
            test = self.boolean(self.expr(node.args[0], env, path), node.args[0])
            yes, no = env.copy(), env.copy()
            self.body(node.args[1], yes, self.ops.And(path, test), False)
            if len(node.args) == 3:
                self.body(node.args[2], no, self.ops.And(path, self.ops.Not(test)), False)
            for key in env:
                env[key] = merge(self.ops, test, yes[key], no[key])
        elif node.kind in ("bind", "typed_bind", "mutable", "typed_mutable", "assign"):
            if node.args[0].text in self.ghosts:
                self.reject(node.args[0], "ghost_shadow", "a local cannot hide a proof binding")
            env[node.args[0].text] = self.expr(node.args[-1], env, path)
            if node.kind in ("mutable", "typed_mutable"):
                self.locals[node.args[0].text] = node.ty
        elif node.kind == "store":
            update(env, self.path(node.args[0]), self.expr(node.args[1], env, path))
        elif node.kind == "indirect_call":
            static_calls.invoke(self, node, env, path, merge)
        elif node.kind in ("call", "implicit_call", "method"):
            self.call(node, env, path)
        elif node.kind != "unit":
            self.unsupported(node, node.kind)

    def reading(self, fn, actual):
        """The value that a proved body returns for these arguments."""
        return Reading(self, fn).result(actual)


class Reading(Check):
    """Evaluate a body as the value it returns. Its own proof has settled every obligation in it."""

    def __init__(self, check, fn):
        self.__dict__.update(check.__dict__)
        self.owner = check
        self.fn = self.scope = fn
        self.streams = self.program.output.used[fn.symbol]
        self.ghosts, self.locals, self.ranged = {}, {}, set()
        self.returns, self.jumps, self.heads, self.calls = [], [], [], []
        self.live = self.ops.BoolVal(True)

    @property
    def serial(self):
        return self.owner.serial

    @serial.setter
    def serial(self, value):
        self.owner.serial = value

    def result(self, actual):
        value = self.body(self.fn.body, dict(actual), self.ops.BoolVal(True), True)
        for taken, change in self.returns:
            value = change["out"] if value is None else self.ops.If(taken, change["out"], value)
        return value

    def prove(self, condition, node, code, message, **extra):
        pass

    def invoke(self, node, target, actual, writes, env, path):
        if d := self.program.definitions.get(target.symbol):
            return self.tables.value(d, actual)
        if target.symbol in self.program.static.expressions:
            return static_calls.substitute(self, target, actual)
        return self.owner.equation(target, actual)


class Equation(Check):
    """Work out what a proved function computes, in terms of integers. Nothing here is left to prove."""

    def prove(self, *args, **extra):
        pass

    def model(self, *args, **extra):
        return True  # None would rule out a case.
