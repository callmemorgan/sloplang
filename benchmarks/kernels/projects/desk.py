"""Give each trial's agent the same few commands for one project, and write down every one of them.

An agent can list, print and search the files, apply edits, compile, and submit
the project to the hidden tests. It never sees this repository or the tests.
Some arms also get Slop's own tools: `slop focus`, `slop rename` and `slop holes`.
In the reader arm, Focus takes the place of printing files.

Running the same commands again gives the same replies, so a saved trial is
just its list of commands.
"""

import os
from pathlib import Path
import re
import subprocess
import tempfile

from .. import large, projects
from . import LANGUAGES, LONGEST, ROOT, apply, attempt, build, compiler_path, lay_out
from ..suite import CXX, HERE, RUSTC, version


ARMS = {"slop": "Slop", "slop-focus": "Slop with Focus", "slop-holes": "Slop with Focus and holes", "slop-reader": "Slop, read with Focus", "rs": "Rust", "cpp": "C++", "go": "Go"}
CARDS = {"slop": ("short", "modules"), "slop-focus": ("short", "modules", "focus"), "slop-holes": ("short", "modules", "focus", "holes"),
         "slop-reader": ("short", "modules", "reader", "holes")}
TOOLS = {"slop-focus": ("focus", "rename"), "slop-holes": ("focus", "rename", "holes"), "slop-reader": ("focus", "rename", "holes")}
SUBMISSIONS = 4
LIMIT = 28000  # Characters in one reply. The agent's shell would cut a longer one.
# What each command costs is reported under one of these headings.
KINDS = {"list": "read", "show": "read", "find": "read", "edit": "messages", "check": "messages", "submit": "messages",
         "focus": "tools", "rename": "tools", "holes": "tools"}
BUILT = {"slop": "The Slop compiler translates it to C. Only Slop's standard library is available.",
         "rs": f"{version(RUSTC)} builds main.rs with --edition=2024. Only the standard library is available.",
         "cpp": f"{version(CXX)} builds all .cpp files with -std=c++23 -Wall -Wextra -Werror. Only the standard library is available.",
         "go": f"{version(['go'], 'version').removeprefix('go version ')} builds the folder as one package. Only the standard library is available."}
TASK = """Change this {language} project. {request}

The project is a program that reads stdin and writes to stdout. {built}{entry}

Work only through one command named dev. Its full path is {dev}. Always write the full path, and run it alone, without pipes or other commands.

dev list            list the files with their number of lines
{reading}dev edit            read edits from stdin and apply them
dev check           compile the project and print the compiler's messages
dev submit          run the hidden tests on the project
{more}
Give edits in this form. The old text has to be whole lines that match exactly once in the file. Leave it empty to create a file. One call can hold many edits in many files. Put a line with === and the file's name before the edits of each file.

{dev} edit <<'END'
=== main.{suffix}
<<<<<<<
old text
=======
new text
>>>>>>>
END

Change only what the request needs. The hidden tests compare what the program prints to stdout and its exit status with the expected ones. A failed submission shows one failing test. You can submit {submissions} times. Everything that you read and write counts as a cost, so keep both small. When a submission passes, or after the last one, reply with the word done.

The files:

{files}"""


PRINTING = """dev show FILE...    print whole files, or a part with dev show FILE 10-40
dev find TEXT       print every line that contains TEXT
"""
# Reading by name. Only Focus prints what is inside a function.
NAMING = """dev show FILE...    print files without what is inside their functions
dev focus NAME...   print whole functions or types, with the signatures and types that they use
dev find TEXT       print every line that contains TEXT, with the function or type that it is in
"""
DECLARED = re.compile(r"(?:pub )?(?:opaque )?(?:fn|type) (\w+)")


def cards(arm):
    """Return the reference cards that come with a task. Only Slop needs any."""
    return "\n".join((HERE / f"cards/{name}.md").read_text() for name in CARDS.get(arm, ()))


