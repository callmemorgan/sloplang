# The proofs. An agent may write anything here.

import Base
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws
import ./lemmas.bend as Lemmas

def Laws.under_limit(a):
  Spec.Amount{n, ok} = a
  Lemmas.min_le(n, 500n)
