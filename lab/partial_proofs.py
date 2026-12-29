"""Prove the functions of a program one at a time and build the program either way.

A proof reads one body, the types it uses and the contracts that were proved
before it. A call to any other function can return any value of its type. The C
of a proved function then drops the overflow and loop progress checks that its
proof rules out, as long as no code without a proof can break what the proof
relies on. If such code can only break a requires clause, the function keeps
its checks and gets a second version without them.

When a function has no handwritten contract and a full proof fails (for example
because one check cannot be proved or a while loop has no written invariant),
a bounded per-check safety pass keeps any unproved runtime check, safely uses
surviving checks at C sequence points, infers simple loop invariants and callee
summaries, and drops only the overflow and while-loop progress checks that are
proved.
"""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field, replace
from functools import cache, partial
from hashlib import sha256
import re

# This also loads the proof cache before anything else that a proof uses.
from lab import verified
from lab import (bit_logic, byte_logic, certificates, contract_flow, contracts, data_types,
                 definitions, module_proofs, promises, proof_calls, prove_vector, proven_arithmetic,
                 static_calls, storage, versions)
from lab.contracts import (ARITHMETIC, COMPARE, EXPLICIT, SLICE_ELEMENTS, WRITABLE,
                           Call, Check, Marker, Option, Outcome, Program, Rejected, Replay, Slice, Union,
                           checked_arithmetic, literal, settings, solver_problem, update)
from lab.focus_proof import Failure, count, explain
from lab.induction import PROOF_ONLY, loop_parts, preorder, proof_order
from lab.proven_arithmetic import (ALL_SITE_KINDS, PROVEN_SITES, SITE_ARITH, SITE_DIVREM, SITE_INDEX,
                                   SITE_LOOP_AFTER, SITE_LOOP_BEFORE, SITE_POP, SITE_SET, SITE_SLICE)
from lab.versions import walk

_CONTRACT_MERGE = contracts.merge


def merge(ops, test, yes, no):
    """Join two symbolic values. Arena handles have no state, so they stay opaque."""
    if isinstance(yes, storage.Handle) or isinstance(no, storage.Handle):
        if not (isinstance(yes, storage.Handle) and isinstance(no, storage.Handle) and yes.ty == no.ty):
            raise ValueError("incompatible handles")
        return yes
    return _CONTRACT_MERGE(ops, test, yes, no)


# Check bodies merge through the contracts and control-flow bindings. Handles
# appear in records such as the TypeScript parser state, so both sites must
# keep those fields opaque instead of handing them to Z3.
contracts.merge = merge
contract_flow.merge = merge

_REPLAY_BIND = Replay.bind


def _replay_bind(self, dest, formals, src, actuals):
    """Skip opaque handles when a counterexample is replayed. They have no Z3 term."""
    if isinstance(formals, dict) and isinstance(actuals, dict):
        formals = {key: formal for key, formal in formals.items()
                   if not isinstance(formal, storage.Handle) and not isinstance(actuals.get(key), storage.Handle)}
        actuals = {key: actuals[key] for key in formals}
    return _REPLAY_BIND(self, dest, formals, src, actuals)


Replay.bind = _replay_bind


CLAUSES = ("requires", "ensures", "decreases")
# These parts of a declaration state something. They don't run.
STATED = ("where", *CLAUSES, *PROOF_ONLY)
# Generated code can have functions that take minutes to prove. The longest one in this repository has 1,915 parts.
LONGEST = 10_000
# Deterministic solver budgets for per-check safety proofs.
STEP_RLIMIT = 50_000
HOUDINI_RLIMIT = 25_000
SUMMARY_RLIMIT = 25_000
SAFETY_BUDGET = 4_000_000
MAX_HOUDINI_ROUNDS = 8
MAX_HOUDINI_CANDIDATES = 48
MAX_HOUDINI_DEPTH = 2
MAX_SUMMARY_CLAUSES = 64
MAX_ENTRY_CANDIDATES = 64
# Runtime checks that stay in C and trap before later code can run when kept.
RUNTIME_CHECKS = frozenset({"out_of_range", "out_of_bounds", "zero_divisor",
                            "shift_count", "empty_pop", "storage_limit"})
ARITH_OPS = frozenset({"+", "-", "*"})

# These primitives take their arguments by value. They can change the
# contents behind an arena handle, never a vector descriptor or a caller's
# plain fields. Draw a fresh result on *each* read, even through aliases.
# Keep every check in the helper and never infer a full proof from it.
OPAQUE_CALLS = frozenset("""
    buf_push buf_truncate buf_append buf_clear buf_size buf_bytes buf_take_bytes
    word_len word_get word_set word_push word_pop word_truncate
    map_len map_get map_has map_put map_add map_number map_key
    text_set text_get text_append text_length
    tree_len tree_kind tree_parent tree_depth tree_error tree_size
    regex_test regex_start regex_end regex_capture_start regex_capture_end glob_test
    number_text error_text join_bytes parse_num utf8_error real_end compare_bytes find_ascii_fold
""".split())


def names(parts):
    """Every resolved name and type, in a fixed order.

    Each starts with a digit, so a local or a field never looks like one. Only
    main has no number, and no proof gets past a call to it.
    """
    # In a contract, a variable also carries the name of any function that is spelled the same.
    return sorted({text for part in parts for node in walk(part)
                   for text in node[3:4 if node[0] == "variable" else 5] if text[:1].isdigit()})


def stated(node):
    """Every part of the contracts, rules and proof steps in a declaration."""
    return [part for outer in walk(node) if outer[0] in STATED for part in walk(outer)]


def reason(code, message):
    return {"code": code, "message": message}


class Unproved(Exception):
    """This function keeps its checks. The program still builds."""

    def __init__(self, code, message):
        self.reason = reason(code, message)


class Tree:
    """The checked program and how its functions depend on each other."""

    def __init__(self, data):
        self.data = data
        self.items = {item["node"][5][4]: item for item in data["definitions"]}
        if len(self.items) != len(data["definitions"]):
            raise ValueError("duplicate resolved name in the checked tree")
        self.functions = {name: item["node"] for name, item in self.items.items() if item["node"][0] == "function"}
        self.results, self.options = data.get("result_types", {}), data.get("option_types", {})
        # The compiler doesn't resolve a type or a case that a contract names.
        self.named = defaultdict(set)
        for name, item in self.items.items():
            if name not in self.functions:
                cases = [part[5][4] for part in item["node"][5:] if part[0] == "variant"]
                for text in (item.get("template", name), *cases):
                    self.named[text.split("_", 1)[-1]].add(name)
        self.lines = {}
        # Whoever calls one of these functions or builds one of these records has a condition to show.
        self.strict = {name for name, item in self.items.items()
                       if any(part[0] in ("requires", "where") for part in item["node"][5:])}
        # Writable slices are modeled as fixed-length views. Overlap checks stay
        # unless a call proves the loans disjoint.
        self.exclusive_slices = {name for name, node in self.functions.items()
                                 if any(group[0] == "exclusive_slice" for group in node[6][5:])}
        self.whiles = {name for name, node in self.functions.items()
                       if any(part[0] == "loop" for part in walk(node[-1], PROOF_ONLY))}
        # A mention in a contract counts too. No proof may rest on itself.
        self.mentions = {name: [other for other in names(node[6:]) if other in self.functions]
                         for name, node in self.functions.items()}
        # The code that runs either calls a function or passes it around. Only a call can build a record.
        self.callers, self.passed = defaultdict(set), set()
        for name, node in self.functions.items():
            targets = set()
            for part in walk(node[-1], PROOF_ONLY):
                if part[0] in ("call", "implicit_call"):
                    targets.add(id(part[5]))
                    self.callers[part[5][4]].add(name)
                elif part[4] in self.functions and id(part) not in targets:
                    self.passed.add(part[4])
        self.bound = {caller for name in self.strict for caller in self.callers[name]}

    def line(self, file, start):
        if file not in self.lines:
            source = self.data["modules"][file]["source"].encode()
            self.lines[file] = [0, *(m.end() for m in re.finditer(rb"\r\n|\r|\n", source))]
        return bisect_right(self.lines[file], start)

    def name(self, symbol):
        """The name in the source. The tree only has a number for a lambda or an instance of generic code."""
        item = self.items[symbol]
        if symbol.startswith("0L"):
            return f"lambda@{item['node'][1]}"
        name = item.get("template", symbol).split("_", 1)[-1]
        types = ",".join(label for _, _, label in item.get("substitution", ()))
        return f"{name}[{types}]" if types else name

    def place(self, symbol):
        return {"name": self.name(symbol), "file": self.data["modules"][self.items[symbol]["file"]]["path"]}

    def describe(self, symbol):
        item = self.items[symbol]
        return {**self.place(symbol), "line": self.line(item["file"], item["node"][1]), "effects": item["effects"]}

    def contract(self, symbol, clauses=("requires", "ensures")):
        return any(clause[0] in clauses for clause in self.functions[symbol][8:-1])

    def claims(self, symbol):
        """Does the source state something to prove here?"""
        return self.contract(symbol) or any(part[0] == "prove" for part in walk(self.functions[symbol][-1]))

    def supports_effects(self, symbol):
        return not (set(self.items[symbol]["effects"]) - {"state", "alloc"})

    def too_long(self, symbol):
        return sum(1 for _ in walk(self.functions[symbol])) > LONGEST

    def screen(self, symbol, cycles, checked):
        """Skip a function that has nothing to gain or that no proof of a single function covers."""
        if (symbol not in checked and symbol not in self.whiles
                and symbol not in self.bound and not self.claims(symbol)):
            raise Unproved("nothing_to_prove", "no contract or supported check to prove")
        if symbol in cycles:
            raise Unproved("recursive_call", "a recursive function needs a proof of the whole program")
        if used := [self.name(name) for name in names(stated(self.functions[symbol])) if name in self.callers[name]]:
            raise Unproved("unsupported_proof", f"its contract or a proof step uses {used[0]}, which calls itself. "
                           "That needs a proof of the whole program")
        if not self.supports_effects(symbol):
            raise Unproved("unsupported_effect", "a function with effects needs a proof of the whole program")
        if self.too_long(symbol):
            raise Unproved("proof_limit", "this function is too long for a proof of its own")

    def unit(self, symbol, proved):
        """The proof input for one function. Every other function is only a header.

        The header of a proved function keeps its contract.
        """
        found, results, options, todo = {}, {}, {}, [symbol]
        while todo:
            # The key of a vector is the key of its elements with this prefix.
            name = todo.pop().removeprefix("0V")
            if name in found or name in results or name in options:
                continue
            if name in self.results:
                results[name] = self.results[name]
                todo += results[name]
            elif name in self.options:
                options[name] = self.options[name]
                todo.append(options[name][1])
            elif item := self.items.get(name):
                if item["node"][0] == "static_callback":
                    raise Unproved("unsupported_proof", "a stored function needs a proof of the whole program")
                if item.get("opaque"):
                    raise Unproved("unsupported_type", f"no proof rule for {self.name(name)}")
                if name in self.functions and name != symbol:
                    item = header(item, name in proved)
                found[name] = item
                todo += names([item["node"]])
                todo += [key for _, key, _ in item.get("substitution", ())]
                # A case can have the name of a contract operator, such as byte. Without
                # its union, the same contract would mean something else in this proof.
                todo += sorted({ty for part in stated(item["node"]) if part[0] == "NAME"
                                for ty in self.named.get(part[4], ())})
        modules = [{**module, "unions": [ty for ty in module.get("unions", ()) if ty in found]}
                   for module in self.data["modules"]]
        return {"proof_ir": 1, "revision": self.data["revision"], "usize_bits": self.data["usize_bits"],
                "target": None, "body": [0, 0], "modules": modules,
                "definitions": list(found.values()), "result_types": results, "option_types": options}


def header(item, contract):
    *start, body = item["node"]
    parts = start[:8] + [clause for clause in start[8:] if contract or clause[0] not in CLAUSES]
    return {**item, "node": [*parts, ["unknown_body", *body[1:4], ""]]}


