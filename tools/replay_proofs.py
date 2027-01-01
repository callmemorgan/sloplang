"""Replay every saved source proof and report each one that no longer matches."""

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import certificates, integer_kernel as kernel, native_kernel, proof_cache, verified

if os.name == "nt":
    from lab import win32, win_files

ACCEPTED_RE = re.compile(r"^[1-9][0-9]* accepted, 0 rejected\n\Z")


def show(command):
    if os.name == "nt":
        # PowerShell requires the call operator before a quoted executable.
        return "& " + " ".join("'" + str(arg).replace("'", "''") + "'" for arg in command)
    return shlex.join(map(str, command))


def digest(path):
    if os.name == "nt":
        with open(win_files.regular(path), "rb") as stream:
            return sha256(stream.read()).hexdigest()
    return sha256(path.read_bytes()).hexdigest()


def find(folder):
    """List the proofs in a folder and index its Slop files by content, which is how a proof names them."""
    proofs, sources = [], {}
    for parent, folders, names in os.walk(folder):
        folders[:] = sorted(name for name in folders if name != "build" and not name.startswith("."))
        if os.name == "nt":
            folders[:] = [name for name in folders if not win_files.reparse(Path(parent, name))]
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
        data = certificates.read(proof) if os.name == "nt" else proof.read_bytes()
        unit = json.loads(data)["unit"]
        covered, target, width = unit["modules"][0], unit["target"], unit["usize_bits"]
        library = unit["entry"].partition("_")[2] if unit["library"] else None
    except (verified.Failure, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError(f"cannot read this proof. {type(exc).__name__}: {exc}") from exc
    source, expected = sources.get(covered), named_after(proof)
    if source is None:
        raise ValueError("it covers a source file that has changed or is missing")
    if expected and digest(expected) != covered:
        raise ValueError(f"it covers {os.path.relpath(source, proof.parent)}, not {expected.name}")
    return source, target, width, library


class NativeRecorder(native_kernel.Questions):
    """Collect trusted source questions during replay without invoking the Python proof kernel."""

    def _row_kind(self, row):
        if type(row) is not dict:
            certificates.reject("expected one witness or refutation for each question")
        has_w = "witness" in row
        has_r = "refutation" in row
        if has_w == has_r:
            certificates.reject("expected one witness or refutation for each question")
        return "witness" if has_w else "refutation"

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

    def check(self, nodes, row):
        """Leave the decision to the native kernel. Replay itself only needs to know what the row claims."""
        witness = self._row_kind(row) == "witness"
        self.witnesses += int(witness)
        return witness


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
                            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace")
    if parsed.returncode:
        detail = parsed.stderr.strip() or "native proof kernel rejected the certificate schema"
        return "", f"{detail}\nRun it again with: {show(rerun)}"
    try:
        data = certificates.read(proof)
        recorder = NativeRecorder(data)
        command = verified.command_for(compiler, ROOT, source.absolute(), target=target, subject=library or "main")
        verified.prove_unit(command, library=library is not None, evidence=recorder)
        native_kernel.check(data, recorder.document["unit"], recorder.asked, verifier=verifier)
        if certificates.read(proof) != data:
            return "", f"certificate changed during replay\nRun it again with: {show(rerun)}"
    except (verified.Failure, OSError, ValueError) as exc:
        return "", f"{exc}\nRun it again with: {show(rerun)}"
    return "", ""


def replay_native_encode(proof, sources, bits, compiler, verifier, strict=False):
    """Replay one saved proof directly via slopc --proof-unit|--proof-library and slop-verify --verify-unit."""
    try:
        source, target, width, library = locate(proof, sources)
    except ValueError as exc:
        return "", str(exc), ""
    if target == "native" and width != bits:
        return f"needs a {width}-bit compiler", "", ""
    rerun = [sys.executable, "-I", "-S", ROOT/"tools/replay_proofs.py",
             "--strict-native-encode" if strict else "--native-encode",
             "--verifier", str(verifier), proof.parent]
    command = verified.command_for(compiler, ROOT, source.absolute(), target=target, subject=library or "main")
    unit_flag = "--proof-library" if library else "--proof-unit"
    env = dict(os.environ, SLOP_FOCUS_EXE=os.fspath(compiler) if os.name == "nt" else
               shutil.which(str(compiler)) or os.fspath(compiler))
    try:
        tree = subprocess.run([*command, unit_flag], stdin=subprocess.DEVNULL,
                              capture_output=True, env=env)
    except OSError as exc:
        return "", f"{exc}\nRun it again with: {show(rerun)}", ""
    if tree.returncode:
        detail = tree.stderr.decode(errors="replace").strip() or f"{compiler} exited with {tree.returncode}"
        return "", f"{detail}\nRun it again with: {show(rerun)}", ""
    try:
        ran = subprocess.run([str(verifier), "--target", target, "--verify-unit", "-", str(proof)],
                             input=tree.stdout, capture_output=True)
    except OSError as exc:
        return "", f"{exc}\nRun it again with: {show(rerun)}", ""
    stdout = ran.stdout.decode(errors="replace")
    stderr = ran.stderr.decode(errors="replace")
    if ran.returncode == 0:
        if not ACCEPTED_RE.fullmatch(stdout):
            detail = stdout.strip() or "unexpected verifier response"
            return "", f"slop-verify returned unexpected output: {detail}\nRun it again with: {show(rerun)}", ""
        return "", "", "native"
    if ran.returncode == 2 and stdout == "" and stderr == "unsupported_native_encode\n":
        if strict:
            return "", f"unsupported_native_encode\nRun it again with: {show(rerun)}", "unsupported"
        left_out, problem = replay_native(proof, sources, bits, compiler, verifier)
        return left_out, problem, "" if problem else "fallback"
    detail = stderr.strip() or f"slop-verify exited with {ran.returncode}"
    return "", f"{detail}\nRun it again with: {show(rerun)}", ""


def replay(proof, sources, bits, *, compiler=None, verifier=None):
    """Return why a proof was left out and why it failed. Both are empty when it replays."""
    if verifier is not None:
        return replay_native(proof, sources, bits, compiler or verified.default_compiler(), verifier)
    try:
        source, target, width, library = locate(proof, sources)
    except ValueError as exc:
        return "", str(exc)
    if target == "native" and width != bits:
        return f"needs a {width}-bit compiler", ""
    command = [sys.executable, "-I", "-S", ROOT/"tools/certify.py", source, "--target", target, "--recheck", proof]
    if library:
        command += ["--library", library]
    ran = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace")
    return "", ran.returncode and f"{ran.stderr.strip()}\nRun it again with: {show(command)}"


def main():
    if os.name == "nt":
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                stream.reconfigure(encoding="utf-8", newline="\n")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT, help="where to look for proofs and their sources")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="proofs to replay at once")
    parser.add_argument("--native-kernel", action="store_true",
                        help="check certificate evidence with the native Slop proof kernel (build/slop-verify)")
    parser.add_argument("--native-encode", action="store_true",
                        help="encode and check saved proofs directly with slop-verify --verify-unit (falling back to --native-kernel when unsupported)")
    parser.add_argument("--strict-native-encode", action="store_true",
                        help="like --native-encode, but fail if any proof falls back with unsupported_native_encode")
    parser.add_argument("--verifier", type=Path, default=None,
                        help="path to the compiled slop-verify binary (requires --native-kernel or --native-encode)")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    use_native_encode = args.native_encode or args.strict_native_encode
    if args.native_kernel and use_native_encode:
        parser.error("--native-kernel cannot be combined with --native-encode")
    if args.verifier is not None and not (args.native_kernel or use_native_encode):
        parser.error("--verifier requires --native-kernel or --native-encode")
    try:
        proofs, sources = find(args.folder)
    except OSError as exc:
        parser.error(f"cannot read proof sources. {exc}")
    if not proofs:
        parser.error(f"found no proofs in {args.folder}")
    compiler = Path(verified.default_compiler())
    try:
        if os.name == "nt":
            compiler = Path(win32.executable(compiler))
        bits = word_size(compiler)
    except (verified.Failure, OSError) as exc:
        parser.error(f"cannot use this compiler. {exc}")
    native_count = fallback_count = unsupported_count = 0
    if use_native_encode or args.native_kernel:
        verifier = args.verifier or os.environ.get("SLOP_VERIFY", proof_cache.KERNEL)
        if os.name == "nt":
            try:
                verifier = Path(win32.executable(verifier))
            except OSError as exc:
                parser.error(f"cannot use native proof kernel. {exc}")
        else:
            verifier = Path(os.path.abspath(verifier))
        if not verifier.is_file() or not os.access(verifier, os.X_OK):
            parser.error(f"cannot use native proof kernel at {verifier}. Build it with: make build/slop-verify")
    if use_native_encode:
        strict = args.strict_native_encode
        if args.jobs == 1 or len(proofs) == 1:
            encoded = [replay_native_encode(proof, sources, bits, compiler, verifier, strict) for proof in proofs]
        else:
            count = len(proofs)
            with ProcessPoolExecutor(args.jobs) as pool:
                encoded = list(pool.map(
                    replay_native_encode, proofs, [sources]*count, [bits]*count,
                    [compiler]*count, [verifier]*count, [strict]*count,
                ))
        results = [(left_out, problem) for left_out, problem, _ in encoded]
        native_count = sum(mode == "native" for _, _, mode in encoded)
        fallback_count = sum(mode == "fallback" for _, _, mode in encoded)
        unsupported_count = sum(mode == "unsupported" for _, _, mode in encoded)
    elif args.native_kernel:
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
    if use_native_encode:
        extra = f", {unsupported_count} unsupported" if unsupported_count else ""
        print(f"Replayed {len(proofs)-skipped-failed} saved proofs ({native_count} native-encoded, {fallback_count} fallback{extra}). {failed} failed.")
    elif args.native_kernel:
        print(f"Replayed {len(proofs)-skipped-failed} saved proofs with the native kernel. {failed} failed.")
    else:
        print(f"Replayed {len(proofs)-skipped-failed} saved proofs without Z3. {failed} failed.")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
