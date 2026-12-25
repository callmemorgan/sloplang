"""Compare Bend's affine values with Slop's unique owners.

  mistakes   Which ordinary ownership mistakes does each checker catch? What does its message say?
  distance   What does a change elsewhere cost code that stays the same?
  proofs     What does one unproved function cost a proved Slop program? This part needs no Bend.
  published  Does that happen in Bend's own library, benchmarks and demos?
  records    What do unused fields cost a function that passes a record on?
  everyday   Five small functions that ownership makes awkward.
  copies     Which copies does the source not show?

Whole fixes, messages and functions without imports are separate token counts.
Never add them up. Instructions are the difference between a long and a short
run, divided by the number of items, so startup doesn't count. In `everyday`
they include making the input. Cycles are only a hint on a busy computer. Bend
always runs on one thread without a GPU.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import count
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from benchmarks.encodings import counters
from benchmarks.instructions import Unavailable, measure
from bootstrap.sources import compiler_path
from .toolchain import HERE, ROOT, VERSION, Missing, bend, path, require, run, save, saved, slop, slop_commit


JOBS = int(os.environ.get("BEND_JOBS", 2))
RTS = ("+RTS", "--threads", "1", "--gpu", "off", "-RTS")
TOKENS = counters()["o200k_base"]
NUMBERS = count()
WORK = FOLDER = None  # A temporary folder, and a copy of this study's programs inside it.


# Building and counting

# What to count in the C that Bend emits, after the one line that matches each pattern.
# A new release of its runtime can't slip through, because then a pattern has no match or two.
BEND_COUNTERS = {
    r"^INLINE u64 heap_alloc\(.*\{$": "made_blocks += 1; made_bytes += 8ull << cls;",
    r"^OUTLINE Term rfc_wrap\(.*\{$": "made_counts += 1;",
    # Taking an array apart copies whole words. Arrays of one or two small items have a path of their own.
    r"^INLINE void blk_fill\(.*\{$": "copied_bytes += 8 * n;",
    r"^ +H\[n\] = .*blk_ptr\(H, src, .*;$": "copied_bytes += 4;",
    r"^ +H\[n\] = .*blk_ptr\(H, pl, .*;$": "copied_bytes += 8;",
}
BEND_TOTALS = "static unsigned long long made_blocks, made_bytes, copied_bytes, made_counts;\n"
BEND_REPORT = r"""
#include <stdio.h>
__attribute__((destructor)) static void tell_counts(void) {
  fprintf(stderr, "%llu %llu %llu %llu\n", made_blocks, made_bytes, copied_bytes, made_counts);
}
"""
# Slop uses the C library's allocator. This library counts calls to it without a new build. It also reads
# the most memory that a program used, because wait4 would include the Python process that started it.
SLOP_COUNTERS = r"""
#include <malloc.h>
#include <stdio.h>
static unsigned long long calls, asked, copied;
extern void *__libc_malloc(size_t), *__libc_calloc(size_t, size_t), *__libc_realloc(void *, size_t);
// glibc maps large blocks on their own and marks them. They grow by moving pages, without a copy.
static int mapped(void *block) { return (((size_t *)block)[-1] & 2) != 0; }
void *malloc(size_t n) { calls++; asked += n; return __libc_malloc(n); }
void *calloc(size_t n, size_t width) { calls++; asked += n * width; return __libc_calloc(n, width); }
void *realloc(void *old, size_t n) {
  size_t had = old ? malloc_usable_size(old) : 0;
  int pages = old && mapped(old);
  void *made = __libc_realloc(old, n);
  calls++; asked += n;
  if (old && made && made != old && !(pages && mapped(made))) copied += had < n ? had : n;
  return made;
}
__attribute__((destructor)) static void tell(void) {
  unsigned long long found[] = {calls, asked, copied}, peak = 0;
  char line[256];
  FILE *status = fopen("/proc/self/status", "r");
  while (status && fgets(line, sizeof line, status)) sscanf(line, "VmHWM: %llu", &peak);
  fprintf(stderr, "%llu %llu %llu %llu\n", found[0], found[1], found[2], peak * 1024);
}
"""


def must(ran, what):
    if ran.status != 0:
        raise RuntimeError(f"{what} failed with status {ran.status}\n{ran.output[:2000]}")
    return ran


def variant(source, text):
    """Write a changed copy of a program into the same folder, so that its imports still work."""
    changed = source.with_stem(f"{source.stem}_{next(NUMBERS)}")
    changed.write_text(text)
    return changed


def c_code(source):
    """Return the C that Bend emits for a program."""
    out = Path(tempfile.mkdtemp(dir=WORK)) / "program.c"
    must(bend(source, "-o", out, timeout=120), source)
    return out.read_text()


def program(source, *, flags=("--no-verify",), counted=False):
    """Build one program and return its command. A counted build of a Bend program tells what it allocates and copies."""
    made = Path(tempfile.mkdtemp(dir=WORK))
    out = made / "program"
    if source.suffix == ".slop":
        must(slop("build", *flags, source, "-o", out, timeout=300), source)
        return [str(out)]
    if not counted:
        must(bend(source, "-o", out, timeout=300), source)
        return [str(out), "+RTS"]
    code = c_code(source)
    for pattern, counter in BEND_COUNTERS.items():
        code, found = re.subn(pattern, lambda line: f"{line[0]}\n{counter}", code, flags=re.M)
        if found != 1:
            raise RuntimeError(f"Bend's runtime changed. {found} places match {pattern}")
    (made / "program.c").write_text(BEND_TOTALS + code + BEND_REPORT)
    # These are Bend's own flags.
    must(run(["clang", "-std=c11", "-O3", "-w", made / "program.c", "-lpthread", "-lm", "-o", out], timeout=300), source)
    return [str(out), "+RTS"]


def command(built, *arguments):
    """Bend's own options end the command line."""
    native = [str(part) for part in arguments]
    return [built[0], *native, *RTS] if built[-1] == "+RTS" else [*built, *native]