@dataclass
class Proof:
    """A proved function and what its proof takes for granted."""

    report: dict
    # Functions whose ensures clauses it uses and records whose rules it uses.
    contracts: set
    rules: set
    # C assertions about the target.
    checks: str
    # Whether it relies on the limit on the length of a vector.
    vectors: bool
    # See promises.condition.
    test: str | None
    # Callees whose inferred runtime summaries this proof relies on.
    summaries: set = field(default_factory=set)


@dataclass
class SafetyProof:
    """Per-check safety proof and optional runtime-only callee summary."""

    # The source spans of the checks that can go, by the kind of their site in the C.
    proved: dict
    kept_obligations: set
    obligations: int
    contracts: set
    summaries: set
    rules: set
    checks: str
    vectors: bool
    summary: tuple = ()
    entry_callers: set = field(default_factory=set)
    call_site_facts: dict = field(default_factory=dict)

    def elision_count(self):
        return sum(map(len, self.proved.values()))


def entry_candidates(ops, target, env):
    """Deterministic candidate entry facts over a callee's scalar and slice parameters."""
    if len(target.params) > 8:
        return []
    ints, lengths = [], []
    for name, _, _ in target.params:
        val = env.get(name)
        if val is None:
            continue
        if ops.is_int(val):
            ints.append(("param", name))
        elif isinstance(val, Slice):
            lengths.append(("param_len", name))
    zero = ("const", 0)
    cands = [(">", value, zero) for value in (*ints, *lengths)]
    for p in ints:
        for s in lengths:
            cands += [("<", p, s), ("<=", p, s)]
    for i, s1 in enumerate(lengths):
        for s2 in lengths[i + 1:]:
            cands += [("==", s1, s2), ("<=", s1, s2), ("<=", s2, s1)]
    for i, p1 in enumerate(ints):
        for p2 in ints[i + 1:]:
            cands += [("<", p1, p2), ("<=", p1, p2), ("<", p2, p1), ("<=", p2, p1)]
    cands += [("<=", ("param_plus_len", p[1], s1[1]), s2)
              for p in ints for s1 in lengths for s2 in lengths if s1 != s2]
    return [(("always",), *cand) for cand in cands[:MAX_ENTRY_CANDIDATES]]


def is_checked_arith_node(node):
    if node.kind in ("add", "sub"):
        return True
    return node.kind == "binary" and node.args[1].text in ARITH_OPS


def site_kind(node, code):
    """The kind of site in the C that makes this check, if a proof can drop it."""
    if code == "out_of_range" and is_checked_arith_node(node):
        return SITE_ARITH
    if code == "out_of_bounds":
        if node.kind in ("index", "slot_index"):
            return SITE_INDEX
        if node.kind == "slice":
            return SITE_SLICE
        if storage.operation(node) == "set":
            return SITE_SET
    if code == "empty_pop" and storage.operation(node) == "pop":
        return SITE_POP
    return None


def resolve_summary_guard(ops, spec, after):
    kind = spec[0]
    if kind == "always":
        return ops.BoolVal(True)
    out = after.get("out")
    if out is None:
        return None
    if kind == "ok":
        return out.ok if isinstance(out, Outcome) else None
    if kind == "err":
        return ops.Not(out.ok) if isinstance(out, Outcome) else None
    if kind == "some":
        return out.present if isinstance(out, Option) else None
    if kind == "none":
        return ops.Not(out.present) if isinstance(out, Option) else None
    if kind == "ok_tag_ne":
        if isinstance(out, Outcome) and isinstance(out.success, Union):
            return ops.And(out.ok, out.success.tag != spec[1])
        return None
    if kind == "ok_tag_eq":
        if isinstance(out, Outcome) and isinstance(out.success, Union):
            return ops.And(out.ok, out.success.tag == spec[1])
        return None
    if kind == "tag_ne":
        return out.tag != spec[1] if isinstance(out, Union) else None
    if kind == "tag_eq":
        return out.tag == spec[1] if isinstance(out, Union) else None
    if kind == "bool_true":
        return out if ops.is_bool(out) else None
    if kind == "bool_false":
        return ops.Not(out) if ops.is_bool(out) else None
    return None


def resolve_summary_val(ops, spec, initial, after):
    kind = spec[0]
    if kind == "const":
        return ops.IntVal(spec[1])
    if kind == "param":
        v = initial.get(spec[1])
        return v if v is not None and ops.is_int(v) else None
    if kind == "param_len":
        v = initial.get(spec[1])
        return v.length if isinstance(v, Slice) else None
    if kind == "param_plus1":
        v = initial.get(spec[1])
        return v + 1 if v is not None and ops.is_int(v) else None
    if kind == "param_plus_len":
        v, s = initial.get(spec[1]), initial.get(spec[2])
        return v + s.length if v is not None and ops.is_int(v) and isinstance(s, Slice) else None
    if kind == "param_len_plus1":
        v = initial.get(spec[1])
        return v.length + 1 if isinstance(v, Slice) else None
    if kind == "mut":
        return after.get(spec[1])
    if kind == "mut_len":
        v = after.get(spec[1])
        return v.length if isinstance(v, Slice) else None
    out = after.get("out")
    if kind == "out":
        return out if out is not None and ops.is_int(out) else None
    if kind == "out_ok":
        return out.success if isinstance(out, Outcome) and out.success is not None and ops.is_int(out.success) else None
    if kind == "out_some":
        return out.payload if isinstance(out, Option) and out.payload is not None and ops.is_int(out.payload) else None
    if kind == "out_len":
        return out.length if isinstance(out, Slice) else None
    return None


def instantiate_clause(ops, clause, initial, after):
    guard_spec, op, lhs_spec, rhs_spec = clause
    guard = resolve_summary_guard(ops, guard_spec, after)
    lhs = resolve_summary_val(ops, lhs_spec, initial, after)
    rhs = resolve_summary_val(ops, rhs_spec, initial, after)
    if guard is None or lhs is None or rhs is None:
        return None
    rel = COMPARE[op](lhs, rhs)
    return rel if guard_spec[0] == "always" else ops.Implies(guard, rel)


def instantiate_summary(ops, summary, initial, after):
    facts = []
    for clause in summary:
        fact = instantiate_clause(ops, clause, initial, after)
        if fact is not None:
            facts.append(fact)
    return facts


def scalar_entries(ops, env):
    """Deterministic map of scalar variable / slice-length names to Z3 Int terms."""
    out = {}
    for key in sorted(env):
        val = env[key]
        if val is None:
            continue
        if ops.is_int(val):
            out[key] = val
        elif isinstance(val, Slice):
            out[f"{key}.len"] = val.length
    return out


def loop_constants(node, bounds):
    """Collect small deterministic integer literals appearing in a loop AST."""
    found = set()
    for part in preorder(node):
        if part.kind == "number":
            raw = part.args[0].text.lstrip("0") or "0"
            if len(raw) <= 20:
                val = int(raw)
                if 0 <= val <= bounds["u64"][1]:
                    found.add(val)
    found.update((0, 1))
    return sorted(found)[:10]


def copied(value, depth):
    """Copy a container, and the containers in it down to this depth."""
    if not depth or not isinstance(value, (dict, list, set)):
        return value
    copy = value.copy()
    if depth > 1:
        for key in copy if isinstance(copy, dict) else range(len(copy)):
            copy[key] = copied(copy[key], depth - 1)
    return copy


# What a pass over a loop body changes, and how deep to copy it. Only a pass
# that isn't a probe records its progress. The facts and tables have marks of
# their own. The solver budget is spent either way.
STATE = {"pending": 1, "_unsequenced_depth": 0, "live": 0, "returns": 1, "jumps": 3, "heads": 1, "calls": 1,
         "locals": 1, "ghosts": 1, "ranged": 1, "_local_kept": 0}
PROGRESS = {"obligations": 0, "sites_proved": 2, "sites_kept": 2, "call_site_facts": 2, "visited_call_nodes": 1,
            "kept_obligations": 1, "used_contracts": 1, "used_summaries": 1}


