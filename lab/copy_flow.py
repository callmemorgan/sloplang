"""Read publication decisions from the emitted copy and its Linux helpers.

The normalized digests leave only the captured choices free to change.
Each capture is consumed by the model. Any other change requires review.
"""

from hashlib import sha256
from pathlib import Path
import re

from lab.emitted import extract as extract_c


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "examples/copy_file.slop"
FS = ROOT / "std/fs.slop"
CONTEXT = "8a8095e497fbae14c890e82304403fd735414e4b6f34b1fa9825803160442c68"
EMITTED = "c76b1d9c69500a090bdd3c1a99651037c199fede44071d24e5e5a0af546daac3"
RUNTIME = "0b99a9f3efee1af7f3a5bfff10ddeec3d1b3d3eb906cf87591d3a0c01dfc53b9"


def extract(compiler):
    names = ("copy_new", "creation_error", "finish_new", "cancel_new")
    return extract_c(compiler, "native", ENTRY, {n: (FS, (n,)) for n in names}, CONTEXT)


def runtime():
    # Include the scratch release order, read/close behavior and the
    # arithmetic helpers. The only byte search operation here is SIZE_MAX.
    names = ("file_sink.h", "staging.h", "stream.h", "collections.h", "runtime.h")
    parts = [(ROOT / "bootstrap" / name).read_text() for name in names]
    limits = (ROOT / "bootstrap/byte_search.h").read_text().splitlines()
    parts.extend(line for line in limits if "sl_usize_max(" in line)
    return "\0".join(parts)


def digest(s):
    return sha256(s.encode("ascii")).hexdigest()


class Reader:
    def __init__(self, code):
        self.code = code
        self.facts = {}

    def capture(self, key, before, pattern, after):
        expression = re.escape(before) + "(" + pattern + ")" + re.escape(after)
        matches = list(re.finditer(expression, self.code))
        if len(matches) != 1:
            raise ValueError(f"review copy operation {key}")
        match, = matches
        self.facts[key] = match.group(1)
        self.code = self.code[:match.start(1)] + f"<{key}>" + self.code[match.end(1):]

    def check(self, name, expected):
        actual = digest(self.code)
        if actual != expected:
            raise ValueError(f"review changed {name} and copy model ({actual})")
        return self.facts


def emitted_facts(bodies):
    def body(name):
        return bodies[name].decode("ascii")

    r = Reader("\0".join(body(name) for name in ("copy_new", "creation_error", "finish_new", "cancel_new")))
    r.capture("initial", "bool v_complete = ", "true|false", ";")
    r.capture("test", "for (; v_i ", "<|<=", " stop; ++v_i)")
    r.capture("block", "sl_input_chunk(v_input, ((size_t)", "0|[1-9][0-9]{0,4}", "));")
    r.capture("empty", "if (v_chunk.len", "==|!=", "((size_t){UINT64_C(0)}))")
    r.capture("complete", "\nv_complete = ", "true|false", ";")
    leave = r"(?:slop_scratch_leave\(\);\n){0,2}"
    r.capture("empty_leave", "v_complete = <complete>;\n", leave, "goto done_t_114;")
    r.capture("scale", "sl_mul(t_98, ((size_t)", "[0-3]", ")));")
    r.capture("failed_leave", "sl_mul(t_98, ((size_t)<scale>)));\nif (v_status!=((size_t){UINT64_C(0)})) {\n{\n",
              leave, "goto done_t_114;")
    r.capture("next_leave", "goto done_t_114;\n}\n}\n", leave, "}\n}}\ndone_t_114:")
    r.capture("source_test", "if (((v_read_error", "==|!=", "((size_t){UINT64_C(0)}))")
    r.capture("publish_test", "if (((v_read_error<source_test>((size_t){UINT64_C(0)})) ", r"&&|\|\|", " v_complete))")
    r.capture("submit", "sl_0N_file_stage_finish(v_sink, ", "true|false", ");")
    r.capture("outer_leave", "v_status = sl_0N_file_stage_finish(v_sink, <submit>);\n}\n}\n}\n}\n}\n}\n",
              leave, "}\nif (v_read_error!=")
    r.capture("decode", "sl_div(v_status, ((size_t)", "[1-3]", ")));\n(void)v_error;")
    r.capture("known", "(t_27", "==|!=", "((size_t){UINT64_C(0)}))) ? sl_1_NotCreated")
    r.capture("finish", "sl_0N_file_stage_finish(t_17, ", "true|false", "));\n(void)v_status;\nreturn "
              "((v_status==((size_t){UINT64_C(0)})) ? ((ty_0R3)")
    r.capture("cancel", "sl_0N_file_stage_finish(t_17, ", "true|false", "));\n(void)v_status;\nreturn "
              "((v_status==((size_t){UINT64_C(0)})) ? ((ty_0R2)")
    return r.check("generated copy", EMITTED)


def runtime_facts(code):
    r = Reader(code)
    r.capture("noreplace", "dir, tmp, dir, leaf, ", "[01]", "u);")
    r.capture("conflict", "sink->finished && sink->commit ", "==|!=", " commit)")
    r.capture("once", "if (", "!?", "sink->finished) {\n        sink->finished = true;")
    r.capture("precondition", "if (commit && ", "!?", "sink->error && sink->staged)")
    r.capture("visible", "sink->may_exist = ", "true|false", "; // A subsequent")
    r.capture("unknown", "sink->may_exist = errno == EIO ", r"&&|\|\|", " errno == EINTR;")
    r.capture("unlink", "if (", "!?", "sink->staged) {\n            int rc;")
    r.capture("encode", "return sink->error ? ", "[0-3]", "u * (size_t)sink->error +")
    r.capture("release", "(void)sl_0N_file_stage_finish(sink, ", "true|false", ");\n}")
    r.capture("sticky", "for (size_t at = 0; ", "!?", "sink->error && at < data.len;)")
    r.capture("zero", "if (count ", "<|<=", " 0) sink->error")
    r.capture("advance", "else at += ", r"\(size_t\)count|n", ";")
    return r.check("file runtime", RUNTIME)
