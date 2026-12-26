"""Change a Slop file by its declarations, for slop mcp. Every edit is about the file as it was, so no edit moves what another one means."""

from collections import Counter
import difflib
import re
from types import SimpleNamespace

from names import QUOTED, Problem

SPACE = b" \t\r\n"
# Empty lines between two things, even if they aren't quite empty.
EMPTY = re.compile(rb"\n[ \t\r]*\n")


class Code:
    """Some code with its declarations and use lines."""

    def __init__(self, source, rows=(), root=None):
        self.source, self.rows = source, rows
        # A comment right above a use line or at its end belongs to it.
        self.uses = [SimpleNamespace(first=above(source, node.start), end=node.end, last=ending(source, node.end), path=b"".join(source[node.kids[0].start:node.kids[0].end].split()), names=node.kids[1:])
                     for node in root.kids if node.kind == "use"] if root else []

    def first(self, row):
        return above(self.source, row.start)

    def last(self, row):
        return ending(self.source, row.end)

    def shown(self, row):
        """A declaration with the comments that belong to it, as slop_focus shows it."""
        return self.source[self.first(row):self.last(row)]

    def loose(self):
        """The comments that stand on their own, such as one about the whole file."""
        spans, found, at = sorted([(use.first, use.last) for use in self.uses] + [(self.first(row), self.last(row)) for row in self.rows]), set(), 0
        for start, end in [*spans, (len(self.source), 0)]:
            found.update(map(plain, blocks(self.source[at:start])))
            at = end
        return found


def above(source, start):
    """Where the comment right above a declaration starts."""
    line = source.rfind(b"\n", 0, start) + 1
    if source[line:start].strip():
        return start
    while line:
        before = source.rfind(b"\n", 0, line - 1) + 1
        if not source[before:line].lstrip().startswith(b"//"):
            break
        start = line = before
    return start


def ending(source, at):
    """The end of the comment that follows on the same line, or else the same place."""
    rest = re.compile(rb"[ \t]*//[^\r\n]*").match(source, at)
    return rest.end() if rest else at


def blocks(text):
    """Comments with empty lines between them."""
    return [block.strip(b"\r\n").rstrip() for block in EMPTY.split(text) if block.strip()]


def plain(block):
    return b"\n".join(line.strip() for line in block.split(b"\n"))


def breaks(text):
    return text.count(b"\n")


def empty(source):
    """Whether there are only comments and spaces. The compiler doesn't read such a file."""
    return not QUOTED.sub(lambda text: b"" if text[0].startswith(b"//") else text[0], source).strip()


def glued(text, after):
    """End some code so that what comes after it stays what it is."""
    line = text[text.rfind(b"\n") + 1:]
    comment = any(found[0].startswith(b"//") for found in QUOTED.finditer(line))
    return text + b"\n" * (bool(after) and (not after[:1].isspace() or comment and not re.match(rb"[ \t\r]*(\n|\Z)", after)))


def replaced(source, first, last, old, new, where, symbol):
    """The one place in a part of a file where a text is."""
    if not old:
        raise Problem("no_match", "old_text is empty")
    # Two places can overlap, and nobody sees how a line ends.
    # A search that starts with a newline mustn't match both bytes of a CRLF separately.
    pattern = re.compile(b"(?=(" + rb"(?:\r\n|(?<!\r)\n)".join(map(re.escape, old.split(b"\n"))) + b"))")
    # A short substring can occur millions of times. Count lines as we go and keep only those we can show.
    count, lines, at, line = 0, [], 0, 1
    for count, match in enumerate(pattern.finditer(source, first, last), 1):
        if len(lines) <= 10:
            line += source.count(b"\n", at, match.start())
            at = match.start()
            if not lines or lines[-1] != line:
                lines.append(line)
    if count == 1:
        return *match.span(1), new, None
    if count:
        raise Problem("no_match", f"old_text appears {count} times in {where}, on line{'s' * (len(lines) > 1)} {', '.join(map(str, lines[:10]))}{' and more' * (len(lines) > 10)}. Make it longer{', or pass symbol' * (not symbol)}")
    close = re.finditer(rb"\s+".join(map(re.escape, old.split())), source[first:last]) if old.strip() else iter(())
    one = next(close, None)
    hint = f". Only the spaces differ here:\n{one[0].decode(errors='replace')}" if one and not next(close, None) else ""
    raise Problem("no_match", f"old_text doesn't appear in {where}{hint}")


