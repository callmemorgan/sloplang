"""Give an editor Slop's compiler and tools through the Language Server Protocol, over standard input and output."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
import contextlib
from copy import copy
import ctypes
import difflib
import gc
import json
import os
import queue
import re
import shutil
import signal
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, unquote_to_bytes

import changes
import cover
from cover import Commands
from edits import above
import fmt
from focus_names import large
import mcp_server
from mcp_server import LONGEST, SURROGATE, TOP, Project, Refused, Tools, arriving
import names
from names import Binding, Problem
import receipt
import refs
from rename import choose, joined, load, permit, repository, spelling

# Check a single edit promptly. Give a burst of keystrokes more time to settle.
PAUSE, TYPING = .1, .2
# The longest header of a message, the most suggestions for a hole, and after how many answers to look for garbage.
HEADER, FITS, SWEEP = 4096, 200, 40
# How often to look whether the copy of a project is still there, in seconds.
HOUR = 3600
# How many earlier versions of an open file to keep, until one of them could be read.
OLDER = 16
# How often to try again after a check that failed.
TRIES = 5
# How many pairs of lines to compare at most. More than this takes too long.
MATCHED = 1_000_000
SYMBOLS = {"function": 12, "record": 23, "union": 10, "callback type": 11, "variant": 22, "field": 8}
COMPLETIONS = {"function": 3, "variant": 20, "local": 6, "parameter": 6, "field": 5, "literal": 12}
ERROR, WARNING, INFORMATION, HINT = 1, 2, 3, 4
CANCELLED, MODIFIED, FAILED, EARLY = -32800, -32801, -32803, -32002
# What the verifier has to prove in a file, apart from what it checks everywhere.
PROMISES = re.compile(rb"\b(?:requires|ensures|invariant|decreases|prove|assert)\b")
WORD = re.compile(rb"\w")
IMPORT = re.compile(rb"use [^\n]*\.\{x\}\n")
END = re.compile(rb"\r\n|\n|\r")
HEAD = re.compile(rb"\s*(?:pub\s+)?(?:fn|type)\s+(\w+)")
# The compiler and the verifier only take whole programs.
MAIN = b"\nfn main()->Unit = ()\n"

TRIM = getattr(ctypes.CDLL(None), "malloc_trim", None)


def say(text):
    mcp_server.say(text, "slop lsp")


# Positions

class Lines:
    """Where the lines of a text start. For an editor, a line can also end with CR alone."""

    def __init__(self, source):
        self.source, self.starts = source, [0, *(end.end() for end in END.finditer(source))]

    def place(self, offset, unit):
        line = bisect_right(self.starts, offset) - 1
        text = self.source[self.starts[line]:offset]
        return {"line": line, "character": len(text) if unit == "utf-8" or text.isascii() else width(text.decode(errors="surrogateescape"), unit)}

    def offset(self, place, unit):
        """The byte at a position. A line or a column that doesn't exist means the nearest one that does."""
        line, character = coordinates(place)
        if line >= len(self.starts):
            return len(self.source)
        start = self.starts[line]
        return start + column(self.source[start:self.starts[line + 1] if line + 1 < len(self.starts) else None], character, unit)

    def range(self, start, end, unit):
        return {"start": self.place(start, unit), "end": self.place(end, unit)}


def coordinates(place):
    """The line and the character of a position."""
    line, character = (place.get(key) if isinstance(place, dict) else None for key in ("line", "character"))
    if any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in (line, character)):
        raise Refused(-32602, "a position needs a line and a character")
    return line, character


def column(line, character, unit):
    """The byte of a line where a character starts."""
    line = line.rstrip(b"\r\n")
    if unit == "utf-8" or line.isascii():
        character = min(character, len(line))
        while 0 < character < len(line) and line[character] & 0xC0 == 0x80:
            character -= 1
        return character
    # An unreadable byte on disk still occupies just one byte when we turn a position back into an offset.
    shown, count = line.decode(errors="surrogateescape"), 0
    for index, one in enumerate(shown):
        count += width(one, unit)
        if count > character:
            return len(shown[:index].encode(errors="surrogateescape"))
    return len(line)


def edited(source, edits, unit):
    """A text after some edits, each of them in the text that the last one left. Many can come at once, so this doesn't look at the whole text for each."""
    rows = split(source)
    for start, end, text in edits:
        places = []
        for line, character in sorted((start, end)):
            row = min(line, len(rows) - 1)
            places.append((row, column(rows[row], character, unit) if row == line else len(rows[row])))
        (first, left), (last, right) = sorted(places)
        # A CR and an LF can come together, so the lines around the edit count too.
        low, high = max(0, first - 1), min(len(rows), last + 2)
        new = split(b"".join(rows[low:first]) + rows[first][:left] + text + rows[last][right:] + b"".join(rows[last + 1:high]))
        # Only the last line of a text can be empty.
        rows[low:high] = new if high == len(rows) or new[-1] else new[:-1]
    return b"".join(rows)


def split(source):
    lines = source.splitlines(True)
    return [*lines, b""] if not lines or lines[-1][-1:] in (b"\n", b"\r") else lines


def width(text, unit):
    return len(text) + (sum(one > "\uffff" for one in text) if unit == "utf-16" else 0)


def shared(before, after):
    """How many bytes two texts have in common at the start, or how many lines two lists of them."""
    low, high = 0, min(len(before), len(after))
    while low < high:
        middle = (low + high + 1) // 2
        if before[low:middle] == after[low:middle]:
            low = middle
        else:
            high = middle - 1
    return low


