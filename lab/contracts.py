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

from . import bit_logic, bit_sets, byte_logic, chunk_logic, data_types, definitions, loan_check, output_logic, proof_calls
from . import effect_logic, file_logic, static_calls, storage, tally, worker_logic
from .focus_proof import Failure
from .induction import PROOF_ONLY, frame_allowance, loops, preorder, proof_order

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
    def __init__(self, data, *, evidence=None, operations=None, terms=None):
        # Use the same contract and control-flow rules for both paths.
        # Only expression construction and the source of answers change.
        self.evidence = evidence
        # Fresh local search and saved certificates both replay checked
        # steps on the same expression builder, with no solver context.
        self.replaying = evidence is not None and evidence.uses_kernel
        if self.replaying:
            from . import replay_terms as operations
        elif operations is None:
            import z3 as operations
            # Nested products can use up all memory long before they reach the step limit.
            operations.set_param("memory_max_size", MEMORY)
        self.ops = operations
        self.new_terms = terms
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
        self.imported = frozenset()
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
        storage.check_cleanup(self.records, data.get("candidate_c"))
        self.static = static_calls.Registry(self, function_types)
        self.output = output_logic.Effects(self.functions, self.static.targets)
        # Count resolved source calls once, including named chunk workers.
        # Induction may evaluate the same test twice. Both checks contribute
        # obligations, but a fresh and a cached proof have the same callers.
        self.runtime_calls = {name: tuple(c for c in fn.body.calls(self.static.targets) if c in self.functions)
                              for name, fn in self.functions.items()}
        self.operations, self.opaque, self.effect_users = {}, set(), {}
        self.effect_modules = effect_logic.plan(self) if data.get("effect_modules") else {}
        self.equations = proof_calls.Equations(self.functions, self.static)
        self.definitions = definitions.find(self)
        # What Z3 leaves open gets a second look without a solver, for at most this many steps.
        # A record read involves several arrays. The local search can often
        # supply a small checked witness for all of them at once.
        # Effect contracts can connect several traces through a helper.
        retry = (self.definitions or self.writable_slices or self.effect_modules
                 or (self.storage or {}).get("record_widths"))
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
                storage.verify_transfers(self.storage, self.data["usize_bits"], self.evidence)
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
            if (fn.symbol not in self.effect_users and "inputs" in info
                    and info.get("function") == fn.name and info.get("file") == self.paths[fn.file]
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
        if fn.symbol in self.imported:
            # Even a diagnostic must respect the component boundary.
            raise ValueError("the caller has only this function's contract")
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
        self.imported = frozenset()
        if self.evidence is not None:
            if not self.evidence.transient and (cache is not None or not deployed and not self.evidence.uses_kernel):
                raise ValueError("a certificate needs a fresh proof of the entire unit")
            # Only a separately replayed component can supply proofs. Its
            # checker derives these symbols from this compiler's import graph.
            self.imported = self.evidence.begin(self, target, library, focus=not deployed) or frozenset()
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
            # The ordinary vacuity check covers a single result unless
            # the contract also constrains a stream or file event.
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
        effects = effect_logic.verify(self) if self.effect_modules else None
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
        if effects:
            file_logic.slots(self, order)
        self.unused = self.idle() if self.definitions else set()
        if self.unused:
            graph = {s: tuple(t for t in calls if t not in self.unused) for s, calls in graph.items() if s not in self.unused}
            _, _, layers = proof_order(graph)
        # Native calls check available stack space. Only WASI counts frames
        # and needs disjoint allowances for nested recursive groups.
        limit = 128 if deployed and target == "wasm32-wasi" else 0
        self.frame_budget = limit // layers if layers else 0
        if limit and self.static.sites:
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
                if limit and not self.frame_budget and name not in self.unused:
                    self.reject(fn, fn.measures[0], "recursion_limit", "too many nested recursive groups")
        if cache is not None:
            cache.prepare(self, solver)
        for name in order:
            if name in self.imported:
                self.equations.checked.add(name)
                continue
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
        if self.evidence is not None and self.evidence.transient:
            # Check every new answer before a verdict can be cached or
            # the caller can use this unit's C. Later queries are separate.
            self.evidence.check_fresh()
            self.evidence = None
        runtime = sorted({name for f in self.functions.values() for name in f.body.calls()
                          if name in byte_logic.PRIMITIVES})
        return {
            **({"runtime_functions": runtime} if runtime else {}),
            **({"static_functions": self.static.report(self)} if self.static.types else {}),
            **({"open_to_functions": takers} if library and (takers := self.static.takers(self)) else {}),
            **({"storage": self.storage} if self.storage else {}),
            **({"output": self.output.report()} if self.output.direct else {}),
            **({"parallel": self.parallel} if self.parallel else {}),
            **({"effect_proof": effects} if effects else {}),
            **({"data_types": [t.report(self.paths) for t in self.types.instances.values()]}
               if self.types.instances else {}),
            "proved": self.data["name"], "effects": self.effects,
            **({"instances": [f.name for f in self.targets]} if self.targets[0].template else {}),
            "obligations": sum(row["obligations"] for row in reports),
            "calls": sum(row["calls"] for row in reports), "functions": reports,
            "usize_bits": self.data["usize_bits"],
            **({"requires_sufficient_stack": True} if deployed and not limit and layers else {}),
            **({"recursion_limit": limit} if limit and (self.frame_budget or self.static.sites) else {}),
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
    if value is None:
        return None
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
    if isinstance(value, storage.Handle):
        return {"opaque": value.ty}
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


# The feature classes share this check's state and dispatch through self.
# Reading, Equation and the partial verifier override individual operations.
from .contract_values import SymbolicValues
from .contract_queries import ProofQueries
from .contract_witnesses import Diagnostics
from .contract_expressions import Expressions
from .contract_calls import Calls
from .contract_flow import ControlFlow


class Check(SymbolicValues, ProofQueries, Diagnostics, Expressions, Calls, ControlFlow):
    """Check one function or record in its own proof context."""

    def __init__(self, program, fn):
        self.program = program
        # Keep memoized terms local to a function with its own solver context.
        # In a shared context even allocation order can change a witness.
        self.ops = program.new_terms() if getattr(program, "new_terms", None) and program.quantified else program.ops
        self.fn = fn
        self.strong_progress = False
        self.scope = fn
        self.streams = program.output.used[fn.symbol] if isinstance(fn, Function) else ()
        if program.effect_modules:
            self.files = file_logic.Files(self)
            self.workers = worker_logic.Fold(self)
        # A cache hit skips earlier declarations. Keep their allocation
        # order out of array and caller proofs so cold and warm witnesses
        # agree. Even collecting a checked helper can change a scalar model.
        # Only the solver needs this context. Replay shares the outer one.
        ordinary = program.evidence is None or program.evidence.transient
        separate = (program.logic != LOGIC or program.specialized or program.unions or
                    (type(self) is Check and ordinary and program.runtime_calls.get(fn.symbol)))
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
        if self.program.effect_modules:
            self.files.abstract(f, possible, f.node)
        return possible

    def verify(self):
        f = self.fn
        # The native driver reads the input before calling the body.
        # Calls in the body must still have a supported contract or model.
        allowed = {"state", "io", "alloc"} if f.stdin else {"state"}
        if self.program.storage or self.program.data["target"] is None:
            allowed.add("alloc")
        allowed.update(self.program.effect_users.get(f.symbol, ()))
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
        if self.program.effect_modules:
            self.files.finish(after, exits)
            self.workers.finish(after, exits)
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
        if not self.streams and "#files" not in possible and f.symbol not in self.program.check_slots:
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
