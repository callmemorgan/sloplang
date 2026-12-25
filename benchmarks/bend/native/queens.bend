import Base
# Count the solutions that start with some of the first four rows of a 17 queens board.
#
# The authors' search passes 16 words of state from call to call. This one passes 7.

type Tally is Data:
  Tally{solutions: U32, nodes: U32}

# There are 2^bits() starts. Those below 11,730 are searched.
def bits() -> Nat:
  17n

def flag(b: Bool) -> U32:
  match b:
    case False{}:
      0
    case True{}:
      1

# The columns that a queen can still take in the next row, one bit for each.
def open(columns: U32, left: U32, right: U32) -> Nat:
  U32.to_nat((131071 .&. U32.not((columns .|. left .|. right : U32)) : U32))

def visited(solved: Bool, before: Tally) -> Tally:
  match before:
    case Tally{solutions, nodes}:
      Tally{(solutions + flag(solved) : U32), (nodes + 1 : U32)}

# Try each open column in this row. The masks hold the columns and diagonals in use.
# Bend can't see that the open columns run out, so fuel limits the depth of the calls.
def solve(+fuel: Nat, free: Nat, +columns: U32, +left: U32, +right: U32, before: Tally) -> Tally:
  match fuel free:
    case 1n+f 1n+rest:
      +less = U32.from_nat(rest)
      +all = (less + 1 : U32)
      +bit = (all .&. U32.not(less) : U32)
      +c = (columns .|. bit : U32)
      +l = ((left .|. bit) << 1n : U32)
      +r = ((right .|. bit) >> 1n : U32)
      solve(f, U32.to_nat((all .&. less : U32)), columns, left, right,
        solve(f, open(c, l, r), c, l, r, visited(U32.is_eq(c, 131071), before)))
    case _ _:
      before

# Place the queens of the first rows. Each one takes a digit of i in base 17.
def prefix(rows: Nat, clash: Bool, +i: U32, +place: U32, +columns: U32, +left: U32, +right: U32) -> Tally:
  match rows clash:
    case _ True{}:
      Tally{0, 0}
    case 0n False{}:
      solve(289n, open(columns, left, right), columns, left, right, Tally{0, 0})
    case 1n+n False{}:
      +bit = U32.shln(1, U32.to_nat((i / place % 17 : U32)))
      prefix(n, U32.is_ne((bit .&. (columns .|. left .|. right) : U32), 0), i, (place / 17 : U32),
        (columns .|. bit : U32), ((left .|. bit) << 1n : U32), ((right .|. bit) >> 1n : U32))

def start(searched: Bool, i: U32) -> Tally:
  match searched:
    case False{}:
      Tally{0, 0}
    case True{}:
      prefix(4n, False{}, i, 4913, 0, 0, 0)

def numbered(+i: U32) -> Tally:
  start(U32.is_lt(i, 11730), i)

def sum(a: Tally, b: Tally) -> Tally:
  match a b:
    case Tally{s, n} Tally{t, m}:
      Tally{(s + t : U32), (n + m : U32)}

# Search 2^d starts from number j on. The odd factor shuffles them, which spreads the work.
def total(d: Nat, +j: U32) -> Tally:
  match d:
    case 0n:
      numbered((j * 2654435761 .&. (U32.shln(1, bits()) - 1) : U32))
    case 1n+e:
      +e = e
      a b = total(e, j) total(e, (j + U32.shln(1, e) : U32))
      sum(a, b)

def hash(s: Tally) -> U32:
  match s:
    case Tally{solutions, nodes}:
      (solutions * 2654435761 .^. nodes : U32)

def main() -> IO(Unit):
  IO.print(U32.show(hash(total(bits(), 0))))
