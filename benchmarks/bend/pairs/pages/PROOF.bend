# pages: the proofs, by induction on the list.

import Base
import ./main.bend as Page
import ./LAWS.bend as Laws

def zero_le(n: Nat) -> {True{} == (0n <= n : Nat) : Bool}:
  match n:
    case 0n:
      {==}
    case 1n+_:
      {==}

# the last page and the ones that xs opens have a place for all of xs
def room(+xs: +List<Nat>, +r: Nat, +m: Nat) -> {True{} == (List.length(&2, Nat, xs) <= r + Page.more(xs, r, m) * (1n+m) : Nat) : Bool}:
  match xs r:
    case Nil{} _:
      zero_le((r + 0n : Nat))
    case _ <> t 0n:
      room(t, m, m)
    case _ <> t 1n+p:
      room(t, p, m)

def Laws.fits(xs, m):
  match xs:
    case Nil{}:
      {==}
    case _ <> t:
      room(t, m, m)

# n + 0n, because that is how the places after the last item compute
def le_self(n: Nat) -> {True{} == (n + 0n <= n : Nat) : Bool}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      le_self(p)

def le_pred(a: Nat, b: Nat, e: {True{} == Nat.is_le(1n+a, b) : Bool}) -> {True{} == (a <= b : Nat) : Bool}:
  match a b:
    case 0n _:
      zero_le(b)
    case 1n+_ 0n:
      e
    case 1n+p 1n+q:
      le_pred(p, q, e)

# they have at most m places too many, if r is at most m
def used(xs: +List<Nat>, +r: Nat, +m: Nat, e: {True{} == (r + 0n <= m : Nat) : Bool}) -> {True{} == (r + Page.more(xs, r, m) * (1n+m) <= List.length(&2, Nat, xs) + m : Nat) : Bool}:
  match xs r:
    case Nil{} _:
      e
    case _ <> t 0n:
      used(t, m, m, le_self(m))
    case _ <> t 1n+p:
      used(t, p, m, le_pred((p + 0n : Nat), m, e))

def Laws.tight(xs, m):
  match xs:
    case Nil{}:
      zero_le(m)
    case _ <> t:
      used(t, m, m, le_self(m))
