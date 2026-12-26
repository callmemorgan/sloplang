"""The 127 commands. Each one runs a Slop tool and one or more other programs on the same input.

Part A holds the 25 timed commands of benchmarks/blood/cases.py. Five of the tools were tuned on them. Part B holds 54
commands that were chosen for this comparison. Every time a tool is tuned with one of these sets in view, it needs commands
that it hasn't seen: part C has 30 for five tools, and part D has 18 for three of those. Their authors saw only the help
texts and the inputs. Each set was fixed before the first count. Keep the parts apart.
"""

from dataclasses import dataclass
import json
from pathlib import Path

from benchmarks.blood.cases import CASES as BLOOD


APPS = ("sgrep", "sfd", "sdu", "sjq", "sawk", "scsv", "sdiff", "sparallel", "sts")
PARTS = "ABCD"
# The part that is new to a tool. It was published after the last change that had the earlier parts in view.
NEW = {"sgrep": "D", "sfd": "B", "sdu": "B", "sjq": "B", "sawk": "D", "scsv": "C", "sdiff": "C", "sparallel": "D", "sts": "B"}
# Commands that the averages leave out. sawk refused this one until eb6024c4, whose authors knew why.
APART = {("sawk", "D summarise distinct clients and slow requests per block of log lines")}
# The other programs, by the name in the tables. The rest of a command follows it.
PROGRAMS = {"rg": ["rg"], "grep": ["grep"], "fd": ["fd"], "find": ["find"], "du": ["du"], "jq": ["jq"], "gawk": ["gawk"],
            "gawk, LC_ALL=C": ["env", "LC_ALL=C", "gawk"], "gawk --csv": ["gawk", "--csv"], "python csv": ["python3", "-I", "-c"],
            "diff": ["diff"], "parallel": ["parallel"], "xargs": ["xargs"], "TypeScript's Go code": []}
TWINS = {"grep": ("sgrep", "rg"), "fd": ("sfd", "fd"), "du": ("sdu", "du"), "jq": ("sjq", "jq"), "awk": ("sawk", "gawk")}


@dataclass(frozen=True)
class Case:
    app: str
    name: str
    arguments: list
    others: dict  # Each program's own arguments.
    part: str = "B"
    # exact: the same bytes. lines: the same lines in any order, for tools that promise none.
    # patch: each patch has to turn the old file into the new one. first: only the first word, because the rest is times.
    compare: str = "exact"
    stdin: str = "/dev/null"
    folder: str = "."


def blood():
    for case in BLOOD:
        if case.timed:
            app, other = TWINS[case.tool]
            words = list(case.args)
            # GNU du spells this option differently.
            others = {other: ["-b", "-s", "--exclude=*.tmp", "tree"] if (case.tool, case.name) == ("du", "exclude") else words}
            if app == "sawk":
                others["gawk, LC_ALL=C"] = words
            yield Case(app, case.name, words, others, "A", "lines" if case.normalization == "lines" else "exact", folder="blood")


