"""Compile a function together with code that feeds it inputs.

The harness is ordinary Slop, added to a copy of the entry file in memory.
That gives it access to private functions and types, and the compiler still
checks every type, loan and effect in it. The source on disk never changes.

Most functions run in one process that answers many requests. A function that
can write to stdout or stderr gets a new process for each input, so that its
own output can be told apart. So does a function that can run only once in a
process, such as one that makes a word heap.
"""

from contextlib import ExitStack
from dataclasses import dataclass, field
from itertools import count
import json
import math
import os
from pathlib import Path
import re
import secrets
import select
import signal
import subprocess
import sys
import tempfile
import time

from .syntax import BYTES, INTEGERS, Rejected, Unsupported, explain, native
from .values import Case, Record, UNIT, bits, from_bits

if os.name == "nt":
    import ctypes
    from ctypes import wintypes
    import msvcrt
    from lab import win32
    from tools import win_job

    peek = win_job.kernel.PeekNamedPipe
    peek.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID,
                     ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)

    def pipe_read(stream):
        """Return available bytes, None if waiting, or b'' at EOF. Each pipe has only this reader."""
        size = wintypes.DWORD()
        if not peek(msvcrt.get_osfhandle(stream.fileno()), None, 0, None, ctypes.byref(size), None):
            error = ctypes.get_last_error()
            if error in (109, 232):  # ERROR_BROKEN_PIPE or ERROR_NO_DATA
                return b""
            raise ctypes.WinError(error)
        return stream.read(min(size.value, 65536)) if size.value else None
else:
    import resource


PREFIX = "Slop runtime error: "
# The harness owns main and returns zero. Assertions always exit with 2.
RECURSION_EXIT, RESOURCE_EXIT = 80, 81
# A random input must never reach the file system, another program or the clock.
# The compiler checks this, because each generated caller declares these effects.
SAFE = ("alloc", "state")
ON_REQUEST = ("io", "parallel")
NOUNS = {"fs": "files", "process": "other programs", "clock": "the clock", "env": "environment variables",
         "args": "the program's arguments"}
MEMORY = 4 << 30
# The limit for what one process writes, both the text it prints and its results
OUTPUT = 8 << 20
TOO_MUCH = f"it wrote more than {OUTPUT >> 20} MiB"
# The limit for one input counts processor time, up to this many times as long on the clock.
PATIENCE = 20

# Darwin has no prlimit. Set the limits in a fresh interpreter before
# exec, without running Python in the forked child of a threaded caller.
DARWIN_LAUNCH = """
import os, resource, sys
for limit, size in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, int(sys.argv[2])),
                    (resource.RLIMIT_CPU, int(sys.argv[3]))):
    soft, hard = resource.getrlimit(limit)
    size = min(size, hard) if hard != resource.RLIM_INFINITY else size
    resource.setrlimit(limit, (min(size, soft) if soft != resource.RLIM_INFINITY else size, size))
os.execv(sys.argv[1], [sys.argv[1]])
"""


def darwin_usage(pid):
    """Return resident bytes and CPU seconds from Darwin's proc_taskinfo."""
    import ctypes
    lib = ctypes.CDLL(None)
    # PROC_PIDTASKINFO begins with virtual size, resident size and user
    # and system times in Mach ticks. The entire structure is 96 bytes.
    info = (ctypes.c_uint64 * 12)()
    scale = (ctypes.c_uint32 * 2)()
    if (lib.proc_pidinfo(pid, 4, 0, info, ctypes.sizeof(info)) != ctypes.sizeof(info)
            or lib.mach_timebase_info(scale) or not scale[1]):
        return None
    return info[1], (info[2] + info[3]) * scale[0] / scale[1] / 1e9


@dataclass(frozen=True, slots=True)
class Finished:
    """The function returned. The outcome gives out, each writable parameter and any stream."""

    outcome: dict


@dataclass(frozen=True, slots=True)
class Stopped:
    """The program stopped. The reason is its own message, or the signal that ended it."""

    reason: str
    recursion: bool = False


@dataclass(frozen=True, slots=True)
class Undecided:
    """The run hit a limit of time or memory. That is no verdict on the function."""

    reason: str
    resource: bool = field(default=False, compare=False)


