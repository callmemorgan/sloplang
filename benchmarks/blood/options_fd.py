"""Read-only file finder probes. Run from the root populated below."""

from hashlib import sha1
import os
import struct

from .options import Probe


def _index(files):
    # Git index v2. Each big-endian entry includes the blob ID, a NUL-terminated
    # relative name, and zero padding to the next eight-byte entry boundary.
    data = bytearray(struct.pack(">4sII", b"DIRC", 2, len(files)))
    for path, contents in sorted(files.items()):
        name = path.encode()
        blob = sha1(b"blob %d\0" % len(contents) + contents).digest()
        entry = struct.pack(">10I20sH", 0, 0, 0, 0, 0, 0, 0o100644, 0, 0,
                            len(contents), blob, len(name)) + name + b"\0"
        data.extend(entry.ljust((len(entry) + 7) // 8 * 8, b"\0"))
    return bytes(data) + sha1(data).digest()


def populate(root):
    for path in (
        "files/docs/archive", "links", "chain/first/second/third",
        "repo/.git", "dates", "sizes", "records",
    ):
        (root / path).mkdir(parents=True, exist_ok=True)
    for name in (
        "readme.md", "README.txt", "docs/notes.txt", "docs/release-notes.txt",
        "docs/archive/notes.txt", ".draft.md", "result.tmp", "build4.csv", "build.csv",
        "a.b", "axb",
    ):
        (root / "files" / name).write_bytes(b"report\n")
    (root / "records/two\nlines.txt").write_bytes(b"record\n")
    (root / "links/manual").symlink_to("../files/docs", target_is_directory=True)
    for n in (16, 1024, 2300):
        (root / "sizes" / f"part-{n}").write_bytes(b"x" * n)
    for name, stamp in (("old", 946684800), ("new", 1704067200)):
        path = root / "dates" / name
        path.write_bytes(b"log\n")
        os.utime(path, (stamp, stamp))
    repo = root / "repo"
    (repo / ".gitignore").write_bytes(b"cached.log\n")
    (repo / ".fdignore").write_bytes(b"local.log\n")
    for file in ("cached.log", "local.log", ".secret.log", "saved.log", "untracked.log"):
        (repo / file).write_bytes(b"entry\n")
    (repo / ".git/index").write_bytes(_index({"saved.log": b"entry\n", "removed.log": b"gone\n"}))


OPTIONS = {
    "--extension": Probe(("--extension", "md", "", "files"), ("--extension", "csv", "", "files"),
                         order="lines"),
    "--type": Probe(("--type", "d", "", "files"), ("--type", "f", "", "files"), order="lines"),
    "--max-depth": Probe(("--max-depth", "1", "", "files"), ("", "files"), order="lines"),
    "--min-depth": Probe(("--min-depth", "2", "", "files"), ("", "files"), order="lines"),
    "--exact-depth": Probe(("--exact-depth", "2", "", "files"), ("", "files"), order="lines"),
    "--hidden": Probe(("--hidden", "draft", "files"), ("draft", "files")),
    "--no-ignore": Probe(("--no-ignore", "log$", "repo"), ("log$", "repo"), order="lines"),
    "--no-ignore-vcs": Probe(("--no-ignore-vcs", "log$", "repo"), ("log$", "repo"), order="lines"),
    "--unrestricted": Probe(("--unrestricted", "log$", "repo"), ("log$", "repo"), order="lines"),
    "--follow": Probe(("--follow", "notes", "links"), ("notes", "links"), order="lines"),
    "--no-follow": Probe(("--follow", "--no-follow", "notes", "links"),
                         ("--follow", "notes", "links"), order="lines"),
    "--exclude": Probe(("--exclude", "archive", "notes", "files"), ("notes", "files"), order="lines"),
    "--base-directory": Probe(("--base-directory", "files", "readme"), ("readme",), order="lines"),
    "--tracked": Probe(("--tracked", "log$", "repo"), ("log$", "repo"), order="lines"),
    "--and": Probe(("--and", "release", "notes", "files"), ("notes", "files"), order="lines"),
    "--size": Probe(("--size", "+1ki", "", "sizes"), ("", "sizes"), order="lines"),
    "--changed-within": Probe(("--changed-within", "2022-01-01", "", "dates"), ("", "dates"), order="lines"),
    "--changed-before": Probe(("--changed-before", "2022-01-01", "", "dates"), ("", "dates"), order="lines"),
    "--exec": "Would run an external command per result",
    "--exec-batch": "Would run an external command on the result set",
    "--threads": "Worker count has no deterministic effect on the result set",
    # Each directory has just one child. The first N entries are independent
    # of both sibling ordering and parallel work scheduling.
    "-1": Probe(("-1", "", "chain"), ("", "chain"), order="lines"),
    "--list-details": "Would invoke an external listing command",
    "--max-results": Probe(("--max-results", "2", "", "chain"), ("", "chain"), order="lines"),
    "--prune": Probe(("--prune", "docs|notes", "files"), ("docs|notes", "files"), order="lines"),
    "--one-file-system": "The fixture has only one filesystem",
    "--fixed-strings": Probe(("--fixed-strings", "a.b", "files"), ("a.b", "files"), order="lines"),
    "--glob": Probe(("--glob", "build?.csv", "files"), ("build?.csv", "files")),
    "--full-path": Probe(("--full-path", "archive.*notes", "files"), ("archive.*notes", "files")),
    "--ignore-case": Probe(("--ignore-case", "README", "files"), ("README", "files"), order="lines"),
    "--case-sensitive": Probe(("--case-sensitive", "readme", "files"), ("readme", "files"), order="lines"),
    "--print0": Probe(("--print0", "^two", "records"), ("^two", "records")),
    "--absolute-path": Probe(("--absolute-path", "release-notes", "files"), ("release-notes", "files")),
    "--strip-cwd-prefix": Probe(("--strip-cwd-prefix=never", "release-notes"), ("release-notes",)),
    "--color": Probe(("--color", "always", "release-notes", "files"),
                     ("--color", "never", "release-notes", "files")),
    "--quiet": Probe(("--quiet", "release-notes", "files"), ("release-notes", "files")),
    "--has-results": Probe(("--has-results", "missing", "files"), ("missing", "files")),
    "--show-errors": "Requires a traversal error and a diagnostic on stderr",
}
