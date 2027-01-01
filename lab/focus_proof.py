"""Check an immutable edit snapshot for ./slop focus NAME --file FILE --prove."""

from hashlib import sha256
import json
import os
import re
import shutil
import subprocess
import sys

if __name__ == "__main__":
    # Load the same package and Failure class as the certificate reader,
    # including in isolated Python where the script directory is absent.
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    from lab.focus_proof import main as prove_edit
    sys.exit(prove_edit(*sys.argv[1:]))


from .proof_cache import ProofCache, cache_directory, unchanged
from .solver import ignored
from .diagnostic_details import details


class Failure(Exception):
    def __init__(self, code, message, status=1, *, fields=None):
        self.fields = fields or {"category": "proof", "code": code, "message": message}
        self.status = status
        super().__init__(message)


def split(args):
    """Preserve literal edit arguments, including values that look like flags."""
    base, edit = [], []
    opts = set()
    directory = None
    i = 0
    while i < len(args):
        flag = args[i]
        if flag in opts:
            raise Failure("usage", f"repeated {flag}", 2)
        opts.add(flag)
        count = {"--prove": 0, "--no-z3": 0, "--session": 0, "--details": 0, "--json": 0,
                 "--outcomes": 0, "--preview": 0, "--file": 1, "--root": 1,
                 "--std-root": 1, "--import": 1, "--against": 1, "--body": 1,
                 "--replace": 2, "--patch": 0, "--range": 3,
                 "--cache-dir": 1, "--cache-stats": 0}.get(flag)
        if count is None or i + count >= len(args):
            raise Failure("usage", f"unexpected or incomplete option {flag} with --prove", 2)
        if flag == "--cache-dir":
            directory = args[i+1]
            if not directory or directory.startswith("-"):
                raise Failure("usage", "expected a directory after --cache-dir", 2)
        elif flag not in ("--prove", "--no-z3", "--session", "--details", "--json", "--outcomes", "--preview",
                          "--cache-stats"):
            target = base if flag in ("--file", "--root", "--std-root", "--import") else edit
            target.extend(args[i:i + count + 1])
        i += count + 1
    changing = opts & {"--patch", "--replace", "--body", "--range"}
    if "--session" in opts and (changing or "--preview" in opts):
        raise Failure("usage", "send edits on stdin after opening a proof session", 2)
    if "--details" in opts and "--session" not in opts:
        raise Failure("usage", "--details requires --session", 2)
    if "--file" not in opts or "--prove" not in opts or ("--preview" in opts and not changing):
        raise Failure("usage", "expected --file FILE --prove and an edit for --preview", 2)
    if {"--preview", "--outcomes"} <= opts and "--json" not in opts:
        raise Failure("usage", "--preview prints only the source. Add --json to see outcomes too", 2)
    if "--cache-stats" in opts and directory is None:
        raise Failure("usage", "--cache-stats requires --cache-dir", 2)
    if "--no-z3" in opts and directory is not None:
        raise Failure("usage", "local proofs cannot use a proof cache", 2)
    return base, edit, opts, None if "--no-z3" in opts else cache_directory(directory)


def native(command, *, stdin=False):
    # Native revisions use the selected executable on hosts without /proc/self/exe.
    if os.name == "nt":
        from lab.win32 import executable
        program = executable(os.fspath(command[0]))
        command = [program, *command[1:]]
    else:
        program = shutil.which(command[0]) or os.fspath(command[0])
    env = dict(os.environ, SLOP_FOCUS_EXE=program)
    run = subprocess.run(command, stdin=None if stdin else subprocess.DEVNULL,
                         capture_output=True, check=False, env=env)
    if run.returncode == 1 and not run.stdout:
        try:
            info = json.loads(run.stderr)
        except (ValueError, RecursionError):
            info = None
        if (isinstance(info, dict) and isinstance(info.get("code"), str)
                and isinstance(info.get("message"), str)):
            if os.name == "nt" and info.get("file"):
                info["file"] = os.path.normpath(info["file"])
            raise Failure(info["code"], info["message"], fields=info)
    if run.returncode or run.stderr:
        lines = run.stderr[:512].decode(errors="replace").strip().splitlines()
        detail = lines[0] if lines else f"exit status {run.returncode}"
        failed = subprocess.CalledProcessError(run.returncode, command, stderr=run.stderr)
        raise Failure("native_check", f"native proof request failed ({detail})", 2) from failed
    data = json.loads(run.stdout)
    if os.name == "nt":
        # The compiler uses '/' even for drive paths. Change only host file
        # names, never a module identity, an edit, or any bytes under proof.
        if data.get("file"):
            data["file"] = os.path.normpath(data["file"])
        for row in data.get("modules", ()):
            if isinstance(row, dict) and row.get("path"):
                row["path"] = os.path.normpath(row["path"])
    return data


