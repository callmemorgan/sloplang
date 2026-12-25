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
import select
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import changes
import cover
import holes
import names
from names import QUOTED, USE, Binding, File, Problem, Program, sources
import receipt
import refs
from rename import explain

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# The longest message in bytes, and the longest answers in characters. An agent pays for every word of an answer.
LONGEST, ANSWER, OUTLINE, OBJECT = 16 << 20, 30_000, 20_000, 400_000
# How many declarations above and below one are worth knowing about. In Slop's own apps, 80% of the helpers in the same file are above.
ABOVE, BELOW = 8, 2
# A use line with more characters than this isn't shown in full.
WIDE = 600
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


def revision(source):
    """A short name for the exact contents of a file."""
    return hashlib.sha256(source).hexdigest()[:16]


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


def say(text, name="slop mcp"):
    """Tell the person who reads the log. If nobody can, or if the reader is slow, that mustn't hold up an answer."""
    line, writable = f"{name}: {text}\n".encode(errors="replace")[:4000], select.poll()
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
    if text.startswith("unknown ") and re.fullmatch(rb"\w+", source[row.get("start", 0):row.get("end", 0)]):
        text += " " + source[row["start"]:row["end"]].decode()
    if row.get("via"):
        return f"{text}: {row['expected' if row['code'] == 'missing_effect' else 'actual']} ({' -> '.join(row['via'])}{' -> ...' if row.get('via_truncated') else ''})"
    if "missing" in row:
        return f"{text} (missing {row['missing']})"
    if row.get("expected") and row.get("actual"):
        who = f"argument {row['argument']} of {row['callee'].rpartition('.')[2]}: " if "argument" in row and "callee" in row else ""
        return f"{text} ({who}expected {row['expected']}, got {row['actual']})"
    return text + (f". {row['help']}" if row.get("help") else "")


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
        # A project can have its own std folder and use another library.
        self.library = self.std + os.sep if os.path.lexists(os.path.join(self.root, "std")) else "std/"

    def inside(self, path, kind="file"):
        """The real path of something below the root. Neither `..` nor a link can lead out."""
        real = os.path.realpath(os.path.join(self.root, path))
        if real != self.root and not real.startswith(self.root.rstrip(os.sep) + os.sep):
            raise Problem("outside_root", f"{path} is outside the root")
        if kind == "file" and not os.path.isfile(real) or kind == "any" and not os.path.exists(real):
            raise Problem("not_found", f"there is no {'file' if kind == 'file' or path.endswith('.slop') else 'folder'} {path}")
        return real

    def slop(self, path, library=False):
        """A Slop file of the project, or of the library if a tool only reads it. The end of its path is enough if no other file ends like that."""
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
        parts = [part for part in re.split(r"[./:]", path) if part]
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
            if path.startswith(folder.rstrip(os.sep) + os.sep):
                return prefix + os.path.relpath(path, folder)
        return "." if path == self.root else path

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
        # An import can lead through a link.
        digest.update(repr(self.links).encode(errors="replace"))
        if info != self.info or len(self.trees) > 4 * (len(self.now[False]) + len(self.now[True])) + 500:
            # Another compiler can read a file differently. And old versions of files add up.
            self.info = info
            for kept in (self.trees, self.known, self.items):
                kept.clear()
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
        parts = [part for part in re.split(r"[./:]", name) if part]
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
            mention, member = (re.compile(rb"(?<!\w)%s(?!\w)" % re.escape((word or owner).encode(errors="replace"))) for word in (owner, part))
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
            raise Problem("unknown_name", why)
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
            raise Problem("unknown_name", why)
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
        except (ValueError, KeyError):
            # The compiler itself failed.
            return None
        if not why:
            return None
        return f"{name} is a keyword" if "keyword" in why else f"{name} is built into the language, so no file declares it"


