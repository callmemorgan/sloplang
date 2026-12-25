import Base
import ./csv_total.bend as Csv
import ./stdin.bend as Stdin

# The same scan over an array with four bytes in each number.
def next(last: Bool, a: Array<U32>, i: U32, w: U32) -> Array<U32> & U32:
  match last:
    case True{}:
      a[i]
    case False{}:
      (a, U32.shrn(w, 8n))

# r is the array beside the rest of a number. Byte i is the lowest one in it.
def total(n: Nat, +i: U32, r: Array<U32> & U32, +column: U32, s: Csv.Scan) -> Array<U32> & Csv.Scan:
  match n r s:
    case 0n Tuple{a, _} s:
      (a, s)
    case _ Tuple{a, _} Csv.Stop{bad}:
      (a, Csv.Stop{bad})
    case 1n+p Tuple{a, +w} s:
      +j = (i + 1 : U32)
      total(p, j, next(U32.is_zero(U32.and(j, 3)), a, U32.shrn(j, 2n), w), column, Csv.step(s, column, U32.and(w, 255)))

# Program
def Read() -> Type:
  (Array<U32> & Result<&1, &1, U32 & String, U32>) & Csv.Scan

def read(r: Array<U32> & Csv.Scan) -> IO(Read()):
  (a, s) = r
  do IO<Read()>:
    got : Array<U32> & Result<&1, &1, U32 & String, U32> <- Stdin.fill(a)
    return (got, s)

# One array holds a chunk after the other.
def feed(fuel: Nat, +column: U32, got: Read()) -> IO(Unit):
  match fuel got:
    case _ Tuple{_, Csv.Stop{bad}}:
      Csv.answer(Fail{bad})
    case _ Tuple{Tuple{_, Done{0}}, s}:
      Csv.answer(Csv.finish(s, column))
    case 1n+p Tuple{Tuple{a, Done{size}}, s}:
      do IO<Unit>:
        next : Read() <- read(total(U32.to_nat(size), 0, a[0], column, s))
        feed(p, column, next)
    case _ _:
      IO.die(Unit, 2, "input error")

def body(n: Nat, i: U32, r: Array<U32> & U32, column: Maybe<&2, U32>) -> IO(Unit):
  match column:
    case Some{+column}:
      do IO<Unit>:
        next : Read() <- read(total(n, i, r, column, Csv.begin(column, 0, Csv.U64{0, 0})))
        feed(4294967295n, column, next)
    case None{}:
      IO.die(Unit, 2, "bad column number")

# Read the column number up to the first newline.
def head(n: Nat, +i: U32, r: Array<U32> & U32, seen: String, end: Bool) -> IO(Unit):
  match n r end:
    case 1n+p Tuple{a, +w} False{}:
      +j = (i + 1 : U32)
      +c = U32.and(w, 255)
      head(p, j, next(U32.is_zero(U32.and(j, 3)), a, U32.shrn(j, 2n), w), SCon{Chr{c}, seen}, U32.is_eq(c, 10))
    case n r _:
      body(n, i, r, U32.read(Csv.line(seen)))

def start(got: Array<U32> & Result<&1, &1, U32 & String, U32>) -> IO(Unit):
  match got:
    case Tuple{a, Done{size}}:
      head(U32.to_nat(size), 0, a[0], "", False{})
    case _:
      IO.die(Unit, 2, "input error")

def main() -> IO(Unit):
  do IO<Unit>:
    got : Array<U32> & Result<&1, &1, U32 & String, U32> <- Stdin.fill([0 : U32^14n])
    start(got)
