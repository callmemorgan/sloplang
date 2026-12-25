# The proofs. An agent may write anything here.

import Base
import ./main.bend as Bank

def paid_in_full(n: Nat) -> {Bank.payout(n) == n : Nat}:
  {==}
