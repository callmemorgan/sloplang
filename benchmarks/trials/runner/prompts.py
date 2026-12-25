"""The words that a model sees, and how to read its answer. Every language gets the same words."""
import json
import re
from typing import NamedTuple

import check
import config

SYSTEM = ("You are a careful programmer. You solve one small task at a time and reply in the exact format that the task "
          "asks for. You have no tools, and nobody can answer questions. Decide for yourself when something is open.")

FENCE = re.compile(r"(?m)^[ \t]*(`{3,}|~{3,})[ \t]*([^`\n]*)$")

ANSWER = {
    "program": "Reply with one fenced code block that holds the complete program.",
    "verified": ("Reply with one fenced code block. After a line `=== helpers` write the code that replaces `// HELPERS`, "
                 "or nothing. After a line `=== body` write the code that replaces `// BODY`. Don't repeat the rest of the file."),
    "reading": "Reply with one fenced block that holds only the answer.",
}


def fenced(text):
    """Pick a fence that the text doesn't contain."""
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    mark = "`" * max(3, longest + 1)
    return f"{mark}\n{text}{'' if text.endswith(chr(10)) or not text else chr(10)}{mark}"


def program_example(number, test):
    parts = [f"Example {number}"]
    if test.get("args"):
        parts.append("Arguments: " + " ".join(json.dumps(a) for a in test["args"]))
    for key, title in (("stdin", "Input"), ("stdout", "Output")):
        data = check.data_of(test, key)
        try:
            text = data.decode()
        except UnicodeDecodeError:
            parts.append(f"{title} (these bytes in hexadecimal): {data.hex(' ')}")
            continue
        parts.append(f"{title}:\n{fenced(text)}" if text else f"{title}: nothing")
    if test.get("exit"):
        parts.append(f"Exit status: {test['exit']}")
    return "\n".join(parts)


def card(arm, language):
    if arm == "reading" and language != "slop":
        return None
    return (config.CARDS / f"{arm}-{language}.md").read_text(encoding="utf-8").strip()


def first(arm, name, language, attempts):
    folder, task, _ = check.load(arm, name)
    known = config.LANGUAGE[language]
    limit = config.LIMITS["test"]
    parts = []
    notes = card(arm, language)
    if notes:
        parts.append(f"These notes describe {known}.\n\n<notes>\n{notes}\n</notes>")
    if arm == "reading":
        program = (folder / f"program.{config.SUFFIX[language]}").read_text(encoding="utf-8")
        if task.get("statement"):
            parts.append(task["statement"].strip())
        parts.append(f"Read this {known} program.\n\n{fenced(program)}")
        parts.append(f"Question: {task['question'].strip()}")
    else:
        parts.append(f"Solve this task in {known}.\n\n# Task\n\n{task['statement'].strip()}")
        if arm == "verified":
            suffix = config.SUFFIX[language]
            contract = check.contract_file(folder, language)
            parts.append(f"This is `submission.{suffix}`. The verifier must accept it with your code in place of the two "
                         f"markers. The rest of the file can't change.\n\n{fenced(contract)}")
            rows = "\n".join(f"- `{check.call_text(task, t)}` {check.wanted(task, t)}" for t in task["examples"])
            parts.append(f"Examples:\n{rows}\n\nAfter the proof, the function is compiled and tested.")
        else:
            parts.append("The program gets its arguments on the command line and its input on standard input. It exits with "
                         "status 0 unless the task says otherwise.")
            parts.append("\n\n".join(program_example(i, t) for i, t in enumerate(task["examples"], 1)))
        parts.append(f"More tests stay hidden. Each may take {limit['cpu']} seconds and {limit['memory'] // config.MB} MB of "
                     "memory.")
    if attempts > 1:
        parts.append(f"You have {attempts} attempts. After a failed one you see what the tools say.")
    parts.append(ANSWER[arm])
    return "\n\n".join(parts) + "\n"


def again(arm, feedback, left):
    more = "This is your last attempt." if left == 1 else f"You have {left} attempts left."
    return f"That attempt failed.\n\n{fenced(feedback)}\n\n{more} {ANSWER[arm]}\n"


class Block(NamedTuple):
    label: str      # the word after the opening fence
    text: str
    first: int      # line numbers of the fences
    last: int


# Blocks with these labels show how to run a program or what it prints.
TALK = {"text", "txt", "plaintext", "output", "console", "terminal", "shell", "sh", "bash", "zsh"}


def blocks(reply):
    out, mark, lines = [], None, []
    rows = reply.splitlines()
    for at, line in enumerate(rows):
        found = FENCE.match(line)
        if mark is None:
            if found:
                mark, lines, first = found[1], [], at
                label = (found[2].split() or [""])[0].lower()
        elif found and found[1][0] == mark[0] and len(found[1]) >= len(mark) and not found[2].strip():
            out.append(Block(label, "\n".join(lines) + "\n", first, at))
            mark = None
        else:
            lines.append(line)
    if mark is not None:
        out.append(Block(label, "\n".join(lines) + "\n", first, len(rows)))
    return out


def two_parts(reply, found):
    """An answer for the verified arm in any layout that leaves no doubt about where each part is."""
    whole = [b for b in found if check.PARTS.search(b.text)]
    if whole:
        body = whole[-1]
        # The helpers can stand in a block of their own before the body.
        own = [b.text[m.start():] for b in found if b.last < body.first and not check.PARTS.search(b.text)
               and (m := check.HELPER_PART.search(b.text))]
        return (own[-1] if own and not check.HELPER_PART.search(body.text) else "") + body.text
    start = check.HELPER_PART.search(reply) or check.PARTS.search(reply)
    if not found:
        # Some models leave out the fence. The marker lines still say where the code is.
        return reply[start.start():] + "\n" if start else None
    # The marker lines can stand outside the fences, with one block after each.
    free = [(at, line) for at, line in enumerate(reply.splitlines()) if not any(b.first <= at <= b.last for b in found)]
    ends = [at for at, line in free if check.PARTS.match(line)]
    body = next((b for b in found if ends and b.first > ends[-1]), None)
    if not body:
        return None
    starts = [at for at, line in free if check.HELPER_PART.match(line) and at < ends[-1]]
    helpers = next((b.text for b in found if starts and starts[-1] < b.first < ends[-1]), "")
    return f"=== helpers\n{helpers}=== body\n{body.text}"


def answer(arm, reply):
    """Return the answer and None, or None and what to tell the model. The last block that fits counts."""
    found = blocks(reply)
    if arm == "verified":
        text = two_parts(reply, found)
        return (text, None) if text else (None, "The reply has no fenced code block with a line `=== body`.")
    if arm == "reading" and not found and reply.strip():
        # There is no second attempt here, and a bare answer is as clear as a fenced one.
        return reply, None
    if not found:
        return None, "The reply has no fenced code block."
    if arm == "program":
        found = [b for b in found if b.label not in TALK] or found
    return found[-1].text, None
