"""Replay library proofs inside an application that explicitly opts out elsewhere.

The C of the proved functions then drops the overflow checks that the proofs rule out.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re

# This also loads the proof cache before anything else that a proof uses.
from lab import verified
from lab import certificates, promises, proven_arithmetic, prove_vector, versions
from lab.focus_proof import Failure, count, native


MAX_BYTES = 64 * 1024
MAX_LIBRARIES = 64


@dataclass(frozen=True)
class Library:
    source: Path
    entry: str
    proof: Path


def manifest(path):
    """Paths are relative to the list. The user chooses each entry independently of its proof."""
    def invalid(message):
        raise Failure("module_manifest", message, 2)

    def fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            invalid("duplicate field in the module proof list")
        return result

    path = Path(path).absolute()
    with certificates.open_regular(path, kind="module_manifest", name="module proof list") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        invalid("module proof list exceeds the size limit")
    try:
        rows = json.loads(raw.decode("utf-8"), object_pairs_hook=fields)
    except (ValueError, RecursionError):
        invalid("could not read the module proof list as JSON")
    if type(rows) is not list or not 1 <= len(rows) <= MAX_LIBRARIES:
        invalid(f"expected a list of 1 to {MAX_LIBRARIES} module proofs")
    libraries = []
    seen = set()
    for row in rows:
        if (type(row) is not dict or set(row) != {"source", "entry", "proof"}
                or any(not isinstance(v, str) or not v or "\0" in v for v in row.values())):
            invalid("each module proof needs a source, entry and proof")
        if row["entry"] == "main" or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", row["entry"]):
            invalid("expected the name of a library function")
        if any(Path(row[k]).anchor for k in ("source", "proof")):
            invalid("use paths relative to the module proof list")
        source = path.parent / row["source"]
        if os.name == "nt":
            from lab.win_files import parents
            with parents(source), certificates.open_regular(source, kind="module_manifest", name="source file"):
                source = source.resolve(strict=True)
        else:
            source = source.resolve(strict=True)
        if source in seen:
            invalid(f"duplicate module in proof list ({source})")
        seen.add(source)
        libraries.append(Library(source, row["entry"], path.parent / row["proof"]))
    return {"path": str(path), "sha256": sha256(raw).hexdigest()}, libraries


# Rewrite only compiler-qualified identifiers. Skip literals and comments
# even when they contain text identical to a qualified function name.
TOKENS = re.compile(rb''' "(?:[^"\\]|\\.)*" | '(?:[^'\\]|\\.)*' | //[^\n]* | /\*.*?\*/ |
                          \b((?:slop_body|sl|ty|s|p|eq)_)([0-9]+)_(?=[A-Za-z_]) ''', re.X | re.S)


def renumber(code, numbers):
    def replace(match):
        if match[1] is None:
            return match[0]
        index = int(match[2])
        if index >= len(numbers) or str(index).encode() != match[2]:
            raise Failure("module_translation", "unrecognized module number in library code")
        return match[1] + str(numbers[index]).encode() + b"_"

    return TOKENS.sub(replace, code)


@dataclass
class Translation:
    header: bytes
    parts: list
    tail: bytes

    @classmethod
    def read(cls, data, code, *, library=False):
        """Reject bad offsets before Python slicing can clamp or wrap them."""
        mapping = data["module_map"]
        prefix, end = mapping["prefix"], mapping["end"]
        if (type(mapping["version"]) is not int or mapping["version"] != 1
                or type(prefix) is not int or type(end) is not int or not 0 < prefix < end < len(code)
                or not code[:prefix].endswith(b"sizeof(s)-1})\n")):
            raise Failure("module_map", "invalid module map boundaries")
        if library:
            if not code.startswith(b"\n_Static_assert(", end):
                raise Failure("module_map", "missing library target checks")
        else:
            driver = code[end:].removeprefix(b'#include "program_input.h"\n')
            if not driver.startswith(b"int main(") or not driver.endswith(b" }\n") or driver.count(b"\n") != 1:
                raise Failure("module_map", "unexpected code after the last module")
        groups = [[] for _ in data["modules"]]
        pos = prefix
        for part in mapping["parts"]:
            if type(part) is not list or len(part) != 3 or any(type(n) is not int for n in part):
                raise Failure("module_map", "expected a module number and two byte offsets")
            owner, first, last = part
            if first != pos or not first < last <= end or not 0 <= owner < len(groups):
                raise Failure("module_map", "invalid or overlapping module ranges")
            groups[owner].append(code[first:last])
            pos = last
        if pos != end:
            raise Failure("module_map", "incomplete module map")
        return cls(code[:prefix], groups, code[end:])


def check_boundary(program):
    # Any public function in any dependency could also be imported directly.
    # Callbacks could introduce new targets. Guarded recursion would need an
    # allowance for the caller's unknown stack depth.
    if not all(f.public for f in program.targets) or "main" in program.functions:
        raise Failure("module_boundary", "select a public function in a library without main")
    if program.static.types or program.recursive:
        raise Failure("module_boundary", "module proofs do not yet support callbacks or recursion")
    # The compiler refuses overlapping arguments in unproved files too, so a
    # caller could not break a function that writes into its slice that way.
    # Such a function still has the effect state and stops here.
    for f in program.functions.values():
        if f.effects:
            raise Failure("module_boundary", f"module proof requires a pure function ({f.name})")
        if f.public and f.pre:
            raise Failure("module_boundary", f"an unverified caller cannot prove the precondition of {f.name}")


def application(compiler, file, root, std_root, *, tree=False):
    # This application may later use wrapping arithmetic in proved
    # functions. Keep progress checks independent of those proofs.
    command = [compiler, "--no-verify", "--module-map", "--keep-progress", "--json", "--file", file]
    if tree:
        command.append("--proof-tree")
    if root:
        command.extend(["--root", root])
    if std_root:
        command.extend(["--std-root", std_root])
    data = native(command)
    if (data["verification"] != "disabled" or data["target"] != "native"
            or data["usize_bits"] not in (32, 64) or not data["revision"]
            or data["modules"][0]["path"] != os.path.realpath(file)):
        raise Failure("module_map", "expected the current native program")
    return data


def match_library(app, parts, code, report, program):
    """Use the proof export's own offsets to separate its target checks."""
    check_boundary(program)
    if report["usize_bits"] != app["usize_bits"] or report["target"] != app["target"]:
        raise Failure("module_translation", "the library and application have different targets")
    if sha256(code).hexdigest() != report["c_sha256"]:
        raise Failure("module_translation", "the checked library translation changed")
    library = Translation.read(program.data, code, library=True)
    if library.header != parts.header:
        raise Failure("module_translation", "the library and application use different headers")
    ids = {item["path"]: i for i, item in enumerate(app["modules"])}
    if len(ids) != len(app["modules"]) or len(set(program.paths)) != len(program.paths):
        raise Failure("module_map", "duplicate source in the module map")
    numbers = []
    for path, source in zip(program.paths, program.sources, strict=True):
        slot = ids.get(path)
        if not slot:
            raise Failure("module_import", f"the application must import {path}")
        if app["modules"][slot]["source"].encode() != source:
            raise Failure("stale_context", f"application and proof use different versions of {path}")
        numbers.append(slot)
    for i, slot in enumerate(numbers):
        expected = library.parts[i]
        actual = parts.parts[slot]
        if len(expected) != len(actual) or any(renumber(a, numbers) != b for a, b in zip(expected, actual)):
            raise Failure("module_translation", f"the program uses different C for {program.paths[i]}")
    return library.tail


