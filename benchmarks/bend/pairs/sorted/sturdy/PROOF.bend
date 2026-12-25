# sorted: the proof, by induction on the list.

import Base
import ./main.bend as Order
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws

# if r tells whether P holds, the step tells whether a <= b and P do, by
# induction on its numbers
def step(a: Nat, b: Nat, r: Bool, -P: Type, e: Spec.Tells(r, P)) -> Spec.Tells(Order.both(a, b, r), Spec.Is((a <= b : Nat)) & P):
  match a b r:
    case 1n+p 1n+q _:
      step(p, q, r, P, e)
    case 1n+_ 0n _:
      p => Pair.fst(Empty, P, p)
    case 0n 0n True{}:
      (Unit{}, e)
    case 0n 1n+_ True{}:
      (Unit{}, e)
    case 0n 0n False{}:
      p => e(Pair.snd(Unit, P, p))
    case 0n 1n+_ False{}:
      p => e(Pair.snd(Unit, P, p))

def Laws.exact(xs):
  match xs:
    case Nil{}:
      Unit{}
    case _ <> Nil{}:
      Unit{}
    case a <> +b <> +t:
      step(a, b, Order.sorted(b <> t), Spec.Sorted(b <> t), Laws.exact(b <> t))
