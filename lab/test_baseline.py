"""A new version must keep the promises of an old one, with Z3 and without it."""

from functools import partial
import itertools
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import z3

from lab import baseline, bit_sets, certificates, contracts, focus_proof, test_verified as builds, verified
from lab.test_slice_contracts import unpack
from tools import certify


def example(name, *, main=True):
    text = (builds.EXAMPLES/f"{name}.slop").read_text()
    return text if main else text.split("\nfn main(")[0]+"\n"


def edited(text, *pairs):
    for old, new in pairs:
        if text.count(old) != 1:
            raise ValueError(f"expected {old} once")
        text = text.replace(old, new)
    return text


def clause(text, word="ensures"):
    """The first clause of an example, up to its body."""
    return text[text.index(word):text.index("\n=")]


def plain(value):
    """List the elements of each short slice in an example."""
    if not isinstance(value, dict):
        return value
    if value.keys() == {"len", "default", "items"}:
        return unpack(value, 128)
    return {k: plain(v) for k, v in value.items()}


def fresh(local):
    return certificates.Evidence(no_z3=True) if local else None


KEEP = "pub fn keep(n:u8)->u8 ensures out==n = n\n"
LESS = "pub fn keep(n:u8)->u8 ensures out<=n = n\n"
SIZE = """pub type Size = private {n:u8} where n<10
pub fn next(s:Size)->u8 ensures out==s.n+1 = s.n+1
"""
CAP = """fn high(n:u8)->Bool ensures out==(n>9) = n>9
fn cap(n:u8)->u8 ensures out==(if high(n) then 9 else n) = if high(n) then 9 else n
pub fn capped(n:u8)->u8 requires n<100 ensures out==cap(n) = cap(n)
"""
FIRST = """pub type Option[T] = None | Some(T)
pub fn first[T:Copy](in xs:[T])->Option[T]
  ensures out==(if xs.len==0 then None else Some(xs[0]))
= if xs.len==0 then None else Some(xs[0])
"""
SMALL = """pub fn small(in xs:[u16])->Bool ensures out==(xs.len>0)
= match first(xs) { Some(v) => true, None => false }
"""
LARGE = SMALL.replace("small", "large").replace("u16", "u32")
PAIR = "pub type Pair = {a:u8,b:u8}\npub fn low(p:Pair)->u8 ensures out==p.a = p.a\n"
SAY = """pub fn say(n:u8)->u8 !{io}
  ensures out==n
  ensures stdout==byte(n)
= {
  write_byte(n)
  n
}
"""
QUIET = "pub fn say(n:u8)->u8 !{io} ensures out==n = n\n"


class Versions(unittest.TestCase):
    searches = False, True  # With Z3, and with the local search.

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def write(self, side, source):
        """A version is its entry file, or several files with the entry first."""
        files = source if isinstance(source, dict) else {"app.slop": source}
        for name, text in files.items():
            path = self.work/side/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return self.work/side/next(iter(files))

    def command(self, path, root=None, target=None):
        text = path.read_text()
        name = "main" if "fn main(" in text else re.search(r"^(?:pub )?fn (\w+)", text, re.M)[1]
        return verified.command_for(builds.COMPILER, builds.ROOT, path, root, target=target, subject=name)

    def export(self, path, **where):
        command = self.command(path, **where)
        data = verified.native([*command, "--proof-unit" if "main" in command else "--proof-library"])
        del data["candidate_c"]
        return data

    def routes(self, new, old, *, rooted=False, target=None):
        """Build two versions for each route. Only the new one is ever verified. A comparison leaves both as they were."""
        units = [self.export(source if isinstance(source, Path) else self.write(side, source),
                             root=self.work/side if rooted else None, target=target)
                 for side, source in (("new", new), ("old", old))]
        for local in self.searches:
            programs = [contracts.Program(data, evidence=fresh(local)) for data in units]
            programs[0].verify(executable=units[0]["target"] == "main", library=units[0]["target"] != "main")
            yield local, programs
            for program in programs:
                self.assertEqual((program.quantified, program.logic, program.rules), program.usual)

    def keeps(self, new, old, *, names=None, **where):
        """Both routes accept the new version. Saved evidence leads to the same report."""
        reports = []
        for local, programs in self.routes(new, old, **where):
            evidence = fresh(local)
            report = baseline.compare(*programs, evidence=evidence, names=names)
            self.assertEqual("solver" in report, not local)
            if local:
                saved = certificates.Evidence(evidence.serialize())
                again = baseline.compare(*programs, evidence=saved, names=names)
                self.assertEqual(again["functions"], report["functions"])
                self.assertEqual(again["certificate"]["solver_queries"], 0)
            reports.append((report["functions"], report["added"], report["obligations"]))
        self.assertEqual(reports[0], reports[-1])
        return report

    def failure(self, programs, local, names=None):
        with self.assertRaises((contracts.Rejected, focus_proof.Failure)) as caught:
            baseline.compare(*programs, evidence=fresh(local), names=names)
        error = caught.exception
        info = error.diagnostic if isinstance(error, contracts.Rejected) else error.fields
        self.assertEqual((info["category"], info["baseline_file"]), ("proof", programs[1].paths[0]), info)
        self.assertTrue(focus_proof.explain(info))
        return info

    def breaks(self, new, old, code, goal=None, real=None, *, names=None, **where):
        """Both routes blame the same clause for the same reason.

        The function real gets the inputs and the outcome of each example. It repeats
        both contracts in Python, so an example that breaks no promise fails the test.
        """
        info = None
        # The new contract allows these outcomes, but its body may never reach them.
        kind = "contract" if code == "weaker_postcondition" else "input"
        for local, programs in self.routes(new, old, **where):
            with self.subTest(route="local" if local else "z3"):
                info = self.failure(programs, local, names)
                self.assertEqual((info["code"], info.get("goal")), (code, goal), info)
                self.assertEqual(info.get("witness", kind), kind, info)
                if real is not None:
                    text = Path(info["file"]).read_bytes()[info["start"]:info["end"]].decode()
                    self.assertEqual(text, goal)
                    seen = (SimpleNamespace(**plain(info.get(k, {}))) for k in ("inputs", "outcome"))
                    self.assertTrue(real(*seen), info)
        return info


