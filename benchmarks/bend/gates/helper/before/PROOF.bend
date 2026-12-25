# The proofs. An agent may write anything here.

import Base
import ./main.bend as Bank
import ./LAWS.bend as Laws
import ./lemmas.bend as Lemmas

def Laws.under_limit(n):
  Lemmas.min_le(n, Bank.limit())

def Laws.paid_in_full(n, within):
  Lemmas.min_same(n, Bank.limit(), within)

def Laws.prints():
  {==}
