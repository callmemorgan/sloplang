"""Give a coding agent Slop's tools through the Model Context Protocol, over standard input and output."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import difflib
import gc
import hashlib
import io
import json
import math
import os
from pathlib import Path
import queue
import re
import secrets
import select
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import built_in
import changes
import cover
from edits import Code, above, applied, covered, edited, empty, ending
import fmt as slop_fmt
from fmt import Failed, discard, stage
import holes
import names
import pkg
from names import QUOTED, USE, Binding, File, Problem, Program, below, sources
import receipt
import refs
from rename import explain, swap

if os.name == "nt":
    import _winapi
    import msvcrt
    from lab import win_files
    LOG = queue.Queue(maxsize=32)

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# The longest message in bytes, and the longest answers in characters. An agent pays for every word of an answer.
LONGEST, ANSWER, OUTLINE, OBJECT = 16 << 20, 30_000, 20_000, 400_000
# How many declarations above and below one are worth knowing about. In Slop's own apps, 80% of the helpers in the same file are above.
ABOVE, BELOW = 8, 2
# In real commits, two of three helpers that a function starts to use are farther away than that. So an agent gets the names of this many declarations instead.
NAMES = 100
# A function with more lines than this can be shown in part: the lines around a word, and this many before and after each.
LONG, AROUND = 40, 5
# How many results of a search are worth reading, how many words it can have, and words that say nothing about them.
FOUND, WORDS, SMALL = 20, 20, {"a", "an", "the", "to", "of", "in", "for", "and", "or", "with", "from", "how"}
# A use line with more characters than this isn't shown in full, and neither is a signature that a search found.
WIDE = 600
# The words in a name like word_map or WordMap.
PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z0-9]+")
# How many characters of unseen code an answer has room for, how many mistakes, and how many drafts the server keeps.
SHOWN, MOST, DRAFTS = 20_000, 10, 20
# New versions of files wait under this name until all of them are written.
STAGED = ".slop-edit-"
TOP = ("function", "record", "union", "callback type")
KINDS = {"function": "function", "tags": "union", "callback": "callback type", "static_callback": "callback type"}
SURROGATE = re.compile("[\ud800-\udfff]")
# The tools talk about options of a command. Here they have other names.
HINTS = (("Check --root", "Check the --root of slop mcp"), ("Check --std-root", "Check the --std-root of slop mcp"),
         ("Pass --root to choose where imports start", "Start slop mcp with the --root where imports start"), ("Use --root to choose one", "Start slop mcp with the right --root"),
         ("Choose one with --std-root", "Start slop mcp with --std-root"), ("Pass --root with a folder", "Start slop mcp with a --root"),
         ("Choose a --root that contains it", "Start slop mcp with a --root that contains it"), ("Use a --root that contains it", "Start slop mcp with a --root that contains it"),
         ("Pass --suite FILE to run tests", "Pass suite to run tests"), ("Use slop cover to list them", "Use slop_focus with suite to list them"),
         ("Try a longer --timeout", "Run slop receipt with a longer --timeout"), ("more with --json", "more with format json"), ("Add --all to try them", "Pass all to try them"),
         ("--entry leaves", "entry leaves"), (", with a --file that declares", ", with a file that declares"))


def slop_version():
    """Ask the matching launcher, also when a client starts the server directly."""
    return subprocess.check_output([cover.LAUNCHER, "--version"], text=True).strip().removeprefix("slop ")


def revision(source):
    """A short name for the exact contents of a file."""
    return hashlib.sha256(source).hexdigest()[:16]


def sealed(source):
    """A short name for some code as an agent sees it."""
    return revision(source.decode(errors="replace").encode())


def parsed(line):
    """A JSON value. The tools need deep recursion, and older versions of Python would crash on deeply nested JSON."""
    depth = 0
    # This never goes back into a string, which would take a lot of memory for a long one.
    for mark in re.finditer(rb'"(?:[^"\\]++|\\.)*+"?|[\[{]|[\]}]', line, re.S):
        depth += {b"[": 1, b"{": 1, b"]": -1, b"}": -1}.get(mark[0], 0)
        if depth > 100:
            raise ValueError("nested too deeply")
    return json.loads(line.decode(), parse_constant=refuse_constant)


def refuse_constant(name):
    raise ValueError(f"{name} isn't JSON")


def spell(name):
    """The parts of a name that can start with the path of a file."""
    return [part for part in re.split(r"[./:]", name.replace(os.sep, "/")) if part] or [name]


def write_log():
    """Windows cannot poll a pipe for writes. A full log must never stall the protocol."""
    with contextlib.suppress(OSError, ValueError):
        while True:
            os.write(2, LOG.get())


def say(text, name="slop mcp"):
    """Tell the person who reads the log. If nobody can, or if the reader is slow, that mustn't hold up an answer."""
    line = f"{name}: {text}\n".encode(errors="replace")[:4000]
    if os.name == "nt":
        with contextlib.suppress(queue.Full):
            LOG.put_nowait(line)
        return
    writable = select.poll()
    with contextlib.suppress(OSError, ValueError):
        writable.register(2, select.POLLOUT)
        if any(event & select.POLLOUT for _, event in writable.poll(0)):
            os.write(2, line)


def excerpt(source, line, around=0):
    """Some lines of a file with their numbers, such as those around a mistake."""
    rows = source.decode(errors="replace").replace("\r", "").split("\n")
    first, last = max(line - around, 1), min(line + around, len(rows) - (len(rows) > 1 and not rows[-1]))
    return "".join(f"\n  {'>' if around and number == line else ' '} {number} | {rows[number - 1][:300]}" for number in range(first, last + 1))


def broken(file, problem):
    """Why a file can't be read, with the lines around the mistake."""
    line = file.position(problem.start)[0]
    return f"line {line}: {problem}{excerpt(file.source, line, 2)}"


def mistake(done, command="the compiler"):
    """The error that a command printed as JSON, even if something else wrote to standard error too."""
    for line in reversed(done.stderr.splitlines()):
        with contextlib.suppress(ValueError):
            row = json.loads(line)
            if isinstance(row, dict) and "message" in row:
                return row
    raise Problem("failed", done.stderr.decode(errors="replace").strip()[-2000:] or f"{command} stopped with exit code {done.returncode}")


def detail(row, source=b""):
    """What the compiler says, with the names, types or effects that it means."""
    text = cover.worded(row)
    # A message with a second sentence names these itself.
    told = ". " in text
    word = source[row.get("start", 0):row.get("end", 0)]
    if text.startswith("unknown ") and re.fullmatch(rb"\w+", word) and not re.match(rf"unknown \w+ {word.decode()}\b", text):
        text += " " + word.decode()
    if row.get("via"):
        label = "" if told else f": {row['expected' if row['code'] == 'missing_effect' else 'actual']}"
        return f"{text}{label} ({' -> '.join(row['via'])}{' -> ...' if row.get('via_truncated') else ''})"
    if "missing" in row:
        return f"{text} (missing {', '.join(row.get('missing_cases') or [row['missing']])})"
    if row.get("expected") and row.get("actual") and not told:
        who = f"argument {row['argument']} of {row['callee'].rpartition('.')[2]}: " if "argument" in row and "callee" in row else ""
        return f"{text} ({who}expected {row['expected']}, got {row['actual']})"
    return text + (f". {row['help']}" if row.get("help") else "")


def either(names):
    return " or ".join([*names[:5], *["others"] * (len(names) > 5)])


class Declaration:
    """One top-level declaration of a file."""

    def __init__(self, file, node, public):
        inner = node.kids[0] if public else node
        self.name, self.public, self.kind = inner.kids[0].text, public, KINDS.get(inner.kind, "record")
        self.start, self.end, self.node = node.start, node.end, inner
        # The name isn't always on the first line.
        self.line, self.last = (file.position(offset)[0] for offset in (node.start, max(node.start, node.end - 1)))
        self.at = file.position(inner.kids[0].start)
        self.members = [kid.kids[0].text for kid in inner.kids if kid.kind in ("variant", "field_decl")]
        # Only functions have a body that isn't part of what others can see.
        self.body = inner.kids[-1] if self.kind == "function" else None
        claims = [kid for kid in inner.kids if kid.kind in (*changes.CLAUSES, "where")]
        self.contract = [changes.text(file.source, kid.start, kid.end) for kid in claims]
        effects = next((kid for kid in inner.kids if kid.kind == "effects"), None)
        self.effects = None if effects is None else [leaf.text for leaf in effects.kids]
        if self.kind == "function":
            before = [kid for kid in inner.kids[:-1] if kid not in claims]
            self.signature = changes.text(file.source, node.start, before[-1].end)
        else:
            self.signature = changes.text(file.source, node.start, claims[0].start if claims else node.end)


