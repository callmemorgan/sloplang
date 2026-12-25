# clamp: keep a value between two limits.

import Base

# a below lo, b above hi, otherwise c
def choose(-A: Type, +x: Nat, +lo: Nat, +hi: Nat, a: A, b: A, c: A) -> A:
  Bool.pick(A, (x < lo : Nat), a, Bool.pick(A, (x > hi : Nat), b, c))

def clamp(+x: Nat, +lo: Nat, +hi: Nat) -> Nat:
  choose(Nat, x, lo, hi, lo, hi, x)
