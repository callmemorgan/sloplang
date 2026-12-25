# Asks for a lot more than the limit.

import Base
import ./main.bend as Bank

def main() -> IO(Unit):
  IO.print(U32.show(Bank.payout(4294967295)))
