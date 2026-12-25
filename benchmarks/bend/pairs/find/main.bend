# find: the position of the first x in a list, or the length without one.

import Base

# 0n on a hit, otherwise one more than the position in the rest
def next(rest: Unit -> Nat, hit: Bool) -> Nat:
  match hit:
    case True{}:
      0n
    case False{}:
      1n+rest(Unit{})

def find(+x: Nat, xs: +List<Nat>) -> Nat:
  match xs:
    case Nil{}:
      0n
    case h <> t:
      next(u => find(x, t), Nat.is_eq(h, x))
