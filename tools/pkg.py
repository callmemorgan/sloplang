"""Lock local packages in slop.packages, and check every lock that a project leads to.

The compiler has the last word (compiler/host_packages.slop). The reader here follows
the same rules, so that the other tools can find a package without starting it.
"""

import argparse
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys

if os.name == "nt":
    from lab import win_files
    from lab.win32 import native

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "slop.packages"
NAME = re.compile(rb"[A-Za-z_][A-Za-z_0-9]*")
DIGEST = re.compile(rb"[0-9a-f]{64}")
KEYWORDS = frozenset(b"fn type let mut in if then else match while for true false requires ensures invariant decreases prove ghost where "
                     b"pub use move return break continue".split())
LINKS = "without symlinks"


class Refused(Exception):
    """Why a manifest or a package can't be used, with the place in the manifest that says so."""

    def __init__(self, code, message, file=None, data=b"", start=0, end=0):
        super().__init__(message)
        self.code, self.file, self.data, self.start, self.end = code, file, data, start, end


class Row:
    """One line of a manifest."""

    __slots__ = ("name", "path", "digest", "start", "end")

    def __init__(self, name, path, digest, start, end):
        self.name, self.path, self.digest, self.start, self.end = name, path, digest, start, end


class Package:
    """A locked package. `sources` holds the contents of its files by their relative path."""

    def __init__(self, name, folder, row, owner, rows, manifest, sources):
        self.name, self.folder, self.digest, self.owner = name, folder, row.digest, owner
        self.rows, self.manifest, self.sources, self.direct = rows, manifest, sources, owner is None

    @property
    def uses(self):
        return {row.name for row in self.rows}


def frame(*values):
    return b"".join(b"%d:" % len(value) + value for value in values)


def digest(sources, rows=()):
    """What a lock covers: each source, then the names and the digests in the package's own manifest."""
    found = hashlib.sha256()
    for path, source in sorted(sources.items(), key=lambda item: os.fsencode(item[0]).split(b"/")):
        found.update(frame(os.fsencode(path), source))
    if rows:
        found.update(frame(MANIFEST.encode()))
        for row in sorted(rows, key=lambda row: row.name):
            found.update(frame(row.name.encode(), row.digest.encode()))
    return found.hexdigest()


def canonical(rows):
    """A manifest for packages that lie next to each other in folders with their names. It has the same digest."""
    return "".join(f"{row.name} ../{row.name} {row.digest}\n" for row in sorted(rows, key=lambda row: row.name)).encode()


def below(path, folder):
    if os.name == "nt":
        path, folder = map(os.path.normcase, (path, folder))
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def regular(path):
    """The contents of a file, or None if nothing is there. Never follow a link in its place."""
    try:
        if os.name == "nt":
            file = win_files.regular(path)
        else:
            file = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    with open(file, "rb") as stream:
        if not stat.S_ISREG(os.fstat(file).st_mode):
            raise OSError(f"{path} is not a regular file")
        return stream.read()


def read(folder):
    """The manifest in a folder, or None if there isn't one."""
    file = os.path.join(folder, MANIFEST)
    try:
        data = regular(file)
    except OSError:
        raise Refused("package_manifest", f"{MANIFEST} must be a readable regular file, {LINKS}", file) from None
    if data is None:
        return None
    try:
        if b"\0" in data:
            raise ValueError
        data.decode()
    except ValueError:
        raise Refused("package_manifest", "expected UTF-8 without NUL bytes", file, data) from None
    return data


def parse(data, file):
    """The rows of a manifest. Blank lines and comments have no meaning."""
    rows = []
    for line in re.finditer(rb"[^\r\n]+", data):
        text = line[0].strip(b" \t")
        if not text or text.startswith(b"#"):
            continue
        fields, start = re.split(rb"[ \t]+", text), line.start() + line[0].index(text)
        place = file, data, start, start + len(text)
        name = fields[0]
        if not NAME.fullmatch(name) or name in KEYWORDS or name == b"std":
            raise Refused("package_name", f"{os.fsdecode(name)}: expected a package identifier other than std", *place)
        if len(fields) != 3 or not DIGEST.fullmatch(fields[2]):
            raise Refused("package_manifest", f"{name.decode()}: expected NAME DIRECTORY SHA256 with a lowercase hex digest", *place)
        if any(row.name == name.decode() for row in rows):
            raise Refused("package_name", f"{name.decode()}: duplicate package name", *place)
        rows.append(Row(name.decode(), fields[1].decode(), fields[2].decode(), *place[2:]))
    return rows


