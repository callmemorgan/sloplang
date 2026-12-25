"""Count what the Bend answers in this folder cost next to the Slop originals.

  python3 benchmarks/bend/homework/slop/measure.py          tokens, and whether each named law exists
  python3 benchmarks/bend/homework/slop/measure.py --check  also the user instructions to check everything
  python3 benchmarks/bend/homework/slop/measure.py --run    also what a few answers cost when compiled

Comments and blank lines never count. "shared" is what a task reaches in the
modules that several answers import, so the column must not be added up.
"""

import argparse
from functools import cache
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))

from benchmarks.bend.toolchain import Missing, environment, path, require  # noqa: E402
from benchmarks.encodings import counters  # noqa: E402
from benchmarks.instructions import Unavailable, measure  # noqa: E402

SLOP = ROOT / "examples/contracts"
SHARED = ("numbers", "words", "arrays", "middle", "status")
IMPORTED = ("halves", "tree_reader", "status", "validated")
# The functions of the examples without main. The calls stand in for main in the program of all tasks.
LIBRARIES = {"differences": "differences", "http": "is_server_error", "offsets": "last_byte,page_of", "optional": "first",
             "pair_reader": "pair", "successor": "next16,next32"}
CALLS = """  let a=differences("ab","ab")
  let b=is_server_error(500)
  let c=page_of(last_byte(1))
  let mut xs=Vec[u32]()
  xs.push(7)
  let d=first(xs.view())
  let mut at=0
  let e=pair("x,x)",mut at)
  let f=next32(u32(next16(1)))
  let g=run_header("hi")
  run_parallel_count("a\\n")"""
CLAUSE = re.compile(r"\s*(requires|ensures|invariant|decreases|prove)\b")
GOES_ON = re.compile(r"(&&|\|\||==>|==|,|\+|\(|match .*\{)\s*$")
ALONE = "+RTS --threads 1 --gpu off -RTS"
# Linux counts the memory of the process that starts a program as the program's own. So a small one starts it.
PEAK = "import os, sys; print(os.wait4(os.posix_spawnp('sh', ['sh', '-c', sys.argv[1]], os.environ), 0)[2].ru_maxrss)"
count = counters()["o200k_base"]


def slop_parts(text):
    """Split a Slop file into its code and its contracts with loop facts."""
    code, contract, more = [], [], False
    for line in text.splitlines():
        if line.lstrip().startswith("//") or not line.strip():
            continue
        starts = CLAUSE.match(line)
        if not starts and not more:
            code.append(line)
            continue
        contract.append(line)
        depth = (0 if starts else depth) + sum(line.count(c) for c in "({") - sum(line.count(c) for c in ")}")
        if line.rstrip().endswith("{") and "match" not in line:  # the body of a loop
            depth -= 1
        more = depth > 0 or bool(GOES_ON.search(line.rstrip().rstrip("{") if starts else line))
    return "\n".join(code), "\n".join(contract)


@cache
def blocks(name):
    """Return a Bend file's top-level blocks: name, kind, whether it is proof text, and the text."""
    found, proof = [], False
    for line in (HERE / f"{name}.bend").read_text().splitlines():
        proof |= line == "# proof"
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " )":
            found[-1][3] += "\n" + line
        elif head := re.match(r"(law|def|type)\s+([\w.]+)", line):
            found.append([head[2], head[1], proof, line])
        else:
            found.append([line.split()[-1], "import", False, line])
    return found


def reach(task):
    """Return the blocks of the shared modules that a task needs, as (module, name) pairs."""
    seen, queue = set(), [(task, block[0]) for block in blocks(task)]
    while queue:
        module, name = item = queue.pop()
        if item in seen:
            continue
        seen.add(item)
        imports = {block[0]: re.search(r"\./(\w+)\.bend", block[3]) for block in blocks(module) if block[1] == "import"}
        text = " ".join(block[3] for block in blocks(module) if block[0] == name)
        for word in set(re.findall(r"[A-Za-z_][\w.]*", text)):
            first, _, rest = word.partition(".")
            home, wanted = (imports[first][1], rest) if imports.get(first) else (module, word)
            # A constructor belongs to the type that declares it.
            queue += [(home, b[0]) for b in blocks(home) if b[0] == wanted or b[1] == "type" and f"\n  {wanted}{{" in b[3]]
    return {item for item in seen if item[0] in SHARED}


