"""Bind independently checked arithmetic evidence to every source question."""

from hashlib import sha256
import json
import os

from . import division_kernel, integer_kernel as kernel, product_kernel, slice_terms
from .focus_proof import Failure


FORMAT = "slop-integer-1"
SLICE_FORMAT = "slop-slice-1"
RANGE_FORMAT = "slop-range-1"
BYTE_FORMAT = "slop-bytes-1"
OUTPUT_FORMAT = "slop-output-1"
VECTOR_FORMAT = "slop-vector-1"
COUNT_FORMAT = "slop-count-1"
PRODUCT_FORMAT = "slop-product-1"
DIVISION_FORMAT = "slop-division-1"
PARALLEL_FORMAT = "slop-parallel-1"
RANGE_FORMATS = (RANGE_FORMAT, BYTE_FORMAT, OUTPUT_FORMAT, VECTOR_FORMAT, COUNT_FORMAT, PARALLEL_FORMAT)
MAX_SIZE = 8 * 1024 * 1024
MAX_QUESTIONS = 8192
MAX_WORK = 20_000_000
OPTIONAL_WORK = 1_000_000  # For one question that may stay open


def open_regular(path, *, kind="certificate_input", name="certificate file", status=2):
    if os.name == "nt":
        from lab.win_files import regular
        try:
            return open(regular(path), "rb")
        except OSError as exc:
            raise Failure(kind, f"expected a regular {name}", status) from exc
    if path.is_symlink() or not path.is_file():
        raise Failure(kind, f"expected a regular {name}", status)
    return path.open("rb")


def read(path):
    with open_regular(path) as stream:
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


def profile(program):
    if program.logic == "QF_LIA":
        return FORMAT
    if program.logic == "QF_AUFLIA":
        return SLICE_FORMAT
    if program.called_names.intersection({"sum_chunks", "try_sum_chunks"}):
        return PARALLEL_FORMAT
    if program.logic.endswith("NIA"):
        groups = (program.functions, program.layouts, program.union_decls)
        if not any(item.node.has_variable_divisor(program.bounds)
                   for group in groups for item in group.values()):
            return PRODUCT_FORMAT
        return DIVISION_FORMAT
    if program.logic == "AUFLIA":
        if "count_byte" in program.called_names:
            return COUNT_FORMAT
        if program.storage:
            return VECTOR_FORMAT
        if program.output.expand:
            return OUTPUT_FORMAT
        return BYTE_FORMAT if program.byte_terms else RANGE_FORMAT
    reject("certificates do not support this arithmetic profile", "certificate_profile")


def answer(facts, work, *, replaying=False):
    """Decide a question without a solver. The kernel checks the evidence before anyone uses it."""
    from . import local_ranges, range_kernel
    try:
        if replaying:
            from . import replay_terms
            nodes = replay_terms.encode(facts)
        else:
            from . import integer_terms
            nodes, _ = integer_terms.encode(facts, ranges=True)
        # Nothing else is left to try, so this may take longer than usual.
        (kind, found), = local_ranges.evidence(tuple(map(tuple, nodes)), kernel.Budget(work), focused=True).items()
        range_kernel.check(nodes, found, kernel.Budget(), witness=kind == "witness")
        return kind, found
    except kernel.Invalid:
        return None, None


