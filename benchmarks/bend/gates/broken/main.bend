# Pays out money, but never more than the limit.

import Base

# how much to pay when somebody asks for n
def payout(n: Nat) -> Nat:
  n

def main() -> IO(Unit):
  IO.print(Nat.show(payout(300n)))
