# cap: the proofs, by induction on the list.

import Base
import ./main.bend as Cap
import ./LAWS.bend as Laws

def Laws.length(top, xs):
  match xs:
    case Nil{}:
      {==}
    case _ <> t:
      %Laws.length(top, t) : {1n+List.length(&2, Nat, Cap.cap(top, t)) == 1n+_ : Nat}
      {==}

# the choice takes the smaller number, by induction on both. With f, the
# claim follows from the one for their predecessors
def smaller(h: Nat, top: Nat, -f: Nat -> Nat) -> {Cap.above(Nat, h, top, f(top), f(h)) == f(Nat.min(h, top)) : Nat}:
  match h top:
    case 0n 0n:
      {==}
    case 0n 1n+_:
      {==}
    case 1n+_ 0n:
      {==}
    case 1n+p 1n+q:
      smaller(p, q, n => f(1n+n))

def Laws.each(top, xs, i):
  match xs i:
    case Nil{} _:
      {==}
    case h <> _ 0n:
      %smaller(h, top, n => n) : {Some{Cap.above(Nat, h, top, top, h)} == Some{_} : +Maybe<Nat>}
      {==}
    case _ <> t 1n+p:
      Laws.each(top, t, p)