def scan(folder):
    """Every Slop source below a folder, also hidden ones. Linked folders aren't part of a package, and a linked source is refused."""
    found, waiting = {}, [("", folder)]
    while waiting:
        short, place = waiting.pop()
        try:
            with os.scandir(place) as entries:
                for entry in sorted(entries, key=lambda entry: entry.name):
                    path, place = f"{short}{entry.name}", entry.path
                    if os.name == "nt" and win_files.reparse(entry.path):
                        if entry.name.endswith(".slop"):
                            raise OSError
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        waiting.append((path + "/", entry.path))
                    elif entry.name.endswith(".slop"):
                        found[path] = data = regular(entry.path) if entry.is_file(follow_symlinks=False) else None
                        if data is None:
                            raise OSError
                        if b"\0" in data:
                            raise Refused("package_source", f"NUL in package source {entry.path}")
        except OSError:
            raise Refused("package_source", f"cannot read package tree or found a non-regular source at {place}") from None
    return found


def directory(base, path):
    """Where a manifest in the folder `base` finds a package, or None for a path that isn't allowed."""
    sibling = path.startswith("../")
    parts = path[3 * sibling:].split("/")
    if any(part in ("", ".", "..") or "\\" in part or os.name == "nt" and not win_files.component(part) for part in parts):
        return None
    return os.path.join(os.path.dirname(base) if sibling else base, *parts)


class Locks:
    """The packages of a project, with everything that their own manifests declare.

    Without `report`, the first problem ends the search. Otherwise it gets each one, and packages that differ from
    their lock stay in the list. `measure` can replace the digest of a folder, and `manifest` the one on disk."""

    def __init__(self, root, std=None, report=None, measure=None, manifest=None):
        self.root, self.std, self.report, self.measure = os.path.realpath(root), std and os.path.realpath(std), report, measure
        self.file, self.packages, self.open = os.path.join(self.root, MANIFEST), {}, []
        self.manifest, self.rows = manifest, []
        try:
            if manifest is None:
                self.manifest = read(self.root)
            self.rows = parse(self.manifest or b"", self.file)
        except Refused as problem:
            self.refuse(problem)
        self.declare(None, self.root, self.file, self.manifest, self.rows)

    def refuse(self, problem):
        if not self.report:
            raise problem
        self.report(problem)

    def declare(self, owner, base, file, manifest, rows):
        for row in rows:
            try:
                self.add(owner, base, row)
            except Refused as problem:
                if not problem.file:
                    # The package is the problem, so point at the line that declares it.
                    problem.file, problem.data, problem.start, problem.end = file, manifest, row.start, row.end
                self.refuse(problem)

    def add(self, owner, base, row):
        name, folder = row.name, directory(base, row.path)
        misplaced = folder is None and Refused("package_path", f"{name}: expected a relative path under the project or a sibling directory")
        if known := self.packages.get(name):
            where = os.path.join(known.owner.folder if known.owner else self.root, MANIFEST)
            if known in self.open:
                loop = " -> ".join(package.name for package in [*self.open[self.open.index(known):], known])
                raise Refused("package_cycle", f"{name}: packages depend on each other: {loop}")
            if known.digest != row.digest:
                raise Refused("package_conflict", f"{name}: locked as {row.digest} here but as {known.digest} in {where}")
            if misplaced:
                raise misplaced
            if known.folder != folder:
                raise Refused("package_conflict", f"{name}: found at {folder} here but at {known.folder} in {where}")
            known.direct |= owner is None
            return
        if misplaced:
            raise misplaced
        if below(self.root, folder) or os.path.isdir(os.path.join(self.root, name)):
            raise Refused("package_conflict", f"{name}: package conflicts with a project directory")
        if owner and os.path.isdir(os.path.join(base, name)):
            raise Refused("package_conflict", f"{name}: package conflicts with a directory in {owner.name}")
        for other in self.packages.values():
            if below(folder, other.folder) or below(other.folder, folder):
                raise Refused("package_conflict", f"{name}: package overlaps {other.name}")
        if self.std and (below(folder, self.std) or below(self.std, folder)):
            raise Refused("package_conflict", f"{name}: package overlaps the standard library")
        if not os.path.isdir(folder) or os.path.realpath(folder) != folder:
            raise Refused("package_root", f"{name}: expected a package directory {LINKS}")
        try:
            sources, unread = scan(folder), None
        except Refused as problem:
            sources, unread = {}, Refused(problem.code, f"{name}: {problem}")
        # If both have a problem, the compiler tells about the manifest.
        manifest = read(folder)
        rows = parse(manifest or b"", os.path.join(folder, MANIFEST))
        if unread:
            raise unread
        actual = self.measure(folder) if self.measure else digest(sources, rows)
        package = Package(name, folder, row, owner, rows, manifest, sources)
        if actual != row.digest:
            drift = Refused("package_digest", f"{name}: expected SHA-256 {row.digest}, actual {actual}")
            if not self.report:
                raise drift
            # What it declares can still have problems of its own.
            drift.file, drift.start, drift.end = os.path.join(base, MANIFEST), row.start, row.end
            drift.data = (owner.manifest if owner else self.manifest) or b""
            self.report(drift)
        self.packages[name] = package
        self.open.append(package)
        self.declare(package, folder, os.path.join(folder, MANIFEST), manifest, rows)
        self.open.pop()

    def visible(self, owner=None):
        """The names that the project or a package can import. A package without rows of its own sees those of the project."""
        if owner and owner.rows:
            return owner.uses
        return {name for name, package in self.packages.items() if package.direct}

    def holding(self, path):
        """The package that a file belongs to, or None."""
        return next((package for package in self.packages.values() if below(path, package.folder)), None)

    def files(self):
        """Every manifest and locked source, by its full path."""
        found = {} if self.manifest is None else {self.file: self.manifest}
        for package in self.packages.values():
            found.update((os.path.normpath(os.path.join(package.folder, path)), source) for path, source in package.sources.items())
            if package.manifest is not None:
                found[os.path.join(package.folder, MANIFEST)] = package.manifest
        return found