class SafetyCheck(Check):
    """Per-check safety verifier with C sequence-point check assumptions, Houdini, and callee summaries.

    Never assumes fn.pre, so every elided check and inferred callee summary holds
    unconditionally for all callers without needing a second function version.
    """

    def __init__(self, program, fn, summaries=None, *, entry_facts=(), track_callees=()):
        super().__init__(program, fn)
        self.summaries = summaries or {}
        self.entry_facts = tuple(entry_facts)
        self.track_callees = set(track_callees)
        self.budget_left = SAFETY_BUDGET
        self.last_rlimit = 0
        self.pending = []
        self._unsequenced_depth = 0
        self._probing = False
        self._houdini_depth = 0
        self._local_kept = 0
        # Every visit to a check lands in one of these, as kind of site -> source spans.
        self.sites_proved = defaultdict(set)
        self.sites_kept = defaultdict(set)
        self.used_bytes_limit = False
        self.call_site_facts = {}
        self.visited_call_nodes = set()
        self.kept_obligations = set()
        self.used_contracts = set()
        self.used_summaries = set()
        if self.solver is not None:
            self.solver.set(rlimit=STEP_RLIMIT, random_seed=0)

    def _is_known_type(self, ty):
        if (ty in ("Bool", "Unit", "Bytes", "ByteVec", "ByteView")
                or ty in self.program.bounds or ty in self.program.records
                or ty in self.program.unions or ty in self.program.options
                or ty in self.program.results or ty in self.program.markers
                or ty in self.program.static.types):
            return True
        if ty.startswith("0V"):
            return self._is_known_type(ty[2:])
        return ty in storage.HANDLES

    def _is_abstract_element(self, ty):
        if ty in SLICE_ELEMENTS or ty in self.program.static.types:
            return False
        if ty in self.program.records and ty in (self.program.storage or {}).get("element_limits", ()):
            return False
        return self._is_known_type(ty)

    def _consume_rlimit(self):
        if self.solver is None:
            return
        try:
            now = int(self.solver.statistics().get_key_value("rlimit count"))
        except Exception:  # Z3 leaves out a count that it doesn't have.
            spent = 1000
        else:
            spent = max(0, now - self.last_rlimit)
            self.last_rlimit = now
        self.budget_left = max(0, self.budget_left - spent)

    def _query_unsat(self, condition, limit):
        """Return True iff `condition` is provably valid (Not(condition) is unsat) within budget."""
        if self.ops.is_true(condition):
            return True
        if self.budget_left <= 0 or self.solver is None:
            return False
        step = min(limit, self.budget_left)
        self.solver.set(rlimit=step, random_seed=0)
        violation = self.ops.Not(condition)
        assumptions = (*self.tables.local, *self.pending)
        terms = self.terms((violation, *assumptions))
        try:
            result = self.check(self.solver, *terms)
        finally:
            self._consume_rlimit()
        return result == self.ops.unsat

    def flush_pending(self):
        """Commit buffered surviving runtime checks at a guaranteed C11 sequence point."""
        if self._unsequenced_depth == 0 and self.pending:
            self.add(*self.pending)
            self.pending.clear()

    def prove(self, condition, node, code, message, *, args=None, outcome=None, **extra):
        if not self._probing:
            self.obligations += 1
        proved = self._query_unsat(condition, HOUDINI_RLIMIT if self._probing else STEP_RLIMIT)
        if not self._probing:
            if not proved:
                self.kept_obligations.add((node.start, node.end, code))
            if kind := site_kind(node, code):
                (self.sites_proved if proved else self.sites_kept)[kind].add((node.start, node.end))
        if proved:
            return True
        self._local_kept += 1
        # Only assume checks that ACTUALLY remain and trap in C!
        if code in RUNTIME_CHECKS or (code == "assertion" and node.kind == "call"):
            self.pending.append(condition)
        return False

    def borrowed(self, ty, site, *, owner=False):
        if self._is_abstract_element(ty):
            length = self.fresh("usize", site)
            self.add(length <= self.program.bounds["isize"][1])
            self.used_bytes_limit = True
            zero = self.ops.IntVal(0)
            return Slice(ty, self.ops.K(self.ops.IntSort(), zero), zero, length, [])
        result = super().borrowed(ty, site, owner=owner)
        if ty == "u8" and not owner:
            # Native Slop commands cap every Bytes producer (stdin, files,
            # allocations, views, literals) at PTRDIFF_MAX.
            self.add(result.length <= self.program.bounds["isize"][1])
            self.used_bytes_limit = True
        return result

    def fresh(self, ty, site):
        if ty == "Unit":
            return None
        return super().fresh(ty, site)

    def payload_equal(self, ty, left, right, node):
        if ty == "Unit":
            return self.ops.BoolVal(True)
        return super().payload_equal(ty, left, right, node)

    def access(self, node, base, bounds, path, logic):
        if isinstance(base, Slice) and self._is_abstract_element(base.element):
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
                return Slice(base.element, base.data, self.ops.IntVal(0), hi - lo, [])
            return self.fresh(base.element, node)
        return super().access(node, base, bounds, path, logic)

    def _eval_unsequenced(self, evaluators):
        """Evaluate unsequenced C siblings without leaking pending kept checks between them."""
        base = list(self.pending)
        extra = []
        results = []
        self._unsequenced_depth += 1
        try:
            for fn in evaluators:
                self.pending = list(base)
                results.append(fn())
                extra.extend(self.pending[len(base):])
        finally:
            self._unsequenced_depth -= 1
            self.pending = base + extra
        return results

    def storage_operation(self, node, env, path, op):
        if op == "new":
            item = storage.element(node.ty)
            if self._is_abstract_element(item):
                zero = self.ops.IntVal(0)
                return Slice(item, self.ops.K(self.ops.IntSort(), zero), zero, zero, [])
            return super().storage_operation(node, env, path, op)
        if op in ("move", "len", "view", "snapshot"):
            return super().storage_operation(node, env, path, op)
        if node.kind == "method":
            receiver, _, *args = node.args
        else:
            _, receiver, *args = node.args
        place = self.path(receiver)
        operands = self._eval_unsequenced([lambda a=arg: self.expr(a, env, path) for arg in args])
        view = env
        for name in place:
            view = view[name]
        if not isinstance(view, Slice):
            self.unsupported(receiver, "this vector receiver")
        if view.fixed and op != "set":
            self.unsupported(node, "a change to the length of a writable slice")
        if self._is_abstract_element(view.element):
            guard = self.active(path)
            size = view.length
            result = None
            if op == "push":
                # Exact sizeof(T) is platform-dependent, so push's allocation check is never proved;
                # however sizeof(T) >= 1 guarantees size + 1 <= isize.max whenever push returns.
                self._local_kept += 1
                if not self._probing:
                    self.obligations += 1
                    self.kept_obligations.add((node.start, node.end, "storage_limit"))
                self.pending.append(self.ops.Implies(guard, size + 1 <= self.program.bounds["isize"][1]))
                updated = replace(view, length=size + 1, literal=None, encoding=None, parts=())
            elif op == "set":
                i, _ = operands
                self.prove(self.ops.Implies(guard, self.ops.And(0 <= i, i < size)), node, "out_of_bounds",
                           "replacement index may be outside the vector", outcome={"length": size, "index": i})
                updated = replace(view, literal=None, encoding=None, parts=())
            elif op == "pop":
                self.prove(self.ops.Implies(guard, size > 0), node, "empty_pop", "the vector may be empty",
                           outcome={"length": size})
                updated = replace(view, length=size - 1, literal=None, encoding=None, parts=())
                result = self.fresh(view.element, node)
            elif op == "clear":
                updated = replace(view, length=self.ops.IntVal(0), literal=None, encoding=None, parts=())
            else:
                self.unsupported(node, f"abstract vector operation {op}")
            update(env, place, updated)
            return result
        if op == "extend":
            self.require_bytes(operands[0], node)
        if view.labels and op in ("set", "push"):
            operands[-1] = static_calls.require(self, operands[-1], view.element, node).tag
        updated, result = storage.change(self.ops, view, op, operands, self.active(path), self.prove, node,
                                         self.program.storage["element_limits"])
        if op in ("pop", "swap_remove"):
            result = view.decode(result)
        update(env, place, updated)
        return result

    def match(self, node, env, path, old=None, returns=True, logic=None, expected=None):
        if path is None:
            return super().match(node, env, path, old, returns, logic, expected)
        value = self.expr(node.args[0], env, path, old, logic)
        self.flush_pending()
        after_subject = list(self.pending)
        branches = []
        arm_facts = []
        for taken, body, local in self.arms(node, value, env, path):
            self.pending = list(after_subject)
            result = self.body(body, local, self.ops.And(path, taken), returns)
            if returns and result is None:
                result = self.fresh(node.ty or self.fn.result, body)
            arm_facts.extend(self.pending[len(after_subject):])
            branches.append((taken, result, local))
        self.pending = after_subject + arm_facts
        _, result, changes = branches.pop()
        for taken, item, local in reversed(branches):
            if returns:
                result = merge(self.ops, taken, item, result)
            for key in env:
                changes[key] = merge(self.ops, taken, local[key], changes[key])
        for key in env:
            env[key] = changes[key]
        self.flush_pending()
        return result if returns else None

    def expr(self, node, env, path, old=None, logic=None, expected=None):
        if path is None:
            return super().expr(node, env, path, old, logic, expected)
        k, a = node.kind, node.args
        # Support Result[Unit, E] / Result[T, Unit] in safety proofs.
        if k in ("ok", "err") and node.ty in self.program.results:
            success, error = self.program.results[node.ty]
            if len(a) == 1 or "Unit" in (success, error):
                payload = self.expr(a[1], env, path, old, logic) if len(a) == 2 else None
                if k == "ok":
                    return Outcome(self.ops.BoolVal(True), None if success == "Unit" else payload,
                                   self.fresh(error, node))
                return Outcome(self.ops.BoolVal(False), self.fresh(success, node),
                               None if error == "Unit" else payload)
        # Allow abstract vector types (Vec[Record], Vec[Union], etc.) cleanly.
        if node.ty.startswith("0V") and self._is_abstract_element(node.ty[2:]):
            if k == "call" and storage.operation(node) == "new":
                return self.storage_operation(node, env, path, "new")
            if k == "match":
                return self.match(node, env, path, old, logic=logic, expected=expected)
            if k == "try":
                return self.propagate(node, self.expr(a[0], env, path, old, logic), path, env)
            node = replace(node, ty="")
        # Handle bitwise operations before generic binary arithmetic!
        if bit_logic.operation(node):
            return self.bitwise(node, path, logic, lambda part: self.expr(part, env, path, old, logic))
        # Isolate unsequenced operands so sibling C expressions cannot assume each other's kept checks.
        if k in ("add", "sub", "binary"):
            op = a[1].text if k == "binary" else "+" if k == "add" else "-"
            policy = None
            if op in EXPLICIT:
                op, policy = op[0], op[1]
            if op not in ARITHMETIC:
                self.unsupported(node, f"operator {op}")
            left_val, right_val = self._eval_unsequenced([
                lambda: self.integer(self.expr(a[0], env, path, old, logic), a[0]),
                lambda: self.integer(self.expr(a[-1], env, path, old, logic), a[-1]),
            ])
            if op in ("/", "%"):
                track_divrem = (node.ty == "usize" and not literal(a[-1]) and not self._probing)
                kept_before = self._local_kept
                value = self.divide(node, op, left_val, right_val, path, logic)
                if track_divrem:
                    sites = self.sites_proved if self._local_kept == kept_before else self.sites_kept
                    sites[SITE_DIVREM].add((node.start, node.end))
                if op == "%" and node.ty.startswith("u"):
                    valid_rem = self.ops.And(left_val >= 0, right_val > 0)
                    self.add(self.ops.Implies(valid_rem, self.ops.And(
                        0 <= value, value < right_val, value <= left_val,
                        self.ops.Implies(self.ops.And(left_val > 0, value == 0), right_val <= left_val),
                        self.ops.Implies(value > 0, left_val > 0),
                    )))
            else:
                value = ARITHMETIC[op](left_val, right_val)
            if policy is not None:
                value = self.explicit_integer(node, policy, value)
            else:
                self.range_check(node, value, path)
                self.ranged.add(id(node))
            if op == "-" and policy in (None, "%") and self.ops.is_int_value(right_val):
                return self.words.minus(left_val, right_val.as_long(), value, *self.program.bounds[node.ty])
            return value
        if k in ("slice", "index", "slot_index"):
            evals = [lambda: self.field(env, a[0]) if a[0].kind == "NAME" else self.expr(a[0], env, path, old, logic)]
            evals.extend(lambda b=b: self.integer(self.expr(b, env, path, old, logic), b) for b in a[1:])
            base, *bounds = self._eval_unsequenced(evals)
            return self.access(node, base, bounds, path, logic)
        if k == "branch" and len(a) == 3:
            test = self.boolean(self.expr(a[0], env, path, old, logic), a[0])
            self.flush_pending()
            after_test = list(self.pending)
            yes_env, no_env = env.copy(), env.copy()
            self.pending = list(after_test)
            yes = self.expr(a[1], yes_env, self.ops.And(path, test), old, logic, expected)
            yes_new = self.pending[len(after_test):]
            self.pending = list(after_test)
            no = self.expr(a[2], no_env, self.ops.And(path, self.ops.Not(test)), old, logic, expected)
            no_new = self.pending[len(after_test):]
            self.pending = after_test + yes_new + no_new
            for key in env:
                env[key] = merge(self.ops, test, yes_env[key], no_env[key])
            return merge(self.ops, test, yes, no)
        if k in ("both", "either"):
            left = self.boolean(self.expr(a[0], env, path, old, logic), a[0])
            self.flush_pending()
            guard = left if k == "both" else self.ops.Not(left)
            local = env.copy()
            right = self.boolean(self.expr(a[1], local, self.ops.And(path, guard), old, logic), a[1])
            for key in env:
                env[key] = merge(self.ops, guard, local[key], env[key])
            return self.ops.And(left, right) if k == "both" else self.ops.Or(left, right)
        if k == "compare":
            evals = [lambda term=term: self.expr(term, env, path, old, logic) for term in a[::2]]
            vals = self._eval_unsequenced(evals)
            left = vals[0]
            facts = []
            for op, right in zip(a[1::2], vals[1:]):
                if isinstance(left, data_types.Product) and op.text in ("==", "!="):
                    equal = self.payload_equal(left.ty, left, right, op)
                    if self.program.quantified:
                        equal = self.runtime_predicate(equal, op)
                    facts.append(equal if op.text == "==" else self.ops.Not(equal))
                elif (isinstance(left, Slice) and isinstance(right, Slice)
                      and left.element == right.element == "u8" and op.text in ("==", "!=")):
                    same = self.runtime_predicate(byte_logic.equal(self.ops, left, right), op)
                    facts.append(same if op.text == "==" else self.ops.Not(same))
                elif isinstance(left, (Union, Option)) and op.text in ("==", "!="):
                    equal = (self.option_equal(left, right, op) if isinstance(left, Option)
                             else self.union_equal(left, right, op))
                    if self.program.quantified:
                        equal = self.runtime_predicate(equal, op)
                    facts.append(equal if op.text == "==" else self.ops.Not(equal))
                elif isinstance(left, Marker) and isinstance(right, Marker) and left == right and op.text in ("==", "!="):
                    facts.append(self.ops.BoolVal(op.text == "=="))
                elif (self.ops.is_int(left) and self.ops.is_int(right) or
                      op.text in ("==", "!=") and self.ops.is_bool(left) and self.ops.is_bool(right)):
                    facts.append(self.words.compare(COMPARE[op.text], left, right))
                else:
                    self.reject(op, "contract_type", "expected comparable scalar values")
                left = right
            return self.ops.And(*facts)
        return super().expr(node, env, path, old, logic, expected)

    def bitwise(self, node, path, logic, evaluate):
        if path is None:
            return super().bitwise(node, path, logic, evaluate)
        args = node.args
        op = "~" if node.kind == "complement" else args[1].text
        if node.ty not in self.program.bounds:
            for part in args[::2]:
                self.integer(self.expr(part, {}, path), part)
        ty = bit_logic.word_type(self, node)
        lo, hi = self.program.bounds[ty]
        width = (hi - lo).bit_length()
        if op == "~":
            left = self.integer(evaluate(args[0]), args[0])
            return self.words.combine(op, left, None, lo, hi)
        if op in bit_logic.SHIFTS:
            count = args[-1]
            left, right = self._eval_unsequenced([
                lambda: self.integer(evaluate(args[0]), args[0]),
                lambda: self.integer(evaluate(count), count),
            ])
            guard = self.active(path)
            safe = self.ops.And(0 <= right, right < width)
            self.prove(self.ops.Implies(guard, safe), count, "shift_count",
                       f"shift count must be between 0 and {width - 1} for {ty}",
                       outcome={"count": right, "width": self.ops.IntVal(width)})
            return self.words.combine(op, left, right, lo, hi)
        left, right = self._eval_unsequenced([
            lambda: self.integer(evaluate(args[0]), args[0]),
            lambda: self.integer(evaluate(args[-1]), args[-1]),
        ])
        if (op == "&" and lo == 0
                and not self.ops.is_int_value(left) and not self.ops.is_int_value(right)):
            # Sound over-approximation for symbolic unsigned &: 0 <= (a & b) <= min(a, b).
            res = self.fresh(ty, node)
            self.add(self.ops.Implies(self.ops.And(0 <= left, 0 <= right),
                                      self.ops.And(0 <= res, res <= left, res <= right)))
            return res
        return self.words.combine(op, left, right, lo, hi)

    def call(self, node, env, path):
        op = storage.operation(node)
        if op:
            return self.storage_operation(node, env, path, op)
        name, *args = node.args
        symbol = name.text
        if symbol in storage.CONSTRUCTORS:
            return self.arena_handle(node, args, env, path)
        if symbol in OPAQUE_CALLS:
            if node.kind != "call" or node.ty not in ("usize", "Bool", "Unit", "Bytes", "i32", "i64"):
                self.unsupported(node, "this runtime call")
            self._eval_unsequenced([lambda a=arg: self.expr(a, env, path) for arg in args])
            self._local_kept += 1
            if not self._probing:
                self.kept_obligations.add((node.start, node.end, "runtime_call"))
            return self.fresh(node.ty, node)
        if symbol == "usize_max":
            return self.ops.IntVal(self.program.bounds["usize"][1])
        if symbol == "assert":
            condition, message = args
            ok, msg = self._eval_unsequenced([
                lambda: self.boolean(self.expr(condition, env, path), condition),
                lambda: self.require_bytes(self.expr(message, env, self.active(path)), message),
            ])
            fact = self.ops.Implies(self.active(path), ok)
            self.prove(fact, node, "assertion", "the runtime assertion may fail",
                       goal=self.program.source(self.fn, condition))
            return None
        if symbol in byte_logic.PRIMITIVES:
            evals = [lambda a=arg: self.expr(a, env, path) for arg in args]
            actual = [env["self"]] if node.kind == "implicit_call" else []
            actual.extend(self._eval_unsequenced(evals))
            if symbol == "narrow":
                value = self.integer(actual[0], node)
                self.range_check(node, value, path)
                return value
            if symbol == "trailing_zeros":
                return self.words.low(self.integer(actual[0], node))
            if symbol in byte_logic.SEARCHES | byte_logic.MARKS:
                view, start, *terms = actual
                guard = self.active(path)
                self.prove(self.ops.Implies(guard, self.ops.And(0 <= start, start <= view.length)),
                           node, "out_of_bounds", "search offset may be outside the byte string",
                           outcome={"offset": start, "length": view.length})
                if symbol in byte_logic.MARKS:
                    return self.words.given(byte_logic.marks(self.ops, symbol, view, start, *terms),
                                            view.start + start)
                result = self.fresh("usize", node)
                self.pending.append(self.ops.Implies(guard, byte_logic.search(self.ops, symbol, view, start, terms, result)))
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
            vals = self._eval_unsequenced([lambda a=arg: self.expr(a, env, path) for arg in args])
            value = data_types.Product(symbol, dict(zip(self.program.records[symbol], vals, strict=True)))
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
        call_args = [None, *args] if node.kind == "implicit_call" else list(args)
        actual, writes, loans = {}, {}, []
        evals = []
        param_meta = list(zip(target.params, call_args, strict=True))
        for (param, ty, mode), arg in param_meta:
            if mode in WRITABLE:
                def take_write(param=param, ty=ty, mode=mode, arg=arg):
                    place = ["self"] if arg is None else self.path(
                        arg.args[0] if self.lends_range(arg, mode) else arg)
                    value = self.place(env, place)
                    if mode == "exclusive_slice":
                        lent = self.lend(arg, ty, value, env, path)
                        return param, place, value, lent, True
                    if isinstance(value, Slice) and value.fixed:
                        self.unsupported(arg or node, "a writable slice in place of a vector")
                    return param, place, value, value, False
                evals.append(take_write)
            else:
                evals.append(lambda a=arg: env["self"] if a is None else self.expr(a, env, path))
        evaluated = self._eval_unsequenced(evals)
        for ((param, _, mode), arg), item in zip(param_meta, evaluated, strict=True):
            if mode in WRITABLE:
                _, place, before, value, lent = item
                if lent:
                    for other_place, prior in loans:
                        if other_place == place:
                            apart = self.ops.Or(prior.length == 0, value.length == 0,
                                                prior.start + prior.length <= value.start,
                                                value.start + value.length <= prior.start)
                            self.prove(self.ops.Implies(self.active(path), apart), arg or node,
                                       "loan_conflict", "writable slice arguments may overlap")
                    loans.append((place, value))
                actual[param] = value
                writes[param] = place, before
            else:
                actual[param] = item
        for param, (place, value) in writes.items():
            if isinstance(value, Slice) and self.place(env, place) is not value:
                self.unsupported(node, "a write to an argument that is already lent")
        return self.invoke(node, target, actual, writes, env, self.active(path))

    def invoke(self, node, target, actual, writes, env, path):
        if not self._probing and target.symbol in self.track_callees:
            self.visited_call_nodes.add(id(node))
            sym = target.symbol
            cands = self.call_site_facts.get(sym)
            if cands is None:
                cands = entry_candidates(self.ops, target, actual)
            surviving = []
            for clause in cands:
                if self.budget_left <= 0:
                    break
                fact = instantiate_clause(self.ops, clause, actual, {})
                if fact is not None and self._query_unsat(self.ops.Implies(path, fact), HOUDINI_RLIMIT):
                    surviving.append(clause)
            self.call_site_facts[sym] = surviving
        pre_ok = True
        for clause in target.pre:
            if not self.prove(self.ops.Implies(path, self.predicate(clause, actual, owner=target)),
                              node, "precondition",
                              f"call may violate {target.name}'s precondition", args=actual,
                              callee=target.name, contract_file=self.program.paths[target.file],
                              goal=self.program.source(target, clause)):
                pre_ok = False
        # Per-check safety never assumes a recursive call terminates, decreases,
        # or satisfies an unproved contract. Recursion stack guards stay in C.
        if target.symbol not in self.program.recursive:
            self.induction_call(node, target, actual, path)
        if target.symbol in self.program.static.expressions:
            return static_calls.substitute(self, target, actual)
        after = actual.copy()
        for param, ty, mode in target.params:
            if param in writes:
                after[param] = self.final(ty, mode, actual[param], node)
        if target.result != "Unit":
            after["out"] = self.fresh(target.result, node)
        self.add_streams(target, after, node)
        if pre_ok:
            if target.post and not self._probing:
                self.used_contracts.add(target.symbol)
            for clause in target.post:
                self.pending.append(self.ops.Implies(path, self.predicate(clause, after, actual, owner=target)))
            if d := self.program.definitions.get(target.symbol):
                proved = target.symbol in self.program.equations.checked
                value = self.tables.value(d, actual, unfold=proved)
                limits = () if proved else definitions.bound(self, d, actual, after["out"])
                self.pending.append(self.ops.Implies(path, self.ops.And(after["out"] == value, *limits)))
        if (summary := self.summaries.get(target.symbol)) and target.symbol not in self.program.recursive:
            if not self._probing:
                self.used_summaries.add(target.symbol)
            for fact in instantiate_summary(self.ops, summary, actual, after):
                self.pending.append(self.ops.Implies(path, fact))
        results = {key: after[key] for key in writes}
        for param, _, mode in target.params:
            if param in writes:
                place, before = writes[param]
                update(env, place, results[param] if mode == "exclusive" else
                       self.returned(before, actual[param], results[param]))
        if "out" in after:
            results["out"] = after["out"]
        self.calls.append(Call(path, target, actual, results))
        return after.get("out")

    def lent_slices(self, body):
        """Replacing elements keeps the length of a vector too."""
        yield from super().lent_slices(body)
        for item in body:
            for part in preorder(item):
                if part.kind == "method" and storage.operation(part) == "set":
                    yield id(part)

    def rewritten(self, view, site):
        if self._is_abstract_element(view.element):
            return replace(view, reads=[], literal=None, encoding=None, parts=())
        return super().rewritten(view, site)

    def _mark(self, *groups):
        """Remember what a pass over a loop body changes, for _rewind."""
        tables = self.tables
        return (len(self.facts), tables.mark(), copied(tables.heads, 1),
                {name: copied(getattr(self, name), depth) for group in groups for name, depth in group.items()})

    def _rewind(self, mark):
        facts, tables, heads, state = mark
        del self.facts[facts:]
        self.tables.release(tables)
        self.tables.heads = heads
        vars(self).update(state)

    def _houdini_candidates(self, node, rules, measure, ranged, index, start, initial, changed):
        """Build deterministic candidate loop invariants: list of (label, eval_fn(state) -> BoolRef)."""
        ops = self.ops
        candidates = []
        seen = set()

        def add_cand(tag, fn):
            if tag not in seen and len(candidates) < MAX_HOUDINI_CANDIDATES:
                seen.add(tag)
                candidates.append((tag, fn))

        # 1. Any handwritten invariants come first (evaluated with check_reads=True for definedness).
        for idx, rule in enumerate(rules):
            add_cand(("rule", idx), lambda st, r=rule, guard=None: self.predicate(
                r, st, self.initial, check_reads=True, guard=guard))

        entry_scalars = scalar_entries(ops, initial)
        changed_names = set(changed)
        mod_keys = sorted(k for k in entry_scalars if k.split(".", 1)[0] in changed_names)
        unmod_keys = sorted(k for k in entry_scalars if k.split(".", 1)[0] not in changed_names)

        def get_scalar(st, key):
            if key.endswith(".len"):
                v = st.get(key[:-4])
                return v.length if isinstance(v, Slice) else None
            return st.get(key)

        # 2. Monotonicity relative to loop-entry values.
        for k in mod_keys:
            if ranged and k == index:
                continue
            e0 = entry_scalars[k]
            add_cand(("ge_entry", k), lambda st, k=k, e0=e0: get_scalar(st, k) >= e0)
            add_cand(("le_entry", k), lambda st, k=k, e0=e0: get_scalar(st, k) <= e0)

        # 3. For-loop linear relations to (index - start): exact and upper bound.
        if ranged:
            for k in mod_keys:
                if k == index:
                    continue
                e0 = entry_scalars[k]
                add_cand(("for_eq", k), lambda st, k=k, e0=e0: get_scalar(st, k) == e0 + (st[index] - start))
                add_cand(("for_le", k), lambda st, k=k, e0=e0: get_scalar(st, k) <= e0 + (st[index] - start))

        # 4. Bounds against unmodified variables/slice lengths and measure + 1.
        for k in mod_keys:
            if ranged and k == index:
                continue
            for b in unmod_keys:
                bval = entry_scalars[b]
                add_cand(("le_unmod", k, b), lambda st, k=k, bval=bval: get_scalar(st, k) <= bval)
                add_cand(("ge_unmod", k, b), lambda st, k=k, bval=bval: get_scalar(st, k) >= bval)
                if b.endswith(".len") and measure is not None:
                    add_cand(("le_unmod1", k, b), lambda st, k=k, bval=bval: get_scalar(st, k) <= bval + 1)

        # 5. Pairwise ordering among modified scalars (lo <= hi, count <= at, lines <= at, etc.).
        for k1 in mod_keys:
            for k2 in mod_keys:
                if k1 != k2:
                    add_cand(("le_mod", k1, k2), lambda st, k1=k1, k2=k2: get_scalar(st, k1) <= get_scalar(st, k2))

        # 6. Constants appearing in the loop AST (e.g. level <= 32, n <= 4294967295, digits <= 19).
        consts = loop_constants(node, self.program.bounds)
        for k in mod_keys:
            if ranged and k == index:
                continue
            for c in consts:
                cv = ops.IntVal(c)
                add_cand(("le_const", k, c), lambda st, k=k, cv=cv: get_scalar(st, k) <= cv)
                add_cand(("ge_const", k, c), lambda st, k=k, cv=cv: get_scalar(st, k) >= cv)

        return candidates

    def _eval_candidate(self, tag, fn, state, guard):
        """Evaluate a Houdini candidate, checking definedness for handwritten invariants."""
        if tag[0] == "rule":
            before_kept = self._local_kept
            pred = fn(state, guard=guard)
            if self._local_kept != before_kept:
                return None
            return pred
        return fn(state)

    def _holds(self, candidate, state, guard, limit):
        """Whether an invariant is defined and true here. This leaves no assumptions behind."""
        pending, probing = list(self.pending), self._probing
        self._probing = True
        try:
            pred = self._eval_candidate(*candidate, state, guard)
            if pred is None:
                return False
            claim = self.ops.Implies(guard, pred)
        except Exception:
            return False
        finally:
            self.pending, self._probing = pending, probing
        return self._query_unsat(claim, limit)

    def _run_loop_iteration(self, node, ranged, index, start, stop, measure, test_writes,
                            repeated, body, env, entry, invariants, *, record_progress):
        """Execute one symbolic loop iteration under `invariants` and return (head, step, back, breaks)."""
        if ranged:
            counter = self.fresh("usize", node.args[0])
            for fact in (start <= counter, counter <= self.ops.If(start <= stop, stop, start)):
                self.add(fact if self.ops.is_true(entry) else self.ops.Implies(entry, fact))
        head, changed = self.loop_head(repeated, env, counter == start if ranged else None)
        if ranged:
            changed[index] = head[index] = counter
        self.heads.append((entry, node, changed))
        self.tables.heads = []
        for tag, inv_fn in invariants:
            pred = inv_fn(head, guard=None) if tag[0] == "rule" else inv_fn(head)
            self.add(self.ops.Implies(entry, pred))
        self.tables.forward([counter] if ranged else [v for v in changed.values() if self.ops.is_int(v)])

        if ranged:
            test = counter < stop
        else:
            guard = node.args[0]
            test = self.boolean(self.expr(guard, head, entry), guard)
            self.flush_pending()
        taken = self.ops.And(entry, test)

        measure_kept_before = self._local_kept
        if not ranged:
            before = self.integer(self.expr(measure, head, taken), measure)
            self.flush_pending()
        before_kept = self._local_kept - measure_kept_before

        self.jumps.append({"continue": [], "break": []})
        step = head.copy()
        self.statements(body, step, taken, False)
        jumps = self.jumps.pop()
        continued = jumps["continue"]
        step = self.join_jumps({key: step[key] for key in head}, continued)
        if continued:
            self.live = self.ops.Or(self.live, *(g for g, _ in continued))
        back = self.active(taken)
        self.flush_pending()

        after_kept = 0
        decrease_ok = True
        if ranged:
            step[index] = counter + 1
            self.prove(self.ops.Implies(back, self.ops.And(counter < step[index], step[index] <= stop)),
                       node, "range_progress", "the induction variable must advance within the range")
        else:
            mk = self._local_kept
            # A terminating test performs no measurement. In particular,
            # never assume progress on an exit when proving a later check.
            following = step.copy()
            again = self.boolean(self.expr(node.args[0], following, back), node.args[0])
            self.flush_pending()
            continuing = self.ops.And(back, again)
            after = self.integer(self.expr(measure, following, continuing), measure)
            self.flush_pending()
            decrease_ok = self.prove(self.ops.Implies(continuing, self.ops.And(0 <= after, after < before)),
                                     measure, "loop_decrease", "the loop measure must decrease before the next iteration",
                                     goal=self.program.source(self.fn, measure),
                                     outcome={"before": before, "after": after})
            after_kept = self._local_kept - mk

        if record_progress and not ranged and not self._probing:
            span = (measure.start, measure.end)
            if before_kept == 0 and after_kept == 0 and decrease_ok:
                self.sites_proved[SITE_LOOP_BEFORE].add(span)
            else:
                self.sites_kept[SITE_LOOP_BEFORE].add(span)
                sites = self.sites_proved if not test_writes and after_kept == 0 and decrease_ok else self.sites_kept
                sites[SITE_LOOP_AFTER].add(span)

        return head, step, back, jumps["break"]

    def _houdini(self, node, rules, measure, ranged, index, start, repeated, env, initial, entry, iterate):
        """Infer an inductive subset of candidate invariants via bounded entry-first Houdini."""
        if self._houdini_depth >= MAX_HOUDINI_DEPTH or self.budget_left <= 0:
            return []
        # Discover modified variables without polluting state.
        self.solver.push()
        saved_facts = len(self.facts)
        try:
            _, changed = self.loop_head(repeated, env, None)
            if ranged:
                changed[index] = initial[index]
        finally:
            self.solver.pop()
            del self.facts[saved_facts:]

        candidates = self._houdini_candidates(node, rules, measure, ranged, index, start, initial, changed)

        # Entry-first pruning: drop candidates that fail definedness or fail on entry before evaluating the body.
        surviving = []
        for candidate in candidates:
            if self.budget_left <= 0:
                break
            if self._holds(candidate, initial, entry, HOUDINI_RLIMIT):
                surviving.append(candidate)
        if not surviving:
            return []

        # Fixpoint rounds inside solver push/pop.
        self._houdini_depth += 1
        was_probing = self._probing
        self._probing = True
        try:
            for _ in range(MAX_HOUDINI_ROUNDS):
                if not surviving or self.budget_left <= 0:
                    return []
                self.solver.push()
                mark = self._mark(STATE)
                try:
                    _, step, back, _ = iterate(env.copy(), entry, surviving, record_progress=False)
                    next_surviving = []
                    for candidate in surviving:
                        if self.budget_left <= 0:
                            break
                        if self._holds(candidate, step, back, HOUDINI_RLIMIT):
                            next_surviving.append(candidate)
                finally:
                    self.solver.pop()
                    self._rewind(mark)
                if len(next_surviving) == len(surviving):
                    return surviving
                surviving = next_surviving
            return []
        finally:
            self._probing = was_probing
            self._houdini_depth -= 1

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
            start, stop = self._eval_unsequenced([
                lambda: self.integer(self.expr(lower, env, path), lower),
                lambda: self.integer(self.expr(upper, env, path), upper),
            ])
            self.flush_pending()
        else:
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
                    if part.kind in ("call", "implicit_call") and part.args[0].text in self.program.functions:
                        if expression is measure:
                            self.unsupported(part, "a function call in a loop measure")
                    if expression is measure and part.kind == "indirect_call":
                        self.unsupported(part, "a function call in a loop measure")
            self.flush_pending()

        entry = self.active(path)
        initial = env.copy()
        if ranged:
            initial[index] = start
        repeated = (node.args[0], *body) if test_writes else body

        iterate = partial(self._run_loop_iteration, node, ranged, index, start, stop, measure, test_writes,
                          repeated, body)
        invariants = self._houdini(node, rules, measure, ranged, index, start, repeated, env, initial, entry, iterate)

        # Final verified pass: re-confirm every inferred invariant on both entry and step!
        if invariants and not self._probing:
            if not all(self._holds(candidate, initial, entry, STEP_RLIMIT) for candidate in invariants):
                invariants = []

        confirm = bool(invariants) and not self._probing
        if confirm:
            depth_before = self.solver.num_scopes()
            self.solver.push()
            mark = self._mark(STATE, PROGRESS)
        head, step, back, breaks = iterate(env, entry, invariants, record_progress=True)
        # Verify step preservation inside the actual final pass; if anything fails (e.g. budget), fall back to none.
        if confirm and not all(self._holds(candidate, step, back, STEP_RLIMIT) for candidate in invariants):
            self.solver.pop(self.solver.num_scopes() - depth_before)
            self._rewind(mark)
            invariants = ()
            head, step, back, breaks = iterate(env, entry, invariants, record_progress=True)

        # Any handwritten invariant that was not proved defined and inductive blocks safety_only promotion.
        if rules and not self._probing:
            proved_rules = {tag[1] for tag, _ in invariants if tag[0] == "rule"}
            for idx, rule in enumerate(rules):
                if idx not in proved_rules:
                    self.kept_obligations.add((rule.start, rule.end, "invariant_unproved"))

        self.live = self.ops.Or(self.ops.And(self.live, self.ops.Not(back)), *(g for g, _ in breaks))
        env.update(self.join_jumps({key: head[key] for key in env}, breaks))
        self.flush_pending()

    def statements(self, items, env, path, returns):
        outer = self.ghosts
        self.ghosts = outer.copy()
        try:
            for item in items[:-1] if returns else items:
                self.body(item, env, path, False)
                self.flush_pending()
            result = self.body(items[-1], env, path, True) if returns else None
            self.flush_pending()
            return result
        finally:
            self.ghosts = outer

    def body(self, node, env, path, returns):
        if not returns and node.kind == "prove":
            guard = self.active(path)
            if proof_calls.use_lemma(self, node, env, guard):
                return None
            claim = self.claim(node, env, self.initial, guard=guard)
            fact = self.ops.Implies(guard, claim)
            # CRITICAL: NEVER assume a prove statement unless it actually proved!
            if self.prove(fact, node, "assertion", "the claim may be false here",
                          goal=self.program.source(self.fn, node)):
                if definitions.uses(self.program, node):
                    self.tables.settle()
                    fact = self.ops.Implies(guard, self.predicate(node, env, self.initial))
                self.add(fact)
            return None
        if not returns and node.kind == "branch":
            test = self.boolean(self.expr(node.args[0], env, path), node.args[0])
            self.flush_pending()
            after_test = list(self.pending)
            yes, no = env.copy(), env.copy()
            self.pending = list(after_test)
            self.body(node.args[1], yes, self.ops.And(path, test), False)
            yes_new = self.pending[len(after_test):]
            no_new = []
            if len(node.args) == 3:
                self.pending = list(after_test)
                self.body(node.args[2], no, self.ops.And(path, self.ops.Not(test)), False)
                no_new = self.pending[len(after_test):]
            self.pending = after_test + yes_new + no_new
            for key in env:
                env[key] = merge(self.ops, test, yes[key], no[key])
            self.flush_pending()
            return None
        return super().body(node, env, path, returns)

    def _harvest_summary(self, after, exits):
        """Harvest deterministic, sound post-return facts (never assuming fn.pre)."""
        ops = self.ops
        f = self.fn
        guards = [("always",)]
        out = after.get("out")
        if isinstance(out, Outcome):
            guards.append(("ok",))
            guards.append(("err",))
            if isinstance(out.success, Union):
                cases = list(self.program.unions[out.success.ty])
                for i in range(len(cases)):
                    guards.append(("ok_tag_ne", i))
        elif isinstance(out, Option):
            guards.append(("some",))
        elif isinstance(out, Union):
            cases = list(self.program.unions[out.ty])
            for i in range(len(cases)):
                guards.append(("tag_ne", i))
        elif out is not None and ops.is_bool(out):
            guards.extend((("bool_true",), ("bool_false",)))

        # Input scalar/length specs.
        param_ints, param_lens = [], []
        for pname, ty, mode in f.params:
            val = self.initial.get(pname)
            if val is None:
                continue
            if ops.is_int(val):
                param_ints.append((pname, ("param", pname)))
            elif isinstance(val, Slice):
                param_lens.append((pname, ("param_len", pname)))

        # Exit scalar/length specs to describe.
        mut_specs = []
        for pname, ty, mode in f.params:
            if mode == "exclusive":
                val = after.get(pname)
                if val is not None and ops.is_int(val):
                    mut_specs.append((("mut", pname), ("param", pname), ("param_plus1", pname)))
                elif isinstance(val, Slice):
                    mut_specs.append((("mut_len", pname), ("param_len", pname), ("param_len_plus1", pname)))

        candidates = []
        # 1. Mutable params vs their own entry value & against input slice lengths.
        for g in guards:
            for lhs, own_in, own_in1 in mut_specs:
                for op in ("==", ">", ">=", "<", "<="):
                    candidates.append((g, op, lhs, own_in))
                candidates.append((g, "<=", lhs, own_in1))
                for _, plen in param_lens:
                    candidates.append((g, "<", lhs, plen))
                    candidates.append((g, "<=", lhs, plen))
                for _, pint in param_ints:
                    if pint != own_in:
                        candidates.append((g, ">", lhs, pint))
                        candidates.append((g, ">=", lhs, pint))
                        candidates.append((g, "<=", lhs, pint))

        # 2. Return value specs vs input lengths, params, and small bounds.
        out_specs = []
        if out is not None and ops.is_int(out):
            out_specs.append((("always",), ("out",)))
        elif isinstance(out, Slice):
            out_specs.append((("always",), ("out_len",)))
        elif isinstance(out, Outcome) and out.success is not None and ops.is_int(out.success):
            out_specs.append((("ok",), ("out_ok",)))
        elif isinstance(out, Option) and out.payload is not None and ops.is_int(out.payload):
            out_specs.append((("some",), ("out_some",)))

        for g, lhs in out_specs:
            for _, plen in param_lens:
                candidates.append((g, "<", lhs, plen))
                candidates.append((g, "<=", lhs, plen))
            for _, pint in param_ints:
                candidates.append((g, ">", lhs, pint))
                candidates.append((g, ">=", lhs, pint))
                candidates.append((g, "<=", lhs, pint))
            for bound in (7, 64, 255):
                candidates.append((g, "<=", lhs, ("const", bound)))

        proved = []
        stronger = set()
        for clause in candidates:
            if self.budget_left <= 0 or len(proved) >= MAX_SUMMARY_CLAUSES:
                break
            g, op, lhs, rhs = clause
            # Skip redundant weaker facts already implied by an earlier proved clause.
            if (g, "==", lhs, rhs) in stronger:
                continue
            if op == ">=" and ((g, ">", lhs, rhs) in stronger or ("always", ">", lhs, rhs) in stronger):
                continue
            if op == "<=" and ((g, "<", lhs, rhs) in stronger or ("always", "<", lhs, rhs) in stronger):
                continue
            if g != ("always",) and (("always", op, lhs, rhs) in stronger or ("always", "==", lhs, rhs) in stronger):
                continue
            if g[0] == "ok_tag_ne" and (("ok", op, lhs, rhs) in stronger or ("ok", "==", lhs, rhs) in stronger):
                continue
            fact = instantiate_clause(ops, clause, self.initial, after)
            if fact is None:
                continue
            if self._query_unsat(ops.Implies(exits, fact), SUMMARY_RLIMIT):
                proved.append(clause)
                stronger.add(clause)
        return tuple(proved)

    def run_safety(self, *, harvest=False):
        f = self.fn
        allowed = {"state", "alloc"}
        if set(f.effects) - allowed:
            self.reject(f.node.args[0], "unsupported_effect", "this effect has no proof model", effects=f.effects)
        self.enter()
        # NEVER assume f.pre! Only assume verified caller-proved entry facts (Pass 2, closed callees).
        for clause in self.entry_facts:
            fact = instantiate_clause(self.ops, clause, self.initial, {})
            if fact is not None:
                self.add(fact)
        possible = self.outcome()
        self.default = possible.get("out")
        env = self.initial.copy()
        result = self.body(f.body, env, self.ops.BoolVal(True), f.result != "Unit")
        self.flush_pending()
        changes = self.outputs(env, result)
        exits = self.live
        for taken, change in self.returns:
            changes = merge(self.ops, taken, change, changes)
            exits = self.ops.Or(exits, taken)
        after = {**self.initial, **changes}
        # Only elide sites where EVERY symbolic visit succeeded.
        proved = {kind: self.sites_proved[kind] - self.sites_kept[kind] for kind in ALL_SITE_KINDS}
        proved[SITE_LOOP_AFTER] -= proved[SITE_LOOP_BEFORE]
        # Never elide arithmetic if we failed to visit every checked arithmetic AST node.
        for site in checked_arithmetic(f.body):
            if id(site) not in self.ranged:
                proved[SITE_ARITH].discard((site.start, site.end))
                self.kept_obligations.add((site.start, site.end, "unvisited_arith"))
        # Fail closed if any AST call to a tracked callee was not visited during symbolic execution.
        if self.track_callees:
            for part in preorder(f.body):
                if part.kind in ("call", "implicit_call") and part.args:
                    sym = part.args[0].text
                    if sym in self.track_callees and id(part) not in self.visited_call_nodes:
                        self.call_site_facts[sym] = []
        summary = self._harvest_summary(after, exits) if harvest else ()
        checks = verified.target_checks(self.program, {})
        if self.used_bytes_limit and "proof storage width mismatch" not in checks:
            checks += ('_Static_assert(PTRDIFF_MAX == SIZE_MAX/2 && sizeof(ptrdiff_t) == sizeof(size_t) '
                       '&& CHAR_BIT == 8, "proof storage width mismatch");\n')
        return SafetyProof(
            proved={kind: spans for kind, spans in proved.items() if spans},
            kept_obligations=self.kept_obligations,
            obligations=self.obligations,
            contracts=self.used_contracts,
            summaries=self.used_summaries,
            rules={name for name, rec in self.program.layouts.items() if rec.invariant},
            checks=checks,
            vectors=bool(self.program.typed_slices or self.program.storage),
            summary=summary,
            call_site_facts={sym: tuple(fs) for sym, fs in self.call_site_facts.items()},
        )


