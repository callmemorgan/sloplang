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

def Laws.each(top, xs, i):
  match xs i:
    case Nil{} _:
      {==}
    case _ <> _ 0n:
      {==}
    case _ <> t 1n+p:
      Laws.each(top, t, p)