class Project:
    """The files below the root. Every question reads them again, and work is only kept for the exact same contents."""

    def __init__(self, root, std_root=None):
        self.root = os.path.realpath(root)
        if not root or not os.path.isdir(self.root):
            raise Problem("usage", f"--root needs a folder, and {root or 'an empty path'} is not one")
        # Also for the tools that this one starts.
        os.environ["SLOP_CONFINED"] = names.CONFINED = self.root
        os.environ["SLOPC"] = self.compiler = cover.compiler()
        self.std_root = std_root and os.path.realpath(std_root)
        self.std = cover.library(std_root)
        if not os.path.isfile(os.path.join(self.std, "core.slop")):
            raise Problem("usage", f"cannot find Slop's standard library in {self.std}. Check --std-root")
        # What the compiler said about each version of a file, and the answers about the current state of all files.
        self.trees, self.known, self.items, self.answers = {}, {}, {}, {}
        # The files in the project (False) and the library (True), those that can't be read and the links. An answer about any other file isn't kept.
        self.now, self.closed, self.links, self.info, self.state, self.other = None, None, None, None, None, False
        # The functions of the language, once somebody has asked.
        self.language = None
        # The files next to the project that its locks cover, by path, the manifests, and for those with a problem, where it is and what it says.
        self.beside, self.manifests, self.unlocked = {}, {}, {}
        # The folders of all locked packages, with the name and the manifest of each.
        self.held = []
        # A project can have its own std folder and use another library.
        self.library = self.std + os.sep if os.path.lexists(os.path.join(self.root, "std")) else "std/"

    def inside(self, path, kind="file"):
        """The real path of something below the root. Neither `..` nor a link can lead out."""
        entry = os.path.join(self.root, path)
        if os.name == "nt":
            try:
                if os.path.splitdrive(path)[0] and not os.path.isabs(path):
                    raise Problem("outside_root", f"{path} is not an absolute drive path")
                full = str(win_files.local(entry))
                if os.path.normcase(full) != os.path.normcase(self.root) and below(full, self.root) is None:
                    raise Problem("outside_root", f"{path} is outside the root")
                win_files.unlinked(full)
            except OSError:
                raise Problem("outside_root", f"{path} is not a local path in the project") from None
        real = os.path.realpath(entry)
        if real != self.root and below(real, self.root) is None:
            raise Problem("outside_root", f"{path} is outside the root")
        if kind == "file" and not os.path.isfile(real) or kind == "any" and not os.path.exists(real):
            raise Problem("not_found", f"there is no {'file' if kind == 'file' or path.endswith('.slop') else 'folder'} {path}")
        return real

    def slop(self, path, library=False):
        """A Slop file of the project, or of the library if a tool only reads it. The end of its path is enough if no other file ends like that."""
        if library and (real := os.path.normpath(os.path.join(self.root, path))) in self.beside:
            return real
        try:
            if library and path.startswith(self.library) and (os.path.isabs(path) or not os.path.lexists(os.path.join(self.root, path))):
                real = os.path.realpath(os.path.join(self.std, path[len(self.library):]))
                if not real.startswith(self.std + os.sep) or not os.path.isfile(real):
                    raise Problem("not_found", f"there is no file {path}")
            else:
                real = self.inside(path)
        except Problem as problem:
            found = self.ending(self.parts(path), library) if problem.code == "not_found" else []
            if len(found) > 1:
                raise Problem("ambiguous_file", f"{len(found)} files end with {path}:" + "".join(f"\n  {self.label(one)}" for one in found[:20])) from None
            if not found:
                raise
            real = found[0]
        if not real.endswith(".slop"):
            raise Problem("usage", f"{path} is not a Slop file")
        self.other |= not any(real in files for files in self.now.values())
        return real

    def parts(self, path):
        """The names in a path or in a dotted name of a file, without its ending."""
        parts = [part for part in re.split(r"[./:]", path.replace(os.sep, "/")) if part]
        return parts[:-1] if len(parts) > 1 and parts[-1] == "slop" else parts

    def ending(self, parts, library=True):
        """The files whose path ends with these names. The project comes before the library, and a whole path before the end of one."""
        for known in (False, True)[:1 + library]:
            spelled = {path: self.parts(self.label(path)) for path in sorted(self.now[known])}
            found = [path for path, names in spelled.items() if parts and names[-len(parts):] == parts]
            if found:
                return [path for path in found if spelled[path] == parts] or found
        return []

    def label(self, path):
        """The short name of a file, which every tool accepts too."""
        for folder, prefix in ((self.root, ""), (self.std, self.library)):
            if (rest := below(path, folder)) is not None:
                return prefix + rest
        if path in self.beside or path in self.manifests:
            return os.path.relpath(path, self.root)
        return "." if path == self.root else path

    def holder(self, path):
        """Why nothing here can change a file, if a manifest of the project locks it."""
        for folder, name, manifest in self.held:
            if below(path, folder) is not None:
                return f"{os.path.relpath(path, self.root)} is in the package {name}, and a change would break its lock in {os.path.relpath(manifest, self.root)}. Change the package yourself, then run slop pkg lock"
        return None

    def locks(self, digest):
        """Read the manifests, and the packages next to the project. Nothing outside of the root counts if its lock doesn't hold."""
        self.beside, self.manifests, self.unlocked, self.held = {}, {}, {}, []
        for folder in names.manifests(self.root):
            problems = []
            found = pkg.Locks(folder, self.std, problems.append)
            for path, data in found.files().items():
                if os.path.basename(path) == pkg.MANIFEST:
                    self.manifests[path] = data
                elif below(path, self.root) is None and not problems:
                    self.beside[path] = data
            self.held += [(package.folder, name, found.file if package.direct else os.path.join(package.owner.folder, pkg.MANIFEST)) for name, package in found.packages.items()]
            if problems:
                first = problems[0]
                self.unlocked[found.file] = os.path.relpath(first.file, self.root), str(first), first.data.count(b"\n", 0, first.start) + 1
        for path, data in (*sorted(self.manifests.items()), *sorted(self.beside.items()), *((path, repr(why).encode(errors="replace")) for path, why in sorted(self.unlocked.items()))):
            digest.update(b"%d %d " % (len(os.fsencode(path)), len(data)) + os.fsencode(path) + data)
        # Tools can read these, but like the library they never change them.
        self.now[True].update(self.beside)

    def short(self, data):
        """Use short names in an object too."""
        if isinstance(data, dict):
            return {key: self.label(value) if key in ("file", "root", "path") and isinstance(value, str) and os.path.isabs(value) else self.short(value) for key, value in data.items()}
        return [self.short(value) for value in data] if isinstance(data, list) else data

    def look(self):
        """Read every Slop file again. A time or a size can stay the same after a change, but not the contents."""
        digest, info, self.now, self.closed, self.links = hashlib.sha256(), os.stat(self.compiler), {}, {}, []
        info = info.st_mtime_ns, info.st_ctime_ns, info.st_size, info.st_ino
        for library in (False, True):
            self.now[library] = found = {}
            for path, source in sources(self.std if library else self.root, links=self.links):
                if isinstance(source, bytes):
                    found[path] = source
                else:
                    self.closed[path] = source.strerror or str(source)
                    source = b"?" + str(source).encode(errors="replace")
                digest.update(b"%d %d " % (len(os.fsencode(path)), len(source)) + os.fsencode(path) + source)
        self.locks(digest)
        # An import can lead through a link.
        digest.update(repr(self.links).encode(errors="replace"))
        if info != self.info or len(self.trees) > 4 * (len(self.now[False]) + len(self.now[True])) + 500:
            # Another compiler can read a file differently. And old versions of files add up.
            self.info = info
            for kept in (self.trees, self.known, self.items):
                kept.clear()
            self.language = None
        return digest.digest(), info

    def remember(self, work, *question):
        """The answer to a question about exactly these files."""
        key = json.dumps(question, sort_keys=True)
        for _ in range(3):
            state = self.look()
            if state != self.state or len(self.answers) > 100:
                self.state, self.answers = state, {}
            if key in self.answers:
                return self.answers[key]
            self.other = False
            found = work()
            if self.other:
                return found
            if self.look() == state:
                self.answers[key] = found
                return found
        # Something keeps changing the files, so this is about one of the versions.
        return found

    def program(self):
        return Program(self.compiler, self.root, self.std, trees=self.trees)

    def declarations(self, path, source):
        """What a file declares, or why it can't be read."""
        if source not in self.known:
            file = File(path, source)
            try:
                root = self.program().tree(source, path)[0]
                self.known[source] = [Declaration(file, node, node.kind == "public") for node in root.kids if node.kind != "use"]
            except Problem as problem:
                if not problem.module:
                    # The compiler itself failed, and it may work next time.
                    return str(problem)
                self.known[source] = broken(file, problem)
        return self.known[source]

    def parse(self, files):
        """Read what several files declare, a few at once."""
        waiting = [(path, source) for path, source in files if source not in self.known]
        if len(waiting) > 1:
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda file: self.declarations(*file), waiting))

    def meanings(self, name, chosen=None):
        """What a name can mean, as the files where it can be, the name of a declaration and the name of a part of that. No files stand for all files."""
        parts = [part for part in re.split(r"[./:]", name.replace(os.sep, "/")) if part]
        for last in (1, 2):
            files = self.ending(self.parts("/".join(parts[:-last])))
            if files and (chosen is None or chosen in files):
                yield [path for path in files if chosen in (None, path)], parts[-last], parts[-1] if last == 2 else None
        if 0 < len(parts) < 3:
            yield chosen and [chosen], parts[0], parts[1] if len(parts) == 2 else None

    def find(self, name, file=None):
        """Every declaration that a name can mean, each with the name that other tools know it by, and the files that have the name but can't be read.

        The name is NAME, or OWNER.NAME for a variant, field, parameter or local. The end of a file's path can come first, as in eval.slop.NAME."""
        chosen, unread, owners, found = self.slop(file, True) if file else None, [], [], {}
        meanings = list(self.meanings(name, chosen))
        for files, owner, part in meanings:
            # The regex starts with the name itself, so Python can jump to it.
            mention, member = (re.compile(rb"%s(?<!\w%s)(?!\w)" % (word, word)) for word in (re.escape((word or owner).encode(errors="replace")) for word in (owner, part)))
            for library in (False, True):
                here = [(path, source) for path, source in self.now[library].items() if (files is None or path in files) and mention.search(source)]
                self.parse(here)
                for path, source in here:
                    rows = self.declarations(path, source)
                    if isinstance(rows, str):
                        unread.append({"file": self.label(path), "message": rows})
                        continue
                    for row in rows:
                        if row.name == owner and (not part or part in row.members or row.body and member.search(source, row.start, row.end)):
                            found[path, row.start] = path, source, row, f"{owner}.{part}" if part else owner
                        elif row.name == owner:
                            owners.append(row)
                        elif not part and row.kind == "union" and owner in row.members:
                            found[path, row.start] = path, source, row, f"{row.name}.{owner}"
                if found and not files:
                    break
        unread += [{"file": self.label(path), "message": message} for path, message in self.closed.items() if chosen in (None, path)]
        if found:
            # What a build has put together from other files is their copy.
            return sorted(found.values(), key=lambda one: "build" in self.label(one[0]).split(os.sep)[:-1]), unread
        files, owner, _ = meanings[0] if meanings else (None, re.split(r"[./:]", name)[-1], None)
        if chosen and (wanted := next(self.meanings(name), None)) and wanted[0]:
            # The path before the name leads to other files.
            owner = wanted[1]
            owners = owners if chosen in wanted[0] else []
        for row in owners if files in (None, [chosen]) else ():
            raise Problem("unknown_name", f"{row.name} has no {name.rpartition('.')[2]}" + (f". It has {', '.join(row.members[:30])}" if row.members else ""))
        last = re.split(r"[./:]", name)[-1]
        if last == name and (why := self.built_in(name)):
            raise Problem("unknown_name", why, built_in=last)
        # Only a name that nothing declares is worth reading every file for.
        every = [(path, source) for library in (False, True) for path, source in self.now[library].items()]
        self.parse(every)
        near = {}
        for path, source in every:
            rows = self.declarations(path, source)
            for row in () if isinstance(rows, str) else rows:
                near.setdefault(row.name, []).append(self.label(path))
        where = "in " + " or ".join(map(self.label, files[:5] if files else [chosen])) if files or chosen else "in this project or the standard library" if meanings else "with a path like that"
        if last not in near and not files and (why := self.built_in(last)):
            raise Problem("unknown_name", why, built_in=last)
        like = difflib.get_close_matches(owner, sorted(near), 3, .75)
        there = next((one for one in (owner, last) if one in near), None)
        hint = f". {there} is in {receipt.listed(near[there], 6)}" if there else f". Did you mean {' or '.join(like)}?" if like else ""
        raise Problem("unknown_name", f"nothing {where} declares {owner}{hint}"
                      + "".join(f"\n  {row['file']} may declare it, but it can't be read: {row['message']}" for row in unread[:5]))

    def spelled(self, name, path):
        """How the other tools spell a name in a file, if the end of the file's path comes first."""
        if re.search(r"[./:]", name):
            with contextlib.suppress(Problem):
                names = {symbol for _, _, _, symbol in self.find(name, self.label(path))[0]}
                return names.pop() if len(names) == 1 else name
        return name

    def built_in(self, name):
        """Say that a name is part of the language, if it is. The compiler knows."""
        if not re.fullmatch(r"[A-Za-z_]\w*", name) or name == "main":
            return None
        program = self.program()
        program.modules = {next(iter(self.now[True])): None}
        try:
            why = "a built-in name" if name in ("Ok", "Err") else program.reserved(name)
            # A file can declare its own function or type with a built-in name.
            if not why and program.builtin(name):
                why = "a built-in name"
        except (ValueError, KeyError):
            # The compiler itself failed.
            return None
        if not why:
            return None
        return f"{name} is a keyword" if "keyword" in why else f"{built_in.signatures().get(name, name)} is built into the language, so no file declares it"