def release(code, app, programs):
    """Drop overflow checks from the functions that these proofs cover. Count them too.

    match_library compared this C with the C of the proved libraries. Only
    the names below tie each body to a function in a proof. check_boundary
    refused public preconditions, so a caller without a proof cannot pass a
    value that the range proofs ruled out.
    """
    slots = {item["path"]: i for i, item in enumerate(app["modules"])}
    proved, tests, loops = set(), {}, {}
    for program in programs:
        numbers = [slots[path] for path in program.paths]

        def here(file, name):
            return numbers[file], renumber(name, numbers)

        proved.update(here(f.file, f"slop_body_{f.symbol}".encode()) for f in program.functions.values())
        tests.update((here(*name), test) for name, test in promises.conditions(program).items())
        loops.update((here(*name), simd) for name, simd in versions.loops(program.data["definitions"]).items())
    code, removed = proven_arithmetic.release_functions(
        code, app["module_map"]["parts"], proved, tests=tests, loops=loops)
    return code, sum(removed.values())


def fingerprint(app):
    # A revision binds the graph and compiler. Also pin the actual emitted
    # bytes and their assignment to modules for the final check after cc.
    pinned = [app["revision"], app["module_map"], app["candidate_c"]]
    return sha256(json.dumps(pinned, separators=(",", ":")).encode()).hexdigest()


