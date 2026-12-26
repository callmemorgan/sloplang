"""Recognize both complete sum_even call chains in ordinary C output.

An exact context digest covers the type definitions, callback signatures,
function aliases, constructors, other functions and the rest of each file.
Accept a few variations inside the checked functions so the obligations,
rather than a byte comparison, have to catch semantic mistakes.
"""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from lab.emitted import Lines, extract as extract_c


ROOT = Path(__file__).resolve().parents[1]
STREAM = ROOT / "std/stream.slop"
PROGRAMS = {"pipeline": "try_fold", "row_error": "try_fold_at"}
CONTEXT = {
    ("pipeline", "native"): "236da1ba291d00e4c50f7b89a5a860cbd9e10b052c6497bab9c8bf162b5b2e03",
    ("pipeline", "wasm32-wasi"): "420be2a0ffdfc69d55409d137e6c1ce6a33741e3509c6166d9276377eee3e2de",
    ("row_error", "native"): "86bb14ba2e501dc35bebd81fc699f48450ca292256ca98d96205cd107587baec",
    ("row_error", "wasm32-wasi"): "c9e1ecab294748518616628240f348c4ba573db633156d5a575a110c4cd6b501",
}


def source_digests():
    paths = [STREAM, ROOT / "std/arithmetic.slop", ROOT / "std/option.slop"]
    paths += [ROOT / f"examples/{name}.slop" for name in PROGRAMS]
    return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in paths}


def extract(compiler, target, program):
    entry = ROOT / f"examples/{program}.slop"
    name = PROGRAMS[program]
    definitions = {"sum_even": (entry, ("sum_even",)), "lambda": (entry, ("keep", "step")),
                   name: (STREAM, (name,))}
    if name == "try_fold_at":
        definitions["at_row"] = STREAM, ("at_row",)
    return extract_c(compiler, target, entry, definitions, CONTEXT[program, target])


@dataclass(frozen=True)
class Fold:
    name: str
    seed: int
    start: int
    inclusive: bool
    parity: int
    operation: str
    amount: str
    updated: bool
    row: str | None


def returns_result(c):
    c.expect("typedef ty_0R0 slop_return_type;", "(void)sizeof(slop_return_type);")


def entry(body, index, predicate, callback):
    c = Lines("sum_even", body)
    c.expect("SL_LOCAL ty_0R0 slop_body_0_sum_even(SlopView v_xs) {", "(void)v_xs;")
    returns_result(c)
    seed, = c.match(rf"return sl_0G{index}\(v_xs, sl_0L{predicate}, "
                    r"\(\(uint32_t\)\{([01])\}\), " + rf"sl_0L{callback}\);")
    c.expect("}")
    c.finish()
    return int(seed)


def predicate_body(body, predicate):
    c = Lines("keep", body)
    c.expect(f"SL_LOCAL bool slop_body_0L{predicate}(uint32_t v_x) {{", "(void)v_x;")
    t, = c.match(r"uint32_t (t_\d+);")
    op, bit = c.match(rf"return \({t} = slop_int_u32_rem\(v_x, "
                      r"\(\(uint32_t\)\{2\}\)\), \(" + t + r"(==|!=)\(\(uint32_t\)\{([01])\}\)\)\);")
    c.expect("}")
    c.finish()
    return int(bit) if op == "==" else 1-int(bit)


def step_body(body, indexed, callback):
    c = Lines("step", body)
    acc = "v_sum" if indexed else "v_acc"
    row = ", size_t v_i" if indexed else ""
    c.expect(f"SL_LOCAL ty_0R0 slop_body_0L{callback}(uint32_t {acc}, uint32_t v_x{row}) {{",
             f"(void){acc};", "(void)v_x;")
    if indexed:
        c.expect("(void)v_i;")
    returns_result(c)
    label = None
    if indexed:
        t, = c.match(r"ty_0R1 (t_\d+);")
        operation, label = c.match(rf"return \({t} = slop_try_ty_0R1_(add|sub)\(v_sum, v_x\), "
                                   rf"sl_0G4\({t}, (v_i|0)\)\);")
    else:
        operation, = c.match(r"return slop_try_ty_0R0_(add|sub)\(v_acc, v_x\);")
    c.expect("}")
    c.finish()
    return operation, label


def row_body(body):
    c = Lines("at_row", body)
    c.expect("SL_LOCAL ty_0R0 slop_body_0G4(ty_0R1 v_r, size_t v_i) {", "(void)v_r;", "(void)v_i;")
    returns_result(c)
    c.expect("{")
    r, = c.match(r"ty_0R1 (t_\d+) = v_r;")
    c.expect(f"switch ({r}.tag) {{", "case 1: {", f"uint32_t v_value = {r}.data.p_Ok;", "(void)v_value;",
             "return ((ty_0R0){.tag=1,.data.p_Ok=v_value});", "}", "case 2: {",
             f"ty_1_Overflow v_error = {r}.data.p_Err;", "(void)v_error;")
    row, = c.match(r"return \(\(ty_0R0\)\{\.tag=2,\.data.p_Err=sl_0G0\((v_i|0), v_error\)\}\);")
    c.expect("}", "default: abort();", "}}", "}")
    c.finish()
    return row


def read(program, bodies):
    name = PROGRAMS[program]
    indexed = name == "try_fold_at"
    g, p, step = (1, 9, 10) if indexed else (0, 8, 9)
    seed = entry(bodies["sum_even"], g, p, step)
    parity = predicate_body(bodies["keep"], p)
    operation, forwarded = step_body(bodies["step"], indexed, step)
    c = Lines(name, bodies[name])
    c.expect(f"SL_LOCAL ty_0R0 slop_body_0G{g}(SlopView v_xs, ty_0G{g+1} v_keep, "
             f"uint32_t v_seed, ty_0G{g+2} v_step) {{",
             "(void)v_xs;", "(void)v_keep;", "(void)v_seed;", "(void)v_step;")
    returns_result(c)
    c.expect("uint32_t v_total = v_seed;", "(void)v_total;", "{")
    start, = c.match(r"size_t v_i = \(\(size_t\)\{UINT64_C\(([01])\)\}\);")
    c.expect("size_t stop = v_xs.len;")
    guard, = c.match(r"for \(; v_i (<|<=) stop; \+\+v_i\) \{")
    c.expect("uint32_t v_x = SL_VEC_AT(uint32_t, v_xs, (v_i));",
             "(void)v_x;", "if (v_keep(v_x)) {", "{")
    r, amount, *index = c.match(r"ty_0R0 (try_t_\d+) = v_step\(v_total, (v_x|v_total|0)"
                                + (r", (v_i|0)" if indexed else "") + r"\);")
    c.expect(f"if ({r}.tag == 2) {{",
             "return (slop_return_type){.tag=2,.data.p_Err=" + r + ".data.p_Err};", "}")
    value, = c.match(r"uint32_t (t_\d+) = " + r + r"\.data\.p_Ok;")
    update, = c.match(rf"v_total = ({value}|v_total);")
    c.expect("}", "}", "}}", "return ((ty_0R0){.tag=1,.data.p_Ok=v_total});", "}")
    c.finish()
    row = None
    if indexed:
        # Every link must preserve the input index, including the error wrapper.
        chain = (index[0], forwarded, row_body(bodies["at_row"]))
        row = "0" if "0" in chain else "v_i"
    return Fold(name, seed, int(start), guard == "<=", parity, operation, amount, update == value, row)
