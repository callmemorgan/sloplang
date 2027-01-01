"""Check a WebAssembly library against the Slop sources and proof it carries.

Your own copy of Slop reads the sources, asks its own questions, replays the
carried proof and checks the linked instructions. Nothing in the file is
trusted or run. This needs no Z3, linker, network or original source files.
"""

import argparse
from contextlib import nullcontext
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import baseline, bundle, certificates, codeproof, contract_components, native_kernel, verified, wasm_proof
from lab.contracts import Rejected
from lab.focus_proof import assumptions, count, human, printable, question_count, quoted
from lab.induction import preorder
from tools import limits


# The exit status when a limit ends the check.
GAVE_UP = 3
# How the instruction check tied each result to the source.
TIES = {"definition": "The contract states this value directly.",
        "unique_contract": "The contract allows only this value.",
        "body": "Slop did not prove that the contract allows only this value. It compared the value with the "
                "carried Slop body instead."}
ASSUMED = (
    "Your copy of Slop is right. That covers slopc, the Python verifier, the proof kernel and the "
    "WebAssembly model.",
    "Your engine runs WebAssembly the way that model describes.",
    "Python and this computer work correctly.",
)
# Only a call that writes can be caught in the middle.
HALFWAY = "If you or your engine stops a call early, a mut slice can be half written."
# A comparison normally looks at two versions of one program.
BROKEN = {"stronger_precondition": "{} refuses an input that your contract allows",
          "weaker_postcondition": "{} allows a result that your contract rules out",
          "empty_domain": "no input meets what your contract requires, so nothing was compared",
          "changed_definition": "your contracts use {}, which calls itself. No certified library can promise that yet"}
# A contract does not always calculate the way code does.
NOTES = {("old", "mut"): "In an ensures clause a mut slice means its bytes after the call, and old(x) means x before "
                         "the call. No slice changes its length.",
         ("all",): "all(a,b,|i| rule) says that the rule holds for every i from a up to but not including b.",
         ("+", "-", "*"): "Numbers have no size limit, so +, - and * never overflow or wrap around.",
         ("/", "%"): "/ rounds down and % is never negative.",
         ("trunc_div", "trunc_rem"): "trunc_div rounds toward zero, and trunc_rem is what remains.",
         ("==",): "a==b==c means that a==b and b==c.",
         ("<<", ">>", "&", "|", "^", "~"):
         "Bit operations keep the size of their first operand. A plain number has the size of the value next to it. "
         "Without one it has 32 bits, or 64 if it is negative. << drops the bits that no longer fit."}
# JavaScript reads every result as a signed number.
UNSIGNED = {"u32": "{}(...)>>>0", "usize": "{}(...)>>>0", "u64": "BigInt.asUintN(64,{}(...))"}
LOCAL = {"same": "same as your copy", "different": "NOT the same as your copy",
         "missing": "NOT in your copy of Slop"}


def claim(text):
    return printable(quoted(text, lines=False))


