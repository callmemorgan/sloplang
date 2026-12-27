"""Check every saved proof with the checker whose rules are proved in Lean.

This builds proofs/kernel, which checks the proof, and audits the finished
files. Then it replays each saved proof, writes down every question and asks the
proved checker again. A fixed set with bad evidence shows that the checker also
says no.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import certificates, verified
from tools import replay_proofs


PROOF = ROOT/"proofs/kernel"
CHECKER = ROOT/"build/kernel-proof/bin/check"


class Problem(Exception):
    """The proof, a saved proof or one of the answers is wrong."""


def run(*command, cwd=None):
    try:
        ran = subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    except OSError as exc:
        raise Problem(f"cannot run {command[0]}. {exc.strerror}. proofs/kernel/README.md says how to get Lean") from exc
    return ran.returncode, ran.stdout, ran.stderr


def lean(*command):
    status, out, err = run(*command, cwd=PROOF)
    if status:
        raise Problem(f"{' '.join(command)} failed.\n{out}{err}".rstrip())
    return out


def check_proof():
    """Build the proof with the pinned release, check it again on its own and return what the audit found."""
    release = (PROOF/"lean-toolchain").read_text().strip().partition(":v")[2]
    found = lean("lean", "--version")
    if not found.startswith(f"Lean (version {release},"):
        raise Problem(f"expected Lean {release}, found {found.strip()}")
    lean("lake", "build", "--wfail")  # A gap in a proof is only a warning.
    # A file can add a theorem without a check while Lean builds it. This reads the finished files.
    lean("lake", "env", "leanchecker", "Kernel")
    # The compiled program can still differ from the definitions that the proof is about.
    return lean("lake", "env", "lean", "--run", "Audit.lean").strip()


class Recorder(certificates.Evidence):
    """Replay a certificate and keep every question. All answers come from the parent class."""

    def __init__(self, data):
        super().__init__(data)
        self.asked = []
        self.runtime = False

    def model(self, *args, **options):
        self.runtime = True
        super().model(*args, **options)
        self.runtime = False

    def register(self, location, nodes):
        key = super().register(location, nodes)
        checker = "model" if self.runtime else "ranges" if self.ranges else "slices" if self.slices else "scalar"
        self.asked.append((key, checker, [list(node) for node in nodes]))
        return key


def questions(proof, sources, compilers):
    """Return why a proof was left out, why it failed and its questions with the saved evidence."""
    try:
        source, target, width, library = replay_proofs.locate(proof, sources)
        compiler = next((path for path, bits in compilers if target != "native" or width == bits), None)
        if compiler is None:
            return f"needs a {width}-bit compiler", "", []
        evidence = Recorder(certificates.read(proof))
        command = verified.command_for(compiler, ROOT, source.absolute(), target=target, subject=library or "main")
        verified.prove_unit(command, library=library is not None, evidence=evidence)
        rows = []
        for (key, checker, nodes), saved in zip(evidence.asked, evidence.questions, strict=True):
            if saved["question"] != key:
                raise ValueError("a question differs from the one in the certificate")
            rows.append({**saved, "checker": checker, "nodes": nodes})
        return "", "", rows
    except (verified.Failure, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError) as exc:
        return "", str(exc), []


def ask(files):
    """Return the proved checker's answers for each file of questions. A missing answer is an error."""
    status, out, err = run(CHECKER, *files)
    # A file name in an answer can contain Unicode line separators.
    *lines, summary = out.removesuffix("\n").split("\n")
    answers = []
    for path in files:
        count = len(json.loads(path.read_bytes())["questions"])
        mine, lines = lines[:count], lines[count:]
        mine = [line.removeprefix(f"{path} {n} ") for n, line in enumerate(mine, 1)]
        if len(mine) != count or not {*mine} <= {"accept", "reject"}:
            raise Problem(f"the proved checker did not answer every question. {err}".strip())
        answers.append(mine)
    accepted, total = sum(mine.count("accept") for mine in answers), sum(map(len, answers))
    if lines or summary != f"{accepted} accepted, {total-accepted} rejected" or status != (accepted < total or not total):
        raise Problem(f"the proved checker contradicts itself. {summary} {err}".strip())
    return answers


def check_cases():
    """The saved proofs hold only good evidence. A checker that accepts everything would pass them."""
    path = PROOF/"cases.json"
    cases = json.loads(path.read_bytes())["questions"]
    wrong = [f"it should {case['expected']} this case: {case['why']}"
             for case, answer in zip(cases, *ask([path]), strict=True) if answer != case["expected"]]
    if wrong:
        raise Problem("\n".join(["the proved checker gives a wrong answer", *wrong]))
    return cases


def check_saved(folder, compilers, jobs):
    proofs, sources = replay_proofs.find(folder)
    if not proofs:
        raise Problem(f"found no proofs in {folder}")
    names = [os.path.relpath(proof, folder) for proof in proofs]
    with tempfile.TemporaryDirectory(prefix="slop-questions-") as work, ProcessPoolExecutor(jobs) as pool:
        count, files, failed = len(proofs), {}, []
        for name, (left_out, problem, rows) in zip(names, pool.map(questions, proofs, [sources]*count, [compilers]*count)):
            if left_out:
                print(f"Skipped {name}, which {left_out}.")
            elif problem or not rows:
                failed.append(f"{name}: {problem or 'it has no questions'}")
            else:
                files[name] = Path(work, f"{len(files)}.json")
                files[name].write_text(json.dumps({"questions": rows}), encoding="ascii")
        answers = ask([*files.values()]) if files else []
        failed += [f"{name}: the proved checker rejects question {n}"
                   for name, mine in zip(files, answers) for n, answer in enumerate(mine, 1) if answer != "accept"]
    if failed or not files:
        raise Problem("\n".join(failed or ["no saved proof was checked"]))
    return len(files), sum(map(len, answers))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT, help="where to look for proofs and their sources")
    parser.add_argument("--compiler", type=Path, action="append", help="a compiler for native proofs of its word size. "
                        "Repeat it for another size")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="proofs to replay at once")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        compilers = [(path, replay_proofs.word_size(path)) for path in
                     args.compiler or [Path(os.environ.get("SLOPC") or ROOT/"build/slopc")]]
        print(check_proof())
        cases = check_cases()
        good = sum(case["expected"] == "accept" for case in cases)
        print(f"The proved checker accepts {good} good cases and rejects {len(cases)-good} bad ones.", flush=True)
        proofs, asked = check_saved(args.folder, compilers, args.jobs)
    except (Problem, verified.Failure, OSError) as exc:
        print(f"{parser.prog}: {exc}", file=sys.stderr)
        return 1
    print(f"It accepts all {asked:,} questions of {proofs} saved proofs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
