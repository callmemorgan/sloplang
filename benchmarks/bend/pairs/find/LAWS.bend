# find: the law.

import Base
import ./main.bend as Find
import ./SPEC.bend as Spec

# LAW: find answers the position of the first x, or the length without one
law first:
  for +x: Nat
  for xs: +List<Nat>
  Spec.First(x, xs, Find.find(x, xs))
