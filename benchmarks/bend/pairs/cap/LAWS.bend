# cap: the laws.

import Base
import ./main.bend as Cap

# LAW: the length stays the same
law length:
  for top: Nat
  for xs: +List<Nat>
  {List.length(&2, Nat, Cap.cap(top, xs)) == List.length(&2, Nat, xs) : Nat}

# LAW: every position holds the smaller of its old element and the limit
law each:
  for top: Nat
  for xs: +List<Nat>
  for i: Nat
  {List.get(&2, Nat, Cap.cap(top, xs), i) == Maybe.map(&2, Nat, Nat, x => Nat.min(x, top), List.get(&2, Nat, xs, i)) : +Maybe<Nat>}