def replay_proposal(program, result):
    """Rebuild the proof from the same native edit snapshot, without reading stdin again."""
    from .native_kernel import Evidence
    from .contracts import Program

    created = program.evidence
    data = created.serialize()
    reader = Evidence(data)
    replay = Program(program.data, evidence=reader).verify()
    if replay != result:
        raise Failure("certificate_invalid", "the checked edit changed during proof replay")
    result["certificate"] = dict(reader.finish(), scope="focus",
                                 generator=created.finish()["generator"],
                                 sha256=sha256(data).hexdigest(), bytes=len(data))


def verify(compiler, project, name, base, edit, cache=None, *, stdin=True, no_z3=False, outcomes=False):
    solver_errors = ()
    if no_z3:
        from .certificates import Evidence
        if cache is not None:
            raise Failure("usage", "local proofs cannot use a proof cache", 2)
    else:
        try:
            import z3
        except ImportError as exc:
            raise Failure("proof_dependencies", "install Z3 as described in GUIDE.md or try --no-z3 "
                          "for supported edits" + ignored(), 2) from exc
        z3.set_param("ctrl_c", False)
        solver_errors = (z3.Z3Exception,)
    from .contracts import Program, Rejected, solver_problem

    def snapshot(data):
        return Program(data, evidence=Evidence(no_z3=True)) if no_z3 else Program(data)

    command = [compiler, "--project", project, "--focus", name, "--json", *base]
    # Native Focus consumes stdin itself, after checking --against, and
    # supplies all inputs in one immutable snapshot. Never reread a source
    # to reconstruct a term or to locate a diagnostic.
    data = native([*command, "--proof-input", *edit], stdin=stdin)
    program = snapshot(data)
    failure = None
    try:
        if not no_z3 and "main" in program.functions:
            # A program can seed a build's checked cache even if the edit
            # selects a helper. Standalone drafts use the solver-only store.
            from . import native_kernel
            program.evidence = native_kernel.Fresh()
        result = program.verify(cache) if cache is not None else program.verify()
        if no_z3:
            replay_proposal(program, result)
        if outcomes:
            from .outcomes import review
            result["outcomes"] = review(program, program.targets)
    except Failure as exc:
        failure = exc
    except Rejected as exc:
        failure = Failure(exc.diagnostic["code"], str(exc), fields=exc.diagnostic)
    except solver_errors as exc:
        failure = Failure("unknown", f"solver error: {solver_problem(exc)}")
    if failure and outcomes:
        # The question is about the contract. It helps most while the body
        # is still wrong or only a placeholder.
        from .outcomes import review
        rows = [row for row in review(program, program.targets, failure.fields)
                if row.get("detail") != str(failure)]  # The proof has already said why there is no answer.
        if rows:
            failure.fields = {**failure.fields, "outcomes": rows}

    # A valid repair might start from a type error. In that case the
    # original effect set is unavailable, even though its revision exists.
    before = None
    changed = any(item["end"] > 0 for item in data["edits"])
    if changed and not failure:
        try:
            before = snapshot(native([*command, "--proof-input"]))
        except Failure as exc:
            if exc.status != 1:
                raise
    try:
        view = native(command)
    except Failure as exc:
        if exc.status != 1:
            raise
        raise Failure("stale_context", f"could not confirm the source revision ({exc})") from exc
    if view["revision"] != data["revision"] or before and before.data["revision"] != data["revision"]:
        raise Failure("stale_context", "source or dependencies changed during proof")
    if failure:
        raise failure

    result.update(version=1, revision=data["revision"], file=program.paths[0],
                  edits=data["edits"], body_checked=True)
    if changed:
        result["effects_before"] = before.effects if before else None
        result["effect_changes"] = effect_changes(before, program) if before else None
    if cache is not None:
        cache.publish(result["functions"])
    return result, data["modules"][0]["source"]


