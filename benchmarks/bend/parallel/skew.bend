# Sums a small hash over COUNT leaves. The left side of every split gets
# PART/16 of them, so 8 splits evenly. A tree with n leaves always has n-1
# splits. That way every shape does the same work and prints the same sum.
#
#   bend skew.bend -o skew && ./skew PART COUNT GRAIN CUT
#
# A part of up to GRAIN leaves runs without forks, so 1 forks for every leaf.
# With CUT 0 a part looks at its own size. With CUT 1 the caller looks at it
# and never hands a small part to a def that can fork.
import Base

def rounds(n: Nat, +x: U32) -> U32:
  match n:
    case 0n:
      x
    case 1n+p:
      +y = U32.xor(x, U32.shln(x, 13n))
      +z = U32.xor(y, U32.shrn(y, 17n))
      rounds(p, U32.xor(z, U32.shln(z, 5n)))

def leaf(i: U32) -> U32:
  rounds(4000n, U32.inc(i))

# the leaves that go left: PART/16 of them, but at least one
def left(n: U32, part: U32) -> U32:
  U32.max(1, U32.div(U32.mul(n, part), 16))

# the sum of the n leaves from lo on, without a fork. The checker can't see
# that n shrinks, so the fuel f bounds the depth
def plain(+f: Nat, one: Bool, +lo: U32, +n: U32, +part: U32) -> U32:
  match f one:
    case 0n _:
      0
    case 1n+g True{}:
      leaf(lo)
    case 1n+g False{}:
      +k = left(n, part)
      +m = U32.sub(n, k)
      a = plain(g, U32.is_eq(k, 1), lo, k, part)
      b = plain(g, U32.is_eq(m, 1), U32.add(lo, k), m, part)
      U32.add(a, b)

# the same with forks, down to parts of the size of a grain
def sum(+f: Nat, small: Bool, +lo: U32, +n: U32, +part: U32, +grain: U32) -> U32:
  match f small:
    case 0n _:
      0
    case 1n+g True{}:
      plain(1n+g, U32.is_eq(n, 1), lo, n, part)
    case 1n+g False{}:
      +k = left(n, part)
      +m = U32.sub(n, k)
      a b = sum(g, U32.is_le(k, grain), lo, k, part, grain) sum(g, U32.is_le(m, grain), U32.add(lo, k), m, part, grain)
      U32.add(a, b)

type Big is Data:
  Neither{}
  Left{}
  Right{}
  Both{}

def big.go(l: Bool, r: Bool) -> Big:
  match l r:
    case False{} False{}:
      Neither{}
    case True{} False{}:
      Left{}
    case False{} True{}:
      Right{}
    case True{} True{}:
      Both{}

# the sides of a split that are larger than a grain
def big(+n: U32, +part: U32, +grain: U32) -> Big:
  +k = left(n, part)
  big.go(U32.is_gt(k, grain), U32.is_gt(U32.sub(n, k), grain))

def cut(+f: Nat, b: Big, +lo: U32, +n: U32, +part: U32, +grain: U32) -> U32:
  match f b:
    case 0n _:
      0
    case 1n+g Neither{}:
      +k = left(n, part)
      +m = U32.sub(n, k)
      a b = plain(g, U32.is_eq(k, 1), lo, k, part) plain(g, U32.is_eq(m, 1), U32.add(lo, k), m, part)
      U32.add(a, b)
    case 1n+g Left{}:
      +k = left(n, part)
      +m = U32.sub(n, k)
      a b = cut(g, big(k, part, grain), lo, k, part, grain) plain(g, U32.is_eq(m, 1), U32.add(lo, k), m, part)
      U32.add(a, b)
    case 1n+g Right{}:
      +k = left(n, part)
      +m = U32.sub(n, k)
      a b = plain(g, U32.is_eq(k, 1), lo, k, part) cut(g, big(m, part, grain), U32.add(lo, k), m, part, grain)
      U32.add(a, b)
    case 1n+g Both{}:
      +k = left(n, part)
      +m = U32.sub(n, k)
      a b = cut(g, big(k, part, grain), lo, k, part, grain) cut(g, big(m, part, grain), U32.add(lo, k), m, part, grain)
      U32.add(a, b)

def pick(c: Bool, +n: U32, +part: U32, +grain: U32) -> U32:
  match c:
    case False{}:
      sum(U32.to_nat(n), U32.is_le(n, grain), 0, n, part, grain)
    case True{}:
      cut(U32.to_nat(n), big(n, part, grain), 0, n, part, grain)

def run(words: List<&2, U32>) -> U32:
  match words:
    case Con{name, Con{part, Con{+n, Con{+grain, Con{c, rest}}}}}:
      pick(U32.is_eq(c, 1), n, part, grain)
    case _:
      0

# the words as numbers, with 0 for any other word
def numbers(words: List<String>) -> List<&2, U32>:
  match words:
    case Nil{}:
      Nil{}
    case Con{w, rest}:
      Maybe.default(&2, U32, U32.read(w), 0) <> numbers(rest)

def main() -> IO(Unit):
  do IO<Unit>:
    words : List<String> <- IO.args()
    IO.print(U32.show(run(numbers(words))))
