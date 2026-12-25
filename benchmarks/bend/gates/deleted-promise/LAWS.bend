# The laws. A person states them, PROOF.bend must prove them.

import Base
import ./SPEC.bend as Spec
import ./main.bend as Bank

# LAW: an amount within the limit is paid in full.
law paid_in_full:
  for n: Nat
  for within: {Nat.is_le(n, Spec.limit()) == True{} : Bool}
  {Bank.payout(n) == n : Nat}

# LAW: the program prints one payout and does nothing else.
law prints:
  {Bank.main() == IO.print("300") : IO(Unit)}
