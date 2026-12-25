# insert: the laws.

import Base
import ./main.bend as Insert
import ./SPEC.bend as Spec

# LAW: a sorted list stays sorted
law sorted:
  for xs: +List<Nat>
  for +x: Nat
  for s: Spec.Sorted(0n, xs)
  Spec.Sorted(0n, Insert.insert(x, xs))

# LAW: x joins at one place and nothing else changes
law added:
  for xs: +List<Nat>
  for +x: Nat
  Spec.With(x, xs, Insert.insert(x, xs))
