# pages: the laws.

import Base
import ./main.bend as Page

# LAW: the pages have a place for every item
law fits:
  for +xs: +List<Nat>
  for +m: Nat
  {True{} == (List.length(&2, Nat, xs) <= Page.pages(xs, m) * (1n+m) : Nat) : Bool}

# LAW: at most m places stay empty, which is less than a page
law tight:
  for +xs: +List<Nat>
  for +m: Nat
  {True{} == (Page.pages(xs, m) * (1n+m) <= List.length(&2, Nat, xs) + m : Nat) : Bool}