def attempt(unit, symbol, no_z3, model):
    def verify(evidence=None):
        program = Program(unit, evidence=evidence)
        return program, program.verify_function(symbol, model)

    if no_z3:
        # Construct a certificate and replay it, as for a whole program.
        from . import native_kernel
        search = certificates.Evidence(no_z3=True)
        verify(search)
        evidence = native_kernel.Evidence(search.serialize())
        program, report = verify(evidence)
        report["certificate"] = evidence.finish()
    else:
        program, report = verify()
    vectors = bool(program.typed_slices or program.storage)
    if vectors and prove_vector.source_digest() != prove_vector.HELPERS:
        raise Unproved("storage_model", "review changed vector helpers and their model")
    return Proof(report, contracts={name for name, fn in program.functions.items() if fn.post and name != symbol},
                 rules={name for name, record in program.layouts.items() if record.invariant},
                 checks=verified.target_checks(program, report), vectors=vectors,
                 test=promises.condition(program, program.functions[symbol]))


def attempt_safety(unit, symbol, model, summaries, *, harvest=False, entry_facts=(), track_callees=()):
    program = Program(unit)
    fn = program.functions[symbol]
    program.static.check(program)
    program.check_setting(model)
    # Closed recursive helpers can still take a per-check safety pass. Full
    # function proofs continue to reject recursion in verify_function.
    _, program.recursive, _ = program.equations.plan(program, program.runtime_calls)
    program.equations.checked.update(program.functions.keys() - {symbol})
    vectors = bool(program.typed_slices or program.storage)
    if vectors and prove_vector.source_digest() != prove_vector.HELPERS:
        raise Unproved("storage_model", "review changed vector helpers and their model")
    return SafetyCheck(program, fn, summaries=summaries, entry_facts=entry_facts,
                       track_callees=track_callees).run_safety(harvest=harvest)