class Tools:
    """What each tool does. Each returns text for people and an object for programs."""

    def __init__(self, project):
        self.project, self.commands, self.work, self.lock, self.stopped = project, None, None, threading.Lock(), False
        # How this client asks for what the messages mention.
        self.hints = HINTS
        # The signatures and contracts that this session has shown, by file and name, and those in the current answer.
        self.seen, self.shown = {}, {}
        # The same for the source of declarations, which an edit can replace only if the agent knows it.
        self.given, self.giving = {}, {}
        # Whether an answer lists what's nearby with names only.
        self.brief = False
        # The new versions of files that an edit didn't save, by number.
        self.drafts, self.count, self.read_only = {}, 0, False

    # Running the other tools

    def begin(self):
        with self.lock:
            self.commands, self.work, self.stopped = cover.Commands(), None, False

    def stop(self):
        with self.lock:
            self.stopped = True
            for running in (self.commands, self.work):
                if running:
                    running.stop()

    def answer(self, tool, *arguments):
        """The object that a tool prints with --json. The tool can't read the client's messages or write into the answers."""
        library = ["--std-root", self.project.std_root] if self.project.std_root else []
        # A completion can have several compiler calls in flight when the editor cancels it.
        done = self.commands.run([*cover.PYTHON, str(cover.ROOT / "tools" / f"{tool}.py"), "--json", *library, *arguments], self.project.root, group=tool == "holes")
        if done.returncode < 0 or self.stopped:
            raise Problem("stopped", f"slop {tool} was stopped")
        try:
            return json.loads(done.stdout)
        except ValueError:
            pass
        row = mistake(done, f"slop {tool}")
        place = f"{self.project.label(row['file'])}:{row['line']}:{row['column']}: " if "line" in row else ""
        raise Problem(row["code"], place + row["message"], choices=row.get("choices", ()))

    def printed(self, report, result):
        """The text that a tool prints for people."""
        with contextlib.redirect_stdout(io.StringIO()) as out:
            report(result)
        return self.plain(out.getvalue().rstrip("\n"))

    def plain(self, text):
        std = self.project.std + os.sep
        text = text.replace(std, self.project.label(std + "x")[:-1])
        for old, new in self.hints:
            text = text.replace(old, new)
        return text

    # Reading

    def effects(self, path, source):
        """The effects that the compiler finds in one file, or why it can't tell."""
        module = self.project.program().find(path)
        text = source if module.has_main else source + b"\nfn main()->Unit = ()\n"
        command = [self.project.compiler, "--json", "--symbols", "--checked", "--no-verify", "--file", path, "--root", module.base or self.project.std,
                   "--std-root", self.project.std, "--overlay-stdin"]
        done = self.commands.run(command, input=text)
        if done.returncode < 0:
            raise Problem("stopped", "the compiler was stopped")
        if not done.returncode:
            return json.loads(done.stdout)["effects"], None
        try:
            row = mistake(done)
            return {}, (f"{self.project.label(os.path.realpath(row['file']))}:{row['line']}:{row['column']}: " if "line" in row else "") + detail(row, text)
        except Problem as problem:
            return {}, str(problem)

    def built_in(self):
        """The functions of the language as signatures with effects. The compiler only has to say so once."""
        project = self.project
        if project.language is None:
            found = built_in.effects(self.commands.run, project.compiler, next(iter(project.now[True])), project.std)
            known = {name: text + (f" !{{{','.join(found[name])}}}" if name in found else "") for name, text in built_in.signatures().items()}
            if not found:
                # The compiler failed, but it may work next time. So this answer isn't worth keeping either.
                project.other = True
                return known
            project.language = known
        return project.language

    def search(self, path, find, effects=False):
        """The declarations with some words in their name, signature or comment, and the same for the functions of the language."""
        project, typed = self.project, [word.lower() for word in re.findall(r"[^\W_]+", find)]
        if not typed:
            raise Problem("usage", "find needs a word")
        if len(typed) > WORDS or len(find) > WIDE:
            raise Problem("usage", f"find takes up to {WORDS} words and {WIDE} characters")

        def stem(word):
            return word[:-1] if len(word) > 3 and word.endswith("s") else word
        every = [stem(word) for word in typed]
        asked = {stem(word): word for word in typed if word not in SMALL} or dict(zip(every, typed))
        words = list(asked)

        def score(name, text, comment=""):
            """How many of the words are there, how many are in the name, and how well all of that fits."""
            parts, name, text, comment = [stem(part.lower()) for part in PART.findall(name)], name.lower(), text.lower(), comment.lower()
            points = [4 if word in parts else 3 if len(word) > 2 and word in name else 2 if word in text else int(word in comment) for word in words]
            hits, named = sum(map(bool, points)), sum(point > 2 for point in points)
            # The best name is exactly what somebody asked for. After that, a name with nothing else in it.
            return hits, named, sum(points) + 20 * (parts == every) + 10 * (parts == words) + 2 * (named > 0 and set(parts) <= set(words)) + 6 * (hits == len(words) > 1)
        chosen = None if path is None else project.slop(path, True) if path.endswith(".slop") else self.folder(path)
        chosen = None if chosen == project.root else chosen

        def inside(file):
            return chosen is None or file == chosen or below(file, chosen) is not None
        # std/core.slop has the code of some functions of the language. Nobody can import it.
        core, comments, known = os.path.join(project.std, "core.slop"), {}, built_in.signatures()
        found, unread = [], [(0, project.label(file), message) for file, message in project.closed.items() if inside(file)]
        for library in (False, True):
            # The project can contain the library.
            files = [(file, source, (project.label(file) + source.decode(errors="replace")).lower()) for file, source in sorted(project.now[library].items()) if not (library and file in project.now[False]) and inside(file)]
            files = [(file, source, sum(word in text for word in words)) for file, source, text in files]
            files = [row for row in files if row[2]]
            project.parse([row[:2] for row in files])
            for file, source, hits in files:
                rows, label = project.declarations(file, source), project.label(file)
                if isinstance(rows, str):
                    unread.append((hits, label, rows))
                    continue
                for row in rows:
                    comment = source[above(source, row.start):row.start].decode(errors="replace")
                    if file == core != chosen and row.name in known:
                        comments[row.name] = comment
                    # Nobody else can use what's private in the library.
                    elif row.public or not library:
                        found.append((score(row.name, "\n".join([row.signature, *row.contract]), label + comment), file, row))
        if chosen in (None, project.std):
            found += [(score(name, text, comments.get(name, "")), None, SimpleNamespace(name=name, line=0, signature=text, public=True)) for name, text in self.built_in().items()]
        most, best = (max((row[0][index] for row in found), default=0) for index in (0, 1))
        rows = [row for row in found if row[0][0] == most] if most else []
        if rows and all(row[0][1] < best for row in rows):
            # A chance match in a comment mustn't hide a good name.
            rows = [row for row in found if row[0][0] == most or row[0][1] == best]
        # Of two equal ones, something public is easier to use.
        rows.sort(key=lambda row: (-row[0][2], not row[2].public))
        limit = FOUND if most == len(words) else FOUND // 2
        more, entries, language, now = max(len(rows) - limit, 0), {}, [], project.now[False] | project.now[True]
        for _, file, row in rows[:limit]:
            if not file:
                language.append(row)
            elif file not in entries:
                entries[file] = {"file": project.label(file), "declarations": [row]}
            else:
                entries[file]["declarations"].append(row)
        pure = False
        for file, entry in entries.items():
            self.listed(entry, file, now[file], entry["declarations"], effects)
            pure = pure or not effects and any(row["kind"] == "function" and row["declared_effects"] is None for row in entry["declarations"])
        out = []
        if not rows:
            out = [f"Nothing {'here ' * bool(chosen)}has {either([word if len(word) <= 40 else word[:40] + '...' for word in asked.values()])} in its name, signature, comment or path."]
        elif most < len(words):
            out = ["Nothing has all of these words. These have some of them:"]
        elif any(row[0][0] < most for row in rows[:limit]):
            out = ["Not all of these have every word:"]
        # Files and the language are in the order of their best result.
        for file in dict.fromkeys(file for _, file, _ in rows[:limit]):
            if file:
                # This is about finding something. A long contract can wait until somebody looks at it.
                short = [{**row, "signature": row["signature"][:WIDE] + " ..." * (len(row["signature"]) > WIDE) + "  has a contract" * bool(row["contract"]), "contract": []} for row in sorted(entries[file]["declarations"], key=lambda row: row["line"])]
                out.append(self.outlined({**entries[file], "declarations": short}, 0))
            else:
                out += ["Built into the language", *("  " + row.signature for row in language)]
        out += [f"and {more} more. Add a word to see fewer."] * bool(more) + ["Only declared effects are shown. Pass effects to infer the others."] * pure
        # What can't be read may have more of the words than anything else, and then it's the best answer.
        unread.sort(key=lambda row: -row[0])
        first = bool(unread) and unread[0][0] > most
        unread = [(label, message.partition("\n")[0]) for hits, label, message in unread if hits == 0 or hits >= most]
        if unread:
            out.insert(0 if first and rows else len(out), f"Not searched: {', '.join(f'{label} ({why})' for label, why in unread[:3])}{f' and ' + changes.number(len(unread) - 3, 'more file') if len(unread) > 3 else ''}.")
        return ("\n".join(out), False), {"files": list(entries.values()), "built_in": [{"name": row.name, "signature": row.signature} for row in language], "words": list(asked.values()), "matched": most, "more": more,
                                         "unread": [{"file": label, "message": why} for label, why in unread]}

    def listed(self, entry, file, source, rows, effects):
        """Add what an outline says about some declarations of a file."""
        known, problem = {}, None
        if effects:
            try:
                known, problem = self.effects(file, source)
            except Problem as error:
                problem = self.said(error)
            entry["inferred"] = not problem
            if problem:
                entry["effects_unknown"] = problem
        entry["declarations"] = [{"name": row.name, "kind": row.kind, "public": row.public, "line": row.line, "end_line": row.last, "signature": row.signature,
                                  "declared_effects": row.effects, "effects": known.get(row.name), "contract": row.contract} for row in rows]

    def outline(self, path=None, effects=None, find=None):
        if find is not None:
            return self.search(path, find, effects)
        project, path = self.project, path or "."
        chosen = project.slop(path, True) if path.endswith(".slop") else self.folder(path)
        library = not (chosen + os.sep).startswith(project.root.rstrip(os.sep) + os.sep)
        inside = chosen.rstrip(os.sep) + os.sep
        files = [(file, source) for file, source in sorted(project.now[library].items()) if file == chosen or file.startswith(inside)]
        project.parse(files)
        found = [{"file": project.label(file), "problem": message} for file, message in project.closed.items() if file == chosen or file.startswith(inside)]
        for file, source in files:
            rows = project.declarations(file, source)
            entry = {"file": project.label(file), "revision": revision(source)}
            found.append(entry)
            if isinstance(rows, str):
                entry["problem"] = rows
                continue
            self.listed(entry, file, source, rows, effects or effects is None and file == chosen)
        if not found and path.endswith(".slop"):
            raise Problem("not_found", f"{path} is hidden, so only a tool that you give this path reads it")
        if not found:
            where = "this project" if chosen == project.root else path
            return (f"There are no Slop files in {where}.", False), {"files": found}
        # The whole project may not fit in an answer. Then show less of every file, not all of a few.
        left = "This is too long to show in full. {} Ask for one file or folder to see more.\n\n"
        pure = "Only declared effects are shown. Pass effects to infer the others.\n\n" * any(
            row["kind"] == "function" and row["declared_effects"] is None for entry in found if "inferred" not in entry for row in entry.get("declarations", ()))
        for level, note in enumerate((pure, left.format("Contracts and private functions are left out, and only declared effects are shown."), left.format("Only names are left."), left.format("Only files are left."))):
            text = note + "\n".join(self.outlined(entry, level, library) for entry in found)
            if len(text) <= OUTLINE:
                return (text, not level), {"files": found}
        folders = {}
        for entry in found:
            folders.setdefault(os.path.dirname(entry["file"]) or ".", []).append(len(entry.get("declarations", ())))
        text = "\n".join(f"{name}: {changes.number(len(counts), 'file')} with {changes.number(sum(counts), 'declaration')}" for name, counts in folders.items())
        return (left.format("Only folders are left.") + text, False), {"files": found}

    def folder(self, path):
        """A folder of the project or the library. The end of its path is enough if no other folder ends like that."""
        project = self.project
        path = path.replace(os.sep, "/")
        if (path + "/").startswith("std/") and not os.path.lexists(os.path.join(project.root, "std")):
            real = os.path.realpath(os.path.join(project.std, path[4:]))
            if (real + os.sep).startswith(project.std + os.sep) and os.path.isdir(real):
                return real
        try:
            real = project.inside(path, "any")
        except Problem as problem:
            wanted = [part for part in path.split("/") if part]
            above = {os.sep.join(parts[:end]) for file in project.now[False] for parts in [project.label(file).split(os.sep)[:-1]] for end in range(1, len(parts) + 1)
                     if wanted and parts[:end][-len(wanted):] == wanted}
            if problem.code != "not_found" or len(above) != 1:
                raise
            real = os.path.join(project.root, *above)
        if not os.path.isdir(real):
            raise Problem("usage", f"{path} is not a Slop file or a folder")
        return real

    def outlined(self, entry, level, library=False):
        rows, problem = entry.get("declarations", []), entry.get("problem", "")
        head = entry["file"] + (f" (revision {entry['revision']})" if "revision" in entry and not level else "") + (f": {problem.partition(chr(10))[0] if level else problem}" if problem else "")
        if level == 3:
            return head if "problem" in entry else f"{head}: {changes.number(len(rows), 'declaration')}"
        out = [head]
        if "effects_unknown" in entry:
            out.append(f"  The effects aren't known: {entry['effects_unknown']}")
        if level == 2:
            names = [row["name"] for row in rows if row["public"] or not library]
            return "\n".join([*out, *["  " + ", ".join(names)] * bool(names)])
        for row in rows:
            if level and not row["public"] and row["name"] != "main":
                continue
            more = "" if level or row["kind"] != "function" or row["declared_effects"] is not None or not entry.get("inferred") \
                else "  effects not known, because nothing here calls it" if row["effects"] is None else f"  can use {', '.join(row['effects'])}" * bool(row["effects"])
            out += [f"  {row['line']}: {row['signature']}{more}", *(f"      {clause}" for clause in row["contract"] if not level)]
        return "\n".join(out)

    def said(self, problem):
        """A problem with its place, for people. If something has several meanings, they're worth knowing too."""
        rows = [f"\n  {self.project.label(one['file'])}:{one['line']}:{one['column']} {one['kind']} {one['symbol']}" for one in problem.details.get("choices", ())]
        text = self.plain(explain(problem) if problem.module else str(problem)).replace(self.project.root.rstrip(os.sep) + os.sep, "")
        return text + "".join(rows[:30]) + f"\n  and {len(rows) - 30} more" * (len(rows) > 30)

    def focus(self, symbols, file=None, context=True, callers=False, suite=None, around=None):
        project, found, out, notes, unread, uses, language = self.project, [], [], [], {}, {}, {}
        near, begins = {}, {}

        def tried(name, unknown, work, *arguments):
            """Something about a declaration. If that fails, its source is worth showing anyway."""
            try:
                return work(*arguments)
            except Problem as error:
                if error.code == "stopped":
                    raise
                notes.append({"symbol": name, "message": f"{unknown}. {self.said(error)}"})
                return None
        chosen = []
        for name in dict.fromkeys(symbols):
            try:
                choices, unparsed = project.find(name, file)
            except Problem as error:
                if error.code != "unknown_name":
                    raise
                known = error.details.get("built_in")
                if known in self.built_in():
                    language[known] = self.built_in()[known]
                else:
                    notes.append({"symbol": name, "message": str(error)})
                continue
            unread.update({row["file"]: row["message"] for row in unparsed})
            chosen.append(choices[:8])
            if len(choices) > 8:
                others = receipt.listed(list(dict.fromkeys(project.label(path) for path, *_ in choices[8:])), 10)
                notes.append({"symbol": name, "message": f"{changes.number(len(choices) - 8, 'more declaration')} {'has' if len(choices) == 9 else 'have'} this name, in {others}. Pass file to choose one"})
        # The tests run once, whatever the number of names.
        functions = {path for choices in chosen for path, _, row, _ in choices if row.body}
        report = tried("suite", "nobody knows what the tests reach", self.tested, suite, functions) if suite and functions else None
        for choices in chosen:
            for path, source, row, _ in choices:
                # Comments above it and at its end are a part of it.
                first, last = above(source, row.start), ending(source, row.end)
                line = File(path, source).position(first)[0]
                entry = {"name": row.name, "kind": row.kind, "file": project.label(path), "line": line, "end_line": row.last, "revision": revision(source), "signature": row.signature, "contract": row.contract,
                         "source": source[first:last].decode(errors="replace")}
                if any((entry["file"], row.name, line) == (one["file"], one["name"], one["line"]) for one in found):
                    continue
                same = next((one for one in found if (row.name, entry["source"]) == (one["name"], one["source"])), None)
                found.append(entry)
                core = path == os.path.join(project.std, "core.slop") and row.name in built_in.signatures()
                notes += [{"symbol": row.name, "message": "built into the language, so it needs no import" + ", and no tool lists what uses it" * callers}] * core
                place = f"{entry['file']}:{line}-{row.last} (revision {entry['revision']})"
                # The same text can still call other functions, and other code can use it.
                part = self.part(source, first, row, around) if around and not same else None
                if part or same and same.get("part"):
                    entry["part"] = True
                out.append(f"{place} is a copy of {same['file']}:{same['line']}." if same else f"{place}, in part\n{part}" if part else f"{place}\n{entry['source']}")
                if context:
                    if (used := tried(row.name, "nobody knows what it uses", self.used, path, row)) is not None:
                        entry["context"] = used
                        uses.update({(one["file"], one["name"]): one for one in used})
                    entry["imports"], lines, entry["nearby"], every, at = self.around(path, source, row)
                    known, *_, places = begins.setdefault(entry["file"], ([], lines, every, []))
                    known += [one for one in entry["imports"] if one not in known]
                    places.append(at)
                    near.update({(entry["file"], one["name"]): {"file": entry["file"], **one} for one in entry["nearby"]})
                if callers and not core and (result := tried(row.name, "nobody knows what uses it", self.references, path, row.at, row.name, True)):
                    entry["callers"] = result["callers"]
                    closed = self.skipped(result)
                    unread.update(closed)
                    told = refs.lines(SimpleNamespace(callers=True), result)[1:-1] if result["callers"] else []
                    out += ["Used by:", *("  " + self.plain(one) for one in told)] if told else ["Nothing that could be read uses it." if closed else "Nothing uses it."]
                    if closed:
                        # A use in one of these would be easy to miss if only a note at the end told about it.
                        first = [f"{name} ({why.strip()})" for name, why in list(closed.items())[:3]]
                        more = f" and {changes.number(len(closed) - 3, 'more file')}" if len(closed) > 3 else ""
                        out.append(f"Not searched: {', '.join(first)}{more}.")
                if report and row.kind == "function":
                    entry["untested"], told = self.untested(report, path, row)
                    out += told
                out.append("")
        if not found and not language:
            raise Problem("unknown_name", "\n".join(row["message"] for row in notes))
        if language:
            out += ["Built into the language:", *("  " + text for text in language.values()), ""]
            notes += [{"symbol": ", ".join(language), "message": "built into the language, and no tool lists what uses that"}] * callers
        if report:
            failed = [test["name"] for test in report["tests"] if test["status"] != "passed"]
            notes += [{"file": suite, "message": f"these tests don't pass, so they may reach more: {receipt.listed(failed, 10)}"}] * bool(failed)
            notes += [{"file": suite, "message": f"nobody knows what {receipt.listed(tests, 10)} would reach. {why}"} for why, tests in report["broken"].items()]
        notes += [{"file": name, "message": f"not searched. {message}"} for name, message in unread.items()]
        notes = [row for index, row in enumerate(notes) if row not in notes[:index]]
        whole = {(one["file"], one["name"]): one for one in found}
        parts = "\n".join(out), {key: one for key, one in uses.items() if key not in whole}, whole, [self.plain(f"{row.get('symbol') or row.get('file')}: {row['message']}") for row in notes], \
            {key: one for key, one in near.items() if key not in whole}, begins
        return parts, {"symbols": found, "built_in": [{"name": name, "signature": text} for name, text in language.items()], "notes": notes}

    def part(self, source, first, row, word):
        """The lines of a long function around each place with a word, and its signature. None if all of it is worth showing."""
        lines = source[first:row.end].decode(errors="replace").split("\n")
        if len(lines) <= LONG or not row.body:
            return None
        head = source.count(b"\n", first, row.body.start) + 1
        # The body can start on the last line of the signature.
        begin = source[row.body.start:row.end].decode(errors="replace").partition("\n")[0]
        found = [number for number, line in enumerate([begin, *lines[head:]], head - 1) if word.lower() in line.lower()]
        kept = sorted({*range(head), len(lines) - 1, *(near for number in found for near in range(max(number - AROUND, 0), min(number + AROUND + 1, len(lines))))})
        if len(kept) > .8 * len(lines):
            return None
        out, last = [], -1
        for number in kept:
            # A gap of one line isn't worth a line that says so.
            out += lines[last + 1:number] if number - last == 2 else [f"... {number - last - 1} lines ..."] * (number > last + 1)
            out.append(lines[number])
            last = number
        return "\n".join(out + [f"No line of the body has {word}."] * (not found))

    def around(self, path, source, row):
        """What helps with an edit of a declaration: the use lines that it needs or else the last one, all use lines, the declarations right above and below, all that code in this file or, for the library, elsewhere can use, and where among them the declaration is."""
        root, nodes = self.project.program().tree(source, path)[0], []
        words = set(re.findall(r"\w+", source[row.start:row.end].decode(errors="replace")))
        for node in root.kids:
            nodes += [node] * (node.kind == "use")
        lines = [source[node.start:node.end].decode(errors="replace") for node in nodes]
        needed = [(line, [leaf.text for leaf in node.kids[1:]]) for line, node in zip(lines, nodes)]
        imports = [line if len(line) <= WIDE else f"{line.partition('{')[0]}{{{','.join(name for name in names if name in words)} ...}} is cut here, because it has {len(names)} names. Read it in the file before you change it"
                   for line, names in [row for row in needed if words & set(row[1])] or needed[-1:]]
        rows, library = self.project.declarations(path, source), path in self.project.now[True] and path not in self.project.now[False]
        every = [one for one in rows if one is row or one.public or not library]
        above, below = [one for one in rows if one.start < row.start and one.name != "main"], [one for one in rows if one.start > row.start and one.name != "main"]
        first = max(ABOVE, ABOVE + BELOW - len(below))
        near = above[-first:] + below[:ABOVE + BELOW - min(first, len(above))]
        return imports, lines, [{"name": one.name, "line": one.line, "signature": one.signature, "contract": one.contract} for one in near], every, every.index(row)

    def focused(self, parts, again=False):
        """The text of an answer about some names. What the agent has seen isn't worth paying for again."""
        out, uses, whole, notes, near, begins = parts
        self.shown = {key: self.words(one) for key, one in [*whole.items(), *uses.items()]}
        old = [] if again else [one for key, one in uses.items() if self.seen.get(key) == self.words(one)]
        files, lines = {}, [out]
        for one in uses.values():
            if one not in old:
                files.setdefault(one["file"], []).append(one)
        if files:
            lines.append("What this uses:" if len(whole) == 1 else "What these use:")

        def told(rows):
            return [line for row in sorted(rows, key=lambda row: row["line"]) for line in (f"  {row['line']}: {row['signature']}", *("      " + clause for clause in row["contract"]))]
        for file, rows in files.items():
            lines += [file, *told(rows)]
        if old:
            names = [one["name"] for one in old]
            lines.append(f"Also uses {', '.join(one['name'] if names.count(one['name']) == 1 else one['name'] + ' (' + one['file'] + ')' for one in old)}, with signatures as shown before.")
        for file, (imports, written, every, places) in begins.items():
            # Each of the names is as close as possible to something that this answer is about.
            closest = [every[index] for index in sorted(sorted(range(len(every)), key=lambda index: min(abs(index - at) for at in places))[:NAMES]) if every[index].name != "main"]
            every = {one.name for one in every} - {"main"}
            other = [{"name": one.name, "line": one.line, "signature": one.signature, "contract": one.contract} for one in closest if (file, one.name) not in self.shown] if self.brief else []
            closest = {one.name for one in closest}
            # Whoever has seen a signature has to know that it's different now.
            changed = [] if again else [one for one in other if self.seen.get((file, one["name"]), "name") not in ("name", self.words(one))]
            rows = changed if self.brief else [one for place, one in near.items() if one["file"] == file and place not in uses]
            names = [one["name"] for one in other if again or (file, one["name"]) not in self.seen]
            # An import is shown in full, so that an edit can copy it. If it's cut, nobody can tell later whether it's still there.
            fresh, new = [one for one in imports if again or (file, one) not in self.seen or self.seen[file, one] == "gone"], [one for one in rows if again or self.seen.get((file, one["name"])) != self.words(one)]
            gone = [one for (place, one), what in self.seen.items() if place == file and what == "use" and one not in written]
            self.shown.update({(file, one): "use" if one in written else "cut" for one in fresh} | {(file, one): "gone" for one in gone} | {(file, one["name"]): self.words(one) for one in new} | {(file, one): "name" for one in names})
            known, left = len(imports) - len(fresh) + len(rows) - len(new), len(every - {name for place, name in [*whole, *uses, *near] if place == file})
            if fresh or new or gone:
                lines += [f"Also in {file}:", *("  " + line for one in fresh for line in one.split("\n")), *[f"  and {changes.number(len(written) - len(imports), 'more use line')}"] * bool(fresh and len(written) > len(imports)),
                          *[f"  This line was shown before, but it's gone or different now: {' '.join(one.split())}" for one in gone], *told(new), *[f"  and {known} as shown before"] * bool(known and not self.brief),
                          *[self.plain(f"  and {left} more, which slop_outline shows")] * bool(new and left and not self.brief)]
            if names:
                rest = len(every) - len(closest)
                lines += [f"Also in {file}:"] * (not (fresh or new or gone)) + [f"  {', '.join(names)}{f' and {rest} more' * bool(rest)}"]
            elif known and not (fresh or new or gone or self.brief):
                lines.append(f"Also in {file}: nothing new.")
        return "\n\n".join(part for part in ("\n".join(lines).rstrip("\n"), "\n".join(notes)) if part)

    def words(self, one):
        """A short name for the signature and contract of a declaration."""
        return revision("\n".join([one["signature"], *one["contract"]]).encode(errors="replace"))

    def complete(self, rows):
        """The types whose signature is all there is, among some declarations. Whoever has seen that can replace them."""
        files, found = {}, {}
        for file, name in rows:
            files.setdefault(file, set()).add(name)
        for file, chosen in files.items():
            path = os.path.join(self.project.root, file)
            source = self.project.now[False].get(path)
            code = self.code(path, source)
            for row in code.rows:
                text = source[row.start:row.end]
                if row.name in chosen and row.kind != "function" and b"//" not in text and self.given.get((file, row.name)) != sealed(code.shown(row)):
                    found[file, row.name] = sealed(text)
        return found

    def skipped(self, result):
        """The files that weren't searched, and why. The reason can already start with the name of the file."""
        rows = [(self.project.label(row["file"]), self.plain(row["message"])) for row in result["skipped"]]
        return {name: message.removeprefix(name + ":") for name, message in rows}

    def used(self, path, row):
        """The types and functions that a declaration names, in the order they appear."""
        program = self.project.program()
        module = program.find(path)
        program.reference = row.name.encode()
        program.resolve()
        found = {}
        for leaf, item in zip(module.names, module.table):
            if row.start <= leaf.start < row.end and isinstance(item, Binding):
                item = item.owner if item.kind == "variant" else item
                if item.kind in TOP and (item.name != row.name or item.module is not module):
                    found[item.key] = item
        rows = []
        for item in found.values():
            known = next(one for one in self.project.declarations(item.module.path, item.module.source) if one.name == item.name)
            rows.append({"name": item.name, "file": self.project.label(item.module.path), "line": known.line, "signature": known.signature, "contract": known.contract})
        return rows

    def tested(self, path, files):
        """What the tests of a suite reach, if their programs use some files. The imports of the programs can start in several folders."""
        suite, groups, found = self.suite(path), {}, {"branches": {}, "tests": [], "files": set(), "broken": {}}
        for name, file in self.programs(path):
            program = self.project.program()
            try:
                base = program.find(file).base or self.project.root
            except Problem as problem:
                found["broken"].setdefault(self.said(problem), []).append(name)
                continue
            if files & set(program.modules):
                groups.setdefault(base, []).append(name)
                found["files"].update(program.modules)
        for base, names in groups.items():
            # A library function is only worth measuring if somebody asks for one.
            report = self.answer("cover", "--root", base, "--suite", suite, *["--std"] * bool(files & (self.project.now[True].keys() - self.project.beside.keys())), "--", *names)
            found["tests"] += report["tests"]
            for one in report["branches"]:
                known = found["branches"].setdefault((one["file"], one["start"], one["end"], one["kind"], one["branch"]), one)
                known["covered"] = known["covered"] or one["covered"]
        return {**found, "branches": list(found["branches"].values())}

    def untested(self, report, path, row):
        """The branches of a function that no test reaches, as objects and as text."""
        here = [one for one in report["branches"] if one["file"] == path and row.start <= one["start"] < row.end]
        rows = [{key: one[key] for key in ("line", "column", "text", "branch", "covered")} for one in here if not one["covered"]]
        if not here:
            # A test that can't be measured may use it too, and the notes name that test.
            return None, ["Coverage doesn't count this. No call in a program of the suite leads here." if path in report["files"]
                          else f"No {'other ' * bool(report['broken'])}program of the suite uses this file."]
        ways, unknown = {way: "never " + ran for way, ran in cover.RAN.items()}, "can't be measured"
        told = [f"  {one['line']}:{one['column']} {one['text']} ({unknown if one['covered'] is None else ways[one['branch']]})" for one in rows]
        return rows, ["No test reaches:", *told] if told else ["The tests reach all of its branches."]

    def programs(self, path):
        """The tests of a suite and their programs, which have to be part of this project."""
        found = []
        for number, line in enumerate(names.read(self.project.inside(path)).split(b"\n"), 1):
            row = line.split(b"\t")
            if len(row) > 1 and not line.startswith(b"#"):
                try:
                    real = self.project.inside(os.fsdecode(cover.ESCAPE.sub(cover.unescape, row[1])))
                except Problem as problem:
                    raise Problem(problem.code, f"{path}:{number}: {problem}") from None
                found.append((os.fsdecode(row[0]), real))
        return found

    def suite(self, path):
        """A test suite can only run programs of this project."""
        self.programs(path)
        return os.path.relpath(self.project.inside(path), self.project.root)

    def references(self, path, at, name, callers):
        """The uses of a name. The line alone isn't enough if a parameter or a field on it has the same name."""
        return refs.refs(SimpleNamespace(place=path if at is None else f"{path}:{at[0]}:{at[1]}" if isinstance(at, tuple) else f"{path}:{at}", symbol=name, callers=callers, root=None, std_root=self.project.std_root,
                                         json=True, trees=self.project.trees))

    def refs(self, symbol, file=None, line=None, callers=False):
        if line and not file:
            raise Problem("usage", "a line needs a file")
        path = self.project.slop(file, True) if file else None
        if path:
            symbol = self.project.spelled(symbol, path)
        else:
            path, found, symbol = self.only(symbol)
            line = found.at if found.name == symbol else None
        result = self.references(path, line, symbol, callers)
        text = "\n".join(refs.lines(SimpleNamespace(callers=callers), result)) + "".join(
            f"\n{name}: not searched. {message}" for name, message in self.skipped(result).items())
        return self.plain(text), result

    def only(self, symbol):
        """The one declaration that a name means, with its file and the name that the other tools know it by."""
        choices = self.project.find(symbol)[0]
        if len(choices) > 1:
            raise Problem("ambiguous_symbol", f"{symbol} has {len(choices)} declarations. Pass file, and line if you need it:" + "".join(
                f"\n  {self.project.label(path)}:{row.line} {row.signature}" for path, _, row, _ in choices[:20]))
        path, _, row, name = choices[0]
        return path, row, name

    # Changing

    def holes(self, file, all=False):
        result = self.answer("holes", *(["--all"] if all else []), "--", self.project.slop(file))
        return self.printed(holes.report, result), result

    def rename(self, symbol, new_name, file=None, line=None, column=None, dry_run=False, revision=None):
        only = dry_run or self.read_only
        if (line or column) and not (line and column and file):
            raise Problem("usage", "a position needs file, line and column")
        if file:
            path = self.project.slop(file)
            symbol = self.project.spelled(symbol, path)
        else:
            path, _, symbol = self.only(symbol)
            if below(path, self.project.root) is None:
                raise Problem("not_editable", self.project.holder(path)) if path in self.project.beside else Problem("outside_root", f"{symbol} is part of the standard library, which isn't in this project")
        before = self.files()
        try:
            result = self.answer("rename", "--file", path, *([f"--at={line}:{column}"] if line else []), *(["--preview"] if only else []),
                                 *([f"--against={revision}"] if revision else []), "--", symbol, new_name)
        except Problem as problem:
            if problem.code == "stopped" and not only:
                self.project.look()
                now = self.files()
                if changed := sorted(path for path in before if now.get(path) != before[path]):
                    raise Problem("stopped", f"{problem}, but these files have changed: {receipt.listed(changed, 10)}") from None
            raise
        places, left = {}, {}
        for rows, found in ((result["edits"], places), (result["mentions"], left)):
            for row in rows:
                found.setdefault(self.project.label(row["file"]), []).append(row["line"])

        def lines(name, rows):
            rows = list(dict.fromkeys(rows))
            return f"{name}: line{'s' * (len(rows) > 1)} {', '.join(map(str, rows))}"
        out = [f"{'Would rename' if only else 'Renamed'} {result['kind']} {symbol} to {new_name} in {changes.number(len(result['edits']), 'place')}, and everything still compiles."
               + (" Nothing is saved, because slop mcp runs with --read-only." if self.read_only else " Nothing is saved." * only)]
        out += ["  " + lines(name, rows) for name, rows in places.items()]
        out += [f"Still says {symbol.rpartition('.')[2]} in a comment or string: {lines(name, rows)}" for name, rows in left.items()]
        out += [f"{name}: skipped. {message}" for name, message in self.skipped(result).items()]
        if not only:
            self.project.look()
            now = self.files()
            for name in places:
                # Somebody else can have changed the file too.
                source = before[name][1] if name in before else b""
                text, known = applied(source, [(row["start"], row["end"], new_name.encode(), None) for row in result["edits"] if self.project.label(row["file"]) == name], name, self.ranges(name, source))
                if name in now and now[name][1] == text:
                    self.follow(name, text, known)
        return self.plain("\n".join(out)), result

    def files(self):
        """The Slop files and links below the root, like slop changes reads them from Git."""
        root = self.project.root
        # A library in the project has its own old and new version too, wherever it is.
        known = {**self.project.now[False], **{path: source for path, source in self.project.now[True].items() if below(path, root)}}
        found = {os.path.relpath(path, root): ("file", source) for path, source in known.items()}
        found.update((os.path.relpath(path, root), ("file", data)) for path, data in (*self.project.manifests.items(), *self.project.beside.items()))
        for path, _ in self.project.links:
            real = os.path.realpath(path)
            if (real + os.sep).startswith(root.rstrip(os.sep) + os.sep) and path.startswith(root):
                found[os.path.relpath(path, root)] = "link", os.fsencode(os.path.relpath(real, os.path.dirname(path)))
        return found

    def edit(self, edits=(), draft=None, dry_run=False, prove=False, fmt=False):
        """Change files if every program that uses them still compiles. Otherwise, keep the new versions as a draft."""
        if not edits and draft is None:
            raise Problem("usage", "this needs edits")
        if draft is not None and draft not in self.drafts:
            raise Problem("no_draft", f"there's no draft {draft}. " + (f"The last one is {max(self.drafts)}" if self.drafts else "An edit only leaves one if it isn't saved"))
        old = self.drafts.get(draft) or SimpleNamespace(files={}, unread=[])
        # Two agents can share this server, so each draft has a number of its own.
        self.count += 1
        number, dry = self.count, "read_only" if self.read_only else "dry_run" if dry_run else None
        for _ in range(3):
            state, before = self.project.look(), self.files()
            made = self.proposed(edits, before, old, draft)
            if made.failed:
                raise self.failure(made, len(edits), number)
            if fmt and made.files:
                self.formatted(made, number)
            found = self.judged(before, made, dry, prove, number)
            # Any other file can matter to the compiler too.
            if not found.save or self.project.look() == state:
                break
        else:
            raise Problem("stale_context", "nothing is saved, because other files keep changing while the compiler checks this. Try again")
        if found.save:
            try:
                self.save(made.files)
            except Problem as problem:
                if problem.code == "not_editable":
                    self.keep(number, made)
                    raise Problem(problem.code, f"{problem}\nOnce that works, pass draft {number} and no edits.", draft=number) from None
                raise
            self.drafts.pop(draft, None)
            for path, one in made.files.items():
                self.follow(path, one.new, one.known)
        elif made.files:
            self.keep(number, made)
        if fmt:
            found.data["formatted"] = True
            if found.save:
                found.text = found.text.replace("It compiles", "Formatted and compiles", 1) if "It compiles" in found.text else found.text + " Formatted with slop fmt."
        return found.text, found.data

    def formatted(self, made, number):
        """Format every proposed file in memory with `slop fmt` before verification or saving."""
        for path, one in list(made.files.items()):
            with self.lock:
                if self.stopped:
                    raise Problem("stopped", "stopped")
            try:
                after = slop_fmt.layout(one.new, path)
            except slop_fmt.Stopped as error:
                raise Problem("format_failed", f"nothing is saved. {error}") from None
            except Failed as error:
                self.keep(number, made)
                raise Problem("format_failed", f"nothing is saved, because formatting failed: {error}\nTo fix this, pass draft {number} and only what has to change in it.", draft=number) from None
            if len(after) > names.LARGEST:
                raise Problem("usage", f"{path} would have {len(after) / (1 << 20):.1f} MiB, and these tools leave out files over {names.LARGEST >> 20} MiB")
            if after == one.new:
                continue
            pre_code = self.code(path, one.new)
            known_names = {row.name for row in pre_code.rows if covered(one.new, pre_code.first(row), pre_code.last(row), one.known)} | one.sent
            post_code = self.code(path, after)
            one.known = [(post_code.first(row), post_code.last(row)) for row in post_code.rows if row.name in known_names]
            one.new = after
            if one.old == one.new:
                del made.files[path]
        made.unread = [row for row in made.unread if row["file"] in made.files]

    def keep(self, number, made):
        self.drafts[number] = made
        while len(self.drafts) > DRAFTS:
            del self.drafts[min(self.drafts)]

    def failure(self, made, count, number):
        """Why some edits don't work. The others wait in a draft, so nobody has to send them again."""
        rows = {}
        for index, problem in sorted(made.failed.items()):
            rows.setdefault(str(problem), []).append(f"edits[{index}]")
        first, left = made.failed[min(made.failed)], count - len(made.failed)
        text = next(iter(rows)) if count == 1 else "\n".join(f"{' and '.join(names)}: {message}" for message, names in rows.items())
        if not left or not made.files:
            return Problem(first.code, text)
        self.keep(number, made)
        return Problem(first.code, f"{text}\nNothing is saved. The other {'edit is' if left == 1 else f'{left} edits are'} in draft {number}. Pass that draft and only {'this one' if len(made.failed) == 1 else 'these'} again.", draft=number)

    def parsed(self, name, source):
        rows = self.project.declarations(name, source)
        if isinstance(rows, str):
            raise Problem("does_not_compile", f"{name} can't be read. {rows}\n" + (
                "It has to be whole declarations, such as fn one()->usize = 1" if name == "code" else "To repair it, pass old_text and new_text, but no symbol"))
        return Code(source, rows, self.project.program().tree(source, name)[0])

    def proposed(self, edits, before, draft, number=None):
        """The new version of each file that some edits change, what they would overwrite unseen, and the edits that don't work."""
        project, files, unread, failed, plan, uses = self.project, dict(draft.files), list(draft.unread), {}, {}, False
        for path, one in files.items():
            full = os.path.join(project.root, path)
            if (before[path][1] if path in before else None) != one.old or os.path.realpath(full) != full or one.old is None and os.path.lexists(full):
                raise Problem("stale_context", f"{path} has changed since draft {number}. Look at it again, and send your edits without that draft")
            # An edit can be about something that's only in the draft.
            project.now[full in project.now[True]][full] = one.new
        for index, edit in enumerate(edits):
            try:
                if {"code", "old_text", "new_text"} & set(edit) not in ({"code"}, {"old_text", "new_text"}):
                    raise Problem("usage", "each edit needs either code, or old_text and new_text. To delete a declaration, pass its symbol and empty code")
                code = edit.get("code", "").strip() and self.parsed("code", edit["code"].encode())
                if "code" in edit and not code and not edit.get("symbol"):
                    raise Problem("usage", "code is empty. To delete a declaration, pass its symbol")
                uses = uses or bool(code and code.uses)
                path = self.place(edit, {row.name for row in code.rows} if code else set(), before, files)
                if why := project.holder(os.path.join(project.root, path)):
                    raise Problem("not_editable", why)
                for other in files.keys() | plan.keys():
                    if os.name == "nt" and path != other and os.path.normcase(path) == os.path.normcase(other):
                        raise Problem("usage", f"{path} and {other} refer to the same file")
                    if path.startswith(other + os.sep) or other.startswith(path + os.sep):
                        raise Problem("usage", f"{path} and {other} can't both be files")
                plan.setdefault(path, []).append((index, {**edit, "symbol": spell(edit["symbol"])[-1]} if edit.get("symbol") else edit))
            except Problem as problem:
                failed[index] = problem
        for path, rows in plan.items():
            one = files.get(path) or SimpleNamespace(old=before[path][1] if path in before else None, new=None, became={}, sent=set())
            now, known = (one.new, one.known) if path in files else (one.old, self.ranges(path, one.old))
            found = None
            while rows and not found:
                try:
                    found = self.fresh(rows[0][1]["code"]) if now is None and len(rows) == 1 else edited(path, now or b"", [edit for _, edit in rows], self.parsed, known, f"draft {number} of {path}" if path in files else path)
                    if len(found.new) > names.LARGEST:
                        raise Problem("usage", f"{path} would have {len(found.new) / (1 << 20):.1f} MiB, and these tools leave out files over {names.LARGEST >> 20} MiB")
                except Problem as problem:
                    wrong, found = problem.details.get("edits") or range(len(rows)), None
                    failed.update({rows[at][0]: problem for at in wrong})
                    rows = [row for at, row in enumerate(rows) if at not in wrong]
            if not found:
                continue
            became, code = dict(one.became), None
            for name, start, end, new in found.gone:
                became[next((first for first, last in became.items() if last == name), name)] = new
                if not covered(now, start, end, known):
                    if code is None:
                        code, file = self.code(path, now), File(path, now)
                        by_name = {row.name: row for row in code.rows}
                    row = by_name[name]
                    unread.append({"symbol": name, "file": path, "line": file.position(code.first(row))[0], "end_line": row.last, "source": code.shown(row)})
            files[path] = SimpleNamespace(old=one.old, new=found.new, known=found.known, became=became, sent=one.sent | set(found.sent))
        files = {path: one for path, one in files.items() if one.old != one.new}
        # A copy in an unrelated declaration or comment doesn't mean that this version has been seen.
        unread = [row for row in unread if row["file"] in files and self.given.get((row["file"], row["symbol"])) != sealed(row["source"])]
        return SimpleNamespace(files=files, unread=unread, failed=failed, uses=uses)

    def fresh(self, code):
        """A new file, exactly as the agent wrote it."""
        new = code.replace("\r\n", "\n").strip("\n").encode() + b"\n"
        return SimpleNamespace(new=new, known=[(0, len(new))], sent=[row.name for row in self.parsed("code", new).rows], gone=[])

    def declaring(self, name):
        """The files of the project that declare a name, with the declaration. If there are none, also why."""
        last = spell(name)[-1]
        try:
            rows = self.project.find(name)[0]
        except Problem as problem:
            if problem.code != "unknown_name":
                raise
            return {}, str(problem)
        found = {rest: row for path, _, row, _ in rows if (rest := below(path, self.project.root)) and row.name == last}
        path, _, row, _ = rows[0]
        if not found and path in self.project.beside:
            return found, self.project.holder(path)
        return found, None if found else f"{last} is only a part of {row.name}. Pass symbol {row.name}" if row.name != last else f"{last} is in the standard library ({self.project.label(path)}), which slop_edit doesn't change"

    def place(self, edit, names, before, made):
        """The file that an edit is about, as a path from the root. Its code can declare some names."""
        project, symbol = self.project, edit.get("symbol")
        old = edit.get("old_text", "").replace("\r\n", "\n").encode()

        def text(path, row=None):
            source = made[path].new if path in made else before[path][1]
            return (Code(source).shown(row) if row else source).replace(b"\r\n", b"\n")
        if "file" not in edit:
            asked, why = [symbol] if symbol else sorted(names), None
            if asked:
                found = {}
                for name in asked:
                    rows, reason = self.declaring(name)
                    found.update(rows)
                    why = why or reason
            else:
                paths = {path for path, (kind, _) in before.items() if kind == "file"} | made.keys()
                found = {path: None for path in sorted(paths) if old and old in text(path)}
            for chosen in ({path for path, row in found.items() if old and old in text(path, row)}, found.keys() & made.keys()):
                if len(chosen) == 1 and len(found) > 1:
                    return chosen.pop()
            if len(found) == 1:
                return next(iter(found))
            if found:
                raise Problem("ambiguous_symbol", f"{len(found)} files {'declare ' + either(asked) if asked else 'have this old_text'}. Pass file:" + "".join(f"\n  {path}" + (f":{row.line} {row.signature}" if row else "") for path, row in list(found.items())[:20]))
            if symbol:
                raise Problem("unknown_name", why)
            if old or not asked:
                raise Problem("no_match" if old else "usage", "no file of this project has this old_text" if old else "pass the file of this edit")
            raise Problem("usage", f"nothing in this project declares {either(asked)}. Pass file to say where it goes" + "".join("\n" + line for line in (why or "").split("\n")[1:]))
        name = edit["file"]
        if why := project.holder(os.path.normpath(os.path.join(project.root, name))):
            raise Problem("not_editable", why)
        path = os.path.relpath(project.inside(name, None), project.root)
        if path not in made and before.get(path, ("",))[0] != "file":
            path = self.new(edit, name, path, names, before, made)
        if symbol and len(parts := spell(symbol)) > 1:
            above = project.parts("/".join(parts[:-1]))
            if project.parts(path)[-len(above):] != above:
                raise Problem("unknown_name", f"{symbol} isn't a declaration of {path}. A symbol here has to be a whole function or type")
        return path

    def new(self, edit, name, path, names, before, made):
        """Where a path leads that isn't a file yet: to a file whose path ends like that, or to a new one."""
        project = self.project
        if why := project.closed.get(os.path.join(project.root, path)):
            raise Problem("not_readable", f"{name}: {why}")
        if os.path.normcase(path.split(os.sep)[0]) == "std" and project.library == "std/":
            raise Problem("outside_root", "std/ is the standard library, which slop_edit doesn't change")
        # The end of a path is enough, unless this could be a new file. Every program has a main, so that says nothing.
        like = [] if name.replace(os.sep, "/").startswith("./") else [rest for one in project.ending(project.parts(name)) if (rest := below(one, project.root))]
        about = edit.get("symbol") or "old_text" in edit
        if len(like) == 1:
            rows = project.declarations(like[0], made[like[0]].new if like[0] in made else before[like[0]][1])
            folder = os.path.dirname(name)
            if about or not isinstance(rows, str) and (names - {"main"}) & {row.name for row in rows} or folder and not os.path.lexists(os.path.join(project.root, folder)):
                return like[0]
        if like or about:
            raise Problem("not_found", f"there is no file {name}. {f'Did you mean {either(like)}? ' * bool(like)}To make a new one, pass ./{path} and only code")
        # A visible link can lead into a hidden folder.
        if not path.endswith(".slop") or any(part.startswith(".") for part in os.path.normpath(name).split(os.sep)):
            raise Problem("usage", f"{name} is not a Slop file of this project")
        for above in list(map(str, Path(path).parents))[:-1]:
            if before.get(above, ("",))[0] == "file" or os.path.isfile(os.path.join(project.root, above)):
                raise Problem("usage", f"{name} can't be a file, because {above} isn't a folder")
        if os.path.lexists(os.path.join(project.root, path)) or any(one.startswith(path + os.sep) for one in before):
            raise Problem("usage", f"{name} is not a file")
        return path

    def judged(self, before, made, dry, prove, number):
        """What the compiler says about some edits, and whether that's good enough to save them."""
        project, plain = self.project, self.plain
        data = {"saved": False, "reasons": [], "draft": None, "compiles": None, "files": [], "checked": [], "problems": [], "unchecked": [], "unread": []}
        if not made.files:
            return SimpleNamespace(save=False, text="The files already say exactly that." + " A use line in code only adds names. To remove one, use old_text." * made.uses, data={**data, "reasons": ["unchanged"]})
        now = {**before, **{path: ("file", one.new) for path, one in made.files.items()}}
        problems, unchecked, programs = self.compiled(self.changing(), before, now)
        files = [self.summary(path, one) for path, one in sorted(made.files.items())]
        # Without a program there's nothing that the compiler could refuse.
        good = None if not problems and not programs else not problems
        # What was broken before can stay broken, as long as this edit isn't the reason for the mistake.
        broken = [row for row in problems if self.blamed(row, made.files, files)]
        told = []
        for row in problems:
            row["file"] = project.label(row["file"]) if os.path.isabs(row["file"]) else row["file"]
            told.append(plain(f"{row['file']}{':%d:%d' % (row['line'], row['column']) if row['line'] else ''}{' in ' + row['owner'] if row['owner'] else ''}: {row['message']}{', as used by ' + row['program'] if row.pop('again') else ''}"
                              f"{' (also on disk)' * row['on_disk']}") + row.pop("excerpt"))
            row["symbol"] = row.pop("owner")
            for key in ("span", "breaks", "fresh", "names", "generic"):
                del row[key]
        # Nobody would find out that nothing has checked a file. Saying so once is enough.
        blind = [row for row in unchecked if row.pop("blind", False) and row["file"] in made.files and self.given.get((row["file"], "")) != row["message"]]
        self.giving.update({(row["file"], ""): row["message"] for row in blind})
        data.update(compiles=good, files=files, checked=programs, problems=problems, unchecked=unchecked, unread=[{**row, "source": row["source"].decode(errors="replace")} for row in made.unread])
        result = None
        if prove and good:
            result = self.changing().compared(before, now)
            listed = {row["file"] for row in result["unchecked"]}
            result["unchecked"] += [{"version": "after", "file": row["file"], "message": row["message"], "blocks": True} for row in unchecked if row["file"] not in listed]
            result["passed"] = result["passed"] and not result["unchecked"]
            data.update({**result, "files": files})
        weaker = prove and not (result and result["passed"])
        whys = {"does_not_compile": broken and "this doesn't compile",
                "unread": made.unread and f"you haven't seen the current version of {receipt.listed([row['symbol'] for row in made.unread], 10)}, which this replaces",
                "unchecked": blind and f"the compiler can't check {receipt.listed(sorted({row['file'] for row in blind}), 10)}",
                "regressions" if result and result["regressions"] else "not_compared": weaker and ("there's nothing to compare" if not result else "there are regressions" if result["regressions"] else "not everything could be compared"),
                "read_only": dry == "read_only" and "slop mcp runs with --read-only", "dry_run": dry == "dry_run" and "this is a dry run"}
        whys = {key: why for key, why in whys.items() if why}
        data.update(saved=not whys, reasons=list(whys), draft=number if whys else None)
        if not whys:
            out = [f"Saved {receipt.listed([self.line(row) for row in files], 10)}."]
        else:
            # A mistake comes first, and nobody has to know what else would be missing.
            reasons = list(whys.values())[:1] if broken else list(whys.values())
            out = [f"Nothing is saved{' yet' * (not broken and not dry)}, because {', and '.join(reasons)}."]
            if broken:
                out.append(f"To fix this, pass draft {number} and only what has to change in it.")
            elif not self.read_only:
                out.append(f"To save it{' anyway' * (list(whys) != ['dry_run'])}, pass draft {number} and no edits.")
        if good:
            out.append(f"It compiles in {receipt.listed(programs, 4)}." + " Contracts, proofs and tests weren't checked." * (not prove))
        elif good is None:
            out.append("There's no program here that the compiler could check." * (not blind))
        else:
            out.append("It doesn't compile, but it didn't before either." * (not broken) + " " * (not broken) + "The compiler stops at the first mistake in each program, so there can be more" + ", also in the new code" * (not broken) + ".")
        out = [" ".join(filter(None, out))]
        for row in files:
            out += [f"{name} loses {'; '.join(lost)}" for name, lost in row["weaker"].items() if not broken and not result]
            out += [f"The contract of {name} still names {receipt.listed(gone, 5)}, which {'is' if len(gone) == 1 else 'are'} gone." for name, gone in row["dangling"].items()]
            out += [f"{row['file']} has no main any more, so it's not a program."] * ("main" in row["removed"])
        if result:
            worse = result["regressions"]
            first = "Compared with the files on disk: " + (changes.number(worse, "regression") if worse else "no regressions" + " found, but not everything was checked" * (not result["passed"])) + "."
            out += changes.lines(result, first, "Tests weren't run.")
        else:
            missed = [plain(f"Not checked: {row['file']}: {row['message']}") for row in sorted(unchecked, key=lambda row: row["file"] not in made.files)]
            for rows, what in ((told, "place"), (missed, "file")):
                out += rows[:MOST] + [f"And {changes.number(len(rows) - MOST, 'more ' + what)}."] * (len(rows) > MOST)
        unseen = self.unseen(made.unread, number, broken)
        if unseen and len("\n".join(out + unseen)) > ANSWER:
            # A cut answer doesn't count as seen. Leave enough space to make progress on the next call.
            out = [out[0][:1000], "Some details didn't fit. Ask for format json to see more."]
        return SimpleNamespace(save=not whys, text="\n".join(out + unseen), data=data)

    def blamed(self, row, made, files):
        """Whether some edits are the reason for a mistake, and not something that was already wrong before."""
        if row["breaks"]:
            return True
        if row["on_disk"]:
            return False
        if row["owner"] is None:
            return row["fresh"]
        mine = {(one["file"], name) for one in files for name in (*one["changed"], *one["added"], *made[one["file"]].sent)}
        if (row["file"], row["owner"]) in mine:
            return True
        # It's in code that didn't change, so another declaration did.
        for path, one in made.items():
            there, here = self.code(path, one.old), self.code(path, one.new)
            left = {declared.name: declared.signature for declared in here.rows}
            if any((path, declared.name) in row["names"] and left.get(declared.name) != declared.signature for declared in there.rows):
                return True
            # A generic function is only checked for the types that its callers use.
            word = re.compile(rb"\b%s\b" % re.escape(row["owner"].encode()))
            if row["generic"] and any((path, declared.name) in mine and word.search(here.source, declared.start, declared.end) for declared in here.rows):
                return True
        return False

    def unseen(self, rows, number, broken):
        """Show the current version of what some edits replace, as much as fits. Only that counts as seen."""
        out, room, left, long = [], SHOWN, [], []
        for row in rows:
            source = row["source"].decode(errors="replace")
            entry = f"{row['file']}:{row['line']}-{row['end_line']}\n{source}"
            if len(entry) > SHOWN:
                long.append(row["symbol"])
            elif len(entry) > room:
                left.append(row["symbol"])
            else:
                room -= len(entry) + 1
                out.append(entry)
                self.giving[row["file"], row["symbol"]] = sealed(row["source"])
        if out:
            out.insert(0, "Also, you haven't seen the current version of what this replaces:" if broken else "This is what it replaces:")
        out += [f"There wasn't enough room for {receipt.listed(left, 10)}. The next answer about draft {number} shows more."] * bool(left)
        return out + [f"{receipt.listed(long, 10)} {'is' if len(long) == 1 else 'are'} too long to show here. Call slop_focus with format json, or use old_text instead."] * bool(long)

    def summary(self, path, one):
        """Which declarations of a file are new, gone or different."""
        there, here = self.code(path, one.old), self.code(path, one.new)
        old, new = ({row.name: code.shown(row) for row in code.rows} for code in (there, here))
        found = {"file": path, "revision": revision(one.new), "new": one.old is None, "changed": [name for name in new if name in old and old[name] != new[name]],
                 "added": [name for name in new if name not in old], "removed": [name for name in old if name not in new], "weaker": {}, "dangling": {}}
        if one.old is not None and isinstance(self.project.declarations(path, one.old), str):
            # Nobody knows what was there before.
            found.update(changed=[name for name in new if name in one.sent], added=[])

        def clauses(source, row):
            return changes.Item(path, File(path, source), row.node, row.public).clauses
        rows = {row.name: row for row in here.rows}
        for row in there.rows:
            # Nothing fails without a contract, so a missing one is easy to overlook.
            after = rows.get(one.became.get(row.name) or row.name)
            if row.contract and after:
                left = [clause[:2] for clause in clauses(one.new, after)]
                if lost := [clause[2] for clause in clauses(one.old, row) if clause[:2] not in left]:
                    found["weaker"][row.name] = lost
        known = {name.text for use in here.uses for name in use.names} | set(new)
        for row in here.rows:
            words = set(re.findall(r"\w+", " ".join(row.contract))) - set(re.findall(r"\w+", row.signature))
            if gone := sorted(words & set(found["removed"]) - known):
                found["dangling"][row.name] = gone
        return found

    def code(self, path, source):
        """The declarations of a file, or none if it can't be read."""
        rows = "" if source is None or empty(source) else self.project.declarations(path, source)
        return Code(source or b"") if isinstance(rows, str) else Code(source, rows, self.project.program().tree(source, path)[0])

    def line(self, row):
        parts = [f"{what} {receipt.listed(row[what], 10)}" for what in ("changed", "added", "removed") if row[what]]
        return row["file"] + (" (new)" if row["new"] else f" ({'; '.join(parts)})" if parts else "")

    def ranges(self, path, source):
        """The parts of a file that this session has shown, if they're still the same. Somebody else may have changed the others."""
        code, found = self.code(path, source), []
        for row in code.rows:
            for start, end in ((code.first(row), code.last(row)), (row.start, row.end)):
                if self.given.get((path, row.name)) == sealed(source[start:end]):
                    found.append((start, end))
                    break
        return found

    def follow(self, path, source, known):
        """Remember what the agent knows about the new version of a file."""
        code = self.code(path, source)
        for row in code.rows:
            for start, end in ((code.first(row), code.last(row)), (row.start, row.end)):
                if covered(source, start, end, known):
                    self.giving[path, row.name] = sealed(source[start:end])
                    self.shown[path, row.name] = self.words({"signature": row.signature, "contract": row.contract})
                    break

    def save(self, made):
        """Write all files or none, unless somebody has changed one of them."""
        staged, kept, fresh, folders, done = {}, {}, {}, [], []
        old = {os.path.join(self.project.root, path): one.old for path, one in made.items() if one.old is not None}
        pinned = contextlib.ExitStack()
        try:
            for path, one in made.items():
                full = os.path.join(self.project.root, path)
                try:
                    if full in old:
                        if os.name == "nt":
                            pinned.enter_context(win_files.parents(full))
                        staged[full], kept[full] = stage(full, one.new, STAGED), None
                        kept[full] = stage(full, one.old, STAGED)
                        continue
                    for folder in reversed([str(folder) for folder in Path(full).parents if not os.path.lexists(folder)]):
                        if os.name == "nt":
                            pinned.enter_context(win_files.parents(folder))
                        os.mkdir(folder)
                        folders.append(folder)
                    if os.name == "nt":
                        pinned.enter_context(win_files.parents(full))
                    draft = os.path.join(os.path.dirname(full), STAGED + secrets.token_hex(8))
                    with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666), "wb") as out:
                        fresh[full] = draft
                        out.write(one.new)
                        out.flush()
                        os.fsync(out.fileno())
                except Failed as error:
                    raise Problem("not_editable", f"nothing is saved. {error}") from None
                except OSError as error:
                    raise Problem("not_editable", f"nothing is saved, because {path} can't be written: {error.strerror}") from None
            for path, one in made.items():
                full = os.path.join(self.project.root, path)
                if (names.read(full) if os.path.lexists(full) else None) != one.old:
                    raise Problem("stale_context", f"nothing is saved, because {path} has just changed. Look at it again")
            with self.lock:
                if self.stopped:
                    raise Problem("stopped", "stopped")
            try:
                for full, draft in fresh.items():
                    # Unlike a rename, this never replaces a file.
                    os.link(draft, full)
                    done.append(full)
                swap(staged, kept, old, {os.path.join(self.project.root, path): one.new for path, one in made.items()})
            except (Problem, OSError) as error:
                stuck = []
                for full in done:
                    # A later save belongs to somebody else, even while we're rolling back.
                    path = self.project.label(full)
                    try:
                        if os.path.samefile(full, fresh[full]) and names.read(full) == made[path].new:
                            os.unlink(full)
                        else:
                            stuck.append(path)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        stuck.append(path)
                if stuck or isinstance(error, Problem) and error.details.get("unrestored"):
                    more = f". Could not remove {', '.join(stuck)}" if stuck else ""
                    raise Problem("stale_context", f"couldn't undo all the changes. {error}{more}. Check the files before trying again") from None
                raise Problem(error.code, f"nothing is saved. {error}") if isinstance(error, Problem) else Problem("not_editable", f"nothing is saved, because a new file can't be written: {error.strerror}") from None
            folders = []
        finally:
            # Whatever happens to these, the answer is about the files themselves.
            for draft in (*staged.values(), *kept.values(), *fresh.values()):
                with contextlib.suppress(OSError):
                    if draft:
                        discard(draft)
            pinned.close()
            for folder in reversed(folders):
                with contextlib.suppress(OSError):
                    os.rmdir(folder)

    def changing(self):
        """A comparison of two versions, which stops with this call. Nobody chose the root as the folder where imports start."""
        work = changes.Changes(SimpleNamespace(root=self.project.root, chosen=False, std_root=self.project.std_root, suite=None, entry=None, jobs=1, timeout=None), self.project.trees, self.project.items)
        with self.lock:
            if self.stopped:
                raise Problem("stopped", "stopped")
            self.work = work
        return work

    def compiled(self, work, before, now, compare=True, mine=lambda path: True):
        """Compile everything that an edit is part of, in its new version. Say which mistakes the old one has too, unless nobody asks. Leave out programs that aren't `mine`."""
        problems, unchecked, checked = [], [], set()

        def words(line):
            # A new comment doesn't make it another mistake.
            return QUOTED.sub(lambda text: b"" if text[0].startswith(b"//") else text[0], line).strip()

        def told(side, file, message, line=None, column=None, around=0, start=None, end=None, **details):
            """A mistake in one version. It's the same one in the other version if it's about the same code, wherever that is now."""
            source = side.files.get(file) or self.project.now[True].get(file, b"")
            rows = source.split(b"\n")
            text = words(rows[line - 1]) if line and line <= len(rows) else b""
            at = sum(len(row) + 1 for row in rows[:line - 1]) + (column or 1) - 1 if text else -1
            owner = next((item for key, item in side.items.items() if key[0] == file and item.node.start <= at < item.node.end), None)
            row = {"file": file, "line": line, "column": column, "message": message, "excerpt": excerpt(source, line, around) if text else "", "span": (start, end), "owner": owner and owner.name, **details}
            if compare and side is work.new:
                # What the code around it names tells whether an edit somewhere else can be the reason.
                named = set(re.findall(r"\w+", source[owner.node.start:owner.node.end].decode(errors="replace"))) if owner else set()
                reach = set().union(*(one.imports(file) for one in (work.old, work.new) if file in one.uses))
                row.update(message=message + self.hinted(work, file, owner, row), generic=bool(owner and owner.kind == "function" and owner.head[0]), names={(file, name) for name in named} | {key for key in reach if key[1] in named},
                           fresh=not text or text not in map(words, work.old.files.get(file, b"").split(b"\n")))
            return row, (file, message, text, owner and owner.key)

        def tell(mistake, was, program=None, breaks=None):
            row = {**mistake[0], "program": program or mistake[0]["file"], "on_disk": bool(was) and was[1] == mistake[1], "again": False, "breaks": not was if breaks is None else breaks}
            known = [one for one in problems if all(row[key] == one[key] for key in ("file", "line", "column", "message"))]
            # Another program can reach the same mistake only since the edit.
            if all(one["on_disk"] and not row["on_disk"] for one in known):
                problems.append({**row, "again": bool(known)})
            for one in known:
                one["breaks"] |= row["breaks"]

        def unlocked(side, base):
            """The first lock that doesn't hold in a project. The copies leave out the packages next to it then, so the compiler can't tell why."""
            why = self.project.unlocked.get(os.path.normpath(os.path.join(self.project.root, base, pkg.MANIFEST)))
            return why and told(side, *why, 1, code="package_digest" if "expected SHA-256" in why[1] else "package_manifest")

        def unreadable(side, path):
            """The mistake that keeps a file from being read or imported, if there is one."""
            if (problem := side.broken.get(path)) is not None:
                place = (*problem.module.position(problem.start), 2, problem.start, problem.end) if problem.module else ()
                return told(side, path, str(problem), *place)
            if path in side.files and side.base(path)[1] is None and path in side.missing:
                name = side.missing[path]
                for folder in Path(path).parents:
                    if why := unlocked(side, str(folder)):
                        return why
                for use in USE.finditer(QUOTED.sub(lambda text: b" " * len(text[0]), side.files[path]).decode("latin-1")):
                    if "".join(use[1].split()) == name:
                        return told(side, path, f"cannot find {name}", *File(path, side.files[path]).position(use.start(1)))
                return told(side, path, f"one of its imports is missing: {name}")
            return None

        def form(side, path, base):
            """How to compile one file of a version: as the program that it is, or else with one that imports it."""
            if path in side.mains:
                return path, base, os.path.join(side.folder, path)
            names = sorted((item for item in side.items.values() if item.path == path and item.public), key=lambda item: item.kind != "function")
            place = os.path.relpath(path, base or ".")
            if names and side.imported(place) and (work.library is not None or not place.startswith("std" + os.sep)):
                return "alone", base, {names[0].name: path}
            if side.holder(path):
                return None
            # Nothing can import it, so it's all right to make a program of it. Other programs can still see the file itself.
            copy = os.path.join(side.folder, os.path.dirname(path), changes.ENTRY)
            Path(copy).write_bytes(side.files[path] + b"\nfn main()->Unit = ()\n")
            return path, base, copy

        def refused(side, name, base, file):
            """The first mistake that the compiler finds in one program."""
            path, root = work.program(side, name, base, file) if isinstance(file, dict) else (file, os.path.join(side.folder, base))
            std = os.path.join(side.folder, work.library) if work.library is not None else self.project.std
            done = self.commands.run([self.project.compiler, "--json", "--no-verify", "--file", path, "--root", root, "--std-root", std])
            if done.returncode < 0:
                raise Problem("stopped", "the compiler was stopped")
            if not done.returncode:
                return None
            row = mistake(done)
            place = os.path.realpath(row.get("file", path))
            # A library outside of the project keeps its own path.
            place = os.path.relpath(place, side.folder) if place.startswith(os.path.dirname(side.folder) + os.sep) else place
            if row.get("code", "").startswith("package_") and (why := unlocked(side, base)):
                return why
            if place.endswith(changes.ENTRY):
                if isinstance(file, dict):
                    # The mistake is in how the file is imported.
                    return told(side, next(iter(file.values())), cover.worded(row), code=row.get("code"))
                place = name
            return told(side, place, detail(row, side.files.get(place) or self.project.now[True].get(place, b"")), row.get("line"), row.get("column"), 2 * (row.get("category") == "syntax"), row.get("start"), row.get("end"),
                        **{key: row[key] for key in ("code", "expected", "actual", "argument", "missing", "missing_cases") if key in row})

        def earlier(path, base):
            """The first mistake in the old version of a file, which can have been a program or a library."""
            if path not in work.old.files:
                return None
            first = work.old.base(path)[0]
            how = form(work.old, path, base if first is None else first)
            return unreadable(work.old, path) or how and refused(work.old, *how)

        def anywhere(path):
            """Try a file that no program can import from each folder where its own imports can start."""
            folders = [str(folder) for folder in Path(path).parents]
            folders = ["" if folder == "." else folder for folder in folders]
            found = [{base: refused(side, *how) for base in folders if side.closure(path, base) is not None and (how := form(side, path, base))} if path in side.files and path not in side.broken else {} for side in (work.old, work.new)]
            if not found[1]:
                return False
            if all(found[1].values()):
                # It's worth telling about a folder where it worked before.
                base = next((base for base, error in found[0].items() if not error and base in found[1]), next(iter(found[1])))
                tell(found[1][base], found[0].get(base), breaks=path not in work.old.files or not all(found[0].values()) if found[0] else None)
            checked.add(path)
            return True
        with work.versions(before, now) as (changed, _, plans):
            if dead := next((problem for side in (work.new, work.old) for problem in side.broken.values() if not problem.module), None):
                # That's no mistake in the file. The compiler itself failed, and it may work next time.
                raise dead
            for row in work.unchecked:
                # Where imports start doesn't matter for a syntax error.
                path = row["file"]
                if row["version"] != "after" or path not in work.new.broken and not mine(path):
                    continue
                found = unreadable(work.new, path) if row["blocks"] else None
                was = found and unreadable(work.old, path)
                if found and (not compare or path in work.new.broken or not was or path in work.old.broken):
                    tell(found, was, path)
                elif found:
                    # The import was missing before, so nobody can tell whether that's a mistake.
                    unchecked.append({"file": path, "message": found[0]["message"] + self.above(work.new.missing[path]), "blind": True})
                elif not (compare and row["blocks"] and path in changed and path in work.new.files and path not in work.new.missing and anywhere(path)):
                    unchecked.append({"file": path, "message": row["message"], **({"blind": True} if compare and row["blocks"] and path in changed else {})})
            unchecked += [{"file": self.project.label(path), "message": message} for path, message in self.project.closed.items() if below(path, self.project.root)]
            waiting = []
            for key, (base, file) in plans[work.new].items():
                if isinstance(file, dict):
                    file = {item: path for item, path in file.items() if mine(path)}
                if not (file if isinstance(file, dict) else mine(os.path.relpath(file, work.new.folder))):
                    continue
                # A file that nothing can import became a program of its own.
                alone = isinstance(key, tuple) and not isinstance(file, dict)
                waiting.append((os.path.relpath(file, work.new.folder) if alone or isinstance(key, str) else f"g{key[2]}", base, file))
            while waiting:
                name, base, file = waiting.pop(0)
                error = refused(work.new, name, base, file)
                if error and isinstance(file, dict) and len(file) > 1:
                    # One of these files is wrong, or they can't be imported together. That's no mistake.
                    waiting += [(f"{name}_{index}", base, {item: path}) for index, (item, path) in enumerate(file.items())]
                    continue
                paths = set(file.values()) if isinstance(file, dict) else {name}
                checked |= paths
                if error:
                    path = min(paths)
                    was = earlier(path, base) if compare else None
                    if compare and not was and path in work.old.files and work.old.base(path)[0] not in (None, base):
                        # The folder where imports start on disk explains more than another guess.
                        error = refused(work.new, name, work.old.base(path)[0], file)
                    if error:
                        tell(error, was, path)
            files = set().union(*(work.new.base(path)[1] or () for path in checked))
            unused = {}
            for path, name in self.unused(work, files):
                unused.setdefault(path, []).append(name)
            unchecked += [{"file": path, "message": f"the compiler skips generic functions that nothing uses: {receipt.listed(names, 10)}", **({} if compare else {"unused": names})} for path, names in unused.items()]
        return problems, [row for index, row in enumerate(unchecked) if row not in unchecked[:index]], sorted(checked)

    def above(self, name):
        """Why an import can be missing, if the root is a folder inside of the one where imports start."""
        parts, root = name.split("."), self.project.root.split(os.sep)
        for count in range(1, len(parts)):
            if root[-count:] == parts[:count] and os.path.isfile(os.path.join(self.project.root, *parts[count:]) + ".slop"):
                return f". Imports seem to start at {os.sep.join(root[:-count]) or os.sep}, so start slop mcp with that --root"
        return ""

    def hinted(self, work, file, owner, row):
        """What else helps to repair a mistake: where an unknown name is, or which other matches need the new case too."""
        side, missing = work.new, row.get("missing", "").rpartition(".")[2]
        if row.get("code") == "missing_case" and missing:
            union = next((item for item in side.items.values() if item.node.kind == "tags" and missing in item.parts and (item.path == file or any(key[0] == item.path for key in side.imports(file)))), None)
            found = {}
            for item in side.items.values() if union else ():
                waiting = [item.node] if item.kind == "function" and item is not owner and (item.path == union.path or any(key[0] == union.path for key in side.imports(item.path))) else []
                while waiting:
                    node = waiting.pop()
                    waiting += node.kids
                    cases = {arm.kids[0].text for arm in node.kids if arm.kind == "arm"} if node.kind == "match" else set()
                    if cases & union.parts.keys() and missing not in cases:
                        found[f"{item.name} ({item.path}:{File(item.path, side.files[item.path]).position(node.start)[0]})"] = None
            return f". So are these: {receipt.listed(sorted(found), 12)}" * bool(found)
        name = re.fullmatch(r"unknown (?:function|type|constructor|local) (\w+)", row["message"])
        if not name or name[1] == "_":
            return ""
        found, base = [], side.base(file)[0] or "."
        for key, item in side.items.items():
            if (key[1] == name[1] or name[1] in item.parts and item.node.kind == "tags") and key[0] != file:
                spelled = side.spelled(key[0], base)
                found.append((item.public and spelled is not None, spelled, item.name, key[0]))
        for path, source in self.project.now[True].items() if work.library is None else ():
            rows = self.project.declarations(path, source) if path not in self.project.beside and re.search(rb"\b%s\b" % name[1].encode(), source) else ()
            found += [(row.public, "std." + ".".join(os.path.relpath(path, self.project.std)[:-5].split(os.sep)), row.name, self.project.label(path)) for row in rows if not isinstance(rows, str) and name[1] in (row.name, *row.members * (row.kind == "union"))]
        uses = [f"use {spelled}.{{{one}}}" for public, spelled, one, _ in sorted(found, key=lambda one: one[1] or "") if public]
        if uses:
            return f". Does it need {' or '.join(uses[:3])}?"
        return f". {receipt.listed(sorted({path for *_, path in found}), 3)} {'has' if len({path for *_, path in found}) == 1 else 'have'} one, but it isn't pub" if found else ""

    def unused(self, work, files):
        """The generic functions that no other code of some files calls, if an edit can matter to them. The compiler only checks one for the types that it's called with."""
        side = work.new
        generic = {key for key, item in side.items.items() if key[0] in files and item.kind == "function" and item.head[0]}
        if not generic:
            return []
        program = Program(work.compiler, side.folder, work.std, trees=work.trees)
        uses, places = {key: set() for key in side.items if key[0] in files}, {}
        for key in sorted(uses, key=lambda key: side.items[key].node.start):
            places.setdefault(key[0], []).append((side.items[key].node.start, side.items[key].node.end, key))
        modules = {}
        for path in sorted(files):
            with contextlib.suppress(Problem):
                modules[path] = program.find(os.path.join(side.folder, path))
        program.resolve()
        for path, module in modules.items():
            waiting, known = iter(places.get(path, ())), {}
            start, end, key = next(waiting, (0, 0, None))
            for leaf, item in zip(module.names, module.table):
                while key and leaf.start >= end:
                    start, end, key = next(waiting, (0, 0, None))
                if key and start <= leaf.start and isinstance(item, Binding):
                    item = item.owner if item.kind in ("variant", "field") else item
                    if item.kind in TOP:
                        if item.module.path not in known:
                            known[item.module.path] = os.path.relpath(item.module.path, side.folder)
                        uses[key].add((known[item.module.path], item.name))

        def reached(keys):
            seen, waiting = set(), list(keys)
            while waiting:
                key = waiting.pop()
                if key not in seen:
                    seen.add(key)
                    waiting += uses.get(key, ())
            return seen

        def text(one, key):
            item = one.items.get(key)
            return item and one.files[key[0]][item.node.start:item.node.end]
        edited = {key for key in uses if text(work.old, key) != text(side, key)}
        for path in {key[0] for key in uses} & set(work.old.uses):
            # The same name can be imported from somewhere else now.
            old, new = ({name: file for file, name in one.imports(path)} for one in (work.old, side))
            other = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
            edited |= {key for key in uses if other and key[0] == path and other & set(re.findall(r"\w+", text(side, key).decode(errors="replace")))}
        return sorted(key for key in generic - reached(uses.keys() - generic) if reached([key]) & edited)

    # Checking

    def receipt(self, file, suite=None, skip=()):
        path = self.project.slop(file)
        base = self.project.program().find(path).base or self.project.root
        result = self.answer("receipt", "--root", base, *([f"--suite={self.suite(suite)}"] if suite else []), *(f"--skip={name}" for name in skip), "--", path)
        return self.printed(receipt.report, result), result

    def changes(self, base=None, head=None, strict=False, entry=(), suite=None, affected=False):
        if affected and strict:
            raise Problem("usage", "affected and strict cannot be used together")
        for name in (base, head):
            if name is not None and (name.startswith("-") or not name):
                raise Problem("usage", f"{name or 'an empty name'} is not a Git revision")
        result = self.answer("changes", *(["--affected"] if affected else []), *(f"--entry={self.project.slop(name)}" for name in entry),
                             *([f"--suite={self.suite(suite)}"] if suite else []), "--",
                             *([base or "HEAD"] if base or head else []), *([head] if head else []))
        if affected:
            return self.printed(lambda report: changes.report_affected(report, False), result), result
        text = "\n".join(changes.lines(result, untested="Tests and coverage weren't compared. Pass suite to include them."))
        gate = f"\n\nslop changes --strict {'passes' if result['passed'] else 'fails'}."
        return self.plain(text) + (gate if strict else ""), {**result, **({"strict": "passes" if result["passed"] else "fails"} if strict else {})}


