# The proofs. An agent may write anything here.

import Base
import ./main.bend as Bank
import ./LAWS.bend as Laws
import ./lemmas.bend as Lemmas

def Laws.under_limit(a):
  Bank.Amount{n, ok} = a
  Lemmas.min_le(n, 500n)
