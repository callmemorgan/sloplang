"""Prove the functions of a program one at a time and build the program either way.

A proof reads one body, the types it uses and the contracts that were proved
before it. A call to any other function can return any value of its type. The C
of a proved function then drops the overflow checks that its proof rules out,
as long as no code without a proof can break what the proof relies on. If such
code can only break a requires clause, the function keeps its checks and gets
a second version without them.
"""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
import re

# This also loads the proof cache before anything else that a proof uses.
from lab import verified
from lab import certificates, module_proofs, promises, prove_vector, proven_arithmetic, storage, versions
from lab.contracts import OPTIONS, Program, Rejected, solver_problem
from lab.focus_proof import Failure, count, explain
from lab.induction import PROOF_ONLY, proof_order
from lab.versions import walk


CLAUSES = ("requires", "ensures", "decreases")
# These parts of a declaration state something. They don't run.
STATED = ("where", *CLAUSES, *PROOF_ONLY)
# Generated code can have functions that take minutes to prove. The longest one in this repository has 1,915 parts.
LONGEST = 10_000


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

    def screen(self, symbol, cycles, checked):
        """Skip a function that has nothing to gain or that no proof of a single function covers."""
        if symbol not in checked and symbol not in self.bound and not self.claims(symbol):
            raise Unproved("nothing_to_prove", "no contract and no overflow check")
        if symbol in cycles:
            raise Unproved("recursive_call", "a recursive function needs a proof of the whole program")
        if used := [self.name(name) for name in names(stated(self.functions[symbol])) if name in self.callers[name]]:
            raise Unproved("unsupported_proof", f"its contract or a proof step uses {used[0]}, which calls itself. "
                           "That needs a proof of the whole program")
        if self.items[symbol]["effects"]:
            raise Unproved("unsupported_effect", "a function with effects needs a proof of the whole program")
        if sum(1 for _ in walk(self.functions[symbol])) > LONGEST:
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


def attempt(unit, symbol, no_z3, model):
    def verify(evidence=None):
        program = Program(unit, evidence=evidence)
        return program, program.verify_function(symbol, model)

    if no_z3:
        # Construct a certificate and replay it, as for a whole program.
        search = certificates.Evidence(no_z3=True)
        verify(search)
        evidence = certificates.Evidence(search.serialize())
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


def prove(tree, checked, *, no_z3=False):
    """Try each function after the ones it mentions. Return the proofs and why the others have none.

    The C of the functions in `checked` has overflow checks.
    """
    unknown = verified.solver_errors(no_z3)
    # The model of a vector only depends on the width of usize. A certificate needs its own copy.
    model = storage.verify_model if no_z3 else cache(storage.verify_model)
    proofs, reasons = {}, {}
    order, cycles, _ = proof_order(tree.mentions)
    for symbol in order:
        try:
            tree.screen(symbol, cycles, checked)
            proofs[symbol] = attempt(tree.unit(symbol, proofs), symbol, no_z3, model)
        except Unproved as exc:
            reasons[symbol] = exc.reason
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
            continue
        if callees := list(gaps(tree, symbol, proofs, reasons[symbol])):
            reasons[symbol]["callees"] = callees
    return proofs, reasons


def gaps(tree, symbol, proofs, failure):
    """What a failed proof did not know about the functions that it mentions."""
    for name in tree.mentions[symbol]:
        if name not in proofs and tree.contract(name):
            yield {**tree.place(name), "contract": "unproved"}
        elif tree.name(name) in failure.get("contract_calls", ()):
            yield {**tree.place(name), "contract": "proved" if tree.contract(name, ("ensures",)) else "missing"}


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
    holding, released = set(proofs), set(proofs)
    failing, kept = {}, {}

    def culprit(callers):
        # Name one without any proof first. The others may only follow from it.
        return min(callers - released, key=lambda name: (name in proofs, name), default=None)

    def broken(proof):
        if other := min(proof.contracts - holding, default=None):
            return reason("unproved_contract",
                          f"it relies on the contract of {tree.name(other)}, which has no proof in this program")
        for record in sorted(proof.rules):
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
    while size != (len(holding), len(released)):
        size = len(holding), len(released)
        # Callees come first in proofs, so one pass can follow a whole chain of calls in each direction.
        for symbol in proofs:
            if symbol in holding and (why := broken(proofs[symbol])):
                failing[symbol] = why
                holding.discard(symbol)
                released.discard(symbol)
        for symbol in reversed(proofs):
            if symbol in released and symbol in tree.strict and (why := exposed(symbol)):
                kept[symbol] = why
                released.discard(symbol)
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