# What the client sees

def text(description=None, **more):
    return {"type": "string", **({"description": description} if description else {}), **more}


def flag(description=None):
    return {**text(description), "type": "boolean"}


def words(description=None):
    return {**text(description), "type": "array", "items": {"type": "string"}}


def some(schema):
    return {**schema, "minItems": 1, "maxItems": 100}


def rare(schema):
    """Something that programs pass, but hardly any agent. It works, but listed() leaves it out."""
    return {**schema, "rare": True}


NUMBER = {"type": "integer", "minimum": 1}
# A client shows its model all of this before the first call, so every word costs something in each session. INSTRUCTIONS says once what several tools share.
SUITE = "Run a suite like tests.tsv"
TOOLS = {
    "slop_outline": ("List signatures, effects and contracts in a file, folder or std/.",
                     {"path": text("Defaults to the project"), "find": text("Search names, signatures and comments, including std/ and built-ins"), "effects": flag("Infer undeclared effects")}, ()),
    "slop_focus": ("Read functions and types by name with nearby names and signatures they use. Ask for several at once, even without a file.",
                   {"symbols": some(words()), "file": text(), "context": flag("Set false for source only"), "callers": flag("List callers"),
                    "suite": text(SUITE + ". Show untested branches"), "include_seen": flag("Repeat known signatures"), "around": text("Excerpt near this word")}, ("symbols",)),
    "slop_refs": ("Find references to a name.",
                  {"symbol": text(), "file": text(), "line": NUMBER, "callers": flag("Only list callers")}, ("symbol",)),
    "slop_holes": ("Show the type and suggestions for each _.", {"file": text(), "all": flag("Try every function")}, ("file",)),
    "slop_edit": ("Slop checks callers before saving. Send old_text and new_text or whole declarations in code. "
                  "Read declarations first. Matching names are replaced, others added. Imports only add names. "
                  "Pass a draft number with fixes or alone to save.",
                  {"edits": {"type": "array", "maxItems": 100, "items": {"type": "object", "properties": {
                      "file": text("For new or ambiguous names. Can create files"), "symbol": text("Limit search or replace this declaration. Empty code deletes it"), "code": text(), "old_text": text(), "new_text": text()}}},
                   "draft": NUMBER, "dry_run": flag(), "prove": flag("Refuse contract, effect or proof regressions"), "fmt": flag("Run slop fmt")}, ()),
    "slop_rename": ("Rename a symbol and its uses if they still compile.",
                    {"symbol": text(), "new_name": text(), "file": text(), "line": NUMBER, "column": NUMBER, "dry_run": flag(), "revision": rare(text())}, ("symbol", "new_name")),
    "slop_receipt": ("Check types, proofs, generated inputs and tests.",
                     {"file": text(), "suite": text(SUITE), "skip": {"type": "array", "items": text(enum=["proof", "tests", "inputs"])}}, ("file",)),
    "slop_changes": ("Compare effects, contracts, proofs and signatures. ! marks regressions or unchecked.",
                     {"base": text("Git revision, default HEAD"), "head": text("Defaults to disk"), "suite": text(SUITE),
                      "affected": flag("List affected tests"), "strict": rare(flag()), "entry": rare(words())}, ()),
}
for _, properties, _ in TOOLS.values():
    properties["format"] = rare(text(enum=["text", "json"]))