def chosen(work):
    """Return part B. A few commands need the full path of a file in the work folder."""
    def same(app, name, words, *others, **more):
        return Case(app, name, words, {other: words for other in others}, **more)

    loose = {"compare": "lines"}
    dates = "[0-9]{4}-[0-9]{2}-[0-9]{2}"
    yield same("sgrep", "word in a tree", ["-n", "decreases", "repo"], "rg", **loose)
    yield same("sgrep", "ignore case", ["-i", "-n", "error", "repo"], "rg", **loose)
    yield same("sgrep", "count whole words", ["-w", "-c", "let", "repo"], "rg", **loose)
    yield same("sgrep", "files with a pattern", ["-l", r"fn [a-z_]+\(", "repo"], "rg", **loose)
    yield Case("sgrep", "dates in one file", ["-n", dates, "all.txt"], {"rg": ["-n", dates, "all.txt"], "grep": ["-nE", dates, "all.txt"]})
    yield same("sgrep", "count lines without a match", ["-v", "-c", "[aeiou]"], "rg", "grep", stdin="all.txt")

    yield same("sfd", "every name", ["", "repo"], "fd", **loose)
    words = ["-e", "slop", "", "repo"]
    yield Case("sfd", "one extension", words, {"fd": words, "find": ["repo", "-name", "*.slop"]}, **loose)
    words = ["-g", "test_*.py", "repo"]
    yield Case("sfd", "glob", words, {"fd": words, "find": ["repo", "-name", "test_*.py"]}, **loose)
    yield same("sfd", "folders", ["-t", "d", "", "repo"], "fd", **loose)
    words = ["-u", "-t", "f", "", "repo"]
    yield Case("sfd", "all files, hidden too", words, {"fd": words, "find": ["repo", "-type", "f"]}, **loose)
    yield same("sfd", "regex", [r"^[a-m].*\.(json|md)$", "repo"], "fd", **loose)

    yield same("sdu", "one total", ["-s", "repo"], "du")
    yield same("sdu", "every folder in bytes", ["-b", "repo"], "du", **loose)
    yield same("sdu", "two levels", ["-k", "-d", "2", "repo"], "du", **loose)
    yield same("sdu", "folders over 100 KB", ["-b", "-t", "100K", "repo"], "du", **loose)
    yield Case("sdu", "without a pattern", ["-b", "-s", "-E", "*.py", "repo"], {"du": ["-b", "-s", "--exclude=*.py", "repo"]})
    yield same("sdu", "two folders and a total", ["-b", "-s", "-c", "repo/apps", "repo/compiler"], "du")

    for name, options, old, new in (("120 commits of the compiler", [], "compiler-old.slop", "compiler-new.slop"),
                                    ("120 commits of its C code", [], "slopc-old.c", "slopc-new.c"),
                                    ("15 MB with 700 edits", [], "all.txt", "all-edited.txt"),
                                    ("shortest diff of its C code", ["-d"], "slopc-old.c", "slopc-new.c")):
        words = [*options, "-L", "old", "-L", "new", old, new]
        yield Case("sdiff", name, words, {"diff": ["-u", *words]}, compare="patch")
    yield same("sdiff", "equal files", ["-q", "slopc-new.c", "slopc-same.c"], "diff")
    yield same("sdiff", "different, yes or no", ["-q", "compiler-old.slop", "compiler-new.slop"], "diff")

    document, rows = "repo/benchmarks/kernels/large/tools.json", "lines.ndjson"
    yield same("sjq", "pretty print a document", [".", document], "jq")
    yield same("sjq", "compact a document", ["-c", ".", document], "jq")
    yield same("sjq", "one field per line", ["-r", ".path", rows], "jq")
    yield same("sjq", "filter and reshape", ["-c", "select(.bytes > 100) | {path, line, tag: .tags[0]}", rows], "jq")
    yield same("sjq", "group and count", ["-c", "-s", "group_by(.path) | map({path: .[0].path, n: length})", rows], "jq")
    yield same("sjq", "add up", ["-s", "map(.bytes) | add", rows], "jq")

    table = "lines.csv"
    quote = 'function q(s) { if (s ~ /[",\\r\\n]/) { gsub(/"/, "\\"\\"", s); s = "\\"" s "\\"" } return s }\n'
    start = "import csv, sys, collections, itertools\nout = csv.writer(sys.stdout, lineterminator='\\n')\n"
    read = "csv.reader(open(sys.argv[1], newline=''))"
    yield Case("scsv", "count", ["count", table], {
        "gawk --csv": [quote + "END { print NR - 1 }", table], "python csv": [start + f"print(sum(1 for _ in {read}) - 1)", table]})
    yield Case("scsv", "two plain columns", ["select", "path,line", table], {
        "gawk --csv": [quote + '{ print q($1) "," q($2) }', table], "python csv": [start + f"out.writerows((r[0], r[1]) for r in {read})", table]})
    yield Case("scsv", "the quoted column", ["select", "text", table], {
        "gawk --csv": [quote + '{ s = q($4); print s == "" ? "\\"\\"" : s }', table], "python csv": [start + f"out.writerows((r[3],) for r in {read})", table]})
    yield Case("scsv", "top ten values", ["frequency", "-s", "path", "-l", "10", table], {
        "python csv": [start + f"rows = {read}; next(rows)\nn = collections.Counter(r[0] for r in rows)\nout.writerow(('field', 'value', 'count'))\n"
                       "out.writerows(('path', k, v) for k, v in sorted(n.items(), key=lambda x: (-x[1], x[0]))[:10])", table]})
    yield Case("scsv", "join", ["join", "path", table, "path", "files.csv"], {
        "gawk --csv": [quote + 'NR == FNR { size[$1] = q($1) "," q($2) "," q($3); next } $1 in size { print q($1) "," q($2) "," q($3) "," q($4) "," size[$1] }',
                       "files.csv", table],
        "python csv": [start + "small = {r[0]: r for r in csv.reader(open(sys.argv[2], newline=''))}\n"
                       f"out.writerows(r + small[r[0]] for r in {read} if r[0] in small)", table, "files.csv"]})
    yield Case("scsv", "column names", ["headers", "-j", table], {
        "gawk --csv": [quote + "NR == 1 { for (i = 1; i <= NF; i++) print $i; exit }", table], "python csv": [start + f"print(*next({read}), sep='\\n')", table]})

    both = ("gawk", "gawk, LC_ALL=C")
    yield same("sawk", "add up by key", ["-F\t", "{ n[$4] += $3 } END { for (k in n) print k, n[k] }", "lines.tsv"], *both, **loose)
    yield same("sawk", "count every word", ["{ for (i = 1; i <= NF; i++) n[$i]++ } END { for (w in n) print n[w], w }", "all.txt"], *both, **loose)
    yield same("sawk", "long lines", ["length($0) > 120 { print FNR, length($0) }", "all.txt"], *both)
    yield same("sawk", "match and replace", ['/decreases/ { gsub(/[0-9]+/, "#"); print }', "all.txt"], *both)
    yield same("sawk", "format columns", ["-F\t", '$3 > 80 { printf "%-40s %5d %5.1f\\n", $1, $2, $3 / 8 }', "lines.tsv"], *both)
    yield same("sawk", "change text", ["{ print toupper(substr($1, 1, 20)), NF }", "all.txt"], *both)

    say = str(Path(work) / "say")
    items = {"stdin": "items.txt"}
    yield same("sparallel", "1,000 jobs, 4 at once", ["-k", "-j4", say, "{}"], "parallel", **items)
    yield same("sparallel", "1,000 numbered jobs", ["-k", "-j4", say, "{#}", "{}"], "parallel", **items)
    yield Case("sparallel", "1,000 jobs through pipes", ["--pipe", "-k", "-j4", say, "-"], {"parallel": ["--pipe", "-N1", "-k", "-j4", say, "-"]}, **items)
    for name, words in (("xargs, one word each", ["-n1", say]), ("xargs, 50 words each", ["-n50", say]), ("xargs, a marker", ["-I{}", say, "[{}]"])):
        yield Case("sparallel", name, ["--xargs", *words], {"xargs": words}, **items)

    go = "TypeScript's Go code"
    for name, files in (("the libraries", "ts-libs"), ("3,000 small files", "ts-compiler"), ("lib.dom.d.ts", "ts-dom")):
        yield Case("sts", f"parse and bind {name}", ["time", files], {go: [str(Path(work) / "parsebind"), files]}, compare="first")
    for name, files in (("the libraries", "ts-libs"), ("3,000 small files", "ts-compiler")):
        yield Case("sts", f"describe {name}", ["hash-graph", files], {go: [str(Path(work) / "graph"), "hash-graph", files]})
    library = "ts/libs/lib.es5.d.ts"
    yield Case("sts", "print one graph", ["graph", library], {go: [str(Path(work) / "graph"), "graph", str(Path(work) / library)]})


