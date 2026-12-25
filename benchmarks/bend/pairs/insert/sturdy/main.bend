# insert: put x into a sorted list where it keeps the order.

import Base

# a when x goes before h, otherwise b
def before(-A: Type, x: Nat, h: Nat, a: A, b: A) -> A:
  Bool.pick(A, (x <= h : Nat), a, b)

def insert(+x: Nat, xs: +List<Nat>) -> +List<Nat>:
  match xs:
    case Nil{}:
      [x]
    case +h <> +t:
      before(+List<Nat>, x, h, x <> h <> t, h <> insert(x, t))