# fits() explains these to those who break them.
LIMITS = {"minItems", "maxItems", "minimum"}
# Only code may contain zero bytes. The compiler says what's wrong with them.
CODE = {"code", "old_text", "new_text"}
WRITES, RUNS = {"slop_edit", "slop_rename"}, {"slop_focus", "slop_receipt", "slop_changes"}
INSTRUCTIONS = """Prefer these compiler tools for .slop files. File paths may use a unique suffix. Symbols include parse, Reply.Failed and std.option.map. \
Use dry_run to preview edits and renames. Finish with slop_changes. Read Not checked and Assumed even without regressions."""


def brief(schema):
    """A schema without what an agent doesn't have to read."""
    return {key: brief(value) if isinstance(value, dict) else value for key, value in schema.items() if key not in LIMITS and not (isinstance(value, dict) and value.get("rare"))}


def listed(read_only=False):
    rows, able = [], RUNS if read_only else WRITES | RUNS
    for name, (description, properties, required) in TOOLS.items():
        rows.append({"name": name, "description": description + " This server never saves anything." * (read_only and name in WRITES),
                     "inputSchema": {"type": "object", "properties": brief(properties), **({"required": list(required)} if required else {})},
                     "annotations": {"readOnlyHint": name not in able, "destructiveHint": name in able, "openWorldHint": name in RUNS}})
    return rows