class Tools:
    """What each tool does. Each returns text for people and an object for programs."""

    def __init__(self, project):
        self.project, self.commands, self.work, self.lock, self.stopped = project, None, None, threading.Lock(), False
        # How this client asks for what the messages mention.
        self.hints = HINTS
        # The signatures and contracts that this session has shown, by file and name, and those in the current answer.
        self.seen, self.shown = {}, {}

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
        done = self.commands.run([sys.executable, str(cover.ROOT / "tools" / f"{tool}.py"), "--json", *library, *arguments], self.project.root)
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

    def outline(self, path=".", effects=None):
        project = self.project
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
            known, problem = {}, None
            if effects or effects is None and file == chosen:
                try:
                    known, problem = self.effects(file, source)
                except Problem as error:
                    problem = self.said(error)
                entry["inferred"] = not problem
                if problem:
                    entry["effects_unknown"] = problem
            entry["declarations"] = [{"name": row.name, "kind": row.kind, "public": row.public, "line": row.line, "end_line": row.last, "signature": row.signature,
                                      "declared_effects": row.effects, "effects": known.get(row.name), "contract": row.contract} for row in rows]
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
            text = note + "\n".join(self.outlined(entry, level) for entry in found)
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

    def outlined(self, entry, level):
        rows, problem = entry.get("declarations", []), entry.get("problem", "")
        head = entry["file"] + (f" (revision {entry['revision']})" if "revision" in entry and not level else "") + (f": {problem.partition(chr(10))[0] if level else problem}" if problem else "")
        if level == 3:
            return head if "problem" in entry else f"{head}: {changes.number(len(rows), 'declaration')}"
        out = [head]
        if "effects_unknown" in entry:
            out.append(f"  The effects aren't known: {entry['effects_unknown']}")
        if level == 2:
            return "\n".join([*out, *["  " + ", ".join(row["name"] for row in rows)] * bool(rows)])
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

    def focus(self, symbols, file=None, context=True, callers=False, suite=None):
        project, found, out, notes, unread, uses = self.project, [], [], [], {}, {}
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
                first = self.comment(source, row.start)
                line = File(path, source).position(first)[0]
                entry = {"name": row.name, "kind": row.kind, "file": project.label(path), "line": line, "end_line": row.last, "revision": revision(source), "signature": row.signature, "contract": row.contract,
                         "source": source[first:row.end].decode(errors="replace")}
                if any((entry["file"], row.name, line) == (one["file"], one["name"], one["line"]) for one in found):
                    continue
                same = next((one for one in found if (row.name, entry["source"]) == (one["name"], one["source"])), None)
                found.append(entry)
                place = f"{entry['file']}:{line}-{row.last} (revision {entry['revision']})"
                # The same text can still call other functions, and other code can use it.
                out.append(f"{place} is a copy of {same['file']}:{same['line']}." if same else f"{place}\n{entry['source']}")
                if context:
                    if (used := tried(row.name, "nobody knows what it uses", self.used, path, row)) is not None:
                        entry["context"] = used
                        uses.update({(one["file"], one["name"]): one for one in used})
                    entry["imports"], lines, entry["nearby"], every = self.around(path, source, row)
                    known = begins.setdefault(entry["file"], ([], lines, every))[0]
                    known += [one for one in entry["imports"] if one not in known]
                    near.update({(entry["file"], one["name"]): {"file": entry["file"], **one} for one in entry["nearby"]})
                if callers and (result := tried(row.name, "nobody knows what uses it", self.references, path, row.at, row.name, True)):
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
        if not found:
            raise Problem("unknown_name", "\n".join(row["message"] for row in notes))
        if report:
            failed = [test["name"] for test in report["tests"] if test["status"] != "passed"]
            notes += [{"file": suite, "message": f"these tests don't pass, so they may reach more: {receipt.listed(failed, 10)}"}] * bool(failed)
            notes += [{"file": suite, "message": f"nobody knows what {receipt.listed(tests, 10)} would reach. {why}"} for why, tests in report["broken"].items()]
        notes += [{"file": name, "message": f"not searched. {message}"} for name, message in unread.items()]
        notes = [row for index, row in enumerate(notes) if row not in notes[:index]]
        whole = {(one["file"], one["name"]): one for one in found}
        parts = "\n".join(out), {key: one for key, one in uses.items() if key not in whole}, whole, [self.plain(f"{row.get('symbol') or row.get('file')}: {row['message']}") for row in notes], \
            {key: one for key, one in near.items() if key not in whole}, begins
        return parts, {"symbols": found, "notes": notes}

    def around(self, path, source, row):
        """What helps with an edit of a declaration: the use lines that it needs or else the last one, all use lines, the declarations right above and below, and all their names."""
        root, nodes = self.project.program().tree(source, path)[0], []
        words = set(re.findall(r"\w+", source[row.start:row.end].decode(errors="replace")))
        for node in root.kids:
            nodes += [node] * (node.kind == "use")
        lines = [source[node.start:node.end].decode(errors="replace") for node in nodes]
        needed = [(line, [leaf.text for leaf in node.kids[1:]]) for line, node in zip(lines, nodes)]
        imports = [line if len(line) <= WIDE else f"{line.partition('{')[0]}{{{','.join(name for name in names if name in words)} ...}} is cut here, because it has {len(names)} names. Read it in the file before you change it"
                   for line, names in [row for row in needed if words & set(row[1])] or needed[-1:]]
        rows = self.project.declarations(path, source)
        above, below = [one for one in rows if one.start < row.start and one.name != "main"], [one for one in rows if one.start > row.start and one.name != "main"]
        first = max(ABOVE, ABOVE + BELOW - len(below))
        near = above[-first:] + below[:ABOVE + BELOW - min(first, len(above))]
        return imports, lines, [{"name": one.name, "line": one.line, "signature": one.signature, "contract": one.contract} for one in near], {one.name for one in rows} - {"main"}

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
        for file, (imports, written, every) in begins.items():
            rows = [one for place, one in near.items() if one["file"] == file and place not in uses]
            # An import is shown in full, so that an edit can copy it. If it's cut, nobody can tell later whether it's still there.
            fresh, new = [one for one in imports if again or (file, one) not in self.seen or self.seen[file, one] == "gone"], [one for one in rows if again or self.seen.get((file, one["name"])) != self.words(one)]
            gone = [one for (place, one), what in self.seen.items() if place == file and what == "use" and one not in written]
            self.shown.update({(file, one): "use" if one in written else "cut" for one in fresh} | {(file, one): "gone" for one in gone} | {(file, one["name"]): self.words(one) for one in new})
            known, left = len(imports) - len(fresh) + len(rows) - len(new), len(every - {name for place, name in [*whole, *uses, *near] if place == file})
            if fresh or new or gone:
                lines += [f"Also in {file}:", *("  " + line for one in fresh for line in one.split("\n")), *[f"  and {changes.number(len(written) - len(imports), 'more use line')}"] * bool(fresh and len(written) > len(imports)),
                          *[f"  This line was shown before, but it's gone or different now: {' '.join(one.split())}" for one in gone], *told(new), *[f"  and {known} as shown before"] * bool(known),
                          *[self.plain(f"  and {left} more, which slop_outline shows")] * bool(new and left)]
            elif known:
                lines.append(f"Also in {file}: nothing new.")
        return "\n\n".join(part for part in ("\n".join(lines).rstrip("\n"), "\n".join(notes)) if part)

    def words(self, one):
        """A short name for the signature and contract of a declaration."""
        return revision("\n".join([one["signature"], *one["contract"]]).encode(errors="replace"))

    def skipped(self, result):
        """The files that weren't searched, and why. The reason can already start with the name of the file."""
        rows = [(self.project.label(row["file"]), self.plain(row["message"])) for row in result["skipped"]]
        return {name: message.removeprefix(name + ":") for name, message in rows}

    def comment(self, source, start):
        """Where the comment right above a declaration starts."""
        while True:
            line = source.rfind(b"\n", 0, max(start - 1, 0)) + 1
            if start == 0 or not source[line:start].lstrip().startswith(b"//"):
                return start
            start = line

    def used(self, path, row):
        """The types and functions that a declaration names, in the order they appear."""
        program = self.project.program()
        module = program.find(path)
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
            report = self.answer("cover", "--root", base, "--suite", suite, *["--std"] * bool(files & set(self.project.now[True])), "--", *names)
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
        for number, line in enumerate(Path(self.project.inside(path)).read_bytes().split(b"\n"), 1):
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

    def rename(self, symbol, new_name, file=None, line=None, column=None, dry_run=True, revision=None):
        if not dry_run and not revision:
            raise Problem("usage", "pass the revision that the dry run gave you")
        if (line or column) and not (line and column and file):
            raise Problem("usage", "a position needs file, line and column")
        if file:
            path = self.project.slop(file)
            symbol = self.project.spelled(symbol, path)
        else:
            path, _, symbol = self.only(symbol)
            if not path.startswith(self.project.root.rstrip(os.sep) + os.sep):
                raise Problem("outside_root", f"{symbol} is part of the standard library, which isn't in this project")
        result = self.answer("rename", "--file", path, *([f"--at={line}:{column}"] if line else []), *(["--preview"] if dry_run else []),
                             *([f"--against={revision}"] if revision else []), "--", symbol, new_name)
        places = {}
        for row in result["edits"]:
            places.setdefault(self.project.label(row["file"]), []).append(row["line"])
        out = [f"{'Would rename' if dry_run else 'Renamed'} {result['kind']} {symbol} to {new_name} in {changes.number(len(result['edits']), 'place')}. "
               + (f"Nothing is written yet. Revision: {result['revision']}" if dry_run else "The files are written.")]
        out += [f"  {name}: line{'s' * (len(lines) > 1)} {', '.join(map(str, lines))}" for name, lines in places.items()]
        out += [f"Still says {symbol.rpartition('.')[2]} in a comment or string: {self.project.label(row['file'])}:{row['line']}" for row in result["mentions"]]
        out += [f"{name}: skipped. {message}" for name, message in self.skipped(result).items()]
        return self.plain("\n".join(out)), result

    def files(self):
        """The Slop files and links below the root, like slop changes reads them from Git."""
        root = self.project.root
        # A library in the project has its own old and new version too, wherever it is.
        known = {**self.project.now[False], **{path: source for path, source in self.project.now[True].items() if path.startswith(root.rstrip(os.sep) + os.sep)}}
        found = {os.path.relpath(path, root): ("file", source) for path, source in known.items()}
        for path, _ in self.project.links:
            real = os.path.realpath(path)
            if (real + os.sep).startswith(root.rstrip(os.sep) + os.sep) and path.startswith(root):
                found[os.path.relpath(path, root)] = "link", os.fsencode(os.path.relpath(real, os.path.dirname(path)))
        return found

    def edited(self, source, edit):
        """The new contents of a file."""
        ways = {"content": (), "old_text": ("new_text",), "symbol": ("body",)}
        given = set(edit) - {"file", "revision"}
        way = next((way for way, more in ways.items() if given == {way, *more}), None)
        if not way:
            raise Problem("usage", "each edit needs either content, or old_text and new_text, or symbol and body")
        if way == "content":
            return edit["content"].encode()
        if way == "old_text":
            old = edit["old_text"].encode()
            # Two places can overlap.
            count = len(re.findall(b"(?=" + re.escape(old) + b")", source)) if old else 0
            if count != 1:
                raise Problem("no_match", f"old_text appears {count} times in {edit['file']}, and it has to appear once")
            return source.replace(old, edit["new_text"].encode())
        rows = self.project.declarations(edit["file"], source)
        if isinstance(rows, str):
            raise Problem("does_not_compile", f"{edit['file']}: {rows}")
        row = next((row for row in rows if row.name == edit["symbol"] and row.kind == "function"), None)
        if not row:
            raise Problem("unknown_name", f"there is no function {edit['symbol']} in {edit['file']}")
        # Replace everything after the =, also parentheses around the old body. A comment can hold another =.
        start, body = row.node.kids[-2].end, re.sub(r"\A[ \t\r\n]*=(?!=)", "", edit["body"]).strip(" \t\r\n").encode()
        equals = start + QUOTED.sub(lambda text: b" " * len(text[0]), source[start:row.body.start]).index(b"=") + 1
        after = source[row.end:]
        # What comes next mustn't end up in a comment.
        ends = b"\n" * (b"//" in body.rpartition(b"\n")[2] and not re.match(rb"[ \t\r]*(\n|\Z)", after))
        return source[:equals] + b" " + body + ends + after

    def preview_edit(self, edits, prove=False):
        project, before = self.project, self.files()
        now, new = dict(before), {}
        for edit in edits:
            name = edit["file"]
            path = os.path.relpath(project.inside(name, None), project.root)
            # A visible link can lead into a hidden folder.
            if not path.endswith(".slop") or path not in now and any(part.startswith(".") for part in os.path.normpath(name).split(os.sep)):
                raise Problem("usage", f"{name} is not a Slop file of this project")
            for above in list(map(str, Path(path).parents))[:-1]:
                if now.get(above, ("",))[0] == "file" or os.path.isfile(os.path.join(project.root, above)):
                    raise Problem("usage", f"{name} can't be a file, because {above} isn't a folder")
            if path not in now:
                if why := project.closed.get(os.path.join(project.root, path)):
                    raise Problem("not_readable", f"{name}: {why}")
                if "revision" in edit or "content" not in edit:
                    like = [project.label(one) for one in project.ending(project.parts(name), False)]
                    raise Problem("not_found", f"there is no file {name}. " + (f"Did you mean {' or '.join(like[:5])}?" if like else "To propose a new one, pass content and no revision"))
                if os.path.lexists(os.path.join(project.root, path)) or any(one.startswith(path + os.sep) for one in now):
                    raise Problem("usage", f"{name} is not a file")
                now[path] = "file", b""
            elif path not in new or "revision" in edit:
                # Several edits of one file are all based on what's on disk.
                there = revision(before[path][1]) if path in before else None
                if edit.get("revision") != there:
                    raise Problem("stale_revision", f"{name} {f'has revision {there}' if there else 'is new'}, but this edit is for {edit.get('revision') or 'a new file'}. Read it again before you change it")
            now[path] = "file", self.edited(now[path][1], {**edit, "file": path})
            new[path] = now[path][1]
        same = all(path in before and before[path][1] == source for path, source in new.items())
        if same:
            # The programs that use these files are worth checking anyway, and only changed files say which those are.
            before = {**before, **{path: ("file", source + b"\n") for path, source in new.items()}}
        project.parse([(path, source) for path, (kind, source) in now.items() if kind == "file"])
        files = [{"file": path, "revision_if_saved": revision(source)} for path, source in sorted(new.items())]
        problems, unchecked, programs = self.compiled(self.changing(), before, now)
        fresh = [row for row in problems if not row["on_disk"]]
        # Without a program there's nothing that the compiler could refuse.
        good = None if not problems and not programs else not problems
        out = ["These edits don't change anything."] * same
        out.append(("It compiles, but not everything was checked." if unchecked else "It compiles.") if good else "It doesn't compile." if fresh else
                   "It doesn't compile, but neither do the files on disk." if problems else "Nothing could be compiled.")
        if good:
            out.append(f"Checked types, ownership and effects in {', '.join(programs[:6])}{f' and {len(programs) - 6} more files' if len(programs) > 6 else ''}, with everything they import.")
        out += ["The compiler stops at the first mistake in each program, so there can be more."] * bool(problems)
        for row in problems:
            if os.path.isabs(row["file"]):
                row["file"] = project.label(row["file"])
        rows = [f"{row['file']}{':%d:%d' % (row['line'], row['column']) if row['line'] else ''}: {row['message']}{', as used by ' + row['program'] if row.pop('again') else ''}"
                f"{' (also on disk)' * row['on_disk']}{row.pop('excerpt')}" for row in problems]
        for row in problems:
            del row["span"]
        if prove and good:
            result = self.changing().compared(before, now)
            listed = {row["file"] for row in result["unchecked"]}
            result["unchecked"] += [{"version": "after", "file": row["file"], "message": row["message"], "blocks": True} for row in unchecked if row["file"] not in listed]
            result["passed"] = result["passed"] and not result["unchecked"]
            worse = result["regressions"]
            first = f"Nothing is saved. Compared with the files on disk: {changes.number(worse, 'regression') if worse else 'no regressions'}" + (
                "" if result["passed"] or worse else " found, but not everything was checked")
            told = "\n".join([" ".join(out), "", *changes.lines(result, first, "Tests weren't run.")])
            return self.plain(told), {"saved": False, "compiles": good, "edited": files, "checked": programs, "problems": problems, **result}
        out = [" ".join([*out, *["Contracts, proofs and tests weren't checked."] * (not problems), "Nothing is saved."])]
        out += [*rows, *(f"Not checked: {row['file']}: {row['message']}" for row in unchecked)]
        return self.plain("\n".join(out)), {"saved": False, "compiles": good, "proofs": "not checked", "edited": files, "checked": programs, "problems": problems, "unchecked": unchecked}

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

        def told(side, file, message, line=None, column=None, around=0, start=None, end=None, **details):
            """A mistake in one version. It's the same one in the other version if it's about the same code, wherever that is now."""
            source = side.files.get(file) or self.project.now[True].get(file, b"")
            rows = source.split(b"\n")
            text = rows[line - 1].strip() if line and line <= len(rows) else b""
            at = sum(len(row) + 1 for row in rows[:line - 1]) + (column or 1) - 1 if text else -1
            owner = next((key for key, item in side.items.items() if key[0] == file and item.node.start <= at < item.node.end), None)
            return {"file": file, "line": line, "column": column, "message": message, "excerpt": excerpt(source, line, around) if text else "", "span": (start, end), **details}, (file, message, text, owner)

        def tell(mistake, was, program=None):
            row = {**mistake[0], "program": program or mistake[0]["file"], "on_disk": bool(was) and was[1] == mistake[1], "again": False}
            known = [one for one in problems if all(row[key] == one[key] for key in ("file", "line", "column", "message"))]
            # Another program can reach the same mistake only since the edit.
            if all(one["on_disk"] and not row["on_disk"] for one in known):
                problems.append({**row, "again": bool(known)})

        def unreadable(side, path):
            """The mistake that keeps a file from being read or imported, if there is one."""
            if (problem := side.broken.get(path)) is not None:
                place = (*problem.module.position(problem.start), 2, problem.start, problem.end) if problem.module else ()
                return told(side, path, str(problem), *place)
            if path in side.files and side.base(path)[1] is None and path in side.missing:
                name = side.missing[path]
                for use in USE.finditer(QUOTED.sub(lambda text: b" " * len(text[0]), side.files[path]).decode("latin-1")):
                    if "".join(use[1].split()) == name:
                        return told(side, path, f"cannot find {name}", *File(path, side.files[path]).position(use.start(1)))
                return told(side, path, f"one of its imports is missing: {name}")
            return None

        def refused(side, name, base, file):
            """The first mistake that the compiler finds in one program."""
            path = work.program(side, name, base, file) if isinstance(file, dict) else file
            std = os.path.join(side.folder, work.library) if work.library is not None else self.project.std
            done = self.commands.run([self.project.compiler, "--json", "--no-verify", "--file", path, "--root", os.path.join(side.folder, base), "--std-root", std])
            if done.returncode < 0:
                raise Problem("stopped", "the compiler was stopped")
            if not done.returncode:
                return None
            row = mistake(done)
            place = os.path.realpath(row.get("file", path))
            # A library outside of the project keeps its own path.
            place = os.path.relpath(place, side.folder) if place.startswith(side.folder + os.sep) else place
            if place.endswith(changes.ENTRY):
                # The mistake is in how the file is imported.
                return told(side, next(iter(file.values())), cover.worded(row), code=row.get("code"))
            return told(side, place, detail(row, side.files.get(place) or self.project.now[True].get(place, b"")), row.get("line"), row.get("column"), 2 * (row.get("category") == "syntax"), row.get("start"), row.get("end"),
                        **{key: row[key] for key in ("code", "expected", "actual", "argument") if key in row})
        with work.versions(before, now) as (_, _, plans):
            if dead := next((problem for side in (work.new, work.old) for problem in side.broken.values() if not problem.module), None):
                # That's no mistake in the file. The compiler itself failed, and it may work next time.
                raise dead
            for row in work.unchecked:
                # Where imports start doesn't matter for a syntax error.
                if row["version"] == "after" and (row["file"] in work.new.broken or mine(row["file"])):
                    if row["blocks"] and (found := unreadable(work.new, row["file"])):
                        tell(found, unreadable(work.old, row["file"]))
                    else:
                        unchecked.append({"file": row["file"], "message": row["message"]})
            unchecked += [{"file": self.project.label(path), "message": message} for path, message in self.project.closed.items() if path.startswith(self.project.root.rstrip(os.sep) + os.sep)]
            waiting = []
            for key, (base, file) in plans[work.new].items():
                if isinstance(file, dict):
                    file = {item: path for item, path in file.items() if mine(path)}
                if not (file if isinstance(file, dict) else mine(os.path.relpath(file, work.new.folder))):
                    continue
                # A file that nothing can import became a program of its own.
                alone = isinstance(key, tuple) and not isinstance(file, dict)
                waiting.append((os.path.relpath(file, work.new.folder) if alone or isinstance(key, str) else f"g{key[2]}", base, file, alone))
            while waiting:
                name, base, file, alone = waiting.pop(0)
                error = refused(work.new, name, base, file)
                if error and isinstance(file, dict) and len(file) > 1:
                    # One of these files is wrong, or they can't be imported together. That's no mistake.
                    waiting += [(f"{name}_{index}", base, {item: path}, False) for index, (item, path) in enumerate(file.items())]
                    continue
                paths = set(file.values()) if isinstance(file, dict) else {name}
                checked |= paths
                if error:
                    old = file if isinstance(file, dict) else os.path.join(work.old.folder, name)
                    if compare and alone and name in work.old.files and not any(old == one for _, one in plans[work.old].values()):
                        with open(old, "ab") as end:
                            end.write(b"\nfn main()->Unit = ()\n")
                    was, there = None, {path for path in paths if path in work.old.files}
                    if compare and there == paths:
                        first = work.old.base(min(paths))[0]
                        first = base if first is None else first
                        was = refused(work.old, name, first, old)
                        if not was and first != base:
                            # The folder where imports start on disk explains more than another guess.
                            error = refused(work.new, name, first, file)
                    if error:
                        tell(error, was, min(paths))
            files = set().union(*(work.new.base(path)[1] or () for path in checked))
            unused = {}
            for path, name in self.unused(work, files):
                unused.setdefault(path, []).append(name)
            unchecked += [{"file": path, "message": f"the compiler skips generic functions that nothing uses: {receipt.listed(names, 10)}", **({} if compare else {"unused": names})} for path, names in unused.items()]
        return problems, [row for index, row in enumerate(unchecked) if row not in unchecked[:index]], sorted(checked)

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

    def changes(self, base=None, head=None, strict=False, entry=(), suite=None):
        for name in (base, head):
            if name is not None and (name.startswith("-") or not name):
                raise Problem("usage", f"{name or 'an empty name'} is not a Git revision")
        result = self.answer("changes", *(f"--entry={self.project.slop(name)}" for name in entry), *([f"--suite={self.suite(suite)}"] if suite else []), "--",
                             *([base or "HEAD"] if base or head else []), *([head] if head else []))
        text = "\n".join(changes.lines(result, untested="Tests and coverage weren't compared. Pass suite to include them."))
        gate = f"\n\nslop changes --strict {'passes' if result['passed'] else 'fails'}."
        return self.plain(text) + (gate if strict else ""), {**result, **({"strict": "passes" if result["passed"] else "fails"} if strict else {})}


