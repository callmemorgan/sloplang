import Base
import ./range_merge.bend as Range

# The shortest version: lines and words come from Base. Its split calls itself
# for every byte, so this holds the whole input and a stack beside it.

# Program
def pair(words: List<&2, String>) -> Maybe<&2, Range.Interval>:
  match words:
    case lo <> hi <> Nil{}:
      do Maybe<&2, Range.Interval>:
        lo : U32 <- U32.read(lo)
        hi : U32 <- U32.read(hi)
        Some{Range.Interval{lo, hi}}
    case _:
      None{}

def rows(lines: List<&2, String>) -> Maybe<&2, List<&2, Range.Interval>>:
  match lines:
    case Nil{}:
      Some{Nil{}}
    case "" <> t:
      rows(t)
    case line <> t:
      do Maybe<&2, List<&2, Range.Interval>>:
        x : Range.Interval <- pair(String.split(line, ' '))
        xs : List<&2, Range.Interval> <- rows(t)
        Some{x <> xs}

def show(merged: List<&2, Range.Interval>, text: String) -> String:
  match merged:
    case Nil{}:
      text
    case Range.Interval{lo, hi} <> t:
      show(t, U32.show(lo) ++ " " ++ U32.show(hi) ++ "\n" ++ text)

def found(xs: Maybe<&2, List<&2, Range.Interval>>) -> IO(List<&2, Range.Interval>):
  match xs:
    case Some{xs}:
      IO.pure(List<&2, Range.Interval>, xs)
    case None{}:
      IO.die(List<&2, Range.Interval>, 2, "bad number")

def fail(reason: String, row: U32) -> IO(Unit):
  do IO<Unit>:
    IO.print(reason ++ " at row " ++ U32.show(row))
    IO.exit(1)

def answer(m: Range.Merge) -> IO(Unit):
  match m:
    case Range.Nothing{}:
      IO.pure(Unit, Unit{})
    case Range.Merge{row, before, lo, hi, merged}:
      IO.write(show(Range.Interval{lo, hi} <> merged, ""))
    case Range.Stop{Range.Reversed{row}}:
      fail("reversed", row)
    case Range.Stop{Range.Unsorted{row}}:
      fail("unsorted", row)

def run(got: File & Result<&1, &1, U32 & String, String>) -> IO(Unit):
  (file, r) = got
  do IO<Unit>:
    text : String <- IO.pass(String, r)
    xs : List<&2, Range.Interval> <- found(rows(String.lines(text)))
    answer(Range.merge(xs, Range.Nothing{}))

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    got : File & Result<&1, &1, U32 & String, String> <- File.read(file, 4294967295)
    run(got)
