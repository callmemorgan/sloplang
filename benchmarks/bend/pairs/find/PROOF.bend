# find: the proof, by induction on the list.

import Base
import ./main.bend as Find
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws

# one element, for either answer to h == x
def step(-x: Nat, -h: Nat, -t: +List<Nat>, hit: Bool, e: {hit == Nat.is_eq(h, x) : Bool}, rest: Spec.First(x, t, Find.find(x, t)))
  -> Spec.First(x, h <> t, Find.next(u => Find.find(x, t), hit)):
  match hit:
    case True{}:
      e
    case False{}:
      (e, rest)

def Laws.first(x, xs):
  match xs:
    case Nil{}:
      Unit{}
    case +h <> +t:
      step(x, h, t, Nat.is_eq(h, x), {==}, Laws.first(x, t))
