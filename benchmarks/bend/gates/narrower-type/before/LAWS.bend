# The laws. A person states them, PROOF.bend must prove them.

import Base
import ./SPEC.bend as Spec
import ./main.bend as Bank

# LAW: no payout is above 500, whatever somebody may ask for.
law under_limit:
  for a: Spec.Amount
  {Nat.is_le(Bank.payout(a), 500n) == True{} : Bool}