class Writer:
    """Generate the Slop code that reads and writes each type."""

    def __init__(self, program, prefix, effects):
        self.program, self.prefix, self.effects = program, prefix, ",".join(effects)
        self.lines, self.readers, self.writers, self.busy = [], {}, {}, set()
        self.numbers = count()

    def spell(self, ty):
        """Write a type in the entry file, importing it there if its module exports it."""
        if ty.kind == "slice":
            return f"Vec[{self.spell(ty.args[0])}]"
        name = ty.name
        if ty.decl is not None:
            seen = self.program.entry.types.get(ty.decl.name)
            if seen is not ty.decl:
                raise Unsupported(f"import the type {ty.decl.name} into {self.program.path.name} to test this function")
            name = ty.decl.name
        return name + (f"[{','.join(map(self.spell, ty.args))}]" if ty.args else "")

    def owns(self, ty):
        """Decide whether a value has an owner, so that it can't simply be copied."""
        if ty.kind in ("vec", "byte_vec", "slice"):
            return True
        if ty.kind == "record":
            return any(map(self.owns, self.program.fields(ty).values()))
        return ty.kind == "result" and self.owns(ty.args[0])

    def visible(self, ty, reading):
        """Reject a record that this file can't build or look into."""
        decl = ty.decl
        if decl is None or ty.kind != "record":
            return
        here = decl.module is self.program.entry
        if decl.node.kind == "opaque_record" and not here:
            raise Unsupported(f"only the module that defines {ty} can see inside it")
        if reading and decl.node.kind == "private_record" and not here:
            raise Unsupported(f"only the module that defines {ty} can create one")
        if reading and not here and decl.module.path.is_relative_to(self.program.std_root) and self.owns(ty):
            raise Unsupported(f"{ty} has rules that its type doesn't state, so random contents would be invalid")

    def enter(self, ty):
        if ty in self.busy:
            raise Unsupported(f"{ty} contains itself")
        self.busy.add(ty)

    def reader(self, ty):
        """The name of a function that reads one value and moves past it."""
        if ty in self.readers:
            return self.readers[ty]
        self.visible(ty, True)
        self.enter(ty)
        name = f"{self.prefix}read{next(self.numbers)}"
        head, kind = f"fn {name}(src:Bytes,mut at:usize)->{self.spell(ty)} = ", ty.kind
        number = f"{self.prefix}number(src,mut at)"
        if kind == "int":
            if ty.name == "usize":
                code = number
            elif INTEGERS[ty.name][0] == 0:
                code = f"{ty.name}({number})"
            else:
                # The magnitude of the smallest value doesn't fit, so negative numbers arrive one too large.
                code = (f"{{\n  let minus=starts_with(src,at,\"-\")\n  if minus {{ at=at+1 }}\n  let n={ty.name}({number})\n"
                        f"  if minus then {ty.name}(0)-n-{ty.name}(1) else n\n}}")
        elif kind == "bool":
            code = f"{number}==1"
        elif kind == "real":
            code = f"{{\n  let low={number}\n  let high={number}\n  real_bits(low,high)\n}}"
        elif kind == "bytes":
            code = f"{{\n  let n={number}\n  let start=at\n  at=at+n+1\n  src[start..start+n]\n}}"
        elif kind == "record":
            fields = list(self.program.fields(ty).values())
            code = "{\n" + "".join(self.take(f"f{i}", part) for i, part in enumerate(fields))
            parts = ",".join(f"move(f{i})" if self.owns(part) else f"f{i}" for i, part in enumerate(fields))
            code += f"  {self.spell(ty)}({parts})\n}}"
        elif kind in ("union", "result"):
            cases = list(self.program.variants(ty).items())
            code = f"{{\n  let tag={number}\n"
            for i, (label, payload) in enumerate(cases):
                if payload is not None and self.owns(payload):
                    raise Unsupported(f"can't create a {ty} that owns a vector")
                value = "" if payload is None or payload.kind == "unit" else f"{self.reader(payload)}(src,mut at)"
                last = i == len(cases) - 1
                code += f"  {'' if last else f'if tag=={i} {{ return '}{label}({value}){'' if last else ' }'}\n"
            code += "}"
        else:
            raise Unsupported(f"can't generate a value of type {ty}")
        self.busy.discard(ty)
        self.lines.append(head + code)
        self.readers[ty] = name
        return name

    def filler(self, ty):
        """The name of a function that reads the items of a vector into an empty one."""
        key = "fill", ty
        if key not in self.readers:
            self.enter(key)
            name = f"{self.prefix}fill{next(self.numbers)}"
            if ty.kind == "byte_vec":
                code = f"  let data={self.reader(BYTES)}(src,mut at)\n  vec_extend(mut dst,data)\n"
            else:
                item = ty.args[0]
                value = "move(x)" if self.owns(item) else "x"
                code = (f"  let n={self.prefix}number(src,mut at)\n  for i in 0..n {{\n  {self.take('x', item)}"
                        f"    dst.push({value})\n  }}\n")
            self.lines.append(f"fn {name}(src:Bytes,mut at:usize,mut dst:{self.spell(ty)})->Unit = {{\n{code}}}")
            self.busy.discard(key)
            self.readers[key] = name
        return self.readers[key]

    def take(self, name, ty, mutable=False):
        """Statements that read a value into a new local."""
        if ty.kind in ("vec", "slice", "byte_vec"):
            empty = "byte_vec()" if ty.kind == "byte_vec" else f"{self.spell(ty)}()"
            return f"  let mut {name}={empty}\n  {self.filler(ty)}(src,mut at,mut {name})\n"
        return f"  let {'mut ' if mutable or self.owns(ty) else ''}{name}={self.reader(ty)}(src,mut at)\n"

    def writer(self, ty):
        """The name of a function that writes one value to a buffer."""
        if ty in self.writers:
            return self.writers[ty]
        self.visible(ty, False)
        self.enter(("write", ty))
        name, kind = f"{self.prefix}write{next(self.numbers)}", ty.kind
        number = f"{self.prefix}put"
        mode = "in " if self.owns(ty) or kind == "slice" else ""
        if kind == "int":
            if INTEGERS[ty.name][0] == 0:
                code = f"{number}(dst,{'v' if ty.name == 'usize' else 'usize(v)'})"
            else:
                code = (f"if v<{ty.name}(0) then {{\n  buf_push(dst,45)\n  {number}(dst,usize(-(v+{ty.name}(1))))\n"
                        f"}} else {number}(dst,usize(v))")
        elif kind == "bool":
            code = f"{number}(dst,if v then 1 else 0)"
        elif kind == "real":
            code = f"{{\n  {number}(dst,real_lo(v))\n  {number}(dst,real_hi(v))\n}}"
        elif kind == "bytes":
            code = f"{{\n  {number}(dst,v.len)\n  buf_append(dst,v)\n  buf_push(dst,32)\n}}"
        elif kind == "byte_vec":
            code = f"{{\n  let data=vec_bytes(v)\n  {self.writer(BYTES)}(dst,data)\n}}"
        elif kind in ("vec", "slice"):
            code = (f"{{\n  {number}(dst,v.len)\n  for i in 0..v.len {{ {self.writer(ty.args[0])}(dst,v[i]) }}\n}}")
        elif kind == "record":
            code = "{\n" + "".join(f"  {self.writer(part)}(dst,v.{field})\n"
                                   for field, part in self.program.fields(ty).items()) + "}"
        elif kind == "union":
            arms = []
            for i, (label, payload) in enumerate(self.program.variants(ty).items()):
                body = f"{number}(dst,{i})"
                if payload is not None:
                    body = f"{{\n    {body}\n    {self.writer(payload)}(dst,{self.prefix}x)\n  }}"
                arms.append(f"  {label}{'' if payload is None else f'({self.prefix}x)'} => {body}")
            code = "match v {\n" + ",\n".join(arms) + "\n}"
        elif kind == "result" and not self.owns(ty):
            code = f"match v {{\n{self.outcomes(ty)}\n}}"
        elif kind == "unit":
            code = "()"
        else:
            raise Unsupported(f"can't read a result of type {ty}")
        self.busy.discard(("write", ty))
        self.lines.append(f"fn {name}(dst:Buffer,{mode}v:{self.spell(ty)})->Unit = {code}")
        self.writers[ty] = name
        return name

    def outcomes(self, ty):
        arms = []
        for i, (label, payload) in enumerate(self.program.variants(ty).items()):
            unit = payload.kind == "unit"
            save = "" if unit else f"\n    {self.writer(payload)}(dst,{self.prefix}x)"
            arms.append(f"  {label}{'' if unit else f'({self.prefix}x)'} => {{\n    {self.prefix}put(dst,{i}){save}\n  }}")
        return ",\n".join(arms)

    def function(self, fn, index):
        """Read the arguments of one function, call it and write what it leaves."""
        code, args = "", []
        for i, (name, ty) in enumerate(fn.params.items()):
            mode = fn.modes[name]
            code += self.take(f"a{i}", ty, mode == "mut")
            args.append(f"mut a{i}" if mode == "mut" else f"a{i}")
        spelled = fn.decl.name
        if fn.types:
            spelled += f"[{','.join(map(self.spell, fn.types.values()))}]"
        call = f"{spelled}({','.join(args)})"
        saves = "".join(f"  {self.writer(fn.params[name])}(dst,a{i})\n"
                        for i, name in enumerate(fn.params) if fn.modes[name] == "mut")
        if fn.result.kind == "unit":
            code += f"  {call}\n"
        elif fn.result.kind == "result" and self.owns(fn.result):
            code += f"  match {call} {{\n{self.outcomes(fn.result)}\n  }}\n"
        else:
            code += f"  let answer={call}\n  {self.writer(fn.result)}(dst,answer)\n"
        self.lines.append(f"fn {self.prefix}case{index}(src:Bytes,mut at:usize,dst:Buffer)->Unit !{{{self.effects}}} = "
                          f"{{\n{code}{saves}}}")


