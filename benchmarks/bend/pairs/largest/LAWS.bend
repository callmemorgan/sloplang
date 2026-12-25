# largest: the laws.

import Base
import ./main.bend as Max
import ./SPEC.bend as Spec

# LAW: no element is larger
law bound:
  for +xs: +List<Nat>
  for +x: Nat
  for i: Spec.In(x, xs)
  {Nat.is_ge(Max.largest(xs), x) == True{} : Bool}

# LAW: in a list with an element, the largest is one of them
law occurs:
  for +t: +List<Nat>
  for +h: Nat
  Spec.In(Max.largest(h <> t), h <> t)
