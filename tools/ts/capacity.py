"""Check allocation and slice arithmetic in the C emitted for a translated program."""

from hashlib import sha256
import json
import os
from pathlib import Path

from lab import module_proofs, verified
from lab.focus_proof import Failure
from tools.focus import declarations


ROOT = Path(__file__).resolve().parents[2]
OFFSETS_IMPORT = ("use", ("path", "std", "offsets"), "element_at", "subspan", "has_prefix")
# Independently pin the contracts and result layout required by the adapters.
# The certificate alone would also replay a deliberately weakened contract.
OFFSETS_INTERFACE = "2ed0f1cbdccde61a8a9c708f259474c83827c676b9a881817e3e6ff53e115f83"


def tree(node, data):
    if node.kind in ("NAME", "CMP", "OP", "NUMBER", "STRING"):
        return node.text(data)
    return (node.kind, *(tree(child, data) for child in node.children))


def checked_source(path, entry, report):
    if not any(p["file"] == str(path) and p["proved"] == entry for p in report["libraries"]):
        raise Failure("module_manifest", f"the translator needs the proof of std.{path.stem}.{entry}")
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    if not any(m["path"] == str(path) and m["sha256"] == digest and m["verification"] == "source"
               for m in report["modules"]):
        raise Failure("stale_context", f"the checked {path.stem} module changed")
    return data, digest


def checked_bounds(compiler, bounds, report):
    """Check that the replayed contract is exactly the one the runtime model uses."""
    data, digest = checked_source(bounds, "fits_range", report)
    definitions = [tree(n, data)[:-1] for n in declarations(compiler, data)
                   if n.kind == "function" and n.children[0].text(data) == "fits_range"]
    total = ("add", ("variable", "at"), ("variable", "count"))
    fits = ("compare", total, "<=", ("variable", "limit"))
    contract = ("ensures", ("compare", ("variable", "out"), "==", fits))
    signature = ("params", ("values", "at", "count", "limit", "usize"))
    if definitions != [("function", "fits_range", signature, "Bool", ("effects",), contract)]:
        raise Failure("module_boundary", "expected fits_range to prove out==(at+count<=limit)")
    return digest


def offset_interface(compiler, data):
    """Keep the reviewed public declarations. Reprove any change to their bodies."""
    public = []
    for node in declarations(compiler, data):
        if node.public_start is not None:
            part = tree(node, data)
            public.append((node.opaque, part[:-1] if node.kind == "function" else part))
    return sha256(json.dumps(public, separators=(",", ":")).encode()).hexdigest()


def check_slice_calls(compiler, data):
    """Check the small unverified adapters between Go slices and std.offsets."""
    def var(name):
        return "variable", name

    def function(name, params, result, body):
        args = ("params", *(("values", *group.split()) for group in params))
        return "function", name, args, result, ("effects",), body

    def stop(message):
        return "call", "assert", ("no",), ("string", f'"{message}"')

    s, i, n, w, a, b, c = map(var, "sinwabc")
    base, length, cap = ("field", "s", "at"), ("length", "s", "len"), ("field", "s", "cap")
    failure, zero = ("call", "outside"), ("number", "0")
    first = ("call", "element_at", var("p"), i, n, w)
    span = ("call", "subspan", base, a, b, c, cap, w)
    result = ("call", "Slice", ("field", "t", "at"), ("length", "t", "len"), ("field", "t", "cap"))
    short = ("negate", ("call", "has_prefix", n, length))
    expected = [
        ("record", "Slice", ("field_decl", "at", "usize"), ("field_decl", "len", "isize"),
         ("field_decl", "cap", "isize")),
        function("item", ["s Slice", "i isize", "w usize"], "usize", ("call", "cell", base, i, length, w)),
        function("cell", ["p usize", "i n isize", "w usize"], "usize",
                 ("match", first, ("arm", "Ok", "q", var("q")), ("arm", "Err", "e", failure))),
        function("outside", [], "usize", ("block", stop("index out of range"), zero)),
        function("part", ["s Slice", "a b isize", "w usize"], "Slice", ("call", "part_max", s, a, b, cap, w)),
        function("part_from", ["s Slice", "a isize", "w usize"], "Slice",
                 ("call", "part_max", s, a, length, cap, w)),
        function("part_max", ["s Slice", "a b c isize", "w usize"], "Slice",
                 ("match", span, ("arm", "Ok", "t", result),
                  ("arm", "Err", "e", ("call", "Slice", failure, zero, zero)))),
        function("array_in", ["s Slice", "n isize"], "usize",
                 ("block", ("branch", short, ("block", stop("a slice is too short for an array"))), base)),
    ]
    nodes = declarations(compiler, data)
    if not any(n.kind == "use" and tree(n, data) == OFFSETS_IMPORT for n in nodes):
        raise Failure("module_boundary", "the runtime must import the checked offset functions")
    for wanted in expected:
        name = wanted[1]
        matches = [n for n in nodes if n.kind in ("function", "record") and n.children[0].text(data) == name]
        if len(matches) != 1 or matches[0].public_start is not None or tree(matches[0], data) != wanted:
            raise Failure("module_boundary", f"review the slice adapter {name}")


def inputs(compiler, source, project):
    return (compiler, project, source, source.parent, project/"std",
            project/"tools/ts/translate/modules.json")


def prepare_imports(compiler, source, project=ROOT):
    """Replay both modules in a complete program or a runtime test excerpt."""
    code, report = module_proofs.prepare(*inputs(compiler, source, project))
    if report["usize_bits"] != 64:
        raise Failure("module_boundary", "the translated runtime needs 64-bit words")
    report["bounds_module_sha256"] = checked_bounds(compiler, (project/"std/bounds.slop").resolve(), report)
    data, digest = checked_source((project/"std/offsets.slop").resolve(), "element_at", report)
    if offset_interface(compiler, data) != OFFSETS_INTERFACE:
        raise Failure("module_boundary", "review the public contracts and types in std.offsets")
    report["offsets_module_sha256"] = digest
    return code, report


def prepare(compiler, source, project=ROOT):
    code, report = prepare_imports(compiler, source, project)
    runtime = project/"tools/ts/translate/runtime.slop"
    data = runtime.read_bytes()
    program = source.read_bytes()
    if sha256(program).hexdigest() != report["modules"][0]["sha256"]:
        raise Failure("stale_context", "the translated source changed during verification")
    if not data.endswith(b"\n") or not program.startswith(data):
        raise Failure("module_boundary", "the translation does not start with the current runtime")
    check_slice_calls(compiler, data)
    report["runtime"] = {"path": str(runtime), "sha256": sha256(data).hexdigest()}
    return code, report


def check_destination(report, output):
    verified.check_destination(report, output)
    if output.exists() and os.path.samefile(output, report["runtime"]["path"]):
        raise Failure("source_output", "refusing to replace the translated runtime source", 2)


def confirm(compiler, source, report, project=ROOT):
    module_proofs.confirm(*inputs(compiler, source, project), report)
    if "runtime" in report:
        runtime = project/"tools/ts/translate/runtime.slop"
        if sha256(runtime.read_bytes()).hexdigest() != report["runtime"]["sha256"]:
            raise Failure("stale_context", "the Slop runtime changed during the build")
