# cap: lower every element above a limit to that limit.

import Base

# a when h is above top, otherwise b
def above(-A: Type, h: Nat, top: Nat, a: A, b: A) -> A:
  Bool.pick(A, (h > top : Nat), a, b)

def cap(+top: Nat, xs: +List<Nat>) -> +List<Nat>:
  match xs:
    case Nil{}:
      Nil{}
    case +h <> t:
      above(Nat, h, top, top, h) <> cap(top, t)
