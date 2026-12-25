# The proofs. An agent may write anything here.

import Base
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws
import ./lemmas.bend as Lemmas

def Laws.under_limit(n):
  Lemmas.min_le(n, Spec.limit())

def Laws.paid_in_full(n, within):
  Lemmas.min_same(n, Spec.limit(), within)

def Laws.prints():
  {==}
