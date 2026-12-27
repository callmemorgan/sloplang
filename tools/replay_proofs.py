"""Replay every saved source proof and report each one that no longer matches."""

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import certificates, integer_kernel as kernel, verified


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def find(folder):
    """List the proofs in a folder and index its Slop files by content, which is how a proof names them."""
    proofs, sources = [], {}
    for parent, folders, names in os.walk(folder):
        folders[:] = sorted(name for name in folders if name != "build" and not name.startswith("."))
        for path in (Path(parent, name) for name in sorted(names)):
            if path.suffix == ".proof":
                proofs.append(path)
            elif path.suffix == ".slop" and path.is_file():  # An editor can leave a broken link here.
                sources.setdefault(digest(path), path)
    return proofs, sources


def word_size(compiler):
    bounds = verified.command_for(compiler, ROOT, ROOT/"std/bounds.slop", subject="fits_range")
    return verified.native([*bounds, "--proof-input"])["usize_bits"]


def named_after(proof):
    """Find the source beside a proof that shares its name, such as area.slop for area-wasm.proof."""
    beside = (path for path in proof.parent.glob("*.slop") if f"{proof.stem}-".startswith(f"{path.stem}-"))
    return max(beside, key=lambda path: len(path.stem), default=None)


def locate(proof, sources):
    """Return the source, target, word size and library function of a proof. A ValueError says why there are none."""
    try:
        unit = json.loads(proof.read_bytes())["unit"]
        covered, target, width = unit["modules"][0], unit["target"], unit["usize_bits"]
        library = unit["entry"].partition("_")[2] if unit["library"] else None
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError(f"cannot read this proof. {type(exc).__name__}: {exc}") from exc
    source, expected = sources.get(covered), named_after(proof)
    if source is None:
        raise ValueError("it covers a source file that has changed or is missing")
    if expected and digest(expected) != covered:
        raise ValueError(f"it covers {os.path.relpath(source, proof.parent)}, not {expected.name}")
    return source, target, width, library


class NativeRecorder(certificates.Evidence):
    """Collect trusted source questions during replay without invoking the Python proof kernel."""

    def __init__(self, data):
        super().__init__(data)
        self.asked = []

    def mark_words(self):
        return (*super().mark_words(), len(self.asked))

    def rewind_words(self, mark):
        *base, asked_len = mark
        super().rewind_words(tuple(base))
        del self.asked[asked_len:]

    def mark_split(self):
        return (*super().mark_split(), len(self.asked))

    def rewind_split(self, mark):
        *base, asked_len = mark
        super().rewind_split(tuple(base))
        del self.asked[asked_len:]

    def _row_kind(self, row):
        if type(row) is not dict:
            certificates.reject("expected one witness or refutation for each question")
        has_w = "witness" in row
        has_r = "refutation" in row
        if has_w == has_r:
            certificates.reject("expected one witness or refutation for each question")
        return "witness" if has_w else "refutation"

    def _checker(self):
        return "ranges" if self.ranges else "slices" if self.slices else "scalar"

    def model(self, helper, goal, facts, *, reachable):
        from lab import replay_terms

        try:
            nodes = replay_terms.encode(facts)
            key = self.register(("runtime", helper, goal), nodes)
            self.budget.use(len(nodes))
            self.model_questions += 1
            if self.count > len(self.questions):
                certificates.reject(f"missing runtime question for {goal}")
            row = self.questions[self.count-1]
            if type(row) is not dict or row.get("question") != key:
                certificates.reject(f"runtime question does not match {goal}")
            kind = self._row_kind(row)
            if reachable and kind != "witness":
                raise kernel.Invalid("missing example for the model premises")
            if not reachable and kind != "refutation":
                raise kernel.Invalid("missing proof of the runtime claim")
            self.asked.append({"question": key, "checker": "model", "nodes": [list(n) for n in nodes]})
            if reachable:
                self.witnesses += 1
        except kernel.Invalid as exc:
            certificates.reject(f"cannot certify {helper} model goal {goal}. {exc}")

    def question(self, fn, site, facts):
        self.ranged |= self.ranges
        location, nodes, variables = self.encode(fn, site, facts)
        key = self.register(location, nodes)
        self.budget.use(len(nodes))
        return key, nodes, variables

    def optional(self, fn, site, facts, kind, ask):
        before = self.mark_split()
        matched = False
        try:
            key, nodes, _ = self.question(fn, site, facts)
            row = self.questions[self.count-1] if self.count <= len(self.questions) else {}
            if type(row) is dict and row.get("question") == key and kind in row:
                matched = True
                self._row_kind(row)
                self.asked.append({"question": key, "checker": self._checker(), "nodes": [list(n) for n in nodes]})
                self.witnesses += int(kind == "witness")
                return True
        except kernel.Invalid as exc:
            if matched:
                certificates.reject(f"invalid evidence for question {self.count} in {fn.name}. {exc}")
        except verified.Failure:
            if matched:
                raise
        self.rewind_split(before)
        return False

    def replay(self, fn, site, facts):
        try:
            key, nodes, _ = self.question(fn, site, facts)
            if self.count > len(self.questions):
                certificates.reject(f"missing question {self.count} for {fn.name}")
            row = self.questions[self.count-1]
            if type(row) is not dict or row.get("question") != key:
                certificates.reject(f"question {self.count} does not match {fn.name}")
            kind = self._row_kind(row)
            self.asked.append({"question": key, "checker": self._checker(), "nodes": [list(n) for n in nodes]})
            if kind == "witness":
                self.witnesses += 1
                return True
            return None
        except kernel.Invalid as exc:
            certificates.reject(f"invalid evidence for question {self.count} in {fn.name}. {exc}")


