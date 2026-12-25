import Base

type Bad is Data:
  MissingColumn{}
  BadNumber{}
  TooBig{}
  OpenQuote{}

type State is Data:
  Start{}
  Plain{}
  Quoted{}
  Closed{}

type Role is Data:
  Comma{}
  Newline{}
  Quote{}
  Byte{}
  Junk{}

# Bend has no 64-bit integers. This is hi * 2^32 + lo.
type U64 is Data:
  U64{hi: U32, lo: U32}

# Where in its row a byte is: at the start, before the column with left more
# commas to go, past the column (left is 0) or inside it.
type Place is Data:
  Fresh{}
  Skip{left: U32}
  Take{n: Maybe<&2, U64>}

type Scan is Data:
  Go{state: State, place: Place, row: U32, sum: U64}
  Stop{bad: Bad, row: U32}

def next(state: State, c: U32) -> State & Role:
  match state c:
    case Quoted{} 34:
      (Closed{}, Quote{})
    case Quoted{} _:
      (Quoted{}, Byte{})
    case _ 44:
      (Start{}, Comma{})
    case _ 10:
      (Start{}, Newline{})
    case Start{} 34:
      (Quoted{}, Quote{})
    case Closed{} 34:
      (Quoted{}, Junk{})
    case Closed{} _:
      (Plain{}, Junk{})
    case _ _:
      (Plain{}, Byte{})

def word() -> Nat:
  1n+4294967295n

def fits(ok: Bool, hi: Nat, lo: Nat) -> Maybe<&2, U64>:
  match ok:
    case True{}:
      Some{U64{U32.from_nat(hi), U32.from_nat(lo)}}
    case False{}:
      None{}

# Append one decimal digit.
def extend(n: U64, digit: U32) -> Maybe<&2, U64>:
  U64{hi, lo} = n
  +low = (U32.to_nat(lo) * 10n + U32.to_nat(digit) : Nat)
  +high = (U32.to_nat(hi) * 10n + low / word() : Nat)
  fits((high < word() : Nat), high, low)

def add(sum: U64, n: U64) -> Maybe<&2, U64>:
  match sum n:
    case U64{ahi, alo} U64{bhi, blo}:
      +low = (U32.to_nat(alo) + U32.to_nat(blo) : Nat)
      +high = (U32.to_nat(ahi) + U32.to_nat(bhi) + low / word() : Nat)
      fits((high < word() : Nat), high, low)

def grow(m: Maybe<&2, U64>, state: State, row: U32, sum: U64) -> Scan:
  match m:
    case Some{n}:
      Go{state, Take{Some{n}}, row, sum}
    case None{}:
      Stop{TooBig{}, row}

def digit(ok: Bool, n: Maybe<&2, U64>, d: U32, state: State, row: U32, sum: U64) -> Scan:
  match ok n:
    case False{} _:
      Stop{BadNumber{}, row}
    case True{} None{}:
      Go{state, Take{Some{U64{0, d}}}, row, sum}
    case True{} Some{n}:
      grow(extend(n, d), state, row, sum)

def close(m: Maybe<&2, U64>, place: Place, row: U32, up: U32) -> Scan:
  match m:
    case Some{sum}:
      Go{Start{}, place, (row + up : U32), sum}
    case None{}:
      Stop{TooBig{}, row}

# Add the number from a finished field.
def field(n: Maybe<&2, U64>, place: Place, row: U32, up: U32, sum: U64) -> Scan:
  match n:
    case None{}:
      Stop{BadNumber{}, row}
    case Some{n}:
      close(add(sum, n), place, row, up)

