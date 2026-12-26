"""Is each gap from design/bend-lessons.md still open in this checkout?

Every proposal has one small probe. A probe needs a built compiler and Z3 but
not Bend. It answers "open" or "closed" with a line from the tool's own output.
Output that a probe doesn't know is an error, so a new message can't pass for
an answer. The status is 0 if every probe has an answer.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sys
import tempfile
import textwrap

from benchmarks import instructions
from benchmarks.bend.gates import repository
from benchmarks.bend.toolchain import ROOT, Ran, run, slop


VERIFIED = "verified source"
ONE = "fn main()->usize\n  ensures out==0\n= 0\n"
SUM = """fn sum(in xs:[u32],n:usize)->u64 !{}
  requires n<=xs.len && n<=1000
  decreases n
= if n==0 then 0 else sum(xs,n-1)+u64(xs[n-1])

pub fn total(in xs:[u32])->u64 !{}
  requires xs.len<=1000
  ensures out==sum(xs,xs.len)
= {
  let mut all:u64=0
  for i in 0..xs.len
    invariant all==sum(xs,i) { all=all+u64(xs[i]) }
  all
}
"""
BANK = """fn limit()->u32 !{}
  ensures out==500
= 500

pub fn payout(n:u32)->u32 !{}
  ensures out<=limit()
= if n<=limit() then n else limit()
"""
FIND = """pub fn find(in xs:[u32],x:u32)->usize !{}
  ensures out<=xs.len && (out==xs.len || xs[out]==x) && all(0,out,|i| xs[i]!=x)
= {
  for i in 0..xs.len
    invariant all(0,i,|j| xs[j]!=x) {
    if xs[i]==x { return i }
  }
  xs.len
}
"""
STREAK = """pub fn streak(in days:[u32])->usize !{}
  ensures !all(0,days.len-out+1,|s| !all(s,s+out,|i| days[i]!=0))
  ensures all(0,days.len-out,|s| !all(s,s+out+1,|i| days[i]!=0))
= {
  let mut best=0
  let mut at=0
  let mut run=0
  for i in 0..days.len
    invariant run<=i && all(i-run,i,|k| days[k]!=0)
    invariant run==i || days[i-run-1]==0
    invariant run<=best
    invariant at+best<=i && all(at,at+best,|k| days[k]!=0)
    invariant all(0,i-best,|s| !all(s,s+best+1,|k| days[k]!=0)) {
    if days[i]!=0 {
      run=run+1
      if run>best {
        best=run
        at=i+1-run
      }
    } else { run=0 }
  }
  best
}
"""
DEEP = """fn deep(n:usize)->usize = if n==0 then 0 else 1+deep(n-1)

fn main()->Unit = print_num(deep(100000))
"""
# Prints where each line starts. A line that starts with "f" stops the program.
LINES = """fn visit(unused:usize,part:Bytes,base:usize)->usize = {
  let mut at=0
  while at<part.len decreases part.len -| at {
    if part[at]==102 { return usize(part[part.len]) }
    print_num(base+at)
    at=find_byte(part,at,10)+1
  }
  0
}

fn main(in src:[u8])->usize
= if arg(0)=="loop" then visit(0,src,0) else sum_chunks(src,10,parse_num(arg(0)),0,visit)
"""
COLORS = """pub type Color = Red | Green | Blue
pub type Maybe = Nothing | Just(Color)

"""
PICK = COLORS + """pub fn pick()->Maybe !{}
  ensures match out { Just(Red) => true, Nothing => false }
= Just(Green)
"""
BITS = """pub fn both(a b:u64)->u64 !{}
  ensures out==b & a
= a & b
"""
SORT = """pub fn sort(mut xs:Vec[u32])->Unit !{state}
  ensures xs.len==old(xs.len)
= ()
"""


class Unexpected(RuntimeError):
    """The tool printed something that this probe doesn't know."""

    def __init__(self, *seen):
        super().__init__("\n".join(f"{done.output.strip()}\nstatus {done.status}" for done in seen))


def ask(work, *arguments):
    """Run one Slop command. Its output then names files without the temporary folder."""
    done = slop(*arguments, timeout=120)
    return Ran(done.status, done.output.replace(f"{work}/", ""))


def check(work, name, source, *options):
    """Check a file without a main function. Slop wants to know one of its public functions."""
    file = work / f"{name}.slop"
    file.write_text(source)
    return ask(work, "check", "--library", re.search(r"pub fn (\w+)", source)[1], *options, file)


def build(work, name, source):
    file = work / f"{name}.slop"
    file.write_text(source)
    done = ask(work, "build", "--no-verify", file, "-o", work / name)
    if done.status:
        raise Unexpected(done)
    return work / name


def says(done, text, status=1):
    """Return the first line with this text if the command ended with this status."""
    rows = [row.strip() for row in done.output.splitlines() if text in row]
    return rows[0] if rows and done.status == status else ""