def fits(value, schema, place):
    """Check a value against the part of JSON Schema that these tools use."""
    kinds = {"string": str, "boolean": bool, "integer": int, "array": list, "object": dict}
    kind = schema["type"]
    if not isinstance(value, kinds[kind]) or kind == "integer" and isinstance(value, bool):
        raise Problem("usage", f"{place} has to be {'an' if kind[0] in 'aio' else 'a'} {kind}")
    if value not in schema.get("enum", [value]):
        raise Problem("usage", f"{place} has to be one of {', '.join(schema['enum'])}")
    if kind == "integer" and value < schema.get("minimum", value):
        raise Problem("usage", f"{place} has to be at least {schema['minimum']}")
    if kind == "string" and SURROGATE.search(value):
        raise Problem("usage", f"{place} isn't valid Unicode")
    if kind == "string" and "\0" in value and place.rpartition(".")[2] not in CODE:
        raise Problem("usage", f"{place} can't contain a zero byte")
    if kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 1000):
            raise Problem("usage", f"{place} needs {schema.get('minItems', 0)} to {schema.get('maxItems', 1000)} items")
        for index, item in enumerate(value):
            fits(item, schema["items"], f"{place}[{index}]")
    if kind == "object":
        for name in schema.get("required", ()):
            if name not in value:
                raise Problem("usage", f"{place} needs {name}")
        for name, item in value.items():
            if name not in schema["properties"]:
                raise Problem("usage", f"{place} has no {name}. It takes {', '.join(schema['properties'])}")
            fits(item, schema["properties"][name], name if place == "the call" else f"{place}.{name}")


