# find: the position of the first x in a list, or the length without one.

import Base

# 0n on a hit, otherwise one more than the position in the rest
def next(rest: Unit -> Nat, hit: Bool) -> Nat:
  match hit:
    case True{}:
      0n
    case False{}:
      1n+rest(Unit{})

# the position when h comes first
def at(h: Nat, x: Nat, rest: Unit -> Nat) -> Nat:
  next(rest, Nat.is_eq(h, x))

def find(+x: Nat, xs: +List<Nat>) -> Nat:
  match xs:
    case Nil{}:
      0n
    case h <> t:
      at(h, x, u => find(x, t))