def act(e: State & Role, place: Place, row: U32, sum: U64, c: U32) -> Scan:
  match e place:
    case Tuple{state, Byte{}} Take{n}:
      +d = (c - 48 : U32)
      digit((d < 10 : U32), n, d, state, row, sum)
    case Tuple{state, Junk{}} Take{n}:
      Stop{BadNumber{}, row}
    case Tuple{state, Comma{}} Take{n}:
      field(n, Skip{0}, row, 0, sum)
    case Tuple{state, Newline{}} Take{n}:
      field(n, Fresh{}, row, 1, sum)
    case Tuple{state, Comma{}} Skip{1}:
      Go{state, Take{None{}}, row, sum}
    case Tuple{state, Comma{}} Skip{left}:
      Go{state, Skip{U32.sub(U32.max(left, 1), 1)}, row, sum}
    case Tuple{state, Newline{}} Skip{0}:
      Go{state, Fresh{}, (row + 1 : U32), sum}
    case Tuple{state, Newline{}} Skip{left}:
      Stop{MissingColumn{}, row}
    case Tuple{state, _} place:
      Go{state, place, row, sum}

def enter(place: Place, column: U32) -> Place:
  match place column:
    case Fresh{} 0:
      Take{None{}}
    case Fresh{} left:
      Skip{left}
    case place _:
      place

def step(s: Scan, column: U32, +c: U32) -> Scan:
  match s:
    case Go{state, place, row, sum}:
      act(next(state, c), enter(place, column), row, sum, c)
    case Stop{bad, row}:
      Stop{bad, row}

# Sum one column.
def total(src: List<&2, U32>, +column: U32, s: Scan) -> Scan:
  match src s:
    case Nil{} s:
      s
    case _ Stop{bad, row}:
      Stop{bad, row}
    case c <> t s:
      total(t, column, step(s, column, c))

# An unfinished row ends like any other.
def finish(s: Scan) -> Scan:
  match s:
    case Go{Quoted{}, place, row, sum}:
      Stop{OpenQuote{}, row}
    case Go{state, Fresh{}, row, sum}:
      Go{state, Fresh{}, row, sum}
    case s:
      total([10], 0, s)

# Program
def digits(fuel: Nat, n: U64, more: Bool, text: String) -> String:
  match fuel n more:
    case 1n+p U64{+hi, lo} True{}:
      +low = (U32.to_nat((hi % 10 : U32)) * word() + U32.to_nat(lo) : Nat)
      +h = (hi / 10 : U32)
      +l = U32.from_nat((low / 10n : Nat))
      digits(p, U64{h, l}, U32.is_ne(U32.or(h, l), 0), SCon{Chr{U32.from_nat((48n + low % 10n : Nat))}, text})
    case _ _ _:
      text

def reason(bad: Bad) -> String:
  match bad:
    case MissingColumn{}:
      "missing column"
    case BadNumber{}:
      "bad number"
    case TooBig{}:
      "too big"
    case OpenQuote{}:
      "open quote"

def answer(s: Scan) -> IO(Unit):
  match s:
    case Go{state, place, row, sum}:
      IO.print(digits(20n, sum, True{}, ""))
    case Stop{bad, row}:
      do IO<Unit>:
        IO.print(reason(bad) ++ " at row " ++ U32.show(row))
        IO.exit(1)

def run(got: File & Result<&1, &1, U32 & String, List<&2, U32>>, column: Maybe<&2, U32>) -> IO(Unit):
  match got column:
    case Tuple{file, Done{src}} Some{column}:
      answer(finish(total(src, column, Go{Start{}, Fresh{}, 0, U64{0, 0}})))
    case _ _:
      IO.die(Unit, 2, "bad input")

# Drop the newline from a reversed line.
def line(text: String) -> String:
  match text:
    case SCon{'\n', t}:
      String.reverse(t)
    case t:
      String.reverse(t)

def start(first: File & Result<&1, &1, U32 & String, String>) -> IO(Unit):
  (file, r) = first
  do IO<Unit>:
    text : String <- IO.pass(String, r)
    got : File & Result<&1, &1, U32 & String, List<&2, U32>> <- File.read_bytes(file, 4294967295)
    run(got, U32.read(line(String.reverse(text))))

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    first : File & Result<&1, &1, U32 & String, String> <- File.read_line(file, 65536)
    start(first)