# The command

def say(text):
    print(f"slop pkg: {text}", file=sys.stderr)


def shown(path):
    try:
        near = os.path.relpath(path)
    except ValueError:  # A different drive.
        return path
    return path if near.startswith(os.path.join("..", "..", "")) else near


def explain(problem):
    if not problem.file:
        return str(problem)
    line = problem.data.count(b"\n", 0, problem.start) + 1
    return f"{shown(problem.file)}:{line}: {problem}"


def compiler():
    if os.name == "nt":
        return os.environ.get("SLOPC") or native("slopc")
    chosen = os.environ.get("SLOPC") or str(ROOT / "build/slopc")
    if not (found := shutil.which(chosen)):
        raise Refused("usage", f"cannot find {chosen}. Run make check or set SLOPC")
    return os.path.realpath(found)


def measure(folder):
    """Ask the compiler for the digest of a package."""
    done = subprocess.run([compiler(), "--package-digest", folder], stdin=subprocess.DEVNULL, capture_output=True, check=False)
    if done.returncode == 0 and DIGEST.fullmatch(done.stdout.removesuffix(b"\n")):
        return done.stdout.decode().strip()
    text = done.stderr.decode(errors="replace").strip() or f"the compiler exited with {done.returncode}"
    place, found, message = text.partition(":1:1: module 0 0 ")
    raise Refused("package_source", f"{shown(place)}: {message}" if found else text)


def run_digest(args):
    print(measure(args.directory))
    return 0


def replaced(data, row, name, path, value):
    """The manifest with one new or changed row. Everything else stays as it is."""
    if row:
        text = data[row.start:row.end]
        gaps = re.findall(rb"[ \t]+", text)
        return data[:row.start] + name + gaps[0] + path + gaps[1] + value + data[row.end:]
    line = b"\r\n" if b"\r\n" in data else b"\n"
    return data + line * (bool(data) and not data.endswith((b"\n", b"\r"))) + b" ".join((name, path, value)) + line


def store(file, before, after):
    """Swap in a whole new manifest, unless somebody has changed the old one."""
    draft = os.path.join(os.path.dirname(file), f".{MANIFEST}.{secrets.token_hex(8)}")
    mode = 0o666 if before is None else stat.S_IMODE(os.lstat(file).st_mode)
    try:
        with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666), "wb") as out:
            if before is not None and os.name != "nt":
                os.fchmod(out.fileno(), mode)
            out.write(after)
            out.flush()
            os.fsync(out.fileno())
        if read(os.path.dirname(file)) != before:
            raise Refused("stale", f"{shown(file)} has just changed. Try again")
        if before is None:
            # Unlike a rename, this never replaces a file.
            os.link(draft, file)
        else:
            (win_files.replace if os.name == "nt" else os.replace)(draft, file)
            draft = None
    except FileExistsError:
        raise Refused("stale", f"{shown(file)} has just changed. Try again") from None
    except OSError as error:
        raise Refused("not_editable", f"cannot write {shown(file)}: {error.strerror}") from None
    finally:
        if draft and os.path.lexists(draft):
            os.unlink(draft)


