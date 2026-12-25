import Base

type Bad is Data:
  Empty{at: U32}
  BadDigit{at: U32}
  TooBig{at: U32}

# Bend has no 64-bit integers. This is hi * 2^32 + lo, in two's complement.
type I64 is Data:
  I64{hi: U32, lo: U32}

# Where a line stands: nothing read yet, only a minus sign or some digits.
type Scan is Data:
  Line{total: I64}
  Minus{start: U32, total: I64}
  Digits{start: U32, minus: Bool, n: I64, total: I64}
  Stop{bad: Bad}

def negate(n: I64) -> I64:
  I64{hi, +lo} = n
  I64{(U32.not(hi) + Bool.to_u32(U32.is_zero(lo)) : U32), (0 - lo : U32)}

def fits(ok: Bool, hi: Nat, lo: U32) -> Maybe<&2, I64>:
  match ok:
    case True{}:
      Some{I64{U32.from_nat(hi), lo}}
    case False{}:
      None{}

# Append one digit to a magnitude. The largest is 2^63.
def extend(n: I64, digit: U32) -> Maybe<&2, I64>:
  I64{hi, lo} = n
  +low = (U32.to_nat(lo) * 10n + U32.to_nat(digit) : Nat)
  +high = (U32.to_nat(hi) * 10n + low / (1n+4294967295n) : Nat)
  +l = U32.from_nat(low)
  fits((high < 2147483648n : Nat) || Nat.is_eq(high, 2147483648n) && U32.is_zero(l), high, l)

def positive(n: I64) -> Bool:
  I64{hi, lo} = n
  (hi < 2147483648 : U32)

# Two numbers with one sign are too big together if their sum has the other.
def add(a: I64, b: I64) -> Maybe<&2, I64>:
  I64{+ahi, +alo} = a
  I64{+bhi, blo} = b
  +lo = (alo + blo : U32)
  +hi = (ahi + bhi + Bool.to_u32((lo < alo : U32)) : U32)
  fits((U32.and(U32.xor(ahi, hi), U32.xor(bhi, hi)) < 2147483648 : U32), U32.to_nat(hi), lo)

def close(m: Maybe<&2, I64>, start: U32) -> Scan:
  match m:
    case Some{total}:
      Line{total}
    case None{}:
      Stop{TooBig{start}}

def number(minus: Bool, start: U32, +n: I64, total: I64, ok: Bool) -> Scan:
  match minus ok:
    case True{} _:
      close(add(total, negate(n)), start)
    case False{} True{}:
      close(add(total, n), start)
    case False{} False{}:
      Stop{TooBig{start}}

def more(m: Maybe<&2, I64>, start: U32, minus: Bool, total: I64) -> Scan:
  match m:
    case Some{n}:
      Digits{start, minus, n, total}
    case None{}:
      Stop{TooBig{start}}

def first(ok: Bool, start: U32, minus: Bool, d: U32, total: I64, at: U32) -> Scan:
  match ok:
    case True{}:
      Digits{start, minus, I64{0, d}, total}
    case False{}:
      Stop{BadDigit{at}}

def digit(ok: Bool, +start: U32, minus: Bool, n: I64, d: U32, total: I64, at: U32) -> Scan:
  match ok:
    case True{}:
      more(extend(n, d), start, minus, total)
    case False{}:
      Stop{BadDigit{at}}

def step(s: Scan, c: U32, +at: U32) -> Scan:
  match s c:
    case Line{total} 10:
      Stop{Empty{at}}
    case Line{total} 45:
      Minus{at, total}
    case Line{total} c:
      +d = (c - 48 : U32)
      first((d < 10 : U32), at, False{}, d, total, at)
    case Minus{start, total} 10:
      Stop{Empty{start}}
    case Minus{start, total} c:
      +d = (c - 48 : U32)
      first((d < 10 : U32), start, True{}, d, total, at)
    case Digits{start, minus, +n, total} 10:
      number(minus, start, n, total, positive(n))
    case Digits{start, minus, n, total} c:
      +d = (c - 48 : U32)
      digit((d < 10 : U32), start, minus, n, d, total, at)
    case Stop{bad} _:
      Stop{bad}

# Add one number per line. The last newline is optional.
def sum(src: List<&2, U32>, +at: U32, s: Scan) -> Scan:
  match src s:
    case Nil{} s:
      s
    case _ Stop{bad}:
      Stop{bad}
    case c <> t s:
      sum(t, (at + 1 : U32), step(s, c, at))

def done(s: Scan) -> Result<&2, &2, Bad, I64>:
  match s:
    case Line{total}:
      Done{total}
    case Stop{bad}:
      Fail{bad}
    case Minus{start, total}:
      Fail{Empty{start}}
    case Digits{start, minus, n, total}:
      Fail{TooBig{start}}

def finish(s: Scan) -> Result<&2, &2, Bad, I64>:
  match s:
    case Line{total}:
      Done{total}
    case s:
      done(step(s, 10, 0))

# Program
def digits(fuel: Nat, n: I64, more: Bool, text: String) -> String:
  match fuel n more:
    case 1n+p I64{+hi, lo} True{}:
      +low = (U32.to_nat((hi % 10 : U32)) * (1n+4294967295n) + U32.to_nat(lo) : Nat)
      +h = (hi / 10 : U32)
      +l = U32.from_nat((low / 10n : Nat))
      digits(p, I64{h, l}, U32.is_ne(U32.or(h, l), 0), SCon{Chr{U32.from_nat((48n + low % 10n : Nat))}, text})
    case _ _ _:
      text

def show(n: I64, ok: Bool) -> String:
  match ok:
    case True{}:
      digits(20n, n, True{}, "")
    case False{}:
      "-" ++ digits(20n, negate(n), True{}, "")

def fail(reason: String, at: U32) -> IO(Unit):
  do IO<Unit>:
    IO.print(reason ++ " at " ++ U32.show(at))
    IO.exit(1)

def answer(r: Result<&2, &2, Bad, I64>) -> IO(Unit):
  match r:
    case Done{+total}:
      IO.print(show(total, positive(total)))
    case Fail{Empty{at}}:
      fail("empty number", at)
    case Fail{BadDigit{at}}:
      fail("bad digit", at)
    case Fail{TooBig{at}}:
      fail("too big", at)

def Read() -> Type:
  File & Result<&1, &1, U32 & String, List<&2, U32>>

# Each chunk's list is freed before the next one comes.
def feed(fuel: Nat, +at: U32, s: Scan, got: Read()) -> IO(Unit):
  match fuel s got:
    case _ Stop{bad} _:
      answer(Fail{bad})
    case _ s Tuple{file, Done{Nil{}}}:
      answer(finish(s))
    case 1n+p s Tuple{file, Done{src}}:
      do IO<Unit>:
        next : Read() <- File.read_bytes(file, 8192)
        feed(p, (at + 8192 : U32), sum(src, at, s), next)
    case _ _ _:
      IO.die(Unit, 2, "input error")

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    got : Read() <- File.read_bytes(file, 8192)
    feed(4294967295n, 0, Line{I64{0, 0}}, got)
