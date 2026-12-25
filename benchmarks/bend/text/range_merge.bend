import Base

type Interval is Data:
  Interval{lo: U32, hi: U32}

type Bad is Data:
  Reversed{row: U32}
  Unsorted{row: U32}

# lo..hi is the last merged interval and can still grow. The ones before it
# come last first. before is the lo of the last row.
type Merge is Data:
  Nothing{}
  Merge{row: U32, before: U32, lo: U32, hi: U32, merged: List<&2, Interval>}
  Stop{bad: Bad}

def join(touch: Bool, row: U32, +x: U32, y: U32, lo: U32, hi: U32, merged: List<&2, Interval>) -> Merge:
  match touch:
    case True{}:
      Merge{row, x, lo, U32.max(hi, y), merged}
    case False{}:
      Merge{row, x, x, y, Interval{lo, hi} <> merged}

def step(reversed: Bool, unsorted: Bool, +row: U32, +x: U32, y: U32, lo: U32, +hi: U32, merged: List<&2, Interval>) -> Merge:
  match reversed unsorted:
    case True{} _:
      Stop{Reversed{row}}
    case False{} True{}:
      Stop{Unsorted{row}}
    case False{} False{}:
      join((x <= hi : U32), (row + 1 : U32), x, y, lo, hi, merged)

# Join half-open intervals that touch or overlap. They must be sorted by lo.
def merge(xs: List<&2, Interval>, m: Merge) -> Merge:
  match xs m:
    case Nil{} m:
      m
    case Interval{+x, +y} <> t Nothing{}:
      merge(t, step((x > y : U32), False{}, 0, x, y, x, y, Nil{}))
    case Interval{+x, +y} <> t Merge{row, before, lo, hi, merged}:
      merge(t, step((x > y : U32), (x < before : U32), row, x, y, lo, hi, merged))
    case _ Stop{bad}:
      Stop{bad}

# Program
# lo is the first number of a row that waits for its second one.
type Scan is Data:
  Gap{lo: Maybe<&2, U32>, rows: List<&2, Interval>}
  Digits{n: U32, lo: Maybe<&2, U32>, rows: List<&2, Interval>}
  Junk{}

def digit(ok: Bool, n: Nat, lo: Maybe<&2, U32>, rows: List<&2, Interval>) -> Scan:
  match ok:
    case True{}:
      Digits{U32.from_nat(n), lo, rows}
    case False{}:
      Junk{}

def number(n: U32, lo: Maybe<&2, U32>, rows: List<&2, Interval>) -> Scan:
  match lo:
    case None{}:
      Gap{Some{n}, rows}
    case Some{lo}:
      Gap{None{}, Interval{lo, n} <> rows}

def byte(s: Scan, +c: U32, space: Bool) -> Scan:
  match s space:
    case Gap{lo, rows} True{}:
      Gap{lo, rows}
    case Digits{n, lo, rows} True{}:
      number(n, lo, rows)
    case Gap{lo, rows} False{}:
      +d = (c - 48 : U32)
      digit((d < 10 : U32), U32.to_nat(d), lo, rows)
    case Digits{n, lo, rows} False{}:
      +d = (c - 48 : U32)
      +m = (U32.to_nat(n) * 10n + U32.to_nat(d) : Nat)
      digit((d < 10 : U32) && (m < 1n+4294967295n : Nat), m, lo, rows)
    case Junk{} _:
      Junk{}

# The rows come last first.
def read(src: List<&2, U32>, s: Scan) -> Scan:
  match src s:
    case Nil{} s:
      s
    case _ Junk{}:
      Junk{}
    case +c <> t s:
      read(t, byte(s, c, (c <= 32 : U32)))

def digits(fuel: Nat, +n: U32, more: Bool, text: String) -> String:
  match fuel more:
    case 1n+p True{}:
      +q = (n / 10 : U32)
      digits(p, q, U32.is_ne(q, 0), SCon{Chr{(48 + n % 10 : U32)}, text})
    case _ _:
      text

# Put each line in front of the ones after it.
def lines(merged: List<&2, Interval>, text: String) -> String:
  match merged:
    case Nil{}:
      text
    case Interval{lo, hi} <> t:
      lines(t, digits(10n, lo, True{}, SCon{' ', digits(10n, hi, True{}, SCon{'\n', text})}))

def fail(reason: String, row: U32) -> IO(Unit):
  do IO<Unit>:
    IO.print(reason ++ " at row " ++ U32.show(row))
    IO.exit(1)

def answer(m: Merge) -> IO(Unit):
  match m:
    case Nothing{}:
      IO.pure(Unit, Unit{})
    case Merge{row, before, lo, hi, merged}:
      IO.write(lines(Interval{lo, hi} <> merged, ""))
    case Stop{Reversed{row}}:
      fail("reversed", row)
    case Stop{Unsorted{row}}:
      fail("unsorted", row)

def finish(s: Scan) -> IO(Unit):
  match s:
    case Gap{lo, rows}:
      answer(merge(List.reverse(&2, Interval, rows), Nothing{}))
    case Digits{n, None{}, rows}:
      answer(merge(List.reverse(&2, Interval, rows), Nothing{}))
    case Digits{n, Some{lo}, rows}:
      answer(merge(List.reverse(&2, Interval, Interval{lo, n} <> rows), Nothing{}))
    case Junk{}:
      IO.die(Unit, 2, "bad number")

def Read() -> Type:
  File & Result<&1, &1, U32 & String, List<&2, U32>>

# Each chunk's list is freed before the next one comes.
def feed(fuel: Nat, s: Scan, got: Read()) -> IO(Unit):
  match fuel s got:
    case _ s Tuple{file, Done{Nil{}}}:
      finish(s)
    case 1n+p s Tuple{file, Done{src}}:
      do IO<Unit>:
        next : Read() <- File.read_bytes(file, 8192)
        feed(p, read(src, s), next)
    case _ _ _:
      IO.die(Unit, 2, "input error")

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    got : Read() <- File.read_bytes(file, 8192)
    feed(4294967295n, Gap{None{}, Nil{}}, got)