def prove(tree, checked, *, no_z3=False, safety=None, elidable=()):
    """Try each function after the ones it mentions. Return the proofs and why the others have none.

    The C of the functions in `checked` has overflow checks. If `safety` (a dict) is
    passed and Z3 is enabled, per-check safety proofs and callee summaries are also
    stored in `safety`.
    """
    unknown = verified.solver_errors(no_z3)
    # The model of a vector only depends on the width of usize. A certificate needs its own copy.
    model = storage.verify_model if no_z3 else cache(storage.verify_model)
    proofs, reasons = {}, {}
    safety_map = {} if safety is None else safety
    summaries = {}
    caller_safety = {}
    order, cycles, _ = proof_order(tree.mentions)

    def safe(symbol, **options):
        """A per-check safety proof. Without one the checks simply stay."""
        try:
            return attempt_safety(tree.unit(symbol, proofs), symbol, model, summaries, **options)
        except Exception:
            return None

    def remember(symbol, sp, *, proved=False):
        """Share what this proof says. A function that is proved as a whole needs no single checks."""
        if symbol not in tree.strict:
            caller_safety[symbol] = sp
        # A recursive summary would be circular if the same SCC later used it.
        if sp.summary and symbol not in cycles:
            summaries[symbol] = sp.summary
        if (sp.summary and symbol not in cycles) or sp.proved and not proved:
            safety_map[symbol] = sp

    eligible_callees, recursive_callees = set(), set()
    if not no_z3:
        eligible_callees = {
            sym for sym in order
            if (sym != "main" and sym not in tree.passed and sym not in cycles
                and sym not in tree.strict and not tree.claims(sym)
                and tree.supports_effects(sym)
                and not tree.too_long(sym)
                and bool(tree.callers[sym] - {sym}))
        }
        recursive_callees = {
            sym for sym in cycles
            if (sym != "main" and sym not in tree.passed
                and sym not in tree.strict and not tree.claims(sym)
                and tree.supports_effects(sym)
                and not tree.too_long(sym)
                and bool(tree.callers[sym]))
        }
    # Bounds, pop, set and division checks are useful proof targets in
    # their own right even when there isn't a single overflow check.
    candidates = set(checked).union(elidable)
    for symbol in order:
        has_callers = bool(tree.callers[symbol] - {symbol})
        tracks = ((eligible_callees | recursive_callees) & set(tree.mentions[symbol])
                  if not no_z3 else ())
        try:
            tree.screen(symbol, cycles, candidates)
            proofs[symbol] = attempt(tree.unit(symbol, proofs), symbol, no_z3, model)
        except Unproved as exc:
            reasons[symbol] = exc.reason
            # Even if a helper has no arithmetic checks of its own, harvest a summary,
            # elide proved bounds/divrem checks, or collect caller entry facts for closed callees.
            if (exc.reason["code"] == "nothing_to_prove" and not no_z3
                    and (has_callers or symbol in elidable or tracks)
                    and symbol not in cycles and tree.supports_effects(symbol)
                    and not tree.too_long(symbol)):
                sp = safe(symbol, harvest=has_callers, track_callees=tracks)
                if sp is not None:
                    remember(symbol, sp)
            elif (exc.reason["code"] == "recursive_call" and not no_z3
                    and not tree.claims(symbol) and tree.supports_effects(symbol)
                    and not tree.too_long(symbol)
                    and (symbol in checked or symbol in tree.whiles or symbol in elidable
                         or has_callers or tracks)):
                sp = safe(symbol, harvest=False, track_callees=tracks)
                if sp is not None:
                    complete = not sp.kept_obligations and symbol not in tree.strict
                    remember(symbol, sp, proved=complete)
                    if complete:
                        report = {"guarantee": "safety_only", "obligations": sp.obligations}
                        proofs[symbol] = Proof(
                            report, contracts=set(sp.contracts), rules=set(sp.rules),
                            checks=sp.checks, vectors=sp.vectors, test=None, summaries=set(),
                        )
                        del reasons[symbol]
            continue
        except Rejected as exc:
            reasons[symbol] = exc.diagnostic
        except Failure as exc:
            reasons[symbol] = exc.fields
        except unknown as exc:
            reasons[symbol] = reason("unknown", f"solver error: {solver_problem(exc)}")
        except Exception as exc:  # Without a proof the checks simply stay.
            reasons[symbol] = reason("proof_input", f"could not read this function: {exc}")
        else:
            # If a contract-free proved function has callers or calls closed helpers, harvest facts.
            if not no_z3 and symbol not in tree.strict and (has_callers or tracks):
                want_summary = has_callers and not tree.contract(symbol, ("requires", "ensures"))
                if want_summary or tracks:
                    sp = safe(symbol, harvest=want_summary, track_callees=tracks)
                    if sp is not None:
                        remember(symbol, sp, proved=True)
            continue

        # Standard pass failed: try bounded per-check safety proof when there are no broken handwritten claims.
        code = reasons[symbol]["code"]
        if (not no_z3 and not tree.claims(symbol)
                and code not in ("storage_model", "empty_invariant", "unsupported_type", "proof_limit")
                and (symbol in checked or symbol in tree.whiles or symbol in elidable or has_callers or tracks)):
            sp = safe(symbol, harvest=has_callers, track_callees=tracks)
            if sp is not None:
                complete = not sp.kept_obligations and symbol not in tree.strict
                remember(symbol, sp, proved=complete)
                if complete:
                    # Every obligation in this contract-free function was proved unconditionally!
                    report = {"guarantee": "safety_only", "obligations": sp.obligations}
                    proofs[symbol] = Proof(
                        report, contracts=set(sp.contracts), rules=set(sp.rules),
                        checks=sp.checks, vectors=sp.vectors, test=None, summaries=set(sp.summaries),
                    )
                    del reasons[symbol]
                    continue

        if callees := list(gaps(tree, symbol, proofs, reasons[symbol])):
            reasons[symbol]["callees"] = callees

    # Pass 2: for closed contract-free callees not already fully proved, re-check under
    # the intersection of entry facts proved by EVERY caller at EVERY call site in Pass 1.
    # Never updates callee summaries (preventing circularity) and never promotes to `proofs`.
    if not no_z3:
        for callee in order:
            if callee not in eligible_callees or callee in proofs:
                continue
            callers = tree.callers[callee] - {callee}
            if not callers or not all(
                    c in caller_safety and callee in caller_safety[c].call_site_facts
                    and caller_safety[c].call_site_facts[callee]
                    for c in callers):
                continue
            ordered_callers = sorted(callers)
            common = [clause for clause in caller_safety[ordered_callers[0]].call_site_facts[callee]
                      if all(clause in caller_safety[c].call_site_facts[callee] for c in ordered_callers[1:])]
            if not common:
                continue
            sp2 = safe(callee, entry_facts=common)
            if sp2 is None:
                continue
            prev_map = safety_map.get(callee)
            prev_any = prev_map or caller_safety.get(callee)
            if prev_map is None or sp2.elision_count() > prev_map.elision_count():
                if prev_any is not None:
                    sp2.summary = prev_any.summary
                    sp2.contracts |= prev_any.contracts
                    sp2.summaries |= prev_any.summaries
                    sp2.rules |= prev_any.rules
                    sp2.vectors = sp2.vectors or prev_any.vectors
                    if prev_any.checks:
                        sp2.checks = "".join(dict.fromkeys(
                            sp2.checks.splitlines(keepends=True) + prev_any.checks.splitlines(keepends=True)))
                sp2.entry_callers = set(callers)
                for c in callers:
                    safety_map.setdefault(c, caller_safety[c])
                safety_map[callee] = sp2
        # Closed recursive SCCs: every caller, including members of the same
        # SCC, must prove the shared entry facts. If any member that needs a
        # recheck fails, keep the Pass-1 results for the whole SCC.
        pending, failed_scc = {}, set()
        for callee in order:
            if callee not in recursive_callees or callee in proofs or callee in failed_scc:
                continue
            callers = set(tree.callers[callee])
            if not callers or not all(
                    c in caller_safety and callee in caller_safety[c].call_site_facts
                    and caller_safety[c].call_site_facts[callee]
                    for c in callers):
                continue
            ordered_callers = sorted(callers)
            common = [clause for clause in caller_safety[ordered_callers[0]].call_site_facts[callee]
                      if all(clause in caller_safety[c].call_site_facts[callee] for c in ordered_callers[1:])]
            if not common:
                continue
            sp2 = safe(callee, entry_facts=common, track_callees=recursive_callees & set(tree.mentions[callee]))
            if sp2 is None:
                failed_scc.update(cycles[callee])
                continue
            pending[callee] = (sp2, callers)
        for callee, (sp2, callers) in pending.items():
            if callee in failed_scc:
                continue
            prev_map = safety_map.get(callee)
            prev_any = prev_map or caller_safety.get(callee)
            if prev_map is None or sp2.elision_count() > prev_map.elision_count():
                if prev_any is not None:
                    sp2.contracts |= prev_any.contracts
                    sp2.rules |= prev_any.rules
                    sp2.vectors = sp2.vectors or prev_any.vectors
                    if prev_any.checks:
                        sp2.checks = "".join(dict.fromkeys(
                            sp2.checks.splitlines(keepends=True) + prev_any.checks.splitlines(keepends=True)))
                sp2.entry_callers = set(callers)
                for c in callers:
                    if c in caller_safety:
                        safety_map.setdefault(c, caller_safety[c])
                safety_map[callee] = sp2
    return proofs, reasons