def pieces(source):
    """The lines of a text, and where each one starts."""
    lines, starts = source.splitlines(True), [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    return lines, starts


def alike(old, new):
    """The lines that two versions of a file have in common, in order: where they were, where they are, and how many. Many functions have equal lines, so this looks for the declarations first,
    then for lines that are only there once, and compares the rest. A count of 0 is on both sides of a declaration that has a new first line."""
    keys, found, waiting, left = [[(head[1],) if (head := HEAD.match(line)) else line for line in lines] for lines in (old, new)], [], [(0, len(old), 0, len(new))], MATCHED

    def once(start, end, side, heads):
        """The lines that are only there once, by what they say."""
        count = Counter(keys[side][start:end])
        return {key: index for index, key in enumerate(keys[side][start:end], start) if count[key] == 1 and isinstance(key, tuple) == heads}
    while waiting:
        a, b, c, d = waiting.pop()
        first = shared(old[a:b], new[c:d])
        last = shared(old[a + first:b][::-1], new[c + first:d][::-1])
        heads = [index for index in range(a, b) if isinstance(keys[0][index], tuple)]
        if first < max(b - a, d - c) and heads:
            # The end of one function can look like the end of another one, so only trust whole ones here.
            first = next((index - a for index in reversed(heads) if index < a + first), first)
            last = next((b - index for index in heads if index >= b - last), 0)
        chain = ()
        for declared in (True, False):
            if not chain and first + last < min(b - a, d - c):
                here, there = once(a + first, b - last, 0, declared), once(c + first, d - last, 1, declared)
                chain = increasing([(index, there[key]) for key, index in here.items() if key in there])
        if not chain:
            first = shared(old[a:b], new[c:d])
            last = shared(old[a + first:b][::-1], new[c + first:d][::-1])
        found += [(a, c, first), (b - last, d - last, last)]
        a, b, c, d = a + first, b - last, c + first, d - last
        for one, two in chain:
            waiting.append((a, one, c, two))
            found += [(one, two, 1)] if old[one] == new[two] else [(one, two, 0), (one + 1, two + 1, 0)]
            a, c = one + 1, two + 1
        if chain:
            waiting.append((a, b, c, d))
        elif (b - a) * (d - c) <= left:
            left -= (b - a) * (d - c)
            found += [(a + one, c + two, count) for one, two, count in difflib.SequenceMatcher(None, old[a:b], new[c:d], False).get_matching_blocks()[:-1]]
    return sorted(found)


def increasing(pairs):
    """The longest part of some pairs, in order of the first number, in which the second one grows too."""
    ends, rows, before = [], [], {}
    for pair in pairs:
        place = bisect_left(ends, pair[1])
        ends[place:place + 1], rows[place:place + 1] = [pair[1]], [pair]
        before[pair] = rows[place - 1] if place else None
    found, pair = [], rows[-1] if rows else None
    while pair:
        found.append(pair)
        pair = before[pair]
    return found[::-1]


def common(one, two):
    """How many bytes two texts have in common at the start, without half of a word."""
    size = shared(one, two)
    if WORD.match(one, size) or WORD.match(two, size):
        while size and WORD.match(one, size - 1):
            size -= 1
    return size


class Change:
    """What two versions of a file have in common."""

    def __init__(self, before, after):
        self.after, same, (less, more) = len(after), [], sorted((before, after), key=len)
        first, last = shared(before, after), shared(before[::-1], after[::-1])
        if simple := first + last >= len(less):
            # Something was only added or only taken out. If that can have been at several places, it was a whole line, or at least no part of a word.
            places = range(first, len(less) - last - 1, -1)
            left = next((place for place in places if not place or less[place - 1:place] == b"\n"), None)
            if left is None:
                left = next((place for place in places if not any(at and WORD.match(text, at - 1) and WORD.match(text, at) for text, at in ((less, place), (more, place), (more, len(more) - len(less) + place)))), first)
            right = len(less) - left
            same = [(0, 0, left), (len(before) - right, len(after) - right, right)]
        (old, was), (new, now) = (pieces(text) for text in (before, after)) if not simple else (((), (0,)), ((), (0,)))
        a = c = 0
        for i, j, count in [*alike(old, new), (len(old), len(new), 0)]:
            # What changed in between. If there are as many lines as before, each of them has its own counterpart.
            for p, q, r, s in [(a + one, a + one + 1, c + one, c + one + 1) for one in range(i - a)] if i - a == j - c else [(a, i, c, j)]:
                one, two = before[was[p]:was[q]], after[now[r]:now[s]]
                left = common(one, two)
                right = common(one[left:][::-1], two[left:][::-1])
                same += [(was[p], now[r], left), (was[q] - right, now[s] - right, right)]
            same.append((was[i], now[j], was[i + count] - was[i]))
            a, c = i + count, j + count
        # Each part that's the same: where it was, where it is, and how long it is. They have the same order in both versions.
        self.same = [part for part in same if part[2]]
        self.starts = [part[0] for part in self.same]

    def part(self, offset):
        """The part that a byte is in or comes right after, or None, and the one that comes next."""
        index = bisect_right(self.starts, offset)
        return self.same[index - 1] if index and offset <= sum(self.same[index - 1][::2]) else None, self.same[index] if index < len(self.same) else None

    def carry(self, start, end=None):
        """Where a place or a range is in the new version, or None if it's in a part that changed."""
        first = self.part(start)[0]
        if first and end is None:
            return start + first[1] - first[0]
        last = self.part(end - 1)[0] if first and end > start else first
        if not first or not last or start < end and (start == sum(first[::2]) or end > sum(last[::2])):
            return None
        return start + first[1] - first[0], end + last[1] - last[0]

    def around(self, start, end):
        """Like carry, but if a side of a range has changed, this goes on to the next part that hasn't."""
        first, last = self.part(start)[0], self.part(end - 1)
        left = start + first[1] - first[0] if first else None
        if last[0] and end <= sum(last[0][::2]):
            right = end + last[0][1] - last[0][0]
        else:
            right = last[1][1] if last[1] else self.after
        return left, right


def intact(before, start, end, after, place):
    """Whether a name is still the same whole name at its new place."""
    first, last = place
    return before[start:end] == after[first:last] and not WORD.match(after[last:last + 1]) and not (first and WORD.match(after[first - 1:first]))


def rewritten(before, after, unit):
    """The edits that turn one text into another. Small ones keep the cursor where it is."""
    lines, edits, (old, starts), (new, _) = Lines(before), [], pieces(before), pieces(after)
    a = c = 0
    for i, j, count in [*(row for row in alike(old, new) if row[2]), (len(old), len(new), 0)]:
        if a < i or c < j:
            edits.append({"range": lines.range(starts[a], starts[i], unit), "newText": b"".join(new[c:j]).decode(errors="replace")})
        a, c = i + count, j + count
    return edits


# The project

class Document:
    """One version of an open file. Only its path can change, because a link can lead somewhere else later."""

    def __init__(self, uri, path, version, source, opened, older=()):
        self.uri, self.path, self.source, self.opened = uri, path, source, opened
        self.version = version if type(version) is int else None
        # The versions before this one that nobody has read yet.
        self.older = older


class View(Project):
    """A private copy of a project's Slop files, with what's in the editor in place of what's on disk. The tools and the compiler read files, so it's a real folder."""

    def __init__(self, root, std_root, folder):
        self.disk, self.info = Project(root, std_root), None
        self.reader = Tools(self.disk)
        os.makedirs(folder)
        super().__init__(folder, self.disk.std)
        inside = os.path.relpath(self.disk.std, self.disk.root)
        self.inside = None if inside.split(os.sep)[0] == ".." else inside
        self.std = self.std_root = self.disk.std if self.inside is None else os.path.join(self.root, self.inside)
        self.library = self.disk.library
        # The files in the copy, the state that it was made from, what the names in it mean, the sources that are worth keeping parsed, and why a file is missing.
        self.have, self.seen, self.programs, self.kept, self.missing = {}, None, {}, set(), None
        # The last version of each open file that could be read, the files for which that comes from the disk, and the versions since then.
        self.good, self.borrowed, self.older = {}, set(), {}
        # When somebody last looked whether the copy is still there.
        self.counted = time.time()

    def enter(self):
        """Let the tools work in this copy, and not outside of it."""
        os.environ["SLOP_CONFINED"] = names.CONFINED = self.root

    def copied(self, path):
        """Where a file of the project is in the copy."""
        root = self.disk.root.rstrip(os.sep) + os.sep
        return os.path.join(self.root, path[len(root):]) if path.startswith(root) else path

    def real(self, path):
        return os.path.join(self.disk.root, path[len(self.root) + 1:]) if path.startswith(self.root + os.sep) else path

    def update(self, contents):
        """Bring the copy up to date with the disk and the open files."""
        self.enter()
        state, files = self.disk.look(), self.reader.files()
        files.update((os.path.relpath(path, self.disk.root), ("file", source)) for path, source in contents.items())
        if abs(time.time() - self.counted) > HOUR:
            # Some systems delete temporary files that are a few days old.
            self.counted = time.time()
            for path in [path for path in self.have if not os.path.lexists(os.path.join(self.root, path))]:
                self.seen = self.have.pop(path) and None
        if (state, files) == self.seen:
            return
        self.drop()
        if self.info != self.disk.info:
            if self.info:
                # Another compiler can read a file differently.
                for kept in (self.trees, self.known, self.items):
                    kept.clear()
            self.info = self.disk.info
        # The disk can have a link or a file now where the folder of an open file was. Nothing may be written through a link.
        now, self.seen, self.missing = {path: entry for path, entry in files.items() if not any(str(above) in files for above in Path(path).parents)}, None, None
        for path in [path for path, entry in self.have.items() if now.get(path) != entry]:
            del self.have[path]
            with contextlib.suppress(FileNotFoundError):
                os.unlink(os.path.join(self.root, path))
        for path, (kind, data) in sorted(now.items(), key=lambda row: row[1][0] == "link"):
            if path in self.have:
                continue
            target = os.path.join(self.root, path)
            try:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.isdir(target) and not os.path.islink(target):
                    # Only empty folders are left where a file belongs.
                    shutil.rmtree(target)
                if kind == "link":
                    os.symlink(os.fsdecode(data), target)
                else:
                    with open(target, "wb") as file:
                        file.write(data)
            except OSError as error:
                self.missing = f"cannot copy {path}: {error.strerror}"
                say(self.missing)
                continue
            self.have[path] = kind, data
        found = {os.path.join(self.root, path): data for path, (kind, data) in self.have.items() if kind == "file"}
        self.now = {False: found, True: self.disk.now[True] if self.inside is None else {path: data for path, data in found.items() if path.startswith(self.std + os.sep)}}
        self.closed = {self.root if path == self.disk.root else self.copied(path): why for path, why in self.disk.closed.items() if path not in contents}
        self.links = [(os.path.join(self.root, path), os.fsdecode(data)) for path, (kind, data) in self.have.items() if kind == "link"]
        self.good = {path: source for path, source in self.good.items() if path in contents or path in self.older}
        self.forget()
        # After a mistake, the next question tries again.
        self.seen = (state, files) if not self.missing else None

    def whole(self):
        """Without one of its files, a project would seem to be wrong."""
        if self.missing:
            raise Problem("not_copied", self.missing)

    def forget(self):
        """Keep only the files as they are now parsed, and the last readable version of each open one."""
        keep = {*self.now[False].values(), *self.now[True].values(), *self.good.values(), *(source for older in self.older.values() for source in older)}
        # Checks also parse an import of each file, and files with a main at the end. The imports are small and stay the same.
        gone = self.kept - keep | {source for source in self.trees if source not in keep and not IMPORT.fullmatch(source)}
        for kept in (self.trees, self.known):
            for source in gone:
                kept.pop(source, None)
        for key in [key for key in self.items if key[1] in gone]:
            del self.items[key]
        self.kept = keep

    def basis(self):
        """What a proof depends on."""
        return dict(self.have), self.now[True], self.info

    def reuse(self, path, source):
        """Keep the comparison data of intact declarations, even if an edit moved them to another line.

        The compiler still parses the entire file and checks all its callers. Only the words and shapes
        that slop changes collects for each declaration are independent of its surroundings.
        """
        old = self.good.get(path)
        name = os.path.relpath(path, self.disk.root)
        if old is None or old == source or (name, source) in self.items or (name, old) not in self.items:
            return
        rows = self.declarations(self.copied(path), source)
        if isinstance(rows, str):
            return
        known = {(item.public, old[item.node.start:item.node.end]): item for item in self.items[name, old]}
        file, items = names.File(name, source), []
        for row in rows:
            node = row.node
            previous = known.get((row.public, source[node.start:node.end]))
            if previous is None:
                items.append(changes.Item(name, file, node, row.public))
            else:
                item = copy(previous)
                item.node, item.line = node, file.position(node.start)[0]
                items.append(item)
        self.items[name, source] = items

    def link(self, folder):
        """Another copy, for a command that needs it to stay the same. New versions of a file don't change it, because they're new files."""
        for path, (kind, data) in self.have.items():
            target = os.path.join(folder, path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.link(os.path.join(self.root, path), target, follow_symlinks=False)

    def readable(self, contents, older=None):
        """The open files, with the last version that could be read in place of one with a syntax error. The versions before it can help, because nobody may have looked at them."""
        found, looked, self.older = {}, False, older or {}

        def legible(path, source):
            self.kept.add(source)
            return not isinstance(self.declarations(self.copied(path), source), str)
        for path, source in contents.items():
            good, best = self.good.get(path), source if legible(path, source) else None
            borrowed = good is None or path in self.borrowed
            if best is None:
                past = [*self.older.get(path, ())]
                if good in past:
                    past = past[len(past) - past[::-1].index(good):]
                best = next((text for text in [*reversed(past), *(() if borrowed else (good,))] if legible(path, text)), None)
            if best is not None:
                self.borrowed.discard(path)
            elif borrowed:
                # It was opened like this. What's on disk may be readable.
                if not looked:
                    self.disk.look()
                    looked = True
                saved = self.disk.now[False].get(path)
                if saved is not None and legible(path, saved):
                    best = saved
                    self.borrowed.add(path)
            if best is None and good is not None and not isinstance(self.known.get(good), str):
                # What was on the disk is gone, or the compiler itself failed.
                best = good
            self.good[path] = best
            if best is None:
                del self.good[path]
            found[path] = source if best is None else best
        return found

    def source(self, path):
        return next((self.now[library][path] for library in (False, True) if path in self.now[library]), None)

    def drop(self):
        """Forget what the names in the last state meant."""
        for program, _ in self.programs.values():
            for module in program.modules.values():
                # The names point at the file that they're in, so nothing else would free them soon.
                module.clear()
        self.programs = {}

    def load(self, path):
        """The names in a file, with everything that it imports."""
        if path not in self.programs:
            self.programs[path] = load(SimpleNamespace(file=path, root=None, std_root=self.std, trees=self.trees))
        return self.programs[path]


class Patient(Commands):
    """Commands of a check. Questions come first."""

    def __init__(self, others):
        super().__init__()
        self.others = others

    def run(self, command, folder=None, input=None, group=False):
        self.others()
        return super().run(command, folder, input, group)


class Checks(Tools):
    """The tools that check a project in the background."""

    def __init__(self, project, others):
        super().__init__(project)
        self.others = others

    def begin(self):
        with self.lock:
            self.commands, self.work, self.stopped = Patient(self.others), None, False

    def answer(self, tool, *arguments):
        """What a slow tool says. Questions don't wait for it."""
        found = []

        def work():
            try:
                found.append(super(Checks, self).answer(tool, *arguments))
            except Exception as error:  # noqa: BLE001
                found.append(error)
        others, self.commands.others = self.others, lambda: None
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        try:
            while thread.is_alive():
                thread.join(.02)
                # A question about another project changes the folder that a new command can work in.
                if self.commands.running:
                    others()
        except BaseException:
            self.stop()
            thread.join()
            raise
        self.commands.others = others
        if isinstance(found[0], Exception):
            raise found[0]
        return found[0]


def moved(path, root, folder):
    """A path of one copy in another one."""
    return folder + path[len(root):] if (path + os.sep).startswith(root + os.sep) else path


def spelled(type):
    """A type like in the source, or None if a part of it isn't known."""
    if type is None:
        return None
    name, given = type
    name, given = name.name if isinstance(name, Binding) else name, [spelled(one) for one in given]
    if None in given or not isinstance(name, str) or not re.fullmatch(r"\w+", name) or name in ("plain", "number", "integer"):
        return None
    return f"fn({','.join(given[:-1])})->{given[-1]}" if name == "fn" else name + (f"[{','.join(given)}]" if given else "")


def messages(pieces, refuse):
    """The body of each message. Its length comes in a header before it."""
    kept, length, skip = bytearray(), None, 0
    for data in pieces:
        kept += data
        while True:
            if skip:
                # Don't keep what's too long to read.
                gone = min(skip, len(kept))
                del kept[:gone]
                skip -= gone
            if length is None:
                end = kept.find(b"\r\n\r\n")
                if end < 0 and len(kept) <= HEADER:
                    break
                if not 0 <= end <= HEADER:
                    # There's no way to tell where the next message starts.
                    refuse(-32700, f"the header of a message can have at most {HEADER} bytes")
                    return
                found = re.findall(rb"(?im)^content-length[ \t]*:[ \t]*(\d{1,15})[ \t]*\r?$", bytes(kept[:end]))
                del kept[:end + 4]
                if len(set(found)) != 1:
                    refuse(-32700, "a message needs one Content-Length in its header")
                elif int(found[0]) > LONGEST:
                    skip = int(found[0])
                    refuse(-32600, f"a message can have at most {LONGEST} bytes")
                else:
                    length = int(found[0])
                continue
            if len(kept) < length:
                break
            body = bytes(kept[:length])
            del kept[:length]
            length = None
            yield body


def sentence(text):
    return f"{text[:1].upper()}{text[1:]}{'' if text.endswith('.') else '.'}"


def limited(view, path):
    """Why only the syntax of a file can be checked, or None."""
    if joined(path):
        return "Slop only checked the syntax of this file, because it's built into one unit with other files that don't import it."
    if view.inside == ".":
        return "Slop only checked the syntax of this file, because this folder is the standard library itself. Open the folder above it to check everything."
    return None


def buffer(path, documents):
    """The open file with some path. If it's open twice, the last one counts."""
    return next((one for one in reversed(documents.values()) if one.path == path), None)


def member(value, *path, kind=str):
    """A part of what the client sent, or an error if it isn't there."""
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    if not isinstance(value, kind) or kind is int and isinstance(value, bool):
        raise Refused(-32602, f"{'.'.join(path)} is missing, or it isn't what it should be")
    return value


def asked(value, *path):
    """An option of the client, or None."""
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def below(path, folder):
    """The part of a path that comes after a folder, or None if it's somewhere else."""
    folder = folder.rstrip(os.sep) + os.sep
    return path[len(folder):] if path.startswith(folder) else None


def hidden(rest):
    """Whether a part of a path starts with a dot."""
    return any(part.startswith(".") for part in rest.split(os.sep))


class Proof(SimpleNamespace):
    """What came out for a saved file: the project, what it depends on, the clauses that don't hold, the generic functions that this file doesn't use, and those that it does. The places are paths, because an editor can spell a URI in several ways."""


class Server(mcp_server.Server):
    """Reads messages in one thread and answers in another. Checks run in the second one too, but questions come first."""

    def __init__(self, input, output, folder, args):
        # Every question starts with the project of its file.
        super().__init__(None, input, output)
        self.folder, self.args = folder, args
        self.disconnected = False
        self.state, self.left, self.unit, self.client = "new", 1, "utf-16", {}
        # The folders in the editor as it spells them, and where links lead from there now.
        self.folders, self.real = [os.path.abspath(args.root)] if args.root else [], []
        self.contracts, self.sent = args.contracts, 0
        # The open files by their URI. The answering thread only sees copies of this.
        self.documents = {}
        # When the next check starts, how many changes there have been, and the saved files to prove, with their contents.
        self.due, self.edits, self.saved, self.checking = None, 0, {}, None
        # How often checks have failed since the last change, what the last one failed for, how many files have been opened, and which messages the user has seen.
        self.failures, self.failing, self.opens, self.told_once, self.telling = 0, set(), 0, set(), threading.Lock()
        self.views, self.homes, self.tasks, self.published, self.proofs = {}, {}, {}, {}, {}
        # The proofs that failed, with the text and how often.
        self.attempts = {}
        self.blank, self.answered, self.copies, self.fresh, self.looked = None, 0, 0, False, set()

    # Messages

    def send(self, message):
        body = SURROGATE.sub("\ufffd", json.dumps(message, ensure_ascii=False, separators=(",", ":"))).encode()
        with self.writing:
            self.output.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
            self.output.flush()

    def notify(self, method, params):
        with self.telling:
            # After the answer to shutdown, an editor doesn't expect anything.
            if self.state == "ready":
                self.send({"jsonrpc": "2.0", "method": method, "params": params})

    def messages(self):
        for body in messages(arriving(self.input.fileno(), self.alone), lambda code, message: self.refuse(None, code, message)):
            yield from self.decoded(body)
            if self.state == "gone":
                return
        if self.alone():
            # Pipes inherited by another process don't mean that the editor can still use a pending answer.
            self.notice("exit", {})
            return
        # Whoever only closes the input can still wait for answers, but not for a check.
        self.disturb(None)

    def alone(self):
        """Whether the editor has died without telling. Some keep the pipes open in another process."""
        process = self.client.get("process")
        if process is None:
            return False
        try:
            os.kill(process, 0)
        except ProcessLookupError:
            return True
        except (OSError, OverflowError):
            pass
        return False

    def request(self, id, method, params):
        if method == "initialize":
            if self.state != "new":
                raise Refused(-32600, "this server is already in use")
            answer = self.initialize(params)
            self.state = "ready"
            self.reply(id, answer)
        elif self.state == "new":
            raise Refused(EARLY, "send initialize first")
        elif self.state == "done":
            raise Refused(-32600, "this server is shutting down")
        elif method == "shutdown":
            self.disturb(None)
            with self.telling:
                self.state, self.left = "done", 0
            self.reply(id, None)
        elif method in ANSWERS:
            with self.lock:
                if id in self.open:
                    raise Refused(-32600, "another request with this id isn't done yet")
                self.open.add(id)
            self.waiting.put((id, method, params, dict(self.documents)))
        else:
            raise Refused(-32601, f"there is no method {method}")

    def notice(self, method, params):
        if method == "exit":
            # Nobody waits for answers any more.
            self.state = "gone"
            with self.lock:
                self.due, self.ending = None, True
                for tools in (self.checking, self.tools):
                    if tools:
                        tools.stop()
        elif self.state == "ready" and method in NOTICES:
            try:
                NOTICES[method](self, params)
            except Refused as error:
                say(f"{method}: {error}")

    def handle(self, message):
        if isinstance(message, dict) and "method" not in message and ("result" in message or "error" in message):
            # The answer to a request of ours.
            return
        if isinstance(message, dict) and message.get("params", 0) is None:
            # Many editors write this when there are none.
            del message["params"]
        try:
            super().handle(message)
        except (AttributeError, TypeError, ValueError, OverflowError) as error:
            # Something in it has the wrong type. That mustn't end the session.
            say(f"{str(asked(message, 'method'))[:50]}: {type(error).__name__}: {error}")
            if "id" in message:
                self.refuse(message["id"], -32602, "something in this message isn't what it should be")

    def initialize(self, params):
        process = params.get("processId")
        self.client = {"process": process if isinstance(process, int) and not isinstance(process, bool) and process > 1 else None}
        if self.alone():
            # In a container, the editor's process can be somewhere else.
            self.client["process"] = None
        can = params.get("capabilities")
        offered = asked(can, "general", "positionEncodings")
        self.unit = "utf-8" if isinstance(offered, list) and "utf-8" in offered else "utf-16"
        self.client.update({
            "links": asked(can, "textDocument", "documentSymbol", "hierarchicalDocumentSymbolSupport") is True,
            "changes": asked(can, "workspace", "workspaceEdit", "documentChanges") is True,
            "markdown": not isinstance(form := asked(can, "textDocument", "hover", "contentFormat"), list) or "markdown" in form,
            "watch": asked(can, "workspace", "didChangeWatchedFiles", "dynamicRegistration") is True,
            "prepare": asked(can, "textDocument", "rename", "prepareSupport") is True})
        if not self.args.root:
            folders = params.get("workspaceFolders")
            uris = [asked(one, "uri") for one in folders] if isinstance(folders, list) else [params.get("rootUri")]
            self.add([uri for uri in uris if isinstance(uri, str)])
            if not self.folders and isinstance(params.get("rootPath"), str) and os.path.isdir(params["rootPath"]):
                self.folders.append(os.path.abspath(params["rootPath"]))
        self.contracts = self.contracts or asked(params, "initializationOptions", "contracts") is True
        return {"serverInfo": {"name": "slop", "version": "0.1.0"}, "capabilities": {
            "positionEncoding": self.unit, "textDocumentSync": {"openClose": True, "change": 2, "save": {"includeText": False}},
            "hoverProvider": True, "definitionProvider": True, "referencesProvider": True, "documentSymbolProvider": True, "documentFormattingProvider": True,
            "renameProvider": {"prepareProvider": True} if self.client["prepare"] else True, "completionProvider": {"triggerCharacters": ["_"]},
            "workspace": {"workspaceFolders": {"supported": True, "changeNotifications": True}}}}

    def initialized(self, params):
        if self.client["watch"]:
            self.sent += 1
            self.send({"jsonrpc": "2.0", "id": f"slop-{self.sent}", "method": "client/registerCapability", "params": {"registrations": [
                {"id": "slop-files", "method": "workspace/didChangeWatchedFiles", "registerOptions": {"watchers": [{"globPattern": "**/*.slop"}]}}]}})

    # Files and folders

    def add(self, uris):
        # A folder that isn't there yet can still come.
        self.folders = [*self.folders, *(os.path.abspath(path) for path in map(self.place, uris) if path)]

    def place(self, uri):
        """The path in a URI. None for text that isn't in a file."""
        found = not SURROGATE.search(uri) and re.fullmatch(r"(?i:file)://(?:localhost)?(/[^?#]*)", uri)
        path = found and os.fsdecode(unquote_to_bytes(found[1]))
        return None if not path or "\0" in path else path

    def path(self, uri):
        """The file that a URI means, without links."""
        path = self.place(uri)
        return path and os.path.realpath(path)

    def uri(self, path):
        """The URI of a file, as the editor spells it."""
        if document := buffer(path, self.documents.copy()):
            return document.uri
        for spelled, real in self.real:
            if (rest := below(path, real)) is not None:
                path = os.path.join(spelled, rest)
                break
        return "file://" + quote(os.fsencode(path), safe="/~!$&'()*+,;=@")

    def home(self, path):
        """The folder of the project that a file belongs to, or None if it's on its own."""
        def wide(folder):
            if folder not in self.homes and os.path.isdir(folder):
                self.homes[folder] = large(folder)
            return self.homes.get(folder, False)
        folders = [real for _, real in self.real if below(path, real) is not None]
        if folders and not wide(folder := max(folders, key=len)):
            if hidden(below(path, folder)):
                # That can be another version of the same project, such as a worktree.
                own = repository(path)
                if below(own, folder) and not hidden(below(path, own)) and os.path.lexists(os.path.join(own, ".git")):
                    return own
        elif not folders and any(os.path.isdir(real) for _, real in self.real):
            return None
        else:
            # Without a folder that can be a project, it's the repository of the file.
            folder = repository(path)
        return folder if not wide(folder) and self.counts(folder, path) else None

    def counts(self, root, path):
        """Whether a file is part of what's in a folder. Something hidden only is if a visible link leads there, or if the library is there."""
        rest = below(path, root)
        if rest is None or not hidden(rest):
            return rest is not None
        try:
            disk = self.copy(root).disk
        except (OSError, Problem):
            return False
        if root not in self.looked or disk.links is None:
            # If that fails, the links from the last time have to do.
            with contextlib.suppress(OSError):
                disk.look()
                self.looked.add(root)
        places = [disk.std, *(os.path.realpath(place) for place, _ in disk.links or ())]
        return path in places or any((rest := below(path, place)) and not hidden(rest) for place in places)

    def copy(self, root):
        """The copy of a project."""
        if root not in self.views:
            self.copies += 1
            confined = names.CONFINED
            try:
                self.views[root] = View(root, self.args.std_root, os.path.join(self.folder, str(self.copies)))
            finally:
                if confined:
                    # A check of another project can be in the middle of its work.
                    os.environ["SLOP_CONFINED"] = names.CONFINED = confined
        return self.views[root]

    def project(self, path):
        """The copy of the project that a file belongs to, or None."""
        root = self.home(path) if path and path.endswith(".slop") else None
        if not root or os.path.isdir(root):
            return self.copy(root) if root else None
        if self.args.root:
            raise Problem("usage", f"--root needs a folder, and {root} is not one")
        # An editor can open a file before there is a folder for it.
        return None

    def view(self, path):
        """The copy that a question about a file needs, or None."""
        try:
            if view := self.project(path):
                return view
        except (OSError, Problem) as problem:
            # The compiler or the folder can still come.
            say(problem)
            return None
        # From a use of the library, an editor goes to its files.
        return next((view for view in self.views.values() if path and path.endswith(".slop") and below(path, view.disk.std)), None)

    def loose(self):
        """A copy of nothing, to look at a file on its own."""
        if self.blank is None:
            os.makedirs(os.path.join(self.folder, "empty"), exist_ok=True)
            shutil.rmtree(os.path.join(self.folder, "blank"), ignore_errors=True)
            self.blank = View(os.path.join(self.folder, "empty"), self.args.std_root, os.path.join(self.folder, "blank"))
        self.blank.enter()
        return self.blank

    def refresh(self, documents):
        """See where links lead now."""
        self.looked.clear()
        self.real = [(spelled, os.path.realpath(spelled)) for spelled in self.folders]
        for document in documents.values():
            document.path = self.path(document.uri)

    # Changes in the editor

    def disturb(self, wait=PAUSE):
        """Something changed, so stop the check that runs now and start another one a bit later."""
        with self.lock:
            self.edits += 1
            self.failures = 0
            if wait == PAUSE and (self.due is not None or self.checking):
                wait = TYPING
            self.due = None if wait is None else time.monotonic() + wait
            if self.checking:
                self.checking.stop()
        # Let the other thread look at the new time.
        self.waiting.put(())

    def opened(self, params):
        uri, text = member(params, "textDocument", "uri"), member(params, "textDocument", "text")
        self.opens += 1
        self.replace(Document(uri, self.path(uri), asked(params, "textDocument", "version"), text.encode(errors="replace"), self.opens))
        self.disturb(0)

    def replace(self, document):
        """Two links can lead to the same file. The one that changed last counts, so it comes last."""
        self.documents.pop(document.uri, None)
        self.documents[document.uri] = document

    def changed(self, params):
        uri = member(params, "textDocument", "uri")
        document = self.documents.get(uri)
        if not document:
            raise Refused(-32602, f"{uri} isn't open")
        try:
            source, edits = document.source, []
            for change in member(params, "contentChanges", kind=list):
                text = member(change, "text").encode(errors="replace")
                if change.get("range") is None:
                    source, edits = text, []
                else:
                    edits.append((*(coordinates(asked(change, "range", side)) for side in ("start", "end")), text))
            source = edited(source, edits, self.unit)
        except Refused:
            # The text isn't known any more. A wrong one would be worse than none.
            del self.documents[uri]
            self.disturb()
            raise
        older = [*document.older, document.source][-OLDER:]
        while sum(map(len, older)) > names.LARGEST:
            del older[0]
        self.replace(Document(uri, document.path, asked(params, "textDocument", "version"), source, document.opened, tuple(older)))
        self.disturb()

    def closed(self, params):
        self.documents.pop(member(params, "textDocument", "uri"), None)
        self.disturb()

    def stored(self, params):
        document = self.documents.get(member(params, "textDocument", "uri"))
        if self.contracts and document and document.path:
            with self.lock:
                self.saved[document.path] = document.source
                self.attempts.pop(document.path, None)
        self.disturb(0)

    def moved(self, params):
        added, removed = ([member(one, "uri") for one in asked(params, "event", key) or ()] for key in ("added", "removed"))
        if not self.args.root:
            for path in map(self.place, removed):
                # Two folders can lead to the same place.
                gone = path and next((folder for same in (os.path.abspath, os.path.realpath) for folder in self.folders if same(folder) == same(path)), None)
                if gone:
                    index = self.folders.index(gone)
                    self.folders = self.folders[:index] + self.folders[index + 1:]
            self.add(added)
        self.fresh = True
        self.disturb()

    # Answering

    def answers(self):
        while True:
            with self.lock:
                due = self.due
            try:
                row = self.waiting.get(timeout=max(0, due - time.monotonic()) if due is not None else 2 if self.answered else None)
            except queue.Empty:
                if due is not None:
                    self.check()
                else:
                    self.sweep()
                continue
            if row is None:
                return
            if row:
                self.answer(*row)

    def others(self):
        """Answer the questions that came in during a check."""
        with contextlib.suppress(queue.Empty):
            while True:
                row = self.waiting.get_nowait()
                if row is None:
                    self.waiting.put(None)
                    self.ending = True
                    raise Problem("stopped", "stopped")
                if row:
                    self.answer(*row)
                    if self.checking:
                        self.checking.project.enter()

    def sweep(self):
        """Clean up while nobody waits. Programs point at themselves, so only this removes them."""
        self.answered = 0
        for view in filter(None, (*self.views.values(), self.blank)):
            view.drop()
        for tools in self.tasks.values():
            tools.work = None
        gc.unfreeze()
        gc.collect()
        # Until the next time, nobody has to look at the parsed files again.
        gc.freeze()
        if TRIM:
            # Otherwise the C library keeps what old versions of a big project used.
            TRIM(0)

    def answer(self, id, method, params, documents):
        with self.lock:
            self.current, skip, refused = id, self.ending or id in self.cancelled, None
        started, result = time.monotonic(), None
        if not skip:
            try:
                self.refresh(documents)
                if document := documents.pop(member(params, "textDocument", "uri"), None):
                    # If the same file is open twice, this is the one that the question is about.
                    documents[document.uri] = document
                result = ANSWERS[method](self, params, documents)
            except Refused as error:
                refused = error.code, str(error)
            except Problem as problem:
                refused = FAILED, self.why(problem)
            except (OSError, UnicodeError, RecursionError, MemoryError) as error:
                refused = FAILED, f"slop couldn't answer: {self.why(error) if isinstance(error, OSError) else error}"
            except Exception as error:  # noqa: BLE001
                say(f"{method} failed: {type(error).__name__}: {error}")
                refused = -32603, f"this is a bug in slop lsp: {type(error).__name__}"
            say(f"{method} took {(time.monotonic() - started) * 1000:.0f} ms{f'. {refused[1]}' if refused else ''}")
        with self.lock:
            stopped, self.current = id in self.cancelled or self.ending, None
            self.cancelled.discard(id)
            self.open.discard(id)
        try:
            if stopped:
                self.refuse(id, CANCELLED, "cancelled")
            elif refused:
                self.refuse(id, *refused)
            else:
                self.reply(id, result)
        except (OSError, ValueError):
            # Wake the reader too. A closed pipe is an editor disconnect, even if we noticed it while answering.
            self.disconnected = True
            os.kill(os.getpid(), signal.SIGTERM)
        self.answered += 1
        if self.answered > SWEEP:
            # It isn't quiet yet, and a check can be in the middle of its work.
            self.answered = 1
            gc.collect()

    def why(self, problem):
        """What a problem says, with its place."""
        if isinstance(problem, OSError):
            return ": ".join(map(str, filter(None, (problem.strerror, problem.filename)))) or str(problem)
        if not isinstance(problem, Problem):
            return f"this is a bug in slop lsp: {type(problem).__name__}"
        message = " ".join(str(problem).split("\n  ")[0].split())
        if problem.module and problem.start is not None:
            view = next((view for view in self.views.values() if problem.module.path.startswith(view.root + os.sep)), None)
            if view:
                place = Lines(problem.module.source).place(problem.start, self.unit)
                message = f"{view.label(problem.module.path)}:{place['line'] + 1}:{place['character'] + 1}: {message}"
        return message

    def cancel(self, id):
        with self.lock:
            if isinstance(id, bool) or not isinstance(id, (str, int, float)) or id not in self.open:
                return
            self.cancelled.add(id)
            if self.current == id and self.tools:
                self.tools.stop()

    def finish(self):
        with self.lock:
            self.due = None
            if self.checking:
                self.checking.stop()
        super().finish()

    def begin(self, view):
        """The tools for one question."""
        with self.lock:
            if view not in self.tasks:
                self.tasks[view] = Tools(view)
            self.tools = self.tasks[view]
            self.tools.begin()
            if self.ending or self.current in self.cancelled:
                self.tools.stop()
        return self.tools

    def contents(self, view, documents):
        """The open files of a project."""
        return {one.path: one.source for one in documents.values() if one.path and len(one.source) <= names.LARGEST and one.path.endswith(".slop") and self.counts(view.disk.root, one.path)}

    def readable(self, view, documents, contents):
        """The same files, with the last version that could be read."""
        found = view.readable(contents, {one.path: one.older for one in documents.values() if one.path})
        for one in documents.values():
            if found.get(one.path) == one.source:
                one.older = ()
        return found

    def own(self, view, contents):
        """Those of its files that aren't in a smaller project of their own."""
        return {path: source for path, source in contents.items() if self.home(path) == view.disk.root}

    def about(self, params, documents, exact=False):
        """What a question is about: the project, its file in the copy, that file's contents, and what the editor has. An exact question can't use an older version."""
        uri = member(params, "textDocument", "uri")
        path, document = self.path(uri), documents.get(uri)
        view = self.view(path)
        if view is None:
            return None, None, None, document and document.source
        contents = self.contents(view, documents)
        view.enter()
        readable = self.readable(view, documents, contents)
        view.update(contents if exact else readable)
        here = view.copied(path)
        source = view.source(here)
        return view, here, source, document.source if document else source

    def named(self, params, documents, exact=False):
        """The name at a position, and what it means."""
        view, path, source, shown = self.about(params, documents, exact)
        if view and exact:
            view.whole()
            if shown != source:
                raise Problem("not_checked", self.left_out(shown))
        if source is None:
            return None
        cursor = Lines(shown).offset(params.get("position"), self.unit)
        at = Change(shown, source).carry(cursor)
        if at is None:
            return None
        program, module = view.load(path)
        leaves = module.names
        index = bisect_right(leaves, at, key=lambda leaf: leaf.start) - 1
        # The cursor can be right after a name too.
        leaf = next((leaves[one] for one in (index, index - 1) if 0 <= one and leaves[one].start <= at <= leaves[one].end), None)
        if leaf and shown != source:
            # Half of a name, or the place of a name that's gone, would mean something else.
            now = Change(source, shown).carry(leaf.start, leaf.end)
            if not now or not now[0] <= cursor <= now[1] or not intact(source, leaf.start, leaf.end, shown, now):
                return None
        return view, program, module, leaf, leaf and module.table[leaf.index], at

    def left_out(self, source):
        """Why a project doesn't have the text of an open file."""
        return f"Slop leaves out files over {names.LARGEST >> 20} MiB" if len(source) > names.LARGEST else "this file isn't part of a project, so only its syntax is checked"

    def spot(self, view, path, start, end, documents, known=None):
        """A place for the editor, in the version that it has. None if the text there has changed too much."""
        known = {} if known is None else known
        if path not in known:
            real = view.real(path)
            document, source = buffer(real, documents), view.source(path)
            if source is None:
                return None
            shown = document.source if document else source
            known[path] = source, shown, Change(source, shown), Lines(shown), document.uri if document else self.uri(real)
        source, shown, change, lines, uri = known[path]
        place = change.carry(start, end)
        if place and start < end and not intact(source, start, end, shown, place):
            return None
        return place and {"uri": uri, "range": lines.range(*place, self.unit)}

    # What the editor asks

    def hover(self, params, documents):
        try:
            found = self.named(params, documents)
        except Problem as problem:
            say(self.why(problem))
            return None
        if not found or not found[3]:
            return None
        view, program, module, leaf, item, _ = found
        if not isinstance(item, Binding):
            return None
        code, note = self.told(view, module, leaf, item)
        if not code:
            return None
        range = self.spot(view, module.path, leaf.start, leaf.end, documents)
        fence = "`" * max(3, *(len(run) + 1 for run in re.findall("`+", code)), 3)
        text = f"{fence}slop\n{code}\n{fence}" + (f"\n\n{note}" if note else "") if self.client["markdown"] else code + (f"\n\n{note}" if note else "")
        return {"contents": {"kind": "markdown" if self.client["markdown"] else "plaintext", "value": text}, **({"range": range["range"]} if range else {})}

    def told(self, view, module, leaf, item):
        """The code that explains a name, and a sentence about it."""
        owner = item.owner if item.kind in ("variant", "field") else item
        if owner.kind not in TOP:
            found = spelled(item.type) or self.measured(view, module, item.leaf)
            return f"{item.name}: {found}" if found else item.name if item.kind == "type parameter" else None, f"{item.kind[0].upper()}{item.kind[1:]} of `{item.owner.name}`" if item.owner else ""
        file = owner.module
        rows = view.declarations(file.path, file.source)
        row = next((one for one in rows if one.name == owner.name), None) if not isinstance(rows, str) else None
        if not row:
            return None, ""
        # A comment is code here, so nothing in it can turn into a link or a picture.
        comment = file.source[above(file.source, row.start):row.start].decode(errors="replace").splitlines()
        code = "\n".join([*(line.strip() for line in comment), row.signature, *("  " + clause for clause in row.contract)])
        note = ""
        if row.kind == "function" and row.effects is None:
            tools = self.begin(view)
            with contextlib.suppress(Problem):
                known, _ = tools.effects(file.path, file.source)
                if known.get(row.name) is not None:
                    note = f"Can use {', '.join(known[row.name])}. " if known[row.name] else "Has no effects. "
        return code, f"{note}`{view.label(file.path)}:{row.line}`"

    def measured(self, view, module, leaf):
        """The type that the compiler finds for a name where it's declared. Where it's used, something bigger can start at the same place, such as `s[0]`."""
        owner = module.inside(leaf.start)
        if not owner or owner.kind != "function" or owner.node.kids[-1].start > leaf.start:
            return None
        text = module.source if module.has_main else module.source + MAIN
        done = self.begin(view).commands.run([view.compiler, "--json", "--no-verify", "--focus", owner.name, "--file", module.path, "--root", module.base or view.std,
                                              "--std-root", view.std, "--at", str(leaf.start - owner.node.kids[-1].start), "--overlay-stdin"], input=text)
        if done.returncode:
            return None
        found = {asked(one, "expression", "type") for one in json.loads(done.stdout)["instances"]}
        # A generic function can have several.
        return " or ".join(sorted(re.sub(r"[\w./-]+\.(\w+)", r"\1", one) for one in found)) if found and None not in found else None

    def definition(self, params, documents):
        try:
            found = self.named(params, documents)
        except Problem as problem:
            say(self.why(problem))
            return None
        if not found:
            return None
        view, _, module, leaf, item, at = found
        if leaf and isinstance(item, Binding):
            return self.spot(view, item.module.path, item.leaf.start, item.leaf.end, documents)
        for use, _, target in module.uses:
            if use.kids[0].start <= at <= use.kids[0].end:
                return self.spot(view, target, 0, 0, documents)
        return None

    def references(self, params, documents):
        try:
            found = self.named(params, documents)
        except Problem as problem:
            say(self.why(problem))
            return None
        if not found or not isinstance(found[4], Binding):
            return None
        view, _, module, leaf, item, _ = found
        line, column = module.position(leaf.start)
        result = refs.refs(SimpleNamespace(place=f"{module.path}:{line}:{column}", symbol=None, callers=False, root=None, std_root=view.std, json=True, trees=view.trees))
        rows, known = [(row["file"], row["start"], row["end"]) for row in result["references"]], {}
        if asked(params, "context", "includeDeclaration") is not False:
            rows.insert(0, (item.module.path, item.leaf.start, item.leaf.end))
        for row in result["skipped"]:
            say(f"{view.label(row['file'])}: not searched. {row['message']}")
        return [spot for row in rows if (spot := self.spot(view, *row, documents, known))]

    def symbols(self, params, documents):
        uri = member(params, "textDocument", "uri")
        view, path, source, shown = self.about(params, documents)
        if shown is None or len(shown) > names.LARGEST:
            return None
        if view is None or source is None or below(path, view.root) is None:
            # The project doesn't have what's in the editor.
            view, path = self.loose(), "file.slop"
            source = view.readable({uri: shown}, {uri: document.older if (document := documents.get(uri)) else ()})[uri]
        rows = view.declarations(path, source)
        if isinstance(rows, str):
            return None
        change, lines = Change(source, shown), Lines(shown)

        def symbol(name, kind, start, end, leaf, detail=""):
            short = change.carry(leaf.start, leaf.end)
            if not short or not intact(source, leaf.start, leaf.end, shown, short):
                return None
            # While somebody edits one side of a declaration, the rest is still there.
            first, last = change.around(start, end)
            first = short[0] if first is None else min(first, short[0])
            whole = first, max(short[1], first + len(shown[first:last].rstrip()))
            if not self.client["links"]:
                return {"name": name, "kind": SYMBOLS[kind], "location": {"uri": uri, "range": lines.range(*whole, self.unit)}}
            return {"name": name, "kind": SYMBOLS[kind], "range": lines.range(*whole, self.unit), "selectionRange": lines.range(*short, self.unit), **({"detail": detail} if detail else {})}
        found = []
        for row in rows:
            leaf = row.node.kids[0]
            one = symbol(row.name, row.kind, row.start, row.end, leaf, re.sub(r"^(?:pub\s+)?fn\s+\w+", "", row.signature) if row.kind == "function" else "")
            inner = [symbol(kid.kids[0].text, "variant" if kid.kind == "variant" else "field", kid.start, kid.end, kid.kids[0])
                     for kid in row.node.kids if kid.kind in ("variant", "field_decl")]
            if one:
                found.append(one)
                if inner := [kid for kid in inner if kid]:
                    if self.client["links"]:
                        one["children"] = inner
                    else:
                        found += [{**kid, "containerName": row.name} for kid in inner]
        return found

    def formatting(self, params, documents):
        uri = member(params, "textDocument", "uri")
        _, _, _, shown = self.about(params, documents, True)
        if shown is None:
            return None
        try:
            after = fmt.layout(shown, "this file")
        except (fmt.Failed, fmt.Stopped) as error:
            say(error)
            return None
        self.same({uri: documents.get(uri)})
        return rewritten(shown, after, self.unit)

    def same(self, documents, paths=()):
        """An edit is only right for the version that it was made for."""
        now = self.documents.copy()
        if any(now.get(uri) is not document for uri, document in documents.items()) or any(one.path in paths and documents.get(one.uri) is not one for one in now.values()):
            raise Refused(MODIFIED, "the file changed in the meantime")

    def renamed(self, params, documents):
        """What a rename starts from. It needs files without syntax errors, because it changes the text that's there now."""
        found = self.named(params, documents, True)
        if not found or not found[3]:
            return None
        view, program, module, leaf, _, _ = found
        place = "%d:%d" % module.position(leaf.start)
        target = choose(program, module, leaf.text, place)
        try:
            permit(program, target, f"{target.name}_")
        except Problem as problem:
            # Nobody has chosen a new name yet.
            raise Problem(problem.code, str(problem).replace(f" to {target.name}_", "")) from None
        return view, module, leaf, place

    def prepare(self, params, documents):
        found = self.renamed(params, documents)
        if not found:
            return None
        view, module, leaf, _ = found
        return {"range": self.spot(view, module.path, leaf.start, leaf.end, documents)["range"], "placeholder": leaf.text}

    def rename(self, params, documents):
        new = member(params, "newName")
        if "\0" in new or SURROGATE.search(new):
            raise Refused(-32602, "this can't be a name")
        found = self.renamed(params, documents)
        if not found:
            if self.view(self.path(member(params, "textDocument", "uri"))) is None:
                raise Problem("not_checked", self.left_out(b""))
            raise Problem("unknown_name", "there is no name here")
        view, module, leaf, place = found
        result = self.begin(view).answer("rename", "--file", module.path, f"--at={place}", "--preview", "--", leaf.text, new)
        files, edits = {}, []
        for row in result["edits"]:
            files.setdefault(row["file"], []).append(row)
        used = {}
        for path, rows in files.items():
            lines, document = Lines(view.source(path)), buffer(view.real(path), documents)
            if document and document.source != view.source(path):
                raise Problem("not_checked", f"{view.label(path)}: {self.left_out(document.source)}")
            if document:
                # Another link to the same file can be open too.
                used.update({uri: one for uri, one in documents.items() if one.path == document.path})
            edits.append((document.uri if document else self.uri(view.real(path)), document and document.version, [{"range": lines.range(row["start"], row["end"], self.unit), "newText": row["text"]} for row in rows]))
        self.same(used, {view.real(path) for path in files})
        if result["skipped"]:
            named = ", ".join(view.label(row["file"]) for row in result["skipped"][:5])
            self.notify("window/showMessage", {"type": WARNING, "message": f"Slop can't read {named}{' and other files' if len(result['skipped']) > 5 else ''}, so the old name can still be there."})
        for row in result["mentions"]:
            say(f"{view.label(row['file'])}:{row['line']}: left {leaf.text} in a comment or string")
        if self.client["changes"]:
            return {"documentChanges": [{"textDocument": {"uri": uri, "version": version}, "edits": rows} for uri, version, rows in edits]}
        return {"changes": {uri: rows for uri, _, rows in edits}}

    def completion(self, params, documents):
        """What fits in place of a `_`. The compiler has checked every suggestion."""
        view, path, source, shown = self.about(params, documents, True)
        if source is None or source != shown:
            return []
        at = Lines(shown).offset(params.get("position"), self.unit)
        start = next((one for one in (at - 1, at) if one >= 0 and re.compile(rb"(?<!\w)_(?!\w)").match(source, one)), None)
        if start is None:
            return []
        try:
            result = self.begin(view).answer("holes", "--", path)
        except Problem as problem:
            # An editor asks on its own, so a message would only be in the way.
            say(self.why(problem))
            return []
        hole = next((one for one in result["holes"] if one["start"] == start), None)
        if not hole:
            return []
        range = Lines(source).range(start, start + 1, self.unit)
        return [{"label": one["text"], "kind": COMPLETIONS.get(one["kind"], 1), "detail": one.get("signature") or f"{one['kind']} of type {hole['type']}", "sortText": f"{index:04}", "filterText": "_",
                 "textEdit": {"range": range, "newText": one["text"]}} for index, one in enumerate(hole["fits"][:FITS])]

    # Checks

    def check(self):
        """Compile every program that uses an open file, and show the mistakes. Then prove what was saved."""
        with self.lock:
            edits, documents, self.due, saved = self.edits, dict(self.documents), None, self.saved
            self.saved = {}
        # What this couldn't look at and why, and the projects where that can be over in a moment, so nothing on the screen changes yet.
        started, found, views, failed, kept = time.monotonic(), {}, {}, {}, set()
        try:
            self.refresh(documents)
            self.clear(documents, saved)
            for document in documents.values():
                try:
                    if len(document.source) > names.LARGEST:
                        found[document.uri] = [self.note(document.source, f"Slop doesn't check files over {names.LARGEST >> 20} MiB.")]
                    elif (view := self.project(document.path)) and not (why := limited(view, document.path)):
                        views[view] = None
                    else:
                        found[document.uri] = self.syntax(document) or ([self.note(document.source, why)] if view else [])
                except (OSError, Problem) as error:
                    failed[document.path or document.uri] = self.why(error)
                    found[document.uri] = [self.unchecked(document.source, error)]
            for view in views:
                root, contents = view.disk.root, self.contents(view, documents)
                try:
                    views[view] = self.checked(view, documents, contents, found, saved, failed)
                except Exception as error:  # noqa: BLE001
                    self.halt()
                    failed[root] = self.why(error)
                    say(f"couldn't check {root}: {self.why(error)}")
                    if root not in self.failing:
                        kept.add(root)
                        continue
                    # It wasn't just a file that changed at the wrong moment. What's on the screen can be wrong now.
                    for path, source in self.own(view, contents).items():
                        found[self.uri(path)] = [self.unchecked(source, error)]
                    for path in [path for path, proof in self.proofs.items() if proof.root == root]:
                        saved.setdefault(path, self.proofs.pop(path).source)
            self.publish(documents, found, edits, kept)
            say(f"checked {len(documents)} open files in {(time.monotonic() - started) * 1000:.0f} ms")
            for view, clean in views.items():
                if clean and self.prove(view, self.contents(view, documents), saved, failed, *clean):
                    self.publish(documents, found, edits, kept)
            # The others can still be proved when the mistakes are gone.
            texts = {document.path: document.source for document in documents.values()}
            saved = {path: source for path, source in saved.items() if texts.get(path) == source}
            self.failing = set(failed)
        except Problem:
            # Something changed, and that has planned the next check.
            failed.clear()
        except Exception as error:  # noqa: BLE001
            # Without this thread, nobody would get an answer any more.
            say(f"couldn't check: {type(error).__name__}: {error}")
            failed[""] = str(error)
        finally:
            with self.lock:
                self.checking, self.saved = None, {**saved, **self.saved}
                if self.due is None and not self.ending:
                    self.failures = self.failures + 1 if failed else 0
                    if 0 < self.failures <= TRIES:
                        self.due = time.monotonic() + 2 ** self.failures
            self.answered += 1

    def clear(self, documents, saved):
        """Forget what isn't open any more, and the proofs for another text."""
        texts = {document.path: document.source for document in documents.values() if document.path}
        homes = {path: self.home(path) for path in texts}
        if self.fresh:
            # Other folders are open now.
            self.fresh = False
            for root in self.views.keys() - homes.values():
                view = self.views.pop(root)
                self.tasks.pop(view, None)
                shutil.rmtree(view.root, ignore_errors=True)
        if self.blank:
            self.blank.good = {uri: source for uri, source in self.blank.good.items() if uri in documents}
        for path, proof in [*self.proofs.items()]:
            if texts.get(path) != proof.source or any(proof.basis[0].get(below(other, proof.root), ("file", source)) != ("file", source) for other, source in texts.items()):
                del self.proofs[path]
            elif homes[path] != proof.root:
                # Nobody has changed it, but it's in another project now.
                del self.proofs[path]
                saved.setdefault(path, proof.source)

    def halt(self):
        """Leave a check that has become useless."""
        with self.lock:
            if self.due is not None or self.ending:
                raise Problem("stopped", "stopped")

    def publish(self, documents, found, edits, kept):
        """Show the mistakes and what isn't proved, unless something changed after they were found. What's in the projects in `kept` stays as it is."""
        with self.lock:
            if self.edits != edits:
                raise Problem("stopped", "stopped")
        found, proofs = dict(found), [proof for proof in self.proofs.values() if proof.root not in kept]
        reached = {key for proof in proofs for key in proof.reached}
        for proof in proofs:
            for path, row in [*proof.wrong, *((key[0], row) for key, row in proof.left.items() if key not in reached)]:
                if row not in found.get(uri := self.uri(path), []):
                    found[uri] = [*found.get(uri, []), row]
        # An editor can know a file by another URI than before. The empty list for the old one mustn't come last.
        for uri in sorted({**dict.fromkeys(documents), **self.published, **found}, key=lambda uri: bool(found.get(uri))):
            document, rows = documents.get(uri), found.get(uri, [])
            path = document.path if document else self.path(uri)
            if uri not in found and path and kept and self.home(path) in kept:
                continue
            version = document and document.version
            # After closing and opening a file, an editor can have forgotten what it was told.
            now = document and document.opened, version, rows
            if self.published.get(uri, (None, None, [])) != now:
                self.notify("textDocument/publishDiagnostics", {"uri": uri, **({"version": version} if isinstance(version, int) else {}), "diagnostics": rows})
            self.published[uri] = now
            if not document and not rows:
                del self.published[uri]

    def syntax(self, document):
        """The syntax error in a file that nothing else can check."""
        blank = self.loose()
        # Only the version that's there now is worth keeping.
        blank.trees.clear()
        blank.known.clear()
        try:
            blank.program().tree(document.source, document.path or "file.slop")
        except Problem as problem:
            if problem.start is None:
                raise
            return [self.mistake(document.source, str(problem), problem.start, problem.end, None, problem.code)]
        return []

    def unchecked(self, source, error):
        return self.note(source, f"Slop couldn't check this file. {sentence(self.why(error))}")

    def note(self, source, message):
        """Something about a whole file, at its first line."""
        return self.mistake(source, message, None, None, 1, "not_checked", INFORMATION)

    def mistake(self, source, message, start, end, line=None, code=None, severity=ERROR):
        lines = source if isinstance(source, Lines) else Lines(source)
        source = lines.source
        if start is None:
            # Only the line is known, or nothing at all.
            start = 0
            for _ in range((line or 1) - 1):
                start = source.find(b"\n", start) + 1 or len(source)
            end = start + len(source[start:].partition(b"\n")[0].rstrip(b"\r"))
        start, end = min(start, len(source)), min(max(start, end), len(source))
        return {"range": lines.range(start, end, self.unit), "severity": severity, "source": "slop", "message": message, **({"code": code} if code else {})}

    def once(self, message):
        """Tell the user something that isn't about one place, but not again and again."""
        if message not in self.told_once:
            self.told_once.add(message)
            self.notify("window/showMessage", {"type": WARNING, "message": message})

    def ready(self, view):
        """The tools for one step of a check. A change stops them."""
        tools = Checks(view, self.others)
        view.enter()
        with self.lock:
            tools.begin()
            self.checking = tools
        self.halt()
        return tools

    def checked(self, view, documents, contents, found, saved, failed):
        """Add the mistakes in one project, by file. If there are none, the answer is what this checked and which functions it left out, by file. Otherwise, it's None."""
        view.update(contents)
        view.whole()
        tools, now, basis, lines, root = self.ready(view), dict(view.have), view.basis(), {}, view.disk.root

        def step():
            self.others()
            if tools.stopped:
                raise Problem("stopped", "stopped")

        def tell(path, *mistake):
            if path not in lines:
                lines[path] = Lines(now.get(path, ("", b""))[1])
            row, rows = self.mistake(lines[path], *mistake), found.setdefault(self.uri(os.path.join(root, path)), [])
            if row not in rows:
                rows.append(row)
        # The compiler reads the external library. Parse its declarations only when a question needs them.
        for path, source in view.now[False].items():
            if source not in view.trees:
                # In a big project this takes seconds, but only once.
                view.declarations(path, source)
                step()
        # Questions that come while there's a syntax error need these.
        for path, source in contents.items():
            view.reuse(path, source)
        self.readable(view, documents, contents)
        edited, inside = ({below(path, root) for path in files if not limited(view, path)} for files in (contents, self.own(view, contents)))
        # The copy doesn't have the text of these.
        others = {below(one.path, root) for one in documents.values() if one.path and one.path not in contents}
        # As if the open files were new, so that everything that uses them is worth checking. In a project inside of this one, imports start somewhere else.
        work = tools.changing()
        try:
            problems, unchecked, _ = tools.compiled(work, {path: entry for path, entry in now.items() if path not in edited}, now, False, lambda path: self.home(os.path.join(root, path)) == root)
        finally:
            # Both copies point back at the comparison. Don't keep every edited tree until the editor falls quiet.
            work.old = work.new = None
        for row in problems:
            file = os.path.join(view.root, row["file"])
            if below(file, view.root) is None or row["file"] in others:
                # The library is right, so what's wrong is how this program uses it. And the editor has another text for a file that's too big.
                if row["program"] not in others:
                    # A question can have changed the copy.
                    view.update(contents)
                    place = None
                    with contextlib.suppress(Problem):
                        place = next((use.kids[0] for use, _, target in view.load(os.path.join(view.root, row["program"]))[1].uses if target == file), None)
                    tell(row["program"], f"This program doesn't compile. {view.label(file)}:{row['line']}: {row['message']}", *((place.start, place.end) if place else (None, None)), 1, row.get("code"))
            elif why := self.unread(view, row):
                failed[root] = why
                tell(row["file"], why, *row["span"], row["line"], "not_checked")
            else:
                tell(row["file"], row["message"], *row["span"], row["line"], row.get("code"))
        self.elsewhere(view, problems)
        wrong, unused = {row["file"] for row in problems}, {}
        unread = [source for path, (kind, source) in now.items() if kind == "file" and isinstance(view.declarations(os.path.join(view.root, path), source), str)]
        for row in unchecked:
            if row["file"] in inside and "unused" in row:
                # A file with a syntax error can still use it.
                path, names = view.copied(os.path.join(root, row["file"])), {name for name in row["unused"] if not any(spelling(name).search(source) for source in unread)}
                rows, unused[path] = view.declarations(path, now[row["file"]][1]), names
                for one in rows if not isinstance(rows, str) else ():
                    if one.name in names:
                        leaf = one.node.kids[0]
                        tell(row["file"], "Nothing uses this generic function, so the compiler hasn't checked it.", leaf.start, leaf.end, None, "not_checked", HINT)
            elif row["file"] in inside and row["file"] not in wrong:
                tell(row["file"], f"Slop didn't check this file. {sentence(row['message'])}", None, None, 1, "not_checked", INFORMATION)
        # A proof only counts until something changes.
        for path, proof in [*self.proofs.items()]:
            if proof.root == root and proof.basis != basis:
                del self.proofs[path]
                if proof.basis[:2] == basis[:2]:
                    # Only the compiler is new.
                    saved.setdefault(path, proof.source)
        return None if problems else (basis, unused)

    def unread(self, view, row):
        """Why an import can't be found, if it's there but Slop couldn't read it."""
        found, folder = re.fullmatch(r"(?:cannot find|one of its imports is missing:) ([\w.]+)", row["message"]), os.path.dirname(os.path.join(view.root, row["file"]))
        while found and view.closed and (folder + os.sep).startswith(view.root + os.sep):
            place = os.path.join(folder, *found[1].split(".")) + ".slop"
            for path, why in view.closed.items():
                if path == place or below(place, path) is not None:
                    return f"Slop can't read {view.label(path)}: {why}"
            folder = os.path.dirname(folder)
        return None

    def elsewhere(self, view, problems):
        """If a part of a repository is open, its imports can start at a folder above. This doesn't look there, but it can tell which one."""
        above = repository(view.disk.root)
        missing = [found[1] for row in problems if (found := re.fullmatch(r"cannot find ([\w.]+)", row["message"]))]
        if above != view.disk.root and any(os.path.isfile(os.path.join(above, *name.split(".")) + ".slop") for name in missing):
            self.once(f"Imports in this project start at {above}. Open that folder instead, or start slop lsp with --root and that folder.")

    def prove(self, view, contents, saved, failed, basis, unused):
        """Find the contracts of saved files that don't hold, and tell whether there's anything new. What couldn't be proved now but maybe later stays in `saved`."""
        new = False
        for path, source in self.own(view, contents).items():
            if saved.get(path) != source or limited(view, path):
                continue
            started, copy, folder = time.monotonic(), view.copied(path), os.path.join(self.folder, "proof")
            here = moved(copy, view.root, folder)
            try:
                view.update(contents)
                view.whole()
                tools = self.ready(view)
                program, module = view.load(copy)
                if not any(PROMISES.search(one.source) for one in program.modules.values() if one.path == copy or one.path not in view.now[True]):
                    del saved[path]
                    continue
                base, rows = module.base or view.std, view.declarations(copy, source)
                # A question can change the copy during the proof, so this needs its own.
                view.link(folder)
                if not any(row.name == "main" for row in rows):
                    os.unlink(here)
                    with open(here, "wb") as file:
                        file.write(source + MAIN)
                result = tools.answer("receipt", "--std-root", moved(view.std, view.root, folder), "--root", moved(base, view.root, folder), "--skip=tests", "--skip=inputs", "--", here)
            except Exception as error:  # noqa: BLE001
                self.halt()
                message = f"Slop couldn't prove {view.label(copy)}: {self.why(error).replace(folder + os.sep, '')}"
                say(message)
                # Maybe something killed the compiler, or it's just being built.
                was, count = self.attempts.get(path, (source, 0))
                count = count + 1 if was == source else 1
                self.attempts[path] = source, count
                if count > 1:
                    self.once(message)
                if count > TRIES:
                    del saved[path]
                else:
                    failed[path] = str(error)
                continue
            finally:
                shutil.rmtree(folder, ignore_errors=True)
            wrong, left, reached = [], {}, set()
            for row in result["functions"]:
                file, proof = moved(row["file"], folder, view.root), row["proof"]
                # The proof is about everything that the program uses, also in other files. The library isn't what somebody edits here.
                if not proof or file != copy and (file not in view.now[False] or file in view.now[True]):
                    continue
                key, idle = (view.real(file), row["function"]), proof.get("message") == receipt.UNUSED
                if not idle:
                    reached.add(key)
                if proof["status"] not in ("unproved", "refuted") or idle and (file != copy or row["function"] in unused.get(copy, ())):
                    # It's fine, the check has told about it, or it's about another file and nobody asked.
                    continue
                if one := next((one for one in view.declarations(file, view.source(file)) if one.name == row["function"]), None):
                    if idle:
                        left[key] = self.contract(view.source(file), one, {"status": "", "message": "Slop didn't prove this generic function, because nothing in this file uses it. Save a file that does to prove it."})
                    else:
                        wrong.append((key[0], self.contract(view.source(file), one, proof)))
            del saved[path]
            self.attempts.pop(path, None)
            self.proofs[path], new = Proof(root=view.disk.root, source=source, basis=basis, wrong=wrong, left=left, reached=reached), True
            say(f"proved {view.label(copy)} in {(time.monotonic() - started) * 1000:.0f} ms")
        return new

    def contract(self, source, row, proof):
        """A mistake at the clause that doesn't hold, or at the name of the function."""
        clauses = [kid for kid in row.node.kids if mcp_server.changes.text(source, kid.start, kid.end) == proof.get("goal")]
        place, wrong = clauses[0] if clauses else row.node.kids[0], proof["status"] == "refuted"
        given = ", ".join(f"{name}={value}" for name, value in (proof.get("inputs") or {}).items())
        message = f"{proof.get('message') or 'this contract is not proved'}{f'. It fails for {given}' if given and wrong else ''}"
        return self.mistake(source, message, place.start, place.end, None, proof.get("code") or "not_proved", ERROR if wrong else WARNING if proof["status"] else INFORMATION)


NOTICES = {"initialized": Server.initialized, "textDocument/didOpen": Server.opened, "textDocument/didChange": Server.changed, "textDocument/didClose": Server.closed, "textDocument/didSave": Server.stored,
           "workspace/didChangeWatchedFiles": lambda self, params: self.disturb(), "workspace/didChangeWorkspaceFolders": Server.moved, "$/cancelRequest": lambda self, params: self.cancel(params.get("id"))}
ANSWERS = {"textDocument/hover": Server.hover, "textDocument/definition": Server.definition, "textDocument/references": Server.references, "textDocument/documentSymbol": Server.symbols,
           "textDocument/formatting": Server.formatting, "textDocument/prepareRename": Server.prepare, "textDocument/rename": Server.rename, "textDocument/completion": Server.completion}


def main():
    parser = argparse.ArgumentParser(prog="slop lsp", description=__doc__)
    parser.add_argument("--root", metavar="DIR", help="the project (default: the folders that the editor opens)")
    parser.add_argument("--std-root", metavar="DIR", help="the standard library to use")
    parser.add_argument("--contracts", action="store_true", help="also prove the contracts of a file when it's saved")
    parser.add_argument("--stdio", action="store_true", help="changes nothing, because the server always talks over standard input and output. Some editors add it")
    if not (begun := mcp_server.begin(parser, "slop lsp")):
        return 2
    args, input, output = begun
    code, server = 0, None
    try:
        cover.handle_signals()
        with cover.temporary(".slop-lsp.", ignore_cleanup_errors=True) as folder:
            server = Server(input, output, os.path.realpath(folder), args)
            server.run()
            code = server.left
    except SystemExit as stop:
        code = server.left if server and server.disconnected and stop.code == 128 + signal.SIGTERM else stop.code
    os._exit(code)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
