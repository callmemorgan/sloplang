"""Supplemental CLI diagnostics chosen from the pinned tools' help and shared fixtures.

Keep this holdout separate from the original benchmark. Compare ordered output
byte for byte, including ranked paths and raw JSON strings terminated by NUL.
Only unordered listings and associative array traversal allow record reordering.
"""

from .cases import Case


EXTRA = (
    Case("grep", "retry-ids", (
        "-z", "--sort", "path", "-n", "-o", "-r", "$1 $2",
        r"(host-[0-9]+) request=([0-9a-f]+) action=retry_exhausted", "compressed",
    )),
    Case("grep", "tracked-functions", (
        "-U", "-c", "--type-add", "slop:*.slop", "-t", "slop", "-t", "rust",
        r"fn (load|store)\([^\n]*\n +// tracking", "repo",
    ), normalization="lines"),
    Case("grep", "small-clean-files", (
        "--files-without-match", "-0", "--iglob", "*.RS", "--max-filesize", "16K",
        "regression", "repo",
    ), normalization="nul"),
    Case("grep", "locate-request-ids", (
        "-P", "-o", "--byte-offset", r"(?<=request=)[0-9a-f]+(?= client=)", "access.log",
    )),
    Case("grep", "error-windows", (
        "-n", "-B", "1", "-A", "2", "--context-separator", "...", "-m", "4",
        " ERROR ", "access.log",
    )),
    Case("grep", "type-mentions", (
        "--count-matches", "--include-zero", "-w", "usize", "repo",
    ), normalization="lines"),
    Case("grep", "editor-locations", (
        "--hidden", "--no-ignore-vcs", "-g", "*.rs", "--sort", "path",
        "--vimgrep", "-m", "2", "TODO|FIXME", "repo",
    )),
    Case("grep", "rewrite-diagnostic", (
        "--passthru", "-i", "-F", "-w", "-r", "failure", "err.code", "diagnostics.txt",
    )),
    Case("grep", "warning-previews", (
        "-v", "-w", "-e", "INFO", "-e", "DEBUG", "-M", "40", "--max-columns-preview", "-n",
    ), stdin="access.log"),
    Case("grep", "name-locations", (
        "-o", "--column", "-S", r"(joão|morgan|ada)-[0-9]+", "access.ndjson",
    )),

    Case("fd", "literal-reports", (
        "-C", "tree", "-F", "-0", "-e", "txt", "[Data]",
    ), normalization="nul"),
    Case("fd", "pack-directories", (
        "--exact-depth", "2", "-t", "d", "-E", "set-0*", "^pack-", "tree",
    ), normalization="lines"),
    Case("fd", "linked-backups", (
        "-L", "-t", "f", "-S", "+1mi", "-S", "-4mi", "backup-", "tree/links",
    ), normalization="lines"),
    Case("fd", "subset-sources", (
        "-p", "-e", "rs", "--and", "/entry-", "/set-0[1-4]/", "tree",
    ), normalization="lines"),
    Case("fd", "numbered-sources", (
        "-u", "-g", "*[0-9].rs", "tree",
    ), normalization="lines"),
    Case("fd", "image-inventory", (
        "-H", "-i", "-t", "f", "-e", "jpg", "-e", "png", "-E", ".cache", ".", "tree",
    ), normalization="lines"),
    Case("fd", "nested-links", (
        "--min-depth", "2", "-t", "l", ".", "tree", "repo",
    ), normalization="lines"),
    Case("fd", "empty-artifacts", (
        "-t", "e", "-t", "f", "-0", "^(sample-|empty)", "tree",
    ), normalization="nul"),
    Case("fd", "archive-and-backups", (
        "--no-ignore-vcs", "--max-depth", "2", "^(test|backup)", "tree",
    ), normalization="lines"),
    Case("fd", "large-modules", (
        "-t", "f", "-S", "+16ki", "-e", "rs", "-e", "slop", "^part ", "repo",
    ), normalization="lines"),

    Case("du", "project-footprints", (
        "-s", "-b", "-c", "--exclude-caches", "-E", "*.tmp", "repo", "tree", "compressed",
    )),
    Case("du", "backup-paths", (
        "-a", "--flat", "-0", "--min-bytes", "2M", "tree",
    )),
    Case("du", "logical-link-usage", (
        "-L", "-l", "-k", "-a", "-d", "1", "tree/set-00", "tree/links",
    ), normalization="lines"),
    Case("du", "module-counts", (
        "--paths-only", "--sort", "count", "--top", "8", "-j", "1", "-a", "repo",
    )),
    Case("du", "temporary-file-exclusions", (
        "-b", "-E", "scratch.*", "-E", ".preview*", "-E", "sample-*.jpg", "tree/set-01",
    ), normalization="lines"),
    Case("du", "sparse-allocation", (
        "-k", "-c", "tree/bundle", "tree/links", "compressed",
    )),
    Case("du", "source-catalog", (
        "-a", "--paths-only", "--sort", "name", "--min-bytes", "16K", "repo",
    )),
    Case("du", "linked-operands", (
        "-a", "-L", "-m", "-c", "tree/links/backup-0.dat", "tree/links/backup-4.dat",
    )),
    Case("du", "ranked-modules", (
        "-a", "--flat", "--paths-only", "--top", "6", "-E", "*.txt", "-E", "*.md", "repo",
    )),
    Case("du", "local-scan", (
        "-x", "--exclude-caches", "-k", "-d", "1", "-t", "4K", "tree",
    ), normalization="lines"),

    Case("jq", "slow-errors", (
        "-c", "-S", "--argjson", "slow", "1000",
        "select(.status >= 400 and .ms > $slow) | {path, id: .user.id, ms}", "access.ndjson",
    )),
    Case("jq", "zone-labels", (
        "-r", "--arg", "zone", "west",
        r'.events[] | select(.zone == $zone) | "\(.id) \(.tags[0] // "-")"', "details.json",
    )),
    Case("jq", "status-histogram", (
        "-s", "-c", "group_by(.status) | map({code: .[0].status, count: length})",
    ), stdin="access.ndjson"),
    Case("jq", "largest-values", (
        "-c", "sort_by(.value) | reverse | .[:5] | map(.key)", "entries.json",
    )),
    Case("jq", "diagnostic-lines", (
        "-R", "-c", 'select(length > 0) | split(" ") | {node: .[0], message: .[1:]}',
        "diagnostics.txt",
    )),
    Case("jq", "name-stream", (
        "--raw-output0", "select(.ok) | .user.name", "access.ndjson",
    )),
    Case("jq", "catalog-map", (
        "-S", "map(select(.value > 5000)) | from_entries", "entries.json",
    )),
    Case("jq", "event-csv", (
        "-r", '.events[] | [.id, .zone, (.tags | join("+"))] | @csv', "details.json",
    )),
    Case("jq", "tag-directory", (
        "-c", "[.events[].tags[]] | unique", "details.json",
    )),
    Case("jq", "report-metadata", (
        "-n", "-c", "--slurpfile", "log", "access.ndjson", "--rawfile", "notes", "diagnostics.txt",
        '{rows: ($log | length), latest: $log[-1].time, notes: $notes}',
    )),

    Case("awk", "mean-error-time", (
        "-F", ",", "-v", "cutoff=400",
        r'$5 >= cutoff { sum += $3; n++ } END { if (n) printf "%d %.2f\n", n, sum / n }',
        "data.csv",
    )),
    Case("awk", "status-counts", (
        "{ hits[$3]++ } END { for (code in hits) print code, hits[code] }", "access.log",
    ), normalization="lines"),
    Case("awk", "sample-requests", (
        'BEGIN { OFS=","; print "line","host","path" } NR % 20 == 1 { print NR,$1,$4 }',
    ), stdin="access.log"),
    Case("awk", "longest-request", (
        "$5 > peak { peak=$5; host=$1; path=$4 } END { print host, path, peak }",
        "access.log",
    )),
    Case("awk", "incident-window", (
        '/exception/,/recovered/ { print NR, $1, toupper($2) }', "diagnostics.txt",
    )),
    Case("awk", "request-columns", (
        '$2 ~ /^(WARN|ERROR)$/ { split($6,r,"="); split($7,c,"="); print r[2], c[2], $3 }',
        "access.log",
    )),
    Case("awk", "path-redaction", (
        'NR <= 12 { sub(/[0-9]+$/, "ID", $4); print $1, $4, $5 }', "access.log",
    )),
    Case("awk", "first-failures", (
        '$3 < 400 { next } !seen[$1]++ { print $1, $2, $3 }', "access.log",
    )),
    Case("awk", "source-samples", (
        'FNR <= 3 { print FILENAME, FNR, NF, $1, $NF }', "diagnostics.txt", "access.log",
    )),
    Case("awk", "latency-buckets", (
        '{ bins[int($5 / 500)]++ } END { for (i=0; i<3; i++) print i*500, bins[i]+0 }',
        "access.log",
    )),
)
