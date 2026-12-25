# find: the word that LAWS.bend uses.

import Base

# First(x, xs, i): the first x is at position i, or there is none and i is
# the length
def First(x: Nat, xs: +List<Nat>, i: Nat) -> Type:
  match xs i:
    case Nil{} 0n:
      Unit
    case Nil{} 1n+_:
      Empty
    case h <> _ 0n:
      {True{} == Nat.is_eq(h, x) : Bool}
    case h <> t 1n+p:
      {False{} == Nat.is_eq(h, x) : Bool} & First(x, t, p)