def removed(there, row):
    """A declaration goes with its comments. But one on the first line is probably about the whole file."""
    source, start, last = there.source, there.first(row), there.last(row)
    if start < row.start and not source[:start].strip():
        return row.start, last, b"\n", 2
    before, after = (breaks(gap) for gap in (source[len(source[:start].rstrip()):start], source[last:len(source) - len(source[last:].lstrip())]))
    return start, last, b"", max(before, after, 1)


def heir(there, old, code, rows):
    """The new declaration that takes the place of an old one. The others are helpers that it can use."""
    def near(row):
        used = any(re.search(rb"\b%s\b" % re.escape(row.name.encode()), code.source[one.start:one.end]) for one in rows if one is not row)
        same = row.signature.replace(row.name, "", 1) == old.signature.replace(old.name, "", 1)
        return row.kind == old.kind, same, not used, difflib.SequenceMatcher(None, there.source[old.start:old.end], code.source[row.start:row.end]).quick_ratio()
    return max(rows, key=near)


def declared(there, code, symbol, where):
    """Put the declarations of some code into a file. One with a known name replaces the old one, and the others go next to it.

    Returns the changes, the code that belongs to the end of the file, and what goes away: each old declaration, the part of it that isn't kept and its new name."""
    known, names = {row.name: row for row in there.rows}, [row.name for row in code.rows]
    old_count, new_count = Counter(row.name for row in there.rows), Counter(names)
    for name in dict.fromkeys([*([symbol] if symbol else []), *names]):
        if old_count[name] > 1:
            lines = [there.source.count(b"\n", 0, row.start) + 1 for row in there.rows if row.name == name]
            raise Problem("usage", f"{where} declares {name} {len(lines)} times, on lines {', '.join(map(str, lines))}. Use old_text and new_text to change one of them")
        if new_count[name] > 1:
            raise Problem("usage", f"code declares {name} {new_count[name]} times")
    if not code.source.strip():
        old = known[symbol]
        change = removed(there, old)
        return [change], [], [(old, *change[:2], None)]
    if code.uses and code.rows and code.uses[-1].end > code.rows[0].start:
        raise Problem("usage", "use lines have to come before the declarations in code")
    olds = [known.get(name) for name in names]
    if symbol and known[symbol] not in olds:
        if None not in olds:
            raise Problem("usage", f"code has no new declaration that could replace {symbol}")
        olds[code.rows.index(heir(there, known[symbol], code, [row for row, old in zip(code.rows, olds) if not old]))] = known[symbol]
    if not code.rows:
        return [], [], []
    # What comes before each declaration: its own comments, and others that stand on their own. An agent that sends a whole file back doesn't want those twice.
    loose, at, gaps = there.loose(), 0, []
    for use in code.uses:
        gaps.append(code.source[at:use.first])
        at = use.last
    gaps, begins = [b"\n\n".join(gaps)], []
    for row in code.rows:
        begins.append(max(code.first(row), at))
        gaps.append(code.source[at:begins[-1]])
        at = code.last(row)
    gaps[:2] = [b"\n\n".join(gaps[:2])]
    gaps.append(code.source[at:])
    fresh = [[block for block in blocks(gap) if plain(block) not in loose] for gap in gaps]
    parts, changes, ends, gone = [], [], [], []
    for index, old in enumerate(olds):
        if not parts or old and parts[-1][0] is not None:
            parts.append([index if old else None, index, index])
        elif old:
            parts[-1][0] = index
        parts[-1][2] = index

    def joined(text, gap, more):
        return glued(text, gap + more) + gap + more if text else more
    for number, (anchor, first, last) in enumerate(parts):
        above_it, below_it = b"".join(block + b"\n\n" for block in fresh[first]), b""
        for index in range(first, last + 1):
            row, gap = code.rows[index], gaps[index] if len(fresh[index]) == len(blocks(gaps[index])) else b"\n\n".join([b"", *fresh[index], b""])
            comment, text, end = code.source[begins[index]:row.start].strip(SPACE) and code.source[begins[index]:row.start], code.source[row.start:row.end], code.source[row.end:code.last(row)]
            if index != anchor:
                text = comment + text + end
                if anchor is None or index < anchor:
                    above_it = above_it + text if index == first else joined(above_it, gap, text)
                else:
                    tail = below_it or code.source[code.rows[anchor].end:code.last(code.rows[anchor])] or there.source[olds[anchor].end:there.last(olds[anchor])] or b" "
                    below_it += joined(tail, gap, text)[len(tail):]
                continue
            old = olds[index]
            above_it = joined(above_it, gap, b"") if index > first else above_it
            # An agent that leaves out a comment doesn't mean to delete it, and it may not have seen it.
            change = there.first(old) if comment else old.start, there.last(old) if end else old.end, comment + text + end
            # A helper can be sent alongside an unchanged declaration. Compare exactly what this edit replaces.
            if there.source[change[0]:change[1]] != change[2]:
                gone.append((old, *change[:2], row.name))
        if number == len(parts) - 1:
            for block in fresh[-1]:
                above_it, below_it = (above_it + b"\n\n" + block, b"") if anchor is None else (above_it, below_it + b"\n\n" + block)
        if anchor is None:
            ends.append(above_it.strip())
            continue
        start, stop = there.first(olds[anchor]), there.last(olds[anchor])
        # At the end of another line, a comment would belong to that one.
        inside, first_text = bool(there.source[there.source.rfind(b"\n", 0, start) + 1:start].strip()), above_it or change[2]
        above_it = b"\n" * (inside and first_text.startswith(b"//")) + above_it
        changes += [(start, start, above_it, None)] * bool(above_it)
        changes.append((*change[:2], change[2] if below_it or change[1] < stop else glued(change[2], there.source[change[1]:]), None))
        changes += [(stop, stop, glued(below_it, there.source[stop:]), None)] * bool(below_it)
    return changes, ends, gone