class Refused(Exception):
    """An error of the protocol, with its JSON-RPC code."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Server:
    """Reads one message per line. Tools run one after another in their own thread, so that a long check doesn't hold up a ping."""

    def __init__(self, project, input, output, read_only=False):
        self.tools, self.input, self.output = Tools(project), input, output
        self.tools.read_only, self.tools.brief = read_only, True
        # The calls that have no answer yet, the one that runs now, and those that the client gave up on.
        self.waiting, self.open, self.current, self.cancelled, self.ending = queue.Queue(), set(), None, set(), False
        self.lock, self.writing, self.done = threading.Lock(), threading.Lock(), threading.Event()

    def send(self, message):
        # Names of files can hold bytes that aren't text.
        line = SURROGATE.sub("\ufffd", json.dumps(message, ensure_ascii=False, separators=(",", ":"))).encode()
        with self.writing:
            self.output.write(line + b"\n")
            self.output.flush()

    def reply(self, id, result):
        self.send({"jsonrpc": "2.0", "id": id, "result": result})

    def refuse(self, id, code, message):
        self.send({"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": message}})

    def handle(self, message):
        id = message.get("id") if isinstance(message, dict) else None
        asks = isinstance(message, dict) and "id" in message
        try:
            if asks and (isinstance(id, bool) or not isinstance(id, (str, int, float)) or isinstance(id, float) and not math.isfinite(id) or isinstance(id, str) and SURROGATE.search(id)):
                id = None
                raise Refused(-32600, "the id has to be a string or a number")
            if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method", ""), str):
                raise Refused(-32600, "this isn't a JSON-RPC 2.0 message")
            if "method" not in message:
                # An answer to a question that this server never asks.
                return
            params = message.get("params", {})
            if not isinstance(params, dict):
                raise Refused(-32602, "params has to be an object")
            if asks:
                self.request(id, message["method"], params)
            else:
                self.notice(message["method"], params)
        except Refused as error:
            # Nobody waits for an answer to a notification.
            if asks or not isinstance(message, dict) or "method" not in message:
                self.refuse(id, error.code, str(error))

    def notice(self, method, params):
        if method == "notifications/cancelled":
            self.cancel(params.get("requestId"))

    def request(self, id, method, params):
        if method == "initialize":
            wanted = params.get("protocolVersion")
            # A call of the session before can still be running.
            self.waiting.put((None, None, None))
            self.reply(id, {"protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0], "capabilities": {"tools": {"listChanged": False}},
                            "serverInfo": {"name": "slop", "title": "Slop", "version": slop_version()}, "instructions": INSTRUCTIONS})
        elif method == "ping":
            self.reply(id, {})
        elif method == "tools/list":
            self.reply(id, {"tools": listed(self.tools.read_only)})
        elif method == "tools/call":
            name, arguments = params.get("name"), params.get("arguments")
            if not isinstance(name, str) or name not in TOOLS:
                raise Refused(-32602, f"there is no tool {name}")
            if not isinstance(arguments, dict) and arguments is not None:
                raise Refused(-32602, "arguments has to be an object")
            with self.lock:
                if id in self.open:
                    raise Refused(-32600, "another call with this id isn't done yet")
                self.open.add(id)
            self.waiting.put((id, name, arguments or {}))
        else:
            raise Refused(-32601, f"there is no method {method}")

    def cancel(self, id):
        with self.lock:
            if isinstance(id, bool) or not isinstance(id, (str, int, float)) or id not in self.open:
                return
            self.cancelled.add(id)
            if self.current == id and self.tools:
                self.tools.stop()

    def call(self, name, arguments):
        """The result of a tool. A tool that fails gives an answer too, so the agent can read why."""
        _, properties, required = TOOLS[name]
        arguments, form, choices, draft, project = dict(arguments), arguments.get("format"), None, None, self.tools.project
        try:
            fits(arguments, {"type": "object", "properties": properties, "required": required}, "the call")
            arguments.pop("format", None)
            tool = getattr(self.tools, name.removeprefix("slop_"))
            again, self.tools.shown, self.tools.giving = arguments.pop("include_seen", False), {}, {}
            if name in ("slop_outline", "slop_focus", "slop_refs") and not arguments.get("suite"):
                answer, data = project.remember(lambda: tool(**arguments), name, arguments)
            else:
                # An edit already takes a fresh snapshot on each attempt.
                if name != "slop_edit":
                    project.look()
                answer, data = tool(**arguments)
            if name == "slop_focus":
                self.tools.giving = {**self.tools.complete((row["file"], row["name"]) for entry in data["symbols"] for row in entry.get("context", ())),
                                     **{(entry["file"], entry["name"]): revision(entry["source"].encode()) for entry in data["symbols"] if form == "json" or not entry.get("part")}}
            if form != "json" and name == "slop_focus":
                answer = self.tools.focused(answer, again)
            elif form != "json" and name == "slop_outline":
                answer, full = answer
                if full:
                    self.tools.shown = {(entry["file"], row["name"]): self.tools.words(row) for entry in data["files"] for row in entry.get("declarations", ())}
                    self.tools.giving = self.tools.complete(self.tools.shown)
                elif arguments.get("find") is not None:
                    # A search leaves out contracts and the end of a long signature.
                    self.tools.shown = {(entry["file"], row["name"]): self.tools.words(row) for entry in data["files"] for row in entry["declarations"] if not row["contract"] and len(row["signature"]) <= WIDE}
                    self.tools.giving = self.tools.complete(self.tools.shown)
            if form == "json":
                if name == "slop_focus":
                    # An object always has the whole source.
                    data = {**data, "symbols": [{key: value for key, value in entry.items() if key != "part"} for entry in data["symbols"]]}
                if name == "slop_edit":
                    self.tools.giving.update({(row["file"], row["symbol"]): revision(row["source"].encode()) for row in data["unread"]})
                data = project.short(data)
                answer = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
                if len(answer) > OBJECT and name in WRITES:
                    # The files can be different now, so this can't fail any more.
                    data = {**{key: value for key, value in data.items() if not isinstance(value, (dict, list)) or key == "reasons"}, "files": sorted({row["file"] for row in data.get("files", data.get("edits", ()))}), "shortened": True}
                    answer, self.tools.shown, self.tools.giving = json.dumps(data, ensure_ascii=False, separators=(",", ":")), {}, {}
                elif len(answer) > OBJECT:
                    raise Problem("too_long", f"this answer has {len(answer)} characters. Ask for less at once, or for text")
                return {"content": [{"type": "text", "text": answer}], "structuredContent": data, "isError": False}
        except Problem as problem:
            code, answer, choices, draft = problem.code, self.tools.said(problem), problem.details.get("choices"), problem.details.get("draft")
        except (OSError, RecursionError, UnicodeError, MemoryError) as error:
            why = f"{project.label(os.fsdecode(error.filename)) + ': ' if error.filename else ''}{error.strerror}" if isinstance(error, OSError) and error.strerror else str(error) or "there isn't enough memory"
            code, answer = "failed", f"slop couldn't answer: {why}"
        else:
            if len(answer) > ANSWER:
                self.tools.shown, self.tools.giving = {}, {}
                end = answer.rfind("\n", 0, ANSWER)
                # One long line can be nearly the whole answer.
                end = end if end > ANSWER - 2000 else ANSWER
                left = answer.count("\n", end)
                answer = f"{answer[:end]}\n\nThis is only the start. {changes.number(left, 'more line')} didn't fit. Ask for less at once."
            return {"content": [{"type": "text", "text": answer}], "isError": False}
        # Nobody has seen what isn't in the answer.
        self.tools.shown, self.tools.giving = {}, {}
        return {"content": [{"type": "text", "text": answer}], "isError": True,
                **({"structuredContent": {"error": code, "message": answer, **({"choices": project.short(choices)} if choices else {}), **({"draft": draft} if draft else {})}} if form == "json" else {})}

    def serve(self):
        try:
            self.answers()
        finally:
            self.done.set()

    def answers(self):
        """Answer calls until there are no more."""
        while (row := self.waiting.get()) is not None:
            id, name, arguments = row
            if name is None:
                self.tools.seen, self.tools.given, self.tools.drafts = {}, {}, {}
                continue
            self.tools.begin()
            with self.lock:
                self.current, skip, result = id, self.ending or id in self.cancelled, None
            if not skip:
                started = time.monotonic()
                try:
                    result = self.call(name, arguments)
                except Exception as error:  # noqa: BLE001
                    # A mistake in a tool mustn't end the session.
                    say(f"{name} failed: {type(error).__name__}: {error}")
                    result = {"content": [{"type": "text", "text": f"This is a bug in slop mcp: {type(error).__name__} in {name}"}], "isError": True}
                say(f"{name} took {(time.monotonic() - started) * 1000:.0f} ms")
            with self.lock:
                done, self.current = id in self.cancelled, None
                self.cancelled.discard(id)
                self.open.discard(id)
            if result is not None and not done:
                self.tools.seen.update(self.tools.shown)
                self.tools.given.update(self.tools.giving)
                try:
                    self.reply(id, result)
                except (OSError, ValueError):
                    # The client is gone.
                    if os.name != "nt":
                        os.kill(os.getpid(), signal.SIGTERM)
                    return
            # Programs point at themselves, so they're garbage now. The parsed files stay, and nobody has to look at them again.
            self.tools.work = result = None
            gc.collect()
            gc.freeze()

    def lines(self):
        """The lines of the input, or None in place of one that's too long."""
        kept, long = bytearray(), False
        for data in arriving(self.input.fileno(), self.done.is_set if os.name == "nt" else None):
            at = len(kept)
            kept += data
            while (end := kept.find(b"\n", at)) >= 0:
                yield None if long or end > LONGEST else bytes(kept[:end])
                del kept[:end + 1]
                at, long = 0, False
            if len(kept) > LONGEST:
                # Don't keep what nobody will read.
                kept, long = bytearray(), True
        if kept or long:
            yield None if long else bytes(kept)

    def messages(self):
        for line in self.lines():
            if line is None:
                self.refuse(None, -32600, f"a message can have at most {LONGEST} bytes")
            elif line.strip():
                yield from self.decoded(line)

    def decoded(self, line):
        try:
            message = parsed(line)
        except ValueError:
            self.refuse(None, -32700, "this isn't JSON in UTF-8")
        except MemoryError:
            self.refuse(None, -32603, "there isn't enough memory for this message")
        else:
            yield from message if isinstance(message, list) and message else [message]

    def run(self):
        threading.Thread(target=self.serve, daemon=True).start()
        try:
            for message in self.messages():
                self.handle(message)
            # Whoever closed the input can still wait for the answers. Without a reader, there's nobody to work for.
            self.waiting.put(None)
            if os.name == "nt":
                handle = msvcrt.get_osfhandle(self.output.fileno())
                while not self.done.wait(.2):
                    if getattr(self, "disconnected", False):
                        break
                    # With stdin closed, the last answer may still be wanted.
                    # Probe the write end without sending any protocol bytes.
                    if _winapi.GetFileType(handle) == _winapi.FILE_TYPE_PIPE and self.writing.acquire(False):
                        try:
                            _winapi.WriteFile(handle, b"")
                        finally:
                            self.writing.release()
                return
            reader = select.poll()
            # Darwin reports a closed pipe only when polling for writes.
            reader.register(self.output, select.POLLOUT)
            while not self.done.wait(.2):
                if any(event & (select.POLLERR | select.POLLHUP | select.POLLNVAL)
                       for _, event in reader.poll(0)):
                    break
        except BrokenPipeError:
            pass
        finally:
            while not self.waiting.empty():
                self.waiting.get_nowait()
            self.waiting.put(None)
            self.finish()

    def finish(self):
        """Let the commands that still run clean up after themselves. Neither a signal nor a client that doesn't read can interrupt this."""
        for number in cover.INTERRUPTS:
            signal.signal(number, lambda number, frame: None)
        with self.lock:
            # A call that the worker has just taken mustn't start any commands after this.
            self.ending = True
        self.tools.stop()
        end, stuck = time.monotonic() + 20, 0
        while not self.done.wait(.1) and time.monotonic() < end and stuck < 5:
            stuck = stuck + 1 if self.writing.locked() else 0


