"""Check the allocation predicate in the C emitted for a translated program."""

from hashlib import sha256
from pathlib import Path

from lab import module_proofs
from lab.focus_proof import Failure
from tools.focus import declarations


ROOT = Path(__file__).resolve().parents[2]


def tree(node, data):
    if node.kind in ("NAME", "CMP", "OP", "NUMBER", "STRING"):
        return node.text(data)
    return (node.kind, *(tree(child, data) for child in node.children))


def checked_bounds(compiler, bounds, report):
    """Check that the replayed contract is exactly the one the runtime model uses."""
    data = bounds.read_bytes()
    digest = sha256(data).hexdigest()
    if not any(m["path"] == str(bounds) and m["sha256"] == digest and m["verification"] == "source"
               for m in report["modules"]):
        raise Failure("stale_context", "the checked range module changed")
    definitions = [tree(n, data)[:-1] for n in declarations(compiler, data)
                   if n.kind == "function" and n.children[0].text(data) == "fits_range"]
    total = ("add", ("variable", "at"), ("variable", "count"))
    fits = ("compare", total, "<=", ("variable", "limit"))
    contract = ("ensures", ("compare", ("variable", "out"), "==", fits))
    signature = ("params", ("values", "at", "count", "limit", "usize"))
    if definitions != [("function", "fits_range", signature, "Bool", ("effects",), contract)]:
        raise Failure("module_boundary", "expected fits_range to prove out==(at+count<=limit)")
    return digest


def inputs(compiler, source, project):
    return (compiler, project, source, source.parent, project/"std",
            project/"tools/ts/translate/modules.json")


def prepare(compiler, source, project=ROOT):
    code, report = module_proofs.prepare(*inputs(compiler, source, project))
    bounds = (project/"std/bounds.slop").resolve()
    if not any(p["file"] == str(bounds) and p["proved"] == "fits_range" for p in report["libraries"]):
        raise Failure("module_manifest", "the translator needs the proof of std.bounds.fits_range")
    if report["usize_bits"] != 64:
        raise Failure("module_boundary", "the translated runtime needs 64-bit words")
    report["bounds_module_sha256"] = checked_bounds(compiler, bounds, report)
    return code, report


def confirm(compiler, source, report, project=ROOT):
    module_proofs.confirm(*inputs(compiler, source, project), report)