class Evidence:
    """The file supplies hints, never assumptions, declarations or questions."""

    transient = False

    def __init__(self, data=None, *, no_z3=False):
        self.replaying = data is not None
        self.uses_kernel = self.replaying or no_z3
        self.search_budget = kernel.Budget(MAX_WORK) if no_z3 and not self.replaying else None
        self.document = parse(data) if self.replaying else {"questions": []}
        self.questions = self.document["questions"]
        self.budget = kernel.Budget(MAX_WORK)
        self.model_questions = 0
        self.model_budget = self.search_budget or kernel.Budget(MAX_WORK)
        self.count = self.witnesses = self.probes = self.clause_queries = self.case_queries = 0
        self.bound = False
        self.incomplete = False
        self.local_first = False
        self.ranged = False
        # Both ways of writing down a word may need a full local search.
        # Across the whole run, allow at most one extra search budget for
        # discarded attempts. Checking the evidence has just one budget.
        self.retry_work = MAX_WORK if self.search_budget else 0
        self.local_work = 0

    def begin(self, program, target, library, *, focus=False):
        if self.bound:
            reject("a certificate is for one verification run")
        self.program = program
        self.format = profile(program)
        self.local_first = program.writable_slices
        self.local_work = program.second_look
        if self.transient and program.storage:
            # A vector proof can compare several generations of the same
            # data. Try the local read indices before asking for a model
            # of all the arrays. The proposed answer still has to match.
            self.local_work = max(self.local_work, 3_000_000)
        # Paths and cache identities are machine-local. Bind the content
        # and order of every module and regenerate the resolved program.
        unit = {"format": self.format, "target": target, "usize_bits": program.data["usize_bits"],
                "entry": program.data["target"], "library": library,
                "modules": [sha256(data).hexdigest() for data in program.sources]}
        if "packages" in program.data:
            # Bind the full locks, including sources outside the import graph.
            # Module IDs distinguish equal bytes reached under different names.
            unit["packages"] = program.data["packages"]
            unit["module_ids"] = [module["id"] for module in program.data["modules"]]
        if focus:
            # A draft can have missing or weak public contracts. Its
            # evidence cannot stand in for an executable or library proof.
            unit["focus"] = True
        if self.replaying:
            saved = self.document["unit"]
            if (set(saved) != set(unit) or any(type(saved[k]) is not type(v) or saved[k] != v
                                               for k, v in unit.items())):
                reject("the certificate does not match these sources, entry point or target", "certificate_context")
        self.document["unit"] = unit
        self.bound = True

    @property
    def ranges(self):
        """Does this question need a range proof? The function at hand decides, never the file."""
        return self.format in RANGE_FORMATS or self.program.quantified

    @property
    def slices(self):
        return self.program.typed_slices and not self.ranges

    def mark_words(self):
        """Remember this place in case the proof restarts with other rules."""
        remaining = self.search_budget.remaining if self.search_budget else 0
        return self.count, self.witnesses, self.model_questions, self.incomplete, self.ranged, remaining

    def rewind_words(self, mark):
        """Discard the attempt's questions without resetting the checker's limits."""
        self.count, self.witnesses, self.model_questions, self.incomplete, self.ranged, remaining = mark
        if not self.replaying:
            del self.questions[self.count:]
        if self.search_budget:
            spent = min(self.retry_work, remaining - max(0, self.search_budget.remaining))
            self.retry_work -= spent
            self.search_budget.remaining = max(0, self.search_budget.remaining) + spent

    def register(self, location, nodes):
        if not self.bound or self.count >= MAX_QUESTIONS:
            reject("certificate question limit exceeded", "certificate_limit")
        self.count += 1
        return sha256(packed((location, nodes))).hexdigest()

    def model(self, helper, goal, facts, *, reachable):
        """Check one scalar question in a pinned runtime model."""
        from . import replay_terms

        try:
            nodes = replay_terms.encode(facts)
            key = self.register(("runtime", helper, goal), nodes)
            self.budget.use(len(nodes))
            self.model_questions += 1
            if self.replaying:
                if self.count > len(self.questions):
                    reject(f"missing runtime question for {goal}")
                row = self.questions[self.count-1]
                if row.get("question") != key:
                    reject(f"runtime question does not match {goal}")
            else:
                from . import integer_search

                problem = product_kernel.ModelProblem(nodes, self.model_budget)
                if reachable:
                    answer = integer_search.evidence(nodes, self.model_budget, problem=problem)
                else:
                    answer = {"refutation": integer_search.refutation(problem, self.model_budget)}
                row = dict(answer, question=key)
            if reachable:
                if "witness" not in row:
                    raise kernel.Invalid("missing example for the model premises")
                kernel.evaluate(nodes, row["witness"])
                self.witnesses += 1
            else:
                if "refutation" not in row:
                    raise kernel.Invalid("missing proof of the runtime claim")
                product_kernel.ModelProblem(nodes, self.budget).refute(row["refutation"], self.budget)
            if not self.replaying:
                self.questions.append(row)
        except kernel.Invalid as exc:
            reject(f"cannot certify {helper} model goal {goal}. {exc}",
                   "certificate_invalid" if self.replaying else "certificate_open")

    def encode(self, fn, site, facts):
        if self.uses_kernel:
            from . import replay_terms
            nodes, variables = replay_terms.encode(facts), ()
        else:
            from . import integer_terms
            nodes, variables = integer_terms.encode(facts, ranges=self.ranges)
        return (fn.file, fn.node.start, site.start if site is not None else None), nodes, variables

    def expects(self, fn, site, facts):
        """Whether a saved proof goes on with this question. A new one can go on with any."""
        if not self.replaying:
            return True
        if self.count >= len(self.questions):
            return False
        location, nodes, _ = self.encode(fn, site, facts)
        self.budget.use(len(nodes))
        row = self.questions[self.count]
        return type(row) is dict and row.get("question") == sha256(packed((location, nodes))).hexdigest()

    def mark_split(self):
        return self.count, len(self.questions), self.witnesses, self.incomplete

    def rewind_split(self, mark):
        """Forget the questions since then. The work on them still counts."""
        self.count, length, self.witnesses, self.incomplete = mark
        del self.questions[length:]

    def question(self, fn, site, facts):
        self.ranged |= self.ranges
        location, nodes, variables = self.encode(fn, site, facts)
        key = self.register(location, nodes)
        # Bind the question to the original reads and array identities
        # before reproducing the finite scalar question on each path.
        if self.slices:
            nodes = slice_terms.lower(nodes)
        self.budget.use(len(nodes))
        return key, nodes, variables

    def check(self, nodes, row):
        if self.ranges:
            from . import range_kernel
            witness = "witness" in row
            kind = "witness" if witness else "refutation"
            if set(row) != {"question", kind}:
                raise kernel.Invalid("expected a single range proof")
            range_kernel.check(nodes, row[kind], self.budget, witness=witness)
            self.witnesses += int(witness)
            return witness
        if set(row) == {"question", "witness"}:
            kernel.evaluate(nodes, row["witness"])
            self.witnesses += 1
            return True
        if set(row) != {"question", "refutation"}:
            reject("expected exactly one witness or refutation")
        division_kernel.Problem(nodes, self.budget).refute(row["refutation"], self.budget)
        return False

    def probe(self):
        self.probes += 1
        if self.probes > MAX_QUESTIONS:
            raise kernel.Unsupported("range search exceeds the query limit")

    def clause_probe(self):
        self.probe()
        self.clause_queries += 1

    def case_probe(self):
        if self.probes >= MAX_QUESTIONS:
            reject("case search exceeds the query limit", "certificate_limit")
        self.probe()
        self.case_queries += 1

    def suggested(self, nodes, kind):
        """Try the search without a solver first where it is much quicker.

        Contents written in several loops or calls leave many cases. The
        local search shares conflicts between them. It has to reach the
        solver's verdict, and the caller still checks every step.
        """
        if not self.local_work:
            return None
        from . import local_ranges
        try:
            return local_ranges.evidence(tuple(map(tuple, nodes)), kernel.Budget(self.local_work), focused=self.local_first).get(kind)
        except kernel.Invalid:
            return None

    def record(self, fn, site, facts, model, *, failure=False):
        from .integer_search import refutation
        import z3

        try:
            key, nodes, variables = self.question(fn, site, facts)
            row = {"question": key}
            if any(n[0] == "prefix" for n in nodes):
                from . import range_search
                row.update(range_search.count_evidence(nodes, variables, model, self.model_budget))
            elif self.ranges:
                from . import range_search
                kind = "witness" if model is not None else "refutation"
                try:
                    # The caller may already have evidence instead of a model.
                    row[kind] = model if type(model) is dict else self.suggested(nodes, kind) or range_search.evidence(
                        nodes, variables, model, self.probe, self.clause_probe)
                except kernel.Unsupported:
                    if failure or not self.local_first:
                        raise
                    # The solver can lose its way where more steps of the local
                    # search do not. All such questions share one budget.
                    from . import local_ranges
                    found = local_ranges.evidence(tuple(map(tuple, nodes)), self.model_budget, focused=True).get(kind)
                    if found is None:
                        raise
                    row[kind] = found
            elif model is not None:
                values = [model.eval(term, model_completion=True) for term in variables]
                row["witness"] = [z3.is_true(v) if z3.is_bool(v) else v.as_long() for v in values]
            else:
                budget = kernel.Budget()
                row["refutation"] = refutation(division_kernel.Problem(nodes, budget), budget)
            # Search is untrusted. Replay every step before accepting it.
            witness = self.check(nodes, row)
            if model is None and witness:
                raise kernel.Invalid("a checked witness contradicts the proposed refutation")
            self.questions.append(row)
            return witness
        except kernel.Invalid as exc:
            if failure:
                # This run has already failed a source obligation. Its
                # diagnostic takes precedence over search limits. Never
                # serialize an incomplete proof, even for a failing run.
                self.incomplete = True
                return
            reject(f"cannot certify question {self.count} in {fn.name}. {exc}", "certificate_open")

    def refute(self, fn, site, facts):
        """Record that these facts clash if a short local search finds out why. Otherwise change nothing."""
        before = self.mark_split()
        try:
            key, nodes, _ = self.question(fn, site, facts)
            found = self.suggested(nodes, "refutation")
            if found is not None and not self.check(nodes, row := {"question": key, "refutation": found}):
                self.questions.append(row)
                return True
        except kernel.Invalid:
            pass
        self.rewind_split(before)
        return False

    def decide(self, fn, site, facts):
        if self.replaying:
            return self.replay(fn, site, facts)
        from . import integer_search, local_ranges

        try:
            key, nodes, _ = self.question(fn, site, facts)
            # Independently reconstruct every bound and check the proposed
            # answer before the source verifier may use it.
            question = tuple(map(tuple, nodes))
            suggestion = (local_ranges.evidence(question, self.search_budget, focused=self.local_first) if self.ranges
                          else integer_search.evidence(question, self.search_budget))
            row = dict(suggestion, question=key)
            witness = self.check(nodes, row)
            self.questions.append(row)
            return True if witness else None
        except kernel.Invalid as exc:
            self.incomplete = True
            reject(f"cannot certify question {self.count} in {fn.name}. {exc}", "certificate_open")

    def optional(self, fn, site, facts, kind, ask):
        """Whether this question has a witness or a refutation, as kind says. Without one it leaves no row.

        A replay asks the same questions in the same order. A row for another question means that this one
        stayed open when the file was made.
        """
        before, whole = self.mark_split(), self.search_budget
        matched = False
        try:
            if self.replaying:
                key, nodes, _ = self.question(fn, site, facts)
                row = self.questions[self.count-1] if self.count <= len(self.questions) else {}
                if type(row) is dict and row.get("question") == key and kind in row:
                    matched = True
                    self.check(nodes, row)
                    return True
            else:
                if whole is not None:
                    self.search_budget = kernel.Budget(min(OPTIONAL_WORK, whole.remaining))
                if ask() == (kind == "witness"):
                    return True
        except kernel.Invalid as exc:
            # The generator may have skipped a question that could not be
            # encoded. Once a row matches, its evidence must be valid.
            if matched:
                reject(f"invalid evidence for question {self.count} in {fn.name}. {exc}")
        except Failure:
            if matched:
                raise
        finally:
            if self.search_budget is not whole:
                whole.remaining -= min(OPTIONAL_WORK, whole.remaining)-self.search_budget.remaining
                self.search_budget = whole
        self.rewind_split(before)
        return False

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
        if self.incomplete or not self.bound or not self.count or self.count != len(self.questions):
            reject("the certificate includes missing or unused questions")
        return {"format": self.format, "replayed": self.replaying, "questions": self.count,
                "witnesses": self.witnesses, "refutations": self.count-self.witnesses,
                "solver_queries": 0 if self.uses_kernel else self.count-self.model_questions+self.probes,
                **({"model_questions": self.model_questions} if self.model_questions else {}),
                **({"generator": "local_ranges" if self.ranged else "integer_search"}
                   if self.search_budget else {}),
                **({"instance_queries": self.probes-self.clause_queries-self.case_queries,
                    "case_queries": self.case_queries, "clause_queries": self.clause_queries} if self.ranged else {})}

    def serialize(self):
        self.finish()
        data = packed(self.document)+b"\n"
        if len(data) > MAX_SIZE:
            reject("certificate exceeds the size limit", "certificate_limit")
        return data