def cost(built, *arguments, tries=3, stdin=None, status=0):
    """Return the output, instructions and cycles of the cheapest of a few runs."""
    line = command(built, *arguments)
    if stdin:
        line = ["sh", "-c", 'exec "$0" < "$1"', built[0], str(stdin)]
    best = None
    for _ in range(tries * 5):
        try:
            ran, instructions, cycles, _ = measure(line)
        except Unavailable:  # Another tool had the counters for a moment.
            continue
        if ran.stderr or ran.returncode != status:
            raise RuntimeError(f"{line} ended with status {ran.returncode}\n{ran.stderr.decode()[:500]}")
        best = min(best or (ran.stdout, instructions, cycles), (ran.stdout, instructions, cycles), key=lambda found: found[1])
        tries -= 1
        if not tries:
            return best
    raise Unavailable("the counters stayed busy")


def per_item(built, items, long, short=(0,), **options):
    """Return the long run's output and the instructions and cycles it spends per item."""
    (_, few, few_cycles), (output, many, many_cycles) = cost(built, *short, **options), cost(built, *long, **options)
    spent = {"instructions": round((many - few) / items, 2)}
    if many - few > 10**7:  # The cycles of a shorter run are mostly noise.
        spent["cycles_hint"] = round((many_cycles - few_cycles) / items, 1)
    return output.decode().split(), spent


def told(built, *arguments, memory=False):
    """Run a program and return what its counters print at the end. A Bend program has to be a counted build."""
    native = memory or built[-1] != "+RTS"
    ran = subprocess.run(command(built, *arguments), env={**os.environ, **({"LD_PRELOAD": str(shim())} if native else {})},
                         capture_output=True, text=True, timeout=120, check=True)
    *numbers, last = map(int, ran.stderr.split()[-4:])
    if memory:
        return last
    return dict(zip(("allocations", "bytes", "copied_bytes"), numbers)) | ({} if native else {"counts": last})


def extra_counts(built, long, short):
    """Return the allocator's work in the long run that the short one doesn't do."""
    many, few = told(built, *long), told(built, *short)
    return {name: many[name] - few[name] for name in many}


def shim():
    return WORK / "allocations.so"


def counted_types(code):
    """Return the constructors that carry reference counts everywhere in a program. Its C has a table of them."""
    rows = re.findall(r"\{ \d+, (\d+), \d+ \}", re.search(r"CID_T\[\] = \{(.*?)\};", code, re.S).group(1))
    names = {int(number): name for name, number in re.findall(r"#define CID_(\w+) (\d+)", code)}
    # Words, characters and numbers never leave their register, so a mark on them costs nothing.
    plain = {"WNil", "WCon", "False", "True", "Chr", "U32", "F32"}
    return [names[i] for i, hot in enumerate(rows) if hot == "1" and names[i] not in plain]


# Mistakes

# Each folder holds a first attempt in both languages and, where that one is refused or wrong, the smallest fix.
# A refused attempt comes with its variable and the lines that a reader has to compare.
MISTAKES = {
    "moved": ("Change a row after handing it over", "7", {"slop": ("row", [5, 6]), "bend": ("row", [6, 7])}),
    "used_twice": ("Use a list twice", "6", {"bend": ("xs", [12])}),
    "called_twice": ("Call a function twice that holds a local value", "11", {"bend": ("f", [4])}),
    "copied": ("Copy a vector without saying so", "1 9", {"slop": ("xs", [3]), "bend": ("xs", [4])}),
    "changed_while_read": ("Write to a list while reading it", "12", {"slop": ("xs", [3, 4]), "bend": ("xs", [5])}),
    "lost_handle": ("Forget to finish or close a file", None, {}),
    "returned_view": ("Return part of a borrowed list", "12", {"slop": ("xs", [2])}),
    "stored_closure": ("Store a function that holds a local value", "1", {"slop": ("limit", [5])}),
    "after_close": ("Write to a file after closing it", None, {"bend": ("file", [6, 7])}),
}
# Other ways to make the same mistake. The last two only use a value once more than the attempt that Bend accepts.
VARIANTS = {
    "changed_while_read/inline.slop": ("xs", [3]),
    "returned_view/as_vec.slop": ("xs", [2]),
    "stored_closure/as_data.bend": ("test", [4]),
    "returned_view/and_whole.bend": ("xs", [16]),
    "stored_closure/two_numbers.bend": ("rule", [17]),
}


def message(text, file, variable, places):
    """Say what a checker's message tells the reader."""
    text = text.replace(str(file), file.name).strip() + "\n"
    if file.suffix == ".slop":
        points = [int(line) for line in re.findall(rf"^{file.name}:(\d+):\d+", text, re.M)]
        words, printed = text, []
        advice = [line for line in text.splitlines() if not line.startswith(file.name)]
    else:
        points = [int(re.search(r"^--> .*:(\d+):\d+$", text, re.M)[1])]
        printed = [int(line) for line in re.findall(r"^(\d+) ?>?\|", text, re.M)]
        # Its own words, and the piece of code above the carets. The context lists everything in scope, so leave that out.
        _, code, before, carets = re.search(r"^(\d+>\|)(.*)\n *\|( *)(\^+)", text, re.M).groups()
        advice = [line for line in text.splitlines() if line.startswith("Note:")]
        words = "\n".join([*re.findall(r"^- (?:expected|observed) *:.*", text, re.M), *advice, code[len(before):][:len(carets)]])
    return {"text": text, "tokens": TOKENS(text), "names_variable": bool(re.search(rf"\b{variable}\b", words)), "points_at": points,
            "points_at_the_mistake": bool({*points} & {*places}), "shows_every_place": {*places} <= {*points, *printed}, "advice": advice}


