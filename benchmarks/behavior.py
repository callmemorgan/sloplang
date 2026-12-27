"""Build and exercise trusted Slop repairs. Native code runs without a sandbox."""

import os
from pathlib import Path
import re
import shlex
from tempfile import TemporaryDirectory

from tools.focus import ROOT, replace_once
from .process import ProcessLimit, run


class Failure(Exception):
    """The candidate failed to build or produced an unexpected result."""


def _success(result, step):
    if result.returncode != 0:
        detail = result.stderr[:240].decode(errors="replace").strip()
        raise Failure(f"{step} exited {result.returncode}: {detail}")
    return result.stdout


def _build(directory, name, c):
    target = directory / name
    command = [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O0", "-I", ROOT / "bootstrap",
               "-x", "c", "-", "-o", target]
    _success(run(command, cwd=directory, data=c, timeout=30), f"build {name}")
    return target


def _reject(result, category, source, span, detail):
    # The negative receiver example is appended after many valid calls.
    start = source.rindex(span)
    expected = f"{category} {start} {start+len(span)} {detail}\n".encode()
    if result.returncode != 1 or result.stderr != expected or (category == "compile" and result.stdout):
        raise Failure(f"expected {expected.strip()!r} with exit 1, got exit {result.returncode}, "
                      f"{len(result.stdout)} stdout bytes and stderr {result.stderr[:240]!r}")


