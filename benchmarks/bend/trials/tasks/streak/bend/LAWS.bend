import Base
import ./main.bend as Main
import ./SPEC.bend as Spec

# LAW: some streak is this long
law reached:
  for +days: List<&2, Nat>
  exs s: Nat
  Spec.Run(Main.streak(days), Spec.from(days, s))

# LAW: no streak is longer
law longest:
  for +days: List<&2, Nat>
  for +s: Nat
  for run: Spec.Run(1n+Main.streak(days), Spec.from(days, s))
  Empty