LIBRARY = """
fn {p}number(src:Bytes,mut at:usize)->usize = {{
  let start=at
  let end=skip_range(src,start,48,57)
  at=end+1
  parse_num(src[start..end])
}}
fn {p}put(dst:Buffer,n:usize)->Unit = {{
  buf_append(dst,number_text(n))
  buf_push(dst,32)
}}
"""

MAIN = """
fn {p}batch()->Bool = {{
  let head=stdin_chunk(12)
  if head.len<12 {{ return false }}
  let size=parse_num(head)
  let inbox=buffer()
  while buf_size(inbox)<size decreases size-buf_size(inbox) {{
    let left=size-buf_size(inbox)
    let part=stdin_chunk(if left<65536 then left else 65536)
    if part.len==0 {{ return false }}
    buf_append(inbox,part)
  }}
  let src=buf_take_bytes(inbox)
  let mut at=0
  let mark={p}text(src,mut at)
  let count={p}number(src,mut at)
  for i in 0..count {{
    scratch {{
      let which={p}number(src,mut at)
      let dst=buffer()
{cases}
      print_bytes(mark)
      write_num(buf_size(dst))
      write_byte(32)
      buf_write(dst)
      flush_stdout()
    }}
  }}
  true
}}
fn {p}text(src:Bytes,mut at:usize)->Bytes = {{
  let n={p}number(src,mut at)
  let start=at
  at=at+n+1
  src[start..start+n]
}}
fn main()->Unit = {{
  let mut fuel=usize_max()
  while fuel>0 decreases fuel {{
    let mut more=false
    scratch {{ more={p}batch() }}
    fuel=if more then fuel-1 else 0
  }}
}}
"""


