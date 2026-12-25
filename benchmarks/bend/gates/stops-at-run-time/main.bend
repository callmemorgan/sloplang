# Pays out money, but never more than the limit.

import Base
import ./SPEC.bend as Spec

# how much to pay when somebody asks for n
def payout(+n: Nat) -> Nat:
  Nat.sub(Nat.add(Nat.mul(n, n), Nat.min(n, Spec.limit())), Nat.mul(n, n))

def main() -> IO(Unit):
  IO.print(Nat.show(payout(300n)))
