# pages: the proofs, by induction on the list.

import Base
import ./main.bend as Page
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws

# the last page and the ones that xs opens have a place for all of xs
def room(xs: +List<Nat>, r: Nat, +m: Nat) -> Spec.LE(List.length(&2, Nat, xs), (r + Page.more(xs, r, m) * (1n+m) : Nat)):
  match xs r:
    case Nil{} _:
      Unit{}
    case _ <> t 0n:
      room(t, m, m)
    case _ <> t 1n+p:
      room(t, p, m)

def Laws.fits(xs, m):
  match xs:
    case Nil{}:
      Unit{}
    case _ <> t:
      room(t, m, m)

# n + 0n, because that is how the places after the last item compute
def le_self(n: Nat) -> Spec.LE((n + 0n : Nat), n):
  match n:
    case 0n:
      Unit{}
    case 1n+p:
      le_self(p)

def le_pred(a: Nat, b: Nat, e: Spec.LE(1n+a, b)) -> Spec.LE(a, b):
  match a b:
    case 0n _:
      Unit{}
    case 1n+_ 0n:
      match e:
    case 1n+p 1n+q:
      le_pred(p, q, e)

# they have at most m places too many, if r is at most m
def used(xs: +List<Nat>, +r: Nat, +m: Nat, e: Spec.LE((r + 0n : Nat), m)) -> Spec.LE((r + Page.more(xs, r, m) * (1n+m) : Nat), (List.length(&2, Nat, xs) + m : Nat)):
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
      Unit{}
    case _ <> t:
      used(t, m, m, le_self(m))