def judge(file, variable, places):
    """Check a program that should be refused, in each way a person would."""
    ran = bend(file, "--check-only") if file.suffix == ".bend" else slop("check", file)
    if ran.status != 1:
        raise RuntimeError(f"{file} was not refused\n{ran.output}")
    found = {"check": message(ran.output, file, variable, places)}
    if file.suffix == ".slop":
        # The default check proves the program too, and it can print errors in a shorter form.
        found["check --no-verify"] = message(slop("check", "--no-verify", file).output, file, variable, places)
        detail = json.loads(slop("check", "--json", file).output.splitlines()[0])
        points = [detail["line"], *(other["line"] for other in detail.get("related", ()))]
        found["check --json"] = {"names_variable": variable in (detail.get("actual"), detail.get("owner"), detail.get("view")),
                                 "points_at": points, "shows_every_place": {*places} <= {*points}, "advice": detail.get("help", "")}
    return found


def accept(file, right=None):
    """Check a program without an ownership mistake that the checker knows about, and compare its answer."""
    must(bend(file, "--check-only") if file.suffix == ".bend" else slop("check", "--no-verify", file), file)
    if right is not None and answer(file) != right:
        raise RuntimeError(f"{file}: expected {right}, got {answer(file)}")


def answer(file):
    """Run a program without arguments. Bend's default runs JavaScript, which is enough here."""
    text = must(bend(file) if file.suffix == ".bend" else slop("run", "--no-verify", file), file).output
    return " ".join(line for line in text.splitlines() if "verification disabled" not in line)


def mistake(name):
    title, right, wrong = MISTAKES[name]
    row = {"title": title}
    for language in ("slop", "bend"):
        first = FOLDER / f"mistakes/{name}/first.{language}"
        # A faster fix can take more tokens than the smallest one.
        fixes = [file for kind in ("fixed", "fixed_fast") if (file := first.with_stem(kind)).exists()]
        entry = row[language] = {"refused": language in wrong}
        if language in wrong:
            entry["messages"] = judge(first, *wrong[language])
        else:
            accept(first, None if fixes else right)
        for file in fixes:
            accept(file, right)
            entry[f"{file.stem}, extra tokens"] = TOKENS(file.read_text()) - TOKENS(first.read_text())
        if language == "slop":
            # The default check may still refuse the right version, for reasons that have nothing to do with ownership.
            ran = slop("check", (fixes or [first])[0])
            entry["default check of the right one"] = "accepted" if ran.status == 0 else re.sub(
                r"^\S+/|:\d+:\d+", "", ran.output.splitlines()[0])
    return row


def lost_files():
    """See what happens to a file whose handle the program forgets, and to a loop that does so 200 times."""
    result = {}
    note = "    if one(arg(0),i) { saved=saved+1 }\n"
    for language in ("slop", "bend"):
        folder = Path(tempfile.mkdtemp(dir=WORK))
        first, fixed, many = (FOLDER / f"mistakes/lost_handle/{kind}.{language}" for kind in ("first", "fixed", "many"))
        ran = subprocess.run(command(program(first), folder / "note"), capture_output=True, text=True)
        subprocess.run(command(program(fixed), folder / "kept"), check=True)
        if (folder / "kept").read_text() != "hello\n":
            raise RuntimeError(f"the fixed {language} program did not save its note")
        result[language] = {"status": ran.returncode, "note": (folder / "note").read_text() if (folder / "note").exists() else None}
        loops = {"200 files": many}
        if language == "slop":
            scoped = many.read_text().replace(note, f"    scratch {{\n  {note}    }}\n")
            loops["200 files, a scratch block for each"] = variant(many, scoped)
        for title, file in loops.items():
            (folder / file.stem).mkdir()
            line = ["prlimit", "--nofile=64", *command(program(file), f"{folder / file.stem}/")]
            ran = subprocess.run(line, capture_output=True, text=True)
            result[language][title] = {"prints": (ran.stdout + ran.stderr).strip(), "status": ran.returncode,
                                       "files": len(list((folder / file.stem).iterdir()))}
    # Slop accepts the write after the close. It fails when the program runs.
    late = program(FOLDER / "mistakes/after_close/first.slop")
    result["slop"]["status_after_close"] = subprocess.run([*late, WORK / "late"]).returncode
    return result


def mistakes():
    with ThreadPoolExecutor(JOBS) as pool:
        files = pool.submit(lost_files)
        rows = dict(zip(MISTAKES, pool.map(mistake, MISTAKES)))
        others = pool.map(lambda pair: judge(FOLDER / "mistakes" / pair[0], *pair[1]), VARIANTS.items())
        return {**rows, "variants": dict(zip(VARIANTS, others)), "lost files with 64 descriptors": files.result()}


# Distance

