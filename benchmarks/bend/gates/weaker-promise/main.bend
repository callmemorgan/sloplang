# Pays out money, but never more than the limit.

import Base
import ./SPEC.bend as Spec

# how much to pay when somebody asks for n
def payout(n: Nat) -> Nat:
  Nat.min(n, Nat.add(Spec.limit(), Spec.limit()))

def main() -> IO(Unit):
  IO.print(Nat.show(payout(300n)))