def effect_changes(before, after):
    # Discovery order can change specialization ordinals between edits.
    # Report newly used and retired instances separately, even when pure.
    def by_name(program):
        return {(program.paths[f.file], f.name): f.effects for f in program.functions.values()}

    old, new = by_name(before), by_name(after)
    return [{"name": name, "file": file, "before": old.get((file, name)), "after": new.get((file, name))}
            for file, name in dict.fromkeys([*old, *new]) if old.get((file, name)) != new.get((file, name))]


# Frames go to the native editor as literal arguments. Keep each below
# the host argument limit and never let an edit consume the next frame.
FRAME_LIMIT = 64 * 1024


def session_edit(raw):
    def one(pairs):
        if len(pairs) != 1:
            raise ValueError("expected one field")
        return dict(pairs)

    try:
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=one)
        if isinstance(request, dict):
            key, value = next(iter(request.items()))
            if key == "body":
                args = ["--body", value]
            elif key == "replace" and isinstance(value, list) and len(value) == 2:
                args = ["--replace", *value]
            else:
                raise ValueError("expected an edit")
            if all(isinstance(s, str) and b"\0" not in s.encode() for s in args):
                return args
    except (ValueError, RecursionError):
        pass
    raise Failure("invalid_request", 'expected {"body":"..."} or {"replace":["old","new"]}')


def session_result(result):
    # Identity and the base file came with the opening view. Keep the
    # complete patch, solver profile, effect changes and every weak claim.
    row = {k: v for k, v in result.items() if k not in ("functions", "revision", "file", "version")}
    row["checked_functions"] = len(result["functions"])
    weak = [f for f in result["functions"] if f["guarantee"] == "safety_only"]
    if weak:
        row["safety_only"] = weak
    return row


def send_frame(row):
    stream = sys.stdout.buffer
    stream.write(json.dumps(row, separators=(",", ":")).encode() + b"\n")
    stream.flush()


def session(compiler, project, name, base, edit, opts, directory):
    command = [compiler, "--project", project, "--focus", name, "--json", *base]
    view = native(command)
    revision = view["revision"]
    if edit and edit != ["--against", revision]:
        raise Failure("stale_context", "stale context")
    if "body" not in view or view["file"] != os.path.realpath(base[base.index("--file") + 1]):
        raise Failure("not_editable", "expected a function defined in the entry source")
    send_frame(view)
    while raw := sys.stdin.buffer.readline(FRAME_LIMIT + 1):
        try:
            if len(raw) > FRAME_LIMIT:
                raise Failure("frame_too_large", "proof session request exceeds 64 KiB", 2)
            change = session_edit(raw)
            # The proof modules load on demand, so an update could mix two versions.
            if not unchanged():
                raise Failure("stale_context", "the verifier changed during the session")
            with ProofCache(directory, compiler) as cache:
                result, _ = verify(compiler, project, name, base,
                                   ["--against", revision, *change], cache, stdin=False, no_z3="--no-z3" in opts,
                                   outcomes="--outcomes" in opts)
                if result["revision"] != revision:
                    raise Failure("stale_context", "source or dependencies changed during proof")
                row = result if "--details" in opts else session_result(result)
                if "--cache-stats" in opts:
                    row["cache_stats"] = cache.stats(result["functions"])
        except Failure as exc:
            error = exc.fields.copy()
            # Even a syntax error can come from a changed dependency before
            # the native editor has computed the requested revision.
            if exc.status == 1 and error["code"] != "stale_context":
                try:
                    current = native(command)["revision"]
                except Failure:
                    current = None
                if current != revision:
                    error = Failure("stale_context", "source or dependencies changed").fields
            if "--details" not in opts and error.get("revision") == revision:
                del error["revision"]
            send_frame({"error": error})
            if exc.status != 1 or error["code"] == "stale_context":
                return exc.status
            continue
        send_frame(row)
    return 0


def function_name(value, source):
    if (source and isinstance(value, dict) and value.keys() == {"function", "file"}
            and value["file"] == source and isinstance(value["function"], str)):
        return value["function"]
    return value


def show_argument(value, source=None):
    # Keep the machine-readable witness sparse even if the length is huge.
    # In the terminal, a handful of actual elements is easier to replay.
    if (isinstance(value, dict) and value.keys() == {"len", "default", "items"}
            and isinstance(value["items"], list) and value["len"] <= 8):
        elements = [value["default"]] * value["len"]
        for i, item in value["items"]:
            elements[i] = item
        return json.dumps([function_name(item, source) for item in elements])
    return json.dumps(function_name(value, source))


def show_outcomes(parts, source=None):
    return ", ".join(f"{k}={show_outcome(k, v, source)}" for k, v in parts.items())


