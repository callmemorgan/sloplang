"""Give each trial's agent the same few commands for one project, and write down every one of them.

An agent can list, print and search the files, apply edits, compile, and submit
the project to the hidden tests. It never sees this repository or the tests.
Some arms also get Slop's own tools, such as `slop focus` and `slop refs`, or a
`slop mcp` server of their own. In the
reader arms, Focus takes the place of printing files. Some get the program's own
tests, which they can run and add to.

Running the same commands again gives the same replies, so a saved trial is
just its list of commands.
"""

import contextlib
from functools import cache
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .. import large, projects
from . import LANGUAGES, LONGEST, ROOT, SANDBOX, apply, attempt, build, compiler_path, launch, lay_out, unescaped
from ..edits import LIMIT as MEMORY
from ..suite import CXX, HERE, RUSTC, version
from .session import Session


ARMS = {"slop": "Slop", "slop-focus": "Slop with Focus", "slop-holes": "Slop with Focus and holes", "slop-reader": "Slop, read with Focus",
        "slop-files": "Slop", "slop-tests": "Slop with tests", "slop-tools": "Slop with tests and tools",
        "slop-names": "Slop, read with the new Focus", "slop-mcp": "Slop with slop mcp", "rs": "Rust", "cpp": "C++", "go": "Go"}
CARDS = {"slop": ("short", "modules"), "slop-focus": ("short", "modules", "focus"), "slop-holes": ("short", "modules", "focus", "holes"),
         "slop-reader": ("short", "modules", "reader", "holes"),
         "slop-files": ("short_v2", "modules"), "slop-tests": ("short_v2", "modules"), "slop-tools": ("short_v2", "modules", "tools"),
         "slop-names": ("short_v2", "modules", "names"), "slop-mcp": ("short_v2", "modules", "mcp")}
TOOLS = {"slop-focus": ("focus", "rename"), "slop-holes": ("focus", "rename", "holes"), "slop-reader": ("focus", "rename", "holes"),
         "slop-tools": ("refs", "holes", "cover"), "slop-names": ("focus", "rename", "holes"), "slop-mcp": ("mcp",)}
# The tools of `slop mcp`. cards/mcp.md has the server's own description of each one.
SERVED = ("slop_outline", "slop_focus", "slop_refs", "slop_holes", "slop_rename", "slop_preview_edit", "slop_receipt", "slop_changes")
# In these groups, only Focus prints what is inside a function.
READERS = ("slop-reader", "slop-names")
TESTED = ("slop-tests", "slop-tools")  # These get the program's own tests in tests.tsv.
SUBMISSIONS = 4
LIMIT = 28000  # Characters in one reply. The agent's shell would cut a longer one.
# What each command costs is reported under one of these headings.
KINDS = {"list": "read", "show": "read", "find": "read", "edit": "messages", "check": "messages", "submit": "messages", "test": "messages",
         "focus": "tools", "rename": "tools", "holes": "tools", "refs": "tools", "cover": "tools", "mcp": "tools"}


@cache
def built(language):
    """Describe the toolchain for one language on demand, so importing this module needs no compilers."""
    if language == "slop":
        return "The Slop compiler translates it to C. Only Slop's standard library is available."
    if language == "rs":
        return f"{version(RUSTC)} builds main.rs with --edition=2024. Only the standard library is available."
    if language == "cpp":
        return f"{version(CXX)} builds all .cpp files with -std=c++23 -Wall -Wextra -Werror. Only the standard library is available."
    if language == "go":
        return f"{version(['go'], 'version').removeprefix('go version ')} builds the folder as one package. Only the standard library is available."
    raise KeyError(language)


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
TESTS = """

The file tests.tsv holds {count} of the program's own tests, and all of them pass today. The hidden tests cover the request too. To try something, write tests of your own, one per line, into a new file such as mine.tsv. The fields are separated by tabs: a name, {entry}, the input, the expected stdout, the expected stderr, the expected exit status, and then one field for each argument. Leave the stderr field empty if any will do. Inside a field, write \\n, \\t and \\\\ for a newline, a tab and a backslash. A failed test shows what the program printed."""
TESTING = "dev test [FILE]     run the tests in tests.tsv, or in a file of your own\n"
# Slop's own tools can read this computer's files, but not write any or find the hidden tests.
CONFINED = ["bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev", "--ro-bind-try", "/dev/shm", "/dev/shm",
            "--tmpfs", HERE.parent, "--tmpfs", "/tmp", "--setenv", "TMPDIR", "/tmp"]
