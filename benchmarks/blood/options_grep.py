import gzip

from .options import Probe


def populate(root):
    (root / "events.log").write_bytes(
        b"boot\n  retry id=17 retry\nready\nidle\nrestart\n"
        b"RETRY id=25\n  retry id=41\nfinished\n"
    )
    (root / "names.txt").write_text("café\n東京\ncafe\n", encoding="utf-8")
    (root / "diagnostics.txt").write_bytes(
        b"ERR.code\nerr.code timeout\nerrXcode\npre_err.code\nerr.code\n"
    )
    (root / "records").mkdir()
    (root / "records" / "record.dat").write_bytes(b"\0status=active\0status=closed\0")
    (root / "windows.txt").write_bytes(b"open\r\nclosed\r\n")
    (root / "legacy.txt").write_bytes(b"caf\xe9 noir\n")
    (root / "events.gz").write_bytes(gzip.compress(b"retry id=20\nfinished\n", mtime=0))
    (root / "terms").write_bytes(b"retry\nfinished\n")
    (root / "ignore-rules").write_bytes(b"*.md\n")
    (root / "project" / ".git" / "info").mkdir(parents=True)
    (root / "project" / ".git" / "info" / "exclude").write_bytes(b"backup.txt\n")
    (root / "project" / ".gitignore").write_bytes(b"build.txt\nnested/temp.txt\n")
    (root / "project" / ".ignore").write_bytes(b"vendor.txt\n")
    (root / "project" / "nested").mkdir()
    for file in (
        "app.rs", "README.MD", "notes.md", "log.txt", ".env", "backup.txt",
        "build.txt", "vendor.txt", "nested/temp.txt", "nested/api.rs",
    ):
        (root / "project" / file).write_bytes(b"TODO review\n")
    (root / "project" / "latest").symlink_to("log.txt")
    (root / "project" / "manual.txt").write_bytes(b"intro\n" * 200 + b"TODO revise\n")
    (root / "project" / "done.rs").write_bytes(b"complete\n")
    (root / "draft").mkdir()
    (root / "draft" / ".gitignore").write_bytes(b"temp.txt\n")
    (root / "draft" / "temp.txt").write_bytes(b"TODO check\n")
    (root / "draft" / "plan.txt").write_bytes(b"TODO review\n")


