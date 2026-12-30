"""Check a program in every way that Slop can, and show what each check established, assumed or left out."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

import cover
from names import Binding, File, Problem, Program
from rename import ROOT, complain, deliver, shown

sys.path.append(str(ROOT))
from lab.focus_proof import assumptions, permitted, printable, show_argument  # noqa: E402

CHECKS = ("proof", "tests", "inputs")
# How many branches that no test runs to list.
MISSED = 5
# A function that does one of these breaks a claim of another declaration, even if it has no contract itself.
BROKEN = ("precondition", "record_invariant")
UNUSED = "this program never uses it, so no proof looked at it"


def allows_choice(source, start):
    """Only a comment on its own line immediately above the function marks a choice."""
    end = source.rfind(b"\n", 0, start)
    return (end >= 0 and source[end+1:start].strip() in (b"", b"pub")
            and source[source.rfind(b"\n", 0, end)+1:end].strip() == b"// slop allow-choice")


def outcome_lines(row):
    """Show the scope of a choice, including the two outcomes for one input."""
    words = list(permitted([row], proved=row.get("proved", True)))
    words[0] += " (intentional)" if row.get("intended") else ""
    return words


class ReceiptCommands(cover.Commands):
    """Run child commands with optional per-call environment overrides."""

    def run(self, command, folder=None, input=None, group=False, env=None):
        if env is None:
            return super().run(command, folder, input, group)
        merged = dict(os.environ, **env)
        if self.folder:
            merged["TMPDIR"] = self.folder
        process = None
        try:
            with cover.held(), self.lock:
                if self.stopped:
                    raise Problem("stopped", "stopped")
                process = subprocess.Popen(
                    command, cwd=folder,
                    stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    env=merged, process_group=0 if group else None)
                process.group = group
                self.running.add(process)
            output, errors = process.communicate(input)
        except BaseException:
            if process:
                self.end(process)
                process.wait()
                process.stdout.close()
                process.stderr.close()
            raise
        finally:
            self.running.discard(process)
        return subprocess.CompletedProcess(command, process.returncode, output, errors)


class Receipt:
    def __init__(self, args):
        self.args, self.file = args, os.path.realpath(args.file)
        try:
            os.fsencode(args.file).decode()
            os.fsencode(self.file).decode()
        except UnicodeDecodeError:
            raise Problem("usage", f"the name of {os.fsencode(args.file).decode(errors='replace')} is not UTF-8") from None
        if not os.path.isfile(args.file):
            raise Problem("usage", f"{args.file} is not a file" if os.path.exists(args.file) else f"cannot find {args.file}")
        self.library = cover.library(args.std_root) + os.sep
        # slop changes also compares the functions of a library that is part of the project.
        self.hidden = "\0" if getattr(args, "library", False) else self.library
        # Every check starts imports at the same folder. By itself, slop test would use the current one.
        self.root = args.root or os.path.dirname(self.file)
        self.folders = ["--root", self.root, *(["--std-root", args.std_root] if args.std_root else [])]
        self.checks, self.assumed, self.functions, self.program = [], [], {}, {}
        # Where every function is declared, and which functions it calls outside its contracts.
        self.lines, self.calls = {}, {}
        # Functions outside the standard library that have a contract.
        self.claims = set()
        self.intended = set()
        # Changes asks only about changed contracts, after it pairs declarations.
        self.review = getattr(args, "review", True)
        # Functions whose proof assumes enough stack for recursive calls.
        self.recursive = set()
        self.proved = set()
        # Fuzz tries one concrete instance in the entry file. A proof of
        # the same generic function at another type doesn't cover it.
        self.proved_instances = {}
        self.commands = None

    def slop(self, *command):
        """Run a command that prints JSON, and return its exit code and the object."""
        env = None if os.environ.get("PYTHON") or not cover.PYTHON[0] else {"PYTHON": cover.PYTHON[0]}
        result = self.commands.run([str(ROOT / "slop"), *command, *self.folders, self.file], env=env)
        for text in (result.stdout, result.stderr):
            try:
                return result.returncode, json.loads(text)
            except ValueError:
                pass
        text = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise Problem("unsupported", text or f"slop {command[0]} exited with {result.returncode}")

    def record(self, check, status, message, **details):
        self.checks.append({"check": check, "status": status, "message": message, **details})

    def assume(self, code, message, **details):
        row = {"code": code, "message": message, **details}
        # Instances of a generic function assume the same.
        if row not in self.assumed:
            self.assumed.append(row)

    def function(self, file, name, line=None):
        """The row of a function. All instances of a generic function share one."""
        name = name.partition("[")[0]
        empty = {"function": name, "file": file, "line": self.lines.get((file, name), line), "proof": None, "tests": None, "inputs": None}
        return self.functions.setdefault((file, name), empty)

    def read(self):
        """Find the program's files, functions and calls."""
        program = Program(cover.compiler(), os.path.realpath(self.root), self.library.rstrip(os.sep), chosen=True)
        program.find(self.file)
        self.source = program
        self.program["modules"] = [{"path": path, "sha256": sha256(module.source).hexdigest()} for path, module in sorted(program.modules.items())]
        try:
            program.resolve()
        except Problem:
            # Renaming is stricter than the compiler. Then a proof could depend on any function.
            self.calls = None
        for module in program.modules.values():
            for item, _ in module.declarations():
                if item.kind != "function":
                    continue
                key = module.path, item.kids[0].text
                self.lines[key] = module.position(item.start)[0]
                if allows_choice(module.source, item.start):
                    self.intended.add(key)
                if not module.path.startswith(self.hidden) and any(kid.kind in ("requires", "ensures") for kid in item.kids):
                    self.claims.add(key)
                if self.calls is None:
                    continue
                waiting, self.calls[key] = [item.kids[-1]], set()
                while waiting:
                    node = waiting.pop()
                    found = module.table[node.index] if node.kind == "NAME" else None
                    if isinstance(found, Binding) and found.kind == "function":
                        self.calls[key].add((found.module.path, found.name))
                    waiting += [kid for kid in node.kids if kid.kind not in cover.UNUSED]

    # Every check has a part that runs programs, and one that reads the results.

    def run_types(self):
        code, result = self.slop("check", "--no-verify", "--json")
        if code:
            path = os.path.realpath(result.get("file", self.file))
            file = File(path, Path(path).read_bytes())
            raise Problem("does_not_compile", cover.worded(result), file, result.get("start", 0), result.get("end", 0))

    def run_proof(self):
        """Prove the whole program. If that doesn't work, prove the functions that can be proved on their own."""
        solver = []
        options = ["--outcomes=all"] if self.review else []
        code, whole = self.slop("check", "--json", *options)
        if whole.get("code") == "proof_dependencies":
            solver = ["--no-z3"]
            code, whole = self.slop("check", "--json", *options, *solver)
        if not code:
            return whole, None
        code, partial = self.slop("check", "--partial", "--json", *solver)
        if code:
            raise Problem("unsupported", partial["message"])
        return partial, whole

    def partial_outcomes(self):
        """A partial proof has no whole-program model. Use the same headers as changes."""
        wanted = sorted(self.claims)
        if not wanted:
            return []
        program = {"file": self.file, "root": self.root, "std_root": self.args.std_root,
                   "proved": sorted(self.proved), "asked": wanted}
        request = {"compiler": cover.compiler(), "questions": [], "types": [], "old": [],
                   "new": [program], "choices": wanted}
        done = self.commands.run([*cover.PYTHON, str(ROOT / "lab/changed_contracts.py")], str(ROOT),
                                 input=json.dumps(request).encode())
        try:
            return [row for reports in json.loads(done.stdout)["outcomes"] for row in reports]
        except (ValueError, KeyError, TypeError):
            return [{"file": file, "name": name, "status": "unknown", "detail": "could not read the contract"}
                    for file, name in wanted]

    def proof(self, results):
        result, problem = results
        self.program.update({key: result[key] for key in ("revision", "target", "usize_bits")})
        ranks, proved, unproved = list(VERDICTS), set(), set()
        lambdas = {}
        for row in result["functions"]:
            lambdas.setdefault(row["name"], []).append(f"a lambda on line {row.get('line')} of {shown(row['file'])}")
        # What slop changes needs besides: more about lambdas, and problems in functions without a contract that no input shows yet.
        self.doubts = {(row["file"], row["name"].partition("[")[0]): row["reason"]["message"] for row in result["functions"] if row.get("reason", {}).get("witness")}
        self.lambdas = [(row["file"], int(row["name"].partition("[")[0].removeprefix("lambda@")), row["effects"], self.doubts.get((row["file"], row["name"].partition("[")[0])))
                        for row in result["functions"] if re.match(r"lambda@\d+(\[|\Z)", row["name"])]
        for row in result["functions"]:
            file, name, verdict = row["file"], row["name"].partition("[")[0], self.verdict(row)
            # The name of a lambda is `lambda@` and a byte offset.
            anonymous = name.startswith("lambda@")
            # Slop also proves a second version of some functions, for calls that keep the requires clause.
            if "@" in name and not anonymous:
                continue
            key = file, name
            if file == self.file and verdict["status"] in ("proved", "safe"):
                self.proved_instances[row["name"]] = row
            (proved if row.get("verification", "source") == "source" else unproved).add(key)
            # Nobody asked about the standard library, but a contract there that can fail matters to every program.
            if file.startswith(self.hidden) and verdict["status"] != "refuted" or anonymous and "message" not in verdict:
                continue
            found = self.function(*key, row.get("line"))
            if anonymous:
                found["function"] = "lambda"
            found["effects"] = sorted({*found.get("effects", ()), *row["effects"]})
            if key == (self.file, "main"):
                self.program["effects"] = row["effects"]
            # The worst instance speaks for a generic function.
            if not found["proof"] or ranks.index(verdict["status"]) > ranks.index(found["proof"]["status"]):
                found["proof"] = verdict
            reason = row.get("reason", {})
            if row.get("verification") == "source" and reason.get("code") == "unproved_call":
                message = re.sub(r"lambda@\d+", lambda match: lambdas.get(match[0], ["a lambda"])[0], reason["message"])
                self.assume("requires", f"{place(found)} needs its requires clause, but {message}.",
                            function=found["function"], file=row["file"], line=found["line"])
        for key in self.claims:
            if not self.function(*key)["proof"]:
                # The compiler leaves out a generic function that nothing calls.
                self.function(*key)["proof"] = {"status": "unproved", "message": UNUSED}
        if problem:
            # Only a proof of the whole program looks at functions with effects.
            found = self.functions.get((problem.get("file"), problem.get("function", "").partition("[")[0]))
            if found and found["proof"]["status"] != "no contract" and problem.get("witness") == "input":
                found["proof"] = self.failure("refuted", problem)
                if problem["file"] == self.file:
                    self.proved_instances.pop(problem["function"], None)
            self.returns(proved - unproved)
        # Contracts can also rely on what the standard library promises.
        self.proved = proved - unproved
        if self.review:
            for choice in (self.partial_outcomes() if problem else result.get("outcomes", ())):
                key = choice["file"], choice["name"].partition("[")[0]
                if key in self.functions:
                    if key in self.intended:
                        choice["intended"] = True
                    self.functions[key].setdefault("outcomes", []).append(choice)
        count = Counter(row["proof"]["status"] for row in self.functions.values())
        claims = count["proved"] + count["refuted"] + count["unproved"]
        z3 = result.get("solver", {}).get("z3")
        if count["refuted"] or count["unproved"]:
            status = "failed" if count["refuted"] else "incomplete"
        else:
            status = "passed" if self.claims or not problem else "skipped"
        if problem or count["unproved"]:
            message = f"{count['proved']} of {number(claims, 'contract')} proved." if claims else "" if self.claims else "No function has a contract."
            if count["refuted"]:
                message += f" {number(count['refuted'], 'function')} can fail."
        else:
            message = f"The whole program is proved: {number(claims, 'contract')} for every input." if claims else "The whole program is proved to be safe."
        if count["safe"] and (problem or claims):
            message += f" Only safety is proved for {number(count['safe'], 'function')}."
        reason = {key: problem[key] for key in ("message", "file", "line", "function", "witness", "inputs", "arguments") if key in problem} if problem else None
        self.record("proof", status, message.strip(), whole_program=not problem, solver=f"Z3 {z3}" if z3 else "Slop's own prover",
                    **({"reason": reason} if reason else {}))
        for line in assumptions(result):
            line = line.removeprefix("Assumes ")
            self.assume("runtime", line[0].upper() + line[1:] + ".")
        self.recursive = {(row["file"], row["name"].partition("[")[0]) for row in result["functions"] if row.get("recursive")}
        if count["proved"] or count["safe"]:
            tools = f"Slop's compiler, verifier and runtime, {f'Z3 {z3}, ' if z3 else ''}the C compiler and the system it runs on"
            self.assume("trusted", f"The proofs are for {result['usize_bits']}-bit computers. They trust {tools}.")

    def returns(self, proved):
        """A proof about one function covers a call to an unproved function only if that call returns."""
        callers, called = [], set()
        for file, name in sorted(proved):
            used = set(self.lines) - {(self.file, "main")} if self.calls is None else self.calls.get((file, name), set())
            if used - proved:
                called |= used - proved
                callers.append({"function": name, "file": file, "line": self.lines.get((file, name))})
        if called:
            names = [name for _, name in sorted(called)]
            some = listed(names)
            self.assume("returns", f"{listed([row['function'] for row in callers])} {'calls' if len(callers) == 1 else 'call'} {some}, which "
                        f"{'has' if len(names) == 1 else 'have'} no proof. What is proved only covers calls that return.",
                        functions=callers, calls=[{"function": name, "file": file, "line": self.lines.get((file, name))} for file, name in sorted(called)])

    def failure(self, status, reason):
        return {"status": status, **{key: reason[key] for key in ("code", "message", "goal", "witness", "inputs", "arguments") if key in reason}}

    def verdict(self, row):
        reason = row.get("reason", {})
        if row.get("verification", "source") == "source":
            return {"status": "safe" if row["guarantee"] in ("safety_only", "definition") else "proved"}
        if not row["claims"]:
            return self.failure("no contract", reason if reason.get("witness") == "input" else {})
        return self.failure("refuted" if reason.get("witness") == "input" else "unproved", reason)

    def run_tests(self):
        suite = cover.Suite(self.options(), self.commands)
        names = [name for name, source in suite.tests.items() if os.path.realpath(source) == self.file]
        if not names:
            return names, None, None
        done = suite.run(*self.folders, *suite.options, *names)
        lines = {name: line for name, (_, line) in cover.verdicts(done, names).items()}
        return names, lines, cover.cover(self.options(tests=names), self.commands)

    def tests(self, results):
        names, lines, result = results
        if not names:
            self.record("tests", "skipped", f"No test in {self.args.suite} runs this program.")
            return
        for row in result["branches"]:
            found = self.function(row["file"], row["function"], row["line"])
            if row["kind"] == "function":
                found["tests"] = {"called": bool(row["tests"]), "tests": row["tests"], "branches": 0, "ran": 0}
            elif row["covered"] is not None:
                found["tests"]["branches"] += 1
                found["tests"]["ran"] += row["covered"]
        passed = {name for name, line in lines.items() if line.startswith("PASS ")}
        unchanged = sum(lines[name].endswith("  unchanged") for name in passed)
        failed, slow = [lines[name] for name in names if name not in passed], []
        for test in result["tests"]:
            if test["name"] in passed and test["status"] == "timed out":
                # Recording makes a program slower, so this may not be its fault.
                slow.append(test["name"])
                passed.remove(test["name"])
            elif test["name"] in passed and test["status"] != "passed":
                passed.remove(test["name"])
                failed.append(f"{test['message']} (only in the second run, which records branches)")
        branches = result["summary"]["branches"]
        message = f"{len(passed)} of {number(len(names), 'test')} passed"
        if unchanged:
            message += f", {unchanged} unchanged since an earlier run"
        message += f". They ran {branches['covered']} of {number(branches['total'], 'branch')}."
        self.record("tests", "failed" if failed else "incomplete" if slow else "passed", message,
                    passed=len(passed), unchanged=unchanged, failed=failed, slow=slow, branches=branches,
                    # If no test calls a function, that says it all.
                    missed=[row for row in result["branches"] if row["covered"] is False and
                            (row["kind"] == "function" or self.function(row["file"], row["function"])["tests"]["called"])])

    def run_inputs(self):
        return self.slop("fuzz", "--json")[1].get("functions", [])

    def check_counterexamples(self, failed):
        """Compare concrete failures with the proofs of the same instances."""
        proof = next(check for check in self.checks if check["check"] == "proof")
        contradictions, outside, limits = [], [], []
        for row in failed:
            name = row["function"]
            instance = self.proved_instances.get(name)
            if instance is None:
                outside.append(name)
            elif instance.get("decreases") and row.get("limit") == "recursion":
                # A definition used only in contracts has no runtime calls
                # in the program. Fuzz can still call it directly.
                limits.append(name)
            else:
                contradictions.append(name)
        if contradictions:
            proof.update(status="failed", whole_program=False, contradictions=contradictions,
                         message=f"A generated input contradicts the proof of {listed(contradictions)}. "
                                 "The verifier or one of its assumptions may be wrong. Do not rely on this proof.")
            for name in contradictions:
                found = self.function(self.file, name)
                found["proof"] = {"status": "contradiction"}
                self.proved.discard((self.file, found["function"]))
                for choice in found.get("outcomes", ()):
                    choice["proved"] = False
        elif proof.get("whole_program") and proof["status"] == "passed":
            scope = []
            if outside:
                scope.append("The proof only covers the types used in this program. "
                             f"It does not cover {listed(outside)}, where a generated input failed.")
            if limits:
                scope.append(f"The proof does not cover the recursion limit when a generated input calls {listed(limits)} directly.")
            proof["message"] = " ".join(scope)

    def inputs(self, rows):
        # A row without a function says why nothing in the file was tried.
        problem = next((row["message"] for row in rows if "function" not in row), "")
        rows = [row for row in rows if "function" in row]
        for row in rows:
            if row["status"] == "failed" and row.get("limit") == "recursion" and \
                    (self.file, row["function"].partition("[")[0]) in self.recursive:
                # The proof already assumes that this doesn't happen.
                row["status"] = "too_deep"
        tried, failed, deep = ([row for row in rows if row["status"] == status] for status in ("no_failure_found", "failed", "too_deep"))
        for row in rows:
            # The function has the types here that were tried, as in `same[usize]`.
            self.function(self.file, row["function"])["inputs"] = {
                key: row[key] for key in ("function", "status", "inputs", "every_input", "undecided", "message", "input", "replay") if key in row}
        if failed:
            self.check_counterexamples(failed)
            message = f"{number(len(failed), 'function')} failed."
        elif tried:
            message = f"No failure with {number(sum(row['inputs'] for row in tried), 'generated input')} for {number(len(tried), 'function')}."
        elif deep:
            message = ""
        elif not rows and problem.endswith("has no function with a contract, so name one"):
            message = "Slop doesn't generate inputs for main, and no other function in this file has a contract." if (self.file, "main") in self.claims \
                else "No function in this file has a contract."
        else:
            message = f"Nothing could be tried: {problem}." if problem else "No function could be tried."
        if deep:
            message += f" {number(len(deep), 'function')} ran out of stack space."
        self.record("inputs", "failed" if failed else "passed" if tried else "incomplete" if deep else "skipped", message.strip(),
                    untested=[{"function": row["function"], "message": row["message"]} for row in rows if row["status"] == "not_tested"])

    # Helpers

    def options(self, tests=()):
        args = self.args
        return SimpleNamespace(tests=list(tests), suite=args.suite, root=self.root, std_root=args.std_root, jobs=args.jobs,
                               timeout=args.timeout, file=None, function=None, variant=None, since=None, std=False)

    def result(self):
        # A signal can stop a command before it can clean up, so all of them put their files here.
        with cover.temporary(".slop-receipt.", ignore_cleanup_errors=True) as folder:
            self.commands = ReceiptCommands(folder)
            return self.check()

    def check(self):
        try:
            self.read()
        except Problem:
            # The compiler knows best what's wrong with a program.
            self.run_types()
            raise
        self.run_types()
        self.record("types", "passed", "Types, ownership and effects are valid.")
        skipped = {check: "You asked to skip this." for check in self.args.skip}
        if not self.args.suite:
            skipped.setdefault("tests", "Pass --suite FILE to run tests.")
        with ThreadPoolExecutor(len(CHECKS)) as pool:
            try:
                running = {check: pool.submit(getattr(self, "run_" + check)) for check in CHECKS if check not in skipped}
                for check in CHECKS:
                    if check in skipped:
                        self.record(check, "skipped", skipped[check])
                    else:
                        # A signal delivered to a worker needn't wake the main thread.
                        # Give Python a chance to run its handler even if the check hangs.
                        future = running[check]
                        while not future.done():
                            wait([future], timeout=.1)
                        getattr(self, check)(future.result())
            except BaseException:
                self.commands.stop()
                raise
        if any(sha256(Path(row["path"]).read_bytes()).hexdigest() != row["sha256"] for row in self.program["modules"]):
            raise Problem("changed", "a file of this program changed during the checks. Run slop receipt again")
        functions = sorted(self.functions.values(), key=lambda row: (row["file"] != self.file, row["file"], row["line"] or 0))
        return {"file": self.file, "failed": any(row["status"] == "failed" for row in self.checks), **self.program, "checks": self.checks,
                "functions": functions, "assumed": self.assumed}