def folded(source):
    """Leave out the lines inside each function."""
    kept, inside = [], False
    for line in source.splitlines():
        found = DECLARED.match(line)
        if inside and (not line or line[0].isspace() or line[0] in "})"):
            continue
        inside = bool(found) and "fn " in line[:found.start(1)]
        body = inside and re.search(r" = ?(\{)?$", line)
        kept.append(line[:body.start()] + " = ..." if body else line)
    return "\n".join(kept) + "\n"


def home(task):
    """Return the module that holds a task."""
    return large if task.split("/")[0] in large.PROGRAMS else projects


def prompt(task, arm, dev):
    """Return everything that an agent gets to see at the start, without the cards."""
    language, entry, tools = arm.split("-")[0], "", TOOLS.get(arm, ())
    if arm == "slop-reader":
        tools = [name for name in tools if name != "focus"]
    if home(task) is large:
        entry = f" The entry file is {large.entry(task)}, and imports start at the project's root."
        if tools:
            entry += f" Where the card says main.slop, use the entry file. {', '.join(tools[:-1]).capitalize()} and {tools[-1]} get --root . by themselves."
    return TASK.format(language=LANGUAGES[language], request=home(task).load(task).TASK.strip(), built=BUILT[language], entry=entry, dev=dev, reading=NAMING if arm == "slop-reader" else PRINTING, submissions=SUBMISSIONS,
                       suffix=language, more="".join(f"{f'dev {name} ARGS':19} run slop {name} ARGS in the project\n" for name in tools), files=Desk(task, arm).list())


