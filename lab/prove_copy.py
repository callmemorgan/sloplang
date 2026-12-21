"""Inductive, source-bound checks of copy_new and the staged output protocol."""

import argparse
import json
import subprocess
import sys

import z3

from lab import copy_flow
from lab.prove_range import OPTIONS, Proof


def flag(prefix, condition):
    return z3.Not(condition) if prefix == "!" else condition


def test(op, a, b):
    return a == b if op == "==" else a != b


def combine(op, a, b):
    return (z3.And if op == "&&" else z3.Or)(a, b)


def error_range(*codes):
    return z3.And(*(z3.And(0 <= e, e < 2**31) for e in codes))


def first(a, b):
    return z3.If(a != 0, a, b)


def check_writes(p, f, bits):
    # The ghost offset "copied" counts bytes in all previous chunks. Only
    # the within-chunk cursor is a machine word. The OS writes a prefix of
    # the requested bytes and reports its exact length on success.
    copied, length, at, actual, count, k = z3.Ints("copied length at actual count k")
    valid = z3.And(0 <= copied, 0 <= length, length <= 2**(bits-1)-1)

    def prefix(pos, written):
        return z3.And(valid, 0 <= pos, pos <= length, written == copied + pos)

    p.prove("write begins at the end of the previous prefix", valid, prefix(0, copied))
    head = prefix(at, actual)
    failed = z3.Bool("failed")
    more = z3.And(flag(f["sticky"], failed), at < length)
    p.prove("a failed writer accepts no more data", z3.And(head, failed), z3.Not(more))
    p.prove("a successful exit covers the entire chunk", z3.And(head, z3.Not(failed), z3.Not(more)),
            z3.And(at == length, actual == copied + length))
    live = z3.And(head, z3.Not(failed), more)
    n = z3.If(length-at > 65536, 65536, length-at)
    p.prove("write requests a nonempty in-bounds span", live,
            z3.And(0 < n, n <= 65536, at+n <= length))
    stop = count <= 0 if f["zero"] == "<=" else count < 0
    p.prove("zero progress ends the write with an error", z3.And(live, count == 0), stop)
    part = z3.And(live, 0 < count, count <= n)
    after = at + (count if f["advance"] == "(size_t)count" else n)
    p.prove("a short write advances by exactly the accepted prefix", part,
            z3.And(z3.Not(stop), prefix(after, actual+count), after > at, after < 2**bits))
    p.prove("each appended byte keeps its input offset", z3.And(part, 0 <= k, k < count),
            z3.And(actual+k == copied+(at+k), 0 <= at+k, at+k < after))


