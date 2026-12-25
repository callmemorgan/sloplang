# transfer: the proofs, by induction on the amount.

import Base
import ./main.bend as Bank
import ./LAWS.bend as Laws

# the choice when src holds less than n, for any new balances b
def stop(src: Nat, n: Nat, -b: Maybe<(Nat & Nat)>, e: {True{} == (n > src : Nat) : Bool}) -> {Bank.short(Maybe<(Nat & Nat)>, src, n, None{}, b) == None{} : Maybe<(Nat & Nat)>}:
  match src n:
    case _ 0n:
      %e : {Bool.pick(Maybe<(Nat & Nat)>, _, None{}, b) == None{} : Maybe<(Nat & Nat)>}
      {==}
    case 0n 1n+_:
      {==}
    case 1n+s 1n+p:
      stop(s, p, b, e)

def Laws.refused(src, dst, n, short):
  stop(src, n, Some{(Nat.sub(src, n), Nat.add(n, dst))}, short)

# n fits in n + rest and leaves rest
def paid(n: Nat, rest: Nat, -b: Nat) -> {Bank.short(Maybe<(Nat & Nat)>, Nat.add(n, rest), n, None{}, Some{(Nat.sub(Nat.add(n, rest), n), b)}) == Some{(rest, b)} : Maybe<(Nat & Nat)>}:
  match n rest:
    case 0n 0n:
      {==}
    case 0n 1n+_:
      {==}
    case 1n+p _:
      paid(p, rest, b)

# a successor moves from one side of a sum to the other
def shift(a: Nat, -b: Nat) -> {1n+Nat.add(a, b) == Nat.add(a, 1n+b) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %shift(p, b) : {1n+1n+Nat.add(p, b) == 1n+_ : Nat}
      {==}

def total(n: Nat, +rest: Nat, -dst: Nat) -> {Nat.add(rest, Nat.add(n, dst)) == Nat.add(Nat.add(n, rest), dst) : Nat}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      %shift(rest, Nat.add(p, dst)) : {_ == 1n+Nat.add(Nat.add(p, rest), dst) : Nat}
      %total(p, rest, dst) : {1n+Nat.add(rest, Nat.add(p, dst)) == 1n+_ : Nat}
      {==}

def Laws.moved(n, rest, dst):
  (paid(n, rest, Nat.add(n, dst)), total(n, rest, dst))
