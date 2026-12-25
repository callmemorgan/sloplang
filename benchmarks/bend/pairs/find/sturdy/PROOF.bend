# find: the proof, by induction on the list.

import Base
import ./main.bend as Find
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws

# whatever holds for a hit and for a miss holds for the choice, by induction
# on its numbers
def either(h: Nat, x: Nat, -r: Unit -> Nat, -P: Nat -> Type, hit: {True{} == Nat.is_eq(h, x) : Bool} -> P(0n),
  miss: {False{} == Nat.is_eq(h, x) : Bool} -> P(1n+r(Unit{}))) -> P(Find.at(h, x, r)):
  match h x:
    case 0n 0n:
      hit({==})
    case 0n 1n+_:
      miss({==})
    case 1n+_ 0n:
      miss({==})
    case 1n+p 1n+q:
      either(p, q, r, P, hit, miss)

def Laws.first(x, xs):
  match xs:
    case Nil{}:
      Unit{}
    case +h <> +t:
      either(h, x, u => Find.find(x, t), i => Spec.First(x, h <> t, i), e => e, e => (e, Laws.first(x, t)))
