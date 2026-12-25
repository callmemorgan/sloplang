# largest: the largest element of a list, or 0n without one.

import Base

def larger(+a: Nat, +b: Nat) -> Nat:
  Nat.max(a, b)

def largest(xs: +List<Nat>) -> Nat:
  match xs:
    case Nil{}:
      0n
    case h <> t:
      larger(h, largest(t))
