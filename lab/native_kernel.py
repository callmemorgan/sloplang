"""Bind proof evidence to the questions asked by the source verifier."""

from pathlib import Path
import subprocess
import tempfile

from . import certificates, proof_cache
from .focus_proof import Failure


def check(data, unit, asked, *, verifier=None):
    """Use the original certificate bytes, even if the file changes during the check."""
    verifier = verifier or proof_cache.KERNEL
    with tempfile.TemporaryDirectory(prefix=".slop-kernel-") as work:
        questions = Path(work).resolve() / "questions.json"
        questions.write_bytes(certificates.packed({"unit": unit, "questions": asked}))
        try:
            result = subprocess.run([verifier, "--cert", "-", "--questions", questions],
                                    input=data, capture_output=True)
        except OSError as exc:
            raise Failure("proof_dependencies", "Cannot run slop-verify. In a Slop checkout, run make ready. "
                          "For an installed copy, reinstall Slop.", 2) from exc
    if result.returncode or result.stdout != f"{len(asked)} accepted, 0 rejected\n".encode():
        detail = result.stderr[:512].decode(errors="replace").strip() or "unexpected verifier response"
        failed = subprocess.CalledProcessError(result.returncode, result.args, stderr=result.stderr)
        raise Failure("certificate_invalid", f"slop-verify rejected the proof. {detail}") from failed


class Questions(certificates.Evidence):
    """Keep the questions independently of the answers, before lowering slice reads."""

    def __init__(self, data=None, *, no_z3=False):
        super().__init__(data, no_z3=no_z3)
        self.original = data
        self.asked = []

    def register(self, location, nodes):
        key = super().register(location, nodes)
        checker = ("model" if location[0] == "runtime" else "ranges" if self.ranges else
                   "slices" if self.slices else "scalar")
        self.asked.append({"question": key, "checker": checker, "nodes": nodes})
        return key

    def rewind_words(self, mark):
        super().rewind_words(mark)
        del self.asked[self.count:]

    def rewind_split(self, mark):
        super().rewind_split(mark)
        del self.asked[self.count:]


class Evidence(Questions):
    """Replay exactly the bytes used to rebuild the source questions."""

    def finish(self):
        report = super().finish()
        if self.replaying:
            check(self.original, self.document["unit"], self.asked)
        return report


class Fresh(Questions):
    """Certify just the new answers in a run that can also consume checked cache entries."""

    transient = True

    def __init__(self):
        super().__init__()

    def record(self, fn, site, facts, model, *, failure=False):
        mark = self.mark_split()
        try:
            return super().record(fn, site, facts, model, failure=failure)
        except Failure as exc:
            if exc.fields["code"] != "certificate_open" or failure:
                raise
            # A range proof can also settle a scalar question. The local
            # search can share conflicts between paths, or find a different
            # complete witness if Z3 supplied a partial one.
            from . import integer_kernel, local_ranges, range_kernel
            self.rewind_split(mark)
            kind = "refutation" if model is None else "witness"
            try:
                location, nodes, _ = self.encode(fn, site, facts)
                key = self.register(location, nodes)
                self.asked[-1]["checker"] = "ranges"
                proof = local_ranges.evidence(tuple(map(tuple, nodes)), self.model_budget, focused=True)
                if kind not in proof:
                    raise exc
                range_kernel.check(nodes, proof[kind], self.budget, witness=model is not None)
            except integer_kernel.Invalid:
                raise exc from None
            self.questions.append(dict(proof, question=key))
            self.witnesses += int(model is not None)
            return model is not None

    def check_fresh(self):
        # A full cache hit can have no new questions. Never write this
        # batch out as a standalone proof of the whole program.
        cached = self.program.cached == self.program.functions.keys()
        if not cached or self.count or self.questions or self.incomplete:
            check(self.serialize(), self.document["unit"], self.asked)
