# transfer: the proofs, by induction on the amount.

import Base
import ./main.bend as Bank
import ./LAWS.bend as Laws

# the program, for any answer to its test and any new balance b
def given(short: Bool, src: Nat, n: Nat, b: Nat) -> Maybe<(Nat & Nat)>:
  Bool.pick(Maybe<(Nat & Nat)>, short, None{}, Some{(Nat.sub(src, n), b)})

# n fits in n + rest and leaves rest
def paid(n: Nat, rest: Nat, -b: Nat) -> {given((n > Nat.add(n, rest) : Nat), Nat.add(n, rest), n, b) == Some{(rest, b)} : Maybe<(Nat & Nat)>}:
  match n rest:
    case 0n 0n:
      {==}
    case 0n 1n+_:
      {==}
    case 1n+p _:
      paid(p, rest, b)

def Laws.refused(src, dst, n, short):
  %short : {given(_, src, n, Nat.add(n, dst)) == None{} : Maybe<(Nat & Nat)>}
  {==}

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