def replay_native(proof, sources, bits, compiler, verifier):
    """Replay one saved proof through the standalone native Slop proof kernel."""
    try:
        source, target, width, library = locate(proof, sources)
    except ValueError as exc:
        return "", str(exc)
    if target == "native" and width != bits:
        return f"needs a {width}-bit compiler", ""
    rerun = [sys.executable, "-I", "-S", ROOT/"tools/replay_proofs.py", "--native-kernel",
             "--verifier", str(verifier), proof.parent]
    parsed = subprocess.run([str(verifier), "--parse-cert", str(proof)],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if parsed.returncode:
        detail = parsed.stderr.strip() or "native proof kernel rejected the certificate schema"
        return "", f"{detail}\nRun it again with: {shlex.join(map(str, rerun))}"
    try:
        data = certificates.read(proof)
        recorder = NativeRecorder(data)
        command = verified.command_for(compiler, ROOT, source.absolute(), target=target, subject=library or "main")
        verified.prove_unit(command, library=library is not None, evidence=recorder)
    except (verified.Failure, OSError, ValueError) as exc:
        return "", f"{exc}\nRun it again with: {shlex.join(map(str, rerun))}"
    payload = {"unit": recorder.document["unit"], "questions": recorder.asked}
    with tempfile.TemporaryDirectory(prefix="slop-native-replay-") as work:
        q_path = Path(work, "questions.json")
        q_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="ascii")
        # The recorder used each evidence kind to choose the next question.
        # Check those exact bytes even if the proof path changes temporarily.
        checked = subprocess.run([str(verifier), "--cert", "-", "--questions", str(q_path)],
                                 input=data, capture_output=True)
    if checked.returncode:
        detail = checked.stderr.decode(errors="replace").strip() or "native proof kernel rejected the certificate"
        return "", f"{detail}\nRun it again with: {shlex.join(map(str, rerun))}"
    try:
        if certificates.read(proof) != data:
            return "", f"certificate changed during replay\nRun it again with: {shlex.join(map(str, rerun))}"
    except (verified.Failure, OSError) as exc:
        return "", f"{exc}\nRun it again with: {shlex.join(map(str, rerun))}"
    return "", ""


def replay(proof, sources, bits, *, compiler=None, verifier=None):
    """Return why a proof was left out and why it failed. Both are empty when it replays."""
    if verifier is not None:
        return replay_native(proof, sources, bits, compiler or Path(os.environ.get("SLOPC", ROOT/"build/slopc")), verifier)
    try:
        source, target, width, library = locate(proof, sources)
    except ValueError as exc:
        return "", str(exc)
    if target == "native" and width != bits:
        return f"needs a {width}-bit compiler", ""
    command = [sys.executable, "-I", "-S", ROOT/"tools/certify.py", source, "--target", target, "--recheck", proof]
    if library:
        command += ["--library", library]
    ran = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    return "", ran.returncode and f"{ran.stderr.strip()}\nRun it again with: {shlex.join(map(str, command))}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT, help="where to look for proofs and their sources")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="proofs to replay at once")
    parser.add_argument("--native-kernel", action="store_true",
                        help="check certificate evidence with the native Slop proof kernel (build/slop-verify)")
    parser.add_argument("--verifier", type=Path, default=None,
                        help="path to the compiled slop-verify binary (requires --native-kernel)")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.verifier is not None and not args.native_kernel:
        parser.error("--verifier requires --native-kernel")
    proofs, sources = find(args.folder)
    if not proofs:
        parser.error(f"found no proofs in {args.folder}")
    compiler = Path(os.environ.get("SLOPC", ROOT/"build/slopc"))
    try:
        bits = word_size(compiler)
    except (verified.Failure, OSError) as exc:
        parser.error(f"cannot use this compiler. {exc}")
    if args.native_kernel:
        verifier = Path(args.verifier or os.environ.get("SLOP_VERIFY", ROOT/"build/slop-verify"))
        verifier = Path(os.path.abspath(verifier))
        if not verifier.is_file() or not os.access(verifier, os.X_OK):
            parser.error(f"cannot use native proof kernel at {verifier}. Build it with: make build/slop-verify")
        if args.jobs == 1 or len(proofs) == 1:
            results = [replay_native(proof, sources, bits, compiler, verifier) for proof in proofs]
        else:
            count = len(proofs)
            with ProcessPoolExecutor(args.jobs) as pool:
                results = list(pool.map(replay_native, proofs, [sources]*count, [bits]*count,
                                        [compiler]*count, [verifier]*count))
    else:
        with ThreadPoolExecutor(args.jobs) as pool:
            results = list(pool.map(lambda proof: replay(proof, sources, bits), proofs))
    failed = 0
    for proof, (left_out, problem) in zip(proofs, results):
        name = os.path.relpath(proof, args.folder)
        if left_out:
            print(f"Skipped {name}, which {left_out}.")
        elif problem:
            failed += 1
            print(f"{name}: {problem}", file=sys.stderr)
    skipped = sum(bool(left_out) for left_out, _ in results)
    if args.native_kernel:
        print(f"Replayed {len(proofs)-skipped-failed} saved proofs with the native kernel. {failed} failed.")
    else:
        print(f"Replayed {len(proofs)-skipped-failed} saved proofs without Z3. {failed} failed.")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
