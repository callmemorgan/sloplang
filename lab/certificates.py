"""Bind independently checked arithmetic evidence to every source question."""

from hashlib import sha256
import json

from . import integer_kernel as kernel, slice_terms
from .focus_proof import Failure


FORMAT = "slop-integer-1"
SLICE_FORMAT = "slop-slice-1"
MAX_SIZE = 8 * 1024 * 1024
MAX_QUESTIONS = 8192
MAX_WORK = 20_000_000


def read(path):
    if path.is_symlink() or not path.is_file():
        raise Failure("certificate_input", "expected a regular certificate file", 2)
    with path.open("rb") as stream:
        data = stream.read(MAX_SIZE+1)
    if len(data) > MAX_SIZE:
        raise Failure("certificate_limit", "certificate exceeds the size limit")
    return data


def packed(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("ascii")


def reject(message, code="certificate_invalid"):
    raise Failure(code, message)


def parse(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                reject("duplicate certificate field")
            result[key] = value
        return result

    def bad_number(_):
        reject("expected an integer in the certificate")

    if len(data) > MAX_SIZE:
        reject("certificate exceeds the size limit")
    try:
        doc = json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=bad_number,
                         parse_float=bad_number)
    except (ValueError, RecursionError) as exc:
        raise Failure("certificate_invalid", "cannot read the certificate") from exc
    if (type(doc) is not dict or set(doc) != {"unit", "questions"} or type(doc["unit"]) is not dict or
            type(doc["questions"]) is not list or not 0 < len(doc["questions"]) <= MAX_QUESTIONS):
        reject("expected a bounded list of certified questions and one unit descriptor")
    for row in doc["questions"]:
        if (type(row) is not dict or type(row.get("question")) is not str or
                set(row) not in ({"question", "witness"}, {"question", "refutation"})):
            reject("expected one witness or refutation for each question")
    return doc


class Evidence:
    """The file supplies hints, never assumptions, declarations or questions."""

    def __init__(self, data=None):
        self.replaying = data is not None
        self.document = parse(data) if self.replaying else {"questions": []}
        self.questions = self.document["questions"]
        self.budget = kernel.Budget(MAX_WORK)
        self.count = self.witnesses = 0
        self.bound = False

    def begin(self, program, target, library):
        if self.bound:
            reject("a certificate is for one verification run")
        if program.logic not in ("QF_LIA", "QF_AUFLIA") or program.storage or program.output.expand:
            reject("certificates support linear integers, Booleans and read-only typed slices",
                   "certificate_profile")
        self.format = SLICE_FORMAT if program.logic == "QF_AUFLIA" else FORMAT
        # Paths and cache identities are machine-local. Bind the content
        # and order of every module and regenerate the resolved program.
        unit = {"format": self.format, "target": target, "usize_bits": program.data["usize_bits"],
                "entry": program.data["target"], "library": library,
                "modules": [sha256(data).hexdigest() for data in program.sources]}
        if self.replaying:
            saved = self.document["unit"]
            if (set(saved) != set(unit) or any(type(saved[k]) is not type(v) or saved[k] != v
                                               for k, v in unit.items())):
                reject("the certificate does not match these sources, entry point or target", "certificate_context")
        self.document["unit"] = unit
        self.bound = True

    def question(self, fn, site, facts):
        if not self.bound or self.count >= MAX_QUESTIONS:
            reject("certificate question limit exceeded", "certificate_limit")
        if self.replaying:
            from . import replay_terms
            nodes, variables = replay_terms.encode(facts), ()
        else:
            from . import integer_terms
            nodes, variables = integer_terms.encode(facts)
        location = (fn.file, fn.node.start, site.start if site is not None else None)
        key = sha256(packed((location, nodes))).hexdigest()
        self.count += 1
        # Bind the question to the original reads and array identities
        # before reproducing the finite scalar question on each path.
        if self.format == SLICE_FORMAT:
            nodes = slice_terms.lower(nodes)
        self.budget.use(len(nodes))
        return key, nodes, variables

    def check(self, nodes, row):
        if set(row) == {"question", "witness"}:
            kernel.evaluate(nodes, row["witness"])
            self.witnesses += 1
            return True
        if set(row) != {"question", "refutation"}:
            reject("expected exactly one witness or refutation")
        kernel.Problem(nodes).refute(row["refutation"], self.budget)
        return False

    def record(self, fn, site, facts, model):
        from .integer_search import refutation
        import z3

        try:
            key, nodes, variables = self.question(fn, site, facts)
            row = {"question": key}
            if model is not None:
                values = [model.eval(term, model_completion=True) for term in variables]
                row["witness"] = [z3.is_true(v) if z3.is_bool(v) else v.as_long() for v in values]
            else:
                row["refutation"] = refutation(kernel.Problem(nodes), kernel.Budget())
            # Search is untrusted. Replay every step before accepting it.
            self.check(nodes, row)
            self.questions.append(row)
        except kernel.Invalid as exc:
            reject(f"cannot certify question {self.count} in {fn.name}. {exc}", "certificate_open")

    def replay(self, fn, site, facts):
        try:
            key, nodes, _ = self.question(fn, site, facts)
            if self.count > len(self.questions):
                reject(f"missing question {self.count} for {fn.name}")
            row = self.questions[self.count-1]
            if type(row) is not dict or row.get("question") != key:
                reject(f"question {self.count} does not match {fn.name}")
            # Replay needs only the truth of existence, including on
            # questions about a possible violation of the source.
            return True if self.check(nodes, row) else None
        except kernel.Invalid as exc:
            reject(f"invalid evidence for question {self.count} in {fn.name}. {exc}")

    def finish(self):
        if not self.bound or not self.count or self.count != len(self.questions):
            reject("the certificate includes missing or unused questions")
        return {"format": self.format, "replayed": self.replaying, "questions": self.count,
                "witnesses": self.witnesses, "refutations": self.count-self.witnesses,
                "solver_queries": 0 if self.replaying else self.count}

    def serialize(self):
        self.finish()
        data = packed(self.document)+b"\n"
        if len(data) > MAX_SIZE:
            reject("certificate exceeds the size limit", "certificate_limit")
        return data