def tokens(chosen):
    return count("\n".join(block[3] for block in chosen))


def sizes(tasks):
    print(f"{'':16}{'Slop':>6}{'':>10} |{'Bend':>6}")
    print(f"{'task':16}{'code':>6}{'contracts':>10} |{'code':>6}{'laws':>6}{'proofs':>7}{'shared':>7}")
    total = [0] * 5
    for task in tasks:
        needs = reach(task)
        own = blocks(task)
        row = [*map(count, slop_parts((SLOP / f"{task}.slop").read_text())), tokens(b for b in own if not b[2] and b[1] != "law"),
               tokens(b for b in own if b[1] == "law"), tokens(b for b in own if b[2])]
        shared = sum(tokens(b for b in blocks(m) if (m, b[0]) in needs) for m in SHARED)
        print(f"{task:16}{row[0]:6}{row[1]:10} |{row[2]:6}{row[3]:6}{row[4]:7}{shared:7}")
        total = [a + b for a, b in zip(total, row)]
    print(f"{'sum':16}{total[0]:6}{total[1]:10} |{total[2]:6}{total[3]:6}{total[4]:7}")
    print("contracts in imported Slop files:", {name: count(slop_parts((SLOP / f"{name}.slop").read_text())[1]) for name in IMPORTED})
    print("shared Bend modules, once:", {name: tokens(blocks(name)) for name in SHARED})


def used(*command):
    """Return the user instructions of a command and the processes it starts, in billions."""
    ran, instructions, *_ = measure([str(part) for part in command])
    if ran.returncode:
        sys.exit(f"{command} failed: {((ran.stdout or b'') + (ran.stderr or b''))[-600:]}")
    return instructions / 1e9


def imported(name, work):
    """Copy a Slop example for other files to import. Its main becomes an ordinary function."""
    text = re.sub(r"\nfn (next\d+)\(", r"\npub fn \1(", (SLOP / f"{name}.slop").read_text())
    text = text.replace("(in s:[u8])->usize !{io,alloc}", "(in s:[u8])->usize")  # only main may use io here
    (work / f"{name}.slop").write_text(text.replace("\nfn main(", f"\npub fn run_{name}("))


def checking(tasks):
    """Check every task by itself and then all of them as one program per language."""
    os.chdir(HERE)

    def row(slop, file):
        check, bend = (ROOT / "slop", "check"), path("bend")
        return [used(*check, *slop), used(*check, "--no-z3", *slop), used(bend, file, "--check-only"), used(bend, file, "--verdict")]

    print("\nUser instructions in billions. Both tools read their whole standard library for each file.")
    print(f"{'':16}{'slop check':>12}{'--no-z3':>9} |{'bend --check-only':>19}{'--verdict':>11}")
    line, total = "{:16}{:12.2f}{:9.2f} |{:19.2f}{:11.2f}", [0] * 4
    for task in tasks:
        library = ("--library", LIBRARIES[task].split(",")[0]) if task in LIBRARIES else ()
        found = row(["--root", SLOP, *library, SLOP / f"{task}.slop"], f"{task}.bend")
        total = [a + b for a, b in zip(total, found)]
        print(line.format(task, *found), flush=True)
    print(line.format("file by file", *total), flush=True)
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for name in {*tasks, *IMPORTED}:
            imported(name, work)
        mains = [task for task in tasks if task not in LIBRARIES]
        uses = [f"use {task}.{{run_{task}}}" for task in mains] + [f"use {task}.{{{name}}}" for task, name in LIBRARIES.items()]
        calls = [f"  let r{i}=run_{task}()" for i, task in enumerate(t for t in mains if t not in ("header", "parallel_count"))]
        body = "\n".join([*uses, 'fn main()->Unit !{io,alloc,state,parallel}\n  ensures stdout=="1\\n"\n= {', *calls, CALLS, "}\n"])
        (work / "all.slop").write_text(body)
        for file in HERE.glob("*.bend"):
            (work / file.name).write_text(file.read_text())
        (work / "all.bend").write_text("import Base\n" + "".join(f"import ./{t}.bend as T{i}\n" for i, t in enumerate(tasks)))
        os.chdir(work)
        print(line.format("one program", *row(["all.slop"], "all.bend")))
        os.chdir(HERE)


