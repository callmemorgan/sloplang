"""Read the report's storage operations from normal compiler output.

This is a recognizer for four complete generated function bodies. It is
deliberately narrower than a C parser. Unrecognized statements, different
callback wiring and changes to the reviewed runtime all require review.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from bootstrap.sources import compiler_path


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "examples/report.slop"
ITER = ROOT / "std/iter.slop"
LIBRARY = ROOT / "std"
CONSUMERS = {
    "try_fold": ("ty_0R0", "0G2"),
    "collect": ("SlopVec", "0G5"),
    "try_collect": ("ty_0R1", "0G6"),
}
# All remaining generated C, including the callback bodies and signatures,
# tagged layouts, stack guards, destructor, wrappers and report entry calls.
CONTEXT = {
    "native": "3288610a1f538b360b0cda53631634aebf8ebb5809ce3993a9ed06156bab8d47",
    "wasm32-wasi": "3632d7b88660ae25250f83df8ee81dae86295e826893b0739bde5301bd7b89e3",
}
SCALARS = "60b7ec0c82dd8814e5b66905bfdcd45744d082f881acf87747f05b1812e11d32"


def scalar_digest():
    runtime = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    search = (ROOT / "bootstrap/byte_search.h").read_bytes().replace(b"\r\n", b"\n")
    signature = b"static inline size_t sub("
    if runtime.count(signature) != 1:
        raise ValueError("review checked subtraction")
    sub = runtime.split(signature, 1)[1].split(b"\n}", 1)[0]
    maximum, = [line for line in search.splitlines() if b"sl_usize_max(" in line]
    return sha256(sub + maximum).hexdigest()


def source_digests():
    sources = [ENTRY, ITER, LIBRARY / "http.slop", LIBRARY / "option.slop"]
    return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}


@dataclass(frozen=True)
class Consumer:
    name: str
    inclusive: bool
    before_step: tuple
    after_step: tuple
    failure: tuple
    success: tuple
    transfer: str

    @property
    def collects(self):
        return self.name != "try_fold"

    @property
    def sums(self):
        return self.name != "collect"


@dataclass(frozen=True)
class Caller:
    ok: tuple
    err: tuple
    end: tuple


class Lines:
    def __init__(self, name, body):
        self.name = name
        if not body.endswith(b"\n") or b"\r" in body:
            raise ValueError(f"{name}: unexpected line ending")
        self.lines = body.decode("ascii").split("\n")[:-1]
        self.at = 0

    def peek(self):
        return self.lines[self.at] if self.at < len(self.lines) else None

    def unknown(self):
        raise ValueError(f"review emitted {self.name}, line {self.at+1}: {self.peek()!r}")

    def expect(self, *lines):
        for line in lines:
            if self.peek() != line:
                self.unknown()
            self.at += 1

    def match(self, pattern):
        found = re.fullmatch(pattern, self.peek() or "")
        if not found:
            self.unknown()
        self.at += 1
        return found.groups()

    def finish(self):
        if self.peek() is not None:
            self.unknown()

    def actions(self, allowed):
        result = []
        while self.peek() in allowed:
            result.append(allowed[self.peek()])
            self.at += 1
        return tuple(result)


DROPS = {"slop_vec_drop(&v_xs);": "drop_input", "slop_vec_drop(&v_values);": "drop_prefix"}
HIT = {**DROPS, "SL_VEC_PUSH(size_t, &v_values, (v_value));": "append"}
CALLER = {"slop_vec_drop(&v_rows);": "drop_rows", "drop_0G1(&v_r);": "drop_result"}


def consumer(name, body):
    """Read the loop, check the lexical extent of its view and recover exits."""
    c = Lines(name, body)
    ty, suffix = CONSUMERS[name]
    sums, collects = name != "collect", name != "try_fold"
    step = ", size_t v_seed, ty_0G4 v_step" if sums else ""
    c.expect(f"SL_LOCAL {ty} slop_body_{suffix}(SlopVec v_xs, ty_0G3 v_pick{step}) {{",
             "(void)v_xs;", "(void)v_pick;")
    if sums:
        c.expect("(void)v_seed;", "(void)v_step;", f"typedef {ty} slop_return_type;",
                 "(void)sizeof(slop_return_type);")
    if sums and collects:
        temp, = c.match(r"SlopVec (t_\d+);")
    if collects:
        c.expect("SlopVec v_values = ((SlopVec){0});", "(void)v_values;")
    if sums:
        c.expect("size_t v_total = v_seed;", "(void)v_total;")
    # The only uses of the view are its length and a typed, by-value
    # subscript. The callback receives two scalar fields, never an address.
    c.expect("{", "SlopView v_items = slop_vec_view(v_xs);", "(void)v_items;", "{",
             "size_t v_i = ((size_t){UINT64_C(0)});", "size_t stop = v_items.len;")
    guard, = c.match(r"for \(; v_i (<|<=) stop; \+\+v_i\) \{")
    c.expect("{")
    pick, = c.match(r"ty_0G0 (t_\d+) = v_pick\(SL_VEC_AT\(ty_0_Request, v_items, \(v_i\)\)\);")
    c.expect(f"switch ({pick}.tag) {{", "case 2: {", f"size_t v_value = {pick}.data.p_2_Some;",
             "(void)v_value;")
    before = failure = ()
    if sums:
        c.expect("{")
        before = c.actions(HIT)
        result, = c.match(r"ty_0R0 (try_t_\d+) = v_step\(v_total, v_value, v_i\);")
        c.expect(f"if ({result}.tag == 2) {{")
        failure = c.actions(DROPS)
        c.expect("return (slop_return_type){.tag=2,.data.p_Err=" + result + ".data.p_Err};", "}")
        value, = c.match(r"size_t (t_\d+) = " + result + r"\.data\.p_Ok;")
        c.expect(f"v_total = {value};")
    after = c.actions(HIT)
    if not collects and any(op != "drop_input" for op in before + failure + after):
        raise ValueError(f"review emitted {name}: no output vector in this scope")
    if sums:
        c.expect("}")
    c.expect("break;", "}", "case 1: {", "break;", "}", "default: abort();", "}}", "}}", "}")
    # Here the view is out of scope. The adapter below accepts both a take
    # and a shallow copy so ownership, rather than spelling, decides safety.
    success, transfer = (), "none"
    if not collects:
        c.expect("return ((ty_0R0){.tag=1,.data.p_Ok=v_total});")
    else:
        source = r"(slop_vec_take\(&v_values\)|v_values)"
        if sums:
            out, operation = c.match(r"ty_0R1 (out_t_\d+) = \(\(ty_0R1\)\{\.tag=1,\.data\.p_Ok=\("
                                     + temp + " = " + source + r", sl_0G1\(" + temp + r", v_total\)\)\}\);")
        else:
            out, operation = c.match(r"SlopVec (out_t_\d+) = " + source + ";")
        transfer = "copy" if operation == "v_values" else "take"
        success = c.actions(DROPS)
        c.expect(f"return {out};")
    c.expect("}")
    c.finish()
    return Consumer(name, guard == "<=", before, after, failure, success, transfer)


def caller(body):
    c = Lines("main", body)
    c.expect("SL_LOCAL void slop_body_main(void) {", "{",
             "SlopVec v_rows = ((SlopVec){0});", "(void)v_rows;")
    for code, ms in [(499, 2), (500, 3), (599, 5), (600, 7)]:
        c.expect("SL_VEC_PUSH(ty_0_Request, &v_rows, (sl_0_Request(((uint32_t){"
                 + str(code) + "}), ((size_t)" + str(ms) + "))));")
    c.expect("{")
    result, = c.match(r"ty_0R1 (t_\d+) = sl_0_report\(v_rows\);")
    c.expect(f"switch ({result}.tag) {{", "case 1: {", f"ty_0G1 v_r = {result}.data.p_Ok;",
             "(void)v_r;", "{", "{", "size_t v_i = ((size_t){UINT64_C(0)});",
             "size_t stop = (v_r.f_values).len;", "for (; v_i < stop; ++v_i) {",
             "slop_int_print_unsigned(SL_VEC_AT(size_t, v_r.f_values, (v_i)));", "}}",
             "slop_int_print_unsigned(v_r.f_total);", "}")
    ok = c.actions(CALLER)
    c.expect("break;", "}", "case 2: {", f"ty_0_Overflow v_e = {result}.data.p_Err;",
             "(void)v_e;", "slop_int_print_unsigned(v_e.f_row);")
    err = c.actions(CALLER)
    c.expect("break;", "}", "default: abort();", "}}")
    end = c.actions(CALLER)
    c.expect("}", "}")
    c.finish()
    return Caller(ok, err, end)


def extract(compiler, target):
    """Check the entire translation unit, including the actual call sites."""
    command = [compiler_path(compiler), "--file", ENTRY, "--std-root", LIBRARY, "--target", target]
    data = subprocess.check_output(command, timeout=30)
    index = json.loads(subprocess.check_output([*command, "--index"], timeout=30))
    cursor = 0
    parts = []
    bodies = {}
    for row in index:
        name = row["name"]
        if name not in CONSUMERS and name != "main":
            continue
        start, end = row["c_start"], row["c_end"]
        path = ENTRY if name == "main" else ITER
        if (name in bodies or Path(row["file"]).resolve() != path or not cursor <= start < end <= len(data)
                or data[start-1:start] != b"\n"):
            raise ValueError(f"invalid report index for {name}")
        parts += [data[cursor:start], f"<{name}>\n".encode()]
        bodies[name] = data[start:end]
        cursor = end
    if set(bodies) != CONSUMERS.keys() | {"main"}:
        raise ValueError("missing report definition")
    context = sha256(b"".join(parts) + data[cursor:]).hexdigest()
    if context != CONTEXT[target]:
        raise ValueError(f"review changed {target} report context {context}")
    return bodies, sha256(data).hexdigest()
