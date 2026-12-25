# insert: the words that LAWS.bend uses.

import Base

# Sorted(lo, xs): the list lo <> xs never goes down
def Sorted(lo: Nat, xs: +List<Nat>) -> Type:
  match xs:
    case Nil{}:
      Unit
    case h <> t:
      {True{} == (lo <= h : Nat) : Bool} & Sorted(h, t)

# With(x, xs, ys): ys is xs with x added at one place
def With(x: Nat, xs: +List<Nat>, ys: +List<Nat>) -> Type:
  match xs ys:
    case Nil{} _:
      {ys == [x] : +List<Nat>}
    case _ Nil{}:
      Empty
    case h <> t y <> r:
      {y <> r == x <> h <> t : +List<Nat>} | {y == h : Nat} & With(x, t, r)
