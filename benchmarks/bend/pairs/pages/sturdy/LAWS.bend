# pages: the laws.

import Base
import ./main.bend as Page
import ./SPEC.bend as Spec

# LAW: the pages have a place for every item
law fits:
  for xs: +List<Nat>
  for +m: Nat
  Spec.LE(List.length(&2, Nat, xs), (Page.pages(xs, m) * (1n+m) : Nat))

# LAW: at most m places stay empty, which is less than a page
law tight:
  for xs: +List<Nat>
  for +m: Nat
  Spec.LE((Page.pages(xs, m) * (1n+m) : Nat), (List.length(&2, Nat, xs) + m : Nat))
