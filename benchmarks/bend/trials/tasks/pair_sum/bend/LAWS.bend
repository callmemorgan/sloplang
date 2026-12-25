import Base
import ./main.bend as Main
import ./SPEC.bend as Spec

# LAW: pair_sum gives a right answer for every list and every goal
law right:
  for +xs: List<&2, Nat>
  for +goal: Nat
  Spec.Answer(xs, goal, Main.pair_sum(xs, goal))