FEW = "build(Nat.min(n, 3n), 7, [])"
LENGTH = "Nat.show(List.length(&2, U32, {}))"
# A file, one of its loops and the items that the loop goes through in 1000 rounds. Then one more line for main per test.
# The loop never uses what that line uses. Everything else in the file stays the same too.
LOOPS = {
    "add up lists": ("lists", "rounds", 10**6, {
        "nothing else": "",
        "read a short list once": f"IO.print({LENGTH.format(FEW)})",
        "read it twice with List.length": f"IO.print(Nat.show(measured({FEW})))",
        "read it twice with the loop's own sum": f"IO.print(Nat.show(summed({FEW})))",
        "append it to itself": f"IO.print(Nat.show(doubled({FEW})))",
        "append a list of another type to itself": "IO.print(Nat.show(doubled_nats(List.replicate(Nat, Nat.min(n, 3n), 7n))))",
        "append it in a branch that never runs": f"IO.print(Nat.show(never(n, {FEW})))",
        "read a list from an array": "IO.print(Nat.show(second(Array.get(+List<U32>, Array.new(+List<U32>, 1n, []), 0))))",
        "copy it and append the copy": f"IO.print(Nat.show(joined(copied({FEW}))))",
        "use a constant list": f"IO.print({LENGTH.format('[1, 2, 3]')})",
    }),
    "add up lists and take their lengths": ("lists", "scores", 10**6, {
        "nothing else": "",
        "read a short list once": f"IO.print({LENGTH.format(FEW)})",
        "read a list from List.replicate once": f"IO.print({LENGTH.format('List.replicate(U32, Nat.min(n, 3n), 7)')})",
        "read it twice with List.length": f"IO.print(Nat.show(measured({FEW})))",
    }),
    "fold trees": ("trees", "rounds", 1024 * 10**3, {
        "nothing else": "",
        "fold a tree of two leaves once": "IO.print(U32.show(fold(build(Nat.min(n, 1n), 7))))",
        "fold it twice": "IO.print(U32.show(folded(build(Nat.min(n, 1n), 7))))",
        "fold it twice with a copy of the function": "IO.print(U32.show(folded_again(build(Nat.min(n, 1n), 7))))",
    }),
    "count letters": ("texts", "rounds", 10**6, {
        "nothing else": "",
        "print a name and its length as one text": "IO.print(described(Nat.show(n)))",
        "print a name, then its length": "described_in_steps(Nat.show(n))",
        "print two numbers with String.join": 'IO.print(String.join([Nat.show(n), Nat.show(n)], ", "))',
    }),
}
COUNTED = ("nothing else", "append it to itself")
UNPROVED = """
fn unrelated(n:u32)->usize = {
  let mut rows=Vec[Vec[u32]]()
  let mut row=Vec[u32]()
  row.push(n)
  rows.push(move(row))
  rows.len
}
"""


def beside(name, key):
    """Measure one loop next to one unrelated line."""
    file, start, items, lines = LOOPS[name]
    source = FOLDER / f"distance/{file}.bend"
    text = source.read_text().replace("rounds(n, 1)))\n", f"{start}(n, 1)))\n")
    source = variant(source, text + (f"    {lines[key]}\n" if lines[key] else ""))
    output, spent = per_item(program(source), items, (1000,))
    if name == "add up lists" and key in COUNTED:
        work = extra_counts(program(source, counted=True), (1000,), (0,))
        spent.update({f"{name} per item": round(work[name] / items, 2) for name in ("bytes", "counts")})
    # The program's C shows the cause. This is also the only way to see it.
    return output[0], {**spent, "counted_types": counted_types(c_code(source))}


def slop_lists():
    """Measure Slop's loop alone, then next to a function that copies another list."""
    source = FOLDER / "distance/lists.slop"
    more = variant(source, source.read_text().removesuffix("}\n") + "  let few=build(3,7)\n  print_num(doubled(few))\n}\n")
    rows = {title: per_item(program(file), 10**6, (1000,)) for title, file in (("nothing else", source), ("append it to itself", more))}
    if len({output[0] for output, _ in rows.values()}) != 1:
        raise RuntimeError("Slop's loop gave different answers")
    return {title: spent for title, (_, spent) in rows.items()}