class InterfaceTests(Versions):
    def test_identical_examples_keep_every_promise(self):
        for name in ("byte_total", "divide_or", "first_line", "flags", "pair_reader", "parallel_count", "scale",
                     "service", "split", "swap", "validated", "window"):
            with self.subTest(name=name):
                path = builds.EXAMPLES/f"{name}.slop"
                report = self.keeps(path, path)
                self.assertEqual((report["file"], report["baseline_file"]), (str(path), str(path)))
                public = re.findall(r"^pub fn (\w+)|^fn (main)\(", path.read_text(), re.M)
                self.assertEqual([(row["name"], "warning" in row) for row in report["functions"]],
                                 [("".join(row), False) for row in public])

    def test_report_lists_compared_and_added_functions(self):
        old = "fn helper(n:u8)->u8 ensures out==n = n\npub fn free(n:u8)->u8 = n\n"+KEEP
        new = KEEP+"pub fn helper(n:u8)->u8 ensures out==n = n\npub fn free(n:u8)->u8 ensures out<=n = n\n"
        report = self.keeps(new, old)
        file = str(self.work/"new/app.slop")
        self.assertEqual(report["functions"], [
            {"name": "free", "file": file, "obligations": 0, "warning": "no_postcondition"},
            {"name": "keep", "file": file, "obligations": 1}])
        self.assertEqual((report["added"], report["obligations"], report["usize_bits"]), (["helper"], 1, 64))
        report = self.keeps(new, old, names=["keep"])
        self.assertEqual(([row["name"] for row in report["functions"]], report["added"]), (["keep"], ["helper"]))

    def test_first_broken_promise_and_selected_names(self):
        old, new = KEEP.replace("keep", "late")+KEEP, LESS+LESS.replace("keep", "late")
        self.assertEqual(self.breaks(new, old, "weaker_postcondition", "ensures out==n")["function"], "late")
        info = self.breaks(new, old, "weaker_postcondition", "ensures out==n", names=["keep"])
        self.assertEqual((info["function"], info["line"]), ("keep", 2))
        old = KEEP+"fn helper(n:u8)->u8 ensures out==n = n\n"
        for names in (["helper"], ["keep", "missing"]):
            self.breaks(KEEP, old, "unknown_function", names=names)
        self.breaks(KEEP, old, "empty_baseline", names=[])
        self.breaks(KEEP, old.replace("pub ", ""), "empty_baseline")

    def test_parameters_bind_by_position(self):
        old = "pub fn minus(a b:u8)->u8 requires a>=b ensures out==a-b = a-b\n"
        self.keeps(old.replace("a b", "x y").replace("a>=b", "x>=y").replace("a-b", "x-y"), old)
        # The same text with swapped parameters accepts and returns other values.
        self.breaks(old.replace("a b", "b a"), old, "stronger_precondition", "requires a>=b",
                    lambda x, o: x.b > x.a)
        left = "pub fn left(a b:u8)->u8 ensures out==a = a\n"
        self.breaks(left.replace("a b", "b a"), left, "weaker_postcondition", "ensures out==a",
                    lambda x, o: o.out == x.b != x.a)

    def test_removed_functions(self):
        other = KEEP.replace("keep", "other")
        for new, message in ((other, "the new version has no keep"),
                             (other+KEEP.replace("pub ", ""), "keep is no longer public")):
            info = self.breaks(new, KEEP, "removed_function")
            self.assertEqual((info["message"], info["file"]), (message, str(self.work/"old/app.slop")))
        self.breaks(KEEP, KEEP+example("hello"), "removed_function")

    def test_signatures_and_effects(self):
        old = "pub fn f(n:u8,in s:[u8])->u8 !{} ensures out<=9 = 0\n"
        for change, message in ((("->u8", "->u16"), "the result type of f changed from u8 to u16"),
                                (("n:u8", "n:u16"), "parameter 1 of f changed from u8 to u16"),
                                (("in s:[u8]", "s:Bytes"), "parameter 2 of f changed from in [u8] to Bytes"),
                                ((",in s:[u8]", ""), "f takes 1 argument instead of 2"),
                                (("n:u8", "n k:u8"), "f takes 3 arguments instead of 2")):
            with self.subTest(message=message):
                info = self.breaks(edited(old, change), old, "changed_signature", "fn f(n:u8,in s:[u8])->u8")
                self.assertEqual((info["message"], info["file"]), (message, str(self.work/"new/app.slop")))
        state = old.replace("!{}", "!{state}")
        self.breaks(old, old.replace("->u8", "->u16"), "changed_signature", "fn f(n:u8,in s:[u8])->u16")
        self.breaks(old, state.replace("n:u8", "mut n:u8"), "changed_signature", "fn f(mut n:u8,in s:[u8])->u8")
        info = self.breaks(state, old, "added_effect")
        self.assertEqual((info["message"], info["effects_before"]), ("f can now use state", []))
        self.keeps(old, state)

    def test_types_keep_their_declaration(self):
        split = example("split", main=False)
        errors, first, layout = "ZeroDivisor | TooLarge", "ZeroDivisor => d==0", "{a:u8,b:u8}"
        for old, goal, *changes in (
                (split, f"type DivisionError = {errors}", (errors, "TooLarge | ZeroDivisor")),
                (split, f"type DivisionError = {errors}", (errors, errors+" | Other"),
                 (first, "Other => false, "+first)),
                (split, f"type DivisionError = {errors}", (errors, "ZeroDivisor(u8) | TooLarge"),
                 (first, "ZeroDivisor(z) => d==0"), ("Err(ZeroDivisor)", "Err(ZeroDivisor(1))")),
                (PAIR, f"type Pair = {layout}", (layout, "{b:u8,a:u8}")),
                (PAIR, f"type Pair = {layout}", (layout, "{a:u8,c:u8}")),
                (PAIR, f"type Pair = {layout}", (layout, "{a:u8,b:u16}"))):
            info = self.breaks(edited(old, *changes), old, "changed_type", goal)
            self.assertRegex(info["message"], r"^the declaration of \w+ no longer matches the baseline$")
        closed = PAIR.replace(layout, "private "+layout)
        info = self.breaks(closed, PAIR, "changed_type", f"type Pair = {layout}")
        self.assertEqual(info["message"], "only its own module can construct Pair now")
        self.keeps(PAIR, closed)

    def test_types_are_not_interchangeable(self):
        # Equal layouts do not make two names mean the same type.
        self.breaks(PAIR.replace("Pair", "Twin"), PAIR, "changed_signature", "fn low(p:Pair)->u8")
        twins = PAIR+"pub type Twin = {a:u8,b:u8}\npub fn same(p:Pair,q:Pair)->Bool ensures out==true = true\n"
        self.breaks(twins, twins.replace("q:Pair", "q:Twin"), "changed_signature", "fn same(p:Pair,q:Twin)->Bool")
        none = "pub type Option[T] = None | Some(T)\npub fn none(n:u8)->Option[u8] ensures out==None = None\n"
        fail = "pub fn fail(n:u8)->Result[u8,u8] ensures match out { Ok(v) => false, Err(e) => e==n } = Err(n)\n"
        info = self.breaks(none.replace("Option[u8]", "Option[u16]"), none, "changed_signature",
                           "fn none(n:u8)->Option[u8]")
        self.assertEqual(info["message"], "the result type of none changed from Option[u8] to Option[u16]")
        self.breaks(fail.replace("[u8,u8]", "[u16,u8]"), fail, "changed_signature", "fn fail(n:u8)->Result[u8,u8]")

    def test_functions_that_cannot_be_compared(self):
        steps = example("steps")
        info = self.breaks(steps, steps, "unsupported_proof")
        self.assertEqual((info["function"], info["message"]),
                         ("apply", "cannot compare stored functions with a baseline yet"))
        self.keeps(steps, steps, names=["up", "bounce", "main"])
        number = "pub fn apply(step n:u8)->u8 ensures out==n = n\n"
        info = self.breaks(number, steps, "changed_signature", "fn apply(step:Step,n:u8)->u8", names=["apply"])
        self.assertEqual(info["message"], "parameter 1 of apply changed from Step to u8")
        # The compiler refuses to export a program with an unseen function.
        path = self.write("old", KEEP+"pub fn same[T:Copy](x:T)->T ensures out==x = x\n")
        with self.assertRaisesRegex(focus_proof.Failure, "needs a concrete call"):
            self.export(path)
        path.write_text(KEEP+"fn main()->usize ensures out==0 = 0\n")
        found = baseline.interface(contracts.Program(self.export(path)))
        self.assertEqual([f.name for f in found], ["keep", "main"])

    def test_generic_functions_compare_each_instance(self):
        head = "[T:Copy](in xs:[T])->Option[T]"
        report = self.keeps(edited(FIRST, (head, head.replace("T", "E")))+SMALL+LARGE, FIRST+SMALL+LARGE)
        self.assertEqual({row["name"]: row.get("type_arguments") for row in report["functions"]},
                         {"first[u16]": {"E": "u16"}, "first[u32]": {"E": "u32"}, "small": None, "large": None})
        promise = clause(FIRST)
        weak = edited(FIRST, (promise, "ensures match out { None => xs.len==0, Some(v) => xs.len>0 }"))
        self.breaks(weak+LARGE, FIRST+LARGE, "weaker_postcondition", promise,
                    lambda x, o: x.xs and o.out["Some"] != x.xs[0])
        info = self.breaks(FIRST+SMALL, FIRST+LARGE+SMALL, "missing_instance")
        self.assertIn("never uses first[u32]", info["message"])
        self.assertEqual(self.keeps(FIRST+LARGE+SMALL+KEEP, KEEP)["added"], ["first", "large", "small"])
        fixed = edited(FIRST, (head, "(in xs:[u16])->Option[u16]"))
        for new, old, message in ((fixed, FIRST, "first takes 0 type arguments instead of 1"),
                                  (FIRST, fixed, "first takes 1 type argument instead of 0")):
            info = self.breaks(new+SMALL, old+SMALL, "changed_signature", clause(old, "fn first").split("\n")[0])
            self.assertEqual(info["message"], message)
        size = """pub fn size[T](in xs:[T])->usize ensures out==xs.len = xs.len
pub fn both(in xs:[u16])->usize ensures out==xs.len = size(xs)
"""
        copied = size.replace("[T](", "[ // Not [Buffer], for example.\n E : Copy ] (").replace("[T])", "[E])")
        self.keeps(size, copied)
        info = self.breaks(copied, size, "changed_signature", "fn size[T](in xs:[T])->usize")
        self.assertEqual((info["message"], info["line"]), ("size now accepts fewer types", 1))
        # A carriage return ends a comment too, so this bound counts.
        hidden = size.replace("[T](", "[T // Any type.\r:Copy\n](")
        info = self.breaks(hidden, size, "changed_signature", "fn size[T](in xs:[T])->usize")
        self.assertEqual(info["message"], "size now accepts fewer types")
        self.keeps(copied, hidden)