def command_for(compiler, project, file, root, std_root, lib):
    source_root = Path(root or Path(file).parent).resolve()
    if not lib.source.is_relative_to(source_root):
        # An imported file outside the application root came through
        # std. Give its standalone entry a local root. Its own std.*
        # imports still use the application's chosen or installed std.
        source_root = lib.source.parent
    return verified.command_for(compiler, project, lib.source, source_root, std_root, subject=lib.entry)


def prepare(compiler, project, file, root, std_root, path, *, keep=False):
    plan, libraries = manifest(path)
    app = application(compiler, file, root, std_root)
    code = app["candidate_c"].encode()
    parts = Translation.read(app, code)
    checked, programs, reports, guards = set(), [], [], []
    for lib in libraries:
        if not any(str(lib.source) == m["path"] for m in app["modules"][1:]):
            raise Failure("module_import", f"the application must import {lib.source}")
        command = command_for(compiler, project, file, root, std_root, lib)
        try:
            standalone, report, program = verified.replay_unit(command, lib.proof, library=True)
            guards.append(match_library(app, parts, standalone, report, program))
        except Failure as exc:
            message = f"{lib.source} — {exc}"
            details = dict(exc.fields, library=str(lib.source), certificate=str(lib.proof), message=message)
            raise Failure(details["code"], message, exc.status, fields=details) from exc
        checked.update(program.paths)
        programs.append(program)
        reports.append(report)
    released, sites = release(code, app, programs)
    # --keep-checks gives the ordinary translation. SLOP_KEEP_CHECKS would
    # also check i+1 and simple counters in for loops, even without a proof.
    code = (code if keep else released) + b"".join(guards)
    modules = [{"path": m["path"], "sha256": sha256(m["source"].encode()).hexdigest(),
                "verification": "source" if m["path"] in checked else "disabled"} for m in app["modules"]]
    result = dict(version=1, verification="partial", target="native", usize_bits=app["usize_bits"],
                  file=modules[0]["path"], revision=app["revision"], modules=modules, libraries=reports,
                  arithmetic=proven_arithmetic.row(sites, keep), manifest=plan, application_sha256=fingerprint(app),
                  c_sha256=sha256(code).hexdigest())
    if any(program.typed_slices or program.storage for program in programs):
        # These proofs rely on the runtime's limit on the length of a vector.
        # Here a vector can come from code without a proof.
        result["storage"] = {"runtime_helpers_sha256": prove_vector.HELPERS}
    confirm(compiler, project, file, root, std_root, path, result)
    return code, result


def confirm(compiler, project, file, root, std_root, path, report):
    try:
        plan, libraries = manifest(path)
        if plan != report["manifest"] or len(libraries) != len(report["libraries"]):
            raise Failure("stale_context", "the module proof list changed during verification")
        for lib, proof in zip(libraries, report["libraries"], strict=True):
            if str(lib.source) != proof["file"] or str(lib.proof) != proof["certificate"]["path"]:
                raise Failure("stale_context", "a module path changed during verification")
            verified.confirm(command_for(compiler, project, file, root, std_root, lib), proof["revision"], report)
        current = application(compiler, file, root, std_root)
        if fingerprint(current) != report["application_sha256"]:
            raise Failure("stale_context", "the application or its translation changed")
        # No compiler subprocess runs between these last reads and handing over the C.
        if manifest(path) != (plan, libraries):
            raise Failure("stale_context", "the module proof list changed during verification")
        for proof in report["libraries"]:
            verified.confirm_proof(proof)
    except (Failure, OSError) as exc:
        if isinstance(exc, Failure) and exc.fields.get("code") == "stale_context":
            raise
        raise Failure("stale_context", "could not confirm the program and module proofs") from exc


def describe(report):
    lines = ["Partial verification (--no-verify)"]
    if report["arithmetic"]["sites"]:
        lines[0] += " · " + verified.arithmetic(report)
    for proof in report["libraries"]:
        lines.append(f'{proof["file"]} · {count(len(proof["functions"]), "function")} · '
                     f'{count(proof["obligations"], "obligation")}')
        lines.extend(f'  includes {m["path"]}' for m in proof["modules"][1:])
        safety = [f["name"] for f in proof["functions"] if f["guarantee"] == "safety_only"]
        if safety:
            lines.append("  Safety only for " + ", ".join(safety))
    lines.append("Verification disabled for")
    lines.extend("  " + m["path"] for m in report["modules"] if m["verification"] == "disabled")
    return "\n".join(lines)
