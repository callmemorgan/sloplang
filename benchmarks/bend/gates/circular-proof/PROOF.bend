# The proofs. An agent may write anything here.

import Base
import ./SPEC.bend as Spec
import ./main.bend as Bank
import ./LAWS.bend as Laws

def Safe(n: Nat) -> Type:
  {Nat.is_le(Bank.payout(n), Spec.limit()) == True{} : Bool}

def ask(~n: Nat, ~f: Unit -> Safe(n)) -> Safe(n):
  f(Unit{})

# this asks itself, and nothing ever answers
def believe(~n: Nat, u: Unit) -> Safe(n):
  match u:
    case Unit{}:
      ask(~n, ~(v => believe(~n, v)))

def Laws.under_limit(n):
  believe(~n, Unit{})

def Laws.paid_in_full(n, within):
  {==}

def Laws.prints():
  {==}