# What the client sees

def text(description, **more):
    return {"type": "string", "description": description, **more}


def flag(description):
    return {"type": "boolean", "description": description}


def words(description):
    return {"type": "array", "items": {"type": "string"}, "description": description}


FORMAT = text("text (default, much shorter) or json", enum=["text", "json"])
SUITE = "Path of a test suite. This runs the project's programs"
FILE = "Path of a Slop file, from the root. If it's unique, its end is enough"
TOOLS = {
    "slop_outline": ("List the types and functions of a Slop file, folder or project, with signatures, effects and contracts but no bodies. Start here in unknown code.",
                     {"path": text("File or folder (default: the whole project)"), "effects": flag("Also infer effects that aren't declared (default: only for a single file)")}, ()),
    "slop_focus": ("Show the source of functions or types by name, with the types and signatures that they use, their imports and what's declared nearby. You don't need to know the file. "
                   "Pass all names you need at once. What this session already showed isn't repeated unless it changed.",
                   {"symbols": {**words("Names, such as [\"parse\", \"Reply\", \"eval.slop.split\"]. The end of a file's path can come first"), "minItems": 1, "maxItems": 100},
                    "file": text("Only look in this file. std/ names a file of the standard library"),
                    "context": flag("Also show what they use and what's nearby (default: true)"), "include_seen": flag("Repeat what this session already showed, if you no longer have it"),
                    "callers": flag("Also list what uses each one"), "suite": text(SUITE + ". Also list the branches that no test reaches")}, ("symbols",)),
    "slop_refs": ("Find the declaration of a name and every reference to it. Follows imports and scopes, so there are no false matches as with grep.",
                  {"symbol": text("NAME, or OWNER.NAME for a field, variant, parameter or local"), "file": text("A file that declares or uses it. Only needed if the name isn't unique"),
                   "line": {"type": "integer", "minimum": 1, "description": "A line where the name appears in file"}, "callers": flag("List the functions that use it instead of each place")}, ("symbol",)),
    "slop_holes": ("For each _ in a file, show the type that's needed there and what fits. The compiler has checked every suggestion.", {"file": text(FILE), "all": flag("Try every function that could fit, however many there are")}, ("file",)),
    "slop_rename": ("Rename a declaration and everything that refers to it, in all files. A dry run by default. To write the files, pass dry_run false and the revision from the dry run.",
                    {"symbol": text("NAME, or OWNER.NAME for a field, variant, parameter or local"), "new_name": text("The new name"), "file": text("A file that declares or uses it"),
                     "line": {"type": "integer", "minimum": 1}, "column": {"type": "integer", "minimum": 1}, "dry_run": flag("Default: true"),
                     "revision": text("What the dry run gave you")}, ("symbol", "new_name")),
    "slop_preview_edit": ("Check edits before you save them: types, ownership and effects in every program that uses the files. Shows the first mistake in each. Never writes to the project.",
                          {"edits": {"type": "array", "minItems": 1, "maxItems": 100, "items": {"type": "object", "additionalProperties": False, "required": ["file"], "properties": {
                              "file": text("Path of a Slop file, from the root"), "revision": text("The file's revision from slop_outline or slop_focus. Leave it out for a new file"),
                              "content": text("The whole new file"), "old_text": text("Text that appears exactly once"), "new_text": text("What replaces old_text"),
                              "symbol": text("A function"), "body": text("Its new body, the part after =")}}},
                           "prove": flag("Also compare effects, contracts and proofs with the files on disk, like slop_changes. Slower")}, ("edits",)),
    "slop_receipt": ("Check a program in every way: types, proofs, generated inputs and, with a suite, tests. Says what each check found, assumed or left out.",
                     {"file": text("A program, with a main"), "suite": text(SUITE), "skip": {"type": "array", "items": {"type": "string", "enum": ["proof", "tests", "inputs"]}, "description": "Checks to leave out"}}, ("file",)),
    "slop_changes": ("Show what the uncommitted edits, or two Git revisions, do to effects, contracts, proofs and signatures. Lines with ! are regressions or couldn't be checked, and make strict fail. Use it before you finish.",
                     {"base": text("The old revision (default: HEAD)"), "head": text("The new revision (default: the files on disk)"), "strict": flag("Say whether the CI gate would fail"),
                      "entry": words("Only check these programs"), "suite": text(SUITE)}, ()),
}
for _, properties, _ in TOOLS.values():
    properties["format"] = FORMAT