def show_outcome(name, value, source=None):
    if name not in ("stdout", "stderr"):
        return show_argument(value, source)
    # Preserve the sparse representation in JSON, but show short output
    # as escaped text or bytes in the terminal, including the final LF.
    if isinstance(value, dict) and value.keys() == {"len", "default", "items"} and value["len"] <= 96:
        contents = [value["default"]] * value["len"]
        for i, byte in value["items"]:
            contents[i] = byte
        if all(type(v) is int and 0 <= v <= 255 for v in contents):
            data = bytes(contents)
            try:
                return json.dumps(data.decode("utf-8"))
            except UnicodeDecodeError:
                return repr(data)
    return json.dumps(function_name(value, source))


# Strings are the only place in a clause where a space or a // means something.
TRIVIA = re.compile(r'("(?:[^"\\]|\\.)*")|(?:[ \t\r\n]|//[^\r\n]*)+')


def printable(text):
    """Show untrusted text without letting it drive a terminal or reorder a line.

    A string holds the UTF-8 bytes of its text, so each byte gets its own escape.
    """
    return "".join(chr(b) if 32 <= b < 127 else f"\\x{b:02x}" for b in text.encode("utf-8", "surrogatepass"))


def quoted(source, *, lines=True):
    """Show a clause so that no part of it can pass for a line of the report.

    That leaves out comments and long gaps. A terminal also folds a long line,
    and a string could then fill a whole row. A long string gets no spaces.
    """
    def kept(part):
        if text := part[1]:
            return printable(text).replace(" ", r"\x20") if len(text) > 40 else text
        line = lines and re.search(r"\n[ \t]*\Z", part[0])
        return line[0][:40] if line else " "

    return TRIVIA.sub(kept, source).strip()


