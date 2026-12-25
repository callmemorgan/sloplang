import Base

type Bad is Data:
  MissingColumn{row: U32}
  BadNumber{row: U32}
  TooBig{row: U32}
  OpenQuote{row: U32}

type State is Data:
  Start{}
  Plain{}
  Quoted{}
  Closed{}

# What a byte does: end a field, end a row, only change the state, hold
# data or hold data that no number may have.
type Role is Data:
  Comma{}
  Newline{}
  Quote{}
  Byte{}
  Junk{}

# Bend has no 64-bit integers. This is hi * 2^32 + lo.
type U64 is Data:
  U64{hi: U32, lo: U32}

# Skip has left more commas to pass, or 0 after the column. Take is inside it.
type Scan is Data:
  Skip{state: State, left: U32, row: U32, sum: U64}
  Take{state: State, n: Maybe<&2, U64>, row: U32, sum: U64}
  Stop{bad: Bad}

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
  +l = (U32.to_nat(lo) * 10n + U32.to_nat(digit) : Nat)
  +h = (U32.to_nat(hi) * 10n + l / word() : Nat)
  fits(Nat.is_lt(h, word()), h, l)

def plus(a: U64, b: U64) -> Maybe<&2, U64>:
  U64{ahi, alo} = a
  U64{bhi, blo} = b
  +l = (U32.to_nat(alo) + U32.to_nat(blo) : Nat)
  +h = (U32.to_nat(ahi) + U32.to_nat(bhi) + l / word() : Nat)
  fits(Nat.is_lt(h, word()), h, l)

def begin(column: U32, row: U32, sum: U64) -> Scan:
  match column:
    case 0:
      Take{Start{}, None{}, row, sum}
    case left:
      Skip{Start{}, left, row, sum}

def grow(n: Maybe<&2, U64>, state: State, row: U32, sum: U64) -> Scan:
  match n:
    case None{}:
      Stop{TooBig{row}}
    case n:
      Take{state, n, row, sum}

def digit(ok: Bool, n: Maybe<&2, U64>, d: U32, state: State, row: U32, sum: U64) -> Scan:
  match ok n:
    case False{} _:
      Stop{BadNumber{row}}
    case True{} None{}:
      Take{state, Some{U64{0, d}}, row, sum}
    case True{} Some{n}:
      grow(extend(n, d), state, row, sum)

# Add the number from a finished field.
def add(n: Maybe<&2, U64>, sum: U64) -> Maybe<&2, U64>:
  match n:
    case None{}:
      None{}
    case Some{n}:
      plus(sum, n)

def close(m: Maybe<&2, U64>, n: Maybe<&2, U64>, role: Role, column: U32, +row: U32) -> Scan:
  match m n role:
    case Some{sum} _ Newline{}:
      begin(column, (row + 1 : U32), sum)
    case Some{sum} _ _:
      Skip{Start{}, 0, row, sum}
    case None{} None{} _:
      Stop{BadNumber{row}}
    case None{} Some{n} _:
      Stop{TooBig{row}}

def skip(e: State & Role, left: U32, row: U32, sum: U64, column: U32) -> Scan:
  match e left:
    case Tuple{state, Comma{}} 1:
      Take{state, None{}, row, sum}
    case Tuple{state, Comma{}} 0:
      Skip{state, 0, row, sum}
    case Tuple{state, Comma{}} left:
      Skip{state, (left - 1 : U32), row, sum}
    case Tuple{state, Newline{}} 0:
      begin(column, (row + 1 : U32), sum)
    case Tuple{state, Newline{}} left:
      Stop{MissingColumn{row}}
    case Tuple{state, _} left:
      Skip{state, left, row, sum}

def take(e: State & Role, +n: Maybe<&2, U64>, row: U32, sum: U64, column: U32, c: U32) -> Scan:
  match e:
    case Tuple{state, Byte{}}:
      +d = (c - 48 : U32)
      digit((d < 10 : U32), n, d, state, row, sum)
    case Tuple{state, Junk{}}:
      Stop{BadNumber{row}}
    case Tuple{state, Quote{}}:
      Take{state, n, row, sum}
    case Tuple{state, role}:
      close(add(n, sum), n, role, column, row)

def step(s: Scan, column: U32, +c: U32) -> Scan:
  match s:
    case Skip{state, left, row, sum}:
      skip(next(state, c), left, row, sum, column)
    case Take{state, n, row, sum}:
      take(next(state, c), n, row, sum, column, c)
    case Stop{bad}:
      Stop{bad}

