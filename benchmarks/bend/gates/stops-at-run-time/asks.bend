# Asks for a lot more than the limit.

import Base
import ./main.bend as Bank

def main() -> IO(Unit):
  IO.print(Nat.show(Bank.payout(20000000n)))
