from .cases import Case

# Release-validation workloads for the Tidewater fixture tree produced by
# validation_fixtures.generate().  Every command runs with the fixture root
# as its working directory; all paths are relative to it.

_ACCESS = tuple(
    "logs/access/edge-01/access-2026-03-%02d.log" % d for d in (1, 2, 3, 4)
)
_AUDIT = tuple("logs/audit/audit-2026-03-%02d.jsonl" % d for d in (1, 2, 3, 4))
_GATE = tuple("data/events/gate-2026-03-%02d.ndjson" % d for d in (1, 2, 3, 4))
_APP = tuple(
    "logs/app/%s/2026-03-%02d.log" % (svc, d)
    for svc in ("berth-scheduler", "customs-gateway", "ops-console")
    for d in (1, 2, 3, 4)
)
_BILLING = tuple(
    "reports/billing/2026-%02d/invoices-%s.csv" % (m, t)
    for m in (1, 2)
    for t in ("T1", "T2", "T3", "T4")
)
_YARD = tuple("reports/yard/moves-2026-w%02d.tsv" % w for w in (1, 2, 3))
_MANIFESTS = tuple("data/manifests/batch-00/MF-%05d.json" % i for i in range(40))

# ---------------------------------------------------------------- jq filters

_JQ_INSPECTIONS = (
    'select(.inspection != null and .inspection.result != "pass")'
    " | [.ts[11:16], .terminal, .container.id, .inspection.result,"
    ' .inspection.officer, (.tags | join("+"))]'
)

_JQ_FLEET_CSV = (
    ".[] | select(.calls | length >= 4)"
    " | [.imo, .name, .flag, .operator, .teu, (.calls | length),"
    " (.calls | map(.delay_min) | add)] | @csv"
)

_JQ_LATE_CALLS = (
    '[.[] | select(.flag == "NO" or .flag == "DK" or .flag == "NL")'
    " | {imo, name, late: [.calls[] | select(.delay_min > 120)"
    " | {voyage, terminal, delay_min}]}"
    " | select(.late | length >= 2)] | sort_by(.name, .imo)"
)

_JQ_FAILED_BY_ROLE = (
    "select(.ok | not)"
    ' | select(.actor | endswith("@" + $role + ".tidewater.example"))'
    " | {ts, actor, action, code: .error.code, reason: .error.reason}"
)

_JQ_ACTION_TALLY = (
    "reduce .[] as $e ({};"
    ' .[$e.action][if $e.ok then "ok" else "failed" end] += 1)'
)

_JQ_MANIFEST_LINES = (
    r'"\(.manifest)\t\(.terminal)\t\(.status)\t\(.cargo | length)'
    r"\t\(.cargo | map(.weight_kg) | add)"
    r'\t\([.cargo[] | select(.hazmat) | .un_number] | unique | join(","))"'
)

_JQ_TERMINAL_STATS = (
    "[.[] | .calls[]] | group_by(.terminal) | map({"
    "terminal: .[0].terminal, calls: length,"
    " mean_delay: ((map(.delay_min) | add) / length * 100 | round / 100),"
    " moves: (map(.moves | .discharge + .load + .restow) | add),"
    " top_origin: (group_by(.from) | map({port: .[0].from, n: length})"
    " | sort_by(-.n, .port) | .[0].port)})"
)

# -------------------------------------------------------------- awk programs

_AWK_ENDPOINTS = (
    '{ split($2, rq, " "); p = rq[2]; sub(/\\?.*/, "", p);'
    ' gsub(/[0-9]+/, "N", p); sub(/[A-Z]+N$/, "ID", p); hits[p]++;'
    ' split($3, st, " "); if (st[1] >= 400) bad[p]++ }'
    ' END { for (p in hits) printf "%7d %6d %s\\n", hits[p], bad[p], p }'
)

_AWK_RESTOWS = (
    'FNR > 1 && $8 == "restow" && !seen[$4]++ { print $4, $5 " -> " $6, $3 }'
)