def fresh(work):
    """Return part C. The author's own input files are made by pairs.py."""
    def same(app, name, words, other, **more):
        return Case(app, name, words, {other: words}, "C", **more)

    loose = {"compare": "lines"}
    yield same("sgrep", "count lines that are not blank or comments", ["-v", "-c", r"^\s*(//|$)", "compiler-new.slop"], "rg")
    yield same("sgrep", "list files in the tree that call subprocess.run", ["-l", "-F", "subprocess.run", "repo"], "rg", **loose)
    yield same("sgrep", "show panic with two lines of context", ["-n", "-C", "2", "panic", "all.txt"], "rg")
    yield same("sgrep", "extract item URLs from a large access log", ["-o", "/api/item/[0-9]+", "blood/access.log"], "rg")
    yield same("sgrep", "count the word return in each .slop file", ["--count-matches", "-w", "-g", "*.slop", "return", "repo"], "rg", **loose)
    yield same("sgrep", "find todo or fixme in the tree, any case", ["-n", "-i", "-e", "todo", "-e", "fixme", "repo"], "rg", **loose)

    gawk = "gawk, LC_ALL=C"
    yield same("sawk", "average size of long Python lines", [
        "-F", "\t", '$4 == "py" && $3 > 60 { n++; s += $3 } END { if (n) printf "%d lines, mean %.2f\\n", n, s / n }', "lines.tsv"], gawk)
    yield same("sawk", "list big files as tab-separated columns", [
        "-v", "min=20000", 'BEGIN { FS = ","; OFS = "\\t" } NR > 1 && $3 + 0 > min { print $3, $1 }', "files.csv"], gawk)
    yield same("sawk", "min, mean and max latency per HTTP status", [
        "{ s = $3; v = $5 + 0; if (!(s in n)) { lo[s] = v; hi[s] = v } n[s]++; t[s] += v; if (v < lo[s]) lo[s] = v; if (v > hi[s]) hi[s] = v } "
        'END { for (s in n) printf "%s n=%d min=%d mean=%.1f max=%d\\n", s, n[s], lo[s], t[s] / n[s], hi[s] }', "blood/access.log"], gawk, **loose)
    yield same("sawk", "print shell code blocks from the docs", [
        '/^```(sh|bash)$/, /^```$/ { if ($0 !~ /^```/) { n++; print NR ": " $0 } } END { print n + 0, "lines of shell" }', "all.txt"], gawk)
    yield same("sawk", "split file names into stem and extension", [
        '{ n = split($0, p, "."); ext = n > 1 ? toupper(p[n]) : "NONE"; stem = $0; sub(/\\.[^.]*$/, "", stem); '
        'printf "%d %s %s %d %s\\n", NR, ext, stem, length(stem), substr(stem, 1, 3) }', "items.txt"], gawk)
    yield same("sawk", "count failed requests with a script file", ["-f", "blood/stats.awk", "blood/access.log"], gawk)

    def table(name, words, code, *arguments, **more):
        return Case("scsv", name, words, {"python csv": [code, *arguments]}, "C", **more)

    select = 'import csv, sys\nw = csv.writer(sys.stdout, lineterminator="\\n")\nfor r in csv.reader(open(sys.argv[1], newline="", encoding="utf-8")%s):\n    w.writerow(%s)\n'
    count = """import collections, csv, sys
path, column, limit = sys.argv[1], sys.argv[2], int(sys.argv[3])
r = csv.reader(open(path, newline="", encoding="utf-8"))
i = next(r).index(column)
w = csv.writer(sys.stdout, lineterminator="\\n")
w.writerow(["field", "value", "count"])
for value, n in collections.Counter(row[i] for row in r).most_common(limit or None):
    w.writerow([column, value, n])
"""
    join = """import csv, sys
def rows(path):
    return list(csv.reader(open(path, newline="", encoding="utf-8")))
left, right = rows(sys.argv[1]), rows(sys.argv[2])
index = {}
for r in right[1:]:
    index.setdefault(r[0], []).append(r)
w = csv.writer(sys.stdout, lineterminator="\\n")
w.writerow(left[0] + right[0])
for r in left[1:]:
    for m in index.get(r[0]) or [[""] * len(right[0])]:
        w.writerow(r + m)
"""
    stdin = """import csv, sys
sys.stdin.reconfigure(newline="", encoding="utf-8")
w = csv.writer(sys.stdout, lineterminator="\\n")
for r in csv.reader(sys.stdin):
    w.writerow([r[0], r[4], r[3]])
"""
    yield table("drop the text column", ["select", "!4", "lines.csv"], select % ("", "r[:3]"), "lines.csv")
    yield table("turn a headerless TSV into reordered CSV", ["select", "-n", "-d", "\\t", "4,1,2", "lines.tsv"], select % (', delimiter="\\t"', "[r[3], r[0], r[1]]"), "lines.tsv")
    yield table("reorder columns of CSV from stdin", ["select", "-n", "1,5,4", "-"], stdin, stdin="blood/data.csv")
    yield table("count files of each kind", ["frequency", "-s", "kind", "files.csv"], count, "files.csv", "kind", "0", **loose)
    yield table("most common line lengths", ["frequency", "-s", "bytes", "-l", "12", "lines.csv"], count, "lines.csv", "bytes", "12", **loose)
    yield table("left join two versions of a file list", ["join", "--left", "path", "files.csv", "path", "made/files-new.csv"], join, "files.csv", "made/files-new.csv")

    for name, options, old, new in (
            ("patch with one line of context for two source versions", ["-U", "1"], "compiler-old.slop", "compiler-new.slop"),
            ("patch with no context for a large edited text", ["-U", "0"], "all.txt", "all-edited.txt"),
            ("minimal patch for an edited list of names", ["-u", "-d"], "items.txt", "made/items-new.txt"),
            ("patch with wide context for an edited CSV", ["-U", "8"], "files.csv", "made/files-new.csv"),
            ("patch for prose with no final newline", ["-u"], "made/notes-old.md", "made/notes-new.md")):
        yield same("sdiff", name, [*options, "-L", "old", "-L", "new", old, new], "diff", compare="patch")
    yield same("sdiff", "report identical inputs, one from stdin", ["-s", "compiler-new.slop", "-"], "diff", stdin="compiler-new.slop")

    say, show, items = str(Path(work) / "say"), "/usr/bin/printf", {"stdin": "items.txt"}
    parts = ["parser", "lexer", "checker", "emitter", "runtime", "stdlib", "docs", "tests", "bench", "lsp", "fmt", "repl"]
    words = ["-k", "-j", "8", say, "job {#}: build {}", ":::", *parts]
    yield Case("sparallel", "numbered job messages in input order", words, {"parallel": ["-q", *words]}, "C")
    yield Case("sparallel", "batch names into groups across eight workers", ["-j", "8", "-n", "25", show, "%s\\n"], {"xargs": ["-P", "8", "-n", "25", show, "%s\\n"]}, "C", **loose, **items)
    yield Case("sparallel", "pair up input lines in order", ["-k", "-n", "2", show, "%s -> %s\\n"], {"xargs": ["-n", "2", show, "%s -> %s\\n"]}, "C", **items)
    yield Case("sparallel", "pipe blocks of records to wc", ["-k", "--pipe", "-n", "200", "/usr/bin/wc", "-c"], {"parallel": ["-k", "--pipe", "-N", "200", "/usr/bin/wc", "-c"]}, "C", **items)
    yield Case("sparallel", "large batches of words from a big input", ["--xargs", "-k", show, "%s\\n"], {"xargs": [show, "%s\\n"]}, "C", stdin="lines.tsv")
    words = ["-j", "4", show, "<%s>\\n", ":::", "two words", "it's", "$HOME", "*.c", "a;b", "--flag", 'say "hi"']
    yield Case("sparallel", "pass awkward arguments through literally", words, {"parallel": ["-q", *words]}, "C", **loose)