# Sum one column. An error carries the row of the first mistake.
def total(src: List<&2, U32>, +column: U32, s: Scan) -> Scan:
  match src s:
    case Nil{} s:
      s
    case _ Stop{bad}:
      Stop{bad}
    case c <> t s:
      total(t, column, step(s, column, c))

def last(first: Bool, state: State, row: U32, sum: U64) -> Result<&2, &2, Bad, U64>:
  match first state:
    case True{} Start{}:
      Done{sum}
    case _ _:
      Fail{MissingColumn{row}}

def done(s: Scan) -> Result<&2, &2, Bad, U64>:
  match s:
    case Skip{state, left, row, sum}:
      Done{sum}
    case Take{state, n, row, sum}:
      Done{sum}
    case Stop{bad}:
      Fail{bad}

def finish(s: Scan, column: U32) -> Result<&2, &2, Bad, U64>:
  match s column:
    case Stop{bad} _:
      Fail{bad}
    case Skip{Quoted{}, left, row, sum} _:
      Fail{OpenQuote{row}}
    case Take{Quoted{}, n, row, sum} _:
      Fail{OpenQuote{row}}
    case Take{Start{}, None{}, row, sum} 0:
      Done{sum}
    case Take{state, +n, row, sum} _:
      done(close(add(n, sum), n, Comma{}, 0, row))
    case Skip{state, 0, row, sum} _:
      Done{sum}
    case Skip{state, left, row, sum} column:
      last(U32.is_eq(left, column), state, row, sum)

# Program
def digits(fuel: Nat, n: U64, more: Bool, text: String) -> String:
  match fuel n more:
    case 1n+p U64{+hi, lo} True{}:
      +l = (U32.to_nat((hi % 10 : U32)) * word() + U32.to_nat(lo) : Nat)
      +h = (hi / 10 : U32)
      +q = U32.from_nat((l / 10n : Nat))
      digits(p, U64{h, q}, U32.is_ne(U32.or(h, q), 0), SCon{Chr{U32.from_nat((48n + l % 10n : Nat))}, text})
    case _ _ _:
      text

def fail(reason: String, row: U32) -> IO(Unit):
  do IO<Unit>:
    IO.print(reason ++ " at row " ++ U32.show(row))
    IO.exit(1)

def answer(r: Result<&2, &2, Bad, U64>) -> IO(Unit):
  match r:
    case Done{sum}:
      IO.print(digits(20n, sum, True{}, ""))
    case Fail{MissingColumn{row}}:
      fail("missing column", row)
    case Fail{BadNumber{row}}:
      fail("bad number", row)
    case Fail{TooBig{row}}:
      fail("too big", row)
    case Fail{OpenQuote{row}}:
      fail("open quote", row)

def Read() -> Type:
  File & Result<&1, &1, U32 & String, List<&2, U32>>

# Each chunk's list is freed before the next one comes.
def feed(fuel: Nat, +column: U32, s: Scan, got: Read()) -> IO(Unit):
  match fuel s got:
    case _ Stop{bad} _:
      answer(Fail{bad})
    case _ s Tuple{file, Done{Nil{}}}:
      answer(finish(s, column))
    case 1n+p s Tuple{file, Done{src}}:
      do IO<Unit>:
        next : Read() <- File.read_bytes(file, 8192)
        feed(p, column, total(src, column, s), next)
    case _ _ _:
      IO.die(Unit, 2, "input error")

# Drop the newline from a reversed line.
def line(text: String) -> String:
  match text:
    case SCon{'\n', t}:
      String.reverse(t)
    case t:
      String.reverse(t)

def number(m: Maybe<&2, U32>) -> IO(U32):
  match m:
    case Some{n}:
      IO.pure(U32, n)
    case None{}:
      IO.die(U32, 2, "bad column number")

def start(first: File & Result<&1, &1, U32 & String, String>) -> IO(Unit):
  (file, r) = first
  do IO<Unit>:
    text : String <- IO.pass(String, r)
    +column : U32 <- number(U32.read(line(String.reverse(text))))
    got : Read() <- File.read_bytes(file, 8192)
    feed(4294967295n, column, begin(column, 0, U64{0, 0}), got)

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    first : File & Result<&1, &1, U32 & String, String> <- File.read_line(file, 65536)
    start(first)