_AWK_CRANES = (
    "FNR == 1 { next }"
    " { if (!($2 in n)) order[++m] = $2; n[$2]++; s[$2] += $7;"
    " if ($7 > mx[$2]) mx[$2] = $7 }"
    " END { for (i = 1; i <= m; i++) { c = order[i];"
    ' printf "%-5s %7d %8.1f %5d\\n", c, n[c], s[c] / n[c], mx[c] } }'
)

_AWK_SLOW = (
    '$NF > 0.6 && $9 < 500 { split($4, d, ":");'
    ' print substr(d[1], 2), d[2] ":" d[3], $1, substr($6, 2), $7, $9, $NF }'
)

_AWK_HOURLY = (
    "{ h = substr($1, 12, 2); c[h]++ }"
    ' $2 == "ERROR" { e[h]++ }'
    " match($0, /dur=[0-9]+ms/) {"
    " d = substr($0, RSTART + 4, RLENGTH - 6) + 0;"
    " if (d > slow[h]) slow[h] = d }"
    ' END { for (i = 0; i < 24; i++) { h = sprintf("%02d", i);'
    ' printf "%s:00 %6d %5d %5.1f%% %6d\\n", h, c[h], e[h],'
    " (c[h] ? 100 * e[h] / c[h] : 0), slow[h] } }"
)

_AWK_USD = (
    'BEGIN { FS = OFS = "," }'
    ' FNR > 1 && $8 == cur && $9 != "void" { gsub(/-/, "", $2);'
    ' $5 = tolower($5); print $1, $2, $3, $5, sprintf("%.2f", $6 * $7) }'
)

_AWK_SEGMENTS = (
    "NR == FNR { if (FNR > 1) { seg[$1] = $3; country[$1] = $4 } next }"
    ' FNR > 1 && $9 == "paid" { key = seg[$3] "/" country[$3];'
    " rev[key] += $6 * $7; n[key]++ }"
    ' END { for (k in rev) printf "%-14s %6d %12.2f\\n", k, n[k], rev[k] }'
)

