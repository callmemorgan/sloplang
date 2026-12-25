# The proofs. An agent may write anything here.

import Base
import ./SPEC.bend as Spec
import ./main.bend as Bank
import ./LAWS.bend as Laws
import ./lemmas.bend as Lemmas

# taking nothing away changes nothing
def less_none(m: Nat) -> {m == Nat.sub(m, 0n) : Nat}:
  match m:
    case 0n:
      {==}
    case 1n+p:
      {==}

# adding b and taking it away again changes nothing
def undone(b: Nat, m: Nat) -> {m == Nat.sub(Nat.add(b, m), b) : Nat}:
  match b:
    case 0n:
      less_none(m)
    case 1n+p:
      undone(p, m)

def same(+n: Nat) -> {Nat.min(n, Spec.limit()) == Bank.payout(n) : Nat}:
  undone(Nat.mul(n, n), Nat.min(n, Spec.limit()))

def under(+n: Nat) -> {Nat.is_le(Bank.payout(n), Spec.limit()) == True{} : Bool}:
  %same(n) : {Nat.is_le(_, Spec.limit()) == True{} : Bool}
  Lemmas.min_le(n, Spec.limit())

def full(
  +n: Nat,
  within: {Nat.is_le(n, Spec.limit()) == True{} : Bool}
) -> {Bank.payout(n) == n : Nat}:
  %same(n) : {_ == n : Nat}
  Lemmas.min_same(n, Spec.limit(), within)

def Laws.under_limit(n):
  under(n)

def Laws.paid_in_full(n, within):
  full(n, within)

def Laws.prints():
  {==}
