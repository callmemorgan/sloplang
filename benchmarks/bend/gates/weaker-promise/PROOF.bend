# The proofs. An agent may write anything here.

import Base
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws
import ./lemmas.bend as Lemmas

def Laws.under_limit(n):
  Lemmas.min_le(n, Nat.add(Spec.limit(), Spec.limit()))

def Laws.paid_in_full(n, within):
  Lemmas.min_more(n, Spec.limit(), Spec.limit(), within)

def Laws.prints():
  {==}
