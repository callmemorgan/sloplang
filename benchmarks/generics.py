"""Measure one optional-value helper reused at one through four concrete types."""

import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory

from .encodings import counters
from .python.slopc import compile_source
from .tokens import ROOT


# Only the definition and the name suffixes change. The first concrete
# version needs no suffix. Both sides include the helper and complete main.
TYPES = (
    ("usize", "", "size", "s.len", "print_num(get{key}(size,7))"),
    ("Bytes", "S", "data", "s", 'print_line(get{key}(data,"empty"))'),
    ("u8", "B", "byte", "s[0]", "print_num(widen(get{key}(byte,255)))"),
    ("Bool", "F", "flag", "s[0]==65", "print_num(if get{key}(flag,false) then 1 else 0)"),
)


def helper(t, key, params):
    return f"""type Option{key}{params} = None{key} | Some{key}({t})
fn get{key}{params}(v:Option{key}{params},fallback:{t})->{t} = match v {{
  None{key} => fallback,
  Some{key}(x) => x
}}

"""


def program(count, generic):
    prefix = helper("T", "", "[T]") if generic else ""
    body = "fn main(in s:[u8])->Unit = {\n"
    for typ, suffix, variable, value, output in TYPES[:count]:
        key = "" if generic else suffix
        if not generic:
            prefix += helper(typ, key, "")
        body += f"  let {variable} = if s.len>0 then Some{key}({value}) else None{key}\n"
        body += "  " + output.format(key=key) + "\n"
    return prefix + body + "}\n"


def verify(src, count):
    data = src.encode()
    native = subprocess.check_output([ROOT / "build/slopc"], input=data, timeout=10)
    sizes = {}
    with TemporaryDirectory() as folder:
        exe = Path(folder) / "app"
        for backend, c in (("slop", native), ("python", compile_source(data).encode())):
            subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O2", "-s",
                            "-Ibootstrap", "-pthread", "-x", "c", "-", "-lm", "-o", exe],
                           cwd=ROOT, input=c, check=True, timeout=60)
            sizes[backend] = exe.stat().st_size
            for sample in (b"", b"A", b"data", b"\x00\xff"):
                answers = (str(len(sample) if sample else 7).encode(), sample or b"empty",
                           str(sample[0] if sample else 255).encode(), b"1" if sample[:1] == b"A" else b"0")
                expected = b"\n".join(answers[:count]) + b"\n"
                run = subprocess.run([exe], input=sample, check=True, capture_output=True, timeout=5)
                if run.stdout != expected or run.stderr:
                    raise ValueError(f"{backend} returned {run.stdout!r}, {run.stderr!r} for {src}")
    return sizes


def measure(encoders, check=False):
    rows = []
    for n in range(1, len(TYPES) + 1):
        for mode in ("separate", "generic"):
            src = program(n, mode == "generic")
            row = {"types": n, "mode": mode, "tokens": {k: count(src) for k, count in encoders.items()}}
            if check:
                row["stripped_bytes"] = verify(src, n)
            rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="build with both compilers and test empty and nonempty inputs")
    parser.add_argument("--extended", action="store_true", help="also use the four pinned external tokenizers")
    parser.add_argument("--json", action="store_true", help="include stripped sizes when checking")
    args = parser.parse_args()
    encoders = counters(args.extended)
    rows = measure(encoders, args.check)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print("Source tokens for separate definitions -> one generic definition")
        print(f"{'Tokenizer':27} " + " ".join(f"{n:>8} type{'s' if n>1 else ' '}" for n in range(1, len(TYPES)+1)))
        for name in encoders:
            pairs = zip(rows[::2], rows[1::2])
            print(f"{name:27} " + " ".join(f"{a['tokens'][name]:6} -> {b['tokens'][name]:4}" for a, b in pairs))