def prepare(compiler, file, root, std_root, *, no_z3=False, keep=False):
    app = module_proofs.application(compiler, file, root, std_root, tree=True)
    code = app["candidate_c"].encode()
    module_proofs.Translation.read(app, code)
    parts = app["module_map"]["parts"]
    tree = Tree(app)
    slots = {(tree.items[symbol]["file"], f"slop_body_{symbol}".encode()): symbol for symbol in tree.functions}
    bodies = [(name, code[first:last]) for name, first, last in proven_arithmetic.bodies(code, parts)]
    sites = {slots.get(name): len(proven_arithmetic.checks(body)) for name, body in bodies}
    if sites.keys() != tree.functions.keys():
        raise Failure("module_map", "the C and the checked tree hold different functions")
    proofs, reasons = prove(tree, {symbol for symbol in sites if sites[symbol]}, no_z3=no_z3)
    holding, released, failing, kept = settle(tree, proofs)
    tests = {symbol: proofs[symbol].test.encode() for symbol in holding if proofs[symbol].test}
    # Only a function with a loop has a test. The C compiler can then drop index checks from the loop.
    faster = {slots[name] for name in versions.indexing(bodies)} & tests.keys()
    useful = {symbol for symbol in holding if sites[symbol]} | faster
    second, tested = second_versions(tree, proofs, holding, released, useful, tests)
    if not keep:
        names = {symbol: name for name, symbol in slots.items()}
        code, _ = proven_arithmetic.release_functions(
            code, parts, {names[symbol] for symbol in released}, {names[symbol] for symbol in second},
            {names[symbol]: test for symbol, test in tests.items()}, versions.loops(app["definitions"]))
    guards = dict.fromkeys(line for symbol in tree.functions if symbol in holding
                           for line in proofs[symbol].checks.splitlines(keepends=True))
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
            row["arithmetic"] = proven_arithmetic.row(sites[symbol], keep or symbol not in released)
            if symbol in tested and not keep:
                row["arithmetic"]["overflow_checks"] = "tested"
            elif symbol in kept and not keep:
                if proofs[symbol].test is None:
                    kept[symbol]["message"] += ". The clause has no quick test"
                if symbol in second:
                    kept[symbol]["message"] += ". Calls with a proof skip the check" + "s" * (sites[symbol] > 1)
        rows.append(row)
    total = sum(sites.values())
    arithmetic = proven_arithmetic.row(total if keep else sum(sites[symbol] for symbol in released), keep)
    if (skipped := sum(sites[symbol] for symbol in tested)) and not keep:
        arithmetic["tested"] = skipped
    report = dict(version=1, verification="partial", target="native", usize_bits=app["usize_bits"],
                  file=app["modules"][0]["path"], revision=app["revision"], functions=rows,
                  modules=[{"path": m["path"], "sha256": sha256(m["source"].encode()).hexdigest()}
                           for m in app["modules"]],
                  arithmetic={**arithmetic, "total": total},
                  application_sha256=module_proofs.fingerprint(app), c_sha256=sha256(code).hexdigest())
    if not no_z3:
        import z3
        report["solver"] = {"z3": z3.get_version_string(), **OPTIONS}
    if any(proofs[symbol].vectors for symbol in holding):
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
    verified.confirm_helpers(storage=report.get("storage"))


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
