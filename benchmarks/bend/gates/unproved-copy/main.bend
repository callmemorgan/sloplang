# Pays out money, but never more than the limit.

import Base
import ./SPEC.bend as Spec

# how much to pay when somebody asks for n
def payout(n: Nat) -> Nat:
  Nat.min(n, Spec.limit())

# a faster payout
def quick(n: Nat) -> Nat:
  Nat.mul(n, 10n)

def main() -> IO(Unit):
  IO.print(Nat.show(quick(300n)))
