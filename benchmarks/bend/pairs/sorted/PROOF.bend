# sorted: the proof, by induction on the list.

import Base
import ./main.bend as Order
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws

# if b tells whether P holds, a && b tells whether both a and P do
def both(a: Bool, b: Bool, -P: Type, r: Spec.Tells(b, P)) -> Spec.Tells(a && b, Spec.Is(a) & P):
  match a b:
    case True{} True{}:
      (Unit{}, r)
    case True{} False{}:
      p => r(Pair.snd(Unit, P, p))
    case False{} _:
      p => Pair.fst(Empty, P, p)

def Laws.exact(xs):
  match xs:
    case Nil{}:
      Unit{}
    case _ <> Nil{}:
      Unit{}
    case a <> +b <> +t:
      both((a <= b : Nat), Order.sorted(b <> t), Spec.Sorted(b <> t), Laws.exact(b <> t))