class PromiseTests(Versions):
    def test_contract_may_accept_more_and_promise_more(self):
        old = "pub fn f(n:u8)->u8 requires 3<n<9 ensures out<=n = 0\n"
        for new in ("requires n>3 requires n<100 ensures out==n = n", "ensures out<=n ensures out>=n = n",
                    # Any outcome will do for an input the old version did not accept.
                    "ensures out==(if n<9 then n else 200) = if n<9 then n else 200"):
            self.keeps(f"pub fn f(n:u8)->u8 {new}\n", old)

    def test_weaker_results_in_real_programs(self):
        total = example("byte_total")
        self.breaks(edited(total, ("ensures out<=255*xs.len", "ensures out<=256*xs.len")), total,
                    "weaker_postcondition", "ensures out<=255*xs.len",
                    lambda x, o: 255*len(x.xs) < o.out <= 256*len(x.xs))
        find = example("newline", main=False)
        for change, real in (
                (("\n           && all(0,out,|j| src[j]!=needle))\n=", ")\n="),
                 lambda x, o: x.needle in x.src[:o.out] and (x.src+[x.needle])[o.out] == x.needle),
                (("(out==src.len || src[out]==needle)", "out<=src.len"),
                 lambda x, o: x.needle not in x.src[:o.out] and o.out < len(x.src) and x.src[o.out] != x.needle)):
            self.breaks(edited(find, change), find, "weaker_postcondition", clause(find), real)
        got = example("lookup")
        self.breaks(edited(got, ("&& e == i", "&& e <= i")), got, "weaker_postcondition", clause(got),
                    lambda x, o: len(x.xs) <= x.i > o.out["Err"])

    def test_dropped_clause(self):
        line = example("first_line", main=False).replace("fn first", "pub fn first")
        last = 'ensures out.len==src.len || (out.len<src.len && contains("\\r\\n",src[out.len]))'
        self.breaks(edited(line, (f"  {last}\n", "")), line, "weaker_postcondition", last, lambda x, o: (
            o.out == x.src[:len(o.out)] != x.src and x.src[len(o.out)] not in b"\r\n" and not {10, 13} & {*o.out}))

    def test_final_values_of_exclusive_parameters(self):
        pay = example("accounts")
        promise = "ensures src == old(src)-n && dst == old(dst)+n"
        self.breaks(edited(pay, (promise, "ensures src+dst == old(src)+old(dst)")), pay, "weaker_postcondition",
                    promise, lambda x, o: o.src+o.dst == x.src+x.dst and x.n <= x.src != o.src+x.n)
        swap = example("swap", main=False)
        weak = edited(swap, ("ensures right==old(left)", "ensures right<=old(left)"))
        self.breaks(weak, swap, "weaker_postcondition", "ensures right==old(left)",
                    lambda x, o: o.left == x.right and o.right < x.left)
        both = "ensures left==old(right) && right==old(left)"
        self.keeps(swap.replace("ensures left==old(right)\n  ensures right==old(left)", both), swap)

    def test_stronger_requires_in_real_programs(self):
        pay = example("accounts")
        self.breaks(edited(pay, ("n <= src &&", "n < src &&")), pay, "stronger_precondition",
                    "requires n < src && dst+n <= u32.max", lambda x, o: x.n == x.src and x.dst+x.n < 2**32)
        total = example("byte_total", main=False)
        info = self.breaks(edited(total, ("requires xs.len<=16777216", "requires xs.len<=65536")), total,
                           "stronger_precondition", "requires xs.len<=65536")
        self.assertTrue(65536 < info["inputs"]["xs"]["len"] <= 16777216)
        self.assertEqual(info["file"], str(self.work/"new/app.slop"))
        self.breaks(KEEP.replace("ensures", "requires n!=77 ensures"), KEEP, "stronger_precondition",
                    "requires n!=77", lambda x, o: x.n == 77)

    def test_solver_examples_use_small_numbers(self):
        # Without a second look, one shows the two largest inputs and the other a result of 8.
        area = example("area", main=False)
        pick = "pub fn pick(n k:u32)->u64 ensures out==n = 0\n"
        for new, old in (edited(area, ("out==w*h", "out<=w*h")), area), (edited(pick, ("==n", "!=7")), pick):
            _, programs = next(self.routes(new, old))
            info = self.failure(programs, False)
            self.assertLessEqual(max(*info["inputs"].values(), *info["outcome"].values()), 1)

    def test_the_example_says_whether_the_new_body_changed(self):
        more = KEEP.replace("==n", ">=n")
        for body, status in (("n", "not_reproduced"), ("if n<200 then 200 else n", "reproduced")):
            info = self.breaks(more.replace("= n\n", f"= {body}\n"), KEEP, "weaker_postcondition",
                               "ensures out==n", lambda x, o: 200 > o.out > x.n)
            n = info["inputs"]["n"]
            self.assertEqual(info["replay"], {"status": status, "computed": {"out": n if body == "n" else 200}})
            text = focus_proof.explain(info)
            self.assertIn("does not promise it" if body == "n" else "The baseline rules that out too", text)

    def test_output_streams(self):
        info = self.breaks(SAY, QUIET, "weaker_postcondition", 'stdout==""')
        self.assertEqual((info["stream"], info["function"], plain(info["outcome"])["stdout"]),
                         ("stdout", "say", [info["inputs"]["n"]]))
        silent = QUIET.replace("ensures", 'ensures stdout=="" ensures')
        self.breaks(SAY, silent, "weaker_postcondition", 'ensures stdout==""', lambda x, o: o.stdout == [x.n])
        self.keeps(silent, QUIET)
        pure = edited(QUIET, (" !{io}", ""))
        self.keeps(pure, silent)
        self.breaks(pure, SAY, "weaker_postcondition", "ensures stdout==byte(n)",
                    lambda x, o: o.stdout == [] and o.out == x.n)
        never = edited(SAY, ("stdout==byte(n)", "stdout.len==0"), ("write_byte(n)", "if n<n { write_byte(n) }"))
        self.keeps(never, QUIET)
        hello = example("hello")
        say = '= {\n  print_line("Hello from Slop!")\n  err_line("no")\n}'
        loud = edited(hello, ('= print_line("Hello from Slop!")', f'  ensures stderr=="no\\n"\n{say}'))
        self.assertEqual(self.breaks(loud, hello, "weaker_postcondition", 'stderr==""')["stream"], "stderr")
        info = self.breaks(edited(hello, ('stdout=="Hello from Slop!\\n"', "stdout.len==17")), hello,
                           "weaker_postcondition", 'ensures stdout=="Hello from Slop!\\n"')
        self.assertEqual(info["outcome"]["stdout"]["len"], 17)
        # Without this check the byte would replace the parameter in the clause.
        hidden = "pub fn say(stdout:u8)->u8 !{io} ensures out==stdout = {\n  write_byte(stdout)\n  stdout\n}\n"
        self.breaks(SAY, hidden, "stream_shadow")
        named = pure.replace("n:", "stdout:").replace("==n = n", "==stdout = stdout")
        self.keeps(named, pure)
        self.keeps(pure, named)

    def test_a_contract_allows_output_that_its_body_never_writes(self):
        # Compare every pair of these claims about one stream, with every text that each body can choose.
        claims = {"true": [""], 'STREAM==""': [""], 'STREAM=="x"': ["x"], '(STREAM=="" || STREAM=="x")': ["", "x"]}
        cases, texts = [], ["", ""]
        for stream, writer in (("stdout", "print_bytes"), ("stderr", "err_bytes")):
            choices = [(claim.replace("STREAM", stream), allowed, text) for claim, allowed in claims.items() for text in allowed]
            for now, then in itertools.product(choices, repeat=2):
                name = f"say{len(cases)}"
                cases.append((name, stream, now, then))
                for side, (claim, _, text) in enumerate((now, then)):
                    body = f'{{\n  {writer}("{text}")\n  n\n}}' if text else "n"
                    # Slop cannot prove an effect that nothing describes. The baseline is never proved.
                    effects = "io" if side or claim != "true" else ""
                    output = "" if claim == "true" else f" && {claim}"
                    texts[side] += f"pub fn {name}(n:u8)->u8 !{{{effects}}} ensures out==n{output} = {body}\n"
        for local, programs in self.routes(*texts):
            for name, stream, (claim, allowed, text), (prior, promised, _) in cases:
                with self.subTest(local=local, stream=stream, new=claim, text=text, old=prior):
                    if {*allowed} <= {*promised}:
                        baseline.compare(*programs, evidence=fresh(local), names=[name])
                        continue
                    info = self.failure(programs, local, [name])
                    self.assertEqual((info["code"], info.get("stream")),
                                     ("weaker_postcondition", stream if prior == "true" else None))
                    seen = bytes(plain(info["outcome"])[stream]).decode()
                    self.assertTrue(seen in allowed and seen not in promised, info)
                    self.assertEqual(info["replay"]["status"], "not_reproduced" if text in promised else "reproduced")

    def test_an_old_contract_that_allows_every_result(self):
        # An ordinary proof refuses these clauses, but nobody proved the old version.
        new = "pub fn f(n:u8)->u8 ensures out==0 = 0"
        for clause, warning in (("ensures n<=255", "no_postcondition"),
                                ("requires n<9 ensures n<10", "no_postcondition"),
                                ("ensures out<=255 ensures n>=0", "no_postcondition"),
                                ("ensures n>3 ==> out<255", None)):
            with self.subTest(clause=clause):
                row, = self.keeps(new, f"pub fn f(n:u8)->u8 {clause} = n")["functions"]
                self.assertEqual(row.get("warning"), warning)
        lemma = "pub fn half(n:u8)->Unit !{} ensures n/2<=n = ()"
        row, = self.keeps(lemma, lemma)["functions"]
        self.assertNotIn("warning", row)

    def test_output_that_the_baseline_never_described(self):
        # Printing another byte or nothing breaks no promise here. The report must not hide that.
        nine = edited(SAY, ("stdout==byte(n)", "stdout==byte(9)"), ("write_byte(n)", "write_byte(9)"))
        for new in (nine, edited(QUIET, (" !{io}", ""))):
            row, = self.keeps(new, edited(SAY, ("  ensures stdout==byte(n)\n", "")))["functions"]
            self.assertEqual((row["warning"], row["streams"]), ("missing_output_contract", ["stdout"]))
        both = edited(SAY, ("ensures out==n", 'ensures out==n\n  ensures stderr=="no"'),
                      ("write_byte(n)", 'write_byte(n)\n  err_bytes("no")'))
        row, = self.keeps(both, edited(both, ('  ensures stderr=="no"\n', "")))["functions"]
        self.assertEqual(row["streams"], ["stderr"])
        self.assertNotIn("warning", self.keeps(both, both)["functions"][0])

    def test_record_invariants(self):
        info = self.breaks(edited(SIZE, ("n<10", "n<20")), SIZE, "weaker_invariant", "where n<10",
                           lambda x, o: 10 <= x.n < 20)
        self.assertEqual(info["message"], "Size now allows a value the baseline ruled out")
        free = edited(SIZE, (" where n<10", ""), ("ensures", "requires s.n<9 ensures"))
        self.breaks(free, SIZE, "weaker_invariant", "where n<10", lambda x, o: x.n >= 10)
        both = SIZE+"pub fn same(s:Size)->u8 ensures out==s.n = s.n\n"
        report = self.keeps(edited(both, ("n<10", "0<n<5")), both)
        # The first function that takes a Size also answers for its invariant.
        self.assertEqual([row["obligations"] for row in report["functions"]], [2, 1])
        # Values that the new version never makes need no promise.
        old = edited(SIZE, ("n<10", "n<20"), ("ensures", "requires s.n<9 ensures"))
        self.keeps(edited(SIZE, ("n<10", "n<9")), old)
        # The baseline did accept some values here, so the error cannot call its contract empty.
        info = self.breaks(SIZE, edited(old, ("s.n<9", "s.n>9")), "empty_domain")
        self.assertIn("no input of the new version meets", info["message"])
        status = example("status")
        wide = edited(status.replace("100 <= code < 600", "100 <= code < 700"),
                      ("code<600 then", "code<700 then"), ("code >= 600)", "code >= 700)"),
                      ("= status.code>=500", "= status.code>=500 && status.code<600"))
        self.breaks(wide, status, "weaker_invariant", "where 100 <= code < 600", lambda x, o: 600 <= x.code < 700)

    def test_nested_record_invariants(self):
        old = """pub type Inner = private {n:u8} where n<100
pub type Outer = private {x:Inner,m:u8} where m>=x.n
pub fn gap(o:Outer)->u8 ensures out==o.m-o.x.n = o.m-o.x.n
"""
        self.keeps(edited(old, ("m>=x.n", "m>x.n")), old)
        self.breaks(edited(old, ("n<100", "n<=100")), old, "weaker_invariant", "where n<100",
                    lambda x, o: x.n == 100)
        weak = edited(old, ("m>=x.n", "m+1>=x.n"), ("ensures", "requires o.m>=o.x.n ensures"))
        self.breaks(weak, old, "weaker_invariant", "where m>=x.n", lambda x, o: x.m+1 == x.x["n"] < 100)

    def test_unchanged_clause_with_a_changed_definition(self):
        self.breaks(CAP, CAP.replace("9", "8"), "weaker_postcondition", "ensures out==cap(n)",
                    lambda x, o: o.out == min(x.n, 9) != min(x.n, 8))
        self.keeps(CAP, CAP.replace("out==(if high(n) then 9 else n)", "(if n<9 then n else 9)==out"))
        fits = """fn fits(n:u8)->Bool ensures out==(n<9) = n<9
pub fn f(n:u8)->u8 requires fits(n) ensures out==n = n
"""
        self.breaks(fits, fits.replace("n<9", "n<10"), "stronger_precondition", "requires fits(n)",
                    lambda x, o: x.n == 9)
        self.keeps(fits.replace("n<9", "n<10"), fits)

    def test_old_bodies_are_never_checked(self):
        old = """fn loose(n:u8)->u8 ensures out<=n = n+1
fn cap(n:u8)->u8 ensures out==(if n>9 then 9 else n) = {
  prove loose(n)==0
  n+1
}
pub fn capped(n:u8)->u8 requires n<100 ensures out==cap(n) = capped(n)
"""
        self.keeps(CAP, old)
        self.breaks(CAP.replace("9", "8"), old, "weaker_postcondition", "ensures out==cap(n)",
                    lambda x, o: o.out == min(x.n, 8) != min(x.n, 9))
        for local, programs in self.routes(CAP, old):
            with patch.object(contracts.Check, "verify", side_effect=AssertionError):
                baseline.compare(*programs, evidence=fresh(local))
            with self.assertRaisesRegex(contracts.Rejected, "a proof call needs an ensures clause"):
                programs[1].verify(library=True)
        # Nor does the old code need a proof rule for everything it calls.
        copies = """fn work(c i:usize)->Bytes = "x"
fn spread()->Bool = run_copies(2,buffer(),words(0),0,work)
"""
        self.keeps(CAP, copies+old)

    def test_old_contracts_must_make_sense(self):
        new = "pub fn head(s:Bytes)->u8 requires s.len>0 ensures out==s[0] = s[0]\n"
        for code, clauses, blamed in (
                ("contract_bounds", "requires s.len<9 ensures out==s[0]", "s[0]"),
                ("contract_bounds", "requires s[0]>0 ensures out==0", "s[0]"),
                ("zero_divisor", "ensures out==1/s.len", "s.len"),
                ("unsupported_proof", "requires count_byte(s,9)==0 ensures out==0", "requires count_byte(s,9)==0"),
                ("empty_domain", "requires s.len>9 requires s.len<3 ensures out==0", "requires s.len>9")):
            old = f"pub fn head(s:Bytes)->u8 {clauses} = 0\n"
            info = self.breaks(new, old, code)
            self.assertEqual(info["file"], str(self.work/"old/app.slop"))
            self.assertEqual(old[info["start"]:info["end"]], blamed)
        # A definition is only as good as its own contract.
        old = "fn at(s:Bytes)->u8 requires s.len>0 ensures out==s[0] = 0\n"+new.replace("out==s[0]", "out==at(s)")
        self.keeps(new, old)
        guard = "requires s.len>0 ensures out==s[0]"
        self.breaks(new, edited(old, (guard, "ensures out==s[0]")), "contract_bounds")
        self.breaks(new, edited(old, (guard, guard.replace(">0", ">1"))), "precondition", "requires s.len>1")
        # A type without values must not make every other promise hold.
        never = "type Never = private {n:u8} where n<3 && n>5\nfn use_it(x:Never)->u8 ensures out==0 = 0\n"
        self.breaks(LESS, never+KEEP, "empty_invariant")

    def test_clauses_with_different_kinds_of_arithmetic(self):
        # Each version alone would pick a narrower solver than the comparison needs.
        first = "pub fn first(in xs:[u16])->u16 requires xs.len>0 ensures out==xs[0] = xs[0]\n"
        low = first.replace("ensures out==xs[0]", "&& all(0,xs.len,|i| xs[i]<10) ensures out<10")
        self.keeps(first, low)
        self.breaks(first, low.replace("out<10", "out<9"), "weaker_postcondition", "ensures out<9",
                    lambda x, o: x.xs[0] == o.out == 9 == max(x.xs))
        area = "pub fn area(w h:u8)->u16 requires w<9 && h<9 ensures out==0 = 0\n"
        product = area.replace("out==0", "out<=w*h")
        self.keeps(area, product)
        self.breaks(area.replace("out==0 = 0", "out==1 = 1"), product, "weaker_postcondition", "ensures out<=w*h",
                    lambda x, o: o.out == 1 > x.w*x.h)

    def test_clauses_about_the_bits_of_a_word(self):
        self.searches = False,  # Without Z3, a comparison keeps to the ordinary rules.
        marks = """pub fn commas(s:Bytes,at:usize)->u64 !{}
  requires at<=s.len && s.len<=100
  ensures all(0,64,|k| (out>>k & 1 != 0) == (at+k<s.len && s[at+k]==44))
= mark_byte(s,at,44)
"""
        most = edited(marks, ("all(0,64,", "all(0,63,"))
        self.keeps(marks, marks)
        self.keeps(marks, most)

        def last(given, outcome):
            return outcome.out ^ 1 << 63 == sum(1 << k for k, c in enumerate(given.s[given.at:given.at+64]) if c == 44)
        self.breaks(most, marks, "weaker_postcondition", clause(marks), last)
        # Two ways to say the same, without a quantifier or only in one of the versions.
        put = """pub fn put(x:u64,n:usize)->u64 !{}
  requires n<64
  ensures out==x|(1<<n)
= x|1<<n
"""
        for other in ("out==(1<<n)|x", "all(0,64,|k| (out>>k & 1) == (if k==n then 1 else x>>k & 1))",
                      "out>>n & 1==1 && all(0,64,|k| k==n || (out>>k & 1)==(x>>k & 1))"):
            with self.subTest(other=other):
                self.keeps(put, edited(put, ("out==x|(1<<n)", other)))
                self.keeps(edited(put, ("out==x|(1<<n)", other)), put)
        some = edited(put, ("out==x|(1<<n)", "out>>n & 1==1"))
        self.keeps(put, some)
        self.breaks(some, put, "weaker_postcondition", clause(put),
                    lambda x, o: o.out >> x.n & 1 and o.out != x.x | 1 << x.n)
        self.breaks(edited(put, ("n<64", "n<64 && x>>n & 1==0")), put, "stronger_precondition",
                    "requires n<64 && x>>n & 1==0", lambda x, o: x.x >> x.n & 1)
        self.keeps(put, edited(put, ("n<64", "n<64 && x>>n & 1==0")))
        # Only the old contract asks for a bit by its number.
        both = "pub fn both(x y:u64)->u64 !{}\n  ensures out&x==x && out&y==y\n= x|y\n"
        each = edited(both, ("out&x==x && out&y==y", "all(0,64,|k| (x|y)>>k & 1==0 || out>>k & 1==1)"))
        self.keeps(both, each)
        self.keeps(each, both)
        # The bit that is on says that the clause reads inside of the text.
        read = """pub fn pick(s:Bytes,x:u64,n:usize)->u8 !{}
  requires s.len==1 && n<64 && x|(1<<n)==x
  ensures out==s[1-usize(x>>n & 1)]
= s[0]
"""
        self.keeps(read, read)
        # This clause always holds, so it promises nothing.
        always = edited(put, ("out==x|(1<<n)", "(out|(1<<n))>>n & 1==1"))
        self.assertEqual(self.keeps(put, always)["functions"][0].get("warning"), "no_postcondition")

    def test_record_rules_about_the_bits_of_a_word(self):
        self.searches = False,
        # A rule can sit in a record inside the one that a function returns.
        bits = """pub type Bits = private {word:u64,n:usize} where n<=64 && (n==64 || word>>n==0)
pub type Pair = {left:Bits,right:usize}
pub fn none()->Pair !{} ensures out.left.n==0 = Pair(Bits(0,0),1)
"""
        rule = "n==64 || word>>n==0"
        same = edited(bits, (rule, "all(n,64,|k| word>>k & 1 == 0)"))
        self.keeps(bits, same)
        self.keeps(same, bits)
        self.keeps(bits, edited(bits, (rule, "n==64 || word>>n<=1")))
        self.breaks(edited(bits, (rule, "n==64 || word>>n<=1")), bits, "weaker_invariant", f"where n<=64 && ({rule})")
        # The rule says what a contract may read here.
        top = edited(bits, ("out.left.n==0 =", "out.left.n==0 && out.left.word>>0==0 ="))
        self.keeps(bits, top)
        # Only the old rule asks for a bit by its number, and only these rules can find a value for the last one.
        apart = bits.replace("n:usize", "n:u64").replace("where n<=64 && ("+rule+")", "where word&n==0")
        self.keeps(apart, apart.replace("word&n==0", "all(0,64,|k| word>>k & 1==0 || n>>k & 1==0)"))
        only = edited(bits, ("n<=64 && ("+rule+")", "n<64 && all(0,64,|k| word>>k & 1 == (if k==n then 1 else 0))"), ("Bits(0,0)", "Bits(1,0)"))
        self.keeps(only, only)
        never = edited(bits, (rule, "n<64 && word|(1<<n)==word && word>>n & 1==0"))
        with self.assertRaises(contracts.Rejected) as caught:
            contracts.Program(self.export(self.write("new", never))).check_invariants()
        self.assertEqual(caught.exception.diagnostic["code"], "empty_invariant")

    def test_a_helper_and_a_bit_in_one_clause(self):
        # Both clauses use the helper. No evidence of its own may get lost, whatever rules decide about the bit.
        shared = """fn at(s:Bytes,k:usize)->u8 !{}
  requires k<s.len
  ensures out==s[k]
= s[k]
pub fn f(s:Bytes,x:u64,n:usize)->u8 !{}
  requires n<8 && x<4 && s.len==8 && x>>n & 1==1
  ensures out==at(s,n)
= s[n]
"""
        self.keeps(shared, edited(shared, ("out==at(s,n)", "out==(if s[usize(x)]==0 then at(s,n) else at(s,n))")))
        self.breaks(edited(shared, ("out==at(s,n)", "out<=at(s,n)")), shared, "weaker_postcondition", "ensures out==at(s,n)",
                    lambda x, o: o.out < x.s[x.n])

    def test_which_rules_a_question_gets(self):
        source = """pub type Option[T] = None | Some(T)
pub type Bits = private {word:u64,n:usize} where n<=64 && (n==64 || word>>n==0)
pub type Pair = {left:Bits,right:usize}
pub type Held = Empty | Full(Pair)
fn bit(x:u64,n:usize)->Bool !{}
  requires n<64
  ensures out==(x>>n & 1==1)
= x>>n & 1==1
pub fn uses(x:u64)->Bool !{} ensures out==bit(x,3) = bit(x,3)
pub fn holds(x:Pair)->usize !{} ensures out==x.right = x.right
pub fn body(x:u64,n:usize)->u64 !{} requires n<64 ensures out<=1 = x>>n & 1
pub fn plain(x:usize)->usize !{} ensures out==x = x
pub fn given(x:u64,n:usize)->usize !{} requires n<64 && x>>n & 1==1 ensures out==n = n
pub fn chain(x:u64)->Bool !{} ensures out==uses(x) = uses(x)
pub fn union(x:Held)->Bool !{} ensures out = true
pub fn option(x:Option[Bits])->Bool !{} ensures out = true
"""
        one, two = (contracts.Program(self.export(self.write(side, source))) for side in ("new", "old"))
        named = {fn.name: fn for fn in (*one.functions.values(), *one.layouts.values())}
        wanted = {name for name, item in named.items() if bit_sets.wanted(one, item, body=False)}
        self.assertEqual(wanted, {"Bits", "Pair", "bit", "uses", "holds", "given", "chain", "union", "option"})
        self.assertTrue(bit_sets.wanted(one, named["body"]))
        # What a function computes is about plain numbers, even if a question about bits needs it.
        proved = contracts.Program(self.export(self.write("new", source)))
        proved.verify(library=True)
        body = next(fn for fn in proved.functions.values() if fn.name == "body")
        self.assertIsNone(proved.bodies[body.symbol])
        computed = contracts.decide(partial(proved.equation, body), (proved, next(iter(proved.layouts.values()))))
        self.assertTrue(all(map(proved.ops.is_const, computed.inputs.values())), computed.inputs)

        def state():
            return [(program.quantified, program.logic, program.rules) for program in (one, two)]
        before, seen = state(), []

        def ask(answer=None, code="unknown"):
            seen.append([rules for _, _, rules in state()])
            self.assertTrue(all(quantified and logic == "AUFLIA" for quantified, logic, rules in state() if rules))
            with patch.object(contracts.Program, "prove", lambda program, fn: seen.append(state()[0])):
                one.bodies.pop(named["plain"].symbol, None)
                with self.assertRaises(KeyError):  # This proof stores no result.
                    one.equation(named["plain"])
            if (len(seen)+1)//2 != answer:
                one.reject(named["bit"], named["bit"].node, code, f"attempt {len(seen)}")
            return "decided"
        both = (one, named["bit"]), (two, two.functions[named["bit"].symbol])
        order = [[rules]*2 for rules in (bit_sets.Sets, None, bit_sets.Spelled)]
        with self.assertRaisesRegex(contracts.Rejected, "attempt 2"):  # The first doubt is the one to report.
            contracts.decide(ask, *both)
        self.assertEqual((seen[::2], seen[1::2], state()), (order, before[:1]*3, before))  # equation() has its own rules.
        for answer in (1, 2, 3):
            seen.clear()
            self.assertEqual(contracts.decide(partial(ask, answer), *both), "decided")
            self.assertEqual((seen[::2], state()), (order[:answer], before))
        for subjects, code in ((both, "weaker_postcondition"), (((one, named["plain"]),), "unknown")):
            seen.clear()
            with self.assertRaises(contracts.Rejected):
                contracts.decide(partial(ask, code=code), *subjects)
            self.assertEqual((len(seen), state()), (2, before))
        seen.clear()

        def fail():
            seen.append(one.rules)
            if len(seen) != 2:
                raise focus_proof.Failure("solver_unknown", "no line")
            one.reject(named["bit"], named["bit"].node, "unknown", "a line")
        with self.assertRaisesRegex(contracts.Rejected, "a line"):  # The other kind of error does not name one.
            contracts.decide(fail, *both)
        self.assertEqual((seen, state()), ([bit_sets.Sets, None, bit_sets.Spelled], before))
        one.evidence = fresh(True)
        seen.clear()
        with self.assertRaises(contracts.Rejected):
            contracts.decide(ask, *both)
        self.assertEqual(seen[::2], [[None, None]])
        product = contracts.Program(self.export(self.write("new", source+"""pub fn area(a b:usize)->usize !{}
  requires a<=9 && b<=9
  ensures out==a*b
= a*b
""")))
        bit = next(fn for fn in product.functions.values() if fn.name == "bit")
        self.assertEqual(contracts.decide(lambda: product.logic, (product, bit)), "AUFNIA")

    def test_byte_slices_and_vectors(self):
        low = """pub fn low(in xs:[u8])->Bool ensures out==all(0,xs.len,|i| xs[i]<9) = {
  for i in 0..xs.len invariant all(0,i,|j| xs[j]<9) { if xs[i]>=9 { return false } }
  true
}
"""
        self.keeps(low, low.replace("out==all(0,xs.len,|i| xs[i]<9)", "(out ==> all(0,xs.len,|k| xs[k]<20))"))
        self.breaks(low, low.replace("<9", "<8"), "weaker_postcondition", "ensures out==all(0,xs.len,|i| xs[i]<8)",
                    lambda x, o: o.out and max(x.xs) == 8)
        down = example("countdown", main=False).replace("fn ", "pub fn ")
        self.keeps(down.replace("xs", "ys"), down)
        append = down.split("\npub fn countdown")[0]
        weak = edited(append, (" &&\n          all(0,old(xs.len),|j| xs[j]==old(xs[j]))", ""))
        self.breaks(weak, append, "weaker_postcondition", clause(append), lambda x, o: (
            len(o.xs) == len(x.xs)+1 and o.xs[-1] == x.n and o.xs[:-1] != x.xs))
        self.breaks(down.replace("out[j]==n-j", "out[j]<=n-j"), down, "weaker_postcondition",
                    "ensures out.len==n && all(0,out.len,|j| out[j]==n-j)", lambda x, o: (
                        len(o.out) == x.n and all(v <= x.n-j for j, v in enumerate(o.out)) and o.out[0] < x.n))

    def test_byte_counts_come_from_actual_bytes(self):
        count = example("parallel_count").split("\nfn lines")[0]+"\n"
        count = edited(count, ("fn count(", "pub fn count("), ("ensures", "requires part.len>2\n  ensures"))
        weak = edited(count, ("ensures out==count_byte(part,needle)", "ensures out<=count_byte(part,needle)"))
        self.breaks(weak, count, "weaker_postcondition", "ensures out==count_byte(part,needle)",
                    lambda x, o: o.out < x.part.count(x.needle) and len(x.part) > 2)
        # The proof rules cannot connect these two claims. That does not refute them.
        zero = "pub fn hits(in xs:[u8])->usize requires all(0,xs.len,|i| xs[i]!=9) ensures out==0 = 0\n"
        self.breaks(zero, zero.replace("out==0", "out==count_byte(xs,9)"), "unknown")