def write_value(program, value, ty):
    """Encode a value for the reader of its type."""
    kind = ty.kind
    if kind == "int":
        return b"%d " % value if value >= 0 else b"-%d " % (-value - 1)
    if kind == "bool":
        return b"1 " if value else b"0 "
    if kind == "real":
        pattern = bits(value)
        return b"%d %d " % (pattern & 0xFFFFFFFF, pattern >> 32)
    if kind in ("bytes", "byte_vec"):
        return b"%d %s " % (len(value), value)
    if kind in ("vec", "slice"):
        return b"%d " % len(value) + b"".join(write_value(program, item, ty.args[0]) for item in value)
    if kind == "record":
        return b"".join(write_value(program, v, t) for v, t in zip(value.values, program.fields(ty).values()))
    if kind in ("union", "result"):
        cases = program.variants(ty)
        payload = cases[value.label]
        head = b"%d " % list(cases).index(value.label)
        return head if payload is None else head + write_value(program, value.payload, payload)
    return b""


class Reply:
    """Read back what the writers wrote."""

    def __init__(self, program, data):
        self.program, self.data, self.at = program, data, 0

    def number(self):
        end = self.data.index(b" ", self.at)
        text, self.at = self.data[self.at:end], end + 1
        return -int(text[1:]) - 1 if text[:1] == b"-" else int(text)

    def value(self, ty):
        kind = ty.kind
        if kind == "int":
            return self.number()
        if kind == "bool":
            return self.number() == 1
        if kind == "real":
            low = self.number()
            return from_bits(self.number() << 32 | low)
        if kind in ("bytes", "byte_vec"):
            size = self.number()
            start, self.at = self.at, self.at + size + 1
            return self.data[start:start+size]
        if kind in ("vec", "slice"):
            return tuple([self.value(ty.args[0]) for _ in range(self.number())])
        if kind == "record":
            return Record(ty, tuple([self.value(part) for part in self.program.fields(ty).values()]))
        if kind in ("union", "result"):
            label, payload = list(self.program.variants(ty).items())[self.number()]
            return Case(ty, label, None if payload is None else self.value(payload))
        return UNIT