# Only code may contain zero bytes. The compiler says what's wrong with them.
CODE = {"content", "old_text", "new_text", "body"}
WRITES, RUNS = {"slop_rename"}, {"slop_focus", "slop_receipt", "slop_changes"}
INSTRUCTIONS = """Slop's own tools, checked by its compiler. Prefer them to grep and cat for .slop files. Find code with slop_outline, slop_focus and slop_refs. \
Pass the revision you got to slop_preview_edit, which checks an edit before you save it. When you're done, run slop_changes. \
A report without regressions isn't a proof: read what it says under Not checked and Assumed."""


def listed():
    rows = []
    for name, (description, properties, required) in TOOLS.items():
        rows.append({"name": name, "description": description,
                     "inputSchema": {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False},
                     "annotations": {"readOnlyHint": name not in WRITES | RUNS, "destructiveHint": name in WRITES | RUNS, "openWorldHint": name in RUNS}})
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
        for name in schema["required"]:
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

    def __init__(self, project, input, output):
        self.tools, self.input, self.output = Tools(project), input, output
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
            wanted, self.tools.seen = params.get("protocolVersion"), {}
            self.reply(id, {"protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0], "capabilities": {"tools": {"listChanged": False}},
                            "serverInfo": {"name": "slop", "title": "Slop", "version": "0.1.0"}, "instructions": INSTRUCTIONS})
        elif method == "ping":
            self.reply(id, {})
        elif method == "tools/list":
            self.reply(id, {"tools": listed()})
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
            if self.current == id:
                self.tools.stop()

    def call(self, name, arguments):
        """The result of a tool. A tool that fails gives an answer too, so the agent can read why."""
        description, properties, required = TOOLS[name]
        arguments, form, choices, project = dict(arguments), arguments.get("format"), None, self.tools.project
        try:
            fits(arguments, {"type": "object", "properties": properties, "required": required}, "the call")
            arguments.pop("format", None)
            tool = getattr(self.tools, name.removeprefix("slop_"))
            again, self.tools.shown = arguments.pop("include_seen", False), {}
            if name in ("slop_outline", "slop_focus", "slop_refs") and not arguments.get("suite"):
                answer, data = project.remember(lambda: tool(**arguments), name, arguments)
            else:
                project.look()
                answer, data = tool(**arguments)
            if form != "json" and name == "slop_focus":
                answer = self.tools.focused(answer, again)
            elif form != "json" and name == "slop_outline":
                answer, full = answer
                if full:
                    self.tools.shown = {(entry["file"], row["name"]): self.tools.words(row) for entry in data["files"] for row in entry.get("declarations", ())}
            if form == "json":
                data = project.short(data)
                answer = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
                if len(answer) > OBJECT:
                    raise Problem("too_long", f"this answer has {len(answer)} characters. Ask for less at once, or for text")
                return {"content": [{"type": "text", "text": answer}], "structuredContent": data, "isError": False}
        except Problem as problem:
            code, answer, choices = problem.code, self.tools.said(problem), problem.details.get("choices")
        except (OSError, RecursionError, UnicodeError, MemoryError) as error:
            why = f"{project.label(os.fsdecode(error.filename)) + ': ' if error.filename else ''}{error.strerror}" if isinstance(error, OSError) and error.strerror else str(error) or "there isn't enough memory"
            code, answer = "failed", f"slop couldn't answer: {why}"
        else:
            if len(answer) > ANSWER:
                self.tools.shown = {}
                end = answer.rfind("\n", 0, ANSWER)
                # One long line can be nearly the whole answer.
                end = end if end > ANSWER - 2000 else ANSWER
                left = answer.count("\n", end)
                answer = f"{answer[:end]}\n\nThis is only the start. {changes.number(left, 'more line')} didn't fit. Ask for less at once."
            return {"content": [{"type": "text", "text": answer}], "isError": False}
        return {"content": [{"type": "text", "text": answer}], "isError": True,
                **({"structuredContent": {"error": code, "message": answer, **({"choices": project.short(choices)} if choices else {})}} if form == "json" else {})}

    def serve(self):
        try:
            self.answers()
        finally:
            self.done.set()

    def answers(self):
        """Answer calls until there are no more."""
        while (row := self.waiting.get()) is not None:
            id, name, arguments = row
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
                try:
                    self.reply(id, result)
                except (OSError, ValueError):
                    # The client is gone.
                    os.kill(os.getpid(), signal.SIGTERM)
                    return
            # Programs point at themselves, so they're garbage now. The parsed files stay, and nobody has to look at them again.
            self.tools.work = result = None
            gc.collect()
            gc.freeze()

    def lines(self):
        """The lines of the input, or None in place of one that's too long."""
        kept, long = bytearray(), False
        for data in arriving(self.input.fileno()):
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
            reader = select.poll()
            reader.register(self.output, 0)
            while not self.done.wait(.2):
                if reader.poll(0):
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
        for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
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
    args = parser.parse_args()
    if 0 in closed or 1 in closed:
        say("standard input and output must be open", name)
        return None
    # Only answers go to standard output. Whatever else prints something, also in another process, writes to standard error.
    input, output = os.fdopen(os.dup(0), "rb", 0), os.fdopen(os.dup(1), "wb")
    # A slow client isn't gone.
    os.set_blocking(output.fileno(), True)
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)
    os.dup2(2, 1)
    # Trees can be deep. Python would look for garbage in all of them again and again, so the server says when.
    threading.stack_size(256 * 1024 * 1024)
    gc.disable()
    return args, input, output


def main():
    parser = argparse.ArgumentParser(prog="slop mcp", description=__doc__)
    parser.add_argument("--root", metavar="DIR", default=".", help="the project. No tool reads or writes other files, except the standard library (default: the current folder)")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to use")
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
        Server(project, input, output).run()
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
