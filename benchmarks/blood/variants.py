"""Related commands suggested by code review, including known slow cases.

These are deliberately targeted diagnostics. They test how much changing a
pattern, number of projections or form of a reduction affects the result.
"""

from .cases import Case


VARIANTS = (
    Case("grep", "caseless-logs", ("-i", "error", "access.log"), True),
    Case("grep", "caseless-source", ("-i", "fn ", "repo"), True, "lines"),
    Case("grep", "trailing-context", ("-A", "1", "FIXME", "repo"), True, "lines"),
    Case("grep", "fixed-width", ("-c", "client=[0-9]{4} ", "access.log"), True),
    Case("grep", "show-digits", ("-o", "[0-9]{6}", "repo"), True, "lines"),
    Case("grep", "word-boundaries", (r"\bfn\s+\w+\(", "repo"), True, "lines"),

    Case("fd", "one-worker", ("-j", "1", "", "tree"), True, "lines"),
    Case("fd", "multi-extension", ("-e", "csv", "-e", "json", "", "tree"), True, "lines"),
    Case("fd", "link-targets", ("-L", "-t", "f", "alias", "tree"), True, "lines"),
    Case("fd", "two-patterns", ("-p", "--and", "pack-", "saved", "tree"), True, "lines"),
    Case("fd", "tiny-text", ("-S", "-200b", "-e", "txt", ".", "tree"), True, "lines"),
    Case("fd", "exclude-sets", ("-t", "d", "-E", "set-0*", "pack-", "tree"), True, "lines"),

    Case("du", "size-by-name", ("-b", "-l", "--exclude-caches", "tree"), True, "lines"),
    Case("du", "exclude-text", ("-a", "-s", "-E", "*.txt", "-E", "*.csv", "tree"), True),
    Case("du", "depth-two", ("-b", "-d", "2", "tree"), True, "lines"),
    Case("du", "two-totals", ("-s", "-a", "-c", "tree", "repo"), True),
    Case("du", "source-threshold", ("-b", "-t", "32K", "repo"), True, "lines"),
    Case("du", "dereference-count", ("-s", "-a", "-L", "-l", "tree"), True),

    Case("jq", "numeric-filter", ("-c", "select(.status >= 400 and .ok) | .ms", "access.ndjson"), True),
    Case("jq", "latency-range", ("-s", "map(.ms) | [min,max]", "access.ndjson"), True),
    Case("jq", "decimal-division", ("-c", ".ms / 7", "access.ndjson"), True),
    Case("jq", "scale-values", ("-c", "map(.value * 2 + 1)", "entries.json"), True),
    Case("jq", "string-binding", ("-r", ".user as $u | $u.name", "access.ndjson"), True),
    Case("jq", "sum-latency", ("-s", "map(.ms) | add", "access.ndjson"), True),

    Case("awk", "third-alternative", ("/ (WARN|ERROR|DEBUG) / {print $1}", "access.log"), True),
    Case("awk", "third-column", ("{print $2, $4, $5}", "access.log"), True),
    Case("awk", "two-reductions", ("-F,", "{s += $3; n++} END {print s,n}", "data.csv"), True),
    Case("awk", "group-accumulation", ("{n[$2] += $5} END {for(i in n) print i,n[i]}", "access.log"),
         True, "lines"),
    Case("awk", "field-rewrite", ('{$2="X"; print}', "access.log"), True),
    Case("awk", "compound-filter", ("$3 >= 400 && !seen[$1]++ {print $1,$2,$3}", "access.log"), True),
)