def running():
    """Compile the loops in speed.bend and speed.slop and both line counters, and count what they cost."""
    many, lines = 1_000_000, 1 << 24
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for file in (*HERE.glob("*.bend"), HERE / "speed.slop", HERE / "pair.slop"):
            (work / file.name).write_text(file.read_text())
        for name in ("lower_bound", "scale", "halves"):
            imported(name, work)
        os.chdir(work)
        for loop in ("search", "product", "step", "nest"):
            Path(f"{loop}.bend").write_text(f"import Base\nimport ./speed.bend as S\n\ndef main() -> IO(Unit):\n  S.run(~S.{loop})\n")
            used(path("bend"), f"{loop}.bend", "-o", loop)
        used(path("bend"), "parallel_count.bend", "-o", "count")
        # Z3 gives up on pair.slop when scale.slop is in the same program. Slop's own checker doesn't.
        used(ROOT / "slop", "build", "--no-z3", "speed.slop", "-o", "slop_speed")
        used(ROOT / "slop", "build", SLOP / "parallel_count.slop", "-o", "slop_count")
        Path("sevens").write_text("7" * (1 << 20))
        Path("nested").write_text("(" * many + "x" + ",x)" * (many + 1))
        Path("lines").write_text("\n" * lines)

        def cost(command, status=0, out=None):
            """Return the user instructions and the most memory in MiB, once the answer is the expected one."""
            ran, spent, *_ = measure(["sh", "-c", f"exec {command}"])
            assert ran.returncode == status and out in (None, ran.stdout.decode().strip()), (command, ran)
            starter = [sys.executable, "-ISc", PEAK, f"exec {command} >/dev/null"]
            return spent, int(subprocess.run(starter, stdin=subprocess.DEVNULL, capture_output=True).stdout) / 1024

        def show(name, bend, slop=None):
            print(f"{name:32} Bend {bend[0]:12,.1f} {bend[1]:4.0f} MiB" + (f" | Slop {slop[0]:6,.1f} {slop[1]:4.0f} MiB" if slop else ""))

        searches = (sum(k % 251 > ord("7") for k in range(2 * many)) << 20) % 251
        product = 5
        for _ in range(many):
            product = min(product * 4294967303, 2**64 - 1) % 1000003
        print("\nCompiled programs: user instructions for each round and the most memory. Bend runs on one thread.")
        print("The process that starts them needs 10 MiB, so 10 MiB can also mean less.")
        for name, loop, rounds, answer, slop in (
                ("binary search in 2^20 values", "search", 20_000, sum(k % 251 > 7 for k in range(20_000)) << 20,
                 (2 * many, "./slop_speed <sevens", searches)),
                ("capped product of 64 bits", "product", 1000, 1, (many, "./slop_speed", product % 251)),
                ("next16", "step", 100_000, 100_000 % 65536, None),
                ("nested pair", "nest", many, many + 2, (many, "./slop_speed <nested", (many + 2) % 251))):
            idle, _ = cost(f"./{loop} 0 {ALONE}")
            spent, memory = cost(f"./{loop} {rounds} {ALONE}", out=str(answer))
            bend = (spent - idle) / rounds, memory
            if slop:
                spent, memory = cost(slop[1], slop[2])
                slop = spent / slop[0], memory
            show(name, bend, slop)
        both = [cost(f"{command} <lines", out=str(lines)) for command in (f"./count {ALONE}", "./slop_count")]
        show("byte of 16 MiB of newlines", *((spent / lines, memory) for spent, memory in both))
        os.chdir(HERE)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="also check everything in both languages (minutes)")
    parser.add_argument("--run", action="store_true", help="also compile and run some answers (minutes)")
    options = parser.parse_args()
    rows = json.loads((HERE.parent / "slop.json").read_text())
    tasks = [row["name"] for row in rows]
    sizes(tasks)
    named = {law for row in rows for promise in row["promises"] for law in promise["laws"]}
    laws = {f"{name}.{block[0]}" for name in (*tasks, "arrays", "echo", "status") for block in blocks(name) if block[1] == "law"}
    print(len(named), "laws are named by a promise. Missing:", *sorted(named - laws) or ["none"])
    print("Laws without a promise:", *sorted(laws - named) or ["none"])
    if named - laws:
        sys.exit(1)
    if options.check or options.run:
        require("bend", "kernel")
        os.environ.update(environment())
    if options.check:
        checking(tasks)
    if options.run:
        running()


if __name__ == "__main__":
    try:
        main()
    except (Missing, Unavailable) as error:
        sys.exit(str(error))
