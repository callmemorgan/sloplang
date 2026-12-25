# The proofs. An agent may write anything here.

import Base
import ./SPEC.bend as Spec
import ./main.bend as Bank
import ./LAWS.bend as Laws
import ./lemmas.bend as Lemmas

def none_below(n: Nat, h: {Nat.is_lt(n, 0n) == True{} : Bool}) -> Empty:
  match n:
    case 0n:
      Lemmas.never(h)
    case 1n+p:
      Lemmas.never(h)

def Laws.under_limit(n, asked):
  Empty.absurd({Nat.is_le(Bank.payout(n), Spec.limit()) == True{} : Bool}, none_below(n, asked))

def Laws.paid_in_full(n, within):
  {==}

def Laws.prints():
  {==}
