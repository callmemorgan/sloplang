"""Independent blind workloads over the container-terminal corpus.

Every case runs with the corpus root as its working directory and only uses
relative corpus paths.  No case executes programs, writes files, reads
outside the corpus or depends on directory enumeration order.
"""

from .cases import Case

INDEPENDENT = (
    # ---------------------------------------------------------------- grep
    Case('grep', 'edi-reject-codes-respecting-ignore',
         ('--sort', 'path', '-n', '-e', r'E-EDI-4(0[12]|17)', 'tos'),
         timed=True),
    Case('grep', 'hold-containers-per-manifest',
         ('--sort', 'path', '-c', '-w', 'HOLD', '-g', 'manifest.csv', 'berths'),
         timed=True),
    Case('grep', 'container-ids-in-call-reports',
         ('--sort', 'path', '-o', '-N', r'\b[A-Z]{3}U[0-9]{7}\b', '-g', '*.md', 'berths'),
         timed=True),
    Case('grep', 'damage-reports-incl-hidden-drafts',
         ('--sort', 'path', '--hidden', '-l', '-i',
          'damage confirmed|hole in roof|corner casting cracked', 'berths'),
         timed=True),
    Case('grep', 'crane-emergency-stop-context',
         ('--sort', 'path', '-n', '-F', '-B', '1', '-A', '2', 'EMERGENCY STOP',
          '-g', 'crane-*.log', 'berths'),
         timed=True),
    Case('grep', 'edi-errors-unrestricted-match-counts',
         ('--sort', 'path', '-u', '--count-matches', r'E-EDI-4[05][0-9]', 'tos'),
         timed=True),
    Case('grep', 'vgm-missing-replace-captures',
         ('-N', '-o', '-r', '$2 -> $1',
          r'VGM missing for ([A-Z]{3}U[0-9]{7}) carrier="([^"]+)"',
          'tos/terminal-01.log', 'tos/terminal-02.log'),
         timed=True),

    # ------------------------------------------------------------------ fd
    Case('fd', 'call-photos-by-extension',
         ('-e', 'jpg', '.', 'berths'),
         normalization='lines', timed=True),
    Case('fd', 'hidden-draft-notes-full-path',
         ('-H', '-p', '-t', 'f', r'/berths/B0[1-3]/[^/]+/\.draft-notes\.md$'),
         normalization='lines', timed=True),
    Case('fd', 'mid-size-logs',
         ('-t', 'f', '-e', 'log', '-S', '+5k', '-S', '-48k'),
         normalization='lines', timed=True),
    Case('fd', 'empty-markers-and-dirs',
         ('-t', 'e',),
         normalization='lines', timed=True),
    Case('fd', 'north-south-voyage-call-dirs',
         ('-t', 'd', '--min-depth', '3', '-g', '*_???[NS]'),
         normalization='lines', timed=True),
    Case('fd', 'ignored-partial-uploads-unrestricted',
         ('-u', '-g', '*.partial'),
         normalization='lines', timed=True),
    Case('fd', 'berth-files-excluding-photos-json-nul',
         ('-0', '-t', 'f', '-E', 'photos', '-E', '*.json', '-E', 'crane-*', '.', 'berths'),
         normalization='nul', timed=True),

    # ------------------------------------------------------------------ du
    Case('du', 'top-level-summaries-with-total',
         ('-b', '-s', '-c', 'berths', 'ledger', 'gate', 'tos', 'registry', 'reefer',
          'shifts', 'equipment'),
         timed=True),
    Case('du', 'berths-full-recursion',
         ('-b', 'berths'),
         normalization='lines', timed=True),
    Case('du', 'largest-paths-over-96k',
         ('-b', '--paths-only', '--min-bytes', '96K'),
         timed=True),
    Case('du', 'berths-threshold-excluding-photos',
         ('-b', '-t', '24K', '-E', 'photos', '-E', '*.jpg', 'berths'),
         normalization='lines', timed=True),
    Case('du', 'apparent-kib-depth-two',
         ('--apparent', '-k', '-d', '2', 'equipment', 'registry', 'berths'),
         normalization='lines', timed=True),
    Case('du', 'root-depth-one-excluding-caches-tmp',
         ('-b', '-d', '1', '--exclude-caches', '-E', 'tmp', '.'),
         normalization='lines', timed=True),
    Case('du', 'dereferenced-latest-symlinks-with-total',
         ('-b', '-L', '-s', '-c', 'berths/B01/latest', 'berths/B02/latest', 'berths/B01',
          'berths/B02', 'berths/B03'),
         timed=True),

    # ------------------------------------------------------------------ jq
    Case('jq', 'overweight-outbound-gate-moves',
         ('-c', 'select(.dir == "OUT" and (.flags | index("OVERWEIGHT")) != null)'
                ' | {txn, container, weight_kg, lane}',
          'gate/m01.ndjson', 'gate/m02.ndjson'),
         timed=True),
    Case('jq', 'haulier-visit-summary-slurp',
         ('-s', '-c', 'group_by(.haulier) | map({haulier: .[0].haulier, visits: length,'
                      ' teu: (map(.teu) | add),'
                      ' avg_weight: ((map(.weight_kg) | add) / length | floor)})',
          'gate/m01.ndjson'),
         timed=True),
    Case('jq', 'busy-vessels-tsv',
         ('-r', '.vessels[] | select(.calls | length > 3)'
                ' | [.imo, .name, .flag, .teu_capacity, (.calls | map(.moves) | add)] | @tsv',
          'registry/vessels.json'),
         timed=True),
    Case('jq', 'delayed-calls-by-berth-sorted-keys',
         ('-S', '[.vessels[].calls[] | select(.delayed)] | group_by(.berth)'
                ' | map({key: .[0].berth, value: {calls: length, moves: (map(.moves) | add)}})'
                ' | from_entries',
          'registry/vessels.json'),
         timed=True),
    Case('jq', 'multi-flag-gate-events-stdin',
         ('-c', 'select(.flags | length > 1)'
                ' | {txn, hour: (.ts[11:13] | tonumber), flags: (.flags | sort | join("+")),'
                ' dwell_h: (if .dwell_min == null then null else .dwell_min / 60 | floor end)}'),
         stdin='gate/m02.ndjson', timed=True),
    Case('jq', 'broken-seals-for-truck-prefix',
         ('-r', '--arg', 'pfx', 'TRK-0',
          'select((.truck | startswith($pfx)) and (.seal.intact | not))'
          ' | [.ts[0:10], .truck, .container, .seal.number] | join(" ")',
          'gate/m02.ndjson', 'gate/m01.ndjson'),
         timed=True),
    Case('jq', 'fleet-by-flag-reduce',
         ('-S', '-c', 'reduce .vessels[] as $v ({};'
                      ' .[$v.flag].vessels += 1'
                      ' | .[$v.flag].calls += ($v.calls | length)'
                      ' | .[$v.flag].ice += (if $v.ice_class == null then 0 else 1 end)'
                      ' | .[$v.flag].max_teu = ([.[$v.flag].max_teu // 0, $v.teu_capacity] | max))',
          'registry/vessels.json'),
         timed=True),

    # ----------------------------------------------------------------- awk
    Case('awk', 'mean-duration-per-move-type',
         ('-F', ',',
          'NR > 1 { n[$6]++; s[$6] += $8 }'
          ' END { for (k in n) printf "%s %d %.2f\\n", k, n[k], s[k] / n[k] }',
          'ledger/moves.csv'),
         normalization='lines', timed=True),
    Case('awk', 'berth-shift-teu-matrix',
         ('-F', ',',
          'NR > 1 { if ($10 == "A") { ta[$3] += $7; if ($8 > 300) sa[$3]++ }'
          ' else if ($10 == "B") { tb[$3] += $7; if ($8 > 300) sb[$3]++ }'
          ' else { tc[$3] += $7; if ($8 > 300) sc[$3]++ } }'
          ' END { for (b = 1; b <= 10; b++) { k = sprintf("B%02d", b);'
          ' printf "%s A:%d/%d B:%d/%d C:%d/%d\\n", k, ta[k], sa[k], tb[k], sb[k], tc[k], sc[k] } }',
          'ledger/moves.csv'),
         timed=True),
    Case('awk', 'reefer-temperature-excursions',
         ('-F', '\t', '-v', 'tol=1.5',
          'NR > 1 && $6 == "ON" && ($4 - $3 > tol || $3 - $4 > tol)'
          ' { print $1, $2, $4 - $3, $7 }',
          'reefer/readings.tsv'),
         timed=True),
    Case('awk', 'incidents-inside-shift-blocks',
         ('/^=== BEGIN SHIFT/ { shift = $4 " " $5 }'
          ' /^=== BEGIN SHIFT/, /^=== END SHIFT/'
          ' { if ($1 == "incident:") { sub(/^incident: /, ""); print shift ": " $0 } }',
          'shifts/shift-reports.txt'),
         timed=True),
    Case('awk', 'edi-error-with-exception-stdin',
         ('$3 == "ERROR" { e = $5 " " $NF; if ((getline line) > 0) { sub(/:.*/, "", line);'
          ' print NR, e, line } }',),
         stdin='tos/terminal-02.log', timed=True),
    Case('awk', 'tariff-join-billing-estimate',
         ('-F', '\t',
          'NR == FNR { if (FNR > 1) rate[$1] = $4; next }'
          ' FNR > 1 { if ($6 == "RESTOW") r += rate["RST"]; else if ($6 == "HATCH") h++;'
          ' else if ($7 == 1) t20 += rate["THC20"]; else t40 += rate["THC40"] }'
          ' END { printf "THC20 %.2f\\nTHC40 %.2f\\nRST %.2f\\nHATCH %d\\n", t20, t40, r, h }',
          'ledger/tariff.tsv', 'FS=,', 'ledger/moves.csv'),
         timed=True),
    Case('awk', 'service-latency-report',
         ('BEGIN { n = split("gate-svc edi-svc yard-planner berth-planner billing reefer-mon'
          ' vgm-svc customs-bridge", svc, " ") }'
          ' { s = $4; gsub(/\\[|\\]/, "", s) }'
          ' $3 == "INFO" && match($0, /latency_ms=[0-9]+/)'
          ' { lat[s] += substr($0, RSTART + 11, RLENGTH - 11); cnt[s]++ }'
          ' $3 == "WARN" { warn[s]++ }'
          ' END { for (i = 1; i <= n; i++) { k = svc[i];'
          ' printf "%-14s %7d %8.1f %5d\\n", k, cnt[k], cnt[k] ? lat[k] / cnt[k] : 0, warn[k] } }',
          'tos/terminal-01.log', 'tos/terminal-03.log'),
         timed=True),
)