def proofs():
    """Add one function that Slop can't prove to a proved program."""
    source, adder = FOLDER / "distance/bytes.slop", FOLDER / "distance/adder.slop"
    more = variant(source, source.read_text() + UNPROVED)
    refused = slop("build", more, "-o", WORK / "none")
    if refused.status == 0 or "--no-verify" not in refused.output:
        raise RuntimeError(f"Slop proved the unrelated function\n{refused.output}")
    must(slop("certify", adder, "--library", "total", "-o", adder.with_suffix(".proof")), "the certificate")
    listed = FOLDER / "distance/list.json"
    listed.write_text(json.dumps([{"source": "adder.slop", "entry": "total", "proof": "adder.proof"}]))
    builds = {"proved": program(source, flags=()), "the same source with --no-verify": program(source),
              "one unproved function, with --no-verify": program(more),
              "one unproved function, with a list of proofs": program(more, flags=("--no-verify", "--module-proofs", listed))}
    if "--partial" in refused.output:  # Newer versions of Slop look for the proofs themselves.
        builds["one unproved function, with --partial"] = program(more, flags=("--partial",))
    files = [WORK / "small", WORK / "large"]
    for file, size in zip(files, (1 << 20, 9 << 20)):
        # The sum of these bytes is odd, so a right answer ends with status 1.
        file.write_bytes(bytes(range(256)) * (size // 256 - 1) + bytes(range(255)) + b"\0")
    result = {"message": refused.output.replace(str(more), source.name).strip()}
    for title, built in builds.items():
        (_, few, few_cycles), (_, many, many_cycles) = (cost(built, stdin=file, status=1) for file in files)
        result[title] = {"instructions": round((many - few) / (8 << 20), 2),
                         "cycles_hint": round((many_cycles - few_cycles) / (8 << 20), 1)}
    return result


def distance():
    with ThreadPoolExecutor(JOBS) as pool:
        jobs = {name: {key: pool.submit(beside, name, key) for key in lines} for name, (*_, lines) in LOOPS.items()}
        slop_rows = pool.submit(slop_lists)
        result = {}
        for name, rows in jobs.items():
            done = {key: job.result() for key, job in rows.items()}
            if len({output for output, _ in done.values()}) != 1:
                raise RuntimeError(f"{name}: the same loop gave different answers")
            result[name] = {key: row for key, (_, row) in done.items()}
        return {**result, "add up lists in Slop": slop_rows.result()}


# Bend's own programs

# Ordinary library calls, by how to print what they return. N is a text and L is a short list.
CALLS = {
    "{}": 'N ++ ", " ++ N; String.join([N, N], ", "); String.concat([N, N]); String.repeat(N, 3n); String.trim(N); String.reverse(N); '
          "String.to_upper(N); String.quote(N); List.show(~&2, ~U32, ~U32.show, L)",
    "Bool.show({})": 'String.eq(N, "1"); String.is_lt(N, "1"); String.contains(N, "1"); String.starts_with(N, "1"); '
                     'String.ends_with(N, "1"); Pair.snd(Map<&2, U32>, Bool, Map.has(&2, U32, Map.new(&2, U32), N))',
    "Nat.show({})": "String.length(N); Maybe.default(&2, Nat, Nat.read(N), 0n); Set.size(Set.add(Set.new(), N)); "
                    "Map.size(&2, U32, Map.set(&2, U32, Map.new(&2, U32), N, 7))",
    "U32.show({})": "Maybe.default(&2, U32, U32.read(N), 0); Pair.snd(Map<&2, U32>, U32, Map.get(U32, 0, Map.new(&2, U32), N))",
    "Nat.show(List.length(&2, String, {}))": "String.split(N, ','); String.lines(N); List.replicate(String, 2n, N)",
    "Nat.show(List.length(&2, U32, {}))": "L; List.reverse(&2, U32, L); List.append(&2, U32, L, L); List.drop(&2, U32, L, 1n); "
                                          "List.filter(~U32, ~(x => (x < 9 : U32)), L); List.sort(~U32, ~(x => y => (x <= y : U32)), L)",
}
# A benchmark of Bend's at a smaller size, one of its types, a value of that type that holds e, a small value and what reads it all.
OWN = {
    "merkle": ("mrk(audit(build(14n, 0)), pverify(pgen(14n, 1337, 0), leafh(1337)))", "Mt", "Mn{1, e, *}", "Ml{*}", "audit(*)"),
    "symreg": ("run(8n, 42, 8n, 80n)", "Expr", "Add{e, *}", "Lit{*}", "esize(*)"),
    "tree-radix": ("chk_out(chk(sort(gen(16n, 0))))", "Arr", "Concat{e, *}", "Single{*}", "chk_out(chk(*))"),
    "tree-matmul": ("batch(3n, 0, 7, 7, 5n)", "Mat", "Qd{e, Lf{1}, Lf{2}, *}", "Lf{*}", "cksum(*)"),
    "tree-bitonic": ("stat_out(scan(bsort(14n, False{}, 0)))", "Tree", "Node{e, *}", "Leaf{*}", "stat_out(scan(*))"),
}
# Bend can't work out this number while it compiles.
SEVEN = "def seven(n: Nat) -> U32:\n  match n:\n    case 0n:\n      7\n    case 1n+p:\n      seven(p)\n\n"


def call(show, expression):
    """Say where one library call makes every text in the program carry counts."""
    source = FOLDER / "distance/texts.bend"
    line = show.format(re.sub(r"\bL\b", "List.replicate(U32, Nat.min(n, 3n), 7)", re.sub(r"\bN\b", "Nat.show(n)", expression)))
    text = source.read_text()
    inside = text.replace("def main()", f"def extra(+n: Nat) -> String:\n  {line}\n\ndef main()")
    places = {"in main": f"{text}    IO.print({line})\n", "at the end of a function": f"{inside}    IO.print(extra(n))\n"}
    return [place for place, code in places.items() if "SCon" in counted_types(c_code(variant(source, code)))]


def own_benchmark(name):
    """Print the result of a benchmark. Then let main read one more small value of the same type."""
    work, kind, holder, small, read = OWN[name]
    code = (path("source") / f"bench/runtime/{name}/main.bend").read_text().replace("!(", "(")
    start = f"def main() -> IO(Unit):\n  do IO<Unit>:\n    IO.print(U32.show({work}))\n"
    constant, computed = small.replace("*", "7"), small.replace("*", "seven(3n)")
    rows, answers = {}, set()
    for title, value, second in (("alone", None, None), ("a constant in one place", constant, constant),
                                 ("a value in one place", computed, computed), ("a value in two places", computed, "e")):
        source = WORK / f"own_{name.replace('-', '_')}_{len(rows)}.bend"
        extra = value and (f"{SEVEN}def keep(+e: {kind}) -> {kind}:\n  {holder.replace('*', second)}\n\n",
                           f"    IO.print(U32.show({read.replace('*', f'keep({value})')}))\n")
        source.write_text(code[:code.index("def main()")] + (extra[0] + start + extra[1] if extra else start))
        output, instructions, _ = cost(program(source))
        rows[title] = {"instructions": instructions, "counted_types": counted_types(c_code(source))}
        answers.add(output.split()[0])
    if len(answers) != 1:
        raise RuntimeError(f"{name}: the answers differ: {answers}")
    return rows


def published():
    # Every program in Bend's repository that has a main.
    sources = {folder: [file for file in (path("source") / folder).glob("*/*.bend") if re.search(r"^def main\b", file.read_text(), re.M)]
               for folder in ("bench/runtime", "demos")}
    with ThreadPoolExecutor(JOBS) as pool:
        calls = {expression: pool.submit(call, show, expression) for show, names in CALLS.items() for expression in names.split("; ")}
        types = {folder: {f"{file.parent.name}/{file.stem}": pool.submit(lambda file=file: len(counted_types(c_code(file))))
                          for file in files} for folder, files in sources.items()}
        flips = {expression: places for expression, job in calls.items() if (places := job.result())}
        result = {"library calls": {"tried": len(calls), **flips}}
        for folder, jobs in types.items():
            result[f"types counted in {folder}"] = {"folders": len({name.split("/")[0] for name in jobs}),
                                                    **{name: number for name, job in sorted(jobs.items()) if (number := job.result())}}
        return {**result, **dict(zip(OWN, pool.map(own_benchmark, OWN)))}


# Records

WIDTHS = (0, 8, 32)
STYLES = ("slop", "slop, passing only the counter", "slop, writing in place", "bend", "bend, unused fields in a list")
COPY_IN = re.compile(r"^\w+ v_(\w+) = \*slot_\1;\n", re.M)
COPY_OUT = re.compile(r"^\*slot_(\w+) = v_\1;\n", re.M)


def widened(style, extra):
    """Add fields to the record that a recursive walk carries. The walk itself stays as it is."""
    source = FOLDER / f"distance/record.{style[:4]}"
    text, names, zeros = source.read_text(), [f"x{i}" for i in range(extra)], ["0"] * extra
    if style.startswith("slop"):
        text = text.replace("{count:u32}", f"{{{','.join(['count:u32', *(f'{name}:u32' for name in names)])}}}")
        text = text.replace("State(0)", f"State({','.join(['0', *zeros])})")
        if "counter" in style:
            for old, new in (("mut s:State", "mut n:u32"), ("mut s.count", "mut n"), ("-1,mut s", "-1,mut n"),
                             ("(0)),mut s", "(0)),mut s.count")):
                text = text.replace(old, new)
        return variant(source, text)
    fields = ", ".join(f"{name}: U32" for name in names)
    if "list" in style:
        text = text.replace("type State", f"type More is Data:\n  More{{{fields}}}\n\ntype State")
        names, fields, zeros = ["more"], "more: List<&2, More>", [f"[More{{{', '.join(zeros)}}}]"]
    used = ", ".join(names)
    for old, new in (("{count: U32", fields), ("{count", used), ("{(count + 1 : U32)", used), ("State{0", ", ".join(zeros))):
        text = text.replace(old + "}", f"{old}, {new}}}" if new else old + "}")
    return variant(source, text)


def slop_c(source, change):
    """Translate a program, change its C and build that with the flags of slop build."""
    made = Path(tempfile.mkdtemp(dir=WORK))
    code = must(run([compiler_path(), "--no-verify", "--file", source]), source).output
    (made / "program.c").write_text(change(code))
    must(run(["cc", "-std=c11", "-O2", "-ftree-vectorize", "-w", "-pthread", "-I", ROOT / "bootstrap", made / "program.c", "-lm",
              "-o", made / "program"], timeout=120), "the changed C")
    return [str(made / "program")]


def by_address(code):
    """Make mut parameters write to the caller's value directly, to estimate what that would save."""
    code = COPY_IN.sub(lambda m: f"#define v_{m[1]} (*slot_{m[1]})\n", code)
    return COPY_OUT.sub(lambda m: f"#undef v_{m[1]}\n", code)


def copies_counted(code):
    """Print the bytes that go into and out of mut parameters."""
    for pattern in (COPY_IN, COPY_OUT):
        code = pattern.sub(lambda m: m[0] + f"copied += sizeof v_{m[1]};\n", code)
    code = code.replace("SL_LOCAL void sl_", "static size_t copied;\nSL_LOCAL void sl_", 1)
    return code.replace("return finish_program(0);", 'fprintf(stderr, "%zu\\n", copied); return finish_program(0);')


def width(style, extra):
    """Measure one call of the walk."""
    calls, source = 2**17 - 1, widened(style, extra)
    output, spent = per_item(slop_c(source, by_address) if "place" in style else program(source), calls, (16,))
    if output != [str(calls)]:
        raise RuntimeError(f"wrong count {output}")
    if style == "slop":
        ran = subprocess.run([*slop_c(source, copies_counted), "16"], capture_output=True, text=True, check=True)
        spent["copied_bytes"] = round(int(ran.stderr) / calls, 1)
    return spent


def records():
    with ThreadPoolExecutor(JOBS) as pool:
        jobs = {extra: {style: pool.submit(width, style, extra) for style in STYLES if extra or style in ("slop", "bend")}
                for extra in WIDTHS}
        return {f"{extra} unused fields": {style: job.result() for style, job in rows.items()} for extra, rows in jobs.items()}


# Everyday functions

EVERYDAY = {"raise": "Add a captured value to every item", "halves": "Split a list and compare both halves",
            "review": "Update a record that holds a vector", "deltas": "Read one list while building another",
            "total": "Put the sum of two cells into a third"}
# How to take the function out of a program. What stays makes the input, then adds it up or reads one item.
# The other list versions have no such twin, because a program that makes a list also has to free it.
NUMBERS_LIST, NUMBERS_ARRAY = "Program.numbers(Nat.pow(2n, d), [])", "Program.cells(n, 0, [0 : U32^d])"
DIGITS_ARRAY, ONE_ITEM = "Program.digit_cells(Nat.pow(2n, d), 0, [0 : U32^d])", "Pair.snd(Array<U32>, U32, {}[0])"
WITHOUT = {
    "raise.slop": ("raise(xs,5)", "move(xs)"),
    "raise_in_place.slop": ("  raise(mut xs,5)\n", ""),
    "raise.bend": (f"raise({NUMBERS_LIST}, 5)", NUMBERS_LIST),
    "raise_array.bend": (f"raise(n, 0, 5, {NUMBERS_ARRAY}[0])", NUMBERS_ARRAY),
    "halves.slop": ("halves(xs))", "xs[0])"),
    "halves_array.bend": (f"halves(Nat.sub(d, 1n), {DIGITS_ARRAY})", ONE_ITEM.format(DIGITS_ARRAY)),
    "review.slop": ("  let seen=review(xs,2147483648)\n  print_num(seen.total)\n  print_num(sum(seen.big))", "  print_num(xs[0])"),
    "review_array.bend": (f"show(review(n, 0, 2147483648, Seen{{0, 0, [0 : U32^d]}}, {NUMBERS_ARRAY}[0]))",
                          f"U32.show({ONE_ITEM.format(NUMBERS_ARRAY)})"),
    "deltas.slop": ("deltas(xs)", "move(xs)"),
    "deltas.bend": (f"deltas({NUMBERS_LIST}, 0)", NUMBERS_LIST),
    "deltas_array.bend": (f"deltas(d, {NUMBERS_ARRAY})", NUMBERS_ARRAY),
}


def language_only(file):
    """Return the functions without imports and without the program that calls them."""
    source, _ = re.split(r"^(?://|#) Program$", file.read_text(), flags=re.M)
    return "".join(line for line in source.splitlines(True) if not line.startswith(("use ", "import "))).strip("\n") + "\n"


def everyday_one(file):
    built = program(file)
    # A long run has 65,536 items and a short one has one.
    output, spent = per_item(built, 2**16 - 1, (16,))
    if file.name in WITHOUT:
        old, new = WITHOUT[file.name]
        if (text := file.read_text()).count(old) != 1:
            raise RuntimeError(f"{file.name} has changed. It should contain {old} once")
        spent["without the function"] = per_item(program(variant(file, text.replace(old, new))), 2**16 - 1, (16,))[1]["instructions"]
    return output, {"tokens": TOKENS(language_only(file)), **spent,
                    **extra_counts(built if file.suffix == ".slop" else program(file, counted=True), (16,), (0,))}


def everyday():
    with ThreadPoolExecutor(JOBS) as pool:
        jobs = {name: {file.name: pool.submit(everyday_one, file) for file in sorted((FOLDER / "everyday").glob(f"{name}*"))}
                for name in EVERYDAY}
        result = {}
        for name, rows in jobs.items():
            done = {file: job.result() for file, job in rows.items()}
            if len({tuple(output) for output, _ in done.values()}) != 1:
                raise RuntimeError(f"{name}: the versions disagree: { {file: output for file, (output, _) in done.items()} }")
            result[name] = {"title": EVERYDAY[name], **{file: row for file, (_, row) in done.items()}}
        return result


# Copies

# Each program tries to end up with two copies of one vector without asking for a copy.
SLOP_HEAD = """type Bag = {items:Vec[u32]}

fn fresh()->Vec[u32] = {
  let mut xs=Vec[u32]()
  xs.push(1)
  move(xs)
}
fn main()->Unit = ()
"""
SLOP_ATTEMPTS = {
    "bind it to a second name": "fn f()->usize = {\n  let xs=fresh()\n  let ys=xs\n  xs.len+ys.len\n}\n",
    "assign it": "fn f()->usize = {\n  let xs=fresh()\n  let mut ys=fresh()\n  ys=xs\n  xs.len+ys.len\n}\n",
    "put it in a record": "fn f()->usize = {\n  let xs=fresh()\n  let bag=Bag(xs)\n  xs.len+bag.items.len\n}\n",
    "put it in a vector": "fn f()->usize = {\n  let xs=fresh()\n  let mut rows=Vec[Vec[u32]]()\n  rows.push(xs)\n  xs.len+rows.len\n}\n",
    "take it out of a vector": "fn f(in rows:Vec[Vec[u32]])->usize = {\n  let row=rows[0]\n  row.len\n}\n",
    "take it out of a record": "fn f(in bag:Bag)->usize = {\n  let xs=bag.items\n  xs.len\n}\n",
    "copy the record around it": "fn f(in bag:Bag)->usize = {\n  let other=bag\n  other.items.len\n}\n",
    "return a loan": "fn f(in xs:Vec[u32])->Vec[u32] = xs\n",
    "wrap a loan in a result": "fn f(in xs:Vec[u32])->Result[Vec[u32],u32] = Ok(xs)\n",
    "pass it by value": "fn f(xs:Vec[u32])->usize = xs.len\n",
    "capture it": "type Get = fn(usize)->u32 !{}\nfn first(g:Get)->u32 = g(0)\n"
                  "fn f()->u32 = {\n  let xs=fresh()\n  first(|i| xs[i])\n}\n",
}
BEND_ATTEMPTS = {
    "mark it as reusable": "def f(+a: Array<U32>) -> Array<U32> & Array<U32>:\n  (a, a)\n",
    "use it twice": "def f(a: Array<U32>) -> Array<U32> & Array<U32>:\n  (a, a)\n",
    "bind it to a second name": "def f(a: Array<U32>) -> Array<U32> & Array<U32>:\n  b = a\n  (a, b)\n",
    "put it in a list twice": "def f(a: Array<U32>) -> List<&1, Array<U32>>:\n  [a, a]\n",
    "store it in reusable data": "type Bag is Data:\n  Bag{items: Array<U32>}\n",
    "copy the record around it": "type Bag is Type:\n  Bag{items: Array<U32>}\n\ndef f(+b: Bag) -> Bag & Bag:\n  (b, b)\n",
    "repeat it in a list": "def f(a: Array<U32>) -> List<&2, Array<U32>>:\n  List.replicate(Array<U32>, 2n, a)\n",
    "fill an array with it": "def f(a: Array<U32>) -> Array<Array<U32>>:\n  Array.new(Array<U32>, 1n, a)\n",
    "clone the array around it": "def f(a: Array<Array<U32>>) -> Array<Array<U32>> & Array<Array<U32>>:\n  Array.clone(Array<U32>, a)\n",
    "read it from an array": "def f(a: Array<Array<U32>>) -> Array<Array<U32>> & Array<U32>:\n  Array.get(Array<U32>, a, 0)\n",
    "capture it": "def f(a: Array<U32>) -> (U32 -> Array<U32>) & Array<U32>:\n  (i => a, a)\n",
}
OWNERSHIP = ("owner", "scoped storage", "unsupported parameter", "capture", "consumed more than once", "observed : Type")


def refused(language, code):
    """Check that the compiler refuses one attempt because of ownership, and not because of a typo."""
    file = WORK / f"attempt_{next(NUMBERS)}.{language}"
    file.write_text(SLOP_HEAD + code if language == "slop" else "import Base\n\n" + code)
    ran = slop("check", "--no-verify", file) if language == "slop" else bend(file, "--check-only")
    if ran.status != 1 or not any(reason in ran.output for reason in OWNERSHIP):
        raise RuntimeError(f"not refused for ownership:\n{code}\n{ran.output}")
    return True


def array_sum(file):
    """Add up arrays of three sizes. Count allocations and the bytes that move between arrays."""
    built = program(FOLDER / "copies" / file)
    counted = built if file.endswith(".slop") else program(FOLDER / "copies" / file, counted=True)
    rows = {}
    for depth in (10, 14, 18):
        output, spent = per_item(built, 2**depth, (depth,))
        if output != [str(3 * 2**depth)]:
            raise RuntimeError(f"{file} at depth {depth}: {output}")
        rows[f"2^{depth} items"] = {**spent, **extra_counts(counted, (depth,), (0,))}
    return rows


def kept_memory(file, items, longer=False):
    """Return the memory that a run still holds per item, from the difference of two long runs."""
    source = FOLDER / "copies" / file
    if longer:
        source = variant(source, source.read_text().replace('"row "', f'"{"." * 1000}"'))
    built = program(source)
    return round((told(built, 2 * items, memory=True) - told(built, items, memory=True)) / items)


def copies():
    attempts = {"slop": SLOP_ATTEMPTS, "bend": BEND_ATTEMPTS}
    with ThreadPoolExecutor(JOBS) as pool:
        tried = {language: [pool.submit(refused, language, code) for code in codes.values()] for language, codes in attempts.items()}
        sums = {file: pool.submit(array_sum, file) for file in ("by_match.bend", "by_index.bend", "by_halves.slop", "by_index.slop")}
        memory = {title: pool.submit(kept_memory, *run) for title, *run in (
            ("texts.slop", "texts.slop", 10**6), ("texts.slop, texts of 1 KB", "texts.slop", 50_000, True),
            ("texts_scratch.slop", "texts_scratch.slop", 10**6), ("texts.bend", "texts.bend", 10**6),
            ("snapshot.slop", "snapshot.slop", 2000), ("view.slop", "view.slop", 10**6))}
        reads = {file: pool.submit(lambda file=file: per_item(program(FOLDER / "copies" / file), 1000, (2000,), (1000,)))
                 for file in ("snapshot.slop", "view.slop", "copy.slop", "clone.bend")}
        reads = {file: job.result() for file, job in reads.items()}
        if reads["copy.slop"][0] != reads["clone.bend"][0]:
            raise RuntimeError("the copies differ")
        return {"refused attempts": {language: f"{sum(job.result() for job in jobs)} of {len(jobs)}" for language, jobs in tried.items()},
                # A write through one handle, read through both.
                "shared handles": {language: answer(FOLDER / f"copies/shared.{language}") for language in attempts},
                "add up an array": {file: job.result() for file, job in sums.items()},
                "bytes still held per item": {title: job.result() for title, job in memory.items()},
                "read a 64 KiB buffer": {file: reads[file][1] for file in ("snapshot.slop", "view.slop")},
                "copy 1024 numbers on purpose": {file: reads[file][1] for file in ("copy.slop", "clone.bend")}}


# Report

PARTS = {"mistakes": mistakes, "distance": distance, "proofs": proofs, "published": published, "records": records,
         "everyday": everyday, "copies": copies}


def setup():
    """Name the computer and the tools behind the numbers."""
    processor = re.search(r"^model name\s*: (.*)", Path("/proc/cpuinfo").read_text(), re.M)
    tools = {name: run([name, "--version"]).output.splitlines()[0] for name in ("cc", "clang")}
    return {"processor": processor[1] if processor else platform.machine(), **tools, "bend": VERSION,
            "slop": slop_commit()}


def changes(old, new, name):
    """Name every difference between two results. Numbers may move by 2%. Cycles are only a hint."""
    if isinstance(old, dict) and isinstance(new, dict) and old.keys() == new.keys():
        return [line for key in old if key != "cycles_hint" for line in changes(old[key], new[key], f"{name}, {key}")]
    if all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in (old, new)):
        return [] if abs(old - new) <= max(0.02 * abs(old), 0.05) else [f"{name}: {old} before, {new} now"]
    return [] if old == new else [f"{name}: {old} before, {new} now"]


def show(name, data, depth=0):
    """Print one line per group of results. The texts of messages are only in the saved file."""
    plain = ", ".join(f"{key} {value}" for key, value in data.items() if key != "text" and not isinstance(value, dict))
    print(f"{'  ' * depth}{name:{70 - 2 * depth}} {plain}".rstrip())
    for key, value in data.items():
        if isinstance(value, dict):
            show(key, value, depth + 1)


def main():
    global WORK, FOLDER
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", metavar="PART", help=f"any of {', '.join(PARTS)}")
    parser.add_argument("--save", action="store_true", help="replace the saved results. Without this, compare with them")
    options = parser.parse_args()
    if unknown := {*options.parts} - {*PARTS}:
        parser.error(f"there is no part named {min(unknown)}. Choose from {', '.join(PARTS)}")
    parts = options.parts or list(PARTS)
    if parts != ["proofs"]:
        require("bend", *(["source"] if "published" in parts else []))
    found = []
    with tempfile.TemporaryDirectory() as folder:
        WORK = Path(folder)
        FOLDER = shutil.copytree(HERE / "ownership", WORK / "programs")
        for text in FOLDER.rglob("*.slop.txt"):  # A test in tools wants every .slop file to parse.
            text.rename(text.with_suffix(""))
        (WORK / "allocations.c").write_text(SLOP_COUNTERS)
        must(run(["cc", "-O2", "-shared", "-fPIC", WORK / "allocations.c", "-o", shim()]), "the allocation counter")
        for part in parts:
            data = json.loads(json.dumps(PARTS[part]()))
            show(part, data)
            try:
                known = saved("ownership")
            except FileNotFoundError:
                known = {}
            if options.save:
                known.update({part: data, "setup": setup()})
                save("ownership", {name: known[name] for name in ("setup", *PARTS) if name in known})
            else:
                found += changes(known.get(part), data, part)
    if found:
        print("\nDifferences from the saved results:", *found, sep="\n  ")
        if known.get("setup") != setup():
            print(f"They were made with {known.get('setup')}. This is {setup()}.")
    return 1 if found else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Missing, Unavailable) as error:
        sys.exit(str(error))
