"""Compare two trusted native slopc binaries through their public CLI.

Run python3 -m benchmarks.host_parity --reference OLD --compiler NEW.
The tool uses both binaries as-is. It requires exact status codes, stdout
and stderr for each case, including every byte in compiler and file sessions.
"""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import NamedTuple

if __package__:
    from .process import ProcessLimit, run
else:
    from process import ProcessLimit, run


ROOT = Path(__file__).resolve().parent.parent


class Case(NamedTuple):
    name: str
    flags: tuple = ()
    source: bytes = b""
    status: int = 0


def programs():
    # Some language examples are supported by the parser only.
    parse_only = {"advance", "gap", "meter", "mid", "pipeline", "transfer"}
    for folder in ("examples", "apps", "benchmarks/workloads"):
        for path in sorted((ROOT / folder).glob("[!.]*.slop")):
            name = str(path.relative_to(ROOT))
            source = path.read_bytes()
            yield Case(name, ("--tree",), source)
            yield Case(name, ("--spans",), source)
            status = int(folder == "examples" and path.stem in parse_only)
            if folder == "benchmarks/workloads":
                yield Case(name, (), source)
                yield Case(name, ("--index",), source)
            else:
                flags = ("--root", ".", "--file", name)
                yield Case(name, flags, status=status)
                yield Case(name, (*flags, "--index", "--json"), status=status)
    for name, status in (("wc", 0), ("log_offsets", 1)):
        source = (ROOT / f"examples/{name}.slop").read_bytes()
        yield Case(name, ("--target", "native"), source)
        yield Case(name, ("--target", "wasm32-wasi", "--json"), source, status)


def diagnostics():
    prefix = "// 茶\r\n".encode()
    for name, source in (
        ("empty", b""),
        ("bad UTF-8", prefix + b"// \xe2\x82!"),
        ("NUL", prefix + b"fn main()->Unit = ()\0"),
        ("bad escape", br'fn main()->Unit = print_line("bad\q")'),
        ("unterminated", b'fn main()->Unit = print_line("abc'),
        ("unexpected EOF", prefix + b'fn main()->Unit = print_line("x"\r\n'),
        ("newline", b"fn main()->usize = 1\n + 2"),
        ("nesting", b"fn main()->usize = " + b"(" * 520 + b"0" + b")" * 520),
    ):
        for flags in ((), ("--json",), ("--tree",), ("--tree", "--json"), ("--spans",)):
            yield Case(name, flags, source, 1)

    chain = b"".join(b"fn f%d()->Unit = f%d()\n" % (n, n+1) for n in range(20))
    for name, source in (
        ("tree depth", b"fn main()->usize = " + b"+".join([b"1"] * 510)),
        ("stdin import", b"use lib.{f}\nfn main()->Unit = f()"),
        ("missing effect", b"fn main()->Unit !{} = f()\nfn f()->Unit = print_num(0)"),
        ("long effect path", b"fn main()->Unit !{} = f0()\n" + chain + b"fn f20()->Unit = print_num(0)"),
        ("nested result", b"type Box[T] = {value:T}\nfn f(x:Result[Box[usize],Bytes])->Unit = ()\n"
                          b"fn main()->Unit = f(false)"),
        ("nested vector", b"type Box[T] = {value:T}\nfn f(in x:Vec[Box[usize]])->Unit = ()\n"
                          b"fn main()->Unit = { let xs=Vec[Box[Bytes]]()\n f(xs) }"),
        ("missing arm", b"type Flag = Yes | No\nfn main()->usize = match Yes { Yes => 1 }"),
        ("receiver", b"fn f(self:Bytes)->Bool = starts_with(true,\"x\")\nfn main()->Unit = ()"),
        ("live view", b"fn main()->Unit = { let mut xs=Vec[usize]()\n let v=xs.view()\n"
                      b" xs.push(0)\n print_num(v.len) }"),
        ("moved", b"fn main()->Unit = { let xs=Vec[usize]()\n let ys=move(xs)\n print_num(xs.len) }"),
    ):
        for flags in ((), ("--json",), ("--index", "--json")):
            yield Case(name, flags, prefix + source, 1)
    for flags in (("--json", "--json"), ("--tree", "--index"), ("--spans", "--file", "x"),
                  ("--session",), ("--file",), ("--overlay-stdin",), ("--target", "unknown")):
        yield Case("usage", flags, status=2)


def edits():
    # Vary the inferred generic argument, then edit the value or syntax.
    declarations = b"pub type Box[T] = {value:T}\r\npub fn unwrap[T](x:Box[T])->T = x.value\r\n"
    yield Case("public declarations", ("--spans",), declarations)
    yield Case("public declarations", ("--tree",), declarations)
    for typ, value, wrong in (("usize", "42", "false"), ("Bool", "true", "0"),
                              ("Bytes", '"茶??="', "1"), ("f64", "1.2e-3", "true")):
        call = f"unwrap(Box[{typ}]({value}))"
        for label, body, status in (("original", call, 0), ("expression", f"if true then {call} else {value}", 0),
                                    ("argument", call.replace(value, wrong), 1),
                                    ("truncated", call[:-1], 1)):
            source = declarations + f"fn get()->{typ} = {body}\nfn main()->Unit = ()".encode()
            for flags in ((), ("--json",), ("--index",)):
                yield Case(f"{typ} {label}", flags, source, status)