def fourth(work):
    """Return part D, just as its author wrote it. SAY stands for the path of say."""
    words = lambda row: [str(Path(work) / "say") if word == "SAY" else word for word in row]
    for row in json.loads((Path(__file__).parent / "fourth.json").read_text()):
        yield Case(row["app"], row["name"], words(row["arguments"]), {row["other"]: words(row["other_arguments"])}, "D", row["compare"], row["stdin"] or "/dev/null")


def cases(work):
    return [*blood(), *chosen(work), *fresh(work), *fourth(work)]


def smallest(work):
    """Return the smallest useful job of each program: an empty file, an empty folder or no jobs at all."""
    say, go = str(Path(work) / "say"), "TypeScript's Go code"
    count = "import csv, sys; print(sum(1 for _ in csv.reader(open(sys.argv[1]))))"
    return [
        Case("sgrep", "start", ["x", "empty"], {"rg": ["x", "empty"], "grep": ["x", "empty"]}),
        Case("sfd", "start", ["", "nothing"], {"fd": ["", "nothing"], "find": ["nothing", "-mindepth", "1"]}),
        Case("sdu", "start", ["-s", "nothing"], {"du": ["-s", "nothing"]}),
        Case("sjq", "start", [".", "empty"], {"jq": [".", "empty"]}),
        Case("sawk", "start", ["{ print }", "empty"], {"gawk": ["{ print }", "empty"]}),
        Case("scsv", "start", ["count", "empty"], {"gawk --csv": ["END { print NR }", "empty"], "python csv": [count, "empty"]}),
        Case("sdiff", "start", ["empty", "empty"], {"diff": ["empty", "empty"]}),
        Case("sparallel", "start", [say], {"parallel": [say], "xargs": ["-r", say]}),
        Case("sts", "start", ["time", "empty-list"], {go: [str(Path(work) / "parsebind"), "empty-list"]}),
    ]