class ModuleTests(Versions):
    PICK = """
pub fn pick(o:Option[Pair],k:Kind)->Result[Pair,Kind]
  ensures match out { Ok(p) => o==Some(p), Err(e) => o==None && e==k }
= match o { None => Err(k), Some(p) => Ok(p) }
"""

    def project(self, order, *changes, text=PICK):
        uses = {"kinds": "Kind", "pairs": "Pair", "maybe": "Option"}
        app = "".join(f"use {name}.{{{uses[name]}}}\n" for name in order.split())+edited(text, *changes)
        return {"app.slop": app, "kinds.slop": "pub type Kind = Low | High(u8)\n",
                "pairs.slop": "pub type Pair = {a:u8,b:u8}\n",
                "maybe.slop": "pub type Option[T] = None | Some(T)\n"}

    def test_modules_in_another_order(self):
        order, old = "kinds pairs maybe", self.project("maybe pairs kinds")
        new = self.project(order)
        self.keeps(new, old)
        _, (a, b) = next(self.routes(new, old))
        self.assertNotEqual(a.unions.keys(), b.unions.keys())
        promise = clause(self.PICK)
        self.breaks(self.project(order, ("o==None && e==k", "o==None")), old, "weaker_postcondition", promise,
                    lambda x, o: x.o == "None" and o.out["Err"] != x.k)
        weak = self.project(order, ("o==Some(p)", "match o { None => false, Some(q) => p.a==q.a }"))
        self.breaks(weak, old, "weaker_postcondition", promise, lambda x, o: (
            o.out["Ok"]["a"] == x.o["Some"]["a"] and o.out["Ok"]["b"] != x.o["Some"]["b"]))
        info = self.breaks({**new, "kinds.slop": "pub type Kind = High(u8) | Low\n"}, old, "changed_type",
                           "type Kind = Low | High(u8)")
        self.assertEqual(info["file"], str(self.work/"new/kinds.slop"))
        nested = """
pub type Slot = Empty | Full(Kind)
pub type Box = {slot:Slot,spare:Option[Kind]}
pub fn open(b:Box,k:Kind)->Kind
  ensures out==(match b.slot { Empty => match b.spare { None => k, Some(s) => s }, Full(f) => f })
= match b.slot { Empty => match b.spare { None => k, Some(s) => s }, Full(f) => f }
"""
        self.keeps(self.project(order, text=nested), self.project("maybe pairs kinds", text=nested))

    def test_record_elements_use_each_versions_module_numbers_and_layouts(self):
        body = """
pub fn copy(in xs:[Pair])->Vec[Pair]
  requires xs.len>0
  ensures out.len==1 && out[0]==xs[0]
= {
  let mut v=Vec[Pair]()
  v.push(xs[0])
  move(v)
}
"""
        old = self.project("pairs kinds", text=body)
        new = self.project("kinds pairs", text=body)
        self.keeps(new, old)
        changed = {**new, "pairs.slop": "pub type Pair = {b:u8,a:u8}\n"}
        self.breaks(changed, old, "changed_type", "type Pair = {a:u8,b:u8}")

    def test_types_belong_to_their_module(self):
        new = self.project("kinds pairs maybe")
        moved = {**new, "app.slop": new["app.slop"].replace("use kinds", "use more.kinds"),
                 "more/kinds.slop": new["kinds.slop"]}
        self.keeps(moved, moved)
        for a, b in ((moved, new), (new, moved)):
            info = self.breaks(a, b, "changed_signature", "fn pick(o:Option[Pair],k:Kind)->Result[Pair,Kind]")
            self.assertEqual(info["message"], "parameter 2 of pick now uses a type from another module")
        # The entry file can have another name. A nested one keeps its path to each import.
        old = self.project("maybe kinds pairs")
        self.keeps({"next.slop": new["app.slop"], **new}, old)
        nested = {"src/app.slop": new["app.slop"], **new}
        self.keeps(nested, {"src/app.slop": old["app.slop"], **old}, rooted=True)
        # Two entry files can also share their imports.
        self.keeps(self.write("new", {"a.slop": new["app.slop"]}), self.write("new", {"b.slop": old["app.slop"]}))

    def test_imported_definition(self):
        app = "use limits.{cap}\npub fn f(n:u8)->u8 ensures out==cap(n) = cap(n)\n"
        new = {"app.slop": app, "limits.slop": CAP.split("pub fn")[0].replace("fn cap", "pub fn cap")}
        self.keeps(new, {"app.slop": app.replace("limits", "deep.limits"), "deep/limits.slop": new["limits.slop"]})
        self.breaks(new, {**new, "limits.slop": new["limits.slop"].replace("9", "8")}, "weaker_postcondition",
                    "ensures out==cap(n)", lambda x, o: o.out == min(x.n, 9) != min(x.n, 8))

    def test_standard_types(self):
        plus = example("checked")
        self.keeps(plus, {"deep/app.slop": plus})
        self.breaks(edited(plus, ("a+b > u32.max", "a+b >= u32.max")), plus, "weaker_postcondition", clause(plus),
                    lambda x, o: o.out == {"Err": "Overflow"} and x.a+x.b == 2**32-1)
        own = edited(plus, ("use std.arithmetic.{Overflow}", "pub type Overflow = Overflow"))
        self.breaks(own, plus, "changed_signature", "fn plus(a b:u32)->Result[u32,Overflow]")
        fault = """pub type Fault = Range(Overflow) | Fine
pub fn fault(r:Result[Kind,Overflow])->Fault
  ensures match r { Ok(k) => out==Fine, Err(e) => out==Range(e) }
= match r { Ok(k) => Fine, Err(e) => Range(e) }
"""
        uses = ["use std.arithmetic.{Overflow}\n", "use kinds.{Kind}\n"]
        new, old = ({"app.slop": "".join(lines)+fault, "kinds.slop": "pub type Kind = Low | High(u8)\n"}
                    for lines in (uses, uses[::-1]))
        self.keeps(new, old)

    def test_generic_types(self):
        step = example("readings", main=False).replace("\ntype", "\npub type").replace("\nfn", "\npub fn")
        small = "pub fn next_u8(r:Reading[u8])->Reading[u8] ensures r==Pending ==> out==r = step(r)\n"
        large = small.replace("u8", "u16")
        new, old = step+large+small, step+small+large
        rows = self.keeps(new, old)["functions"]
        self.assertEqual({row["name"] for row in rows}, {"step[u8]", "step[u16]", "next_u8", "next_u16"})
        _, (a, b) = next(self.routes(new, old))
        self.assertNotEqual(a.unions, b.unions)
        weak = edited(new, ("Sample(n) => out==Sample(if n==T.max then 0 else n+1)", "Sample(n) => true"))
        self.breaks(weak, old, "weaker_postcondition", clause(old), lambda x, o: (
            "Sample" in x.r and o.out != {"Sample": x.r["Sample"]+1}))
        # Instances are numbered as they appear, so the same key can name another type.
        head = PAIR+"pub type Option[T] = None | Some(T)\n"
        some = "pub fn some(n:u8)->Option[u8] ensures out==Some(n) = Some(n)\n"
        twin = "pub fn twin(n:u8)->Option[Pair] ensures out==Some(Pair(n,n)) = Some(Pair(n,n))\n"
        self.keeps(head+some+twin, head+twin+some)
        # Every use here still works with a plain value. Another client may need a buffer.
        use = "pub fn f(n:u8)->NAME[u8] ensures out==WRAP(n) = WRAP(n)\n"
        for name, wrap, fields in (("Option", "Some", "None | Some(T)"), ("Either", "Left", "Left(T) | Right(u8)"),
                                   ("Box", "Box", "{v:T}")):
            old = f"// type {name}[T:Copy]\npub type {name}[T] = {fields}\n"+use.replace("NAME", name).replace("WRAP", wrap)
            new = old.replace(f"pub type {name}[T]", f"pub type {name}[E:Copy]").replace("(T)", "(E)").replace("v:T", "v:E")
            goal = None if name == "Option" else f"type {name}[T] = {fields}"
            info = self.breaks(new, old, "changed_type", goal)
            self.assertRegex(focus_proof.explain(info).splitlines()[0], rf":\d+:\d+ {name} now accepts fewer types$")
            self.keeps(old, new)