def pad(source, at, wanted):
    """The line ends that are missing above a place."""
    before = source[:at]
    return b"\n" * (wanted - breaks(before[len(before.rstrip()):])) if before.strip() else b""


def commented(source, at):
    """Whether a comment comes right before a place, which mustn't get to belong to what's new there."""
    before = source[:at].rstrip()
    return before[before.rfind(b"\n") + 1:].lstrip().startswith(b"//")


def added(there, texts):
    """New declarations go to the end of a file, but above main if that comes last."""
    source, rows = there.source, there.rows
    between = [bool(EMPTY.search(source, one.end, other.start)) for one, other in zip(rows, rows[1:])]
    gap = 1 + (2 * sum(between) >= len(between))
    text = (b"\n" * gap).join(texts)
    at = there.first(rows[-1]) if rows and rows[-1].name == "main" else len(source)
    above = 2 if commented(source, at) else gap
    return at, at, pad(source, at, above) + text + b"\n" * (gap if at < len(source) else 1), above


def imported(there, wanted, more):
    """Import what some code needs, unless the file already does. `wanted` has each module's names and use lines, and `more` says whether anything else changes."""
    changes, lines, source = [], [], there.source
    for path, (names, written) in wanted.items():
        same = [use for use in there.uses if use.path == path]
        known = {name.text for use in same for name in use.names}
        missing = [name for name in dict.fromkeys(names) if name not in known]
        if missing and same:
            *_, last = same[-1].names
            between = source[same[-1].names[-2].end:last.start] if len(same[-1].names) > 1 else b","
            between = between if re.fullmatch(rb"\s*,\s*", between) else b","
            changes.append((last.end, last.end, b"".join(between + name.encode() for name in missing), None))
        elif missing:
            lines.append(written[0] if len(written) == 1 else b"use " + path + b".{" + ",".join(missing).encode() + b"}")
    if lines and there.uses:
        at = there.uses[-1].last
        changes.append((at, at, b"\n" + b"\n".join(lines) + b"\n" * (source[at:].lstrip(b" \t\r")[:1] not in (b"\n", b"")), None))
    elif lines:
        at = there.first(there.rows[0]) if there.rows else len(source)
        changes.append((at, at, pad(source, at, 1 + commented(source, at)) + b"\n".join(lines) + b"\n" + b"\n" * more, 2))
    return changes