SHOWN = 5  # Failed tests that one reply describes.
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
    language, entry, more, tools = arm.split("-")[0], "", "", TOOLS.get(arm, ())
    if arm in READERS:
        tools = [name for name in tools if name != "focus"]
    if home(task) is large:
        entry = f" The entry file is {large.entry(task)}, and imports start at the project's root."
        if arm in TESTED:
            entry += TESTS.format(count=large.visible(task).count("\n"), entry=large.entry(task))
            more = TESTING
        elif "mcp" in tools:
            entry += " Slop's own server for coding agents, slop mcp, is running in the project. The end of the card describes its tools. Use them or not, as you like."
            more, tools = "dev mcp TOOL JSON   call a tool of slop mcp. Long JSON can come from stdin instead\n", ()
        elif tools:
            entry += f" Where the card says main.slop, use the entry file. {', '.join(tools[:-1]).capitalize()} and {tools[-1]} get --root . by themselves."
    return TASK.format(language=LANGUAGES[language], request=home(task).load(task).TASK.strip(), built=built(language), entry=entry, dev=dev, reading=NAMING if arm in READERS else PRINTING, submissions=SUBMISSIONS,
                       suffix=language, more=more + "".join(f"{f'dev {name} ARGS':19} run slop {name} ARGS in the project\n" for name in tools), files=Desk(task, arm).list())


def readable(data):
    return data.decode(errors="backslashreplace")


def outcome(stdout, stderr, status):
    return f"stdout {readable(stdout)!r}, " + (f"stderr {readable(stderr)!r}, " if stderr else "") + f"exit status {status}"