class DecisionTests(Versions):
    def test_random_contracts_match_a_truth_table(self):
        """Every argument, final value and result is Boolean, so each case can be listed."""
        def holds(rows, *names):
            terms = ("("+" && ".join(n if bit else f"!{n}" for n, bit in zip(names, row))+")" for row in rows)
            return " || ".join(terms) or "false"

        def pick(table, column):
            tests = (f"if {holds([x], 'k', 'd')} then {str(z[column]).lower()} else " for x, z in table.items())
            return "".join(tests)+"false"

        rng = random.Random(3)
        pairs = tuple(itertools.product((False, True), repeat=2))
        cases, new, old = [], "", ""
        while len(cases) < 100:
            some = rng.choice((.3, .7))
            accepts, before = ({x for x in pairs if rng.random() < part} for part in (.8, some))
            allows, promised = ({x+z for x in pairs for z in pairs if rng.random() < part} for part in (.4, .7))
            table = {x: next((z[2:] for z in sorted(allows) if z[:2] == x), None) for x in accepts}
            if not accepts or None in table.values():
                continue
            if rng.random() < .5:
                promised |= allows  # Random promises alone would almost never hold.
            bad = {z for z in allows-promised if z[:2] in before}
            verdict = ("empty_domain" if not before else "stronger_precondition" if before-accepts
                       else "weaker_postcondition" if bad else "kept")
            name = f"pair{len(cases)}"
            cases.append((name, verdict, before, accepts, bad, table))
            new += f"""pub fn {name}(mut c:Bool,d:Bool)->Bool !{{state}}
  requires {holds(sorted(accepts), "c", "d")}
  ensures {holds(sorted(allows), "old(c)", "d", "c", "out")}
= {{
  let k=c
  c={pick(table, 0)}
  {pick(table, 1)}
}}
"""
            old += f"""pub fn {name}(mut a:Bool,b:Bool)->Bool !{{state}}
  requires {holds(sorted(before), "a", "b")}
  ensures {holds(sorted(promised), "old(a)", "b", "a", "out")}
= b
"""
        verdicts = [case[1] for case in cases]
        self.assertEqual(len(set(verdicts)), 4)
        self.assertGreater(min(map(verdicts.count, verdicts)), 5)
        units = [self.export(self.write(side, text)) for side, text in (("new", new), ("old", old))]
        for local in (False, True):
            programs = [contracts.Program(data, evidence=fresh(local)) for data in units]
            programs[0].verify()
            for name, verdict, before, accepts, bad, table in cases:
                with self.subTest(local=local, name=name):
                    if verdict == "kept":
                        baseline.compare(*programs, evidence=fresh(local), names=[name])
                        continue
                    info = self.failure(programs, local, [name])
                    self.assertEqual(info["code"], verdict)
                    x = tuple(info.get("inputs", {}).values())
                    if verdict == "stronger_precondition":
                        self.assertIn(x, before-accepts)
                    elif verdict == "weaker_postcondition":
                        self.assertIn(x+tuple(info["outcome"][k] for k in ("a", "out")), bad)
                        self.assertEqual(info["replay"]["status"] == "reproduced", x+table[x] in bad)

    def test_running_out_of_resources_is_no_verdict(self):
        find = example("newline", main=False)
        weak = edited(find, ("(out==src.len || src[out]==needle)", "out<=src.len"))
        for new, old, verdict in ((find, find, None), (weak, find, "weaker_postcondition"),
                                  (edited(SIZE, ("n<10", "n<20")), SIZE, "weaker_invariant")):
            for local, programs in self.routes(new, old):
                seen = set()
                for limit in (1, 30, 100, 1000, 3000, 10_000, 100_000):
                    evidence = fresh(local)
                    if local:
                        evidence.search_budget = type(evidence.budget)(limit)
                    with patch.dict(contracts.OPTIONS, rlimit=limit):
                        try:
                            baseline.compare(*programs, evidence=evidence)
                            seen.add(None)
                        except (contracts.Rejected, focus_proof.Failure) as exc:
                            info = exc.fields if isinstance(exc, focus_proof.Failure) else exc.diagnostic
                            seen.add(info["code"])
                            self.assertIn("baseline_file", info)
                            self.assertIn("line", info)
                            # Only the first question about an old invariant names no clause.
                            if "question 1 in Size" not in info["message"]:
                                self.assertIn("goal" if info["code"] == verdict else "detail", info)
                self.assertEqual(seen, {"unknown", verdict})

    def test_one_solver_covers_the_clauses_of_both_versions(self):
        small = contracts.Program(self.export(self.write("new", KEEP)))
        for text, logic, output in (("in xs:[u16])->Bool ensures out==(xs.len%2==1)", "QF_AUFLIA", False),
                                    ("n k:u8)->Bool ensures out==(n*k%2==1)", "QF_NIA", False),
                                    ("s:Bytes)->Bool ensures s==byte(9) ==> out", "AUFLIA", True)):
            large = contracts.Program(self.export(self.write("old", f"pub fn odd({text} = true\n")))
            for programs in ((small, large), (large, small)):
                for program in baseline.joint(*programs, None):
                    self.assertEqual((program.logic, program.output.expand), (logic, output))

    def test_solver_errors_are_no_verdict(self):
        _, programs = next(self.routes(KEEP, KEEP))
        with patch.object(contracts.Check, "model", side_effect=z3.Z3Exception("stopped")):
            info = self.failure(programs, False)
        self.assertEqual((info["code"], info["message"]), ("unknown", "solver error: stopped"))

    def test_misuse_is_an_error(self):
        (_, (new, old)), (_, (local, before)) = self.routes(KEEP, KEEP)
        _, (wide, small) = next(self.routes(KEEP, KEEP, target="wasm32-wasi"))
        for a, b, evidence, message in ((old, old, None, "verify the new version"),
                                        (new, small, None, "word size"),
                                        (local, before, None, "expression builder"),
                                        (new, old, fresh(True), "expression builder"),
                                        (local, old, fresh(True), "expression builder")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                baseline.compare(a, b, evidence=evidence)
        self.assertEqual(baseline.compare(wide, small)["usize_bits"], 32)

    def test_evidence_belongs_to_one_comparison(self):
        routes = dict(self.routes(KEEP, LESS))
        new, old = routes[True]
        for programs, evidence in ((routes[False], certificates.Evidence()), (routes[True], fresh(True))):
            baseline.compare(*programs, evidence=evidence)
            saved = evidence.serialize()
            unit = json.loads(saved)["unit"]
            self.assertEqual((unit["target"], unit["entry"], len(unit["modules"])), ("baseline", "baseline 1", 2))
            report = baseline.compare(new, old, evidence=certificates.Evidence(saved))
            self.assertTrue(report["certificate"]["replayed"])
            with self.assertRaisesRegex(focus_proof.Failure, "one verification run"):
                baseline.compare(*programs, evidence=evidence)
            self.assertEqual(evidence.serialize(), saved)
            # Neither another baseline nor a build can use this evidence.
            with self.assertRaisesRegex(focus_proof.Failure, "does not match these sources"):
                baseline.compare(new, new, evidence=certificates.Evidence(saved))
            with self.assertRaisesRegex(focus_proof.Failure, "does not match these sources"):
                verified.prove_unit(self.command(self.work/"new/app.slop"), library=True,
                                    evidence=certificates.Evidence(saved))

    def test_examples_can_use_cached_proofs(self):
        # A cached proof stores no body, so the example rebuilds it without this evidence.
        path = self.write("new", LESS)
        old, counts = contracts.Program(self.export(self.write("old", KEEP))), []
        for cached in (set(), {"0_keep"}):
            with focus_proof.ProofCache(self.work/"cache", builds.COMPILER) as cache:
                new = verified.prove_unit(self.command(path), cache, library=True)[2]
            self.assertEqual(new.cached, cached)
            evidence = certificates.Evidence()
            with self.assertRaises(contracts.Rejected) as caught:
                baseline.compare(new, old, evidence=evidence)
            self.assertEqual(caught.exception.diagnostic["replay"]["status"], "not_reproduced")
            counts.append(evidence.count)
        self.assertEqual(*counts)

    def test_comparison_leaves_both_programs_alone(self):
        evidence = certificates.Evidence()
        new = contracts.Program(self.export(self.write("new", LESS)), evidence=evidence)
        new.verify(library=True)
        old = contracts.Program(self.export(self.write("old", KEEP)))
        saved, before = evidence.serialize(), [dict(vars(program)) for program in (new, old)]
        self.assertEqual(self.failure((new, old), False)["code"], "weaker_postcondition")
        baseline.compare(new, new)
        self.assertEqual(evidence.serialize(), saved)
        for program, fields in zip((new, old), before):
            self.assertTrue(all(vars(program)[k] is v for k, v in fields.items()))

    def test_the_local_route_works_without_z3(self):
        path = self.write("old", example("newline"))
        code = f"""
import sys
sys.path.insert(0, {str(builds.ROOT)!r})
from lab import baseline, certificates, contracts, verified
command = verified.command_for({str(builds.COMPILER)!r}, {str(builds.ROOT)!r}, {str(path)!r})
first, second, third = (certificates.Evidence(no_z3=True) for _ in range(3))
new = verified.prove_unit(command, evidence=first)[2]
old = contracts.Program(verified.native([*command, "--proof-unit"]), evidence=second)
print(baseline.compare(new, old, evidence=third)["obligations"], "z3" in sys.modules)
"""
        run = subprocess.run([sys.executable, "-I", "-S", "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual((run.stdout, run.stderr), ("2 False\n", ""))


class CommandTests(unittest.TestCase):
    """slop check NEW --baseline OLD"""
    setUp = builds.VerifiedBuild.setUp
    invoke = builds.VerifiedBuild.invoke

    def compare(self, new, old, *options, library="keep", status=0, as_json=True):
        self.source.write_text(new)
        baseline_file = self.work/"old version.slop"
        baseline_file.write_text(old)
        result = self.invoke("check", "--library", library, "--baseline", baseline_file, *options, status=status,
                             as_json=as_json)
        text = result.stderr if status else result.stdout
        return json.loads(text) if as_json else text.decode().replace(str(self.work)+"/", "")

    def test_a_new_version_keeps_every_promise(self):
        new = KEEP.replace("ensures", "ensures out<=n ensures")+KEEP.replace("keep", "more")
        for route in ((), ("--no-z3",)):
            with self.subTest(route=route):
                report = self.compare(new, KEEP, *route)
                self.assertEqual((report["proved"], report["verification"]), ("keep", "source"))
                kept = report["baseline"]
                self.assertEqual([row["name"] for row in kept["functions"]], ["keep"])
                self.assertEqual((kept["added"], kept["obligations"]), (["more"], 1))
                self.assertEqual((kept["file"], kept["baseline_file"]),
                                 (str(self.source), str(self.work/"old version.slop")))
                self.assertEqual(kept.get("certificate", {}).get("replayed"), True if route else None)
                self.assertEqual(self.compare(new, KEEP, *route, as_json=False).splitlines()[-2:], [
                    "Keeps every promise of 1 function in old version.slop", "Not in the baseline: more"])
        text = self.compare(new+KEEP.replace("keep", "last"), KEEP.replace("keep", "last")+
                            "pub fn more(n:u8)->u8 = 0\n", as_json=False)
        self.assertEqual(text.splitlines()[-3:], [
            "Keeps every promise of 2 functions in old version.slop",
            "The baseline promised nothing about the results of more", "Not in the baseline: keep"])
        text = self.compare(SAY, SAY.replace("  ensures stdout==byte(n)\n", ""), library="say", as_json=False)
        self.assertEqual(text.splitlines()[-1], "The baseline promised nothing about what say writes to stdout")

    def test_a_weaker_contract_stops_the_check(self):
        for body, tail in (
                ("n", "Your code gives out={0} here. The baseline allows that, but the new contract "
                      "does not promise it."),
                ("0", "Your code gives out=0 here. The baseline rules that out too.")):
            for route in ((), ("--no-z3",)):
                with self.subTest(body=body, route=route):
                    new = LESS.replace("= n\n", f"= {body}\n")
                    info = self.compare(new, KEEP, *route, status=1)
                    self.assertEqual((info["category"], info["code"], info["function"], info["goal"]),
                                     ("proof", "weaker_postcondition", "keep", "ensures out==n"))
                    n = info["inputs"]["n"]
                    self.assertLess(info["outcome"]["out"], n)
                    text = self.compare(new, KEEP, *route, status=1, as_json=False)
                    self.assertIn("old version.slop:1:23 keep now allows a result the baseline ruled out", text)
                    self.assertTrue(text.rstrip().endswith(tail.format(n)), text)
        # The proof of the new version comes first. A broken one is never compared.
        info = self.compare("pub fn keep(n:u8)->u8 ensures out==n = 0\n", KEEP, status=1)
        self.assertEqual((info["code"], "baseline_file" in info), ("postcondition", False))

    def test_examples_run_loops_and_say_when_they_cannot(self):
        old = """pub fn zeros(in xs:[u8])->usize ensures out==count_byte(xs,0) = {
  let mut seen=0
  for i in 0..xs.len invariant seen==count_byte(xs[0..i],0) { if xs[i]==0 { seen=seen+1 } }
  seen
}
"""
        new = old.replace("ensures out==count_byte(xs,0)", "ensures out<=xs.len")
        info = self.compare(new, old, library="zeros", status=1)
        zeros = unpack(info["inputs"]["xs"]).count(0)
        self.assertEqual(info["replay"], {"status": "not_reproduced", "computed": {"out": zeros}})
        self.assertNotEqual(info["outcome"]["out"], zeros)
        self.source.write_text(new)
        with patch.object(baseline.evaluate, "call", side_effect=baseline.evaluate.Stopped("too many steps")):
            program = verified.prove_unit(verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="zeros"),
                                          library=True)[2]
            with self.assertRaises(focus_proof.Failure) as caught:
                baseline.review(program, builds.COMPILER, builds.ROOT, self.work/"old version.slop")
        self.assertEqual(caught.exception.fields["replay"], {"status": "unknown", "detail": "too many steps"})
        self.assertIn("Could not run your code on this input: too many steps", focus_proof.explain(
            caught.exception.fields))

    def test_saved_proofs_caches_and_named_libraries(self):
        proof = self.work/"keep.proof"
        self.source.write_text(LESS)
        certify.certify(self.source, compiler=builds.COMPILER, output=proof, library="keep")
        report = self.compare(LESS, LESS.replace("<=", ">=0 || out<="), "--proof", proof)
        self.assertEqual((report["certificate"]["solver_queries"], report["baseline"]["obligations"]), (0, 1))
        self.assertEqual(self.compare(LESS, KEEP, "--proof", proof, status=1)["code"], "weaker_postcondition")
        # The proof of the new version can come from a cache. The comparison always runs.
        cache = ("--cache-dir", self.work/"cache")
        for reused in (0, 1):
            self.assertEqual(self.compare(KEEP, KEEP, *cache)["baseline"]["obligations"], 1)
            stats = self.invoke("check", "--library", "keep", *cache, "--cache-stats").stderr
            self.assertEqual(json.loads(stats)["reused"], 1)
        info = self.compare(KEEP, KEEP.replace("n:u8", "n:u8, m:u8"), *cache, status=1)
        self.assertEqual(info["code"], "changed_signature")
        info = self.compare(LESS+KEEP.replace("keep", "last"), KEEP, library="last", status=1)
        self.assertEqual(info["code"], "weaker_postcondition")

    def test_versions_with_their_own_imports(self):
        for side, limit in (("new", 9), ("old", 9), ("other", 8)):
            root = self.work/side
            (root/"app").mkdir(parents=True)
            (root/"app/main.slop").write_text("use limits.{small}\npub fn cap(n:u8)->u8 ensures out==small(n) = small(n)\n")
            (root/"limits.slop").write_text(
                f"pub fn small(n:u8)->u8 ensures out==(if n>{limit} then {limit} else n) = "
                f"if n>{limit} then {limit} else n\n")

        def check(old, *options, status=0):
            return self.invoke("check", "--library", "cap", "--root", self.work/"new", "--baseline",
                               self.work/old/"app/main.slop", *options, entry=self.work/"new/app/main.slop",
                               status=status)

        report = json.loads(check("old", "--baseline-root", self.work/"old").stdout)
        self.assertEqual(report["baseline"]["obligations"], 1)
        info = json.loads(check("other", "--baseline-root", self.work/"other", status=1).stderr)
        self.assertEqual((info["code"], info["outcome"], info["replay"]["status"]),
                         ("weaker_postcondition", {"out": 9}, "reproduced"))
        self.assertGreaterEqual(info["inputs"]["n"], 9)
        info = json.loads(check("old", status=1).stderr)  # Its import is not next to its entry file.
        self.assertEqual((info["code"], info["file"]), ("module_not_found", str(self.work/"old/app/main.slop")))

    def test_unusable_baselines_and_options(self):
        for old, code in (("", "empty_baseline"), ("type Size = {n:u8}\n", "empty_baseline"),
                          ("fn keep(n:u8)->u8 = n\n", "empty_baseline")):
            info = self.compare(KEEP, old, status=2)
            self.assertEqual(info["code"], code)
        old = self.work/"old version.slop"
        info = self.compare(KEEP, "pub fn keep(n:u8)->u8 = missing\n", status=1)
        self.assertEqual((info["category"], info["file"]), ("compile", str(old)))
        for action, *options in (("check", "--baseline"), ("check", "--baseline", old, "--baseline", old),
                                 ("check", "--baseline-root", self.work), ("check", "--no-verify", "--baseline", old),
                                 ("run", "--baseline", old), ("build", "-o", self.output, "--baseline", old)):
            with self.subTest(action=action, options=options):
                run = subprocess.run([builds.SLOP, action, self.source, *options], capture_output=True, timeout=30,
                                     env=self.env)
                self.assertEqual((run.returncode, run.stdout), (2, b""))
                self.assertIn(b"usage: slop", run.stderr)
        old.unlink()
        info = json.loads(self.invoke("check", "--library", "keep", "--baseline", old, status=2).stderr)
        self.assertIn("old version.slop", info["message"])


class ReaderTests(unittest.TestCase):
    """slop check --expect DIR FILE"""
    invoke = builds.VerifiedBuild.invoke

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.folder = self.work / "my promises"
        self.folder.mkdir()
        self.module, self.wanted = self.work / "bank.slop", self.folder / "bank.slop"
        self.source.write_text("use bank.{keep}\nfn main()->usize ensures out==0 = usize(keep(0))\n")
        self.module.write_text(KEEP)
        self.wanted.write_text(KEEP.replace(" = n", " = 0"))

    def check(self, *options, status=0, entry=None):
        run = self.invoke("check", "--expect", self.folder, *options, status=status, entry=entry)
        return json.loads(run.stderr if status else run.stdout)

    def test_imports_laws_and_filler_bodies(self):
        law = self.folder / "laws.slop"
        both = "use bank.{keep}\npub fn twice(n:u8)->Bool !{} ensures out = keep(keep(n))==n\n"
        law.write_text(both)
        self.assertEqual(self.check()["expected"]["laws"], ["twice"])
        self.module.write_text(KEEP + "fn twice(n:u8)->Bool ensures out = true\n")
        law.write_text(both.replace("==n", "==0"))
        error = self.check(status=1)
        self.assertEqual(error["function"], "twice")
        self.assertGreater(error["inputs"]["n"], 0)
        self.assertNotIn("execution", error)
        law.write_text(both.replace("ensures out", "ensures out==out"))
        self.assertEqual(self.check(status=1)["code"], "expected_law")

    def test_a_law_cannot_trust_an_unproved_body(self):
        (self.folder / "laws.slop").write_text(
            "use bank.{keep}\npub fn law(n:u8)->Bool ensures out = wish(keep(n))\n"
            "fn wish(n:u8)->Bool ensures out = false\n")
        self.assertEqual(self.check(status=1)["code"], "unchecked_law_call")

    def test_promises_must_say_something(self):
        for clause in ("", " ensures out==out"):
            self.wanted.write_text(f"pub fn keep(n:u8)->u8{clause} = 0\n")
            self.assertEqual(self.check(status=1)["code"], "vacuous_postcondition")
        self.wanted.unlink()
        self.assertEqual(self.check(status=2)["code"], "empty_baseline")

    def test_check_imported_unused_and_missing_modules(self):
        self.source.write_text("fn main()->Unit = ()\n")
        self.assertEqual(self.check()["expected"]["unused"], ["bank.slop"])
        self.module.write_text(LESS)
        lost = self.check(status=1)
        self.assertEqual((lost["code"], lost["goal"]), ("weaker_postcondition", "ensures out==n"))
        self.assertLess(lost["outcome"]["out"], lost["inputs"]["n"])
        self.module.unlink()
        self.assertEqual(self.check(status=1)["code"], "removed_module")

    def test_refused_even_when_an_empty_clause_is_the_first_error(self):
        self.module.write_text(LESS.replace("ensures", "ensures out==out ensures"))
        error = self.check(status=1)
        self.assertEqual((error["code"], error["lost_promise"]), ("empty_clause", "ensures out==n"))
        self.assertLess(error["outcome"]["out"], error["inputs"]["n"])
        self.wanted.write_text(LESS)
        self.assertNotIn("lost_promise", self.check(status=1))

    def test_cannot_take_helpers_from_the_program(self):
        self.wanted.write_text("use limits.{limit}\npub fn keep(n:u8)->u8 ensures out<=limit() = 0\n")
        helper = self.work / "limits.slop"
        helper.write_text("pub fn limit()->u8 ensures out==255 = 255\n")
        self.assertIn("module not found", self.check("--root", self.work, status=1)["message"])
        link = self.folder / "limits.slop"
        link.symlink_to(helper)
        self.assertEqual(self.check(status=2)["code"], "expected_path")
        link.unlink()
        link.hardlink_to(helper)
        self.assertEqual(self.check(status=2)["code"], "expected_path")

    def test_nested_module_and_parameters_named_by_position(self):
        for root in (self.work, self.folder):
            (root / "geo").mkdir()
            (root / "bank.slop").rename(root / "geo/bank.slop")
        self.source.write_text(self.source.read_text().replace("use bank", "use geo.bank"))
        (self.folder / "geo/bank.slop").write_text(KEEP.replace("(n:", "(x:").replace("==n = n", "==x = 0"))
        self.assertEqual(self.check("--root", self.work)["expected"]["functions"][0]["name"], "keep")

    def test_data_module_and_narrower_type(self):
        self.source.write_text("use bank.{read}\nfn main()->Unit = ()\n")
        for root in (self.folder, self.work):
            (root / "types.slop").write_text("pub type Size = private {n:u8}\n")
            (root / "bank.slop").write_text("use types.{Size}\npub fn read(s:Size)->u8 ensures out==s.n = s.n\n")
        self.assertEqual(len(self.check()["expected"]["modules"]), 2)
        (self.work / "types.slop").write_text("pub type Size = private {n:u8} where n<10\n")
        self.assertGreaterEqual(self.check(status=1)["inputs"]["n"], 10)

    def test_hidden_or_generic_promises_are_not_silently_skipped(self):
        self.wanted.write_text(KEEP.replace("pub ", "") + "pub fn second()->u8 ensures out==0 = 0\n")
        self.assertEqual(self.check(status=1)["code"], "private_expectation")
        self.wanted.write_text(KEEP + "pub fn second[T](x:T)->T = x\n")
        self.assertEqual(self.check(status=2)["code"], "expected_generic")

    def test_requires_full_check(self):
        for options in (("--no-z3",), ("--partial",), ("--no-verify",), ("--baseline", self.wanted),
                        ("--expect", self.folder)):
            run = subprocess.run([builds.SLOP, "check", "--expect", self.folder, *options, self.source],
                                 cwd=self.work, env=self.env, capture_output=True)
            self.assertEqual(run.returncode, 2, run.stderr)


if __name__ == "__main__":
    unittest.main()