def applied(source, changes, name, known=()):
    """The new contents of a file, and which parts of them an agent knows: what it wrote itself, and what it knew before.

    Each change is a range, a new text and how many line ends can be around it. None leaves them alone. Where something came or went, two gaps can meet."""
    out, ranges, joints, at, previous = bytearray(), [], [], 0, []
    for start, end, text, gap, *owner in [*sorted(changes, key=lambda change: change[:2]), (len(source), len(source), b"", None)]:
        if start < at:
            # A combined import or insertion can come from several edits. Otherwise only reject the conflicting pair.
            raise Problem("usage", f"two edits change the same code in {name}. Join them", edits=previous + owner if previous and owner else None)
        ranges += [(len(out) + max(first, at) - at, len(out) + min(last, start) - at) for first, last in known if first < start and last > at]
        out += source[at:start]
        ranges.append((len(out), len(out) + len(text)))
        joints += [] if gap is None else [(len(out), gap), (len(out) + len(text), gap)]
        out += text
        at, previous = end, owner
    runs = {}
    for place, gap in joints:
        start = end = place
        while start and out[start - 1] in SPACE:
            start -= 1
        while end < len(out) and out[end] in SPACE:
            end += 1
        # Spaces at the end of the line before can be a part of its comment.
        start = max(start, out.find(b"\n", start, end)) if start else 0
        runs[start, end] = max(gap, runs.get((start, end), 0))
    for (start, end), gap in sorted(runs.items(), reverse=True):
        gap = 0 if not start else 1 if end == len(out) else gap
        if start < end and (breaks(out[start:end]) > gap or end == len(out)):
            keep = out[start:end].rfind(b"\n") + 1 + start
            keep = end if end == len(out) else keep
            less = keep - start - gap
            out[start:keep] = b"\n" * gap
            ranges = [tuple(place if place <= start else max(place - less, start) for place in one) for one in ranges]
    return bytes(out), sorted(one for one in ranges if one[0] < one[1])


def covered(source, start, end, known):
    """Whether an agent knows all of some code. Nobody has to know the spaces."""
    for first, last in known:
        if last > start:
            if source[start:max(min(first, end), start)].strip():
                return False
            start = max(start, last)
        if start >= end:
            return True
    return not source[start:end].strip()


def edited(name, source, edits, read, known=(), where=None):
    """Apply all edits of one file. `read` parses some code, and `known` are the parts of the file that the agent knows. A problem says which edit it's about.

    Returns the new contents, the parts of them that the agent knows, the names that it declared, and what went away: a name, the range and the new name."""
    where = where or name
    # Nobody sees how the lines of a file end, so new ones end like the others.
    edits = [{key: value.replace("\r\n", "\n") for key, value in edit.items()} for edit in edits]
    windows = 0 < source.count(b"\r\n") == source.count(b"\n")
    if windows:
        known = [tuple(place - source.count(b"\r\n", 0, place) for place in one) for one in known]
        source = source.replace(b"\r\n", b"\n")
    there, changes, ends, wanted, gone, sent = None, [], [], {}, [], []
    for index, edit in enumerate(edits):
        try:
            symbol = edit.get("symbol")
            if there is None and (symbol or "code" in edit):
                if re.search(rb"\r(?!\n)", source):
                    raise Problem("usage", f"a line of {where} ends in a way that only old_text and new_text can deal with")
                there = Code(source) if empty(source) else read(name, source)
            matches = [row for row in there.rows if row.name == symbol] if symbol else []
            if symbol and not matches:
                raise Problem("unknown_name", f"{where} doesn't declare {symbol}")
            if "code" not in edit:
                if len(matches) > 1:
                    raise Problem("usage", f"{where} declares {symbol} {len(matches)} times. Pass file and a unique old_text without symbol")
                first, last = (there.first(matches[0]), there.last(matches[0])) if matches else (0, len(source))
                change = replaced(source, first, last, edit["old_text"].encode(), edit["new_text"].encode(), f"{symbol} in {where}" if symbol else where, symbol)
                changes.append((*change, index))
                continue
            code = edit["code"].encode()
            code = read("code", code) if code.strip() else Code(code)
            more, last, left = declared(there, code, symbol, where)
            changes.extend((*change, index) for change in more)
            ends.extend(last)
            gone.extend(left)
            sent.extend(row.name for row in code.rows)
            for use in code.uses:
                names, written = wanted.setdefault(use.path, ([], []))
                names += [name.text for name in use.names]
                written.append(code.source[use.first:use.last])
        except Problem as problem:
            problem.details.setdefault("edits", [index])
            raise
    if ends:
        changes.append(added(there, ends))
    # Imports come first where a declaration starts at the same place.
    changes = (imported(there, wanted, bool(changes or there.rows)) if wanted else []) + changes
    text, ranges = applied(source, changes, where, known)
    gone = [(row.name, start, end, new) for row, start, end, new in gone]
    if windows:
        gone = [(old, *(place + source.count(b"\n", 0, place) for place in places), new) for old, *places, new in gone]
        ranges = [tuple(place + text.count(b"\n", 0, place) for place in one) for one in ranges]
        text = text.replace(b"\n", b"\r\n")
    return SimpleNamespace(new=text, known=ranges, sent=sent, gone=gone)