def tidy(value, labels, key=None):
    """Name carried modules by import path. The private directory means nothing to a reader."""
    if isinstance(value, dict):
        return {k: tidy(v, labels, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [tidy(v, labels) for v in value]
    if not isinstance(value, str):
        return value
    for path, label in labels.items():
        value = value.replace(path, label)
        if os.name == "nt":
            value = value.replace(path.replace("\\", "/"), label)
    return claim(value) if key == "goal" else printable(value)


def read(path):
    if os.name == "nt":
        from lab.win_files import regular
        stream = open(regular(path), "rb")
    else:
        if not path.is_file():
            raise verified.Failure("bundle_input", f"expected a WebAssembly library, not {path}", 2)
        stream = path.open("rb")
    with stream:
        data = stream.read(bundle.MAX_FILE+1)
    if len(data) > bundle.MAX_FILE:
        raise verified.Failure("bundle_limit", "this file exceeds the size limit for a library with evidence")
    return data


def declaration(program, symbol):
    """Find a function or data type by its resolved name. Generic instances share a declaration."""
    if symbol in program.types.families:
        symbol = next(ty for ty, item in program.types.instances.items() if item.template == symbol)
    return next((group[symbol] for group in (program.functions, program.layouts, program.union_decls)
                 if symbol in group), None)


def named(node, hidden):
    """The names in a clause that mean something outside it. The index of a range can hide a type."""
    if node.kind == "NAME" and node.text not in hidden:
        yield node.text
    if node.kind == "lambda":
        hidden = hidden | {part.text for part in node.args[:-1]}
    for part in node.args:
        yield from named(part, hidden)


def references(program, fn):
    """Resolve what a contract names, as its own module does. Two modules can mean different things."""
    scope = program.types.visible[fn.file] | program.constructors[fn.file]
    params = frozenset(name for name, _, _ in fn.params)  # A parameter hides a type of the same name.
    names = (scope.get(name) for clause in (*fn.pre, *fn.post) for name in named(clause, params))
    symbols = dict.fromkeys((*program.equations.header[fn.symbol], *names))
    # Option and Overflow have no declaration here. The compiler accepts only one shape for each.
    return [symbol for symbol in symbols if declaration(program, symbol)]


def interface(program, symbol):
    """Quote a declaration from the checked source, with the promises of a function."""
    item = declaration(program, symbol)
    source, node = program.sources[item.file], item.node
    clauses, end, others = (), node.end, ()
    if node.kind == "function":
        _, _, result, *clauses, _ = node.args
        end = next((c.end for c in clauses if c.kind == "effects"), result.end)
        others = references(program, item)

    def quote(start, end):
        return claim(source[start:end].decode())

    def name(symbol):
        return symbol.split("_", 1)[1]

    return {"name": name(symbol), "module": program.paths[item.file], "signature": quote(node.start, end),
            **{kind: [quote(c.start+len(kind), c.end) for c in clauses if c.kind == kind]
               for kind in ("requires", "ensures")},
            "refers_to": [f"{program.paths[declaration(program, s).file]}.{name(s)}" for s in others]}


def extent(pages):
    """Pages of 64 KiB in the largest unit that needs no fraction."""
    size = pages << 16
    unit, scale = next(((u, n) for u, n in (("GiB", 30), ("MiB", 20), ("KiB", 10)) if size and not size % (1 << n)),
                       ("bytes", 0))
    return f"{size >> scale} {unit}"


def exported(program, fn, row):
    """Join one proved interface with what the instruction checker reports about it."""
    # The claims in check() fit numbers passed by value and byte slices. Any
    # other kind of pointer needs its own account of what a caller must do.
    scalar = {*program.bounds, "Bool"}
    slices = [name for name, ty, mode in fn.params if codeproof.linked_slice(ty, mode)]
    writable = [name for name, ty, mode in fn.params if codeproof.output_slice(ty, mode)]
    if (fn.result not in scalar and not (writable and fn.result == "Unit") or
            any(name not in slices and (mode != "values" or ty not in scalar) for name, ty, mode in fn.params)):
        raise verified.Failure("bundle_profile", f"cannot describe how to call {fn.name} yet")
    words = [", ".join(f"i{bits}" for bits in row[side]) for side in ("parameters", "results")]
    return {**interface(program, fn.symbol), "wasm_signature": f"({words[0]}) -> {words[1] or '()'}", "slices": slices,
            "writable": writable, "reads": 0, "writes": 0, "loops": 0,
            **{k: v for k, v in row.items() if k not in ("name", "file")}}


def mentioned(program, exports):
    """Find everything that gives the contracts of these functions their meaning, starting with them.

    A type matters as much as a function. Only its declaration says which
    field of Range(500,600) comes first.
    """
    seen = [fn.symbol for fn in exports]
    for symbol in seen:
        if symbol in program.functions:
            seen.extend(s for s in references(program, program.functions[symbol]) if s not in seen)
    return seen


def operator(node):
    # Code has no chains, and other languages compare the first answer with c. A range such as 1<=n<9 is clear.
    if node.kind == "compare" and len(node.args) > 3 and any(op.text in ("==", "!=") for op in node.args[1::2]):
        return "=="
    if node.kind == "binary":
        return node.args[1].text
    if node.kind == "call":
        return node.args[0].text
    # Code can't negate an unsigned number, but a contract gives a value below zero.
    if node.kind == "minus" and node.args[0].kind != "number":
        return "-"
    return {"add": "+", "sub": "-", "complement": "~"}.get(node.kind)


def notes(program, symbols):
    """Explain the operators in the contracts of these functions."""
    functions = [program.functions[symbol] for symbol in symbols if symbol in program.functions]
    found = {operator(n) for fn in functions for clause in (*fn.pre, *fn.post) for n in preorder(clause)}
    if any(codeproof.output_slice(ty, mode) for fn in functions for _, ty, mode in fn.params):
        found.add("mut")  # Even without old, dst[i] has to say which moment it means.
    return [text for operators, text in NOTES.items() if found.intersection(operators)]


def local_copy(module):
    """A reader takes std names to mean their own library. Say whether they do."""
    path = ROOT/module.file
    if not path.is_file():
        return "missing"
    return "same" if path.read_bytes() == module.source else "different"


def expect(program, exports, path, compiler):
    """Hold the library to the contracts that the reader wrote. This needs no Z3 either."""
    if os.name == "nt":
        from lab.win_files import regular
        source = open(regular(path), "rb")
    elif path.is_file():
        source = nullcontext()
    else:
        raise verified.Failure("bundle_input", f"expected a Slop file with your contracts, not {path}", 2)
    with source:
        wanted = baseline.load(compiler, ROOT, path.absolute(), target=bundle.TARGET, prefer=exports,
                               evidence=certificates.Evidence(no_z3=True))
    names = [fn.base for fn in baseline.interface(wanted) if fn.symbol != "main"]
    if not names:
        raise verified.Failure("empty_baseline", f"{path} has no public function to look for", 2)
    # A function can be public in its source and still be missing from the module.
    for name in names:
        if name not in exports:
            raise verified.Failure("removed_function", f"this library does not export {name}")
    # Without pub this would count as a helper, and nothing would hold the export to its contract.
    for fn in wanted.functions.values():
        if not fn.file and not fn.public and fn.base in exports:
            raise verified.Failure("private_expectation", f"{path} describes {fn.base} without pub. Write pub fn "
                                   f"{fn.base} to check the library against it, or rename your helper", 2)
    evidence = certificates.Evidence(no_z3=True)
    try:
        baseline.compare(program, wanted, evidence=evidence, names=names, linked=True)
        # Ask every question again and replay the answers, as for the sources.
        row = baseline.compare(program, wanted, evidence=native_kernel.Evidence(evidence.serialize()), names=names,
                               linked=True)
    except Rejected as exc:
        fields = {k: v for k, v in exc.diagnostic.items() if k != "baseline_file"}
        broken = BROKEN.get(fields["code"])
        message = broken.format(fields["function"]) if broken else str(exc)
        raise verified.Failure(fields["code"], message,
                               fields=dict(fields, message=message, expected_file=str(path.absolute()))) from exc
    asked = [fn for fn in baseline.interface(wanted) if fn.symbol != "main"]
    return {"file": str(path), "sha256": sha256(wanted.sources[0]).hexdigest(), "functions": names,
            # What the contracts mean also depends on the files that they import.
            "imports": [{"file": file, "sha256": sha256(source).hexdigest()}
                        for file, source in [*zip(wanted.paths, wanted.sources, strict=True)][1:]],
            "notes": notes(wanted, mentioned(wanted, asked)),
            "not_mentioned": [name for name in exports if name not in names], "obligations": row["obligations"]}


def check_nodes(nodes, compiler, *, folder=None, expected=None):
    """Replay each distinct artifact once, after all of its dependencies."""
    checked, entries, exports = {}, set(), set()
    root = next(reversed(nodes))
    for digest, node in nodes.items():
        entry = node.carried.modules[0].path
        if entry in entries or exports.intersection(node.carried.exports):
            raise verified.Failure("component_conflict", f"conflicting certified component or export in {entry}")
        entries.add(entry)
        exports.update(node.carried.exports)
        dependencies = {key: checked[key] for key in node.dependencies}
        wanted = expected if digest == root else None
        spec, report = check_library(node, digest, dependencies, compiler, wanted, folder, root=digest == root)
        checked[digest] = contract_components.Component(
            spec, report, node.carried.modules, node.carried.packages, node.carried.package_files)
    return checked


def check(raw, compiler, expected=None, folder=None, *, pin=None):
    """Return the engine's module, its proved interface and a report, or raise Failure.

    The report is only text and numbers for a person or a script. Nothing
    here limits time or memory. A folder has to be empty and private.
    """
    nodes = bundle.graph(raw)
    root = next(reversed(nodes))
    pins = () if pin is None else (pin,) if isinstance(pin, bytes) else pin
    pinned = {sha256(data).hexdigest() for data in pins}
    if root in pinned or not pinned.issubset(nodes):
        raise verified.Failure("component_digest", "the library does not carry the component you supplied")
    checked = check_nodes(nodes, compiler, folder=folder, expected=expected)
    result = checked.pop(root)
    if checked:
        contract_components.describe(result.report, {k: c.report for k, c in checked.items()}, pinned)
    return nodes[root].code, result.spec, result.report


def check_library(node, digest, dependencies, compiler, expected, folder, *, root):
    code, carried = node.code, node.carried
    entry = carried.modules[0]
    # Keep each unpacking in the supervisor's private tree. Remove
    # dependency files before the next check, even for a long chain.
    directory = (nullcontext(folder) if folder and root else
                 tempfile.TemporaryDirectory(prefix=".slop-verify-", dir=folder))
    with directory as tmp:
        work = Path(tmp).resolve()
        files = {str(work/module.file): module for module in carried.modules}
        labels = {path: module.path for path, module in files.items()} | {str(work): "the carried files"}
        if expected is not None:
            labels[str(expected.absolute())] = str(expected)
        try:
            bundle.unpack(carried.modules, work, carried.packages, carried.package_files)
            command = verified.command_for(compiler, ROOT, work/entry.file, work/"project", work/"std",
                                           bundle.TARGET, subject=carried.exports[0])
            if dependencies:
                evidence = contract_components.Evidence(dependencies, work/"project", work/"std", carried.certificate)
            else:
                evidence = native_kernel.Evidence(carried.certificate)
            _, source, program = verified.prove_unit(command, library=True, evidence=evidence)
            # The certificate fixes the contents of every module the program
            # reads. This also refuses extra modules and files from elsewhere.
            if [*zip(program.paths, program.sources, strict=True)] != [(p, m.source) for p, m in files.items()]:
                raise verified.Failure("bundle_modules",
                                       "the program does not consist of exactly the carried modules")
            spec = codeproof.library_profile(program, carried.exports, wasm=True)
            proof = wasm_proof.validate(code, spec)
            least, most = (extent(proof[k]) for k in ("memory_pages", "memory_limit_pages"))
            rows = {row["name"]: row for row in proof.pop("functions")}
            exports = [exported(program, fn, rows[name]) for name, fn in spec.exports.items()]
            symbols = mentioned(program, list(spec.exports.values()))
            definitions = [interface(program, symbol) for symbol in symbols[len(exports):]]
            wanted = None if expected is None else expect(program, carried.exports, expected, compiler)
        except Exception as exc:
            # A hostile file can upset any of the checkers. Report every such
            # failure in the usual way, without the private paths.
            failed = (exc if isinstance(exc, verified.Failure) else
                      verified.Failure("bundle_input", f"cannot check this library. {exc}", 2))
            fields = tidy({k: v for k, v in failed.fields.items() if k != "revision"}, labels)
            if fields["code"] in ("certificate_context", "certificate_invalid"):
                fields["message"] += ". The file may be altered or come from a different version of Slop"
            raise verified.Failure(fields["code"], fields["message"], failed.status, fields=fields) from exc
    chosen = (f"The contracts in {wanted['file']} say what you want." if wanted else
              "The contracts above are the ones you want. Names and comments prove nothing.")
    modules = [{"path": m.path, "role": m.role, "sha256": sha256(m.source).hexdigest(),
                **({"package": m.package} if m.role == "package" else {}),
                **({"id": m.module_id} if m.module_id else {}),
                **({"local_copy": local_copy(m)} if m.role == "std" else {})} for m in carried.modules]
    warnings = [f"{m['path']} is {LOCAL[m['local_copy']]}. Names from it may not mean what you expect."
                for m in modules if m.get("local_copy", "same") != "same"]
    reads, writes = (any(row[k] for row in exports) for k in ("slices", "writable"))
    promised = [row["name"] for row in exports if row["requires"]]
    spoiled = any(row["writable"] for row in exports if row["requires"])
    returns = any(row["results"] for row in exports if row["requires"])
    certificate = dict(source["certificate"], sha256=sha256(carried.certificate).hexdigest(),
                       bytes=len(carried.certificate))
    subject = "caller's" if dependencies else "carried"
    report = {
        "version": 2, "verification": "bundle", "warnings": warnings, "artifact": "wasm_library",
        "format": carried.format, "target": bundle.TARGET, "usize_bits": source["usize_bits"],
        "executable_sha256": digest, "bytes": node.size, "entry": entry.path,
        "exports": exports, "definitions": definitions, "notes": notes(program, symbols),
        "modules": modules, "certificate": certificate,
        **({} if carried.packages is None else {"packages": dict(carried.packages)}),
        "executable_proof": proof, **({} if wanted is None else {"expected": wanted}),
        "checked": [
            f"The {subject} sources meet their contracts. The carried proof answers "
            f"{question_count(certificate)}, replayed without Z3.",
            ("Each exported function finishes, returns what its Slop source returns and leaves in its mut slices what "
             "its contract says, for every input" if writes else
             "Each exported function finishes and returns what its Slop source returns, for every input") +
            (" that meets its requires clauses. Such a call " if promised else ". It ") +
            ("traps if a slice reaches past the end of memory or a mut slice overlaps another slice, and for no other "
             "reason." if writes else
             "traps if a slice reaches past the end of memory, and for no other reason." if reads else "never traps."),
            *([f"A call that breaks a requires clause of {', '.join(promised)} can trap" +
               ((", return a wrong result" if returns else "") + " or leave any bytes in its mut slices. " if spoiled else
                " or return a wrong result. ") +
               "It still finishes, and the rest of this list holds for it."] if promised else []),
            *(["A slice is two words, the address of its first byte and its length. A call reads only the bytes "
               "inside its slices, whatever the rest of memory holds. " +
               ("It writes only inside its mut slices, and every other byte of memory stays the same. A trap over a "
                "bad slice comes before any read or write. Two slices overlap if they share a byte, so an empty one "
                "never does." if writes else
                "Nothing in the module writes to memory.")]
              if reads else []),
            # After a broken promise, nothing ties the result to the source, so it can depend on any bit.
            ("In a call that meets the requires clauses, narrow" if promised else "Narrow") +
            " integer arguments use the low bits of their word, and a Bool argument is true unless its word "
            "is zero. Results fill the whole word, and a Bool result is 0 or 1.",
            "The module imports nothing, runs nothing when loaded and exports only these functions and its memory. " +
            (f"Its memory has {least} and cannot grow." if least == most else
             f"Its memory starts with {least} and can grow to {most}."),
            *([] if wanted is None else [
                f"The library keeps every promise that {wanted['file']} makes about {', '.join(wanted['functions'])}."]),
        ],
        "assumed": [*ASSUMED, f"{chosen} Nothing here says who built the file.",
                    # A few nested counters can need longer than the age of the universe.
                    *(["You can stop a call that takes too long. Every loop ends, but nothing here says how soon."]
                      if any(row["loops"] for row in exports) else []),
                    *([HALFWAY] if writes else []),
                    *(f"The proof of other carried functions {line[0].lower()}{line[1:]}."
                      for line in assumptions(source) if line.startswith("Assumes"))],
    }
    if dependencies:
        report["uses"] = evidence.used
    return spec, tidy(report, labels)


def describe(report):
    lines = [f"WARNING {warning}" for warning in report["warnings"]]
    if skipped := report.get("expected", {}).get("not_mentioned"):
        lines.append(f"Your contracts say nothing about {', '.join(skipped)}")
    lines += [f"Verified {printable(report['file'])} for {report['target']}, where usize has "
              f"{report['usize_bits']} bits",
              f"sha256 {report['executable_sha256']}"]

    def show(row, *facts):
        lines.extend(("", row["signature"]))
        lines.extend(f"  {kind} {text}" for kind in ("requires", "ensures") for text in row[kind])
        if row["refers_to"]:
            lines.append(f"  Refers to {', '.join(row['refers_to'])}")
        lines.extend(f"  {fact}" for fact in facts)

    names = {m["path"]: m["path"] + (f", {LOCAL[m['local_copy']]}" if "local_copy" in m else "")
             for m in report["modules"]}
    if "components" in report:
        lines += ["", "Verified components (static linking)"]
        entries = {item["sha256"]: item["entry"] for item in report["components"]}
        for item in report["components"]:
            lines.append(f"  {item['role']} {item['entry']}  sha256 {item['sha256']}")
            lines.append(f"    Verified exports  {', '.join(item['exports'])}")
            for digest, used in item["uses"].items():
                lines.append(f"    Uses {', '.join(used)} from {entries[digest]}")
        dependencies = [report["dependency"]] if "dependency" in report else report["dependencies"]
        for dependency in dependencies:
            lines += ["", f"Contracts of the dependency {dependency['entry']}"]
            for row in dependency["exports"]:
                show(row, f"WebAssembly {row['wasm_signature']}")
            for row in dependency["definitions"]:
                show(row, f"From {names[row['module']]}.")
        lines += ["", "Exports of the linked library"]
    for row in report["exports"]:
        calls = [f"Pass {name} as its address and its length in bytes." +
                 (" The call can change those bytes." if name in row["writable"] else "") for name in row["slices"]]
        if wide := UNSIGNED.get(row["result_type"]):
            calls.append(f"In JavaScript, write {wide.format(row['name'])}. A large result looks negative otherwise.")
        # Only a contract that settles everything passes with a mut slice.
        tie = TIES.get(row["result_check"], row["result_check"]) if not row["writable"] else (
            f"The contract settles {'the result and ' if row['results'] else ''}every byte of "
            f"{' and '.join(row['writable'])}.")
        show(row, f"WebAssembly {row['wasm_signature']}", *calls, tie)
    for row in report["definitions"]:
        show(row, f"Not exported. A contract above refers to it. From {names[row['module']]}.")
    used = {*report["notes"], *report.get("expected", {}).get("notes", ())}
    if used:
        lines += ["", "How to read the contracts", *(f"  {text}" for text in NOTES.values() if text in used)]
    lines += ["", "Sources in the file", *(f"  {name}" for name in names.values())]
    if "packages" in report:
        lines += ["", "Locked packages in the file",
                  *(f"  {name}  sha256 {digest}" for name, digest in sorted(report["packages"].items()))]
    for heading in ("checked", "assumed"):
        lines += ["", {"checked": "Checked on this computer", "assumed": "Still assumed"}[heading]]
        lines.extend(f"  {text}" for text in report[heading])
    return "\n".join(lines)


def job(args, folder):
    """Check the file named on the command line, print what came of it and return the exit status."""
    try:
        raw = read(args.file)
        pins = {path: read(path) for path in args.component or ()}
        compiler = os.environ.get("SLOPC") or ROOT / "build" / ("slopc.exe" if os.name == "nt" else "slopc")
        _, _, report = check(raw, compiler, args.expect, folder, pin=pins.values())
        # The report names a file. Another process may have replaced it since.
        for path, data in pins.items():
            if read(path) != data:
                raise verified.Failure("stale_context", f"{path} changed during the check")
        if read(args.file) != raw:
            raise verified.Failure("stale_context", f"{args.file} changed during the check")
    except (verified.Failure, OSError) as exc:
        if limits.cause(exc):
            raise
        failed = (exc if isinstance(exc, verified.Failure) else
                  verified.Failure("bundle_input", f"cannot check this library. {exc}", 2))
        return verified.diagnose(failed, args.json)
    report = {"file": str(args.file), **report}
    if args.json:
        print(json.dumps(report))
    else:
        human(describe(report), sys.stdout)
    return 0


def unfinished(kind, args):
    """Say which limit ended the check. That is no verdict on the file."""
    most, flag = (args.max_memory, "--max-memory") if kind == "memory" else (args.max_seconds, "--max-seconds")
    if kind == "clock":
        allowed = limits.CLOCK*most
        why = (f"took more than {count(allowed, 'second')}. That is {limits.CLOCK} times the limit on processor time, "
               f"and {flag} raises both")
    else:
        found = limits.outside(kind)
        allowed, flag = (most, flag) if most < found else (found, None)
        why = ("ran out of " + (f"memory. The limit is {allowed} MiB" if kind == "memory" else
                                f"processor time. The limit is {count(allowed, 'second')}") + " for each process, and " +
               (f"{flag} raises it" if flag else "it comes from outside Slop. Raise it there, for example with ulimit"))
    message = f"Slop gave up on this file. It neither accepted nor refused it. The check {why}"
    return verified.Failure("verify_limit", message, GAVE_UP, fields={
        "category": "limit", "code": "verify_limit", "message": message, "limit": kind, "allowed": allowed, "flag": flag})


def whole(text):
    if not text.isascii() or not text.isdigit() or not 0 < int(text) <= limits.MOST:
        raise argparse.ArgumentTypeError(f"expected a whole number from 1 to {limits.MOST}, not {text!r}")
    return int(text)


def supervised(args):
    if os.name != "nt":
        return limits.run(partial(job, args), args.max_seconds, args.max_memory)

    from lab.win32 import workspace
    # Reparse the original arguments in an isolated interpreter. Only this parent supplies
    # the private folder. There is no CLI flag that can turn off supervision.
    start = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
             "from tools.verify import main; main(sys.argv.pop(1))")
    with workspace() as folder:
        command = [sys.executable, "-I", "-B", "-X", "utf8", "-c", start, ROOT, folder, *sys.argv[1:]]
        return limits.run_windows(command, args.max_seconds, args.max_memory)


def main(worker_folder=None):
    # Python has no stream for a descriptor that the caller closed. A pipe must not take its number either.
    for name, mode in ("stdin", "r"), ("stdout", "w"), ("stderr", "w"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, mode))
        if os.name == "nt" and worker_folder is None and mode == "w":
            getattr(sys, name).reconfigure(encoding="utf-8", newline="\n")
    parser = argparse.ArgumentParser(prog="slop verify", description=__doc__, allow_abbrev=False)
    parser.add_argument("file", type=Path, help="library built with slop wasm --library NAME --certified")
    parser.add_argument("--expect", type=Path, metavar="CONTRACTS.slop",
                        help="also check the library against contracts that you wrote")
    parser.add_argument("--component", action="append", type=Path, metavar="LIBRARY.wasm",
                        help="require this exact direct or transitive dependency (repeatable)")
    parser.add_argument("--max-seconds", type=whole, metavar="N", default=limits.SECONDS,
                        help="give up after N seconds of processor time in one process or "
                             f"{limits.CLOCK} times as long on the clock (default: %(default)s)")
    parser.add_argument("--max-memory", type=whole, metavar="MIB", default=limits.MEMORY,
                        help="give up when one process needs more than MIB of memory (default: %(default)s)")
    parser.add_argument("--json", action="store_true", help="print one object instead of text")
    args = parser.parse_args()
    if args.component and len(set(args.component)) != len(args.component):
        parser.error("supply each --component path once")
    if worker_folder is not None:
        limits.work(partial(job, args), worker_folder, sys.stdout.fileno())
    # Leave through the usual cleanup, so an interrupted check keeps no files.
    for number in limits.INTERRUPTS:
        if signal.getsignal(number) in (signal.SIG_DFL, signal.default_int_handler):
            signal.signal(number, lambda received, _: sys.exit(128+received))
    try:
        status, parts = supervised(args)
    except limits.Exceeded as exc:
        return verified.diagnose(unfinished(exc.kind, args), args.json)
    except limits.Stopped as exc:
        return verified.diagnose(verified.Failure(
            "verify_stopped", f"the check stopped before it could finish ({exc}). Slop neither accepted nor refused "
            "this file", 2), args.json)
    except OSError as exc:
        return verified.diagnose(verified.Failure("bundle_input", f"cannot check this library. {exc}", 2),
                                 args.json)
    stream = sys.stderr if status else sys.stdout
    for part in parts:
        stream.buffer.write(part)
    return status


if __name__ == "__main__":
    sys.exit(main())