def answer(seen, gap, fixed):
    """Only one of the two lines can be there. The first shows the gap and the second shows that it's gone."""
    if bool(gap) == bool(fixed):
        raise Unexpected(*seen)
    return bool(gap), gap or fixed


def recursive_contract(work):
    done = check(work, "sum", SUM)
    return answer([done], says(done, "a proof call would be circular"), says(done, VERIFIED, 0))


def changes(work, name, old, new, *options):
    """Commit the first text of a file, change it to the second one and ask what changed."""
    folders = [work / name / part for part in ("old", "new", "repo")]
    for folder, source in zip(folders, (old, new)):
        folder.mkdir(parents=True)
        (folder / f"{name}.slop").write_text(source)
    repository(*folders)
    return slop("changes", *options, cwd=folders[-1], timeout=120)


def sharper_promise(work):
    """The first edit promises more and the second one less. Only the second should be refused."""
    sharper, weaker = (changes(work, name, BANK, BANK.replace("out<=limit()", clause), "HEAD", "--strict") for name, clause in (
        ("sharper", "out<=limit() && (n>limit() ==> out==limit())"), ("weaker", "out<=limit()+limit()")))
    known = says(weaker, "payout has another clause")
    refused = says(sharper, "payout has another clause")
    return answer([sharper, weaker], known and refused and f"{refused.removeprefix('! ')}. That is a stronger promise", known and says(sharper, "no regressions", 0))


def doubted_input(work):
    """The answer is one too far, so every input that the check can show is a real failure."""
    done = check(work, "find", FIND.replace("return i ", "return i+1 "))
    call = re.search(r"(?m)^find\((.*)\)$", done.output)
    if not call:
        raise Unexpected(done)
    real = ask(work, "fuzz", work / "find.slop", "find", "--input", "{" + re.sub(r"(\w+)=", r'"\1":', call[1]) + "}")
    broken, doubt = says(real, "this ensures clause is false"), says(done, "An actual run might never reach it")
    return answer([done, real], broken and doubt and f"{call[0]}: {doubt} With fuzz: {broken}",
                  broken and not doubt and says(done, "The program breaks its promise on this input."))


def guide(work):
    done = ask(work, "guide")
    return answer([done], says(done, "usage: slop", 2), says(done, "# ", 0))


def own_search(work):
    usual, own = (check(work, "streak", STREAK, *option) for option in ((), ("--no-z3",)))
    unsure, found = says(usual, "solver could not decide"), says(own, VERIFIED, 0)
    return answer([usual, own], unsure and found and f"{unsure}. With --no-z3: {found}", says(usual, VERIFIED, 0))


def private_helper(work):
    before = check(work, "find", FIND)
    after = check(work, "moved", FIND.replace("xs[i]==x", "same(xs[i],x)") + "\nfn same(a b:u32)->Bool !{} = a==b\n")
    good, broken = says(before, VERIFIED, 0), says(after, "an iteration may break the loop invariant")
    return answer([before, after], good and broken and f"{good}. With a helper: {broken}", good and says(after, VERIFIED, 0))


def small_check(work):
    """Check the smallest program. The first of two runs may also compile Slop's own Python files."""
    file = work / "one.slop"
    file.write_text(ONE)
    counts = []
    for _ in range(2):
        done, count, *_ = instructions.measure([ROOT / "slop", "check", file])
        if done.returncode or VERIFIED.encode() not in done.stdout:
            raise Unexpected(Ran(done.returncode, (done.stdout + done.stderr).decode()))
        counts.append(count / 1e9)
    return min(counts) > 0.7, f"The check of a program that returns 0 takes {min(counts):.1f} billion instructions"


def deep_recursion(work):
    done = run([build(work, "deep", DEEP)])
    return answer([done], says(done, "recursion limit exceeded", 2), says(done, "100000", 0))


def lost_output(work):
    program = build(work, "lines", LINES)
    text = "".join(mark + "x" * (256 * 1024 - 2) + "\n" for mark in "...f")
    loop, *workers = [run([program, jobs], stdin=text) for jobs in ("loop", "1", "2", "8")]
    error = says(loop, "index out of range", 2)
    offsets = lambda done: re.findall(r"(?m)^\d+$", done.output)
    if not error or offsets(loop) != ["0", "262144", "524288"]:
        raise Unexpected(loop)
    for jobs, worker in zip((1, 2, 8), workers):
        if says(worker, "index out of range", 2) != error:
            raise Unexpected(worker)
        if offsets(worker) != offsets(loop):
            return True, f"With {jobs} workers the offsets differ from the loop's. {error}"
    return False, f"1, 2 and 8 workers printed the same three offsets as a loop. {error}"


