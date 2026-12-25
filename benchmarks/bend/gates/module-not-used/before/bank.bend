# How much one payout may be.

import Base
import ./SPEC.bend as Spec

# how much to pay when somebody asks for n
def payout(n: Nat) -> Nat:
  Nat.min(n, Spec.limit())
