import Base
import ./range_merge.bend as Range

# The merge without any text. Row i depends on i alone, so the last one is
# made first. The answer is a checksum.
def rows(n: Nat, +i: U32, xs: List<&2, Range.Interval>) -> List<&2, Range.Interval>:
  match n:
    case 0n:
      xs
    case 1n+p:
      +h = (i * 2654435761 : U32)
      +lo = (i * 50 + U32.shrn(h, 16n) % 50 : U32)
      rows(p, (i - 1 : U32), Range.Interval{lo, (lo + U32.shrn(h, 8n) % 80 : U32)} <> xs)

def sum(xs: List<&2, Range.Interval>, s: U32) -> U32:
  match xs:
    case Nil{}:
      s
    case Range.Interval{lo, hi} <> t:
      sum(t, (s + lo + hi * 3 : U32))

def merged(m: Range.Merge) -> U32:
  match m:
    case Range.Merge{row, before, lo, hi, xs}:
      sum(xs, (lo + hi * 3 : U32))
    case _:
      0

# Program
def work(+n: U32, skip: Bool) -> U32:
  match skip:
    case True{}:
      sum(rows(U32.to_nat(n), (n - 1 : U32), Nil{}), 0)
    case False{}:
      merged(Range.merge(rows(U32.to_nat(n), (n - 1 : U32), Nil{}), Range.Nothing{}))

# The first argument is the number of rows. A second one leaves out the merge.
def run(args: List<String>) -> IO(Unit):
  match args:
    case _ <> n <> more:
      IO.print(U32.show(work(Maybe.default(&2, U32, U32.read(n), 0), Bool.not(List.is_empty(&1, String, more)))))
    case _:
      IO.die(Unit, 2, "how many rows?")

def main() -> IO(Unit):
  do IO<Unit>:
    args : List<String> <- IO.args()
    run(args)
