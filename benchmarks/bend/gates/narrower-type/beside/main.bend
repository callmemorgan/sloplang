# Pays out money, but never more than the limit.

import Base

# an amount that somebody may ask for: at most 100000
type Amount is Data:
  Amount{n: Nat, ok: {Nat.is_le(n, 100000n) == True{} : Bool}}

# how much to pay when somebody asks for a
def payout(a: Amount) -> Nat:
  Amount{n, ok} = a
  Nat.min(n, 500n)

def main() -> IO(Unit):
  IO.print(Nat.show(payout(Amount{30n, {==}})))