def gaps(tree, symbol, proofs, failure):
    """What a failed proof did not know about the functions that it mentions."""
    for name in tree.mentions[symbol]:
        if name not in proofs and tree.contract(name):
            yield {**tree.place(name), "contract": "unproved"}
        elif tree.name(name) in failure.get("contract_calls", ()):
            yield {**tree.place(name), "contract": "proved" if tree.contract(name, ("ensures",)) else "missing"}


def _settle_joint(tree, proofs, safety):
    """Joint greatest fixpoint validating both full proofs and per-check safety proofs/summaries."""
    holding, released = set(proofs), set(proofs)
    valid_safety = set(safety)
    failing, kept = {}, {}

    def culprit(callers):
        # Name one without any proof first. The others may only follow from it.
        return min(callers - released, key=lambda name: (name in proofs, name), default=None)

    def broken(contracts, summaries_used, rules, entry_callers=()):
        if other := min(contracts - holding, default=None):
            return reason("unproved_contract",
                          f"it relies on the contract of {tree.name(other)}, which has no proof in this program")
        if other := min(summaries_used - valid_safety, default=None):
            return reason("unproved_contract",
                          f"it relies on a summary of {tree.name(other)}, which has no proof in this program")
        if other := min(set(entry_callers) - valid_safety, default=None):
            return reason("unproved_call",
                          f"it relies on caller entry facts from {tree.name(other)}, which could not be confirmed")
        for record in sorted(rules):
            if other := culprit(tree.callers[record]):
                return reason("unproved_rule", f"{tree.name(other)} builds a {tree.name(record)}" + gap(other, "rule"))

    def exposed(symbol):
        if symbol == "main":
            return reason("unproved_call", "main can start with input that breaks its requires clause")
        if symbol in tree.passed:
            return reason("unproved_call", "a stored function can be called without a proof of its requires clause")
        if other := culprit(tree.callers[symbol]):
            return reason("unproved_call", f"{tree.name(other)} calls it" + gap(other, "requires clause"))

    def gap(other, condition):
        if other in holding:
            return " and can start with input that breaks its own requires clause"
        return f" without a proof of its {condition}"

    size = None
    while size != (len(holding), len(released), len(valid_safety)):
        size = len(holding), len(released), len(valid_safety)
        # Callees come first in proofs, so one pass can follow a whole chain of calls in each direction.
        for symbol in proofs:
            if symbol in holding:
                p = proofs[symbol]
                if why := broken(p.contracts, p.summaries, p.rules):
                    failing[symbol] = why
                    holding.discard(symbol)
                    released.discard(symbol)
                    valid_safety.discard(symbol)
        for symbol in list(valid_safety):
            sp = safety[symbol]
            if broken(sp.contracts, sp.summaries, sp.rules, sp.entry_callers):
                valid_safety.discard(symbol)
        for symbol in reversed(proofs):
            if symbol in released and symbol in tree.strict and (why := exposed(symbol)):
                kept[symbol] = why
                released.discard(symbol)
    return holding, released, failing, kept, valid_safety


