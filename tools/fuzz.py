"""Test the contracts of a program on generated inputs.

This compiles each function as it is, calls it on inputs that meet its
requires clauses and checks the ensures clauses on what comes back. It works
for functions that the verifier can't handle. Finding nothing proves nothing.
"""

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import random
import re
import shlex
import signal
import sys
import time
import traceback


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab.focus_proof import printable  # noqa: E402
from tools.fuzzing import harness, inputs  # noqa: E402
from tools.fuzzing.contracts import OPERATORS, Contracts, Undefined, after, entry, equation  # noqa: E402
from tools.fuzzing.harness import Stopped, Undecided  # noqa: E402
from tools.fuzzing.syntax import NoCompiler, Program, Rejected, TooLong, Unsupported, walk  # noqa: E402
from tools.fuzzing.values import decode, encode, fits, show  # noqa: E402

if os.name == "nt":
    from lab import win32


NOT_A_PROOF = "This is a test, not a proof."
# Try every input when there are at most this many.
SMALL = 4096
# Shrinking ends after this many tries. Each one needs a new process if the function
# writes output. The time limit is only for a computer that is very slow.
SHRINK_RUNS, SHRINK_LAUNCHES, SHRINK_SECONDS = 5000, 2000, 120
# Stop searching after this many inputs without a verdict, because each one can cost a second.
PATIENCE = 8
# Stop as well after this many steps in the contract, either to find inputs or to check
# results. That is about ten seconds each. Counting steps instead of time keeps the result
# of a seed the same on every computer.
WORK = 10_000_000


@dataclass(frozen=True, slots=True)
class Failure:
    """What went wrong. Two inputs show the same failure if their keys match."""

    key: tuple
    message: str
    clause: object = None
    outcome: dict = field(default=None, compare=False)


