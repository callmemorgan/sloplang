"""Generate repair prompts or score answers by C identity or opt-in execution."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from tools.focus import Program, native, replace_once
from .edits import examples
from .encodings import counters, tokenizer_options


PROMPT = """Repair the single bug in function {name} in the Slop compiler. {reason}
Preserve its interface, style and other behavior. {instruction} No markdown. Slop is strict. If both functions declare self first, a call one argument short forwards self. For loops use exclusive upper bounds.

{context}"""

BODY = ("Return just the entire replacement body after the definition's equals sign, "
        "including the outer braces for a block.")
PATCH = ("Return only a JSON pair [old,new] for one literal text replacement inside the function body. "
         "The old text must match exactly once.")

# One local defect in each of the original five compiler files. Keep prompt text stable for replay.
CASES = (
    ("symbol", 'starts_with(src,i,"==>") then Operator(i+3)', 'starts_with(src,i,"==>") then Operator(i+2)',
     "The implication operator ==> gets split into two tokens. Each token carries its exclusive byte end."),
    ("power", 'if at("|>") then 2\n else if line_break() then 0',
     'if line_break() then 0\n else if at("|>") then 2',
     "A pipeline on the next line fails to continue. Only a leading |> may continue a complete line, "
     "and it must keep its usual precedence."),
    ("check_call", "same_type(expected,read_type(receiver))", "same_type(receiver,read_type(expected))",
     "An implicit mutable receiver must be accepted by a function that only reads it. "
     "The reverse conversion is illegal."),
    ("quoted_text", "s[i]==63", "s[i]==62",
     "A question mark in a Slop string can trigger a C trigraph. Use an octal escape for every question mark "
     "and keep all ordinary printable letters and other punctuation unchanged."),
    ("provide", "j=next+1", "j=next",
     "Registering a builtin with two or more parameters stalls at the first comma. "
     "end_of returns the position of the delimiter or the length."),
)


MATCH_CASE = (
    "check_match", "covered!=arity(d)", "covered>arity(d)",
    "A match missing a variant compiles. Require every variant exactly once. "
    "The count includes the subject and every label, even when several share the same body. "
    "The declaration has one child for the type name and one per variant.",
)
SUITES = {"v1": CASES, "v2": (*CASES, MATCH_CASE)}


@dataclass(frozen=True)
class Score:
    prompt: str
    answer: str
    identical: bool
    passed: bool


def tasks(program, suite="v1", *, compact=False):
    files = {name: text for name, _, text in examples(program)}
    for i, (name, original, broken, reason) in enumerate(SUITES[suite]):
        body = program.body(name)
        replacement = replace_once(body, [original, broken])
        for mode in ("file", "focus", "patch"):
            text = files[name] if mode == "file" else program.context(name, compact=compact)
            prompt = PROMPT.format(name=name, reason=reason, instruction=PATCH if mode == "patch" else BODY,
                                   context=replace_once(text, [body, replacement]))
            solution = json.dumps([broken, original], separators=(",", ":")) if mode == "patch" else body
            yield f"{i}-{mode}", name, mode, prompt, replacement, solution + "\n"


def run(prompts=None, answers=None, extended=False, *, suite="v1", behavior=False, compact=False, unigram=False):
    program = Program.load()
    if prompts is not None:
        prompts.mkdir()
    reference = native(program.compiler, program.data, "--compiler")
    if behavior:
        from .behavior import check_behavior
        probes = [case[0] for case in SUITES[suite]]
        # All three answer formats often compile to the same candidate.
        # Every distinct translation must pass the entire selected suite.
        verdicts = {}
    pairs = {"file": [], "focus": [], "patch": []}
    for key, name, mode, prompt, broken, solution in tasks(program, suite, compact=compact):
        if prompts is not None:
            (prompts / f"{key}.txt").write_bytes(prompt.encode())
        answer = solution if answers is None else (answers / f"{key}.answer").read_bytes().decode()
        try:
            body = replace_once(broken, json.loads(answer)) if mode == "patch" else answer
            c = program.check(name, body, program.revision(name))
        except ValueError as error:
            print(f"{key} ({name}) rejected: {error}")
            pairs[mode].append(Score(prompt, answer, False, False))
            continue
        matched = c == reference
        passed = matched
        if behavior:
            digest = sha256(c).digest()
            if digest not in verdicts:
                verdicts[digest] = check_behavior(program, c, probes)
            failure = verdicts[digest]
            passed = failure is None
            if failure:
                print(f"{key} ({name}) failed {failure}")
            elif not matched:
                print(f"{key} ({name}) passed behavior with different C")
        elif not matched:
            print(f"{key} ({name}) failed to reproduce the reference C")
        pairs[mode].append(Score(prompt, answer, matched, passed))
    print("Saved answers" if answers else "Reference answers (no models run)")
    if compact:
        print("Compact Focus contexts for focus and patch answers")
    if behavior:
        print(f"Behavior {suite}: {len(probes)} probes, distinct compiler builds: {len(verdicts)}")
    for encoding, count in counters(extended, unigram=unigram).items():
        for mode, rows in pairs.items():
            inputs = sum(count(row.prompt) for row in rows)
            outputs = sum(count(row.answer) for row in rows)
            exact = sum(row.identical for row in rows)
            passed = sum(row.passed for row in rows)
            score = f"   {passed}/{len(rows)} behavior" if behavior else ""
            print(f"{encoding} {mode:5}  {inputs:,} input + {outputs:,} output = {inputs+outputs:,} tokens"
                  f"{score}   {exact}/{len(rows)} identical C")
    return all(row.passed for rows in pairs.values() for row in rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompts", type=Path, help="write each task to a new directory as N-MODE.txt")
    parser.add_argument("--answers", type=Path, help="score N-MODE.answer files instead of the references")
    parser.add_argument("--suite", choices=SUITES, default="v1", help="v2 adds match coverage to the five v1 cases")
    parser.add_argument("--behavior", action="store_true",
                        help="compile and execute trusted repairs as native code, scoring behavior instead of C identity")
    tokenizer_options(parser)
    parser.add_argument("--compact", action="store_true", help="use compact Focus for the two focused prompt formats")
    args = parser.parse_args()
    try:
        raise SystemExit(0 if run(args.prompts, args.answers, args.extended,
                                 suite=args.suite, behavior=args.behavior,
                                 compact=args.compact, unigram=args.unigram) else 1)
    except (OSError, ValueError) as error:
        parser.error(str(error))