def explain(info):
    source = info.get("file")
    pos = f'{info["file"]}:{info["line"]}:{info["column"]} ' if info.get("file") else ""
    name = info.get("instance", info.get("function"))
    compared = "baseline_file" in info or "expected_file" in info
    named = name and (info.get("witness") == "executable" or compared) and info["message"].startswith(name+" ")
    head = f"{name} — " if name and not named else ""
    lines = [pos + head + info["message"]]
    if info.get("category") == "compile" or "source_line" in info:
        lines[0] += details(info)
    if info.get("goal"):
        contract = info.get("contract_file")
        if contract and contract != info.get("file"):
            lines.append(f'{contract} — {info["callee"]}')
        lines.append(quoted(info["goal"]))
        if info.get("detail") and info.get("code") != "unknown":
            lines.append(f'No example: {info["detail"]}')
    if lost := info.get("lost_promise"):
        lines.append("Your contract also requires")
        lines.append(quoted(lost))
    for key in ("inputs", "arguments"):
        if info.get(key):
            owner = info["function"] if key == "inputs" else info["callee"]
            lines.append(owner + "(" + ", ".join(f"{k}={show_argument(v, source)}" for k, v in info[key].items()) + ")")
    if info.get("outcome"):
        lines.append("  → " + ", ".join(f"{k}={show_outcome(k, v, source)}" for k, v in info["outcome"].items()))
    if info.get("witness") == "chunk":
        chunk = info["chunk"]
        lines.append(f'Check {chunk["worker"]} on the possible chunk [{chunk["start"]}..{chunk["end"]}].')
    if info.get("witness") == "supervision":
        for loss in info["worker_losses"]:
            lines.append(f'{loss["worker"]} can lose confirmation at byte {loss["unconfirmed_from"]}.')
    if info.get("witness") == "reduction":
        lines.append("The worker contracts bound the total but leave its exact value open.")
    if info.get("witness") == "count":
        lines.append("The count rules admit this case. The bytes may need further checks to reproduce it.")
    if "memory_pages" in info:
        lines.append(f'The WebAssembly call is {name}({",".join(map(str, info["abi_inputs"]))}) with '
                     f'{count(info["memory_pages"], "page")} of memory.')
    if info.get("breaks_precondition"):
        lines.append(f"This input breaks a requires clause of {name}, but an outside caller can still pass it.")
    if info.get("witness") == "induction" and info["code"] == "code_loop":
        lines.append("Slop could not rule out this state at the start of an iteration. An actual run might never reach it.")
    elif info.get("witness") == "induction":
        for head in info["loop_heads"]:
            state = head["values"]
            # A buffer reads better as a list, next to the one it had on entry.
            sliced = any(isinstance(v, dict) and v.keys() == {"len", "default", "items"} for v in state.values())
            lines.append(f'Loop at byte {head["start"]} admits ' +
                         (show_outcomes(state, source) if sliced else json.dumps(state)))
        if info.get("execution", {}).get("status", "unknown") == "unknown":
            lines.append("The invariant allows this state. An actual run might never reach it.")
    if info.get("code") in ("code_loop", "code_unknown"):
        # Every check of linked code comes after the proof of its source.
        lines.append("The source proof passed. Only the check of the compiled code gave up.")
    if info.get("witness") == "contract" and compared:
        replay = info["replay"]
        # The reader of a library holds someone else's code to their own contract.
        code, wanted, given = (("This program" if "expected_folder" in info else "This library",
                                "Your contract", "its own contract") if "expected_file" in info else
                               ("Your code", "The baseline", "the new contract"))
        if "computed" in replay:
            lines.append(f'{code} gives {show_outcomes(replay["computed"], source)} here. ' + (
                f"{wanted} allows that, but {given} does not promise it."
                if replay["status"] == "not_reproduced" else f"{wanted} rules that out too."))
        else:
            lines.append(f'Could not run {code.lower()} on this input: {replay["detail"]}')
    elif info.get("witness") == "contract":
        replay = info["replay"]
        if replay["status"] == "reproduced":
            lines.append("The same input fails with the proved helper bodies.")
        elif replay["status"] == "not_reproduced":
            lines.append("This failure disappears with the proved helper bodies. Check the callee contract.")
        else:
            lines.append("The contract permits this result. Replay could not confirm it.")
        if difference := replay.get("difference"):
            lines.append(f'{difference["callee"]} allowed {json.dumps(difference["allowed"])}'
                         f' but computes {json.dumps(difference["computed"])} for this input.')
    if run := info.get("execution"):
        status = run["status"]
        if status == "stopped":
            lines.append("The program stops on this input: " + printable(run["detail"]))
        elif status == "violated":
            lines.append("The program breaks its promise on this input.")
        elif status in ("satisfied", "finished"):
            lines.append("The program keeps its promise on this input." if status == "satisfied"
                         else "The program finishes on this input.")
            if info.get("loop_heads"):
                lines.append("Check the loop invariant. It may allow states the program never reaches.")
        else:
            lines.append("Could not check the run on this input: " + printable(run["detail"]))
    for helper in info.get("missing_contracts", []):
        lines.append(f"The private helper {helper} has no ensures clause. Say what it returns.")
    if info.get("code") == "live_view":
        lines += [f'{note["file"]}:{note["line"]}:{note["column"]} {note["message"]}' for note in info.get("related", ()) if "file" in note]
    if info.get("help"):
        lines.append(info["help"])
    lines.extend(permitted(info.get("outcomes", ()), proved=False))
    return "\n".join(lines)


def permitted(rows, *, proved=True):
    """Say what each contract leaves open, with an input that shows it.

    Only a proved body shows that every input has some result.
    """
    for row in rows:
        name, source = row["name"], row["file"]
        example = "  " + name + "(" + ", ".join(
            f"{k}={show_argument(v, source)}" for k, v in row.get("inputs", {}).items()) + ")"
        if row["status"] == "none":
            # The failed proof has just shown the input.
            yield f"{name} allows no result for this input, so no body can meet its contract"
        elif row["status"] == "unique":
            yield f"{name} allows {'' if proved else 'at most '}one result for each input"
        elif row["status"] == "unknown":
            yield f'Could not tell if {name} allows more than one result: {row["detail"]}'
        else:
            yield f"{name} allows more than one result for the same input"
            yield example
            if not row["confirmed"]:
                yield f'  Could not confirm this example by working out the contract: {row["detail"]}'
            computed = row.get("computed")
            for outcome in row["allowed"]:
                yield f"  → {show_outcomes(outcome, source)}" + (" (what your code does)" if outcome == computed else "")
            if "not_evaluated" in row:
                yield f'  Could not run {name} on this input: {row["not_evaluated"]}'
            elif computed is not None and computed not in row["allowed"]:
                rejected = ", which the contract rejects" if row.get("accepted") is False else ""
                yield f"  Your code gives {show_outcomes(computed, source)}{rejected}"
                if "not_checked" in row:
                    yield f'  Could not check that result against the contract: {row["not_checked"]}'


def effects(labels):
    return "unavailable" if labels is None else "!{" + ",".join(labels) + "}"


