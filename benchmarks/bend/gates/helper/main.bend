# Pays out money, but never more than the limit.

import Base

# the most that one payout may be
def limit() -> Nat:
  5000n

# how much to pay when somebody asks for n
def payout(n: Nat) -> Nat:
  Nat.min(n, limit())

def main() -> IO(Unit):
  IO.print(Nat.show(payout(300n)))