class Desk:
    """One agent's project."""

    def __init__(self, task, arm):
        self.task, self.arm, self.language = task, arm, arm.split("-")[0]
        self.entry = large.entry(task) if home(task) is large else ""
        self.files, self.tried = home(task).source(task, self.language), None
        self.reader, self.session, self.server = arm in READERS, None, None
        if arm in TESTED:
            self.files = {**self.files, "tests.tsv": large.visible(task)}
        self.start = self.files
        self.submitted, self.passed, self.refused = 0, False, False

    def run(self, args, text=""):
        """Carry out one command and return the reply."""
        name, *rest = args or [""]
        if name not in KINDS or KINDS[name] == "tools" and name not in TOOLS.get(self.arm, ()) or name == "test" and self.arm not in TESTED:
            return f"Unknown command: {name}\n"
        reply = getattr(self, name)(*rest, **({"text": text} if name in ("edit", "focus", "mcp") else {})) if self.fits(name, rest) else f"Wrong arguments for {name}.\n"
        return reply if len(reply) <= LIMIT else f"That is {len(reply):,} characters. One reply holds at most {LIMIT:,}. Ask for less.\n"

    @staticmethod
    def fits(name, rest):
        return {"list": not rest, "show": rest, "find": len(rest) == 1 and rest[0], "edit": not rest, "check": not rest, "submit": not rest, "test": len(rest) < 2, "mcp": len(rest) in (1, 2)}.get(name, True)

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
            lay_out(self.sources(), self.language, folder)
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
        message = attempt(self.sources(), self.language, home(self.task).tests(self.task), self.entry)
        self.passed = not message
        left = SUBMISSIONS - self.submitted
        if self.passed or not left:
            self.close()
        return "All tests pass. Reply with the word done.\n" if self.passed else f"{message}\nSubmissions left: {left}\n"

    def sources(self):
        """Return the program without its tests."""
        return {name: text for name, text in self.files.items() if not name.endswith(".tsv")}

    def test(self, suite="tests.tsv"):
        """Run the tests in one file. Describe the first failures, with everything the program printed."""
        if not suite.endswith(".tsv") or suite not in self.files:
            return f"There is no test file named {suite}.\n"
        rows = []
        for i, line in enumerate(self.files[suite].splitlines(), 1):
            row = line.split("\t")
            if line.strip() and not line.startswith("#"):
                if len(row) < 6 or row[1] != self.entry or not row[5].isdecimal():
                    return f"{suite}:{i}: this isn't a test. It needs at least six fields, separated by tabs: a name, {self.entry}, input, stdout, stderr and exit status.\n"
                rows.append((row[0], [unescaped(field) for field in row[2:5]], int(row[5]), [unescaped(field) for field in row[6:]]))
        message, program = build(self.sources(), self.language, self.entry)
        if message:
            return message
        failures = []
        for name, (data, *wanted), status, args in rows:
            done = launch(program, args, data)
            if done is None or [done.stdout, done.stderr if wanted[1] else b"", done.returncode] != [*wanted, status]:
                received = "no answer within 20 seconds" if done is None else outcome(done.stdout, done.stderr, done.returncode)
                failures.append(f"\n{name}: arguments {[readable(arg) for arg in args]!r}, input {readable(data)!r}\nexpected {outcome(*wanted, status)}\nreceived {received}\n")
        more = f"\n{len(failures) - SHOWN} more fail.\n" if len(failures) > SHOWN else ""
        return f"{len(rows) - len(failures)} of {len(rows)} tests pass.\n" + "".join(failures[:SHOWN]) + more

    def slop(self, name, args, text="", session=None):
        """Run one of Slop's own tools on a copy of the project. Return its result and the files afterwards.

        A session is a folder that stays, for a tool that remembers what it has shown.
        """
        if any(arg.startswith(("--seen", "--root", "--std-root", "--prove", "--cache", "--session", "/")) or ".." in arg.split("/") for arg in args):
            return "This option isn't available here.\n", self.files
        with contextlib.nullcontext(session) if session else tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as work:
            folder, confined, more = Path(work).resolve() / "project", [], {}
            if session:
                shutil.rmtree(folder, ignore_errors=True)
                more = {"SLOP_FOCUS_SEEN": str(folder.with_name("seen"))}
            if name == "cover":
                # This runs what an agent wrote. --since HEAD compares with the files that the agent started from.
                lay_out(self.start, self.language, folder)
                for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
                    subprocess.run(["git", "-c", "user.name=desk", "-c", "user.email=desk@example.com", "-c", "commit.gpgsign=false", *command], cwd=folder, check=True, capture_output=True)
                for file in folder.rglob("*.*"):
                    if file.suffix in (".slop", ".tsv"):
                        file.unlink()
                args = ["--suite", "tests.tsv", "--jobs", "2", *args]
                confined = [*MEMORY, *CONFINED, "--bind", work, work, "--chdir", folder] if SANDBOX else MEMORY
            lay_out(self.files, self.language, folder)
            try:
                done = subprocess.run([*confined, ROOT / "slop", name, *args, *(["--root", "."] if self.entry else [])], cwd=folder, input=text.encode(), capture_output=True, timeout=120,
                                      env={**os.environ, "SLOPC": str(compiler_path()), **more})  # A relative path from the environment wouldn't work in this folder.
            except subprocess.TimeoutExpired:
                return "Stopped after two minutes.\n", self.files
            files = {str(path.relative_to(folder)): path.read_text() for path in sorted(folder.rglob("*.*")) if path.suffix in (".slop", ".tsv")}
        reply = (done.stdout + done.stderr).decode(errors="replace").replace(f"{folder}/", "").replace(f"{ROOT}/", "")
        return reply or f"No output. Exit status {done.returncode}.\n", files

    def focus(self, *args, text=""):
        if self.arm == "slop-names":
            # Focus finds the files itself, and leaves out what it has shown this agent before.
            self.session = self.session or tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
            seen = Path(self.session.name).resolve() / "seen"
            before = seen.read_bytes() if seen.exists() else b""
            reply = self.slop("focus", args, text, self.session.name)[0]
            if len(reply) > LIMIT:  # The agent won't get to see this reply.
                seen.write_bytes(before) if before else seen.unlink(missing_ok=True)
            return reply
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

    def mcp(self, tool, arguments="", text=""):
        """Call a tool of the agent's own `slop mcp`, which stays open until the trial is over."""
        if self.passed or self.submitted == SUBMISSIONS:
            return "There is nothing left to do. Reply with the word done.\n"
        try:
            arguments = json.loads(text if arguments in ("", "-") else arguments) if arguments not in ("", "-") or text.strip() else {}
        except ValueError as error:
            return f"This isn't valid JSON: {error}\n"
        try:
            if not self.server:
                self.server = Session(self.start, [ROOT / "slop", "mcp"], [*MEMORY, *CONFINED] if SANDBOX else [], {**os.environ, "SLOPC": str(compiler_path())})
            reply, self.files = self.server.call(self.files, tool, arguments)
        except (TimeoutError, ConnectionError) as error:
            self.close()
            return "Stopped after two minutes.\n" if isinstance(error, TimeoutError) else "slop mcp stopped. The next call starts it again.\n"
        return reply if len(reply) <= LIMIT else f"{reply[:LIMIT - 100]}\nCut here. The whole answer has {len(reply):,} characters.\n"

    def close(self):
        """Stop the agent's server, if there is one."""
        if self.server:
            self.server.close()
            self.server = None

    def holes(self, *args):
        return self.slop("holes", args)[0]

    def refs(self, *args):
        return self.slop("refs", args)[0]

    def cover(self, *args):
        return self.slop("cover", args)[0]

    def rename(self, *args):
        reply, self.files = self.slop("rename", args)
        return reply