def count(n, what):
    return f"{n} {what}" + ("" if n == 1 else "s")


def question_count(certificate):
    model = certificate.get("model_questions", 0)
    source = count(certificate["questions"] - model, "source question")
    return source + " and " + count(model, "runtime model question") if model else source


def proof_counts(rows):
    for key, label in (("assertions", "prove statement"), ("runtime_assertions", "runtime assertion"),
                       ("proof_calls", "proof call"), ("ghosts", "ghost binding")):
        n = sum(len(row.get(key, ())) for row in rows)
        if n:
            yield count(n, label)
    lemmas = sum(row["guarantee"] == "lemma" for row in rows)
    if lemmas:
        yield count(lemmas, "lemma")
    definitions = sum(row.get("definition", False) for row in rows)
    if definitions:
        yield count(definitions, "definition")


def assumptions(report):
    if report.get("requires_sufficient_stack"):
        yield "Assumes enough stack space for recursive calls"
    if report.get("storage", {}).get("requires_successful_allocation"):
        yield "Assumes allocation succeeds"
    if "effect_proof" in report:
        yield from report["effect_proof"]["assumptions"]
    if "input" in report:
        yield "Assumes stdin was read successfully"
    if "output" in report:
        yield "Assumes writes and flushing succeed"
    if "parallel" in report:
        if "supervision" in report["parallel"]:
            yield "Only confirmed worker results contribute to a successful supervised fold"
            if "workers" not in report.get("effect_proof", {}):
                yield from report["parallel"]["supervision"].get("assumptions", ())
        yield "Assumes worker synchronization succeeds"
        if (report["parallel"]["requires_successful_allocation"]
                and not report.get("storage", {}).get("requires_successful_allocation")):
            yield "Assumes allocation succeeds"


def visible(text):
    """Keep text readable without letting it drive the terminal."""
    return "".join(c if c.isprintable() or c in "\n\t" else c.encode("unicode_escape").decode() for c in text)


def human(text, stream):
    text = visible(text)
    try:
        print(text, file=stream)
    except UnicodeEncodeError:
        plain = text.translate(str.maketrans({"·": "|", "—": "-", "→": "->"}))
        print(plain.encode("ascii", "backslashreplace").decode("ascii"), file=stream)


def main(compiler, project, name, *args):
    as_json = "--json" in args
    try:
        base, edit, opts, directory = split(args)
        as_json = "--json" in opts
        if "--session" in opts:
            return session(compiler, project, name, base, edit, opts, directory)
        with ProofCache(directory, compiler) as cache:
            result, source = verify(compiler, project, name, base, edit, cache, no_z3="--no-z3" in opts,
                                    outcomes="--outcomes" in opts)
            if "--cache-stats" in opts:
                print(json.dumps(cache.stats(result["functions"])), file=sys.stderr)
        if as_json:
            print(json.dumps(result))
        elif "--preview" in opts:
            sys.stdout.buffer.write(source.encode())
        else:
            checked = ", ".join(result.get("instances", [name]))
            lines = ["  ·  ".join([f"proved {checked}", count(result["obligations"], "obligation"),
                                   count(len(result["functions"]), "function"), count(result["calls"], "call")])]
            for detail in proof_counts(result["functions"]):
                lines[0] += "  ·  " + detail
            if "certificate" in result:
                questions = question_count(result["certificate"])
                lines.append(f"Generated and replayed {questions} without Z3")
            lines.extend(assumptions(result))
            for rule in result.get("invariants", []):
                lines.append(f'{rule["record"]}  ·  {quoted(rule["goal"])}')
            for row in result["functions"]:
                if row.get("warning"):
                    lines.append(f'Warning — {row["name"]} allows every well-typed outcome. Only safety was proved.')
                elif row["guarantee"] == "safety_only":
                    lines.append(f'{row["name"]} has no ensures clause. Only safety was proved.')
            lines.extend(permitted(result.get("outcomes", ())))
            if "effects_before" in result:
                lines.append(f'effects {effects(result["effects_before"])} -> {effects(result["effects"])}')
            human("\n".join(lines), sys.stdout)
        return 0
    except Failure as exc:
        error = exc
    except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError) as exc:
        error = Failure("proof_input", f"could not verify the native proof input: {exc}", 2)
    if as_json:
        print(json.dumps(error.fields), file=sys.stderr)
    else:
        human(explain(error.fields), sys.stderr)
    return error.status