def check_copy(p, f, bits):
    limit = 2**bits-1
    i, read, written, size = z3.Ints("i read written size")
    block = int(f["block"])

    def prefix(index, seen, stored):
        return z3.And(0 <= index, index <= limit, index <= seen,
                      seen <= 65536*index, stored == seen)

    p.prove("start with an empty prefix and no EOF", True,
            z3.And(prefix(0, 0, 0), f["initial"] == "false"))
    head = prefix(i, read, written)
    guard = i < limit if f["test"] == "<" else i <= limit
    p.prove("the last allowed read leaves a representable counter", z3.And(head, guard),
            z3.And(i+1 <= limit, limit-(i+1) < limit-i))
    p.prove("each read requests at most 64 KiB", head, z3.And(0 < block, block <= 65536))
    step = z3.And(head, guard, 0 <= size, size <= min(block, 65536))
    empty = test(f["empty"], size, 0)
    p.prove("exactly an empty read takes the EOF branch", step, empty == (size == 0))
    full = z3.And(step, z3.Not(empty))
    p.prove("a completed chunk extends both prefixes by its length", full,
            prefix(i+1, read+size, written+size))

    # Scratch depths relative to the caller. An input chunk is allocated
    # at depth 2. Both cursors are at depth 1 and must survive each step.
    write_error, read_error, close_error = z3.Ints("write_error read_error close_error")
    codes = error_range(write_error, read_error, close_error)
    status = write_error * int(f["scale"])
    p.prove("write failures stop the loop with the original error", z3.And(full, codes, write_error > 0),
            z3.And(0 < status, status <= limit, status/2 == write_error, status%2 == 0))
    paths = {
        "empty": z3.And(step, empty),
        "failed": z3.And(full, codes, status != 0),
        "next": z3.And(full, codes, status == 0),
    }
    for branch, path in paths.items():
        depth = 2 - f[branch + "_leave"].count("slop_scratch_leave();")
        p.prove(f"{branch} releases exactly the chunk scope", path, depth == 1)
    p.prove("return releases the cursor scope exactly once", True,
            f["outer_leave"].count("slop_scratch_leave();") == 1)

    # Every loop exit is exhaustion, a zero-length read (EOF or error),
    # or a failed write. A failed read/close shares the empty branch with
    # EOF. Compare the compiler's guard with an independent condition.
    exhausted = z3.And(head, z3.Not(guard))
    stopped = z3.Or(exhausted, paths["empty"], paths["failed"])
    no_chunk = z3.And(guard, size == 0)
    exits = z3.And(stopped, codes, z3.Implies(z3.Not(no_chunk), read_error == 0),
                   z3.Implies(z3.Or(exhausted, no_chunk), write_error == 0))
    complete = z3.If(no_chunk, f["complete"] == "true", f["initial"] == "true")
    source = z3.If(status == 0, first(read_error, close_error), 0)
    finish = z3.And(status == 0, combine(f["publish_test"], test(f["source_test"], source, 0), complete))
    commit = z3.If(finish, f["submit"] == "true", f["release"] == "true")
    clean_eof = z3.And(i < limit, size == 0, read_error == 0, close_error == 0)
    p.prove("commit exactly after a clean EOF and input close", exits,
            z3.And(commit == clean_eof, z3.Implies(commit, written == read)))
    p.prove("read failure takes priority over input close", z3.And(exits, read_error > 0),
            z3.And(z3.Not(commit), source == read_error))
    p.prove("write failure takes priority over input close", z3.And(exits, write_error > 0),
            z3.And(z3.Not(commit), source == 0, status == 2*write_error))
    p.prove("read budget exhaustion reports CopyLimit", z3.And(exits, exhausted, close_error == 0),
            z3.And(i == limit, z3.Not(commit), z3.Not(complete), status == 0, source == 0))


