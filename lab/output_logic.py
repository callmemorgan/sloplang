"""Per-invocation stdout and stderr under successful, sequential writes."""

from collections import deque
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

if __package__:
    from . import byte_logic
    from .induction import PROOF_ONLY, preorder
else:
    import byte_logic
    from induction import PROOF_ONLY, preorder


STREAMS = ("stdout", "stderr")
OUTPUT = {"print_bytes", "print_line", "print_view", "write_byte", "write_num", "print_num"}
ERRORS = {"err_bytes", "err_line", "report_error"}
WRITERS = OUTPUT | ERRORS
HELPERS = "3e90d3538f500f34341586b541084eb65ee9ef810d399026ff162a7f88bbff28"


def source_digest():
    root = Path(__file__).resolve().parents[1] / "bootstrap"
    digest = sha256()
    for header, functions in (
            ("runtime.h", ("sl_print_bytes", "sl_write_byte", "sl_write_num", "sl_print_num",
                           "sl_print_line", "sl_report_error")),
            ("system.h", ("sl_err_bytes", "sl_err_line")),
            ("integers.h", ("slop_int_write_unsigned", "slop_int_write_signed",
                            "slop_int_print_unsigned", "slop_int_print_signed")),
            ("byte_vec.h", ("sl_print_view",))):
        source = (root / header).read_bytes().replace(b"\r\n", b"\n")
        for name in functions:
            prefix = f"static inline void {name}(".encode()
            if source.count(prefix) != 1:
                raise ValueError(f"review the output helper {name}")
            start = source.index(prefix)
            end = source.index(b"}", start) if name == "sl_print_view" else source.index(b"\n}", start)+1
            digest.update(source[start:end+1])
    return digest.hexdigest()


def mentions(node):
    for term in preorder(node):
        if term.kind in ("variable", "length", "field", "index", "slice") and term.args[0].kind == "NAME":
            if term.args[0].text in STREAMS:
                yield term.args[0].text


def defines(clause, name):
    """Equality to an expression independent of the stream always restricts it."""
    term = clause.args[0]
    if term.kind != "compare" or len(term.args) != 3 or term.args[1].text != "==":
        return False
    for side, other in ((term.args[0], term.args[2]), (term.args[2], term.args[0])):
        if side.kind == "variable" and side.args[0].text == name and name not in mentions(other):
            return True
    return False


def destination(name):
    return "stdout" if name in OUTPUT else "stderr" if name in ERRORS else None


class Effects:
    """Compute actual writes transitively, including all members of a cycle."""

    def __init__(self, functions, providers=None):
        users = {name: set() for name in functions}
        emissions = {name: set() for name in functions}
        self.used = {}
        self.direct = set()
        for name, fn in functions.items():
            for callee in fn.body.calls(providers):
                if callee in WRITERS:
                    emissions[name].add(destination(callee))
                    self.direct.add(callee)
                elif callee in users:
                    users[callee].add(name)
        pending = deque(name for name, channels in emissions.items() if channels)
        while pending:
            callee = pending.popleft()
            for caller in users[callee]:
                if not emissions[callee] <= emissions[caller]:
                    emissions[caller].update(emissions[callee])
                    pending.append(caller)
        self.writes = {n: tuple(s for s in STREAMS if s in channels) for n, channels in emissions.items()}
        for name, fn in functions.items():
            # An edit that removes the only write still has a contract
            # about that stream. Interpret it as the empty sequence.
            declared = {s for clause in fn.post for s in mentions(clause)}
            declared.update(s for n in preorder(fn.body) if n.kind in PROOF_ONLY
                            for rule in n.args for s in mentions(rule))
            ordinary = {p for p, _, _ in fn.params}
            self.used[name] = tuple(s for s in STREAMS if s in emissions[name] or
                                    (s in declared and s not in ordinary))

        self.expand = any(self.used.values()) or any(
            term.kind == "call" and term.args[0].text in ("concat", "byte", "decimal")
            for fn in functions.values() for term in preorder(fn.node))

    def cache_key(self):
        return (self.expand, [(k, v, self.writes[k]) for k, v in self.used.items() if v])

    def changed(self, callee):
        if stream := destination(callee):
            return (stream,)
        return self.writes.get(callee, ())

    def check(self, program):
        for fn in program.functions.values():
            emitted = self.writes[fn.symbol]
            if not self.used[fn.symbol]:
                continue
            for name, _, _ in fn.params:
                if name in emitted:
                    program.reject(fn, fn.node.args[1], "stream_shadow", f"rename the parameter hiding {name}")
            for node in preorder(fn.body):
                if node.kind in ("bind", "typed_bind", "mutable", "typed_mutable", "range_loop", "ghost"):
                    key = node.args[0]
                elif node.kind == "arm" and len(node.args) == 3:
                    key = node.args[1]
                else:
                    continue
                if key.text in self.used[fn.symbol]:
                    program.reject(fn, key, "stream_shadow", f"rename the binding hiding {key.text}")
            covered = {s for rule in fn.post for s in mentions(rule)}
            for channel in emitted:
                if channel not in covered:
                    program.reject(fn, fn.node.args[0], "missing_output_contract",
                                   f"describe the bytes written to {channel} with an ensures clause",
                                   effects=fn.effects, stream=channel)
        if self.direct:
            try:
                if source_digest() != HELPERS:
                    raise ValueError("review changed output helpers and their model")
            except (OSError, ValueError) as exc:
                fn = program.targets[0]
                program.reject(fn, fn.node.args[0], "output_model", str(exc))

    def report(self):
        return {"helpers": sorted(self.direct), "runtime_helpers_sha256": HELPERS,
                "requires_successful_writes": True, "requires_successful_flush": True}


def single(ops, empty, byte):
    return replace(empty, data=ops.K(ops.IntSort(), byte), length=ops.IntVal(1), reads=[], literal=None)


def decimal(ops, empty, value):
    """A signed 64-bit value with its sign or an unsigned 64-bit value fits 20 bytes."""
    if ops.is_int_value(value):
        # The operand is a mathematical integer literal on both paths.
        # Use its canonical ASCII digits directly, including the sign.
        raw = str(value.as_long()).encode("ascii")
        return replace(empty, data=byte_logic.literal_array(ops, raw), length=ops.IntVal(len(raw)),
                       literal=raw, reads=[])
    magnitude = ops.If(value < 0, -value, value)
    length = ops.IntVal(1)
    cells = ops.K(ops.IntSort(), ops.IntVal(0))
    for k in range(20):
        if k:
            length = ops.If(magnitude >= 10**k, k+1, length)
        cells = ops.Store(cells, 19-k, 48 + (magnitude / (10**k)) % 10)
    start = 20 - length - ops.If(value < 0, 1, 0)
    data = ops.If(value < 0, ops.Store(cells, start, 45), cells)
    return replace(empty, data=data, start=start, length=20-start, reads=[], literal=None,
                   encoding=byte_logic.Decimal(value))
