"""Check complete emitted C bodies and pin the rest of a translation unit."""

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from bootstrap.sources import compiler_path


class Captures:
    """Extract selected choices once and pin the surrounding translation."""

    def __init__(self, code):
        self.code = code
        self.facts = {}

    def capture(self, key, before, pattern, after):
        expression = re.escape(before) + "(" + pattern + ")" + re.escape(after)
        matches = list(re.finditer(expression, self.code))
        if len(matches) != 1:
            raise ValueError(f"review operation {key}")
        match, = matches
        self.facts[key] = match.group(1)
        self.code = self.code[:match.start(1)] + f"<{key}>" + self.code[match.end(1):]

    def check(self, name, expected):
        actual = sha256(self.code.encode("ascii")).hexdigest()
        if actual != expected:
            raise ValueError(f"review changed {name} and its model ({actual})")
        return self.facts


class Lines:
    def __init__(self, name, body):
        self.name = name
        if not body.endswith(b"\n") or b"\r" in body:
            raise ValueError(f"{name}: unexpected line ending")
        self.lines = body.decode("ascii").split("\n")[:-1]
        self.at = 0

    def peek(self):
        return self.lines[self.at] if self.at < len(self.lines) else None

    def unknown(self):
        raise ValueError(f"review emitted {self.name}, line {self.at+1}: {self.peek()!r}")

    def expect(self, *lines):
        for line in lines:
            if self.peek() != line:
                self.unknown()
            self.at += 1

    def match(self, pattern):
        found = re.fullmatch(pattern, self.peek() or "")
        if not found:
            self.unknown()
        self.at += 1
        return found.groups()

    def finish(self):
        if self.peek() is not None:
            self.unknown()

    def actions(self, allowed):
        result = []
        while self.peek() in allowed:
            result.append(allowed[self.peek()])
            self.at += 1
        return tuple(result)


def extract(compiler, target, entry, definitions, expected_context):
    """Index selected definitions by name, source path and occurrence order."""
    library = Path(__file__).resolve().parents[1] / "std"
    command = [compiler_path(compiler), "--file", entry, "--std-root", library, "--target", target]
    data = subprocess.check_output(command, timeout=30)
    index = json.loads(subprocess.check_output([*command, "--index"], timeout=30))
    if not isinstance(index, list):
        raise ValueError(f"invalid {entry.stem} index")
    cursor = 0
    parts = []
    bodies = {}
    pending = {name: list(labels) for name, (_, labels) in definitions.items()}
    for row in index:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            raise ValueError(f"invalid {entry.stem} index entry")
        name = row["name"]
        if name not in definitions:
            continue
        start, end = row.get("c_start"), row.get("c_end")
        if (not pending[name] or not isinstance(row.get("file"), str)
                or Path(row["file"]).resolve() != definitions[name][0]
                or type(start) is not int or type(end) is not int
                or not cursor <= start < end <= len(data) or data[start-1:start] != b"\n"):
            raise ValueError(f"invalid {entry.stem} index for {name}")
        label = pending[name].pop(0)
        if label in bodies:
            raise ValueError(f"duplicate {entry.stem} definition {label}")
        parts += [data[cursor:start], f"<{label}>\n".encode()]
        bodies[label] = data[start:end]
        cursor = end
    if any(pending.values()):
        raise ValueError(f"missing {entry.stem} definition")
    context = sha256(b"".join(parts) + data[cursor:]).hexdigest()
    if context != expected_context:
        raise ValueError(f"review changed {target} {entry.stem} context {context}")
    return bodies, sha256(data).hexdigest()