def check_terminal(p, f, bits):
    # A successfully opened sink owns one descriptor and one directory
    # reference. All aliases are serialized. A close consumes a descriptor
    # even when it reports an error. A retry of unlink after EINTR targets
    # the same private temporary name.
    commit, occupied, took_effect = z3.Bools("commit occupied took_effect")
    prior, close, rename, remove, directory = z3.Ints("prior close rename remove directory")
    io, interrupted = z3.Ints("EIO EINTR")
    codes = z3.And(error_range(prior, close, rename, remove, directory, io, interrupted),
                   io != interrupted, io > 0, interrupted > 0)
    active = z3.And(codes, flag(f["once"], False))
    p.prove("finish and cancel request distinct terminal actions", codes,
            z3.And(f["finish"] == "true", f["cancel"] == "false",
                   f["release"] == "false", flag(f["once"], False)))
    file_error = first(prior, close)
    publish = z3.And(commit, flag(f["precondition"], file_error != 0))
    p.prove("publication requires all writes and the file close to succeed", active,
            publish == z3.And(commit, prior == 0, close == 0))
    # A successful rename always installs the file. EIO/EINTR may have
    # installed the file despite a lost reply. All other errors leave it
    # unpublished. A competing name excludes installation under NOREPLACE.
    lost = z3.Or(rename == io, rename == interrupted)
    installed = z3.And(publish, z3.Or(rename == 0, z3.And(lost, took_effect)))
    os_result = z3.And(active, z3.Implies(z3.And(occupied, f["noreplace"] == "1"), z3.Not(installed)))
    p.prove("an existing destination is never replaced", z3.And(os_result, occupied, publish),
            z3.Not(installed))
    confirmed = z3.And(publish, rename == 0)
    staged = z3.Not(confirmed)
    cleanup = flag(f["unlink"], staged)
    p.prove("attempt to unlink exactly when the temporary name may remain", os_result,
            cleanup == z3.Not(confirmed))
    error = first(file_error, z3.If(publish, rename, 0))
    error = first(error, z3.If(cleanup, remove, 0))
    error = first(error, directory)
    uncertain = z3.And(publish, z3.If(rename == 0, f["visible"] == "true",
                                     combine(f["unknown"], rename == io, rename == interrupted)))
    result = z3.If(error == 0, 0, int(f["encode"])*error + z3.If(uncertain, 1, 0))
    known = test(f["known"], result%2, 0)
    p.prove("status fits and decodes to the first system error", os_result,
            z3.And(0 <= result, result < 2**bits, result/int(f["decode"]) == error,
                   (result == 0) == (error == 0)))
    p.prove("a write error survives every cleanup error", z3.And(os_result, prior != 0),
            z3.And(result == 2*prior, z3.Not(installed)))
    p.prove("a failed file close blocks publication", z3.And(os_result, prior == 0, close != 0),
            z3.And(result == 2*close, z3.Not(installed)))
    p.prove("cancel reports a failed unlink before a directory error",
            z3.And(os_result, z3.Not(commit), file_error == 0, remove != 0),
            z3.And(result == 2*remove, z3.Not(installed)))
    p.prove("successful finish leaves a complete file", z3.And(os_result, commit, result == 0),
            z3.And(installed, confirmed, file_error == 0, directory == 0))
    p.prove("NotCreated excludes installation", z3.And(os_result, commit, result != 0, known),
            z3.Not(installed))
    p.prove("a lost rename reply is uncertain even if nothing changed", z3.And(os_result, publish, lost),
            z3.And(z3.Not(known), result/2 == rename))
    p.prove("a late directory failure is uncertain", z3.And(os_result, confirmed, directory != 0),
            z3.And(z3.Not(known), result/2 == directory, installed))
    p.prove("a definite rejection stays definite", z3.And(os_result, publish, rename != 0, z3.Not(lost)),
            z3.And(known, result/2 == rename))
    # A terminal sink retains its error and visibility bit, owns no
    # descriptors and cannot enter the publication block a second time.
    again = z3.Bool("again")
    conflict = test(f["conflict"], commit, again)
    enters = z3.And(z3.Not(conflict), flag(f["once"], True))
    p.prove("repeating through an alias queries the same result", z3.And(os_result, commit == again),
            z3.And(z3.Not(conflict), z3.Not(enters)))
    p.prove("a conflicting alias is rejected before any I/O", z3.And(os_result, commit != again),
            z3.And(conflict, z3.Not(enters)))


def check_width(facts, bits):
    proof = Proof("QF_LIA")
    check_writes(proof, facts, bits)
    check_copy(proof, facts, bits)
    check_terminal(proof, facts, bits)
    return proof.goals


def verify(compiler=None):
    runtime = copy_flow.runtime()
    files = [copy_flow.ENTRY, copy_flow.FS, copy_flow.ROOT / "std/io.slop"]

    def sources():
        return {str(path.relative_to(copy_flow.ROOT)): copy_flow.digest(path.read_text()) for path in files}

    original = sources()
    bodies, digest = copy_flow.extract(compiler)
    facts = copy_flow.emitted_facts(bodies) | copy_flow.runtime_facts(runtime)
    checks = {width: check_width(facts, width) for width in (32, 64)}
    if original != sources() or runtime != copy_flow.runtime():
        raise ValueError("copy sources changed during verification")
    return {
        "proved": "prefix preservation, publication guards and terminal cleanup for copy_new and staged output",
        "checks": checks, "generated_c_sha256": digest, "runtime_sha256": copy_flow.digest(runtime),
        "source_sha256": original, "solver": {"z3": z3.get_version_string(), "logic": "QF_LIA", **OPTIONS},
        "requires": ["successful setup, valid byte ranges, normal scratch cleanup and serialized aliases",
                     "trusted local Linux directory, private staging names and no-replace rename semantics"],
        "assumes": ["reviewed translation of the recognized C, helper semantics, C arithmetic and Z3",
                    "reads supply the input stream, writes accept the reported prefix, errno fits positive int32",
                    "close consumes a descriptor and only EIO/EINTR can mask a successful rename"],
        "unproved": ["compiler, allocation, path lookup, kernel, filesystem, crash recovery, power loss and liveness"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    try:
        print(json.dumps(verify(parser.parse_args().compiler), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