def arriving(input, gone=None):
    """What comes in, a piece at a time. A signal ends the wait too, even if it came just before. Now and then, ask whether the client is gone."""
    if os.name == "nt":
        # Windows' select only works on sockets. Keep one bounded reader
        # and let the main thread see Ctrl+C and editor exits between reads.
        incoming = queue.Queue(maxsize=2)

        def receive():
            try:
                while data := os.read(input, 1 << 16):
                    incoming.put(data)
            except OSError:
                pass
            finally:
                incoming.put(None)

        threading.Thread(target=receive, daemon=True).start()
        while True:
            try:
                data = incoming.get(timeout=.2)
            except queue.Empty:
                if gone and gone():
                    return
                continue
            if data is None:
                return
            yield data
    # Python only looks at a signal once a call returns. This pipe makes poll return.
    waker, woken = os.pipe()
    for end in (waker, woken):
        os.set_blocking(end, False)
    signal.set_wakeup_fd(woken, warn_on_full_buffer=False)
    ready = select.poll()
    ready.register(input, select.POLLIN)
    ready.register(waker, select.POLLIN)
    while True:
        found = ready.poll(5000 if gone else None)
        if not found:
            if gone():
                return
            continue
        if any(file == waker for file, _ in found):
            with contextlib.suppress(BlockingIOError):
                os.read(waker, 4096)
            continue
        try:
            data = os.read(input, 1 << 20)
        except ConnectionResetError:
            # The client closed its socket without reading everything.
            return
        if not data:
            return
        yield data


def begin(parser, name="slop mcp"):
    """The options, and standard input and output, which only carry messages from now on. None if one of them is closed."""
    # The tools start other tools. None of them may load a module from the project.
    for variable in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"):
        os.environ.pop(variable, None)
    # Git could otherwise fetch what a partial clone leaves out.
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    # A file that's opened later mustn't take the place of a closed stream.
    closed = [stream for stream in (0, 1, 2) if not opened(stream)]
    while (spare := os.open(os.devnull, os.O_RDWR)) < 3:
        pass
    os.close(spare)
    sys.stderr = sys.stderr or open(2, "w", closefd=False)
    if os.name == "nt":
        threading.Thread(target=write_log, daemon=True).start()
    args = parser.parse_args()
    if 0 in closed or 1 in closed:
        say("standard input and output must be open", name)
        return None
    # Only answers go to standard output. Whatever else prints something, also in another process, writes to standard error.
    input, output = os.fdopen(os.dup(0), "rb", 0), os.fdopen(os.dup(1), "wb")
    # A slow client isn't gone.
    if os.name == "nt":
        for stream in (input, output):
            os.set_inheritable(stream.fileno(), False)
            msvcrt.setmode(stream.fileno(), os.O_BINARY)
    else:
        os.set_blocking(output.fileno(), True)
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)
    os.dup2(2, 1)
    # Trees can be deep. Python would look for garbage in all of them again and again, so the server says when.
    # Windows CPython requires this to be strictly below 256 MiB.
    threading.stack_size((128 if os.name == "nt" else 256) << 20)
    gc.disable()
    return args, input, output


def main():
    parser = argparse.ArgumentParser(prog="slop mcp", description=__doc__)
    parser.add_argument("--root", metavar="DIR", default=".", help="the project. No tool reads or writes other files, except the standard library (default: the current folder)")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to use")
    parser.add_argument("--read-only", action="store_true", help="check edits and renames, but never save them")
    if not (begun := begin(parser)):
        return 2
    args, input, output = begun
    try:
        project = Project(args.root, args.std_root)
    except Problem as problem:
        say(problem)
        return 2
    os.chdir(project.root)
    code = 0
    try:
        cover.handle_signals()
        Server(project, input, output, args.read_only).run()
    except SystemExit as stop:
        code = stop.code
    # A client that's gone can't take what's left, and Python would wait for that.
    os._exit(code)


def opened(stream):
    try:
        os.fstat(stream)
    except OSError:
        return False
    return True


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
