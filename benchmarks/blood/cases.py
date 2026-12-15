"""Fixed CLI tasks for the Blood comparison. See https://blood-lang.org/<tool>.

Each family has five timed workloads and five additional behavior checks.
All arguments are literal argv entries. No shell, aliases or per-tool rewrites.
"""

from dataclasses import dataclass

from .fixtures import generate as generate


@dataclass(frozen=True)
class Case:
    tool: str
    name: str
    args: tuple[str, ...]
    timed: bool = False
    normalization: str = "exact"
    stdin: str | None = None


# Normalize only the order of directory walks and unordered AWK map iteration.
# In particular, lines within explicitly sorted searches keep their order.
CASES = (
    # bgrep's five published search modes, including the compressed corpus.
    Case("grep", "literal", ("fn ", "repo"), True, "lines"),
    Case("grep", "matching-files", ("-l", "fn", "repo"), True, "lines"),
    Case("grep", "line-counts", ("-c", "fn", "repo"), True, "lines"),
    Case("grep", "list-files", ("--files", "repo"), True, "lines"),
    Case("grep", "zstd", ("-z", "retry_exhausted", "compressed"), True, "lines"),
    Case("grep", "sorted-regex", ("--sort", "path", "-n", r"fn [a-z_]+\(", "repo")),
    Case("grep", "stdin-word", ("-F", "-i", "-w", "-n", "err.code"), stdin="diagnostics.txt"),
    Case("grep", "hidden-glob", ("--hidden", "-g", "*.rs", "-m", "2", "TODO|FIXME", "repo"),
         normalization="lines"),
    Case("grep", "context", ("-C", "1", "-n", "timeout", "diagnostics.txt")),
    Case("grep", "no-match", ("-F", "NoSuchSymbol", "repo")),

    # bfd's first five published modes. The empty-file filter is also exercised.
    Case("fd", "default", ("", "tree"), True, "lines"),
    Case("fd", "unrestricted", ("-u", "", "tree"), True, "lines"),
    Case("fd", "extension", ("-H", "-I", "-e", "jpg", "", "tree"), True, "lines"),
    Case("fd", "symlinks", ("-H", "-I", "-t", "l", "", "tree"), True, "lines"),
    Case("fd", "regex", (r"[0-9]\.rs$", "tree"), True, "lines"),
    Case("fd", "empty-files", ("-t", "f", "-t", "e", "", "tree"), normalization="lines"),
    Case("fd", "nul-glob", ("-0", "-g", "-E", "archive", "*.rs", "tree"), normalization="nul"),
    Case("fd", "size", ("-S", "+1ki", "-t", "f", "", "tree"), normalization="lines"),
    Case("fd", "directory-depth", ("--exact-depth", "2", "-t", "d", "", "tree"), normalization="lines"),
    Case("fd", "fixed-case", ("-F", "-i", "[data]", "tree"), normalization="lines"),

    # bdu publishes the disk total. The other four timed cases vary accounting
    # or reporting on the same tree, including sparse files and hard links.
    Case("du", "disk-total", ("-s", "tree"), True),
    Case("du", "apparent", ("-b", "tree"), True, "lines"),
    Case("du", "depth", ("-k", "-d", "1", "tree"), True, "lines"),
    Case("du", "count-links", ("-s", "-l", "tree"), True),
    Case("du", "exclude", ("-b", "-s", "-E", "*.tmp", "tree"), True),
    Case("du", "grand-total", ("-b", "-s", "-c", "tree/set-00", "tree/set-01")),
    Case("du", "skip-caches", ("-b", "-s", "--exclude-caches", "tree")),
    Case("du", "follow", ("-b", "-s", "-L", "tree/links")),
    Case("du", "threshold", ("-b", "-t", "1M", "tree"), normalization="lines"),
    Case("du", "largest", ("-a", "--flat", "--top", "3", "--paths-only", "tree/bundle")),

    # bjq's published four NDJSON queries and from_entries over a single array.
    Case("jq", "username", ("-r", ".user.name", "access.ndjson"), True),
    Case("jq", "sorted-username", ("-S", "-r", ".user.name", "access.ndjson"), True),
    Case("jq", "projection", ("-c", "select(.status >= 400) | {id: .user.id, path, ms}", "access.ndjson"), True),
    Case("jq", "compact", ("-c", ".", "access.ndjson"), True),
    Case("jq", "from-entries", ("-c", "from_entries", "entries.json"), True),
    Case("jq", "array", ("-r", ".events[].tags[0]", "details.json")),
    Case("jq", "slurp", ("-s", "length", "access.ndjson")),
    Case("jq", "arguments", ("-c", "--arg", "zone", "west", ".events[] | select(.zone == $zone)", "details.json")),
    Case("jq", "group", ("-c", ".events | group_by(.zone) | map({zone: .[0].zone, n: length})", "details.json")),
    Case("jq", "malformed", ("-c", "."), stdin="broken.json"),

    # bawk text benchmarks, including the CSV example from the verification guide.
    Case("awk", "sum", ("-F,", "{ s += $3 } END { print s }", "data.csv"), True),
    Case("awk", "first-field", ("{ print $1 }", "access.log"), True),
    Case("awk", "count-keys", ("{ n[$2]++ } END { for (k in n) print k, n[k] }", "access.log"), True, "lines"),
    Case("awk", "regex-filter", ("/ (WARN|ERROR) / { print $1 }", "access.log"), True),
    Case("awk", "fields", ("{ print $2, $4 }", "access.log"), True),
    Case("awk", "literal-filter", ('$2 == "ERROR" { print $4 }', "access.log")),
    Case("awk", "variables", ("-v", "min=500", "$3 >= min { n++ } END { print n }", "access.log")),
    Case("awk", "substitute", ('{ gsub(/[0-9]+/, "#", $1); print $1 }',), stdin="diagnostics.txt"),
    Case("awk", "totals", ('BEGIN { OFS=":" } { print NR, NF, $NF }',), stdin="diagnostics.txt"),
    Case("awk", "script", ("-f", "stats.awk", "access.log")),
)
