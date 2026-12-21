"""Count complete scripted proof repairs with separate commands and a session."""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from bootstrap.sources import compiler_path

from .encodings import counters, tokenizer_options


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = Path("examples/contracts")


@dataclass(frozen=True)
class Repair:
    name: str
    prompt: str
    rejected: str
    accepted: str
    helper: str
    add: str = ""
    error: str = "postcondition"


CASES = {
    "report": Repair("selected", "Use the HTTP helper to select only statuses 500 through 599.",
                     "status>=500", "is_server_error(status)", "http", "http.{is_server_error}"),
    "first": Repair("first", "Inline the lookup and return the failed index on an empty slice.",
                    "Ok(xs[0])", "if xs.len==0 then Err(0) else Ok(xs[0])", "lookup",
                    error="out_of_bounds"),
    "charge": Repair("pair_cost", "Inline the checked addition. Keep overflow recoverable at either step.",
                     "plus(price *| 2,fee)", "(price *? 2)? +? fee", "checked"),
}


def invoke(command, *, data="", expected=0):
    env = dict(os.environ, PYTHON=sys.executable, SLOPC=os.fspath(compiler_path()))
    p = subprocess.run(command, cwd=ROOT, input=data.encode(), capture_output=True, env=env, timeout=30)
    if p.returncode != expected or (p.stdout if expected else p.stderr):
        raise RuntimeError(f"{command} returned {p.returncode}: {p.stderr[:512]!r}")
    return (p.stderr if expected else p.stdout).decode()


def check_clean(entry, case, edits, result):
    """Apply only the requested edits in a scratch directory and prove from disk."""
    source = (ROOT / entry).read_bytes()
    for edit in reversed(edits):
        source = source[:edit["start"]] + edit["text"].encode() + source[edit["end"]:]
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / entry.name
        scratch.write_bytes(source)
        helper = entry.with_name(case.helper + ".slop")
        (scratch.parent / helper.name).write_bytes((ROOT / helper).read_bytes())
        clean = json.loads(invoke(["./slop", "focus", case.name, "--file", scratch,
                                   "--prove", "--json"]))
    for field in ("proved", "effects", "obligations", "calls", "solver", "usize_bits", "body_checked"):
        if result[field] != clean[field]:
            raise AssertionError(f"{field} changed on a fresh proof")

    def rows(proof):
        return [dict(f, file=Path(f["file"]).name) for f in proof["functions"]]
    if rows(result) != rows(clean):
        raise AssertionError("the fresh proof checked different functions")


def transcripts(key):
    case = CASES[key]
    entry = EXAMPLES / (key + ".slop")
    command = ["./slop", "focus", case.name, "--file", str(entry)]
    if case.add:
        command.extend(["--import", case.add])
    prompt = (f"Edit {case.name} in {entry}. {case.prompt} Keep the contracts fixed. "
              "Use Focus to check the edit against the original revision and return a proved patch.\n")

    # Charge one shell command per invocation, including its terminating newline.
    def exchange(args, status=0):
        return [shlex.join(args) + "\n", invoke(args, expected=status)]

    cli = {"task": [prompt], "open": exchange([*command, "--json"])}
    view = json.loads(cli["open"][1])
    revision = view["revision"]
    requests = {}
    for phase, body, status in (("reject", case.rejected, 1), ("repair", case.accepted, 0)):
        cli[phase] = exchange([*command, "--against", revision, "--body", body, "--prove", "--json"], status)
        requests[phase] = json.dumps({"body": body}, separators=(",", ":")) + "\n"

    def exchange_session(*options):
        session = {"task": [prompt]}
        args = [*command, "--prove", "--session", *options]
        lines = invoke(args, data="".join(requests.values())).splitlines(keepends=True)
        opening, *responses = lines
        session["open"] = [shlex.join(args) + "\n", opening]
        if json.loads(opening) != view:
            raise AssertionError("opening context or revision changed")
        for (phase, request), response in zip(requests.items(), responses, strict=True):
            session[phase] = [request, response]
        return session

    # All runs have to start from the very same snapshot, expose the
    # same failed proposal and finish with the same checked byte ranges.
    details = exchange_session("--details")
    session = exchange_session()
    error = json.loads(cli["reject"][1])
    if json.loads(details["reject"][1]) != {"error": error}:
        raise AssertionError("detailed session returned a different diagnostic")
    if error.pop("revision") != revision or error["code"] != case.error:
        raise AssertionError("unexpected rejection")
    if json.loads(session["reject"][1]) != {"error": error}:
        raise AssertionError("session lost part of the diagnostic")
    result = json.loads(cli["repair"][1])
    if json.loads(details["repair"][1]) != result:
        raise AssertionError("detailed session returned a different proof")
    if result["revision"] != revision or not all(f["guarantee"] == "contract" for f in result["functions"]):
        raise AssertionError("stale or incomplete proof")
    expected = {k: v for k, v in result.items() if k not in ("functions", "revision", "version", "file")}
    expected["checked_functions"] = len(result["functions"])
    if expected != json.loads(session["repair"][1]):
        raise AssertionError("the proved patches or their effects differ")
    start, end = view["body"]
    edits = [{"start": 0, "end": 0, "text": f"use {case.add}\n"}] if case.add else []
    edits.append({"start": start, "end": end, "text": case.accepted})
    if result["edits"] != edits:
        raise AssertionError("the patch changed more than requested")
    check_clean(entry, case, edits, result)
    return {"commands": cli, "details": details, "session": session}


def measure(trials, encoders):
    totals = {}
    for encoding, count in encoders.items():
        tasks = {}
        for name, modes in trials.items():
            tasks[name] = {}
            for mode, phases in modes.items():
                rows = {step: sum(count(message) for message in messages) for step, messages in phases.items()}
                tasks[name][mode] = dict(rows, total=sum(rows.values()))
        totals[encoding] = tasks
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="include counts for each phase")
    output.add_argument("--transcript", action="store_true", help="print the exact messages counted")
    tokenizer_options(parser)
    args = parser.parse_args()
    trials = {key: transcripts(key) for key in ([args.case] if args.case else CASES)}
    if args.transcript:
        print(json.dumps(trials, indent=2))
        return
    counts = measure(trials, counters(args.extended, unigram=args.unigram))
    if args.json:
        print(json.dumps(counts, indent=2))
        return
    print("Tokens for the prompt, opening view, failed proposal and successful repair")
    print(f"{'Encoding':24} {'Case':10} {'Commands':>10} {'Details':>10} {'Session':>10}")
    for encoding, cases in counts.items():
        for name, row in cases.items():
            print(f"{encoding:24} {name:10} {row['commands']['total']:10} "
                  f"{row['details']['total']:10} {row['session']['total']:10}")


if __name__ == "__main__":
    main()
