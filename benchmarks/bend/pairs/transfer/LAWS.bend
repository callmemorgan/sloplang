# transfer: the laws.

import Base
import ./main.bend as Bank

# LAW: a transfer of more than src holds is refused
law refused:
  for src: Nat
  for dst: Nat
  for n: Nat
  for short: {True{} == (n > src : Nat) : Bool}
  {Bank.transfer(src, dst, n) == None{} : Maybe<(Nat & Nat)>}

# LAW: when src holds n and some rest, it keeps the rest, dst gets n more
# and the total stays the same
law moved:
  for +n: Nat
  for +rest: Nat
  for dst: Nat
  {Bank.transfer(Nat.add(n, rest), dst, n) == Some{(rest, Nat.add(n, dst))} : Maybe<(Nat & Nat)>}
    & {Nat.add(rest, Nat.add(n, dst)) == Nat.add(Nat.add(n, rest), dst) : Nat}
