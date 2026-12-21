"""Check the arithmetic of number_text in std/core.slop at both usize widths."""

import json
import re
import sys
from hashlib import sha256
from pathlib import Path

import z3

if __spec__ is None:
    from prove_range import OPTIONS, Proof
else:
    from lab.prove_range import OPTIONS, Proof

SOURCE = Path(__file__).resolve().parents[1] / "std/core.slop"
FORMATTER = "7cae6789360479ccf18fc47c25d21d1ae9e128af24927e9eb4f255dfbf068308"


def check_source():
    data = SOURCE.read_bytes().replace(b"\r\n", b"\n")
    bodies = re.findall(rb"^pub fn number_text\(.*?^}$", data, re.MULTILINE | re.DOTALL)
    if len(bodies) != 1 or sha256(bodies[0]).hexdigest() != FORMATTER:
        raise ValueError("review changed number_text and its model")


def split(n):
    return n / 10, 48 + n % 10


def reverse(prefix, saved, count):
    return prefix > 0, prefix / 10, saved * 10 + prefix % 10, count + 1


def emit(saved, count):
    return count > 0, 48 + saved % 10, saved / 10, count - 1


def places(x, digits):
    return x == 0 if digits == 0 else z3.And(10**(digits-1) <= x, x < 10**digits)


def check_width(bits):
    proof = Proof("QF_LIA")
    maximum = 2**bits - 1
    width = len(str(maximum))
    n, prefix, saved, count = z3.Ints("n prefix saved count")
    valid = z3.And(0 <= n, n <= maximum)
    lengths = [z3.And(0 <= n, n < 10)] + [places(n, d) for d in range(2, width+1)]
    proof.prove("all inputs covered", valid, z3.Or(lengths))

    # With an empty prefix the final byte is the entire output, including for zero.
    initial, last = split(n)
    zero = z3.IntVal(0)
    proof.prove("zero stops both loops and writes one zero", z3.And(valid, n == 0),
                z3.And(z3.Not(reverse(initial, saved, count)[0]),
                       z3.Not(emit(zero, zero)[0]), last == 48))
    for digits, case in enumerate(lengths, 1):
        proof.prove(f"split {digits}-digit input", z3.And(valid, case),
                    z3.And(places(initial, digits-1), 48 <= last, last <= 57,
                           n == 10 * initial + (last - 48)))

    # With k prefix digits left, at most width-1-k digits have been saved.
    # Each step removes one digit and leaves the bound for the next step.
    for k in range(1, width):
        used = width - 1 - k
        path = z3.And(places(prefix, k), 0 <= saved, saved < 10**used,
                      0 <= count, count <= used)
        entered, rest, pushed, size = reverse(prefix, saved, count)
        proof.prove(f"reverse {k}-digit prefix", path,
                    z3.And(entered, places(rest, k-1), rest < prefix, saved * 10 <= maximum,
                           0 <= pushed, pushed < 10**(used+1), pushed <= maximum,
                           size == count + 1, size <= used + 1, size <= maximum))

        # Undo every step in reverse order. The count keeps zero digits live
        # even when the saved integer is zero. The first digit cannot be zero.
        active, byte, prior, left = emit(pushed, size)
        proof.prove(f"undo reversal of {k}-digit prefix", path,
                    z3.And(active, 48 <= byte, byte <= 57, z3.Implies(rest == 0, byte > 48),
                           prefix == 10 * rest + (byte - 48), prior == saved,
                           left == count, left < size))
    return {"usize_max": maximum, "decimal_lengths": width, "goals": proof.goals}


def verify():
    check_source()
    return {
        "proved": "number_text arithmetic model", "number_text_sha256": FORMATTER,
        "checks": {bits: check_width(bits) for bits in (32, 64)},
        "solver": {"z3": z3.get_version_string(), "logic": "QF_LIA", **OPTIONS},
        "ensures": "both loops terminate, arithmetic fits and output is canonical ASCII decimal",
        "assumes": ["the hand translation and Z3", "checked usize arithmetic and byte conversion",
                    "successful vector pushes and a snapshot preserving byte order"],
        "unproved": ["allocation, ownership and cleanup", "compilers, generated C and machine code"],
    }


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