def run_lock(args):
    if args.manifest is not None and os.path.basename(args.manifest) != MANIFEST:
        raise Refused("usage", f"--manifest needs a file called {MANIFEST}, because the compiler reads no other")
    folder = (args.root if args.manifest is None else os.path.dirname(args.manifest)) or "."
    if not os.path.isdir(folder):
        raise Refused("usage", f"{folder} is not a folder")
    folder = os.path.realpath(folder)
    file, before = os.path.join(folder, MANIFEST), read(folder)
    rows = parse(before or b"", file)
    # Completion in a shell adds a slash.
    path = args.directory.replace(os.sep, "/").rstrip("/").removeprefix("./")
    place = directory(folder, path)
    if place is None or re.search(r"[ \t\r\n\0]", path):
        raise Refused("package_path", f"write the folder of {args.name} as {shown(file)} will name it: a path below {shown(folder)}, or ../ and "
                      "a path next to it, without spaces")
    if not NAME.fullmatch(os.fsencode(args.name)) or os.fsencode(args.name) in KEYWORDS or args.name == "std":
        raise Refused("package_name", f"{args.name}: expected a package identifier other than std")
    if not os.path.isdir(place) or os.path.realpath(place) != place:
        raise Refused("package_root", f"{args.name}: {shown(place)} is not a package directory {LINKS}")
    value = measure(place)
    entry = f"{args.name} {path} {value}\n".encode()
    # Check this package and everything below it as if nothing else was declared. Another row can be the next one to update.
    Locks(folder, library(), manifest=entry, measure=measure)
    old = next((row for row in rows if row.name == args.name), None)
    after, left = replaced(before or b"", old, args.name.encode(), os.fsencode(path), value.encode()), []
    Locks(folder, library(), left.append, measure, after)
    start = old.start if old else len(after.rstrip()) - len(entry.rstrip())
    if wrong := next((problem for problem in left if (problem.file, problem.start) == (file, start)), None):
        raise wrong
    done = "Added" if not old else "Kept" if after == before else "Updated"
    if after != before:
        store(file, before, after)
    print(f"{done} {args.name} {path} {value} in {shown(file)}")
    for problem in left:
        say(f"still wrong: {explain(problem)}")
    return 0


def library():
    """The compiler's own library, which no package may contain."""
    folder = Path(compiler()).parents[1] / "std"
    return str(folder) if folder.is_dir() else None


def advice(problem):
    """How to accept the files as they are now, after a review."""
    row = next((row for row in parse(problem.data, problem.file) if row.start == problem.start), None)
    root = shown(os.path.dirname(problem.file))
    return f"slop pkg lock {row.name} {row.path}{'' if root == '.' else f' --root {root}'}" if row else None


def run_check(args):
    if not os.path.isdir(args.directory):
        raise Refused("usage", f"{args.directory} is not a folder")
    found = []
    locks = Locks(args.directory, library(), report=found.append, measure=measure)
    if locks.manifest is None and not found:
        raise Refused("usage", f"{shown(locks.root)} has no {MANIFEST}")
    for problem in found:
        say(explain(problem))
    # A lock covers the locks below it, so the lowest one comes first.
    drifted = [problem for problem in found if problem.code == "package_digest"]
    if drifted:
        say("review the changes. To accept them, run these in order, and check again after each one:")
        for problem in reversed(drifted):
            print(f"  {advice(problem)}", file=sys.stderr)
    if found:
        return 1
    for package in locks.packages.values():
        print(f"{package.name}  {shown(package.folder)}" + (f"  (from {package.owner.name})" if package.owner else ""))
    count = len(locks.packages)
    print(f"{count} package{'s' * (count != 1)} match{'es' * (count == 1)} {'its lock' if count == 1 else 'their locks'}.")
    return 0


def main():
    parser = argparse.ArgumentParser(prog="slop pkg", description="Lock local packages and check their locks. See docs/packages.md.", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", metavar="(digest | lock | check)", required=True)
    one = commands.add_parser("digest", help="print the digest of a package", description="Print the digest of a package.", allow_abbrev=False)
    one.add_argument("directory", metavar="DIR", help="the folder of the package")
    one.set_defaults(run=run_digest)
    one = commands.add_parser("lock", help="add or update a package", description=f"Add a package to {MANIFEST}, or accept its files as they are now.",
                              allow_abbrev=False)
    one.add_argument("name", metavar="NAME", help="the first name in its imports")
    one.add_argument("directory", metavar="DIR", help="its folder, as seen from the folder with the manifest")
    where = one.add_mutually_exclusive_group()
    where.add_argument("--root", metavar="DIR", help="the folder with the manifest (default: this one)")
    where.add_argument("--manifest", metavar="FILE", help=f"the {MANIFEST} to change")
    one.set_defaults(run=run_lock)
    one = commands.add_parser("check", help="check every lock, also those of packages", description="Check every lock that a project leads to.",
                              allow_abbrev=False)
    one.add_argument("directory", metavar="DIR", nargs="?", default=".", help="the folder with the manifest (default: this one)")
    one.set_defaults(run=run_check)
    args = parser.parse_args()
    try:
        return args.run(args)
    except Refused as problem:
        say(explain(problem))
        return 2 if problem.code == "usage" else 1
    except (OSError, ValueError) as error:
        say(error)
        return 2


if __name__ == "__main__":
    sys.exit(main())
