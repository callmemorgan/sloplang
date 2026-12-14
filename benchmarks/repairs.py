"""Recreate five repairs in three formats, or score saved answers against native C."""

import argparse
import json
from pathlib import Path

from tools.focus import Program, native, replace_once
from .edits import examples
from .encodings import counters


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
    ("check_call", "expected==read_type(receiver)", "receiver==read_type(expected)",
     "An implicit mutable receiver must be accepted by a function that only reads it. "
     "The reverse conversion is illegal."),
    ("quoted_text", "s[i]==63", "s[i]==62",
     "A question mark in a Slop string can trigger a C trigraph. Use an octal escape for every question mark "
     "and keep all ordinary printable letters and other punctuation unchanged."),
    ("provide", "j=next+1", "j=next",
     "Registering a builtin with two or more parameters stalls at the first comma. "
     "end_of returns the position of the delimiter or the length."),
)


def tasks(program):
    files = {name: text for name, _, text in examples(program)}
    for i, (name, original, broken, reason) in enumerate(CASES):
        body = program.body(name)
        replacement = replace_once(body, [original, broken])
        for mode in ("file", "focus", "patch"):
            text = files[name] if mode == "file" else program.context(name)
            prompt = PROMPT.format(name=name, reason=reason, instruction=PATCH if mode == "patch" else BODY,
                                   context=replace_once(text, [body, replacement]))
            solution = json.dumps([broken, original], separators=(",", ":")) if mode == "patch" else body
            yield f"{i}-{mode}", name, mode, prompt, replacement, solution + "\n"


def run(prompts=None, answers=None, extended=False):
    program = Program.load()
    if prompts is not None:
        prompts.mkdir()
    reference = native(program.compiler, program.data, "--compiler")
    pairs = {"file": [], "focus": [], "patch": []}
    for key, name, mode, prompt, broken, solution in tasks(program):
        if prompts is not None:
            (prompts / f"{key}.txt").write_bytes(prompt.encode())
        answer = solution if answers is None else (answers / f"{key}.answer").read_bytes().decode()
        try:
            body = replace_once(broken, json.loads(answer)) if mode == "patch" else answer
            matched = program.check(name, body, program.revision(name)) == reference
        except ValueError:
            matched = False
        if not matched:
            print(f"{key} ({name}) failed to reproduce the reference C")
        pairs[mode].append((prompt, answer, matched))
    print("Saved answers" if answers else "Reference answers (no models run)")
    for encoding, count in counters(extended).items():
        for mode, rows in pairs.items():
            inputs = sum(count(p) for p, _, _ in rows)
            outputs = sum(count(a) for _, a, _ in rows)
            passed = sum(ok for _, _, ok in rows)
            print(f"{encoding} {mode:5}  {inputs:,} input + {outputs:,} output = {inputs+outputs:,} tokens"
                  f"   {passed}/{len(rows)} identical C")
    return all(ok for rows in pairs.values() for _, _, ok in rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompts", type=Path, help="write each task to a new directory as N-MODE.txt")
    parser.add_argument("--answers", type=Path, help="score N-MODE.answer files instead of the references")
    parser.add_argument("--extended", action="store_true", help="also use four pinned external tokenizers")
    args = parser.parse_args()
    try:
        raise SystemExit(0 if run(args.prompts, args.answers, args.extended) else 1)
    except (OSError, ValueError) as error:
        parser.error(str(error))