class Test:
    """One function under test."""

    def __init__(self, program, fn, *, runs, seed, timeout):
        self.program, self.fn, self.runs, self.seed, self.timeout = program, fn, runs, seed, timeout
        self.helpers = None
        self.answers = {}
        self.contracts = Contracts(program, native=self.ask)
        self.tested = self.undecided = 0
        self.reasons = {}
        # The simplest input without a verdict, and why it has none
        self.example = None
        self.tries, self.cut_short = 0, False
        # Steps spent on checking results
        self.judging = 0

    def __enter__(self):
        self.harness = harness.Harness(self.program, [self.fn], timeout=self.timeout)
        return self

    def __exit__(self, *_):
        self.harness.close()
        if self.helpers:
            self.helpers.close()

    def ask(self, node, target, values):
        """Run a helper that a contract calls, if the helper's own contract doesn't spell out its result."""
        if self.helpers is None:
            todo = [(self.fn.module, clause) for clause in (*self.fn.pre, *self.fn.post)]
            todo += [(ty.decl.module, rule) for ty, rule in
                     inputs.rules(self.program, (*self.fn.params.values(), self.fn.result))]
            found, seen = [], set()
            while todo:
                module, clause = todo.pop()
                for call in walk(clause):
                    if call.kind not in ("call", "pipe"):
                        continue
                    head = call.args[1 if call.kind == "pipe" else 0]
                    decl = module.functions.get(head.text)
                    if decl is None or decl in seen or head.text in OPERATORS or decl.generics:
                        continue
                    seen.add(decl)
                    helper = self.program.instance(decl)
                    todo += [(helper.module, part) for part in (*helper.pre, *helper.post)]
                    if equation(helper) is None:
                        found.append(helper)
            for helper in found:
                if self.program.entry.functions.get(helper.decl.name) is not helper.decl:
                    raise Unsupported(f"import {helper.name} into {self.program.path.name} to test this contract")
            if target not in found:
                # Only the search asks for this, to reach a condition in the body.
                raise Unsupported(f"no contract calls {target.name}")
            self.helpers = harness.Harness(self.program, found, timeout=self.timeout)
            if self.helpers.writes:
                raise Unsupported("a contract can only call functions that have no effects")
        if target not in self.helpers.functions:
            raise Unsupported(f"can't call {target.name} from this contract")
        key = target, inputs.freeze(values)
        if key not in self.answers:
            self.answers[key] = self.helpers.run([values], self.helpers.functions.index(target))[0]
        answer = self.answers[key]
        if isinstance(answer, Stopped):
            raise Undefined(node, f"{target.name} stops: {answer.reason}")
        if isinstance(answer, Undecided):
            raise TooLong(f"{target.name} gave no answer: {answer.reason}")
        return answer.outcome["out"]

    # Judging

    def invalid(self, values):
        """Return a failure if a requires clause has no meaning for this input. That is a mistake in the contract."""
        for value, ty in inputs.protected(self.program, self.fn, values):
            try:
                if not inputs.intact(self.contracts, value, ty):
                    return None
            except Undefined as exc:
                return Failure(("rule", str(ty)), f"the rule of {ty} has no meaning here: {exc.reason}",
                               self.program.invariant(ty))
            except TooLong as exc:
                self.note(exc)
                return None
        scope = entry(self.fn, values)
        for i, clause in enumerate(self.fn.pre):
            try:
                if not self.contracts.holds(clause, scope):
                    return None
            except Undefined as exc:
                return Failure(("requires", i), f"this requires clause has no meaning here: {exc.reason}", clause)
            except TooLong as exc:
                self.note(exc)
                return None
        return None

    def possible(self, values):
        """Decide whether each record in an input keeps the rule of its type. No other record can exist."""
        try:
            return all(inputs.intact(self.contracts, value, ty)
                       for value, ty in inputs.protected(self.program, self.fn, values))
        except Undefined:
            return False
        except TooLong as exc:
            self.note(exc)
            return False

    def note(self, reason):
        """Count an input that got no verdict."""
        self.reasons[str(reason)] = self.reasons.get(str(reason), 0) + 1

    def permitted(self, values):
        try:
            return inputs.permitted(self.contracts, self.fn, values)
        except Undefined:
            return False
        except TooLong as exc:
            self.note(exc)
            return False

    def judge(self, values, result):
        """Compare what the function did with what its contract promises."""
        if isinstance(result, Undecided):
            raise TooLong(result.reason)
        if isinstance(result, Stopped):
            # A message can quote the input, and "bad row 17" is the same failure as "bad row 3".
            kind = "recursion" if result.recursion else "stopped"
            return Failure((kind, re.sub(r"\d+", "#", result.reason)), f"the program stopped: {result.reason}")
        outcome = result.outcome
        for name, ty in [("out", self.fn.result), *((n, self.fn.params[n]) for n in self.fn.writable)]:
            if name not in outcome:
                continue
            for _, value, part in inputs.places(self.program, {name: ty}, outcome):
                problem = None
                try:
                    if not inputs.intact(self.contracts, value, part):
                        problem = "that breaks the rule of its type"
                except Undefined as exc:
                    problem = f"whose rule has no meaning here: {exc.reason}"
                if problem:
                    return Failure(("invariant", str(part)), f"{name} holds a {part} {problem}",
                                   self.program.invariant(part), outcome)
        scope = after(self.fn, values, outcome)
        for i, clause in enumerate(self.fn.post):
            try:
                if not self.contracts.holds(clause, scope):
                    return Failure(("ensures", i), "this ensures clause is false", clause, outcome)
            except Undefined as exc:
                return Failure(("meaning", i), f"this ensures clause has no meaning here: {exc.reason}", clause, outcome)
        return None

    def going(self):
        """Decide whether to go on searching."""
        return self.undecided < PATIENCE and self.judging < WORK

    def check(self, batch):
        """Run some inputs. Return the first one that fails and why, or None."""
        generator, at = self.generator, 0
        while at < len(batch) and self.going():
            for values, result in zip(batch[at:], self.harness.results(batch[at:])):
                at += 1
                before = self.contracts.work
                try:
                    failure = self.judge(values, result)
                    self.judging += self.contracts.work - before
                except TooLong as exc:
                    self.judging += self.contracts.work - before
                    self.undecided += 1
                    self.note(exc)
                    if self.example is None or self.rank(values) < self.rank(self.example[0]):
                        self.example = values, str(exc)
                    generator.slow(values)
                    self.harness.stop()
                    break
                self.tested += 1
                if failure or not self.going():
                    self.harness.stop()
                    return (values, failure) if failure else None
            batch, at = [values for values in batch[at:] if generator.largest(values) <= generator.ceiling], 0
        return None

    # Searching

    def search(self):
        """Look for a failure. Return (input, failure, complete)."""
        generator = self.generator = inputs.Generator(
            self.contracts, self.fn, random.Random(f"{self.seed}/{self.fn.name}"))
        everything = inputs.all_inputs(self.program, self.fn, max(SMALL, 1))
        if everything is not None:
            batch = []
            for values in everything:
                if failure := self.invalid(values):
                    return values, failure, False
                if self.permitted(values):
                    batch.append(values)
            found = self.check(batch)
            return (*found, False) if found else (None, None, self.tested == len(batch))
        seen, stale, batch, attempts, valid = set(), 0, [], 0, []
        # Give up after this many attempts in a row without a new input.
        while self.tested + self.undecided < self.runs and stale < 400 and self.going() and (
                self.contracts.work - self.judging < WORK):
            attempts += 1
            near = valid and generator.random.random() < (0.8 if stale else 0.5)
            if near:
                # Stay close to an input that is known to be valid. Trying again is cheaper than a repair.
                start = generator.random.choice(valid)
                values = next((new for _ in range(8) if self.permitted(new := generator.vary(start))), start)
            else:
                values = generator.input(min(1.0, 3 * attempts / min(self.runs, 1000)))
            if generator.goals and (near or not valid) and generator.random.random() < 0.2:
                values = generator.aim(values) or values
            if failure := self.invalid(values):
                return values, failure, False
            if not self.permitted(values):
                # Without any valid input to start from, spend more on each one.
                values = generator.repair(values, 60 if valid else 250 << min(stale // 5, 4))
                if values is None or not self.permitted(values):
                    stale += 1
                    continue
                valid = [*valid[-200:], values]
            key = inputs.freeze(values)
            if key in seen:
                stale += 1
                generator.even = min(generator.even + 0.05, 0.9)
                continue
            seen.add(key)
            stale = 0
            generator.even = max(generator.even - 0.01, 0.0)
            batch.append(values)
            if len(batch) == min(64, self.runs - self.tested - self.undecided):
                if found := self.check(batch):
                    return (*found, False)
                batch = []
        if batch and (found := self.check(batch)):
            return (*found, False)
        return None, None, False

    def shrink(self, values, failure):
        """Look for a simpler input that is permitted and fails in the same way."""
        self.deadline, self.contracts.work = time.monotonic() + SHRINK_SECONDS, 0
        # Inputs that are known not to help
        useless, steps = set(), 0
        while (hit := self.simplify(values, failure, useless)) is not None:
            values, failure = hit
            steps += 1
        return values, failure, steps

    def rank(self, values):
        return inputs.rank(self.program, self.fn, values)

    def simplify(self, values, failure, useless):
        """Take one step. Return a simpler input and its failure, or None."""
        best, waiting = self.rank(values), {}
        most = SHRINK_LAUNCHES if self.harness.alone else SHRINK_RUNS

        def attempt():
            batch = list(waiting.items())
            waiting.clear()
            self.tries += len(batch)
            for (key, candidate), result in zip(batch, self.harness.run([candidate for _, candidate in batch])):
                try:
                    found = self.judge(candidate, result)
                except TooLong:
                    # This may have taken a second, so it counts as many tries.
                    self.tries += most // 40
                    found = None
                if found and found.key == failure.key:
                    return candidate, found
                useless.add(key)
            return None

        for candidate in inputs.simpler(self.program, self.fn, values):
            if self.tries >= most or self.contracts.work >= WORK or time.monotonic() >= self.deadline:
                self.cut_short = True
                return None
            key = inputs.freeze(candidate)
            if key in useless or key in waiting or not self.rank(candidate) < best or not all(
                    fits(self.program, candidate[name], ty) for name, ty in self.fn.params.items()):
                continue
            if failure.key[0] in ("requires", "rule"):
                found = self.invalid(candidate)
                if found and found.key == failure.key:
                    return candidate, found
                useless.add(key)
            elif not self.permitted(candidate):
                useless.add(key)
            else:
                waiting[key] = candidate
                if len(waiting) == 12 and (hit := attempt()):
                    return hit
        return attempt() if waiting else None

    def replay(self, values):
        """Judge one input in a process of its own. Raise TooLong if that gives no verdict."""
        if failure := self.invalid(values):
            return failure
        result = self.harness.fresh(values)
        if isinstance(result, Undecided):
            raise TooLong(result.reason)
        return self.judge(values, result)


def written(fn, values):
    """An input as JSON data."""
    return {name: encode(fn.program, values[name], ty) for name, ty in fn.params.items()}


def command_line(options, fn, values):
    """The command that runs one input again."""
    here = Path.cwd()
    if os.name == "nt":
        parts = [os.environ["SLOP_LAUNCHER"]]
    else:
        launcher = "./slop" if here == ROOT else str(ROOT / "slop")
        # Another compiler might not show the failure.
        tools = [f"{name}={os.environ[name]}" for name in ("SLOPC", "CC") if os.environ.get(name)]
        parts = [*(["env", *tools] if tools else []), launcher]
    parts += ["fuzz", spelled(options.file), fn.name]
    for flag, value in (("--root", options.root), ("--std-root", options.std_root)):
        if value:
            parts += [flag, spelled(value)]
    if options.timeout != 1000:
        parts += ["--timeout", str(options.timeout)]
    # Plain ASCII survives copying from a terminal. fish reads \\ and \' inside
    # single quotes, so spell a backslash and a quote as JSON escapes too.
    text = json.dumps(written(fn, values), separators=(",", ":")).replace("\\\\", "\\u005c").replace("'", "\\u0027")
    parts += ["--input", text]
    if os.name == "nt":
        # A literal PowerShell argument doubles an embedded single quote.
        return "& " + " ".join("'" + part.replace("'", "''") + "'" for part in parts)
    return shlex.join(parts)


def spelled(path):
    """Keep a path from looking like an option."""
    return f"./{path}" if str(path).startswith("-") else str(path)


def nearby(path):
    """A path from the current directory if it is inside it."""
    try:
        return str(Path(path).relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def describe(program, fn, values, failure):
    """The parts of a report about one failing input."""
    report = {"input": written(fn, values), "code": failure.key[0], "message": failure.message}
    if failure.key[0] == "recursion":
        report.update(code="stopped", limit="recursion")
    if failure.clause is not None:
        module = next(m for m in program.modules.values() if failure.clause in walk(m.tree))
        line, column = module.position(failure.clause)
        report["clause"] = {"text": " ".join(failure.clause.text.split()), "file": nearby(module.path), "line": line,
                            "column": column}
    if failure.outcome is not None:
        types = fn.params | {"out": fn.result}
        report["outcome"] = {name: encode(program, value, types[name]) for name, value in failure.outcome.items()
                             if name in types}
        for name in ("stdout", "stderr"):
            if failure.outcome.get(name):
                report["outcome"][name] = failure.outcome[name].decode(errors="backslashreplace")
    return report


def lines_for(fn, values, failure, report, whole):
    """Describe a failure. Shorten long output unless the whole report is about one chosen input."""
    yield f"  {printable(failure.message)}"
    if clause := report.get("clause"):
        yield f"    {clause['text']}"
        yield f"    {clause['file']}:{clause['line']}:{clause['column']}"
    named = [(name, show(values[name])) for name in fn.params]
    if failure.outcome is not None:
        for name, value in failure.outcome.items():
            if name in fn.params:
                named.append((f"{name} afterwards", show(value)))
            elif name == "out" or value and not (whole and name in ("stdout", "stderr")):
                named.append((name, show(value)))
    width = max((len(name) for name, _ in named), default=0)
    for name, text in named:
        yield f"  {name:<{width}} = {text}"
    for name in ("stdout", "stderr") if whole else ():
        if text := report.get("outcome", {}).get(name):
            yield f"  {name}:"
            yield from (f"    {printable(line)}" for line in text.removesuffix("\n").split("\n"))


def test(program, name, options):
    """Test one function. Return a report and an exit status."""
    fn = program.function(name)
    if fn.decl.name == "main":
        raise Unsupported("main reads its input from outside, so test the functions it calls")
    with Test(program, fn, runs=options.runs, seed=options.seed, timeout=options.timeout) as run:
        report = {"function": fn.name}
        if options.input is not NOTHING:
            data = given_input(options.input)
            if not isinstance(data, dict) or set(data) != set(fn.params):
                raise Unsupported(f"{fn.name} needs a JSON object with {', '.join(fn.params) or 'no values'}")
            values = {key: decode(program, data[key], ty, key) for key, ty in fn.params.items()}
            failure = run.invalid(values)
            if not failure and not run.possible(values):
                raise Unsupported("this input holds a record that breaks the rule of its type, so it can't exist")
            if not failure and not run.permitted(values):
                raise Unsupported("this input breaks a requires clause, so the contract promises nothing about it")
            if not failure:
                try:
                    failure = run.replay(values)
                except TooLong as exc:
                    raise Unsupported(f"no answer for this input: {exc}") from exc
            report["inputs"] = 1
            if not failure:
                say(options, f"{fn.name}: this input {'meets the contract now' if fn.post else 'only shows that it returned'}. "
                    f"{NOT_A_PROOF}")
                return report | {"status": "no_failure_found", "ensures": len(fn.post)}, 0
        else:
            values, failure, complete = run.search()
            report |= {"inputs": run.tested, "seed": options.seed}
            if run.undecided:
                slow, reason = run.example
                command = command_line(options, fn, slow)
                report["undecided"] = {"inputs": run.undecided, "reasons": run.reasons, "example": {
                    "input": written(fn, slow), "reason": reason, "replay": command}}
            if not failure:
                if not run.tested:
                    why = ("no input gave a result: " + "; ".join(run.reasons) if run.reasons
                           else "found no input that meets its requires clauses")
                    raise Unsupported(why + (f"\n  For example, with this input:\n    {command}" if run.undecided else ""))
                all_of_them = "all " if complete else ""
                kind = "permitted " if complete else "different "
                noun = "input" if run.tested == 1 else "inputs"
                skipped = f" Another {run.undecided:,} hit a limit of time or memory." if run.undecided else ""
                if not complete and run.tested + run.undecided < options.runs:
                    skipped += " The search ended early."
                if not fn.post:
                    skipped += " It has no ensures clause, so this only shows that it returned."
                say(options, f"{fn.name}: no failure in {all_of_them}{run.tested:,} {kind}{noun}.{skipped} {NOT_A_PROOF}")
                if run.undecided:
                    say(options, f"  One input without a result ({reason}):\n    {command}")
                return report | {"status": "no_failure_found", "every_input": complete, "ensures": len(fn.post)}, 0
            first = values, failure
            values, failure, steps = run.shrink(values, failure)
            report |= {"shrink_steps": steps, "shrinking_ended_early": run.cut_short}
            try:
                again = run.replay(values)
                if again is None or again.key != failure.key:
                    # Never print a command that doesn't show the failure.
                    values, failure = first
                    again = run.replay(values)
                    if again is None:
                        raise Unsupported("a failure went away in a new process, so this function's results aren't repeatable")
                failure = again
            except TooLong:
                # The function is close to the time limit, and the failure itself was real.
                options.timeout *= 10
        details = describe(program, fn, values, failure)
        replay = command_line(options, fn, values)
        report |= {"status": "failed", **details, "replay": replay}
        tried = "" if options.input is not NOTHING or not report["inputs"] else f" after {report['inputs']:,} input{'s' * (report['inputs'] != 1)}"
        say(options, f"{fn.name}: FAILED{tried}")
        for line in lines_for(fn, values, failure, details, options.input is not NOTHING):
            say(options, line)
        if options.input is NOTHING:
            if run.cut_short:
                say(options, "  Shrinking ended early, so a simpler input may exist.")
            say(options, f"  Run this input again:\n    {replay}")
        return report, 1


def say(options, line):
    if not options.json:
        print(line, flush=True)


def whole(low, high):
    def read(text):
        if not text.isascii() or not text.isdigit() or not low <= int(text) <= high:
            raise argparse.ArgumentTypeError(f"expected {low} through {high}")
        return int(text)
    return read


# The value of --input when it isn't given
NOTHING = object()


def given_input(text):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("a name appears twice")
        return dict(pairs)
    try:
        return json.loads(Path(text[1:]).read_text() if text.startswith("@") else text, object_pairs_hook=unique)
    except (OSError, ValueError, RecursionError) as exc:
        raise Unsupported(f"--input needs a JSON object or @FILE ({exc})") from exc


def parser():
    result = argparse.ArgumentParser(
        prog="slop fuzz", allow_abbrev=False,
        description="Call functions on generated inputs and check their contracts. Finding nothing proves nothing.",
        epilog="Exit status: 0 if no failure was found, 1 after a failure, 2 if a function couldn't be tested.")
    result.add_argument("file", type=Path, metavar="FILE")
    result.add_argument("names", nargs="*", metavar="NAME",
                        help="a function, such as first or first[u8]. The default is every function with a contract")
    result.add_argument("--runs", type=whole(1, 10_000_000), default=1000, metavar="N",
                        help="inputs to try (default 1000). With 4,096 or fewer possible inputs, all of them run")
    result.add_argument("--seed", type=whole(0, 2**64 - 1), default=1, metavar="N",
                        help="the same seed gives the same inputs (default 1)")
    result.add_argument("--timeout", type=whole(1, 3_600_000), default=1000, metavar="MS",
                        help="limit for one input (default 1000)")
    result.add_argument("--input", default=NOTHING, metavar="JSON", help="run only this input of one function, or @FILE")
    result.add_argument("--root", type=Path, metavar="DIR")
    result.add_argument("--std-root", type=Path, metavar="DIR")
    result.add_argument("--json", action="store_true")
    return result


def main(arguments=None):
    options = parser().parse_args(arguments)
    compiler = Path(os.environ.get("SLOPC") or (win32.native("slopc") if os.name == "nt" else ROOT / "build/slopc"))
    reports, status = [], 0
    try:
        program = Program(compiler, ROOT, options.file, options.root, options.std_root)
        names = options.names or [name for name, decl in program.entry.functions.items() if decl.module is program.entry
                                  and name != "main" and any(p.kind in ("requires", "ensures") for p in decl.parts)]
        if not names:
            raise Unsupported(f"{options.file} has no function with a contract, so name one")
        if options.input is not NOTHING and len(names) != 1:
            raise Unsupported("--input needs the name of one function")
    except (NoCompiler, Rejected, Unsupported) as exc:
        names, status = [], 2
        reports.append({"status": "not_tested", "message": str(exc)})
        if not options.json:
            print(f"slop fuzz: {exc}", file=sys.stderr)
    for name in names:
        try:
            report, code = test(program, name, options)
        except (NoCompiler, Rejected, Unsupported) as exc:
            report, code = {"function": name, "status": "not_tested", "message": str(exc)}, 2
            say(options, f"{name}: NOT TESTED\n  {exc}")
        except BrokenPipeError:
            raise
        except Exception as exc:
            # Exit status 1 means that a failure was found, so never end with a traceback.
            traceback.print_exc()
            report, code = {"function": name, "status": "not_tested", "message": f"internal error: {exc!r}"}, 2
            say(options, f"{name}: NOT TESTED\n  internal error: {exc!r}")
        reports.append(report)
        # A failure outranks a function that couldn't be tested.
        status = code if code == 1 or status == 0 else status
    if options.json:
        print(json.dumps({"evidence": "tests", "proof": False, "functions": reports}))
    return status


if __name__ == "__main__":
    # A signal has to stop the program under test too, and remove the temporary files.
    for number in (signal.SIGTERM, signal.SIGBREAK if os.name == "nt" else signal.SIGHUP):
        signal.signal(number, lambda number, _: sys.exit(128 + number))
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except BrokenPipeError:
        # Whoever read the report has closed the pipe. Don't fail again while flushing it.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(2)