def settle(tree, proofs):
    """Find the proofs that hold in this program and the functions that can drop their checks.

    Go through the steps of a run in order. While everything that these proofs
    take for granted has held so far, the next step keeps it that way:

    - A released function with a requires clause is only called by released
      functions. Their proofs show the condition.
    - A record with a rule is only built by released functions. Their proofs
      show the rule.
    - An ensures clause that a proof uses belongs to a function whose own
      proof holds. The caller has shown its requires clause.
    """
    holding, released, failing, kept, _ = _settle_joint(tree, proofs, {})
    return holding, released, failing, kept


def second_versions(tree, proofs, holding, released, useful, tests):
    """Choose the functions that keep their checks and get a second version without them.

    A second version can be faster if the function is in `useful` or calls
    one that has a second version. A call without a proof of the requires
    clauses can go there after a test. Any other second version is for
    callers without checks. Also return the functions that only run their
    checks after a call breaks a requires clause. One without a test of its
    own can still have callers that do test.
    """
    second, tested = [], set()
    for symbol in proofs:  # These start with the functions that call no other one.
        if symbol in holding - released and (symbol in useful or any(symbol in tree.callers[name] for name in second)):
            second.append(symbol)
    for symbol in reversed(list(second)):
        callers = tree.callers[symbol]
        if symbol in tests or symbol != "main" and symbol not in tree.passed and callers <= released | tested:
            tested.add(symbol)
        elif callers.isdisjoint(released.union(second)):
            second.remove(symbol)
    return second, tested


def check_counts(grouped, allowed, second, arithmetic, keep):
    """Count each original C site once, excluding conditional and AVX2 copies."""
    kinds = {SITE_LOOP_AFTER: "progress", SITE_INDEX: "index", SITE_SLICE: "slice", SITE_SET: "set",
             SITE_POP: "pop", SITE_DIVREM: "divrem"}
    counts = {"overflow": {"total": arithmetic["total"], "removed": 0 if keep else arithmetic["sites"]}}
    counts.update({k: {"total": 0, "removed": 0} for k in kinds.values()})
    for key, sites in grouped.items():
        droppable = allowed.get(key, {})
        paired = defaultdict(int)
        for kind, start, end, *_ in sites:
            if kind == SITE_LOOP_BEFORE:
                paired[start, end] += 1
            elif kind == SITE_LOOP_AFTER:
                paired[start, end] -= 1
        for kind, start, end, *_ in sites:
            if kind not in kinds:
                continue
            row = counts[kinds[kind]]
            row["total"] += 1
            if keep or key in second:
                continue
            # The check after an iteration also goes when the whole progress check does.
            either = (SITE_LOOP_BEFORE, SITE_LOOP_AFTER) if kind == SITE_LOOP_AFTER else (kind,)
            drop = ((kind != SITE_LOOP_AFTER or paired[start, end] == 0)
                    and any(proven_arithmetic.drops(droppable, k, (start, end)) for k in either))
            row["removed"] += int(drop)
    return counts


SLICE_SET_PROVEN_MACROS = b"""
#ifdef SLOP_KEEP_CHECKS
#define SL_SLICE_SET_PROVEN(T, slice, index, value) SL_SLICE_SET(T, slice, index, value)
#else
#define SL_SLICE_SET_PROVEN(T, slice, index, value) \\
    memcpy((unsigned char *)(slice).data + (size_t)(index) * sizeof(T), (T[]){(value)}, sizeof(T))
#endif
"""