OPTIONS = {
    "--regexp": Probe(
        ("--regexp", "retry", "--regexp", "restart", "events.log"),
        ("--regexp", "retry", "events.log"),
    ),
    "--file": Probe(
        ("--file", "terms", "events.log"),
        ("--regexp", "retry", "events.log"),
    ),
    "--fixed-strings": Probe(
        ("--fixed-strings", "err.code", "diagnostics.txt"),
        ("err.code", "diagnostics.txt"),
    ),
    "--multiline": Probe(
        ("--multiline", r"boot\s+retry", "events.log"),
        (r"boot\s+retry", "events.log"),
    ),
    "--multiline-dotall": Probe(
        ("--multiline", "--multiline-dotall", "boot.*ready", "events.log"),
        ("--multiline", "boot.*ready", "events.log"),
    ),
    "--pcre2": Probe(
        ("--pcre2", "-o", "[[:alpha:]]+", "names.txt"),
        ("-o", "[[:alpha:]]+", "names.txt"),
    ),
    "--auto-hybrid-regex": Probe(
        ("--pcre2", "--auto-hybrid-regex", "-o", "[[:word:]]+", "names.txt"),
        ("--pcre2", "-o", "[[:word:]]+", "names.txt"),
    ),
    "--engine": Probe(
        ("--engine", "pcre2", "^[[:alnum:]]+$", "names.txt"),
        ("--engine", "default", "^[[:alnum:]]+$", "names.txt"),
    ),
    "--no-unicode": Probe(
        ("--no-unicode", "-i", "CAFÉ", "names.txt"),
        ("-i", "CAFÉ", "names.txt"),
    ),
    "--no-pcre2-unicode": Probe(
        ("-P", "--no-pcre2-unicode", "-o", r"\w+", "names.txt"),
        ("-P", "-o", r"\w+", "names.txt"),
    ),
    "--ignore-case": Probe(
        ("--ignore-case", "retry", "events.log"),
        ("retry", "events.log"),
    ),
    "--case-sensitive": Probe(
        ("-i", "--case-sensitive", "RETRY", "events.log"),
        ("-i", "RETRY", "events.log"),
    ),
    "--smart-case": Probe(
        ("--smart-case", "err", "diagnostics.txt"),
        ("err", "diagnostics.txt"),
    ),
    "--invert-match": Probe(
        ("--invert-match", "id=", "events.log"),
        ("id=", "events.log"),
    ),
    "--word-regexp": Probe(
        ("--word-regexp", "-F", "err.code", "diagnostics.txt"),
        ("-F", "err.code", "diagnostics.txt"),
    ),
    "--line-regexp": Probe(
        ("--line-regexp", "-F", "err.code", "diagnostics.txt"),
        ("-F", "err.code", "diagnostics.txt"),
    ),
    "--text": Probe(
        ("--text", "active", "records/record.dat"),
        ("active", "records/record.dat"),
    ),
    "--binary": Probe(
        ("--binary", "active", "records"),
        ("active", "records"),
    ),
    "--search-zip": Probe(
        ("--search-zip", "retry", "events.gz"),
        ("retry", "events.gz"),
    ),
    "--max-count": Probe(
        ("--max-count", "2", "id=", "events.log"),
        ("id=", "events.log"),
    ),
    "--threads": "Worker count has no reliable effect on the final results",
    "--sort": Probe(
        ("--sort", "path", "--files", "project"),
        ("--sortr", "path", "--files", "project"),
    ),
    "--sortr": Probe(
        ("--sortr", "path", "-H", "TODO", "project"),
        ("--sort", "path", "-H", "TODO", "project"),
    ),
    "--sort-files": Probe(
        ("--sortr", "path", "--sort-files", "-l", "TODO", "project"),
        ("--sortr", "path", "-l", "TODO", "project"),
    ),
    "--no-sort-files": "Unsorted traversal depends on the filesystem directory order",
    "--no-config": "The sandbox has no external configuration to disable",
    "--mmap": "The reference accepts and ignores this switch",

    "--max-depth": Probe(
        ("--max-depth", "1", "--sort", "path", "--files", "project"),
        ("--sort", "path", "--files", "project"),
    ),
    "--maxdepth": Probe(
        ("--maxdepth", "1", "--sort", "path", "-H", "TODO", "project"),
        ("--maxdepth", "2", "--sort", "path", "-H", "TODO", "project"),
    ),
    "--follow": Probe(
        ("--follow", "--sort", "path", "-l", "TODO", "project"),
        ("--sort", "path", "-l", "TODO", "project"),
    ),
    "--max-filesize": Probe(
        ("--max-filesize", "1K", "--sort", "path", "-H", "TODO", "project"),
        ("--sort", "path", "-H", "TODO", "project"),
    ),
    "--glob": Probe(
        ("--glob", "*.rs", "--sort", "path", "--files", "project"),
        ("--sort", "path", "--files", "project"),
    ),
    "--iglob": Probe(
        ("--iglob", "*.md", "--sort", "path", "-l", "TODO", "project"),
        ("--glob", "*.md", "--sort", "path", "-l", "TODO", "project"),
    ),
    "--glob-case-insensitive": Probe(
        ("--glob-case-insensitive", "-g", "*.MD", "--sort", "path", "--files", "project"),
        ("-g", "*.MD", "--sort", "path", "--files", "project"),
    ),
    "--no-glob-case-insensitive": Probe(
        ("--glob-case-insensitive", "--no-glob-case-insensitive", "-g", "*.md",
         "--sort", "path", "--files", "project"),
        ("--glob-case-insensitive", "-g", "*.md", "--sort", "path", "--files", "project"),
    ),
    "--ignore-file": Probe(
        ("--ignore-file", "ignore-rules", "--sort", "path", "--files", "project"),
        ("--sort", "path", "--files", "project"),
    ),
    "--ignore-file-case-insensitive": Probe(
        ("--ignore-file", "ignore-rules", "--ignore-file-case-insensitive",
         "--sort", "path", "--files", "project"),
        ("--ignore-file", "ignore-rules", "--sort", "path", "--files", "project"),
    ),
    "--no-ignore-dot": Probe(
        ("--no-ignore-dot", "--sort", "path", "-l", "TODO", "project"),
        ("--sort", "path", "-l", "TODO", "project"),
    ),
    "--no-ignore-global": "The sandbox has no global ignore file",
    "--no-ignore-exclude": Probe(
        ("--no-ignore-exclude", "--sort", "path", "--files", "project"),
        ("--sort", "path", "--files", "project"),
    ),
    "--no-ignore-files": Probe(
        ("--ignore-file", "ignore-rules", "--no-ignore-files",
         "--sort", "path", "--files", "project"),
        ("--ignore-file", "ignore-rules", "--sort", "path", "--files", "project"),
    ),
    "--one-file-system": "The test tree stays on one filesystem",
    "--require-git": Probe(
        ("--no-require-git", "--require-git", "--sort", "path", "--files", "draft"),
        ("--no-require-git", "--sort", "path", "--files", "draft"),
    ),
    "--type": Probe(
        ("--type", "rust", "--sort", "path", "-H", "TODO", "project"),
        ("--sort", "path", "-H", "TODO", "project"),
    ),
    "--type-not": Probe(
        ("--type-not", "rust", "--sort", "path", "--files", "project"),
        ("--sort", "path", "--files", "project"),
    ),
    "--type-add": Probe(
        ("--type-add", "rust:*.txt", "-t", "rust", "--sort", "path", "--files", "project"),
        ("-t", "rust", "--sort", "path", "--files", "project"),
    ),
    "--type-clear": Probe(
        ("--type-clear", "rust", "--type-add", "rust:*.txt", "-t", "rust",
         "--sort", "path", "--files", "project"),
        ("--type-add", "rust:*.txt", "-t", "rust", "--sort", "path", "--files", "project"),
    ),
    "--type-list": Probe(
        ("--type-add", "source:*.rs", "-t", "source", "--sort", "path", "--type-list", "project"),
        ("--type-add", "source:*.rs", "-t", "source", "--sort", "path", "--files", "project"),
    ),
    "--encoding": Probe(
        ("--encoding", "latin1", "café", "legacy.txt"),
        ("café", "legacy.txt"),
    ),
    "--no-encoding": Probe(
        ("--encoding", "latin1", "--no-encoding", "café", "legacy.txt"),
        ("--encoding", "latin1", "café", "legacy.txt"),
    ),
    "--hidden": Probe(
        ("--hidden", "--sort", "path", "-l", "TODO", "project"),
        ("--sort", "path", "-l", "TODO", "project"),
    ),
    "--no-hidden": Probe(
        ("--hidden", "--no-hidden", "--sort", "path", "--files", "project"),
        ("--hidden", "--sort", "path", "--files", "project"),
    ),
    "--no-ignore": Probe(
        ("--no-ignore", "--sort", "path", "--files", "project"),
        ("--sort", "path", "--files", "project"),
    ),
    "--no-ignore-vcs": Probe(
        ("--no-ignore-vcs", "--sort", "path", "-H", "TODO", "project"),
        ("--sort", "path", "-H", "TODO", "project"),
    ),
    "--no-ignore-parent": Probe(
        ("--no-ignore-parent", "--sort", "path", "--files", "project/nested"),
        ("--sort", "path", "--files", "project/nested"),
    ),
    "--no-require-git": Probe(
        ("--no-require-git", "--sort", "path", "-l", "TODO", "draft"),
        ("--sort", "path", "-l", "TODO", "draft"),
    ),
    "--unrestricted": Probe(
        ("--unrestricted", "--sort", "path", "-H", "TODO", "project"),
        ("--sort", "path", "-H", "TODO", "project"),
    ),

    "--count": Probe(
        ("--count", "retry", "events.log"),
        ("retry", "events.log"),
    ),
    "--count-matches": Probe(
        ("--count-matches", "retry", "events.log"),
        ("--count", "retry", "events.log"),
    ),
    "--include-zero": Probe(
        ("--include-zero", "-c", "--sort", "path", "TODO", "project"),
        ("-c", "--sort", "path", "TODO", "project"),
    ),
    "--files-with-matches": Probe(
        ("--files-with-matches", "--sort", "path", "TODO", "project"),
        ("--sort", "path", "TODO", "project"),
    ),
    "--files-without-match": Probe(
        ("--files-without-match", "--sort", "path", "TODO", "project"),
        ("--files-with-matches", "--sort", "path", "TODO", "project"),
    ),
    "--files": Probe(
        ("--files", "--sort", "path", "project"),
        ("-l", "--sort", "path", "TODO", "project"),
    ),
    "--json": Probe(
        ("--json", "retry", "events.log"),
        ("retry", "events.log"),
        order="grep-json",
    ),
    "--only-matching": Probe(
        ("--only-matching", "id=[0-9]+", "events.log"),
        ("id=[0-9]+", "events.log"),
    ),
    "--replace": Probe(
        ("--replace", "request=$1", "id=([0-9]+)", "events.log"),
        ("id=([0-9]+)", "events.log"),
    ),
    "--quiet": Probe(
        ("--quiet", "retry", "events.log"),
        ("retry", "events.log"),
    ),
    "--pretty": Probe(
        ("--pretty", "-H", "retry", "events.log"),
        ("-H", "retry", "events.log"),
    ),
    "--heading": Probe(
        ("--heading", "-H", "retry", "events.log"),
        ("-H", "retry", "events.log"),
    ),
    "--no-heading": Probe(
        ("--heading", "--no-heading", "-H", "id=", "events.log"),
        ("--heading", "-H", "id=", "events.log"),
    ),
    "--with-filename": Probe(
        ("--with-filename", "ready", "events.log"),
        ("ready", "events.log"),
    ),
    "--no-filename": Probe(
        ("-H", "--no-filename", "retry", "events.log"),
        ("-H", "retry", "events.log"),
    ),
    "--line-number": Probe(
        ("--line-number", "id=", "events.log"),
        ("id=", "events.log"),
    ),
    "--no-line-number": Probe(
        ("-n", "--no-line-number", "ready", "events.log"),
        ("-n", "ready", "events.log"),
    ),
    "--column": Probe(
        ("--column", "id=", "events.log"),
        ("-n", "id=", "events.log"),
    ),
    "--vimgrep": Probe(
        ("--vimgrep", "retry", "events.log"),
        ("-H", "--column", "retry", "events.log"),
    ),
    "--stats": Probe(
        ("--stats", "retry", "events.log"),
        ("retry", "events.log"),
        order="grep-stats",
    ),
    "--passthru": Probe(
        ("--passthru", "-r", "attempt", "retry", "events.log"),
        ("-r", "attempt", "retry", "events.log"),
    ),
    "--crlf": Probe(
        ("--crlf", "closed$", "windows.txt"),
        ("closed$", "windows.txt"),
    ),
    "--byte-offset": Probe(
        ("--byte-offset", "-o", "id=[0-9]+", "events.log"),
        ("-o", "id=[0-9]+", "events.log"),
    ),
    "--null": Probe(
        ("--null", "--sort", "path", "-l", "TODO", "project"),
        ("--sort", "path", "-l", "TODO", "project"),
    ),
    "--null-data": Probe(
        ("--text", "--null-data", "active"),
        ("--text", "active"),
        stdin=b"status=active\0status=closed\0",
    ),
    "--path-separator": Probe(
        ("--path-separator", "|", "--sort", "path", "--files", "project"),
        ("--sort", "path", "--files", "project"),
    ),
    "--max-columns": Probe(
        ("--max-columns", "15", "retry", "events.log"),
        ("retry", "events.log"),
    ),
    "--max-columns-preview": Probe(
        ("--max-columns-preview", "-M", "15", "retry", "events.log"),
        ("-M", "15", "retry", "events.log"),
    ),
    "--after-context": Probe(
        ("--after-context", "2", "ready", "events.log"),
        ("ready", "events.log"),
    ),
    "--before-context": Probe(
        ("--before-context", "2", "restart", "events.log"),
        ("restart", "events.log"),
    ),
    "--context": Probe(
        ("--context", "1", "retry", "events.log"),
        ("retry", "events.log"),
    ),
    "--trim": Probe(
        ("--trim", "retry", "events.log"),
        ("retry", "events.log"),
    ),
    "--context-separator": Probe(
        ("--context-separator", "...", "-C", "1", "retry", "events.log"),
        ("-C", "1", "retry", "events.log"),
    ),
    "--no-context-separator": Probe(
        ("--no-context-separator", "-C", "1", "retry", "events.log"),
        ("-C", "1", "retry", "events.log"),
    ),
    "--color": Probe(
        ("--color", "always", "retry", "events.log"),
        ("--color", "never", "retry", "events.log"),
    ),
    "--line-buffered": "Captured output cannot show when lines were flushed",
    "--block-buffered": "Captured output cannot show when blocks were flushed",
    "--field-match-separator": Probe(
        ("--field-match-separator", "|", "-n", "retry", "events.log"),
        ("-n", "retry", "events.log"),
    ),
    "--field-context-separator": Probe(
        ("--field-context-separator", "|", "-n", "-C", "1", "ready", "events.log"),
        ("-n", "-C", "1", "ready", "events.log"),
    ),
    "--hyperlink-format": Probe(
        ("--hyperlink-format", "default", "--color", "always", "-H", "ready", "events.log"),
        ("--hyperlink-format", "none", "--color", "always", "-H", "ready", "events.log"),
    ),
    "--no-messages": "Observing suppressed errors requires a control that writes to stderr",
}
