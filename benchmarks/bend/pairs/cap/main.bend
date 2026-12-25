# cap: lower every element above a limit to that limit.

import Base

def cap(+top: Nat, xs: +List<Nat>) -> +List<Nat>:
  match xs:
    case Nil{}:
      Nil{}
    case h <> t:
      Nat.min(h, top) <> cap(top, t)
