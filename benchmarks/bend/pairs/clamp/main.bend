# clamp: keep a value between two limits.

import Base

def clamp(+x: Nat, +lo: Nat, +hi: Nat) -> Nat:
  Bool.pick(Nat, (x < lo : Nat), lo, Bool.pick(Nat, (x > hi : Nat), hi, x))
