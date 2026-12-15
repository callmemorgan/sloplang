"""Read-only disk usage probes for the pinned bdu command line."""

import json
import os

from .options import Probe


def populate(root):
    # Distinct apparent sizes make ranks unambiguous. A single chain of
    # directories also fixes the order of the per-directory totals.
    for name, length in (
        ("release/v1.zip", 16_717),
        ("release/docs.zip", 9_797),
        ("release/change log.txt", 1_856),
        ("project/README.md", 230),
        ("project/src/core.rs", 1_301),
        ("project/src/util.rs", 760),
        ("project/src/tests/check.rs", 913),
        ("project/src/tests/expected.txt", 381),
        ("job/input.txt", 615),
        ("job/cache/entry", 2_841),
        ("copies/original", 189),
        ("links/note.txt", 56),
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * length)

    (root / "job/cache/CACHEDIR.TAG").write_bytes(b"Signature: 8a477f597d28d172789f06886806bc55\n")
    (root / "copies/backup").hardlink_to(root / "copies/original")
    (root / "links/latest").symlink_to("../release/docs.zip")
    (root / "allocated").mkdir()
    with (root / "allocated/store.db").open("wb") as db:
        db.write(b"db\n")
        db.truncate(2_235_141)

    # Keep file metadata in the export comparison. Only the time of the
    # export itself varies between runs.
    release = root / "release"
    for path in (*release.iterdir(), release):
        os.utime(path, (1_700_000_000, 1_700_000_000))

    # The same two files changed rank between saved scans.
    for name, size in (("before.ncdu", 900), ("after.ncdu", 5_600)):
        snapshot = [1, 0, {"progname": "ncdu", "progver": "1.0", "timestamp": 1_700_000_000},
                    [{"name": "reports"},
                     {"name": "tasks.csv", "asize": size, "dsize": 4096 if size < 4096 else 8192},
                     {"name": "staff.csv", "asize": 3_123, "dsize": 4096}]]
        (root / name).write_bytes(json.dumps(snapshot).encode() + b"\n")


OPTIONS = {
    "--top": Probe(("--apparent", "--paths-only", "--top", "2", "release"),
                   ("--apparent", "--paths-only", "release")),
    "--json": Probe(("--apparent", "--json", "release"), ("--apparent", "release"), order="du-json"),
    "--by-ext": Probe(("--apparent", "--by-ext", "release"), ("--apparent", "release"), order="du-summary"),
    "--flat": Probe(("--apparent", "--flat", "project"), ("--apparent", "project"), order="du-summary"),
    "--tree": Probe(("--apparent", "--tree", "project"), ("--apparent", "project"), order="du-summary"),
    "--max-depth": Probe(("--apparent", "--paths-only", "--max-depth", "1", "project"),
                         ("--apparent", "--paths-only", "project")),
    "--min-bytes": Probe(("--apparent", "--paths-only", "--min-bytes", "10K", "release"),
                         ("--apparent", "--paths-only", "release")),
    "--apparent": Probe(("--apparent", "--summarize", "allocated"), ("--summarize", "allocated")),
    "--paths-only": Probe(("--apparent", "--paths-only", "release"),
                          ("--apparent", "release"), order="du-summary"),
    "--print0": Probe(("--apparent", "--print0", "release"), ("--apparent", "--paths-only", "release")),
    "--threads": "Changing the worker count should leave the result unchanged.",
    "--exclude": Probe(("-b", "--summarize", "--exclude", "*.zip", "release"),
                       ("-b", "--summarize", "release")),
    "--exclude-caches": Probe(("-b", "--summarize", "--exclude-caches", "job"), ("-b", "--summarize", "job")),
    "--exclude-kernfs": "The fixture contains no virtual kernel filesystems.",
    "--one-file-system": "The fixture has no mount points to cross.",
    "--export-json": Probe(("--apparent", "--export-json", "-", "release"),
                           ("--apparent", "release"), order="ncdu"),
    "--import-file": Probe(("--apparent", "--paths-only", "--import-file", "after.ncdu"),
                           ("--apparent", "--paths-only", "--import-file", "before.ncdu")),
    "--read-only": "This switch controls deletion in the interactive interface.",
    "--no-tui": "Piped output already selects the noninteractive interface.",
    "--si": Probe(("--apparent", "--si", "release"), ("--apparent", "release"), order="du-summary"),
    "--summarize": Probe(("-b", "--summarize", "project"), ("-b", "project")),
    "--total": Probe(("-b", "--summarize", "--total", "project", "release"),
                     ("-b", "--summarize", "project", "release")),
    "--dereference": Probe(("-b", "--summarize", "--dereference", "links"), ("-b", "--summarize", "links")),
    "--count-links": Probe(("-b", "--summarize", "--count-links", "copies"), ("-b", "--summarize", "copies")),
    "-b": Probe(("-b", "--summarize", "release"), ("--summarize", "release")),
    "-k": Probe(("-k", "--apparent", "allocated"), ("--apparent", "allocated"), order="du-summary"),
    "-m": Probe(("-m", "--apparent", "--summarize", "allocated"), ("--apparent", "--summarize", "allocated")),
    "--human-readable": Probe(("--human-readable", "--apparent", "--summarize", "release"),
                              ("--apparent", "--summarize", "release")),
    "--threshold": Probe(("-b", "--threshold", "2K", "project"), ("-b", "project")),
    "--sort": Probe(("--apparent", "--paths-only", "--sort", "name", "release"),
                    ("--apparent", "--paths-only", "release")),
}
