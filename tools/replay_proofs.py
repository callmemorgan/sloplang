"""Replay every saved source proof and report each one that no longer matches."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import verified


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


def replay(proof, sources, bits):
    """Return why a proof was left out and why it failed. Both are empty when it replays."""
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
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    proofs, sources = find(args.folder)
    if not proofs:
        parser.error(f"found no proofs in {args.folder}")
    try:
        bits = word_size(os.environ.get("SLOPC", ROOT/"build/slopc"))
    except (verified.Failure, OSError) as exc:
        parser.error(f"cannot use this compiler. {exc}")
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
    print(f"Replayed {len(proofs)-skipped-failed} saved proofs without Z3. {failed} failed.")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