class Probes:
    def __init__(self, directory, c, program):
        self.directory = directory
        self.c = c
        self.compiler = _build(directory, "slopc", c)
        self.program = program

    def translate(self, source, *flags):
        return run([self.compiler, *flags], cwd=self.directory, data=source)

    def execute(self, source, expected):
        c = _success(self.translate(source), "translate program")
        exe = _build(self.directory, "program", c)
        result = run([exe], cwd=self.directory)
        out = _success(result, "program")
        if out != expected or result.stderr:
            raise Failure(f"expected stdout {expected!r}, got {out[:240]!r}, stderr {result.stderr[:240]!r}")
        return c

    def provide(self):
        self.execute(b"fn main()->Unit = ()", b"")
        # An implementation that skips every argument after the first can
        # compile an empty main. Also exercise two- and three-argument builtins.
        self.execute(b'fn main()->Unit = if starts_with("abc",1,"bc") && contains("az",122) '
                     b'then print_num(mul(6,7)) else ()', b"42\n")

    def tree(self, source):
        # Compare the public parser output, including byte spans and grouping.
        # This syntax need not have a native lowering yet.
        baseline = run([self.program.compiler, "--tree"], cwd=self.directory, data=source)
        expected = _success(baseline, "reference parser")
        actual = _success(self.translate(source, "--tree"), "candidate parser")
        if not expected or actual != expected:
            raise Failure(f"unexpected syntax tree for {source!r}")

    def symbol(self):
        # The parser tests spelling, so even a misclassified ==> could pass --tree.
        # Reuse the standalone driver to check token kinds and exclusive ends.
        scanner = (b"#define main slopc_driver_main\n" + self.c +
                   b'\n#undef main\n#include "driver.c"\n')
        exe = _build(self.directory, "scanner", scanner)
        result = run([exe], cwd=self.directory, data=b"a==>b==c=>d")
        expected = b"Name 1\nOperator 4\nName 5\nOperator 7\nName 8\nOperator 10\nName 11\nEof 11\n"
        if _success(result, "scan") != expected:
            raise Failure(f"wrong token kinds or byte ends: {result.stdout[:240]!r}")
        self.tree(b"fn f(x:usize)->usize ensures x==0 ==> out==0 = x")

    def power(self):
        # A pipe takes all of a+b as its input and ends before ==>. It would take all of a || b too, so that needs parentheses.
        self.tree(b"fn f()->Bool = (a||b)\n |> c(d) ==> e || h\n"
                  b"fn g()->Bool = a+b |> c(d) ==> e || h")
        source = b"fn f()->Bool = a || b |> c(d)"
        _reject(self.translate(source, "--tree"), "syntax", source, b"|>",
                "line 1, column 23: expected parentheses around a comparison, && or || before |> here, found |>")
        # Only a pipe may continue a complete expression across a newline.
        source = b"fn f(x:usize)->usize = a\n + b"
        _reject(self.translate(source, "--tree"), "syntax", source, b"+",
                "line 2, column 2: expected fn or type here, found +. To continue a line, end it with +")

    def check_call(self):
        def compile_self(data):
            # Even a broken repair can emit the whole compiler, now over 1 MiB.
            return run([self.compiler, "--compiler"], cwd=self.directory, data=data, limit=2 * 1024 * 1024)

        # Compiling the real compiler uses both mutable and read-only receivers.
        source = self.program.data
        c = _success(compile_self(source), "translate compiler")
        _build(self.directory, "rebuilt", c)
        for extra, call, types, signature in (
            (b"fn bad(in self:Parser)->Unit = advance()", b"advance()", "expected mut Parser, got in Parser",
             "fn advance(mut self:Parser)->Unit"),
            (b'fn bad(in self:Compiler)->Unit = write("x")', b'write("x")', "expected mut Compiler, got in Compiler",
             "fn write(mut self:Compiler,text:Bytes)->Unit"),
            (b'fn bad(mut self:Compiler)->Unit = if at("x") then () else ()', b'at("x")', "expected in Parser, got mut Compiler",
             "fn at(in self:Parser,s:Bytes)->Bool"),
        ):
            bad = source + b"\n" + extra
            name = call.partition(b"(")[0].decode()
            _reject(compile_self(bad), "compile", bad, call,
                    f"receiver type mismatch (self for {name}, {types})\n  {signature}\n  {extra.decode()}")

    def quoted_text(self):
        # Under C11 trigraph replacement, a raw ??= becomes a single #.
        c = self.execute(b'fn main()->Unit = { print_line("??=")\n print_line("A>=?7!?") }',
                         b"??=\nA>=?7!?\n")
        # The prompt requires octal, but either \77 or \077 is fine where
        # unambiguous. Running the program catches a swallowed trailing digit.
        joined = re.sub(br'"\s*"', b'', c)
        patterns = (br'"\\0?77\\0?77="', br'"A>=\\0?777!\\0?77"')
        if not all(re.search(pattern, joined) for pattern in patterns):
            raise Failure("expected octal question marks and unchanged punctuation")

    def check_match(self):
        self.execute(b"type Choice = Left | Right\n"
                     b"fn select(x:Choice)->usize = match x { Left => 1, Right => 2 }\n"
                     b"fn main()->Unit = print_num(select(Right))", b"2\n")
        source = (ROOT / "examples/reply.slop").read_text()
        self.execute(source.encode(), b"42\noffline\nwaiting\n")
        arm = 'Pending => print_line("waiting")'
        bad = replace_once(source, [",\n  " + arm, ""]).encode()
        start = bad.index(b"match reply")
        span = bad[start:bad.index(b"}", start)+1]
        _reject(self.translate(bad), "compile", bad, span,
                "non-exhaustive match (missing Pending)\n  fn show(reply:Reply)->Unit = match reply {")
        duplicate = "Ok(x) => print_num(x)"
        bad = replace_once(source, [arm, duplicate]).encode()
        _reject(self.translate(bad), "compile", bad, duplicate.encode(), "duplicate match arm")
        # Count individual labels even when a single arm covers multiple cases.
        # A fixed cutoff can otherwise pass every two- and three-case test.
        prefix = b"type T = A | B | C | D\nfn main()->Unit = "
        self.execute(prefix + b"match B { B | A | D | C => print_num(1) }", b"1\n")
        partial = b"match B { B | A | D => () }"
        _reject(self.translate(prefix + partial), "compile", prefix + partial, partial,
                "non-exhaustive match (missing C)\n  fn main()->Unit = match B { B | A | D => () }")


def check_behavior(program, c, cases):
    """Return the first failed probe and its reason, or None on success."""
    with TemporaryDirectory(prefix="slop-repair-") as work:
        directory = Path(work)
        step = "candidate"
        try:
            probes = Probes(directory, c, program)
            # Prelude registration must work before any program can compile.
            for step in sorted(cases, key=lambda name: name != "provide"):
                getattr(probes, step)()
        except (Failure, ProcessLimit) as error:
            return f"{step}: {error}"
    return None