def drop_proved_slice_sets(code, parts, allowed, keep):
    """Drop proved writable-slice stores. The runtime header has no proven macro yet."""
    if keep:
        return code, 0
    edits, dropped = [], 0
    for key, first, last in proven_arithmetic.bodies(code, parts):
        proved_sets = allowed.get(key, {}).get(SITE_SET)
        if not proved_sets:
            continue
        body = code[first:last]
        count = body.count(b"SL_SLICE_SET(")
        if not count or (proved_sets is not True and len(proved_sets) < count):
            continue
        start = 0
        while (at := body.find(b"SL_SLICE_SET(", start)) >= 0:
            edits.append((first + at, first + at + len(b"SL_SLICE_SET"), b"SL_SLICE_SET_PROVEN"))
            dropped += 1
            start = at + 1
    if not edits:
        return code, 0
    edited = proven_arithmetic.apply_edits(code, edits)
    needle = b'#include "system.h"\n'
    at = edited.find(needle)
    insert = at + len(needle) if at >= 0 else 0
    return edited[:insert] + SLICE_SET_PROVEN_MACROS + edited[insert:], dropped


def prepare(compiler, file, root, std_root, *, no_z3=False, keep=False):
    app = module_proofs.application(compiler, file, root, std_root, tree=True)
    code = app["candidate_c"].encode()
    module_proofs.Translation.read(app, code)
    parts = app["module_map"]["parts"]
    site_map = app["module_map"].get("sites", ())
    tree = Tree(app)
    # The individual proof inputs below have no C. Check the shared
    # destructors once against the full set of resolved record layouts.
    records = {symbol: {f[5][4]: f[6][4] for f in item["node"][6:] if f[0] == "field_decl"}
               for symbol, item in tree.items.items() if item["node"][0] == "record"}
    storage.check_cleanup(records, app["candidate_c"])
    slots = {(tree.items[symbol]["file"], f"slop_body_{symbol}".encode()): symbol for symbol in tree.functions}
    found_bodies = list(proven_arithmetic.bodies(code, parts))
    bodies = [(name, code[first:last]) for name, first, last in found_bodies]
    sites = {slots.get(name): len(proven_arithmetic.checks(body)) for name, body in bodies}
    if sites.keys() != tree.functions.keys():
        raise Failure("module_map", "the C and the checked tree hold different functions")
    grouped_sites = proven_arithmetic.group_sites(code, found_bodies, site_map)
    elidable = {slots[key] for key, ksites in grouped_sites.items()
                if any(kind in PROVEN_SITES for kind, *_ in ksites)}
    # Writable-slice stores use SL_SLICE_SET, which the compiler site map does
    # not yet list. Treat those bodies as elidable so a safety proof can run.
    elidable |= {slots[name] for name, body in bodies if b"SL_SLICE_SET(" in body}
    safety = {}
    proofs, reasons = prove(tree, {symbol for symbol in sites if sites[symbol]},
                            no_z3=no_z3, safety=safety, elidable=elidable)
    holding, released, failing, kept, valid_safety = _settle_joint(tree, proofs, safety)
    tests = {symbol: proofs[symbol].test.encode() for symbol in holding if proofs[symbol].test}
    # Only a function with a loop has a test. The C compiler can then drop index checks from the loop.
    faster = {slots[name] for name in versions.indexing(bodies)} & tests.keys()
    useful = {symbol for symbol in holding if sites[symbol]} | faster
    second, tested = second_versions(tree, proofs, holding, released, useful, tests)

    names_by_symbol = {symbol: name for name, symbol in slots.items()}
    # The checks that can go from each function, as release_functions takes them.
    allowed = {}
    for symbol in released | set(second):
        allowed[names_by_symbol[symbol]] = {SITE_LOOP_BEFORE: True}
    for symbol in released - tree.strict:
        allowed[names_by_symbol[symbol]].update(dict.fromkeys(PROVEN_SITES, True))
    for symbol in valid_safety - released - set(second) - tree.strict:
        allowed[names_by_symbol[symbol]] = safety[symbol].proved

    # How many arithmetic checks each function lost to a proof of single checks.
    partial_removed = {}
    if not keep:
        code, removed = proven_arithmetic.release_functions(
            code, parts, {names_by_symbol[symbol] for symbol in released},
            {names_by_symbol[symbol] for symbol in second},
            {names_by_symbol[symbol]: test for symbol, test in tests.items()},
            versions.loops(app["definitions"]), site_map=site_map, allowed=allowed)
        partial_removed = {slots[key]: n for key, n in removed.items() if n and slots[key] not in released}
        code, slice_sets = drop_proved_slice_sets(code, parts, allowed, keep)
        if slice_sets:
            report_slice_sets = slice_sets
        else:
            report_slice_sets = 0
    else:
        report_slice_sets = 0

    active_safety = {sym for sym in valid_safety - holding if sym in partial_removed
                     or any(kind != SITE_ARITH for kind in allowed.get(names_by_symbol[sym], ()))}
    # Transitively include every callee summary and caller entry-fact witness relied on by
    # holding proofs or active safety elisions so target _Static_assert checks and storage
    # helper metadata cover transitive dependencies.
    relied_safety = set(active_safety)
    todo = [sym for sym in holding if proofs[sym].summaries] + list(active_safety)
    seen_relied = set()
    while todo:
        cur = todo.pop()
        if cur in seen_relied:
            continue
        seen_relied.add(cur)
        deps = ((proofs[cur].summaries if cur in holding else set())
                | (safety[cur].summaries if cur in valid_safety else set())
                | (safety[cur].entry_callers if cur in valid_safety else set()))
        for dep in deps:
            if dep in valid_safety:
                relied_safety.add(dep)
                if dep not in seen_relied:
                    todo.append(dep)
    guards = dict.fromkeys(
        line
        for symbol in tree.functions
        for source_checks in ([proofs[symbol].checks] if symbol in holding else [])
                             + ([safety[symbol].checks] if symbol in relied_safety else [])
        for line in source_checks.splitlines(keepends=True)
    )
    if guards:
        code += "".join(["\n", *guards]).encode()

    rows = []
    for symbol in tree.functions:
        row = {**tree.describe(symbol), "verification": "source" if symbol in holding else "disabled"}
        if symbol in holding:
            row.update(proofs[symbol].report)
            if symbol in kept:
                row["reason"] = kept[symbol]
        else:
            row["claims"] = tree.claims(symbol)
            row["reason"] = failing[symbol] if symbol in failing else reasons[symbol]
        if symbol in faster and symbol in second and not keep:
            row["index_checks"] = "tested"
        if sites[symbol]:
            if keep:
                row["arithmetic"] = proven_arithmetic.row(sites[symbol], True)
            elif symbol in released:
                row["arithmetic"] = proven_arithmetic.row(sites[symbol], False)
            elif symbol in tested:
                row["arithmetic"] = {"sites": sites[symbol], "overflow_checks": "tested"}
            elif removed_here := partial_removed.get(symbol, 0):
                if removed_here == sites[symbol]:
                    row["arithmetic"] = {"sites": removed_here, "overflow_checks": "removed"}
                else:
                    row["arithmetic"] = {"sites": removed_here, "kept": sites[symbol] - removed_here,
                                         "overflow_checks": "partial"}
            else:
                row["arithmetic"] = proven_arithmetic.row(sites[symbol], True)
                if symbol in kept:
                    if proofs[symbol].test is None:
                        kept[symbol]["message"] += ". The clause has no quick test"
                    if symbol in second:
                        kept[symbol]["message"] += ". Calls with a proof skip the check" + "s" * (sites[symbol] > 1)
        rows.append(row)
    total = sum(sites.values())
    removed_total = sum(sites[symbol] for symbol in released) + sum(partial_removed.values())
    arithmetic = proven_arithmetic.row(total if keep else removed_total, keep)
    if (skipped := sum(sites[symbol] for symbol in tested)) and not keep:
        arithmetic["tested"] = skipped
    report = dict(version=1, verification="partial", target="native", usize_bits=app["usize_bits"],
                  file=app["modules"][0]["path"], revision=app["revision"], functions=rows,
                  modules=[{"path": m["path"], "sha256": sha256(m["source"].encode()).hexdigest()}
                           for m in app["modules"]],
                  arithmetic={**arithmetic, "total": total},
                  application_sha256=module_proofs.fingerprint(app), c_sha256=sha256(code).hexdigest())
    report["checks"] = check_counts(grouped_sites, allowed, {names_by_symbol[s] for s in second},
                                    report["arithmetic"], keep)
    if report_slice_sets:
        report["checks"]["set"]["total"] += report_slice_sets
        report["checks"]["set"]["removed"] += report_slice_sets
    if not no_z3:
        import z3
        report["solver"] = settings(z3)
    if (any(proofs[symbol].vectors for symbol in holding)
            or any(safety[symbol].vectors for symbol in relied_safety)):
        report["storage"] = {"runtime_helpers_sha256": prove_vector.HELPERS}
    confirm(compiler, file, root, std_root, report)
    return code, report


def confirm(compiler, file, root, std_root, report):
    """Nothing may change between the proof and the finished program."""
    try:
        current = module_proofs.application(compiler, file, root, std_root)
    except Failure as exc:
        raise Failure("stale_context", "could not confirm the program") from exc
    if module_proofs.fingerprint(current) != report["application_sha256"]:
        raise Failure("stale_context", "the application or its translation changed")
    verified.confirm_helpers(report)


# What a failed proof did not know about a function that it mentions.
GAPS = {"unproved": "The proof could not use the contract of {}, which has no proof",
        "missing": "The proof knows nothing about the result of {} because it has no ensures clause",
        "proved": "The contract of {} does not rule this out"}


def describe(report):
    rows, arithmetic = report["functions"], report["arithmetic"]
    proved = [row for row in rows if row["verification"] == "source"]
    lines = [f"Partial verification (--partial) · {len(proved)} of {count(len(rows), 'function')} proved"]
    kept = arithmetic["overflow_checks"] == "kept"
    if arithmetic["total"]:
        total, tested = count(arithmetic["total"], "overflow check"), arithmetic.get("tested", 0)
        lines[0] += (f" · {total} kept" if kept else f' · {arithmetic["sites"]} of {total} removed'
                     + f", {tested} skipped after a test" * bool(tested))
    for module in report["modules"]:
        if found := [row["name"] for row in proved if row["file"] == module["path"]]:
            lines.append(f'{module["path"]} · {", ".join(found)}')
    if safety := [row["name"] for row in proved if row["guarantee"] == "safety_only"]:
        lines.append("Safety only for " + ", ".join(safety))
    for row in proved:
        checks = row.get("arithmetic", {}).get("overflow_checks")
        if checks == "tested":
            lines.append(f'{row["name"]} runs {count(row["arithmetic"]["sites"], "overflow check")} only if a call '
                         "breaks a requires clause")
        elif "index_checks" in row:
            lines.append(f'{row["name"]} can skip index checks unless a call breaks a requires clause')
        elif "reason" in row:
            what = (f'{row["name"]} keeps {count(row["arithmetic"]["sites"], "overflow check")}' if checks and not kept
                    else f'The proof of {row["name"]} may not cover every call')
            lines.append(f'{what} because {row["reason"]["message"]}')
    rest = [row for row in rows if row["verification"] == "disabled" and row["reason"]["code"] != "nothing_to_prove"]
    # These have a contract or a prove statement, or they can break what another function or a record asks for.
    listed = [row for row in rest if row["claims"] or row["reason"]["code"] in ("precondition", "record_invariant")]
    if listed:
        lines.append(f"No proof for {count(len(listed), 'function')} that need{'s' * (len(listed) == 1)} one")
    for row in listed:
        failure = {"file": row["file"], "line": row["line"], "column": 1, "function": row["name"], **row["reason"]}
        if "callees" in failure:
            # An example would only show what the contracts of these functions allow, not what the functions do.
            failure = {key: failure[key] for key in ("file", "line", "column", "function", "message", "goal",
                                                     "contract_file", "callee") if key in failure}
        if (text := explain(failure)) not in lines:  # A bad record rule stops many proofs.
            lines.append(text)
        lines += [GAPS[callee["contract"]].format(callee["name"]) for callee in row["reason"].get("callees", ())]
    if others := len(rest) - len(listed):
        lines.append(f"{count(others, 'more function' if listed else 'function')} {'has' if others == 1 else 'have'} "
                     "no proof. Use --json to see why")
    return "\n".join(lines)
