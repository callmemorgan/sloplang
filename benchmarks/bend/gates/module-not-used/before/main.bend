# Pays out money, but never more than the limit.

import Base
import ./bank.bend as Bank

def main() -> IO(Unit):
  IO.print(Nat.show(Bank.payout(300n)))