VALIDATION = (
    # ------------------------------------------------------------------ grep
    Case("grep", "grep_fixed_slow_query", ("-F", "slow query table=invoice", "logs"),
         normalization="lines"),
    Case("grep", "grep_todo_tickets_sorted",
         ("-n", "--sort", "path", r"TODO\([a-z]+\): .*TW-\d+", "platform")),
    Case("grep", "grep_count_timeouts",
         ("-c", "-i", "timeout|deadline", "logs/app"), normalization="lines"),
    Case("grep", "grep_files_legacy_py",
         ("-l", "-t", "py", "legacy_tariff_lookup", "platform"),
         normalization="lines"),
    Case("grep", "grep_word_docs_deprecated",
         ("-n", "-w", "-i", "-g", "*.md", "deprecated", "platform"),
         normalization="lines"),
    Case("grep", "grep_error_context",
         ("-n", "-A", "4", r"ERROR \[",
          "logs/app/berth-scheduler/2026-03-02.log")),
    Case("grep", "grep_vimgrep_legacy_calls",
         ("--vimgrep", "LegacyTariffLookup|legacy_tariff_lookup", "platform"),
         normalization="lines"),
    Case("grep", "grep_stdin_upstream_errors",
         ("-n", "-e", '" 50[023] ', "-e", '" 429 '),
         stdin="logs/access/edge-01/access-2026-03-03.log"),
    # -------------------------------------------------------------------- fd
    Case("fd", "fd_ext_sql", ("-e", "sql"), normalization="lines"),
    Case("fd", "fd_regex_go_tests", (r"_test\.go$", "platform"),
         normalization="lines"),
    Case("fd", "fd_dirs_depth", ("-t", "d", "-d", "4", ".", "platform/services"),
         normalization="lines"),
    Case("fd", "fd_hidden_glob_config",
         ("-H", "-g", "*.{yaml,yml,toml,json}", "platform"),
         normalization="lines"),
    Case("fd", "fd_size_data_files",
         ("-S", "+20k", "-e", "log", "-e", "ndjson", "-e", "tsv"),
         normalization="lines"),
    Case("fd", "fd_sources_excluding_tests",
         ("-e", "py", "-e", "ts", "-E", "tests", "-E", "*.spec.ts", ".",
          "platform/services"),
         normalization="lines"),
    Case("fd", "fd_print0_readme_changelog",
         ("-0", "-t", "f", "-i", "readme|changelog"), normalization="nul"),
    Case("fd", "fd_and_patterns",
         ("-t", "f", "^(berth|vessel|voyage|gate)[_-]", "--and",
          "(model|rules|policy)", "platform"),
         normalization="lines"),
    # -------------------------------------------------------------------- du
    Case("du", "du_summary_bytes", ("-sb", "platform", "logs", "data", "reports")),
    Case("du", "du_summary_human",
         ("-sh", "platform/services", "platform/libs", "platform/docs", "logs",
          "data", "reports")),
    Case("du", "du_depth_kblocks", ("-k", "-d", "2", "platform/services"),
         normalization="lines"),
    Case("du", "du_total_bytes",
         ("-bc", "-d", "1", "platform/libs", "platform/docs", "data"),
         normalization="lines"),
    Case("du", "du_paths_by_name",
         ("--paths-only", "--sort", "name", "--min-bytes", "64K", ".")),
    Case("du", "du_exclude_tests",
         ("-sb", "-E", "tests", "-E", "*_test.go", "-E", "*.spec.ts", "platform")),
    Case("du", "du_print0_apparent",
         ("-0", "-a", "--min-bytes", "128K", "logs", "data", "reports"),
         normalization="nul"),
    Case("du", "du_threshold_apparent",
         ("-a", "-k", "-t", "200K", "-d", "3", "."), normalization="lines"),
    # -------------------------------------------------------------------- jq
    Case("jq", "jq_failed_inspections", ("-c", _JQ_INSPECTIONS) + _GATE),
    Case("jq", "jq_fleet_csv", ("-r", _JQ_FLEET_CSV, "data/vessels.json")),
    Case("jq", "jq_dwell_from_file",
         ("-s", "-c", "-f", "platform/tools/reports/carrier_dwell.jq") + _GATE),
    Case("jq", "jq_late_calls_pretty", (_JQ_LATE_CALLS, "data/vessels.json")),
    Case("jq", "jq_failed_audit_by_role",
         ("--arg", "role", "billing", "-c", _JQ_FAILED_BY_ROLE) + _AUDIT),
    Case("jq", "jq_stdin_action_tally", ("-s", "-S", _JQ_ACTION_TALLY),
         stdin="logs/audit/audit-2026-03-02.jsonl"),
    Case("jq", "jq_manifest_lines", ("-r", _JQ_MANIFEST_LINES) + _MANIFESTS),
    Case("jq", "jq_terminal_stats", (_JQ_TERMINAL_STATS, "data/vessels.json")),
    # ------------------------------------------------------------------- awk
    Case("awk", "awk_stdin_endpoints", ("-F", '"', _AWK_ENDPOINTS),
         normalization="lines", stdin="logs/access/edge-01/access-2026-03-01.log"),
    Case("awk", "awk_first_restows", ("-F", r"\t", _AWK_RESTOWS) + _YARD),
    Case("awk", "awk_crane_stats", ("-F", r"\t", _AWK_CRANES) + _YARD),
    Case("awk", "awk_slow_requests", (_AWK_SLOW,) + _ACCESS),
    Case("awk", "awk_hourly_errors", (_AWK_HOURLY,) + _APP),
    Case("awk", "awk_usd_lines", ("-v", "cur=USD", _AWK_USD) + _BILLING),
    Case("awk", "awk_join_segments",
         ("-F", ",", _AWK_SEGMENTS, "reports/billing/customers.csv") + _BILLING,
         normalization="lines"),
    Case("awk", "awk_revenue_script",
         ("-F", ",", "-v", "status=paid", "-f",
          "platform/tools/reports/terminal_revenue.awk") + _BILLING),
)