def number(count, noun):
    plural = noun + ("es" if noun.endswith("ch") else "s")
    return f"{count:,} {noun if count == 1 else plural}"


def listed(names, most=4):
    names = [*dict.fromkeys(names)]
    names = names if len(names) <= most else [*names[:most - 1], f"{len(names) - most + 1} more"]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def table(rows):
    widths = [max(len(row[index]) for row in rows) for index in range(len(rows[0]))]
    return ["  " + "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows]


TITLES = {"types": "Types", "proof": "Proof", "tests": "Tests", "inputs": "Inputs"}
VERDICTS = {"proved": "proved", "safe": "safety proved", "no contract": "no contract", "unproved": "not proved",
            "refuted": "can fail", "contradiction": "contradiction"}


def cells(row, main):
    """What the checks say about one function."""
    tests, inputs = row["tests"], row["inputs"]
    ran = "" if not tests else "never called" if not tests["called"] else "called"
    if tests and tests["called"] and tests["branches"]:
        ran = f"{tests['ran']} of {number(tests['branches'], 'branch')}"
    tried = "" if not inputs else {"failed": "failed", "not_tested": "not tried", "too_deep": "too deep"}.get(inputs["status"]) or number(inputs["inputs"], "input")
    name = row["function"] + (f" ({shown(row['file'])})" if row["file"] != main else "")
    return name, VERDICTS[row["proof"]["status"]] if row["proof"] else "", ran, tried


def given(inputs):
    return " for " + ", ".join(f"{name}={show_argument(value)}" for name, value in inputs.items()) if inputs else ""


def explained(reason):
    # Without a witness, the values are only a state that Slop couldn't rule out.
    return reason["message"] + (given(reason.get("inputs") or reason.get("arguments")) if reason.get("witness") == "input" else "")


def failures(result):
    for row in result["functions"]:
        proof, inputs = row["proof"] or {}, row["inputs"] or {}
        if proof.get("status") == "refuted":
            yield f"{place(row)}: {explained(proof)}"
        if inputs.get("status") == "failed":
            yield f"{place(row)}: {printable(inputs['message'])}{given(inputs['input'])}"
    for check in result["checks"]:
        yield from check.get("failed", ())


def gaps(result):
    checks = {check["check"]: check for check in result["checks"]}
    proofs = [(row, row["proof"]) for row in result["functions"] if row["proof"]]
    reason = checks["proof"].get("reason")
    # The whole program and one of its functions often fail for the same reason.
    same = [row for row, proof in proofs if reason and (row["file"], row["function"], proof.get("message")) ==
            (reason.get("file"), reason.get("function"), reason["message"])]
    if reason and not any(row["proof"]["status"] in ("unproved", "refuted") for row in same):
        yield f"The whole program isn't proved: {place(reason) + ': ' if reason.get('line') else ''}{explained(reason)}."
    for row, proof in proofs:
        if proof["status"] == "unproved":
            yield f"{place(row)} isn't proved: {explained(proof)}."
        elif proof["status"] == "no contract" and proof.get("code") in BROKEN:
            yield f"{place(row)} has no contract, but Slop found a problem: {explained(proof)}."
    stopping = [(row, proof) for row, proof in proofs if proof["status"] == "no contract" and proof.get("code", BROKEN[0]) not in BROKEN]
    if stopping:
        row, proof = next(((row, proof) for row, proof in stopping if row not in same), stopping[0])
        example = f"{place(row)}: {explained(proof)}."
        yield (f"A function without a contract can fail on some input. {example}" if len(stopping) == 1 else
               f"{number(len(stopping), 'function')} without a contract can fail on some input: {listed([row['function'] for row, _ in stopping], 10)}. For example, {example}")
    for row in checks["inputs"].get("untested", ()):
        yield f"{row['function']} got no generated inputs: {row['message']}."
    for row in result["functions"]:
        tried = row["inputs"] or {}
        if "undecided" in tried:
            slow = tried["undecided"]
            yield f"{tried['function']} gave no result for {number(slow['inputs'], 'more generated input')}: {', '.join(slow['reasons'])}."
        if tried.get("status") == "too_deep":
            yield f"{place(row)} stops{given(tried['input'])}, which nests too many calls. Slop tried no other inputs after that."
        if "[" in tried.get("function", "") and tried["status"] != "not_tested":
            yield f"{row['function']} only got generated inputs as {tried['function']}."
    if checks["tests"].get("slow"):
        yield (f"{listed(checks['tests']['slow'])} passed, but then took too long in the second run, which records branches and is slower. "
               "Try a longer --timeout.")
    missed = checks["tests"].get("missed", ())
    for row in missed[:MISSED]:
        yield f"{shown(row['file'])}:{row['line']} {row['text']}: never {cover.RAN[row['branch']]} in a test."
    if len(missed) > MISSED:
        yield f"{number(len(missed) - MISSED, 'more branch')} never ran in a test. Use slop cover to list them."


def place(row):
    return f"{shown(row['file'])}:{row['line']}" + (f" {row['function']}" if row.get("function") else "")


def report(result):
    print(f"{shown(result['file'])}: {'a check failed' if result['failed'] else 'no check failed'}")
    if result.get("effects") is not None:
        services = [name for name in result["effects"] if name not in ("alloc", "state")]
        print(f"  main can use {', '.join(services)}." if services else "  main uses nothing outside the program.")
    print("\n".join(table([(TITLES[row["check"]], row["status"], row["message"]) for row in result["checks"]])))
    rows = [cells(row, result["file"]) for row in result["functions"] if row["function"] != "lambda"]
    # A large program can have hundreds of functions that no check says anything about.
    told = [row for row in rows if row[1:] != (VERDICTS["no contract"], "", "")]
    if told:
        print("\n" + "\n".join(table([("Function", "Contract", "Tests", "Generated inputs"), *told])))
    if len(told) < len(rows):
        others = number(len(rows) - len(told), "other function" if told else "function")
        print(f"\n  {others} {'has' if len(rows) - len(told) == 1 else 'have'} no contract.")
    choices = [f"{shown(row['file'])}:{row['line']} " + "\n  ".join(outcome_lines(choice))
               for row in result["functions"] for choice in row.get("outcomes", ())]
    assumed = [row["message"] for row in result["assumed"]]
    for title, rows in (("Failed", [*failures(result)]), ("Not checked", [*gaps(result)]), ("Assumed", assumed), ("Allowed results", choices)):
        if rows:
            print(f"\n{title}\n" + "\n".join("  " + row for row in rows))


def main():
    parser = argparse.ArgumentParser(prog="slop receipt", description=__doc__)
    parser.add_argument("file", metavar="FILE", help="a program")
    parser.add_argument("--suite", metavar="FILE", help="a test suite that runs the program")
    parser.add_argument("--root", metavar="DIR", help="the folder where imports start")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to check with")
    parser.add_argument("--jobs", metavar="N", type=int, default=1, help="run up to N tests at once")
    parser.add_argument("--timeout", metavar="MS", type=int, help="stop a test after this many milliseconds")
    parser.add_argument("--skip", metavar="CHECK", action="append", default=[], choices=CHECKS, help="leave out proof, tests or inputs")
    parser.add_argument("--json", action="store_true", help="print one JSON object, or the error as JSON")
    args = parser.parse_args()
    cover.handle_signals()
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        if sys.stdout is None:
            raise Problem("usage", "standard output must be open")
        result = Receipt(args).result()
    except Problem as problem:
        complain(args, problem, "receipt")
        return 2
    except OSError as error:
        complain(args, Problem("usage", f"{shown(error.filename)}: {error.strerror}" if error.filename else str(error)), "receipt")
        return 2
    if (status := deliver("receipt", args, result, report)) is not None:
        return status
    return int(result["failed"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
