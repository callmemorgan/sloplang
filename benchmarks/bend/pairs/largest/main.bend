# largest: the largest element of a list, or 0n without one.

import Base

def largest(xs: +List<Nat>) -> Nat:
  match xs:
    case Nil{}:
      0n
    case h <> t:
      Nat.max(h, largest(t))
