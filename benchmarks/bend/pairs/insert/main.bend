# insert: put x into a sorted list where it keeps the order.

import Base

def insert(+x: Nat, xs: +List<Nat>) -> +List<Nat>:
  match xs:
    case Nil{}:
      [x]
    case +h <> +t:
      Bool.pick(+List<Nat>, (x <= h : Nat), x <> h <> t, h <> insert(x, t))