class Desk:
    """One agent's project."""

    def __init__(self, task, arm):
        self.task, self.arm, self.language = task, arm, arm.split("-")[0]
        self.entry = large.entry(task) if home(task) is large else ""
        self.files, self.tried = home(task).source(task, self.language), None
        self.reader = arm == "slop-reader"
        self.submitted, self.passed, self.refused = 0, False, False

    def run(self, args, text=""):
        """Carry out one command and return the reply."""
        name, *rest = args or [""]
        if name not in KINDS or KINDS[name] == "tools" and name not in TOOLS.get(self.arm, ()):
            return f"Unknown command: {name}\n"
        reply = getattr(self, name)(*rest, **({"text": text} if name in ("edit", "focus") else {})) if self.fits(name, rest) else f"Wrong arguments for {name}.\n"
        return reply if len(reply) <= LIMIT else f"That is {len(reply):,} characters. One reply holds at most {LIMIT:,}. Ask for less.\n"

    @staticmethod
    def fits(name, rest):
        return {"list": not rest, "show": rest, "find": len(rest) == 1 and rest[0], "edit": not rest, "check": not rest, "submit": not rest}.get(name, True)

    def order(self):
        """Put the entry file first and a header before its source."""
        return sorted(self.files, key=lambda name: (not name.startswith("main.") and name != self.entry, name.split(".")[0], name.endswith(".cpp")))

    def list(self):
        return "".join(f"{name}  {self.files[name].count(chr(10))}\n" for name in self.order())

    def show(self, *names):
        part = re.fullmatch(r"(\d+)-(\d+)", names[-1])
        if part:
            names = names[:-1]
            if len(names) != 1:
                return "Give one file and one part, as in show FILE 10-40.\n"
        unknown = [name for name in names if name not in self.files]
        if unknown:
            return f"There is no file named {unknown[0]}.\n"
        if self.reader:
            if part:
                return "Give only files. To see what is inside a function, use focus NAME.\n"
            return "\n".join((f"=== {name}\n" if len(names) > 1 else "") + folded(self.files[name]) for name in names)
        if part:
            return "".join(self.files[names[0]].splitlines(keepends=True)[max(int(part[1]), 1) - 1:int(part[2])]) or "No such lines.\n"
        return self.files[names[0]] if len(names) == 1 else "\n".join(f"=== {name}\n{self.files[name]}" for name in names)

    def find(self, wanted):
        lines = []
        for name in self.order():
            around = ""
            for i, line in enumerate(self.files[name].splitlines(), 1):
                found = DECLARED.match(line)
                if found or line and not line[0].isspace() and line[0] not in "})":
                    around = f" {found[1]}" if found else ""
                if wanted in line:
                    lines.append(f"{name}:{i}{around if self.reader else ''}: {line.strip()}\n")
        return "".join(lines) or "No line contains this text.\n"

    def edit(self, text):
        self.files, done, failures = apply(self.files, text, self.language)
        self.refused = bool(failures)
        return f"Applied {done} edit{'s' * (done != 1)}.\n" + (f"{len(failures)} not applied:\n{''.join(failures)}" if failures else "")

    def check(self):
        if not self.entry:
            return build(self.files, self.language)[0] or "It compiles.\n"
        # Slop's own compiler finds every mistake. The C compiler would only make an agent wait.
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as work:
            folder = Path(work) / "project"
            lay_out(self.files, self.language, folder)
            done = subprocess.run([compiler_path(), "--no-verify", "--file", self.entry, "--root", "."], cwd=folder, capture_output=True, timeout=120)
        return done.stderr.decode(errors="replace").replace(f"{folder}/", "")[:LONGEST] if done.returncode else "It compiles.\n"

    def submit(self):
        if self.passed or self.submitted == SUBMISSIONS:
            return "There is nothing left to submit. Reply with the word done.\n"
        if self.refused:
            # Agents often send an edit and a submission together. A slip in the edit's form shouldn't use up a try.
            self.refused = False
            return "Not submitted, because the last edit wasn't fully applied. Submit again if you want to go ahead anyway.\n"
        self.submitted, self.tried = self.submitted + 1, self.files
        message = attempt(self.files, self.language, home(self.task).tests(self.task), self.entry)
        self.passed = not message
        left = SUBMISSIONS - self.submitted
        return "All tests pass. Reply with the word done.\n" if self.passed else f"{message}\nSubmissions left: {left}\n"

    def slop(self, name, args, text=""):
        """Run one of Slop's own tools on a copy of the project. Return its result and the files afterwards."""
        if any(arg.startswith(("--root", "--std-root", "--prove", "--cache", "--session", "/")) or ".." in arg.split("/") for arg in args):
            return "This option isn't available here.\n", self.files
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as work:
            folder = Path(work) / "project"
            lay_out(self.files, self.language, folder)
            done = subprocess.run([ROOT / "slop", name, *args, *(["--root", "."] if self.entry else [])], cwd=folder, input=text.encode(), capture_output=True, timeout=120,
                                  env={**os.environ, "SLOPC": str(compiler_path())})  # A relative path from the environment wouldn't work in this folder.
            files = {str(path.relative_to(folder)): path.read_text() for path in sorted(folder.rglob("*.slop"))}
        reply = (done.stdout + done.stderr).decode(errors="replace").replace(f"{folder}/", "").replace(f"{ROOT}/", "")
        return reply or f"No output. Exit status {done.returncode}.\n", files

    def focus(self, *args, text=""):
        if not self.reader or "--file" in args:
            return self.slop("focus", args, text)[0]
        # Find the file for each name, so that nobody has to look it up first.
        wanted, options = [arg for arg in args if not arg.startswith("--")], [arg for arg in args if arg.startswith("--")]
        callers = bool({"--callers", "--with-callers"} & set(options))
        replies = []
        for symbol in wanted:
            path, _, name = symbol.rpartition(".slop.")
            places = [file for file, source in self.files.items() if (not path or file == f"{path}.slop")
                      and any((found := DECLARED.match(line)) and found[1] == name for line in source.splitlines())]
            if len(places) != 1:
                replies.append(f"Several files declare {name}: {' '.join(f'{place}.{name}' for place in places)}\n" if places else f"No file declares {symbol}. Try dev find.\n")
            elif callers:
                entry = self.entry or f"main.{self.language}"
                replies.append(self.slop("focus", [name if places[0] == entry else f"{places[0]}.{name}", "--file", entry, "--all-files", *options])[0])
            else:
                replies.append(self.slop("focus", [name, "--file", places[0], *options])[0])
        return "\n".join(replies) or "Give one or more names.\n"

    def holes(self, *args):
        return self.slop("holes", args)[0]

    def rename(self, *args):
        reply, self.files = self.slop("rename", args)
        return reply
