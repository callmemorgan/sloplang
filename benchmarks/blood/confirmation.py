"""Confirmation workflows for the Blood tools over the field-station corpus (cwd = corpus root)."""
from .cases import Case

_TSV_2021 = tuple(f"stations/st{i:02d}/2021.tsv" for i in range(1, 13))
_LOGS = tuple(f"stations/st{i:02d}/logger.log" for i in range(1, 13))

CONFIRMATION = (
    # bgrep: code, notes, logs and data searches with filters, context and extraction.
    Case("bgrep", "py-defs-per-file", ("-c", "-t", "py", "-g", "!**/legacy/**", r"^\s*def [a-z_]+\(", "analysis"), True, "lines"),
    Case("bgrep", "notes-nesting", ("-n", "-i", "-w", "-H", "--no-heading", "-g", "notes.md", "nest(ing)?|burrows?", "plots"), True, "lines"),
    Case("bgrep", "logger-faults-context", ("--sort", "path", "-n", "-C", "1", "-g", "*.log", "-e", "ERROR", "-e", r"battery [0-9.]+V low", "stations"), True),
    Case("bgrep", "watchlist-files", ("-l", "-F", "-i", "-f", "lists/invasive.txt", "observations", "plots"), True, "lines"),
    Case("bgrep", "doubled-words", ("-P", "-o", "-n", "-H", "--no-heading", "-t", "md", r"\b([a-z]{2,})\s+\1\b", "."), True, "lines"),
    Case("bgrep", "young-plant-observers", ("-o", "-H", "-N", "--no-heading", "-g", "obs-202[2-4].ndjson", "-r", "$1 $2",
                                            r'"observer":"([^"]+)".*"stage":"(seedling|juvenile)"', "observations"), True, "lines"),
    # bfd: file finding with types, sizes, globs, depth, ignore rules and NUL output.
    Case("bfd", "executable-scripts", ("-t", "x", "-e", "py", "-e", "sh"), True, "lines"),
    Case("bfd", "early-large-surveys", ("-t", "f", "-S", "+4k", "-g", "survey-201[5-7].csv", "plots"), True, "lines"),
    Case("bfd", "big-files-outside-stations", ("-H", "-t", "f", "-S", "+40ki", "-E", "stations"), True, "lines"),
    Case("bfd", "recent-specimens", ("-e", "json", "--exact-depth", "2", "-E", "Poaceae", "HB-201[89]-", "herbarium"), True, "lines"),
    Case("bfd", "leftover-temp-files", ("-u", "-t", "f", "-e", "tmp", "-e", "bak"), True, "lines"),
    Case("bfd", "readmes-nul", ("-0", "-i", "-F", "-t", "f", "readme"), True, "nul"),
    # bdu: du-style apparent byte totals with depth, exclusions, thresholds, caches and hard links.
    Case("bdu", "dataset-totals", ("-b", "-s", "-c", "plots", "stations", "observations", "herbarium", "catalog"), True),
    Case("bdu", "stations-without-logs", ("-b", "-d", "1", "-E", "*.log", "stations"), True, "lines"),
    Case("bdu", "big-dirs-depth2", ("-b", "-d", "2", "-t", "64K", "-E", "*.ndjson", "-E", "archive", "."), True, "lines"),
    Case("bdu", "without-caches", ("-b", "-s", "--exclude-caches", "build", "analysis", "."), True),
    Case("bdu", "hardlinks-once", ("-b", "-s", "-c", "plots", "archive"), True),
    Case("bdu", "hardlinks-per-name", ("-b", "-l", "-s", "-c", "archive", "plots"), True),
    # bjq: NDJSON filtering, slurped aggregation, catalog reports, variables and reduce.
    Case("bjq", "verified-large-counts", ("-c", "select(.verified and .count >= 8) | {id, date, plot, code, count}",
                                          "observations/obs-2021.ndjson"), True),
    Case("bjq", "top-species-two-years", ("-s", "-c", "group_by(.code) | map({code: .[0].code, species: .[0].species, records: length, "
                                          "individuals: (map(.count) | add)}) | sort_by(-.individuals, .code) | .[:12][]",
                                          "observations/obs-2019.ndjson", "observations/obs-2020.ndjson"), True),
    Case("bjq", "upland-forest-plots", ("-r", '.plots[] | select(.elevation_m >= 600 and (.habitat | test("forest"))) '
                                        '| [.id, .habitat, .elevation_m, (.tags | join(","))] | @tsv', "catalog/plots.json"), True),
    Case("bjq", "family-specimens", ("--arg", "fam", "Rosaceae", "-r", '.specimens[] | select(.family == $fam and .collected >= "2018") '
                                     '| "\\(.accession)\\t\\(.taxon)\\t\\(.collector)"', "catalog/herbarium-index.json"), True),
    Case("bjq", "observer-stage-totals", ("-s", "-S", "reduce .[] as $o ({}; .[$o.observer][$o.stage] += $o.count)",
                                          "observations/obs-2023.ndjson", "observations/obs-2024.ndjson"), True),
    Case("bjq", "stations-needing-visit", ("-c", "--argjson", "minv", "11.8", '.[] | select(.battery.last_v < $minv or (isempty(.sensors[] | select(.status == "fault")) | not)) '
                                           '| {id, site: .site.name, faults: [.sensors[] | select(.status == "fault") | .name], last_v: .battery.last_v}',
                                           "catalog/stations.json"), True),
    # bawk: sensor, log, survey and NDJSON processing with -F, -v, -f, joins and stdin.
    Case("bawk", "monthly-mean-temp", ("-F", "\\t", 'FNR > 1 { k = FILENAME " " substr($1, 1, 7); s[k] += $2; n[k]++ } '
                                       'END { for (k in s) printf "%s %.2f\\n", k, s[k] / n[k] }',
                                       "stations/st01/2020.tsv", "stations/st02/2020.tsv", "stations/st03/2020.tsv"), True, "lines"),
    Case("bawk", "stage-records-stdin", ("-v", "stage=seedling", 'index($0, "\\"stage\\":\\"" stage "\\"") { r++; if (match($0, /"count":[0-9]+/)) '
                                         'n += substr($0, RSTART + 8, RLENGTH - 8) } END { print stage, r + 0, n + 0 }'),
         True, "exact", stdin="observations/obs-2022.ndjson"),
    Case("bawk", "survey-summary-progfile", ("-f", "tools/cover.awk", "plots/P001/survey-2024.csv", "plots/P002/survey-2024.csv",
                                             "plots/P003/survey-2023.csv", "plots/P004/survey-2022.csv", "plots/P005/survey-2021.csv"), True),
    Case("bawk", "dominant-species-families", ("-F", ",", 'NR == FNR { if (FNR > 1) fam[$1] = $3; next } FNR > 1 && $4 >= 25 '
                                               '{ printf "%s,%s,%s,%s,%s\\n", FILENAME, $1, $3, fam[$2], $4 }',
                                               "lists/species.csv", "plots/P003/survey-2023.csv", "plots/P004/survey-2023.csv",
                                               "plots/P005/survey-2023.csv"), True),
    Case("bawk", "heavy-rain-hours", ("-F", "\\t", "-v", "OFS=,", "-v", "lim=4",
                                      'FNR > 1 && $5 > lim { sub(/T/, " ", $1); print FILENAME, $1, $5, $3 }') + _TSV_2021, True),
    Case("bawk", "logger-fault-summary", ('FNR == 1 { f[++nf] = FILENAME } $2 == "WARN" { w[nf]++ } '
                                          '$2 == "ERROR" { e[nf]++; if (!(nf in first)) first[nf] = $1; last[nf] = $1 } '
                                          'END { for (i = 1; i <= nf; i++) printf "%s warn=%d error=%d first=%s last=%s\\n", '
                                          'f[i], w[i], e[i], ((i in first) ? first[i] : "-"), ((i in last) ? last[i] : "-") }',) + _LOGS, True),
)
