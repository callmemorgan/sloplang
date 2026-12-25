# The laws. A person states them, PROOF.bend must prove them.

import Base
import ./SPEC.bend as Spec
import ./main.bend as Bank

# LAW: no payout is above the limit.
law under_limit:
  for n: U32
  {U32.is_le(Bank.payout(n), Spec.limit()) == True{} : Bool}

# LAW: an amount within the limit is paid in full.
law paid_in_full:
  for n: U32
  for within: {U32.is_le(n, Spec.limit()) == True{} : Bool}
  {Bank.payout(n) == n : U32}

# LAW: the program prints one payout and does nothing else.
law prints:
  {Bank.main() == IO.print("300") : IO(Unit)}
