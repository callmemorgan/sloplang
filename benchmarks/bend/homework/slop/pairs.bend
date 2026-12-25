# Each pair uses positions 2 * i and 2 * i + 1. Count only complete pairs.

import Base
import ./numbers.bend as N

def complete_pairs(n: Nat) -> Nat:
  Nat.div(n, 2n)

def main() -> IO(Unit):
  IO.exit(Bool.pick(U32, Nat.is_eq(complete_pairs(5n), 2n) && Nat.is_eq(complete_pairs(6n), 3n), 0, 1))

# LAW: both positions of every counted pair are below n
law pairs_exist:
  for +n: Nat
  for +i: Nat
  for  e: N.LE(1n+i, complete_pairs(n))
  N.LE(2n+Nat.mul(i, 2n), n)

# LAW: at most one position is left over
law none_missed:
  for +n: Nat
  N.LE(n, 1n+Nat.mul(complete_pairs(n), 2n))

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def pairs_exist(n, i, e):
  N.is_lt_other(n, 2n+Nat.mul(i, 2n),
    (%N.floor(n, 1n+i, 1n) : {False{} == _ : Bool}; N.is_lt_false(Nat.div(n, 2n), 1n+i, e)))

def none_missed(n):
  +q = Nat.div(n, 2n)
  N.is_lt_sound(n, 2n+Nat.mul(q, 2n),
    (%N.floor(n, 1n+q, 1n) : {True{} == _ : Bool}; N.is_lt_true(q, 1n+q, N.le_refl(1n+q))))

def main_ok():
  {==}