def frames(*sources):
    return b"".join(b"%d\n" % len(source) + source for source in sources)


def modules(directory):
    entry = directory / "main.slop"
    lib = directory / "lib.slop"
    base = b"use lib.{id}\nfn value()->usize = id[usize](1)\nfn main()->Unit = print_num(value())"
    entry.write_bytes(base)
    lib.write_bytes(b"pub fn id[T](x:T)->T = x\nfn hidden()->Unit = ()\n")
    file = ("--file", str(entry), "--root", str(directory))
    overlay = (*file, "--overlay-stdin")
    changed = base.replace(b"(1)", b"(2+3)")
    invalid = base.replace(b"(1)", b"(false)")
    yield Case("import", file)
    yield Case("implicit root", ("--file", str(entry)))
    for name, flags in (
        ("missing entry", ("--file", str(directory / "absent.slop"))),
        ("invalid root", ("--file", str(entry), "--root", str(lib))),
        ("outside root", ("--file", str(ROOT / "examples/hello.slop"), "--root", str(directory))),
        ("directory entry", ("--file", str(directory))),
    ):
        yield Case(name, (*flags, "--json"), status=1)
    yield Case("overlay", overlay, changed)
    yield Case("overlay index", (*overlay, "--index"), changed)
    for name, source in (("private", base.replace(b"{id}", b"{id,hidden}")),
                         ("missing", base.replace(b"lib.", b"missing.")),
                         ("wrong type", invalid)):
        yield Case(name, overlay, source, 1)
        yield Case(name, (*overlay, "--json"), source, 1)
    session = frames(b"fn broken(", base, base, changed, invalid, base + b"\0",
                     base.replace(b"value", b"answer"), base)
    yield Case("file session", ("--session", *overlay), session)
    for name, dependency in (
        ("cycle", b"use main.{value}\npub fn id[T](x:T)->T = x"),
        ("dependency syntax", b"pub fn id[T]("),
        ("dependency UTF-8", b"// \xff"),
        ("specialization", "// 茶\r\npub fn id[T](x:T)->T = false\r\n".encode()),
    ):
        lib.write_bytes(dependency)
        yield Case(name, file, status=1)
        yield Case(name, (*file, "--json"), status=1)


def compiler_session():
    base = b"""type Token = Eof(usize)
fn next_token(src:Bytes,i:usize)->Token = Eof(i)
fn parse(mut self:Parser)->Unit = finish(mark(),"file")
fn compile(mut self:Compiler)->Unit = write("ok")
"""
    flags = ("--compiler", "--session")
    data = frames(b"", base, base, base.replace(b"Eof(i)", b"Eof(i+0)"),
                  base.replace(b'"ok"', b"false"), base)
    yield Case("compiler session", flags, data)
    yield Case("legacy record name", ("--compiler",), base + b"type CompilerState = {v:usize}\n")
    yield Case("empty frame", flags, b"\n", 2)
    yield Case("frame count overflow", flags, b"99999999999999999999999999\n", 2)
    yield Case("truncated after recovery", flags, data + b"6\nb", 2)
    yield Case("truncated frame", flags, b"5\nab", 2)
    yield Case("invalid frame", flags, b"1\r\nx", 2)


def compare(case, reference, compiler):
    def invoke(binary):
        result = run([binary, *case.flags], cwd=ROOT, data=case.source)
        if result.returncode != case.status:
            raise ValueError(f"{binary} exited {result.returncode}, expected {case.status}, "
                             f"stderr {result.stderr[:240]!r}")
        output = result.stdout
        if not case.status and not output:
            raise ValueError(f"{binary} returned no output")
        return output, result.stderr

    expected = invoke(reference)
    actual = invoke(compiler)
    for label, old, new in zip(("stdout", "stderr"), expected, actual):
        if old != new:
            at = next((i for i, pair in enumerate(zip(old, new)) if pair[0] != pair[1]),
                      min(len(old), len(new)))
            raise ValueError(f"{label} differs at byte {at}\n"
                             f"reference {old[at:at+120]!r}\ncompiler  {new[at:at+120]!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--compiler", type=Path, required=True)
    args = parser.parse_args()
    reference, compiler = args.reference.resolve(), args.compiler.resolve()
    count = 0
    with TemporaryDirectory(prefix="slop parity ") as work:
        for group in (programs(), diagnostics(), edits(), modules(Path(work)), compiler_session()):
            for case in group:
                try:
                    compare(case, reference, compiler)
                except (OSError, ProcessLimit, ValueError) as error:
                    print(f"{case.name} {' '.join(case.flags)}\n{error}", file=sys.stderr)
                    return 1
                count += 1
    print(f"Both compilers matched on {count} CLI cases.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
