# sorted: is no element larger than the next one?

import Base

# are a and b in order, and is the rest?
def both(a: Nat, b: Nat, rest: Bool) -> Bool:
  (a <= b : Nat) && rest

def sorted(xs: +List<Nat>) -> Bool:
  match xs:
    case Nil{}:
      True{}
    case _ <> Nil{}:
      True{}
    case a <> +b <> t:
      both(a, b, sorted(b <> t))