def constructor_name(work):
    code = COLORS + """pub fn is_red(value:Maybe)->Bool !{}
  ensures out==(match value { Just(c) => true, Nothing => false })
= match value { Just(Red) => true, Nothing => false }
"""
    examples = [check(work, "pick", PICK), check(work, "is_red", code)]
    for done in examples:
        if passed := says(done, VERIFIED, 0):
            return True, f"{passed}. Just(Red) also accepts Just(Green)"
        if not says(done, "Just(x) => match x { Red =>"):
            raise Unexpected(done)
    return False, says(examples[0], "Just(Red)")


def silent_contract(work):
    """Add a sort that does nothing and only promises the length."""
    asked, done = check(work, "asked", SORT, "--outcomes"), changes(work, "bank", BANK, BANK + "\n" + SORT)
    more, new = says(asked, "allows more than one result", 0), says(done, "sort is new", 0)
    # `slop changes` may put it in other words, so any other line about the function needs a look.
    named = says(done, "sort allows more than one result", 0) or says(done, "sort allows a second result", 0)
    silent = "sort" not in done.output.replace(new, "")
    main = work / "main.slop"
    main.write_text("use asked.{sort}\nfn main()->Unit = ()\n")
    receipt = ask(work, "receipt", "--skip", "inputs", main)
    reported = says(receipt, "sort allows more than one result", 0)
    return answer([asked, done, receipt], more and new and silent and f"{new}. With --outcomes: {more}",
                  more and reported and named)


def empty_clause(work):
    """A real promise must not hide a tautology or a condition no input meets."""
    for clause in ("out==out ensures out==n", "out==n && out==out", "(n>500 ==> out==0) && out==n"):
        source = f"pub fn payout(n:u32)->u32 !{{}} requires n<=500\n  ensures {clause}\n= n\n"
        done = check(work, "bank", source)
        if passed := says(done, VERIFIED, 0):
            return True, f"{passed}. The contract says `ensures {clause}`"
        refused = says(done, "this clause is true for every well-typed result")
        if not refused:
            raise Unexpected(done)
    return False, refused


def swapped_bits(work):
    done = check(work, "bits", BITS)
    return answer([done], says(done, "solver could not decide"), says(done, VERIFIED, 0))


def way_around(work):
    # The old --library diagnostic omitted the advice. Use a plain executable.
    file = work / "wrong.slop"
    file.write_text("fn main()->usize ensures out==0 = 1\n")
    done = ask(work, "check", file)
    broken, advice = says(done, "the result can violate the postcondition"), says(done, "--no-verify") or says(done, "--partial")
    return answer([done], broken and advice, broken if not advice else "")


def own_promises(work):
    """A reader writes down by hand what a program has to promise. This list forgot to ask for anything."""
    folder = work / "mine"
    folder.mkdir()
    wanted = folder / "bank.slop"
    wanted.write_text("pub fn payout(n:u32)->u32 !{} ensures out<=500 = 0\n")
    valid = check(work, "bank", BANK, "--expect", folder)
    if not says(valid, "Keeps your promises for 1 function", 0):
        raise Unexpected(valid)
    wanted.write_text("pub fn payout(n:u32)->u32 !{} = 0\n")
    empty = check(work, "bank", BANK, "--expect", folder)
    return answer([empty], says(empty, VERIFIED, 0), says(empty, "allows every result"))


PROBES = {"B1": recursive_contract, "B2": sharper_promise, "B3": doubted_input, "B4": guide, "B5": own_search,
          "B6": private_helper, "B7": small_check, "B8": deep_recursion, "B9": lost_output, "B10": constructor_name,
          "B11": silent_contract, "B12": empty_clause, "B13": swapped_bits, "B14": way_around, "B15": own_promises}


def probe(name):
    """Return the state of one gap and the evidence for it."""
    with tempfile.TemporaryDirectory(prefix="bend-") as work:
        try:
            gap, evidence = PROBES[name](Path(work).resolve())
        except instructions.Unavailable as error:
            return "unknown", str(error)
    return "open" if gap else "closed", evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", metavar="NAME", help="run only these probes, such as B3")
    parser.add_argument("--json", action="store_true", help="print the answers as JSON")
    options = parser.parse_args()
    names = options.names or list(PROBES)
    if unknown := [name for name in names if name not in PROBES]:
        parser.error(f"there is no probe {', '.join(unknown)}")
    with ThreadPoolExecutor(4) as pool:
        jobs = {name: pool.submit(probe, name) for name in names}
    rows = {name: job.result() for name, job in jobs.items() if not job.exception()}
    if options.json:
        print(json.dumps({name: {"state": state, "evidence": evidence} for name, (state, evidence) in rows.items()}, indent=1, ensure_ascii=False))
    else:
        for name, (state, evidence) in rows.items():
            print(f"{name:<4} {state:<8} {textwrap.shorten(evidence, 170, placeholder=' ...')}")
    for name, job in jobs.items():
        if job.exception():
            print(f"{name}: {type(job.exception()).__name__}\n{job.exception()}", file=sys.stderr)
    return int(len(rows) < len(jobs) or "unknown" in [state for state, _ in rows.values()])


if __name__ == "__main__":
    sys.exit(main())