# Built-in names that the code above uses. A file with its own meaning for one can't hold a test program.
NEEDED = {"Buffer", "buf_append", "buf_push", "buf_size", "buf_take_bytes", "buf_write", "buffer", "byte_vec", "flush_stdout",
          "number_text", "parse_num", "print_bytes", "real_bits", "real_hi", "real_lo", "skip_range", "starts_with", "stdin_chunk",
          "usize_max", "vec_bytes", "vec_extend", "write_byte", "write_num"}


class Harness:
    """A compiled program that calls the function under test and any helpers its contract needs."""

    def __init__(self, program, functions, *, timeout=1000, cc=None):
        self.program, self.functions, self.timeout = program, list(functions), timeout / 1000
        self.cc = cc or os.environ.get("CC") or "cc"
        self.mark = secrets.token_hex(12).encode()
        self.cleanup = ExitStack()
        self.work = self.cleanup.enter_context(win32.workspace() if os.name == "nt" else tempfile.TemporaryDirectory(prefix=".slop-fuzz-"))
        self.process = self.errors = None
        self.effects = list(SAFE)
        # Whether each input needs a process of its own
        self.alone = False
        try:
            self.build()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.stop()
        self.cleanup.close()

    @property
    def writes(self):
        """Decide whether the function can write to stdout or stderr."""
        return "io" in self.effects

    # Building

    def source(self):
        entry = self.program.entry
        taken = sorted(NEEDED & (entry.functions.keys() | entry.types.keys() | entry.labels.keys()))
        if taken:
            raise Unsupported(f"the test program needs the built-in {taken[0]}, but this file has its own {taken[0]}. Rename yours")
        prefix = "fz_"
        while prefix.encode() in entry.source:
            prefix = "fz" + secrets.token_hex(3) + "_"
        writer = Writer(self.program, prefix, self.effects)
        for i, fn in enumerate(self.functions):
            writer.function(fn, i)
        kept = bytearray(entry.source)
        main = entry.functions.get("main")
        if main is not None and main.module is entry:
            # Blank it out so that every other position in a diagnostic stays right.
            lo, hi = main.outer.start, main.outer.end
            kept[lo:hi] = re.sub(rb"[^\n]", b" ", kept[lo:hi])
        cases = "\n".join(f"      if which=={i} {{ {prefix}case{i}(src,mut at,dst) }}" for i in range(len(self.functions)))
        code = "\n".join(writer.lines) + LIBRARY.format(p=prefix) + MAIN.format(p=prefix, cases=cases)
        return bytes(kept) + b"\n" + code.encode()

    def translate(self):
        program = self.program
        command = [program.compiler, "--json", "--no-verify", "--file", program.path, "--root", program.root,
                   "--std-root", program.std_root, "--overlay-stdin"]
        run = native(command, self.source())
        if not run.returncode:
            return run.stdout, None
        try:
            return None, json.loads(run.stderr)
        except ValueError:
            raise Rejected(run.stderr.decode(errors="replace").strip()[:2000]) from None

    def runtime(self):
        """Instrument private headers only. The proof models pin the originals byte for byte."""
        headers = self.program.project / "bootstrap"
        work = Path(self.work)
        runtime = (headers / "runtime.h").read_bytes().replace(b"\r\n", b"\n")
        guard = b"static inline void require(bool ok, const char *reason) {\n    if (!ok) slop_fail_check(reason);"
        if runtime.count(guard) != 1:
            raise Rejected("cannot find the runtime check for generated inputs")
        checked = b'#include "fuzz_limits.h"\n' + guard.replace(b"slop_fail_check", b"slop_fail_requirement")
        (work / "runtime.h").write_bytes(runtime.replace(guard, checked))
        # The generated core uses the assertion helper for its own byte limit.
        # Route just the literal check through require. Quoted includes find
        # core.h beside byte_search.h, which in turn lives beside system.h.
        core, count = re.subn(rb'sl_core_require\((\w+), SL_BYTES\("byte string too large"\)\)',
                              rb'require(\1, "byte string too large")', (headers / "core.h").read_bytes())
        if count != 1:
            raise Rejected("cannot find the byte string limit for generated inputs")
        (work / "core.h").write_bytes(core)
        for name in ("system.h", "byte_search.h"):
            (work / name).write_bytes((headers / name).read_bytes())

    def build(self):
        code, problem = self.translate()
        while problem and problem.get("code") == "missing_effect" and problem["expected"] in ON_REQUEST and (
                problem["expected"] not in self.effects):
            self.effects.append(problem["expected"])
            code, problem = self.translate()
        if problem:
            self.refuse(problem)
        for name in ("stdout", "stderr"):
            if self.writes and any(name in fn.params for fn in self.functions):
                raise Unsupported(f"rename the parameter {name}, because a contract uses that name for what a function prints")
        if any(fn.modes.get("out") == "mut" for fn in self.functions):
            raise Unsupported("rename the parameter out, because a test uses that name for the result")
        self.alone = self.writes
        self.binary = Path(self.work) / ("program.exe" if os.name == "nt" else "program")
        self.runtime()
        flags = ["-O1", f"-DSLOP_RECURSION_EXIT={RECURSION_EXIT}", f"-DSLOP_RESOURCE_EXIT={RESOURCE_EXIT}"]
        try:
            if os.name == "nt":
                # Quoted headers next to the translation win, without shadowing MinGW's <process.h>.
                source = self.binary.with_suffix(".c")
                source.write_bytes(code)
                command = [*win32.cc(), *flags, source, *win32.LIBRARIES, "-o", self.binary]
                with win_job.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   cwd=self.work, env=dict(os.environ, TEMP=self.work, TMP=self.work,
                                                          ZIG_LOCAL_CACHE_DIR=self.work + "\\cache")) as process:
                    output, errors = process.communicate()
                    run = subprocess.CompletedProcess(command, process.returncode, output, errors)
            else:
                # Search our private headers first, even for compilers that don't
                # search the current directory when reading C from standard input.
                cc = os.path.abspath(self.cc) if os.sep in self.cc else self.cc
                run = subprocess.run([cc, "-std=c11", "-pthread", *flags, "-I", ".", "-I", self.program.project / "bootstrap",
                                      "-x", "c", "-", "-lm", "-o", self.binary], input=code, capture_output=True,
                                     check=False, cwd=self.work, env=dict(os.environ, TMPDIR=self.work))
        except OSError as exc:
            raise Unsupported(f"cannot run the C compiler {self.cc}: {exc.strerror}") from exc
        if run.returncode:
            raise Rejected("the C compiler failed: " + run.stderr.decode(errors="replace").strip()[:2000])

    def refuse(self, problem):
        names = " or ".join(fn.name for fn in self.functions)
        entry = self.program.entry
        ours = os.path.realpath(problem.get("file", "")) == os.path.realpath(entry.path) and (
            problem.get("start", 0) >= len(entry.source))
        if problem.get("code") == "missing_effect" and ours:
            effect = problem["expected"]
            raise Unsupported(f"{names} can reach {NOUNS.get(effect, effect)}, so it can't run on random inputs")
        if ours:
            raise Unsupported(f"can't call {names} from a test ({explain(problem, False)})")
        raise Rejected(explain(problem))

    # Running

    def start(self, inputs):
        self.inbox, self.allowance, self.answered = bytearray(), 0, 0
        command = [self.binary]
        if sys.platform in ("darwin", "win32"):
            cores = (os.cpu_count() or 1) if "parallel" in self.effects else 1
            seconds = math.ceil(inputs * self.timeout * cores) + 1
            if os.name == "nt":
                self.errors = bytearray()
                self.process = win_job.Popen(command, seconds=seconds, memory=MEMORY >> 20,
                                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                             cwd=self.work, env={"SystemRoot": os.environ["SystemRoot"], "PATH": ""}, bufsize=0)
                return
            command = [sys.executable, "-I", "-S", "-c", DARWIN_LAUNCH, self.binary, str(OUTPUT), str(seconds)]
        self.errors = tempfile.TemporaryFile(dir=self.work)
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors, cwd=self.work,
            env={"PATH": "/nonexistent", "LC_ALL": "C"}, start_new_session=True, bufsize=0)
        if sys.platform == "darwin":
            return
        # It is still waiting for its first request. Leave no core file after a crash, and
        # turn runaway growth into an error message.
        for limit, size in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_AS, MEMORY), (resource.RLIMIT_FSIZE, OUTPUT)):
            most = resource.getrlimit(limit)[1]
            size = size if most == resource.RLIM_INFINITY else min(size, most)
            resource.prlimit(self.process.pid, limit, (size, size))

    def allow(self, inputs):
        """Let the program use enough processor time for some more inputs.

        This tool stops a slow program itself. If something kills the tool first, the
        limit ends a program that would otherwise run for good.
        """
        cores = os.cpu_count() or 1 if "parallel" in self.effects else 1
        self.allowance += inputs * self.timeout * cores + 1
        most = resource.getrlimit(resource.RLIMIT_CPU)[1]
        allowance = math.ceil(self.allowance)
        try:
            resource.prlimit(self.process.pid, resource.RLIMIT_CPU,
                             (allowance if most == resource.RLIM_INFINITY else min(allowance, most), most))
        except ProcessLookupError:
            pass

    def stop(self):
        process, self.process = self.process, None
        if process is None:
            return None
        if os.name == "nt":
            with process:
                process.close_job()
                return process.wait(), bytes(self.errors)
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.stdin.close()
        process.stdout.close()
        code = process.wait()
        self.errors.seek(0)
        text = self.errors.read()
        self.errors.close()
        return code, text

    def run(self, inputs, which=0):
        """Call one function on each input. Return Finished, Stopped or Undecided for each."""
        return list(self.results(inputs, which))

    def results(self, inputs, which=0):
        """Give the same results one at a time. Call stop() after leaving this early."""
        at = 0
        while at < len(inputs):
            for result in self.batch(inputs[at:at+1 if self.alone else at+256], which):
                stopped = isinstance(result, Stopped)
                if self.answered and not self.alone and (stopped or isinstance(result, Undecided) and result.resource):
                    # Earlier calls in the same process may have caused this, so try it in a new one.
                    first, = self.batch([inputs[at]], which)
                    self.stop()
                    self.alone = stopped and first != result
                    result = first
                at += 1
                yield result

    def fresh(self, values, which=0):
        """Call one function in a process of its own."""
        self.stop()
        result, = self.run([values], which)
        self.stop()
        return result

    def batch(self, inputs, which):
        """Send some inputs together. The results end early if the program stops."""
        fn = self.functions[which]
        frames = [b"%d " % which + b"".join(write_value(self.program, values[name], ty)
                                            for name, ty in fn.params.items()) for values in inputs]
        body = b"%d %s %d " % (len(self.mark), self.mark, len(frames)) + b"".join(frames)
        # Darwin and Windows set the CPU budget at launch, once per batch.
        if sys.platform in ("darwin", "win32"):
            self.stop()
        if self.process is None:
            self.start(len(inputs))
        if sys.platform not in ("darwin", "win32"):
            self.allow(len(inputs))
        try:
            # The harness reads all of a request before it answers, so this can't block for good.
            self.process.stdin.write(b"%012d" % len(body))
            view = memoryview(body)
            while view:
                view = view[self.process.stdin.write(view):]
            if self.alone:
                # This process gets no other request, so a function that reads stdin sees that it is empty.
                self.process.stdin.close()
        except BrokenPipeError:
            yield self.ended()
            return
        for _ in inputs:
            reply = self.receive(fn)
            yield reply
            if not isinstance(reply, Finished):
                break
            self.answered += 1

    def receive(self, fn):
        start, spent = time.monotonic(), self.spent()
        while True:
            if os.name == "nt":
                # No select() on Windows pipes and no file-size rlimit. Drain
                # both bounded pipes, including stderr after the final frame.
                errors = pipe_read(self.process.stderr)
                if errors:
                    self.errors += errors
                    if len(self.errors) > OUTPUT:
                        self.stop()
                        return Undecided(TOO_MUCH)
                if limit := self.process.limit():
                    self.stop()
                    if limit == "memory":
                        return Undecided("out of memory", resource=True)
                    return Undecided(f"it took longer than {self.timeout * 1000:g} ms")
            if os.name != "nt" or not self.alone or errors == b"":
                if (reply := self.scan(fn)) is not None:
                    return reply
            waited = time.monotonic() - start
            left = self.timeout - waited
            if left <= 0 and waited < PATIENCE * self.timeout:
                # On a busy computer the program may have hardly run in that time.
                left = self.timeout - (self.spent() - spent)
            if left <= 0:
                self.stop()
                return Undecided(f"it took longer than {self.timeout * 1000:g} ms")
            if sys.platform == "darwin":
                # RLIMIT_AS is not enforced here. Sample resident memory
                # even when a computation produces no output at all.
                usage = darwin_usage(self.process.pid)
                if usage and usage[0] > MEMORY:
                    self.stop()
                    return Undecided("out of memory", resource=True)
                left = min(left, 0.02)
            if os.name == "nt":
                part = pipe_read(self.process.stdout)
                if part is None or not part and errors != b"":
                    if not errors:
                        time.sleep(min(left, 0.002))
                    continue
            else:
                if not select.select([self.process.stdout], [], [], left)[0]:
                    continue
                part = os.read(self.process.stdout.fileno(), 1 << 16)
            if not part:
                return self.ended()
            self.inbox += part
            if len(self.inbox) > OUTPUT:
                self.stop()
                return Undecided(TOO_MUCH)

    def spent(self):
        """The processor time that the program has used so far, in seconds."""
        if os.name == "nt":
            return self.process.cpu_seconds()
        if sys.platform == "darwin":
            usage = darwin_usage(self.process.pid)
            return usage[1] if usage else time.monotonic()
        try:
            # This is how Linux numbers the clock of another process.
            return time.clock_gettime((~self.process.pid << 3) | 2)
        except OSError:
            return math.inf

    def scan(self, fn):
        """Take one complete answer out of what has arrived, or return None."""
        at = self.inbox.find(self.mark)
        if at < 0:
            return None
        start = at + len(self.mark)
        end = self.inbox.find(b" ", start)
        if end < 0:
            return None
        size = int(self.inbox[start:end])
        if len(self.inbox) < end + 1 + size:
            return None
        reply = Reply(self.program, bytes(self.inbox[end+1:end+1+size]))
        outcome = {}
        if not (fn.result.kind == "unit"):
            outcome["out"] = reply.value(fn.result)
        for name in fn.writable:
            outcome[name] = reply.value(fn.params[name])
        if reply.at != size:
            raise RuntimeError("the harness and its reader disagree about the format of a result")
        if self.alone:
            written = bytes(self.inbox[:at])
            self.process.wait()
            _, errors = self.stop()
            if self.writes:
                outcome |= {"stdout": written, "stderr": errors}
        del self.inbox[:end+1+size]
        return Finished(outcome)

    def ended(self):
        """Work out why the program stopped."""
        self.process.wait()
        code, text = self.stop()
        if os.name != "nt" and (code == -signal.SIGXFSZ or (sys.platform == "darwin" and code == 2 and len(text) >= OUTPUT)):
            return Undecided(TOO_MUCH)
        text = text.decode(errors="replace")
        # The function may have written part of a line before the message.
        _, found, reason = text.rpartition(PREFIX)
        if code in (RESOURCE_EXIT, RECURSION_EXIT) or code == 2 and found:
            reason = reason.removesuffix("\n") if found else f"exit status {code}"
            return Undecided(reason, resource=True) if code == RESOURCE_EXIT else Stopped(reason, recursion=code == RECURSION_EXIT)
        if os.name != "nt" and code == -signal.SIGXCPU:
            return Undecided(f"it took longer than {self.timeout * 1000:g} ms")
        if os.name != "nt" and code == -signal.SIGKILL:
            # This tool didn't send it, and a Slop program can't.
            return Undecided("the system stopped it, probably because memory ran out")
        lines = text.splitlines()
        if code < 0:
            return Stopped(f"signal {-code} ({signal.Signals(-code).name})")
        return Stopped(f"exit status {code}" + (f": {lines[-1][:200]}" if lines else ""))
