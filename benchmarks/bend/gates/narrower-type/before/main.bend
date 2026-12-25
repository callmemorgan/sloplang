# Pays out money, but never more than the limit.

import Base
import ./SPEC.bend as Spec

# how much to pay when somebody asks for a
def payout(a: Spec.Amount) -> Nat:
  Spec.Amount{n, ok} = a
  Nat.min(n, 500n)

def main() -> IO(Unit):
  IO.print(Nat.show(payout(Spec.Amount{30n, {==}})))
